begin;

create or replace function public.get_quiz_payload(p_quiz_id bigint)
returns jsonb
language sql
stable
set search_path = ''
as $$
    select jsonb_build_object(
        'id', quiz.id,
        'category_id', quiz.category_id,
        'category_name', category.name,
        'difficulty', quiz.difficulty,
        'type', quiz.type,
        'question', quiz.question
    ) || case when quiz.type = 'multiple_choice' then
        jsonb_build_object('options', coalesce((
            select jsonb_agg(
                jsonb_build_object('option_key', option.option_key, 'content', option.content)
                order by option.option_key
            )
            from public.quiz_options as option
            where option.quiz_id = quiz.id
        ), '[]'::jsonb))
    else '{}'::jsonb end
    from public.quizzes as quiz
    left join public.quiz_categories as category on category.id = quiz.category_id
    where quiz.id = p_quiz_id;
$$;

create or replace function public.get_next_quiz_filtered(
    p_user_id uuid, p_type varchar, p_difficulty varchar
)
returns jsonb
language plpgsql
set search_path = ''
as $$
declare
    v_quiz_id bigint;
    v_quiz jsonb;
begin
    if p_type is null or p_type not in ('ox', 'multiple_choice') then
        return jsonb_build_object('status', 'invalid_type');
    end if;
    if p_difficulty is not null and p_difficulty not in ('easy', 'medium', 'hard') then
        return jsonb_build_object('status', 'invalid_difficulty');
    end if;

    -- Share the existing selector's lock during rolling deployment.
    perform pg_advisory_xact_lock(hashtextextended(p_user_id::text, 0));

    select quiz_id into v_quiz_id
    from public.user_quiz_progress
    where user_id = p_user_id and status = 'in_progress'
    limit 1;

    if found then
        v_quiz := public.get_quiz_payload(v_quiz_id);
        if v_quiz is null then
            return jsonb_build_object('status', 'active_not_found');
        end if;
        if v_quiz ->> 'type' <> p_type then
            return jsonb_build_object(
                'status', 'type_conflict',
                'active_quiz_id', v_quiz_id,
                'active_quiz_type', v_quiz ->> 'type'
            );
        end if;
        -- The difficulty filter only applies when starting a new quiz.
    else
        select quiz.id into v_quiz_id
        from public.quizzes as quiz
        where quiz.type = p_type
            and quiz.verification_status = 'verified'
            and (p_difficulty is null or quiz.difficulty = p_difficulty)
            and not exists (
                select 1 from public.user_quiz_progress as progress
                where progress.user_id = p_user_id and progress.quiz_id = quiz.id
            )
        order by quiz.id
        limit 1;

        if not found then
            return jsonb_build_object('status', 'not_found');
        end if;

        insert into public.user_quiz_progress (user_id, quiz_id, status)
        values (p_user_id, v_quiz_id, 'in_progress');
        v_quiz := public.get_quiz_payload(v_quiz_id);
    end if;

    return jsonb_build_object('status', 'success', 'quiz', v_quiz);
end;
$$;

create or replace function public.get_active_quiz(p_user_id uuid)
returns jsonb
language sql
stable
set search_path = ''
as $$
    select jsonb_build_object('quiz', (
        select public.get_quiz_payload(progress.quiz_id)
        from public.user_quiz_progress as progress
        where progress.user_id = p_user_id and progress.status = 'in_progress'
        limit 1
    ));
$$;

create or replace function public.get_due_reviews(p_user_id uuid, p_difficulty varchar)
returns jsonb
language sql
stable
set search_path = ''
as $$
    select jsonb_build_object(
        'total', count(*),
        'reviews', coalesce(jsonb_agg(jsonb_build_object(
            'review_id', schedule.id,
            'review_day', schedule.review_day,
            'due_date', schedule.due_date,
            'quiz', public.get_quiz_payload(schedule.quiz_id)
        ) order by schedule.due_date, schedule.id), '[]'::jsonb)
    )
    from public.review_schedules as schedule
    join public.quizzes as quiz on quiz.id = schedule.quiz_id
    where schedule.user_id = p_user_id
        and schedule.due_date <= (now() at time zone 'Asia/Seoul')::date
        and schedule.completed_at is null
        and (p_difficulty is null or quiz.difficulty = p_difficulty);
$$;

revoke execute on function public.get_quiz_payload(bigint),
    public.get_next_quiz_filtered(uuid, varchar, varchar),
    public.get_active_quiz(uuid), public.get_due_reviews(uuid, varchar)
    from public, anon, authenticated;

grant execute on function public.get_quiz_payload(bigint),
    public.get_next_quiz_filtered(uuid, varchar, varchar),
    public.get_active_quiz(uuid), public.get_due_reviews(uuid, varchar)
    to service_role;

commit;
