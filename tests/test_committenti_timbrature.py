"""Metodo v3: lavoratori, postazioni, aree e timbrature separati per cliente committente."""

import datetime as dt

import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from django.utils import timezone

from metodo.committenti.models import Committente
from metodo.core.models import Reparto
from metodo.core.utenti import profilo
from metodo.ordini.servizi import OperazioneNonConsentita
from metodo.timbrature import servizi
from metodo.timbrature.models import Lavoratore, Timbratura

from .aiuti import con_tutte_le_funzioni


@pytest.fixture
def due(db, amministratore):
    cache.clear()
    dmg = Committente.objects.get(predefinito=True)
    abb = con_tutte_le_funzioni(Committente.objects.create(codice="ABB", nome="ABB", colore="#e30613"))
    comune = Reparto.objects.create(codice="PLS", nome="Pulsanti")  # di tutti
    solo_abb = Reparto.objects.create(codice="ABB-CAB", nome="Cablaggi ABB")
    solo_abb.committenti.add(abb)
    mario = servizi.salva_lavoratore(
        amministratore, None, {"nome": "Mario", "cognome": "Rossi", "matricola": "M1", "committente": dmg.pk}
    )
    anna = servizi.salva_lavoratore(
        amministratore, None, {"nome": "Anna", "cognome": "Bianchi", "matricola": "M1", "committente": abb.pk}
    )  # stessa matricola, cliente diverso: ammessa
    servizi.imposta_codice(amministratore, mario.pk, "1111")
    servizi.imposta_codice(amministratore, anna.pk, "2222")
    ing_dmg = servizi.salva_postazione(amministratore, None, "Ingresso DMG", None, True, None, "RAP", dmg.pk)
    ing_abb = servizi.salva_postazione(amministratore, None, "Ingresso ABB", None, True, None, "RAP", abb.pk)
    return {
        "dmg": dmg,
        "abb": abb,
        "comune": comune,
        "solo_abb": solo_abb,
        "mario": mario,
        "anna": anna,
        "ing_dmg": ing_dmg,
        "ing_abb": ing_abb,
    }


def test_matricola_unica_per_committente(due, amministratore):
    with pytest.raises(OperazioneNonConsentita, match="già di un altro"):
        servizi.salva_lavoratore(
            amministratore, None, {"nome": "X", "cognome": "Y", "matricola": "m1", "committente": due["abb"].pk}
        )
    assert Lavoratore.objects.filter(matricola="M1").count() == 2


def test_alla_postazione_timbrano_solo_i_lavoratori_del_cliente(due):
    assert servizi.timbra_rapida(due["ing_abb"], "2222")["nome"] == "Anna Bianchi"
    with pytest.raises(OperazioneNonConsentita, match="non riconosciuto"):
        servizi.timbra_rapida(due["ing_abb"], "1111")  # Mario è di DMG
    assert servizi.timbra_rapida(due["ing_dmg"], "1111")["tipo"] == "ENT"


def test_aree_del_committente(due, amministratore):
    dmg, abb, solo_abb = due["dmg"], due["abb"], due["solo_abb"]
    assert list(servizi.reparti_del(dmg.pk)) == [due["comune"]]
    assert set(servizi.reparti_del(abb.pk)) == {due["comune"], solo_abb}
    with pytest.raises(OperazioneNonConsentita, match="aree di questo cliente"):
        servizi.salva_lavoratore(
            amministratore,
            due["mario"].pk,
            {"nome": "Mario", "cognome": "Rossi", "matricola": "M1", "reparto": solo_abb.pk},
        )
    with pytest.raises(OperazioneNonConsentita, match="aree di questo cliente"):
        servizi.salva_postazione(amministratore, None, "Banco", solo_abb.pk, True, None, None, dmg.pk)
    # All'ingresso di ABB si può scegliere anche l'area solo di ABB; a quello di DMG no.
    ing_abb = servizi.salva_postazione(amministratore, due["ing_abb"].pk, "Ingresso ABB", None, True, None, "SCE")
    ing_dmg = servizi.salva_postazione(amministratore, due["ing_dmg"].pk, "Ingresso DMG", None, True, None, "SCE")
    assert f"IRP:{solo_abb.pk}" in [a["tipo"] for a in servizi.identifica(ing_abb, "2222")["azioni"]]
    assert f"IRP:{solo_abb.pk}" not in [a["tipo"] for a in servizi.identifica(ing_dmg, "1111")["azioni"]]
    # Spostamento manuale: un'area di ABB non si assegna a un lavoratore di DMG.
    t0 = timezone.now() - dt.timedelta(hours=1)
    servizi.timbra(ing_dmg, "1111", "ENT", t0)
    servizi.timbra(ing_abb, "2222", "ENT", t0)
    with pytest.raises(OperazioneNonConsentita, match="non è un'area del cliente"):
        servizi.assegna_area(amministratore, [due["mario"].pk, due["anna"].pk], solo_abb.pk)
    assert servizi.assegna_area(amministratore, [due["anna"].pk], solo_abb.pk) == 1
    with pytest.raises(OperazioneNonConsentita, match="aree di questo cliente"):
        servizi.timbratura_manuale(amministratore, due["mario"].pk, "IRP", t0, solo_abb.pk, "prova")


def test_pagine_separate_per_committente(client, due, amministratore):
    t0 = timezone.now() - dt.timedelta(hours=1)
    servizi.timbra_rapida(due["ing_dmg"], "1111", t0)
    servizi.timbra_rapida(due["ing_abb"], "2222", t0)
    t_mario = Timbratura.objects.get(lavoratore=due["mario"])
    client.force_login(amministratore)
    # «Tutti i clienti»: tutti, con la colonna Cliente.
    html = client.get("/timbrature/lavoratori/").content.decode()
    assert "Rossi Mario" in html and "Bianchi Anna" in html and "<th>Cliente</th>" in html
    # Scelto ABB dal selettore: solo i suoi, ovunque.
    client.post("/committenti/scegli/", {"committente": due["abb"].pk, "torna": "/"})
    for url in (
        "/timbrature/lavoratori/",
        "/timbrature/in-impianto/",
        "/timbrature/",
        "/timbrature/cartellino/",
        "/timbrature/elenco/",
    ):
        html = client.get(url).content.decode()
        assert "Bianchi" in html and "Rossi" not in html, url
    html = client.get("/timbrature/postazioni/").content.decode()
    assert "Ingresso ABB" in html and "Ingresso DMG" not in html
    assert "Cablaggi ABB" in client.get("/timbrature/in-impianto/").content.decode()
    # Un utente assegnato solo ad ABB non apre né modifica i dati di DMG.
    profilo(amministratore).committenti.add(due["abb"])
    client.force_login(User.objects.get(pk=amministratore.pk))
    assert client.get(f"/timbrature/lavoratori/{due['mario'].pk}/").status_code == 404
    r = client.post("/timbrature/elenco/", {"azione": "annulla", "timbratura": t_mario.pk, "motivo": "x"}, follow=True)
    assert "non disponibile" in r.content.decode()
    assert Timbratura.objects.get(pk=t_mario.pk).annullata_il is None
    r = client.post(
        "/timbrature/in-impianto/", {"lavoratore": [due["mario"].pk], "reparto": due["comune"].pk}, follow=True
    )
    assert "non sono disponibili" in r.content.decode()
    # Lavoratore nuovo: va al committente dell'utente.
    client.post("/timbrature/lavoratori/nuovo/", {"nome": "Luca", "cognome": "Neri", "matricola": "M9", "attivo": "on"})
    assert Lavoratore.objects.get(matricola="M9").committente == due["abb"]
    r = client.post(
        "/timbrature/lavoratori/nuovo/",
        {"nome": "Ugo", "cognome": "Neri", "matricola": "M10", "committente": due["dmg"].pk},
        follow=True,
    )
    assert "non disponibile" in r.content.decode() and not Lavoratore.objects.filter(matricola="M10").exists()


def test_tavola_dei_presenti_e_trascinamento(client, due, amministratore, operatore):
    t0 = timezone.now() - dt.timedelta(hours=1)
    servizi.timbra_rapida(due["ing_dmg"], "1111", t0)
    servizi.timbra_rapida(due["ing_abb"], "2222", t0)
    client.force_login(amministratore)
    r = client.get("/timbrature/in-impianto/")
    tavole = {t["cliente"].codice: t for t in r.context["tavole"]}
    assert set(tavole) == {due["dmg"].codice, "ABB"}
    colonne_abb = [c["titolo"] for c in tavole["ABB"]["colonne"]]
    assert (
        colonne_abb[0] == "Senza area"
        and "Cablaggi ABB" in colonne_abb
        and colonne_abb[-2:] == ["Mensa e pausa", "Fai uscire"]
    )
    assert "Cablaggi ABB" not in [c["titolo"] for c in tavole[due["dmg"].codice]["colonne"]]  # aree per cliente
    assert [x.lavoratore for x in tavole["ABB"]["colonne"][0]["presenti"]] == [due["anna"]]
    # Trascinamento: un POST per lavoratore, risposta JSON.
    json_ = {"HTTP_ACCEPT": "application/json"}
    r = client.post("/timbrature/in-impianto/", {"lavoratore": due["anna"].pk, "reparto": due["solo_abb"].pk}, **json_)
    assert r.json() == {"ok": True, "spostati": 1, "messaggio": "1 lavoratore assegnato a Cablaggi ABB."}
    assert servizi.stato(due["anna"]).reparto_id == due["solo_abb"].pk
    r = client.post("/timbrature/in-impianto/", {"lavoratore": due["anna"].pk, "reparto": due["solo_abb"].pk}, **json_)
    assert r.json()["spostati"] == 0  # già lì: la carta torna indietro
    r = client.post("/timbrature/in-impianto/", {"lavoratore": due["mario"].pk, "reparto": due["solo_abb"].pk}, **json_)
    assert r.status_code == 400 and "non è un'area del cliente" in r.json()["messaggio"]
    client.post("/committenti/scegli/", {"committente": due["abb"].pk, "torna": "/"})
    r = client.get("/timbrature/in-impianto/")
    assert [t["cliente"] for t in r.context["tavole"]] == [due["abb"]]
    client.force_login(operatore)
    r = client.post("/timbrature/in-impianto/", {"lavoratore": due["anna"].pk, "reparto": ""}, **json_)
    assert r.status_code in (302, 403)


def test_solo_le_aree_segnate_in_impianto_ora(client, db):
    import datetime as dt

    from django.contrib.auth.models import User
    from django.utils import timezone

    from metodo.core.models import Reparto
    from metodo.core.permessi import applica_profilo
    from metodo.timbrature import servizi

    capo = User.objects.create_user("capo-aree")
    applica_profilo(capo, "Amministratore")
    capo = User.objects.get(pk=capo.pk)
    pul = Reparto.objects.create(codice="PLS", nome="Pulsanti")
    uff = Reparto.objects.create(codice="UFF", nome="Uffici", area_impianto=False)
    ing = servizi.salva_postazione(capo, None, "Ingresso", None, True)
    lav = servizi.salva_lavoratore(capo, None, {"nome": "Anna", "cognome": "Bianchi", "matricola": "A1"})
    servizi.imposta_codice(capo, lav.pk, "5555")
    servizi.timbra(ing, "5555", "ENT", timezone.now() - dt.timedelta(hours=1))
    client.force_login(capo)
    html = client.get("/timbrature/in-impianto/").content.decode()
    assert f'data-reparto="{pul.pk}"' in html and f'data-reparto="{uff.pk}"' not in html
    # Chi è in un reparto non segnato resta visibile, nella sua colonna (non finisce fra i «Senza area»).
    servizi.timbra(ing, "5555", f"IRP:{uff.pk}")
    html = client.get("/timbrature/in-impianto/").content.decode()
    assert f'data-reparto="{uff.pk}"' in html and "Senza area: <b>0</b>" in html
    # Il flag si vede e si cambia dalla lista dei reparti.
    assert "Area in «In impianto ora»" in client.get("/reparti/").content.decode()


def test_stesso_nome_di_postazione_per_clienti_diversi(due, amministratore):
    """«Ingresso» può esistere per ogni cliente; due «Ingresso» nello stesso cliente no."""
    a = servizi.salva_postazione(amministratore, None, "Ingresso", None, True, None, "RAP", due["dmg"].pk)
    b = servizi.salva_postazione(amministratore, None, "Ingresso", None, True, None, "RAP", due["abb"].pk)
    assert a.pk != b.pk and a.committente_id != b.committente_id
    with pytest.raises(OperazioneNonConsentita, match="ha già una postazione"):
        servizi.salva_postazione(amministratore, None, "ingresso", None, True, None, "RAP", due["abb"].pk)
    # Spostando una postazione su un cliente che ha già quel nome: rifiutato
    with pytest.raises(OperazioneNonConsentita, match="ha già una postazione"):
        servizi.salva_postazione(amministratore, a.pk, "Ingresso", None, True, None, "RAP", due["abb"].pk)
