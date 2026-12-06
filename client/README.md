# Metodo Client

Browser desktop personalizzato per Metodo, scritto in Rust (`wry` + `tao` + `muda`).

**La grafica resta sul server**: il client mostra le pagine di Metodo e non ha un'interfaccia
propria. Aggiunge solo ciò che un browser normale non può fare:

| Funzione | Dove si configura |
|---|---|
| Menu del tasto destro **nativi**, diversi per tipo di elemento (ordine, riga, pagina…) e filtrati per i permessi dell'utente | sul **server**: Configurazione → Client desktop |
| Aggiorna pagina, Copia tabella / colonna / riga (si incollano in Excel), Copia selezione, Incolla (anche su http) | voci predefinite del menu, modificabili sul server |
| **Logo dell'azienda** in testa al menu del tasto destro (con il nome) | sul **server**: Configurazione → Azienda → Logo |
| **Chat 1 a 1** tra gli utenti: pulsante «💬 Chat» nella barra delle schede (con il numero di non letti), pannello a destra sempre attivo; messaggi salvati sul server, anche verso chi non è collegato. All'arrivo di un messaggio: avviso nella pagina, notifica di Windows e icona che lampeggia nella barra di Windows se il client non è in primo piano. Serve il permesso «Usare la chat» | sul **server** (permesso) |
| **Aggiornamento automatico**: l'amministratore carica il nuovo `metodo-client.exe` in *Amministrazione → Aggiornamenti del client* con il numero di versione; ogni client più vecchio mostra «È disponibile un aggiornamento», con *Aggiorna ora* lo scarica, controlla l'impronta SHA-256 e si riavvia riaprendo le schede. Il client deve stare in una cartella dove l'utente può scrivere (non in Programmi) | sul **server** |
| **Riapertura delle schede**: alla chiusura il client ricorda le schede aperte (file `schede.json` accanto a `client.toml`) e le riapre al prossimo avvio sullo stesso server; l'accesso resta valido. `ripristina_schede = false` in `client.toml` per disattivarla | sul client |
| **Scorciatoie da tastiera** (F1 elenco, F2 cerca ordine, F3 ordini, …) | sul **server**: Configurazione → Client desktop → Scorciatoie |
| **Cambia server**: il pulsante a destra nella barra delle schede mostra il server collegato; cliccandolo si indica un altro indirizzo (Annulla = resta su quello attuale). In alternativa `url` in `client.toml` o `--url` | sul client |
| **Schede**: più pagine nella stessa finestra. Ctrl+T nuova, Ctrl+W chiudi, Ctrl+Tab / Ctrl+PagSu-PagGiù per passare, Ctrl+clic o clic centrale su un link e *Apri in nuova scheda* dal tasto destro; clic centrale sulla scheda per chiuderla. Un solo accesso vale per tutte le schede | sul client |
| Navigazione limitata al server configurato; i link esterni si aprono nel browser di sistema | automatico |
| Download salvati in cartelle scelte per regola (es. la bolla direttamente nella cartella di importazione del gestionale) | sul **PC**: `client.toml` |
| Modalità chiosco (schermo intero, senza strumenti di sviluppo) per le postazioni di reparto | sul **PC**: `client.toml` |
| Stampa (Ctrl+P), zoom (Ctrl + / − / 0), schermo intero (F11), indietro/avanti (Alt + ←/→) | automatico |
| **Timbratura senza rete** (0.5.0): sul PC di una postazione di timbratura, se Metodo non risponde il client passa alla **modalità locale**, che fa solo la timbratura e salva id, ora e area nel database locale `timbrature-locali.sqlite` (accanto a `client.toml`); al ritorno della rete le invia a Metodo da solo | automatico |

Le cartelle dei download sono decise **solo** dal file locale: il server non può scegliere dove scrivere
sul PC.

## Come funzionano i menu

1. Le pagine di Metodo marcano gli elementi: `data-dm-menu="ordine" data-dm-id="12" data-dm-codice="..."`.
2. Quando la pagina è aperta dal client (che si presenta con `MetodoClient/<versione>` nello user agent),
   Metodo include `static/client/client.js`, che legge i menu da `/client/configurazione.json`.
3. Al clic destro lo script compone le voci e chiede al client di mostrare un **menu nativo**. Alla scelta
   il client richiama `MetodoClient.esegui(id)` nella pagina, che esegue l'azione: naviga, post con
   CSRF, copia, stampa, ricarica, indietro, avanti, schermo intero.

Il client accetta messaggi solo dalle pagine del server configurato e conosce soltanto questi comandi:
mostra menu, stampa, schermo intero, zoom. Non esegue nient'altro.

## Configurazione del PC

Al primo avvio viene creato `client.toml`, da compilare:

- **Windows:** `%APPDATA%\Metodo\Metodo Client\config\client.toml`
- **Linux:** `~/.config/metodoclient/client.toml`

```toml
url = "https://metodo.esempio.it"
schermo_intero = false   # true = chiosco
zoom = 1.0

[download]
cartella = ""            # vuoto = cartella Download

[[download.regole]]
contiene = "/consegne/"  # la bolla generata alla consegna...
cartella = 'C:\ReadyPro\Import'   # ...va direttamente qui
```

Opzioni da riga di comando: `--url https://...` e `--configurazione percorso\client.toml`.

## Metodo v3: più clienti committenti

Il cliente scelto in alto vale per tutta la sessione, quindi per **tutte le schede**. Nel titolo di ogni scheda
compare il codice del cliente su cui era la pagina (es. «Ordini · ABB»). Se in una scheda si passa a un altro
cliente, le schede rimaste sul cliente precedente lo segnalano appena diventano attive e bloccano le azioni
(salvataggi, invii) finché la pagina non viene ricaricata: così non si registra niente sul cliente sbagliato.
Serve il client 0.4.0 o più recente per il controllo immediato al cambio di scheda; con le versioni precedenti
l'avviso compare al primo clic nella pagina e le azioni sono bloccate lo stesso.

## Installazione su Debian / Ubuntu

Ogni versione pubblicata (Release di GitHub *Metodo Client X.Y.Z*) contiene, oltre all'`.exe` per Windows,
il pacchetto `metodo-client_X.Y.Z_amd64.deb` per **Debian 12 o più recente** e **Ubuntu 24.04 o più recente**.
Si installa con le dipendenze, che apt scarica da solo (WebKitGTK):

```bash
sudo apt install ./metodo-client_0.3.0_amd64.deb
```

Il client compare nel menu delle applicazioni come **Metodo**; da terminale si avvia con `metodo-client`
(anche `metodo-client --url https://metodo.azienda.it`). Configurazione e schede salvate sono per utente,
in `~/.config/metodoclient/`.

**Aggiornamenti.** Su Linux il client non si aggiorna da solo (l'aggiornamento automatico distribuisce
l'eseguibile Windows): per una versione nuova si installa il nuovo `.deb` con lo stesso comando. Il pacchetto
di prova si crea anche a mano su un PC Debian 12 con `client/pacchetto-deb.sh` (serve `dpkg-dev` oltre ai
pacchetti di compilazione sotto).

## Compilazione

```bash
cargo build --release          # eseguibile in target/release/
cargo test && cargo clippy --all-targets -- -D warnings
```

Su Linux servono `libwebkit2gtk-4.1-dev`, `libgtk-3-dev` e `libxdo-dev`. Il pacchetto `.deb` va compilato
sulla versione di Debian più vecchia da supportare (lo fa GitHub Actions in un container Debian 12): compilato
su un sistema più recente richiederebbe librerie più nuove. Su Windows serve WebView2, già presente in
Windows 10 e 11. L'eseguibile per Windows viene compilato automaticamente da GitHub Actions
(workflow `client`) e scaricato come artefatto della build.


## Versioni e pubblicazione

Il **server** si identifica con il commit (es. `55cc04a`, in fondo a ogni pagina); il **client** con un numero
`X.Y.Z` scritto in `client/Cargo.toml` (es. `0.3.0`), usato dall'aggiornamento automatico per capire cosa è
più recente. La versione del client in uso si vede in fondo alle pagine («client 0.2.0»), passando il mouse
sull'icona a sinistra della barra delle schede e in testa all'elenco F1.

Pubblicare una nuova versione (serve solo git, compila GitHub):

```powershell
powershell -ExecutionPolicy Bypass -File .\client\pubblica-versione.ps1 0.3.0
```

Lo script porta `Cargo.toml` alla nuova versione, fa commit, crea il tag `client-v0.3.0` e lo invia. Il
workflow *client* controlla il tag, compila e crea la Release **Metodo Client 0.3.0** con allegato
`metodo-client-0.3.0.exe` e `metodo-client_0.3.0_amd64.deb` con le loro impronte SHA-256. Per distribuirla: in Metodo, *Amministrazione →
Aggiornamenti del client*, carica quel file con la versione `0.3.0`; i client la propongono da soli.

## Timbratura senza rete (modalità locale)

Serve sul PC (o tablet) di una postazione di timbratura che può perdere il collegamento con Metodo.

1. Con la rete, la pagina della postazione manda al client l'elenco dei lavoratori della postazione
   (aggiornato all'apertura e ogni 10 minuti). Per ogni lavoratore ci sono solo le **impronte** (SHA-256 con un
   «sale» della postazione) del codice personale e dei badge attivi, mai i codici; c'è anche l'area abituale
   (se la postazione ha l'area automatica) e se risultava presente.
2. Se la rete cade mentre si timbra, o se all'avvio il server non risponde, il client mostra la **pagina locale**
   (fascia gialla «Senza rete · modalità locale»): tastierino e lettori USB, nient'altro. Ogni lettura riconosciuta
   si salva in `timbrature-locali.sqlite` con id univoco, ora del PC, lavoratore e area.
3. Ogni 20 secondi il client riprova il server; appena risponde riapre la pagina della postazione, che invia le
   letture a Metodo (`/timbrature/p/<token>/sincronizza/`). Metodo le registra **all'ora in cui sono avvenute**,
   con le regole della postazione rapida (entrata se fuori, uscita se dentro, area automatica all'entrata), e il
   client cancella quelle arrivate. Un invio ripetuto non crea doppioni (id univoco).

Alle postazioni d'**area** (1.0.0) valgono le stesse regole che con la rete: entrata e inizio lavoro, cambio di
reparto e rientro da mensa o pausa si registrano subito; a chi è già al lavoro in quell'area la pagina locale
chiede **mensa, pausa o uscita**. Il client conosce dove si trovava ognuno (area, mensa o pausa) dall'elenco
scaricato più le letture fatte senza rete.

Limiti: si riconoscono solo i lavoratori presenti nell'ultimo elenco scaricato e i codici personali impostati
dopo l'introduzione dei codici leggibili (gli altri timbrano con il badge); l'ora è quella del PC, che deve
essere giusta; letture più vecchie di 30 giorni non si registrano.
