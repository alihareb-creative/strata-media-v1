import { createClient } from '@supabase/supabase-js'

const supabaseUrl = 'https://nfmxwnuvbrozueedkwzo.supabase.co'
const supabaseAnonKey = 'REDACTED-SUPABASE-ANON-KEY-ROTATE'

export const supabase = createClient(supabaseUrl, supabaseAnonKey)
