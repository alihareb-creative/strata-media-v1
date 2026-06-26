import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Sparkles, ArrowLeft, ArrowRight, Loader, X, Plus, Globe, AtSign, Share2,
  Calendar, MapPin, Users, Tag, Hash, Link2, AlertTriangle,
} from 'lucide-react';
import { useEvents } from '../EventContext';
import '../styles/Events.css';

const PLATFORMS = [
  { value: 'web', label: 'Web', icon: Globe },
  { value: 'x', label: 'X', icon: AtSign },
  { value: 'facebook', label: 'Facebook', icon: Share2 },
];
const TERM_TYPES = ['link', 'account', 'page', 'keyword', 'hashtag'];

const dedupe = (list) => {
  const seen = new Set();
  return list.filter((v) => {
    const k = v.trim().toLowerCase();
    if (!k || seen.has(k)) return false;
    seen.add(k);
    return true;
  });
};

export default function CreateEventWizard() {
  const navigate = useNavigate();
  const { refreshEvents, selectEvent } = useEvents();

  const [step, setStep] = useState(1);
  const [description, setDescription] = useState('');
  const [name, setName] = useState('');
  const [eventDate, setEventDate] = useState('');
  const [location, setLocation] = useState('');
  const [targetAudience, setTargetAudience] = useState([]);
  const [keywords, setKeywords] = useState([]);
  const [hashtags, setHashtags] = useState([]);
  const [sources, setSources] = useState([]);

  const [aiLoading, setAiLoading] = useState(false);
  const [aiError, setAiError] = useState('');
  const [aiFilled, setAiFilled] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState('');

  const [taDraft, setTaDraft] = useState('');
  const [kwDraft, setKwDraft] = useState('');
  const [htDraft, setHtDraft] = useState('');

  const generate = async () => {
    if (!description.trim() || aiLoading) return;
    setAiLoading(true);
    setAiError('');
    try {
      const res = await fetch('/api/events/suggest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          description, name, location, event_date: eventDate, target_audience: targetAudience,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data?.error) throw new Error(data?.error || `Request failed (${res.status})`);
      const s = data.suggestion || {};
      // Only fill what the user left blank — never overwrite their input.
      if (!name && s.name) setName(s.name);
      if (!eventDate && s.event_date) setEventDate(s.event_date);
      if (!location && s.location) setLocation(s.location);
      setTargetAudience((prev) => dedupe([...prev, ...(s.target_audience || [])]));
      setKeywords((prev) => dedupe([...prev, ...(s.keywords || [])]));
      setHashtags((prev) => dedupe([...prev, ...(s.hashtags || [])]));
      setSources((prev) => {
        const seen = new Set(prev.map((x) => `${x.platform}|${x.term_type}|${x.value.toLowerCase()}`));
        const merged = [...prev];
        (s.sources || []).forEach((x) => {
          const key = `${x.platform}|${x.term_type}|${(x.value || '').toLowerCase()}`;
          if (x.value && !seen.has(key)) { seen.add(key); merged.push(x); }
        });
        return merged;
      });
      setAiFilled(true);
      setStep(2);
    } catch (e) {
      setAiError(e.message || 'Could not generate suggestions.');
    } finally {
      setAiLoading(false);
    }
  };

  const addPill = (setter, draft, setDraft) => {
    const value = draft.trim().replace(/^#/, '');
    if (!value) return;
    setter((prev) => dedupe([...prev, value]));
    setDraft('');
  };
  const removePill = (setter, idx) => setter((prev) => prev.filter((_, i) => i !== idx));

  const addSource = () => setSources((prev) => [...prev, { platform: 'web', term_type: 'link', value: '' }]);
  const updateSource = (idx, patch) => setSources((prev) => prev.map((s, i) => (i === idx ? { ...s, ...patch } : s)));
  const removeSource = (idx) => setSources((prev) => prev.filter((_, i) => i !== idx));

  const save = async () => {
    if (!name.trim() || saving) {
      if (!name.trim()) setSaveError('An event name is required.');
      return;
    }
    setSaving(true);
    setSaveError('');
    try {
      const res = await fetch('/api/events', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name, description, event_date: eventDate || null, location,
          target_audience: targetAudience, keywords, hashtags,
          sources: sources.filter((s) => s.value.trim()),
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data?.error) throw new Error(data?.error || `Request failed (${res.status})`);
      await refreshEvents();
      const newId = data.event?.id;
      if (newId) selectEvent(newId);
      navigate(newId ? `/e/${newId}/workflow` : '/events');
    } catch (e) {
      setSaveError(e.message || 'Could not save the event.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="events-layout">
      <div className="bg-pattern"></div>

      <div className="wizard-shell">
        <button className="wizard-back" onClick={() => (step === 2 ? setStep(1) : navigate('/events'))}>
          <ArrowLeft size={16} /> {step === 2 ? 'Back to description' : 'Back to events'}
        </button>

        <div className="wizard-steps">
          <span className={`wizard-step ${step >= 1 ? 'active' : ''}`}>1 · Describe</span>
          <span className="wizard-step-line" />
          <span className={`wizard-step ${step >= 2 ? 'active' : ''}`}>2 · Review &amp; edit</span>
        </div>

        <AnimatePresence mode="wait">
          {step === 1 ? (
            <motion.div
              key="step1"
              className="glass-card wizard-card"
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -14 }}
            >
              <div className="wizard-kicker"><Sparkles size={14} /> New event</div>
              <h1 className="wizard-h1">Describe your event</h1>
              <p className="wizard-lead">
                Write what this event is about. The AI reads it and pre-fills the keywords,
                hashtags and sources it can confidently infer — you edit the rest.
              </p>

              <label className="wizard-label">Event name <span className="wizard-optional">(optional — AI can suggest)</span></label>
              <input
                className="wizard-input"
                placeholder="e.g. Geneva Motor Show 2026"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />

              <label className="wizard-label">Description</label>
              <textarea
                className="wizard-textarea"
                rows={6}
                placeholder="What is the event, who is it for, what topics, brands, or angles should we monitor?"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />

              {aiError && <div className="wizard-error"><AlertTriangle size={14} /> {aiError}</div>}

              <div className="wizard-actions">
                <button className="btn-secondary" onClick={() => setStep(2)} disabled={aiLoading}>
                  Skip — fill manually
                </button>
                <button className="btn-primary" onClick={generate} disabled={!description.trim() || aiLoading}>
                  {aiLoading ? <><Loader size={16} className="spin" /> Generating…</> : <><Sparkles size={16} /> Generate with AI</>}
                </button>
              </div>
            </motion.div>
          ) : (
            <motion.div
              key="step2"
              className="glass-card wizard-card"
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -14 }}
            >
              <div className="wizard-kicker"><Sparkles size={14} /> Review &amp; edit</div>
              <h1 className="wizard-h1">Confirm the details</h1>
              {aiFilled && (
                <p className="wizard-lead">
                  AI filled what it was sure about. Blank fields are left for you — nothing is guessed generically.
                </p>
              )}

              <div className="wizard-grid">
                <div className="wizard-field">
                  <label className="wizard-label"><Tag size={13} /> Name <span className="wizard-req">*</span></label>
                  <input className="wizard-input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Event name" />
                </div>
                <div className="wizard-field">
                  <label className="wizard-label"><Calendar size={13} /> Date</label>
                  <input className="wizard-input" type="date" value={eventDate || ''} onChange={(e) => setEventDate(e.target.value)} />
                </div>
                <div className="wizard-field">
                  <label className="wizard-label"><MapPin size={13} /> Location</label>
                  <input className="wizard-input" value={location} onChange={(e) => setLocation(e.target.value)} placeholder="City / venue" />
                </div>
              </div>

              {/* Target audience */}
              <label className="wizard-label"><Users size={13} /> Target audience</label>
              <div className="pill-editor">
                {targetAudience.map((a, i) => (
                  <span key={i} className="pill">{a}<button onClick={() => removePill(setTargetAudience, i)}><X size={12} /></button></span>
                ))}
                <input
                  className="pill-input"
                  placeholder="Add audience + Enter"
                  value={taDraft}
                  onChange={(e) => setTaDraft(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addPill(setTargetAudience, taDraft, setTaDraft))}
                />
              </div>

              {/* Sources */}
              <div className="wizard-section-head">
                <label className="wizard-label"><Link2 size={13} /> Sources — websites, accounts &amp; pages</label>
                <button type="button" className="scraper-add" onClick={addSource}><Plus size={13} /> Source</button>
              </div>
              <div className="wizard-sources">
                {sources.length ? sources.map((src, idx) => (
                  <div key={idx} className="wizard-source-row">
                    <select value={src.platform} onChange={(e) => updateSource(idx, { platform: e.target.value })}>
                      {PLATFORMS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
                    </select>
                    <select value={src.term_type} onChange={(e) => updateSource(idx, { term_type: e.target.value })}>
                      {TERM_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
                    </select>
                    <input
                      className="wizard-input"
                      placeholder="URL, @account, page or term"
                      value={src.value}
                      onChange={(e) => updateSource(idx, { value: e.target.value })}
                    />
                    <button type="button" className="row-remove" onClick={() => removeSource(idx)}><X size={14} /></button>
                  </div>
                )) : <div className="wizard-hint">No sources yet — add the websites, accounts or pages to monitor.</div>}
              </div>

              {/* Keywords */}
              <label className="wizard-label"><Tag size={13} /> Keywords</label>
              <div className="pill-editor">
                {keywords.map((k, i) => (
                  <span key={i} className="pill">{k}<button onClick={() => removePill(setKeywords, i)}><X size={12} /></button></span>
                ))}
                <input
                  className="pill-input"
                  placeholder="Add keyword + Enter"
                  value={kwDraft}
                  onChange={(e) => setKwDraft(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addPill(setKeywords, kwDraft, setKwDraft))}
                />
              </div>

              {/* Hashtags */}
              <label className="wizard-label"><Hash size={13} /> Hashtags</label>
              <div className="pill-editor">
                {hashtags.map((h, i) => (
                  <span key={i} className="pill">#{h}<button onClick={() => removePill(setHashtags, i)}><X size={12} /></button></span>
                ))}
                <input
                  className="pill-input"
                  placeholder="Add hashtag + Enter"
                  value={htDraft}
                  onChange={(e) => setHtDraft(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), addPill(setHashtags, htDraft, setHtDraft))}
                />
              </div>

              {saveError && <div className="wizard-error"><AlertTriangle size={14} /> {saveError}</div>}

              <div className="wizard-actions">
                <button className="btn-secondary" onClick={() => setStep(1)} disabled={saving}>
                  <ArrowLeft size={16} /> Description
                </button>
                <button className="btn-primary" onClick={save} disabled={saving}>
                  {saving ? <><Loader size={16} className="spin" /> Saving…</> : <>Create event <ArrowRight size={16} /></>}
                </button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
