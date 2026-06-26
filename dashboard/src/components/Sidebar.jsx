import React from 'react';
import { LayoutDashboard, GitMerge, BarChart3, MessageSquare, Rss, Play, Newspaper, Database, Layers3, ChevronDown } from 'lucide-react';
import { NavLink, Link, useNavigate, useLocation } from 'react-router-dom';
import { useEvents } from '../EventContext';

export default function Sidebar({
  onToggleFeed,
}) {
  const navigate = useNavigate();
  const location = useLocation();
  const { events, currentEvent, currentEventId, selectEvent } = useEvents();
  const ev = (page) => (currentEventId ? `/e/${currentEventId}/${page}` : '/events');

  // Keep the current sub-page when switching events (/e/:id/<sub> -> /e/:newId/<sub>).
  const subPage = location.pathname.split('/').slice(3).join('/') || 'dashboard';

  const switchEvent = (value) => {
    if (value === '__manage') { navigate('/events'); return; }
    if (!value) { selectEvent(null); return; }
    selectEvent(value);
    navigate(`/e/${value}/${subPage}`);
  };
  const navStyle = ({ isActive }) => ({
    background: isActive ? 'white' : 'rgba(255,255,255,0.45)',
    borderColor: isActive ? 'transparent' : 'rgba(0,0,0,0.08)',
    boxShadow: isActive ? '0 6px 18px rgba(0,0,0,0.08)' : 'none',
    textDecoration: 'none',
    width: '100%',
    justifyContent: 'flex-start',
  });

  return (
    <div className="sidebar">
      <div style={{ marginBottom: '16px' }}>
        <h1 className="title">Strata</h1>
        <p className="subtitle">Media Intelligence</p>
      </div>

      <div className="event-switcher">
        <span className="event-switcher-label"><Layers3 size={12} /> Current event</span>
        <div className="event-switcher-row">
          <div className="event-switcher-select-wrap">
            <select
              className="event-switcher-select"
              value={currentEventId || ''}
              onChange={(e) => switchEvent(e.target.value)}
            >
              {!currentEvent && <option value="">Select an event…</option>}
              {events.map((ev) => (
                <option key={ev.id} value={ev.id}>{ev.name}</option>
              ))}
              <option value="__manage">＋ Manage events…</option>
            </select>
            <ChevronDown size={14} className="event-switcher-chevron" />
          </div>
        </div>
      </div>

      <nav style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginBottom: '24px' }}>
        <NavLink to={ev('dashboard')} className="btn-secondary" style={navStyle}>
          <LayoutDashboard size={18} /> Dashboard
        </NavLink>
        <NavLink to={ev('articles')} className="btn-secondary" style={navStyle}>
          <Newspaper size={18} /> Articles
        </NavLink>
        <NavLink to={ev('feeds')} className="btn-secondary" style={navStyle}>
          <Rss size={18} /> Feeds
        </NavLink>
        <NavLink to={ev('workflow')} className="btn-secondary" style={navStyle}>
          <GitMerge size={18} /> Workflow
        </NavLink>
        <NavLink to={ev('pipeline-runs')} className="btn-secondary" style={navStyle}>
          <Database size={18} /> Pipeline Runs
        </NavLink>
        <NavLink to={ev('sentiment')} className="btn-secondary" style={navStyle}>
          <BarChart3 size={18} /> Brand Sentiment
        </NavLink>
        <NavLink to={ev('intelligence')} className="btn-secondary" style={navStyle}>
          <MessageSquare size={18} /> Intelligence
        </NavLink>
      </nav>

      <Link
        to={ev('workflow')}
        className="btn-primary"
        style={{ width: '100%', textDecoration: 'none' }}
      >
        <Play size={18} />
        Run Scraper
      </Link>
    </div>
  );
}
