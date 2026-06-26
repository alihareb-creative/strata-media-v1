import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, Navigate, Outlet, Route, Routes, useLocation, useParams } from 'react-router-dom';
import Sidebar from './components/Sidebar';
import StatsOverview from './components/StatsOverview';
import InsightsPanel from './components/InsightsPanel';
import FeedsPage from './components/FeedsPage';
import IntelligencePage from './components/IntelligencePage';
import WorkflowPage from './components/WorkflowPage';
import PipelineRunsPage from './components/PipelineRunsPage';
import BrandSentimentPage from './components/BrandSentimentPage';
import EventsManagerPage from './components/EventsManagerPage';
import CreateEventWizard from './components/CreateEventWizard';
import ArticlesPage from './components/ArticlesPage';
import { RefreshCw, MessageSquare, GitMerge, Rss, Newspaper } from 'lucide-react';
import { motion } from 'framer-motion';
import { supabase } from './supabaseClient';
import { useEvents } from './EventContext';

function RouteShell({ children, backTo, backLabel, backStyle }) {
  return (
    <div style={{ position: 'relative' }}>
      <div style={{ position: 'absolute', top: '20px', left: '20px', zIndex: 1000 }}>
        <Link to={backTo} className="btn-secondary" style={{ ...backStyle, textDecoration: 'none' }}>
          {backLabel}
        </Link>
      </div>
      {children}
    </div>
  );
}

// Syncs the :eventId from the URL into EventContext so the whole app scopes to it.
function EventLayout() {
  const { eventId } = useParams();
  const { currentEventId, selectEvent } = useEvents();

  useEffect(() => {
    if (eventId && String(eventId) !== String(currentEventId)) {
      selectEvent(eventId);
    }
  }, [eventId, currentEventId, selectEvent]);

  return <Outlet />;
}

// Old flat routes (/workflow, /dashboard, ...) redirect into the current event.
function LegacyRedirect({ page }) {
  const { currentEventId } = useEvents();
  return <Navigate to={currentEventId ? `/e/${currentEventId}/${page}` : '/events'} replace />;
}

export default function App() {
  const location = useLocation();
  const pathname = location.pathname;
  const { currentEventId } = useEvents();

  const [reportStats, setReportStats] = useState({ total: 0, positive: 0, negative: 0, neutral: 0 });
  const [workflowArticles, setWorkflowArticles] = useState([]);
  const [isScraping, setIsScraping] = useState(false);
  const [feeds, setFeeds] = useState([]);
  const [feedSource, setFeedSource] = useState('supabase');
  const [isLoadingFeeds, setIsLoadingFeeds] = useState(false);
  const [crawlCount, setCrawlCount] = useState(null);
  const pollIntervalRef = useRef(null);

  const feedUrls = useMemo(() => feeds.map((feed) => feed.url).filter(Boolean), [feeds]);

  const stopPolling = () => {
    if (pollIntervalRef.current) {
      clearInterval(pollIntervalRef.current);
      pollIntervalRef.current = null;
    }
  };

  const loadCrawlCount = async () => {
    try {
      let query = supabase
        .from('crawl_pages')
        .select('*', { count: 'exact', head: true });
      if (currentEventId) query = query.eq('event_id', currentEventId);
      const { count } = await query;
      setCrawlCount(count ?? 0);
    } catch {
      setCrawlCount(0);
    }
  };

  const refreshFeeds = async () => {
    setIsLoadingFeeds(true);
    try {
      const res = await fetch(`/api/feeds${currentEventId ? `?event_id=${currentEventId}` : ''}`);
      if (!res.ok) return;
      const data = await res.json();
      setFeeds(Array.isArray(data?.feeds) ? data.feeds : []);
      setFeedSource(data?.source || 'supabase');
    } catch {
      setFeeds([]);
      setFeedSource('supabase');
    } finally {
      setIsLoadingFeeds(false);
    }
  };

  const loadReportStats = async () => {
    try {
      const res = await fetch(`/api/articles/stats${currentEventId ? `?event_id=${currentEventId}` : ''}`);
      if (!res.ok) throw new Error(`Stats request failed: ${res.status}`);
      const data = await res.json();
      setReportStats({
        total: Number(data?.total) || 0,
        positive: Number(data?.positive) || 0,
        negative: Number(data?.negative) || 0,
        neutral: Number(data?.neutral) || 0,
      });
    } catch (error) {
      console.error('Failed to load report stats', error);
      setReportStats({ total: 0, positive: 0, negative: 0, neutral: 0 });
    }
  };

  const loadWorkflowArticles = async () => {
    try {
      const params = new URLSearchParams({
        limit: '100',
        offset: '0',
        sort: 'published.desc',
      });
      if (currentEventId) params.set('event_id', currentEventId);
      const res = await fetch(`/api/articles?${params.toString()}`);
      if (!res.ok) throw new Error(`Articles request failed: ${res.status}`);
      const data = await res.json();
      setWorkflowArticles(Array.isArray(data?.articles) ? data.articles : []);
    } catch (error) {
      console.error('Failed to load workflow articles', error);
      setWorkflowArticles([]);
    }
  };

  useEffect(() => {
    return () => stopPolling();
  }, []);

  useEffect(() => {
    refreshFeeds();
    loadCrawlCount();
  }, [currentEventId]);

  useEffect(() => {
    if (pathname === '/dashboard' || pathname === '/') {
      loadReportStats();
    }

    if (pathname === '/workflow') {
      loadWorkflowArticles();
    }
  }, [pathname, currentEventId]);

  const runScraper = async () => {
    stopPolling();
    setIsScraping(true);
    try {
      const res = await fetch('/scrape', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ event_id: currentEventId || null }),
      });
      if (!res.ok) throw new Error(`Scrape request failed: ${res.status}`);
      await res.json().catch(() => ({}));

      let polls = 0;
      const maxPolls = 30;
      pollIntervalRef.current = setInterval(async () => {
        polls += 1;
        await loadWorkflowArticles();
        await loadReportStats();
        if (polls >= maxPolls) {
          stopPolling();
          setIsScraping(false);
        }
      }, 8000);
    } catch (error) {
      console.error('Failed to start scraper:', error);
      stopPolling();
      setIsScraping(false);
    }
  };

  const dashboardHeaderButtonStyle = {
    textDecoration: 'none',
  };

  // Build an event-scoped path for the currently selected event.
  const ePath = (page) => (currentEventId ? `/e/${currentEventId}/${page}` : '/events');

  const createFeed = async (payload) => {
    try {
      const res = await fetch('/api/feeds', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...payload, event_id: currentEventId || null }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data?.error) throw new Error(data?.error || `Failed to add feed (${res.status})`);
      await refreshFeeds();
      return data?.feed ?? null;
    } catch (error) {
      console.error('Failed to add feed:', error);
      throw error;
    }
  };

  const updateFeed = async (feedId, payload) => {
    try {
      const res = await fetch(`/api/feeds/${feedId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data?.error) throw new Error(data?.error || `Failed to update feed (${res.status})`);
      await refreshFeeds();
      return data?.feed ?? null;
    } catch (error) {
      console.error('Failed to update feed:', error);
      throw error;
    }
  };

  const deleteFeed = async (feedId) => {
    try {
      const res = await fetch(`/api/feeds/${feedId}`, { method: 'DELETE' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data?.error) throw new Error(data?.error || `Failed to delete feed (${res.status})`);
      await refreshFeeds();
      return true;
    } catch (error) {
      console.error('Failed to remove feed:', error);
      throw error;
    }
  };

  const renderDashboardView = () => (
    <div className="layout">
      <div className="bg-pattern"></div>

      <Sidebar
        onToggleFeed={(feed) => updateFeed(feed.id, { ...feed, enabled: !feed.enabled })}
      />

      <main className="main-content">
        <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '10px', gap: '15px', flexWrap: 'wrap' }}>
          <div>
            <h2 style={{ fontSize: '1.8rem', color: 'var(--text-dark)' }}>Reports</h2>
            <p className="subtitle">Overview metrics and pipeline health</p>
          </div>

          <div style={{ display: 'flex', gap: '15px', flexWrap: 'wrap' }}>
            <Link to={ePath('articles')} className="btn-secondary" style={dashboardHeaderButtonStyle}>
              <Newspaper size={16} /> Open Articles
            </Link>
            <Link to={ePath('feeds')} className="btn-secondary" style={dashboardHeaderButtonStyle}>
              <Rss size={16} /> Manage Feeds
            </Link>
            <Link to={ePath('workflow')} className="btn-secondary" style={dashboardHeaderButtonStyle}>
              <GitMerge size={16} /> Open Workflow Board
            </Link>
            <Link to={ePath('intelligence')} className="btn-primary" style={dashboardHeaderButtonStyle}>
              <MessageSquare size={16} /> Open Intelligence Copilot
            </Link>
            <button className="btn-secondary" onClick={loadReportStats}>
              <RefreshCw size={16} /> Refresh Reports
            </button>
          </div>
        </header>

        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5 }}>
          <StatsOverview stats={reportStats} crawlCount={crawlCount} />
        </motion.div>

        <InsightsPanel />
      </main>
    </div>
  );

  const renderWorkflowRoute = () => (
    <div style={{ position: 'relative' }}>
      <div style={{ position: 'absolute', top: '20px', left: '20px', zIndex: 1000, display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
        <Link to={ePath('dashboard')} className="btn-secondary" style={{ background: 'white', textDecoration: 'none' }}>
          To Dashboard
        </Link>
      </div>

      <WorkflowPage
        articles={workflowArticles}
        isScraping={isScraping}
        onRunScraper={runScraper}
        feeds={feedUrls}
        sources={feeds}
      />
    </div>
  );

  const renderFeedsRoute = () => (
    <RouteShell backTo={ePath('dashboard')} backLabel="Back to Dashboard" backStyle={{ background: 'white' }}>
      <FeedsPage
        feeds={feeds}
        feedsSource={feedSource}
        onCreateFeed={createFeed}
        onUpdateFeed={updateFeed}
        onDeleteFeed={deleteFeed}
        isLoadingFeeds={isLoadingFeeds}
      />
    </RouteShell>
  );

  return (
    <Routes>
      <Route path="/" element={<Navigate to="/events" replace />} />
      <Route path="/events" element={<EventsManagerPage />} />
      <Route path="/events/new" element={<CreateEventWizard />} />

      <Route path="/e/:eventId" element={<EventLayout />}>
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={renderDashboardView()} />
        <Route path="articles" element={<RouteShell backTo={ePath('dashboard')} backLabel="Back to Dashboard" backStyle={{ background: 'white' }}><ArticlesPage /></RouteShell>} />
        <Route path="pipeline-runs" element={<RouteShell backTo={ePath('dashboard')} backLabel="Back to Dashboard" backStyle={{ background: 'white' }}><PipelineRunsPage /></RouteShell>} />
        <Route path="feeds" element={renderFeedsRoute()} />
        <Route path="workflow" element={renderWorkflowRoute()} />
        <Route path="sentiment" element={<RouteShell backTo={ePath('dashboard')} backLabel="Back to Dashboard" backStyle={{ background: 'white' }}><BrandSentimentPage /></RouteShell>} />
        <Route path="intelligence" element={<RouteShell backTo={ePath('dashboard')} backLabel="Back to Dashboard" backStyle={{ background: 'white' }}><IntelligencePage /></RouteShell>} />
      </Route>

      {/* Legacy flat paths -> redirect into the current event */}
      <Route path="/dashboard" element={<LegacyRedirect page="dashboard" />} />
      <Route path="/articles" element={<LegacyRedirect page="articles" />} />
      <Route path="/pipeline-runs" element={<LegacyRedirect page="pipeline-runs" />} />
      <Route path="/feeds" element={<LegacyRedirect page="feeds" />} />
      <Route path="/workflow" element={<LegacyRedirect page="workflow" />} />
      <Route path="/sentiment" element={<LegacyRedirect page="sentiment" />} />
      <Route path="/intelligence" element={<LegacyRedirect page="intelligence" />} />

      <Route path="*" element={<Navigate to="/events" replace />} />
    </Routes>
  );
}
