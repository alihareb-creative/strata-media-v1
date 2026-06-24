import React, { useEffect, useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { BarChart3, Globe, Tag, Star } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from 'recharts';

const CAT_COLORS = ['#ff6b35', '#4aa3ff', '#2ed573', '#9b6bff', '#ffb13b', '#ff4757', '#16c7c7', '#747d8c'];

// Pure-display analytics: reads the latest articles and derives breakdowns.
// No pipeline or data changes — just another view of what's already stored.
export default function InsightsPanel() {
  const [articles, setArticles] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await fetch('/api/articles?limit=200&sort=published.desc');
        const data = await res.json();
        if (active) setArticles(Array.isArray(data?.articles) ? data.articles : []);
      } catch {
        if (active) setArticles([]);
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => { active = false; };
  }, []);

  const { categories, sources, brands, avgRelevance, sample } = useMemo(() => {
    const catMap = {}, srcMap = {}, brandMap = {};
    let relSum = 0, relN = 0;
    for (const a of articles) {
      catMap[a.category || 'other'] = (catMap[a.category || 'other'] || 0) + 1;
      srcMap[a.source || 'unknown'] = (srcMap[a.source || 'unknown'] || 0) + 1;
      (a.brands || []).forEach((b) => { if (b) brandMap[b] = (brandMap[b] || 0) + 1; });
      const r = Number(a.relevance_score);
      if (!Number.isNaN(r) && r > 0) { relSum += r; relN += 1; }
    }
    const sorted = (m) => Object.entries(m).map(([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value);
    return {
      categories: sorted(catMap),
      sources: sorted(srcMap).slice(0, 6),
      brands: sorted(brandMap).slice(0, 10),
      avgRelevance: relN ? relSum / relN : 0,
      sample: articles.length,
    };
  }, [articles]);

  const maxSource = sources[0]?.value || 1;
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
    return (
      <div className="glass-card" style={{ marginTop: 20, padding: 24, color: 'var(--text-light)' }}>
        Loading insights…
      </div>
    );
  }

  if (!sample) {
    return (
      <div className="glass-card" style={{ marginTop: 20, padding: 24, color: 'var(--text-light)' }}>
        No articles yet — run the scraper to populate insights.
      </div>
    );
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: 0.35 }}
      style={{ marginTop: 20 }}
    >
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', marginBottom: 12 }}>
        <h3 style={{ fontSize: '1.2rem', margin: 0 }}>Insights</h3>
        <span style={{ fontSize: '0.75rem', color: 'var(--text-light)' }}>based on the latest {sample} articles</span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 16 }}>
        {/* Category distribution */}
        <div className="glass-card" style={card}>
          {head(BarChart3, 'Category mix', `${categories.length} categories`)}
          <div style={{ width: '100%', height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={categories} layout="vertical" margin={{ left: 8, right: 16 }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="name" width={84} tick={{ fontSize: 12, fill: 'var(--text-light)' }} />
                <Tooltip
                  formatter={(v) => [`${v} articles`, 'count']}
                  contentStyle={{ borderRadius: 10, border: 'none', boxShadow: '0 4px 15px rgba(0,0,0,0.1)' }}
                />
                <Bar dataKey="value" radius={[0, 6, 6, 0]}>
                  {categories.map((_, i) => <Cell key={i} fill={CAT_COLORS[i % CAT_COLORS.length]} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Top sources */}
        <div className="glass-card" style={card}>
          {head(Globe, 'Top sources', 'where coverage comes from')}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {sources.map((s, i) => (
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
            {brands.length === 0 && <span style={{ color: 'var(--text-light)', fontSize: '0.8rem' }}>No brands tagged yet.</span>}
            {brands.map((b) => (
              <span key={b.name} style={{
                display: 'inline-flex', alignItems: 'center', gap: 6,
                padding: '5px 10px', borderRadius: 999, fontSize: '0.78rem',
                background: 'rgba(255,107,53,0.1)', color: '#ff6b35',
              }}>
                {b.name}<strong style={{ color: 'var(--text-dark)' }}>{b.value}</strong>
              </span>
            ))}
          </div>

          <div style={{ marginTop: 'auto', display: 'flex', alignItems: 'center', gap: 12, paddingTop: 12, borderTop: '1px solid rgba(0,0,0,0.06)' }}>
            <Star size={20} color="#ffb13b" />
            <div>
              <div style={{ fontSize: '1.4rem', fontWeight: 800, lineHeight: 1 }}>{avgRelevance.toFixed(1)}<span style={{ fontSize: '0.8rem', color: 'var(--text-light)', fontWeight: 500 }}>/10</span></div>
              <span style={{ fontSize: '0.72rem', color: 'var(--text-light)' }}>avg relevance score</span>
            </div>
          </div>
        </div>
      </div>
    </motion.div>
  );
}
