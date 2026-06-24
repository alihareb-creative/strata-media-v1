import React, { useState } from 'react';
import { motion } from 'framer-motion';
import { Search, Hash, AtSign, Link2, Loader, ExternalLink, Database } from 'lucide-react';

export default function XSearchPage() {
  const [query, setQuery] = useState('');
  const [hashtag, setHashtag] = useState('');
  const [account, setAccount] = useState('');
  const [link, setLink] = useState('');
  const [maxItems, setMaxItems] = useState(50);
  const [sort, setSort] = useState('Latest');
  const [save, setSave] = useState(true);
  const [enrich, setEnrich] = useState(true);

  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState(null); // { count, saved, tweets[] }

  const hasInput = [query, hashtag, account, link].some((v) => v.trim());

  const run = async () => {
    if (!hasInput || running) return;
    setRunning(true);
    setError('');
    setResult(null);
    try {
      const res = await fetch('/api/x/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          queries: query,
          hashtags: hashtag,
          accounts: account,
          urls: link,
          max_items: Number(maxItems) || 50,
          sort,
          save,
          enrich,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data?.error) throw new Error(data?.error || `Request failed (${res.status})`);
      setResult(data);
    } catch (e) {
      setError(e.message || 'X search failed');
    } finally {
      setRunning(false);
    }
  };

  const fieldRow = (Icon, label, value, setValue, placeholder) => (
    <div className="spider-field" style={{ flex: 1, minWidth: 200 }}>
      <label style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        <Icon size={14} /> {label}
      </label>
      <input
        className="feed-input"
        value={value}
        placeholder={placeholder}
        disabled={running}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => e.key === 'Enter' && run()}
      />
    </div>
  );

  return (
    <div style={{ minHeight: '100vh', padding: '32px 28px 40px' }}>
      <div style={{ maxWidth: 1100, margin: '0 auto' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 8 }}>
          <Search size={26} color="#1d9bf0" />
          <h1 style={{ fontSize: '1.9rem', fontWeight: 800, margin: 0 }}>X Search</h1>
        </div>
        <p style={{ color: 'var(--text-light)', marginBottom: 24 }}>
          Search X (Twitter) by keyword, hashtag, account, or link. Matches are
          saved to <code>crawl_pages</code> for Spark. Mix any fields — each runs
          as its own search.
        </p>

        <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
            {fieldRow(Search, 'Keyword', query, setQuery, 'electric cars')}
            {fieldRow(Hash, 'Hashtag', hashtag, setHashtag, 'EV')}
            {fieldRow(AtSign, 'Account', account, setAccount, 'carscoops')}
            {fieldRow(Link2, 'Link', link, setLink, 'carscoops.com')}
          </div>

          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div className="spider-field" style={{ width: 130 }}>
              <label>Max tweets</label>
              <input className="feed-input" type="number" min={1} max={500} step={10}
                     value={maxItems} disabled={running}
                     onChange={(e) => setMaxItems(e.target.value)} />
            </div>
            <div className="spider-field" style={{ width: 130 }}>
              <label>Sort</label>
              <select className="filter-select" value={sort} disabled={running}
                      onChange={(e) => setSort(e.target.value)}>
                <option value="Latest">Latest</option>
                <option value="Top">Top</option>
              </select>
            </div>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.85rem', color: 'var(--text-dark)', paddingBottom: 10 }}>
              <input type="checkbox" checked={save} disabled={running}
                     onChange={(e) => setSave(e.target.checked)} />
              Save to crawl_pages
            </label>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.85rem', color: 'var(--text-dark)', paddingBottom: 10 }}>
              <input type="checkbox" checked={enrich} disabled={running}
                     onChange={(e) => setEnrich(e.target.checked)} />
              Enrich with AI
            </label>
            <button className="btn-primary" onClick={run} disabled={!hasInput || running}
                    style={{ marginLeft: 'auto', minWidth: 150, opacity: !hasInput ? 0.6 : 1 }}>
              {running ? <><Loader size={18} className="spin" /> Searching…</> : <><Search size={18} /> Search X</>}
            </button>
          </div>

          {running && (
            <div style={{ fontSize: '0.82rem', color: 'var(--text-light)' }}>
              Running the scraper{enrich ? ' + AI enrichment' : ''} — this takes
              {enrich ? ' ~1–2 min' : ' ~30–60s'} for a typical run. Hang tight.
            </div>
          )}
          {error && <div className="spider-error">{error}</div>}
        </div>

        {result && (
          <div style={{ marginTop: 20 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12, color: '#2ed573', fontSize: '0.9rem' }}>
              <Database size={16} />
              Found {result.count} tweet{result.count === 1 ? '' : 's'}
              {result.saved ? ` — saved to crawl_pages.` : ` (not saved).`}
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {(result.tweets || []).map((t, i) => (
                <motion.div
                  key={t.url}
                  initial={{ opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: Math.min(i * 0.02, 0.4) }}
                  className="glass-card"
                  style={{ padding: '12px 16px' }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, marginBottom: 4, alignItems: 'center' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <strong style={{ fontSize: '0.85rem', color: '#1d9bf0' }}>{t.source}</strong>
                      {t.sentiment && (
                        <span className={`badge ${String(t.sentiment).toLowerCase()}`}>{t.sentiment}</span>
                      )}
                      {t.category && <span className="badge category">{t.category}</span>}
                    </div>
                    <a href={t.url} target="_blank" rel="noopener noreferrer" style={{ color: 'var(--text-light)', display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.78rem' }}>
                      open <ExternalLink size={12} />
                    </a>
                  </div>
                  <div style={{ fontSize: '0.9rem', color: 'var(--text-dark)', whiteSpace: 'pre-wrap' }}>{t.text}</div>
                </motion.div>
              ))}
            </div>

            {result.count > (result.tweets || []).length && (
              <div style={{ textAlign: 'center', marginTop: 14, color: 'var(--text-light)', fontSize: '0.8rem' }}>
                Showing {(result.tweets || []).length} of {result.count} — the rest are in crawl_pages.
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
