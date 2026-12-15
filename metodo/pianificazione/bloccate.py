"""Commesse bloccate e loro peso: una sola definizione per dashboard, report e pianificazione.

Una riga d'ordine è **bloccata** se è ancora da fare (attiva, non in bolla, ordine aperto) e:
- è segnata come bloccata (``RigaOrdine.bloccata``), oppure
- il suo ordine ha una nota che contiene una delle parole bloccanti (``pianificazione.parole_bloccanti``):
  in questo caso pesa tutto ciò che resta da fare dell'ordine.

Il **peso** è quanto lavoro è fermo: righe, pezzi, valore (qtà × prezzo) e ore (valore / resa oraria del cliente),
anche in percentuale su tutto il lavoro ancora aperto.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.db.models import Exists, OuterRef, Q, QuerySet
from django.utils import timezone

from metodo.comunicazioni.models import Nota
from metodo.configurazione import servizi as config
from metodo.ordini.models import Ordine, RigaOrdine, StatoOrdine, StatoRiga

ZERO = Decimal(0)
STATI_APERTI = (
    StatoOrdine.INSERITO,
    StatoOrdine.IN_LAVORAZIONE,
    StatoOrdine.IN_SPEDIZIONE,
    StatoOrdine.EVASIONE_PARZIALE,
)


def parole() -> list[str]:
    testo = config.leggi("pianificazione.parole_bloccanti") or ""
    return [p.strip().lower() for p in testo.split(",") if p.strip()]


def note_bloccanti() -> QuerySet[Nota]:
    filtro = Q()
    for p in parole():
        filtro |= Q(testo__icontains=p)
    return Nota.objects.visibili().filter(filtro) if filtro else Nota.objects.none()


def nota_bloccante(campo_ordine: str = "ordine") -> Exists | None:
    """``Exists`` vero se l'ordine (``OuterRef(campo_ordine)``) ha una nota bloccante; ``None`` senza parole."""
    if not parole():
        return None
    return Exists(note_bloccanti().filter(ordine=OuterRef(campo_ordine)))


def da_fare() -> Q:
    """Righe ancora da fare: attive, non in bolla, di ordini aperti."""
    return Q(stato=StatoRiga.ATTIVA, bolla_emessa=False, ordine__stato__in=STATI_APERTI)


def condizione() -> Q:
    """Filtro su ``RigaOrdine``: righe da fare e bloccate (segnate o con nota bloccante sull'ordine)."""
    bloccata = Q(bloccata=True)
    nota = nota_bloccante("ordine")
    if nota is not None:
        bloccata |= Q(nota)
    return da_fare() & bloccata


def righe(committenti: list[int] | None = None) -> QuerySet[RigaOrdine]:
    qs = RigaOrdine.objects.filter(condizione())
    return qs if committenti is None else qs.filter(ordine__committente__in=committenti)


def _somma_ore(attuale: Decimal | None, valore: Decimal, cid: int, tabella: dict[int, Any]) -> Decimal | None:
    ore = config.ore_da_valore(valore, cid, tabella)
    return attuale if ore is None else (attuale or ZERO) + ore


def _q(v: Decimal | None) -> Decimal | None:
    return v.quantize(Decimal("0.01")) if v is not None else None


def elenco(committenti: list[int] | None = None, oggi: dt.date | None = None) -> list[dict[str, Any]]:
    """Una voce per commessa bloccata, con motivo, note e peso; dalla scadenza più vicina."""
    oggi = oggi or timezone.localdate()
    tabella = config.rese()
    peso: dict[int, dict[str, Any]] = defaultdict(
        lambda: {"righe": 0, "righe_segnate": 0, "pezzi": ZERO, "valore": ZERO, "ore": None, "prima": None}
    )
    for oid, segnata, qta, prezzo, scadenza, cid in righe(committenti).values_list(
        "ordine_id", "bloccata", "qta", "prezzo_unitario", "data_scadenza", "ordine__committente_id"
    ):
        p = peso[oid]
        p["righe"] += 1
        p["righe_segnate"] += int(segnata)
        p["pezzi"] += qta
        if prezzo is not None:
            p["valore"] += qta * prezzo
            p["ore"] = _somma_ore(p["ore"], qta * prezzo, cid, tabella)
        if scadenza and (p["prima"] is None or scadenza < p["prima"]):
            p["prima"] = scadenza
    if not peso:
        return []
    testi: dict[int, list[str]] = defaultdict(list)
    if parole():
        for oid, testo in (
            note_bloccanti().filter(ordine_id__in=list(peso)).order_by("creata_il").values_list("ordine_id", "testo")
        ):
            testi[oid].append(testo)
    ordini = Ordine.objects.filter(pk__in=list(peso)).order_by("data_scadenza", "anno", "serie", "numero", "appendice")
    risultato = []
    for o in ordini:
        p = peso[o.pk]
        motivi = []
        if p["righe_segnate"]:
            motivi.append(f"{p['righe_segnate']} righe bloccate" if p["righe_segnate"] > 1 else "1 riga bloccata")
        if testi[o.pk]:
            motivi.append("nota bloccante")
        scadenza = p["prima"] or o.data_scadenza
        risultato.append(
            {
                "ordine": o,
                "commessa": o.codice,
                "stato": o.get_stato_display(),
                "scadenza": o.data_scadenza,
                "in_ritardo": bool(scadenza and scadenza < oggi),
                "motivo": ", ".join(motivi),
                "righe": p["righe"],
                "pezzi": p["pezzi"],
                "valore": p["valore"].quantize(Decimal("0.01")),
                "ore": _q(p["ore"]),
                "note": " | ".join(testi[o.pk]),
            }
        )
    return risultato


def riepilogo(voci: list[dict[str, Any]], committenti: list[int] | None = None) -> dict[str, Any]:
    """Totale del peso delle commesse bloccate e la sua quota su tutto il lavoro ancora aperto."""
    tabella = config.rese()
    aperto_valore, aperto_ore = ZERO, None
    qs = RigaOrdine.objects.filter(da_fare()).exclude(prezzo_unitario=None)
    if committenti is not None:
        qs = qs.filter(ordine__committente__in=committenti)
    for qta, prezzo, cid in qs.values_list("qta", "prezzo_unitario", "ordine__committente_id"):
        aperto_valore += qta * prezzo
        aperto_ore = _somma_ore(aperto_ore, qta * prezzo, cid, tabella)
    valore = sum((v["valore"] for v in voci), ZERO)
    ore_voci = [v["ore"] for v in voci if v["ore"] is not None]
    ore = sum(ore_voci, ZERO) if ore_voci else None
    return {
        "n": len(voci),
        "in_ritardo": sum(1 for v in voci if v["in_ritardo"]),
        "righe": sum(v["righe"] for v in voci),
        "pezzi": sum((v["pezzi"] for v in voci), ZERO),
        "valore": valore,
        "ore": ore,
        "aperto_valore": aperto_valore.quantize(Decimal("0.01")),
        "aperto_ore": _q(aperto_ore),
        "perc_valore": _perc(valore, aperto_valore),
        "perc_ore": _perc(ore, aperto_ore),
    }


def _perc(parte: Decimal | None, totale: Decimal | None) -> Decimal | None:
    if parte is None or not totale:
        return None
    return (parte / totale * 100).quantize(Decimal("0.1"))
