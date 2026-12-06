begin;

do $$
declare
    v_user uuid := md5('notification-user')::uuid;
    v_other uuid := md5('notification-other')::uuid;
begin
    insert into public.profiles values (v_user), (v_other);
    assert public.update_notification_settings(v_user, '{"push_enabled":true,"daily_quiz_time":"10:30"}')
        = '{"push_enabled":true,"daily_quiz_time":"10:30"}'::jsonb;
    assert public.update_notification_settings(v_user, '{"review_enabled":true,"push_enabled":false}')
        = '{"push_enabled":false,"daily_quiz_time":"10:30","review_enabled":true}'::jsonb;
    assert not exists (select from public.user_notification_settings where user_id = v_other);
    delete from public.profiles where id = v_user;
    assert not exists (select from public.user_notification_settings where user_id = v_user);
end;
$$;

rollback;
