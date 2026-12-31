# Manuale utente di Metodo

Metodo gestisce la produzione: gli ordini del Cliente, la pianificazione dei reparti, le consegne con bolla e
DDT, il magazzino, la qualità e la tracciabilità. Questo manuale descrive ogni sezione dell'applicazione.

Ogni pagina di Metodo ha in alto a destra un piccolo pulsante **?**: apre in una scheda separata il capitolo
del manuale che riguarda quella pagina.

Ognuno vede solo le sezioni per cui ha il permesso: se nel tuo menu manca una voce descritta qui, chiedi a un
amministratore di abilitarla (vedi [Utenti e permessi](#utenti-e-permessi)).

## Primi passi

### Accesso e password

- Entra con il nome utente e la password ricevuti dall'amministratore.
- Se la password è stata impostata da un amministratore, al primo accesso Metodo chiede di sceglierne una
  nuova: scrivi la password attuale, poi due volte la nuova. Finché non la cambi le altre pagine non si aprono.
- La password deve avere almeno 10 caratteri, non solo numeri, non troppo simile al nome utente e non tra le
  più comuni.
- Per cambiarla in qualsiasi momento: clicca il cerchio con la tua iniziale (in alto a destra) →
  **Cambia password**. Dallo stesso menu esci con **Esci**.
- Se hai dimenticato la password, chiedi a un amministratore una **password temporanea**.

### La barra in alto

- **Logo e scritta Metodo**: riportano alla pagina iniziale.
- **Menu**: le sezioni (Ordini, Produzione, Spedizioni, Magazzino, Qualità, Report, Utilità, Amministrazione).
  Le sezioni con più pagine si aprono a tendina.
- **Cerca ordine**: il campo a destra apre subito un ordine. Scrivi una parte del numero, la serie, l'appendice
  o l'anno e scegli dall'elenco: non serve scrivere il codice completo.
- **Modalità reparto** (icona accanto alla ricerca): ingrandisce testi e pulsanti, utile sui PC e sui tablet dei
  reparti. Si ricorda la scelta su quel dispositivo.
- **?**: apre il capitolo del manuale della pagina in cui ti trovi.

In fondo a ogni pagina sono scritte la versione del server e, se usi il client desktop, quella del client:
servono all'assistenza per capire se tutto è aggiornato.

### Scegliere un ordine nei moduli

Dove un modulo chiede un ordine (tracce, controlli qualità, foto, cambia ordine…) non si scrive il codice a
mano: si inizia a scrivere e si sceglie dall'elenco. Un ordine è identificato da **serie, numero, appendice e
anno**, e l'elenco li mostra tutti, con stato e scadenza, così non si confondono ordini con lo stesso numero.
Con il campo vuoto l'elenco propone gli ordini aperti con la scadenza più vicina.

### Tabelle: ordinare e filtrare

Tutte le tabelle si possono:

- **ordinare** cliccando l'intestazione di una colonna (un secondo clic inverte l'ordine);
- **filtrare** scrivendo nel campo sotto l'intestazione: restano solo le righe che contengono il testo.

Ordinamento e filtro agiscono sulle righe mostrate nella pagina; per cercare tra tutti i dati usa i filtri e
il pulsante **Cerca** della pagina.

Ordinamento e filtri di colonna **restano** anche quando un'azione su una riga ricarica la pagina (per esempio
**Ricevi** o **Elimina** in Richiesta materiali) o quando la ricarichi. Aprendo la pagina dal menu o da un altro
collegamento si riparte dall'ordine e dalla tabella senza filtri.

### Annunci

Gli amministratori possono pubblicare annunci (fermi macchina, scadenze, avvisi): compaiono in cima alla
pagina all'accesso. **Chiudi** li nasconde.

### Uso da telefono e tablet

Metodo funziona anche da telefono: il menu si apre con il pulsante ☰, e le tabelle larghe diventano schede
una sotto l'altra. Dal telefono si possono anche scattare foto e allegarle a un ordine, con una tracciatura che
ha un campo *Fotografia* (vedi [Tracciatura](#tracciatura)).

> **Ore in ore:minuti.** In tutto il programma le ore si mostrano in formato sessagesimale: 7:30 vuol dire sette ore e
> mezza (non 7,30). Nelle esportazioni Excel (cartellino, presenze, timbrature, report, pianificazione, tabulati) le ore
> sono durate di Excel in formato `[h]:mm`: si leggono 7:30, si sommano e superano le 24 ore (165:15). Dove si scrivono
> ore (ore giornaliere, giustificativi, correzioni delle ore lavorate) si può usare sia 7:30 sia 7,5.

## Il client desktop

Il client desktop (`metodo-client.exe`) è il programma consigliato per lavorare con Metodo sui PC: apre
solo Metodo e aggiunge funzioni che un browser non ha.

### Schede

- **Ctrl+T** o il pulsante **+** apre una nuova scheda; **Ctrl+W** o la **×** la chiude; il clic centrale su
  una scheda la chiude.
- **Ctrl+Tab** / **Ctrl+PagSu** / **Ctrl+PagGiù** passano da una scheda all'altra.
- **Ctrl+clic** o clic centrale su un link, oppure *Apri in nuova scheda* dal tasto destro, aprono la pagina in
  una nuova scheda.
- L'accesso vale per tutte le schede. Alla chiusura il client ricorda le schede aperte e le riapre al
  prossimo avvio.

### Menu del tasto destro

Il tasto destro apre un menu con il logo dell'azienda e le voci adatte a ciò che hai sotto il mouse:

- **Aggiorna pagina**;
- **Copia tabella**, **Copia colonna**, **Copia riga**: copiano i dati in un formato che si incolla
  direttamente in Excel;
- **Copia selezione** e **Incolla**;
- sugli ordini e sulle righe, le azioni rapide (apri ordine, apri in nuova scheda…).

Le voci sono decise dall'amministratore in Configurazione e dipendono dai tuoi permessi.

### Scorciatoie da tastiera

Premi **F1** per vedere l'elenco delle scorciatoie attive. Quelle predefinite:

| Tasto | Azione |
|---|---|
| F1 | Elenco delle scorciatoie |
| F2 | Cerca un ordine |
| F3 | Elenco ordini |
| F4 | Agenda ordini |
| F6 | Consegna |
| F7 | DDT |
| F8 | Importazione ordini |
| F9 | Richiesta materiali |
| F10 | Dashboard |
| Ctrl+Shift+N | Nuova scheda |

Valgono inoltre: **Ctrl+P** stampa, **Ctrl +** / **Ctrl −** / **Ctrl 0** zoom, **F11** schermo intero,
**Alt+←** / **Alt+→** indietro e avanti.

### Cambia server

Il pulsante a destra nella barra delle schede mostra il server collegato (pallino verde). Cliccandolo si può
indicare un altro indirizzo; **Annulla** lascia il server attuale. Cambiando server le altre schede si
chiudono.

### Aggiornamenti del client

Quando l'amministratore pubblica una versione nuova, nella pagina compare l'avviso **È disponibile un
aggiornamento**. Con **Aggiorna ora** il client scarica la nuova versione, controlla che il file sia integro e si
riavvia riaprendo le schede. La versione del client è scritta in fondo alla pagina e nel suggerimento
dell'icona in alto a sinistra.

## Chat

Nel client desktop il pulsante **💬 Chat** nella barra delle schede apre il pannello della chat a destra
(serve il permesso *Usare la chat*).

- Le chat sono **solo 1 a 1**, tra due persone.
- **Persone**: l'elenco dei colleghi, con chi è collegato in quel momento. Cerca un nome e clicca per scrivere.
- **Conversazioni**: le chat in corso, con il numero di messaggi non letti.
- Scrivi in basso e premi **Invio** (o **Invia**).
- I messaggi sono **salvati sul server**: puoi scrivere anche a chi non è collegato, li leggerà al prossimo
  accesso. Chiudere una conversazione (✕) la toglie dall'elenco, ma i messaggi restano.
- All'arrivo di un messaggio: il numero dei non letti compare sul pulsante Chat, la pagina mostra un avviso e,
  se il client non è in primo piano, Windows mostra una notifica e l'icona lampeggia nella barra delle
  applicazioni.

## Ordini

### Elenco ordini

La pagina **Produzione → Elenco ordini** parte vuota, perché gli ordini sono migliaia: imposta almeno un filtro e
premi **Cerca** (o Invio).

- Filtri: ordine (numero, serie, appendice), articolo, anno, categoria, scadenza dal/al, *Solo aperti*.
- **Azzera** pulisce i filtri.
- Ogni riga mostra stato, scadenza, righe, pezzi, reparto e un segnale se ci sono **note non lette**.
- Clicca un ordine per aprirne il dettaglio.
- **Segnalibro 🔖**: clicca il 🔖 di un ordine (a inizio riga nell'elenco ordini, accanto al numero nelle schede
  dell'**Agenda ordini** e dell'**Agenda pulsanti**) per segnare dove sei arrivato a controllare. L'ordine resta
  evidenziato in giallo, in elenco e in agenda, anche cambiando pagina o filtri (la pagina ci si porta da sola).
  Puoi segnarne quanti vuoi: segnarne un altro non toglie i precedenti. Un segnalibro si toglie solo con un altro
  clic sullo stesso 🔖, oppure tutti insieme uscendo da Metodo. Se un ordine segnato è in un'altra pagina
  dell'elenco, in alto compare il link per andarci.
- **Tornare dove eri**: se apri una commessa dall'elenco ordini, dall'Agenda ordini, dall'Agenda pulsanti o
  dall'elenco articoli, tornando indietro (con il pulsante ← in alto o con quello del browser) la pagina si
  riporta all'altezza di quella commessa, che lampeggia un istante: non perdi il segno.

Nel dettaglio dell'ordine, **Stampa** apre in una nuova scheda la pagina di stampa con solo l'intestazione
dell'ordine e le righe attive (articolo, descrizione, quantità in pezzi o metri, scadenza; il prezzo solo a chi
può vederlo) e apre subito la stampa del sistema, da cui si può anche **salvare in PDF**.

Il pulsante **←** in alto nelle pagine (ordine, DDT, anagrafiche…) torna alla **pagina da cui sei
arrivato**, con i filtri com'erano, qualunque fosse: elenco ordini, agenda, report, un altro ordine. Se apri la
pagina direttamente (link, nuova scheda) porta all'elenco della sezione.

### Elenco articoli

**Produzione → Elenco articoli** usa gli stessi filtri dell'elenco ordini ma mostra una riga per ogni articolo
degli ordini trovati: **articolo** (prima colonna), descrizione, **ordine** (clic per aprirlo), **numero di riga**
nell'ordine, quantità, scadenza e stato. Con il filtro *Articolo* restano solo le righe di quell'articolo (basta
una parte del codice). Gli articoli a **metri** (unità di misura *Metri* nell'anagrafica articoli, es. i cavi)
hanno la quantità nella colonna **Metri**, gli altri nella colonna **Qtà**: in alto il totale delle righe, dei pezzi
e dei metri. **Excel** scarica l'elenco con le stesse due colonne e una riga di totale in fondo.

### Stati dell'ordine

| Stato | Significato |
|---|---|
| Inserito | Ordine ricevuto, da lavorare |
| Lavorato con mancanze | In lavorazione, manca qualcosa per completarlo |
| In spedizione | Pronto: compare nella pagina Consegna |
| Evasione parziale | Consegnata solo una parte delle righe |
| Consegnato | Tutte le righe consegnate |
| Annullato | Ordine annullato |

Lo stato si cambia dal dettaglio dell'ordine; i passaggi non ammessi vengono rifiutati con un messaggio.

### Dettaglio dell'ordine

Il dettaglio mostra codice completo, scadenza, data di consegna, pezzi, tempo teorico (ore calcolate con la
resa oraria), reparto e cliente. Sotto:

- **Righe**: articolo, variante, quantità, prezzo, scadenza e stato. *Mostra anche annullate/sostituite*
  visualizza anche le righe non più attive.
- **Storico scadenze**: ogni cambio di scadenza con data, utente e motivo. **Posticipa** sposta la scadenza.
- **Note**: la comunicazione con il Cliente (vedi [Note e comunicazione con il Cliente](#note-e-comunicazione-con-il-cliente)).
- **Tracciabilità, controlli qualità, foto e file** dell'ordine.

### Azioni sulle righe

| Azione | Cosa fa |
|---|---|
| Evadi | Segna la riga come pronta da consegnare |
| Blocca | Blocca la riga: non viene consegnata finché non la sblocchi |
| Scorpora | La riga resta consegnata ma è esclusa dalla fatturazione |
| Reincorpora | Annulla uno scorporo |
| Annulla | Annulla la riga |
| Dividi | Sposta una parte della quantità su una nuova riga dello stesso ordine, con una scadenza diversa |

Il pulsante giallo/arancio **Spedisci**, in alto nel dettaglio dell'ordine, fa **Evadi** su tutte le righe che si
potrebbero evadere una per una: attive, non bloccate, non già in bolla e non già in spedizione. Prima chiede
conferma con il numero di righe. L'ordine va in *Evasione parziale* e le righe compaiono nella pagina Consegna.
Compare solo se c'è almeno una riga da spedire (anche dopo una consegna parziale, per le righe rimaste).

Una riga già inserita in una bolla non si modifica più; sugli ordini in spedizione o chiusi le righe le
modifica solo chi ha il permesso di annullare gli ordini.

### Note e comunicazione con il Cliente

Nel dettaglio dell'ordine, il riquadro **Note** raccoglie i messaggi tra il Fornitore e il Cliente su
quell'ordine.

- Scrivi la nota e salvala: resta legata all'ordine, con autore e data.
- Le **note interne** sono visibili solo al personale del Fornitore, non agli utenti del Cliente.
- Nell'elenco ordini un segnale indica gli ordini con note non lette.

## Produzione

### Agenda

**Produzione → Agenda ordini** mostra gli ordini aperti come schede, divisi tra commesse grandi e commesse
piccole, con pezzi, scadenza e numero di note. **Agenda pulsanti** mostra la stessa vista per le pulsantiere.

- Filtra per ordine e appendice, oppure per tipo (Pulsanti, Elettronica, Conto lavoro, Tutti).
- Il campo *Cerca nella pagina* evidenzia gli ordini che contengono il testo; **Esc** lo pulisce.
- Clicca una scheda per aprire l'ordine.

### Pianificazione

**Produzione → Pianificazione** confronta il carico di lavoro di ogni reparto con la sua capacità, settimana per
settimana.

- Le ore sono calcolate come *quantità × prezzo / resa oraria* sulle righe non ancora in bolla degli ordini
  *Inserito* o *Evasione parziale*.
- La colonna **Arretrato** raccoglie le righe già scadute. La settimana corrente conta solo le ore lavorative
  rimaste.
- Ogni cella è colorata: **OK** (verde), **Attenzione** (giallo), **Critico** (rosso), in base alla percentuale
  di capacità occupata.
- **Capacità settimanale dei reparti**: modifica le ore disponibili e salva.
- **Esporta Excel** scarica la tabella; **Invia report via email** la spedisce ai destinatari configurati (o a
  quelli che scrivi).
- Se la resa oraria non è configurata le ore non si possono calcolare: va impostata in Configurazione.

### Tabulati

- **Tabulato settimanale**: articoli da produrre in una settimana per un reparto, con ore totali. Scegli reparto e
  settimana (‹ precedente / successiva ›), poi **Stampa** o **Excel**.

### Ticket

**Produzione → Ticket** raccoglie le segnalazioni da seguire fino alla soluzione: un problema di qualità, un
materiale mancante, una macchina ferma, un disegno da chiarire, una richiesta del cliente.

- **Aprire un ticket**: dalla pagina di un **ordine** con **+ Ticket** in alto (o **+ Apri ticket** nel riquadro
  *Ticket* dell'ordine), oppure da **+ Nuovo ticket** nell'elenco. Scrivi titolo, categoria, priorità, una
  descrizione; puoi indicare la **riga** dell'ordine interessata e a chi **assegnarlo**.
- **Stati**: *Aperto* → *In lavorazione* (chi lo prende in carico ne diventa l'assegnatario) → *In attesa* (di
  materiale, del cliente…: scrivi di cosa) → *Chiuso*. Per chiudere serve la **soluzione**. Un ticket chiuso si può
  **riaprire**.
- **Ore**: Metodo conta le ore dall'apertura alla chiusura (⏱ = ancora aperto, le ore salgono):
  - **dall'apertura**: tutte le ore passate;
  - **in attesa**: le ore passate *In attesa* (e da chiuso, se riaperto);
  - **effettive**: dall'apertura meno l'attesa;
  - **presa in carico dopo**: quanto è passato prima che qualcuno lo prendesse in carico.
- **Ritardo**: ogni priorità ha delle **ore massime** effettive (Configurazione → *Ticket*; di base urgente 4,
  alta 24, normale 72, bassa 168). Oltre, il ticket è segnato *in ritardo* in rosso; da tre quarti in su è
  arancione.
- In cima all'elenco: i ticket non chiusi, quanti sono **in ritardo** (clic per vederli), quanti se ne sono chiusi
  negli ultimi 30 giorni con le **ore medie**, anche per categoria. Filtri per testo, ordine, stato, categoria,
  priorità e *Assegnati a me*; **Excel** scarica l'elenco con tutte le ore.
- Ogni ticket ha la sua **cronologia** (commenti, cambi di stato, assegnazioni, priorità).

Chi può fare cosa (Utenti e permessi → Produzione): *Vedere i ticket*; *Aprire e seguire i ticket* (aprire,
commentare, lavorare e chiudere quelli aperti da sé o assegnati a sé); *Gestire tutti i ticket* (assegnare,
cambiare priorità, chiudere e riaprire qualunque ticket). Chi vede gli ordini riceve i primi due, i capireparto
anche il terzo.

## Spedizioni

### Consegna

**Spedizioni → Consegna** elenca gli ordini **In spedizione** con le righe da consegnare.

1. **Selezione**: scegli le serie da consegnare (nessuna scelta = tutti gli ordini). **Rimuovi** toglie un ordine
   dalla spedizione.
2. **Etichette**: scarica il file delle etichette (Excel) o quello delle sole pulsantiere.
3. **Genera bolla e consegna**: crea il file della bolla per il gestionale (con il tracciato scelto in
   Configurazione) e segna le righe come consegnate.

Dopo la consegna:

- un ordine con tutte le righe consegnate diventa **Consegnato** ed esce dall'elenco;
- un ordine che ha ancora righe da consegnare (bloccate o non messe in evasione) resta in **Evasione parziale**,
  ma esce comunque dall'elenco. Ricompare quando metti in evasione altre sue righe (**Evadi** nella pagina
  dell'ordine).

L'elenco mostra solo gli ordini che hanno davvero qualcosa da consegnare.

**Consegne effettuate** mostra lo storico: numero, data, utente, selezione e file della bolla, sempre
riscaricabile.

### File tecnico

**Spedizioni → File tecnico** collega le righe consegnate al DDT emesso con il **gestionale esterno** e invia il file
tecnico.

1. Emetti il DDT con il gestionale esterno.
2. In **Spedizioni → File tecnico** seleziona le righe consegnate che vanno in quel DDT.
3. Scrivi **numero** e **data** del DDT e premi **Registra e invia il file tecnico**. Numero + anno devono
   essere unici.

**DDT registrati** elenca i DDT con il file tecnico e lo stato dell'invio; **Reinvia** ripete l'invio non
riuscito.

### Bolle di trasporto

**Spedizioni → Bolle di trasporto** emette le bolle (documenti di trasporto) direttamente da Metodo, per qualsiasi cliente.

1. Le righe sono quelle segnate come consegnate (*Consegna*) e non ancora in un DDT; una bolla è di un solo
   cliente: se ce n'è più d'uno, in alto si sceglie il cliente.
2. Si scelgono le righe, la **numerazione** (è proposta la predefinita, con il numero che avrà la bolla), la data
   e i dati del trasporto: causale, porto, trasporto a cura del, vettore, aspetto dei beni, colli, peso, inizio
   del trasporto, annotazioni. Sono proposti quelli dell'ultima bolla dello stesso cliente.
3. **Emetti la bolla**: Metodo le dà il numero successivo (senza buchi né doppi, anche con più persone insieme)
   e apre la pagina di **stampa** (A4, con il logo, le firme di conducente, vettore e destinatario). Se il
   cliente ha i destinatari del file tecnico, parte anche quello, come per gli altri DDT.

Le intestazioni vengono dalle **anagrafiche**:
- **mittente**: *Configurazione → Azienda* (ragione sociale, indirizzo, CAP, città, provincia, partita IVA,
  codice fiscale, telefono, email);
- **destinatario**: *Clienti committenti → (cliente)*: ragione sociale, indirizzo, partita IVA… e, se la merce va
  altrove, la **destinazione** (presso, indirizzo, città).

La pagina le mostra prima dell'emissione e non emette la bolla se mancano indirizzo e città (o la partita IVA
del Fornitore). All'emissione vengono fotografate nella bolla: ristampata, resta identica anche se le anagrafiche
cambiano. Sotto c'è l'elenco delle **bolle emesse**, con *Stampa* e *Annulla* (con il motivo): una bolla
annullata resta con la scritta ANNULLATA, il suo numero non si riusa e le sue righe tornano da mettere in bolla.

**Spedizioni → Numerazione delle bolle** (permesso *Numerazioni delle bolle*): ogni numerazione ha un nome, un
formato (`{numero}` = progressivo dell'anno, `{anno}` = anno: es. `{numero}/{anno}`, `B{numero}`), vale per un
cliente o per tutti, può essere la predefinita e riparte da 1 ogni anno. Per partire da un numero (es. 120,
perché fino al 119 le bolle le faceva un altro programma) si imposta l'**ultimo numero usato** a 119; non si può
scendere sotto una bolla già emessa. Due numerazioni non possono avere lo stesso formato.

### Importazione ordini

La pagina è in **Utilità → Importazione ordini** e ha due schede: **Carica file** e **Ordine manuale**. Sotto
c'è sempre l'elenco dei file elaborati. Gli ordini del Cliente arrivano come file `.txt`:

- **dalla casella email**, letta automaticamente ogni 30 minuti (**Leggi ora** forza una lettura);
- **a mano**, dalla scheda **Carica file**: scegli uno o
  più file `.txt` (anche tutti insieme, fino a 20) e premi **Anteprima**. Niente viene ancora salvato: per ogni
  file vedi l'esito previsto, quanti ordini sono nuovi e quanti aggiornati, quante righe saranno create,
  aggiornate o annullate, gli eventuali errori, e l'elenco degli ordini (con *nuovo* o *aggiorna l'ordine …* e
  le righe del file). Togli la spunta ai file che non vuoi e premi **Conferma l'importazione**: solo allora i
  file vengono salvati e importati. **Annulla** non salva niente. I file non validi o già importati non sono
  spuntati;
- **inserendo l'ordine riga per riga**, dalla scheda **Ordine manuale** (permesso *Inserire ordini a mano*, come
  nel vecchio Metodo): intestazione (cliente committente, serie, numero, appendice, anno, codice cliente e
  scadenza delle righe), poi le righe con **+ Nuova riga** (articolo, variante, quantità, prezzo e scadenza,
  che di base è quella dell'intestazione). Serie e numero si completano con gli zeri (1 → 00001, 4400 →
  0004400); le righe vuote si ignorano. **Crea l'ordine** lo importa come se fosse arrivato da un file: compare
  nei **File elaborati** con origine *Ordine manuale* e le sue righe hanno origine *Manuale*. Un ordine già
  esistente non si può ricreare da qui: si modifica dalla sua pagina.

Ogni ordine nel file è la versione completa: le righe nuove vengono create, quelle cambiate aggiornate, quelle
non più presenti annullate. Le righe già in bolla non vengono mai toccate. Un file identico a uno già importato
viene saltato.

- **File elaborati**: ogni file con l'esito (ordini nuovi, aggiornati, scartati). Dal dettaglio puoi scaricare
  il file originale o **Rielaborarlo**.
- **Problemi da gestire**: righe o ordini che non è stato possibile importare. Leggi il problema, correggi (di
  solito nell'ordine o nel file) e premi **Gestito**.

## Magazzino

### Richiesta materiali

Ogni reparto chiede al magazzino i codici che gli mancano.

1. Apri **Magazzino → Richiesta materiali** e scegli il reparto.
2. **Nuova richiesta**: scrivi codice e variante, spunta *Urgente* se serve, **Richiedi**. Se il codice è già
   richiesto e non ancora arrivato, aumenta il numero di richieste (sollecito).
3. Seleziona le richieste e comunicale al magazzino via email: si vede l'**anteprima** prima di confermare.
4. All'arrivo del materiale premi **Ricevi**; **Elimina** cancella una richiesta.

Le richieste si chiudono da sole quando arriva un DDT in ingresso con quei codici. **Esporta Excel** scarica
l'elenco.

### Inventario

- **Registra conteggio**: codice, variante e quantità contata. Un codice nuovo viene aggiunto ai componenti.
- Le tabelle mostrano l'ultimo conteggio per componente e lo storico, filtrabili per codice e anno.
- **Esportazioni**: giacenze (ultimo conteggio), somma dei conteggi, tutti i conteggi.

### Distinte base

Una distinta elenca i componenti che servono per un articolo finito.

- **Nuova distinta**: codice articolo, variante, descrizione. Un articolo che non esiste viene aggiunto
  all'anagrafica.
- Nella distinta: **Aggiungi componente** (codice, quantità, UM, note), modifica le righe, spostale con ↑ ↓,
  eliminale.
- La ricerca trova le distinte anche per codice di un componente. **Esporta Excel** scarica tutte le distinte.

### DDT in ingresso

Registra il materiale che arriva dai fornitori.

- **Importa da file**: carica il file del gestionale (CSV/TXT con separatore `;` o XML). Le righe sono
  raggruppate per fornitore, numero e data del DDT; reimportare lo stesso file non duplica nulla.
- **Nuovo DDT**: inserimento a mano di numero, data e fornitore, poi delle righe dei materiali.
- Nel DDT le righe sono **Da verificare** finché non le controlli: seleziona e **Segna verificate**, oppure
  **Verifica tutto il DDT**.
- Il DDT mostra le richieste materiali chiuse dal suo arrivo e quelle ancora aperte per gli stessi codici.
- **Ricerca materiali**: trova i materiali arrivati per codice, fornitore e periodo, esportabili in Excel.

### Componenti e articoli

- **Componenti**: anagrafica di codici, varianti, descrizione, UM, prezzo medio e fornitore. Un componente non
  attivo non viene più proposto, ma resta nelle distinte e nello storico.
- **Articoli finiti**: codice, descrizione, reparto, UM e **prezzo di riferimento** (usato da Pianificazione e
  Controllo prezzi), tutti modificabili direttamente nell'elenco: cambia i valori della riga e premi **Salva**.
  Quando cambi il prezzo, *Prezzo dal* diventa la data di oggi; lasciandolo vuoto l'articolo resta senza prezzo.

## Report

- **Dashboard**: ordini in ritardo, carico della settimana, ordini da consegnare, righe consegnate senza DDT,
  problemi di importazione, pezzi consegnati nelle ultime 12 settimane e prossime scadenze.
- **Produttività**: pezzi consegnati per settimana con valore e ore teoriche. Inserisci le **ore lavorate** per
  avere pezzi/ora ed efficienza; il dettaglio mostra i singoli giorni.
- **Materiale per reparto**: ore a scadenza e ore consegnate per reparto e settimana.
- **In scadenza e consegnato per settimana**: gli stessi dati in un'altra forma.
  - Righe: le settimane, dalla corrente alle 8 precedenti.
  - Il numero di settimane predefinito si imposta nelle impostazioni del cliente (**Produzione**); nella pagina si può cambiare
    di volta in volta.
  - Colonne: i reparti; per ognuno, le ore in scadenza (da evadere) e le ore consegnate nella settimana.
  - Totali per settimana e per reparto.
  - In rosso dove si è consegnato meno di quanto scadeva.
- **Controllo prezzi**: confronta il prezzo delle righe con il prezzo di riferimento dell'articolo, sulle righe
  in lavorazione (da correggere prima di consegnare) o su quelle già consegnate.
- **Dati per fatturazione** (permesso *Dati per fatturazione*, già nel profilo *Amministrazione*): per l'anno
  scelto, una riga per mese con il totale dell'anno, anche in Excel. Si contano le righe **messe in bolla** nel
  mese (data di consegna), escluse le annullate, del cliente scelto in alto:
  - **Fatturato netto**: dai valori delle **bolle** (DDT) con data nel mese e non annullate: quantità × prezzo
    di ogni riga in bolla (se in bolla il prezzo manca, quello dell'ordine), escluse le righe scorporate;
  - **Commesse T**: numero di ordini Pulsanti (appendice T) con almeno una riga consegnata nel mese; una
    commessa consegnata in due mesi conta in entrambi;
  - **Valore commesse R**: quantità × prezzo delle righe consegnate degli ordini Elettronica (appendice R);
  - **Ticket**: ticket aperti nel mese;
  - **Da scorporare**: valore delle righe consegnate e scorporate (da non fatturare); queste righe non entrano
    nelle altre colonne;
  - **Conguaglio anagrafica**: (prezzo in anagrafica − prezzo dell'ordine) × quantità sulle righe consegnate il
    cui prezzo è diverso da quello in anagrafica (le righe senza prezzo di riferimento non contano). Positivo =
    da fatturare in più rispetto agli ordini, negativo = in meno; tra parentesi il numero di righe.
  - Dai numeri si apre il dettaglio: gli ordini del mese, i ticket del mese e, per il conguaglio, il **Controllo
    prezzi** delle bolle del mese (a chi ha quel permesso).

### Controllo della produttività (per settimana)

- **Efficienza per reparto**: per ogni settimana e reparto confronta le **ore timbrate** nel reparto (modulo
  Timbrature) con le **ore prodotte**, cioè il valore delle righe consegnate di articoli del reparto diviso la
  resa oraria.
  - **Efficienza** = ore prodotte / ore timbrate: verde da 95%, giallo da 80%, rosso sotto.
  - Nel totale ci sono anche le ore timbrate fuori da ogni reparto e le consegne di articoli senza reparto.
  - Chi ha il permesso dei costi vede anche il **costo della manodopera** e il **costo per ora prodotta**.
- **Puntualità e arretrato**: per ogni settimana, le righe consegnate **entro la scadenza** e **in ritardo**, la
  percentuale di puntualità (verde da 95%, giallo da 85%) e il ritardo medio in giorni.
  - Mostra anche l'**arretrato a fine settimana**: righe già scadute e non ancora consegnate a quella data, in
    righe e in ore. Per la settimana in corso l'arretrato è calcolato ad oggi.
- **Ore per lavoratore** (permesso di vedere le timbrature): ore lavorate per settimana e quota passata in un
  **reparto** (verde da 90%, giallo da 75%).
  - Una quota bassa vuol dire ore di presenza non attribuite a nessun reparto, oppure timbrature di reparto
    dimenticate.
  - Ci sono anche la media settimanale e le anomalie (timbrature mancanti o incoerenti).

Nei report scegli il periodo (*Fino alla settimana del*, numero di settimane) e premi **Aggiorna**; **Excel**
scarica i dati.

## Utilità

- **Errori di importazione**: i problemi dei file d'ordine, da verificare e segnare come gestiti.
- **Ristampa etichette da DDT**: scrivi numero e anno del DDT, scegli gli ordini e rigenera il file delle
  etichette.
- **Gestione annunci**: crea i messaggi mostrati a tutti gli utenti. Un annuncio *Permanente* resta finché non lo
  disattivi; altrimenti è visibile per un giorno.
- **Scorporazione di massa**: cerca le righe consegnate di un articolo in un periodo e scegli quali escludere
  dalla fatturazione.
- **Cambia ordine**: corregge serie, numero, appendice, anno e scadenza di un ordine (con il motivo, che finisce
  nello storico scadenze). Righe, note, tracce e file seguono l'ordine automaticamente.
- **Importazione ordini**: caricamento dei file d'ordine `.txt` (anche più insieme, con l'anteprima da
  confermare) e inserimento di un **ordine manuale** riga per riga (vedi *Importazione ordini*).
- **Reparto degli articoli**: gli articoli senza reparto, anche i codici usati negli ordini ma non ancora in
  anagrafica (segnati *nuovo*: vengono creati al salvataggio). Per ognuno Metodo **propone** il reparto degli
  ordini che lo contengono (quello dell'ordine o, se manca, quello dell'appendice: CL Conto lavoro, T Pulsanti,
  R Elettronica) e dice quanto è sicuro: *tutti gli N ordini* (verde) o *X ordini su N* (giallo). Controlla,
  cambia il reparto se serve, spunta **Accetta** e premi **Salva gli accettati**; *Spunta i suggerimenti sicuri*
  spunta in un colpo solo quelli verdi. Niente viene assegnato senza conferma, e un articolo che nel frattempo ha
  già un reparto non viene toccato. Il filtro *Senza suggerimento* mostra quelli da assegnare a mano.

### Registro delle attività

**Utilità → Registro attività** mostra cosa ha fatto l'applicazione da sola, per capire se le importazioni e i lavori
automatici funzionano (è il registro dell'applicazione, non del server).

- In alto: errori e avvisi delle ultime 24 ore, file d'ordine importati, stato della **casella ordini** (ultima
  lettura, ultimo errore di connessione).
- **Lavori programmati**: per ognuno (lettura casella ordini ogni 30 minuti, invio email in coda, report di
  pianificazione, pulizia del registro) quando gira, l'ultima esecuzione e il suo esito. Se un lavoro non gira da
  troppo la riga è gialla: di solito è fermo il servizio dei lavori programmati sul server.
- **Il registro**, dal più recente: ogni lettura della casella (*nessun messaggio nuovo*, *2 messaggi nuovi, 1 file
  d'ordine*, oppure l'errore completo), ogni **file d'ordine importato** (ordini nuovi, aggiornati, scartati e i
  problemi; *apri* porta al file), ogni email della casella **non importata** e perché (mittente non ammesso,
  nessun allegato, troppo grande, già elaborata), le email in uscita non partite, il prelievo e l'allineamento
  dal vecchio Metodo. Clicca una riga per il dettaglio.
- Filtri per area, *Solo avvisi ed errori* / *Solo errori*, periodo e testo; la tabella si aggiorna da sola ogni
  minuto. Dalla pagina **Importazione ordini** il pulsante *Registro attività* apre già le importazioni.

Il registro tiene 90 giorni (gli errori 180).

## Tracciatura

Il modulo **Tracciatura** registra qualsiasi tipo di controllo o evento: un controllo qualità, il controllo di un
lotto, un'operazione su un ordine, un documento, una fotografia. Che cosa si registra lo decidi tu con i
**modelli**; gli operatori compilano il modulo che ne risulta.

È l'unico modo per registrare controlli e tracce. Le vecchie funzioni **Controlli qualità**, **Nuova traccia**,
**Lotto e busta**, **Foto e file** e l'**archivio delle tracce** sono state sostituite dalle tracciature, e i loro
dati sono stati convertiti:

- ogni **test qualità** è diventato un modello di categoria *Controllo qualità*:
  - un controllo a campione diventa due campi numerici, **campione** e **KO**; un KO maggiore di zero rende la
    tracciatura non conforme;
  - un controllo di presenza (distinta, disegno) diventa un campo **Sì/No** che deve essere Sì;
  - ogni controllo già registrato è diventato una tracciatura dello stesso ordine;
- **foto e file** degli ordini sono tracciature del modello *Foto e file dell'ordine*; i file sono gli stessi;
- **lotto e busta** si registrano con il modello *Lotto e busta*, se lo usavate; altrimenti crea un modello
  con quei due campi;
- le **tracce** registrate in passato, anche quelle importate da Metodo, sono tracciature del modello *Tracce (da
  Metodo)*: evento, valore e reparto sono i campi, il codice dell'elemento tracciato è il *riferimento*. Si
  cercano in **Tracciature** filtrando per modello o per riferimento. Il modello non è attivo, quindi non si usa
  per le nuove registrazioni.

Per un nuovo controllo qualità crea un modello con i campi che servono, per esempio *campione* e *KO* con un
massimo di 0, oppure un campo *Esito OK/KO*. Indica a quali codici si applica: verrà proposto sugli ordini con
quei codici.

### Registrare una tracciatura

**Tracciature → Nuova tracciatura** (permesso *Registrare tracciature*), oppure **Nuova** nel riquadro
«Tracciature» della pagina di un ordine o di un DDT.

1. **Scegli il modello**. Se parti da un ordine, in evidenza («previsto») ci sono i modelli che valgono per i
   codici dell'ordine.
2. **Compila i collegamenti** richiesti dal modello, con `*` per quelli obbligatori:
   - l'ordine si sceglie con il selettore;
   - il DDT si scrive come numero/anno, es. `12/2026`;
   - codici articolo e codici finiti devono esistere in anagrafica;
   - lotto e riferimento (es. numero di serie) sono testo libero.
3. **Compila i campi**:
   - i numeri accettano la virgola;
   - foto e documenti si caricano anche dal telefono, che apre direttamente la fotocamera;
   - le foto vengono ridotte prima dell'invio.
4. **Registra**, oppure **Registra e inseriscine un'altra** per controllare un pezzo dopo l'altro sullo stesso
   ordine.

L'**esito** si calcola da solo e la tracciatura è **non conforme** se:

- un numero è fuori dai limiti;
- un campo OK/KO è KO;
- una scelta è tra quelle non conformi;
- un sì/no è diverso dalla risposta attesa.

Se il modello non ha controlli, la tracciatura è solo «registrata».

Le tracciature non si cancellano: si **annullano** con il motivo. Le proprie le annulla chi le ha registrate, tutte
le annulla chi configura i modelli.

**Tracciature → Tracciature** le elenca, con filtri per modello, categoria, codice, lotto, riferimento, esito e
periodo. **Excel** scarica i dati; scegliendo un modello si ha una colonna per ogni campo, utile per statistiche e
carte di controllo.

### Modelli di tracciatura

**Tracciature → Modelli di tracciatura** (permesso *Configurare i modelli di tracciatura*).

Ogni modello ha:

- **nome**, **categoria** (controllo qualità, controllo di lotto, operazione, documento, altro) e le istruzioni
  mostrate all'operatore;
- **a cosa si collega**: ordine, DDT, codice articolo (componente), codice finito, lotto, riferimento libero.
  Ognuno può essere *non previsto*, *facoltativo* od *obbligatorio*;
- **a quali codici si applica**: codici articolo o finiti, uno per riga, anche con `*` (es. `18090*` = tutti i
  codici che iniziano così). È così che si stabilisce **quale test va fatto su quale codice**:
  - Metodo propone il modello sugli ordini di quei codici;
  - non permette di usarlo per codici diversi.

  Vuoto = vale per tutti;
- i **campi**, nell'ordine in cui compaiono (si spostano con ↑ ↓):

| Tipo | Uso |
|---|---|
| Testo breve, testo lungo | Descrizioni, osservazioni |
| Numero intero | Conteggi (es. pezzi controllati) |
| Numero decimale | Misure; con **unità di misura** e **minimo/massimo accettabile** |
| Sì / No | Domande; con la **risposta attesa** diventa un controllo |
| Scelta da un elenco | Valori fissi; le **scelte non conformi** rendono la tracciatura non conforme |
| Data, data e ora | Date di produzione, scadenze |
| Esito OK / KO | Controlli a vista |
| Fotografia | Scattata dal telefono o caricata |
| Documento | PDF o immagine (certificati, schede) |

Ogni campo può essere obbligatorio e avere le sue istruzioni. **Prova il modulo** mostra il modulo come lo vedrà
l'operatore.

Un campo già usato non cambia tipo. Si può **eliminare** (per confermare si scrive il suo nome): spariscono anche i
valori già registrati in quel campo, le tracciature restano. Oppure si **disattiva**: non compare più nel modulo e i
valori restano visibili nelle tracciature vecchie.
Un modello si **elimina** in fondo alla sua pagina. Se ha tracciature registrate si sceglie:
- **Elimina il modello, tieni le tracciature**: modello e campi spariscono dalla configurazione e dalle scelte, le
  tracciature restano consultabili ed esportabili con i loro valori (il modello vi compare come «nome (eliminato il
  gg/mm/aaaa)»; il nome torna libero per un nuovo modello);
- **Elimina anche le tracciature**: si cancellano anche le tracciature, con i valori e i file (per confermare si scrive
  il nome del modello).

Per sospenderlo e poterlo riprendere più avanti basta disattivarlo.

## Timbrature

Il modulo **Timbrature** registra le entrate e le uscite dei lavoratori e **il tempo passato in ogni reparto**,
per avere ore e costi per reparto. Si timbra alle **postazioni**: PC o tablet con il client Metodo
all'ingresso dello stabilimento e nei reparti. Un PC associato a una postazione si usa anche per tutto il resto
di Metodo: la timbratura si apre dal menu **Timbrature → Timbra**.

### Postazioni di timbratura

**Timbrature → Postazioni** (permesso *Gestire lavoratori, postazioni e correzioni*).

- **Nuova postazione**: nome e reparto.
  - Una postazione **senza reparto** è quella di **ingresso e uscita** dallo stabilimento.
  - Una postazione **di reparto** registra l'inizio e la fine del lavoro in quel reparto.
- **Associare il PC alla postazione**: sul PC della postazione apri **Timbrature → Postazioni** e premi
  **Associa questo PC** sulla postazione giusta.
  - In alternativa basta aprire una volta, su quel PC, il **link segreto** della postazione.
  - Da quel momento, su quel PC, chiunque usi Metodo trova in **Timbrature** la voce **Timbra · nome della
    postazione**, anche senza permessi sulle timbrature. Per timbrare non serve un utente: basta il codice
    personale.
  - Dalla timbratura, **Apri Metodo** (in alto a destra) porta al resto del programma.
  - **Scollega questo PC** toglie l'associazione.
- **PC solo per timbrare** (chiosco): nel `client.toml` del PC si mette come indirizzo il link segreto, a
  schermo intero. Il client apre subito la timbratura. La pagina Postazioni mostra le due configurazioni da
  copiare.
- **Elimina postazione** (in *Modifica*) la cancella: il suo link smette di funzionare e le timbrature fatte lì
  restano. Per fermarla solo per un po' basta togliere *Attiva*.
- Se il link finisce nelle mani sbagliate o il PC viene sostituito, **Nuovo link** disattiva il vecchio. Anche
  i PC associati smettono di essere postazioni: vanno associati di nuovo.
- Lo stato **collegata / non collegata** indica se la postazione ha contattato il server negli ultimi 15 minuti.
- **Come ci si identifica**: per ogni postazione si attivano uno o più modi.
  - **Tastierino sullo schermo**: il codice personale, con il dito o il mouse.
  - **Tastiera e lettori USB**: lettori di **codici a barre**, di **QR** e di **tessere NFC/RFID**. Quasi tutti
    funzionano come una tastiera: scrivono il codice letto e premono Invio. Non serve installare niente:
    si collegano al PC della postazione e funzionano subito. La postazione riconosce la lettura veloce del lettore
    e la invia da sola, anche se il lettore non manda Invio.
  - **Fotocamera**: per tablet o PC con webcam, si inquadra il QR del badge. Il browser o il client chiede il
    permesso di usare la fotocamera la prima volta. Su un PC fisso è più affidabile un lettore USB.
- **Modalità** (solo postazioni di ingresso e uscita), per le file di inizio e fine turno:
  - **Con scelta dell'azione**: dopo il codice si sceglie la timbratura con un pulsante (come prima).
  - **Rapida: entrata se fuori, uscita se dentro**: il codice basta, la timbratura si registra subito. Chi è in
    mensa o in pausa ne esce.
  - **Rapida: solo entrata** e **Rapida: solo uscita**: per postazioni dedicate a un solo verso. Chi passa dalla
    postazione sbagliata vede un errore e non viene registrato niente.
  - Nelle modalità rapide la pagina resta sempre pronta: si può già digitare o leggere il codice successivo mentre
    il precedente si registra. Sotto il codice compare l'esito (verde = registrata, giallo = già registrata, rosso
    = errore) con un segnale acustico; a destra c'è l'elenco delle ultime timbrature.
  - Se la stessa persona ripassa entro 3 minuti non si registra niente (niente uscita per un badge letto due
    volte): compare la timbratura di prima. Il tempo si cambia per ogni postazione (*Seconda lettura ignorata
    entro … secondi*, da 0 a 3600; 0 = la seconda lettura vale sempre: utile per le prove). Se la rete si interrompe un attimo, la pagina riprova da sola.
  - I codici sbagliati bloccano la postazione solo dopo 10 tentativi di fila, per 20 secondi.
- **Timbratura veloce con area automatica** (flag della postazione di ingresso e uscita): non si chiede l'area.
  La prima lettura del badge registra l'**entrata** e l'**inizio del lavoro nel reparto abituale** del
  lavoratore (scheda del lavoratore → *Reparto abituale*); la seconda, con il lavoratore presente, registra
  l'**uscita**. Attivando il flag la postazione passa da sola alla modalità rapida. Chi non ha un reparto
  abituale (o ne ha uno non attivo o di un altro cliente) registra solo l'entrata. L'area si può sempre
  cambiare da *In impianto ora*.

### Timbratura senza rete

La postazione aperta nel **client Metodo** (0.5.0 o successivo) continua a timbrare anche se Metodo non è
raggiungibile (rete o server fermi):

- quando la rete cade, il client passa da solo alla **modalità locale**: una pagina con la fascia gialla «Senza
  rete · modalità locale» che fa solo la timbratura (tastierino, lettori USB di badge e tessere);
- ogni timbratura si salva sul PC, nel database locale del client, con lavoratore, ora e area; la pagina mostra
  quante sono in attesa;
- alla postazione di un'**area** funziona come con la rete: entrata, cambio di reparto e rientro da mensa o pausa
  subito; a chi è già al lavoro lì chiede mensa, pausa o uscita (client 1.0.0 o successivo);
- appena Metodo risponde (il client riprova ogni 20 secondi, o con *Riprova il collegamento*) la postazione
  torna normale e le timbrature salvate arrivano a Metodo **con l'ora in cui sono state fatte**. Nel cartellino
  risultano con origine «Postazione senza rete».

Perché funzioni, la postazione deve essere stata aperta almeno una volta nel client con la rete: è allora che
il client riceve l'elenco dei lavoratori (aggiornato ogni 10 minuti). Il client non riceve i codici, ma solo le
loro impronte. Senza rete si riconoscono i lavoratori di quell'elenco; chi ha un codice personale impostato
prima che Metodo li conservasse leggibili timbra con il badge (o si rigenera il codice).

### In impianto ora

**Timbrature → In impianto ora** mostra chi ha un turno aperto adesso e in quale area (reparto) risulta, in una
**tavola per cliente**: una colonna *Senza area*, una per ogni area del cliente e una *Mensa e pausa*, con il
numero di presenti in ognuna.

Chi ha il permesso *Gestire lavoratori, postazioni e correzioni* **trascina** un lavoratore in un'altra colonna
(con il mouse o con il dito, anche su tablet):

- in un'area: il lavoratore passa a quel reparto; da *Mensa e pausa* la mensa o la pausa finiscono;
- in *Senza area*: il lavoratore resta in impianto ma esce dal reparto;
- un lavoratore si sposta solo fra le aree del suo cliente.

Si registra una timbratura *inserita a mano* con il nome di chi l'ha fatto: le ore da quel momento vanno alla
nuova area. Se lo spostamento non è possibile, la carta torna dov'era con il motivo. Per spostare molti
lavoratori insieme c'è, sotto, l'**Elenco con selezione multipla**.

Compaiono solo i reparti segnati come **area** (Anagrafiche → Reparti → *Area in «In impianto ora»*, di base sì):
toglilo ai reparti che non sono zone di lavoro. Un reparto non segnato compare solo se qualcuno risulta lì in quel
momento. La colonna **Fai uscire** registra l'uscita di chi è andato via senza timbrare (chiede l'ora, di base
adesso); lo stesso si fa dall'elenco a selezione multipla e, nel cartellino, con *Fai uscire* nella riga di chi
risulta presente.

Le aree vanno a capo su più righe e ognuna si **comprime** con un clic sul titolo (*Espandi tutte*, *Comprimi
tutte*, *Comprimi le vuote*; la scelta resta sul browser). Si può trascinare un lavoratore anche su un'area
compressa. Se un lavoratore entrato **non era ancora mai stato in un'area** nel turno, l'area assegnata a mano
vale **dalla sua entrata** (tutto il turno va lì); altrimenti vale da adesso.

### Lavoratori e codici

**Timbrature → Lavoratori**: nome, cognome, matricola, reparto abituale e **costo orario** (costo aziendale di
un'ora, serve ai costi per reparto: lo vede solo chi ha il permesso dei costi).

Ogni lavoratore ha un **codice personale** da digitare alla postazione.

- Alla creazione Metodo genera un codice di 6 cifre: comunicalo al lavoratore.
- In alternativa si imposta un codice scelto, da 4 a 10 cifre (es. il numero del badge).
- Chi gestisce i lavoratori vede il codice **in chiaro** nella scheda del lavoratore e nell'elenco *Lavoratori*.
  Nel database è conservato cifrato (la chiave è nel file `.env` del server): chi ha solo una copia del database
  non lo legge. I codici impostati prima di questa versione non sono leggibili: per vederli si genera o si
  reimposta il codice (il vecchio smette di funzionare).
- Se il lavoratore lo dimentica, si legge dalla scheda; se è stato visto da altri, se ne genera uno nuovo.
- Un lavoratore non attivo non può timbrare.

**Badge professionali.** Dalla scheda del lavoratore (*Stampa il badge*) o dall'elenco *Lavoratori* (spunta i
lavoratori → *Badge selezionati*) si stampano i badge con:

- logo e nome dell'azienda;
- nome, cognome, matricola e reparto abituale del lavoratore, con le iniziali (il cliente committente non compare);
- il codice personale come **QR** (predefinito; si legge anche con la fotocamera del tablet) **oppure** come
  **codice a barre** (Code 128), mai entrambi: si sceglie dai pulsanti della scheda o nella pagina di stampa.
  Alla postazione passare il badge sul lettore vale come digitare il codice;
- a scelta il **retro** (badge personale e non cedibile, a chi restituirlo se trovato).

Formati: *tessera* 85,6 × 54 mm, una per pagina, per le stampanti di badge; *foglio A4* con 10 badge e le linee
di taglio, per un cartoncino da plastificare (stampare al 100%, senza adattare alla pagina; con il retro, il foglio
dei retri va stampato sul lato opposto, girando sul lato lungo). Chi non ha un codice leggibile usa il suo primo
badge attivo; chi non ha né l'uno né l'altro è segnalato in alto.

Oltre al codice, ogni lavoratore può avere **badge e tessere** (scheda del lavoratore → *Badge e tessere*).

- **Crea un badge da stampare**: un codice diverso da quello personale (es. `DMHAURVXYC`), per esempio per un
  secondo badge; **Stampa badge** produce lo stesso badge professionale con quel codice.
- **Associa una tessera NFC/RFID** o un badge che il lavoratore ha già (es. il badge della mensa):
  1. collega un lettore al PC da cui lavori;
  2. clicca nel campo *Codice* e passa la tessera: il codice si scrive da solo.
- Un badge perso si **disattiva**: non identifica più nessuno, e si può riattivare. Con **Elimina** l'associazione
  si cancella del tutto e il codice torna libero (per esempio per dare la tessera a un altro lavoratore). Per ogni badge si vede l'ultimo
  uso.
- Codici personali e badge non possono coincidere, e ogni badge o tessera appartiene a un solo lavoratore.

### Timbrare

Alla postazione il lavoratore digita il codice e preme **OK**, oppure passa il badge o la tessera sul lettore,
oppure inquadra il QR del badge. Compaiono il suo nome, dove si trova e **solo le
timbrature possibili in quel momento**: la prima, evidenziata, è la più probabile.

| Postazione | Timbrature |
|---|---|
| Ingresso e uscita | Entrata, oppure **Entrata e inizio lavoro** in un reparto a scelta; poi Uscita, Inizio mensa, Inizio pausa, Fine lavoro nel reparto attuale e **Inizio lavoro in qualsiasi altro reparto**; dalla mensa o dalla pausa, la loro fine |
| Area (reparto) | **Senza chiedere**: chi non è dentro entra e inizia il lavoro lì; chi è al lavoro in un'altra area (o in nessuna) **cambia reparto**; chi torna da mensa o pausa rientra. **Chiede** solo a chi è già al lavoro in quell'area: Inizio mensa, Inizio pausa o **Uscita** |

- Alla postazione di un'area basta passare il badge: la prima lettura registra l'entrata e l'inizio del lavoro
  (alla stessa ora); passarlo su un'altra area è il cambio di reparto. Una seconda lettura nella stessa area
  propone mensa, pausa o uscita: con Uscita si esce, come all'ingresso.
- **Mensa e pausa** sospendono il reparto: alla fine il tempo torna al reparto di prima, senza timbrare di nuovo.
- Un doppio tocco non registra due volte la stessa timbratura. Dopo 5 codici sbagliati la postazione si blocca
  per un minuto.
- Se un collega passa il badge mentre la postazione mostra ancora le scelte di un altro, la postazione passa
  subito al nuovo lavoratore. I tasti premuti per sbaglio invece non contano.

### Presenze e correzioni

**Timbrature → Presenze** mostra per ogni lavoratore, per un giorno o un periodo:

- dove si trova adesso;
- entrata e uscita;
- **ore lavorate** (presenza meno mensa e pause), divise **per reparto** più le ore «non assegnate» a un reparto;
- le **anomalie**: uscita mancante, entrata doppia, entrata mancante.

**Timbrature e correzioni** elenca le timbrature.

- Una timbratura dimenticata si **aggiunge a mano**, con il motivo.
- Una timbratura sbagliata si **annulla**, con il motivo: resta visibile barrata.
- Ogni correzione registra chi l'ha fatta.

Un turno senza uscita si chiude all'ultima timbratura e viene segnalato: correggilo aggiungendo l'uscita. Un
turno di notte appartiene al giorno dell'entrata.

### Cartellino

**Timbrature → Cartellino** è il foglio presenze: entrata, uscita, ore, giustificativi e anomalie di ogni giorno.

- **Per lavoratore** (di base): un riquadro per dipendente con **tutti i giorni** del periodo, anche sabato e
  domenica (in grigio), e in testa i totali: ore lavorate, giorni lavorati, ore giustificate per causale,
  anomalie. I totali si aggiornano da soli a ogni modifica.
- **Per giorno**: tutti i lavoratori giorno per giorno; *Giorni feriali senza timbrature* aggiunge i giorni passati
  in cui un lavoratore non ha timbrato né ha un giustificativo.
- Filtri per periodo e lavoratore, *Solo con anomalie*, **Excel**.

**Ore scritte nelle celle.** Con il permesso *Gestire le timbrature* scrivi l'ora direttamente in **Entrata** e
**Uscita**: si salva appena esci dalla cella (Invio o Tab) e la riga si aggiorna. Cella vuota = timbratura tolta.
Un'uscita prima dell'entrata vale per il giorno dopo (turno di notte). Ogni modifica resta nello storico: la
timbratura vecchia risulta annullata e la nuova «inserita dal cartellino» con il tuo nome. Un orario nel futuro
non si salva (la riga mostra l'errore).

**Giustificativi.** Nella colonna *Giustificativi* scegli la **causale** (ferie, ROL, ex festività, banca ore,
riposo compensativo, malattia, infortunio, permesso L.104, maternità/paternità, congedo parentale, congedo
matrimoniale, lutto, donazione sangue, visita medica, diritto allo studio, permesso sindacale o elettorale,
formazione, trasferta, cassa integrazione, sciopero, aspettativa, permesso non retribuito, assenza
ingiustificata…), scrivi le **ore** e premi **Aggiungi**. Ore vuote = giornata intera: l'orario previsto del
lavoratore (scheda del lavoratore → *Ore giornaliere previste*, di base 8) meno le ore già lavorate quel giorno.
Nello stesso giorno ci possono essere più giustificativi (es. 6 ore lavorate + 2 di ROL). La ✕ lo toglie.
Un giorno giustificato non è più un'anomalia.

**Causali di assenza** (pulsante in alto): aggiungi una causale, cambiane il nome o se è retribuita, disattivala
quando non serve più (non si cancellano: i giustificativi già inseriti le usano).

**Dettaglio e correzioni.** *Timbrature* sulla riga mostra tutte le timbrature del giorno, anche quelle annullate
(barrate, con chi e perché), e permette di **correggere** (ora, tipo, reparto, con il motivo), **annullare** o
**aggiungere** qualunque timbratura, anche di inizio/fine reparto, mensa e pausa.

Anomalie segnalate: uscita mancante, entrata mancante, uscita senza entrata, entrata doppia, fine mensa o pausa
senza inizio, turno di oltre 12 ore, giorno feriale senza timbrature né giustificativo.

### Costi per reparto

**Timbrature → Costi per reparto** (permesso *Costi orari e costi per reparto*). Per un periodo, per ogni reparto:

| Colonna | Significato |
|---|---|
| Ore lavorate | Dalle timbrature |
| Costo | Ore × costo orario di chi le ha lavorate |
| Ore teoriche consegnate | Valore delle righe consegnate dal reparto / resa oraria |
| Efficienza | Ore teoriche / ore lavorate (in rosso sotto l'80%) |
| Costo per ora teorica | Quanto costa un'ora di produzione consegnata |

La riga «Non assegnato a un reparto» raccoglie il tempo di presenza fuori dai reparti. La pagina segnala i
lavoratori senza costo orario. **Excel** scarica i dati.

> Le timbrature sono dati personali: prima di usarle informa i lavoratori (informativa privacy) e verifica gli
> eventuali accordi richiesti per il controllo delle presenze.

## Risorse umane

Il modulo **Risorse umane** raccoglie per ogni dipendente anagrafica, documenti (cedolini, CU, comunicazioni,
contratti, attestati), scadenze (visite mediche, corsi, contratti, permessi di soggiorno) e un calendario
amministrativo. I dipendenti consultano i propri documenti dal **portale del dipendente**.

**I permessi di questo modulo non sono dati a nessuno, nemmeno agli amministratori**: vanno assegnati a mano
in **Utenti e permessi**, sezione *Risorse umane*:

- *Gestire il personale*: dipendenti, documenti, scadenze, tabelle.
- *Calendario amministrativo*: eventi del calendario.
- *Tracce di lettura*: chi ha visto o scaricato cosa, con esportazione in Excel.
- *Approvare ferie, permessi e giustificativi*: le richieste dei dipendenti dal portale.

**Il cliente scelto nel selettore in alto vale per tutto il modulo**: elenchi, cruscotto, documenti e cedolini
(anche il caricamento in blocco), tracce, scadenze, calendari, richieste, importazioni ed esportazioni mostrano e
modificano solo i dipendenti dei lavoratori di quel cliente; con «Tutti» quelli di tutti i clienti che l'utente
può vedere. Chi è assegnato solo ad alcuni clienti (Utenti e permessi) non vede, non carica documenti e non
approva richieste per i dipendenti degli altri. Gli eventi del calendario senza dipendenti valgono per tutti.

In ogni sezione (cruscotto, documenti, tracce, scadenzario, richieste, calendari) ci sono anche i filtri a
cascata **Reparto** e **Dipendente**: i reparti sono quelli del cliente scelto (anche se ancora senza dipendenti)
e, scelto un reparto, il menu dei dipendenti mostra solo i suoi.

**Admin tecnico di Django.** I modelli del modulo (dipendenti, categorie, documenti, accessi, tipi di scadenza,
scadenze, eventi, richieste) sono anche nell'admin, ma lì li vede solo chi ha **anche** la funzione riservata
corrispondente: il superuser da solo non basta. Dall'admin non si caricano documenti (i file vanno cifrati: si
usa la pagina del dipendente) e gli accessi ai documenti sono in sola lettura.

### Dipendenti

**Risorse umane → Dipendenti**. Un dipendente è sempre un **lavoratore** delle Timbrature (stessa matricola);
non tutti i lavoratori devono essere dipendenti.

- **Nuovo dipendente** (fra i lavoratori del cliente scelto in alto; per un lavoratore nuovo si indica il cliente
  se se ne vedono più d'uno): da un lavoratore esistente (l'elenco mostra solo gli attivi; *Mostra anche i lavoratori
  non attivi* li aggiunge; nome, cognome e matricola si prendono dal lavoratore) oppure creando insieme lavoratore e dipendente (nome,
  cognome, matricola). **Importa dai lavoratori** crea in un colpo i dipendenti di tutti i lavoratori attivi con matricola.
- L'elenco si filtra per stato (attivi, non attivi, tutti) e **reparto**; il menu dei reparti mostra solo quelli
  dei dipendenti del cliente scelto in alto. Con «Tutti» compare anche la colonna *Committente*.
- Nella scheda *Anagrafica* si correggono anche **nome, cognome e matricola**: sono quelli del lavoratore, quindi
  cambiano anche nelle Timbrature; la matricola deve restare unica ed è quella con cui il dipendente entra nel
  portale.
- La scheda del dipendente ha tre schede: **Anagrafica** (dati personali e dati aziendali), **Documenti**,
  **Scadenze**.
- **Password del portale**: dalla scheda *Anagrafica* si genera una **password temporanea** da consegnare al
  dipendente; al primo accesso dovrà cambiarla. Togliendo *Attivo* il dipendente non può più entrare.

### Documenti

- **Carica** dalla scheda del dipendente, oppure **Risorse umane → Carica** per un caricamento massivo: si
  scelgono più file o uno **ZIP**; ogni file viene abbinato al dipendente dalla **matricola** contenuta nel nome
  (es. `cedolino_0042_2026-11.pdf`). Prima di salvare si vede l'anteprima degli abbinamenti.
- I file sono **cifrati** sul server e si scaricano solo da Metodo.
- Le **categorie** (Tabelle) decidono quali documenti vede il dipendente: di base solo *Cedolino*, *CU* e
  *Comunicazione*. Il dipendente **non può modificare** né caricare documenti.
- Quando il dipendente apre o scarica un documento, questo viene segnato **letto** e si registra una
  **traccia** (data, ora, indirizzo IP, impronta del file). **Risorse umane → Tracce di lettura** le mostra e le
  esporta in Excel.
- **Ritira** toglie un documento caricato per errore: il dipendente non lo vede più, la traccia resta.
- L'avviso via email al dipendente per ogni nuovo documento è **disattivato** di default (Configurazione →
  Risorse umane).

### Scadenze

**Risorse umane → Scadenze** elenca visite mediche, corsi, abilitazioni e la fine dei contratti a termine, con
lo stato **scaduta / in preavviso / in regola**. Il preavviso dipende dal tipo di scadenza (Tabelle).

- Le scadenze si inseriscono dalla scheda del dipendente (tab *Scadenze*).
- **Rinnova** registra la nuova data e conserva la storia della precedente.
- La **dashboard** mostra il riquadro *Scadenze del personale* a chi ha il permesso di gestire il personale.
- Ogni mattina (giorni feriali) il lavoro *Scadenze del personale* invia il riepilogo ai destinatari indicati
  in Configurazione → Risorse umane.

### Ferie, permessi e giustificativi

I dipendenti inviano le richieste dal portale; l'ufficio le trova in **Risorse umane → Ferie, permessi e
giustificativi** (di base quelle *in attesa*) e nel cruscotto.

| Richiesta | Cosa indica il dipendente | Approvandola, nel cartellino |
|---|---|---|
| Ferie | dal… al… | un giustificativo *Ferie* per ogni giorno feriale, con le ore giornaliere previste |
| Assenza (malattia, visita…) | dal… al…, causale o motivo | un giustificativo per ogni giorno feriale |
| Permesso a ore | giorno, ore | un giustificativo con le ore |
| Uscita anticipata / entrata posticipata | giorno, ora, ore | un giustificativo con le ore |
| Mancata timbratura | giorno, entrata o uscita, ora, motivo | la timbratura mancante, inserita a mano |

- La pagina della richiesta mostra il **cartellino dei giorni interessati**, per decidere con le timbrature
  sotto gli occhi.
- Approvando si possono cambiare **causale** e **ore** (per esempio *Banca ore* invece di *ROL*).
- Per **respingere** serve una nota: il dipendente la legge nel portale.
- Ogni giustificativo e ogni timbratura così creati riportano *Richiesta n. …* e chi l'ha approvata.
- Le ferie e le assenze approvate compaiono nel **calendario amministrativo**.
- In Configurazione → Risorse umane: gli indirizzi avvisati di ogni nuova richiesta e l'email al dipendente con
  l'esito (disattivata di base).

### Calendario ferie e permessi

**Risorse umane → Calendario ferie e permessi** (stesso permesso delle richieste): un tabellone del mese con
una riga per dipendente e una colonna per giorno.

- Ogni cella mostra la sigla della richiesta: **F** ferie, **P** permesso, **A** assenza, **U** uscita
  anticipata, **E** entrata posticipata, **T** mancata timbratura. In giallo con **?** quelle in attesa, colorate
  quelle approvate; un clic apre la richiesta.
- In fondo, la riga **Assenti** conta i dipendenti assenti (approvati) per ogni giorno.
- Filtri: stato (in attesa e/o approvate), reparto, dipendente, *solo chi ha richieste*. Il cliente è quello del
  selettore in alto: i menu mostrano i suoi reparti (quelli assegnati a lui in Reparti, anche senza dipendenti,
  e quelli per tutti i clienti) e i suoi dipendenti (e il reparto restringe i
  dipendenti). Anche l'esportazione e l'importazione in Excel seguono il cliente scelto.
- Sotto il tabellone, **Da approvare in questo mese**: si approva o si respinge (con nota) senza uscire.
- **Esporta Excel**: il foglio *Richieste* (una riga per richiesta) e il foglio *Tabellone*.
- **Importa da Excel**: si carica un file con le colonne del foglio *Richieste* (c'è anche il **modello**
  vuoto). Prima si vede l'anteprima con l'esito di ogni riga, poi si conferma. Le righe con stato
  *Approvata* vengono anche approvate e scritte nel cartellino; quelle già presenti si saltano. Le richieste
  importate risultano inserite dall'ufficio.

### Calendario amministrativo

**Risorse umane → Calendario**: vista mensile con gli **eventi** inseriti dall'amministrazione (riunioni,
chiusure, formazione…), eventualmente legati a uno o più dipendenti, e le **scadenze** del personale (queste
solo per chi gestisce il personale; si possono nascondere).

Filtri: tipo di evento, con o senza scadenze, **reparto** e **dipendente**, a cascata come nel calendario ferie
(reparti del cliente scelto in alto, anche senza dipendenti). Con un reparto o un dipendente scelto restano gli
eventi generali e quelli che riguardano quei dipendenti, con le loro scadenze e assenze.

### Tabelle

**Risorse umane → Tabelle**: categorie di documento (visibili o no al dipendente) e tipi di scadenza con i
giorni di preavviso. Quelli mai usati (nessun documento o scadenza) si possono **eliminare**.

### Portale del dipendente

Il dipendente entra da **/personale/** con **matricola e password**. Vede solo:

- i propri documenti visibili (cedolini, CU, comunicazioni), da aprire o scaricare;
- i propri **dati personali** (non quelli aziendali), in sola lettura;
- le proprie **timbrature** mese per mese, in sola lettura: ogni giorno è una riga compatta (prima e ultima
  timbratura, numero di timbrature, ore, e i simboli ✔ giustificato, ⚠ da verificare, ⏳ richiesta in attesa);
  toccandola si apre il dettaglio con tutte le timbrature, le anomalie e il pulsante **Giustifica**;
- le proprie **richieste** di ferie, permessi e giustificativi, con lo stato (in attesa, approvata, respinta);
  quelle in attesa si possono ritirare. Da ogni giorno delle timbrature, **Giustifica** apre la richiesta già
  compilata;
- il cambio password.

Il dipendente **non modifica mai le timbrature**: le correzioni entrano nel cartellino solo quando l'ufficio
approva la richiesta.

Dopo 5 tentativi sbagliati l'accesso si blocca per 15 minuti; dopo 30 minuti di inattività si esce da soli.

## Amministrazione

### Configurazione

**Amministrazione → Configurazione** raccoglie i parametri di funzionamento in riquadri chiusi: clicca un titolo
per aprirlo, oppure **Espandi tutto**.

Qui ci sono solo le impostazioni **comuni a tutti i clienti**:

- **Azienda**: nome del Fornitore (l'azienda che usa Metodo) e **logo** (compare in alto e nel menu del tasto
  destro). Il nome dei clienti è quello di ogni cliente committente.
- **Pianificazione e tabulati**, **Tracciabilità**, **Ticket**: i parametri di funzionamento di ciascuna sezione
  (settimane del piano, dimensione degli allegati, tempi dei ticket…).
- **Email: server di posta e indirizzi**: il **server di posta in uscita** (server SMTP, porta, sicurezza
  STARTTLS o SSL/TLS, utente e password, salvata cifrata e mai mostrata; vuoto = i valori del file `.env` del
  server), il mittente delle email, gli indirizzi del Fornitore e i *Destinatari avvisi del server* (ricevono le
  email di MetodoConsole: servizi fermi, backup non riusciti). **Prova invio** spedisce subito un'email di prova
  con i valori scritti nella pagina, anche prima di salvarli. La **firma delle email** (HTML: testo formattato, link e immagini con
  indirizzo https) viene aggiunta in fondo a tutte le email in uscita, con una versione solo testo; script e codice
  attivo vengono tolti al salvataggio e sotto il campo compare l'anteprima. Gli indirizzi dei clienti (note, file tecnico,
  report, magazzino) sono nelle impostazioni di ogni cliente.
- **Client desktop**: voci del menu del tasto destro e scorciatoie da tastiera.

Tutto quello che può cambiare da un cliente all'altro si imposta in **Clienti committenti → Impostazioni** del
cliente (vedi *Impostazioni del cliente*): Produzione (resa oraria, settimane dei report), Ordini (serie Fast ed Express, soglia delle
commesse grandi, reparto dei nuovi articoli), Magazzino, Importazione ordini e Casella ordini (IMAP), Note e comunicazioni, Indirizzi email del cliente (note, file tecnico, report di
pianificazione), Bolla, file tecnico ed etichette (tracciati), Flusso produttivo. In cima a Configurazione c'è un
pulsante per ogni cliente.

Ogni parametro è controllato prima del salvataggio; **Ripristina predefinito** torna al valore iniziale.
**Storico modifiche** mostra chi ha cambiato cosa e quando.

### Lavori e report programmati

**Amministrazione → Lavori e report programmati** (permesso *Configurazione*) elenca ciò che l'applicazione fa da
sola: **Lettura casella ordini** (di base ogni 30 minuti), **Ritenta email in coda** (ogni 5 minuti), **Report
pianificazione** (giorni lavorativi alle 6:00), **Pulizia del registro** (ogni notte).

Per ognuno:

- **Accendi** / **Spegni**. Per la lettura della casella e il report, l'interruttore corrispondente in
  Configurazione segue da solo.
- **Orario e giorni** (ora italiana) per i lavori giornalieri, **frequenza in minuti** per quelli ripetuti.
- **Esegui adesso**: lo avvia subito (es. il report o una lettura della casella).
- Ultima esecuzione ed esito, presi dal *Registro attività*; se un lavoro non gira da troppo è segnalato (di
  solito è fermo il servizio dei lavori programmati sul server).

Le modifiche valgono entro qualche secondo e restano anche dopo gli aggiornamenti di Metodo. I destinatari del
report si impostano nelle impostazioni di ogni cliente (*Indirizzi email*): con più clienti parte un report per
cliente, con i suoi ordini, a chi ha i destinatari impostati.

### Aggiornamenti del client desktop

**Amministrazione → Aggiornamenti del client** distribuisce le nuove versioni del client.

1. Scarica `metodo-client-X.Y.Z.exe` dalla Release su GitHub.
2. **Nuova versione**: scrivi il numero di versione (es. 0.3.0), scegli il file e, se vuoi, le novità da mostrare
   agli utenti. **Carica**.
3. I client con una versione più vecchia propongono l'aggiornamento.

Viene sempre proposta la versione più alta tra quelle attive. **Ritira** smette di proporre una versione (per
tornare indietro); **Riattiva** la ripropone; **Elimina** la cancella con il suo file e libera il numero di
versione.

### Utenti e permessi

**Amministrazione → Utenti e permessi** gestisce gli accessi senza passare dall'admin tecnico.

- **Nuovo utente**: nome utente, nome, email, password iniziale e un **profilo** di partenza (Operatore,
  Caporeparto, Amministratore, Amministrazione, Cliente). Al primo accesso l'utente dovrà cambiare la password.
- *Utente del Cliente*: scrive le note come Cliente e non vede le note interne.
- **Password**: *Genera password temporanea* (consigliato) mostra una password **una sola volta**, da comunicare
  all'utente, che la cambierà al primo accesso. In alternativa puoi impostarne una.
- **Attivo**: togli la spunta per impedire l'accesso senza cancellare l'utente.
- **Elimina utenza** (in fondo alla scheda, permesso *Gestire gli utenti*): cancella definitivamente l'utenza, il
  suo profilo, lo storico delle modifiche e le sue chat; per confermare si scrive il nome utente. Ordini, note e
  timbrature restano (le note con il nome di chi le ha scritte). Non si possono eliminare la propria utenza,
  l'ultimo superuser, un utente con più permessi dei propri e chi ha registrato tracciature (va disattivato).
- **Permessi**: ogni funzione si abilita singolarmente, divisa per sezione. **Applica profilo** sostituisce tutti i
  permessi con quelli di un profilo; *inverti* rovescia le spunte di una sezione.
- **Storico modifiche**: ogni cambio di dati, password e permessi, con chi l'ha fatto.

Regole di sicurezza: non puoi assegnare permessi che tu stesso non hai, né modificare chi ne ha più di te.
Il **superuser** ha tutti i permessi e accede all'admin tecnico di Django: va dato solo a chi gestisce il server.

### Clienti committenti

L'azienda può produrre per **più clienti committenti**, per esempio DMG e ABB, ognuno con i suoi ordini.
L'anagrafica è in **Amministrazione → Clienti committenti** (permesso *Gestire i clienti committenti*).

- Ogni committente ha un **codice** breve (es. `DMG`), un **nome** e un **colore**, per riconoscerlo a colpo
  d'occhio.
- Il **predefinito** è quello usato quando il committente non è indicato. Per ora vale per le importazioni
  degli ordini e per i dati presi dal vecchio Metodo. **Rendi predefinito** lo cambia.
- Ogni ordine appartiene a un committente. Lo stesso numero d'ordine (serie, numero, appendice, anno) può
  esistere per committenti diversi: sono ordini distinti.
- **Con quali clienti lavora ogni utente** (Utenti e permessi → scheda dell'utente, *Clienti con cui lavora*):
  - un **utente del Cliente** vede solo i committenti spuntati (almeno uno);
  - un **utente interno** vede tutti i committenti, oppure solo quelli spuntati, se ce ne sono;
  - l'elenco degli utenti mostra la colonna *Clienti*.
- **Menu diviso per cliente**: chi lavora con più clienti trova le tendine di Produzione, Spedizioni, Magazzino,
  Tracciature, Timbrature, Report e Utilità divise in colonne, una per cliente, ognuna con le sole funzioni
  attive per quel cliente. Una voce apre la pagina già sul suo cliente (il selettore in alto passa a quel
  cliente). Amministrazione resta unica. Chi lavora con un solo cliente vede il menu normale.
- **Selettore in alto**: con più committenti, accanto alla ricerca degli ordini compare l'elenco dei clienti.
  - Scegliendone uno, tutte le sezioni mostrano solo i suoi dati: ordini, ricerca, agenda, pianificazione,
    tabulati, consegne, DDT, report, tracciature e utilità.
  - *Tutti i clienti* mostra tutto, con la colonna *Cliente* negli elenchi.
  - Il selettore restringe gli elenchi; quello che un utente può aprire dipende dai committenti visibili
    nella sua scheda.
- **Un documento, un cliente**: una bolla di consegna e un DDT sono sempre di un solo committente. Con *Tutti
  i clienti* e una selezione mista Metodo si ferma e chiede di scegliere il committente.
- **Report**: con un committente scelto, un riquadro azzurro ricorda che i dati sono parziali.
  - *Analisi produttività* e *Dashboard* calcolano pezzi/ora, resa oraria ed efficienza anche per il singolo
    cliente: pezzi e valore dei suoi ordini evasi, ore teoriche con la sua resa oraria, ore lavorate dalle
    timbrature nelle **sue aree** (di qualunque lavoratore). Le ore timbrate in un'area condivisa (di più clienti
    o di tutti) si dividono fra i clienti in proporzione alle ore prodotte da ognuno in quell'area nella
    settimana; le ore di presenza fuori da ogni area restano al cliente del lavoratore. La **correzione a mano**
    delle ore è di un cliente: si scrive con il cliente scelto in alto. Con *Tutti i clienti* i valori sono la
    somma e la resa di riferimento è la media pesata dei clienti.
  - *Efficienza per reparto* e *Ore per lavoratore* usano le timbrature dei lavoratori del committente e,
    per le ore prodotte, i suoi ordini.
  - In *Pianificazione* il carico è quello del committente; la capacità dei reparti resta quella
    dell'intera azienda.
- **Tracciature**: quelle collegate a un ordine o a un DDT seguono il committente; quelle senza ordine e
  senza DDT (materiali in ingresso, lotti, riferimenti liberi) sono dell'intera azienda e si vedono sempre.
- **Magazzino**: componenti, distinte e inventario sono dell'intera azienda. **Richieste materiali** e **DDT in
  ingresso** sono invece di un cliente: si lavora sul cliente scelto in alto (con *Tutti i clienti* la pagina
  chiede di sceglierlo). Reparti proposti nelle richieste, destinatari delle email al magazzino del cliente, dimensione
  massima dei file e tipi di documento XML sono nelle impostazioni del cliente (*Magazzino*, *Indirizzi email*).
  L'arrivo di un materiale con un DDT chiude solo le richieste fatte a quel cliente.
- **Funzioni e clienti** (*Amministrazione → Funzioni e clienti*, o dalla pagina Clienti committenti): una tabella
  con le funzioni di Produzione, Spedizioni, Magazzino, Report e Utilità sulle righe e i clienti sulle colonne;
  per ogni funzione si spuntano i clienti che la usano (*tutte / nessuna* per un cliente intero).
  - Una funzione non assegnata a un cliente non compare nel menu quando si lavora su quel cliente e le sue
    pagine rispondono «funzione non attiva». Con *Tutti i clienti* è disponibile se è accesa per almeno uno dei
    clienti dell'utente.
  - Le funzioni costruite sul processo di DMG (il cliente predefinito) hanno il segno *specifica di DMG*: consegna,
    DDT e importazione ordini, tutto il Magazzino, importa ordini da file, errori di importazione, ristampa
    etichette da DDT, scorporazione di massa. Di base sono accese solo per DMG; per un altro cliente si spuntano se
    le usa anche lui. Il segno compare solo in questa pagina, non nel menu.
  - I permessi degli utenti restano validi. L'elenco degli ordini è sempre attivo.
- **Timbrature per cliente**: ogni lavoratore e ogni postazione appartengono a un committente.
  - Alla postazione timbrano solo i lavoratori del suo committente (il codice di un altro cliente non è
    riconosciuto). La matricola è unica per committente.
  - Le **aree** sono i reparti del committente (Amministrazione → Reparti, *clienti committenti*; un reparto
    senza committenti è di tutti). Lavoratori, postazioni, scelta del reparto all'ingresso, correzioni e
    *In impianto ora* propongono e accettano solo le aree del committente del lavoratore.
  - Presenze, In impianto ora, cartellino, timbrature, lavoratori, postazioni e costi mostrano solo i
    committenti scelti nel selettore; un utente apre e corregge solo i lavoratori dei committenti che vede.
  - Un lavoratore o una postazione nuovi sono del committente scelto in alto, o di quello indicato nel modulo.
- **Impostazioni del cliente** (**Clienti committenti → Impostazioni**, oppure i pulsanti in cima a
  Configurazione): tutto ciò che cambia da un cliente all'altro.
  - Le impostazioni del **predefinito** valgono anche per gli altri clienti: per loro un campo vuoto vale come il
    predefinito (scritto in grigio nel campo).
  - *Ordini*: serie **Fast** ed **Express** (sono solo del cliente che le ha: oggi DMG, 43 e 42; vuote = il cliente
    non ha ordini Fast o Express), soglia dei pezzi delle commesse grandi (agenda pulsanti), reparto dei nuovi
    articoli creati dall'importazione dei suoi ordini.
  - *Produzione*: **resa oraria** (€ di valore per ora: le ore di ogni riga si calcolano con la resa del suo
    cliente in piano, tabulati, report e costi) e settimane dei report.
  - *Importazione ordini*: lettura automatica della casella acceso/spento, ripristino dello stato al
    reimport, dimensione massima degli allegati, chi avvisare per gli errori.
  - *Casella ordini (IMAP)*: quella del predefinito è la casella generale (con **Prova connessione**); un altro
    cliente ha una casella sua oppure usa la generale con i suoi **mittenti**: le email che arrivano da quegli
    indirizzi diventano ordini suoi. Gli altri mittenti portano al predefinito.
  - *Note e comunicazioni*: notifica per email delle note.
  - *Indirizzi email*: indirizzi del cliente per le note, destinatari del file tecnico dei DDT e del report di
    pianificazione.
  - *Bolla, file tecnico ed etichette*: tracciato della bolla, tracciato del file tecnico (la bolla digitale
    mandata al cliente), codice fornitore sulle etichette.
  - Indirizzi email, report, codice fornitore e casella **appartengono a un solo cliente**: per un committente
    diverso dal predefinito, se restano vuoti non valgono quelli del predefinito. Così ABB non riceve mai le
    email di DMG.
- **Flusso produttivo del cliente**: ogni cliente può seguire un flusso diverso (Impostazioni del cliente →
  *Flusso produttivo*; vuoto = come il predefinito).
  - *Stato «Lavorato con mancanze»*: se è spento, gli ordini del cliente non hanno quel pulsante e passano
    direttamente in spedizione.
  - *Consegne parziali*: se è spento, un ordine con righe bloccate non si spedisce finché le righe non sono
    sbloccate o annullate.
  - *Tracciature obbligatorie*: se è spento, per quel cliente le tracciature restano facoltative.
- **Tracciature obbligatorie** (Tracciature → Modelli, nella scheda del modello):
  - *Per l'ordine*: facoltativa, obbligatoria prima della spedizione oppure prima della consegna.
  - *Clienti committenti*: i clienti per cui vale il modello; nessuno = tutti.
  - Vale per gli ordini che contengono i codici indicati nel modello (vuoto = tutti gli ordini).
  - Finché manca una tracciatura conforme, «Spedisci» o la consegna si fermano e dicono quale manca. Una
    tracciatura *non conforme* o annullata non basta.
  - Nella pagina dell'ordine, il riquadro Tracciature mostra in giallo le tracciature obbligatorie da fare.
  - La *consegna forzata* degli amministratori non le controlla.
- **Reparti del cliente** (Amministrazione → Reparti): spunta i clienti per cui lavora il reparto (nessuno =
  tutti). Con un cliente scelto in alto, pianificazione e tabulati propongono solo i suoi reparti.
- **Caricamento manuale degli ordini**: con più committenti, nella pagina Importazione si sceglie di quale
  cliente sono gli ordini del file. Lo stesso file caricato per due clienti crea ordini distinti.
- **Codici d'ordine uguali**: se un codice letto da un codice a barre esiste per due committenti, si apre
  quello del committente scelto in alto (con *Tutti i clienti*, quello del predefinito).

Con un solo committente non cambia niente rispetto a prima: il selettore non compare.

### Reparti

**Amministrazione → Reparti**: codice, nome, **capacità settimanale in ore** (usata dalla Pianificazione), gruppo
per i report e stato attivo/disattivato.

**Elimina** (nell'elenco o nella scheda del reparto):

- un reparto **mai usato** si elimina subito;
- un reparto **usato** da ordini, timbrature, postazioni o richieste materiali si elimina scegliendo il reparto
  in cui **spostare tutto**: ordini, timbrature, articoli, lavoratori, postazioni e richieste materiali passano
  a quel reparto (è un'unione di reparti). Se è usato solo da articoli o lavoratori si può anche lasciarli senza
  reparto;
- i parametri che indicano il reparto per codice (reparto dei nuovi articoli, reparti delle richieste
  materiali) passano al reparto scelto;
- non si torna indietro. Il codice eliminato viene ricordato: l'allineamento con il vecchio Metodo non ricrea il
  reparto e manda i suoi dati al reparto scelto. Per nasconderlo soltanto, **disattivalo**.

## Domande frequenti

**Non vedo una sezione del menu.** Non hai il permesso: chiedilo a un amministratore.

**La pagina degli ordini è vuota.** È voluto: imposta un filtro e premi Cerca.

**Ho dimenticato la password.** Chiedi a un amministratore una password temporanea.

**Nell'elenco delle tracciature compare l'operatore «metodo-sistema».** È l'autore tecnico dei dati storici
(importati da Metodo o convertiti dalle vecchie funzioni) di cui non si conosce chi li ha registrati. Non è una
persona: non compare tra gli utenti e non può accedere.



**Il client dice che c'è un aggiornamento.** Premi *Aggiorna ora*: il client si riavvia da solo con le stesse
schede.

**Non arrivano gli ordini via email.** In Importazione ordini controlla l'ultima lettura e l'ultimo errore della
casella; un amministratore può verificare i dati con *Prova connessione* in Configurazione.

**Come scarico il manuale?** Dalla pagina del manuale, con **Scarica (.md)**.

