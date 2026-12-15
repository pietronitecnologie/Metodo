"""Ticket da email: lettura della casella IMAP dei ticket (Configurazione → Ticket da email).

Come la casella ordini: sola lettura (nessuna email cancellata né segnata come letta), cursore per data di
arrivo, una lettura alla volta, si parte dai messaggi che arrivano dopo la prima lettura.

- una nuova email apre un ticket: oggetto → titolo, testo → descrizione, allegati salvati nel ticket;
- un'email con «[Ticket #N]» nell'oggetto (la risposta alla conferma) diventa un commento del ticket N;
- il cliente committente si ricava dal mittente: utente di Metodo con quell'email, oppure mittente ammesso
  nella casella ordini di un cliente; altrimenti il cliente predefinito;
- le risposte automatiche (fuori sede, avvisi di mancato recapito) non aprono ticket e non ricevono conferme.
"""

from __future__ import annotations

import contextlib
import email
import email.policy
import email.utils
import html
import logging
import re
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db import connection, transaction
from django.template.loader import render_to_string
from django.utils import timezone

from metodo.configurazione import servizi as config
from metodo.importazione import posta as posta_ordini
from metodo.importazione.models import StatoCasella

from .models import AllegatoTicket, Categoria, EventoTicket, Priorita, Ticket, TipoEvento

logger = logging.getLogger(__name__)

_LOCK_ID = 0x71C4E7  # advisory lock della casella ticket (diverso da quello degli ordini)
MESSAGGI_PER_GIRO = 50
MAX_DESCRIZIONE = 20_000
RE_RIFERIMENTO = re.compile(r"\[\s*ticket\s*#\s*(\d+)\s*\]", re.I)
MITTENTI_AUTOMATICI = ("mailer-daemon", "postmaster", "no-reply", "noreply", "do-not-reply", "donotreply")


@dataclass
class EsitoLettura:
    eseguita: bool
    messaggi: int = 0
    aperti: int = 0
    commenti: int = 0
    motivo: str = ""


# ------------------------------------------------------------------------------------------------ casella
def parametri(modulo: dict[str, Any] | None = None) -> dict[str, Any]:
    """Dati della casella ticket; ``modulo``: valori non ancora salvati (Prova connessione)."""
    m = modulo or {}

    def valore(chiave: str) -> Any:
        nome = f"ticket.{chiave}"
        if nome in m or (chiave == "casella_ssl" and modulo is not None):
            try:
                return config.REGISTRO[nome].converti(m.get(nome))
            except Exception:
                return config.leggi(nome)
        return config.leggi(nome)

    return {
        "HOST": (valore("casella_server") or "").strip(),
        "PORT": valore("casella_porta") or 993,
        "SSL": bool(valore("casella_ssl")),
        "USER": (valore("casella_utente") or "").strip(),
        "PASSWORD": (m.get("ticket.casella_password") or "") or config.leggi("ticket.casella_password") or "",
        "FOLDER": (valore("casella_cartella") or "INBOX").strip(),
        "MITTENTI": valore("casella_mittenti") or [],
    }


def configurata(c: dict[str, Any] | None = None) -> bool:
    c = c or parametri()
    return bool(c["HOST"] and c["USER"] and c["PASSWORD"])


def nome_casella(c: dict[str, Any]) -> str:
    return f"ticket:{c['USER']}@{c['HOST']}/{c['FOLDER']}"


@contextlib.contextmanager
def _lock() -> Any:
    if connection.vendor != "postgresql":
        yield True
        return
    with connection.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(%s)", [_LOCK_ID])
        ottenuto = bool(cur.fetchone()[0])
    try:
        yield ottenuto
    finally:
        if ottenuto:
            with connection.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s)", [_LOCK_ID])


def leggi_casella(*, client_factory: Any = None) -> EsitoLettura:
    c = parametri()
    if not configurata(c):
        return EsitoLettura(False, motivo="casella dei ticket non configurata")
    if not config.leggi("ticket.casella_attiva"):
        return EsitoLettura(False, motivo="lettura automatica disattivata")
    with _lock() as ottenuto:
        if not ottenuto:
            return EsitoLettura(False, motivo="lettura già in corso")
        return _leggi(client_factory or (lambda: posta_ordini._client(c)), c)


def _leggi(client_factory: Any, c: dict[str, Any]) -> EsitoLettura:
    nome = nome_casella(c)
    stato, _ = StatoCasella.objects.get_or_create(casella=nome)
    esito = EsitoLettura(True)
    if stato.letto_fino_al is None:  # i messaggi già nella casella non aprono ticket: si parte da adesso
        stato.letto_fino_al, stato.ultima_lettura_il, stato.ultimo_errore = timezone.now(), timezone.now(), ""
        stato.save()
        esito.motivo = "prima lettura: si parte dai messaggi che arrivano da adesso"
        return esito
    client = client_factory()
    try:
        info = client.select_folder(c["FOLDER"], readonly=True)
        stato.uidvalidity = int(info[b"UIDVALIDITY"])
        max_byte = config.leggi("ticket.dimensione_massima_allegato_mb") * 1024 * 1024
        for arrivo, uid in posta_ordini._nuovi(client, stato.letto_fino_al)[:MESSAGGI_PER_GIRO]:
            if not (arrivo == stato.letto_fino_al and uid == stato.ultimo_uid):
                dati = client.fetch([uid], ["RFC822.SIZE"])[uid]
                if dati[b"RFC822.SIZE"] > max_byte * 4 + 1024 * 1024:
                    _registra_scarto(f"messaggio troppo grande ({dati[b'RFC822.SIZE'] // 1024 // 1024} MB)", None)
                else:
                    corpo = client.fetch([uid], ["BODY.PEEK[]"])[uid][b"BODY[]"]
                    tipo = elabora(corpo, c, max_byte)
                    esito.aperti += tipo == "aperto"
                    esito.commenti += tipo == "commento"
                esito.messaggi += 1
            stato.letto_fino_al, stato.ultimo_uid = arrivo, uid
            stato.save(update_fields=["letto_fino_al", "ultimo_uid", "uidvalidity"])
        stato.ultima_lettura_il, stato.ultimo_errore = timezone.now(), ""
        stato.save()
    except Exception as exc:
        stato.ultimo_errore = f"{timezone.now():%d/%m/%Y %H:%M} {type(exc).__name__}: {exc}"[:2000]
        stato.save(update_fields=["ultimo_errore"])
        raise
    finally:
        with contextlib.suppress(Exception):
            client.logout()
    return esito


# ------------------------------------------------------------------------------------------------ messaggi
def _registra_scarto(motivo: str, msg: Any, livello: str = "") -> None:
    from metodo.registro.servizi import Area, Livello, registra

    mittente = str(msg.get("From", "")) if msg is not None else ""
    oggetto = str(msg.get("Subject", "")) if msg is not None else ""
    registra(
        Area.TICKET,
        livello or Livello.AVVISO,
        f"Email non trasformata in ticket ({motivo}): {oggetto or '(senza oggetto)'}",
        f"Da: {mittente}\nOggetto: {oggetto}",
    )


def automatica(msg: Any) -> bool:
    """Risposte automatiche e avvisi di sistema: non aprono ticket e non ricevono conferme (niente giri infiniti)."""
    if str(msg.get("Auto-Submitted", "no")).strip().lower() not in ("", "no"):
        return True
    if str(msg.get("Precedence", "")).strip().lower() in ("bulk", "junk", "list", "auto_reply"):
        return True
    if msg.get("X-Autoreply") or msg.get("X-Autorespond"):
        return True
    locale = email.utils.parseaddr(str(msg.get("From", "")))[1].split("@")[0].lower()
    return locale in MITTENTI_AUTOMATICI


def testo_del_messaggio(msg: Any) -> str:
    """Il testo dell'email: la parte in testo semplice, altrimenti l'HTML ripulito dai tag."""
    parte = msg.get_body(preferencelist=("plain", "html"))
    if parte is None:
        return ""
    try:
        testo = parte.get_content()
    except (LookupError, UnicodeDecodeError):
        testo = (parte.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
    if parte.get_content_type() == "text/html":
        testo = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", testo)
        testo = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", testo)
        testo = html.unescape(re.sub(r"<[^>]+>", "", testo))
    testo = re.sub(r"\n{3,}", "\n\n", testo.replace("\r\n", "\n")).strip()
    return testo[:MAX_DESCRIZIONE]


def _utente_di(indirizzo: str) -> Any:
    return get_user_model().objects.filter(email__iexact=indirizzo, is_active=True).order_by("pk").first()


def committente_di(indirizzo: str, utente: Any) -> int:
    """Utente di Metodo con un solo cliente → quello; mittente degli ordini di un cliente → quello;
    altrimenti il cliente predefinito."""
    from metodo.committenti import servizi as committenti
    from metodo.committenti.models import Committente, predefinito_id

    if utente is not None:
        propri = list(committenti.accessibili(utente)[:2])
        if len(propri) == 1:
            return propri[0].pk
    for c in Committente.objects.filter(attivo=True, predefinito=False):
        if config.ha_valore_proprio("casella.mittenti_ammessi", c) and indirizzo in {
            m.strip().lower() for m in (config.leggi("casella.mittenti_ammessi", c) or [])
        }:
            return c.pk
    return predefinito_id()


def _ammesso(indirizzo: str, utente: Any, c: dict[str, Any]) -> bool:
    ammessi = {m.strip().lower() for m in c.get("MITTENTI") or []}
    return not ammessi or indirizzo in ammessi or utente is not None


def elabora(raw: bytes, c: dict[str, Any], max_byte: int) -> str:
    """Un messaggio della casella → "aperto" | "commento" | "scartato" | "duplicato"."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    nome_mittente, indirizzo = email.utils.parseaddr(str(msg.get("From", "")))
    indirizzo = indirizzo.strip().lower()
    oggetto = re.sub(r"\s+", " ", str(msg.get("Subject", "") or "")).strip()
    message_id = str(msg.get("Message-ID", "") or "").strip()[:500]
    if not indirizzo:
        _registra_scarto("mittente mancante", msg)
        return "scartato"
    if indirizzo == c["USER"].strip().lower():
        _registra_scarto("inviata dalla casella stessa", msg)
        return "scartato"
    if message_id and (
        Ticket.objects.filter(message_id=message_id).exists()
        or EventoTicket.objects.filter(message_id=message_id).exists()
    ):
        return "duplicato"
    utente = _utente_di(indirizzo)
    if not _ammesso(indirizzo, utente, c):
        _registra_scarto(f"mittente non ammesso: {indirizzo}", msg)
        return "scartato"
    automatico = automatica(msg)
    testo = testo_del_messaggio(msg)
    riferimento = RE_RIFERIMENTO.search(oggetto)
    ticket = Ticket.objects.filter(pk=int(riferimento.group(1))).first() if riferimento else None
    if ticket is not None:
        return _commento(ticket, msg, testo, indirizzo, nome_mittente, utente, message_id, max_byte)
    if automatico:
        _registra_scarto("risposta automatica", msg)
        return "scartato"
    return _apri(msg, oggetto, testo, indirizzo, nome_mittente, utente, message_id, max_byte, c)


def _allegati(msg: Any, ticket: Ticket, evento: EventoTicket | None, max_byte: int) -> list[str]:
    """Salva gli allegati; restituisce le note su quelli scartati."""
    scartati = []
    for parte in msg.iter_attachments():
        nome = (parte.get_filename() or "").strip()
        if not nome:
            continue
        contenuto = parte.get_payload(decode=True) or b""
        if len(contenuto) > max_byte:
            scartati.append(f"{nome} non salvato: più grande di {max_byte // 1024 // 1024} MB")
            continue
        a = AllegatoTicket(
            ticket=ticket,
            evento=evento,
            nome=nome[:255],
            tipo=parte.get_content_type()[:100],
            dimensione=len(contenuto),
        )
        a.file.save(nome, ContentFile(contenuto), save=False)
        a.save()
    return scartati


def _firma(nome: str, indirizzo: str) -> str:
    return f"{nome} <{indirizzo}>" if nome else indirizzo


def _apri(
    msg: Any,
    oggetto: str,
    testo: str,
    indirizzo: str,
    nome_mittente: str,
    utente: Any,
    message_id: str,
    max_byte: int,
    c: dict[str, Any],
) -> str:
    with transaction.atomic():
        t = Ticket.objects.create(
            titolo=(oggetto or f"Email da {indirizzo}")[:200],
            descrizione=testo,
            categoria=Categoria.ALTRO,
            priorita=Priorita.NORMALE,
            committente_id=committente_di(indirizzo, utente),
            aperto_da=utente,
            email_mittente=indirizzo,
            message_id=message_id,
        )
        apertura = EventoTicket.objects.create(
            ticket=t,
            tipo=TipoEvento.APERTURA,
            autore=utente,
            momento=t.aperto_il,
            testo=f"Aperto per email da {_firma(nome_mittente, indirizzo)}",
            message_id=message_id,
        )
        scartati = _allegati(msg, t, apertura, max_byte)
        if scartati:
            EventoTicket.objects.create(ticket=t, tipo=TipoEvento.COMMENTO, testo="\n".join(scartati))
        _avvisi_apertura(t, msg, c)
    return "aperto"


def _commento(
    ticket: Ticket,
    msg: Any,
    testo: str,
    indirizzo: str,
    nome_mittente: str,
    utente: Any,
    message_id: str,
    max_byte: int,
) -> str:
    with transaction.atomic():
        evento = EventoTicket.objects.create(
            ticket=ticket,
            tipo=TipoEvento.COMMENTO,
            autore=utente,
            testo=f"Email da {_firma(nome_mittente, indirizzo)}:\n\n{testo or '(nessun testo)'}",
            message_id=message_id,
        )
        scartati = _allegati(msg, ticket, evento, max_byte)
        if scartati:
            evento.testo += "\n\n" + "\n".join(scartati)
            evento.save(update_fields=["testo"])
    return "commento"


def oggetto_ticket(t: Ticket) -> str:
    return f"[Ticket #{t.pk}] {t.titolo}"


def _avvisi_apertura(t: Ticket, msg: Any, c: dict[str, Any]) -> None:
    from metodo.comunicazioni import email as posta_uscita

    mittente = config.leggi("email.mittente") or settings.DEFAULT_FROM_EMAIL
    casella = c["USER"] if "@" in c["USER"] else ""
    contesto = {"t": t, "url": settings.SITE_URL + t.get_absolute_url(), "casella": casella}
    if config.leggi("ticket.conferma_mittente") and not automatica(msg):
        posta_uscita.accoda(
            oggetto=oggetto_ticket(t),
            corpo_testo=render_to_string("ticket/email_conferma.txt", contesto),
            mittente=mittente,
            destinatari=[t.email_mittente],
            rispondi_a=[casella] if casella else [],
            riferimento=f"ticket:{t.pk}",
        )
    if destinatari := config.leggi("ticket.notifica_nuovi"):
        posta_uscita.accoda(
            oggetto=f"[Metodo] Nuovo ticket #{t.pk} da {t.email_mittente}: {t.titolo}",
            corpo_testo=render_to_string("ticket/email_nuovo.txt", contesto),
            mittente=mittente,
            destinatari=destinatari,
            riferimento=f"ticket:{t.pk}",
        )
