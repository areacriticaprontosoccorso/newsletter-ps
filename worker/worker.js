/**
 * Iscrizione alla newsletter EM — Cloudflare Worker.
 *
 * Gli iscritti stanno SOLO nel KV di Cloudflare (binding SUBSCRIBERS): non esiste nessun file con gli
 * indirizzi su GitHub. La pagina index.html chiama:
 *   POST /subscribe     {"email": "..."}   iscrive
 *   POST /unsubscribe   {"email": "..."}   cancella
 *   GET  /export        (Authorization: Bearer <EXPORT_TOKEN>)   elenco per l'invio della newsletter
 *
 * Variabili: ALLOWED_ORIGIN (testo, l'indirizzo della pagina, senza barra finale) e il secret EXPORT_TOKEN.
 * Chiavi nel KV: "e:<email in minuscolo>", valore "1", metadata {"t": data dell'iscrizione}.
 */
const PREFISSO = "e:";
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const MAX_LUNGHEZZA = 254;
const MAX_CORPO = 2048;

function intestazioniCors(origin, env) {
  const consentita = env.ALLOWED_ORIGIN || "";
  const h = {
    "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin",
  };
  if (origin && origin === consentita) h["Access-Control-Allow-Origin"] = origin;
  return h;
}

function risposta(corpo, stato, cors) {
  return new Response(JSON.stringify(corpo), {
    status: stato,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...cors },
  });
}

export function normalizza(email) {
  const e = String(email || "").trim().toLowerCase();
  if (!e || e.length > MAX_LUNGHEZZA || !EMAIL_RE.test(e)) return null;
  return e;
}

/** Confronto a tempo costante, per non dare indizi sul token. */
export function ugualiCostante(a, b) {
  const x = new TextEncoder().encode(String(a));
  const y = new TextEncoder().encode(String(b));
  let diff = x.length ^ y.length;
  const n = Math.max(x.length, y.length);
  for (let i = 0; i < n; i++) diff |= (x[i] || 0) ^ (y[i] || 0);
  return diff === 0;
}

async function leggiEmail(request) {
  const testo = await request.text();
  if (testo.length > MAX_CORPO) return { errore: "troppo lungo" };
  let dati;
  try { dati = JSON.parse(testo); } catch { return { errore: "json" }; }
  if (!dati || typeof dati !== "object") return { errore: "json" };
  // Campo-trappola: i moduli compilati dai bot lo riempiono, quelli veri no (non e' nella pagina).
  if (dati.website) return { trappola: true };
  const email = normalizza(dati.email);
  if (!email) return { errore: "email non valida" };
  return { email };
}

async function elencoCompleto(env) {
  const emails = [];
  let cursore;
  do {
    const pagina = await env.SUBSCRIBERS.list({ prefix: PREFISSO, cursor: cursore, limit: 1000 });
    for (const k of pagina.keys) emails.push(k.name.slice(PREFISSO.length));
    cursore = pagina.list_complete ? undefined : pagina.cursor;
  } while (cursore);
  return emails.sort();
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const origin = request.headers.get("Origin") || "";
    const cors = intestazioniCors(origin, env);
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });

    try {
      if (url.pathname === "/export" && request.method === "GET") {
        const auth = request.headers.get("Authorization") || "";
        const atteso = env.EXPORT_TOKEN ? `Bearer ${env.EXPORT_TOKEN}` : null;
        if (!atteso || !ugualiCostante(auth, atteso)) return risposta({ error: "non autorizzato" }, 401, {});
        const emails = await elencoCompleto(env);
        return risposta({ count: emails.length, emails }, 200, {});
      }

      if ((url.pathname === "/subscribe" || url.pathname === "/unsubscribe") && request.method === "POST") {
        // Solo dalla pagina ufficiale: un modulo su un altro sito viene rifiutato dal browser (CORS)
        // e qui si rifiuta anche a mano.
        if (origin !== (env.ALLOWED_ORIGIN || "")) return risposta({ error: "origine non consentita" }, 403, cors);
        const r = await leggiEmail(request);
        if (r.errore) return risposta({ error: r.errore }, 400, cors);
        if (r.trappola) return risposta({ ok: true }, 200, cors);   // il bot crede di essere iscritto
        const chiave = PREFISSO + r.email;
        if (url.pathname === "/subscribe") {
          // Non si riscrive chi c'e' gia' (conserva la data); la risposta e' la stessa in ogni caso,
          // cosi' dalla pagina non si capisce se un indirizzo era gia' iscritto.
          if ((await env.SUBSCRIBERS.get(chiave)) === null) {
            await env.SUBSCRIBERS.put(chiave, "1", { metadata: { t: new Date().toISOString() } });
          }
        } else {
          await env.SUBSCRIBERS.delete(chiave);
        }
        return risposta({ ok: true }, 200, cors);
      }

      return risposta({ error: "non trovato" }, 404, cors);
    } catch (e) {
      return risposta({ error: "errore del servizio" }, 500, cors);
    }
  },
};
