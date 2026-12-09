begin;

do $$
declare
    category_name text;
begin
    select name into category_name
    from public.quiz_categories where id = 6 for update;

    if not found then
        return;
    end if;

    if category_name is distinct from '컴퓨터 기초' then
        raise exception 'Expected category 6 to be 컴퓨터 기초';
    end if;

    -- Keep quiz IDs so existing answers, progress, and reviews remain linked.
    update public.quizzes set category_id = null where category_id = 6;
    delete from public.quiz_categories where id = 6;
end;
$$;

commit;
