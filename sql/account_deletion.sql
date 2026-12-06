begin;

alter table public.quiz_attempts
    drop constraint quiz_attempts_user_id_quiz_id_fkey,
    add constraint quiz_attempts_user_id_quiz_id_fkey
        foreign key (user_id, quiz_id)
        references public.user_quiz_progress (user_id, quiz_id) on delete cascade;

alter table public.review_schedules
    drop constraint review_schedules_user_id_quiz_id_fkey,
    add constraint review_schedules_user_id_quiz_id_fkey
        foreign key (user_id, quiz_id)
        references public.user_quiz_progress (user_id, quiz_id) on delete cascade;

alter table public.review_attempts
    drop constraint review_attempts_review_schedule_id_fkey,
    add constraint review_attempts_review_schedule_id_fkey
        foreign key (review_schedule_id)
        references public.review_schedules (id) on delete cascade;

commit;
