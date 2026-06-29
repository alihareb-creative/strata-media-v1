-- Strata Media - Supabase schema for the article analysis pipeline.
-- Run this in the Supabase SQL Editor (Dashboard -> SQL Editor -> New query).

create table if not exists public.pipeline_runs (
    id              text primary key,
    pipeline        text not null default 'scrape',
    status          text not null default 'queued',
    stage           text not null default 'queued',
    message         text,
    articles_scraped integer not null default 0,
    articles_cleaned integer not null default 0,
    articles_saved  integer not null default 0,
    crawl_pages     integer not null default 0,
    error           text,
    started_at      timestamptz default now(),
    finished_at     timestamptz,
    created_at      timestamptz default now(),
    updated_at      timestamptz default now()
);

create index if not exists pipeline_runs_created_idx on public.pipeline_runs (created_at desc);
create index if not exists pipeline_runs_status_idx on public.pipeline_runs (status);

create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists set_pipeline_runs_updated_at on public.pipeline_runs;
create trigger set_pipeline_runs_updated_at
before update on public.pipeline_runs
for each row
execute function public.set_updated_at();

alter table public.pipeline_runs enable row level security;

drop policy if exists "Public read access" on public.pipeline_runs;
create policy "Public read access"
    on public.pipeline_runs
    for select
    to anon, authenticated
    using (true);

create table if not exists public.feeds (
    id           bigint generated always as identity primary key,
    url          text not null unique,
    name         text,
    enabled      boolean not null default true,
    source_type  text not null default 'rss',
    category     text,
    created_at   timestamptz default now(),
    updated_at   timestamptz default now()
);

create index if not exists feeds_enabled_idx on public.feeds (enabled);
create index if not exists feeds_created_idx on public.feeds (created_at desc);

drop trigger if exists set_feeds_updated_at on public.feeds;
create trigger set_feeds_updated_at
before update on public.feeds
for each row
execute function public.set_updated_at();

alter table public.feeds enable row level security;

create table if not exists public.crawl_pages (
    id          bigint generated always as identity primary key,
    crawl_id    text,                 -- groups one Spider run
    url         text not null unique, -- upsert key
    source      text,
    seed        text,                 -- the seed URL the crawl started from
    title       text,
    text        text,                 -- full extracted article text (for sentiment)
    english_text text,                -- English translation; null when source is English
    words       integer,
    depth       integer,
    fetched_at  timestamptz,
    event_id    bigint,
    -- Enrichment (populated for spider-type feeds via the normal scraper;
    -- null for raw Spider-Mode crawls).
    summary         text,
    sentiment       text,
    relevance_score numeric,
    category        text,
    organizations   jsonb default '[]'::jsonb,
    entities        jsonb default '[]'::jsonb,
    topics          jsonb default '[]'::jsonb,
    key_points      jsonb default '[]'::jsonb,
    risks           jsonb default '[]'::jsonb,
    opportunities   jsonb default '[]'::jsonb,
    brands          jsonb default '[]'::jsonb,
    car_models      jsonb default '[]'::jsonb,
    created_at  timestamptz default now()
);

create index if not exists crawl_pages_crawl_idx on public.crawl_pages (crawl_id);
create index if not exists crawl_pages_source_idx on public.crawl_pages (source);
create index if not exists crawl_pages_created_idx on public.crawl_pages (created_at desc);

-- Upgrade older crawl_pages installations. CREATE TABLE IF NOT EXISTS does
-- not add columns when the table already exists.
alter table public.crawl_pages add column if not exists event_id bigint;
alter table public.crawl_pages add column if not exists summary text;
alter table public.crawl_pages add column if not exists english_text text;
alter table public.crawl_pages add column if not exists sentiment text;
alter table public.crawl_pages add column if not exists relevance_score numeric;
alter table public.crawl_pages add column if not exists category text;
alter table public.crawl_pages add column if not exists organizations jsonb default '[]'::jsonb;
alter table public.crawl_pages add column if not exists entities jsonb default '[]'::jsonb;
alter table public.crawl_pages add column if not exists topics jsonb default '[]'::jsonb;
alter table public.crawl_pages add column if not exists key_points jsonb default '[]'::jsonb;
alter table public.crawl_pages add column if not exists risks jsonb default '[]'::jsonb;
alter table public.crawl_pages add column if not exists opportunities jsonb default '[]'::jsonb;
alter table public.crawl_pages add column if not exists brands jsonb default '[]'::jsonb;
alter table public.crawl_pages add column if not exists car_models jsonb default '[]'::jsonb;

-- The dashboard and intelligence page read crawl_pages directly.
alter table public.crawl_pages enable row level security;

drop policy if exists "Public read access" on public.crawl_pages;
create policy "Public read access"
    on public.crawl_pages
    for select
    to anon, authenticated
    using (true);

create table if not exists public.articles (
    id              bigint generated always as identity primary key,
    url             text not null unique,          -- upsert key (on_conflict = url)
    source          text,
    feed            text,
    title           text,
    author          text,
    published       text,                           -- raw publish date string from the feed
    text            text,
    english_text    text,                           -- null when source is English
    fetched_at      timestamptz,
    event_id        bigint,
    summary         text,
    sentiment       text,                           -- positive | negative | neutral
    relevance_score numeric,                        -- 1..10
    category        text,                           -- review | event | recall | auction | race | tech | industry | other
    organizations   jsonb default '[]'::jsonb,
    entities        jsonb default '[]'::jsonb,
    topics          jsonb default '[]'::jsonb,
    key_points      jsonb default '[]'::jsonb,
    risks           jsonb default '[]'::jsonb,
    opportunities   jsonb default '[]'::jsonb,
    brands          jsonb default '[]'::jsonb,
    car_models      jsonb default '[]'::jsonb,
    created_at      timestamptz default now()
);

-- Upgrade older articles installations before creating dependent indexes.
alter table public.articles add column if not exists event_id bigint;
alter table public.articles add column if not exists summary text;
alter table public.articles add column if not exists english_text text;
alter table public.articles add column if not exists sentiment text;
alter table public.articles add column if not exists relevance_score numeric;
alter table public.articles add column if not exists category text;
alter table public.articles add column if not exists organizations jsonb default '[]'::jsonb;
alter table public.articles add column if not exists entities jsonb default '[]'::jsonb;
alter table public.articles add column if not exists topics jsonb default '[]'::jsonb;
alter table public.articles add column if not exists key_points jsonb default '[]'::jsonb;
alter table public.articles add column if not exists risks jsonb default '[]'::jsonb;
alter table public.articles add column if not exists opportunities jsonb default '[]'::jsonb;
alter table public.articles add column if not exists brands jsonb default '[]'::jsonb;
alter table public.articles add column if not exists car_models jsonb default '[]'::jsonb;

create index if not exists articles_published_idx on public.articles (published desc);
create index if not exists articles_sentiment_idx on public.articles (sentiment);

create index if not exists crawl_pages_event_idx on public.crawl_pages (event_id);
create index if not exists articles_event_idx on public.articles (event_id);

-- Row Level Security: the dashboard reads with the anon key; the scraper
-- writes with the service_role key (which bypasses RLS).
alter table public.articles enable row level security;

drop policy if exists "Public read access" on public.articles;
create policy "Public read access"
    on public.articles
    for select
    to anon, authenticated
    using (true);

-- Atomic, evidence-backed opinions extracted from articles and crawl pages.
-- source_row_id is polymorphic; source_table identifies the parent table.
create table if not exists public.opinion_claims (
    id              bigint generated always as identity primary key,
    claim_key       text not null unique,
    event_id        bigint,
    source_table    text not null check (source_table in ('articles', 'crawl_pages')),
    source_row_id   bigint not null,
    source_url      text,
    car_model       text,
    speaker_type    text not null default 'unknown'
                    check (speaker_type in ('enthusiast', 'owner', 'customer',
                                            'journalist', 'official', 'unknown')),
    is_promotional  boolean,
    aspect          text not null,
    theme           text not null,
    sentiment       text not null
                    check (sentiment in ('positive', 'negative', 'neutral', 'mixed')),
    claim           text not null,
    evidence        text not null,
    confidence      numeric check (confidence >= 0 and confidence <= 1),
    created_at      timestamptz not null default now()
);

create index if not exists opinion_claims_event_idx
    on public.opinion_claims (event_id);
create index if not exists opinion_claims_filters_idx
    on public.opinion_claims (event_id, sentiment, speaker_type);
create index if not exists opinion_claims_aspect_idx
    on public.opinion_claims (aspect);
create index if not exists opinion_claims_source_idx
    on public.opinion_claims (source_table, source_row_id);
alter table public.opinion_claims
    add column if not exists is_promotional boolean;

alter table public.opinion_claims enable row level security;
drop policy if exists "Public read access" on public.opinion_claims;
create policy "Public read access"
    on public.opinion_claims
    for select
    to anon, authenticated
    using (true);
