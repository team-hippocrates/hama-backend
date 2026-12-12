begin;

do $$
declare
    v_user uuid := md5('0')::uuid;
    v_today date := (clock_timestamp() at time zone 'Asia/Seoul')::date;
    v_day_three bigint;
    v_day_seven bigint;
    v_result jsonb;
    v_original_ids bigint[];
begin
    perform public.complete_quiz(v_user, 1);
    update public.review_schedules set due_date = v_today - 10 + review_day
    where user_id = v_user and quiz_id = 1;

    select array_agg(id order by review_day) into v_original_ids
    from public.review_schedules where user_id = v_user and quiz_id = 1;
    assert (select array_agg(review_day::integer order by review_day)
            from public.review_schedules where user_id = v_user and quiz_id = 1)
        = array[3, 7, 14, 30];
    v_day_three := v_original_ids[1];
    v_day_seven := v_original_ids[2];

    assert public.record_review_attempt(md5('6')::uuid, v_day_seven, 'O', true)
        ->> 'status' = 'not_found';
    v_result := public.record_review_attempt(v_user, v_day_seven, 'O', true);
    assert (v_result ->> 'earned_coins')::int = 1;
    assert (select due_date from public.review_schedules where id = v_day_three) = v_today - 7;

    v_result := public.record_review_attempt(v_user, v_day_three, 'X', false);
    assert (v_result ->> 'earned_coins')::int = 0;
    assert (select due_date from public.review_schedules where id = v_day_three) = v_today - 7;

    v_result := public.record_review_attempt(v_user, v_day_three, 'O', true);
    assert (v_result ->> 'earned_coins')::int = 1;
    assert (select array_agg(id order by review_day) from public.review_schedules
            where user_id = v_user and quiz_id = 1) = v_original_ids;
    assert (select count(*) from public.review_schedules
            where user_id = v_user and quiz_id = 1 and due_date = v_today + review_day) = 4;
    assert not exists (select from public.review_schedules
            where user_id = v_user and quiz_id = 1 and completed_at is not null);
    assert public.record_review_attempt(v_user, v_day_three, 'O', true) ->> 'status' = 'not_due';

    -- Advance the scenario to the next due date and reset the same stage again.
    update public.review_schedules set due_date = due_date - 3
    where user_id = v_user and quiz_id = 1;
    perform public.record_review_attempt(v_user, v_day_three, 'X', false);
    v_result := public.record_review_attempt(v_user, v_day_three, 'O', true);
    assert (v_result ->> 'earned_coins')::int = 0;
    assert (select due_date from public.review_schedules where id = v_day_three) = v_today + 3;
    assert (select array_agg(is_correct order by id) from public.review_attempts
            where review_schedule_id = v_day_three) = array[false, true, false, true];
    assert (select balance from public.coin_wallets where user_id = v_user) = 5;
    assert (select count(*) from public.coin_transactions
            where user_id = v_user and reason = 'review_correct') = 2;
end;
$$;

rollback;
