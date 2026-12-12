begin;

do $$
declare
    v_user uuid := md5('incorrect-user')::uuid;
    v_other uuid := md5('incorrect-other')::uuid;
    v_result jsonb;
begin
    insert into public.profiles values (v_user), (v_other);
    insert into public.quiz_categories values (200, '과학');
    insert into public.quizzes (id, category_id, type, question, difficulty, verification_status)
    values (200, 200, 'multiple_choice', '테스트', 'easy', 'verified'),
           (201, 200, 'ox', '테스트', 'hard', 'verified');
    insert into public.user_quiz_progress (user_id, quiz_id, status)
    values (v_user, 200, 'in_progress'), (v_other, 201, 'in_progress');

    assert public.record_quiz_attempt(v_user, 200, 'B', false) = '{}'::jsonb;
    assert public.record_quiz_attempt(v_user, 200, 'C', false) = '{}'::jsonb;
    assert not exists (select from public.coin_wallets where user_id = v_user);
    v_result := public.get_incorrect_quizzes(v_user, 20, 0);
    assert v_result ->> 'total' = '1';
    assert v_result #>> '{items,0,selected_answer}' = 'C';
    assert v_result #>> '{items,0,quiz,category_name}' = '과학';
    assert v_result #> '{items,0,next_review_date}' = 'null'::jsonb;
    assert not ((v_result #> '{items,0,quiz}') ? 'correct_answer');
    assert public.get_incorrect_quizzes(v_user, 20, 1) = '{"total":1,"items":[]}'::jsonb;
    assert public.get_incorrect_quizzes(v_other, 20, 0) = '{"total":0,"items":[]}'::jsonb;

    assert public.record_quiz_attempt(v_user, 200, 'A', true) ->> 'quiz_reward' = '1';
    assert public.record_quiz_attempt(v_user, 200, 'B', false) is null;
    assert public.record_quiz_attempt(v_other, 200, 'B', false) is null;
    assert (select array_agg(is_correct order by id) from public.quiz_attempts where user_id = v_user)
        = array[false, false, true];
    v_result := public.get_incorrect_quizzes(v_user, 20, 0);
    assert v_result #>> '{items,0,status}' = 'completed';
    assert v_result #>> '{items,0,review_day}' = '3';
    assert v_result #>> '{items,0,next_review_date}' is not null;
    assert (select balance from public.coin_wallets where user_id = v_user) = 3;

    -- An older tracked submission belongs to cumulative totals only.
    insert into public.quiz_attempts (user_id, quiz_id, selected_answer, is_correct, submitted_at)
    values (v_user, 200, 'B', false, now() - interval '8 days');
    v_result := public.get_quiz_statistics(v_user);
    assert v_result -> 'today' = '{
        "attempt_count":3,"correct_attempt_count":1,
        "solved_quiz_count":1,"correct_quiz_count":1,"accuracy_percent":33.33
    }'::jsonb;
    assert v_result -> 'this_week' = v_result -> 'today';
    assert v_result #>> '{total,attempt_count}' = '4';
    assert (v_result #>> '{total,accuracy_percent}')::numeric = 25;
    assert public.get_quiz_statistics(v_other) #>> '{total,attempt_count}' = '0';

    begin
        perform public.record_quiz_attempt(v_other, 201, '?', true);
        raise exception 'Expected invalid answer to roll back completion';
    exception when check_violation then
        null;
    end;
    assert (select status from public.user_quiz_progress where user_id = v_other and quiz_id = 201)
        = 'in_progress';
    assert not exists (select from public.coin_wallets where user_id = v_other);
end;
$$;

rollback;
