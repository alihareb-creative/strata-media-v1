-- Vector search for the Intelligence Copilot
-- (pgvector + BAAI/bge-small-en-v1.5, 384-dim).
-- Every vector in these columns must be produced by that same model.

create extension if not exists vector;

-- 1. embedding columns on both corpora
alter table public.crawl_pages add column if not exists embedding vector(384);
alter table public.articles    add column if not exists embedding vector(384);
alter table public.opinion_claims add column if not exists embedding vector(384);

-- 2. ANN indexes (cosine)
create index if not exists crawl_pages_embedding_idx
    on public.crawl_pages using hnsw (embedding vector_cosine_ops);
create index if not exists articles_embedding_idx
    on public.articles using hnsw (embedding vector_cosine_ops);
create index if not exists opinion_claims_embedding_idx
    on public.opinion_claims using hnsw (embedding vector_cosine_ops);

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
               coalesce(c.english_text, c.text) as content, c.sentiment, c.category,
               1 - (c.embedding <=> query_embedding) as similarity
        from public.crawl_pages c
        where c.embedding is not null
          and (match_event_id is null or c.event_id = match_event_id)
        union all
        select 'articles' as source_table, a.id, a.url, a.source, a.title,
               coalesce(a.english_text, a.text) as content, a.sentiment, a.category,
               1 - (a.embedding <=> query_embedding) as similarity
        from public.articles a
        where a.embedding is not null
          and (match_event_id is null or a.event_id = match_event_id)
    ) hits
    order by hits.similarity desc
    limit match_count;
$$;

-- Remove the original RPC signature before installing the filter-aware one.
drop function if exists public.match_opinion_claims(
    vector, bigint, text, text, integer
);

-- Claim-level retrieval. Structured filters are applied before semantic rank.
create or replace function public.match_opinion_claims(
    query_embedding     vector(384) default null,
    match_event_id      bigint default null,
    match_sentiments    text[] default null,
    match_speaker_types text[] default null,
    match_sources       text[] default null,
    match_categories    text[] default null,
    exclude_promotional boolean default false,
    match_count         int default 200
)
returns table (
    id              bigint,
    source_table    text,
    source_row_id   bigint,
    source_url      text,
    car_model       text,
    source          text,
    category        text,
    speaker_type    text,
    is_promotional  boolean,
    aspect          text,
    theme           text,
    sentiment       text,
    claim           text,
    evidence        text,
    confidence      numeric,
    embedding       vector(384),
    similarity      double precision
)
language sql stable
as $$
    select c.id, c.source_table, c.source_row_id, c.source_url, c.car_model,
           coalesce(a.source, p.source) as source,
           coalesce(a.category, p.category) as category,
           c.speaker_type, c.is_promotional,
           c.aspect, c.theme, c.sentiment, c.claim, c.evidence,
           c.confidence, c.embedding,
           case when query_embedding is null then null
                else 1 - (c.embedding <=> query_embedding)
           end as similarity
    from public.opinion_claims c
    left join public.articles a
      on c.source_table = 'articles' and a.id = c.source_row_id
    left join public.crawl_pages p
      on c.source_table = 'crawl_pages' and p.id = c.source_row_id
    where c.embedding is not null
      and (match_event_id is null or c.event_id = match_event_id)
      and (coalesce(cardinality(match_sentiments), 0) = 0
           or c.sentiment = any(match_sentiments))
      and (coalesce(cardinality(match_speaker_types), 0) = 0
           or c.speaker_type = any(match_speaker_types))
      and (coalesce(cardinality(match_sources), 0) = 0
           or coalesce(a.source, p.source) = any(match_sources))
      and (coalesce(cardinality(match_categories), 0) = 0
           or coalesce(a.category, p.category) = any(match_categories))
      -- Unknown promotional status is excluded too; "not promotional" should
      -- never silently mean "not yet classified".
      and (not exclude_promotional or c.is_promotional = false)
    order by
      case when query_embedding is null then 0
           else c.embedding <=> query_embedding
      end,
      c.id
    limit least(greatest(match_count, 1), 5000);
$$;

-- Make the new RPC signature visible to PostgREST immediately.
notify pgrst, 'reload schema';
