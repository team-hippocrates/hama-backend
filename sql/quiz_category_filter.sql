begin;

create or replace function public.get_next_quiz_filtered(
    p_user_id uuid, p_type varchar, p_difficulty varchar, p_category_id bigint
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
        -- Preserve legacy resume behavior when no category is requested.
        if p_category_id is not null and (
            (v_quiz ->> 'category_id')::bigint is distinct from p_category_id
            or (p_difficulty is not null and (v_quiz ->> 'difficulty') is distinct from p_difficulty)
        ) then
            return jsonb_build_object(
                'status', 'selection_conflict',
                'active_quiz_id', v_quiz_id,
                'active_quiz_type', v_quiz ->> 'type',
                'active_category_id', v_quiz -> 'category_id',
                'active_difficulty', v_quiz -> 'difficulty'
            );
        end if;
    else
        select quiz.id into v_quiz_id
        from public.quizzes as quiz
        where quiz.type = p_type
            and quiz.verification_status = 'verified'
            and (p_difficulty is null or quiz.difficulty = p_difficulty)
            and (p_category_id is null or quiz.category_id = p_category_id)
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

-- Keep the existing signature available during deployment.
create or replace function public.get_next_quiz_filtered(
    p_user_id uuid, p_type varchar, p_difficulty varchar
)
returns jsonb
language sql
set search_path = ''
as $$
    select public.get_next_quiz_filtered(p_user_id, p_type, p_difficulty, null::bigint);
$$;

revoke execute on function public.get_next_quiz_filtered(uuid, varchar, varchar, bigint)
    from public, anon, authenticated;
grant execute on function public.get_next_quiz_filtered(uuid, varchar, varchar, bigint)
    to service_role;

commit;
