# ruff: noqa: E501  (URL e dati di prova lunghi)
"""Timbrature: calcolo dei turni, codici personali, postazioni, correzioni, presenze e costi per reparto."""

import datetime as dt
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from django.utils import timezone

from metodo.core.models import Reparto
from metodo.core.permessi import applica_profilo
from metodo.ordini.servizi import OperazioneNonConsentita
from metodo.timbrature import calcolo, servizi
from metodo.timbrature.models import Lavoratore, Timbratura, TipoTimbratura

T = TipoTimbratura
G = dt.date(2026, 3, 10)


def _ora(h: int, m: int = 0, giorno: dt.date = G) -> dt.datetime:
    return dt.datetime.combine(giorno, dt.time(h, m), tzinfo=dt.UTC)


def _e(h, m, tipo, rep=None, giorno=G):
    return calcolo.Evento(_ora(h, m, giorno), tipo, rep)


# --------------------------------------------------------------------------------------------- calcolo
def test_giornata_con_reparti_e_mensa():
    eventi = [
        _e(8, 0, "ENT"),
        _e(8, 5, "IRP", 1),
        _e(12, 0, "IME"),
        _e(12, 30, "FME"),  # alla fine della mensa si torna al reparto 1
        _e(14, 0, "IRP", 2),
        _e(17, 0, "USC"),
    ]
    [t], stato = calcolo.calcola(eventi, _ora(20))
    assert t.per_reparto == {1: (3 * 60 + 55 + 90) * 60, 2: 3 * 3600}
    assert (t.non_assegnato, t.mensa, t.pausa) == (5 * 60, 30 * 60, 0)
    assert t.lavorato == 8.5 * 3600 and t.presenza == 9 * 3600 and not t.anomalie
    assert not stato.presente


def test_turno_in_corso_e_di_notte():
    eventi = [_e(22, 0, "ENT"), _e(22, 10, "IRP", 1)]
    adesso = _ora(2, 0, G + dt.timedelta(days=1))
    [t], stato = calcolo.calcola(eventi, adesso)
    assert t.in_corso and t.giorno == G and t.per_reparto[1] == (3 * 60 + 50) * 60
    assert stato.presente and stato.reparto_id == 1


def test_anomalie():
    # uscita dimenticata: il turno si chiude all'ultima timbratura
    [t], _ = calcolo.calcola([_e(8, 0, "ENT"), _e(9, 0, "IRP", 1)], _ora(9, 0, G + dt.timedelta(days=2)))
    assert t.anomalie == ["uscita mancante"] and t.lavorato == 3600
    # il giorno dopo si rientra: due turni distinti
    eventi = [
        _e(8, 0, "ENT"),
        _e(8, 0, "ENT", giorno=G + dt.timedelta(days=1)),
        _e(16, 0, "USC", giorno=G + dt.timedelta(days=1)),
    ]
    t1, t2 = calcolo.calcola(eventi, _ora(20, 0, G + dt.timedelta(days=1)))[0]
    assert "uscita mancante" in t1.anomalie and t2.lavorato == 8 * 3600
    [t], _ = calcolo.calcola([_e(8, 0, "ENT"), _e(9, 0, "ENT"), _e(10, 0, "USC")], _ora(12))
    # L'ora dell'anomalia è quella italiana (le 9:00 UTC di marzo sono le 10:00 in Italia).
    assert t.anomalie == ["entrata doppia alle 10:00"] and t.lavorato == 2 * 3600
    [t], _ = calcolo.calcola([_e(8, 0, "IRP", 1), _e(10, 0, "USC")], _ora(12))
    assert t.anomalie == ["entrata mancante"] and t.per_reparto[1] == 2 * 3600


# ---------------------------------------------------------------------------------------------- fixture
@pytest.fixture
def capo(db):
    u = User.objects.create_user("capo-tim")
    applica_profilo(u, "Amministratore")
    return User.objects.get(pk=u.pk)


@pytest.fixture
def impianto(db, capo):
    cache.clear()
    pulsanti = Reparto.objects.create(codice="PLS", nome="Pulsanti")
    cablaggi = Reparto.objects.create(codice="CAB", nome="Cablaggi")
    ingresso = servizi.salva_postazione(capo, None, "Ingresso", None, True)
    post_pls = servizi.salva_postazione(capo, None, "Banco pulsanti", pulsanti.pk, True)
    mario = servizi.salva_lavoratore(
        capo, None, {"nome": "Mario", "cognome": "Rossi", "matricola": "M1", "costo_orario": "20"}
    )
    servizi.imposta_codice(capo, mario.pk, "1234")
    return {"pulsanti": pulsanti, "cablaggi": cablaggi, "ingresso": ingresso, "pls": post_pls, "mario": mario}


# ----------------------------------------------------------------------------------------- codici
def test_codici_personali(impianto, capo):
    mario = impianto["mario"]
    mario.refresh_from_db()
    assert mario.codice_impronta and "1234" not in mario.codice_impronta  # mai in chiaro
    assert servizi.lavoratore_da_codice("1234") == mario
    nuovo = servizi.genera_codice(capo, mario.pk)
    assert len(nuovo) == 6 and nuovo.isdigit()
    assert servizi.lavoratore_da_codice("1234") is None and servizi.lavoratore_da_codice(nuovo) == mario
    luigi = servizi.salva_lavoratore(capo, None, {"nome": "Luigi", "cognome": "Verdi", "matricola": "M2"})
    with pytest.raises(OperazioneNonConsentita, match="già di un altro"):
        servizi.imposta_codice(capo, luigi.pk, nuovo)
    with pytest.raises(OperazioneNonConsentita, match="da 4 a 10 cifre"):
        servizi.imposta_codice(capo, luigi.pk, "12a")
    with pytest.raises(OperazioneNonConsentita, match="matricola m1 è già"):
        servizi.salva_lavoratore(capo, None, {"nome": "X", "cognome": "Y", "matricola": "m1"})
    luigi.attivo = False
    luigi.save()
    servizi.imposta_codice(capo, luigi.pk, "5555")
    assert servizi.lavoratore_da_codice("5555") is None  # non attivo: non timbra


def test_codice_in_chiaro_cifrato(impianto, capo):
    mario = impianto["mario"]
    mario.refresh_from_db()
    assert "1234" not in mario.codice_cifrato and servizi.codice_in_chiaro(mario) == "1234"
    assert not hasattr(mario.history.first(), "codice_cifrato")  # i codici passati non restano nello storico
    nuovo = servizi.genera_codice(capo, mario.pk)
    mario.refresh_from_db()
    assert servizi.codice_in_chiaro(mario) == nuovo
    # Codice impostato prima della copia cifrata (o chiave cambiata): non leggibile, si rigenera.
    type(mario).objects.filter(pk=mario.pk).update(codice_cifrato="")
    mario.refresh_from_db()
    assert servizi.codice_in_chiaro(mario) is None and servizi.lavoratore_da_codice(nuovo) == mario
    type(mario).objects.filter(pk=mario.pk).update(codice_cifrato="non-valido")
    mario.refresh_from_db()
    assert servizi.codice_in_chiaro(mario) is None


def test_badge_professionali_dei_lavoratori(client, impianto, capo, caporeparto):
    mario = impianto["mario"]
    luigi = servizi.salva_lavoratore(capo, None, {"nome": "Luigi", "cognome": "Verdi", "matricola": "M2"})
    anna = servizi.salva_lavoratore(capo, None, {"nome": "Anna", "cognome": "Bianchi", "matricola": "M3"})
    badge = servizi.genera_badge(capo, luigi.pk)  # Luigi: nessun codice personale, ma un badge
    client.force_login(capo)
    elenco = client.get("/timbrature/lavoratori/").content.decode()
    assert "<code>1234</code>" in elenco and "Badge selezionati" in elenco
    scheda = client.get(f"/timbrature/lavoratori/{mario.pk}/").content.decode()
    assert "1234" in scheda and f"/timbrature/lavoratori/badge/?lav={mario.pk}" in scheda
    url = f"/timbrature/lavoratori/badge/?lav={mario.pk}&lav={luigi.pk}&lav={anna.pk}&formato=a4&retro=1"
    r = client.get(url)
    html = r.content.decode()
    assert r["Cache-Control"] == "no-store"
    assert 'data-valore="1234"' in html and f'data-valore="{badge.valore}"' in html
    assert "ROSSI" in html.upper() and "Matricola <b>M1</b>" in html and "Pulsanti" not in html
    assert "Bianchi Anna" in html and "Senza badge" in html  # Anna: né codice né badge
    assert html.count('class="foglio"') == 2 and "Badge personale" in html and "non cedibile" in html
    tessere = client.get(f"/timbrature/lavoratori/badge/?lav={mario.pk}").content.decode()
    assert 'class="anteprima tessera"' in tessere and "non cedibile" not in tessere
    # Un solo simbolo per badge: QR (predefinito) oppure codice a barre.
    assert 'class="badge solo-qr"' in tessere and '<div class="piede">' not in tessere
    assert "Cliente <b>" not in tessere  # il cliente committente non va sul badge
    barre = client.get(f"/timbrature/lavoratori/badge/?lav={mario.pk}&simbolo=barre").content.decode()
    assert 'class="badge solo-barre"' in barre and '<div class="qr">' not in barre and '<div class="piede">' in barre
    assert client.get("/timbrature/lavoratori/badge/").status_code == 302
    assert client.get("/timbrature/lavoratori/badge/?lav=999999").status_code == 404
    client.force_login(caporeparto)
    assert client.get(f"/timbrature/lavoratori/badge/?lav={mario.pk}").status_code == 403
    assert "1234" not in client.get("/timbrature/lavoratori/").content.decode()


# ------------------------------------------------------------------------------------------ postazioni
def test_regole_alle_postazioni(impianto):
    ing, pls = impianto["ingresso"], impianto["pls"]
    pul, cab = impianto["pulsanti"], impianto["cablaggi"]
    assert [a["tipo"] for a in servizi.identifica(ing, "1234")["azioni"]] == [
        "ENT",
        *sorted(
            [f"IRP:{cab.pk}", f"IRP:{pul.pk}"], key=lambda x: {f"IRP:{pul.pk}": pul.nome, f"IRP:{cab.pk}": cab.nome}[x]
        ),
    ]
    adesso = timezone.now() - dt.timedelta(hours=3)
    servizi.timbra(ing, "1234", "ENT", adesso)
    with pytest.raises(OperazioneNonConsentita, match="non è possibile"):
        servizi.timbra(ing, "1234", "ENT", adesso + dt.timedelta(minutes=1))
    servizi.timbra(pls, "1234", "IRP", adesso + dt.timedelta(minutes=5))
    assert servizi.identifica(ing, "1234")["stato"] == "Al lavoro in Pulsanti"
    servizi.timbra(ing, "1234", "IME", adesso + dt.timedelta(hours=1))
    assert [a["tipo"] for a in servizi.identifica(ing, "1234")["azioni"]] == ["FME"]
    servizi.timbra(ing, "1234", "FME", adesso + dt.timedelta(hours=1, minutes=30))
    assert servizi.stato(impianto["mario"]).reparto_id == pul.pk  # riprende il reparto
    servizi.timbra(ing, "1234", "USC", adesso + dt.timedelta(hours=2))
    t = Timbratura.objects.get(tipo="IRP")
    assert t.reparto == pul and t.postazione == pls


def test_postazione_di_area_entra_cambia_reparto_e_chiede_solo_dentro(impianto, capo):
    pls, pul = impianto["pls"], impianto["pulsanti"]
    cab_post = servizi.salva_postazione(capo, None, "Banco cablaggi", impianto["cablaggi"].pk, True)
    mario = impianto["mario"]
    # Fuori: la prima lettura in un'area registra subito entrata e inizio lavoro lì (senza chiedere).
    r = servizi.identifica(pls, "1234")
    assert r["registrata"] and "entrata e inizio lavoro – Pulsanti" in r["messaggio"]
    assert list(Timbratura.objects.values_list("tipo", flat=True)) == ["ENT", "IRP"]
    # Già al lavoro qui: si sceglie mensa, pausa o uscita.
    r = servizi.identifica(pls, "1234")
    assert not r.get("registrata") and [a["tipo"] for a in r["azioni"]] == ["IME", "IPA", "USC"]
    # Su un'altra area: cambio di reparto, subito.
    r = servizi.identifica(cab_post, "1234")
    assert r["registrata"] and "Cablaggi" in r["messaggio"]
    assert servizi.stato(mario).reparto_id == impianto["cablaggi"].pk
    # Mensa dall'area, poi il rientro (stessa area) è automatico e riprende il reparto.
    servizi.timbra(cab_post, "1234", "IME")
    r = servizi.identifica(cab_post, "1234")
    assert r["registrata"] and "fine mensa" in r["messaggio"] and servizi.stato(mario).in_mensa is False
    # Uscita dall'area: esce davvero.
    servizi.timbra(cab_post, "1234", "USC")
    assert not servizi.stato(mario).presente
    assert pul.pk


def test_doppio_tocco_e_blocco_per_codici_sbagliati(impianto):
    ing = impianto["ingresso"]
    servizi.timbra(ing, "1234", "ENT")
    for _ in range(servizi.TENTATIVI_MASSIMI):
        with pytest.raises(OperazioneNonConsentita, match="non riconosciuto"):
            servizi.identifica(ing, "9999")
    with pytest.raises(OperazioneNonConsentita, match="Troppi codici"):
        servizi.identifica(ing, "1234")  # anche quello giusto, finché dura il blocco
    cache.clear()
    with pytest.raises(OperazioneNonConsentita, match="non è possibile"):
        servizi.timbra(ing, "1234", "ENT")


def test_senza_postazione_di_ingresso_si_entra_dal_reparto(impianto, capo):
    servizi.salva_postazione(capo, impianto["ingresso"].pk, "Ingresso", None, False)  # disattivata
    pls = impianto["pls"]
    assert servizi.identifica(pls, "1234")["registrata"]
    assert list(Timbratura.objects.values_list("tipo", flat=True)) == ["ENT", "IRP"]  # entrata automatica
    assert "USC" in [a["tipo"] for a in servizi.identifica(pls, "1234")["azioni"]]


def test_correzioni_manuali(impianto, capo, operatore):
    mario = impianto["mario"]
    ieri = timezone.localdate() - dt.timedelta(days=1)
    inizio = timezone.make_aware(dt.datetime.combine(ieri, dt.time(8)))
    servizi.timbratura_manuale(capo, mario.pk, "ENT", inizio, None, "badge dimenticato")
    servizi.timbratura_manuale(capo, mario.pk, "IRP", inizio, impianto["cablaggi"].pk, "badge dimenticato")
    sbagliata = servizi.timbratura_manuale(capo, mario.pk, "USC", inizio + dt.timedelta(hours=2), None, "errore")
    servizi.annulla(capo, sbagliata.pk, "orario sbagliato")
    servizi.timbratura_manuale(capo, mario.pk, "USC", inizio + dt.timedelta(hours=8), None, "uscita dimenticata")
    [riga], reparti = servizi.presenze(ieri, ieri)
    assert riga.lavorato == Decimal("8.00") and riga.per_reparto == {impianto["cablaggi"].pk: Decimal("8.00")}
    assert reparti == [impianto["cablaggi"]] and not riga.anomalie
    with pytest.raises(OperazioneNonConsentita, match="motivo"):
        servizi.timbratura_manuale(capo, mario.pk, "ENT", inizio, None, " ")
    with pytest.raises(OperazioneNonConsentita, match="reparto"):
        servizi.timbratura_manuale(capo, mario.pk, "IRP", inizio, None, "x")
    with pytest.raises(OperazioneNonConsentita, match="permessi"):
        servizi.timbratura_manuale(operatore, mario.pk, "ENT", inizio, None, "x")


def test_costi_per_reparto(impianto, capo):
    from metodo.anagrafica.models import Articolo
    from metodo.configurazione import servizi as config
    from metodo.ordini.models import Ordine, RigaOrdine

    config.scrivi("produzione.prezzo_resa_oraria", "10")
    config.invalida_cache()
    mario, ieri = impianto["mario"], timezone.localdate() - dt.timedelta(days=1)
    inizio = timezone.make_aware(dt.datetime.combine(ieri, dt.time(8)))
    for tipo, ore, rep in (("ENT", 0, None), ("IRP", 0, impianto["pulsanti"].pk), ("USC", 2, None)):
        servizi.timbratura_manuale(capo, mario.pk, tipo, inizio + dt.timedelta(hours=ore), rep, "prova")
    Articolo.objects.create(codice="P1", reparto=impianto["pulsanti"])
    o = Ordine.objects.create(serie="00040", numero="9", anno=2026)
    RigaOrdine.objects.create(
        ordine=o,
        n_riga="1",
        articolo="P1",
        qta=Decimal(3),
        prezzo_unitario=Decimal(5),
        bolla_emessa=True,
        data_consegna=ieri,
    )
    dati = servizi.costi_per_reparto(ieri, ieri)
    [r] = dati["righe"]
    assert (r["reparto"], r["ore"], r["costo"], r["teoriche"]) == (
        "Pulsanti",
        Decimal("2.00"),
        Decimal("40.00"),
        Decimal("1.50"),
    )
    assert r["efficienza"] == Decimal("75") and r["costo_ora_teorica"] == Decimal("26.67")
    assert not dati["senza_costo"]


# --------------------------------------------------------------------------------------------- pagine
def test_pagina_della_postazione_senza_login(client, impianto):
    ing = impianto["ingresso"]
    base = f"/timbrature/p/{ing.token}/"
    html = client.get(base).content.decode()
    assert "Ingresso e uscita" in html and "Digita il tuo codice" in html
    assert client.get("/timbrature/p/sbagliato/").status_code == 404
    r = client.post(base + "identifica/", {"codice": "1234"}).json()
    assert r["ok"] and r["nome"] == "Mario Rossi" and r["azioni"][0]["tipo"] == "ENT"
    r = client.post(base + "timbra/", {"codice": "1234", "tipo": "ENT"}).json()
    assert r["ok"] and "Mario" in r["messaggio"] and "entrata alle" in r["messaggio"]
    assert client.post(base + "identifica/", {"codice": "0000"}).json() == {
        "ok": False,
        "errore": "Codice non riconosciuto.",
    }
    servizi.rigenera_link(User.objects.get(username="capo-tim"), ing.pk)
    assert client.get(base).status_code == 404  # il vecchio link non funziona più


def test_pagine_di_gestione_e_permessi(client, impianto, capo, caporeparto, operatore):
    client.force_login(operatore)
    assert client.get("/timbrature/").status_code == 403
    client.force_login(caporeparto)
    assert client.get("/timbrature/").status_code == 200
    assert client.get("/timbrature/postazioni/").status_code == 403
    assert client.get("/timbrature/costi/").status_code == 403
    assert "Costo orario" not in client.get("/timbrature/lavoratori/").content.decode()
    client.force_login(capo)
    # Il costo orario non compare nell'elenco dei lavoratori nemmeno a chi vede i costi: solo nella scheda.
    elenco = client.get("/timbrature/lavoratori/").content.decode()
    assert "Costo orario" not in elenco and "€ 20" not in elenco
    assert "Costo orario" in client.get(f"/timbrature/lavoratori/{impianto['mario'].pk}/").content.decode()
    for url in (
        "/timbrature/",
        "/timbrature/elenco/",
        "/timbrature/lavoratori/",
        "/timbrature/postazioni/",
        "/timbrature/costi/",
        f"/timbrature/lavoratori/{impianto['mario'].pk}/",
        "/timbrature/lavoratori/nuovo/",
    ):
        assert client.get(url).status_code == 200, url
    assert impianto["ingresso"].token in client.get("/timbrature/postazioni/").content.decode()
    r = client.post(
        "/timbrature/lavoratori/nuovo/", {"nome": "Anna", "cognome": "Bianchi", "matricola": "M9", "attivo": "on"}
    )
    assert "Codice personale di Anna" in r.content.decode() and r["Cache-Control"] == "no-store"
    assert Lavoratore.objects.get(matricola="M9").codice_impronta
    for url in ("/timbrature/?formato=xlsx", "/timbrature/costi/?formato=xlsx"):
        assert client.get(url)["Content-Type"].startswith("application/vnd.openxml"), url


# ------------------------------------------------------------------------------- badge, tessere e lettori
def test_badge_e_tessere(impianto, capo):
    from metodo.timbrature.models import Identificativo

    mario = impianto["mario"]
    nfc = servizi.aggiungi_identificativo(capo, mario.pk, "NFC", " 04:a2:b3 c1d2 ", "tessera blu")
    assert nfc.valore == "04A2B3C1D2"
    assert servizi.lavoratore_da_codice("04a2b3c1d2") == mario  # come lo scrive un altro lettore
    nfc.refresh_from_db()
    assert nfc.ultimo_uso is not None
    badge = servizi.genera_badge(capo, mario.pk)
    assert badge.valore.startswith("DM") and len(badge.valore) == 10 and badge.tipo == "BDG"
    assert servizi.lavoratore_da_codice(badge.valore.lower()) == mario
    luigi = servizi.salva_lavoratore(capo, None, {"nome": "Luigi", "cognome": "Verdi", "matricola": "M2"})
    with pytest.raises(OperazioneNonConsentita, match="già di Rossi Mario"):
        servizi.aggiungi_identificativo(capo, luigi.pk, "NFC", "04A2B3C1D2")
    with pytest.raises(OperazioneNonConsentita, match="codice personale"):
        servizi.aggiungi_identificativo(capo, luigi.pk, "BDG", "1234")  # è il codice di Mario
    servizi.aggiungi_identificativo(capo, luigi.pk, "BDG", "55556666")
    with pytest.raises(OperazioneNonConsentita, match="già un badge"):
        servizi.imposta_codice(capo, mario.pk, "55556666")
    with pytest.raises(OperazioneNonConsentita, match="da 4 a 64"):
        servizi.aggiungi_identificativo(capo, luigi.pk, "NFC", "ab")
    servizi.disattiva_identificativo(capo, nfc.pk)
    assert servizi.lavoratore_da_codice("04A2B3C1D2") is None
    assert Identificativo.objects.filter(lavoratore=mario).count() == 2


def test_timbrare_con_il_badge(impianto, capo):
    badge = servizi.genera_badge(capo, impianto["mario"].pk)
    r = servizi.identifica(impianto["ingresso"], badge.valore)
    assert r["nome"] == "Mario Rossi" and r["azioni"][0]["tipo"] == "ENT"
    t = servizi.timbra(impianto["ingresso"], badge.valore, "ENT")
    assert t.lavoratore == impianto["mario"]


def test_metodi_della_postazione(client, impianto, capo):
    p = impianto["ingresso"]
    with pytest.raises(OperazioneNonConsentita, match="almeno un modo"):
        servizi.salva_postazione(capo, p.pk, "Ingresso", None, True, {})
    servizi.salva_postazione(capo, p.pk, "Ingresso", None, True, {"lettori": True, "fotocamera": True})
    html = client.get(f"/timbrature/p/{p.token}/").content.decode()
    assert 'class="ok" data-ok' not in html and "Passa il badge o la tessera sul lettore" in html
    assert "jsQR.js" in html and "Inquadra il QR" in html
    servizi.salva_postazione(capo, p.pk, "Ingresso", None, True, {"tastierino": True})
    html = client.get(f"/timbrature/p/{p.token}/").content.decode()
    assert 'class="ok" data-ok' in html and "jsQR" not in html and "Digita il tuo codice</div>" in html
    client.force_login(capo)
    client.post(
        "/timbrature/postazioni/",
        {"postazione": p.pk, "nome": "Ingresso", "reparto": "", "attiva": "on", "lettori": "on"},
    )
    p.refresh_from_db()
    assert (p.usa_tastierino, p.usa_lettori, p.usa_fotocamera) == (False, True, False)


def test_pagine_badge(client, impianto, capo, caporeparto):
    mario = impianto["mario"]
    client.force_login(capo)
    client.post(f"/timbrature/lavoratori/{mario.pk}/", {"azione": "genera_badge"})
    client.post(f"/timbrature/lavoratori/{mario.pk}/", {"azione": "associa", "tipo": "NFC", "valore": "AABBCCDD"})
    badge = mario.identificativi.get(tipo="BDG")
    html = client.get(f"/timbrature/lavoratori/{mario.pk}/").content.decode()
    assert badge.valore in html and "AABBCCDD" in html
    stampa = client.get(f"/timbrature/badge/{badge.pk}/").content.decode()
    assert badge.valore in stampa and "Matricola <b>M1</b>" in stampa and "qrcode-generator.js" in stampa
    assert client.get(f"/timbrature/badge/{mario.identificativi.get(tipo='NFC').pk}/").status_code == 404
    nfc = mario.identificativi.get(tipo="NFC")
    client.post(f"/timbrature/lavoratori/{mario.pk}/", {"azione": "elimina_identificativo", "identificativo": nfc.pk})
    assert not mario.identificativi.filter(pk=nfc.pk).exists()
    assert servizi.lavoratore_da_codice("AABBCCDD") is None  # non timbra più e il codice torna libero
    luigi = servizi.salva_lavoratore(capo, None, {"nome": "Luigi", "cognome": "Verdi", "matricola": "M2"})
    assert servizi.aggiungi_identificativo(capo, luigi.pk, "NFC", "AABBCCDD").lavoratore == luigi
    # Non si elimina il badge di un altro lavoratore passando dalla scheda di Mario.
    altro = luigi.identificativi.get()
    assert (
        client.post(
            f"/timbrature/lavoratori/{mario.pk}/", {"azione": "elimina_identificativo", "identificativo": altro.pk}
        ).status_code
        == 404
    )
    assert luigi.identificativi.filter(pk=altro.pk).exists()
    client.force_login(caporeparto)
    assert client.get(f"/timbrature/badge/{badge.pk}/").status_code == 403


# ------------------------------------------------------------------ PC associato alla postazione
def test_pc_associato_usa_metodo_e_timbra_dal_menu(client, impianto, operatore):
    ing = impianto["ingresso"]
    client.force_login(operatore)  # nessun permesso sulle timbrature
    assert "/timbrature/timbra/" not in client.get("/ordini/").content.decode()
    r = client.get("/timbrature/timbra/")
    assert r.status_code == 302 and r["Location"] == "/"  # PC non associato

    html = client.get(f"/timbrature/p/{ing.token}/").content.decode()  # aprire il link associa il PC
    assert "Apri Metodo" in html
    pagina = client.get("/ordini/").content.decode()
    # unica voce di Timbrature per chi non ha altri permessi: il menu «Timbrature» porta diritto alla timbratura
    assert 'href="/timbrature/timbra/"' in pagina
    r = client.get("/timbrature/timbra/")
    assert r.status_code == 302 and r["Location"] == f"/timbrature/p/{ing.token}/"

    servizi.rigenera_link(User.objects.get(username="capo-tim"), ing.pk)  # link nuovo: PC da riassociare
    assert "/timbrature/timbra/" not in client.get("/ordini/").content.decode()


def test_associa_e_scollega_dalla_pagina_postazioni(client, impianto, capo):
    rep = impianto["pls"]
    client.force_login(capo)
    assert "non è una postazione" in client.get("/timbrature/postazioni/").content.decode()
    client.post("/timbrature/postazioni/", {"azione": "associa", "postazione": rep.pk})
    pagina = client.get("/timbrature/postazioni/").content.decode()
    assert f"è la postazione «{rep.nome}»" in pagina and f"Timbra · {rep.nome}" in pagina
    client.post("/timbrature/postazioni/", {"azione": "scollega"})
    assert "Timbra ·" not in client.get("/timbrature/postazioni/").content.decode()


def test_dall_ingresso_uscita_mensa_e_qualsiasi_reparto(impianto):
    ing, pul, cab = impianto["ingresso"], impianto["pulsanti"], impianto["cablaggi"]
    adesso = timezone.now() - dt.timedelta(hours=4)
    # Si entra scegliendo subito il reparto: entrata automatica + inizio lavoro
    r = servizi.identifica(ing, "1234")
    etichette = {a["tipo"]: a["etichetta"] for a in r["azioni"]}
    assert etichette[f"IRP:{pul.pk}"] == f"Entrata e inizio lavoro – {pul.nome}"
    servizi.timbra(ing, "1234", f"IRP:{pul.pk}", adesso)
    assert list(Timbratura.objects.order_by("id").values_list("tipo", "reparto")) == [("ENT", None), ("IRP", pul.pk)]
    assert servizi.stato(impianto["mario"]).reparto_id == pul.pk
    # Presente in Pulsanti: dall'ingresso uscita, mensa, pausa, fine lavoro e gli altri reparti
    tipi = [a["tipo"] for a in servizi.identifica(ing, "1234")["azioni"]]
    assert tipi == ["USC", "IME", "IPA", f"FRP:{pul.pk}", f"IRP:{cab.pk}"]
    servizi.timbra(ing, "1234", f"IRP:{cab.pk}", adesso + dt.timedelta(hours=1))  # cambio reparto
    assert servizi.stato(impianto["mario"]).reparto_id == cab.pk
    servizi.timbra(ing, "1234", "IME", adesso + dt.timedelta(hours=2))
    servizi.timbra(ing, "1234", "FME", adesso + dt.timedelta(hours=2, minutes=30))
    servizi.timbra(ing, "1234", "USC", adesso + dt.timedelta(hours=3))
    [turno] = servizi.turni(timezone.localdate(adesso), timezone.localdate())[impianto["mario"].pk]
    assert round(turno.per_reparto[pul.pk]) == 3600 and round(turno.per_reparto[cab.pk]) == 5400  # mensa esclusa
    with pytest.raises(OperazioneNonConsentita):
        servizi.timbra(ing, "1234", "IRP:999999", adesso + dt.timedelta(hours=5))  # reparto inesistente


def test_messaggio_della_postazione_col_reparto_scelto(client, impianto):
    ing, pul = impianto["ingresso"], impianto["pulsanti"]
    r = client.post(f"/timbrature/p/{ing.token}/timbra/", {"codice": "1234", "tipo": f"IRP:{pul.pk}"}).json()
    assert r["ok"] and f"inizio lavoro – {pul.nome}" in r["messaggio"]


def test_prima_timbratura_in_reparto_aggiunge_l_entrata(impianto):
    pls, ing = impianto["pls"], impianto["ingresso"]
    assert ing.attiva  # c'è una postazione di ingresso, ma il lavoratore va diretto in reparto
    adesso = timezone.now() - dt.timedelta(hours=2)
    t = servizi.timbra(pls, "1234", "IRP", adesso)
    entrata = Timbratura.objects.get(tipo="ENT")
    assert (entrata.momento, entrata.postazione, entrata.nota) == (adesso, pls, "entrata automatica")
    assert t.reparto == impianto["pulsanti"]
    s = servizi.stato(impianto["mario"])
    assert s.presente and s.reparto_id == impianto["pulsanti"].pk
    # da qui in poi tutto come sempre: dall'ingresso si esce
    servizi.timbra(ing, "1234", "USC", adesso + dt.timedelta(hours=1))
    [turno] = servizi.turni(timezone.localdate(adesso), timezone.localdate())[impianto["mario"].pk]
    assert round(turno.per_reparto[impianto["pulsanti"].pk]) == 3600 and not turno.anomalie


# ------------------------------------------------------------------------------------------- cartellino
def _locale(giorno, h, m=0):
    return timezone.make_aware(dt.datetime.combine(giorno, dt.time(h, m)))


def test_cartellino_giornate_anomalie_e_correzioni(client, impianto, capo):
    mario = impianto["mario"]
    oggi = timezone.localdate()
    lunedi = oggi - dt.timedelta(days=oggi.weekday() + 7)  # la settimana scorsa: tutti giorni passati
    martedi, mercoledi = lunedi + dt.timedelta(days=1), lunedi + dt.timedelta(days=2)
    servizi.timbratura_manuale(capo, mario.pk, "ENT", _locale(lunedi, 8), None, "prova")
    servizi.timbratura_manuale(capo, mario.pk, "IRP", _locale(lunedi, 8, 5), impianto["pulsanti"].pk, "prova")
    servizi.timbratura_manuale(capo, mario.pk, "USC", _locale(lunedi, 17), None, "prova")
    entrata = servizi.timbratura_manuale(capo, mario.pk, "ENT", _locale(martedi, 8), None, "prova")  # niente uscita

    giornate = {g.giorno: g for g in servizi.cartellino(lunedi, lunedi + dt.timedelta(days=4), mario.pk, True)}
    assert giornate[lunedi].lavorato == Decimal("9.00") and not giornate[lunedi].anomalie
    assert timezone.localtime(giornate[lunedi].entrata).hour == 8 and len(giornate[lunedi].timbrature) == 3
    assert giornate[martedi].anomalie == ["uscita mancante"] and giornate[martedi].manca_uscita
    assert giornate[mercoledi].anomalie == ["nessuna timbratura né giustificativo"]
    assert len(giornate) == 5  # lunedì-venerdì
    # Vista per lavoratore: tutti i giorni del periodo, anche sabato e domenica, per poterli compilare
    assert len(servizi.cartellino(lunedi, lunedi + dt.timedelta(days=6), mario.pk, tutti_i_giorni=True)) == 7

    client.force_login(capo)
    url = f"/timbrature/cartellino/?vista=giorno&dal={lunedi}&al={lunedi + dt.timedelta(days=4)}&lavoratore={mario.pk}&vuoti=on"
    pagina = client.get(url).content.decode()
    assert "uscita mancante" in pagina and "nessuna timbratura" in pagina and 'name="entrata"' in pagina
    assert client.get(url + "&anomalie=on").content.decode().count("table-warning") == 4  # mar, mer, gio, ven

    # Correzione dal dettaglio: la vecchia resta annullata, la nuova è manuale con il motivo
    r = client.post(
        url,
        {
            "op": "modifica",
            "timbratura": entrata.pk,
            "tipo": "ENT",
            "momento": f"{martedi}T07:30",
            "motivo": "ora sbagliata",
            "torna": url,
        },
    )
    assert r.status_code == 302
    entrata.refresh_from_db()
    assert entrata.annullata and "ora sbagliata" in entrata.motivo_annullamento
    nuova = Timbratura.objects.get(
        lavoratore=mario, annullata_il__isnull=True, tipo="ENT", momento=_locale(martedi, 7, 30)
    )
    assert nuova.nota == "Correzione: ora sbagliata" and nuova.creata_da == capo
    client.post(
        url,
        {
            "op": "aggiungi",
            "lavoratore": mario.pk,
            "tipo": "USC",
            "momento": f"{martedi}T16:30",
            "motivo": "uscita dimenticata",
        },
    )
    g = servizi.giornata(mario.pk, martedi)
    assert not g.anomalie and g.lavorato == Decimal("9.00") and len(g.timbrature) == 3  # con l'annullata
    xlsx = client.get(url + "&formato=xlsx")
    assert xlsx["Content-Type"].startswith("application/vnd.openxmlformats")
    with pytest.raises(OperazioneNonConsentita, match="motivo"):
        servizi.modifica(capo, nuova.pk, "ENT", _locale(martedi, 7), None, "")


def test_ore_scritte_nelle_colonne_entrata_e_uscita(client, impianto, capo):
    mario = impianto["mario"]
    oggi = timezone.localdate()
    giorno = oggi - dt.timedelta(days=oggi.weekday() + 7)
    client.force_login(capo)
    riga = {"lavoratore": mario.pk, "giorno": giorno.isoformat(), "vista": "lavoratore", "azione": "orari"}
    # Giorno vuoto: si scrivono entrata e uscita (HTMX: torna solo la riga)
    r = client.post("/timbrature/cartellino/", {**riga, "entrata": "08:00", "uscita": "17:00"}, HTTP_HX_REQUEST="true")
    html = r.content.decode()
    assert (
        r.status_code == 200 and html.lstrip().startswith("<tr") and 'value="08:00"' in html and ">9:00<" in html
    )  # ore in ore:minuti
    g = servizi.giornata(mario.pk, giorno)
    assert [t.nota for t in g.valide] == ["inserita dal cartellino", "inserita dal cartellino"]
    # Si sposta l'uscita: la vecchia resta annullata nello storico
    client.post("/timbrature/cartellino/", {**riga, "entrata": "08:00", "uscita": "16:30"}, HTTP_HX_REQUEST="true")
    g = servizi.giornata(mario.pk, giorno)
    assert g.lavorato == Decimal("8.50") and len(g.timbrature) == 3 and len(g.valide) == 2
    # Turno di notte: un'uscita prima dell'entrata è del giorno dopo
    client.post("/timbrature/cartellino/", {**riga, "entrata": "22:00", "uscita": "06:00"}, HTTP_HX_REQUEST="true")
    g = servizi.giornata(mario.pk, giorno)
    assert g.lavorato == Decimal("8.00") and timezone.localtime(g.uscita).date() == giorno + dt.timedelta(days=1)
    # Cella svuotata: l'uscita si toglie (annullata)
    client.post("/timbrature/cartellino/", {**riga, "entrata": "22:00", "uscita": ""}, HTTP_HX_REQUEST="true")
    g = servizi.giornata(mario.pk, giorno)
    assert g.timbratura_uscita is None and g.timbratura_entrata is not None
    # Un orario nel futuro non si salva: la riga torna con l'errore
    domani = oggi + dt.timedelta(days=2)
    html = client.post(
        "/timbrature/cartellino/",
        {**riga, "giorno": domani.isoformat(), "entrata": "08:00", "uscita": ""},
        HTTP_HX_REQUEST="true",
    ).content.decode()
    assert "nel futuro" in html


def test_giustificativi_e_causali(client, impianto, capo):
    from metodo.timbrature.models import Causale, Giustificativo

    mario = impianto["mario"]
    oggi = timezone.localdate()
    lunedi = oggi - dt.timedelta(days=oggi.weekday() + 7)
    martedi = lunedi + dt.timedelta(days=1)
    ferie, rol = Causale.objects.get(codice="FER"), Causale.objects.get(codice="ROL")
    assert {"H104", "MAL", "RIP", "AIN", "BOR"} <= set(Causale.objects.values_list("codice", flat=True))
    client.force_login(capo)
    # Ferie di giornata intera: senza ore vale l'orario previsto del lavoratore (8)
    html = client.post(
        "/timbrature/cartellino/",
        {
            "lavoratore": mario.pk,
            "giorno": lunedi.isoformat(),
            "vista": "lavoratore",
            "azione": "giustifica",
            "causale": ferie.pk,
            "ore": "",
        },
        HTTP_HX_REQUEST="true",
    ).content.decode()
    assert "FER 8:00" in html
    # Martedì lavora 6 ore e prende 2 ore di ROL
    servizi.salva_orari(capo, mario.pk, martedi, dt.time(8), dt.time(14))
    servizi.aggiungi_giustificativo(capo, mario.pk, martedi, rol.pk, "2")
    giornate = {g.giorno: g for g in servizi.cartellino(lunedi, lunedi + dt.timedelta(days=4), mario.pk, True)}
    assert not giornate[lunedi].anomalie and giornate[lunedi].giustificato == Decimal(
        "8.00"
    )  # giustificato: niente anomalia
    assert giornate[martedi].lavorato == Decimal("6.00") and giornate[martedi].giustificato == Decimal("2.00")
    tot = servizi.totali(list(giornate.values()))
    assert tot["lavorato"] == Decimal("6.00") and tot["per_causale"] == {
        "FER · Ferie": Decimal("8.00"),
        "ROL · Permesso ROL": Decimal("2.00"),
    }
    # Vista per lavoratore con i totali
    pagina = client.get(
        f"/timbrature/cartellino/?dal={lunedi}&al={lunedi + dt.timedelta(days=4)}&lavoratore={mario.pk}"
    ).content.decode()
    assert "giustificate <strong>10:00</strong>" in pagina and "FER · Ferie 8" in pagina
    # Part-time: la giornata intera è il suo orario
    servizi.salva_lavoratore(
        capo, mario.pk, {"nome": "Mario", "cognome": "Rossi", "matricola": "M1", "ore_giornaliere": "4"}
    )
    g = servizi.aggiungi_giustificativo(capo, mario.pk, lunedi + dt.timedelta(days=2), ferie.pk, None)
    assert g.ore == Decimal("4.00")
    # Si toglie (resta nello storico)
    client.post(
        "/timbrature/cartellino/",
        {
            "lavoratore": mario.pk,
            "giorno": lunedi.isoformat(),
            "azione": "togli_giustificativo",
            "giustificativo": giornate[lunedi].giustificativi[0].pk,
        },
        HTTP_HX_REQUEST="true",
    )
    assert not Giustificativo.objects.filter(giorno=lunedi).exists()
    with pytest.raises(OperazioneNonConsentita):
        servizi.aggiungi_giustificativo(capo, mario.pk, lunedi, ferie.pk, "30")
    # Pagina delle causali: aggiungerne una, disattivarne una
    client.post("/timbrature/causali/", {"codice": "smart", "nome": "Lavoro agile", "retribuita": "on"})
    assert Causale.objects.get(codice="SMART").retribuita
    client.post("/timbrature/causali/", {"causale": rol.pk, "codice": "ROL", "nome": "Permesso ROL", "attiva": "off"})
    rol.refresh_from_db()
    assert not rol.attiva
    pagina = client.get(f"/timbrature/cartellino/?lavoratore={mario.pk}").content.decode()
    assert f'<option value="{rol.pk}">' not in pagina and f'<option value="{ferie.pk}">' in pagina  # non più proposta


def test_cartellino_permessi(client, impianto, operatore):
    client.force_login(operatore)
    assert client.get("/timbrature/cartellino/").status_code == 403
    assert client.get("/timbrature/causali/").status_code == 403
    with pytest.raises(OperazioneNonConsentita, match="permessi"):
        servizi.salva_orari(operatore, impianto["mario"].pk, timezone.localdate(), dt.time(8), None)
    with pytest.raises(OperazioneNonConsentita, match="permessi"):
        servizi.modifica(operatore, 1, "ENT", timezone.now(), None, "x")


# ------------------------------------------------------------------------------------ postazione rapida
def test_modalita_rapida_si_imposta_solo_all_ingresso(impianto, capo):
    ing, pls = impianto["ingresso"], impianto["pls"]
    assert not ing.is_rapida
    ing = servizi.salva_postazione(capo, ing.pk, "Ingresso", None, True, None, "RAP")
    assert ing.is_rapida and ing.modalita == "RAP"
    ing = servizi.salva_postazione(capo, ing.pk, "Ingresso", None, True)  # senza modalità: resta com'era
    assert ing.modalita == "RAP"
    with pytest.raises(OperazioneNonConsentita, match="solo per le postazioni di ingresso"):
        servizi.salva_postazione(capo, pls.pk, "Banco pulsanti", impianto["pulsanti"].pk, True, None, "RAP")
    with pytest.raises(OperazioneNonConsentita, match="Modalità non valida"):
        servizi.salva_postazione(capo, ing.pk, "Ingresso", None, True, None, "XXX")
    with pytest.raises(OperazioneNonConsentita, match="non è in modalità rapida"):
        servizi.timbra_rapida(pls, "1234")


def test_timbratura_rapida_entrata_uscita_e_ripetizione(impianto, capo):
    ing = servizi.salva_postazione(capo, impianto["ingresso"].pk, "Ingresso", None, True, None, "RAP")
    t0 = timezone.now() - dt.timedelta(hours=9)
    r = servizi.timbra_rapida(ing, "1234", t0)
    assert r["esito"] == "fatta" and r["tipo"] == "ENT" and r["nome"] == "Mario Rossi"
    # Ripassato subito (badge letto due volte, rete che ripete la richiesta): niente uscita, si ricorda l'entrata.
    r = servizi.timbra_rapida(ing, "1234", t0 + dt.timedelta(seconds=40))
    assert r["esito"] == "ripetuta" and r["tipo"] == "ENT" and "già registrata" in r["messaggio"]
    assert Timbratura.objects.count() == 1
    r = servizi.timbra_rapida(ing, "1234", t0 + dt.timedelta(hours=8))
    assert r["esito"] == "fatta" and r["tipo"] == "USC" and r["messaggio"].startswith("Arrivederci Mario")
    assert not servizi.stato(impianto["mario"]).presente
    # Dalla mensa si rientra dalla postazione rapida: fine mensa, non uscita.
    t1 = timezone.now() - dt.timedelta(minutes=50)
    servizi.timbra(ing, "1234", "ENT", t1)
    servizi.timbra(ing, "1234", "IME", t1 + dt.timedelta(minutes=10))
    assert servizi.timbra_rapida(ing, "1234", t1 + dt.timedelta(minutes=40))["tipo"] == "FME"


def test_timbratura_veloce_con_area_automatica(client, impianto, capo):
    mario, pulsanti = impianto["mario"], impianto["pulsanti"]
    Lavoratore.objects.filter(pk=mario.pk).update(reparto=pulsanti)
    mario.refresh_from_db()
    # Il flag rende rapida la postazione di ingresso (prima lettura entra, seconda esce).
    ing = servizi.salva_postazione(capo, impianto["ingresso"].pk, "Ingresso", None, True, None, None, None, True)
    assert ing.area_automatica and ing.modalita == "RAP"
    t0 = timezone.now() - dt.timedelta(hours=9)
    r = servizi.timbra_rapida(ing, "1234", t0)
    assert r["tipo"] == "ENT" and "entrata e inizio lavoro – Pulsanti" in r["messaggio"]
    s = servizi.stato(mario, t0 + dt.timedelta(minutes=5))
    assert s.presente and s.reparto_id == pulsanti.pk  # già al lavoro nella sua area, senza sceglierla
    assert servizi.timbra_rapida(ing, "1234", t0 + dt.timedelta(seconds=30))["esito"] == "ripetuta"
    r = servizi.timbra_rapida(ing, "1234", t0 + dt.timedelta(hours=8))
    assert r["tipo"] == "USC" and not servizi.stato(mario).presente
    giorno = timezone.localtime(t0).date()
    (turno,) = servizi.turni(giorno, giorno, [mario])[mario.pk]
    assert round(turno.per_reparto[pulsanti.pk] / 3600, 2) == 8.0 and not turno.anomalie  # ore all'area
    # Senza reparto abituale: solo l'entrata.
    luigi = servizi.salva_lavoratore(
        capo, None, {"nome": "Luigi", "cognome": "Verdi", "matricola": "M2", "attivo": True}
    )
    servizi.imposta_codice(capo, luigi.pk, "4321")
    r = servizi.timbra_rapida(ing, "4321", t0)
    assert r["messaggio"].startswith("Buon") and "inizio lavoro" not in r["messaggio"]
    assert servizi.stato(luigi, t0 + dt.timedelta(minutes=1)).reparto_id is None
    # Una postazione di reparto non può avere l'area automatica.
    pls = servizi.salva_postazione(
        capo, impianto["pls"].pk, "Banco pulsanti", pulsanti.pk, True, None, None, None, True
    )
    assert not pls.area_automatica
    # Dalla pagina delle postazioni.
    client.force_login(capo)
    client.post(
        "/timbrature/postazioni/",
        {"postazione": ing.pk, "nome": "Ingresso", "reparto": "", "attiva": "on", "lettori": "on", "modalita": "RAP"},
    )
    ing.refresh_from_db()
    assert not ing.area_automatica


def test_tempo_della_seconda_lettura_ignorata_configurabile(client, impianto, capo):
    ing = servizi.salva_postazione(capo, impianto["ingresso"].pk, "Ingresso", None, True, None, "RAP")
    assert ing.ripetizione_secondi == 180
    ing = servizi.salva_postazione(capo, ing.pk, "Ingresso", None, True, None, None, None, None, "10")
    t0 = timezone.now() - dt.timedelta(hours=1)
    assert servizi.timbra_rapida(ing, "1234", t0)["tipo"] == "ENT"
    assert servizi.timbra_rapida(ing, "1234", t0 + dt.timedelta(seconds=5))["esito"] == "ripetuta"
    assert servizi.timbra_rapida(ing, "1234", t0 + dt.timedelta(seconds=15))["tipo"] == "USC"
    with pytest.raises(OperazioneNonConsentita, match="da 0 a 3600"):
        servizi.salva_postazione(capo, ing.pk, "Ingresso", None, True, None, None, None, None, "5000")
    client.force_login(capo)
    client.post(
        "/timbrature/postazioni/",
        {
            "postazione": ing.pk,
            "nome": "Ingresso",
            "reparto": "",
            "attiva": "on",
            "lettori": "on",
            "modalita": "RAP",
            "ripetizione_secondi": "0",
        },
    )
    ing.refresh_from_db()
    assert ing.ripetizione_secondi == 0
    assert client.get(f"/timbrature/p/{ing.token}/offline/").json()["postazione"]["ripetizione_secondi"] == 0


def test_postazioni_solo_entrata_e_solo_uscita(impianto, capo):
    ing = servizi.salva_postazione(capo, impianto["ingresso"].pk, "Ingresso", None, True, None, "ENT")
    uscita = servizi.salva_postazione(capo, None, "Uscita", None, True, None, "USC")
    t0 = timezone.now() - dt.timedelta(hours=5)
    with pytest.raises(OperazioneNonConsentita, match="non puoi uscire"):
        servizi.timbra_rapida(uscita, "1234", t0)
    assert servizi.timbra_rapida(ing, "1234", t0)["tipo"] == "ENT"
    with pytest.raises(OperazioneNonConsentita, match="non puoi entrare"):
        servizi.timbra_rapida(ing, "1234", t0 + dt.timedelta(hours=1))
    assert servizi.timbra_rapida(uscita, "1234", t0 + dt.timedelta(hours=4))["tipo"] == "USC"


def test_blocco_piu_tollerante_alla_postazione_rapida(impianto, capo):
    ing = servizi.salva_postazione(capo, impianto["ingresso"].pk, "Ingresso", None, True, None, "RAP")
    for _ in range(servizi.TENTATIVI_MASSIMI):
        with pytest.raises(OperazioneNonConsentita, match="non riconosciuto"):
            servizi.timbra_rapida(ing, "9999")
    assert servizi.timbra_rapida(ing, "1234")["esito"] == "fatta"  # 5 errori non bloccano la fila
    for _ in range(servizi.TENTATIVI_RAPIDA):
        with pytest.raises(OperazioneNonConsentita, match="non riconosciuto"):
            servizi.timbra_rapida(ing, "9999")
    with pytest.raises(OperazioneNonConsentita, match="attendi 20 secondi"):
        servizi.timbra_rapida(ing, "1234")


def test_duecento_timbrature_di_fila(client, impianto, capo, django_assert_max_num_queries):
    ing = servizi.salva_postazione(capo, impianto["ingresso"].pk, "Ingresso", None, True, None, "RAP")
    lavoratori = Lavoratore.objects.bulk_create(
        [
            Lavoratore(nome=f"N{i}", cognome=f"C{i}", matricola=f"R{i}", codice_impronta=servizi.impronta(f"7{i:04d}"))
            for i in range(200)
        ]
    )
    url = f"/timbrature/p/{ing.token}/rapida/"
    with django_assert_max_num_queries(12):  # poche query per timbratura: la fila non aspetta il server
        assert client.post(url, {"codice": "70000"}).json()["tipo"] == "ENT"
    for i in range(1, 200):
        r = client.post(url, {"codice": f"7{i:04d}"}).json()
        assert r["ok"] and r["esito"] == "fatta" and r["tipo"] == "ENT", r
    assert Timbratura.objects.filter(tipo="ENT", lavoratore__in=lavoratori).count() == 200
    assert len(servizi.presenti_ora()) == 200
    r = client.post(url, {"codice": "00000"})
    assert r.status_code == 400 and r.json() == {"ok": False, "errore": "Codice non riconosciuto."}


def test_pagina_della_postazione_rapida(client, impianto, capo):
    ing = servizi.salva_postazione(capo, impianto["ingresso"].pk, "Ingresso", None, True, None, "RAP")
    html = client.get(f"/timbrature/p/{ing.token}/").content.decode()
    assert "Entrata e uscita" in html and "Ultime timbrature" in html and "const RAPIDA = true" in html
    html = client.get(f"/timbrature/p/{impianto['pls'].token}/").content.decode()
    assert "const RAPIDA = false" in html and "Ultime timbrature" not in html


# ------------------------------------------------------------------------------------------- in impianto
def test_in_impianto_e_assegnazione_manuale_alle_aree(client, impianto, capo, operatore):
    ing, pul, cab = impianto["ingresso"], impianto["pulsanti"], impianto["cablaggi"]
    luigi = servizi.salva_lavoratore(capo, None, {"nome": "Luigi", "cognome": "Verdi", "matricola": "M2"})
    servizi.imposta_codice(capo, luigi.pk, "4321")
    t0 = timezone.now() - dt.timedelta(hours=2)
    servizi.timbra(ing, "1234", "ENT", t0)
    servizi.timbra(ing, "4321", "ENT", t0)
    servizi.timbra(ing, "4321", f"IRP:{pul.pk}", t0 + dt.timedelta(minutes=5))
    presenti = {p.lavoratore.pk: p for p in servizi.presenti_ora()}
    assert presenti[impianto["mario"].pk].descrizione == "" and presenti[luigi.pk].descrizione == "Pulsanti"

    client.force_login(capo)
    html = client.get("/timbrature/in-impianto/").content.decode()
    assert "Rossi Mario" in html and "senza area" in html and "Pulsanti: <b>1</b>" in html
    r = client.post(
        "/timbrature/in-impianto/", {"lavoratore": [impianto["mario"].pk, luigi.pk], "reparto": cab.pk}, follow=True
    )
    assert "2 lavoratori assegnati a Cablaggi" in r.content.decode()
    assert servizi.stato(impianto["mario"]).reparto_id == cab.pk and servizi.stato(luigi).reparto_id == cab.pk
    t = Timbratura.objects.filter(tipo="IRP", lavoratore=luigi).latest("momento")
    assert t.origine == "MAN" and t.creata_da == capo and "a mano" in t.nota
    assert t.momento > t0 + dt.timedelta(minutes=30)  # Luigi era già in Pulsanti: Cablaggi vale da adesso
    # Mario non era mai stato in un'area: Cablaggi vale dall'entrata, tutto il turno va lì.
    tm = Timbratura.objects.get(tipo="IRP", lavoratore=impianto["mario"])
    assert tm.momento == t0 + dt.timedelta(seconds=1) and "dall'entrata" in tm.nota
    giorno = timezone.localtime(t0).date()
    (turno,) = servizi.turni(giorno, giorno, [impianto["mario"]])[impianto["mario"].pk]
    assert turno.non_assegnato < 2 and turno.per_reparto[cab.pk] > 7000
    # Già lì: niente da fare; «nessuna area» li toglie dal reparto.
    assert servizi.assegna_area(capo, [luigi.pk], cab.pk) == 0
    r = client.post("/timbrature/in-impianto/", {"lavoratore": [luigi.pk], "reparto": "nessuno"}, follow=True)
    assert "1 lavoratore tolto dal reparto" in r.content.decode()
    assert servizi.stato(luigi).reparto_id is None and servizi.stato(luigi).presente
    # Chi è uscito non si sposta.
    servizi.timbra(ing, "1234", "USC")
    assert servizi.assegna_area(capo, [impianto["mario"].pk], pul.pk) == 0

    client.force_login(operatore)
    r = client.get("/timbrature/in-impianto/")
    assert r.status_code in (302, 403) or "Assegna" not in r.content.decode()
    with pytest.raises(OperazioneNonConsentita):
        servizi.assegna_area(operatore, [luigi.pk], pul.pk)


# ------------------------------------------------------------------------------- modalità locale (offline)
def test_dati_per_la_postazione_senza_rete(client, impianto, capo):
    mario, pulsanti = impianto["mario"], impianto["pulsanti"]
    Lavoratore.objects.filter(pk=mario.pk).update(reparto=pulsanti)
    ing = servizi.salva_postazione(capo, impianto["ingresso"].pk, "Ingresso", None, True, None, None, None, True)
    badge = servizi.genera_badge(capo, mario.pk)
    r = client.get(f"/timbrature/p/{ing.token}/offline/")
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    d = r.json()
    sale = d["sale"]
    assert sale and "1234" not in r.content.decode() and badge.valore not in r.content.decode()
    (m,) = d["lavoratori"]
    assert m["id"] == mario.pk and m["area"] == pulsanti.pk and m["area_nome"] == "Pulsanti" and not m["presente"]
    assert servizi.impronta_offline(sale, "1234") in m["codici"]
    # Stessa impronta calcolata dal client (client/src/locale.rs, test «utilita»).
    assert servizi.impronta_offline("s", "1234") == "663e504d0f9c7f45da38f1fc40ca8c18dd1abe4614f49333762cc02ba8b47c97"
    assert servizi.impronta_offline(sale, badge.valore) in m["codici"]
    assert d["postazione"]["area_automatica"] and d["postazione"]["modalita"] == "RAP"
    assert client.get("/timbrature/p/sbagliato/offline/").status_code == 404


def test_sincronizzazione_delle_timbrature_senza_rete(client, impianto, capo):
    import json

    mario, pulsanti = impianto["mario"], impianto["pulsanti"]
    Lavoratore.objects.filter(pk=mario.pk).update(reparto=pulsanti)
    ing = servizi.salva_postazione(capo, impianto["ingresso"].pk, "Ingresso", None, True, None, None, None, True)
    t0 = timezone.now() - dt.timedelta(hours=9)
    ms = lambda t: int(t.timestamp() * 1000)  # noqa: E731
    eventi = [
        # in disordine: il server le mette in ordine di tempo
        {"id": "b2", "lavoratore": mario.pk, "momento_ms": ms(t0 + dt.timedelta(hours=8)), "area": None},
        {"id": "a1", "lavoratore": mario.pk, "momento_ms": ms(t0), "area": pulsanti.pk},
        {"id": "a1bis", "lavoratore": mario.pk, "momento_ms": ms(t0 + dt.timedelta(seconds=20)), "area": None},
        {"id": "x9", "lavoratore": 999999, "momento_ms": ms(t0), "area": None},
        {"id": "fut", "lavoratore": mario.pk, "momento_ms": ms(timezone.now() + dt.timedelta(days=1))},
        {"id": "no valido", "lavoratore": mario.pk, "momento_ms": ms(t0)},
    ]
    url = f"/timbrature/p/{ing.token}/sincronizza/"
    r = client.post(url, json.dumps({"eventi": eventi}), content_type="application/json").json()
    esiti = {e["id"]: e["esito"] for e in r["esiti"]}
    assert esiti == {"a1": "registrata", "a1bis": "ripetuta", "b2": "registrata", "x9": "scartata", "fut": "scartata"}
    tipi = list(Timbratura.objects.filter(lavoratore=mario).values_list("tipo", "reparto_id", "origine"))
    assert tipi == [("ENT", None, "OFF"), ("IRP", pulsanti.pk, "OFF"), ("USC", None, "OFF")]
    giorno = timezone.localtime(t0).date()
    (turno,) = servizi.turni(giorno, giorno, [mario])[mario.pk]
    assert round(turno.per_reparto[pulsanti.pk] / 3600, 2) == 8.0
    # Sincronizzazione ripetuta (rete caduta a metà): niente doppioni.
    r = client.post(url, json.dumps({"eventi": eventi[:2]}), content_type="application/json").json()
    assert {e["esito"] for e in r["esiti"]} == {"gia"} and Timbratura.objects.filter(lavoratore=mario).count() == 3
    assert client.post(url, "non json", content_type="application/json").status_code == 400


def test_ore_in_formato_sessagesimale():
    from decimal import Decimal

    from metodo.core.esporta import hhmm, leggi_ore

    assert (hhmm(Decimal("7.5")), hhmm(Decimal("0.25")), hhmm(8), hhmm(None), hhmm(Decimal("165.25"))) == (
        "7:30",
        "0:15",
        "8:00",
        "",
        "165:15",
    )
    assert (leggi_ore("7:30"), leggi_ore("7,5"), leggi_ore("4"), leggi_ore("0:05")) == (
        Decimal("7.50"),
        Decimal("7.5"),
        Decimal("4"),
        Decimal("0.08"),
    )
    for sbagliato in ("7:75", "7:3", "a:b", "x"):
        with pytest.raises(ValueError):
            leggi_ore(sbagliato)


def test_esportazioni_delle_timbrature(client, impianto, capo):
    import io

    from openpyxl import load_workbook

    mario = impianto["mario"]
    t0 = timezone.now().replace(hour=8, minute=0, second=0, microsecond=0) - dt.timedelta(days=1)
    servizi.timbra(impianto["ingresso"], "1234", "ENT", t0)
    servizi.timbra(impianto["ingresso"], "1234", "USC", t0 + dt.timedelta(hours=7, minutes=30))
    giorno = timezone.localtime(t0).date().isoformat()
    client.force_login(capo)
    for url in (
        f"/timbrature/cartellino/?dal={giorno}&al={giorno}&formato=xlsx",
        f"/timbrature/?dal={giorno}&al={giorno}&formato=xlsx",
    ):
        ws = load_workbook(io.BytesIO(client.get(url).content)).active
        intestazione = [c.value for c in ws[1]]
        col = intestazione.index("Ore lavorate") + 1
        cella = ws.cell(2, col)
        assert cella.number_format == "[h]:mm" and cella.value.total_seconds() == 7.5 * 3600, url
    ws = load_workbook(
        io.BytesIO(client.get(f"/timbrature/elenco/?dal={giorno}&al={giorno}&formato=xlsx").content)
    ).active
    assert ws.max_row == 3 and ws["C2"].value == "Rossi Mario"
    assert (
        load_workbook(io.BytesIO(client.get("/timbrature/lavoratori/?formato=xlsx").content)).active["A2"].value == "M1"
    )
    assert client.get("/timbrature/in-impianto/?formato=xlsx")["Content-Type"].startswith("application/vnd.openxml")
    assert mario.pk


def test_elimina_postazione(client, impianto, capo, caporeparto):
    ing = impianto["ingresso"]
    servizi.timbra(ing, "1234", "ENT")
    client.force_login(capo)
    assert "Elimina postazione" in client.get("/timbrature/postazioni/").content.decode()
    r = client.post("/timbrature/postazioni/", {"azione": "elimina", "postazione": ing.pk}, follow=True)
    assert "eliminata" in r.content.decode()
    assert not servizi.Postazione.objects.filter(pk=ing.pk).exists()
    t = Timbratura.objects.get(lavoratore=impianto["mario"])
    assert t.postazione is None  # la timbratura resta
    assert client.get(f"/timbrature/p/{ing.token}/").status_code == 404  # il link non funziona più
    with pytest.raises(OperazioneNonConsentita):
        servizi.elimina_postazione(caporeparto, impianto["pls"].pk)


def test_sincronizzazione_area_con_mensa_pausa_e_uscita(client, impianto, capo):
    import json

    pls, pul, mario = impianto["pls"], impianto["pulsanti"], impianto["mario"]
    t0 = timezone.now() - dt.timedelta(hours=9)
    ms = lambda t: int(t.timestamp() * 1000)  # noqa: E731
    eventi = [
        {"id": "e1", "lavoratore": mario.pk, "momento_ms": ms(t0), "area": pul.pk, "tipo": "IRP"},
        {"id": "e2", "lavoratore": mario.pk, "momento_ms": ms(t0 + dt.timedelta(hours=4)), "tipo": "IME"},
        {"id": "e3", "lavoratore": mario.pk, "momento_ms": ms(t0 + dt.timedelta(hours=5)), "tipo": "FME"},
        {"id": "e4", "lavoratore": mario.pk, "momento_ms": ms(t0 + dt.timedelta(hours=8)), "tipo": "USC"},
        # già al lavoro qui senza scelta: non si registra niente
        {"id": "e5", "lavoratore": mario.pk, "momento_ms": ms(t0 + dt.timedelta(hours=2))},
    ]
    r = client.post(
        f"/timbrature/p/{pls.token}/sincronizza/", json.dumps({"eventi": eventi}), content_type="application/json"
    ).json()
    esiti = {e["id"]: e["esito"] for e in r["esiti"]}
    assert esiti == {"e1": "registrata", "e5": "ripetuta", "e2": "registrata", "e3": "registrata", "e4": "registrata"}
    tipi = list(Timbratura.objects.filter(lavoratore=mario).values_list("tipo", flat=True))
    assert tipi == ["ENT", "IRP", "IME", "FME", "USC"]
    # Lo stato attuale viaggia nei dati della postazione: area e mensa/pausa.
    servizi.timbra(pls, "1234", "IRP")
    d = client.get(f"/timbrature/p/{pls.token}/offline/").json()
    assert d["lavoratori"][0]["reparto"] == pul.pk and d["lavoratori"][0]["stato"] == ""


def test_fai_uscire_da_in_impianto_e_cartellino(client, impianto, capo, operatore):
    import json

    mario = impianto["mario"]
    luigi = servizi.salva_lavoratore(capo, None, {"nome": "Luigi", "cognome": "Verdi", "matricola": "M2"})
    servizi.imposta_codice(capo, luigi.pk, "4321")
    t0 = timezone.now() - dt.timedelta(hours=3)
    servizi.timbra(impianto["ingresso"], "1234", "ENT", t0)
    servizi.timbra(impianto["ingresso"], "4321", "ENT", t0)
    client.force_login(capo)
    html = client.get("/timbrature/in-impianto/").content.decode()
    assert "Fai uscire" in html and 'data-reparto="uscita"' in html
    # Trascinamento sulla colonna «Fai uscire» (JSON) con l'ora.
    ora = timezone.localtime(timezone.now() - dt.timedelta(minutes=30)).strftime("%H:%M")
    r = client.post(
        "/timbrature/in-impianto/",
        {"lavoratore": mario.pk, "reparto": "uscita", "ora": ora},
        HTTP_ACCEPT="application/json",
    )
    assert json.loads(r.content)["uscita"] and not servizi.stato(mario).presente
    u = Timbratura.objects.get(lavoratore=mario, tipo="USC")
    assert u.origine == "MAN" and u.creata_da == capo and timezone.localtime(u.momento).strftime("%H:%M") == ora
    # Uscita nel futuro: no.
    with pytest.raises(OperazioneNonConsentita, match="futuro"):
        servizi.fai_uscire(capo, [luigi.pk], timezone.now() + dt.timedelta(hours=1))
    # Dal cartellino (HTMX): ora scritta nella riga.
    giorno = timezone.localdate()
    riga = {"lavoratore": luigi.pk, "giorno": giorno.isoformat(), "vista": "lavoratore", "azione": "fai_uscire"}
    adesso = timezone.localtime().strftime("%H:%M")
    html = client.post("/timbrature/cartellino/", {**riga, "ora_uscita": adesso}, HTTP_HX_REQUEST="true").content
    assert not servizi.stato(luigi).presente and b"Fai uscire" not in html
    # Chi non è dentro: niente.
    assert servizi.fai_uscire(capo, [luigi.pk]) == 0
    with pytest.raises(OperazioneNonConsentita):
        servizi.fai_uscire(operatore, [mario.pk])
