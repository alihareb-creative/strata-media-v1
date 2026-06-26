-- Output of the Spark sentiment rollup. One row per (event, brand), de-noised + aggregated.
-- Run in the Supabase SQL editor.

create table if not exists public.sentiment_rollup (
    event_id      bigint references public.events(id),
    brand         text,
    mentions      integer,        -- unique (deduped) articles mentioning the brand
    avg_sentiment double precision,  -- -1..1
    positive      integer,
    negative      integer,
    neutral       integer,
    confidence    text,           -- low | medium | high (by sample size)
    updated_at    timestamptz default now(),
    primary key (event_id, brand)
);

alter table public.sentiment_rollup enable row level security;

-- Let the dashboard read it with the anon key.
drop policy if exists "Public read rollup" on public.sentiment_rollup;
create policy "Public read rollup"
    on public.sentiment_rollup for select to anon, authenticated using (true);
