import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { supabase } from './supabaseClient';

const EventContext = createContext(null);

const STORAGE_KEY = 'strata_event_id';

export function EventProvider({ children }) {
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [currentEventId, setCurrentEventId] = useState(() => localStorage.getItem(STORAGE_KEY) || null);

  const refreshEvents = useCallback(async () => {
    setLoading(true);
    try {
      // Read events straight from Supabase (anon key + public-read policy).
      const { data, error } = await supabase
        .from('events')
        .select('*')
        .order('created_at', { ascending: false });
      if (!error && Array.isArray(data)) {
        setEvents(data);
      } else {
        // Fall back to the backend if the direct read is unavailable.
        const res = await fetch('/api/events');
        const j = await res.json().catch(() => ({}));
        setEvents(Array.isArray(j?.events) ? j.events : []);
      }
    } catch {
      setEvents([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshEvents();
  }, [refreshEvents]);

  const selectEvent = useCallback((id) => {
    const value = id ? String(id) : null;
    setCurrentEventId(value);
    if (value) localStorage.setItem(STORAGE_KEY, value);
    else localStorage.removeItem(STORAGE_KEY);
  }, []);

  const currentEvent = events.find((e) => String(e.id) === String(currentEventId)) || null;

  return (
    <EventContext.Provider
      value={{ events, loading, currentEvent, currentEventId, selectEvent, refreshEvents }}
    >
      {children}
    </EventContext.Provider>
  );
}

export function useEvents() {
  const ctx = useContext(EventContext);
  if (!ctx) throw new Error('useEvents must be used within an EventProvider');
  return ctx;
}
