-- Vector search for the Intelligence Copilot (pgvector + gte-small, 384-dim).
-- Run in the Supabase SQL Editor AFTER deploying the `embed` edge function.

create extension if not exists vector;

-- 1. embedding columns on both corpora
alter table public.crawl_pages add column if not exists embedding vector(384);
alter table public.articles    add column if not exists embedding vector(384);

-- 2. ANN indexes (cosine)
create index if not exists crawl_pages_embedding_idx
    on public.crawl_pages using hnsw (embedding vector_cosine_ops);
create index if not exists articles_embedding_idx
    on public.articles using hnsw (embedding vector_cosine_ops);

-- 3. unified semantic search across both tables, scoped to an event
create or replace function public.match_corpus(
    query_embedding vector(384),
    match_event_id  bigint default null,
    match_count     int default 8
)
returns table (
    source_table text,
    id           bigint,
    url          text,
    source       text,
    title        text,
    content      text,
    sentiment    text,
    category     text,
    similarity   double precision
)
language sql stable
as $$
    select * from (
        select 'crawl_pages' as source_table, c.id, c.url, c.source, c.title,
               c.text as content, c.sentiment, c.category,
               1 - (c.embedding <=> query_embedding) as similarity
        from public.crawl_pages c
        where c.embedding is not null
          and (match_event_id is null or c.event_id = match_event_id)
        union all
        select 'articles' as source_table, a.id, a.url, a.source, a.title,
               a.text as content, a.sentiment, a.category,
               1 - (a.embedding <=> query_embedding) as similarity
        from public.articles a
        where a.embedding is not null
          and (match_event_id is null or a.event_id = match_event_id)
    ) hits
    order by hits.similarity desc
    limit match_count;
$$;
