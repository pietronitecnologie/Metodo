"""Calcolo del piano di carico per reparto (ex ``Prod/pianificazione.py``).

Ore = Σ(quantità × prezzo) / resa oraria, per le righe attive non ancora in bolla degli ordini
'Inserito' o 'Evasione parziale' (come in Metodo), raggruppate per reparto dell'articolo.

Differenze rispetto a Metodo:
- una sola implementazione (Metodo aveva lo stesso algoritmo copiato due volte);
- le righe di articoli senza reparto non spariscono: finiscono nella riga "Senza reparto";
- le righe senza prezzo sono contate e segnalate invece di essere ignorate in silenzio;
- i reparti uniti nel report (gruppo_report) non contano due volte lo stesso ordine;
- soglie, settimane e orari sono configurabili;
- ogni cella dice quante delle sue ore sono ferme per commesse bloccate (vedi ``bloccate``).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import BooleanField, Value
from django.utils import timezone

from metodo.anagrafica.models import Articolo
from metodo.configurazione import servizi as config
from metodo.core.models import Reparto
from metodo.ordini.models import RigaOrdine, StatoOrdine

from . import bloccate, calendario

STATI_PIANIFICATI = (StatoOrdine.INSERITO, StatoOrdine.EVASIONE_PARZIALE)
ZERO = Decimal(0)


@dataclass
class Cella:
    ore: Decimal = ZERO
    ordini: set[int] = field(default_factory=set)
    capacita: Decimal | None = None
    ore_bloccate: Decimal = ZERO  # di cui ferme: righe bloccate o ordini con nota bloccante
    ordini_bloccati: set[int] = field(default_factory=set)

    @property
    def n_ordini(self) -> int:
        return len(self.ordini)

    @property
    def percentuale(self) -> Decimal | None:
        if not self.capacita:
            return None
        return (self.ore / self.capacita * 100).quantize(Decimal("0.1"))

    def livello(self, attenzione: int) -> str:
        p = self.percentuale
        if p is None:
            return "nd"
        if p > 100:
            return "critico"
        if p > attenzione:
            return "attenzione"
        return "ok"


@dataclass
class RigaPiano:
    nome: str
    reparti: list[Reparto]
    arretrato: Cella = field(default_factory=Cella)
    settimane: list[Cella] = field(default_factory=list)

    @property
    def totale(self) -> Cella:
        """Settimane + arretrato, sulla capacità complessiva del periodo."""
        c = Cella(capacita=sum((s.capacita or ZERO for s in self.settimane), ZERO) or None)
        c.ore = self.arretrato.ore + sum((s.ore for s in self.settimane), ZERO)
        c.ordini = set().union(self.arretrato.ordini, *(s.ordini for s in self.settimane))
        c.ore_bloccate = self.arretrato.ore_bloccate + sum((s.ore_bloccate for s in self.settimane), ZERO)
        c.ordini_bloccati = set().union(self.arretrato.ordini_bloccati, *(s.ordini_bloccati for s in self.settimane))
        return c

    @property
    def ore_settimane(self) -> Decimal:
        return sum((s.ore for s in self.settimane), ZERO)


@dataclass
class Piano:
    generato_il: dt.datetime
    settimane: list[tuple[dt.date, dt.date]]
    inizio_arretrato: dt.date
    ore_rimanenti: Decimal
    soglia_attenzione: int
    righe: list[RigaPiano]
    righe_senza_prezzo: int = 0
    resa_mancante: bool = False

    @property
    def ore_totali(self) -> Decimal:
        return sum((r.totale.ore for r in self.righe), ZERO)

    @property
    def ore_bloccate(self) -> Decimal:
        return sum((r.totale.ore_bloccate for r in self.righe), ZERO)

    @property
    def ordini_bloccati(self) -> int:
        return len(set().union(*(r.totale.ordini_bloccati for r in self.righe)))

    @property
    def perc_bloccate(self) -> Decimal | None:
        totale = self.ore_totali
        return (self.ore_bloccate / totale * 100).quantize(Decimal("0.1")) if totale else None

    @property
    def etichette(self) -> list[str]:
        return [f"Sett. {i + 1} ({a:%d/%m} - {b:%d/%m})" for i, (a, b) in enumerate(self.settimane)]


def calcola(adesso: dt.datetime | None = None, committenti: list[int] | None = None) -> Piano:
    """Carico dei reparti per settimana. ``committenti``: solo gli ordini di quei clienti (``None`` = tutti);
    la capacità dei reparti resta quella dell'intera azienda."""
    adesso = timezone.localtime(adesso)
    oggi = adesso.date()
    n_sett = config.leggi("pianificazione.settimane")
    lun = calendario.lunedi(oggi)
    settimane = [(lun + dt.timedelta(weeks=i), lun + dt.timedelta(weeks=i, days=6)) for i in range(n_sett)]
    inizio_arretrato = lun - dt.timedelta(weeks=config.leggi("pianificazione.settimane_arretrato"))
    ora_inizio, ora_fine = config.leggi("pianificazione.ora_inizio"), config.leggi("pianificazione.ora_fine")
    rimanenti = calendario.ore_rimanenti_settimana(adesso, ora_inizio, ora_fine)
    ore_sett = calendario.ore_settimana(ora_inizio, ora_fine)
    tabella = config.rese()  # resa oraria di ogni cliente: ore = qtà × prezzo / resa del cliente dell'ordine
    resa = config.resa_configurata(committenti)

    piano = Piano(
        adesso,
        settimane,
        inizio_arretrato,
        rimanenti,
        config.leggi("pianificazione.soglia_attenzione"),
        [],
        resa_mancante=not resa,
    )
    reparti = list(Reparto.objects.filter(attivo=True))
    righe_piano: dict[int | None, RigaPiano] = {}
    for r in reparti:
        rp = RigaPiano(r.nome, [r], settimane=[Cella() for _ in settimane])
        soglia = r.soglia_ore_settimanali
        if soglia and soglia > 0:
            for i, cella in enumerate(rp.settimane):
                cella.capacita = (
                    (soglia * rimanenti / ore_sett).quantize(Decimal("0.01")) if i == 0 and ore_sett else soglia
                )
        righe_piano[r.pk] = rp
    righe_piano[None] = RigaPiano("Senza reparto", [], settimane=[Cella() for _ in settimane])
    if not resa:
        piano.righe = []
        return piano

    reparto_di = dict(Articolo.objects.exclude(reparto=None).values_list("codice", "reparto_id"))
    qs = RigaOrdine.objects.attive().filter(
        bolla_emessa=False,
        ordine__stato__in=STATI_PIANIFICATI,
        data_scadenza__gte=inizio_arretrato,
        data_scadenza__lte=settimane[-1][1],
    )
    if committenti is not None:
        qs = qs.filter(ordine__committente__in=committenti)
    if config.leggi("pianificazione.solo_ordini_con_appendice"):
        qs = qs.exclude(ordine__appendice="")
    nota = bloccate.nota_bloccante("ordine")
    qs = qs.annotate(_nota=nota if nota is not None else Value(False, output_field=BooleanField()))
    campi = ("articolo", "qta", "prezzo_unitario", "data_scadenza", "ordine_id", "ordine__committente_id")
    for articolo, qta, prezzo, scadenza, ordine_id, cid, segnata, con_nota in qs.values_list(
        *campi, "bloccata", "_nota"
    ):
        if prezzo is None:
            piano.righe_senza_prezzo += 1
            continue
        rp = righe_piano.get(reparto_di.get(articolo)) or righe_piano[None]
        ore = config.ore_da_valore(qta * prezzo, cid, tabella)
        if ore is None:  # cliente senza resa oraria: la riga non pesa sul carico
            continue
        cella = rp.arretrato if scadenza < lun else rp.settimane[(scadenza - lun).days // 7]
        cella.ore += ore
        cella.ordini.add(ordine_id)
        if segnata or con_nota:
            cella.ore_bloccate += ore
            cella.ordini_bloccati.add(ordine_id)

    for rp in righe_piano.values():
        for c in [rp.arretrato, *rp.settimane]:
            c.ore = c.ore.quantize(Decimal("0.01"))
            c.ore_bloccate = c.ore_bloccate.quantize(Decimal("0.01"))
    piano.righe = [rp for rp in righe_piano.values() if rp.totale.ore > 0]
    return piano


def raggruppa_per_report(piano: Piano) -> list[RigaPiano]:
    """Unisce i reparti con lo stesso ``gruppo_report`` (ex 'Area Quadristica')."""
    risultato: list[RigaPiano] = []
    per_gruppo: dict[str, RigaPiano] = {}
    for rp in piano.righe:
        gruppo = rp.reparti[0].gruppo_report.strip() if rp.reparti else ""
        if not gruppo:
            risultato.append(rp)
            continue
        if gruppo not in per_gruppo:
            per_gruppo[gruppo] = RigaPiano(gruppo, [], settimane=[Cella(capacita=None) for _ in piano.settimane])
            risultato.append(per_gruppo[gruppo])
        g = per_gruppo[gruppo]
        g.reparti += rp.reparti
        for dst, src in zip([g.arretrato, *g.settimane], [rp.arretrato, *rp.settimane], strict=True):
            dst.ore += src.ore
            dst.ordini |= src.ordini
            dst.ore_bloccate += src.ore_bloccate
            dst.ordini_bloccati |= src.ordini_bloccati
            if src.capacita:
                dst.capacita = (dst.capacita or ZERO) + src.capacita
    return risultato
