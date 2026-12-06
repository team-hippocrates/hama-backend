begin;

do $$
declare
    v_user uuid := md5('generation-user')::uuid;
    v_quiz bigint;
    v_options jsonb := '[
        {"option_key":"A","content":"첫째"},
        {"option_key":"B","content":"둘째"},
        {"option_key":"C","content":"셋째"},
        {"option_key":"D","content":"넷째"}
    ]';
    v_payload jsonb := '{
        "category_id":300, "type":"multiple_choice", "difficulty":"hard",
        "question":"Example 퀴즈", "correct_answer":"A", "explanation":"검증한 해설",
        "retry_hint":"짧은 힌트", "source_title":"근거", "source_url":"https://example.test",
        "verification_status":"verified"
    }';
begin
    insert into public.profiles values (v_user);
    insert into public.quiz_categories values (300, '생성 테스트');

    v_quiz := public.save_generated_quiz(v_payload, v_options);
    assert v_quiz is not null;
    assert (select verification_status from public.quizzes where id = v_quiz) = 'pending';
    assert (select array_agg(option_key::text order by option_key) from public.quiz_options where quiz_id = v_quiz)
        = array['A', 'B', 'C', 'D'];
    assert public.save_generated_quiz(v_payload || '{"question":"example퀴즈"}', v_options) is null;
    assert public.get_next_quiz_filtered(v_user, 'multiple_choice', 'hard') ->> 'status' = 'not_found';

    begin
        perform public.save_generated_quiz(v_payload || '{"question":"선택지 저장 롤백"}',
            jsonb_set(v_options, '{1,content}', '"fixture reject"'));
        raise exception 'Expected option insert rejection';
    exception when check_violation then
        null;
    end;
    assert not exists (select from public.quizzes where question = '선택지 저장 롤백');

    v_quiz := public.save_generated_quiz(
        v_payload || '{"question":"새 OX 문항","type":"ox","correct_answer":"O"}', '[]');
    assert v_quiz is not null;
    assert not exists (select from public.quiz_options where quiz_id = v_quiz);
end;
$$;

rollback;
