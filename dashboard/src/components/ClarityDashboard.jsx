import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle, ArrowUpRight, BarChart3, ChevronRight, Gauge, Lightbulb,
  MessageSquareText, ShieldAlert, Sparkles, X,
} from 'lucide-react';

const SENTIMENT_COLORS = {
  positive: '#2eaf68',
  negative: '#df4354',
  neutral: '#747d8c',
};

function ArticleList({ articles, emptyText }) {
  if (!articles?.length) return <div className="clarity-empty">{emptyText}</div>;
  return (
    <div className="clarity-article-list">
      {articles.map((article) => (
        <a className="clarity-article" href={article.url} target="_blank" rel="noreferrer" key={article.id || article.url}>
          <div>
            <span className={`clarity-sentiment ${article.sentiment || 'neutral'}`}>{article.sentiment || 'neutral'}</span>
            <h4>{article.title}</h4>
            <p>{article.summary || article.text || 'Open the source to read the full item.'}</p>
            <div className="clarity-article-meta">
              <span>{article.source}</span>
              {article.author && <span>{article.author}</span>}
              {article.published && <span>{new Date(article.published).toLocaleDateString()}</span>}
            </div>
          </div>
          <ArrowUpRight size={17} />
        </a>
      ))}
    </div>
  );
}

function LoadingState() {
  return (
    <section className="clarity-section" aria-label="Loading clarity analysis">
      <div className="clarity-section-head">
        <div className="clarity-skeleton clarity-skeleton-title" />
        <div className="clarity-skeleton clarity-skeleton-chip" />
      </div>
      <div className="clarity-grid">
        {[0, 1, 2].map((item) => <div className="clarity-panel clarity-skeleton-panel" key={item} />)}
      </div>
    </section>
  );
}

export default function ClarityDashboard({ eventId, eventName }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [drilldown, setDrilldown] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    const load = async () => {
      setLoading(true);
      setError('');
      try {
        const params = new URLSearchParams();
        if (eventId != null) params.set('event_id', String(eventId));
        const response = await fetch(`/api/clarity${params.toString() ? `?${params}` : ''}`, { signal: controller.signal });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || payload.error) throw new Error(payload.error || `Clarity request failed (${response.status})`);
        setData(payload);
      } catch (requestError) {
        if (requestError.name !== 'AbortError') setError(requestError.message || 'Could not load clarity analysis.');
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    };
    load();
    return () => controller.abort();
  }, [eventId]);

  const maxThemeCount = useMemo(
    () => Math.max(1, ...(data?.themes || []).map((theme) => Number(theme.count) || 0)),
    [data]
  );

  if (loading) return <LoadingState />;

  return (
    <section className="clarity-section">
      <div className="clarity-section-head">
        <div>
          <div className="clarity-heading-icon"><BarChart3 size={18} /></div>
          <div>
            <h3>Audience clarity</h3>
            <p>What people discuss, what deserves attention, and the source evidence behind it.</p>
          </div>
        </div>
        <span className="panel-chip">{eventName || 'All events'}</span>
      </div>

      {error && <div className="clarity-error"><AlertTriangle size={16} /> {error}</div>}

      {!error && (
        <div className="clarity-grid">
          <article className="clarity-panel clarity-themes-panel">
            <div className="clarity-panel-head">
              <div>
                <span className="clarity-panel-icon"><MessageSquareText size={17} /></span>
                <h4>Tag split</h4>
              </div>
              <span>{data?.scope?.article_count || 0} articles</span>
            </div>
            <p className="clarity-panel-copy">The enriched themes behind the sentiment totals. Select a row to inspect its source articles.</p>
            <div className="clarity-theme-list">
              {(data?.themes || []).slice(0, 10).map((theme) => (
                <button
                  className="clarity-theme-row"
                  type="button"
                  key={`${theme.kind}-${theme.label}`}
                  onClick={() => setDrilldown({ title: theme.label, subtitle: `${theme.count} matching articles`, articles: theme.articles })}
                >
                  <div className="clarity-theme-top">
                    <div>
                      <strong>{theme.label}</strong>
                      <span>{theme.kind}</span>
                    </div>
                    <b>{theme.count}</b>
                  </div>
                  <div className="clarity-theme-track">
                    <div style={{ width: `${Math.max(5, (theme.count / maxThemeCount) * 100)}%` }} />
                  </div>
                  <div className="clarity-theme-sentiments">
                    {Object.entries(theme.sentiments).map(([sentiment, count]) => (
                      <span key={sentiment}>
                        <i style={{ background: SENTIMENT_COLORS[sentiment] }} /> {count} {sentiment}
                      </span>
                    ))}
                  </div>
                </button>
              ))}
              {!data?.themes?.length && <div className="clarity-empty">Run enrichment to generate topics and tag splits.</div>}
            </div>
          </article>

          <article className="clarity-panel">
            <div className="clarity-panel-head">
              <div>
                <span className="clarity-panel-icon top"><Gauge size={17} /></span>
                <h4>Top articles</h4>
              </div>
              <span>Editorial priority</span>
            </div>
            <p className="clarity-panel-copy">
              Ranked by relevance, recency, depth, and enrichment quality. Engagement metrics are not available in the current ingestion data.
            </p>
            <div className="clarity-ranked-list">
              {(data?.top_articles || []).slice(0, 7).map((article, index) => (
                <button
                  type="button"
                  className="clarity-ranked-row"
                  key={article.id || article.url}
                  onClick={() => setDrilldown({ title: 'Top articles', subtitle: 'Ranked editorial reading list', articles: data.top_articles })}
                >
                  <span className="clarity-rank">{index + 1}</span>
                  <div>
                    <strong>{article.title}</strong>
                    <span>{article.source} · score {article.priority_score}</span>
                  </div>
                  <ChevronRight size={16} />
                </button>
              ))}
              {!data?.top_articles?.length && <div className="clarity-empty">No articles are available for this event yet.</div>}
            </div>
          </article>

          <article className="clarity-panel clarity-flags-panel">
            <div className="clarity-panel-head">
              <div>
                <span className="clarity-panel-icon flag"><ShieldAlert size={17} /></span>
                <h4>Suggested reads</h4>
              </div>
              <span>{data?.suggestion_basis === 'vector' ? 'Vector-assisted' : 'Signal-based'}</span>
            </div>
            <p className="clarity-panel-copy">Potential ownership regret, safety concerns, severe disappointment, and reputation risks worth reading first.</p>
            <div className="clarity-flag-list">
              {(data?.suggested_reads || []).slice(0, 7).map((article) => (
                <button
                  type="button"
                  className="clarity-flag-row"
                  key={article.id || article.url}
                  onClick={() => setDrilldown({ title: article.flag_label, subtitle: article.flag_reason, articles: [article] })}
                >
                  <span><Sparkles size={15} /></span>
                  <div>
                    <strong>{article.flag_label}</strong>
                    <p>{article.title}</p>
                    <small>{article.flag_reason}</small>
                  </div>
                  <ChevronRight size={16} />
                </button>
              ))}
              {!data?.suggested_reads?.length && (
                <div className="clarity-empty positive"><Lightbulb size={18} /> No urgent negative signals were identified.</div>
              )}
            </div>
          </article>
        </div>
      )}

      {drilldown && (
        <div className="clarity-drawer-backdrop" role="presentation" onMouseDown={() => setDrilldown(null)}>
          <aside className="clarity-drawer" role="dialog" aria-modal="true" aria-labelledby="clarity-drawer-title" onMouseDown={(event) => event.stopPropagation()}>
            <div className="clarity-drawer-head">
              <div>
                <h3 id="clarity-drawer-title">{drilldown.title}</h3>
                <p>{drilldown.subtitle}</p>
              </div>
              <button type="button" aria-label="Close article details" onClick={() => setDrilldown(null)}><X size={18} /></button>
            </div>
            <ArticleList articles={drilldown.articles} emptyText="No matching articles." />
          </aside>
        </div>
      )}
    </section>
  );
}
