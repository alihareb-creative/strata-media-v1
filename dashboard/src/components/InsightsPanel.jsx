import React, { useEffect, useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { BarChart3, Globe, Tag, Star, PieChart as PieIcon } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from 'recharts';
import { supabase } from '../supabaseClient';
import { useEvents } from '../EventContext';

const CAT_COLORS = ['#ff6b35', '#4aa3ff', '#2ed573', '#9b6bff', '#ffb13b', '#ff4757', '#16c7c7', '#747d8c'];
const SENT = {
  positive: { label: 'Positive', color: '#2ed573' },
  negative: { label: 'Negative', color: '#ff4757' },
  neutral: { label: 'Neutral', color: '#747d8c' },
};

// Pure-display analytics over the crawl corpus (spider + X + Facebook), which is
// where the enriched rows live. Reads crawl_pages directly — no data changes.
export default function InsightsPanel() {
  const { currentEventId } = useEvents();
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        let query = supabase
          .from('crawl_pages')
          .select('sentiment,category,source,brands,relevance_score')
          .limit(5000);
        if (currentEventId) query = query.eq('event_id', currentEventId);
        const { data } = await query;
        if (active) setRows(Array.isArray(data) ? data : []);
      } catch {
        if (active) setRows([]);
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => { active = false; };
  }, [currentEventId]);

  const stats = useMemo(() => {
    const sent = { positive: 0, negative: 0, neutral: 0 };
    const catMap = {}, srcMap = {}, brandMap = {};
    let relSum = 0, relN = 0, enriched = 0;
    for (const r of rows) {
      const s = String(r.sentiment || '').toLowerCase();
      if (s in sent) { sent[s] += 1; enriched += 1; }
      if (r.category) catMap[r.category] = (catMap[r.category] || 0) + 1;
      if (r.source) srcMap[r.source] = (srcMap[r.source] || 0) + 1;
      (Array.isArray(r.brands) ? r.brands : []).forEach((b) => { if (b) brandMap[b] = (brandMap[b] || 0) + 1; });
      const rel = Number(r.relevance_score);
      if (!Number.isNaN(rel) && rel > 0) { relSum += rel; relN += 1; }
    }
    const sorted = (m) => Object.entries(m).map(([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value);
    const total = rows.length;
    const pct = (n) => (enriched ? Math.round((n / enriched) * 100) : 0);
    return {
      total, enriched,
      sentiment: ['positive', 'negative', 'neutral'].map((k) => ({ key: k, ...SENT[k], value: sent[k], pct: pct(sent[k]) })),
      categories: sorted(catMap),
      sources: sorted(srcMap).slice(0, 6),
      brands: sorted(brandMap).slice(0, 10),
      avgRelevance: relN ? relSum / relN : 0,
    };
  }, [rows]);

  const maxSource = stats.sources[0]?.value || 1;
  const card = { display: 'flex', flexDirection: 'column', gap: 14 };
  const head = (Icon, title, sub) => (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
      <Icon size={18} color="#ff6b35" />
      <div>
        <h4 style={{ margin: 0, fontSize: '0.95rem' }}>{title}</h4>
        {sub && <span style={{ fontSize: '0.72rem', color: 'var(--text-light)' }}>{sub}</span>}
      </div>
    </div>
  );

  if (loading) {
    return <div className="glass-card" style={{ marginTop: 20, padding: 24, color: 'var(--text-light)' }}>Loading insights…</div>;
  }
  if (!stats.total) {
    return <div className="glass-card" style={{ marginTop: 20, padding: 24, color: 'var(--text-light)' }}>No crawl data yet — run a spider/X/Facebook search to populate insights.</div>;
  }

  return (
    <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.35 }} style={{ marginTop: 20 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', marginBottom: 12 }}>
        <h3 style={{ fontSize: '1.2rem', margin: 0 }}>Corpus Insights</h3>
        <span style={{ fontSize: '0.75rem', color: 'var(--text-light)' }}>
          {stats.total.toLocaleString()} crawl items · {stats.enriched.toLocaleString()} enriched
        </span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 16 }}>
        {/* Sentiment percentages */}
        <div className="glass-card" style={card}>
          {head(PieIcon, 'Sentiment', stats.enriched ? `${stats.enriched.toLocaleString()} enriched items` : 'no enriched items yet')}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {stats.sentiment.map((s) => (
              <div key={s.key}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem', marginBottom: 4 }}>
                  <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <span style={{ width: 9, height: 9, borderRadius: '50%', background: s.color }} /> {s.label}
                  </span>
                  <strong style={{ color: s.color }}>{s.pct}% <span style={{ color: 'var(--text-light)', fontWeight: 500 }}>({s.value})</span></strong>
                </div>
                <div style={{ height: 9, borderRadius: 6, background: 'rgba(0,0,0,0.06)', overflow: 'hidden' }}>
                  <div style={{ height: '100%', width: `${s.pct}%`, borderRadius: 6, background: s.color }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Category mix */}
        <div className="glass-card" style={card}>
          {head(BarChart3, 'Category mix', `${stats.categories.length} categories`)}
          <div style={{ width: '100%', height: 200 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={stats.categories} layout="vertical" margin={{ left: 8, right: 16 }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="name" width={84} tick={{ fontSize: 12, fill: 'var(--text-light)' }} />
                <Tooltip formatter={(v) => [`${v} items`, 'count']} contentStyle={{ borderRadius: 10, border: 'none', boxShadow: '0 4px 15px rgba(0,0,0,0.1)' }} />
                <Bar dataKey="value" radius={[0, 6, 6, 0]}>
                  {stats.categories.map((_, i) => <Cell key={i} fill={CAT_COLORS[i % CAT_COLORS.length]} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Top sources */}
        <div className="glass-card" style={card}>
          {head(Globe, 'Top sources', 'where it comes from')}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {stats.sources.map((s, i) => (
              <div key={s.name}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', marginBottom: 4 }}>
                  <span style={{ color: 'var(--text-dark)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 200 }}>{s.name}</span>
                  <strong>{s.value}</strong>
                </div>
                <div style={{ height: 8, borderRadius: 6, background: 'rgba(0,0,0,0.06)', overflow: 'hidden' }}>
                  <div style={{ height: '100%', width: `${(s.value / maxSource) * 100}%`, borderRadius: 6, background: CAT_COLORS[i % CAT_COLORS.length] }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Top brands + avg relevance */}
        <div className="glass-card" style={card}>
          {head(Tag, 'Top brands', 'most mentioned')}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {stats.brands.length === 0 && <span style={{ color: 'var(--text-light)', fontSize: '0.8rem' }}>No brands tagged yet.</span>}
            {stats.brands.map((b) => (
              <span key={b.name} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '5px 10px', borderRadius: 999, fontSize: '0.78rem', background: 'rgba(255,107,53,0.1)', color: '#ff6b35' }}>
                {b.name}<strong style={{ color: 'var(--text-dark)' }}>{b.value}</strong>
              </span>
            ))}
          </div>
          <div style={{ marginTop: 'auto', display: 'flex', alignItems: 'center', gap: 12, paddingTop: 12, borderTop: '1px solid rgba(0,0,0,0.06)' }}>
            <Star size={20} color="#ffb13b" />
            <div>
              <div style={{ fontSize: '1.4rem', fontWeight: 800, lineHeight: 1 }}>{stats.avgRelevance.toFixed(1)}<span style={{ fontSize: '0.8rem', color: 'var(--text-light)', fontWeight: 500 }}>/10</span></div>
              <span style={{ fontSize: '0.72rem', color: 'var(--text-light)' }}>avg relevance score</span>
            </div>
          </div>
        </div>
      </div>
    </motion.div>
  );
}
