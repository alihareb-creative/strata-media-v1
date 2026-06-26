// Supabase Edge Function: gte-small embeddings (384-dim).
// Runs inside Supabase — no external API key needed.
// Deploy:  supabase functions deploy embed --project-ref nfmxwnuvbrozueedkwzo
//
// Request body: { "input": string | string[] }
// Response:     { "embeddings": number[][] }   (always a list of vectors)
import 'jsr:@supabase/functions-js/edge-runtime.d.ts';

const session = new Supabase.ai.Session('gte-small');

Deno.serve(async (req) => {
  try {
    const { input } = await req.json();
    const texts = (Array.isArray(input) ? input : [input])
      .map((t) => String(t ?? '').slice(0, 8000))
      .filter((t) => t.length > 0);

    if (texts.length === 0) {
      return new Response(JSON.stringify({ embeddings: [] }), {
        headers: { 'Content-Type': 'application/json' },
      });
    }

    const embeddings: number[][] = [];
    for (const text of texts) {
      const vec = await session.run(text, { mean_pool: true, normalize: true });
      embeddings.push(vec as number[]);
    }

    return new Response(JSON.stringify({ embeddings }), {
      headers: { 'Content-Type': 'application/json' },
    });
  } catch (e) {
    return new Response(JSON.stringify({ error: String(e) }), {
      status: 400,
      headers: { 'Content-Type': 'application/json' },
    });
  }
});
