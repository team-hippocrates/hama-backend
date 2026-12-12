begin;

-- The sign-up form uses this boolean before the user has an Auth session.
create or replace function public.email_exists(p_email text)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
    select exists (
        select 1
        from auth.users as account
        where account.deleted_at is null
          and account.is_sso_user is false
          and lower(account.email) = lower(btrim(p_email))
    );
$$;

revoke execute on function public.email_exists(text)
    from public, anon, authenticated, service_role;
grant execute on function public.email_exists(text) to anon;

commit;
