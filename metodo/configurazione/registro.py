"""Registro dei parametri di configurazione.

Sostituisce la tabella chiave/valore ``Configuration`` di Metodo, che aveva questi problemi:
- valori tutti stringa (max 50 caratteri), parsati a mano ovunque con ``float(x.replace(",", "."))``;
- chiavi non uniche e non documentate, una chiave mancante faceva andare in errore 500 la pagina;
- password SMTP/IMAP in chiaro nel database;
- cursori tecnici (ID_EMAIL, IDX_SYNC) mescolati ai parametri di business.

Nuova organizzazione:
1. infrastruttura (database, chiavi) -> variabili d'ambiente (vedi ``.env.example``); le password che
   l'amministratore deve poter cambiare dall'app (casella ordini) sono parametri ``SEGRETO``, cifrati;
2. parametri di business -> dichiarati QUI, con tipo, default, validazione e descrizione;
   i valori modificati dagli amministratori stanno in ``ValoreParametro`` (storicizzato);
3. soglie di capacità -> campo ``Reparto.soglia_ore_settimanali``;
4. cursori tecnici -> tabelle dedicate (es. ``importazione.StatoCasella``).

Aggiungere un parametro = aggiungere una voce a ``PARAMETRI``. Nessuna migrazione necessaria.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from django.core.exceptions import ValidationError
from django.core.validators import validate_email


class Tipo(StrEnum):
    TESTO = "testo"
    INTERO = "intero"
    DECIMALE = "decimale"
    BOOLEANO = "booleano"
    EMAIL = "email"
    LISTA_EMAIL = "lista_email"
    MENU_CLIENT = "menu_client"  # menu del tasto destro del client desktop (JSON)
    SCORCIATOIE = "scorciatoie"  # scorciatoie da tastiera del client desktop (JSON)
    TRACCIATO = "tracciato"  # formato di un file esportato, nel linguaggio di metodo.tracciati
    IMMAGINE = "immagine"  # PNG normalizzato (base64), vedi configurazione/immagini.py
    SEGRETO = "segreto"  # password: salvata cifrata (SegretoParametro), mai mostrata né storicizzata
    SCELTA = "scelta"  # uno dei valori di Parametro.scelte
    HTML = "html"  # frammento HTML ripulito (nh3): solo formattazione, link e immagini, niente script


def pulisci_html(testo: str) -> str:
    """HTML sicuro per le email: tag di formattazione, link e immagini; via script, eventi e link javascript."""
    import nh3

    return nh3.clean(
        testo,
        attributes={
            "*": {"style", "class", "align", "width", "height"},
            "a": {"href", "title", "target"},
            "img": {"src", "alt", "width", "height", "style"},
            "td": {"style", "colspan", "rowspan", "valign", "align", "width"},
            "table": {"style", "cellpadding", "cellspacing", "border", "width"},
        },
        url_schemes={"http", "https", "mailto", "tel", "data"},
    ).strip()


class Gruppo(StrEnum):
    AZIENDA = "Azienda"
    PRODUZIONE = "Produzione"
    ORDINI = "Ordini"
    IMPORTAZIONE = "Importazione ordini"
    CASELLA = "Casella ordini (IMAP)"
    COMUNICAZIONI = "Note e comunicazioni"
    EMAIL = "Email: server di posta e indirizzi"
    TRACCIABILITA = "Tracciabilità"
    CONSEGNA = "Bolla, file tecnico ed etichette"
    FLUSSO = "Flusso produttivo"
    PIANIFICAZIONE = "Pianificazione e tabulati"
    CLIENT = "Client desktop"
    MAGAZZINO = "Magazzino"
    TICKET = "Ticket"
    TICKET_CASELLA = "Ticket da email (casella IMAP)"
    PERSONALE = "Risorse umane"


@dataclass(frozen=True)
class Parametro:
    chiave: str
    tipo: Tipo
    gruppo: Gruppo
    etichetta: str
    descrizione: str
    default: Any = None
    obbligatorio: bool = False
    minimo: Decimal | int | None = None
    legacy: tuple[str, ...] = field(default=())
    scelte: tuple[tuple[str, str], ...] = field(default=())
    # Metodo v3: il parametro si può impostare per un cliente committente (vedi PER_COMMITTENTE).
    per_committente: str = ""  # "" = solo generale | EREDITA | PROPRIO

    # --- conversioni ---------------------------------------------------------------
    def converti(self, valore: Any) -> Any:
        """Converte e valida un valore in ingresso (stringa da form/import o valore Python)."""
        if valore is None or (isinstance(valore, str) and valore.strip() == "" and self.tipo != Tipo.BOOLEANO):
            if self.obbligatorio:
                raise ValidationError(f"{self.etichetta}: valore obbligatorio.")
            return [] if self.tipo == Tipo.LISTA_EMAIL else None
        match self.tipo:
            case Tipo.TESTO:
                return str(valore).strip()
            case Tipo.HTML:
                return pulisci_html(str(valore))
            case Tipo.SCELTA:
                v = str(valore).strip()
                if v not in {codice for codice, _ in self.scelte}:
                    raise ValidationError(f"{self.etichetta}: valore non ammesso ({v!r}).")
                return v
            case Tipo.SEGRETO:
                return str(valore)
            case Tipo.IMMAGINE:
                from .immagini import normalizza

                if hasattr(valore, "read"):  # file caricato dal form
                    return normalizza(valore.read(), self.etichetta)
                return str(valore)  # già normalizzato (letto dal database)
            case Tipo.INTERO:
                try:
                    v = int(str(valore).strip())
                except ValueError as exc:
                    raise ValidationError(f"{self.etichetta}: deve essere un numero intero.") from exc
                self._controlla_minimo(v)
                return v
            case Tipo.DECIMALE:
                testo = str(valore).strip().replace(" ", "")
                if "," in testo:  # formato italiano: 1.234,56
                    testo = testo.replace(".", "").replace(",", ".")
                try:
                    d = Decimal(testo)
                except InvalidOperation as exc:
                    raise ValidationError(f"{self.etichetta}: numero non valido ({valore!r}).") from exc
                if not d.is_finite():
                    raise ValidationError(f"{self.etichetta}: numero non valido.")
                self._controlla_minimo(d)
                return d
            case Tipo.BOOLEANO:
                if isinstance(valore, bool):
                    return valore
                return str(valore).strip().lower() in {"1", "true", "si", "sì", "on", "yes"}
            case Tipo.EMAIL:
                v = str(valore).strip()
                validate_email(v)
                return v
            case Tipo.TRACCIATO:
                from metodo.tracciati.linguaggio import ErroreTracciato, compila

                testo = str(valore).replace("\r\n", "\n")
                try:
                    compila(testo)
                except ErroreTracciato as exc:
                    raise ValidationError(f"{self.etichetta}: {exc}") from exc
                return testo
            case Tipo.SCORCIATOIE:
                from metodo.client.scorciatoie import ScorciatoieNonValide
                from metodo.client.scorciatoie import valida as valida_scorciatoie

                testo = str(valore).replace("\r\n", "\n")
                try:
                    valida_scorciatoie(testo)
                except ScorciatoieNonValide as exc:
                    raise ValidationError(f"{self.etichetta}: {exc}") from exc
                return testo
            case Tipo.MENU_CLIENT:
                from metodo.client.menu import MenuNonValido, valida

                testo = str(valore).replace("\r\n", "\n")
                try:
                    valida(testo)
                except MenuNonValido as exc:
                    raise ValidationError(f"{self.etichetta}: {exc}") from exc
                return testo
            case Tipo.LISTA_EMAIL:
                voci = valore if isinstance(valore, list | tuple) else str(valore).replace(";", ",").split(",")
                indirizzi = []
                for voce in voci:
                    v = str(voce).strip()
                    if not v:
                        continue
                    try:
                        validate_email(v)
                    except ValidationError as exc:
                        raise ValidationError(f"{self.etichetta}: indirizzo non valido {v!r}.") from exc
                    if v.lower() not in {i.lower() for i in indirizzi}:
                        indirizzi.append(v)
                if self.obbligatorio and not indirizzi:
                    raise ValidationError(f"{self.etichetta}: almeno un indirizzo è obbligatorio.")
                return indirizzi
        raise AssertionError(self.tipo)  # pragma: no cover

    def _controlla_minimo(self, v: Decimal | int) -> None:
        if self.minimo is not None and v < self.minimo:
            raise ValidationError(f"{self.etichetta}: deve essere almeno {self.minimo}.")

    def valore_default(self) -> Any:
        if self.default is None:
            return [] if self.tipo == Tipo.LISTA_EMAIL else None
        return self.default

    def a_json(self, valore: Any) -> Any:
        if isinstance(valore, Decimal):
            return str(valore)
        return valore

    def da_json(self, grezzo: Any) -> Any:
        return self.converti(grezzo)

    def come_testo(self, valore: Any) -> str:
        if valore is None:
            return ""
        if self.tipo == Tipo.LISTA_EMAIL:
            return ", ".join(valore)
        if self.tipo == Tipo.BOOLEANO:
            return "Sì" if valore else "No"
        if self.tipo == Tipo.IMMAGINE:
            return "immagine caricata"
        return str(valore)

    def etichetta_scelta(self, valore: Any) -> str:
        return dict(self.scelte).get(str(valore), str(valore or ""))


from metodo.client.menu import PREDEFINITO as _MENU_PREDEFINITO  # noqa: E402
from metodo.client.scorciatoie import PREDEFINITE_JSON as _SCORCIATOIE_JSON  # noqa: E402
from metodo.tracciati.esempi import FILE_TECNICO_DDT, READYPRO_BOLLA  # noqa: E402

_MENU_CLIENT_PREDEFINITO = json.dumps(_MENU_PREDEFINITO, ensure_ascii=False, indent=2)
_SCORCIATOIE_PREDEFINITE = _SCORCIATOIE_JSON

PARAMETRI: tuple[Parametro, ...] = (
    # --- Azienda ------------------------------------------------------------------------
    Parametro(
        "azienda.nome_fornitore",
        Tipo.TESTO,
        Gruppo.AZIENDA,
        "Nome dell'azienda (Fornitore)",
        "Ragione sociale o nome breve dell'azienda che usa Metodo: compare nell'intestazione, nelle note "
        "e nelle email.",
        default="Fornitore",
    ),
    Parametro(
        "azienda.logo",
        Tipo.IMMAGINE,
        Gruppo.AZIENDA,
        "Logo dell'azienda",
        "PNG o JPEG (meglio quadrato, con fondo trasparente). Compare in testa al menu del tasto destro del "
        "client desktop. Viene ridotto a 256 px.",
    ),
    # Anagrafica del Fornitore: mittente delle bolle (DDT) emesse da Metodo.
    Parametro(
        "azienda.ragione_sociale",
        Tipo.TESTO,
        Gruppo.AZIENDA,
        "Ragione sociale",
        "Intestazione del mittente nelle bolle (DDT). Vuota: il nome dell'azienda.",
    ),
    Parametro(
        "azienda.indirizzo",
        Tipo.TESTO,
        Gruppo.AZIENDA,
        "Indirizzo",
        "Via e numero della sede, per l'intestazione delle bolle.",
    ),
    Parametro(
        "azienda.cap",
        Tipo.TESTO,
        Gruppo.AZIENDA,
        "CAP",
        "Anagrafica del Fornitore: intestazione del mittente nelle bolle.",
    ),
    Parametro(
        "azienda.citta",
        Tipo.TESTO,
        Gruppo.AZIENDA,
        "Città",
        "Anagrafica del Fornitore: intestazione del mittente nelle bolle.",
    ),
    Parametro(
        "azienda.provincia",
        Tipo.TESTO,
        Gruppo.AZIENDA,
        "Provincia",
        "Sigla, es. MI.",
    ),
    Parametro(
        "azienda.partita_iva",
        Tipo.TESTO,
        Gruppo.AZIENDA,
        "Partita IVA",
        "Anagrafica del Fornitore: intestazione del mittente nelle bolle.",
    ),
    Parametro(
        "azienda.codice_fiscale",
        Tipo.TESTO,
        Gruppo.AZIENDA,
        "Codice fiscale",
        "Anagrafica del Fornitore: intestazione del mittente nelle bolle.",
    ),
    Parametro(
        "azienda.telefono",
        Tipo.TESTO,
        Gruppo.AZIENDA,
        "Telefono",
        "Anagrafica del Fornitore: intestazione del mittente nelle bolle.",
    ),
    Parametro(
        "azienda.email",
        Tipo.TESTO,
        Gruppo.AZIENDA,
        "Email (per le bolle)",
        "Indirizzo stampato nell'intestazione delle bolle.",
    ),
    # --- Produzione -----------------------------------------------------------------
    Parametro(
        "produzione.prezzo_resa_oraria",
        Tipo.DECIMALE,
        Gruppo.PRODUZIONE,
        "Prezzo resa oraria (€/ora)",
        "Valore di produzione (prezzo × quantità) corrispondente a un'ora di lavoro. "
        "Ore teoriche = Σ(qtà × prezzo) / resa oraria. Usato da pianificazione e tabulati.",
        minimo=Decimal("0.01"),
        legacy=("PREZZO_RESA_ORARIA",),
    ),
    Parametro(
        "produzione.report_settimane",
        Tipo.INTERO,
        Gruppo.PRODUZIONE,
        "Settimane nel report «In scadenza e consegnato»",
        "Quante settimane mostra il report, contando la corrente (9 = la corrente e le 8 precedenti). "
        "Nella pagina si può comunque cambiare di volta in volta.",
        default=9,
        minimo=1,
    ),
    # --- Ticket -----------------------------------------------------------------------
    Parametro(
        "ticket.ore_massime_urgente",
        Tipo.INTERO,
        Gruppo.TICKET,
        "Ore massime per chiudere un ticket «Urgente»",
        "Oltre queste ore (dall'apertura, senza il tempo «in attesa») il ticket è segnalato in rosso come in ritardo.",
        default=4,
        minimo=1,
    ),
    Parametro(
        "ticket.ore_massime_alta",
        Tipo.INTERO,
        Gruppo.TICKET,
        "Ore massime per chiudere un ticket «Alta»",
        "Oltre queste ore (dall'apertura, senza il tempo «in attesa») il ticket è segnalato in rosso come in ritardo.",
        default=24,
        minimo=1,
    ),
    Parametro(
        "ticket.ore_massime_normale",
        Tipo.INTERO,
        Gruppo.TICKET,
        "Ore massime per chiudere un ticket «Normale»",
        "Oltre queste ore (dall'apertura, senza il tempo «in attesa») il ticket è segnalato in rosso come in ritardo.",
        default=72,
        minimo=1,
    ),
    Parametro(
        "ticket.ore_massime_bassa",
        Tipo.INTERO,
        Gruppo.TICKET,
        "Ore massime per chiudere un ticket «Bassa»",
        "Oltre queste ore (dall'apertura, senza il tempo «in attesa») il ticket è segnalato in rosso come in ritardo.",
        default=168,
        minimo=1,
    ),
    # --- Ordini -----------------------------------------------------------------------
    Parametro(
        "ordini.serie_fast",
        Tipo.TESTO,
        Gruppo.ORDINI,
        "Serie ordini Fast",
        "Numero di serie che identifica gli ordini Fast del cliente (vuoto = il cliente non ha ordini Fast).",
        default="",
    ),
    Parametro(
        "ordini.serie_express",
        Tipo.TESTO,
        Gruppo.ORDINI,
        "Serie ordini Express",
        "Numero di serie che identifica gli ordini Express del cliente (vuoto = il cliente non ha ordini Express).",
        default="",
    ),
    Parametro(
        "ordini.soglia_pezzi_commesse_grandi",
        Tipo.INTERO,
        Gruppo.ORDINI,
        "Soglia pezzi commesse grandi",
        "Agenda Pulsanti: commesse con più pezzi sono 'grandi'.",
        default=60,
        minimo=1,
    ),
    Parametro(
        "anagrafica.reparto_nuovi_articoli",
        Tipo.TESTO,
        Gruppo.ORDINI,
        "Reparto dei nuovi articoli",
        "Codice del reparto assegnato agli articoli registrati automaticamente dall'importazione "
        "(in Metodo: GK01-UDEF, 'non definito').",
        default="GK01-UDEF",
    ),
    # --- Importazione -------------------------------------------------------------------
    Parametro(
        "importazione.lettura_mail_attiva",
        Tipo.BOOLEANO,
        Gruppo.IMPORTAZIONE,
        "Lettura automatica casella ordini",
        "Se disattivo, gli ordini si importano solo a mano.",
        default=True,
    ),
    Parametro(
        "importazione.ripristina_stato_su_reimport",
        Tipo.BOOLEANO,
        Gruppo.IMPORTAZIONE,
        "Reimportazione riporta l'ordine a 'Inserito'",
        "Comportamento di Metodo: quando un ordine già presente (non consegnato/annullato) viene "
        "reimportato, il suo stato torna a 'Inserito'. Disattivare per mantenere lo stato attuale.",
        default=True,
    ),
    Parametro(
        "importazione.dimensione_massima_allegato_mb",
        Tipo.INTERO,
        Gruppo.IMPORTAZIONE,
        "Dimensione massima allegato (MB)",
        "Allegati più grandi vengono scartati (protezione zip-bomb).",
        default=20,
        minimo=1,
    ),
    Parametro(
        "importazione.notifica_errori",
        Tipo.LISTA_EMAIL,
        Gruppo.IMPORTAZIONE,
        "Destinatari avvisi errori di importazione",
        "Chi riceve un'email quando un file d'ordine non può essere importato.",
    ),
    # --- Casella ordini (IMAP) ----------------------------------------------------------
    # Se il server è vuoto valgono le variabili ORDINI_IMAP_* del file .env (compatibilità).
    Parametro(
        "casella.server",
        Tipo.TESTO,
        Gruppo.CASELLA,
        "Server IMAP",
        "Es. imap.gmail.com, outlook.office365.com, mail.azienda.it. Vuoto = valori del file .env.",
        default="",
    ),
    Parametro("casella.porta", Tipo.INTERO, Gruppo.CASELLA, "Porta", "993 con SSL, 143 senza.", default=993, minimo=1),
    Parametro(
        "casella.ssl",
        Tipo.BOOLEANO,
        Gruppo.CASELLA,
        "Connessione cifrata (SSL/TLS)",
        "Lasciare attivo salvo indicazioni diverse del fornitore della posta.",
        default=True,
    ),
    Parametro(
        "casella.utente",
        Tipo.TESTO,
        Gruppo.CASELLA,
        "Utente / indirizzo della casella",
        "L'indirizzo a cui il Cliente invia gli ordini (es. ordini@azienda.it).",
        default="",
    ),
    Parametro(
        "casella.password",
        Tipo.SEGRETO,
        Gruppo.CASELLA,
        "Password",
        "Salvata cifrata e mai mostrata. Lascia vuoto per non cambiarla. Con Gmail/Microsoft 365 usa una "
        "'password per le app'.",
    ),
    Parametro(
        "casella.cartella",
        Tipo.TESTO,
        Gruppo.CASELLA,
        "Cartella",
        "Cartella da leggere (di solito INBOX).",
        default="INBOX",
    ),
    Parametro(
        "casella.mittenti_ammessi",
        Tipo.LISTA_EMAIL,
        Gruppo.CASELLA,
        "Mittenti ammessi",
        "Si importano solo gli ordini inviati da questi indirizzi; gli altri messaggi vengono scartati e "
        "registrati. Vuoto = qualunque mittente.",
    ),
    # --- Ticket da email ----------------------------------------------------------------
    Parametro(
        "ticket.casella_server",
        Tipo.TESTO,
        Gruppo.TICKET_CASELLA,
        "Server IMAP",
        "Server della casella a cui si scrive per aprire un ticket (es. mail.azienda.it). Vuoto = funzione spenta.",
        default="",
    ),
    Parametro(
        "ticket.casella_porta", Tipo.INTERO, Gruppo.TICKET_CASELLA, "Porta", "993 con SSL.", default=993, minimo=1
    ),
    Parametro(
        "ticket.casella_ssl", Tipo.BOOLEANO, Gruppo.TICKET_CASELLA, "Connessione cifrata (SSL/TLS)", "", default=True
    ),
    Parametro(
        "ticket.casella_utente",
        Tipo.TESTO,
        Gruppo.TICKET_CASELLA,
        "Utente / indirizzo della casella",
        "L'indirizzo a cui scrivere per aprire un ticket (es. ticket@azienda.it): è anche il «rispondi a» delle "
        "conferme.",
        default="",
    ),
    Parametro(
        "ticket.casella_password",
        Tipo.SEGRETO,
        Gruppo.TICKET_CASELLA,
        "Password",
        "Salvata cifrata e mai mostrata. Lascia vuoto per non cambiarla.",
    ),
    Parametro(
        "ticket.casella_cartella", Tipo.TESTO, Gruppo.TICKET_CASELLA, "Cartella", "Di solito INBOX.", default="INBOX"
    ),
    Parametro(
        "ticket.casella_mittenti",
        Tipo.LISTA_EMAIL,
        Gruppo.TICKET_CASELLA,
        "Mittenti ammessi",
        "Solo questi indirizzi possono aprire ticket per email (oltre agli utenti di Metodo con quell'email). "
        "Vuoto = qualunque mittente.",
    ),
    Parametro(
        "ticket.casella_attiva",
        Tipo.BOOLEANO,
        Gruppo.TICKET_CASELLA,
        "Lettura automatica attiva",
        "Legge la casella ogni pochi minuti (Amministrazione → Lavori e report programmati).",
        default=True,
    ),
    Parametro(
        "ticket.conferma_mittente",
        Tipo.BOOLEANO,
        Gruppo.TICKET_CASELLA,
        "Conferma al mittente",
        "Risponde a chi ha scritto con il numero del ticket. Le risposte con «[Ticket #N]» nell'oggetto diventano "
        "commenti di quel ticket.",
        default=True,
    ),
    Parametro(
        "ticket.notifica_nuovi",
        Tipo.LISTA_EMAIL,
        Gruppo.TICKET_CASELLA,
        "Avvisa di un nuovo ticket da email",
        "Questi indirizzi ricevono un avviso per ogni ticket aperto per email. Vuoto = nessun avviso.",
    ),
    Parametro(
        "ticket.dimensione_massima_allegato_mb",
        Tipo.INTERO,
        Gruppo.TICKET_CASELLA,
        "Dimensione massima di un allegato (MB)",
        "Gli allegati più grandi non vengono salvati (il ticket si apre comunque, con una nota).",
        default=15,
        minimo=1,
    ),
    # --- Risorse umane ------------------------------------------------------------------
    Parametro(
        "personale.avvisa_nuovi_documenti",
        Tipo.BOOLEANO,
        Gruppo.PERSONALE,
        "Avvisa il dipendente dei nuovi documenti",
        "Un'email all'indirizzo personale del dipendente quando c'è un nuovo cedolino o comunicazione da leggere "
        "nel portale (senza allegato).",
        default=False,
    ),
    Parametro(
        "personale.scadenze_destinatari",
        Tipo.LISTA_EMAIL,
        Gruppo.PERSONALE,
        "Riepilogo giornaliero delle scadenze",
        "Ogni mattina questi indirizzi ricevono le scadenze del personale superate o entro il preavviso. "
        "Vuoto = nessuna email.",
    ),
    Parametro(
        "personale.richieste_destinatari",
        Tipo.LISTA_EMAIL,
        Gruppo.PERSONALE,
        "Avviso delle nuove richieste dei dipendenti",
        "Questi indirizzi ricevono un'email per ogni richiesta di ferie, permesso o giustificativo inviata dal "
        "portale. Vuoto = nessuna email.",
    ),
    Parametro(
        "personale.avvisa_esito_richieste",
        Tipo.BOOLEANO,
        Gruppo.PERSONALE,
        "Avvisa il dipendente dell'esito delle richieste",
        "Un'email all'indirizzo personale del dipendente quando una sua richiesta è approvata o respinta.",
        default=False,
    ),
    Parametro(
        "personale.conservazione_anni",
        Tipo.INTERO,
        Gruppo.PERSONALE,
        "Conservazione dei documenti (anni)",
        "Per quanto si conservano documenti e tracce di lettura. Non si cancella nulla in automatico: indica "
        "da quando un documento si può eliminare.",
        default=10,
        minimo=1,
    ),
    Parametro(
        "personale.dimensione_massima_mb",
        Tipo.INTERO,
        Gruppo.PERSONALE,
        "Dimensione massima di un documento (MB)",
        "I file più grandi vengono rifiutati.",
        default=20,
        minimo=1,
    ),
    # --- Comunicazioni ------------------------------------------------------------------
    Parametro(
        "note.notifica_email",
        Tipo.BOOLEANO,
        Gruppo.COMUNICAZIONI,
        "Notifica email delle note",
        "Invia un'email alla controparte quando viene scritta una nota condivisa.",
        default=True,
    ),
    # --- Email: server di posta in uscita (SMTP) e indirizzi ---------------------------------
    Parametro(
        "email.smtp_server",
        Tipo.TESTO,
        Gruppo.EMAIL,
        "Server di posta in uscita (SMTP)",
        "Es. smtp.office365.com o smtps.aruba.it. Vuoto = i valori del file .env del server (EMAIL_HOST…).",
        default="",
    ),
    Parametro(
        "email.smtp_porta",
        Tipo.INTERO,
        Gruppo.EMAIL,
        "Porta SMTP",
        "Di solito 587 con STARTTLS, 465 con SSL/TLS, 25 senza cifratura.",
        default=587,
        minimo=1,
    ),
    Parametro(
        "email.smtp_sicurezza",
        Tipo.SCELTA,
        Gruppo.EMAIL,
        "Sicurezza della connessione",
        "Come cifrare il collegamento con il server di posta.",
        default="starttls",
        scelte=(("starttls", "STARTTLS (porta 587)"), ("ssl", "SSL/TLS (porta 465)"), ("nessuna", "Nessuna")),
    ),
    Parametro(
        "email.smtp_utente",
        Tipo.TESTO,
        Gruppo.EMAIL,
        "Utente SMTP",
        "Di solito l'indirizzo email della casella che spedisce. Vuoto = senza autenticazione.",
        default="",
    ),
    Parametro(
        "email.smtp_password",
        Tipo.SEGRETO,
        Gruppo.EMAIL,
        "Password SMTP",
        "Salvata cifrata, mai mostrata.",
    ),
    Parametro(
        "email.mittente",
        Tipo.EMAIL,
        Gruppo.EMAIL,
        "Mittente email di sistema",
        "Indirizzo 'From' delle email inviate da Metodo.",
        legacy=("EMAIL_METODO_ADDRESS",),
    ),
    Parametro(
        "email.firma_html",
        Tipo.HTML,
        Gruppo.EMAIL,
        "Firma delle email (HTML)",
        "Aggiunta in fondo a tutte le email in uscita (note, file tecnico, report, richieste materiali). HTML con "
        "testo formattato, link e immagini (indirizzo https); script e codice attivo vengono tolti. Vuoto = nessuna "
        "firma.",
        default="",
    ),
    Parametro(
        "email.fornitore",
        Tipo.LISTA_EMAIL,
        Gruppo.EMAIL,
        "Indirizzi Fornitore",
        "Ricevono le note scritte dal cliente.",
        legacy=("EMAIL_GEKO_ADDRESS",),
    ),
    Parametro(
        "email.cliente",
        Tipo.LISTA_EMAIL,
        Gruppo.EMAIL,
        "Indirizzi cliente",
        "Ricevono le note condivise scritte dal Fornitore.",
        legacy=("EMAIL_CUSTOMER_ADDRESS",),
    ),
    Parametro(
        "email.file_tecnico",
        Tipo.LISTA_EMAIL,
        Gruppo.EMAIL,
        "Destinatari file tecnico DDT",
        "Ricevono il file tecnico dei DDT.",
        legacy=("EMAIL_FIETECNICO_ADDRESS",),
    ),
    Parametro(
        "email.avvisi_server",
        Tipo.LISTA_EMAIL,
        Gruppo.EMAIL,
        "Destinatari avvisi del server",
        "Ricevono gli avvisi di MetodoConsole: servizi fermi, errori di diagnostica, backup non riusciti.",
    ),
    Parametro(
        "email.magazzino_fornitore",
        Tipo.LISTA_EMAIL,
        Gruppo.EMAIL,
        "Magazzino Fornitore",
        "Rispondi-a delle richieste materiali.",
        legacy=("EMAIL_MAGAZZINO_GEKO",),
    ),
    Parametro(
        "email.magazzino_cliente",
        Tipo.LISTA_EMAIL,
        Gruppo.EMAIL,
        "Magazzino cliente",
        "Destinatari delle richieste materiali.",
        legacy=("EMAIL_MAGAZZINO_DMG_1", "EMAIL_MAGAZZINO_DMG_2"),
    ),
    Parametro(
        "email.report_produzione_to",
        Tipo.LISTA_EMAIL,
        Gruppo.EMAIL,
        "Report pianificazione: A",
        "Destinatari del report giornaliero di pianificazione.",
        legacy=("EMAIL_REPORT_PRODUZIONE_TO",),
    ),
    Parametro(
        "email.report_produzione_cc",
        Tipo.LISTA_EMAIL,
        Gruppo.EMAIL,
        "Report pianificazione: CC",
        "Destinatari in copia del report di pianificazione.",
        legacy=("EMAIL_REPORT_PRODUZIONE_CC",),
    ),
    # --- Pianificazione ----------------------------------------------------------------
    Parametro(
        "pianificazione.settimane",
        Tipo.INTERO,
        Gruppo.PIANIFICAZIONE,
        "Settimane pianificate",
        "Numero di settimane mostrate nel piano (corrente compresa).",
        default=4,
        minimo=1,
    ),
    Parametro(
        "pianificazione.settimane_arretrato",
        Tipo.INTERO,
        Gruppo.PIANIFICAZIONE,
        "Settimane di arretrato",
        "Quante settimane passate considerare come arretrato (in Metodo: 8).",
        default=8,
        minimo=1,
    ),
    Parametro(
        "pianificazione.ora_inizio",
        Tipo.INTERO,
        Gruppo.PIANIFICAZIONE,
        "Inizio turno (ora)",
        "Ora di inizio lavoro, lunedì-venerdì: serve a calcolare la capacità residua della settimana.",
        default=8,
        minimo=0,
    ),
    Parametro(
        "pianificazione.ora_fine",
        Tipo.INTERO,
        Gruppo.PIANIFICAZIONE,
        "Fine turno (ora)",
        "Ora di fine lavoro, lunedì-venerdì.",
        default=17,
        minimo=1,
    ),
    Parametro(
        "pianificazione.soglia_attenzione",
        Tipo.INTERO,
        Gruppo.PIANIFICAZIONE,
        "Soglia di attenzione (%)",
        "Saturazione oltre la quale il reparto è in giallo (oltre 100% è rosso).",
        default=80,
        minimo=1,
    ),
    Parametro(
        "pianificazione.solo_ordini_con_appendice",
        Tipo.BOOLEANO,
        Gruppo.PIANIFICAZIONE,
        "Pianifica solo ordini con appendice",
        "Come in Metodo: si pianificano le commesse interne (T, R, CL...), non gli ordini del Cliente senza appendice.",
        default=True,
    ),
    Parametro(
        "pianificazione.parole_bloccanti",
        Tipo.TESTO,
        Gruppo.PIANIFICAZIONE,
        "Parole delle note bloccanti",
        "Una commessa con una nota che contiene una di queste parole (separate da virgola) è bloccata, come "
        "quelle con righe segnate bloccate: tutto ciò che le resta da fare pesa come lavoro fermo in dashboard, "
        "pianificazione e report.",
        default="manca, bloccat",
    ),
    Parametro(
        "pianificazione.report_automatico",
        Tipo.BOOLEANO,
        Gruppo.PIANIFICAZIONE,
        "Invio automatico del report",
        "Invia il report ai destinatari configurati negli indirizzi email, all'orario impostato in Amministrazione → "
        "Lavori e report programmati (di base i giorni lavorativi alle 6:00).",
        default=True,
    ),
    # --- Client desktop -----------------------------------------------------------------
    Parametro(
        "client.menu",
        Tipo.MENU_CLIENT,
        Gruppo.CLIENT,
        "Menu del tasto destro",
        "Voci del menu nativo del client desktop per ogni tipo di elemento (pagina, ordine, riga...), in JSON. "
        "Azioni: naviga, post, copia, stampa, ricarica, indietro, avanti, schermo_intero. Una voce con "
        "'permesso' compare solo a chi ha quella funzione. {nome} = dato dell'elemento cliccato.",
        default=_MENU_CLIENT_PREDEFINITO,
        obbligatorio=True,
    ),
    Parametro(
        "client.scorciatoie",
        Tipo.SCORCIATOIE,
        Gruppo.CLIENT,
        "Scorciatoie da tastiera",
        "Tasti del client desktop (F1-F12 o combinazioni con Ctrl/Alt), in JSON: tasto, etichetta, azione "
        "(naviga con url, cerca_ordine, nuova_scheda, ricarica, stampa, indietro, avanti, schermo_intero, aiuto) "
        "ed eventuale 'permesso'. F1 mostra l'elenco a chi usa il client.",
        default=_SCORCIATOIE_PREDEFINITE,
        obbligatorio=True,
    ),
    # --- Consegna --------------------------------------------------------------------
    Parametro(
        "consegna.tracciato_bolla",
        Tipo.TRACCIATO,
        Gruppo.CONSEGNA,
        "Tracciato del file bolla",
        "Formato del file generato alla consegna, da importare nel gestionale. "
        "Predefinito: ReadyPro (identico a Metodo). Vedi la guida al linguaggio dei tracciati.",
        default=READYPRO_BOLLA,
        obbligatorio=True,
    ),
    Parametro(
        "consegna.tracciato_file_tecnico_ddt",
        Tipo.TRACCIATO,
        Gruppo.CONSEGNA,
        "Tracciato del file tecnico DDT",
        "Formato del file inviato al Cliente quando si registra un DDT. Predefinito: formato di Metodo "
        "(codice Fornitore 3649). I campi documento.numero e documento.data sono numero e data del DDT.",
        default=FILE_TECNICO_DDT,
        obbligatorio=True,
    ),
    Parametro(
        "consegna.codice_fornitore_etichette",
        Tipo.TESTO,
        Gruppo.CONSEGNA,
        "Codice Fornitore sulle etichette",
        "Valore della colonna I del file etichette (in Metodo era fisso: 0003659).",
        default="0003659",
    ),
    # --- Flusso produttivo (Metodo v3: si può impostare per ogni cliente committente) ----
    Parametro(
        "flusso.lavorato_con_mancanze",
        Tipo.BOOLEANO,
        Gruppo.FLUSSO,
        "Stato «Lavorato con mancanze»",
        "Gli ordini possono passare da «Lavorato con mancanze». Se è spento, un ordine va direttamente in spedizione.",
        default=True,
    ),
    Parametro(
        "flusso.consegna_parziale",
        Tipo.BOOLEANO,
        Gruppo.FLUSSO,
        "Consegne parziali",
        "Un ordine con righe bloccate si può spedire in parte (evasione parziale). Se è spento, si spedisce "
        "solo quando non ha righe bloccate.",
        default=True,
    ),
    Parametro(
        "flusso.tracciature_obbligatorie",
        Tipo.BOOLEANO,
        Gruppo.FLUSSO,
        "Tracciature obbligatorie",
        "Applica le tracciature richieste prima della spedizione o della consegna (Tracciature → Modelli). Se è "
        "spento, le tracciature restano facoltative.",
        default=True,
    ),
    # --- Magazzino ----------------------------------------------------------------------
    Parametro(
        "magazzino.reparti_richieste",
        Tipo.TESTO,
        Gruppo.MAGAZZINO,
        "Reparti con richiesta materiali",
        "Codici dei reparti proposti nella pagina Richiesta materiali, separati da virgola "
        "(in Metodo erano fissi: Pulsanti GK01-PLS ed Elettronica GK01-ETT).",
        default="GK01-PLS, GK01-ETT",
    ),
    Parametro(
        "magazzino.dimensione_massima_file_ddt_mb",
        Tipo.INTERO,
        Gruppo.MAGAZZINO,
        "Dimensione massima file DDT (MB)",
        "I file CSV/TXT/XML dei DDT in ingresso più grandi vengono rifiutati.",
        default=5,
        minimo=1,
    ),
    Parametro(
        "magazzino.xml_tipi_documento",
        Tipo.TESTO,
        Gruppo.MAGAZZINO,
        "Tipi documento XML accettati",
        "Valori di <DocType> importati come DDT in ingresso, separati da virgola (es. 5). "
        "Vuoto = tutti i documenti, come in Metodo.",
        default="",
    ),
    # --- Tracciabilità e qualità --------------------------------------------------------
    Parametro(
        "tracciabilita.dimensione_massima_file_mb",
        Tipo.INTERO,
        Gruppo.TRACCIABILITA,
        "Dimensione massima foto/file (MB)",
        "Foto e documenti allegati agli ordini.",
        default=10,
        minimo=1,
    ),
)


# ------------------------------------------------------------------------------------------ per committente
# Parametri che ogni cliente committente può avere diversi (Clienti committenti → Impostazioni).
# EREDITA: se il committente non ha un valore suo vale quello generale (es. il tracciato della bolla).
# PROPRIO: il valore generale vale solo per il committente predefinito; gli altri devono impostare il loro
#          (es. indirizzi email e casella: ABB non deve mai ricevere le email di DMG).
EREDITA, PROPRIO = "eredita", "proprio"
PER_COMMITTENTE: dict[str, str] = {
    **{f"casella.{c}": PROPRIO for c in ("server", "porta", "ssl", "utente", "password", "cartella")},
    "casella.mittenti_ammessi": PROPRIO,
    "importazione.notifica_errori": EREDITA,
    "importazione.lettura_mail_attiva": EREDITA,
    "importazione.ripristina_stato_su_reimport": EREDITA,
    "importazione.dimensione_massima_allegato_mb": EREDITA,
    "note.notifica_email": EREDITA,
    "email.report_produzione_to": PROPRIO,
    "email.report_produzione_cc": PROPRIO,
    "produzione.prezzo_resa_oraria": EREDITA,
    "produzione.report_settimane": EREDITA,
    # Ordini: le serie Fast ed Express sono di ogni cliente (oggi solo di DMG): non si ereditano.
    "ordini.serie_fast": PROPRIO,
    "ordini.serie_express": PROPRIO,
    "ordini.soglia_pezzi_commesse_grandi": EREDITA,
    "anagrafica.reparto_nuovi_articoli": EREDITA,
    "magazzino.reparti_richieste": EREDITA,
    "magazzino.dimensione_massima_file_ddt_mb": EREDITA,
    "magazzino.xml_tipi_documento": EREDITA,
    "email.magazzino_cliente": PROPRIO,
    "email.magazzino_fornitore": EREDITA,
    "flusso.lavorato_con_mancanze": EREDITA,
    "flusso.consegna_parziale": EREDITA,
    "flusso.tracciature_obbligatorie": EREDITA,
    "email.cliente": PROPRIO,
    "email.file_tecnico": PROPRIO,
    "consegna.tracciato_bolla": EREDITA,
    "consegna.tracciato_file_tecnico_ddt": EREDITA,
    "consegna.codice_fornitore_etichette": PROPRIO,
}
PARAMETRI = tuple(
    replace(p, per_committente=PER_COMMITTENTE[p.chiave]) if p.chiave in PER_COMMITTENTE else p for p in PARAMETRI
)

# Gruppi che si impostano solo per cliente (Clienti committenti → Impostazioni; il predefinito ha i valori
# «generali»): non compaiono in Configurazione. Degli altri gruppi, Configurazione mostra solo i parametri non
# per committente (es. in «Indirizzi email» il mittente e gli indirizzi del Fornitore).
GRUPPI_PER_CLIENTE = {
    Gruppo.PRODUZIONE,
    Gruppo.IMPORTAZIONE,
    Gruppo.CASELLA,
    Gruppo.COMUNICAZIONI,
    Gruppo.CONSEGNA,
    Gruppo.FLUSSO,
    Gruppo.MAGAZZINO,
    Gruppo.ORDINI,
}

REGISTRO: dict[str, Parametro] = {p.chiave: p for p in PARAMETRI}
assert set(PER_COMMITTENTE) <= set(REGISTRO), "PER_COMMITTENTE: chiavi sconosciute"
assert len(REGISTRO) == len(PARAMETRI), "chiavi duplicate nel registro parametri"

# Chiavi della vecchia tabella che NON devono finire nel database.
LEGACY_SEGRETI: dict[str, str] = {
    "EMAIL_SERVER": "EMAIL_HOST / ORDINI_IMAP_HOST",
    "EMAIL_METODO_USER": "EMAIL_HOST_USER",
    "EMAIL_METODO_PASSWORD": "EMAIL_HOST_PASSWORD",
    "EMAIL_ORDINI_USER": "ORDINI_IMAP_USER",
    "EMAIL_ORDINI_PASSWORD": "ORDINI_IMAP_PASSWORD",
    "MAIL_TICKET": "(app Tickets, fuori da Metodo v2)",
    "MAIL_TICKET_PSW": "(app Tickets, fuori da Metodo v2)",
}
# Cursori tecnici della vecchia tabella: sostituiti da tabelle dedicate, non vanno importati.
# ARTICOLO_TRACCIA_* e ITEM_CODE_CAVI: tracciabilità di batterie e cavi eliminata da Metodo v2.
LEGACY_IGNORATI = {
    "ID_EMAIL",
    "IDX_SYNC",
    "ID_MIGRAZIONE",
    "ARTICOLO_TRACCIA_BATTERIE",
    "ARTICOLO_TRACCIA_CAVI",
    "ITEM_CODE_CAVI",
}
LEGACY_PREFISSO_SOGLIE = "SOGLIA_"
