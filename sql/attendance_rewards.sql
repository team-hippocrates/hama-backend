-- Record the attendance reward rules already applied in Supabase.
begin;

alter table public.coin_transactions
    drop constraint coin_transactions_reason_check,
    add constraint coin_transactions_reason_check
        CHECK (((reason)::text = ANY ((ARRAY['quiz_correct'::character varying, 'attendance'::character varying, 'attendance_7_days'::character varying, 'attendance_30_days'::character varying, 'review_correct'::character varying, 'shop_purchase'::character varying])::text[])));

CREATE OR REPLACE FUNCTION public.grant_coins(p_user_id uuid, p_reason character varying, p_reference_id text)
 RETURNS integer
 LANGUAGE plpgsql
 SET search_path TO ''
AS $function$
DECLARE
    v_amount INTEGER;
    v_transaction_id BIGINT;
BEGIN
    -- 1. 지급 사유에 따른 코인 결정
    CASE p_reason
        WHEN 'quiz_correct' THEN
            v_amount := 1;
        WHEN 'attendance' THEN
            v_amount := 2;
        WHEN 'attendance_7_days' THEN
            v_amount := 5;
        WHEN 'attendance_30_days' THEN
            v_amount := 10;
        WHEN 'review_correct' THEN
            v_amount := 1;
        ELSE
            RAISE EXCEPTION '지원하지 않는 코인 지급 사유입니다.';
    END CASE;

    -- 2. 코인 지갑 생성
    INSERT INTO public.coin_wallets (
        user_id,
        balance
    )
    VALUES (p_user_id, 0)
    ON CONFLICT (user_id) DO NOTHING;

    -- 3. 코인 거래 내역 저장
    INSERT INTO public.coin_transactions (
        user_id,
        amount,
        reason,
        reference_id
    )
    VALUES (
        p_user_id,
        v_amount,
        p_reason,
        p_reference_id
    )
    ON CONFLICT (
        user_id,
        reason,
        reference_id
    )
    DO NOTHING
    RETURNING id INTO v_transaction_id;

    -- 4. 중복 지급 방지
    IF v_transaction_id IS NULL THEN
        RETURN 0;
    END IF;

    -- 5. 코인 잔액 증가
    UPDATE public.coin_wallets
    SET
        balance = balance + v_amount,
        updated_at = NOW()
    WHERE user_id = p_user_id;

    -- 6. 지급한 코인 반환
    RETURN v_amount;
END;
$function$;

revoke execute on function public.grant_coins(uuid, varchar, text) from public, anon, authenticated;
grant execute on function public.grant_coins(uuid, varchar, text) to service_role;

create or replace function public.get_consecutive_attendance_days(
    p_user_id uuid,
    p_attendance_date date
)
returns integer
language sql
stable
set search_path = ''
as $$
    -- The first missing date ends the streak, capped at 31 days.
    select coalesce(min(days.day_offset) filter (where a.attendance_date is null), 31)
    from pg_catalog.generate_series(0, 30) as days(day_offset)
    left join public.attendance as a
        on a.user_id = p_user_id
        and a.attendance_date = p_attendance_date - days.day_offset;
$$;

create or replace function public.complete_quiz(
    p_user_id uuid,
    p_quiz_id bigint
)
returns jsonb
language plpgsql
set search_path = ''
as $$
declare
    v_first_correct_at timestamptz;
    v_attendance_date date;
    v_first_attendance boolean;
    v_consecutive_days integer;
    v_quiz_reward integer;
    v_attendance_reward integer;
    v_streak_reward integer := 0;
begin
    -- Serialize submissions for the same user before determining the KST date.
    perform pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtextextended('complete_quiz:' || p_user_id::text, 0)
    );

    v_first_correct_at := pg_catalog.clock_timestamp();
    v_attendance_date := (v_first_correct_at at time zone 'Asia/Seoul')::date;

    update public.user_quiz_progress
    set status = 'completed', first_correct_at = v_first_correct_at
    where user_id = p_user_id and quiz_id = p_quiz_id and status = 'in_progress';

    if not found then
        return null;
    end if;

    insert into public.attendance (user_id, attendance_date)
    values (p_user_id, v_attendance_date)
    on conflict (user_id, attendance_date) do nothing;

    v_first_attendance := found;

    insert into public.review_schedules (user_id, quiz_id, review_day, due_date)
    select p_user_id, p_quiz_id, schedule.review_day, v_attendance_date + schedule.review_day
    from pg_catalog.unnest(array[0, 3, 7, 14, 30]) as schedule(review_day)
    on conflict (user_id, quiz_id, review_day) do nothing;

    v_quiz_reward := public.grant_coins(p_user_id, 'quiz_correct', p_quiz_id::text);
    v_attendance_reward := public.grant_coins(p_user_id, 'attendance', to_char(v_attendance_date, 'YYYY-MM-DD'));

    if v_first_attendance then
        v_consecutive_days := public.get_consecutive_attendance_days(p_user_id, v_attendance_date);
        if v_consecutive_days = 7 then
            v_streak_reward := public.grant_coins(p_user_id, 'attendance_7_days', to_char(v_attendance_date, 'YYYY-MM-DD'));
        elsif v_consecutive_days = 30 then
            v_streak_reward := public.grant_coins(p_user_id, 'attendance_30_days', to_char(v_attendance_date, 'YYYY-MM-DD'));
        end if;
    end if;

    return pg_catalog.jsonb_build_object(
        'quiz_reward', v_quiz_reward,
        'attendance_reward', v_attendance_reward,
        'streak_reward', v_streak_reward
    );
end;
$$;

revoke execute on function public.get_consecutive_attendance_days(uuid, date) from public, anon, authenticated;
revoke execute on function public.complete_quiz(uuid, bigint) from public, anon, authenticated;
grant execute on function public.get_consecutive_attendance_days(uuid, date) to service_role;
grant execute on function public.complete_quiz(uuid, bigint) to service_role;

commit;
