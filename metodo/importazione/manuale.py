"""Ordine manuale: intestazione e righe inserite a mano dalla pagina Importazione ordini.

L'ordine passa per la stessa strada dei file: si compone un file .txt nel formato del fornitore, lo si
registra come ``FileImportato`` (origine "Ordine manuale") e lo si importa. Così compare nell'elenco dei
file elaborati, con registro, problemi e scarica-file come tutti gli altri.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction

from metodo.ordini.models import Ordine, OrigineRiga, RigaOrdine

from . import formato_txt as ft
from .models import FileImportato, OrigineFile, StatoFile
from .servizi import importa, registra_file


class OrdineManualeNonValido(ValueError):
    pass


@dataclass
class RigaManuale:
    articolo: str
    variante: str
    qta: str
    prezzo: str
    scadenza: dt.date | None

    @property
    def vuota(self) -> bool:
        return not (self.articolo.strip() or self.variante.strip() or self.qta.strip() or self.prezzo.strip())


def _decimale(testo: str, campo: str, n: int) -> Decimal:
    try:
        d = Decimal(testo.strip().replace(",", "."))
    except InvalidOperation:
        raise OrdineManualeNonValido(f"Riga {n}: {campo} non è un numero ({testo.strip()!r}).") from None
    if not d.is_finite():
        raise OrdineManualeNonValido(f"Riga {n}: {campo} non è un numero ({testo.strip()!r}).")
    return d


def _testo(valore: str, campo: str) -> str:
    v = (valore or "").strip()
    if ft.SEPARATORE in v or "\n" in v or "\r" in v:
        raise OrdineManualeNonValido(f"{campo}: il carattere {ft.SEPARATORE!r} non è ammesso.")
    return v


def _numero_txt(d: Decimal) -> str:
    return format(d.normalize(), "f").replace(".", ",")


def chiave(serie: str, numero: str, appendice: str, anno: Any) -> ft.ChiaveOrdine:
    """Serie e numero solo cifre (completate con gli zeri), appendice sempre maiuscola."""
    serie = _testo(serie, "Serie")
    numero = _testo(numero, "Numero")
    if not serie or not numero:
        raise OrdineManualeNonValido("Serie e numero dell'ordine sono obbligatori.")
    if not (serie.isascii() and serie.isdigit()):
        raise OrdineManualeNonValido(f"La serie deve contenere solo numeri ({serie!r}).")
    if not (numero.isascii() and numero.isdigit()):
        raise OrdineManualeNonValido(f"Il numero d'ordine deve contenere solo numeri ({numero!r}).")
    serie, numero = serie.zfill(5), numero.zfill(7)
    try:
        anno_i = int(str(anno).strip())
    except (TypeError, ValueError):
        raise OrdineManualeNonValido("Anno non valido.") from None
    if not 2000 <= anno_i <= 2100:
        raise OrdineManualeNonValido("Anno non valido.")
    return ft.ChiaveOrdine(serie, numero, ft.normalizza_appendice(_testo(appendice, "Appendice")), anno_i)


def componi_txt(k: ft.ChiaveOrdine, cliente: str, righe: list[RigaManuale]) -> bytes:
    """Il file .txt equivalente all'ordine (stesso formato dei file del fornitore)."""
    cliente = _testo(cliente, "Codice cliente").upper()
    valide = [r for r in righe if not r.vuota]
    if not valide:
        raise OrdineManualeNonValido("Inserisci almeno una riga.")
    intestazione = [
        ft.COL_ANNO,
        ft.COL_SERIE,
        ft.COL_NUMERO,
        ft.COL_APPENDICE,
        ft.COL_N_RIGA,
        ft.COL_SCADENZA,
        ft.COL_ARTICOLO,
        ft.COL_VARIANTE,
        ft.COL_QTA,
        ft.COL_PREZZO,
        ft.COL_CLIENTE,
    ]
    linee = [ft.SEPARATORE.join(intestazione)]
    for n, r in enumerate(valide, start=1):
        articolo = _testo(r.articolo, f"Riga {n}, articolo").upper()
        if not articolo:
            raise OrdineManualeNonValido(f"Riga {n}: manca l'articolo.")
        qta = _decimale(r.qta, "quantità", n)
        if qta <= 0:
            raise OrdineManualeNonValido(f"Riga {n}: la quantità deve essere maggiore di zero.")
        prezzo = _decimale(r.prezzo, "prezzo", n) if r.prezzo.strip() else Decimal(0)
        if prezzo < 0:
            raise OrdineManualeNonValido(f"Riga {n}: il prezzo non può essere negativo.")
        if r.scadenza is None:
            raise OrdineManualeNonValido(f"Riga {n}: manca la scadenza.")
        valori = [
            str(k.anno),
            k.serie,
            k.numero,
            k.appendice,
            f"{n:07d}",
            r.scadenza.strftime("%d%m%Y"),
            articolo,
            _testo(r.variante, f"Riga {n}, variante").upper(),
            _numero_txt(qta),
            _numero_txt(prezzo),
            cliente,
        ]
        linee.append(ft.SEPARATORE.join(valori))
    return ("\r\n".join(linee) + "\r\n").encode("utf-8")


def crea_ordine(
    utente: Any,
    committente: Any,
    *,
    serie: str,
    numero: str,
    appendice: str,
    anno: Any,
    cliente: str,
    righe: list[RigaManuale],
) -> tuple[Ordine, FileImportato]:
    """Crea l'ordine passando dall'importazione. Solleva ``OrdineManualeNonValido`` se qualcosa non va."""
    k = chiave(serie, numero, appendice, anno)
    committente_id = getattr(committente, "pk", committente)
    esistente = Ordine.objects.filter(
        committente_id=committente_id, serie=k.serie, numero=k.numero, appendice=k.appendice, anno=k.anno
    ).exists()
    if esistente:
        raise OrdineManualeNonValido(f"L'ordine {k} esiste già: modificalo dalla sua pagina.")
    contenuto = componi_txt(k, cliente, righe)
    nome = f"Ordine manuale {k}.txt"
    with transaction.atomic():
        file = importa(registra_file(nome, contenuto, OrigineFile.MANUALE, utente=utente, committente=committente))
        if file.stato not in (StatoFile.IMPORTATO, StatoFile.CON_AVVISI):
            messaggi = "; ".join(p.messaggio for p in file.problemi.all()[:3])
            raise OrdineManualeNonValido(f"L'ordine non è stato creato: {messaggi or file.get_stato_display()}.")
        ordine = Ordine.objects.get(
            committente_id=file.committente_id, serie=k.serie, numero=k.numero, appendice=k.appendice, anno=k.anno
        )
        RigaOrdine.objects.filter(ordine=ordine, ultimo_file_importato=file).update(origine=OrigineRiga.MANUALE)
    return ordine, file
