begin;

create or replace function public.save_generated_quiz(p_quiz jsonb, p_options jsonb)
returns bigint
language plpgsql
set search_path = ''
as $$
declare
    v_quiz_id bigint;
    v_question_key text;
    v_type text := p_quiz ->> 'type';
    v_answer text := p_quiz ->> 'correct_answer';
begin
    if jsonb_typeof(p_options) is distinct from 'array'
        or v_type is null or v_type not in ('ox', 'multiple_choice') then
        raise exception 'Invalid quiz type or options' using errcode = '22023';
    end if;

    if v_answer is null
        or (v_type = 'ox' and v_answer not in ('O', 'X'))
        or (v_type = 'multiple_choice' and v_answer not in ('A', 'B', 'C', 'D')) then
        raise exception 'Invalid answer for quiz type' using errcode = '22023';
    end if;

    if v_type = 'ox' and jsonb_array_length(p_options) <> 0 then
        raise exception 'OX questions cannot have options' using errcode = '22023';
    elsif v_type = 'multiple_choice' and (
        jsonb_array_length(p_options) <> 4
        or (select array_agg(item.option_key order by item.option_key)
            from jsonb_to_recordset(p_options) as item(option_key text)) is distinct from array['A', 'B', 'C', 'D']
        or (select count(distinct nullif(btrim(item.content), ''))
            from jsonb_to_recordset(p_options) as item(content text)) <> 4
    ) then
        raise exception 'Multiple-choice questions require four distinct A-D options' using errcode = '22023';
    end if;

    -- Serialize concurrent generator writes for equivalent question text.
    v_question_key := regexp_replace(lower(p_quiz ->> 'question'), '[[:space:]]+', '', 'g');
    perform pg_advisory_xact_lock(hashtextextended('save_generated_quiz:' || v_question_key, 0));
    if exists (
        select 1 from public.quizzes
        where regexp_replace(lower(question), '[[:space:]]+', '', 'g') = v_question_key
    ) then
        return null;
    end if;

    insert into public.quizzes (
        category_id, type, difficulty, question, correct_answer, explanation, retry_hint,
        source_title, source_url, verification_status
    )
    values (
        (p_quiz ->> 'category_id')::bigint, v_type, p_quiz ->> 'difficulty', p_quiz ->> 'question',
        p_quiz ->> 'correct_answer', p_quiz ->> 'explanation', p_quiz ->> 'retry_hint',
        p_quiz ->> 'source_title', p_quiz ->> 'source_url', 'pending'
    )
    returning id into v_quiz_id;

    insert into public.quiz_options (quiz_id, option_key, content)
    select v_quiz_id, item.option_key, item.content
    from jsonb_to_recordset(p_options) as item(option_key text, content text);

    return v_quiz_id;
end;
$$;

revoke execute on function public.save_generated_quiz(jsonb, jsonb) from public, anon, authenticated;
grant execute on function public.save_generated_quiz(jsonb, jsonb) to service_role;

commit;
