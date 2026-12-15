# MetodoConsole

Console di controllo del server: una **diagnostica a tutto tondo** di qualunque server Debian/Ubuntu (sistema,
sicurezza, siti web, posta, database, Docker) e la gestione di Metodo v2 (Docker Compose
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
| `metodoconsole backup-elimina NOME` | Elimina un backup (chiede di scrivere ELIMINA; `--si` per non chiedere) |
| `metodoconsole backup-elenco` | Elenco dei backup con dimensione, versione di Metodo v2 e nota |
| `metodoconsole backup-verifica NOME` | Controlla che un backup sia integro e leggibile |
| `metodoconsole ripristina NOME` | Ripristina database e file da un backup (chiede di scrivere RIPRISTINA). `--solo-database` lascia i file caricati come sono |
| `metodoconsole aggiorna` | Scarica il codice nuovo, fa un backup, ricostruisce e riavvia, poi la diagnostica |
| `metodoconsole avvia` / `ferma` / `riavvia [servizio]` | Avvia, ferma o riavvia Metodo v2 o un solo servizio (`db`, `redis`, `web`, `worker`, `beat`). `avvia --ricostruisci` ricostruisce l'immagine |
| `metodoconsole log [servizio] [-f]` | Log dei servizi; `--errori` mostra solo gli errori delle ultime 24 ore; `--da 2h` |
| `metodoconsole manage COMANDO` | Comando di Django, es. `metodoconsole manage changepassword admin` |
| `metodoconsole psql` | Console SQL del database |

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
| 6 Backup | Backup con data, età, dimensione, versione e nota; conservazione e copia remota | Nuovo, verifica, dettagli, elimina, ripristina |
| 7 Diagnostica | I controlli di `metodoconsole diagnostica` | Esegui di nuovo |
| 8 Aggiornamenti | Pacchetti da aggiornare (di sicurezza in evidenza), aggiornamenti automatici, riavvio richiesto | Aggiorna il sistema, attiva gli aggiornamenti automatici, aggiorna Metodo v2, riavvia il server |

Ovunque: **A**/**F**/**R** avvia, ferma, riavvia tutto Metodo v2 · **b** backup · **Ctrl+R** aggiorna · **q** esci.

- Ogni azione che cambia il server chiede conferma; riavvio del server e ripristino due volte.
- Le operazioni lunghe (avvio, backup, ripristino, apt…) sospendono l'interfaccia e mostrano l'output normale:
  con Invio si torna. Senza root, le azioni di sistema passano da `sudo`.
- Le letture lente girano in background: l'interfaccia non si blocca.
- I valori scritti a mano (porte, indirizzi IP) vengono controllati prima di finire in un comando.
- Docker apre le porte pubblicate senza passare da ufw: la scheda Sicurezza lo segnala.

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

Il vecchio Metodo (v1) non c'è più: la diagnostica (e quindi `aggiorna`, che la esegue alla fine) non controlla
più servizi gunicorn/Django fuori dai container, né lo stato del prelievo o dell'allineamento con v1.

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
| `file/` | i file caricati (foto, allegati, bolle), uno per uno; nei backup precedenti era `file.tar.gz` |
| `env` | copia del `.env` (permessi 600): contiene la chiave che cifra la password della casella ordini |
| `manifesto.json` | data, versione di Metodo v2 e di PostgreSQL, tipo, numero di tabelle e file, impronte SHA-256 |

**Backup completi e differenziali.** Il database si salva sempre per intero (è piccolo). Per i file caricati il
primo backup di ogni versione di Metodo è **completo** (tutti i file); i successivi della stessa versione sono
**differenziali**: si copiano solo i file nuovi o cambiati rispetto a quel completo, quelli uguali diventano
collegamenti fisici (hard link) ai suoi e non occupano altro spazio. Ogni backup resta comunque completo e si
ripristina da solo; eliminare un backup, anche il completo, non rovina gli altri. Nella scheda Backup la colonna
«Occupa» è lo spazio proprio di ogni backup (quello che si libera eliminandolo). `metodoconsole backup --completo`
forza una copia completa. La copia remota usa `rsync -H`, che conserva i collegamenti.

Un backup si scrive in una cartella temporanea e diventa visibile solo se è completo. Subito dopo viene
verificato: impronte e lettura con `pg_restore`.

**Rotazione.** Si tiene l'ultimo backup di oggi, di ieri e dell'altro ieri (`conserva_giorni = 3` in
configurazione) più l'ultimo fatto da `aggiorna` prima di un aggiornamento (`prima-di-<versione>`); gli altri si
eliminano dopo ogni backup e dopo il backup di `aggiorna`. Si contano i giorni che hanno un backup: se i backup si
fermano, gli ultimi restano. L'ultimo backup non viene mai eliminato. Un backup si elimina a mano dalla scheda
Backup («Elimina») o con `metodoconsole backup-elimina NOME`; l'unico backup rimasto non si elimina.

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
