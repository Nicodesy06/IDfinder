# DJ ID HUNTER — IMPLEMENTATION-READY MASTER PROMPT
**Specifiche unificate v3 · Ricerca documentale anticipata al 5 dicembre 2026**

## 0. Istruzione iniziale a Claude Code: IMPLEMENTATION FIRST

Agisci come lead engineer full-stack, specialista audio DSP/MIR, desktop release engineer e product designer. Costruisci DJ ID Hunter, software open source gratuito per identificare brani nei DJ set, organizzare il digging e creare playlist. La ricerca comparativa preliminare è già stata svolta: le scelte e i riferimenti approvati sono in questo documento. Non ripetere una ricerca generale, non valutare nuovamente tutti gli stack, non clonare repository concorrenti e non iniziare con una relazione teorica. Questo documento sostituisce le precedenti 46 sezioni, conservandone i requisiti funzionali essenziali, ma riduce ridondanze e alternative tecniche.

**Prima azione:** ispeziona la cartella corrente, il sistema operativo, Git e gli strumenti installati. Preserva eventuale codice esistente. Crea `CLAUDE.md` sintetico (regole permanenti, max 100 righe), `PROGRESS.md` e una checklist in `docs/ACCEPTANCE.md`; poi scrivi ed esegui codice. Entro il primo incremento devi avere una pipeline audio locale eseguibile, con risultati persistenti e test riproducibili. Non dichiarare una fase completata se non hai eseguito i test pertinenti.

Usa gli URL della sezione 16 solo per risolvere un problema concreto, verificare condizioni di utilizzo/redistribuzione prima di attivare un provider, o consultare la firma di una funzione. La verifica di import, dipendenze, licenze effettivamente distribuite, credenziali, eseguibili e comportamento reale non è sostituibile con la ricerca documentale. Non rieseguire l'audit generale. Se emerge un blocco, documentalo in massimo poche righe, prova il fallback indicato, continua sulle funzioni indipendenti. Niente richieste di autorizzazione per modifiche locali reversibili; chiedila per operazioni distruttive, acquisti, credenziali, pubblicazioni e modifiche di sicurezza o di sistema. Non inventare risultati.

## 1. Obiettivo del prodotto e vincoli

Input: link SoundCloud, YouTube, facoltativamente Mixcloud; file MP3, WAV, FLAC, M4A, AAC, AIFF, OGG, OPUS; batch di URL/file e TXT/CSV. Output: tracklist con artista, titolo, versione, timestamp, evidenze, label, anno, BPM, tonalità, link di ascolto/acquisto, disponibilità e confidenza; archivio globale, Unknown ID Library, Universal Playlist e Playlist Builder per oltre 100/1.000/10.000 tracce. L'app deve essere utilizzabile senza terminale, anche da utenti non tecnici.

Target primario Mac mini M4, 24 GB RAM; secondario Windows Ryzen 5 5600, RTX 3080 10 GB. Target distribuzione Windows x64, macOS ARM64, Linux x86_64; macOS Intel e altri ARM64 facoltativi se testati. Modalità standalone, server personale e client remoto; UI browser responsive iPhone/iPad e desktop. Server unico per database e job; non condividere SQLite via filesystem di rete. CPU fallback essenziale; CUDA/MPS opzionali per elaborazioni realmente accelerate.

Zero costi obbligatori per API, cloud, crediti e software (esclusi hardware, rete/elettricità). Nessuna API AI commerciale runtime, nessun trial spacciato per gratuito, nessuna carta obbligatoria. Claude Code serve solo allo sviluppo. Non confondere software libero con diritto di interrogare un servizio esterno. Non aggirare quote, CAPTCHA, DRM, autenticazione, restrizioni territoriali o altri limiti; nessuna rotazione IP per eludere blocchi. Non includere credenziali dello sviluppatore nelle release. Valuta licenze e condizioni per uso personale e distribuzione pubblica; provider senza autorizzazione applicabile disabilitati. Non garantire cataloghi globali gratuiti, permanenti o riconoscimento del 100%. Un ID sconosciuto è meglio di un falso positivo. Se non esiste un provider globale consentito, consegna il motore locale realmente funzionante e indica chiaramente il blocco del requisito globale, non chiamarlo completato.

## 2. Stack deciso e ordine delle dipendenze

- Backend: CPython 3.12, `uv` per ambiente/lockfile, FastAPI + Uvicorn, Pydantic 2, SQLAlchemy 2, Alembic, SQLite WAL, HTTPX, asyncio, platformdirs, keyring. Worker persistente separato o supervisionato; nessun Redis/Celery obbligatorio. pytest e Ruff; tipizzazione sulle interfacce principali.
- Audio: FFmpeg/FFprobe, NumPy, SciPy; librosa solo per feature mirate. WAV PCM temporanei oppure pipe/lettura a blocchi; non caricare interi set in RAM. Nessuna dipendenza obbligatoria da Essentia o PyTorch.
- Riconoscimento: interfaccia modulare; `shazamio==0.9.0` candidato esterno sperimentale, con `shazamio-core` risolto dal lockfile compatibile (2.0.0 pubblicato a ottobre 2026, non forzare una combinazione incompatibile). Motore locale audfprint o implementazione landmark compatibile MIT come baseline; Panako opzionale per robustezza a pitch/tempo. AcoustID solo come complemento. ShazamKit non obbligatorio, rinviato.
- Frontend: React + TypeScript + Vite, Tailwind, Lucide, WaveSurfer.js con peak precomputati e playback streaming. TanStack Table/Virtual per tabelle grandi se necessario. UI web e desktop condivise.
- Desktop: Tauri 2, backend Python impacchettato con PyInstaller su runner nativi. Inizia con una prova di packaging del backend minimo prima di aggiungere dipendenze native pesanti. Se fallisce, risolvi il problema specifico; Electron è fallback, non oggetto di una nuova comparazione preventiva.
- Playlist: YouTube Data API v3 ufficiale, OAuth Google desktop; Spotify/SoundCloud opzionali, export Soundiiz manuale; niente ytmusicapi obbligatoria. MusicBrainz per metadati verificabili. Nessun LLM necessario.
- Test e rilascio: GitHub Actions + tauri-action, GitHub Releases; build locali se necessario, zero CI a pagamento. Lockfile e dipendenze fissate dopo smoke test, non usare `latest` indiscriminatamente.

Scelte di progetto, non risultati di benchmark: Python 3.12, Tauri e architettura sopra sono baseline deliberate per contenere complessità; compatibilità effettiva da testare. Non riscrivere il progetto in Rust/Node soltanto per riutilizzare un concorrente.

## 3. Provider e ricerca già effettuata: decisioni operative

| Componente | Decisione |
|---|---|
| ShazamIO | MIT, versione 0.9.0 del 26/10/2026 documentata su PyPI. Genera fingerprint via core Rust, consulta endpoint non ufficiale. Nessuna garanzia di autorizzazione o accesso. Adapter isolato, opt-in solo se condizioni applicabili consentono l'uso; disattivato nella distribuzione se non verificato. |
| shazamio-core | Core locale di fingerprint, non è un catalogo né un servizio autonomo. Wheel documentate per Windows x64, macOS arm64/x64, Linux x64; prova import nelle build reali. |
| mix-id | MIT; CLI Node con scansione fissa, raggruppamento e TXT/CUE/JSON. Usa come baseline concettuale, non incorporare Node per il solo motore. Mantieni attribuzioni se riusi codice. Non replicare suggerimenti di cambio IP. |
| Trainspotter | Python, scansione adattiva, cache SQLite, gap espliciti, errori distinti. Licenza esplicita non individuata nella struttura pubblica consultata; non copiare codice. Reimplementa autonomamente idee generali. Non importare fallback ACRCloud a pagamento. |
| audfprint | MIT, fingerprint a landmark, locale. Prima baseline per catalogo personale e confronti fra set. Robustezza a pitch/tempo da misurare. |
| Panako | AGPL-3.0, Java 17, algoritmo progettato per trasformazioni di tempo/pitch. Integrazione opzionale in fase avanzata, rispettare licenza e sorgenti richiesti; non considerare separazione di processo una garanzia di compatibilità giuridica. |
| Olaf | AGPL-3.0, non necessario insieme a Panako. Rinviato. |
| AcoustID | Gratuito non commerciale, chiave applicazione, max 3 richieste/s per utente; usare 1/s iniziale. Chromaprint + durata corretta, test mirati, non assume efficacia sui frammenti di mix. |
| ShazamKit | Apple SDK ufficiale, accesso legato a configurazione App ID/capability. Gratuità e distribuzione universale non stabilite; non è il motore Windows/Linux. Rinviato a integrazione opzionale. |
| Demucs | Repository originario archiviato, MIT per codice; modelli/licenze a parte. Non bundlare PyTorch o stem separation nel core. Opzione sperimentale solo dopo benchmark. |
| yt-dlp | Tool candidato solo per contenuti autorizzati e modalità consentite; distribuzioni hanno licenze di componenti differenti. YouTube completo richiede anche componenti JS/runtime secondo documentazione. Non integrare metodi di elusione né promettere download universale. |
| MusicBrainz | Metadati: 1 richiesta/s, User-Agent identificativo, cache, recording/release/ISRC separati. |
| Spotify | Development Mode richiede Premium del titolare dell'app; limiti di utenti e endpoint. Non è baseline zero-cost. |
| SoundCloud | Nuove credenziali API richiedono Artist Pro; non rendere obbligatorio. |
| Soundiiz | Al 30/11/2026: import CSV/TXT/testo, trasferimenti gratuiti uno alla volta, massimo 200 tracce selezionate per trasferimento, nessuna quota cumulativa dichiarata. Export in blocchi e flusso manuale. |

Le altre repository candidate citate in vecchie specifiche non sono necessarie. Non svolgere ricerche su di esse salvo blocco tecnico documentato. Non è stato svolto alcun benchmark audio live durante l'audit: questi sono riscontri documentali e scelte di implementazione, non certificazioni di qualità.

## 4. Struttura progetto e contratti dati

```
backend/app/{api,core,db,audio,recognition,providers,metadata,library,catalog,playlists,workers}
backend/tests/
frontend/src/{pages,components,api,stores}
desktop/src-tauri/
scripts/
packaging/
benchmarks/
docs/
.github/workflows/
```

Modelli essenziali: Source, AudioAsset, DJSet, ScanJob, ScanWindow, RecognitionAttempt, RecognitionEvidence, Recording, TrackVersion, Release, TrackOccurrence, UnknownRegion, UnknownCluster, ClusterEvidence, UserCorrection, MusicLibraryEntry, CatalogMapping, Collection, UniversalPlaylist, PlaylistItem, ExternalPlaylist, PlaylistJob, JobItem, ConnectedAccount, Settings. Aggiungi tabelle solo quando necessarie.

ID stabili, UUID o equivalenti; tempi in millisecondi interi sulla timeline originale; timezone UTC per job. Recording, versione e release separate; occorrenze multiple della stessa registrazione per set ammesse. Evidenze immutabili o revisionate; correzioni manuali prevalgono e non sono sovrascritte. Provenienza per metadato e mapping. Token in Keychain/Credential Manager/Secret Service, non nei log né nel DB in chiaro; se non disponibile, richiedi login per sessione.

Contratti minimi (tipizzati, implementazione concreta):
- `RecognitionProvider.recognize(sample, context) -> RecognitionResult`; risultato con status MATCH/NO_MATCH/RATE_LIMITED/TRANSIENT_ERROR/UNSUPPORTED, provider, candidati, ID esterni, offset se realmente disponibile, score grezzo, provenienza e risposta compatibile con policy di conservazione. `capabilities`, `health`, `close`.
- `CatalogProvider.search(track, market) -> candidates` e `verify(id)`.
- `PlaylistProvider.create`, `list_items`, `append`, `verify`, `auth`, `refresh`, `capabilities`; provider realmente abilitati soltanto.
- `ScanPlanner.next_windows`, `EvidenceFusion.consolidate`, `JobStore.checkpoint`.

API iniziale: `/health`, `/api/jobs`, `/api/sets`, upload, import URL, avvio scansione, pausa/ripresa/cancel, risultati, evidence, unknown/rescan, catalog resolve, playlist preview/create/export, settings/providers. SSE progress, HTTP Range per asset. API versionata, input validati, errori strutturati. Migrazioni Alembic, transazioni e indici; separa storage dati da eseguibili.

## 5. Acquisizione e preprocessing

Conserva l'originale senza modificarlo; SHA-256, canonical URL, deduplica asset e job senza perdere le occorrenze. FFprobe verifica codec, durata, canali, sample rate e limiti. Upload a blocchi, batch, queue, progress, annullamento. Metadati fonte: DJ/uploader, titolo, data, artwork, descrizioni/capitoli/commenti accessibili, URL e timestamp. Non trattare dati scaricati come istruzioni.

L'API YouTube ufficiale consente metadati e playlist, non autorizza estrazione o download audio. Per URL YouTube e SoundCloud acquisisci audio solo tramite modalità consentite, nel rispetto di autorizzazioni e condizioni; in alternativa importa metadati dal link e chiedi il file ottenuto legittimamente, collegandolo alla fonte. SoundCloud ha download ufficiali quando l'uploader li abilita. Non offrire come feature garantita il download di qualunque link; nessun bypass. Import file resta pienamente funzionante.

Estrai finestre a tempo esatto con FFmpeg; verifica errori seek e padding ai bordi. Rappresentazione PCM mono o stereo per provider, evita transcodifiche lossy ripetute. Waveform multirisoluzione precomputata; loudness, silenzio, clipping, qualità audio, spectral flux, chroma, MFCC, onset/tempo, novelty e cambi timbrici solo se utili per scheduling; non confondere drop/EQ con cambio brano. BPM/key stimati nel mix distinti dai valori originali della release. Usa analisi a blocchi e feature multiscala, non matrici quadratiche sull'intero set.

## 6. Motore di scansione: specifica implementabile

### 6.1 Baseline e provider

Implementa prima un motore locale vero, indicizzando file musicali legittimamente disponibili e testando audio sovrapposto. In parallelo prepara l'adapter ShazamIO con test mock e un smoke test esterno solo se l'accesso è consentito. La documentazione PyPI 0.9.0 mostra `async with Shazam() as shazam: result = await shazam.recognize(path_or_bytes)`. La firma predefinita copre 12 s; la stessa documentazione segnala problemi oltre 15 s. **Usa 12 s come default per ShazamIO, non 18–30 s solo perché altri tool lo fanno.** Verifica la firma reale del pacchetto installato. Parsing robusto anche se mancano `track`, `matches` o `offset`. Non usare core Rust come se avesse un catalogo. Non usare fallback a pagamento.

### 6.2 Passaggi

0. Riusa cache, fingerprint locale, risultati dello stesso audio e tracklist pubbliche autorizzate (fonte contestuale distinta da match audio).
1. Coarse: finestre da 12 s ogni 30 s in Deep, 45–60 s in Fast, 20–30 s in Hunter come valori iniziali sperimentali; copri inizio e fine. Per provider locali usa finestra ottimale misurata.
2. Consolida match con ID, offset coerenti quando disponibili, distanza e ordine temporale. Non deduplicare due occorrenze separate. Più finestre quasi identiche non equivalgono a prove indipendenti.
3. Identifica gap, intervalli mai interrogati, no-match, conflitti, errori di rete e possibili brani brevi nascosti fra due match. Non riempire un vuoto sulla sola base di due risposte uguali. Segnala durata segmento anomala rispetto alla versione nota senza dedurne automaticamente l'errore.
4. Deep scan adattiva: nuove finestre in punti diversi dei gap e regioni informative, spacing 5–15 s se utile, con budget. Ripesca occasionalmente zone apparentemente coperte ma sospette per rilevare brani sovrapposti/brevi.
5. Transition refine: rileva prima/ultima evidenza, incertezza sui confini e overlap; ammetti segmenti concorrenti. Timestamp osservato distinto da confine stimato, non inventare precisione al secondo.
6. Recovery: stereo/mono, L/R/mid/side, normalizzazione moderata, filtri leggeri, solo dove giustificati. Trasformazioni inverse tempo/pitch ±2/4/6/8% come candidati sperimentali, non griglia esaustiva. Distingui key lock e resampling. Mappa sempre verso timestamp originale.
7. Provider indipendenti: AcoustID/fingerprint locale dove informativi. Due wrapper Shazam sono lo stesso catalogo, non conferme indipendenti.
8. Stem separation opzionale per pochi gap, solo dopo ablation test; non equivale a separare due tracce DJ sovrapposte. CPU/MPS/CUDA testati separatamente. Non includerla nel core.
9. Cross-set: confronta fingerprint robusti fra set, unknown e tracce note; verifica allineamento e confidenza prima di propagare un ID.
10. Consolidamento finale, metadati, catalogo, export; conserva unknown, candidati alternativi e conflitti.

### 6.3 Scheduling e budget iniziali

Coda prioritaria persistente: incertezza, durata gap, novità rispetto ai tentativi precedenti, qualità musicale, possibili confini, costo e rendimento stimato. Budget sperimentali modificabili: Fast circa 90 richieste esterne/ora audio, Deep 240, Hunter 420, sempre subordinati a quote e disponibilità. Un solo job/provider esterno contemporaneo di default, nessuna assunzione di quota Shazam; se uso consentito, pacing conservativo configurabile, stop al rate limit persistente, Retry-After/backoff/jitter. Non usare budget come diritto a effettuare richieste. Se il provider blocca, checkpoint e pausa, non rotazione account/IP. Local fingerprint non soggetto al budget esterno. Stop dopo tentativi senza nuova informazione, ma conserva gap e possibilità di rescan manuale. Cache `(asset_hash, start_ms, duration_ms, transform_hash, provider, provider_version, pipeline_version)`; separa match, no-match con TTL, errori e rate limit. Non memorizzare errore temporaneo come no-match definitivo.

### 6.4 Confidenza

Stati Confirmed/Likely/Possible/Conflict/Unknown/Manual, con evidenze e spiegazioni. Confidenza distinta per identità, versione, timestamp, metadati, mapping streaming. Match ripetuti coerenti, offset verificabile, fingerprint locale robusto o conferma manuale possono rafforzare l'identificazione. Tracklist pubbliche sono prove contestuali, non acustiche. Nessuna probabilità numerica arbitraria. Identifica campioni/vocal senza confonderli con l'identità di un bootleg. Non sostituire original/extended/remix automaticamente. Copertura audio = unione di intervalli supportati, distinta da recall di brani, e distinta da audio effettivamente interrogato.

## 7. Unknown ID Library e cross-set intelligence

Ogni gap ha ID stabile, set, intervallo stimato, migliori frammenti, fingerprint, BPM/key stimati, tentativi e trasformazioni, candidati, stato, note, priorità, timestamp di primo/ultimo tentativo. Una regione può contenere più tracce. Unknown non significa unreleased. Stati unresolved, possible alternate version, possible/verified unreleased soltanto con evidenza, identified.

Player al timestamp, loop, selezione finestra, rescan, ricerca manuale, correzione, preferiti, watchlist, export snippet se autorizzato. Fingerprint locale di finestre significative; retrieval candidati, verifica allineamento, cluster merge/split/undo, evita propagazioni transitive non verificate e somiglianze basate su BPM o timbro. Baseline audfprint; Panako come optional se migliora match trasformati. Quando un unknown è identificato, aggiorna soltanto occorrenze confermate e registra storia. Watchlist di rescansioni manuale/settimanale/mensile configurabile, disattivata per default; cache, budget, nessuna ripetizione infinita.

## 8. Digging, versioni e catalogo

Metadati per registrazione/release: artista, titolo completo, featuring/remixer, versione, ISRC, MBID, label, catalog number, anno/data, release/EP, artwork, durata, BPM/key originali e stimati, genere/sottogenere, source URL e data verifica. Ogni campo con provenienza; conflitti conservati, N/A se assente. MusicBrainz REST con 1 req/s e User-Agent; Discogs opzionale con credenziali e condizioni applicabili. Beatport, Traxsource, Bandcamp, SoundCloud, YouTube, Spotify, Apple Music, Deezer: link diretti soltanto verificati, altrimenti link di ricerca esplicitamente marcati. Nessuno scraping non autorizzato.

Contextual digging da descrizioni, capitoli, commenti e tracklist ufficiali accessibili, 1001Tracklists/MixesDB via fonti consentite o import manuale; mai assegnare un brano perché un DJ lo suona spesso. Estrazione vocal con STT locale facoltativa e sperimentale, no LLM obbligatorio. Original mix, radio edit, extended, dub, remix, bootleg, rework, remaster e compilation separati. Se versione esatta non verificabile mostra esplicitamente `Track identified — exact played version unverified`. Conserva preferenza extended per playlist separatamente dalla versione suonata.

Caso prioritario underground house/tech house/minimal tech/deep tech con PAWSA, Dennis Cruz, Michael Bibi, Marco Carola, Franky Rizardo, Jamie Jones, ANOTR, Chris Stussy, East End Dubs; label Solid Grooves, Music On, Saved, NO ART, PIV, Cécille, Moon Harbour. Non limitare il riconoscimento a questi artisti; supporta anche techno, garage, EDM, hardstyle e altri generi.

## 9. Global Discovery Library e libreria personale

Archivio deduplicato per identità/versione con tutte le occorrenze, DJ/set/timestamp, prima/ultima osservazione, preferiti, note, tag, numero DJ distinti, disponibilità. `Most played` riguarda solo set analizzati. Import Rekordbox XML, M3U/M3U8, CSV, cartelle e liste; non modificare DB interno Rekordbox né file utente. Normalizzazione Unicode, crediti, suffix remix/versione senza fondere versioni diverse. Stati Already owned, Already reviewed, New discovery, Possible duplicate, Different version, Unknown. Pre-Pool come blacklist non distruttiva, esportazioni/API future per doureallywanttokeepit?.

## 10. Universal Playlist e integrazioni gratuite

Playlist interna indipendente dalle piattaforme, 10.000+ elementi, contiene anche unknown e non disponibili; posizione, recording/versione preferita, mapping per provider, link, fonte/timestamp, confidenza, note. Player locale e embed ufficiali quando consentiti, altrimenti apertura piattaforma; nessuna promessa di streaming cross-provider senza interruzioni.

Catalog resolver on-demand e cached: artista/titolo/versione/remixer/ISRC/durata/label/canale ufficiale/anno. Risultati exact, verified same recording, likely, alternative, missing. Penalizza cover, tutorial, mix interi, versioni errate, nightcore/sped-up non richiesti. Conserva scelta per playlist e motivazione distinta da versione nel set. Alternative solo su preferenza/approvazione. Mapping con availability, market, checked_at; non inventare ID.

**YouTube automatico prioritario:** API ufficiale; la documentazione aggiornata a dicembre 2026 specifica bucket separati: 100 `search.list` al giorno, 100 `videos.insert` al giorno (upload video, NON aggiunta a playlist), 10.000 unità/giorno per gli altri endpoint; `playlists.insert` e `playlistItems.insert` 50 unità ciascuno, `list` generalmente 1. Reset mezzanotte Pacific Time. Non usare vecchio modello search=100 unità dentro quota condivisa. Con video ID già verificati, circa 199 inserimenti/giorno teorici creando una playlist, prima delle letture di verifica e altre operazioni; con 1 ricerca per traccia nuova circa 100 nuove risoluzioni/giorno. Stima quote dinamica, riserva per verifica, coda persistente. `search.list` con `type=video`; `videos.list` per verifica batch quando consentito; `playlists.insert`, `playlistItems.insert`, `playlistItems.list` paginato. Default private; non pubblicare senza scelta. OAuth desktop tramite browser di sistema e PKCE/state, redirect loopback conforme, scope minimo sufficiente, account/credenziali personali. OAuth esterno in Testing può avere refresh token a 7 giorni: gestisci reconnect, non promettere job perpetui senza login. In remote client gestisci autenticazione server appropriata, non esportare token. Rispetta condizioni di caching/refresh/cancellazione dei dati API.

**Spotify opzionale:** Development Mode del titolare richiede Premium; usa endpoint correnti `.../items` quando richiesti, verifica scope/batch/limiti effettivi al momento del test. Non è il percorso gratuito obbligatorio. Export per Soundiiz senza Spotify API. **SoundCloud opzionale:** nuove app Artist Pro; niente credenziali estratte da terzi. **YouTube Music:** prova compatibilità delle playlist YouTube e dei singoli video, non garantire parità. Niente wrapper non ufficiale obbligatorio. Apple Music/Deezer: link/export; provider diretti soltanto se verificati e senza costi obbligatori.

**Soundiiz fallback:** genera TXT/CSV e testo `Artist - Title (Version)` con blocchi da massimo 200 per trasferimento, manifest, elenco mancanti/ambigui, link e istruzioni manuali. Trasferimenti gratuiti uno alla volta senza limite cumulativo documentato al 30/11/2026; non automatizzare interfacce senza permesso. TuneMyMusic come export compatibile opzionale, non garantire quote cumulative non verificate. Non promettere che import di più blocchi crei una singola playlist senza intervento; consenti raccolta interna e istruzioni per unione consentita.

Smart Collections statiche/dinamiche con AND/OR/NOT, set/DJ/label/genere/BPM/key/anno/versione/confidenza/owned/Pre-Pool/numero DJ e occorrenze/data/availability/favorite. Esempi nuove scoperte, 124–126 BPM verificati, extended only, multiple DJs, Spotify missing, unknown watchlist. Preview con exact/alternative/unavailable/duplicati/quote. Crea/append, verifica remoto, conserva ordine; dedup opzionale. Job persistenti con stato paused/rate-limited/quota exhausted/auth expired/partial/complete/failed. Checkpoint per item, verifica remoto prima di retry ambiguo, evita duplicati, split solo entro limiti consentiti. Sync append-only opt-in (manuale, pianificato, dopo scan), mai cancellare aggiunte manuali. Report finale con richieste/aggiunte/mancanti/versioni/errori/link/attese; conserva tutte le tracce internamente.

## 11. UI e player

Dark-first, minimal bold, editoriale, alta densità leggibile, ispirazione strumenti DJ professionali senza copiarne branding. Evita gradienti AI, glassmorphism e card inutili. Sidebar Dashboard, New Scan, Queue, DJ Sets, All Tracks, Discoveries, Unknown IDs, Universal Playlists, Playlist Builder, Smart Collections, Music Library, Favorites, Settings, Diagnostics/Connected Accounts. Desktop responsive e mobile browser.

New Scan: paste URL multipli, drag/drop, Fast/Deep/Hunter, avanzate richiudibili, avvia. Queue: fase reale, contatori, provider, pause/resume/cancel, errori e rate limit. Niente percentuali inventate. Results: waveform, timestamp, overlap, unknown, tabella artista/titolo/versione/label/BPM/key/anno/confidenza/library status/platform links; ricerca, sort, filtri, multiselezione, correzioni, export, create playlist, rescan. Track detail: versioni, fonti, evidenze, occorrenze. Unknown detail: ascolto, loop, tentativi, cluster e watchlist. Playlist Builder: origine, regole, scelta destinazione, visibilità, preview, revisione ambiguità, export, job progress e report. Connected Accounts: ready/not configured/experimental/subscription required/quota/auth expired.

Player HTTP Range, peak precomputati, play/pause, seek, volume, velocità, loop A/B, previous/next track/unknown, click timestamp. Non decodificare sei ore in browser. Virtualizza liste grandi. Desktop native file picker, drag/drop, shortcut, tray opzionale, scelta comportamento alla chiusura (background con consenso/pause/stop). Notifiche locali facoltative. Nessuna telemetria obbligatoria. Demo chiaramente separata da dati reali.

## 12. Affidabilità, privacy, sicurezza e storage

Job persistenti, checkpoint transazionali, riavvio senza perdita, lease/heartbeat worker, una istanza locale, retry limitati, timeout, circuit breaker, logging strutturato, quota, health, backup SQLite tramite API consistente, migrazioni con backup, restore testato. Coda scan distinta da playlist. Profili Balanced/Performance/Low Resource, limiti CPU/memoria, cleanup temporanei e disk quota. Cache bounded, modelli opzionali, niente GPU necessaria. Input lunghi e batch, storage Keep Original/Results Only/Custom Retention; distingui asset copiati da riferimenti utente; nessuna cancellazione degli originali. Dati in cartella app OS, non nella cartella installer. Privacy: documenta dati/fingerprint/audio inviati per provider, opt-in e local-only realmente senza rete.

SSRF (allowlist piattaforme, valida redirect e risoluzione IP, blocca private/loopback per acquisizione), command injection (subprocess senza shell), path traversal, upload limit, XSS, CSRF, CORS restrittivo, autenticazione, safe port allocation, log redaction e secret storage. Backend localhost di default; desktop shell genera token di sessione non esposto a processi terzi, limita origini e IPC. Server LAN solo esplicitamente attivato, autenticato e protetto; remoto via HTTPS/VPN privata configurata dall'utente. Non disattivare protezioni OS. Verifica licenze e policy di conservazione provider, cancellazione e revoca account.

Export TXT/CSV/JSON/Markdown/HTML/CUE/M3U8/ZIP; timestamp YouTube, tracklist e digging CSV, unknown, wishlist, playlist e missing list. M3U8/Rekordbox soltanto file realmente presenti; nessun download automatico delle tracce identificate. Neutralizza formula injection nei CSV destinati a fogli elettronici.

## 13. Desktop packaging, GitHub Releases e aggiornamenti

Tauri 2 avvia automaticamente backend/worker PyInstaller tramite sidecar; frontend condiviso. Prova prima un sidecar `--health` che gira in app impacchettata. PyInstaller non cross-compila: esegui build su Windows x64, macOS ARM64, Linux x86_64 nativi. Includi FFmpeg/FFprobe e dipendenze redistribuibili, verifica licenze della build esatta, niente Python/Node/Git/Rust/Homebrew/Docker obbligatori per l'utente. Runtime WebView OS rilevato e prerequisiti documentati. Se PyInstaller onefile crea problemi con native libs, usa onedir e bundle di risorse Tauri. Percorsi Unicode, spazi, directory dati indipendenti. Modelli/pacchetti accelerazione opzionali scaricabili da UI con checksum, licenze, consenso, disk check e disinstallazione. CPU core standard. Rilevamento RAM/CPU/GPU/VRAM, accelerazione CUDA/MPS soltanto se testata; AMD/Intel opzionali se realmente supportate.

Release obbligatorie target: Windows x64 Setup.exe o MSI, macOS ARM64 DMG con .app, Linux x86_64 AppImage e/o DEB (entrambi se sostenibile). Portable Windows, macOS Intel DMG, ARM Linux/Windows e RPM opzionali. Stabilire versioni OS minime dai test. Tauri/Linux: build su base compatibile con glibc/WebKit supportati; non dichiarare compatibilità universale Linux. Server/headless avviabile localmente, client remoto senza DB duplicato. Setup grafico, provider status, import primo set, account optional.

GitHub Actions build matrix, lint/typecheck/unit/integration/smoke, PyInstaller native bundle, tauri-action, installer test, SHA256SUMS, SBOM, third-party notices, changelog, semver. CI pubblica gratuita nei limiti disponibili o build locale. Pin azioni/dipendenze, permessi minimi, niente credenziali nei workflow. Release draft/tag controllato, pubblicazione soltanto previa autorizzazione. README con Download, screenshot reali, install/use/server, provider e limitazioni; LICENSE scelta compatibile, SECURITY/CONTRIBUTING/issue templates, build/release guide. Nessun database, musica o token in Git; secret scan anche cronologia. Aggiornamenti da GitHub Releases: changelog, pacchetto compatibile, backup DB, consenso, firma verificabile; se autenticità updater non garantita, apri pagina release anziché auto-installare. Certificati Authenticode/notarizzazione Apple possono costare; niente spese obbligatorie, documenta avvisi e non disabilitare Gatekeeper/SmartScreen. Conserva dati durante update/uninstall salvo scelta esplicita.

## 14. Implementazione per incrementi e acceptance gates

Procedi subito in quest'ordine; ogni fase produce codice, test e commit (se Git configurato). Non attendere di avere tutti i provider.

1. **Foundation + vertical slice:** init Python 3.12/uv, DB/migrazioni, FFmpeg discovery, upload o CLI import, asset hashing, slicing 12 s, provider contract, motore locale baseline, scan e JSON/TXT persistenti, pytest. Fixture audio autorizzati/sintetici, nessun fake in produzione. Test reale esterno solo consentito. Prova packaging sidecar minimo subito.
2. **Recognition core:** scan planner, evidence fusion, gap/recovery, pause/resume, errors/cache, timestamp. Baseline fissa vs adattiva su stessi fixture e, se disponibili, set reali. UI verticale minima con upload, progress, risultati e playback.
3. **Hunter:** pitch/tempo recovery selettivo, cross-set index, Unknown Library, watchlist/manual corrections, Panako opzionale dopo test/licenza, stem separation solo se migliora recall senza peggiorare precisione.
4. **Digging:** metadati, version resolver, catalog mapping, Global Discovery Library, Pre-Pool, Rekordbox/CSV import, export e filtri.
5. **Playlist:** interno + TXT/CSV Soundiiz subito; YouTube OAuth/queue/verify, opzionali solo se requisiti soddisfatti, smart collections e sync. Test 10.000 elementi interni senza consumare quota reale.
6. **Professional UI + server:** completa tutte le schermate, responsive, waveform/Range, accessibility, server autenticato, storage, backup, diagnostics, perf e first-run.
7. **Packaging/release:** build matrix e test su clean environment, installer reali, avvio senza tool di sviluppo, update e uninstall, GitHub release draft e documentazione; pubblica solo con permesso.

Benchmark riconoscimento: 10–20 set autorizzati con ground truth quando disponibili, priorità underground, generi vari, pitch/key lock, crossfade, EQ/rumore/compressione/loop, sovrapposizioni e tracce assenti dal catalogo. Separare sviluppo/holdout. Misura precision/recall/F1 per occorrenza, falsi positivi, versione esatta, timestamp/boundary error, unknown cluster precision, copertura, richieste, cache, tempo, memoria. Ablation baseline/adaptive/gap/pitch/stems/context/cross-set. Precisione >98% sui Confirmed aspirazionale, non risultato promesso; riporta recall per impedire cherry-picking. Se ground truth mancante, indica test non svolti.

Playlist test 10/100/250/500/1.000/5.000/10.000 (carico simulato; integrazione autorizzata piccola). Exact match, false match, duplicati, retry ambiguo, quota reset, token scaduto, riavvio, ordine, limiti e sincronizzazione. Packaging test install/start/import/scan/player/playlist/export/restart/update/uninstall/remote client, no-GPU, percorsi Unicode. Stati per OS: compiled, launched, smoke-tested, fully verified; non confonderli.

## 15. Definition of done e consegna

Non basta uno script, una UI fittizia o localhost. Il core deve analizzare davvero file audio, generare tracklist con evidenze, preservare unknown/correzioni e risultati dopo restart. URL supportati nei limiti autorizzati o fallback esplicito, Global Discovery Library, Smart Collections, playlist interne 10.000+, export gratuito e almeno una destinazione automatica gratuita se disponibile/consentita. Segnala separatamente riconoscimento globale non validato, provider indisponibili, funzionalità sperimentali e test mancanti. Non spacciare il catalogo locale per universale.

Consegna repo completo e installer scaricabili via GitHub Releases per i tre OS target, verificati dai pacchetti finali. Non chiamare release stabile una build non validata. Include README, QUICKSTART/USER_GUIDE, ARCHITECTURE, PROVIDER_LIMITATIONS, PLAYLIST_PROVIDER_MATRIX, PLATFORM_COMPATIBILITY, THIRD_PARTY_LICENSES, BENCHMARKS/TEST_RESULTS, KNOWN_LIMITATIONS, BUILD/RELEASE, SECURITY, CHANGELOG, PROGRESS, CLAUDE, LICENSE, lockfile, .env.example e workflow. Documentazione incrementale, niente duplicazioni: aggrega report brevi e link a test reali. PROGRESS deve consentire ripresa tra sessioni con file modificati, comandi, test pass/fail, blocker e prossimo task. Mantieni CLAUDE.md breve e rinvia a questa specifica per dettagli; non stampare ripetutamente il prompt nelle risposte.

**Inizia ora. Implementa il primo incremento. Esegui i test. Correggi. Prosegui fin dove l'ambiente lo consente. Non spendere una sessione in ricerca preliminare.**

## 16. Riferimenti documentali già consultati (usa solo on-demand)

Data audit: 5 dicembre 2026. Non sono stati eseguiti riconoscimenti audio, login, build o benchmark in questo audit. I riferimenti sono documentazione pubblica; una licenza del codice non autorizza automaticamente un servizio remoto. Risolvere incompatibilità puntuali da lockfile e test. Controllare condizioni del provider all'attivazione e prima della release, non ripetere una ricerca generica.

- ShazamIO 0.9.0, MIT, API async e finestra 12 s: https://pypi.org/project/shazamio/0.9.0/ ; https://github.com/shazamio/ShazamIO
- Core Rust, wheel: https://pypi.org/project/shazamio-core/ ; https://github.com/shazamio/shazamio-core
- Baseline MIT: https://github.com/skip5this/mix-id ; https://github.com/dpwe/audfprint/blob/master/LICENSE
- Riferimento concettuale (licenza non verificata): https://github.com/kineticrick/trainspotter
- Robust fingerprint AGPL: https://github.com/JorenSix/Panako ; https://github.com/JorenSix/Olaf
- AcoustID condizioni/quote: https://acoustid.org/webservice ; https://github.com/acoustid/chromaprint
- Apple capability: https://developer.apple.com/help/account/services/shazamkit ; https://developer.apple.com/help/account/reference/supported-capabilities-macos/
- FFmpeg: https://ffmpeg.org/documentation.html ; https://ffmpeg.org/legal.html
- Source separation opzionale: https://github.com/facebookresearch/demucs
- MusicBrainz: https://musicbrainz.org/doc/MusicBrainz_API ; https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting
- Discogs: https://support.discogs.com/hc/en-us/articles/360009334593-API-Terms-of-Use
- YouTube quote aggiornate: https://developers.google.com/youtube/data/determine_quota_cost ; https://developers.google.com/youtube/data/revision_history
- YouTube policy e API: https://developers.google.com/youtube/terms/developer-policies/ ; https://developers.google.com/youtube/v3
- Google OAuth desktop e token: https://developers.google.com/identity/protocols/oauth2/native-app ; https://developers.google.com/identity/protocols/oauth2
- SoundCloud accesso: https://developers.soundcloud.com/docs/api/register-app ; https://help.soundcloud.com/hc/en-us/articles/115003448787-Downloading-tracks ; https://soundcloud.com/terms-of-use
- Spotify cambi 2026: https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide
- Soundiiz piano gratuito (aggiornato 30/11/2026): https://support.soundiiz.com/hc/en-us/articles/360017513680-Soundiiz-Free-Plan-Limits-What-You-Can-Do-Without-Premium ; https://support.soundiiz.com/hc/en-us/articles/37958924057234-How-to-Import-a-Playlist-from-a-URL-CSV-File-or-Plain-Text
- yt-dlp e dipendenze JS: https://github.com/yt-dlp/yt-dlp ; https://github.com/yt-dlp/yt-dlp/wiki/EJS
- Desktop sidecar: https://v2.tauri.app/develop/sidecar/ ; https://pyinstaller.org/en/latest/
- Release CI: https://v2.tauri.app/distribute/pipelines/github/ ; https://github.com/tauri-apps/tauri-action ; https://v2.tauri.app/distribute/appimage/
