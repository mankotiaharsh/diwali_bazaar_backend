-- ════════════════════════════════════════════════════════════════════
--  Gift photos — run once in Supabase: Dashboard → SQL Editor → New query → Run.
--  Safe to run again (everything is "if not exists" / "on conflict").
-- ════════════════════════════════════════════════════════════════════

-- 1. A PRIVATE storage bucket for the photos.
--    Private = files are never public. The backend hands out short-lived signed links,
--    only to people who open a paid gift link. 5 MB cap per file (the backend stores ~200–600 KB JPEGs).
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('gift-photos', 'gift-photos', false, 5242880, array['image/jpeg'])
on conflict (id) do update
  set public = false,
      file_size_limit = excluded.file_size_limit,
      allowed_mime_types = excluded.allowed_mime_types;

-- No storage policies are added ON PURPOSE: with Row Level Security on storage.objects and no policies,
-- browsers (anon / authenticated keys) can't list, read, upload or delete anything in this bucket.
-- Only the backend, using the service_role key, can.

-- 2. The table that tracks each photo. (The backend also creates it on startup; this is the same shape.)
create table if not exists public.gift_photos (
  id            varchar(24)  primary key,             -- random id the browser gets back after upload
  storage_path  varchar(200) not null,                -- path inside the bucket, e.g. 2026/12/<id>.jpg
  size_bytes    integer      not null,
  width         integer      not null,
  height        integer      not null,
  thali_id      integer,                              -- set when the gift is paid; null = not used yet
  created_at    timestamptz  not null default now()
);
create index if not exists ix_gift_photos_thali_id   on public.gift_photos (thali_id);
create index if not exists ix_gift_photos_created_at on public.gift_photos (created_at);

-- Lock the table away from Supabase's public REST API (the backend connects directly and isn't affected).
alter table public.gift_photos enable row level security;
alter table public.thalis enable row level security;   -- your existing gifts table: same protection

-- ════════════════════════════════════════════════════════════════════
--  Handy queries
-- ════════════════════════════════════════════════════════════════════

-- Photos in one gift (replace the link code):
-- select p.* from gift_photos p join thalis t on t.id = p.thali_id where t.public_id = 'AbCd1234';

-- Storage used by gift photos:
-- select count(*) as photos, pg_size_pretty(sum(size_bytes)::bigint) as total from gift_photos;

-- Uploads that never became part of a paid gift (the backend deletes these after 24 hours):
-- select * from gift_photos where thali_id is null and created_at < now() - interval '24 hours';
