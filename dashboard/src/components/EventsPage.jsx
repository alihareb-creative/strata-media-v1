import { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertTriangle, ArrowLeft, ArrowRight, CalendarDays, Check, Hash, Link2,
  GitMerge, Loader, MapPin, Pencil, Plus, Search, Sparkles, Tag, Trash2, Users, X,
} from 'lucide-react';

const PAGE_SIZE = 10;
const STATUS_OPTIONS = ['draft', 'active', 'archived'];
const PLATFORMS = ['web', 'x', 'facebook'];
const TERM_TYPES = ['link', 'account', 'page'];

const emptyDraft = {
  name: '',
  status: 'draft',
  description: '',
  location: '',
  targetAudience: [],
  keywords: [],
  hashtags: [],
  eventDate: '',
  endDate: '',
  sources: [],
  feedIds: [],
};

const dedupe = (values) => {
  const seen = new Set();
  return values.filter((value) => {
    const key = String(value || '').trim().toLowerCase();
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
};

const listValue = (value) => {
  if (Array.isArray(value)) return value.map(String).map((item) => item.trim()).filter(Boolean);
  return String(value || '').split(/[\n,]/).map((item) => item.trim()).filter(Boolean);
};

const dateValue = (value) => {
  if (!value) return '';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '' : parsed.toISOString().slice(0, 10);
};

function PillEditor({ values, setValues, placeholder, prefix = '' }) {
  const [input, setInput] = useState('');
  const add = () => {
    const value = input.trim().replace(/^#/, '');
    if (!value) return;
    setValues((current) => dedupe([...current, value]));
    setInput('');
  };

  return (
    <div className="event-flow-pill-editor">
      {values.map((value, index) => (
        <span key={`${value}-${index}`} className="event-flow-pill">
          {prefix}{value}
          <button type="button" aria-label={`Remove ${value}`} onClick={() => setValues((current) => current.filter((_, i) => i !== index))}>
            <X size={12} />
          </button>
        </span>
      ))}
      <input
        value={input}
        onChange={(event) => setInput(event.target.value)}
        onBlur={add}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ',') {
            event.preventDefault();
            add();
          }
        }}
        placeholder={placeholder}
      />
    </div>
  );
}

export default function EventsPage({
  events = [],
  feeds = [],
  onCreateEvent,
  onUpdateEvent,
  onDeleteEvent,
  onOpenWorkflow,
  isLoadingEvents,
}) {
  const [mode, setMode] = useState(null);
  const [step, setStep] = useState(1);
  const [editingId, setEditingId] = useState(null);
  const [draft, setDraft] = useState(emptyDraft);
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [currentPage, setCurrentPage] = useState(1);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiFilled, setAiFilled] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [discovery, setDiscovery] = useState(null);

  const feedById = useMemo(() => new Map(feeds.map((feed) => [Number(feed.id), feed])), [feeds]);

  const visibleEvents = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return events.filter((event) => {
      const assigned = (event.feed_ids || []).map((id) => feedById.get(Number(id))?.name).filter(Boolean);
      const searchable = [
        event.name, event.description, event.location, event.target_audience,
        event.start_date, event.end_date, ...(event.keywords || []), ...(event.hashtags || []), ...assigned,
      ].filter(Boolean);
      const matchesQuery = !needle || searchable.some((value) => String(value).toLowerCase().includes(needle));
      const matchesStatus = statusFilter === 'all' || (event.status || 'draft').toLowerCase() === statusFilter;
      return matchesQuery && matchesStatus;
    });
  }, [events, feedById, query, statusFilter]);

  const totalPages = Math.max(1, Math.ceil(visibleEvents.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const pagedEvents = visibleEvents.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const closeFlow = () => {
    setMode(null);
    setStep(1);
    setEditingId(null);
    setDraft(emptyDraft);
    setAiFilled(false);
    setError('');
    window.requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
  };

  const startCreate = () => {
    closeFlow();
    setMode('create');
    window.requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
  };

  const startEdit = (event) => {
    const eventFeeds = (event.feed_ids || []).map((id) => feedById.get(Number(id))).filter(Boolean);
    setEditingId(event.id);
    setMode('edit');
    setStep(2);
    setAiFilled(false);
    setError('');
    setDraft({
      name: event.name || '',
      status: event.status || 'draft',
      description: event.description || '',
      location: event.location || '',
      targetAudience: listValue(event.target_audience),
      keywords: listValue(event.keywords),
      hashtags: listValue(event.hashtags),
      eventDate: dateValue(event.start_date),
      endDate: dateValue(event.end_date),
      sources: eventFeeds.map((feed) => ({
        platform: feed.source_type === 'social' && /x\.com|twitter\.com/i.test(feed.url || '') ? 'x' : 'web',
        term_type: feed.source_type === 'social' ? 'account' : 'link',
        value: feed.url || '',
      })),
      feedIds: (event.feed_ids || []).map(Number),
    });
    window.requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
  };

  const generate = async () => {
    if (!draft.description.trim() || aiLoading) return;
    setAiLoading(true);
    setError('');
    try {
      const response = await fetch('/api/events/suggest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          description: draft.description,
          name: draft.name,
          location: draft.location,
          event_date: draft.eventDate,
          target_audience: draft.targetAudience,
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || data.error) throw new Error(data.error || `Suggestion failed (${response.status})`);
      const suggestion = data.suggestion || {};
      setDraft((current) => ({
        ...current,
        name: current.name || suggestion.name || '',
        eventDate: current.eventDate || suggestion.event_date || '',
        location: current.location || suggestion.location || '',
        targetAudience: dedupe([...current.targetAudience, ...(suggestion.target_audience || [])]),
        keywords: dedupe([...current.keywords, ...(suggestion.keywords || [])]),
        hashtags: dedupe([...current.hashtags, ...(suggestion.hashtags || [])]),
        sources: [
          ...current.sources,
          ...(suggestion.sources || []).filter((source) => source?.value),
        ],
      }));
      setAiFilled(true);
      setStep(2);
    } catch (requestError) {
      setError(requestError.message || 'Could not generate event details.');
    } finally {
      setAiLoading(false);
    }
  };

  const updateSource = (index, patch) => {
    setDraft((current) => ({
      ...current,
      sources: current.sources.map((source, i) => (i === index ? { ...source, ...patch } : source)),
    }));
  };

  const save = async () => {
    if (!draft.name.trim() || saving) {
      if (!draft.name.trim()) setError('An event name is required.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const payload = {
        name: draft.name.trim(),
        status: draft.status,
        description: draft.description.trim(),
        location: draft.location.trim(),
        target_audience: draft.targetAudience.join(', '),
        keywords: draft.keywords,
        hashtags: draft.hashtags,
        start_date: draft.eventDate || null,
        end_date: draft.endDate || null,
        feed_ids: draft.feedIds,
        sources: draft.sources.filter((source) => source.value?.trim()),
      };
      const result = editingId
        ? await onUpdateEvent?.(editingId, payload)
        : await onCreateEvent?.(payload);
      setDiscovery(result?.discovery || null);
      closeFlow();
    } catch (saveError) {
      setError(saveError.message || 'Could not save the event.');
    } finally {
      setSaving(false);
    }
  };

  const remove = async (event) => {
    if (!window.confirm(`Delete event "${event.name}"?`)) return;
    await onDeleteEvent?.(event.id);
    if (Number(editingId) === Number(event.id)) closeFlow();
  };

  return (
    <div className={`admin-page-shell ${mode ? 'event-onboarding-active' : ''}`}>
      {!mode && (
        <>
          <div className="admin-page-header event-page-header">
        <div>
          <div className="admin-page-kicker"><CalendarDays size={14} /> Event planner</div>
          <h1 className="admin-page-title">Events</h1>
          <p className="admin-page-subtitle">
            Define a monitoring event, review AI-suggested sources, and keep every scrape tied to the right scope.
          </p>
        </div>
        <button className="btn-primary" type="button" onClick={startCreate}>
          <Plus size={18} /> Add new event
        </button>
          </div>

          <div className="admin-toolbar-row">
        <label className="admin-search">
          <Search size={16} />
          <input
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setCurrentPage(1);
            }}
            placeholder="Search events, dates, topics, or feeds"
          />
        </label>
        <select
          className="filter-select"
          value={statusFilter}
          onChange={(event) => {
            setStatusFilter(event.target.value);
            setCurrentPage(1);
          }}
        >
          <option value="all">All statuses</option>
          {STATUS_OPTIONS.map((status) => <option key={status} value={status}>{status[0].toUpperCase() + status.slice(1)}</option>)}
        </select>
          </div>

          <section className="glass-card admin-list-panel event-list-first" aria-labelledby="tracked-events-title">
        <div className="panel-header-tight">
          <strong id="tracked-events-title">Tracked events</strong>
          <span className="panel-chip">{visibleEvents.length} visible</span>
        </div>

        <div className="event-list-stack">
          {isLoadingEvents && events.length === 0 && <div className="admin-empty-state">Loading events…</div>}
          {!isLoadingEvents && events.length === 0 && (
            <div className="admin-empty-state">
              <CalendarDays size={20} />
              <strong>No events yet</strong>
              <span>Use “Add new event” to create your first monitoring scope.</span>
            </div>
          )}
          {pagedEvents.map((event) => {
            const assigned = (event.feed_ids || []).map((id) => feedById.get(Number(id))).filter(Boolean);
            return (
              <div className="admin-item-card" key={event.id}>
                <div className="admin-item-top">
                  <div className="event-list-copy">
                    <div className="event-list-title-row">
                      <strong className="admin-item-title">{event.name}</strong>
                      <span className={`panel-chip ${(event.status || '') === 'active' ? 'success' : (event.status || '') === 'archived' ? 'muted' : 'warning'}`}>
                        {event.status || 'draft'}
                      </span>
                    </div>
                    <div className="admin-item-meta">
                      <span>{event.start_date || 'No date'}</span>
                      {event.location && <span>{event.location}</span>}
                      <span>{assigned.length} feed{assigned.length === 1 ? '' : 's'}</span>
                    </div>
                    {event.description && <p className="event-list-description">{event.description}</p>}
                    <div className="admin-item-chips">
                      {(event.hashtags || []).slice(0, 4).map((tag) => <span className="admin-tag" key={tag}>#{tag}</span>)}
                      {(event.keywords || []).slice(0, 4).map((term) => <span className="admin-tag muted" key={term}>{term}</span>)}
                      {assigned.slice(0, 3).map((feed) => <span className="admin-tag" key={feed.id}>{feed.name || feed.url}</span>)}
                    </div>
                  </div>
                  <div className="admin-item-actions">
                    <button className="btn-primary event-workflow-button" type="button" onClick={() => onOpenWorkflow?.(event.id)}>
                      <GitMerge size={14} /> Open workflow
                    </button>
                    <button className="btn-secondary" type="button" onClick={() => startEdit(event)}><Pencil size={14} /> Edit</button>
                    <button className="btn-secondary event-delete-button" type="button" onClick={() => remove(event)}><Trash2 size={14} /> Delete</button>
                  </div>
                </div>
              </div>
            );
          })}
          {!isLoadingEvents && events.length > 0 && visibleEvents.length === 0 && (
            <div className="admin-empty-state"><Search size={18} /><strong>No matching events</strong></div>
          )}
        </div>

        {visibleEvents.length > 0 && (
          <div className="event-pagination">
            <span>Showing {(safePage - 1) * PAGE_SIZE + 1}–{Math.min(safePage * PAGE_SIZE, visibleEvents.length)} of {visibleEvents.length}</span>
            <div>
              <button className="btn-secondary" disabled={safePage <= 1} onClick={() => setCurrentPage((page) => page - 1)}>Previous</button>
              <span className="panel-chip">Page {safePage} of {totalPages}</span>
              <button className="btn-secondary" disabled={safePage >= totalPages} onClick={() => setCurrentPage((page) => page + 1)}>Next</button>
            </div>
          </div>
        )}
          </section>

          {discovery && (
            <div className="event-discovery-note">
              <Check size={16} />
              Event saved with {(discovery.feed_ids || []).length} linked feed{(discovery.feed_ids || []).length === 1 ? '' : 's'}.
            </div>
          )}
        </>
      )}

      <AnimatePresence>
        {mode && (
          <motion.section
            id="event-flow"
            className="event-flow-shell"
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
          >
            <button className="event-flow-back" type="button" onClick={closeFlow}>
              <ArrowLeft size={16} /> Back to events
            </button>
            <div className="event-flow-progress">
              <span className={step >= 1 ? 'active' : ''}>1 · Describe</span>
              <i />
              <span className={step >= 2 ? 'active' : ''}>2 · Review &amp; edit</span>
            </div>

            {step === 1 ? (
              <div className="glass-card event-flow-card">
                <div className="event-flow-kicker"><Sparkles size={14} /> New event</div>
                <h2>Describe your event</h2>
                <p>Give the AI enough context to suggest the event details, hashtags, keywords, and sources. You will review everything before saving.</p>
                <label className="event-flow-label">Event name <span>Optional — AI can suggest it</span></label>
                <input className="event-flow-input" value={draft.name} onChange={(event) => setDraft((current) => ({ ...current, name: event.target.value }))} placeholder="e.g. Geneva Motor Show 2026" />
                <label className="event-flow-label">Description</label>
                <textarea className="event-flow-input" rows={6} value={draft.description} onChange={(event) => setDraft((current) => ({ ...current, description: event.target.value }))} placeholder="What is the event, who is it for, and what topics, brands, or angles should be monitored?" />
                {error && <div className="event-flow-error"><AlertTriangle size={15} /> {error}</div>}
                <div className="event-flow-actions">
                  <button className="btn-secondary" type="button" onClick={() => setStep(2)} disabled={aiLoading}>Fill manually</button>
                  <button className="btn-primary" type="button" onClick={generate} disabled={!draft.description.trim() || aiLoading}>
                    {aiLoading ? <><Loader className="spin" size={16} /> Generating…</> : <><Sparkles size={16} /> Generate with AI</>}
                  </button>
                </div>
              </div>
            ) : (
              <div className="glass-card event-flow-card">
                <div className="event-flow-kicker"><Sparkles size={14} /> {editingId ? 'Edit event' : 'Review & edit'}</div>
                <h2>Confirm the details</h2>
                <p>{aiFilled ? 'AI prefilled the relevant fields. Edit or remove anything before saving.' : 'Review the event scope and linked sources before saving.'}</p>

                <div className="event-flow-grid">
                  <div>
                    <label className="event-flow-label"><Tag size={13} /> Name *</label>
                    <input className="event-flow-input" value={draft.name} onChange={(event) => setDraft((current) => ({ ...current, name: event.target.value }))} />
                  </div>
                  <div>
                    <label className="event-flow-label">Status</label>
                    <select className="event-flow-input" value={draft.status} onChange={(event) => setDraft((current) => ({ ...current, status: event.target.value }))}>
                      {STATUS_OPTIONS.map((status) => <option key={status}>{status}</option>)}
                    </select>
                  </div>
                  <div>
                    <label className="event-flow-label"><CalendarDays size={13} /> Start date</label>
                    <input className="event-flow-input" type="date" value={draft.eventDate} onChange={(event) => setDraft((current) => ({ ...current, eventDate: event.target.value }))} />
                  </div>
                  <div>
                    <label className="event-flow-label"><CalendarDays size={13} /> End date</label>
                    <input className="event-flow-input" type="date" value={draft.endDate} onChange={(event) => setDraft((current) => ({ ...current, endDate: event.target.value }))} />
                  </div>
                  <div>
                    <label className="event-flow-label"><MapPin size={13} /> Location</label>
                    <input className="event-flow-input" value={draft.location} onChange={(event) => setDraft((current) => ({ ...current, location: event.target.value }))} />
                  </div>
                </div>

                <label className="event-flow-label">Description</label>
                <textarea className="event-flow-input" rows={4} value={draft.description} onChange={(event) => setDraft((current) => ({ ...current, description: event.target.value }))} />

                <label className="event-flow-label"><Users size={13} /> Target audience</label>
                <PillEditor values={draft.targetAudience} setValues={(update) => setDraft((current) => ({ ...current, targetAudience: typeof update === 'function' ? update(current.targetAudience) : update }))} placeholder="Add audience + Enter" />

                <label className="event-flow-label"><Tag size={13} /> Keywords</label>
                <PillEditor values={draft.keywords} setValues={(update) => setDraft((current) => ({ ...current, keywords: typeof update === 'function' ? update(current.keywords) : update }))} placeholder="Add keyword + Enter" />

                <label className="event-flow-label"><Hash size={13} /> Hashtags</label>
                <PillEditor values={draft.hashtags} setValues={(update) => setDraft((current) => ({ ...current, hashtags: typeof update === 'function' ? update(current.hashtags) : update }))} placeholder="Add hashtag + Enter" prefix="#" />

                <div className="event-flow-section-head">
                  <label className="event-flow-label"><Link2 size={13} /> Sources linked to feeds</label>
                  <button className="btn-secondary" type="button" onClick={() => setDraft((current) => ({ ...current, sources: [...current.sources, { platform: 'web', term_type: 'link', value: '' }] }))}>
                    <Plus size={14} /> Source
                  </button>
                </div>
                <div className="event-flow-sources">
                  {draft.sources.length === 0 && <span className="event-flow-hint">No sources yet. Add one manually or go back and generate suggestions.</span>}
                  {draft.sources.map((source, index) => (
                    <div className="event-flow-source-row" key={`${index}-${source.value}`}>
                      <select value={source.platform} onChange={(event) => updateSource(index, { platform: event.target.value })}>
                        {PLATFORMS.map((platform) => <option key={platform}>{platform}</option>)}
                      </select>
                      <select value={source.term_type} onChange={(event) => updateSource(index, { term_type: event.target.value })}>
                        {TERM_TYPES.map((type) => <option key={type}>{type}</option>)}
                      </select>
                      <input className="event-flow-input" value={source.value} onChange={(event) => updateSource(index, { value: event.target.value })} placeholder="URL, @account, or page" />
                      <button type="button" aria-label="Remove source" onClick={() => setDraft((current) => ({ ...current, sources: current.sources.filter((_, i) => i !== index) }))}><X size={15} /></button>
                    </div>
                  ))}
                </div>

                {error && <div className="event-flow-error"><AlertTriangle size={15} /> {error}</div>}
                <div className="event-flow-actions">
                  <button className="btn-secondary" type="button" onClick={() => setStep(1)} disabled={saving}><ArrowLeft size={16} /> Description</button>
                  <button className="btn-primary" type="button" onClick={save} disabled={saving}>
                    {saving ? <><Loader className="spin" size={16} /> Saving…</> : <>{editingId ? 'Save changes' : 'Create event'} <ArrowRight size={16} /></>}
                  </button>
                </div>
              </div>
            )}
          </motion.section>
        )}
      </AnimatePresence>
    </div>
  );
}
