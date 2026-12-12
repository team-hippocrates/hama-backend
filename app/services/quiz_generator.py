
import argparse
import logging
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from itertools import product
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field


load_dotenv()

logger = logging.getLogger(__name__)

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

TOPICS = ["역사", "문화", "일반상식", "직장생활 예의"]
TOPIC_SCOPE_RULE = (
    "모든 분야에서 정당·정치인·선거를 중심으로 한 정치 이슈, 정치적 논쟁, "
    "최신 뉴스와 시사 이슈는 출제 대상에서 제외한다. "
    "확립된 역사적 사실과 일상에 필요한 법·제도·공공서비스 이용법은 다룰 수 있다."
)
DIFFICULTIES = ["easy", "medium", "hard"]
QUIZ_TYPES = ["ox", "multiple_choice"]


# 1. Gemini 응답 데이터 구조
class QuizOption(BaseModel):
    option_key: str
    content: str = Field(min_length=1)


class GeneratedQuiz(BaseModel):
    question: str = Field(min_length=5)
    correct_answer: str
    explanation: str = Field(min_length=10)
    retry_hint: str = Field(min_length=3)
    options: list[QuizOption] = Field(default_factory=list)


class QuizBatch(BaseModel):
    quizzes: list[GeneratedQuiz]


# 2. 문제 형식 검사
def validate_quiz(quiz, quiz_type):
    answer = quiz.correct_answer.strip().upper()
    display_texts = [quiz.question, quiz.explanation, quiz.retry_hint]
    display_texts.extend(option.content for option in quiz.options)
    if any(r"\n" in value or r"\r" in value for value in display_texts):
        raise ValueError("화면에 표시할 텍스트에 줄바꿈 이스케이프가 문자 그대로 포함되어 있습니다.")

    if quiz_type == "ox":
        if answer not in ("O", "X"):
            raise ValueError("OX 정답은 O 또는 X여야 합니다.")

        if quiz.options:
            raise ValueError("OX 문제에 선택지가 있습니다.")

    elif quiz_type == "multiple_choice":
        if answer not in ("A", "B", "C", "D"):
            raise ValueError("객관식 정답 형식 오류")

        keys = [o.option_key for o in quiz.options]

        if sorted(keys) != ["A", "B", "C", "D"]:
            raise ValueError("객관식 선택지는 A~D가 필요합니다.")

        contents = [o.content.strip() for o in quiz.options]

        if not all(contents) or len(set(contents)) != 4:
            raise ValueError("빈 선택지 또는 중복 선택지가 있습니다.")

    if quiz.explanation.strip() == quiz.retry_hint.strip():
        raise ValueError("해설과 힌트가 동일합니다.")


# 3. Gemini 문제 생성
def generate_batch(client, topic, difficulty, quiz_type, count):
    difficulty_ko = {
        "easy": "하",
        "medium": "중",
        "hard": "상",
    }[difficulty]

    general_knowledge_rules = ""
    if topic == "일반상식":
        general_knowledge_rules = """
[일반상식 출제 규칙]
- 한국에서 생활하는 고등학생이 일상에서 실제로 써먹을 수 있는 지식을 출제한다.
- 화재·범죄 등 상황별 신고번호, 의심스러운 문자나 송금 요청에 대처하는 법, 대중교통·공공서비스 이용처럼 알아두면 직접 도움이 되는 주제를 고르게 다룬다.
- “한국에서 화재를 발견했을 때 어디에 신고해야 하는가?”처럼 구체적인 상황을 주고, 적절한 행동이나 알아야 할 사실을 묻는다.
- 정답은 공공기관 등 신뢰할 수 있는 출처로 확인할 수 있어야 한다. 지역이나 조건에 따라 답이 달라지면 문제에 그 범위를 명시한다.
- 한 배치에서 신고번호처럼 특정 소재에 치우치지 않도록 상황을 다양하게 구성한다.
"""

    prompt = f"""
너는 한국 고등학생을 위한 교육용 퀴즈 출제자다.

주제: {topic}
난이도: {difficulty_ko}
유형: {quiz_type}
생성 수: {count}개

[출제 규칙]
- {TOPIC_SCOPE_RULE}
- 모든 문항은 한국어로 작성한다.
- 사실관계가 명확한 문제만 만든다.
- 한 배치 내에서 동일한 지식을 반복해서 묻지 않는다.
- OX 문제는 정답을 O 또는 X로 표시한다.
- 객관식 문제는 A, B, C, D 보기 4개를 만든다.
- 객관식에는 정답이 정확히 하나만 있어야 한다.
- OX 문제의 options는 빈 배열로 작성한다.
- 난이도에 맞는 어휘와 사고 수준을 사용한다.
- 문제, 보기, 해설, 힌트에서 단락을 나눌 때는 JSON을 파싱한 뒤 실제 줄바꿈이 되도록 작성한다.
- 화면에 역슬래시와 n 또는 r이 그대로 보이는 이중 이스케이프를 사용하지 않는다.

{general_knowledge_rules}
[해설 규칙]
explanation은 틀린 학생에게 보여줄 개념 설명이다.
정답을 직접 말하거나 정답을 확정할 수 있는
결정적 표현을 사용하지 않는다.
객관식 정답의 보기 문구를 그대로 반복하지 않는다.
OX의 참/거짓을 직접 공개하지 않는다.
문제 해결에 필요한 배경지식과 판단 기준을 설명한다.

retry_hint는 explanation보다 짧은 힌트다.
정답을 직접 공개하지 않는다.

정확히 {count}개를 생성하라.
"""

    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=QuizBatch,
            temperature=0.5,
        ),
    )

    if not response.text:
        raise ValueError("Gemini가 빈 응답을 반환했습니다.")

    batch = QuizBatch.model_validate_json(response.text)

    if len(batch.quizzes) != count:
        raise ValueError(
            f"문제 개수 오류: {len(batch.quizzes)}/{count}"
        )

    return batch.quizzes


# 4. Google Search 기반 출처 검증
def verify_quiz(client, quiz, topic, quiz_type, *, publication_difficulty=None):
    options_text = "\n".join(
        f"{o.option_key}. {o.content}"
        for o in quiz.options
    )

    prompt = f"""
다음 교육용 문제를 신뢰할 수 있는 자료로 검증하라.

주제: {topic}
유형: {quiz_type}
문제: {quiz.question}
선택지:
{options_text}

제시된 정답: {quiz.correct_answer}
오답용 개념 설명: {quiz.explanation}

Google Search를 사용하여 관련 근거를 확인하라.

다음 형식으로 간결하게 답하라.

SUPPORTED: YES 또는 NO
ANSWER_CORRECT: YES 또는 NO
EXPLANATION_SAFE: YES 또는 NO
TOPIC_ALLOWED: YES 또는 NO
EVIDENCE: 정답을 뒷받침하는 구체적 사실
REASON: 검증 이유

규칙:
- 출제 범위 기준: {TOPIC_SCOPE_RULE}
- 문항이나 보기가 제외 대상 이슈를 다루면 TOPIC_ALLOWED: NO
- 검색 근거가 불충분하면 SUPPORTED: NO
- 정답이 틀렸거나 애매하면 ANSWER_CORRECT: NO
- 오답용 설명이 정답을 직접 알려주거나
  사실상 정답을 확정하면 EXPLANATION_SAFE: NO
- 추측하지 말 것
"""
    if publication_difficulty is not None:
        prompt += f"""
출제를 승인하기 전에 위 판단을 독립적으로 다시 검토하라.
요청 난이도: {publication_difficulty}
재도전 힌트: {quiz.retry_hint}

- 검색 자료가 제시된 정답을 직접 뒷받침해야 한다.
- 객관식의 각 보기를 검토하고, 정답이 여러 개일 수 있으면 ANSWER_CORRECT: NO.
- 조건에 따라 답이 달라지거나 관행을 보편적인 규칙으로 단정하면 ANSWER_CORRECT: NO.
- 힌트가 정답 보기나 답을 직접 알려주거나 사실상 확정하면 HINT_SAFE: NO.
- 분야·난이도에 어울리지 않거나 보기가 불공정하면 SUITABLE: NO.
- 위 응답 형식에 다음 두 줄을 추가하라.
HINT_SAFE: YES 또는 NO
SUITABLE: YES 또는 NO
"""

    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[
                types.Tool(
                    google_search=types.GoogleSearch()
                )
            ],
            temperature=0,
        ),
    )

    result_text = response.text or ""

    sources = []
    metadata = None

    if response.candidates:
        metadata = response.candidates[0].grounding_metadata

    if metadata and metadata.grounding_chunks:
        for chunk in metadata.grounding_chunks:
            if chunk.web and chunk.web.uri:
                uri = chunk.web.uri
                title = chunk.web.title or "검색 출처"

                if uri not in [s["url"] for s in sources]:
                    sources.append({
                        "title": title,
                        "url": uri,
                    })

    def flag(name):
        match = re.search(
            rf"^{name}:\s*(YES|NO)\s*$",
            result_text,
            re.MULTILINE | re.IGNORECASE,
        )
        return bool(
            match and match.group(1).upper() == "YES"
        )

    passed = (
        flag("SUPPORTED")
        and flag("ANSWER_CORRECT")
        and flag("EXPLANATION_SAFE")
        and flag("TOPIC_ALLOWED")
        and len(sources) > 0
    )
    if publication_difficulty is not None:
        passed = passed and flag("HINT_SAFE") and flag("SUITABLE")

    return {
        "passed": passed,
        "sources": sources,
        "report": result_text,
    }


# 5. 중복 문제 확인
def normalize_question(question):
    return re.sub(r"\s+", "", question).casefold()


def existing_question_keys(database):
    keys = set()
    offset = 0
    page_size = 1000

    while True:
        response = (
            database.table("quizzes")
            .select("question")
            .order("id")
            .range(offset, offset + page_size - 1)
            .execute()
        )

        rows = response.data or []

        for row in rows:
            keys.add(normalize_question(row["question"]))

        if len(rows) < page_size:
            break

        offset += page_size

    return keys


# 6. Supabase 저장
def save_quiz(database, quiz, topic_id, difficulty, quiz_type, source):
    payload = {
        "category_id": topic_id,
        "type": quiz_type,
        "difficulty": difficulty,
        "question": quiz.question,
        "correct_answer": quiz.correct_answer.strip().upper(),
        "explanation": quiz.explanation,
        "retry_hint": quiz.retry_hint,
        "source_title": source["title"],
        "source_url": source["url"],
    }
    return database.rpc(
        "save_generated_quiz",
        {"p_quiz": payload, "p_options": [option.model_dump() for option in quiz.options]},
    ).execute().data


def approve_new_quiz(database, client, quiz_id, quiz, topic, difficulty, quiz_type, existing):
    key = normalize_question(quiz.question)
    if any(
        other != key
        and min(len(key), len(other)) >= 0.76 * max(len(key), len(other))
        and SequenceMatcher(None, key, other, autojunk=False).ratio() >= 0.76
        for other in existing
    ):
        return False
    for attempt in range(1, 4):
        try:
            review = verify_quiz(client, quiz, topic, quiz_type, publication_difficulty=difficulty)
            break
        except errors.APIError as error:
            _retry_gemini(error, attempt)
    if not review["passed"]:
        return False

    updated = (
        database.table("quizzes").update({"verification_status": "verified"})
        .eq("id", quiz_id).eq("question", quiz.question)
        .eq("verification_status", "pending").execute().data
    )
    if not updated:
        raise GenerationError("새 문항의 출제 상태를 변경하지 못했습니다.")
    return True


@dataclass
class GenerationCounts:
    target: int
    generated: int = 0
    saved: int = 0
    duplicates: int = 0
    verification_failed: int = 0
    save_failed: int = 0
    generation_failed: int = 0
    published: int = 0

    def values(self):
        return (
            self.target, self.generated, self.saved, self.duplicates,
            self.verification_failed, self.save_failed, self.generation_failed,
            self.target - self.saved,
            self.published, self.saved - self.published,
        )


class GenerationError(RuntimeError):
    """An error with a message safe to publish in the workflow log."""


# 7. 실패한 문제만 동일 조건으로 재생성
def generate_valid_quiz(client, topic, difficulty, quiz_type, existing, counts, max_retries=10):
    api_failures = 0
    for attempt in range(1, max_retries + 1):
        try:
            quiz = generate_batch(client, topic, difficulty, quiz_type, 1)[0]
        except ValueError:
            counts.generation_failed += 1
            continue
        except errors.APIError as error:
            counts.generation_failed += 1
            api_failures += 1
            _retry_gemini(error, api_failures)
            continue

        counts.generated += 1
        try:
            validate_quiz(quiz, quiz_type)
        except ValueError:
            counts.verification_failed += 1
            continue

        key = normalize_question(quiz.question)
        if key in existing:
            counts.duplicates += 1
            continue

        try:
            verification = verify_quiz(client, quiz, topic, quiz_type)
        except errors.APIError as error:
            counts.verification_failed += 1
            api_failures += 1
            _retry_gemini(error, api_failures)
            continue

        if verification["passed"]:
            return quiz, verification["sources"][0]
        counts.verification_failed += 1
        logger.info("검증 미통과 (%s/%s)", attempt, max_retries)

    logger.warning("재시도 한도 도달: %s/%s/%s", topic, difficulty, quiz_type)
    return None


def _retry_gemini(error, failures):
    code = error.code if isinstance(error.code, int) else 0
    retryable = code in (408, 429) or 500 <= code < 600
    if failures >= 3 or not retryable:
        detail = f" (HTTP {code})" if code else ""
        raise GenerationError("Gemini API 오류" + detail) from None
    time.sleep(2 * failures)


def _format_summary(started, finished, status, groups):
    totals = [sum(row) for row in zip(*(counts.values() for counts in groups.values()))]
    header = (
        "| 범위 | 목표 | 생성 | 저장 | 중복 | 검증 실패 | 저장 실패 | 생성 오류 | 미달 | 출제 승인 | 승인 대기 |"
    )
    lines = [
        "## 퀴즈 생성 결과",
        f"- 시작 (UTC) {started.isoformat(timespec='seconds')}",
        f"- 종료 (UTC) {finished.isoformat(timespec='seconds')}",
        f"- 상태 {status}",
        "",
        header,
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        "| 전체 | " + " | ".join(map(str, totals)) + " |",
    ]
    for axis, label in enumerate(("분야", "난이도", "유형")):
        for value in dict.fromkeys(group[axis] for group in groups):
            rows = [counts.values() for group, counts in groups.items() if group[axis] == value]
            subtotal = [sum(row) for row in zip(*rows)]
            lines.append(f"| {label} {value} | " + " | ".join(map(str, subtotal)) + " |")
    return "\n".join(lines) + "\n"


# 8. 전체 생성 실행
def run_generation(count=20, topic_filter=None, difficulty_filter=None, type_filter=None,
                   dry_run=False, publish_verified=False):
    groups = {
        group: GenerationCounts(target=count)
        for group in product(
            [topic_filter] if topic_filter else TOPICS,
            [difficulty_filter] if difficulty_filter else DIFFICULTIES,
            [type_filter] if type_filter else QUIZ_TYPES,
        )
    }
    started = datetime.now(timezone.utc)
    logger.info("생성 시작 (UTC) %s, 전체 목표 %s", started.isoformat(timespec="seconds"), count * len(groups))
    status = "실패"
    try:
        if dry_run:
            for topic, difficulty, quiz_type in groups:
                logger.info("생성 계획 %s/%s/%s: %s문제", topic, difficulty, quiz_type, count)
            status = "계획 확인"
            return groups

        required = ("SUPABASE_URL", "SUPABASE_SECRET_KEY", "GEMINI_API_KEY")
        missing = [name for name in required if not os.getenv(name, "").strip()]
        if missing:
            raise GenerationError("필수 환경변수 누락: " + ", ".join(missing))

        from app.db.supabase import supabase

        categories = supabase.table("quiz_categories").select("id, name").execute()
        category_map = {row["name"]: row["id"] for row in categories.data or []}
        missing_topics = dict.fromkeys(topic for topic, _, _ in groups if topic not in category_map)
        if missing_topics:
            raise GenerationError("등록되지 않은 카테고리: " + ", ".join(missing_topics))

        existing = existing_question_keys(supabase)
        with genai.Client(api_key=os.environ["GEMINI_API_KEY"]) as client:
            for (topic, difficulty, quiz_type), counts in groups.items():
                logger.info("생성 조건 %s/%s/%s: 목표 %s문제", topic, difficulty, quiz_type, count)
                for _ in range(count):
                    candidate = generate_valid_quiz(client, topic, difficulty, quiz_type, existing, counts)
                    if candidate is None:
                        continue

                    quiz, source = candidate
                    try:
                        quiz_id = save_quiz(supabase, quiz, category_map[topic], difficulty, quiz_type, source)
                    except Exception:
                        counts.save_failed += 1
                        raise
                    existing.add(normalize_question(quiz.question))
                    if quiz_id is None:
                        counts.duplicates += 1
                        continue

                    counts.saved += 1
                    logger.info("저장 완료: ID=%s (pending)", quiz_id)
                    if publish_verified:
                        if approve_new_quiz(supabase, client, quiz_id, quiz, topic, difficulty, quiz_type, existing):
                            counts.published += 1
                            logger.info("출제 승인 완료: ID=%s", quiz_id)
                        else:
                            logger.info("추가 검토 필요: ID=%s (pending)", quiz_id)
                    time.sleep(1)

        total_saved = sum(counts.saved for counts in groups.values())
        if total_saved == 0:
            raise GenerationError("이번 실행에서 저장된 문제가 없습니다.")
        if publish_verified and not any(counts.published for counts in groups.values()):
            raise GenerationError("이번 실행에서 출제 승인된 문제가 없습니다.")
        status = "완료" if total_saved == count * len(groups) else "목표 미달"
        return groups
    finally:
        summary = _format_summary(started, datetime.now(timezone.utc), status, groups)
        print(summary, flush=True)
        if summary_path := os.getenv("GITHUB_STEP_SUMMARY"):
            with Path(summary_path).open("a", encoding="utf-8") as summary_file:
                summary_file.write(summary)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for dependency in ("httpx", "httpx2", "httpcore", "httpcore2", "google_genai"):
        logging.getLogger(dependency).setLevel(logging.ERROR)

    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--topic", choices=TOPICS)
    parser.add_argument("--difficulty", choices=DIFFICULTIES)
    parser.add_argument("--type", choices=QUIZ_TYPES)
    parser.add_argument("--dry-run", action="store_true", help="외부 호출 없이 생성 계획만 출력")
    parser.add_argument("--publish-verified", action="store_true", help="추가 검증을 통과한 새 문항을 출제 승인")
    args = parser.parse_args()

    if not 1 <= args.count <= 20:
        parser.error("--count는 1~20 사이여야 합니다.")

    try:
        run_generation(
            count=args.count,
            topic_filter=args.topic,
            difficulty_filter=args.difficulty,
            type_filter=args.type,
            dry_run=args.dry_run,
            publish_verified=args.publish_verified,
        )
    except GenerationError as error:
        logger.error("%s", error)
        return 1
    except Exception as error:
        logger.error("퀴즈 생성 작업이 중단되었습니다 (%s).", type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
