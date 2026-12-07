begin;

do $$
declare
    v_legacy_name text;
    v_canonical_name text;
begin
    select name into v_canonical_name
    from public.quiz_categories where id = 9 for update;

    if v_canonical_name is distinct from '일반상식' then
        raise exception 'Expected category 9 to be 일반상식';
    end if;

    select name into v_legacy_name
    from public.quiz_categories where id = 5 for update;

    if not found then
        return;
    end if;
    if v_legacy_name is distinct from '일반 상식' then
        raise exception 'Expected category 5 to be 일반 상식';
    end if;

    update public.quizzes set category_id = 9 where category_id = 5;
    delete from public.quiz_categories where id = 5;
end;
$$;

commit;
