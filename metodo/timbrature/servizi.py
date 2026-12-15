"""Timbrature: codici personali, postazioni, timbratura alla postazione, correzioni, presenze e costi per reparto."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from metodo.core.models import Reparto
from metodo.core.permessi import F, ha_permesso
from metodo.ordini.servizi import OperazioneNonConsentita

from . import calcolo
from .models import (
    Causale,
    Giustificativo,
    Identificativo,
    Lavoratore,
    ModalitaPostazione,
    OrigineTimbratura,
    Postazione,
    Timbratura,
    TipoIdentificativo,
    TipoTimbratura,
)

T = TipoTimbratura
TENTATIVI_MASSIMI = 5  # codici sbagliati di fila prima del blocco della postazione
BLOCCO_SECONDI = 60
DOPPIA_SECONDI = 60  # stessa timbratura ripetuta entro un minuto: ignorata (doppio tocco)
# Postazioni rapide (fila a inizio e fine turno): più tolleranza sui codici sbagliati, blocco più breve, e un
# codice ripetuto a breve distanza non diventa l'azione opposta (entrata e subito uscita per un doppio passaggio).
TENTATIVI_RAPIDA = 10
BLOCCO_RAPIDA_SECONDI = 20
RIPETIZIONE_MASSIMA_SECONDI = 3600  # limite del tempo «seconda lettura ignorata» della postazione


def _richiedi(utente: Any, codice: str) -> None:
    if not ha_permesso(utente, codice):
        raise OperazioneNonConsentita("Non hai i permessi per questa operazione.")


# ---------------------------------------------------------------------------------------- codici personali
def impronta(codice: str) -> str:
    chiave = (settings.SECRET_KEY + ":timbrature").encode()
    return hmac.new(chiave, codice.strip().encode(), hashlib.sha256).hexdigest()


def _salva_codice(lavoratore: Lavoratore, codice: str) -> None:
    from metodo.configurazione.segreti import cifra

    codice = codice.strip()
    lavoratore.codice_impronta, lavoratore.codice_impostato_il = impronta(codice), timezone.now()
    lavoratore.codice_cifrato = cifra(codice)
    try:
        with transaction.atomic():
            lavoratore.save(update_fields=["codice_impronta", "codice_cifrato", "codice_impostato_il", "aggiornato_il"])
    except IntegrityError as exc:
        raise OperazioneNonConsentita("Questo codice è già di un altro lavoratore: scegline un altro.") from exc


def codice_in_chiaro(lavoratore: Lavoratore) -> str | None:
    """Codice personale leggibile; None se non c'è o è stato impostato prima che se ne conservasse la copia
    cifrata (o la chiave è cambiata): in quel caso va generato o reimpostato."""
    from metodo.configurazione.segreti import decifra

    if not lavoratore.codice_impronta or not lavoratore.codice_cifrato:
        return None
    codice = decifra(lavoratore.codice_cifrato)
    return codice if codice and impronta(codice) == lavoratore.codice_impronta else None


def genera_codice(utente: Any, lavoratore_id: int) -> str:
    """Nuovo codice casuale di 6 cifre: il vecchio smette di funzionare."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    lav = Lavoratore.objects.get(pk=lavoratore_id)
    for _ in range(50):
        codice = f"{secrets.randbelow(900000) + 100000}"
        if not Lavoratore.objects.filter(codice_impronta=impronta(codice)).exists():
            _salva_codice(lav, codice)
            return codice
    raise OperazioneNonConsentita("Impossibile generare un codice libero: riprova.")  # pragma: no cover


def imposta_codice(utente: Any, lavoratore_id: int, codice: str) -> None:
    """Codice scelto (es. il numero del badge): da 4 a 10 cifre, diverso da quello degli altri."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    codice = (codice or "").strip()
    if not (codice.isdigit() and 4 <= len(codice) <= 10):
        raise OperazioneNonConsentita("Il codice deve avere da 4 a 10 cifre.")
    if Identificativo.objects.filter(valore=normalizza(codice)).exists():
        raise OperazioneNonConsentita("Questo numero è già un badge o una tessera: scegline un altro.")
    _salva_codice(Lavoratore.objects.get(pk=lavoratore_id), codice)


def normalizza(valore: str) -> str:
    """Valore letto da un lettore: senza spazi e separatori «:», in maiuscolo (gli UID NFC arrivano in modi diversi)."""
    return "".join(c for c in (valore or "") if not c.isspace() and c != ":").upper()[:64]


# ------------------------------------------------------------------------------- Metodo v3: committenti
def reparti_del(committente_id: int | None) -> QuerySet[Reparto]:
    """Aree (reparti attivi) di un cliente committente: i suoi e quelli di tutti (senza committenti)."""
    qs = Reparto.objects.filter(attivo=True)
    if committente_id is not None:
        qs = qs.filter(Q(committenti__isnull=True) | Q(committenti=committente_id))
    return qs.distinct().order_by("nome")


def _reparto_del(reparto_id: Any, committente_id: int | None) -> Reparto | None:
    """Il reparto, solo se è un'area del committente (altrimenti errore); None se non indicato."""
    if not reparto_id:
        return None
    rep = Reparto.objects.filter(pk=reparto_id).first()
    if rep is None or (committente_id is not None and not reparti_del(committente_id).filter(pk=rep.pk).exists()):
        if rep is not None and not rep.attivo:
            return rep  # reparto disattivato già usato: lo storico resta valido
        raise OperazioneNonConsentita("Il reparto non è tra le aree di questo cliente committente.")
    return rep


def limita(qs: QuerySet[Any], committenti: Sequence[int] | None, campo: str = "committente") -> QuerySet[Any]:
    """``committenti``: id dei committenti da mostrare (da ``committenti.servizi.ids``); None = nessun filtro."""
    return qs if committenti is None else qs.filter(**{f"{campo}__in": list(committenti)})


def lavoratore_da_codice(codice: str, committente_id: int | None = None) -> Lavoratore | None:
    """Dal codice personale digitato o dal valore di un badge / tessera letto da un lettore o dalla fotocamera.

    Con ``committente_id`` (quello della postazione) si riconoscono solo i lavoratori di quel cliente."""
    codice = (codice or "").strip()
    if not codice:
        return None
    filtro = {} if committente_id is None else {"committente_id": committente_id}
    if codice.isdigit():
        lav = (
            Lavoratore.objects.filter(codice_impronta=impronta(codice), attivo=True, **filtro)
            .select_related("reparto")
            .first()
        )
        if lav is not None:
            return lav
    filtro = {} if committente_id is None else {"lavoratore__committente_id": committente_id}
    ident = (
        Identificativo.objects.filter(valore=normalizza(codice), attivo=True, lavoratore__attivo=True, **filtro)
        .select_related("lavoratore__reparto")
        .first()
    )
    if ident is None:
        return None
    Identificativo.objects.filter(pk=ident.pk).update(ultimo_uso=timezone.now())
    return ident.lavoratore


_ALFABETO_BADGE = "ACDEFGHJKLMNPQRTUVWXY3479"  # senza caratteri che si confondono (0/O, 1/I, 5/S, 8/B…)


def aggiungi_identificativo(
    utente: Any, lavoratore_id: int, tipo: str, valore: str, descrizione: str = ""
) -> Identificativo:
    """Associa un badge o una tessera già esistenti (es. passando la tessera NFC sul lettore)."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    if tipo not in TipoIdentificativo.values:
        raise OperazioneNonConsentita("Tipo non valido.")
    v = normalizza(valore)
    if not 4 <= len(v) <= 64:
        raise OperazioneNonConsentita("Il codice letto deve avere da 4 a 64 caratteri: riprova la lettura.")
    altro = Identificativo.objects.filter(valore=v).select_related("lavoratore").first()
    if altro is not None:
        raise OperazioneNonConsentita(f"Questo {altro.get_tipo_display().lower()} è già di {altro.lavoratore}.")
    if v.isdigit() and Lavoratore.objects.filter(codice_impronta=impronta(v)).exists():
        raise OperazioneNonConsentita("Questo valore coincide con il codice personale di un lavoratore.")
    return Identificativo.objects.create(
        lavoratore=Lavoratore.objects.get(pk=lavoratore_id), tipo=tipo, valore=v, descrizione=(descrizione or "")[:60]
    )


def genera_badge(utente: Any, lavoratore_id: int) -> Identificativo:
    """Nuovo badge da stampare (codice a barre e QR con lo stesso valore, es. DM7KQ3XWA)."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    for _ in range(50):
        v = "DM" + "".join(secrets.choice(_ALFABETO_BADGE) for _ in range(8))
        if not Identificativo.objects.filter(valore=v).exists():
            return Identificativo.objects.create(
                lavoratore=Lavoratore.objects.get(pk=lavoratore_id),
                tipo=TipoIdentificativo.BADGE,
                valore=v,
                descrizione="badge stampato",
            )
    raise OperazioneNonConsentita("Impossibile generare un badge: riprova.")  # pragma: no cover


def disattiva_identificativo(utente: Any, identificativo_id: int, attivo: bool = False) -> Identificativo:
    """Badge perso o tessera restituita: non identifica più nessuno (riattivabile)."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    i = Identificativo.objects.get(pk=identificativo_id)
    i.attivo = attivo
    i.save(update_fields=["attivo"])
    return i


def elimina_identificativo(utente: Any, identificativo_id: int) -> str:
    """Toglie l'associazione di un badge o di una tessera: il codice torna libero (si può associare ad altri)."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    i = Identificativo.objects.get(pk=identificativo_id)
    descrizione = f"{i.get_tipo_display()} {i.valore}"
    i.delete()
    return descrizione


# ----------------------------------------------------------------------------------------------- anagrafiche
def salva_lavoratore(utente: Any, lavoratore_id: int | None, dati: dict[str, Any]) -> Lavoratore:
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    lav = Lavoratore.objects.get(pk=lavoratore_id) if lavoratore_id else Lavoratore()
    nome, cognome, matricola = (str(dati.get(k, "")).strip() for k in ("nome", "cognome", "matricola"))
    if not (nome and cognome and matricola):
        raise OperazioneNonConsentita("Nome, cognome e matricola sono obbligatori.")
    if str(dati.get("committente") or "").isdigit():
        lav.committente_id = int(dati["committente"])
    elif lav.committente_id is None:
        from metodo.committenti.models import predefinito_id

        lav.committente_id = predefinito_id()
    if (
        Lavoratore.objects.filter(committente_id=lav.committente_id, matricola__iexact=matricola)
        .exclude(pk=lav.pk)
        .exists()
    ):
        raise OperazioneNonConsentita(f"La matricola {matricola} è già di un altro lavoratore.")
    lav.nome, lav.cognome, lav.matricola = nome[:60], cognome[:60], matricola[:30]
    lav.reparto = _reparto_del(dati.get("reparto"), lav.committente_id)
    lav.note = (dati.get("note") or "").strip()[:200]
    lav.attivo = bool(dati.get("attivo", True))
    if str(dati.get("ore_giornaliere") or "").strip():
        from metodo.core.esporta import leggi_ore

        try:
            lav.ore_giornaliere = leggi_ore(dati["ore_giornaliere"])
        except ValueError as exc:
            raise OperazioneNonConsentita("Ore giornaliere non valide (es. 8:00 o 7:30).") from exc
        if not Decimal(0) < lav.ore_giornaliere <= 24:
            raise OperazioneNonConsentita("Le ore giornaliere devono essere tra 0 e 24.")
    if "costo_orario" in dati and ha_permesso(utente, F.TIMBRATURE_COSTI):
        testo = str(dati.get("costo_orario") or "").strip().replace(",", ".")
        try:
            lav.costo_orario = Decimal(testo) if testo else None
        except ArithmeticError as exc:
            raise OperazioneNonConsentita("Costo orario non valido.") from exc
        if lav.costo_orario is not None and lav.costo_orario < 0:
            raise OperazioneNonConsentita("Il costo orario non può essere negativo.")
    lav.save()
    return lav


def salva_postazione(
    utente: Any,
    postazione_id: int | None,
    nome: str,
    reparto_id: Any,
    attiva: bool,
    metodi: dict[str, bool] | None = None,
    modalita: str | None = None,
    committente_id: int | None = None,
    area_automatica: bool | None = None,
    ripetizione_secondi: Any = None,
) -> Postazione:
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    p = Postazione.objects.get(pk=postazione_id) if postazione_id else Postazione(token=secrets.token_urlsafe(24))
    nome = (nome or "").strip()[:60]
    if not nome:
        raise OperazioneNonConsentita("Indica il nome della postazione.")
    p.nome, p.attiva = nome, attiva
    if committente_id is not None:
        p.committente_id = committente_id
    elif p.committente_id is None:
        from metodo.committenti.models import predefinito_id

        p.committente_id = predefinito_id()
    # Il nome è unico per cliente: ogni cliente può avere la sua «Ingresso».
    if Postazione.objects.filter(committente_id=p.committente_id, nome__iexact=nome).exclude(pk=p.pk).exists():
        raise OperazioneNonConsentita(f"Questo cliente ha già una postazione «{nome}».")
    p.reparto = _reparto_del(reparto_id, p.committente_id)
    if metodi is not None:
        p.usa_tastierino = metodi.get("tastierino", False)
        p.usa_lettori = metodi.get("lettori", False)
        p.usa_fotocamera = metodi.get("fotocamera", False)
        if not (p.usa_tastierino or p.usa_lettori or p.usa_fotocamera):
            raise OperazioneNonConsentita("Attiva almeno un modo per identificarsi alla postazione.")
    if modalita is not None:
        if modalita not in ModalitaPostazione.values:
            raise OperazioneNonConsentita("Modalità non valida.")
        if modalita != ModalitaPostazione.SCELTA and p.reparto_id:
            raise OperazioneNonConsentita("Le modalità rapide sono solo per le postazioni di ingresso e uscita.")
        p.modalita = modalita
    elif p.reparto_id:
        p.modalita = ModalitaPostazione.SCELTA
    if area_automatica is not None:
        p.area_automatica = area_automatica
    if ripetizione_secondi not in (None, ""):
        try:
            secondi = int(str(ripetizione_secondi).strip())
        except ValueError:
            raise OperazioneNonConsentita("Indica i secondi come numero intero.") from None
        if not 0 <= secondi <= RIPETIZIONE_MASSIMA_SECONDI:
            raise OperazioneNonConsentita(f"I secondi vanno da 0 a {RIPETIZIONE_MASSIMA_SECONDI}.")
        p.ripetizione_secondi = secondi
    if p.reparto_id:
        p.area_automatica = False  # vale solo per l'ingresso e uscita
    elif p.area_automatica and p.modalita == ModalitaPostazione.SCELTA:
        p.modalita = ModalitaPostazione.RAPIDA  # timbratura veloce: la prima lettura entra, la seconda esce
    p.save()
    return p


def elimina_postazione(utente: Any, postazione_id: int) -> str:
    """Cancella la postazione: il suo link smette di funzionare. Le timbrature fatte lì restano (senza
    postazione: nel cartellino e nell'elenco risultano comunque, con ora, lavoratore e reparto)."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    p = Postazione.objects.get(pk=postazione_id)
    nome = p.nome
    p.delete()
    return nome


def rigenera_link(utente: Any, postazione_id: int) -> Postazione:
    """Nuovo link segreto: il vecchio smette di funzionare (es. PC dismesso o link finito nelle mani sbagliate)."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    p = Postazione.objects.get(pk=postazione_id)
    p.token = secrets.token_urlsafe(24)
    p.save(update_fields=["token", "aggiornato_il"])
    return p


# ------------------------------------------------------------------------------------------ stato e azioni
def _eventi(lavoratore_id: int, dal: dt.datetime, al: dt.datetime) -> list[calcolo.Evento]:
    return [
        calcolo.Evento(m, t, r)
        for m, t, r in Timbratura.objects.filter(
            lavoratore_id=lavoratore_id, annullata_il__isnull=True, momento__gte=dal, momento__lte=al
        ).values_list("momento", "tipo", "reparto_id")
    ]


def _giorno(m: dt.datetime) -> dt.date:
    return timezone.localtime(m).date()


def stato(lavoratore: Lavoratore, adesso: dt.datetime | None = None) -> calcolo.Stato:
    adesso = adesso or timezone.now()
    eventi = _eventi(lavoratore.pk, adesso - dt.timedelta(days=2), adesso)
    return calcolo.calcola(eventi, adesso, _giorno)[1]


def esiste_ingresso(committente_id: int | None = None) -> bool:
    qs = Postazione.objects.filter(reparto__isnull=True, attiva=True)
    return (qs if committente_id is None else qs.filter(committente_id=committente_id)).exists()


def _reparti_attivi(committente_id: int | None = None) -> list[Reparto]:
    return list(reparti_del(committente_id))


def tipo_e_reparto(postazione: Postazione, tipo: str) -> tuple[str, int | None]:
    """«IRP:5» (scelta del reparto alla postazione di ingresso) -> ("IRP", 5); «IRP» -> reparto della postazione."""
    base, _, rid = tipo.partition(":")
    if rid:
        return base, int(rid) if rid.isdigit() else -1
    return base, postazione.reparto_id if base in (T.INIZIO_REPARTO, T.FINE_REPARTO) else None


def azioni(postazione: Postazione, s: calcolo.Stato) -> list[str]:
    """Timbrature possibili adesso, in ordine (la prima è quella proposta)."""
    if s.in_mensa:
        return [T.FINE_MENSA]
    if s.in_pausa:
        return [T.FINE_PAUSA]
    if postazione.is_ingresso:
        # Dall'ingresso si può anche andare (o passare) in qualsiasi reparto: «IRP:<id del reparto>».
        reparti = [r for r in _reparti_attivi(postazione.committente_id) if r.pk != s.reparto_id]
        if not s.presente:
            return [T.ENTRATA, *(f"{T.INIZIO_REPARTO}:{r.pk}" for r in reparti)]
        lista = [T.USCITA, T.INIZIO_MENSA, T.INIZIO_PAUSA]
        if s.reparto_id:
            lista.append(f"{T.FINE_REPARTO}:{s.reparto_id}")
        return [*lista, *(f"{T.INIZIO_REPARTO}:{r.pk}" for r in reparti)]
    # Postazione di un'area (reparto):
    # - chi non è dentro entra e inizia il lavoro qui, in automatico (l'entrata si registra da sola);
    # - chi è dentro ma in un'altra area (o in nessuna) cambia reparto: inizia il lavoro qui, in automatico;
    # - chi è già al lavoro in quest'area sceglie: mensa, pausa o uscita.
    if not s.presente or s.reparto_id != postazione.reparto_id:
        return [T.INIZIO_REPARTO]
    return [T.INIZIO_MENSA, T.INIZIO_PAUSA, T.USCITA]


def descrivi_stato(s: calcolo.Stato) -> str:
    if not s.presente:
        return "Non presente"
    if s.in_mensa:
        return "In mensa"
    if s.in_pausa:
        return "In pausa"
    if s.reparto_id:
        r = Reparto.objects.filter(pk=s.reparto_id).first()
        return f"Al lavoro in {r.nome}" if r else "Al lavoro"
    return "Presente (nessun reparto)"


# --------------------------------------------------------------------------------------------- alla postazione
def _chiave_blocco(postazione: Postazione) -> str:
    return f"timbrature:errori:{postazione.pk}"


def _limiti(postazione: Postazione) -> tuple[int, int]:
    return (TENTATIVI_RAPIDA, BLOCCO_RAPIDA_SECONDI) if postazione.is_rapida else (TENTATIVI_MASSIMI, BLOCCO_SECONDI)


def _controlla_blocco(postazione: Postazione) -> None:
    tentativi, secondi = _limiti(postazione)
    if (cache.get(_chiave_blocco(postazione)) or 0) >= tentativi:
        attesa = "un minuto" if secondi >= 60 else f"{secondi} secondi"
        raise OperazioneNonConsentita(f"Troppi codici sbagliati: attendi {attesa} e riprova.")


def _riconosci(postazione: Postazione, codice: str) -> Lavoratore:
    _controlla_blocco(postazione)
    lav = lavoratore_da_codice(codice, postazione.committente_id)
    if lav is None:
        chiave, secondi = _chiave_blocco(postazione), _limiti(postazione)[1]
        cache.add(chiave, 0, secondi)
        try:
            cache.incr(chiave)
        except ValueError:  # pragma: no cover - chiave scaduta nel frattempo
            cache.set(chiave, 1, secondi)
        raise OperazioneNonConsentita("Codice non riconosciuto.")
    cache.delete(_chiave_blocco(postazione))
    return lav


COOKIE_POSTAZIONE = "dm_postazione"
SALE_COOKIE = "dumetodo.timbrature.postazione"  # invariato: i PC già associati restano associati
DURATA_COOKIE = 10 * 365 * 24 * 3600  # il PC resta associato finché non lo si scollega


def postazione_del_pc(request: Any) -> Postazione | None:
    """Postazione a cui è associato questo PC (cookie firmato con il token), se ancora valida."""
    token = request.get_signed_cookie(COOKIE_POSTAZIONE, default=None, salt=SALE_COOKIE)
    if not token:
        return None
    return Postazione.objects.filter(token=token, attiva=True).select_related("reparto").first()


def associa_pc(response: Any, request: Any, postazione: Postazione) -> None:
    response.set_signed_cookie(
        COOKIE_POSTAZIONE,
        postazione.token,
        salt=SALE_COOKIE,
        max_age=DURATA_COOKIE,
        httponly=True,
        samesite="Lax",
        secure=request.is_secure(),
    )


def scollega_pc(response: Any) -> None:
    response.delete_cookie(COOKIE_POSTAZIONE, samesite="Lax")


def postazione_da_token(token: str) -> Postazione | None:
    p = Postazione.objects.filter(token=token, attiva=True).select_related("reparto").first()
    if p is not None and (p.ultimo_contatto is None or timezone.now() - p.ultimo_contatto > dt.timedelta(minutes=1)):
        Postazione.objects.filter(pk=p.pk).update(ultimo_contatto=timezone.now())
    return p


def messaggio_timbratura(t: Timbratura) -> str:
    ora = timezone.localtime(t.momento)
    cosa = etichetta_timbratura(t)
    return f"{saluto(t)} {t.lavoratore.nome}: {cosa[:1].lower()}{cosa[1:]} alle {ora:%H:%M}."


def identifica(postazione: Postazione, codice: str) -> dict[str, Any]:
    lav = _riconosci(postazione, codice)
    s = stato(lav)
    possibili = azioni(postazione, s)
    if not postazione.is_ingresso and len(possibili) == 1:
        # Postazione di un'area: una sola timbratura possibile (entrata e inizio lavoro qui, cambio di reparto,
        # rientro da mensa o pausa) si registra subito, senza chiedere.
        t = timbra(postazione, codice, possibili[0])
        if t.tipo == T.INIZIO_REPARTO and not s.presente:
            messaggio = f"{saluto(t)} {lav.nome}: entrata e inizio lavoro – {t.reparto.nome} alle " + (
                f"{timezone.localtime(t.momento):%H:%M}."
            )
        else:
            messaggio = messaggio_timbratura(t)
        return {"nome": f"{lav.nome} {lav.cognome}", "registrata": True, "messaggio": messaggio, "azioni": []}
    messaggio = "" if possibili else "Nessuna timbratura possibile adesso."
    return {
        "nome": f"{lav.nome} {lav.cognome}",
        "stato": descrivi_stato(s),
        "azioni": [{"tipo": t, "etichetta": _etichetta(t, postazione, s.presente)} for t in possibili],
        "messaggio": messaggio,
    }


def _etichetta(tipo: str, postazione: Postazione, presente: bool = True) -> str:
    base, reparto_id = tipo_e_reparto(postazione, tipo)
    reparto = (
        postazione.reparto if reparto_id == postazione.reparto_id else Reparto.objects.filter(pk=reparto_id).first()
    )
    if base == T.INIZIO_REPARTO and reparto:
        return f"{'Inizio lavoro' if presente else 'Entrata e inizio lavoro'} – {reparto.nome}"
    if base == T.FINE_REPARTO and reparto:
        return f"Fine lavoro – {reparto.nome}"
    return T(base).label


def etichetta_timbratura(t: Timbratura) -> str:
    if t.tipo == T.INIZIO_REPARTO and t.reparto:
        return f"Inizio lavoro – {t.reparto.nome}"
    if t.tipo == T.FINE_REPARTO and t.reparto:
        return f"Fine lavoro – {t.reparto.nome}"
    return T(t.tipo).label


@transaction.atomic
def timbra(postazione: Postazione, codice: str, tipo: str, adesso: dt.datetime | None = None) -> Timbratura:
    lav = _riconosci(postazione, codice)
    Lavoratore.objects.select_for_update().filter(pk=lav.pk).first()  # una timbratura per volta per lavoratore
    adesso = adesso or timezone.now()
    attuale = stato(lav, adesso)
    if tipo not in azioni(postazione, attuale):
        raise OperazioneNonConsentita("Questa timbratura non è possibile adesso: ripeti il codice.")
    base, reparto_id = tipo_e_reparto(postazione, tipo)
    # Stessa timbratura (anche nello stesso reparto) ripetuta entro un minuto: doppio tocco, non si registra.
    if Timbratura.objects.filter(
        lavoratore=lav,
        tipo=base,
        reparto_id=reparto_id,
        annullata_il__isnull=True,
        momento__gte=adesso - dt.timedelta(seconds=DOPPIA_SECONDI),
    ).exists():
        raise OperazioneNonConsentita("Timbratura già registrata.")
    if base == T.INIZIO_REPARTO and not attuale.presente:
        # Chi inizia in un reparto senza aver timbrato l'entrata (stabilimento senza postazione di ingresso,
        # oppure reparto scelto all'ingresso) entra anche in azienda.
        Timbratura.objects.create(
            lavoratore=lav, tipo=T.ENTRATA, momento=adesso, postazione=postazione, nota="entrata automatica"
        )
    return Timbratura.objects.create(
        lavoratore=lav, tipo=base, momento=adesso, postazione=postazione, reparto_id=reparto_id
    )


def _azione_rapida(postazione: Postazione, s: calcolo.Stato) -> str | None:
    """Timbratura registrata dalla postazione rapida, oppure None se adesso non c'è niente da timbrare qui."""
    if postazione.modalita == ModalitaPostazione.SOLO_USCITA:
        return T.USCITA if s.presente else None
    if s.in_mensa:
        return T.FINE_MENSA
    if s.in_pausa:
        return T.FINE_PAUSA
    if postazione.modalita == ModalitaPostazione.SOLO_ENTRATA:
        return None if s.presente else T.ENTRATA
    return T.USCITA if s.presente else T.ENTRATA


def _area_automatica(postazione: Postazione, lav: Lavoratore) -> Reparto | None:
    """Area in cui inizia il lavoro all'entrata: il reparto abituale del lavoratore, se la postazione ha l'area
    automatica e il reparto è attivo e tra le aree del suo cliente; altrimenti None (solo entrata)."""
    if not postazione.area_automatica or lav.reparto_id is None:
        return None
    return reparti_del(lav.committente_id).filter(pk=lav.reparto_id).first()


def saluto(t: Timbratura) -> str:
    ora = timezone.localtime(t.momento)
    if t.tipo == T.USCITA:
        return "Arrivederci"
    return "Buongiorno" if ora.hour < 13 else "Buonasera" if ora.hour >= 18 else "Buon pomeriggio"


@transaction.atomic
def timbra_rapida(postazione: Postazione, codice: str, adesso: dt.datetime | None = None) -> dict[str, Any]:
    """Postazione rapida: il codice basta, la timbratura si registra subito (una richiesta sola, poche query).

    Restituisce ``esito`` = «fatta» (nuova timbratura) o «ripetuta» (stesso lavoratore passato di nuovo da poco:
    non si registra niente e si mostra la timbratura di prima). Gli errori sono ``OperazioneNonConsentita``.
    """
    if not postazione.is_rapida:
        raise OperazioneNonConsentita("Questa postazione non è in modalità rapida.")
    lav = _riconosci(postazione, codice)
    Lavoratore.objects.select_for_update().filter(pk=lav.pk).first()  # una timbratura per volta per lavoratore
    adesso = adesso or timezone.now()
    nome = f"{lav.nome} {lav.cognome}"
    ultima = (
        Timbratura.objects.filter(lavoratore=lav, annullata_il__isnull=True, momento__lte=adesso)
        .select_related("reparto")
        .order_by("-momento", "-id")
        .first()
    )
    if ultima is not None and (adesso - ultima.momento).total_seconds() < postazione.ripetizione_secondi:
        ora = timezone.localtime(ultima.momento)
        cosa = etichetta_timbratura(ultima)
        return {
            "esito": "ripetuta",
            "nome": nome,
            "tipo": ultima.tipo,
            "etichetta": cosa,
            "ora": f"{ora:%H:%M}",
            "messaggio": f"{nome}: {cosa[:1].lower()}{cosa[1:]} già registrata alle {ora:%H:%M}.",
        }
    tipo = _azione_rapida(postazione, stato(lav, adesso))
    if tipo is None:
        if postazione.modalita == ModalitaPostazione.SOLO_USCITA:
            quale = "uscire: non risulti entrato"
        else:
            quale = "entrare: risulti già dentro"
        raise OperazioneNonConsentita(f"{nome}: qui non puoi {quale}. Usa l'altra postazione o avvisa l'ufficio.")
    t = Timbratura.objects.create(lavoratore=lav, tipo=tipo, momento=adesso, postazione=postazione)
    ora = timezone.localtime(t.momento)
    cosa = etichetta_timbratura(t)
    area = _area_automatica(postazione, lav) if tipo == T.ENTRATA else None
    if area is not None:
        # Un secondo dopo l'entrata, così l'ordine resta certo: entrata, poi inizio lavoro nell'area.
        Timbratura.objects.create(
            lavoratore=lav,
            tipo=T.INIZIO_REPARTO,
            reparto=area,
            momento=adesso + dt.timedelta(seconds=1),
            postazione=postazione,
        )
        cosa = f"Entrata e inizio lavoro – {area.nome}"
    return {
        "esito": "fatta",
        "nome": nome,
        "tipo": tipo,
        "etichetta": cosa,
        "ora": f"{ora:%H:%M}",
        "messaggio": f"{saluto(t)} {lav.nome}: {cosa[:1].lower()}{cosa[1:]} alle {ora:%H:%M}.",
    }


# ------------------------------------------------------------------------------- modalità locale (senza rete)
# Il client della postazione conserva un elenco dei lavoratori per riconoscerli anche senza rete: per ogni
# lavoratore l'impronta (SHA-256 con un «sale» della postazione) del codice personale e dei badge attivi, mai i
# codici. Le letture fatte senza rete restano nel database locale del client e arrivano qui al ritorno della rete.
GIORNI_OFFLINE = 30  # letture più vecchie di così non si registrano (orologio del PC sbagliato o dati vecchi)


def sale_offline(postazione: Postazione) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f"offline:{postazione.token}".encode(), hashlib.sha256).hexdigest()[
        :32
    ]


def impronta_offline(sale: str, codice: str) -> str:
    return hashlib.sha256(f"{sale}:{codice}".encode()).hexdigest()


def dati_offline(postazione: Postazione, adesso: dt.datetime | None = None) -> dict[str, Any]:
    """Quello che serve al client per timbrare senza rete a questa postazione."""
    from metodo.configurazione.segreti import decifra

    adesso = adesso or timezone.now()
    sale = sale_offline(postazione)
    aree = {r.pk: r.nome for r in reparti_del(postazione.committente_id)}
    presenti = {pr.lavoratore.pk: pr.stato for pr in presenti_ora(adesso, committenti=[postazione.committente_id])}
    lavoratori = []
    qs = (
        Lavoratore.objects.filter(committente_id=postazione.committente_id, attivo=True)
        .prefetch_related("identificativi")
        .order_by("cognome", "nome")
    )
    for lav in qs:
        codici = [impronta_offline(sale, i.valore) for i in lav.identificativi.all() if i.attivo]
        personale = decifra(lav.codice_cifrato) if lav.codice_cifrato else None
        if personale and impronta(personale) == lav.codice_impronta:
            codici.append(impronta_offline(sale, personale))
        if not codici:
            continue
        s = presenti.get(lav.pk)
        area = lav.reparto_id if postazione.area_automatica and lav.reparto_id in aree else None
        lavoratori.append(
            {
                "id": lav.pk,
                "nome": f"{lav.nome} {lav.cognome}",
                "codici": codici,
                "area": area,
                "area_nome": aree.get(area, "") if area else "",
                "presente": bool(s and s.presente),
                # Dove si trova adesso: area (reparto) e se è in mensa o in pausa (per le postazioni d'area).
                "reparto": s.reparto_id if s and s.presente else None,
                "stato": "mensa" if s and s.in_mensa else "pausa" if s and s.in_pausa else "",
            }
        )
    return {
        "versione": 1,
        "generato_ms": int(adesso.timestamp() * 1000),
        "sale": sale,
        "postazione": {
            "nome": postazione.nome,
            "reparto": postazione.reparto_id,
            "reparto_nome": postazione.reparto.nome if postazione.reparto else "",
            "modalita": postazione.modalita,
            "area_automatica": postazione.area_automatica,
            "ripetizione_secondi": postazione.ripetizione_secondi,
        },
        "lavoratori": lavoratori,
    }


_ID_LOCALE_VALIDO = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-")


def _registra_lettura_offline(
    postazione: Postazione, lav: Lavoratore, momento: dt.datetime, area_id: Any, id_locale: str, scelta: Any = ""
) -> tuple[str, str]:
    """Rigioca una lettura fatta senza rete al momento in cui è avvenuta.

    Ingresso: stesse regole della postazione rapida (una postazione «con scelta» vale come «entrata se fuori,
    uscita se dentro»). Area: stesse regole della postazione con la rete (entrata, cambio reparto o rientro
    automatici; mensa, pausa o uscita scelte dal lavoratore già al lavoro lì, in ``scelta``)."""
    ultima = (
        Timbratura.objects.filter(lavoratore=lav, annullata_il__isnull=True, momento__lte=momento)
        .order_by("-momento", "-id")
        .first()
    )
    if ultima is not None and (momento - ultima.momento).total_seconds() < postazione.ripetizione_secondi:
        return "ripetuta", "già registrata"
    s = stato(lav, momento)
    nuove: list[tuple[str, Reparto | None]] = []
    if postazione.reparto_id:
        possibili = azioni(postazione, s)
        if len(possibili) == 1:
            tipo = possibili[0]
        elif str(scelta) in possibili:
            tipo = str(scelta)
        else:
            return "ripetuta", "già al lavoro in questo reparto (nessuna scelta)"
        nuove = [(T.ENTRATA, None)] if tipo == T.INIZIO_REPARTO and not s.presente else []
        nuove.append((tipo, postazione.reparto if tipo == T.INIZIO_REPARTO else None))
    else:
        modalita = postazione.modalita
        if modalita == ModalitaPostazione.SCELTA:
            modalita = ModalitaPostazione.RAPIDA
        tipo = _azione_rapida(Postazione(modalita=modalita), s)
        if tipo is None:
            return "scartata", "uscita senza entrata" if modalita == ModalitaPostazione.SOLO_USCITA else "già dentro"
        nuove = [(tipo, None)]
        if tipo == T.ENTRATA:
            area = None
            if str(area_id).isdigit():
                area = reparti_del(lav.committente_id).filter(pk=int(area_id)).first()
            area = area or _area_automatica(postazione, lav)
            if area is not None:
                nuove.append((T.INIZIO_REPARTO, area))
    for n, (tipo, reparto) in enumerate(nuove):
        Timbratura.objects.create(
            lavoratore=lav,
            tipo=tipo,
            reparto=reparto,
            momento=momento + dt.timedelta(seconds=n),
            postazione=postazione,
            origine=OrigineTimbratura.OFFLINE,
            id_locale=id_locale if n == 0 else f"{id_locale}-{n}",
        )
    return "registrata", ", ".join(T(t).label.lower() for t, _ in nuove)


def sincronizza_offline(
    postazione: Postazione, eventi: Sequence[dict[str, Any]], adesso: dt.datetime | None = None
) -> list[dict[str, str]]:
    """Registra le letture fatte dal client senza rete, in ordine di tempo. Ogni lettura ha un id dato dal client:
    se è già arrivata (sincronizzazione ripetuta) non si registra di nuovo. Restituisce l'esito di ognuna;
    il client cancella dal suo database quelle con esito (anche «scartata»: non si potrebbero registrare mai)."""
    adesso = adesso or timezone.now()
    esiti = []
    validi = []
    for e in eventi:
        id_locale = str(e.get("id", ""))[:40]
        if not id_locale or not set(id_locale) <= _ID_LOCALE_VALIDO:
            continue
        try:
            momento = dt.datetime.fromtimestamp(int(e.get("momento_ms")) / 1000, tz=dt.UTC)
            lav_id = int(e.get("lavoratore"))
        except (TypeError, ValueError, OverflowError, OSError):
            esiti.append({"id": id_locale, "esito": "scartata", "messaggio": "dati non validi"})
            continue
        validi.append((momento, id_locale, lav_id, e.get("area"), e.get("tipo") or ""))
    validi.sort(key=lambda v: v[0])
    for momento, id_locale, lav_id, area_id, scelta in validi:
        esito = {"id": id_locale}
        if Timbratura.objects.filter(id_locale=id_locale).exists():
            esiti.append({**esito, "esito": "gia", "messaggio": "già sincronizzata"})
            continue
        lav = Lavoratore.objects.filter(pk=lav_id, committente_id=postazione.committente_id).first()
        if lav is None:
            esiti.append({**esito, "esito": "scartata", "messaggio": "lavoratore non trovato"})
            continue
        if momento > adesso + dt.timedelta(minutes=5) or momento < adesso - dt.timedelta(days=GIORNI_OFFLINE):
            esiti.append({**esito, "esito": "scartata", "messaggio": "orario non valido (orologio del PC?)"})
            continue
        with transaction.atomic():
            Lavoratore.objects.select_for_update().filter(pk=lav.pk).first()
            risultato, messaggio = _registra_lettura_offline(postazione, lav, momento, area_id, id_locale, scelta)
        esiti.append({**esito, "esito": risultato, "messaggio": f"{lav}: {messaggio}"})
    return esiti


# --------------------------------------------------------------------------------------------- in impianto
@dataclass
class Presente:
    lavoratore: Lavoratore
    stato: calcolo.Stato
    descrizione: str


def presenti_ora(adesso: dt.datetime | None = None, committenti: Sequence[int] | None = None) -> list[Presente]:
    """Chi è in impianto adesso (turno aperto), con il reparto (area) in cui risulta."""
    adesso = adesso or timezone.now()
    dal = adesso - dt.timedelta(days=2)
    eventi: dict[int, list[calcolo.Evento]] = defaultdict(list)
    for lid, m, t, r in limita(
        Timbratura.objects.filter(
            annullata_il__isnull=True, momento__gte=dal, momento__lte=adesso, lavoratore__attivo=True
        ),
        committenti,
        "lavoratore__committente",
    ).values_list("lavoratore_id", "momento", "tipo", "reparto_id"):
        eventi[lid].append(calcolo.Evento(m, t, r))
    reparti = {r.pk: r.nome for r in Reparto.objects.all()}
    out = []
    lavoratori = Lavoratore.objects.filter(pk__in=eventi).select_related("reparto", "committente")
    for lav in lavoratori:
        s = calcolo.calcola(eventi[lav.pk], adesso, _giorno)[1]
        if not s.presente:
            continue
        if s.in_mensa:
            desc = "In mensa"
        elif s.in_pausa:
            desc = "In pausa"
        elif s.reparto_id:
            desc = reparti.get(s.reparto_id, "")
        else:
            desc = ""
        out.append(Presente(lav, s, desc))
    out.sort(key=lambda p: (p.lavoratore.cognome.lower(), p.lavoratore.nome.lower()))
    return out


@transaction.atomic
def assegna_area(
    utente: Any, lavoratore_ids: Sequence[int], reparto_id: int | None, adesso: dt.datetime | None = None
) -> int:
    """Sposta a mano i presenti in un reparto (area), oppure li toglie dal reparto (``reparto_id`` None).

    Si registra una timbratura «inserita a mano» con il nome di chi ha fatto lo spostamento. Di norma vale da
    adesso: le ore da qui in avanti vanno al nuovo reparto. Se però nel turno in corso il lavoratore non è mai
    stato in un'area (entrato e mai assegnato), l'inizio nel reparto vale dall'entrata: tutto il turno va lì.
    Chi non è più in impianto o è già lì non viene toccato.
    """
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    adesso = adesso or timezone.now()
    reparto = None
    if reparto_id is not None:
        reparto = Reparto.objects.filter(pk=reparto_id, attivo=True).first()
        if reparto is None:
            raise OperazioneNonConsentita("Reparto non valido.")
    if not lavoratore_ids:
        raise OperazioneNonConsentita("Seleziona almeno un lavoratore.")
    nota = f"assegnato a mano da {utente}"[:200]
    fatti = 0
    lavoratori = list(Lavoratore.objects.select_for_update().filter(pk__in=list(lavoratore_ids), attivo=True))
    if reparto is not None:
        fuori = [lav for lav in lavoratori if not reparti_del(lav.committente_id).filter(pk=reparto.pk).exists()]
        if fuori:
            nomi = ", ".join(str(x) for x in fuori[:5])
            raise OperazioneNonConsentita(f"{reparto.nome} non è un'area del cliente di: {nomi}.")
    for lav in lavoratori:
        s = stato(lav, adesso)
        gia_li = s.reparto_id == (reparto.pk if reparto else None) and not (s.in_mensa or s.in_pausa)
        if not s.presente or gia_li:
            continue
        comuni = {"lavoratore": lav, "momento": adesso, "origine": OrigineTimbratura.MANUALE, "creata_da": utente}
        if reparto is None:
            if s.reparto_id is None:
                continue
            Timbratura.objects.create(tipo=T.FINE_REPARTO, reparto_id=s.reparto_id, nota=nota, **comuni)
        else:
            mai_in_area = (
                s.reparto_id is None
                and not (s.in_mensa or s.in_pausa)
                and s.dal is not None
                and not Timbratura.objects.filter(
                    lavoratore=lav,
                    annullata_il__isnull=True,
                    momento__gte=s.dal,
                    momento__lte=adesso,
                    tipo__in=[T.INIZIO_REPARTO, T.FINE_REPARTO, T.INIZIO_MENSA, T.INIZIO_PAUSA],
                ).exists()
            )
            if mai_in_area:
                # Un secondo dopo l'entrata: l'ordine resta certo (prima l'entrata, poi l'inizio nell'area).
                comuni["momento"] = min(s.dal + dt.timedelta(seconds=1), adesso)
                nota = f"assegnato a mano da {utente}, dall'entrata"[:200]
            Timbratura.objects.create(tipo=T.INIZIO_REPARTO, reparto=reparto, nota=nota, **comuni)
            nota = f"assegnato a mano da {utente}"[:200]
        fatti += 1
    return fatti


# --------------------------------------------------------------------------------------------- correzioni
@transaction.atomic
def timbratura_manuale(
    utente: Any, lavoratore_id: int, tipo: str, momento: dt.datetime, reparto_id: int | None, nota: str
) -> Timbratura:
    """Timbratura dimenticata o sbagliata: si aggiunge a mano, con il motivo (resta nello storico)."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    if tipo not in T.values:
        raise OperazioneNonConsentita("Tipo di timbratura non valido.")
    if momento > timezone.now():
        raise OperazioneNonConsentita("Non si inseriscono timbrature nel futuro.")
    nota = (nota or "").strip()
    if not nota:
        raise OperazioneNonConsentita("Indica il motivo della correzione.")
    lav = Lavoratore.objects.get(pk=lavoratore_id)
    reparto = None
    if tipo in (T.INIZIO_REPARTO, T.FINE_REPARTO):
        reparto = _reparto_del(reparto_id, lav.committente_id)
        if reparto is None:
            raise OperazioneNonConsentita("Indica il reparto.")
    return Timbratura.objects.create(
        lavoratore=lav,
        tipo=tipo,
        momento=momento,
        reparto=reparto,
        origine=OrigineTimbratura.MANUALE,
        nota=nota[:200],
        creata_da=utente,
    )


@transaction.atomic
def fai_uscire(utente: Any, lavoratore_ids: Sequence[int], momento: dt.datetime | None = None, nota: str = "") -> int:
    """Timbratura di uscita inserita a mano per chi risulta ancora dentro (uscita dimenticata).

    ``momento``: l'ora dell'uscita (di base adesso; non nel futuro né prima dell'ultima timbratura). Chi a quell'ora
    non risulta dentro non viene toccato. Resta traccia di chi l'ha inserita. Restituisce quanti sono usciti."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    adesso = timezone.now()
    momento = momento or adesso
    if momento > adesso + dt.timedelta(minutes=1):
        raise OperazioneNonConsentita("L'uscita non può essere nel futuro.")
    testo = f"uscita inserita a mano da {utente}" + (f": {nota.strip()}" if (nota or "").strip() else "")
    fatti = 0
    for lav in Lavoratore.objects.select_for_update().filter(pk__in=list(lavoratore_ids)):
        if not stato(lav, momento).presente:
            continue
        ultima = Timbratura.objects.filter(lavoratore=lav, annullata_il__isnull=True).order_by("-momento").first()
        if ultima is not None and ultima.momento > momento:
            raise OperazioneNonConsentita(
                f"{lav}: l'uscita deve essere dopo l'ultima timbratura "
                f"({timezone.localtime(ultima.momento):%d/%m %H:%M})."
            )
        Timbratura.objects.create(
            lavoratore=lav,
            tipo=T.USCITA,
            momento=momento,
            origine=OrigineTimbratura.MANUALE,
            nota=testo[:200],
            creata_da=utente,
        )
        fatti += 1
    return fatti


@transaction.atomic
def annulla(utente: Any, timbratura_id: int, motivo: str) -> Timbratura:
    """Le timbrature non si cancellano: si annullano con il motivo (e restano visibili)."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    t = Timbratura.objects.select_for_update().get(pk=timbratura_id)
    if t.annullata:
        raise OperazioneNonConsentita("La timbratura è già annullata.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise OperazioneNonConsentita("Indica il motivo dell'annullamento.")
    t.annullata_il, t.annullata_da, t.motivo_annullamento = timezone.now(), utente, motivo[:200]
    t.save(update_fields=["annullata_il", "annullata_da", "motivo_annullamento"])
    return t


@transaction.atomic
def modifica(
    utente: Any, timbratura_id: int, tipo: str, momento: dt.datetime, reparto_id: int | None, motivo: str
) -> Timbratura:
    """Correzione di una timbratura: la vecchia si annulla e se ne crea una nuova con i valori giusti, così lo
    storico dice cosa c'era, cosa c'è adesso, chi l'ha cambiato e perché."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    vecchia = Timbratura.objects.select_for_update().get(pk=timbratura_id)
    if vecchia.annullata:
        raise OperazioneNonConsentita("La timbratura è già annullata: aggiungine una nuova.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise OperazioneNonConsentita("Indica il motivo della correzione.")
    nuova = timbratura_manuale(utente, vecchia.lavoratore_id, tipo, momento, reparto_id, f"Correzione: {motivo}")
    annulla(utente, vecchia.pk, f"Corretta ({timezone.localtime(nuova.momento):%d/%m %H:%M}): {motivo}")
    return nuova


# -------------------------------------------------------------------------------------- presenze e costi
def _inizio_giorno(g: dt.date) -> dt.datetime:
    return timezone.make_aware(dt.datetime.combine(g, dt.time.min))


def turni(dal: dt.date, al: dt.date, lavoratori: Sequence[Lavoratore] | None = None) -> dict[int, list[calcolo.Turno]]:
    """Turni che iniziano tra ``dal`` e ``al`` (compresi), per lavoratore."""
    adesso = timezone.now()
    lavoratori = list(lavoratori) if lavoratori is not None else list(Lavoratore.objects.all())
    inizio, fine = _inizio_giorno(dal) - dt.timedelta(days=1), _inizio_giorno(al) + dt.timedelta(days=2)
    eventi: dict[int, list[calcolo.Evento]] = defaultdict(list)
    for lav_id, m, t, r in Timbratura.objects.filter(
        lavoratore__in=lavoratori, annullata_il__isnull=True, momento__gte=inizio, momento__lte=fine
    ).values_list("lavoratore_id", "momento", "tipo", "reparto_id"):
        eventi[lav_id].append(calcolo.Evento(m, t, r))
    risultato = {}
    for lav in lavoratori:
        tt, _ = calcolo.calcola(eventi.get(lav.pk, []), adesso, _giorno)
        risultato[lav.pk] = [x for x in tt if dal <= x.giorno <= al]
    return risultato


def ore(secondi: float) -> Decimal:
    return (Decimal(str(secondi)) / 3600).quantize(Decimal("0.01"))


@dataclass
class RigaPresenze:
    lavoratore: Lavoratore
    turni: list[calcolo.Turno]
    stato: str = ""
    per_reparto: dict[int, float] = field(default_factory=dict)

    @property
    def entrata(self) -> dt.datetime | None:
        return self.turni[0].inizio if self.turni else None

    @property
    def uscita(self) -> dt.datetime | None:
        return self.turni[-1].fine if self.turni and not self.turni[-1].in_corso else None

    @property
    def lavorato(self) -> Decimal:
        return ore(sum(t.lavorato for t in self.turni))

    @property
    def mensa_pausa(self) -> Decimal:
        return ore(sum(t.mensa + t.pausa for t in self.turni))

    @property
    def non_assegnato(self) -> Decimal:
        return ore(sum(t.non_assegnato for t in self.turni))

    @property
    def anomalie(self) -> list[str]:
        return [a for t in self.turni for a in t.anomalie]

    @property
    def in_corso(self) -> bool:
        return any(t.in_corso for t in self.turni)


def presenze(
    dal: dt.date, al: dt.date, solo_attivi: bool = True, committenti: Sequence[int] | None = None
) -> tuple[list[RigaPresenze], list[Reparto]]:
    qs = limita(Lavoratore.objects.select_related("reparto", "committente"), committenti)
    if solo_attivi:
        qs = qs.filter(attivo=True)
    lavoratori = list(qs)
    per_lav = turni(dal, al, lavoratori)
    oggi = timezone.localdate()
    righe, usati = [], set()
    for lav in lavoratori:
        tt = per_lav.get(lav.pk, [])
        r = RigaPresenze(lav, tt)
        tot: dict[int, float] = defaultdict(float)
        for t in tt:
            for rep, sec in t.per_reparto.items():
                tot[rep] += sec
        r.per_reparto = {k: ore(v) for k, v in tot.items()}
        usati |= set(tot)
        if dal <= oggi <= al:
            r.stato = descrivi_stato(stato(lav))
        righe.append(r)
    reparti = list(Reparto.objects.filter(pk__in=usati).order_by("nome"))
    return righe, reparti


def costi_per_reparto(dal: dt.date, al: dt.date, committenti: Sequence[int] | None = None) -> dict[str, Any]:
    """Ore lavorate e costo per reparto nel periodo, confrontati con le ore teoriche consegnate dal reparto."""
    from metodo.anagrafica.models import Articolo
    from metodo.configurazione import servizi as config
    from metodo.ordini.models import RigaOrdine, StatoRiga

    lavoratori = list(limita(Lavoratore.objects.all(), committenti))
    costo = {lav.pk: lav.costo_orario for lav in lavoratori}
    sec: dict[int | None, float] = defaultdict(float)
    euro: dict[int | None, Decimal] = defaultdict(Decimal)
    senza_costo: set[int] = set()
    for lav_id, tt in turni(dal, al, lavoratori).items():
        for t in tt:
            for rep, s in [*t.per_reparto.items(), (None, t.non_assegnato)]:
                if not s:
                    continue
                sec[rep] += s
                if costo[lav_id] is None:
                    senza_costo.add(lav_id)
                else:
                    euro[rep] += Decimal(str(s)) / 3600 * costo[lav_id]
    # Ore teoriche consegnate: valore delle righe in bolla nel periodo / resa oraria, per reparto dell'articolo.
    tabella = config.rese()
    resa = config.resa_configurata(committenti)
    reparto_di = dict(Articolo.objects.exclude(reparto=None).values_list("codice", "reparto_id"))
    teoriche: dict[int, Decimal] = defaultdict(Decimal)
    if resa:
        for art, qta, prezzo, cid in (
            limita(
                RigaOrdine.objects.filter(stato=StatoRiga.ATTIVA, bolla_emessa=True, data_consegna__range=(dal, al)),
                committenti,
                "ordine__committente",
            )
            .exclude(prezzo_unitario=None)
            .values_list("articolo", "qta", "prezzo_unitario", "ordine__committente_id")
        ):
            ore_riga = config.ore_da_valore(qta * prezzo, cid, tabella)
            if art in reparto_di and ore_riga is not None:
                teoriche[reparto_di[art]] += ore_riga
    reparti = {r.pk: r for r in Reparto.objects.filter(pk__in=[k for k in sec if k] + list(teoriche))}
    righe = []
    for rep_id in sorted(set(sec) | set(teoriche), key=lambda k: (k is None, reparti[k].nome if k else "")):
        h = ore(sec.get(rep_id, 0))
        t = teoriche.get(rep_id) if rep_id else None
        c = euro.get(rep_id, Decimal(0)).quantize(Decimal("0.01"))
        righe.append(
            {
                "reparto": reparti[rep_id].nome if rep_id else "Non assegnato a un reparto",
                "ore": h,
                "costo": c,
                "teoriche": t.quantize(Decimal("0.01")) if t is not None else None,
                "efficienza": (t / h * 100).quantize(Decimal("1")) if t and h else None,
                "costo_ora_teorica": (c / t).quantize(Decimal("0.01")) if t and c else None,
            }
        )
    return {
        "righe": righe,
        "totale_ore": sum((r["ore"] for r in righe), Decimal(0)),
        "totale_costo": sum((r["costo"] for r in righe), Decimal(0)),
        "totale_teoriche": sum((r["teoriche"] or Decimal(0) for r in righe), Decimal(0)),
        "senza_costo": Lavoratore.objects.filter(pk__in=senza_costo).order_by("cognome"),
        "resa_configurata": bool(resa),
    }


# -------------------------------------------------------------------------------------------- cartellino
TURNO_LUNGO = 12 * 3600  # secondi di presenza oltre i quali il turno è segnalato
NOTA_CARTELLINO = "dal cartellino"


@dataclass
class Giornata:
    """Una giornata di un lavoratore nel cartellino: turni calcolati, timbrature (anche annullate), giustificativi
    e anomalie."""

    giorno: dt.date
    lavoratore: Lavoratore
    turni: list[calcolo.Turno] = field(default_factory=list)
    timbrature: list[Timbratura] = field(default_factory=list)
    giustificativi: list[Giustificativo] = field(default_factory=list)
    anomalie: list[str] = field(default_factory=list)

    @property
    def entrata(self) -> dt.datetime | None:
        return self.turni[0].inizio if self.turni else None

    @property
    def uscita(self) -> dt.datetime | None:
        return self.turni[-1].fine if self.turni and not self.turni[-1].in_corso else None

    @property
    def in_corso(self) -> bool:
        return any(t.in_corso for t in self.turni)

    @property
    def lavorato(self) -> Decimal:
        return ore(sum(t.lavorato for t in self.turni))

    @property
    def mensa_pausa(self) -> Decimal:
        return ore(sum(t.mensa + t.pausa for t in self.turni))

    @property
    def giustificato(self) -> Decimal:
        return sum((x.ore for x in self.giustificativi), Decimal(0))

    @property
    def per_reparto(self) -> dict[int, Decimal]:
        tot: dict[int, float] = defaultdict(float)
        for t in self.turni:
            for rep, sec in t.per_reparto.items():
                tot[rep] += sec
        return {k: ore(v) for k, v in tot.items()}

    @property
    def manca_uscita(self) -> bool:
        return bool(self.turni) and not self.in_corso and "uscita mancante" in self.anomalie

    @property
    def valide(self) -> list[Timbratura]:
        return [t for t in self.timbrature if not t.annullata]

    @property
    def festivo(self) -> bool:
        return self.giorno.weekday() >= 5

    @property
    def timbratura_entrata(self) -> Timbratura | None:
        """La timbratura che la colonna «Entrata» modifica: la prima entrata valida del giorno."""
        return next((t for t in self.valide if t.tipo == T.ENTRATA), None)

    @property
    def timbratura_uscita(self) -> Timbratura | None:
        """La timbratura che la colonna «Uscita» modifica: l'ultima uscita valida del giorno."""
        return next((t for t in reversed(self.valide) if t.tipo == T.USCITA), None)


def cartellino(
    dal: dt.date,
    al: dt.date,
    lavoratore_id: int | None = None,
    giorni_vuoti: bool = False,
    tutti_i_giorni: bool = False,
    committenti: Sequence[int] | None = None,
) -> list[Giornata]:
    """Le giornate (lavoratore × giorno) del periodo, con timbrature, giustificativi e anomalie.

    Le timbrature stanno nel giorno del turno a cui appartengono (un turno di notte resta nel giorno
    dell'entrata). Con ``giorni_vuoti`` compaiono anche i giorni feriali passati senza timbrature né
    giustificativi (come anomalia); con ``tutti_i_giorni`` ogni giorno del periodo, per poterlo compilare."""
    qs = limita(Lavoratore.objects.select_related("reparto", "committente"), committenti).order_by("cognome", "nome")
    lavoratori = list(qs.filter(pk=lavoratore_id) if lavoratore_id else qs.filter(attivo=True))
    per_lav = turni(dal, al, lavoratori)
    inizio, fine = _inizio_giorno(dal) - dt.timedelta(days=1), _inizio_giorno(al) + dt.timedelta(days=2)
    timbrature: dict[int, list[Timbratura]] = defaultdict(list)
    for t in Timbratura.objects.filter(lavoratore__in=lavoratori, momento__gte=inizio, momento__lt=fine).select_related(
        "reparto", "postazione", "creata_da", "annullata_da"
    ):
        timbrature[t.lavoratore_id].append(t)
    giustificativi: dict[tuple[int, dt.date], list[Giustificativo]] = defaultdict(list)
    for gi in Giustificativo.objects.filter(lavoratore__in=lavoratori, giorno__range=(dal, al)).select_related(
        "causale", "creato_da"
    ):
        giustificativi[(gi.lavoratore_id, gi.giorno)].append(gi)
    oggi = timezone.localdate()
    giornate: list[Giornata] = []
    for lav in lavoratori:
        tt = per_lav.get(lav.pk, [])
        per_giorno: dict[dt.date, Giornata] = {}
        for turno in tt:
            g = per_giorno.setdefault(turno.giorno, Giornata(turno.giorno, lav))
            g.turni.append(turno)
            g.anomalie += turno.anomalie
            if turno.presenza > TURNO_LUNGO:
                g.anomalie.append(f"turno di {ore(turno.presenza)} ore: controlla l'uscita")
        for t in timbrature.get(lav.pk, []):
            giorno = next(
                (x.giorno for x in tt if x.inizio <= t.momento <= (x.fine or x.inizio + calcolo.MASSIMO_TURNO)),
                _giorno(t.momento),
            )
            if dal <= giorno <= al:
                per_giorno.setdefault(giorno, Giornata(giorno, lav)).timbrature.append(t)
        for (lav_id, giorno), elenco in giustificativi.items():
            if lav_id == lav.pk:
                per_giorno.setdefault(giorno, Giornata(giorno, lav)).giustificativi = elenco
        g = dal
        while g <= al:
            if g not in per_giorno:
                vuoto_feriale = giorni_vuoti and lav.attivo and g.weekday() < 5 and g < oggi
                if tutti_i_giorni or vuoto_feriale:
                    per_giorno[g] = Giornata(g, lav)
                if vuoto_feriale:
                    per_giorno[g].anomalie.append("nessuna timbratura né giustificativo")
            g += dt.timedelta(days=1)
        for g in per_giorno.values():
            if g.valide and not g.turni and not g.anomalie:
                g.anomalie.append("timbrature senza entrata")
        giornate += per_giorno.values()
    giornate.sort(key=lambda x: (x.giorno, x.lavoratore.cognome, x.lavoratore.nome))
    return giornate


def giornata(lavoratore_id: int, giorno: dt.date) -> Giornata:
    """Una sola giornata (per ridisegnare la riga del cartellino dopo una modifica)."""
    return next(
        (g for g in cartellino(giorno, giorno, lavoratore_id, tutti_i_giorni=True)),
        Giornata(giorno, Lavoratore.objects.get(pk=lavoratore_id)),
    )


def _orario(giorno: dt.date, ora: dt.time, dopo: dt.datetime | None = None) -> dt.datetime:
    """Data e ora locali; un'uscita prima dell'entrata (turno di notte) è del giorno dopo."""
    m = timezone.make_aware(dt.datetime.combine(giorno, ora))
    if dopo is not None and m <= dopo:
        m += dt.timedelta(days=1)
    return m


@transaction.atomic
def salva_orari(
    utente: Any, lavoratore_id: int, giorno: dt.date, entrata: dt.time | None, uscita: dt.time | None
) -> Giornata:
    """Le colonne Entrata e Uscita del cartellino: inserisce, sposta o toglie (vuoto) la prima entrata e l'ultima
    uscita del giorno. Ogni cambio resta nello storico (timbratura manuale; quella vecchia annullata)."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    g = giornata(lavoratore_id, giorno)
    vecchia_e, vecchia_u = g.timbratura_entrata, g.timbratura_uscita
    momento_e = _orario(giorno, entrata) if entrata else None
    riferimento = momento_e or (vecchia_e.momento if vecchia_e else g.entrata)
    momento_u = _orario(giorno, uscita, riferimento) if uscita else None
    for vecchia, nuovo, tipo in ((vecchia_e, momento_e, T.ENTRATA), (vecchia_u, momento_u, T.USCITA)):
        if vecchia is not None and nuovo is not None and vecchia.momento == nuovo:
            continue
        if vecchia is not None and nuovo is not None:
            modifica(utente, vecchia.pk, tipo, nuovo, None, NOTA_CARTELLINO)
        elif vecchia is not None:
            annulla(utente, vecchia.pk, f"tolta {NOTA_CARTELLINO}")
        elif nuovo is not None:
            timbratura_manuale(utente, lavoratore_id, tipo, nuovo, None, f"inserita {NOTA_CARTELLINO}")
    return giornata(lavoratore_id, giorno)


@transaction.atomic
def aggiungi_giustificativo(
    utente: Any, lavoratore_id: int, giorno: dt.date, causale_id: int, ore_assenza: Decimal | str | None, nota: str = ""
) -> Giustificativo:
    """Ore di assenza giustificate (ferie, ROL, malattia…). Senza ore: la giornata intera prevista per il
    lavoratore, meno le ore già lavorate quel giorno."""
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    causale = Causale.objects.filter(pk=causale_id, attiva=True).first()
    if causale is None:
        raise OperazioneNonConsentita("Scegli una causale.")
    lav = Lavoratore.objects.get(pk=lavoratore_id)
    if ore_assenza in (None, ""):
        lavorate = giornata(lavoratore_id, giorno).lavorato
        valore = max(lav.ore_giornaliere - lavorate, Decimal(0)) or lav.ore_giornaliere
    else:
        from metodo.core.esporta import leggi_ore

        try:
            valore = leggi_ore(ore_assenza)
        except ValueError as exc:
            raise OperazioneNonConsentita("Ore non valide (es. 4:00 o 2:30).") from exc
    if not Decimal("0") < valore <= 24:
        raise OperazioneNonConsentita("Le ore devono essere tra 0 e 24.")
    return Giustificativo.objects.create(
        lavoratore=lav,
        giorno=giorno,
        causale=causale,
        ore=valore.quantize(Decimal("0.01")),
        nota=nota[:200],
        creato_da=utente,
    )


@transaction.atomic
def togli_giustificativo(utente: Any, giustificativo_id: int) -> Giustificativo:
    _richiedi(utente, F.TIMBRATURE_GESTIRE)
    g = Giustificativo.objects.select_related("lavoratore").get(pk=giustificativo_id)
    g.delete()  # resta nello storico (HistoricalRecords)
    return g


def totali(giornate: Sequence[Giornata]) -> dict[str, Any]:
    """Totali di un gruppo di giornate: ore lavorate, giustificate per causale, giorni con anomalie."""
    per_causale: dict[str, Decimal] = defaultdict(Decimal)
    for g in giornate:
        for gi in g.giustificativi:
            per_causale[f"{gi.causale.codice} · {gi.causale.nome}"] += gi.ore
    return {
        "lavorato": sum((g.lavorato for g in giornate), Decimal(0)),
        "giustificato": sum((g.giustificato for g in giornate), Decimal(0)),
        "per_causale": dict(sorted(per_causale.items())),
        "anomalie": sum(1 for g in giornate if g.anomalie),
        "giorni_lavorati": sum(1 for g in giornate if g.turni),
    }
