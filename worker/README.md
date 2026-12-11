# Iscrizione alla newsletter EM — guida passo passo

Come per POCUS e NIV: una pagina (`index.html`, su GitHub Pages) con i due pannelli *Iscriviti* e
*Disiscrizione*, che parla con un Worker di Cloudflare. **Differenza: gli iscritti stanno solo nel KV di
Cloudflare. Nessun file con gli indirizzi esiste su GitHub, né ora né nella cronologia.**

```
pagina (GitHub Pages) ──POST /subscribe, /unsubscribe──▶ Worker ──▶ KV (privato, Cloudflare)
workflow dell'invio  ──GET /export + token─────────────▶ Worker ──▶ elenco → Bcc della mail
```

Tutto questo è **preparato e non collegato**: la newsletter continua a usare il secret `DESTINATARI`
finché non si fa il passo 7.

## 1. Il KV
Cloudflare → *Workers & Pages* → *KV* → *Create a namespace* → nome `newsletter-em-iscritti`.
Copia l'**ID** del namespace e scrivilo in `worker/wrangler.toml` (riga `id = ...`).

## 2. Il token dell'elenco
Serve una parola d'ordine lunga, che conoscono solo il Worker e il workflow. Generala **sul tuo computer**:

```
python -c "import secrets; print(secrets.token_hex(32))"
```

Non incollarla in chat, in un file del repo o nel log. Si usa due volte, identica: nel Worker come secret
`EXPORT_TOKEN` (passo 3) e su GitHub come secret `ISCRITTI_TOKEN` (passo 7).

## 3. Il Worker
**Dal sito di Cloudflare, senza installare nulla**
1. *Workers & Pages* → *Create* → *Create Worker* → nome **`newsletter-em`** → *Deploy*.
2. *Edit code* → cancella il contenuto, incolla tutto `worker/worker.js` → *Deploy*.
3. *Settings* → *Bindings* → *Add* → *KV namespace*: variabile **`SUBSCRIBERS`**, namespace `newsletter-em-iscritti`.
4. *Settings* → *Variables and Secrets* → *Add*: tipo *Text*, nome **`ALLOWED_ORIGIN`**,
   valore `https://areacriticaprontosoccorso.github.io` (senza barra finale).
5. Stessa schermata → *Add*: tipo **Secret**, nome **`EXPORT_TOKEN`**, il token del passo 2.

L'indirizzo sarà `https://newsletter-em.areacriticaprontosoccorso.workers.dev` (lo stesso account di POCUS e NIV).
Se il nome del Worker fosse diverso, cambia `WORKER_URL` in `index.html`.

**Oppure da terminale** (con Node): `cd worker && npx wrangler deploy`, poi
`npx wrangler secret put EXPORT_TOKEN`.

## 4. La pagina
Su GitHub: repo `newsletter-ps` → *Settings* → *Pages* → *Deploy from a branch* → `main` / `(root)`.
Dopo un minuto la pagina è su `https://areacriticaprontosoccorso.github.io/newsletter-ps/`.
Il file `index.html` e il logo sono già nel repo.

## 5. Protezione dagli abusi
Nel Worker: solo la pagina ufficiale può iscrivere (controllo dell'origine e CORS), campo-trappola per i bot,
validazione dell'indirizzo, risposta identica se l'indirizzo c'era già. In più, consigliato su Cloudflare:
*Security* → *WAF* → *Rate limiting rules* → per il dominio `newsletter-em.…workers.dev`, per esempio
10 richieste ogni 10 secondi per IP, azione *Block*. Non ha costi sul piano gratuito per una regola.

## 6. Portare gli iscritti di oggi
Gli indirizzi che ricevono la newsletter ora sono nel secret `DESTINATARI`.
1. Il valore di un secret di GitHub non si può rileggere: prendi l'elenco da dove lo hai scritto
   (o ricostruiscilo) e mettilo in un file `iscritti.txt` sul tuo computer, uno per riga.
2. `python worker/prepara_import.py iscritti.txt` → crea `kv-bulk.json` (stampa solo i conteggi).
3. `cd worker && npx wrangler kv bulk put ../kv-bulk.json --binding SUBSCRIBERS --remote`
4. Cancella `iscritti.txt` e `kv-bulk.json` (sono anche nel `.gitignore`).

Alternativa: lasciare `DESTINATARI` come elenco fisso. Il codice li unisce agli iscritti senza doppioni,
quindi si può anche non importare nulla e avere i vecchi indirizzi «fissi» e i nuovi nel KV.

## 7. Collegare l'invio (da fare solo quando decidi)
1. GitHub → *Settings* → *Secrets and variables* → *Actions*: secret `ISCRITTI_TOKEN` (il token del passo 2);
   *variable* `ISCRITTI_URL` = l'indirizzo del Worker.
2. `.github/workflows/newsletter.yml`, nel blocco `env:` dell'invio, accanto a `DESTINATARI`:
   ```yaml
   ISCRITTI_URL: ${{ vars.ISCRITTI_URL }}
   ISCRITTI_TOKEN: ${{ secrets.ISCRITTI_TOKEN }}
   ```
   (lo stesso in `monitor.yml` se vuoi il conteggio degli iscritti nelle statistiche).
3. `newsletter_rss.py`: in cima `import iscritti` e, prima dell'invio e del conteggio, una riga:
   ```python
   cfg.DESTINATARI = iscritti.destinatari_completi(cfg.DESTINATARI)
   ```
4. In fondo alla mail, accanto agli altri link, come POCUS e NIV:
   `<a href="{cfg.NEWSLETTER_PAGE_URL}#unsub">Disiscriviti</a>`, con in `config.py`
   `NEWSLETTER_PAGE_URL = "https://areacriticaprontosoccorso.github.io/newsletter-ps/"`.
5. In `monitor.py` `conta_destinatari_em` oggi conta le voci del secret: va fatta contare anche gli iscritti.

Se lo scarico dell'elenco fallisce (rete, token sbagliato), la newsletter parte lo stesso verso i soli
destinatari fissi e nel log c'è un `ERROR` («Iscritti non scaricati»): `avviso.py` ti scrive.

## 8. Prove
- `node --test worker/worker.test.mjs` e `python -m unittest tests.test_iscritti`: tutto senza rete.
- Dal sito, dopo il deploy: iscriviti con un tuo indirizzo di prova dalla pagina; poi
  `curl -H "Authorization: Bearer $TOKEN" https://newsletter-em.areacriticaprontosoccorso.workers.dev/export`
  deve mostrarlo; poi disiscriviti dalla pagina e rifai il comando.
  Senza il token, `/export` risponde 401.

## Limiti da conoscere
- **Nessuna conferma per email** (come POCUS e NIV): chiunque può iscrivere un indirizzo altrui.
  Una conferma («clicca per confermare») richiederebbe che il Worker spedisca una mail: si può aggiungere.
- **La disiscrizione è per indirizzo**: chi conosce un indirizzo può cancellarlo. La mail parte in Bcc a tutti,
  quindi non può contenere un link personale firmato.
- KV, piano gratuito: 1.000 scritture e 100.000 letture al giorno. Bastano di molto.
- Gli indirizzi non sono cifrati nel KV, ma sono visibili solo a chi accede al tuo account Cloudflare.
