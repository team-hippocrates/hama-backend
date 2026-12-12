-- Apply after attendance_rewards.sql and review_schedule_reset.sql.
-- Keep existing day-zero rows and their history. Replace the scheduling RPCs only.
begin;

create or replace function public.complete_quiz(
    p_user_id uuid,
    p_quiz_id bigint
)
returns jsonb
language plpgsql
set search_path = ''
as $$
declare
    v_first_correct_at timestamptz;
    v_attendance_date date;
    v_first_attendance boolean;
    v_consecutive_days integer;
    v_quiz_reward integer;
    v_attendance_reward integer;
    v_streak_reward integer := 0;
begin
    -- Serialize submissions for the same user before determining the KST date.
    perform pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtextextended('complete_quiz:' || p_user_id::text, 0)
    );

    v_first_correct_at := pg_catalog.clock_timestamp();
    v_attendance_date := (v_first_correct_at at time zone 'Asia/Seoul')::date;

    update public.user_quiz_progress
    set status = 'completed', first_correct_at = v_first_correct_at
    where user_id = p_user_id and quiz_id = p_quiz_id and status = 'in_progress';

    if not found then
        return null;
    end if;

    insert into public.attendance (user_id, attendance_date)
    values (p_user_id, v_attendance_date)
    on conflict (user_id, attendance_date) do nothing;

    v_first_attendance := found;

    insert into public.review_schedules (user_id, quiz_id, review_day, due_date)
    select p_user_id, p_quiz_id, schedule.review_day, v_attendance_date + schedule.review_day
    from pg_catalog.unnest(array[3, 7, 14, 30]) as schedule(review_day)
    on conflict (user_id, quiz_id, review_day) do nothing;

    v_quiz_reward := public.grant_coins(p_user_id, 'quiz_correct', p_quiz_id::text);
    v_attendance_reward := public.grant_coins(p_user_id, 'attendance', to_char(v_attendance_date, 'YYYY-MM-DD'));

    if v_first_attendance then
        v_consecutive_days := public.get_consecutive_attendance_days(p_user_id, v_attendance_date);
        if v_consecutive_days = 7 then
            v_streak_reward := public.grant_coins(p_user_id, 'attendance_7_days', to_char(v_attendance_date, 'YYYY-MM-DD'));
        elsif v_consecutive_days = 30 then
            v_streak_reward := public.grant_coins(p_user_id, 'attendance_30_days', to_char(v_attendance_date, 'YYYY-MM-DD'));
        end if;
    end if;

    return pg_catalog.jsonb_build_object(
        'quiz_reward', v_quiz_reward,
        'attendance_reward', v_attendance_reward,
        'streak_reward', v_streak_reward
    );
end;
$$;

create or replace function public.record_review_attempt(
    p_user_id uuid,
    p_review_id bigint,
    p_answer text,
    p_is_correct boolean
)
returns jsonb
language plpgsql
set search_path = ''
as $$
declare
    v_quiz_id bigint;
    v_due_date date;
    v_completed_at timestamptz;
    v_submitted_at timestamptz;
    v_today date;
    v_reset boolean;
    v_reward integer;
begin
    -- Serialize submissions for all stages of one user's quiz.
    select progress.quiz_id into v_quiz_id
    from public.review_schedules as schedule
    join public.user_quiz_progress as progress
        on progress.user_id = schedule.user_id and progress.quiz_id = schedule.quiz_id
    where schedule.id = p_review_id and schedule.user_id = p_user_id
    for update of progress;

    if not found then
        return jsonb_build_object('status', 'not_found');
    end if;

    select due_date, completed_at into v_due_date, v_completed_at
    from public.review_schedules
    where id = p_review_id and user_id = p_user_id;

    if not found then
        return jsonb_build_object('status', 'not_found');
    end if;

    v_submitted_at := clock_timestamp();
    v_today := (v_submitted_at at time zone 'Asia/Seoul')::date;

    if v_completed_at is not null then
        return jsonb_build_object('status', 'completed');
    elsif v_due_date > v_today then
        return jsonb_build_object('status', 'not_due');
    end if;

    -- Ignore answers from before this stage was due in the current cycle.
    select not is_correct into v_reset
    from public.review_attempts
    where review_schedule_id = p_review_id
        and submitted_at >= (v_due_date::timestamp at time zone 'Asia/Seoul')
    order by submitted_at desc, id desc
    limit 1;

    insert into public.review_attempts (review_schedule_id, selected_answer, is_correct, submitted_at)
    values (p_review_id, p_answer, p_is_correct, v_submitted_at);

    if not p_is_correct then
        return jsonb_build_object('status', 'recorded', 'earned_coins', 0);
    end if;

    if v_reset then
        -- Keep stage IDs so old answers and reward keys remain valid.
        insert into public.review_schedules (user_id, quiz_id, review_day, due_date)
        select p_user_id, v_quiz_id, stage.day, v_today + stage.day
        from unnest(array[3, 7, 14, 30]) as stage(day)
        on conflict (user_id, quiz_id, review_day) do update
        set due_date = excluded.due_date, completed_at = null;
    else
        update public.review_schedules
        set completed_at = v_submitted_at
        where id = p_review_id and user_id = p_user_id;
    end if;

    v_reward := public.grant_coins(p_user_id, 'review_correct', p_review_id::text);
    return jsonb_build_object('status', 'recorded', 'earned_coins', v_reward);
end;
$$;

commit;
