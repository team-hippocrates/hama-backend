-- Apply after quiz category filtering and the day-zero review migration.
-- Use the same per-user transaction lock as the quiz selectors.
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
        pg_catalog.hashtextextended(p_user_id::text, 0)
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

create or replace function public.record_quiz_attempt(
    p_user_id uuid, p_quiz_id bigint, p_answer text, p_is_correct boolean
)
returns jsonb
language plpgsql
set search_path = ''
as $$
declare
    v_rewards jsonb;
    v_submitted_at timestamptz;
begin
    -- Use the same per-user lock as complete_quiz so grading and answer history agree.
    perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_user_id::text, 0));

    if not exists (
        select 1 from public.user_quiz_progress
        where user_id = p_user_id and quiz_id = p_quiz_id and status = 'in_progress'
    ) then
        return null;
    end if;

    if p_is_correct then
        v_rewards := public.complete_quiz(p_user_id, p_quiz_id);
        if v_rewards is null then
            return null;
        end if;

        select first_correct_at into v_submitted_at from public.user_quiz_progress
        where user_id = p_user_id and quiz_id = p_quiz_id;
    else
        v_rewards := '{}'::jsonb;
        v_submitted_at := clock_timestamp();
    end if;

    insert into public.quiz_attempts (user_id, quiz_id, selected_answer, is_correct, submitted_at)
    values (p_user_id, p_quiz_id, p_answer, p_is_correct, v_submitted_at);

    return v_rewards;
end;
$$;

create or replace function public.get_active_quiz(p_user_id uuid)
returns jsonb
language plpgsql
volatile
set search_path = ''
as $$
begin
    perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_user_id::text, 0));

    return jsonb_build_object('quiz', (
        select public.get_quiz_payload(progress.quiz_id)
        from public.user_quiz_progress as progress
        where progress.user_id = p_user_id and progress.status = 'in_progress'
        limit 1
    ));
end;
$$;

commit;
