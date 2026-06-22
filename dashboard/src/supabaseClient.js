import { createClient } from '@supabase/supabase-js'

// The anon key is public by design (RLS gates access). Configure via .env
// (VITE_SUPABASE_URL / VITE_SUPABASE_ANON_KEY); fall back to the project's
// public values so the dashboard works out of the box.
const supabaseUrl =
  import.meta.env.VITE_SUPABASE_URL || 'https://nfmxwnuvbrozueedkwzo.supabase.co'
const supabaseAnonKey =
  import.meta.env.VITE_SUPABASE_ANON_KEY ||
  'REDACTED-SUPABASE-ANON-KEY-ROTATE'

export const supabase = createClient(supabaseUrl, supabaseAnonKey)
