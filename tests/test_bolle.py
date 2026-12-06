"""Bolle (DDT) emesse da Metodo: numerazioni, intestazioni dalle anagrafiche, stampa e annullamento."""

import datetime as dt

import pytest

from metodo.anagrafica.models import Articolo
from metodo.committenti.models import Committente
from metodo.configurazione import servizi as config
from metodo.consegne import bolle, servizi
from metodo.consegne.models import DDT, ContatoreBolle, NumerazioneBolle, RigaConsegnata
from metodo.ordini import servizi as ordini
from metodo.ordini.models import StatoOrdine
from metodo.ordini.servizi import OperazioneNonConsentita

OGGI = dt.date.today()


@pytest.fixture
def anagrafiche(db):
    for k, v in {
        "nome_fornitore": "Fornitore",
        "ragione_sociale": "Fornitore S.r.l.",
        "indirizzo": "Via Roma 1",
        "cap": "20100",
        "citta": "Milano",
        "provincia": "MI",
        "partita_iva": "01234567890",
    }.items():
        config.scrivi(f"azienda.{k}", v)
    config.invalida_cache()
    dmg = Committente.objects.get(predefinito=True)
    dmg.ragione_sociale, dmg.indirizzo, dmg.cap, dmg.citta, dmg.provincia = (
        "DMG S.p.A.",
        "Via Po 5",
        "10100",
        "Torino",
        "TO",
    )
    dmg.dest_indirizzo, dmg.dest_citta = "Strada del magazzino 9", "Chieri"
    dmg.save()
    return dmg


@pytest.fixture
def consegnate(ordine, operatore):
    ordini.cambia_stato(ordine.pk, StatoOrdine.IN_SPEDIZIONE, operatore)
    Articolo.objects.create(codice="ART-A", descrizione="Pulsante rosso\nseconda riga")
    c = servizi.consegna(operatore, ordini_ids=[ordine.pk])
    return list(c.righe.values_list("pk", flat=True))


@pytest.fixture
def numerazione(amministratore):
    return bolle.salva_numerazione(
        amministratore, None, {"nome": "Bolle", "formato": "{numero}/{anno}", "predefinita": True}
    )


def test_emissione_con_numerazione_e_intestazioni(anagrafiche, consegnate, numerazione, operatore, amministratore):
    bolle.imposta_ultimo(amministratore, numerazione.pk, OGGI.year, 119)  # fino al 119 con un altro programma
    assert bolle.prossimo_numero(numerazione, OGGI.year) == f"120/{OGGI.year}"
    d = bolle.emetti(
        operatore, consegnate, numerazione.pk, OGGI, {"causale": "Conto lavorazione", "colli": "3", "peso": "12,5"}
    )
    assert (d.numero, d.progressivo, d.origine, d.colli, float(d.peso)) == (f"120/{OGGI.year}", 120, "DUM", 3, 12.5)
    assert d.mittente["ragione_sociale"] == "Fornitore S.r.l." and d.mittente["partita_iva"] == "01234567890"
    assert d.destinatario["ragione_sociale"] == "DMG S.p.A." and d.destinazione["citta"] == "Chieri"
    assert [r["articolo"] for r in d.righe_bolla] == ["ART-A", "ART-B"]
    assert d.righe_bolla[0]["descrizione"] == "Pulsante rosso" and d.righe_bolla[0]["qta"] == "10"
    assert not servizi.righe_senza_ddt().exists()
    assert ContatoreBolle.objects.get(numerazione=numerazione, anno=OGGI.year).ultimo == 120
    with pytest.raises(OperazioneNonConsentita, match="più basso"):
        bolle.imposta_ultimo(amministratore, numerazione.pk, OGGI.year, 50)
    # Le anagrafiche cambiano dopo: la bolla resta com'era (intestazioni fotografate).
    anagrafiche.ragione_sociale = "DMG nuova"
    anagrafiche.save()
    d.refresh_from_db()
    assert d.destinatario["ragione_sociale"] == "DMG S.p.A."
    # Le proposte della bolla successiva vengono da questa.
    assert bolle.dati_trasporto_proposti(anagrafiche.pk)["causale"] == "Conto lavorazione"


def test_annullamento_libera_le_righe_e_non_riusa_il_numero(anagrafiche, consegnate, numerazione, operatore):
    d = bolle.emetti(operatore, consegnate, numerazione.pk, OGGI)
    with pytest.raises(OperazioneNonConsentita, match="motivo"):
        bolle.annulla(operatore, d.pk, "")
    bolle.annulla(operatore, d.pk, "colli sbagliati")
    d.refresh_from_db()
    assert d.annullato and len(d.righe_bolla) == 2  # la stampa resta, con la scritta ANNULLATA
    assert RigaConsegnata.objects.filter(ddt__isnull=True).count() == 2
    nuova = bolle.emetti(operatore, consegnate, numerazione.pk, OGGI)
    assert nuova.numero == f"2/{OGGI.year}"


def test_controlli_di_emissione(anagrafiche, consegnate, numerazione, operatore, amministratore, cliente):
    with pytest.raises(OperazioneNonConsentita, match="Seleziona"):
        bolle.emetti(operatore, [], numerazione.pk, OGGI)
    with pytest.raises(OperazioneNonConsentita, match="permessi"):
        bolle.emetti(cliente, consegnate, numerazione.pk, OGGI)
    # Numerazione di un altro cliente: non disponibile.
    abb = Committente.objects.create(codice="ABB", nome="ABB")
    altra = bolle.salva_numerazione(
        amministratore, None, {"nome": "Bolle ABB", "formato": "A{numero}", "committente": abb.pk}
    )
    with pytest.raises(OperazioneNonConsentita, match="non disponibile"):
        bolle.emetti(operatore, consegnate, altra.pk, OGGI)
    # Anagrafica del cliente incompleta: niente bolla.
    anagrafiche.indirizzo = ""
    anagrafiche.save()
    with pytest.raises(OperazioneNonConsentita, match=r"anagrafica di .* incompleta"):
        bolle.emetti(operatore, consegnate, numerazione.pk, OGGI)
    # Numerazioni: formato con {numero}, formati diversi, una predefinita per cliente.
    with pytest.raises(OperazioneNonConsentita, match=r"\{numero\}"):
        bolle.salva_numerazione(amministratore, None, {"nome": "X", "formato": "B"})
    with pytest.raises(OperazioneNonConsentita, match="stesso formato"):
        bolle.salva_numerazione(amministratore, None, {"nome": "Y", "formato": "{numero}/{anno}"})
    seconda = bolle.salva_numerazione(amministratore, None, {"nome": "Z", "formato": "Z{numero}", "predefinita": True})
    assert NumerazioneBolle.objects.get(pk=numerazione.pk).predefinita is False and seconda.predefinita
    with pytest.raises(OperazioneNonConsentita, match="permessi"):
        bolle.salva_numerazione(operatore, None, {"nome": "W", "formato": "W{numero}"})


def test_pagine_delle_bolle(client, anagrafiche, consegnate, numerazione, operatore, amministratore):
    client.force_login(operatore)
    html = client.get("/consegne/bolle/").content.decode()
    assert "DMG S.p.A." in html and "Fornitore S.r.l." in html and f"prossima 1/{OGGI.year}" in html
    assert "Strada del magazzino 9" in html
    r = client.post(
        "/consegne/bolle/",
        {
            "cliente": anagrafiche.pk,
            "riga": consegnate,
            "numerazione": numerazione.pk,
            "data": OGGI.isoformat(),
            "causale": "Vendita",
            "porto": "Franco",
            "trasporto_a_cura": "Vettore",
            "vettore": "Corriere Rapido",
        },
    )
    d = DDT.objects.get()
    assert r.status_code == 302 and r["Location"] == f"/consegne/bolle/{d.pk}/"
    stampa = client.get(f"/consegne/bolle/{d.pk}/").content.decode()
    assert "DOCUMENTO DI TRASPORTO" in stampa and f"1/{OGGI.year}" in stampa and "Corriere Rapido" in stampa
    assert (
        "Via Roma 1" in stampa and "DMG S.p.A." in stampa and "Pulsante rosso" in stampa and "ANNULLATA" not in stampa
    )
    assert "Firma del destinatario" in stampa
    client.post(f"/consegne/bolle/{d.pk}/annulla/", {"motivo": "errore"})
    assert "ANNULLATA" in client.get(f"/consegne/bolle/{d.pk}/").content.decode()
    # Numerazioni: solo con il permesso.
    assert client.get("/consegne/bolle/numerazioni/").status_code == 403
    client.force_login(amministratore)
    client.post(
        "/consegne/bolle/numerazioni/",
        {"azione": "ultimo", "numerazione": numerazione.pk, "anno": OGGI.year, "ultimo": 40},
    )
    html = client.get("/consegne/bolle/numerazioni/").content.decode()
    assert f"la prossima sarà <b>41/{OGGI.year}</b>" in html
    # Anagrafica del cliente dal modulo dei committenti.
    r = client.post(
        f"/committenti/{anagrafiche.pk}/",
        {
            "codice": "DMG",
            "nome": "DMG",
            "colore": "#2f74f0",
            "attivo": "on",
            "ragione_sociale": "DMG S.p.A.",
            "indirizzo": "Via Po 5",
            "cap": "10100",
            "citta": "Torino",
            "provincia": "to",
            "nazione": "",
            "dest_indirizzo": "",
        },
    )
    assert r.status_code == 302, r.content.decode()[-3000:]
    anagrafiche.refresh_from_db()
    assert (anagrafiche.provincia, anagrafiche.nazione, anagrafiche.dest_indirizzo) == ("TO", "IT", "")


def test_righe_storiche_senza_ddt_tolte_dalle_pagine(client, anagrafiche, consegnate, operatore):
    import datetime as dt
    from io import StringIO

    from django.core.management import call_command

    from metodo.ordini.models import RigaOrdine

    # Le due righe consegnate: una nel 2025, una nel 2026.
    righe = RigaConsegnata.objects.filter(pk__in=consegnate).order_by("pk")
    RigaOrdine.objects.filter(pk=righe[0].riga_id).update(data_consegna=dt.date(2025, 11, 30))
    RigaOrdine.objects.filter(pk=righe[1].riga_id).update(data_consegna=dt.date(2026, 1, 15))
    out = StringIO()
    call_command("chiudi_righe_senza_ddt", "--prova", stdout=out)
    assert "1 (in 1 ordini)" in out.getvalue() and servizi.righe_senza_ddt().count() == 2
    call_command("chiudi_righe_senza_ddt", stdout=StringIO())
    assert list(servizi.righe_senza_ddt().values_list("pk", flat=True)) == [righe[1].pk]
    client.force_login(operatore)
    html = client.get("/consegne/bolle/").content.decode()
    assert html.count('name="riga"') == 1
    # Una riga chiusa non si può mettere in un DDT nemmeno forzando il modulo.
    with pytest.raises(OperazioneNonConsentita):
        servizi.registra_ddt("55", OGGI, [righe[0].pk], operatore)
    call_command("chiudi_righe_senza_ddt", "--riapri", stdout=StringIO())
    assert servizi.righe_senza_ddt().count() == 2
