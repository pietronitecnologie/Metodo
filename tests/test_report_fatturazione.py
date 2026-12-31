"""Report «Dati per fatturazione»: commesse T, valore R, ticket, scorporate e conguaglio, mese per mese."""

import datetime as dt
import io
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from metodo.anagrafica.models import Articolo
from metodo.committenti.models import Committente
from metodo.core.permessi import F, permessi_di
from metodo.ordini.models import Ordine, RigaOrdine, StatoRiga
from metodo.report import servizi
from metodo.ticket.models import Ticket

pytestmark = pytest.mark.django_db
GEN, FEB = dt.date(2026, 1, 15), dt.date(2026, 2, 10)


def _ordine(numero, appendice, committente=None):
    extra = {"committente": committente} if committente else {}
    return Ordine.objects.create(serie="00040", numero=numero, appendice=appendice, anno=2026, **extra)


def _riga(o, n, articolo, qta, prezzo, consegna, **altro):
    return RigaOrdine.objects.create(
        ordine=o,
        n_riga=f"{n:07d}",
        articolo=articolo,
        qta=Decimal(qta),
        prezzo_unitario=None if prezzo is None else Decimal(prezzo),
        bolla_emessa=consegna is not None,
        data_consegna=consegna,
        **altro,
    )


@pytest.fixture
def dati(db):
    Articolo.objects.create(codice="A1", prezzo_riferimento=Decimal("3"))
    Articolo.objects.create(codice="A2")  # senza prezzo di riferimento: niente conguaglio
    t1, t2 = _ordine("1", "T"), _ordine("2", "T1")
    _riga(t1, 1, "A1", 10, "2", GEN)  # conguaglio +10
    _riga(t1, 2, "A2", 1, "5", FEB)  # stessa commessa anche a febbraio
    _riga(t2, 1, "A2", 1, "5", GEN)
    _riga(t2, 2, "A2", 1, "5", None)  # non consegnata: non conta
    r1 = _ordine("3", "R")
    _riga(r1, 1, "A2", 4, "2.5", GEN)  # 10 €
    _riga(r1, 2, "A1", 2, "4", GEN)  # 8 €, conguaglio -2
    _riga(r1, 3, "A2", 100, "1", GEN, stato=StatoRiga.ANNULLATA)  # annullata: niente
    _riga(r1, 4, "A1", 5, "3", FEB, scorporata=True)  # scorporata: 15 € da scorporare, fuori da R
    solo_scorporo = _ordine("4", "T")
    _riga(solo_scorporo, 1, "A2", 2, "7", GEN, scorporata=True)  # T con sole righe scorporate: non conta
    for giorno in (dt.datetime(2026, 1, 5, 9, 0), dt.datetime(2026, 1, 20, 9, 0), dt.datetime(2026, 3, 1, 9, 0)):
        Ticket.objects.create(titolo="x", aperto_il=timezone.make_aware(giorno))


def test_calcoli_mensili(dati):
    d = servizi.dati_fatturazione(2026)
    gen, feb, mar = d["mesi"][0], d["mesi"][1], d["mesi"][2]
    assert (gen.commesse_t, feb.commesse_t) == (2, 1)
    assert gen.valore_r == Decimal(18) and feb.valore_r == 0
    assert (gen.ticket, feb.ticket, mar.ticket) == (2, 0, 1)
    assert gen.valore_scorporate == Decimal(14) and feb.valore_scorporate == Decimal(15)
    assert (gen.conguaglio, gen.righe_conguaglio) == (Decimal(8), 2)  # +10 su T, -2 su R
    t = d["totale"]
    assert (t.commesse_t, t.valore_r, t.ticket, t.valore_scorporate, t.conguaglio) == (3, 18, 3, 29, 8)
    assert servizi.dati_fatturazione(2025)["totale"].ticket == 0


def test_limitato_al_cliente(dati):
    abb = Committente.objects.create(codice="ABB", nome="ABB")
    _riga(_ordine("9", "R", abb), 1, "A2", 1, "1000", GEN)
    Ticket.objects.create(titolo="abb", committente=abb, aperto_il=timezone.make_aware(dt.datetime(2026, 1, 9)))
    solo_abb = servizi.dati_fatturazione(2026, [abb.pk])["mesi"][0]
    assert (solo_abb.valore_r, solo_abb.ticket, solo_abb.commesse_t) == (Decimal(1000), 1, 0)
    assert servizi.dati_fatturazione(2026)["mesi"][0].valore_r == Decimal(1018)


def test_pagina_excel_e_permesso(client, dati):
    from openpyxl import load_workbook

    u = User.objects.create_user("fatture")
    client.force_login(u)
    assert client.get("/report/fatturazione/").status_code == 403
    u.user_permissions.set(permessi_di([F.REPORT_FATTURAZIONE]))
    client.force_login(User.objects.get(pk=u.pk))
    html = client.get("/report/fatturazione/?anno=2026").content.decode()
    assert "Dati per fatturazione" in html and "Gennaio" in html and "18,00 €" in html
    assert "/report/prezzi/" not in html  # il dettaglio del conguaglio solo a chi vede il controllo prezzi
    ws = load_workbook(io.BytesIO(client.get("/report/fatturazione/?anno=2026&formato=xlsx").content)).active
    assert [c.value for c in ws[1]][:5] == [
        "Mese",
        "Fatturato netto (bolle)",
        "Commesse T",
        "Valore commesse R",
        "Ticket",
    ]
    assert ws["A2"].value == "Gennaio 2026" and ws["C2"].value == 2 and ws["H2"].value == 8
    assert ws["A14"].value == "Totale 2026" and ws["E14"].value == 3
    assert "Fatturato netto" in html


def test_fatturato_netto_dalle_bolle(dati):
    from metodo.consegne.models import DDT, Consegna, RigaConsegnata

    cons = Consegna.objects.create(file_nome="c.txt", file_contenuto=b"")
    gen = DDT.objects.create(numero="10", anno=2026, data=dt.date(2026, 1, 31))
    feb = DDT.objects.create(numero="11", anno=2026, data=dt.date(2026, 2, 3))
    annullato = DDT.objects.create(numero="12", anno=2026, data=dt.date(2026, 1, 20), annullato_il=timezone.now())

    def in_bolla(numero, n_riga, ddt, prezzo=None):
        r = RigaOrdine.objects.get(ordine__numero=numero, n_riga=f"{n_riga:07d}")
        RigaConsegnata.objects.create(consegna=cons, riga=r, qta=r.qta, prezzo_unitario=prezzo, ddt=ddt)

    in_bolla("1", 1, gen, Decimal("2.5"))  # 10 × 2,50 = 25 (prezzo in bolla, non quello dell'ordine)
    in_bolla("3", 1, gen)  # senza prezzo in bolla: quello dell'ordine, 4 × 2,50 = 10
    in_bolla("3", 2, annullato, Decimal("9"))  # bolla annullata: niente
    in_bolla("3", 4, feb)  # riga scorporata: niente
    in_bolla("1", 2, feb)  # 1 × 5 = 5
    d = servizi.dati_fatturazione(2026)
    assert d["mesi"][0].fatturato_netto == Decimal(35) and d["mesi"][1].fatturato_netto == Decimal(5)
    assert d["totale"].fatturato_netto == Decimal(40)
