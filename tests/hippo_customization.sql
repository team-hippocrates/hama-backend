begin;

do $$
declare
    v_user uuid := md5('equip-test-user')::uuid;
    v_other uuid := md5('equip-test-other')::uuid;
    v_result jsonb;
begin
    insert into public.profiles values (v_user), (v_other);
    insert into public.shop_items (id, name, price, image_url, is_active, item_type, equip_slot)
    values (1, '스티커', 30, '/sticker.png', true, 'sticker', null),
           (2, '모자', 10, '/hat.png', true, 'customization', 'hat'),
           (3, '다른 모자', 0, '/hat2.png', true, 'customization', 'hat'),
           (4, '안경', 5, '/glasses.png', false, 'customization', 'glasses');
    insert into public.coin_wallets (user_id, balance) values (v_user, 45);

    assert public.purchase_shop_item(v_user, 1, 'customization') ->> 'status' = 'item_not_found';
    assert public.purchase_sticker(v_user, 2) ->> 'status' = 'item_not_found';
    assert public.purchase_shop_item(v_user, 4, 'customization') ->> 'status' = 'inactive_item';
    assert public.purchase_shop_item(v_other, 2, 'customization') ->> 'status' = 'insufficient_balance';
    assert public.equip_shop_item(v_other, 'hat', 2) ->> 'status' = 'not_owned';
    assert public.equip_shop_item(v_user, 'hat', 2) ->> 'status' = 'not_owned';

    v_result := public.purchase_shop_item(v_user, 2, 'customization');
    assert v_result ->> 'status' = 'success' and v_result ->> 'balance' = '35';
    assert public.purchase_shop_item(v_user, 2, 'customization') ->> 'status' = 'already_owned';
    assert public.equip_shop_item(v_user, 'glasses', 2) ->> 'status' = 'slot_mismatch';
    assert public.equip_shop_item(v_user, 'hat', 2) ->> 'status' = 'success';
    assert public.equip_shop_item(v_user, 'hat', 2) ->> 'status' = 'success';
    assert public.purchase_shop_item(v_user, 3, 'customization') ->> 'status' = 'success';
    assert public.equip_shop_item(v_user, 'hat', 3) ->> 'status' = 'success';
    assert (select count(*) from public.user_equipped_items where user_id = v_user) = 1;
    assert (select item_id from public.user_equipped_items where user_id = v_user and slot = 'hat') = 3;

    delete from public.user_equipped_items where user_id = v_user and slot = 'hat';
    assert not exists(select from public.user_equipped_items where user_id = v_user);
    assert (select count(*) from public.user_items where user_id = v_user) = 2;
    v_result := public.purchase_sticker(v_user, 1);
    assert v_result ->> 'status' = 'success' and v_result ->> 'balance' = '5';
    assert public.equip_shop_item(v_user, 'hat', 1) ->> 'status' = 'slot_mismatch';
    assert (select array_agg(amount order by id) from public.coin_transactions where user_id = v_user)
        = array[-10, -30];
end;
$$;

rollback;
