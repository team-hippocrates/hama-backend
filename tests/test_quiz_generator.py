from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app.services import quiz_generator as generator


def quiz(question="한국사 검증 시험 문항", answer="O", options=None):
    return generator.GeneratedQuiz(
        question=question,
        correct_answer=answer,
        explanation="질문에 필요한 핵심 배경지식을 설명합니다.",
        retry_hint="핵심 단어를 떠올려 보세요.",
        options=options or [],
    )


class QuizGeneratorTest(unittest.TestCase):
    def test_validate_quiz_accepts_real_newlines_and_rejects_literal_escapes(self):
        generator.validate_quiz(quiz("다음 자료를 읽어 보세요.\n\n고려 시대의 기록입니다."), "ox")
        with self.assertRaisesRegex(ValueError, "줄바꿈 이스케이프"):
            generator.validate_quiz(quiz(r"다음 자료를 읽어 보세요.\n\n고려 시대의 기록입니다."), "ox")

    def test_cli_failure_does_not_expose_provider_payload(self):
        with (
            patch("sys.argv", ["quiz_generator", "--count", "1"]),
            patch.object(generator.logging, "basicConfig"),
            patch.object(generator, "run_generation", side_effect=RuntimeError("placeholder-secret")),
            self.assertLogs(generator.logger, level="ERROR") as logs,
        ):
            self.assertEqual(generator.main(), 1)
        self.assertNotIn("placeholder-secret", "\n".join(logs.output))

    def test_dry_run_covers_all_combinations_without_clients(self):
        with patch.object(generator.genai, "Client") as client, redirect_stdout(StringIO()):
            groups = generator.run_generation(count=5, dry_run=True)
        self.assertEqual(len(groups), 24)
        self.assertEqual(sum(counts.target for counts in groups.values()), 120)
        self.assertEqual({group[0] for group in groups}, set(generator.TOPICS))
        self.assertEqual({group[1] for group in groups}, set(generator.DIFFICULTIES))
        self.assertEqual({group[2] for group in groups}, set(generator.QUIZ_TYPES))
        client.assert_not_called()

    def test_duplicate_and_invalid_answers_are_counted_before_save(self):
        counts = generator.GenerationCounts(target=1)
        source = {"title": "근거", "url": "https://example.test/source"}
        generated = [quiz(answer="A"), quiz("중복 대상 문항"), quiz("검증 탈락 문항"), quiz("정상 저장 대상")]
        with (
            patch.object(generator, "generate_batch", side_effect=[[item] for item in generated]),
            patch.object(generator, "verify_quiz", side_effect=[
                {"passed": False, "sources": []}, {"passed": True, "sources": [source]}
            ]),
        ):
            result = generator.generate_valid_quiz(
                Mock(), "역사", "easy", "ox", {generator.normalize_question("중복대상문항")}, counts
            )
        self.assertEqual(result, (generated[-1], source))
        self.assertEqual(counts.generated, 4)
        self.assertEqual(counts.duplicates, 1)
        self.assertEqual(counts.verification_failed, 2)

    def test_source_grounding_and_all_flags_required(self):
        client = Mock()
        report = "SUPPORTED: YES\nANSWER_CORRECT: YES\nEXPLANATION_SAFE: YES\nTOPIC_ALLOWED: YES"
        grounding = SimpleNamespace(grounding_chunks=[
            SimpleNamespace(web=SimpleNamespace(uri="https://example.test/evidence", title="근거"))
        ])
        response = SimpleNamespace(text=report, candidates=[])
        client.models.generate_content.return_value = response
        self.assertFalse(generator.verify_quiz(client, quiz(), "역사", "ox")["passed"])
        response.candidates = [SimpleNamespace(grounding_metadata=grounding)]
        self.assertTrue(generator.verify_quiz(client, quiz(), "역사", "ox")["passed"])
        response.text = report.replace("ANSWER_CORRECT: YES", "ANSWER_CORRECT: NO")
        self.assertFalse(generator.verify_quiz(client, quiz(), "역사", "ox")["passed"])
        response.text = report.replace("TOPIC_ALLOWED: YES", "TOPIC_ALLOWED: NO")
        self.assertFalse(generator.verify_quiz(client, quiz(), "역사", "ox")["passed"])
        response.text = report.replace("\nTOPIC_ALLOWED: YES", "")
        self.assertFalse(generator.verify_quiz(client, quiz(), "역사", "ox")["passed"])

    def test_full_plan_and_failed_save_report_without_network(self):
        database = Mock()
        database.table.return_value.select.return_value.execute.return_value.data = [
            {"id": idx, "name": topic} for idx, topic in enumerate(generator.TOPICS, 1)
        ]
        database.rpc.return_value.execute.return_value.data = 42
        source = {"title": "근거", "url": "https://example.test/source"}
        env = {"SUPABASE_URL": "https://test.invalid", "SUPABASE_SECRET_KEY": "test", "GEMINI_API_KEY": "test"}

        def fake_batch(client, topic, difficulty, quiz_type, count):
            self.assertEqual(count, 1)
            idx = next(sequence)
            if quiz_type == "ox":
                return [quiz(f"{topic} {difficulty} OX 문항 {idx}")]
            options = [generator.QuizOption(option_key=key, content=f"보기 {key}") for key in "ABCD"]
            return [quiz(f"{topic} {difficulty} 객관식 문항 {idx}", answer="A", options=options)]

        sequence = iter(range(1, 122))
        with (
            TemporaryDirectory() as directory,
            patch.dict(generator.os.environ, env),
            patch("app.db.supabase.supabase", database),
            patch.object(generator, "existing_question_keys", return_value=set()),
            patch.object(generator, "generate_batch", side_effect=fake_batch),
            patch.object(generator, "verify_quiz", return_value={"passed": True, "sources": [source]}),
            patch.object(generator.genai, "Client"),
            patch.object(generator.time, "sleep"),
            redirect_stdout(StringIO()),
        ):
            summary = Path(directory) / "summary.md"
            with patch.dict(generator.os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                groups = generator.run_generation(count=5)
                self.assertTrue(all(counts.saved == 5 for counts in groups.values()))
                self.assertEqual(database.rpc.call_count, 120)
                payloads = [call.args[1] for call in database.rpc.call_args_list]
                self.assertEqual(sum(len(payload["p_options"]) == 4 for payload in payloads), 60)
                self.assertNotIn("verification_status", payloads[-1]["p_quiz"])
                self.assertIn("| 전체 | 120 | 120 | 120 |", summary.read_text())
                database.rpc.return_value.execute.side_effect = RuntimeError("provider error")
                with self.assertRaises(RuntimeError):
                    generator.run_generation(count=1)
                self.assertIn("| 전체 | 24 | 1 | 0 | 0 | 0 | 1 |", summary.read_text())

    def test_publication_review_requires_hint_and_suitability_flags(self):
        client = Mock()
        response = client.models.generate_content.return_value
        response.candidates = [SimpleNamespace(grounding_metadata=SimpleNamespace(
            grounding_chunks=[SimpleNamespace(web=SimpleNamespace(
                uri="https://example.test/source", title="근거"
            ))]
        ))]
        response.text = "SUPPORTED: YES\nANSWER_CORRECT: YES\nEXPLANATION_SAFE: YES\nTOPIC_ALLOWED: YES"
        candidate = quiz()
        review = lambda: generator.verify_quiz(
            client, candidate, "역사", "ox", publication_difficulty="easy"
        )
        self.assertFalse(review()["passed"])
        response.text += "\nHINT_SAFE: YES\nSUITABLE: YES"
        self.assertTrue(review()["passed"])
        self.assertIn(candidate.retry_hint, client.models.generate_content.call_args.kwargs["contents"])

    def test_only_fresh_candidate_that_passes_review_is_published(self):
        database = Mock()
        database.table.return_value.select.return_value.execute.return_value.data = [
            {"id": 7, "name": "역사"}
        ]
        database.rpc.return_value.execute.side_effect = [
            SimpleNamespace(data=41), SimpleNamespace(data=42)
        ]
        update = database.table.return_value.update.return_value
        update.eq.return_value = update
        update.execute.return_value.data = [{"id": 42}]
        candidates = [quiz("조선 시대의 새로운 문제입니다"), quiz("고려 시대 정책을 묻는 질문입니다")]
        source = {"title": "근거", "url": "https://example.test/source"}
        env = {"SUPABASE_URL": "https://test.invalid", "SUPABASE_SECRET_KEY": "test", "GEMINI_API_KEY": "test"}
        with (
            patch.dict(generator.os.environ, env),
            patch("app.db.supabase.supabase", database),
            patch.object(generator, "existing_question_keys", return_value=set()),
            patch.object(generator, "generate_valid_quiz", side_effect=[
                (candidate, source) for candidate in candidates
            ]),
            patch.object(generator, "verify_quiz", side_effect=[
                {"passed": False}, {"passed": True}
            ]),
            patch.object(generator.genai, "Client"),
            patch.object(generator.time, "sleep"),
            redirect_stdout(StringIO()),
        ):
            result = generator.run_generation(
                count=2, topic_filter="역사", difficulty_filter="easy",
                type_filter="ox", publish_verified=True,
            )[("역사", "easy", "ox")]
        self.assertEqual((result.saved, result.published), (2, 1))
        database.table.return_value.update.assert_called_once_with({"verification_status": "verified"})
        self.assertEqual([call.args for call in update.eq.call_args_list], [
            ("id", 42), ("question", candidates[1].question), ("verification_status", "pending")
        ])

    def test_similar_question_stays_pending_without_external_review(self):
        candidate = quiz("대한민국 국회의원의 임기는 몇 년인가요?")
        existing = {
            generator.normalize_question(candidate.question),
            generator.normalize_question("대한민국 국회의원의 임기는 몇 년일까요?"),
        }
        database, client = Mock(), Mock()
        self.assertFalse(generator.approve_new_quiz(
            database, client, 42, candidate, "일반상식", "easy", "ox", existing
        ))
        self.assertFalse(database.mock_calls)
        self.assertFalse(client.mock_calls)
