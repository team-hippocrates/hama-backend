begin;

create index if not exists review_attempts_schedule_submitted_idx
    on public.review_attempts (review_schedule_id, submitted_at desc, id desc);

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
    -- Serialize submissions for all five stages of one user's quiz.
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
        -- The correct answer that starts the new cycle also completes day zero.
        insert into public.review_schedules (user_id, quiz_id, review_day, due_date, completed_at)
        select p_user_id, v_quiz_id, stage.day, v_today + stage.day,
            case when stage.day = 0 then v_submitted_at end
        from unnest(array[0, 3, 7, 14, 30]) as stage(day)
        on conflict (user_id, quiz_id, review_day) do update
        set due_date = excluded.due_date, completed_at = excluded.completed_at;
    else
        update public.review_schedules
        set completed_at = v_submitted_at
        where id = p_review_id and user_id = p_user_id;
    end if;

    v_reward := public.grant_coins(p_user_id, 'review_correct', p_review_id::text);
    return jsonb_build_object('status', 'recorded', 'earned_coins', v_reward);
end;
$$;

revoke execute on function public.record_review_attempt(uuid, bigint, text, boolean)
    from public, anon, authenticated;
grant execute on function public.record_review_attempt(uuid, bigint, text, boolean)
    to service_role;

commit;
