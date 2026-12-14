# MetodoConsole

Console di controllo del server: una **diagnostica a tutto tondo** di qualunque server Debian/Ubuntu (sistema,
sicurezza, siti web, posta, database, applicazioni Django, Docker) e la gestione di Metodo v2 (Docker Compose
con PostgreSQL nello stesso compose). Un solo comando, `metodoconsole`, per:

- fare una **diagnostica** del server per aree, che si attivano da sole secondo quello che trovano installato
  (anche senza Metodo v2, vedi «Diagnostica»);
- vedere lo **stato** dei servizi di Metodo v2;
- fare **backup**, verificarli e **ripristinarli** (database PostgreSQL, file caricati, `.env`);
- **aggiornare** Metodo v2 in sicurezza (backup prima, controllo dopo);
- ricevere **avvisi via email** quando qualcosa non va.

Usa solo Python 3.10 o più recente (quello di Debian 12 o Ubuntu 22.04) e i comandi `docker compose`, `git`, `tar` e,
facoltativamente, `rsync`. Non serve installare altro.

## Installazione

Sul server, dalla cartella di Metodo v2 (es. `/opt/metodo`, quella con `compose.yaml` e `.env`):

```bash
sudo ./MetodoConsole/installa.sh
```

Lo script:

- crea il comando `/usr/local/bin/metodoconsole`;
- scrive la configurazione `/etc/metodoconsole/metodoconsole.conf` (solo se non c'è già);
- crea la cartella dei backup `/var/backups/metodo` (accessibile solo a root);
- mette i permessi `600` al file `.env`, che contiene le password;
- attiva due timer di systemd:

| Timer | Quando | Cosa fa |
|---|---|---|
| `metodoconsole-backup.timer` | ogni notte alle 02:30 | backup, verifica, rotazione, copia remota; email se non riesce |
| `metodoconsole-controllo.timer` | ogni 15 minuti | diagnostica completa; email se trova problemi |

Poi controlla la configurazione e, in Metodo v2, imposta chi riceve gli avvisi:
**Configurazione → Indirizzi email → Destinatari avvisi del server**.

## Comandi

| Comando | Cosa fa |
|---|---|
| `metodoconsole` (o `metodoconsole pannello`) | Interfaccia a schermo intero, anche via SSH (vedi sotto) |
| `metodoconsole stato` | Servizi in esecuzione e ultimo backup |
| `metodoconsole diagnostica` | Controllo completo (vedi sotto). Uscita: 0 tutto ok, 1 attenzione, 2 errore. `--json` per altri strumenti di monitoraggio |
| `metodoconsole backup` | Backup completo, verificato. `--nota testo` per un backup da conservare (es. prima di una modifica importante), `--solo-database` |
| `metodoconsole backup-elenco` | Elenco dei backup con dimensione, versione di Metodo v2 e nota |
| `metodoconsole backup-verifica NOME` | Controlla che un backup sia integro e leggibile |
| `metodoconsole ripristina NOME` | Ripristina database e file da un backup (chiede di scrivere RIPRISTINA). `--solo-database` lascia i file caricati come sono |
| `metodoconsole aggiorna` | Scarica il codice nuovo, fa un backup, ricostruisce e riavvia, poi la diagnostica |
| `metodoconsole avvia` / `ferma` / `riavvia [servizio]` | Avvia, ferma o riavvia Metodo v2 o un solo servizio (`db`, `redis`, `web`, `worker`, `beat`). `avvia --ricostruisci` ricostruisce l'immagine |
| `metodoconsole log [servizio] [-f]` | Log dei servizi; `--errori` mostra solo gli errori delle ultime 24 ore; `--da 2h` |
| `metodoconsole manage COMANDO` | Comando di Django, es. `metodoconsole manage changepassword admin` |
| `metodoconsole psql` | Console SQL del database |
| `metodoconsole prelievo verifica` / `avvia` / `stato` / `log [-f]` / `ferma` | Preleva i dati dal Metodo in produzione (vedi sotto) |
| `metodoconsole allinea v3 [--giorni N] [--dal-anno AAAA] [--backup]` | Coesistenza (vale Metodo v1): porta in v3 i dati nuovi e riallinea gli ordini vivi (vedi sotto). `allinea` da solo = `allinea v3` |
| `metodoconsole v1 stato` | Vecchio Metodo (v1) sullo stesso server: cartella, servizio, database, dominio, DNS, backup |
| `sudo metodoconsole v1 backup [--nota TESTO]` / `v1 elenco` | Backup del vecchio Metodo: database (pg_dump) e applicazione (cartella con file caricati e ambiente Python), servizio e siti web |
| `sudo metodoconsole v1 ripristina [NOME] [--solo-database\|--solo-applicazione]` | Ripristina il vecchio Metodo da un suo backup (predefinito: l'ultimo) |
| `sudo metodoconsole v1 passa-a-v3 [--dominio D]` / `v1 torna-a-v1` | Il dominio del vecchio Metodo porta a v3 e il vecchio Metodo si ferma (oscurato); `torna-a-v1` annulla |
| `sudo metodoconsole v1 copia-file` | Copia in v3 i file delle tracciature importate da v1 (foto e documenti degli ordini, di solito in `<cartella v1>/Metodo/media/file`) che mancano. Lo fa anche ogni `allinea v3` |
| `sudo metodoconsole v1 ferma` | Ferma e disattiva il servizio del vecchio Metodo e il socket che lo riaccende (es. `gunicorn_metodo.socket`) |
| `sudo metodoconsole v1 elimina` | Cancella dal server applicazione e database del vecchio Metodo (dopo un backup) |
| `metodoconsole allinea v1 [--prova] [--conferma] [--dal-anno AAAA]` | Dopo il passaggio (vale v3): riporta in Metodo v1 ordini, righe, note e storico scadenze cambiati in v3 (vedi sotto) |
| `sudo metodoconsole allinea v3\|v1 --automatico 03:15` / `off` / `stato` | Allineamento automatico ogni giorno all'orario scelto, nel verso indicato |

Dove serve un `NOME` di backup basta l'inizio (`20261120`), una parte della nota (`prima-di-abc1234`) oppure
`ultimo`.

## Interfaccia

`metodoconsole` da solo (o `metodoconsole pannello`) apre l'interfaccia a schermo intero, anche via SSH
(`ssh -t server metodoconsole`). È fatta con [Textual](https://textual.textualize.io/): `installa.sh` la mette in
un ambiente Python dedicato (`/opt/metodoconsole/venv`, serve `python3-venv`). I comandi da riga di comando e i
controlli automatici non ne hanno bisogno. Aprila con `sudo` per vedere tutto (firewall, SSH, porte).

Schede (tasti **1-8**, oppure clic):

| Scheda | Cosa mostra | Cosa si fa |
|---|---|---|
| 1 Panoramica | Server (sistema, carico, memoria, dischi), servizi di Metodo v2, backup, controlli automatici, riepilogo della sicurezza e **avvisi con cosa fare** | — |
| 2 Docker | Tutti i container (anche di altri progetti, es. un vecchio `dumetodo`), stato, salute, porte, CPU e memoria; spazio usato, immagini, volumi | Avvia, ferma, riavvia, log (Invio), dettagli (senza le password), console nel container, pulizia di immagini e cache |
| 3 Log | Log di tutti i servizi o di uno, errori del sistema (journal), controlli automatici, ultima scansione antivirus | Segui in tempo reale, solo errori, cerca |
| 4 Sicurezza | Controlli con **cosa fare**: firewall, SSH (root, password), fail2ban, accessi falliti nelle 24 ore e IP più insistenti, antivirus, aggiornamenti di sicurezza, porte aperte, permessi del `.env` | Firewall (ufw): attiva (consentendo prima la porta SSH), disattiva, consenti porta, blocca IP, elimina regola, installa. Antivirus (ClamAV): installa, aggiorna firme, scansione in background. Fail2ban: installa, blocca/sblocca IP |
| 5 Disco | Uso dei dischi, chi occupa spazio (Docker, registro di sistema, backup, cache di apt), cartelle più grandi | Pulisci Docker, riduci il registro, pulisci la cache di apt, ruota i backup, analizza una cartella (Invio per entrare) |
| 6 Backup | Backup con data, età, dimensione, versione e nota; conservazione e copia remota | Nuovo, verifica, dettagli, ripristina |
| 7 Diagnostica | I controlli di `metodoconsole diagnostica` | Esegui di nuovo |
| 8 Aggiornamenti | Pacchetti da aggiornare (di sicurezza in evidenza), aggiornamenti automatici, riavvio richiesto | Aggiorna il sistema, attiva gli aggiornamenti automatici, aggiorna Metodo v2, riavvia il server |

Ovunque: **A**/**F**/**R** avvia, ferma, riavvia tutto Metodo v2 · **b** backup · **Ctrl+R** aggiorna · **q** esci.

- Ogni azione che cambia il server chiede conferma; riavvio del server e ripristino due volte.
- Le operazioni lunghe (avvio, backup, ripristino, apt…) sospendono l'interfaccia e mostrano l'output normale:
  con Invio si torna. Senza root, le azioni di sistema passano da `sudo`.
- Le letture lente girano in background: l'interfaccia non si blocca.
- I valori scritti a mano (porte, indirizzi IP) vengono controllati prima di finire in un comando.
- Docker apre le porte pubblicate senza passare da ufw: la scheda Sicurezza lo segnala.

## Prelievo dei dati da Metodo

Importa anni di produzione direttamente dal database di Metodo: lo fa a blocchi, con un limite di banda, e si
può interrompere e riprendere (dettagli nel README di Metodo v2, «Prelievo dal Metodo in produzione»).

1. Metti l'indirizzo del database di Metodo nel `.env` di Metodo v2 e riavvia (`metodoconsole riavvia`):
   `METODO_DB_URL=postgres://utente-sola-lettura:password@host:5432/metodo`.
   * Se non lo vuoi nel `.env`, MetodoConsole lo chiede senza mostrarlo a schermo, oppure lo legge dalla
     variabile `METODO_DB_URL`.
   * Se il database di Metodo non è raggiungibile in rete, apri un tunnel SSH sul server:
     `ssh -C -N -L 0.0.0.0:15432:localhost:5432 utente@server-metodo`. Nell'indirizzo usa poi
     `host.docker.internal:15432`.
2. `metodoconsole prelievo verifica`: controlla la connessione e lo schema, e mostra quanti record ci sono.
3. `metodoconsole prelievo avvia`: fa un backup di sicurezza del database, poi avvia il prelievo in un
   container dedicato.
   * Il prelievo continua anche se chiudi la sessione SSH.
   * Opzioni: `--max-kb 256 --pausa 1` per pesare meno sulla rete di Metodo; `--ricomincia ordini righe
     consegne` per rileggere e aggiornare i dati già presi.
4. Per seguirlo:
   * `metodoconsole prelievo log -f` mostra l'avanzamento, con percentuale e tempo stimato;
   * `metodoconsole prelievo stato` mostra a che punto è ogni passo.
5. `metodoconsole prelievo ferma` lo interrompe in modo pulito: il blocco in corso viene annullato.
   `prelievo avvia` riparte da dove era arrivato.

Rilanciato nei giorni seguenti, `prelievo avvia` prende solo i record nuovi. Il giorno del passaggio basta un
ultimo lancio con Metodo fermo. Tutti gli avvisi del prelievo (ordini duplicati, righe senza ordine…)
finiscono nel file `prelievo-metodo.log` nella cartella dei file caricati, che è inclusa nei backup.
`metodoconsole diagnostica` segnala se un prelievo si è interrotto. A migrazione finita togli
`METODO_DB_URL` dal `.env`.

### Metodo e Metodo v2 insieme (allineamento)

Finché si lavora ancora sul Metodo in produzione, un comando porta in Metodo v2 quello che è cambiato:

```bash
metodoconsole allinea
```

- **non importa utenti e lavoratori**: si gestiscono in Metodo v3. Si collegano solo quelli che ci sono già (stesso
  nome utente; stessa matricola per i lavoratori del committente predefinito); le timbrature di lavoratori che in
  v3 non ci sono vengono saltate e contate nel riepilogo. Il primo prelievo (`prelievo avvia`) invece li importa;
- prende i record **nuovi** (ordini, righe, note, storico scadenze, consegne e DDT, tracce, timbrature) e i **ticket** con le risposte (i ticket già presenti avanzano di stato se in Metodo sono andati avanti, mai indietro);
- **rilegge gli ordini vivi dell'anno in corso** con tutte le loro righe e ne aggiorna stato, urgenza, scadenze,
  consegne, evasioni, blocchi, bolle, quantità e righe annullate o sostituite. Vivi = aperti in Metodo, aperti in
  Metodo v2 (anche se chiusi nel frattempo in Metodo) o con inserimento, scadenza o consegna negli ultimi 60 giorni
  (`--giorni N` per cambiarli). Gli ordini degli **anni precedenti** si ricontrollano solo se lo chiedi:
  `metodoconsole allinea --dal-anno 2025` (dal 2025 in poi);
- alla fine dice quanti ordini ha ricontrollato e quanti ne ha cambiati (con i cambi di stato) e quante righe
  sono cambiate o nuove; il dettaglio è in `metodoconsole prelievo log`;
- dura pochi minuti, resta in primo piano e non fa il backup (`--backup` per farlo prima).

Se il vecchio Metodo è sullo **stesso server**, Metodo v2 (in Docker) raggiunge il suo database attraverso un
ponte, che va tenuto acceso finché dura la coesistenza (al posto del `systemd-run … socat` temporaneo):

```bash
sudo apt install -y socat
sudo systemctl enable --now metodoconsole-ponte-db.service
```

Ascolta solo sull'indirizzo della rete di Docker (172.17.0.1:15432), non da fuori; a migrazione finita:
`sudo systemctl disable --now metodoconsole-ponte-db.service`.

Per farlo da solo **ogni giorno a un orario** (come un cron): `sudo metodoconsole allinea --automatico 03:15`.
L'orario è quello **italiano** (ora legale compresa), anche se il server è in UTC.
Più volte al giorno: `--automatico 06:00,13:30`; cambiare orario: rilancia con quello nuovo; vedere quando
parte: `metodoconsole allinea --automatico stato`; spegnere: `--automatico off`; esito: `journalctl -u
metodoconsole-allinea`. Se il server era spento a quell'ora parte alla riaccensione; se non riesce manda
un'email agli amministratori. Evita le 02:30, quando parte il backup notturno.

**Attenzione: durante la coesistenza vale Metodo.** Su un ordine che c'è anche in Metodo, quello che si cambia in
Metodo v2 (stato, scadenze, righe) viene riportato al valore di Metodo dal successivo allineamento. Vale anche per
gli ordini arrivati a Metodo v2 dalla casella email condivisa (tutti e due leggono la stessa casella): sono gli
stessi ordini di Metodo, e vengono allineati con le loro righe, senza copie. Le cose che esistono solo in Metodo v2
(ordini che in Metodo non ci sono, note scritte in Metodo v2, ticket, tracciature) restano.
Le note modificate o cancellate in Metodo dopo il primo prelievo non cambiano in Metodo v2.

### Dopo il passaggio a v3: allineamento verso Metodo v1

Quando si passa in produzione a v3, **vale v3** e il vecchio Metodo (v1) resta solo in **consultazione**: nessuno
ci lavora più. Per tenerlo aggiornato si allinea nel verso opposto:

```bash
metodoconsole allinea v1 --prova       # mostra cosa cambierebbe in Metodo v1, senza scrivere niente
metodoconsole allinea v1 --conferma    # la prima volta: da qui in poi vale v3
metodoconsole allinea v1               # le volte successive
sudo metodoconsole allinea v1 --automatico 03:15   # ogni giorno (sostituisce l'automatico di «allinea v3»)
```

- **Ordini** del committente predefinito (DMG): stato, urgenza, tipo, reparto, scadenza e consegna; gli ordini
  nati in v3 vengono creati in Metodo v1;
- **righe**: articolo, quantità, prezzo, sconto, date, evasione, bolla, blocco, annullate e sostituite; le righe
  nate in v3 vengono create (le divisioni «0/2» diventano «D0» come in Metodo v1);
- **note condivise** scritte in v3 (le interne no) e **storico delle scadenze**: si aggiungono.

Si confronta ogni ordine con Metodo v1 e si scrive solo la differenza: rilanciato non cambia niente. Si
controllano gli ordini dell'anno in corso aperti, quelli con date negli ultimi 60 giorni (`--giorni N`) e tutti
quelli cambiati in v3 dall'ultimo allineamento (`--dal-anno AAAA` per gli anni precedenti).

Serve un utente del database di Metodo v1 **con permesso di scrittura** (INSERT e UPDATE su `Prod_ordine`,
`Prod_linea`, `Prod_note`, `Prod_ordine_note`, `Prod_storicoscadenza` e le loro sequenze), in `METODO_DB_URL`.
Dopo il primo `allinea v1`, **`allinea v3` si rifiuta**: riporterebbe in v3 i dati vecchi di Metodo v1 (se è
proprio quello che vuoi: `--forza`). Prima del passaggio conviene fare un backup di Metodo v1.

## Passaggio a v3 e dismissione del vecchio Metodo (v1)

Il vecchio Metodo gira sullo stesso server senza container: un servizio systemd (gunicorn…), una cartella con
`manage.py`, un database PostgreSQL locale e un sito di nginx o Apache per il suo dominio (es.
`metodo.gekotecnologie.com`). MetodoConsole lo trova da solo (`metodoconsole v1 stato`); se serve, si indica in
`metodoconsole.conf`:

```ini
[metodo1]
cartella = /root/Metodo
servizio = gunicorn_metodo
database = metodo
dominio = metodo.gekotecnologie.com
backup = /var/backups/metodo-v1
```

Il giorno del passaggio:

```bash
sudo metodoconsole v1 backup --nota prima-del-passaggio   # database + applicazione del vecchio Metodo
sudo metodoconsole v1 passa-a-v3                          # il dominio porta a Metodo v3, il vecchio Metodo si ferma
```

`passa-a-v3`:
- spegne i siti di nginx/Apache del dominio spostandoli in `metodoconsole-disattivati/` (non li cancella) e ne crea uno che porta il dominio a Metodo v3
  (`127.0.0.1:METODO_PORTA`), con lo **stesso certificato HTTPS**; se la configurazione non è valida torna tutto
  com'era;
- aggiunge il dominio al `.env` di Metodo v3 (`DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `SITE_URL`)
  e lo riavvia;
- ferma e disattiva il servizio del vecchio Metodo e il suo socket systemd (che altrimenti lo riaccende): resta
  installato ma non risponde più (oscurato). Se risulta ancora acceso: `sudo metodoconsole v1 ferma`;
- controlla il **DNS**: se il dominio punta già a questo server non c'è altro da fare; se punta altrove, il
  record A va cambiato dal pannello del provider del dominio (MetodoConsole lo segnala).

Per tornare indietro: `sudo metodoconsole v1 torna-a-v1` (siti, `.env` e servizio come prima).
Ripristinare il vecchio Metodo da un backup: `sudo metodoconsole v1 ripristina [NOME]` (database con
`pg_restore`, applicazione in una cartella nuova: quella attuale resta accanto, rinominata).

Prima di eliminarlo conviene lanciare `sudo metodoconsole v1 copia-file`, così v3 ha tutti i file delle tracciature.

Quando il vecchio Metodo non serve più, `sudo metodoconsole v1 elimina`: fa un ultimo backup, poi cancella il
servizio, il database, la cartella e i siti spenti, e spegne l'allineamento automatico e il ponte verso il suo
database. Sul server resta solo Metodo v3; i backup del vecchio Metodo restano in `/var/backups/metodo-v1`
(da copiare altrove e cancellare quando non servono più). Si rifiuta se il dominio non è ancora passato a v3
(`--senza-passaggio` se il dominio non serve) o se la cartella non è quella del vecchio Metodo.

## Diagnostica

```bash
metodoconsole diagnostica                 # tutte le aree trovate sul server (uscita 0 = ok, 1 = attenzione, 2 = errore)
metodoconsole diagnostica --elenco        # le aree e quali sono state trovate
metodoconsole diagnostica --area posta web
metodoconsole diagnostica --json          # per altri strumenti di monitoraggio
```

Va lanciata con `sudo`: senza, molti controlli dicono «non verificato: serve sudo». Nessun controllo cambia
qualcosa sul server. Lo stesso controllo gira da solo ogni 15 minuti (`metodoconsole-controllo.timer`) e manda
gli avvisi (per riceverli solo per gli errori: `[avvisi] livello = errore`); nell'interfaccia è la scheda
«7 Diagnostica».

**Sistema** — versione del sistema e fine del supporto (Ubuntu, Debian), riavvio richiesto, aggiornamenti di
sicurezza in attesa, carico della CPU, memoria e swap, processi chiusi per mancanza di memoria, spazio e inode di
ogni disco, servizi systemd falliti, orologio sincronizzato, dimensione dei log.

**Sicurezza** — firewall (ufw o nftables) attivo; porte in ascolto su tutti gli indirizzi, con le porte dei
database (PostgreSQL, MySQL, Redis, MongoDB, API di Docker…) segnalate come **errore se il firewall le lascia
aperte a Internet**; accesso SSH di root e con password; fail2ban; tentativi di accesso falliti; utenti con
poteri di root o senza password; regole sudo senza password; aggiornamenti automatici di sicurezza.

**Web** (nginx o Apache) — servizio attivo, configurazione valida (`nginx -t`), versione nascosta, protocolli
TLS insicuri, errori 5xx dell'ultima ora nell'access log; certificati di Let's Encrypt e rinnovo automatico;
per ogni sito (quelli in `[web] url`, altrimenti quelli in ascolto su 443): risposta e tempo, certificato
presentato, redirect da http a https, intestazioni di sicurezza (HSTS, X-Content-Type-Options).

**Posta** (Postfix, Exim, Dovecot) — servizi (anche DKIM e antispam), **relay aperto**, coda (messaggi, rinviati,
il più vecchio), consegne e rimbalzi di oggi e ieri, accessi falliti, certificati TLS sulle porte 25, 465, 587 e
993; per i domini (`[posta] domini`): MX, SPF (uno solo, senza `+all`), DMARC, DKIM; nome inverso (PTR)
dell'indirizzo del server e liste nere (Spamhaus, SpamCop, Barracuda).

**Database** installati sul server, non in container — PostgreSQL (ogni cluster: versione, dimensioni, indirizzi
di ascolto, connessioni, query lente e transazioni ferme, rischio di wraparound, regole `trust` in pg_hba.conf),
MySQL/MariaDB (ascolto, connessioni, utenti anonimi, root da remoto, query lente), Redis (protezione, memoria).

**Applicazioni Django** senza container — trovate da sole tra i servizi systemd con gunicorn, uwsgi, daphne o
uvicorn (o dichiarate con `[app:nome]`): servizio e riavvii, socket, risposta del sito, `manage.py check
--deploy` (DEBUG attivo, SECRET_KEY debole, cookie e HSTS), migrazioni non applicate, versione di Django e di
Python con la fine del supporto, file con le password leggibili da tutti. `manage.py` gira con l'utente e
l'ambiente del servizio.

**Docker** (qualunque progetto) — demone, container non sani o in riavvio continuo, container fermati con errore,
spazio recuperabile.

**Senza Metodo v2** `installa.sh` mette solo la diagnostica e il suo controllo orario; per ricevere gli avvisi
indica `[avvisi] destinatari` (partono con il `sendmail` di Postfix o Exim del server).

### Metodo v2

**Server e Docker**

- Docker attivo.
- `.env` presente e non leggibile da altri utenti.
- Ogni servizio in esecuzione, sano e senza riavvii continui.
- Migrazione all'avvio riuscita.
- Risposta di `/salute/`, cioè database e cache raggiungibili dall'applicazione.
- Errori nei log dell'ultima ora.
- Indirizzo pubblico raggiungibile e giorni di validità del certificato https, se indicato nella configurazione.
- Spazio libero sul disco di Docker e su quello dei backup (gli altri dischi e l'orologio sono nell'area Sistema).
- Età dell'ultimo backup.

**Applicazione** (comando `manage.py diagnostica` dentro il container)

- PostgreSQL: versione, dimensione, connessioni.
- Migrazioni non applicate.
- Redis.
- Worker Celery che rispondono.
- Lavori periodici eseguiti di recente.
- Casella ordini: ultima lettura ed errori.
- Email in errore o ferme in coda.
- Problemi di importazione da gestire.
- Cartella dei file caricati scrivibile.
- Impostazioni di sicurezza: DEBUG, chiave segreta, https, presenza di un amministratore.

Gli avvisi email partono quando compare un problema o cambia, si ripetono ogni 6 ore finché dura, e un'ultima
email avvisa quando tutto è tornato a posto.

## Backup

Ogni backup è una cartella in `/var/backups/metodo/AAAAMMGG-HHMMSS[-nota]/` con:

| File | Contenuto |
|---|---|
| `database.dump` | il database (`pg_dump` in formato custom, compresso) |
| `file.tar.gz` | i file caricati: foto, allegati, bolle |
| `env` | copia del `.env` (permessi 600): contiene la chiave che cifra la password della casella ordini |
| `manifesto.json` | data, versione di Metodo v2 e di PostgreSQL, numero di tabelle e file, impronte SHA-256 |

Un backup si scrive in una cartella temporanea e diventa visibile solo se è completo. Subito dopo viene
verificato: impronte e lettura con `pg_restore`.

**Rotazione.** Si tiene l'ultimo backup di oggi, quello di ognuna delle ultime 3 settimane e quello del mese
(`conserva_giornalieri = 1`, `conserva_settimanali = 3`, `conserva_mensili = 1` in configurazione); dei backup
fatti da `aggiorna` prima di un aggiornamento (`prima-di-<versione>`) resta solo l'ultimo. L'ultimo backup non viene mai eliminato. La pulizia avviene dopo ogni backup e
dopo il backup di `aggiorna`.

**Copia su un altro computer.** Un backup sullo stesso disco del server non protegge da un guasto del disco.
Indica in `copia_remota` una destinazione rsync, es. `backup@nas.azienda.local:/backup/metodo`. Serve una
chiave SSH senza password per root verso quel computer. In alternativa, fai copiare `/var/backups/metodo`
dal sistema di backup aziendale.

## Ripristino

```bash
metodoconsole backup-elenco
```

```bash
metodoconsole ripristina 20261120-023000
```

MetodoConsole:

1. verifica il backup;
2. fa un **backup di sicurezza** dei dati attuali (nota `prima-del-ripristino`);
3. ferma web, worker e beat;
4. ricrea il database e carica i dati;
5. rimette i file caricati;
6. riavvia Metodo v2, che applica le migrazioni del codice attuale.

Se un ripristino è stato un errore, si torna indietro ripristinando il backup `prima-del-ripristino`.

**Su un server nuovo** (es. dopo un guasto):

1. Installa Docker e Metodo v2.
2. Copia la cartella del backup in `/var/backups/metodo/`.
3. Copia il file `env` del backup in `.env` di Metodo v2. Così restano valide la chiave segreta e la password
   cifrata della casella ordini.
4. Esegui `metodoconsole avvia` e poi `metodoconsole ripristina NOME`.

## Aggiornamento

```bash
metodoconsole aggiorna
```

1. Controlla che non ci siano file modificati a mano.
2. Scarica il codice nuovo (`git fetch`). Se non c'è niente di nuovo si ferma.
3. Fa un backup con la nota `prima-di-<versione>`.
4. Aggiorna il codice, ricostruisce le immagini e riavvia; le migrazioni partono da sole.
5. Aspetta che Metodo v2 torni in salute ed esegue la diagnostica.

Se qualcosa va storto stampa i comandi esatti per tornare alla versione precedente con i dati di prima.

## Disinstallazione

```bash
sudo ./MetodoConsole/disinstalla.sh
```

Rimuove il comando `metodoconsole`, i controlli automatici (backup notturno e diagnostica), l'interfaccia
(`/opt/metodoconsole`) e lo stato interno. Chiede conferma e non parte se è in corso un backup o un ripristino.
**Metodo v2 non viene toccato**: container, database e file caricati restano e continuano a funzionare.

| Opzione | Effetto |
|---|---|
| `--configurazione` | Elimina anche `/etc/metodoconsole` e i log di MetodoConsole |
| `--backup` | Elimina anche **tutti i backup** (chiede di scrivere `ELIMINA`, anche con `--si`) |
| `--si` | Non chiede conferma (non vale per i backup) |

Restano sempre la cartella del repository (si reinstalla con `installa.sh`) e i programmi di sistema installati
dall'interfaccia (ufw, ClamAV, fail2ban, unattended-upgrades): si tolgono con `apt remove`.

## Configurazione

Il file è `/etc/metodoconsole/metodoconsole.conf`; l'esempio commentato è
[`metodoconsole.conf.example`](metodoconsole.conf.example). Si può usare un altro file con
`metodoconsole --conf FILE …` o la variabile `METODOCONSOLE_CONF`.

I log dei controlli automatici si leggono con:

```bash
journalctl -u metodoconsole-controllo -u metodoconsole-backup
```
