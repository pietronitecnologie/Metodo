"""Commesse bloccate e loro peso: servizio unico, pianificazione, dashboard e report."""

import datetime as dt
import io
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from metodo.anagrafica.models import Articolo
from metodo.comunicazioni.servizi import aggiungi_nota
from metodo.configurazione import servizi as config
from metodo.core.models import Reparto
from metodo.ordini.models import Ordine, RigaOrdine, StatoOrdine
from metodo.pianificazione import bloccate, piano, servizi
from metodo.report import servizi as report

ADESSO = timezone.make_aware(dt.datetime(2026, 4, 15, 10, 0))  # mercoledì
LUN = dt.date(2026, 4, 13)


@pytest.fixture
def dati(db, operatore):
    config.scrivi("produzione.prezzo_resa_oraria", "10")
    config.invalida_cache()
    rep = Reparto.objects.create(codice="PLS", nome="Pulsanti", soglia_ore_settimanali=Decimal(40))
    Articolo.objects.create(codice="P1", reparto=rep)

    def ordine(numero, scad=LUN, stato=StatoOrdine.INSERITO):
        return Ordine.objects.create(
            serie="00040", numero=numero, appendice="T1", anno=2026, stato=stato, data_scadenza=scad
        )

    def riga(o, n, qta, scad=LUN, **kw):
        return RigaOrdine.objects.create(
            ordine=o, n_riga=n, articolo="P1", qta=Decimal(qta), prezzo_unitario=Decimal(10), data_scadenza=scad, **kw
        )

    # Ordine con una riga segnata bloccata (4 h) e una libera (6 h): pesa solo la riga bloccata.
    segnata = ordine("1")
    riga(segnata, "1", 4, bloccata=True)
    riga(segnata, "2", 6)
    # Ordine con una nota bloccante: pesa tutto ciò che resta (3 h + 2 h in arretrato), non la riga già in bolla.
    con_nota = ordine("2", scad=LUN - dt.timedelta(days=7))
    riga(con_nota, "1", 3)
    riga(con_nota, "2", 2, scad=LUN - dt.timedelta(days=7))
    riga(con_nota, "3", 50, bolla_emessa=True)
    aggiungi_nota(con_nota, operatore, "Manca il materiale dal fornitore")
    # Ordine libero (5 h) con una nota qualsiasi.
    libero = ordine("3")
    riga(libero, "1", 5)
    aggiungi_nota(libero, operatore, "tutto ok")
    # Ordine consegnato con una riga bloccata: non conta.
    riga(ordine("4", stato=StatoOrdine.CONSEGNATO), "1", 99, bloccata=True)
    return {"segnata": segnata, "con_nota": con_nota, "libero": libero}


def test_elenco_e_peso(dati):
    voci = bloccate.elenco(oggi=LUN + dt.timedelta(days=2))
    per_ordine = {v["ordine"]: v for v in voci}
    assert set(per_ordine) == {dati["segnata"], dati["con_nota"]}
    s = per_ordine[dati["segnata"]]
    assert s["motivo"] == "1 riga bloccata" and s["righe"] == 1 and s["valore"] == 40 and s["ore"] == 4
    n = per_ordine[dati["con_nota"]]
    assert n["motivo"] == "nota bloccante" and n["righe"] == 2 and n["ore"] == 5 and "Manca" in n["note"]
    assert n["in_ritardo"] and voci[0]["ordine"] == dati["con_nota"]  # dalla scadenza più vicina
    r = bloccate.riepilogo(voci)
    # Aperto: 4 + 6 + 3 + 2 + 5 = 20 h; fermo 9 h.
    assert (r["n"], r["righe"], r["ore"], r["aperto_ore"], r["perc_ore"]) == (2, 3, 9, 20, Decimal("45.0"))
    assert r["valore"] == 90 and r["perc_valore"] == Decimal("45.0") and r["in_ritardo"] == 2


def test_senza_parole_bloccanti_contano_solo_le_righe_segnate(dati):
    config.scrivi("pianificazione.parole_bloccanti", "")
    config.invalida_cache()
    assert [v["ordine"] for v in bloccate.elenco()] == [dati["segnata"]]


def test_piano_di_cui_bloccate(dati):
    p = piano.calcola(ADESSO)
    [riga] = p.righe
    assert riga.settimane[0].ore == 18 and riga.settimane[0].ore_bloccate == 7  # 4 segnata + 3 con nota
    assert riga.arretrato.ore == 2 and riga.arretrato.ore_bloccate == 2
    assert riga.totale.ore_bloccate == 9 and p.ordini_bloccati == 2
    assert p.ore_totali == 20 and p.perc_bloccate == Decimal("45.0")


def test_xlsx_pianificazione(dati):
    from openpyxl import load_workbook

    _nome, contenuto, _ = servizi.genera_xlsx(ADESSO)
    wb = load_workbook(io.BytesIO(contenuto))
    ws = wb["Pianificazione"]
    ultima = ws.max_column
    assert ws.cell(5, ultima).value == "di cui bloccate (ore:min)"
    assert ws.cell(6, ultima).number_format == "[h]:mm"
    assert ws.cell(6, ultima).value in (dt.time(9), dt.timedelta(hours=9))
    wb2 = wb["Commesse bloccate"]
    assert "9.00 ore" in wb2["A3"].value and "45.0%" in wb2["A3"].value
    intestazioni = [c.value for c in wb2[4]]
    assert intestazioni[:8] == [
        "Commessa",
        "Stato",
        "Data scadenza",
        "Motivo",
        "Righe ferme",
        "N° oggetti",
        "Valore (€)",
        "Ore (ore:min)",
    ]
    assert wb2["A5"].value == dati["con_nota"].codice and wb2["D5"].value == "nota bloccante"


def test_report_settimane_e_puntualita(dati, monkeypatch):
    monkeypatch.setattr(timezone, "localdate", lambda *a: LUN + dt.timedelta(days=2))
    dati_sett = report.evaso_consegnato_per_settimana([LUN - dt.timedelta(days=7), LUN])
    corrente, precedente = dati_sett["righe"]
    assert corrente["tot_bloccate"] == 7 and corrente["n_bloccate"] == 2
    assert precedente["tot_bloccate"] == 2 and dati_sett["totale_bloccate"] == 9 and dati_sett["n_bloccate"] == 2
    [r] = report.puntualita_arretrato([LUN])
    # Arretrato a oggi (mercoledì): 6 righe scadute, 119 h (anche l'ordine consegnato con la riga ancora aperta);
    # ferme: la riga segnata e le due dell'ordine con nota = 9 h.
    assert (r["arretrato_righe"], r["bloccate_righe"], r["bloccate_ordini"]) == (6, 3, 2)
    assert r["bloccate_ore"] == 9 and r["bloccate_perc"] == 8


def test_pagine(dati, client, amministratore):
    client.force_login(amministratore)
    r = client.get(reverse("report:dashboard"))
    assert r.status_code == 200 and "Commesse bloccate: peso" in r.content.decode()
    assert r.context["peso_bloccate"]["n"] == 2
    pagina = client.get(reverse("pianificazione:pagina")).content.decode()
    assert 'id="bloccate"' in pagina and "nota bloccante" in pagina and "di cui bloccate" in pagina
    for nome in ("report:settimane", "report:puntualita"):
        r = client.get(reverse(nome))
        assert r.status_code == 200 and "di cui bloccate" in r.content.decode(), nome
        assert client.get(reverse(nome), {"formato": "xlsx"}).status_code == 200
