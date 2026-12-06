// Run from the repository root.
// Install @electric-sql/pglite into a temporary directory and point NODE_PATH to its node_modules.
const { PGlite } = require('@electric-sql/pglite');
const { readFileSync } = require('node:fs');

async function run() {
  const db = new PGlite();
  await db.exec(`
create role anon; create role authenticated; create role service_role bypassrls;
create table profiles (id uuid primary key);
create table quiz_categories (id bigint primary key, name varchar not null);
create table quizzes (
  id bigint primary key, category_id bigint references quiz_categories, type varchar,
  question text, difficulty varchar, verification_status varchar
);
create table quiz_options (quiz_id bigint references quizzes, option_key varchar, content text);
create table user_quiz_progress (
  user_id uuid references profiles, quiz_id bigint references quizzes, status text,
  first_correct_at timestamptz, primary key(user_id, quiz_id),
  check ((status = 'in_progress' and first_correct_at is null) or
         (status = 'completed' and first_correct_at is not null))
);
create table attendance (
  user_id uuid references profiles, attendance_date date, unique(user_id, attendance_date)
);
create table review_schedules (
  id bigint generated always as identity primary key,
  user_id uuid, quiz_id bigint, review_day smallint, due_date date, completed_at timestamptz,
  foreign key(user_id, quiz_id) references user_quiz_progress,
  unique(user_id, quiz_id, review_day), check(review_day in (0, 3, 7, 14, 30))
);
create table review_attempts (
  id bigint generated always as identity primary key, review_schedule_id bigint references review_schedules,
  selected_answer varchar not null, is_correct boolean not null, submitted_at timestamptz not null
);
create table shop_items (
  id bigint primary key, name varchar not null, price int not null check (price >= 0),
  image_url text not null, is_active boolean not null default true
);
create table user_items (
  user_id uuid references profiles on delete cascade, item_id bigint references shop_items,
  purchased_at timestamptz not null default now(), primary key(user_id, item_id)
);
create table coin_wallets (user_id uuid primary key references profiles, balance int, updated_at timestamptz);
create table coin_transactions (
  id bigint generated always as identity primary key, user_id uuid references profiles, amount int,
  reason varchar, reference_id text, unique(user_id, reason, reference_id),
  constraint coin_transactions_reason_check check(reason in ('quiz_correct', 'attendance', 'review_correct', 'shop_purchase'))
);
grant select, insert, update, delete on all tables in schema public to service_role;
grant usage on all sequences in schema public to service_role;
create temp table attendance_test_cases as
select md5(seed::text)::uuid as user_id, 2 * n - 1 as first_quiz, 2 * n as second_quiz,
seed as seed_days, expected from (values (0,3,1),(6,8,2),(13,3,3),(20,3,4),(29,13,5),(30,3,6),(59,3,7),(-1,3,8))
as cases(seed, expected, n);
insert into profiles select user_id from attendance_test_cases;
insert into quizzes select first_quiz from attendance_test_cases union all select second_quiz from attendance_test_cases;
insert into user_quiz_progress (user_id, quiz_id, status)
select user_id, first_quiz, 'in_progress' from attendance_test_cases
union all select user_id, second_quiz, 'in_progress' from attendance_test_cases;
grant select on attendance_test_cases to service_role;
`);
  await db.exec(readFileSync('sql/attendance_rewards.sql', 'utf8'));
  await db.exec(readFileSync('sql/attendance_rewards.sql', 'utf8'));
  await db.exec(readFileSync('sql/review_schedule_reset.sql', 'utf8'));
  await db.exec(readFileSync('sql/quiz_api_metadata.sql', 'utf8'));
  await db.exec(readFileSync('sql/incorrect_quiz_history.sql', 'utf8'));
  await db.exec(readFileSync('sql/hippo_customization.sql', 'utf8'));
  await db.exec(readFileSync('sql/notification_settings.sql', 'utf8'));
  await db.exec('set role service_role');
  await db.exec(readFileSync('tests/attendance_rewards.sql', 'utf8'));
  await db.exec(readFileSync('tests/review_schedule_reset.sql', 'utf8'));
  await db.exec(readFileSync('tests/quiz_api_metadata.sql', 'utf8'));
  await db.exec(readFileSync('tests/incorrect_quiz_history.sql', 'utf8'));
  await db.exec(readFileSync('tests/hippo_customization.sql', 'utf8'));
  await db.exec(readFileSync('tests/notification_settings.sql', 'utf8'));
  console.log('PostgreSQL: notification settings atomic merge and owner isolation passed');
  console.log('PostgreSQL: sticker compatibility, purchase ledger, item ownership and slot replacement passed');
  console.log('PostgreSQL: attempt history, wrong-note pagination, review date and rollback passed');
  console.log('PostgreSQL: quiz filters, metadata, active quiz and due reviews passed');
  console.log('PostgreSQL: review dates, preserved attempts, stage eligibility and coin deduplication passed');
  await db.exec(`
reset role;
do \$\$
begin
  assert not has_function_privilege('anon', 'public.complete_quiz(uuid,bigint)', 'EXECUTE');
  assert not has_function_privilege('authenticated', 'public.complete_quiz(uuid,bigint)', 'EXECUTE');
end;
\$\$;
alter table coin_transactions add constraint fail_streak check(reason <> 'attendance_7_days');
do \$\$
declare
  v_user uuid := md5('6')::uuid;
  v_quiz bigint := 3;
  v_today date := (clock_timestamp() at time zone 'Asia/Seoul')::date;
begin
  insert into attendance select v_user, v_today - n from generate_series(1,6) as n;
  begin
    perform complete_quiz(v_user, v_quiz);
    raise exception 'Expected constraint violation';
  exception when check_violation then
    null;
  end;
  assert (select status from user_quiz_progress where user_id=v_user and quiz_id=v_quiz) = 'in_progress';
  assert not exists(select from attendance where user_id=v_user and attendance_date=v_today);
  assert not exists(select from review_schedules where user_id=v_user);
  assert not exists(select from coin_wallets where user_id=v_user);
  assert not exists(select from coin_transactions where user_id=v_user);
end;
\$\$;
`);
  console.log('PostgreSQL: 8 reward scenarios, duplicate guards, balance, ledger, review dates, grants and rollback passed');
  await db.close();
}

run().catch((error) => {
  console.error(error.message);
  process.exit(1);
});
