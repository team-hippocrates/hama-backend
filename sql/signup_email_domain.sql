-- Install the function, then select it in Auth > Hooks > Before User Created.
begin;

create schema if not exists signup_dns;
revoke all on schema signup_dns from public, anon, authenticated, service_role;
grant usage on schema signup_dns to supabase_auth_admin;
create extension if not exists http with schema signup_dns;

create or replace function public.check_signup_email_domain(event jsonb)
returns jsonb
language plpgsql
set search_path = ''
set http.curlopt_connecttimeout_ms = '500'
set http.curlopt_timeout_ms = '1200'
as $$
declare
    email_address text := event #>> '{user,email}';
    domain_name text;
    dns_status integer;
begin
    if email_address is null or email_address = '' then
        return '{}'::jsonb;
    end if;

    domain_name := lower(split_part(email_address, '@', 2));
    if length(domain_name) > 253
        or domain_name !~ '^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$'
    then
        return jsonb_build_object('error', jsonb_build_object(
            'http_code', 400, 'message', '이메일 도메인 형식이 올바르지 않습니다.'
        ));
    end if;

    begin
        -- Send only the domain to a fixed HTTPS resolver.
        select (response.content::jsonb ->> 'Status')::integer into dns_status
        from signup_dns.http_get('https://dns.google/resolve?type=MX&name=' || domain_name) as response
        where response.status = 200;
    exception when others then
        dns_status := null;
    end;

    if dns_status = 0 then
        return '{}'::jsonb;
    elsif dns_status = 3 then
        return jsonb_build_object('error', jsonb_build_object(
            'http_code', 400, 'message', '존재하지 않는 이메일 도메인입니다.'
        ));
    end if;

    return jsonb_build_object('error', jsonb_build_object(
        'http_code', 503, 'message', '이메일 도메인을 확인하지 못했습니다. 잠시 후 다시 시도해 주세요.'
    ));
end;
$$;

revoke execute on function public.check_signup_email_domain(jsonb)
    from public, anon, authenticated, service_role;
grant execute on function public.check_signup_email_domain(jsonb)
    to supabase_auth_admin;

commit;
