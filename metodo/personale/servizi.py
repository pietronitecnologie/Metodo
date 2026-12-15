"""Risorse umane: dipendenti, documenti cifrati con traccia di lettura, accesso al portale, scadenzario."""

from __future__ import annotations

import datetime as dt
import io
import mimetypes
import re
import secrets
import zipfile
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from metodo.comunicazioni import email
from metodo.configurazione import servizi as config

from . import cifratura
from .models import AccessoDocumento, CategoriaDocumento, Dipendente, Documento, Scadenza

TENTATIVI_MASSIMI = 5
BLOCCO = dt.timedelta(minutes=15)
PREAVVISO_CONTRATTO = 60  # giorni


def nel_perimetro(qs: Any, committenti: list[int] | None, campo: str = "") -> Any:
    """Limita un elenco legato ai dipendenti ai committenti indicati (quelli del selettore in alto).

    ``campo``: il percorso verso il dipendente (es. ``dipendente__`` o ``documento__dipendente__``)."""
    if committenti is None:
        return qs
    return qs.filter(**{f"{campo}lavoratore__committente__in": list(committenti)})


class OperazioneNonValida(ValueError):
    pass


# --------------------------------------------------------------------------------------------- dipendenti
def crea_dipendente(lavoratore: Any, **dati: Any) -> Dipendente:
    """Un lavoratore diventa dipendente. La matricola deve essere unica fra tutti i dipendenti."""
    matricola = (lavoratore.matricola or "").strip()
    if not matricola:
        raise OperazioneNonValida("Il lavoratore non ha la matricola: impostala nella sua scheda (Timbrature).")
    if Dipendente.objects.filter(lavoratore=lavoratore).exists():
        raise OperazioneNonValida(f"{lavoratore} è già un dipendente.")
    if Dipendente.objects.filter(matricola=matricola).exists():
        raise OperazioneNonValida(f"La matricola {matricola} è già di un altro dipendente.")
    return Dipendente.objects.create(lavoratore=lavoratore, **dati)


# --------------------------------------------------------------------------------------------- documenti
def _massimo() -> int:
    return int(config.leggi("personale.dimensione_massima_mb") or 20) * 1024 * 1024


@transaction.atomic
def carica_documento(
    dipendente: Dipendente,
    categoria: CategoriaDocumento,
    nome_file: str,
    contenuto: bytes,
    *,
    utente: Any,
    titolo: str = "",
    periodo: dt.date | None = None,
) -> Documento:
    if not contenuto:
        raise OperazioneNonValida(f"{nome_file}: il file è vuoto.")
    if len(contenuto) > _massimo():
        raise OperazioneNonValida(f"{nome_file}: il file supera {_massimo() // (1024 * 1024)} MB.")
    nome = PurePath(nome_file).name[:200] or "documento"
    if not titolo:
        titolo = categoria.nome + (f" {periodo:%m/%Y}" if periodo and categoria.con_periodo else "")
    doc = Documento(
        dipendente=dipendente,
        categoria=categoria,
        titolo=titolo[:150],
        periodo=periodo.replace(day=1) if periodo else None,
        nome_file=nome,
        tipo=mimetypes.guess_type(nome)[0] or "application/octet-stream",
        dimensione=len(contenuto),
        sha256=cifratura.impronta(contenuto),
        caricato_da=utente,
    )
    doc.file.save("documento.bin", ContentFile(cifratura.cifra(contenuto)), save=False)
    doc.save()
    if categoria.visibile_dipendente:
        _avvisa(doc)
    return doc


def _avvisa(doc: Documento) -> None:
    if not config.leggi("personale.avvisa_nuovi_documenti") or not doc.dipendente.email:
        return
    contesto = {"documento": doc, "dipendente": doc.dipendente, "url": settings.SITE_URL + "/personale/"}
    email.accoda(
        oggetto=f"Nuovo documento disponibile: {doc.titolo}",
        corpo_testo=render_to_string("personale/email_nuovo_documento.txt", contesto),
        mittente=config.leggi("email.mittente") or settings.DEFAULT_FROM_EMAIL,
        destinatari=[doc.dipendente.email],
        riferimento=f"personale:documento:{doc.pk}",
    )
    doc.avvisato_il = timezone.now()
    doc.save(update_fields=["avvisato_il"])


def contenuto(doc: Documento) -> bytes:
    with doc.file.open("rb") as f:
        return cifratura.decifra(f.read())


def _ip(request: Any) -> str | None:
    ip = (request.META.get("REMOTE_ADDR") or "").strip()
    return ip or None


@transaction.atomic
def registra_accesso(
    doc: Documento, request: Any, azione: str, *, dipendente: Dipendente | None = None, utente: Any = None
) -> AccessoDocumento:
    """Traccia di lettura. La prima apertura del dipendente segna il documento come letto."""
    accesso = AccessoDocumento.objects.create(
        documento=doc,
        dipendente=dipendente,
        utente=utente,
        azione=azione,
        ip=_ip(request),
        user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:300],
        sha256=doc.sha256,
    )
    if dipendente is not None and doc.letto_il is None:
        Documento.objects.filter(pk=doc.pk, letto_il=None).update(letto_il=accesso.quando)
        doc.letto_il = accesso.quando
    return accesso


@transaction.atomic
def ritira(doc: Documento, utente: Any) -> None:
    if doc.ritirato_il is None:
        doc.ritirato_il, doc.ritirato_da = timezone.now(), utente
        doc.save(update_fields=["ritirato_il", "ritirato_da"])


# --------------------------------------------------------------------------------------------- caricamento in blocco
@dataclass
class FileDaAbbinare:
    nome: str
    contenuto: bytes
    dipendente: Dipendente | None = None


def espandi(nome: str, dati: bytes) -> list[tuple[str, bytes]]:
    """Un file, o i file di uno ZIP (senza cartelle né file nascosti)."""
    if not nome.lower().endswith(".zip"):
        return [(nome, dati)]
    try:
        archivio = zipfile.ZipFile(io.BytesIO(dati))
    except zipfile.BadZipFile as exc:
        raise OperazioneNonValida(f"{nome}: lo ZIP non è leggibile.") from exc
    file = []
    totale = 0
    for info in archivio.infolist():
        base = PurePath(info.filename).name
        if info.is_dir() or not base or base.startswith((".", "__MACOSX")) or "__MACOSX" in info.filename:
            continue
        totale += info.file_size
        if info.file_size > _massimo() or totale > 50 * _massimo():
            raise OperazioneNonValida(f"{nome}: lo ZIP contiene file troppo grandi.")
        file.append((base, archivio.read(info)))
    return file


def abbina(file: list[tuple[str, bytes]], committenti: list[int] | None = None) -> list[FileDaAbbinare]:
    """Trova il dipendente di ogni file dalla matricola nel nome (es. ``cedolino_00123_2026-11.pdf``):
    vale un gruppo di cifre o lettere del nome uguale alla matricola, anche senza gli zeri iniziali.
    ``committenti``: si abbinano solo i dipendenti di questi committenti (None = tutti)."""
    per_matricola: dict[str, Dipendente] = {}
    for d in nel_perimetro(Dipendente.objects.select_related("lavoratore"), committenti):
        per_matricola[d.matricola.upper()] = d
        per_matricola.setdefault(d.matricola.lstrip("0").upper() or "0", d)
    risultato = []
    for nome, dati in file:
        trovato = None
        for pezzo in re.findall(r"[A-Za-z0-9]+", PurePath(nome).stem):
            p = pezzo.upper()
            trovato = per_matricola.get(p) or (per_matricola.get(p.lstrip("0")) if p.isdigit() else None)
            if trovato:
                break
        risultato.append(FileDaAbbinare(nome, dati, trovato))
    return risultato


# --------------------------------------------------------------------------------------------- portale
def genera_password() -> str:
    alfabeto = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alfabeto) for _ in range(12))


@transaction.atomic
def imposta_password_temporanea(dipendente: Dipendente) -> str:
    """Nuova password da consegnare al dipendente: va cambiata al primo accesso."""
    password = genera_password()
    dipendente.password = make_password(password)
    dipendente.deve_cambiare_password = True
    dipendente.tentativi_falliti = 0
    dipendente.bloccato_fino = None
    dipendente.save(update_fields=["password", "deve_cambiare_password", "tentativi_falliti", "bloccato_fino"])
    return password


def autentica(matricola: str, password: str) -> Dipendente:
    """Il dipendente con quella matricola e password; dopo troppi errori l'accesso si blocca per un po'."""
    errore = OperazioneNonValida("Matricola o password non corretti.")
    matricola = (matricola or "").strip()
    d = (
        Dipendente.objects.select_related("lavoratore").filter(matricola__iexact=matricola).first()
        if matricola
        else None
    )
    if d is None or not d.password or not d.attivo:
        make_password(password)  # stesso tempo di risposta: non si capisce se la matricola esiste
        raise errore
    adesso = timezone.now()
    if d.bloccato_fino and d.bloccato_fino > adesso:
        raise OperazioneNonValida("Troppi tentativi sbagliati: riprova fra qualche minuto.")
    if not check_password(password, d.password):
        d.tentativi_falliti += 1
        if d.tentativi_falliti >= TENTATIVI_MASSIMI:
            d.tentativi_falliti, d.bloccato_fino = 0, adesso + BLOCCO
        d.save(update_fields=["tentativi_falliti", "bloccato_fino"])
        raise errore
    d.tentativi_falliti, d.bloccato_fino, d.ultimo_accesso = 0, None, adesso
    d.save(update_fields=["tentativi_falliti", "bloccato_fino", "ultimo_accesso"])
    return d


@transaction.atomic
def cambia_password(dipendente: Dipendente, attuale: str, nuova: str, conferma: str) -> None:
    if not check_password(attuale, dipendente.password):
        raise OperazioneNonValida("La password attuale non è corretta.")
    if nuova != conferma:
        raise OperazioneNonValida("Le due password nuove non coincidono.")
    if nuova == attuale:
        raise OperazioneNonValida("La nuova password deve essere diversa da quella attuale.")
    try:
        validate_password(nuova)
    except ValidationError as exc:
        raise OperazioneNonValida(" ".join(exc.messages)) from exc
    dipendente.password = make_password(nuova)
    dipendente.deve_cambiare_password = False
    dipendente.save(update_fields=["password", "deve_cambiare_password"])


# --------------------------------------------------------------------------------------------- scadenzario
@dataclass
class VoceScadenza:
    dipendente: Dipendente
    tipo: str
    descrizione: str
    data: dt.date
    preavviso: int
    scadenza: Scadenza | None = None
    oggi: dt.date | None = None

    @property
    def giorni(self) -> int:
        return (self.data - (self.oggi or timezone.localdate())).days

    @property
    def stato(self) -> str:
        if self.giorni < 0:
            return "scaduta"
        return "preavviso" if self.giorni <= self.preavviso else "ok"


def scadenzario(
    oggi: dt.date | None = None,
    *,
    entro_giorni: int | None = None,
    solo_da_fare: bool = False,
    dipendente: Any = None,
    committenti: list[int] | None = None,
) -> list[VoceScadenza]:
    """Scadenze del personale attivo ancora valide (non rinnovate) e contratti a termine.

    ``entro_giorni``: solo quelle che scadono entro N giorni (anche già scadute); ``solo_da_fare``: solo scadute
    o nel loro preavviso."""
    oggi = oggi or timezone.localdate()
    qs = Scadenza.objects.filter(dipendente__attivo=True, rinnovata_da=None).select_related(
        "tipo", "dipendente__lavoratore"
    )
    contratti = Dipendente.objects.filter(attivo=True, data_cessazione=None).exclude(scadenza_contratto=None)
    qs, contratti = nel_perimetro(qs, committenti, "dipendente__"), nel_perimetro(contratti, committenti)
    if dipendente is not None:
        qs, contratti = qs.filter(dipendente=dipendente), contratti.filter(pk=dipendente.pk)
    if entro_giorni is not None:
        limite = oggi + dt.timedelta(days=entro_giorni)
        qs, contratti = qs.filter(data_scadenza__lte=limite), contratti.filter(scadenza_contratto__lte=limite)
    voci = [
        VoceScadenza(s.dipendente, s.tipo.nome, s.descrizione, s.data_scadenza, s.tipo.giorni_preavviso, s, oggi)
        for s in qs
    ]
    voci += [
        VoceScadenza(
            d, "Contratto", d.get_tipo_contratto_display(), d.scadenza_contratto, PREAVVISO_CONTRATTO, None, oggi
        )
        for d in contratti.select_related("lavoratore")
    ]
    if solo_da_fare:
        voci = [v for v in voci if v.stato != "ok"]
    return sorted(voci, key=lambda v: (v.data, v.dipendente.cognome, v.tipo))


def riepilogo_scadenze(oggi: dt.date | None = None, committenti: list[int] | None = None) -> dict[str, Any]:
    voci = scadenzario(oggi, entro_giorni=90, committenti=committenti)
    return {
        "scadute": sum(1 for v in voci if v.giorni < 0),
        "entro_30": sum(1 for v in voci if 0 <= v.giorni <= 30),
        "entro_90": sum(1 for v in voci if 30 < v.giorni <= 90),
        "voci": voci,
    }


@transaction.atomic
def rinnova(vecchia: Scadenza, *, data_scadenza: dt.date, data_svolgimento: dt.date | None, **altro: Any) -> Scadenza:
    if vecchia.rinnovata_da_id:
        raise OperazioneNonValida("Questa scadenza è già stata rinnovata.")
    nuova = Scadenza.objects.create(
        dipendente=vecchia.dipendente,
        tipo=vecchia.tipo,
        descrizione=altro.get("descrizione", vecchia.descrizione),
        data_scadenza=data_scadenza,
        data_svolgimento=data_svolgimento,
        documento=altro.get("documento"),
        note=altro.get("note", ""),
    )
    vecchia.rinnovata_da = nuova
    vecchia.save(update_fields=["rinnovata_da"])
    return nuova


def invia_riepilogo_scadenze(oggi: dt.date | None = None) -> Any:
    destinatari = config.leggi("personale.scadenze_destinatari") or []
    voci = scadenzario(oggi, solo_da_fare=True)
    if not destinatari or not voci:
        return None
    contesto = {"voci": voci, "url": settings.SITE_URL + "/risorse-umane/"}
    return email.accoda(
        oggetto=f"Scadenze del personale: {len(voci)} da gestire",
        corpo_testo=render_to_string("personale/email_scadenze.txt", contesto),
        mittente=config.leggi("email.mittente") or settings.DEFAULT_FROM_EMAIL,
        destinatari=destinatari,
        riferimento="personale:scadenze",
    )
