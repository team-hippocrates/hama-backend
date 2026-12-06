// Run from the repository root with NODE_PATH pointing to @electric-sql/pglite.
const { PGlite } = require('@electric-sql/pglite');
const { readFileSync } = require('node:fs');

async function run() {
  const db = new PGlite();
  try {
    await db.exec(`
      create schema auth;
      create table auth.users (id uuid primary key);
      create table auth.sessions (user_id uuid references auth.users on delete cascade);
      create table profiles (id uuid primary key references auth.users on delete cascade);
      create table quizzes (id bigint primary key);
      create table shop_items (id bigint primary key);
      create table user_quiz_progress (
        user_id uuid references profiles on delete cascade, quiz_id bigint references quizzes,
        primary key (user_id, quiz_id)
      );
      create table quiz_attempts (
        user_id uuid, quiz_id bigint,
        foreign key (user_id, quiz_id) references user_quiz_progress(user_id, quiz_id)
      );
      create table review_schedules (
        id bigint primary key, user_id uuid, quiz_id bigint,
        foreign key (user_id, quiz_id) references user_quiz_progress(user_id, quiz_id)
      );
      create table review_attempts (review_schedule_id bigint references review_schedules(id));
      create table attendance (user_id uuid references profiles on delete cascade);
      create table coin_wallets (user_id uuid references profiles on delete cascade);
      create table coin_transactions (user_id uuid references profiles on delete cascade);
      create table user_items (
        user_id uuid references profiles on delete cascade, item_id bigint references shop_items,
        primary key (user_id, item_id)
      );
      create table user_equipped_items (
        user_id uuid, item_id bigint,
        foreign key (user_id, item_id) references user_items(user_id, item_id) on delete cascade
      );
      create table user_notification_settings (user_id uuid references profiles on delete cascade);
    `);
    await db.exec(readFileSync('sql/account_deletion.sql', 'utf8'));
    await db.exec(`
      do $$
      declare
        v_deleted uuid := md5('deleted-user')::uuid;
        v_other uuid := md5('surviving-user')::uuid;
        v_remaining uuid[];
        v_table text;
      begin
        insert into auth.users values (v_deleted), (v_other);
        insert into auth.sessions values (v_deleted), (v_other);
        insert into profiles values (v_deleted), (v_other);
        insert into quizzes values (1);
        insert into shop_items values (1);
        insert into user_quiz_progress values (v_deleted, 1), (v_other, 1);
        insert into quiz_attempts values (v_deleted, 1), (v_other, 1);
        insert into review_schedules values (1, v_deleted, 1), (2, v_other, 1);
        insert into review_attempts values (1), (2);
        insert into user_items values (v_deleted, 1), (v_other, 1);
        insert into user_equipped_items values (v_deleted, 1), (v_other, 1);
        insert into attendance values (v_deleted), (v_other);
        insert into coin_wallets values (v_deleted), (v_other);
        insert into coin_transactions values (v_deleted), (v_other);
        insert into user_notification_settings values (v_deleted), (v_other);

        delete from auth.users where id = v_deleted;

        assert (select array_agg(id) from auth.users) = array[v_other];
        assert (select array_agg(id) from profiles) = array[v_other];
        foreach v_table in array array[
          'auth.sessions', 'public.user_quiz_progress', 'public.quiz_attempts',
          'public.review_schedules', 'public.attendance', 'public.coin_wallets',
          'public.coin_transactions', 'public.user_items', 'public.user_equipped_items',
          'public.user_notification_settings'
        ] loop
          execute 'select array_agg(user_id) from ' || v_table into v_remaining;
          assert v_remaining = array[v_other], v_table;
        end loop;
        assert (select array_agg(review_schedule_id) from review_attempts) = array[2::bigint];
        assert (select count(*) from quizzes) = 1;
        assert (select count(*) from shop_items) = 1;
      end;
      $$;
    `);
    console.log('PostgreSQL: sessions and all personal data deleted; other user and shared catalog preserved');
  } finally {
    await db.close();
  }
}

run().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
