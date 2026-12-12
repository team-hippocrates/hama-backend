-- Run after sql/attendance_rewards.sql on an isolated database with the application schema.
begin;

do $$
declare
    v_today date := (clock_timestamp() at time zone 'Asia/Seoul')::date;
    v_user uuid;
    v_quiz bigint;
    v_second_quiz bigint;
    v_seed_days integer;
    v_expected integer;
    v_expected_streak integer;
    v_rewards jsonb;
begin
    -- The test harness supplies synthetic users and quizzes in this temporary table.
    for v_user, v_quiz, v_second_quiz, v_seed_days, v_expected in
        select user_id, first_quiz, second_quiz, seed_days, expected from attendance_test_cases
    loop
        insert into public.attendance (user_id, attendance_date)
        select v_user, v_today - day_number
        from generate_series(1, greatest(v_seed_days, 0)) as day_number;

        if v_seed_days = -1 then
            -- A missed day separates today's streak from a prior 7-day streak.
            insert into public.attendance (user_id, attendance_date)
            select v_user, v_today - day_number from generate_series(2, 8) as day_number;
            perform public.grant_coins(v_user, 'attendance_7_days', to_char(v_today - 2, 'YYYY-MM-DD'));
        elsif v_seed_days = 6 then
            -- A previous achievement must not block a new one after a gap.
            insert into public.attendance (user_id, attendance_date)
            select v_user, v_today - day_number from generate_series(8, 14) as day_number;
            perform public.grant_coins(v_user, 'attendance_7_days', to_char(v_today - 8, 'YYYY-MM-DD'));
        end if;

        v_expected_streak := v_expected - 3;
        v_rewards := public.complete_quiz(v_user, v_quiz);
        assert v_rewards = jsonb_build_object(
            'quiz_reward', 1, 'attendance_reward', 2, 'streak_reward', v_expected_streak
        ), format('Unexpected first reward for seed %s: %s', v_seed_days, v_rewards);

        assert public.complete_quiz(v_user, v_quiz) is null, 'Completed quiz was accepted again';
        assert public.complete_quiz(v_user, v_second_quiz) = jsonb_build_object(
            'quiz_reward', 1, 'attendance_reward', 0, 'streak_reward', 0
        ), 'Second quiz included a duplicate reward';

        if v_expected_streak > 0 then
            assert public.grant_coins(
                v_user,
                case when v_expected_streak = 5 then 'attendance_7_days' else 'attendance_30_days' end,
                to_char(v_today, 'YYYY-MM-DD')
            ) = 0, 'Duplicate streak reward bypassed the ledger guard';
        end if;

        assert (select balance from public.coin_wallets where user_id = v_user)
            = v_expected + 1 + case when v_seed_days in (-1, 6) then 5 else 0 end,
            'Wallet has an incorrect balance';
        assert (select count(*) from public.coin_transactions
                where user_id = v_user and reason = 'quiz_correct' and amount = 1) = 2;
        assert (select count(*) from public.coin_transactions
                where user_id = v_user and reason = 'attendance' and amount = 2
                    and reference_id = to_char(v_today, 'YYYY-MM-DD')) = 1;
        assert (select coalesce(sum(amount), 0) from public.coin_transactions
                where user_id = v_user and reason in ('attendance_7_days', 'attendance_30_days')
                    and reference_id = to_char(v_today, 'YYYY-MM-DD')) = v_expected_streak;
        assert (select count(*) from public.review_schedules
                where user_id = v_user and due_date = v_today + review_day) = 8;
        assert not exists (
            select from public.review_schedules where user_id = v_user and review_day = 0
        );
        assert public.get_consecutive_attendance_days(v_user, v_today)
            = least(greatest(v_seed_days, 0) + 1, 31);
    end loop;
end;
$$;

rollback;
