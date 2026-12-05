begin;

create table if not exists public.quiz_attempts (
    id bigint generated always as identity primary key,
    user_id uuid not null,
    quiz_id bigint not null,
    selected_answer varchar(10) not null,
    is_correct boolean not null,
    submitted_at timestamptz not null default now(),
    foreign key (user_id, quiz_id)
        references public.user_quiz_progress (user_id, quiz_id)
);

alter table public.quiz_attempts add constraint quiz_attempts_selected_answer_check
    check (selected_answer in ('O', 'X', 'A', 'B', 'C', 'D'));

create index quiz_attempts_user_quiz_idx
    on public.quiz_attempts (user_id, quiz_id, submitted_at desc, id desc);

alter table public.quiz_attempts enable row level security;
revoke all on table public.quiz_attempts from public, anon, authenticated;
grant select, insert on table public.quiz_attempts to service_role;
grant usage on sequence public.quiz_attempts_id_seq to service_role;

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
    perform pg_advisory_xact_lock(hashtextextended('complete_quiz:' || p_user_id::text, 0));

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

create or replace function public.get_incorrect_quizzes(
    p_user_id uuid, p_limit integer, p_offset integer
)
returns jsonb
language sql
stable
set search_path = ''
as $$
    with latest_wrong as (
        select distinct on (quiz_id) id, quiz_id, selected_answer, submitted_at
        from public.quiz_attempts
        where user_id = p_user_id and not is_correct
        order by quiz_id, submitted_at desc, id desc
    ),
    page as (
        select * from latest_wrong
        order by submitted_at desc, id desc
        limit p_limit offset p_offset
    )
    select jsonb_build_object(
        'total', (select count(*) from latest_wrong),
        'items', coalesce(jsonb_agg(
            jsonb_build_object(
                'quiz', public.get_quiz_payload(page.quiz_id),
                'selected_answer', page.selected_answer,
                'submitted_at', page.submitted_at,
                'review_day', next_review.review_day,
                'next_review_date', next_review.due_date,
                'status', progress.status
            ) order by page.submitted_at desc, page.id desc
        ), '[]'::jsonb)
    )
    from page
    join public.user_quiz_progress as progress
        on progress.user_id = p_user_id and progress.quiz_id = page.quiz_id
    left join lateral (
        select schedule.review_day, schedule.due_date
        from public.review_schedules as schedule
        where schedule.user_id = p_user_id and schedule.quiz_id = page.quiz_id
            and schedule.completed_at is null
        order by schedule.due_date, schedule.review_day
        limit 1
    ) as next_review on true;
$$;

create or replace function public.get_quiz_statistics(p_user_id uuid)
returns jsonb
language sql
stable
set search_path = ''
as $$
    with calendar as (
        select now() at time zone 'Asia/Seoul' as local_now
    ),
    periods as (
        select 'today' as period, date_trunc('day', local_now) at time zone 'Asia/Seoul' as starts_at,
            (date_trunc('day', local_now) + interval '1 day') at time zone 'Asia/Seoul' as ends_at
        from calendar
        union all
        select 'this_week', date_trunc('week', local_now) at time zone 'Asia/Seoul',
            (date_trunc('week', local_now) + interval '1 week') at time zone 'Asia/Seoul'
        from calendar
        union all
        select 'total', '-infinity'::timestamptz, 'infinity'::timestamptz
    ),
    totals as (
        select periods.period,
            count(attempt.id) as attempts,
            count(attempt.id) filter (where attempt.is_correct) as correct_attempts,
            count(distinct attempt.quiz_id) as solved_quizzes,
            count(distinct attempt.quiz_id) filter (where attempt.is_correct) as correct_quizzes
        from periods
        left join public.quiz_attempts as attempt
            on attempt.user_id = p_user_id
            and attempt.submitted_at >= periods.starts_at and attempt.submitted_at < periods.ends_at
        group by periods.period
    )
    select jsonb_object_agg(period, jsonb_build_object(
        'attempt_count', attempts,
        'correct_attempt_count', correct_attempts,
        'solved_quiz_count', solved_quizzes,
        'correct_quiz_count', correct_quizzes,
        'accuracy_percent', coalesce(round(100.0 * correct_attempts / nullif(attempts, 0), 2), 0)
    ))
    from totals;
$$;

revoke execute on function public.record_quiz_attempt(uuid, bigint, text, boolean),
    public.get_incorrect_quizzes(uuid, integer, integer), public.get_quiz_statistics(uuid)
    from public, anon, authenticated;
grant execute on function public.record_quiz_attempt(uuid, bigint, text, boolean),
    public.get_incorrect_quizzes(uuid, integer, integer), public.get_quiz_statistics(uuid)
    to service_role;

commit;
