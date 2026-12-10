begin;

alter table public.shop_items
    drop constraint shop_items_type_slot_check,
    add constraint shop_items_type_slot_check check (
        (item_type = 'sticker' and equip_slot is null)
        or (item_type = 'customization' and equip_slot is not null
            and equip_slot in ('hat', 'glasses', 'neck', 'background', 'outfit'))
    );

-- Serialize catalog edits so rerunning this SQL cannot create duplicate outfits.
lock table public.shop_items in share row exclusive mode;

do $$
declare
    product record;
    existing_count integer;
begin
    for product in
        select * from (values
            ('노란 티셔츠', 15, 'Yellow+Tee'),
            ('하늘 티셔츠', 15, 'Sky+Tee'),
            ('분홍 티셔츠', 15, 'Pink+Tee'),
            ('별 티셔츠', 20, 'Star+Tee'),
            ('화이트 셔츠', 25, 'White+Shirt'),
            ('줄무늬 셔츠', 25, 'Striped+Shirt'),
            ('니트 조끼', 30, 'Knit+Vest'),
            ('곰돌이 조끼', 35, 'Bear+Vest'),
            ('카라 티셔츠', 25, 'Polo+Shirt'),
            ('세일러복', 40, 'Sailor+Suit'),
            ('카디건 스커트', 40, 'Cardigan+Skirt'),
            ('하늘 원피스', 45, 'Sky+Dress'),
            ('꽃무늬 원피스', 45, 'Floral+Dress'),
            ('데님 멜빵', 40, 'Denim+Overalls')
        ) as outfits(name, price, image_label)
    loop
        select count(*) into existing_count
        from public.shop_items
        where name = product.name;

        if existing_count = 0 then
            insert into public.shop_items (name, price, image_url, item_type, equip_slot, is_active)
            values (product.name, product.price,
                'https://placehold.co/256x256/e8f4ff/16334d.png?text=' || product.image_label,
                'customization', 'outfit', true);
        elsif existing_count = 1 and exists (
            select 1 from public.shop_items
            where name = product.name and item_type = 'customization' and equip_slot = 'outfit'
        ) then
            update public.shop_items set price = product.price, is_active = true
            where name = product.name and (price is distinct from product.price or not is_active);
        else
            raise exception 'Unexpected catalog name collision: %', product.name;
        end if;
    end loop;
end;
$$;

commit;
