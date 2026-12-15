"""Importazione ordini → scheda Ordine manuale: l'ordine passa dall'importazione e compare nei file elaborati."""

import pytest
from django.contrib.auth.models import User

from metodo.core.permessi import applica_profilo
from metodo.importazione.models import FileImportato, OrigineFile, StatoFile
from metodo.ordini.models import Ordine, OrigineRiga, RigaOrdine

from .test_importazione import file_txt, importa, riga

pytestmark = pytest.mark.django_db
URL = "/importazione/manuale/"


@pytest.fixture
def capo(client):
    u = User.objects.create_user("capo")
    applica_profilo(u, "Caporeparto")
    client.force_login(u)
    return u


def _dati(**extra):
    dati = {
        "serie": "1",
        "numero": "4400",
        "appendice": "",
        "anno": "2026",
        "cliente": "C01",
        "scadenza_ordine": "2026-12-20",
        "articolo": ["ART-A", "ART-B", ""],
        "variante": ["V1", "", ""],
        "qta": ["3", "12,5", ""],
        "prezzo": ["10,20", "", ""],
        "scadenza": ["", "2026-12-18", ""],
    }
    dati.update(extra)
    return dati


def test_scheda_nella_pagina_importazione(client, capo):
    html = client.get("/importazione/?scheda=manuale").content.decode()
    assert "Ordine manuale" in html and 'action="/importazione/manuale/"' in html
    assert "Carica file" in html


def test_crea_ordine_manuale_e_lo_elenca_nei_file(client, capo):
    r = client.post(URL, _dati())
    ordine = Ordine.objects.get()
    assert r.status_code == 302 and r.url == f"/ordini/{ordine.pk}/"
    assert (ordine.serie, ordine.numero, ordine.anno, ordine.cliente) == ("00001", "0004400", 2026, "C01")
    assert str(ordine.data_scadenza) == "2026-12-18"
    righe = list(RigaOrdine.objects.order_by("n_riga"))
    assert [(r.n_riga, r.articolo, r.variante, float(r.qta)) for r in righe] == [
        ("0000001", "ART-A", "V1", 3.0),
        ("0000002", "ART-B", "", 12.5),
    ]
    assert all(r.origine == OrigineRiga.MANUALE for r in righe)
    file = FileImportato.objects.get()
    assert file.origine == OrigineFile.MANUALE and file.stato == StatoFile.IMPORTATO and file.caricato_da == capo
    html = client.get("/importazione/").content.decode()
    assert "Ordine manuale 00001.0004400-2026.txt" in html


def test_ordine_esistente_rifiutato(client, capo):
    importa(file_txt(riga(ordine="0004400")))  # serie 00040, anno 2024
    prima = (Ordine.objects.count(), RigaOrdine.objects.count(), FileImportato.objects.count())
    r = client.post(URL, _dati(serie="40", anno="2024"))
    assert r.status_code == 400 and "esiste già" in r.content.decode()
    assert (Ordine.objects.count(), RigaOrdine.objects.count(), FileImportato.objects.count()) == prima


@pytest.mark.parametrize(
    ("extra", "errore"),
    [
        ({"qta": ["abc", "1", ""]}, "non è un numero"),
        ({"qta": ["0", "1", ""]}, "maggiore di zero"),
        (
            {"articolo": ["", "", ""], "variante": ["", "", ""], "qta": ["", "", ""], "prezzo": ["", "", ""]},
            "almeno una",
        ),
        ({"articolo": ["A@B", "ART-B", ""]}, "non è ammesso"),
        ({"scadenza_ordine": ""}, "manca la scadenza"),
    ],
)
def test_righe_non_valide_non_salvano_niente(client, capo, extra, errore):
    r = client.post(URL, _dati(**extra))
    html = r.content.decode()
    assert r.status_code == 400 and errore in html
    assert 'value="4400"' in html  # i dati inseriti restano nel modulo
    assert not Ordine.objects.exists() and not FileImportato.objects.exists()


def test_permessi(client):
    op = User.objects.create_user("op")
    applica_profilo(op, "Cliente")
    client.force_login(op)
    assert client.post(URL, _dati()).status_code == 403
    assert not Ordine.objects.exists()


def test_maiuscole_e_solo_cifre(client, capo):
    r = client.post(
        URL,
        _dati(appendice="t1", cliente="c01", articolo=["art-a", "", ""], variante=["v1", "", ""], qta=["3", "", ""]),
    )
    ordine = Ordine.objects.get()
    assert r.status_code == 302 and (ordine.appendice, ordine.cliente) == ("T1", "C01")
    assert list(ordine.righe.values_list("articolo", "variante")) == [("ART-A", "V1")]
    for campo, valore in (("serie", "A1"), ("numero", "44-00")):
        r = client.post(URL, _dati(**{"numero": "4401", campo: valore}))
        assert r.status_code == 400 and "solo numeri" in r.content.decode(), campo
    html = client.get("/importazione/?scheda=manuale").content.decode()
    assert html.count("data-solo-cifre") >= 2 and 'name="appendice"' in html
