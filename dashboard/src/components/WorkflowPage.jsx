import React, { useState, useEffect, useMemo, useRef } from 'react';
import { Link } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Globe,
  AtSign,
  Share2,
  Link2,
  Plus,
  Hash,
  Search,
  ArrowRight,
  DownloadCloud,
  Sparkles,
  Database,
  CheckCircle2,
  RefreshCw,
  Clock3,
  Flag,
  ShieldCheck,
  Layers3,
  BadgeCheck,
  FileText,
  TrendingUp,
  AlertTriangle,
  History,
  X,
  Bug,
  Maximize2,
} from 'lucide-react';
import '../styles/Workflow.css';
import { useEvents } from '../EventContext';

const X_FIELDS = [
  { value: 'keyword', label: 'Keyword', icon: Search, ph: 'electric cars', payload: 'queries' },
  { value: 'hashtag', label: 'Hashtag', icon: Hash, ph: 'EV', payload: 'hashtags' },
  { value: 'account', label: 'Account', icon: AtSign, ph: 'carscoops', payload: 'accounts' },
  { value: 'link', label: 'Link', icon: Link2, ph: 'carscoops.com', payload: 'urls' },
];

const FB_FIELDS = [
  { value: 'keyword', label: 'Keyword', icon: Search, ph: 'bmw m4', payload: 'queries' },
  { value: 'hashtag', label: 'Hashtag', icon: Hash, ph: 'bmw', payload: 'hashtags' },
  { value: 'page', label: 'Page', icon: AtSign, ph: 'carscoops', payload: 'accounts' },
  { value: 'link', label: 'Link', icon: Link2, ph: 'carscoops.com', payload: 'links' },
];

function prettyStage(stage) {
  if (!stage) return 'queued';
  if (stage === 'done') return 'completed';
  return stage;
}

function statusTone(status) {
  if (status === 'success') return 'success';
  if (status === 'failed') return 'danger';
  if (status === 'running') return 'warning';
  return 'muted';
}

export default function WorkflowPage({ articles = [], isScraping = false, onRunScraper, feeds = [], sources = [] }) {
  const { currentEventId } = useEvents();
  const seedRows = (list) =>
    (list || [])
      .filter((s) => (s.platform || 'web') === 'web' && (s.url || '').trim())
      .map((s, i) => ({ id: `seed-${s.id ?? i}`, platform: 'web', type: 'link', value: s.url }));

  const [rows, setRows] = useState(() => seedRows(sources));
  const [runs, setRuns] = useState([]);
  const [runsLoading, setRunsLoading] = useState(false);
  const [runsError, setRunsError] = useState('');
  const [workflowStartedAt, setWorkflowStartedAt] = useState(null);
  const [workflowElapsed, setWorkflowElapsed] = useState(0);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [xRows, setXRows] = useState([{ id: 'x1', field: 'keyword', value: '' }]);
  const [fbRows, setFbRows] = useState([{ id: 'f1', field: 'keyword', value: '' }]);
  const [xMax, setXMax] = useState(50);
  const [xSort, setXSort] = useState('Latest');
  const [fbMax, setFbMax] = useState(50);
  const [socialRunning, setSocialRunning] = useState(false);
  const [socialError, setSocialError] = useState('');
  const [socialResult, setSocialResult] = useState(null);
  const [spiderMode, setSpiderMode] = useState(false);
  const [scraperExpanded, setScraperExpanded] = useState(false);
  const wasScrapingRef = useRef(false);
  const rowIdRef = useRef(1);

  useEffect(() => {
    setRows(seedRows(sources));
  }, [sources]);

  useEffect(() => {
    if (isScraping && !wasScrapingRef.current) {
      setWorkflowStartedAt(Date.now());
      setWorkflowElapsed(0);
    }

    if (!isScraping && wasScrapingRef.current && workflowStartedAt) {
      setWorkflowElapsed((Date.now() - workflowStartedAt) / 1000);
    }

    wasScrapingRef.current = isScraping;
  }, [isScraping, workflowStartedAt]);

  useEffect(() => {
    if (!isScraping || !workflowStartedAt) return undefined;

    const timer = setInterval(() => {
      setWorkflowElapsed((Date.now() - workflowStartedAt) / 1000);
    }, 200);

    return () => clearInterval(timer);
  }, [isScraping, workflowStartedAt]);

  useEffect(() => {
    let alive = true;
    const loadRuns = async () => {
      setRunsLoading(true);
      setRunsError('');
      try {
        const res = await fetch(`/api/pipeline-runs?limit=6${currentEventId ? `&event_id=${currentEventId}` : ''}`);
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data?.error || `Failed to load pipeline runs (${res.status})`);
        if (alive) setRuns(Array.isArray(data?.runs) ? data.runs : []);
      } catch (error) {
        if (alive) {
          setRuns([]);
          setRunsError(error?.message || 'Failed to load pipeline runs.');
        }
      } finally {
        if (alive) setRunsLoading(false);
      }
    };
    loadRuns();
    const interval = isScraping ? setInterval(loadRuns, 3000) : null;
    return () => {
      alive = false;
      if (interval) clearInterval(interval);
    };
  }, [isScraping, currentEventId]);

  const hasData = articles.length > 0;
  const workflowState = isScraping ? 'cleaning' : (hasData ? 'ready' : 'idle');

  const stats = useMemo(() => {
    const total = articles.length;
    const positive = articles.filter((a) => (a.sentiment || '').toLowerCase() === 'positive').length;
    const negative = articles.filter((a) => (a.sentiment || '').toLowerCase() === 'negative').length;
    const neutral = articles.filter((a) => (a.sentiment || '').toLowerCase() === 'neutral' || !a.sentiment).length;
    const sources = new Set(articles.map((a) => a.source).filter(Boolean)).size;
    const avg = total
      ? (articles.reduce((s, a) => s + (Number(a.relevance_score) || 0), 0) / total).toFixed(1)
      : '0.0';
    const topSources = Object.entries(
      articles.reduce((acc, a) => {
        if (!a.source) return acc;
        acc[a.source] = (acc[a.source] || 0) + 1;
        return acc;
      }, {})
    )
      .sort((a, b) => b[1] - a[1])
      .slice(0, 4)
      .map(([source, count]) => ({ source, count }));

    return { total, positive, negative, neutral, sources, avg, topSources };
  }, [articles]);

  const latestArticles = useMemo(
    () => [...articles].filter((a) => a?.title || a?.source).slice(0, 5),
    [articles]
  );

  const currentRun = runs[0] || null;
  const completedRuns = runs.slice(1);
  const pipelineStats = useMemo(() => ({
    pages: Number(currentRun?.crawl_pages) || 0,
    scraped: Number(currentRun?.articles_scraped) || 0,
    cleaned: Number(currentRun?.articles_cleaned) || 0,
    saved: Number(currentRun?.articles_saved) || 0,
  }), [currentRun]);

  const formatWhen = (value) => {
    if (!value) return 'just now';
    try {
      return new Date(value).toLocaleString();
    } catch {
      return String(value);
    }
  };

  const formatElapsed = (seconds) => {
    const total = Math.max(0, Math.floor(seconds || 0));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    return [
      hours ? String(hours).padStart(2, '0') : null,
      String(minutes).padStart(2, '0'),
      String(secs).padStart(2, '0'),
    ].filter(Boolean).join(':');
  };

  const updateRow = (id, field, value) => {
    setRows(rows.map((r) => (r.id === id ? { ...r, [field]: value } : r)));
  };

  const addSocialRow = (setter, prefix) =>
    setter((prev) => [...prev, { id: `${prefix}${(rowIdRef.current += 1)}`, field: 'keyword', value: '' }]);

  const updateSocialRow = (setter, id, patch) =>
    setter((prev) => prev.map((r) => (r.id === id ? { ...r, ...patch } : r)));

  const removeSocialRow = (setter, id) =>
    setter((prev) => (prev.length > 1 ? prev.filter((r) => r.id !== id) : prev));

  const buildPayload = (socialRows, fields) => {
    const out = {};
    socialRows.forEach((row) => {
      const value = (row.value || '').trim();
      if (!value) return;
      const key = (fields.find((f) => f.value === row.field) || fields[0]).payload;
      out[key] = out[key] ? `${out[key]},${value}` : value;
    });
    return out;
  };

  const handleRunAll = async () => {
    if (isScraping || socialRunning) return;

    // Kick off the RSS / web pipeline (handled by the parent).
    onRunScraper?.();

    const xPayload = buildPayload(xRows, X_FIELDS);
    const fbPayload = buildPayload(fbRows, FB_FIELDS);
    const hasX = Object.keys(xPayload).length > 0;
    const hasFb = Object.keys(fbPayload).length > 0;
    if (!hasX && !hasFb) return;

    setSocialRunning(true);
    setSocialError('');
    setSocialResult(null);

    const post = async (endpoint, body, platform, label) => {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data?.error) throw new Error(data?.error || `${label} failed (${res.status})`);
      return { platform, count: Number(data?.count) || 0 };
    };

    const jobs = [];
    if (hasX) {
      jobs.push(post('/api/x/search', {
        ...xPayload, max_items: Number(xMax) || 50, sort: xSort, save: true, enrich: true,
        event_id: currentEventId || null,
      }, 'x', 'X search'));
    }
    if (hasFb) {
      jobs.push(post('/api/fb/search', {
        ...fbPayload, max_items: Number(fbMax) || 50, save: true, enrich: true,
        event_id: currentEventId || null,
      }, 'fb', 'Facebook search'));
    }

    const settled = await Promise.allSettled(jobs);
    const result = {};
    const errors = [];
    settled.forEach((s) => {
      if (s.status === 'fulfilled') result[s.value.platform] = s.value.count;
      else errors.push(s.reason?.message || 'Search failed');
    });
    setSocialResult(Object.keys(result).length ? result : null);
    if (errors.length) setSocialError(errors.join(' · '));
    setSocialRunning(false);
  };

  const TERM_TO_X = { link: 'link', keyword: 'keyword', hashtag: 'hashtag', account: 'account', page: 'account' };
  const TERM_TO_FB = { link: 'link', keyword: 'keyword', hashtag: 'hashtag', account: 'page', page: 'page' };

  const handleSourceDrop = (target, raw) => {
    let src;
    try { src = JSON.parse(raw); } catch { return; }
    const value = (src.value || '').trim();
    if (!value) return;
    if (target === 'web') {
      setRows((prev) => [...prev, { id: `w${(rowIdRef.current += 1)}`, platform: 'web', type: 'link', value }]);
    } else if (target === 'x') {
      setXRows((prev) => [...prev, { id: `x${(rowIdRef.current += 1)}`, field: TERM_TO_X[src.term_type] || 'keyword', value }]);
    } else if (target === 'facebook') {
      setFbRows((prev) => [...prev, { id: `f${(rowIdRef.current += 1)}`, field: TERM_TO_FB[src.term_type] || 'keyword', value }]);
    }
  };

  const dropProps = (target) => ({
    onDragOver: (e) => { e.preventDefault(); e.currentTarget.classList.add('drop-active'); },
    onDragLeave: (e) => e.currentTarget.classList.remove('drop-active'),
    onDrop: (e) => {
      e.preventDefault();
      e.currentTarget.classList.remove('drop-active');
      handleSourceDrop(target, e.dataTransfer.getData('text/plain'));
    },
  });

  const renderSocialRow = (row, setter, fields) => {
    const current = fields.find((f) => f.value === row.field) || fields[0];
    const Icon = current.icon;
    return (
      <motion.div
        key={row.id}
        initial={{ opacity: 0, height: 0 }}
        animate={{ opacity: 1, height: 'auto' }}
        exit={{ opacity: 0, height: 0 }}
        className="get-row"
      >
        <div className="row-select-wrap">
          <span className="row-select-icon"><Icon size={15} /></span>
          <select
            className="row-select-hidden"
            value={row.field}
            onChange={(e) => updateSocialRow(setter, row.id, { field: e.target.value })}
          >
            {fields.map((f) => (
              <option key={f.value} value={f.value}>{f.label}</option>
            ))}
          </select>
        </div>

        <div className="row-input-wrapper">
          <input
            type="text"
            className="row-input"
            placeholder={current.ph}
            value={row.value}
            onChange={(e) => updateSocialRow(setter, row.id, { value: e.target.value })}
          />
        </div>

        <button
          type="button"
          className="row-remove"
          onClick={() => removeSocialRow(setter, row.id)}
          title="Remove"
          disabled={(setter === setXRows ? xRows.length : fbRows.length) <= 1}
        >
          <X size={14} />
        </button>
      </motion.div>
    );
  };

  const renderScraperSections = () => (
    <div className="scraper-sections">
      {sources.length > 0 && (
        <div className="source-palette">
          <div className="source-palette-label">Saved sources — drag into a scraper</div>
          <div className="source-palette-chips">
            {sources.map((s) => {
              const Icon = s.platform === 'x' ? AtSign : s.platform === 'facebook' ? Share2 : Globe;
              return (
                <div
                  key={s.id}
                  className={`source-chip ${s.platform || 'web'}`}
                  draggable
                  onDragStart={(e) => e.dataTransfer.setData('text/plain', JSON.stringify({
                    platform: s.platform || 'web', term_type: s.term_type || 'link', value: s.url, name: s.name,
                  }))}
                  title={`${s.term_type || 'link'} · ${s.url}`}
                >
                  <Icon size={12} />
                  <span>{s.name || s.url}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Web / RSS */}
      <div className="scraper-section" {...dropProps('web')}>
        <div className="scraper-section-head">
          <span className="scraper-tag web"><Globe size={14} /> Web / RSS</span>
          <Link to={currentEventId ? `/e/${currentEventId}/feeds` : '/feeds'} className="scraper-add">
            <Plus size={13} /> Source
          </Link>
        </div>
        <div className="scraper-rows">
          {rows.length ? (
            <AnimatePresence>
              {rows.map((row) => (
                <motion.div
                  key={row.id}
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={{ opacity: 0, height: 0 }}
                  className="get-row"
                >
                  <span className="row-lead"><Globe size={15} /></span>
                  <div className="row-input-wrapper">
                    <input
                      type="text"
                      className="row-input"
                      placeholder="Paste a feed or page URL…"
                      value={row.value}
                      onChange={(e) => updateRow(row.id, 'value', e.target.value)}
                    />
                  </div>
                </motion.div>
              ))}
            </AnimatePresence>
          ) : (
            <div className="scraper-empty">No feeds yet — add one in Feeds.</div>
          )}
        </div>
      </div>

      {/* X (Twitter) */}
      <div className="scraper-section" {...dropProps('x')}>
        <div className="scraper-section-head">
          <span className="scraper-tag x"><AtSign size={14} /> X (Twitter)</span>
          <button type="button" className="scraper-add" onClick={() => addSocialRow(setXRows, 'x')}>
            <Plus size={13} /> Term
          </button>
        </div>
        <div className="scraper-rows">
          <AnimatePresence>
            {xRows.map((row) => renderSocialRow(row, setXRows, X_FIELDS))}
          </AnimatePresence>
        </div>
        <div className="scraper-opts">
          <label>
            Max
            <input type="number" min={1} max={500} step={10} value={xMax}
                   onChange={(e) => setXMax(e.target.value)} />
          </label>
          <label>
            Sort
            <select value={xSort} onChange={(e) => setXSort(e.target.value)}>
              <option value="Latest">Latest</option>
              <option value="Top">Top</option>
            </select>
          </label>
        </div>
      </div>

      {/* Facebook */}
      <div className="scraper-section" {...dropProps('facebook')}>
        <div className="scraper-section-head">
          <span className="scraper-tag facebook"><Share2 size={14} /> Facebook</span>
          <button type="button" className="scraper-add" onClick={() => addSocialRow(setFbRows, 'f')}>
            <Plus size={13} /> Term
          </button>
        </div>
        <div className="scraper-rows">
          <AnimatePresence>
            {fbRows.map((row) => renderSocialRow(row, setFbRows, FB_FIELDS))}
          </AnimatePresence>
        </div>
        <div className="scraper-opts">
          <label>
            Max
            <input type="number" min={1} max={500} step={10} value={fbMax}
                   onChange={(e) => setFbMax(e.target.value)} />
          </label>
        </div>
      </div>
    </div>
  );

  const isRunning = isScraping || socialRunning;

  return (
    <div className={`workflow-layout${spiderMode ? ' spider-on' : ''}`}>
      <div className="bg-pattern"></div>
      {spiderMode && (
        <>
          <div className="spider-splash spider-splash-a" aria-hidden="true"></div>
          <div className="spider-splash spider-splash-b" aria-hidden="true"></div>
        </>
      )}

      <div className="workflow-shell">
        <div className="spider-bar">
          <button
            type="button"
            className={`spider-toggle${spiderMode ? ' active' : ''}`}
            onClick={() => setSpiderMode((v) => !v)}
            aria-pressed={spiderMode}
          >
            <Bug size={15} /> Spider Mode
            <span className="spider-state">{spiderMode ? 'ON' : 'OFF'}</span>
          </button>
        </div>

        <motion.div
          className="workflow-panel glass-card metrics-card"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
        >
          <div className="metrics-stopwatch">
            <div className="metrics-stopwatch-head">
              <div>
                <div className="panel-kicker"><Clock3 size={14} /> Live stopwatch</div>
                <h2>Workflow elapsed time</h2>
              </div>
              <span className={`panel-pill ${isScraping ? 'warning' : workflowStartedAt ? 'success' : 'neutral'}`}>
                {isScraping ? 'running' : workflowStartedAt ? 'stopped' : 'idle'}
              </span>
            </div>
            <div className="metrics-time">{workflowStartedAt ? formatElapsed(workflowElapsed) : '00:00'}</div>
            <div className="metrics-time-sub">
              {isScraping
                ? 'Timer is counting while the extractor runs.'
                : workflowStartedAt
                  ? `Last run started at ${formatWhen(workflowStartedAt)}.`
                  : 'Start the extractor to begin timing the workflow.'}
            </div>
          </div>

          <div className="metric-mini-grid metrics-results">
            <div className="metric-mini">
              <div className="metric-mini-top"><FileText size={15} /><span>Pages Crawled</span></div>
              <strong>{pipelineStats.pages.toLocaleString()}</strong>
            </div>
            <div className="metric-mini">
              <div className="metric-mini-top"><Layers3 size={15} /><span>Articles Scraped</span></div>
              <strong>{pipelineStats.scraped.toLocaleString()}</strong>
            </div>
            <div className="metric-mini">
              <div className="metric-mini-top"><BadgeCheck size={15} /><span>Cleaned</span></div>
              <strong>{pipelineStats.cleaned.toLocaleString()}</strong>
            </div>
            <div className="metric-mini">
              <div className="metric-mini-top"><Flag size={15} /><span>Saved</span></div>
              <strong>{pipelineStats.saved.toLocaleString()}</strong>
            </div>
          </div>
        </motion.div>

        <motion.div
          className="workflow-panel glass-card quality-card"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.05 }}
        >
          <div className="quality-metrics">
            <div className="panel-kicker"><TrendingUp size={14} /> Live article quality</div>
            <div className="quality-grid">
              <div className="quality-row sentiments">
                <div className="metric-mini">
                  <div className="metric-mini-top"><span>Positive</span></div>
                  <strong style={{ color: '#2ed573' }}>{stats.positive.toLocaleString()}</strong>
                </div>
                <div className="metric-mini">
                  <div className="metric-mini-top"><span>Negative</span></div>
                  <strong style={{ color: '#ff6b6b' }}>{stats.negative.toLocaleString()}</strong>
                </div>
                <div className="metric-mini">
                  <div className="metric-mini-top"><span>Neutral</span></div>
                  <strong style={{ color: '#9aa0aa' }}>{stats.neutral.toLocaleString()}</strong>
                </div>
              </div>
              <div className="quality-row totals">
                <div className="metric-mini">
                  <div className="metric-mini-top"><span>Unique Sources</span></div>
                  <strong style={{ color: 'var(--secondary-color)' }}>{stats.sources.toLocaleString()}</strong>
                </div>
                <div className="metric-mini">
                  <div className="metric-mini-top"><span>Avg Relevance</span></div>
                  <strong style={{ color: 'var(--primary-color)' }}>{stats.avg} / 10</strong>
                </div>
              </div>
            </div>
          </div>

          <button type="button" className="history-preview" onClick={() => setHistoryOpen(true)}>
            <div className="history-preview-head">
              <span className="history-preview-title"><History size={14} /> Run log</span>
              <span className="history-preview-cta">View all <ArrowRight size={13} /></span>
            </div>
            <div className="history-preview-body">
              {runsLoading ? (
                Array.from({ length: 2 }).map((_, i) => (
                  <div key={i} className="history-preview-row">
                    <span className="log-dot"></span>
                    <div className="history-preview-copy">
                      <span className="skeleton-line short"></span>
                      <span className="skeleton-line"></span>
                    </div>
                  </div>
                ))
              ) : runsError ? (
                <div className="history-preview-status danger">
                  <AlertTriangle size={14} /> {runsError}
                </div>
              ) : runs.length ? (
                runs.slice(0, 2).map((run) => (
                  <div key={run.id} className="history-preview-row">
                    <span className={`log-dot ${run.status || ''}`}></span>
                    <div className="history-preview-copy">
                      <span className="history-preview-row-title">{prettyStage(run.stage)}</span>
                      <span className="history-preview-row-meta">
                        {(run.status || 'queued')} · {formatWhen(run.finished_at || run.created_at)}
                      </span>
                    </div>
                  </div>
                ))
              ) : (
                <div className="history-preview-status">
                  <ShieldCheck size={14} /> No runs yet — launch the extractor.
                </div>
              )}
            </div>
          </button>
        </motion.div>

        <div className="workflow-main-grid">
          <div className="miro-board">
            <motion.div
              className="workflow-block"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
            >
              <div className="miro-badge top-right">
                <Sparkles size={14} /> Sources
              </div>

              <div className="block-header">
                <div className="block-icon get">
                  <DownloadCloud size={20} />
                </div>
                <div className="block-title">Get Data</div>
              </div>

              <div className="scraper-scroll">
                {renderScraperSections()}
              </div>

              <button
                type="button"
                className="scraper-expand"
                onClick={() => setScraperExpanded(true)}
                title="Expand sources"
              >
                <Maximize2 size={13} /> Expand sources
              </button>

              <button
                className="btn-primary"
                style={{ marginTop: '15px', opacity: isRunning ? 0.7 : 1 }}
                onClick={handleRunAll}
                disabled={isRunning}
              >
                {isRunning ? (<><RefreshCw size={16} className="spin" /> Running…</>) : 'Run Extractor'}
              </button>

              {socialError && (
                <div className="scraper-status danger">
                  <AlertTriangle size={14} /> {socialError}
                </div>
              )}
              {socialResult && !socialError && (
                <div className="scraper-status">
                  <CheckCircle2 size={14} />
                  {typeof socialResult.x === 'number' && ` X: ${socialResult.x}`}
                  {typeof socialResult.fb === 'number' && ` Facebook: ${socialResult.fb}`}
                  {' '}saved to crawl_pages.
                </div>
              )}
            </motion.div>

            <div className="workflow-arrow">
              <ArrowRight size={32} />
            </div>

            <motion.div
              className="workflow-block"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.1 }}
              style={{ opacity: workflowState === 'idle' ? 0.5 : 1 }}
            >
              <div className="miro-badge bottom-left" style={{ color: 'var(--primary-color)' }}>
                <RefreshCw size={14} /> {isScraping ? 'Pipeline Running' : 'Pipeline Active'}
              </div>

              <div className="block-header">
                <div className="block-icon clean">
                  <Sparkles size={20} />
                </div>
                <div className="block-title">Cleanup & Enrich</div>
              </div>

              <div className="cleanup-status">
                {workflowState === 'idle' && (
                  <div style={{ textAlign: 'center', color: 'var(--text-light)' }}>
                    Waiting for extraction...
                  </div>
                )}

                {(workflowState === 'cleaning' || workflowState === 'ready') && (
                  <>
                    {['Parsing raw content', 'Validating AI JSON output', 'Extracting entities, topics, and sentiment'].map((label, i) => (
                      <motion.div
                        key={label}
                        className="status-item"
                        initial={{ opacity: 0, x: -20 }}
                        animate={{ opacity: 1, x: 0 }}
                        transition={{ delay: i * 0.35 }}
                      >
                        <div className="status-spinner">
                          {workflowState === 'cleaning'
                            ? <RefreshCw size={18} className="spin" />
                            : <CheckCircle2 size={18} color="#2ed573" />}
                        </div>
                        <div className="status-text">{label}</div>
                      </motion.div>
                    ))}
                    {isScraping && (
                      <p style={{ fontSize: '0.72rem', color: 'var(--text-light)', marginTop: '10px', textAlign: 'center' }}>
                        Running on GitHub Actions - new rows land in about 3 minutes.
                      </p>
                    )}
                  </>
                )}
              </div>
            </motion.div>

            <div className="workflow-arrow">
              <ArrowRight size={32} />
            </div>

            <motion.div
              className="workflow-block"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.2 }}
              style={{ opacity: workflowState === 'idle' ? 0.5 : 1 }}
            >
              <div className="block-header">
                <div className="block-icon save">
                  <Database size={20} />
                </div>
                <div className="block-title">Save & Store</div>
              </div>

              <div className="save-summary">
                {!hasData ? (
                  <div style={{ textAlign: 'center', color: 'var(--text-light)' }}>
                    Awaiting enriched data...
                  </div>
                ) : (
                  <>
                    <div className="summary-stat">
                      <span className="summary-label">Total Rows Stored</span>
                      <span className="summary-value">{stats.total} Rows</span>
                    </div>
                    <div className="summary-stat">
                      <span className="summary-label">Positive Sentiment</span>
                      <span className="summary-value" style={{ color: '#2ed573' }}>{stats.positive} Articles</span>
                    </div>
                    <div className="summary-stat">
                      <span className="summary-label">Negative Sentiment</span>
                      <span className="summary-value" style={{ color: '#ff6b6b' }}>{stats.negative} Articles</span>
                    </div>
                    <div className="summary-stat">
                      <span className="summary-label">Neutral Sentiment</span>
                      <span className="summary-value" style={{ color: '#9aa0aa' }}>{stats.neutral} Articles</span>
                    </div>
                    <div className="summary-stat">
                      <span className="summary-label">Unique Sources</span>
                      <span className="summary-value" style={{ color: 'var(--secondary-color)' }}>{stats.sources} Found</span>
                    </div>
                    <div className="summary-stat">
                      <span className="summary-label">Average Relevance</span>
                      <span className="summary-value" style={{ color: 'var(--primary-color)' }}>{stats.avg} / 10</span>
                    </div>

                    <div className="save-btn" style={{ cursor: 'default', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px' }}>
                      <CheckCircle2 size={18} /> Synced to Supabase
                    </div>
                  </>
                )}
              </div>
            </motion.div>
          </div>
        </div>

      </div>

      <AnimatePresence>
        {historyOpen && (
          <motion.div
            className="history-overlay"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setHistoryOpen(false)}
          >
            <motion.div
              className="history-modal glass-card"
              initial={{ opacity: 0, scale: 0.96, y: 12 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.96, y: 12 }}
              transition={{ type: 'spring', stiffness: 280, damping: 26 }}
              onClick={(e) => e.stopPropagation()}
            >
              <div className="panel-header">
                <div>
                  <div className="panel-kicker"><Clock3 size={14} /> Run log</div>
                  <h2>Pipeline history</h2>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <span className={`panel-pill ${statusTone(currentRun?.status)}`}>
                    {currentRun ? currentRun.status : 'idle'}
                  </span>
                  <button type="button" className="history-close" onClick={() => setHistoryOpen(false)}>
                    <X size={18} />
                  </button>
                </div>
              </div>

              <div className="history-modal-body">
                {runsError ? (
                  <div className="panel-empty danger">
                    <AlertTriangle size={16} />
                    <span>{runsError}</span>
                  </div>
                ) : null}

                <div className="log-list">
                  {runsLoading ? (
                    Array.from({ length: 4 }).map((_, i) => (
                      <div key={i} className="log-item skeleton">
                        <div className="log-dot"></div>
                        <div className="log-copy">
                          <div className="skeleton-line short"></div>
                          <div className="skeleton-line"></div>
                        </div>
                      </div>
                    ))
                  ) : currentRun ? (
                    <>
                      <div className="log-item active">
                        <div className="log-dot"></div>
                        <div className="log-copy">
                          <div className="log-title">Current run</div>
                          <div className="log-body">{currentRun.message || 'Pipeline in progress.'}</div>
                          <div className="log-meta">
                            <span>{prettyStage(currentRun.stage)}</span>
                            <span>{currentRun.status}</span>
                            <span>{formatWhen(currentRun.created_at)}</span>
                          </div>
                        </div>
                      </div>

                      {completedRuns.map((run) => (
                        <div key={run.id} className="log-item">
                          <div className={`log-dot ${run.status || ''}`}></div>
                          <div className="log-copy">
                            <div className="log-title">{prettyStage(run.stage)}</div>
                            <div className="log-body">{run.message || 'No message'}</div>
                            <div className="log-meta">
                              <span>{run.status || 'queued'}</span>
                              <span>{formatWhen(run.finished_at || run.created_at)}</span>
                            </div>
                          </div>
                        </div>
                      ))}
                    </>
                  ) : (
                    <div className="panel-empty">
                      <ShieldCheck size={16} />
                      <span>No pipeline runs yet. Launch the extractor to generate activity.</span>
                    </div>
                  )}
                </div>

                <div className="source-mini-list">
                  <div className="mini-list-title">Top sources</div>
                  {stats.topSources.length ? (
                    stats.topSources.map((item) => (
                      <div key={item.source} className="mini-list-row">
                        <span>{item.source}</span>
                        <strong>{item.count}</strong>
                      </div>
                    ))
                  ) : (
                    <div className="mini-empty">No sources yet.</div>
                  )}
                </div>

                <div className="article-preview-list">
                  <div className="mini-list-title">Recent articles</div>
                  {latestArticles.length ? (
                    latestArticles.map((article) => (
                      <div key={article.url} className="article-preview-row">
                        <div className="article-preview-top">
                          <span className="article-preview-source">{article.source || 'Unknown source'}</span>
                          <span className={`badge ${article.sentiment?.toLowerCase() || 'neutral'}`}>
                            {article.sentiment || 'Neutral'}
                          </span>
                        </div>
                        <div className="article-preview-title">{article.title || article.url}</div>
                      </div>
                    ))
                  ) : (
                    <div className="mini-empty">No recent articles to preview.</div>
                  )}
                </div>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {scraperExpanded && (
          <motion.div
            className="history-overlay"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setScraperExpanded(false)}
          >
            <motion.div
              className="history-modal glass-card scraper-modal"
              initial={{ opacity: 0, scale: 0.96, y: 12 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.96, y: 12 }}
              transition={{ type: 'spring', stiffness: 280, damping: 26 }}
              onClick={(e) => e.stopPropagation()}
            >
              <div className="panel-header">
                <div>
                  <div className="panel-kicker"><DownloadCloud size={14} /> Get Data</div>
                  <h2>Configure sources</h2>
                </div>
                <button type="button" className="history-close" onClick={() => setScraperExpanded(false)}>
                  <X size={18} />
                </button>
              </div>

              <div className="history-modal-body">
                {renderScraperSections()}
              </div>

              <button
                className="btn-primary"
                style={{ opacity: isRunning ? 0.7 : 1 }}
                onClick={() => { setScraperExpanded(false); handleRunAll(); }}
                disabled={isRunning}
              >
                {isRunning ? (<><RefreshCw size={16} className="spin" /> Running…</>) : 'Run Extractor'}
              </button>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
