begin;

alter table public.shop_items
    add column item_type text not null default 'sticker',
    add column equip_slot text,
    add constraint shop_items_type_slot_check check (
        (item_type = 'sticker' and equip_slot is null)
        or (item_type = 'customization' and equip_slot is not null
            and equip_slot in ('hat', 'glasses', 'neck', 'background'))
    ),
    add constraint shop_items_id_equip_slot_key unique (id, equip_slot);

create table public.user_equipped_items (
    user_id uuid not null,
    slot text not null,
    item_id bigint not null,
    primary key (user_id, slot),
    foreign key (user_id, item_id) references public.user_items(user_id, item_id) on delete cascade,
    foreign key (item_id, slot) references public.shop_items(id, equip_slot)
);

create index user_equipped_items_item_id_idx on public.user_equipped_items (item_id);

alter table public.user_equipped_items enable row level security;
revoke all on table public.user_equipped_items from public, anon, authenticated;
grant select, insert, update, delete on table public.user_equipped_items to service_role;

CREATE OR REPLACE FUNCTION public.purchase_shop_item(p_user_id uuid, p_item_id bigint, p_item_type text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO ''
AS $function$
DECLARE
    v_item_name VARCHAR;
    v_price INTEGER;
    v_is_active BOOLEAN;
    v_balance INTEGER;
BEGIN
    -- 1. 구매할 상품 조회 및 잠금
    SELECT name, price, is_active
    INTO v_item_name, v_price, v_is_active
    FROM public.shop_items
    WHERE id = p_item_id AND item_type = p_item_type
    FOR SHARE;

    -- 2. 상품 존재 여부 확인
    IF NOT FOUND THEN
        RETURN jsonb_build_object(
            'status', 'item_not_found'
        );
    END IF;

    -- 3. 판매 중인 상품인지 확인
    IF NOT v_is_active THEN
        RETURN jsonb_build_object(
            'status', 'inactive_item'
        );
    END IF;

    -- 4. 코인 지갑이 없다면 생성
    INSERT INTO public.coin_wallets (
        user_id,
        balance
    )
    VALUES (
        p_user_id,
        0
    )
    ON CONFLICT (user_id) DO NOTHING;

    -- 5. 코인 잔액 조회 및 행 잠금
    SELECT balance
    INTO v_balance
    FROM public.coin_wallets
    WHERE user_id = p_user_id
    FOR UPDATE;

    -- 6. 이미 보유한 상품인지 확인
    IF EXISTS (
        SELECT 1
        FROM public.user_items
        WHERE user_id = p_user_id
          AND item_id = p_item_id
    ) THEN
        RETURN jsonb_build_object(
            'status', 'already_owned'
        );
    END IF;

    -- 7. 코인 잔액 부족 여부 확인
    IF v_balance < v_price THEN
        RETURN jsonb_build_object(
            'status', 'insufficient_balance',
            'balance', v_balance,
            'required_coins', v_price
        );
    END IF;

    -- 8. 코인 잔액 차감
    UPDATE public.coin_wallets
    SET balance = balance - v_price,
        updated_at = now()
    WHERE user_id = p_user_id
    RETURNING balance INTO v_balance;

    -- 9. 코인 거래 내역 저장
    -- 무료 상품은 코인 변화량이 없으므로 생략
    IF v_price > 0 THEN
        INSERT INTO public.coin_transactions (
            user_id,
            amount,
            reason,
            reference_id
        )
        VALUES (
            p_user_id,
            -v_price,
            'shop_purchase',
            p_item_id::TEXT
        );
    END IF;

    -- 10. 사용자에게 스티커 지급
    INSERT INTO public.user_items (
        user_id,
        item_id
    )
    VALUES (
        p_user_id,
        p_item_id
    );

    -- 11. 구매 성공 결과 반환
    RETURN jsonb_build_object(
        'status', 'success',
        'item_id', p_item_id,
        'name', v_item_name,
        'spent_coins', v_price,
        'balance', v_balance,
        'is_owned', true,
        'message', CASE WHEN p_item_type = 'sticker' THEN '스티커 구매가 완료되었습니다.'
                       ELSE '아이템 구매가 완료되었습니다.' END
    );
END;
$function$;

create or replace function public.purchase_sticker(p_user_id uuid, p_item_id bigint)
returns jsonb
language sql
set search_path = ''
as $$
    select public.purchase_shop_item(p_user_id, p_item_id, 'sticker');
$$;

create or replace function public.equip_shop_item(p_user_id uuid, p_slot text, p_item_id bigint)
returns jsonb
language plpgsql
set search_path = ''
as $$
declare
    v_item public.shop_items%rowtype;
begin
    select item.* into v_item
    from public.user_items as owned
    join public.shop_items as item on item.id = owned.item_id
    where owned.user_id = p_user_id and owned.item_id = p_item_id
    for share of owned, item;

    if not found then
        return jsonb_build_object('status', 'not_owned');
    end if;
    if v_item.equip_slot is distinct from p_slot then
        return jsonb_build_object('status', 'slot_mismatch');
    end if;

    insert into public.user_equipped_items (user_id, slot, item_id)
    values (p_user_id, p_slot, p_item_id)
    on conflict (user_id, slot) do update set item_id = excluded.item_id;

    return jsonb_build_object(
        'status', 'success',
        'slot', p_slot,
        'item_id', p_item_id,
        'name', v_item.name,
        'image_url', v_item.image_url
    );
end;
$$;

revoke execute on function public.purchase_shop_item(uuid, bigint, text),
    public.purchase_sticker(uuid, bigint), public.equip_shop_item(uuid, text, bigint)
    from public, anon, authenticated;
grant execute on function public.purchase_shop_item(uuid, bigint, text),
    public.purchase_sticker(uuid, bigint), public.equip_shop_item(uuid, text, bigint)
    to service_role;

commit;
