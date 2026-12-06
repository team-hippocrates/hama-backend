begin;

create table public.user_notification_settings (
    user_id uuid primary key references public.profiles(id) on delete cascade,
    settings jsonb not null check (jsonb_typeof(settings) = 'object')
);

alter table public.user_notification_settings enable row level security;
revoke all on table public.user_notification_settings from public, anon, authenticated;
grant select, insert, update on table public.user_notification_settings to service_role;

create or replace function public.update_notification_settings(p_user_id uuid, p_changes jsonb)
returns jsonb
language sql
set search_path = ''
as $$
    insert into public.user_notification_settings as current_settings (user_id, settings)
    values (p_user_id, p_changes)
    on conflict (user_id) do update
    set settings = current_settings.settings || excluded.settings
    returning settings;
$$;

revoke execute on function public.update_notification_settings(uuid, jsonb)
    from public, anon, authenticated;
grant execute on function public.update_notification_settings(uuid, jsonb) to service_role;

commit;
