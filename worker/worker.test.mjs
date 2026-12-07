// Prova del Worker con un KV finto: node --test worker/
import test from "node:test";
import assert from "node:assert/strict";
import worker, { normalizza, ugualiCostante } from "./worker.js";

class KVFinto {
  constructor() { this.dati = new Map(); }
  async get(k) { return this.dati.has(k) ? this.dati.get(k).v : null; }
  async put(k, v, opz = {}) { this.dati.set(k, { v, metadata: opz.metadata || null }); }
  async delete(k) { this.dati.delete(k); }
  async list({ prefix = "", cursor, limit = 1000 } = {}) {
    const tutte = [...this.dati.keys()].filter((k) => k.startsWith(prefix)).sort();
    const da = cursor ? Number(cursor) : 0;
    const keys = tutte.slice(da, da + limit).map((name) => ({ name, metadata: this.dati.get(name).metadata }));
    const fine = da + limit >= tutte.length;
    return { keys, list_complete: fine, cursor: fine ? undefined : String(da + limit) };
  }
}
const ORIGINE = "https://areacriticaprontosoccorso.github.io";
const nuovoEnv = () => ({ SUBSCRIBERS: new KVFinto(), ALLOWED_ORIGIN: ORIGINE, EXPORT_TOKEN: "token-di-prova-lungo-abbastanza" });
const post = (env, percorso, corpo, origin = ORIGINE) =>
  worker.fetch(new Request("https://w.example" + percorso, {
    method: "POST", headers: { "Content-Type": "application/json", ...(origin ? { Origin: origin } : {}) },
    body: typeof corpo === "string" ? corpo : JSON.stringify(corpo),
  }), env);
const esporta = (env, auth) =>
  worker.fetch(new Request("https://w.example/export", { headers: auth ? { Authorization: auth } : {} }), env);

test("normalizza", () => {
  assert.equal(normalizza("  Mario.Rossi@Esempio.IT "), "mario.rossi@esempio.it");
  for (const x of ["", "senza-chiocciola", "a@b", "a b@c.it", null, undefined, "x".repeat(260) + "@a.it"]) assert.equal(normalizza(x), null);
});

test("ugualiCostante", () => {
  assert.ok(ugualiCostante("abc", "abc"));
  assert.ok(!ugualiCostante("abc", "abd"));
  assert.ok(!ugualiCostante("abc", "abcd"));
});

test("iscrizione, doppia iscrizione e cancellazione", async () => {
  const env = nuovoEnv();
  assert.equal((await post(env, "/subscribe", { email: "Mario@Esempio.it" })).status, 200);
  assert.equal((await post(env, "/subscribe", { email: "mario@esempio.it" })).status, 200);
  assert.equal(env.SUBSCRIBERS.dati.size, 1);
  const chiave = "e:mario@esempio.it";
  assert.ok(env.SUBSCRIBERS.dati.get(chiave).metadata.t);
  assert.equal((await post(env, "/unsubscribe", { email: "MARIO@esempio.it" })).status, 200);
  assert.equal(env.SUBSCRIBERS.dati.size, 0);
  assert.equal((await post(env, "/unsubscribe", { email: "mario@esempio.it" })).status, 200);   // gia' cancellato: stesso esito
});

test("rifiuti: email non valida, json rotto, origine sbagliata o assente, corpo enorme", async () => {
  const env = nuovoEnv();
  assert.equal((await post(env, "/subscribe", { email: "no" })).status, 400);
  assert.equal((await post(env, "/subscribe", "{rotto")).status, 400);
  assert.equal((await post(env, "/subscribe", { email: "a@b.it" }, "https://altro.example")).status, 403);
  assert.equal((await post(env, "/subscribe", { email: "a@b.it" }, "")).status, 403);
  assert.equal((await post(env, "/subscribe", "x".repeat(5000))).status, 400);
  assert.equal(env.SUBSCRIBERS.dati.size, 0);
});

test("campo-trappola: risposta ok ma niente salvato", async () => {
  const env = nuovoEnv();
  const r = await post(env, "/subscribe", { email: "bot@esempio.it", website: "http://spam" });
  assert.equal(r.status, 200);
  assert.equal(env.SUBSCRIBERS.dati.size, 0);
});

test("cors: solo la pagina ufficiale", async () => {
  const env = nuovoEnv();
  const ok = await post(env, "/subscribe", { email: "a@b.it" });
  assert.equal(ok.headers.get("Access-Control-Allow-Origin"), ORIGINE);
  const pre = await worker.fetch(new Request("https://w.example/subscribe", { method: "OPTIONS", headers: { Origin: ORIGINE } }), env);
  assert.equal(pre.status, 204);
  const altro = await worker.fetch(new Request("https://w.example/subscribe", { method: "OPTIONS", headers: { Origin: "https://altro.example" } }), env);
  assert.equal(altro.headers.get("Access-Control-Allow-Origin"), null);
});

test("export: serve il token; elenco ordinato e completo anche oltre una pagina", async () => {
  const env = nuovoEnv();
  assert.equal((await esporta(env)).status, 401);
  assert.equal((await esporta(env, "Bearer sbagliato")).status, 401);
  for (let i = 0; i < 2500; i++) await env.SUBSCRIBERS.put(`e:u${String(i).padStart(4, "0")}@esempio.it`, "1");
  await env.SUBSCRIBERS.put("altro:chiave", "x");
  const r = await esporta(env, "Bearer token-di-prova-lungo-abbastanza");
  assert.equal(r.status, 200);
  assert.equal(r.headers.get("Cache-Control"), "no-store");
  const d = await r.json();
  assert.equal(d.count, 2500);
  assert.equal(d.emails[0], "u0000@esempio.it");
  assert.equal(d.emails.at(-1), "u2499@esempio.it");
});

test("export senza EXPORT_TOKEN impostato: sempre rifiutato", async () => {
  const env = nuovoEnv(); delete env.EXPORT_TOKEN;
  assert.equal((await esporta(env, "Bearer ")).status, 401);
  assert.equal((await esporta(env, "Bearer undefined")).status, 401);
});

test("percorso sconosciuto", async () => {
  const r = await worker.fetch(new Request("https://w.example/altro"), nuovoEnv());
  assert.equal(r.status, 404);
});
