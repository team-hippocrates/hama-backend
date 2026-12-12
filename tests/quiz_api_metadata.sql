begin;

do $$
declare
    v_user uuid := md5('quiz-metadata')::uuid;
    v_other uuid := md5('quiz-no-match')::uuid;
    v_category bigint := 100;
    v_result jsonb;
begin
    insert into public.profiles values (v_user), (v_other);
    insert into public.quiz_categories values (v_category, '과학');
    insert into public.quizzes (id, category_id, type, question, difficulty, verification_status)
    values
        (100, v_category, 'ox', '미검증', 'hard', 'pending'),
        (101, v_category, 'ox', '쉬운 문제', 'easy', 'verified'),
        (102, v_category, 'ox', '어려운 문제', 'hard', 'verified'),
        (103, v_category, 'multiple_choice', '객관식', 'medium', 'verified'),
        (104, null, 'ox', '기존 문제', null, 'verified');
    insert into public.quiz_options (quiz_id, option_key, content)
    values (103, 'B', '둘째'), (103, 'A', '첫째');

    assert public.get_active_quiz(v_user) = '{"quiz": null}'::jsonb;
    assert public.get_next_quiz_filtered(v_other, 'multiple_choice', 'easy') ->> 'status' = 'not_found';
    assert public.get_active_quiz(v_other) = '{"quiz": null}'::jsonb;

    v_result := public.get_next_quiz_filtered(v_user, 'ox', 'hard');
    assert v_result -> 'quiz' ->> 'id' = '102';
    assert v_result -> 'quiz' ->> 'category_name' = '과학';
    assert v_result -> 'quiz' ->> 'difficulty' = 'hard';
    assert not ((v_result -> 'quiz') ? 'options');
    assert public.get_active_quiz(v_user) -> 'quiz' = v_result -> 'quiz';
    assert public.get_next_quiz_filtered(v_user, 'ox', 'easy') = v_result;
    assert public.get_next_quiz_filtered(v_user, 'multiple_choice', null) ->> 'status' = 'type_conflict';

    perform public.complete_quiz(v_user, 102);
    assert public.get_active_quiz(v_user) = '{"quiz":null}'::jsonb;
    assert public.record_quiz_attempt(v_user, 102, 'O', true) is null;
    v_result := public.get_next_quiz_filtered(v_user, 'multiple_choice', 'medium');
    assert v_result #>> '{quiz,options,0,option_key}' = 'A';
    assert not ((v_result -> 'quiz') ? 'correct_answer');
    perform public.complete_quiz(v_user, 103);
    assert public.get_active_quiz(v_user) = '{"quiz":null}'::jsonb;
    assert public.get_next_quiz_filtered(v_user, 'multiple_choice', 'medium')
        ->> 'status' = 'not_found';

    assert public.get_due_reviews(v_user, null) = '{"total":0,"reviews":[]}'::jsonb;
    update public.review_schedules
    set due_date = (now() at time zone 'Asia/Seoul')::date
    where user_id = v_user and quiz_id in (102, 103) and review_day = 3;

    v_result := public.get_due_reviews(v_user, 'hard');
    assert v_result ->> 'total' = '1';
    assert v_result #>> '{reviews,0,quiz,category_name}' = '과학';
    assert v_result #>> '{reviews,0,quiz,difficulty}' = 'hard';
    assert public.get_due_reviews(v_user, null) ->> 'total' = '2';
    assert public.get_due_reviews(v_user, 'easy') = '{"total":0,"reviews":[]}'::jsonb;
    assert public.get_due_reviews(v_other, null) = '{"total":0,"reviews":[]}'::jsonb;

    assert public.get_next_quiz_filtered(v_user, 'ox', null) #>> '{quiz,id}' = '101';
    perform public.complete_quiz(v_user, 101);
    assert public.get_next_quiz_filtered(v_user, 'ox', null) -> 'quiz' -> 'difficulty' = 'null'::jsonb;
end;
$$;

rollback;
