"""Ordinamento e filtri delle colonne fatti dal server sull'intero elenco (anche oltre la prima pagina)."""

import datetime as dt

import pytest
from django.utils import timezone

from metodo.core.colonne import corrisponde, regex_jolly
from metodo.ticket import servizi
from metodo.ticket.models import Stato, Ticket

pytestmark = pytest.mark.django_db


def test_jolly():
    assert regex_jolly("abc") is None
    assert corrisponde("05/11/2026 10:30", "*/11/*") and not corrisponde("05/12/2026", "*/11/*")
    assert corrisponde("ABC-1", "ab*") and not corrisponde("XABC", "ab*") and corrisponde("XABC", "ab")


def _ticket(utente, titolo, giorno, stato=Stato.APERTO):
    t = servizi.apri(utente, titolo=titolo)
    momento = timezone.make_aware(dt.datetime.combine(giorno, dt.time(10)))
    Ticket.objects.filter(pk=t.pk).update(aperto_il=momento, stato=stato)
    return t


def _titoli(html, prefisso="T-"):
    import re

    return re.findall(rf">({prefisso}\d+)</a>", html)


def test_ticket_ordinati_e_filtrati_su_tutte_le_pagine(client, caporeparto):
    for i in range(60):  # più di una pagina (50)
        _ticket(caporeparto, f"T-{i:02d}", dt.date(2026, 10 + i % 2, 1 + i % 28), Stato.CHIUSO)
    client.force_login(caporeparto)
    asc = client.get("/ticket/", {"stato": "", "ordina": "titolo"}).content.decode()
    assert _titoli(asc)[:2] == ["T-00", "T-01"] and 'data-dm-campo="titolo"' in asc
    desc = client.get("/ticket/", {"stato": "", "ordina": "-titolo"}).content.decode()
    assert _titoli(desc)[:2] == ["T-59", "T-58"]
    novembre = client.get("/ticket/", {"stato": "", "f_aperto": "*/11/*"}).content.decode()
    assert "30 ticket" in novembre and all(int(t[2:]) % 2 == 1 for t in _titoli(novembre))
    chiusi = client.get("/ticket/", {"stato": "", "f_stato": "chius*"}).content.decode()
    assert "60 ticket" in chiusi
    nessuno = client.get("/ticket/", {"stato": "", "f_stato": "aperto"}).content.decode()
    assert "0 ticket" in nessuno
    assert client.get("/ticket/", {"stato": "", "f_ordine": "40.*", "ordina": "-ordine"}).status_code == 200
    assert client.get("/ticket/", {"stato": "", "ordine": "40.0004300-2026"}).status_code == 200


PAGINE = [
    ("/ordini/", {"articolo": "ART"}, "metodo.ordini.views", "COLONNE_ORDINI"),
    ("/ordini/articoli/", {"articolo": "ART"}, "metodo.ordini.views", "COLONNE_ARTICOLI"),
    ("/registro/", {}, "metodo.registro.views", "COLONNE_ATTIVITA"),
    ("/registro/", {"area": "EML"}, "metodo.registro.views", "_colonne_email"),
    ("/importazione/", {}, "metodo.importazione.views", "_colonne_file"),
    ("/importazione/problemi/", {}, "metodo.importazione.views", "_colonne_problemi"),
    ("/tracciatura/", {}, "metodo.tracciatura.views", "COLONNE"),
    ("/report/prezzi/", {}, "metodo.report.views", "COLONNE_PREZZI"),
    ("/report/prezzi/", {"origine": "bolle"}, "metodo.report.views", "COLONNE_PREZZI"),
    ("/consegne/storico/", {}, "metodo.consegne.views", "COLONNE_CONSEGNE"),
    ("/consegne/ddt/storico/", {}, "metodo.consegne.views", "COLONNE_DDT"),
    ("/ticket/", {"stato": ""}, "metodo.ticket.views", "COLONNE"),
    *[
        (f"/magazzino/{url}/", {}, "metodo.magazzino.views", f"COLONNE.{chiave}")
        for url, chiave in [
            ("componenti", "componenti"),
            ("articoli", "articoli"),
            ("inventario", "inventario"),
            ("distinte", "distinte"),
            ("ddt", "ddt"),
            ("ddt/materiali", "materiali"),
        ]
    ],
]


def _colonne(modulo, nome):
    import importlib

    m = importlib.import_module(modulo)
    base, _, chiave = nome.partition(".")
    valore = getattr(m, base)
    valore = valore() if callable(valore) else valore
    return valore[chiave] if chiave else valore


@pytest.mark.parametrize(("url", "base", "modulo", "nome"), PAGINE)
def test_ogni_colonna_si_ordina_e_si_filtra(admin_client, url, base, modulo, nome):
    from metodo.registro.models import Area

    if base.get("area") == "EML":
        base = {"area": Area.EMAIL}
    for campo in _colonne(modulo, nome):
        for parametri in ({"ordina": campo}, {"ordina": f"-{campo}"}, {f"f_{campo}": "*1*"}, {f"f_{campo}": "a"}):
            r = admin_client.get(url, {**base, **parametri})
            assert r.status_code == 200, (url, parametri)
    pagina = admin_client.get(url, base).content.decode()
    assert 'data-dm-url="' in pagina and "data-dm-campo=" in pagina, url


def test_ordini_ordinati_su_tutte_le_pagine(admin_client, db):
    from decimal import Decimal

    from metodo.committenti.models import Committente
    from metodo.ordini.models import Ordine, RigaOrdine

    c = Committente.objects.get(predefinito=True)
    for i in range(60):
        o = Ordine.objects.create(committente=c, serie="00040", numero=f"{i:07d}", anno=2026)
        RigaOrdine.objects.create(ordine=o, n_riga="0000001", articolo="ART-A", qta=Decimal(1 + i), prezzo_unitario=1)
    desc = admin_client.get("/ordini/", {"articolo": "ART", "ordina": "-pezzi"}).content.decode()
    assert desc.index("40.0000059-2026") < desc.index("40.0000058-2026") and "40.0000000-2026" not in desc
    jolly = admin_client.get("/ordini/", {"articolo": "ART", "f_ordine": "*.000005*"}).content.decode()
    assert "40.0000055-2026" in jolly and "40.0000040-2026" not in jolly
    # la paginazione conserva ordinamento e filtri di colonna
    assert "ordina=-pezzi" in desc and "pagina=2" in desc
