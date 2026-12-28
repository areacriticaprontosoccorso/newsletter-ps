# EM Weekly Digest — newsletter-ps

Newsletter settimanale di medicina d'urgenza per il Pronto Soccorso di San Giovanni Bosco, Torino (Area Critica e Pronto Soccorso, ASL Città di Torino).

Ogni lunedì il sistema interroga i feed PubMed di una lista di riviste, filtra e sintetizza gli articoli più rilevanti per il PS con un modello Claude, e distribuisce il risultato per **email** (Gmail, con le schede e il video del podcast di due minuti in allegato) e su **Facebook** (solo il video del podcast, il lunedì, con l'elenco degli articoli: le schede PNG non vanno più sulla Pagina, `FB_SCHEDE = False`).

---

## Cosa fa, in ordine

1. **Raccolta** — per ogni rivista in `RIVISTE` scarica il feed RSS PubMed degli ultimi 7 giorni (`GIORNI_RICERCA`; fallback a 14 se la settimana è troppo povera). Scarta subito i tipi non pertinenti per titolo (`ESCLUSIONI_TITOLO`) e per PublicationType (`PUBTYPE_ESCLUSI`: lettere, editoriali, case report, ecc.).
2. **Filtro** — invia al modello fino a `MAX_CANDIDATI_PROMPT` (150) candidati e ne fa selezionare `ARTICOLI_RICHIESTI` (8): i primi `ARTICOLI_FINALI` (5) vanno nel digest, gli altri 3 restano come **riserva** per rispettare i vincoli.
3. **Composizione** (`componi_digest`) — applica i vincoli editoriali:
   - almeno `MIN_EM_GEN` (2) articoli da riviste di urgenza/generaliste (`GRUPPI_PRIORITARI = {"em", "gen"}`);
   - massimo `MAX_PER_TEMA` (2) articoli sullo stesso tema clinico;
   - se un vincolo impone uno scambio, entra la rivista di **fascia** più alta ed esce quella più bassa (vedi *Fasce editoriali*).
4. **Sintesi** — genera per ogni articolo una sintesi in italiano, la rilevanza per il PS e i limiti dello studio. Assegna il **badge** metodologico (vedi sotto). Se meno di `MINIMO_ARTICOLI` (3) articoli ottengono una sintesi valida, **l'invio viene annullato** (meglio un run fallito e visibile che un digest svuotato).
5. **Distribuzione** — genera le schede PNG con Playwright e il podcast, costruisce l'HTML dell'email, invia l'email ai `DESTINATARI` (schede e video del podcast in allegato) e prepara il post Facebook del lunedì col video del podcast.
6. **Podcast** — prima dell'email, `podcast.py` produce un podcast di due minuti: il video MP4 parte allegato alla mail ed esce nel post Facebook del lunedì (vedi *Podcast settimanale*).

---

## Come gira

Il workflow è `.github/workflows/newsletter.yml` (`python newsletter_rss.py`).

**Non esiste uno `schedule`.** Il trigger è esclusivamente `workflow_dispatch`, chiamato dall'esterno da **cron-job.org**, che invia:

```
POST https://api.github.com/repos/areacriticaprontosoccorso/newsletter-ps/actions/workflows/newsletter.yml/dispatches
body: {"ref": "main"}
```

cron-job.org è configurato su **lunedì 13:00 ora di Roma**. Gestisce lui il fuso e l'ora legale, cosa che i cron di GitHub Actions (solo UTC) non fanno. Questa scelta evita anche la disattivazione automatica del workflow dopo 60 giorni di inattività, che colpisce i cron schedulati di GitHub.

Un `concurrency` group (`newsletter-invio`, `cancel-in-progress: false`) impedisce invii doppi se cron-job.org spara due trigger ravvicinati.

Al termine, il workflow carica sempre (anche in caso di errore) un artifact `digest-<run_number>` con `anteprima_digest.html`, `newsletter.log`, la cartella `immagini/` e `post_facebook.txt`, conservato 14 giorni.

---

## Secrets richiesti

Da impostare in *Settings → Secrets and variables → Actions*. I valori non sono mai nel codice.

| Secret | Uso |
| --- | --- |
| `ANTHROPIC_API_KEY` | Chiamate al modello (filtro + sintesi). Sempre obbligatorio. |
| `GMAIL_USER` | Indirizzo Gmail mittente. |
| `GMAIL_TOKEN` | Token OAuth2 completo (JSON) per l'invio via Gmail. |
| `DESTINATARI` | Indirizzi email separati da virgola. |
| `DESTINATARI_EXTRA` | Facoltativo, stesso formato: si somma a `DESTINATARI` (doppioni contati una volta). Serve ad aggiungere indirizzi senza riscrivere `DESTINATARI`, che GitHub non permette di rileggere. |
| `FB_PAGE_ID` | ID della pagina Facebook. |
| `FB_PAGE_TOKEN` | Page access token Facebook. |
| `GEMINI_API_KEY` | Chiave API Gemini (Google AI Studio) per la voce del podcast. Senza, il podcast salta. |

`GMAIL_USER`, `GMAIL_TOKEN` e `DESTINATARI` sono richiesti solo per l'invio reale: in `DRY_RUN` e `SOLO_FACEBOOK` non vengono controllati (`valida_config`).

---

## Modalità di esecuzione

Entrambe si attivano dagli input del `workflow_dispatch` (avvio manuale da *Actions → Run workflow*) o via variabile d'ambiente (`1`, `true`, `yes`, `si`).

- **`DRY_RUN`** — esegue tutta la pipeline ma **non invia nulla**. Scrive `anteprima_digest.html`, le schede PNG in `immagini/` e le didascalie in `post_facebook.txt`. È il modo per controllare la selezione prima di un invio reale. Nel log compare il *profilo delle fasce* del digest.
- **`SOLO_FACEBOOK`** — pubblica su Facebook ma **non invia l'email**. Ha effetto solo se `DRY_RUN` è spento (la prova a vuoto non pubblica mai).

In locale:

```bash
pip install google-auth-oauthlib==1.4.0 google-auth-httplib2==0.4.0 \
            google-api-python-client==2.198.0 playwright==1.49.0
playwright install --with-deps chromium

DRY_RUN=1 ANTHROPIC_API_KEY=sk-... python newsletter_rss.py
```

---

## Configurazione (`config.py`)

Tutti i parametri stanno in `config.py`. I principali:

**Riviste** — lista `RIVISTE`, ognuna con `nome`, `nlmta`, `issn`, `gruppo` (`em` = urgenza, `gen` = generale, `spec` = specialistica) e `fascia` (1–5). Aggiungere una rivista = aggiungere una riga. Se il feed torna vuoto, quasi sempre l'ISSN è sbagliato (per le riviste solo online provare l'eISSN): il codice logga l'errore invece di far sparire la rivista in silenzio.

**Selezione e vincoli** — `GIORNI_RICERCA` (7), `ARTICOLI_FINALI` (5), `ARTICOLI_RICHIESTI` (8), `MIN_EM_GEN` (2), `MAX_PER_TEMA` (2), `MINIMO_ARTICOLI` (3), `MAX_CANDIDATI_PROMPT` (150).

**Badge metodologici** — assegnati in codice dai PublicationType di PubMed, non chiesti al modello:
- `PUBTYPE_REVISIONE` → badge "revisione" (Review, Systematic Review, Guideline, Consensus…). La *Meta-Analysis* è esclusa apposta: produce stime proprie e può essere "cambia-pratica".
- `PUBTYPE_PRIORITARI` → segnalati al filtro come indizio di qualità (RCT, Meta-Analysis, Multicenter, Fase III, Practice Guideline).

**Modello** — `ANTHROPIC_MODEL = "claude-sonnet-5-6"` (dal 27/12/2026, stesso prezzo). Il ragionamento non si puo' spegnere: si regola con `EFFORT_CLAUDE` (`low`). ⚠️ Rifiuta `temperature`, `top_p`, `top_k` e il prefill.

**Facebook** — `FB_SCHEDE` (False: le schede degli articoli non si pubblicano, sulla Pagina esce solo il video del podcast; True ripristina un post per articolo nei feriali), `FB_API_VERSION` (v21.0), `FB_UN_POST_AL_GIORNO` (True: un articolo per post, non un elenco unico), `FB_ORA` (11), `FB_MINUTO` (0), `FB_GIORNI_FERIALI` (lun–ven), `FB_FUSO` (Europe/Rome). I post vengono programmati sugli slot feriali successivi.

**Branding** — `NOME_NEWSLETTER`, `NOME_SERVIZIO`, `LOGO_URL` (deve essere un URL pubblico: le email non supportano immagini locali o base64), colori.

---

## Podcast settimanale (`podcast.py`)

`podcast.py` è lo stesso file in Newsletter-NIV e newsletter-pocus (copia identica, che sceglie da sola il modulo della newsletter): se lo modifichi, modificalo in tutti e tre.

Ogni lunedì il workflow produce un podcast di circa **due minuti** (al massimo 2'20", `PODCAST_DURATA_MAX`) (una voce, italiano, riviste e termini inglesi in pronuncia inglese): il **video MP4 parte allegato alla mail** ai `DESTINATARI` e il **video** esce su Facebook nel post del primo articolo.

**Quando parte la mail** — l'orario del run lo decide cron-job.org (lunedì 13:00), non il codice. Dentro il run, `newsletter_rss.py` genera schede e podcast (`genera_podcast`, un processo separato) e solo dopo invia la mail: con Gemini la mail esce pochi minuti dopo l'avvio (20–30 con Chatterbox). Se il podcast fallisce, o supera `PODCAST_TIMEOUT_MAIL` (45 minuti), il processo viene chiuso e la mail parte **senza** podcast, come prima. Allegati in ordine di preferenza (`PODCAST_MAIL_ALLEGATI`): il video MP4 (~4 MB) e, se Gmail rifiuta l'invio, l'MP3 (~2 MB), poi nessuno; si scarta ciò che porterebbe gli allegati oltre `MAIL_MAX_MB` (15). La mail si carica con l'endpoint `/upload` di Gmail (`message/rfc822`, fino a 35 MB): il campo `raw` nel JSON reggeva solo pochi MB. Nella mail una riga sotto l'intestazione segnala l'allegato.

1. **Copione** — una chiamata a Claude (`PODCAST_PROMPT`) scrive, dall'archivio del digest, una frase d'**apertura** ("Questa settimana…", inserita prima di "Buon ascolto") e un paragrafo per articolo: disegno, un risultato con il suo confronto, il peso dell'evidenza detto a parole a partire dal badge. Il saluto (`PODCAST_INTRO`) e la chiusura sono fissi. La chiusura è: avvertenza sull'AI e rimando alla newsletter (`PODCAST_CHIUSURA_AVVISO`), **se ci sono corsi in programma** l'invito «Sei un medico d'emergenza-urgenza? Partecipa ai nostri corsi!» (`PODCAST_CHIUSURA_CORSI`), poi il congedo «Alla prossima.» (`PODCAST_CHIUSURA_SALUTI`).
2. **Controllo** — ogni numero del copione deve comparire nell'abstract o nella sintesi dello stesso articolo (ammessi arrotondamenti, e scarti piccoli solo dopo "circa", "oltre", "quasi"); lunghezza fra `PODCAST_PAROLE_MIN` e `PODCAST_PAROLE_MAX`, frasi brevi. Se qualcosa non torna Claude riscrive (massimo 3 tentativi), poi il podcast salta.
3. **Voce** — **Gemini TTS** (API di Google, `PODCAST_MOTORE = "gemini"`, predefinito): voce italiana nativa `PODCAST_GEMINI_VOCE` (Charon), generata in **blocchi di circa 40 secondi** (`PODCAST_GEMINI_PAROLE_BLOCCO`, sezioni intere, tutti con lo stesso modello): in una lettura unica di due minuti il timbro cambiava verso la fine. Lo spettro medio di ogni blocco viene portato su quello del primo (`PODCAST_GEMINI_UNIFORMA`, ±`PODCAST_GEMINI_EQ_MAX_DB` dB) e ogni blocco è tagliato dopo l'ultima parola riconosciuta da Whisper, perché a volte il modello aggiunge rumore in coda. Lo stile è nelle *note di regia* del prompt (`PODCAST_GEMINI_STILE`), separate dalla trascrizione: scritto come frase iniziale, il modello lo leggerebbe ad alta voce. I modelli di `PODCAST_GEMINI_MODELLI` si provano in ordine: se uno non esiste o ha esaurito la quota giornaliera si passa al successivo. In alternativa `PODCAST_MOTORE = "chatterbox"` (variabile di repository `PODCAST_MOTORE`): modello locale sul runner che imita `podcast_voce.wav`, più lento e con accento meno italiano. **Ripiego automatico**: se Gemini non risponde su nessun modello (quota, chiave, blocchi), il podcast si rifà con Chatterbox, stesso copione e nessuna chiamata API in più, ma 20–30 minuti più tardi; `esito.json` lo segnala (`"ripiego": "chatterbox"`). Per spegnerlo, variabile di repository `PODCAST_RIPIEGO = 0`. Chatterbox si installa in un passo separato: se fallisce si perde solo il ripiego.
4. **Verifica** — l'audio viene ritrascritto con Whisper e confrontato col testo; sotto `PODCAST_SOGLIA_WHISPER` si rigenera (fino a `PODCAST_TENTATIVI` volte, tenendo il tentativo migliore). Dalle parole di Whisper si ricava anche l'inizio di ogni articolo, che sincronizza le schede del video.
5. **Uscite** — `podcast/podcast-sNN-AAAA.mp3` con una **sigla** breve in apertura e in chiusura (sintetizzata nel codice, nessun brano esterno; `PODCAST_SIGLA`, livello `PODCAST_SIGLA_DB` sotto la voce), il video `.mp4` (copertina + schede degli articoli che scorrono mentre se ne parla, con **sottotitoli** del copione sincronizzati sulle parole di Whisper, `PODCAST_SOTTOTITOLI`, file `sottotitoli.ass`), `copione.txt` ed `esito.json`: tutto nell'artifact del run.

**Post del lunedì** — è l'unico post Facebook della settimana (`FB_SCHEDE = False`). `newsletter_rss.py` ne salva i dati (`podcast/primo_post.json`) e lo pubblica `python podcast.py pubblica`, subito, nella stessa corsa dei Reel (`FB_PODCAST_SUBITO = True`; con `False` alle `FB_ORA`): video del podcast + didascalia con l'elenco di tutti gli articoli (titolo, badge, rivista, link PubMed), preceduta da `PODCAST_FB_TESTA_ELENCO`. **Se il podcast non è pronto o Facebook rifiuta il video, quella settimana sulla Pagina non esce nulla** (nessun ripiego sull'immagine); con `FB_SCHEDE = True` tornano i post 2–5 delle schede e il ripiego sull'immagine. Anche il messaggio per il gruppo (`post_gruppo.txt`) viene scritto qui, col link al post. **Controllo del video:** dopo il caricamento `podcast.py` legge da Facebook durata e stato del video e li confronta col file; se Facebook lo ha tagliato o l'elaborazione è fallita, lo elimina e lo ricarica una volta con il caricamento a blocchi (`carica_video_a_blocchi`). Se non si riesce, il log scrive `[ERROR] Podcast: ...` (quindi l'email di avviso) con cosa fare a mano. Se la durata non si legge, non si ricarica (per non duplicare): resta un `[WARNING]`.

**Tempi e costi** — con Gemini pochi minuti per corsa. Costi API: una chiamata a Claude per il copione (pochi centesimi) e 1–3 richieste a Gemini TTS. Il piano gratuito di Gemini concede **10 richieste al giorno per modello**: basta per una puntata settimanale, ma le prove nello stesso giorno lo consumano; con la fatturazione attiva il costo è circa 0,04 $ al minuto di audio. I minuti di GitHub Actions su repo pubblico sono gratuiti.

**Disattivarlo** — input `podcast` del *Run workflow* su `false`, oppure `PODCAST_ABILITATO = False` in `config.py`: tutto torna esattamente come prima.

**Prova in locale** con un copione già scritto (salta Claude):

```bash
pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cpu
pip install chatterbox-tts==0.1.7 faster-whisper==1.2.1 num2words==0.5.14 pyloudnorm==0.2.0 soundfile "setuptools<81"
DRY_RUN=1 python podcast.py genera --archivio archivio/digest-s44-2026.json --copione copione.json
DRY_RUN=1 python podcast.py pubblica     # scrive solo post_facebook_podcast.txt
```

---

## Auguri a tempo

`AUGURI_TESTO` in `config.py` compare solo nelle uscite fra `AUGURI_DAL` e `AUGURI_AL` (giorni compresi,
ora di Roma), poi sparisce da solo: detto dalla voce del podcast in apertura e in chiusura, scritto sulla
copertina del video e sulla prima immagine di Instagram, in testa alla mail e alle didascalie social.
Per riusarlo basta cambiare testo e date; `AUGURI_TESTO = ""` lo spegne.

Periodi successivi in `AUGURI_ALTRI`: dall\'1 al 14 gennaio 2027 il testo è «Buon 2027…» con la GIF `auguri/capodanno.gif`, in testa alla mail, prima immagine del carosello, primi 3 secondi di Reel e video del podcast (`auguri_gif.py`, uguale nei tre repository) e, per POCUS e NIV, prima della newsletter su Telegram.

## Trappole note

- **Token Gmail OAuth scaduto** — se l'app OAuth di Google è in modalità *Testing*, il refresh token scade dopo 7 giorni. Serve pubblicare l'app (o rigenerare il token). È stata la causa di invii falliti in passato.
- **Cron GitHub disattivato** — i cron schedulati di GitHub Actions si autodisabilitano dopo 60 giorni di inattività del repo. Per questo lo scheduling è delegato a cron-job.org via `workflow_dispatch`.
- **ID pagina Facebook via portfolio** — l'ID pagina si ottiene interrogando l'API tramite l'ID del business portfolio, non direttamente.
- **API Gruppi Facebook deprecata** (aprile 2024) — la pubblicazione nei gruppi è solo manuale. `post_facebook.txt` esiste anche per copiare a mano la didascalia in un gruppo.
- **Installazione Playwright fragile** — in CI conviene `timeout-minutes` e `continue-on-error` sullo step di install per non bloccare l'invio del lunedì.
- **`claude-sonnet-5-6` e `temperature`/prefill, o `thinking: disabled`/`between_tools`** — HTTP 400 garantito.
- **Podcast: quota e blocchi di Gemini** — oltre la quota il server risponde 429 (si passa al modello successivo); a volte risponde senza audio con `finishReason: SAFETY` anche su testi innocui (si riprova). Con Chatterbox invece: ~6 GB di RAM e circa 17 minuti per podcast sul runner. Oltre `PODCAST_TIMEOUT_MAIL` viene interrotto: la mail parte senza podcast e su Facebook quella settimana non esce nulla. Le dipendenze si installano **prima** di *Esegui newsletter*; se quel passo fallisce, la newsletter non tenta nemmeno il podcast.
- **Podcast: video su Facebook** — il caricamento usa `graph-video.facebook.com` con lo stesso token della Pagina (permesso `pages_manage_posts`). Se Facebook rifiuta il video, il log riporta l'errore e il post non esce (con `FB_SCHEDE = False` non c'è ripiego sull'immagine).
- **Modello Sonnet** — le versioni delle librerie Google sono pinnate nel workflow apposta: un loro breaking change non deve poter bloccare l'invio.

---

## File del repo

| File | Ruolo |
| --- | --- |
| `newsletter_rss.py` | Pipeline completa (raccolta → filtro → sintesi → email/Facebook). |
| `config.py` | Tutti i parametri: riviste, vincoli, prompt, secrets, branding. |
| `.github/workflows/newsletter.yml` | Workflow `workflow_dispatch` (chiamato da cron-job.org). |
| `podcast.py` | Podcast settimanale (copione, voce, video) e post Facebook del lunedì. |
| `podcast_voce.wav` | Campione di voce imitato da Chatterbox (usato solo con `PODCAST_MOTORE = "chatterbox"`). |
| `logo.jpg` | Logo referenziato da `LOGO_URL` nelle email. |
| `logo-medicina-urgenza.png` | Logo usato nella copertina del video del podcast. |

## Fasce editoriali

Il campo `fascia` (1–5, 5 = massimo) è un peso editoriale, **non** l'impact factor grezzo: usare l'IF come numero (NEJM ~96 contro Ann Emerg Med ~5) schiaccerebbe le riviste di urgenza, l'opposto di ciò che serve al digest. La fascia interviene **solo negli spareggi di composizione**: non entra nel prompt di filtro, non tocca il taglio dei candidati e non riordina mai il digest finale, che resta in ordine di rilevanza deciso dal modello. Nella maggior parte dei run non ha alcun effetto; quando interviene, il log riporta lo scambio e il profilo delle fasce.

## Avvisi dei corsi (POCUS e NIV)

Le locandine dei corsi POCUS e NIV compaiono in cima alla mail, e in un post Facebook (programmato alle 14:30). **Una locandina a settimana, a turno**:
`turno: 0` = POCUS, `turno: 1` = NIV, con `ogni_settimane: 2`. Si parte lunedì 9/11/2026
con POCUS, poi NIV il 16/11, e così via; nell'ultima uscita prima di un corso (7 giorni o meno)
quel corso compare comunque. Si gestiscono da **`corsi.json`** (stesso formato di POCUS e NIV,
più il campo `turno`); le locandine stanno in `locandine/`. Dopo l'ultimo giorno di un corso
l'avviso sparisce da solo. Un errore nel file non blocca l'invio: `python corsi.py` lo controlla.

Il **video del podcast** chiude così: durante l'avvertenza resta la copertina; quando la voce dice l'invito ai corsi compaiono le locandine di tutti i corsi in corso (POCUS e NIV), con l'invito scritto in testa («Date, sede e iscrizioni nella newsletter» sotto) e una fascia scura libera in fondo per i sottotitoli. Restano fino alla fine di saluti e sigla, dividendosi il tempo (almeno 3,5 s ciascuna; se la voce è più corta, l'audio si allunga con una pausa). L'istante dell'invito viene dai tempi delle parole (Whisper), o da una stima sui caratteri. Poi, sempre per ultima, la diapositiva con i tre loghi (`PODCAST_LOGHI` = `loghi/chiusura.png`) per `PODCAST_LOCANDINA_SEC` = 5 secondi, in silenzio; compare anche senza locandine. Senza corsi in programma la voce non fa l'invito e restano copertina e loghi. L'MP3 resta com'è.

## Avvisi per email (errori e invii incompleti)

Alla fine di ogni run (`avviso.py`, ultimo passo del workflow) il log del run viene letto e, **solo se qualcosa è andato storto**, parte un'email a `AVVISI_EMAIL`. Se va tutto bene non arriva nulla. Conta come problema: il job fallito, le righe `ERROR` del log, e le righe `WARNING` che dicono che qualcosa non è uscito («non pubblicato», «fallito», «non programmato»...). I tentativi ripetuti («tentativo 1/3») non contano. Nell'email: le righe da guardare (senza token né indirizzi) e il link al run.

Serve il secret `AVVISI_EMAIL` (l'indirizzo che riceve gli avvisi; senza, l'avviso va all'indirizzo mittente della newsletter). Non partono nelle prove (`dry_run`, `solo_*`). Un avviso che non riesce a partire non fa mai fallire il run. `avviso.py` è una copia identica nei tre repo (EM, POCUS, NIV): se lo modifichi, modificalo in tutti e tre.

## Monitor (`monitor.py`, workflow «Monitor newsletter»)

Gira da questo repo perché qui stanno tutti i secret, ma riguarda le tre newsletter (EM, POCUS, NIV). Due compiti, via email a `AVVISI_EMAIL`:

- **Controllo dell'avvio** (lunedì, mercoledì e venerdì alle 12:30, ora di Roma d'inverno): verifica che il run del giorno sia partito (cron-job.org che non spara), riuscito e non bloccato (oltre 120 minuti per EM, 40 per POCUS e NIV). Se è tutto regolare non scrive; se ripartito a mano e riuscito, va bene.
- **Statistiche della settimana** (domenica alle 18:00): iscritti di POCUS e NIV (totale, nuovi, disiscritti stimati dalla storia di `subscribers.json`), destinatari di EM (solo il totale: la lista è un secret e non ha storia), e per ogni post Instagram e Facebook della settimana visualizzazioni, copertura, salvataggi, condivisioni, like e commenti. L'email contiene solo conteggi, mai indirizzi.

Si lanciano anche a mano: Actions → *Monitor newsletter* → *Run workflow* → `statistiche` o `controlla`.

**Permessi per le statistiche.** Per visualizzazioni, copertura, salvataggi e condivisioni su Instagram il token deve avere `instagram_manage_insights` (oltre a `pages_read_engagement`); per le visualizzazioni dei post Facebook, `read_insights`. Se mancano, l'email lo dice e mostra comunque like, commenti e reazioni. Le metriche cambiano spesso: quelle non lette compaiono come «n/d» senza far fallire nulla.

## Instagram

Il lunedì, dopo la mail, esce su Instagram **un carosello** con la copertina del podcast, le schede degli articoli e le locandine di **entrambi** i corsi (POCUS e NIV). Le diapositive sono
JPEG 4:5 (1080x1350): le schede e le locandine stanno intere, con bande bianche ai lati. Nel testo
ci sono l'elenco degli articoli, i corsi in programma e `www.ecm.unito.it`; la didascalia rispetta i
limiti di Instagram (2200 caratteri, 30 hashtag). La locandina esce ogni settimana, a prescindere
dalla frequenza dell'avviso su Telegram e in mail.

**Schede essenziali.** Le schede di Instagram sono diverse da quelle della mail e di Facebook: solo
numero, tipo di studio, rivista e data, titolo (in italiano) e il riquadro «Perché conta» (la rilevanza;
in mancanza, la prima frase della sintesi), con il PubMed ID. I caratteri si adattano da soli alla
lunghezza del titolo. Il codice è `instagram.py` (`dati_scheda`, `html_scheda`, `genera_schede`).

**Loghi in chiusura.** L'ultima diapositiva del carosello e l'ultima dei Reel (3 s; anche in coda all'estratto del podcast, in EM) è sempre `loghi/chiusura.png`, con i tre loghi (Medicina d'Emergenza-Urgenza, Pronto Soccorso Area Critica, Emergency Ultrasound School Turin). Per cambiarla basta sostituire il file (1080x1350); `IG_LOGHI` in `config.py` ne indica il percorso.

**Invito sulle locandine dei Reel.** `REEL_INVITO_LOCANDINA` e `REEL_INVITO_SOTTO` in `config.py`; vuoto = nessuna scritta. Qui è spento (`REEL_INVITO_LOCANDINA = ""`): il podcast di EM ha già l'invito, detto a voce e scritto sulle locandine; scrivi la frase in `config.py` per averla anche nei Reel. Il codice è `diapositive_reel` in `instagram.py`.

**Musica.** Il Reel delle schede ha la musica se nel repo c'è `musica/sottofondo.mp3` (`IG_MUSICA`); allora in fondo alla didascalia del Reel va il credito `IG_MUSICA_CREDITO` (licenza CC BY: l'autore va citato). Senza il file il Reel resta muto e senza credito. Il podcast ha un tappeto musicale sotto la voce se c'è `musica/podcast.mp3` (`PODCAST_MUSICA`), `PODCAST_MUSICA_DB` = −24 LU sotto la voce, in ciclo, con dissolvenze; il credito `PODCAST_MUSICA_CREDITO` va nella descrizione del video e del Reel del podcast.

Alla fine di ogni blocco `togli_fruscio_in_coda` azzera gli eventuali colpi di fruscio forti quanto la voce (solo negli ultimi 1,5 s del blocco; la durata non cambia).

**Controllo della voce (Gemini).** Se Gemini legge ad alta voce le note di regia (`PODCAST_GEMINI_STILE`), il blocco si rigenera con il solo testo, senza istruzioni; se Gemini dice qualcosa prima del testo (istruzioni lette), quel pezzo si taglia dai tempi delle parole; se succede in tutti i tentativi, o se il parlato complessivo è troppo diverso dal copione (media dei blocchi, o anche un solo blocco, sotto `PODCAST_SOGLIA_MINIMA` = 0,75, o una sola sezione sotto `PODCAST_SOGLIA_SEZIONE` = 0,65), la voce si scarta: EM passa alla voce di riserva (Chatterbox), che a sua volta si scarta se una frase resta sotto 0,75 dopo i tentativi: allora la newsletter esce senza podcast. Prima della normalizzazione la voce passa da un filtro passa-alto e da una riduzione del rumore (`PODCAST_PULIZIA`). Poi si tolgono i lampi di rumore (soffi a banda larga forti come la voce) e gli schiocchi isolati alle giunture dei blocchi: diventano silenzio, la durata non cambia (`silenzia_rumori`).

**Reel del podcast: intero su Instagram.** Su Instagram esce il podcast intero, in verticale 9:16 (l'API accetta Reel fino a 15 minuti); su Facebook e negli Short di YouTube resta l'estratto descritto sotto, perché Facebook non accetta Reel oltre 90 s. `IG_PODCAST_INTERO = False` torna all'estratto anche su Instagram.

**Reel del podcast: saluti sui loghi.** L'estratto si taglia a fine sezione e poi, sopra i loghi, si sentono i saluti finali del podcast (invito ai corsi se c'è, «Alla prossima», sigla): i loghi durano quanto i saluti e l'estratto si accorcia di conseguenza, così il Reel resta entro 90 s. I tempi vengono da `saluti` nell'esito del podcast; se mancano, restano i 3 s di loghi in silenzio.

**Ripubblicare solo i Reel falliti.** Actions → EM Weekly Digest → *Run workflow* → spunta **ripubblica_reel**. Scarica l'artifact dell'ultima corsa vera di questa settimana (o della corsa `run_id`), rimette archivio, schede e podcast di quella corsa, rifà i Reel con il codice attuale e pubblica solo le voci di **ripubblica_cosa** (predefinite: `ig_schede,ig_podcast`; ammesse anche `fb_podcast`, `fb_schede`, `x`, `carosello`). ⚠️ Ogni voce si ripubblica ogni volta che la scegli: non rimettere `fb_podcast` se il Reel è già uscito su Facebook, altrimenti sulla Pagina compaiono i doppioni. Niente mail, Telegram, post di Facebook o podcast nuovo; nessuna chiamata a Claude o Gemini. Con **dry_run** prepara i file senza pubblicare. Codice: `ripubblica.py`; in `instagram.py` le voci passano da `cfg.SOLO_REEL`.

**Reel delle schede.** Subito dopo il carosello esce un Reel 9:16 con le stesse diapositive, una dopo
l'altra: 3 s la copertina, da 5 a 8 s ogni scheda (secondo le parole da leggere), 4 s ogni locandina.
Le diapositive stanno in un riquadro 4:5 sotto i 240 px di sopra, che l'app copre col profilo. Senza
musica: se esiste il file `IG_MUSICA` (`musica/sottofondo.mp3` nel repo), viene messo sotto, a volume
basso e con dissolvenza finale. Va scelta una traccia senza diritti d'autore e con licenza che consenta
l'uso commerciale. `IG_REEL_SCHEDE = False` in `config.py` spegne il Reel.
Il Reel si carica con l'upload «resumable» dell'API (`rupload.facebook.com`), senza indirizzi pubblici.
Non è stato provato con l'API reale (nei test è simulata): se il primo Reel non esce, nel log cerca
«Instagram: Reel non pubblicato». Se Instagram non riesce a elaborare il video (`ProcessingFailedError`), il Reel si riprova una volta con un contenitore nuovo dopo 30 s; la pubblicazione non si ripete mai, quindi niente doppioni. Il log dice in che fase è fallito (creazione, caricamento, elaborazione, pubblicazione). Se i tre tentativi del caricamento diretto falliscono, il Reel si riprova **da un indirizzo pubblico**: il file sta pochi minuti come allegato di una release temporanea del repository (`reel-temp-…`, cancellata subito dopo, anche se Instagram rifiuta) e Instagram lo scarica da lì (serve `contents: write` nel workflow, già impostato; si spegne con la variabile `REEL_URL_GITHUB=0`). Se anche questa fallisce, ultimo tentativo dall'indirizzo del video su Facebook. Il log riporta il motivo dettagliato di Meta («stato del contenitore …», codice 2207076 = caricamento fallito lato Meta, non documentato).

**Reel del podcast (solo EM).** Subito dopo gli altri esce un Reel con un estratto del podcast: dal video
già montato (`podcast/…mp4`) si prende l'inizio, tagliato alla fine della sezione (intro o articolo) che
cade fra 45 e 90 s, la più vicina a 75 s (senza sezioni, 75 s); video 4:5 nel riquadro 9:16 con lo
stesso fotogramma sfocato attorno, dissolvenza finale di immagine e voce. Il tempo delle sezioni è in
`podcast/esito.json` (`sezioni`). `IG_REEL_PODCAST = False` lo spegne. Didascalia: `IG_PODCAST_INTESTAZIONE`.

**Reel anche su Facebook.** Gli stessi due video (Reel delle schede ed estratto del podcast) escono anche sulla Pagina Facebook, subito dopo quelli di Instagram, con `FB_PAGE_ID` e `FB_PAGE_TOKEN` (il token dei post: deve avere `pages_manage_posts`). Nella descrizione la frase «dal link in bio» viene tolta (EM non ha una pagina di iscrizione; se l'avesse, va in `FB_REEL_INVITO`). Il Reel del podcast è dichiarato «generato con IA» (voce sintetica). Facebook accetta Reel da 3 a 90 s: l'estratto del podcast è tagliato a 87 s al massimo, più 3 s di loghi. `FB_REEL = False` in `config.py` li spegne. Escono insieme a Instagram, quindi non con `solo_facebook`; in `dry_run` salvano la descrizione in `instagram/descrizione-reel-facebook-*.txt`. Il codice è `pubblica_reel_facebook` in `instagram.py`. Non provato con l'API reale: se un Reel non esce, nel log cerca «Facebook: Reel non pubblicato».

**Post su X.** Dopo il Reel su Instagram e su Facebook, il Reel delle schede (non l'estratto del podcast) esce anche su X (`x_social.py`): un post con il video e un testo breve (titolo e settimana, tre hashtag, niente link: X fa pagare di più i post con link). Account unico per tutte e tre le newsletter. Servono quattro secret del repo, le chiavi dell'app X con permesso di scrittura (autenticazione OAuth 1.0a, chiavi che non scadono): `X_API_KEY`, `X_API_SECRET`, `X_ACCESS_TOKEN`, `X_ACCESS_SECRET`. Senza, X viene saltato senza errori. X addebita ogni post sui crediti dell'app (circa 0,015 $ per un post senza link, secondo il listino del 2026: da verificare su developer.x.com); a crediti finiti il post non esce e il log riporta l'errore. `X_REEL = False` in `config.py` lo spegne; `X_HASHTAG` e `X_INVITO` cambiano hashtag e riga d'invito. Non parte con `solo_instagram`; in `dry_run` il testo finisce in `instagram/testo-x.txt`. Non provato con l'API reale (nei test è simulata): se il post non esce, nel log cerca «X: post non pubblicato».

Serve un account Instagram **Business o Creator collegato alla Pagina Facebook**, e tre secret del repo:
`FB_PAGE_ID`, `FB_PAGE_TOKEN` (il token deve avere i permessi `instagram_basic`,
`instagram_content_publish` e `pages_read_engagement`) e `IG_USER_ID` (l'ID dell'account Instagram).
Facoltativo: `IG_PAGE_TOKEN`, un token solo per Instagram; se c'è si usa quello e `FB_PAGE_TOKEN`
(i post Facebook) non va toccato, altrimenti Instagram usa `FB_PAGE_TOKEN`.
Senza `IG_USER_ID` non succede nulla; `IG_ABILITATO=0` lo spegne. Le diapositive passano dalla Pagina
come foto **non pubblicate** (Instagram scarica da lì l'indirizzo pubblico): nulla compare su Facebook.
Un errore Instagram non blocca mai l'invio. Con `dry_run` non si chiama nessuna API: diapositive, Reel (`reel-schede.mp4`, `reel-podcast.mp4`) e didascalia finiscono nell'artefatto del run (cartella `instagram/`). Il codice sta in `instagram.py`.

## YouTube

Ogni lunedì escono su YouTube il **podcast completo** e due **Shorts**: le schede degli articoli e l'estratto del podcast (gli stessi Reel di Instagram). Moduli: `youtube.py` (caricamento con la YouTube Data API v3, solo libreria standard) e `youtube_autorizza.py` (si usa una volta sola). Sono uguali nei tre repository; si spegne con `YT_ABILITATO = False` in `config.py`. Titoli e tag: `YT_TITOLI`, `YT_TAGS`, `YT_PRIVACY` (predefinita `public`). Se i secret mancano, YouTube viene saltato in silenzio. Un errore compare nel log come `[ERROR] YouTube: ...` e quindi nell'email di avviso, senza fermare il resto.

**Da fare una volta sola.**
1. Google Cloud Console (va bene il progetto di Gmail) → *API e servizi* → *Libreria* → abilita **YouTube Data API v3**.
2. *Schermata consenso OAuth* → stato **In produzione** (in «Test» il token scade dopo 7 giorni, come per Gmail).
3. *Credenziali* → *ID client OAuth* → tipo **App desktop** → scarica il JSON.
4. Sul tuo computer: `pip install google-auth-oauthlib`, poi `python youtube_autorizza.py client_secret.json`; accedi con l'account proprietario del **canale** YouTube. Lo script stampa `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.
5. Salvali come secret in Settings → Secrets and variables → Actions.

**Limiti.**
- **Video privati.** Un progetto Google non verificato da YouTube ha i video caricati dall'API *bloccati come privati*. Il log lo segnala dopo ogni caricamento («il video è PRIVATE invece di PUBLIC»). Per sbloccarli si compila il modulo *YouTube API Services Audit* (si cerca con questo nome nella documentazione di YouTube); nel frattempo si rendono pubblici a mano da YouTube Studio.
- **Quota.** Ogni caricamento costa 1600 unità su 10.000 al giorno: circa 6 video al giorno. Il lunedì sono 3 video (4800 unità).
- **Shorts.** Un Short è un video verticale fino a 3 minuti: i Reel (9:16) lo sono e portano `#Shorts` in descrizione. Il podcast completo esce come video normale, con la dichiarazione «contenuto generato con IA» (voce sintetica).
- **Ripubblicare.** Le voci `yt_schede`, `yt_podcast`, `yt_completo` si scelgono anche nell'opzione *ripubblica_cosa*; come per le altre, ogni voce scelta viene ripubblicata (doppioni se già uscita).

## Podcast non uscito: come recuperarlo

Se la newsletter è partita senza podcast: Actions → EM Weekly Digest → *Run workflow* → spunta **rigenera_podcast** e scrivi in **run_id** il numero della corsa (dall'indirizzo della pagina del run). Riprende articoli e schede di quella corsa, rifà la voce (il copione lo scrive Claude solo se non era stato salvato), **rimanda la mail a tutti i destinatari con il podcast allegato** e lo pubblica su Facebook e Instagram. Se la voce viene scartata non parte nulla.

`installa_ffmpeg.sh` (identico in EM, POCUS e NIV) prova i pacchetti di Ubuntu con un tempo massimo e, se il server è lento, usa la versione pronta da GitHub.

## LinkedIn (profilo personale)

Il **podcast completo** esce anche sul tuo profilo LinkedIn, con lo stesso testo dei Reel e la nota «Voce generata con intelligenza artificiale». Moduli: `linkedin.py` (Videos API e Posts API, solo libreria standard) e `linkedin_autorizza.py`, uguali nei tre repository. Si spegne con `LI_ABILITATO = False`; senza i secret LinkedIn viene saltato. Nella ripubblicazione la voce è `li_podcast`.

**Da fare una volta.**
1. Su https://www.linkedin.com/developers/apps → *Create app*. Va associata a una pagina LinkedIn di cui sei amministratore; pubblica comunque sul tuo profilo.
2. Scheda *Products*: aggiungi **Share on LinkedIn** e **Sign In with LinkedIn using OpenID Connect**. Sono self-serve, senza revisione.
3. Scheda *Auth*: in *Authorized redirect URLs* aggiungi `http://localhost:8765/callback`; copia *Client ID* e *Primary Client Secret*.
4. Sul tuo computer: `python linkedin_autorizza.py CLIENT_ID CLIENT_SECRET` (nessuna libreria da installare). Accedi a LinkedIn nel browser e consenti. Lo script stampa `LINKEDIN_TOKEN`, `LINKEDIN_AUTORE`, `LINKEDIN_SCADENZA`.
5. Salvali come secret **dell'organizzazione** (areacriticaprontosoccorso → *Settings* → *Secrets and variables* → *Actions*), così valgono per i tre repository.

**Ogni due mesi.** Il token di LinkedIn dura 60 giorni e, per le app non approvate da LinkedIn, non si rinnova da solo. Dieci giorni prima della scadenza arriva l'**avviso per email**: rifai il punto 4 e aggiorna `LINKEDIN_TOKEN` e `LINKEDIN_SCADENZA`. Se il token scade, LinkedIn viene saltato (con avviso) e il resto esce normalmente.
