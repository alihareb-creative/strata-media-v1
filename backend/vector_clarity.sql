-- Optional semantic-priority support for the dashboard Clarity view.
-- Apply in Supabase, then run: python backfill_embeddings.py

create extension if not exists vector;

alter table public.articles add column if not exists embedding vector(384);

create index if not exists articles_embedding_hnsw_idx
    on public.articles using hnsw (embedding vector_cosine_ops);

create or replace function public.match_event_articles(
    query_embedding vector(384),
    match_event_id bigint default null,
    match_count int default 8,
    min_similarity double precision default 0.58
)
returns table (
    id bigint,
    url text,
    source text,
    feed text,
    title text,
    author text,
    published text,
    text text,
    summary text,
    sentiment text,
    relevance_score numeric,
    category text,
    organizations jsonb,
    entities jsonb,
    topics jsonb,
    key_points jsonb,
    risks jsonb,
    opportunities jsonb,
    brands jsonb,
    car_models jsonb,
    created_at timestamptz,
    similarity double precision
)
language sql stable
as $$
    select
        a.id, a.url, a.source, a.feed, a.title, a.author, a.published, a.text,
        a.summary, a.sentiment, a.relevance_score, a.category, a.organizations,
        a.entities, a.topics, a.key_points, a.risks, a.opportunities, a.brands,
        a.car_models, a.created_at,
        1 - (a.embedding <=> query_embedding) as similarity
    from public.articles a
    where a.embedding is not null
      and (
        match_event_id is null
        or exists (
            select 1
            from public.article_events ae
            where ae.article_id = a.id
              and ae.event_id = match_event_id
        )
      )
      and 1 - (a.embedding <=> query_embedding) >= min_similarity
    order by a.embedding <=> query_embedding
    limit match_count;
$$;

-- Refresh PostgREST's schema cache after adding the column and RPC.
notify pgrst, 'reload schema';
