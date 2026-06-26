import React from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Plus, Calendar, MapPin, Tag, Hash, ArrowRight, Layers3 } from 'lucide-react';
import { useEvents } from '../EventContext';
import '../styles/Events.css';

function formatDate(value) {
  if (!value) return null;
  try {
    return new Date(value).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
  } catch {
    return String(value);
  }
}

export default function EventsManagerPage() {
  const navigate = useNavigate();
  const { events, loading, selectEvent } = useEvents();

  const open = (event) => {
    selectEvent(event.id);
    navigate(`/e/${event.id}/workflow`);
  };

  return (
    <div className="events-layout">
      <div className="bg-pattern"></div>

      <div className="events-shell">
        <header className="events-header">
          <div>
            <h1 className="events-title">Events</h1>
            <p className="events-subtitle">Each event has its own sources, crawl data, and workflow.</p>
          </div>
          <button className="btn-primary" onClick={() => navigate('/events/new')}>
            <Plus size={18} /> Create New Event
          </button>
        </header>

        {loading ? (
          <div className="events-grid">
            {Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="event-card skeleton" />
            ))}
          </div>
        ) : events.length ? (
          <div className="events-grid">
            {events.map((event, i) => (
              <motion.button
                key={event.id}
                type="button"
                className="event-card"
                onClick={() => open(event)}
                initial={{ opacity: 0, y: 16 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: Math.min(i * 0.05, 0.3) }}
              >
                <div className="event-card-top">
                  <span className="event-badge"><Layers3 size={13} /> Event</span>
                  <ArrowRight size={16} className="event-arrow" />
                </div>
                <h2 className="event-name">{event.name}</h2>
                {event.description && <p className="event-desc">{event.description}</p>}

                <div className="event-meta">
                  {formatDate(event.event_date) && (
                    <span className="event-meta-item"><Calendar size={13} /> {formatDate(event.event_date)}</span>
                  )}
                  {event.location && (
                    <span className="event-meta-item"><MapPin size={13} /> {event.location}</span>
                  )}
                  <span className="event-meta-item"><Tag size={13} /> {(event.keywords || []).length} keywords</span>
                  <span className="event-meta-item"><Hash size={13} /> {(event.hashtags || []).length} hashtags</span>
                </div>
              </motion.button>
            ))}
          </div>
        ) : (
          <div className="events-empty">
            <div className="events-empty-icon"><Layers3 size={28} /></div>
            <h2>No events yet</h2>
            <p>Create your first event to start defining sources and running the workflow.</p>
            <button className="btn-primary" onClick={() => navigate('/events/new')}>
              <Plus size={18} /> Create New Event
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
