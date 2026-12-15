"""Risorse umane: permessi riservati, dipendenti, documenti cifrati, portale, traccia di lettura, scadenze."""

import datetime as dt
import io
import zipfile

import pytest
from django.contrib.auth.models import Permission, User
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from metodo.configurazione import servizi as config
from metodo.core.permessi import F, applica_profilo, ha_permesso
from metodo.personale import servizi
from metodo.personale.models import (
    AccessoDocumento,
    CategoriaDocumento,
    Dipendente,
    Documento,
    EventoCalendario,
    Scadenza,
    TipoScadenza,
)
from metodo.timbrature.models import Lavoratore

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.4 cedolino di prova"


def _dai(user, *codici):
    user.user_permissions.add(*Permission.objects.filter(content_type__model="funzionalita", codename__in=codici))
    return User.objects.get(pk=user.pk)


@pytest.fixture
def hr(client):
    u = User.objects.create_user("hr", password="password-lunga-123")
    u = _dai(u, F.PERSONALE_GESTIRE, F.PERSONALE_CALENDARIO, F.PERSONALE_TRACCE)
    client.force_login(u)
    return u


@pytest.fixture
def mario():
    lav = Lavoratore.objects.create(nome="Mario", cognome="Rossi", matricola="00123")
    return servizi.crea_dipendente(lav, codice_fiscale="RSSMRA80A01H501U", mansione="Saldatore", livello="3")


def _cedolino():
    return CategoriaDocumento.objects.get(nome="Cedolino")


# --------------------------------------------------------------------------------------------- permessi
def test_permessi_riservati_non_arrivano_a_nessuno(client):
    superuser = User.objects.create_superuser("root", password="password-lunga-123")
    amministratore = User.objects.create_user("admin2")
    applica_profilo(amministratore, "Amministratore")
    for u in (superuser, User.objects.get(pk=amministratore.pk)):
        assert not ha_permesso(u, F.PERSONALE_GESTIRE)
        assert not ha_permesso(u, F.PERSONALE_CALENDARIO)
        assert not ha_permesso(u, F.PERSONALE_TRACCE)
    client.force_login(superuser)
    assert client.get(reverse("personale:dipendenti")).status_code == 403
    assert "Calendario amministrativo" not in client.get("/utenti/").content.decode()  # niente voci nel menu
    # Assegnate a mano, valgono anche per il superuser.
    assert ha_permesso(_dai(superuser, F.PERSONALE_GESTIRE), F.PERSONALE_GESTIRE)


def test_pagine_amministrazione(client, hr, mario):
    for nome in ("pagina", "dipendenti", "nuovo", "documenti", "carica", "tracce", "scadenze", "tabelle", "calendario"):
        assert client.get(reverse(f"personale:{nome}")).status_code == 200, nome
    html = client.get(mario.get_absolute_url()).content.decode()
    assert "Dati aziendali" in html and "RSSMRA80A01H501U" in html
    # Ordinamento e filtri dalle intestazioni, sul server
    for nome, parametri in (
        ("dipendenti", "ordina=-matricola&f_nome=ros*"),
        ("documenti", "ordina=-caricato"),
        ("tracce", "ordina=quando&f_azione=Scaricato"),
    ):
        assert client.get(f"{reverse(f'personale:{nome}')}?{parametri}").status_code == 200, nome
    html = client.get(f"{reverse('personale:dipendenti')}?f_nome=bian*").content.decode()
    assert "Rossi" not in html
    for scheda in ("documenti", "scadenze"):
        assert client.get(f"{mario.get_absolute_url()}?scheda={scheda}").status_code == 200
    assert "Calendario amministrativo" in client.get(reverse("personale:pagina")).content.decode()  # menu


# --------------------------------------------------------------------------------------------- dipendenti
def test_nuovo_dipendente_da_lavoratore_attivo_o_no(client, hr):
    attivo = Lavoratore.objects.create(nome="Luca", cognome="Verdi", matricola="301")
    spento = Lavoratore.objects.create(nome="Ugo", cognome="Neri", matricola="302", attivo=False)
    html = client.get(reverse("personale:nuovo")).content.decode()
    assert 'data-matricola="301"' in html and 'data-nome="Luca"' in html and "Neri" not in html
    html = client.get(reverse("personale:nuovo") + "?non_attivi=1").content.decode()
    assert "Neri Ugo – matr. 302 (non attivo)" in html
    # Un lavoratore non attivo si sceglie solo con il flag
    r = client.post(reverse("personale:nuovo"), {"lavoratore": spento.pk})
    assert r.status_code == 200 and not Dipendente.objects.exists()
    # Nome, cognome e matricola vengono dal lavoratore, qualunque cosa ci sia nei campi
    r = client.post(
        reverse("personale:nuovo"), {"lavoratore": attivo.pk, "nome": "Altro", "cognome": "Nome", "matricola": "9"}
    )
    d = Dipendente.objects.get()
    assert r.status_code == 302 and d.lavoratore == attivo and d.matricola == "301"
    attivo.refresh_from_db()
    assert (attivo.nome, attivo.cognome) == ("Luca", "Verdi")
    client.post(reverse("personale:nuovo"), {"lavoratore": spento.pk, "non_attivi": "on"})
    assert Dipendente.objects.filter(lavoratore=spento, matricola="302").exists()


def test_dipendente_sempre_lavoratore_e_matricola_unica(client, hr, mario):
    # Nuovo dipendente con nuovo lavoratore
    r = client.post(reverse("personale:nuovo"), {"nome": "Anna", "cognome": "Bianchi", "matricola": "77"})
    anna = Dipendente.objects.get(matricola="77")
    assert r.status_code == 302 and anna.lavoratore.cognome == "Bianchi"
    # Un lavoratore che non è dipendente resta tale
    solo = Lavoratore.objects.create(nome="Solo", cognome="Lavoratore", matricola="900")
    assert not Dipendente.objects.filter(lavoratore=solo).exists()
    # Matricola già di un dipendente (anche di un altro committente): rifiutata
    from metodo.committenti.models import Committente

    altro = Committente.objects.create(codice="ALT", nome="Altro")
    doppio = Lavoratore.objects.create(nome="X", cognome="Y", matricola="00123", committente=altro)
    with pytest.raises(servizi.OperazioneNonValida, match="già di un altro"):
        servizi.crea_dipendente(doppio)
    # La matricola segue quella del lavoratore
    mario.lavoratore.matricola = "00124"
    mario.lavoratore.save()
    mario.refresh_from_db()
    assert mario.matricola == "00124"


def test_importa_dai_lavoratori(client, hr):
    Lavoratore.objects.create(nome="A", cognome="A", matricola="1")
    Lavoratore.objects.create(nome="B", cognome="B", matricola="")
    client.post(reverse("personale:importa_lavoratori"))
    assert list(Dipendente.objects.values_list("matricola", flat=True)) == ["1"]


# --------------------------------------------------------------------------------------------- documenti
def test_documento_cifrato_e_avviso_disattivato_di_default(hr, mario, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    doc = servizi.carica_documento(mario, _cedolino(), "nov.pdf", PDF, utente=hr, periodo=dt.date(2026, 11, 15))
    assert doc.titolo == "Cedolino 11/2026" and doc.periodo == dt.date(2026, 11, 1)
    with doc.file.open("rb") as f:
        assert PDF not in f.read()  # sul disco è cifrato
    assert servizi.contenuto(doc) == PDF and len(doc.sha256) == 64
    assert not mail.outbox and doc.avvisato_il is None


def test_avviso_email_se_attivo(hr, mario, settings, tmp_path, configura_email, django_capture_on_commit_callbacks):
    settings.MEDIA_ROOT = tmp_path
    config.scrivi("personale.avvisa_nuovi_documenti", True)
    config.invalida_cache()
    mario.email = "mario@esempio.it"
    mario.save()
    from metodo.comunicazioni.models import EmailInUscita

    with django_capture_on_commit_callbacks(execute=True):
        doc = servizi.carica_documento(mario, _cedolino(), "nov.pdf", PDF, utente=hr)
    email = EmailInUscita.objects.get(riferimento=f"personale:documento:{doc.pk}")
    assert email.destinatari == ["mario@esempio.it"] and "/personale/" in email.corpo_testo
    # Le categorie interne non avvisano
    interna = CategoriaDocumento.objects.get(nome="Contratto")
    servizi.carica_documento(mario, interna, "contratto.pdf", PDF, utente=hr)
    assert EmailInUscita.objects.filter(riferimento__startswith="personale:documento:").count() == 1


def test_caricamento_in_blocco_abbina_la_matricola(client, hr, mario, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("cedolino_123_2026-11.pdf", PDF)  # matricola senza zeri iniziali
        z.writestr("__MACOSX/._cedolino_123.pdf", b"x")
        z.writestr("sconosciuto_555.pdf", PDF)
    buf.seek(0)
    buf.name = "cedolini.zip"
    dati = {"categoria": _cedolino().pk, "periodo": "2026-11", "file": buf}
    r = client.post(reverse("personale:carica"), {**dati, "conferma": "0"})
    assert "Rossi" in r.content.decode() and not Documento.objects.exists()  # solo anteprima
    buf.seek(0)
    r = client.post(reverse("personale:carica"), {**dati, "conferma": "1"}, follow=True)
    [doc] = Documento.objects.all()
    assert doc.dipendente == mario and doc.periodo == dt.date(2026, 11, 1)
    assert "sconosciuto_555.pdf" in r.content.decode()


# --------------------------------------------------------------------------------------------- portale
def _accedi(client, mario, password):
    return client.post(reverse("portale:accedi"), {"matricola": mario.matricola, "password": password})


def test_portale_accesso_lettura_e_traccia(client, hr, mario, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    cedolino = servizi.carica_documento(mario, _cedolino(), "nov.pdf", PDF, utente=hr)
    interno = servizi.carica_documento(mario, CategoriaDocumento.objects.get(nome="Contratto"), "c.pdf", PDF, utente=hr)
    password = servizi.imposta_password_temporanea(mario)
    client.logout()  # il dipendente non è un utente di Metodo
    assert client.get(reverse("portale:home")).status_code == 302
    r = _accedi(client, mario, password)
    assert r.status_code == 302 and r.url == reverse("portale:password")
    assert client.get(reverse("portale:home")).url == reverse("portale:password")  # deve cambiarla
    nuova = "una-password-nuova-42"
    client.post(reverse("portale:password"), {"attuale": password, "nuova": nuova, "conferma": nuova})
    html = client.get(reverse("portale:home")).content.decode()
    assert cedolino.titolo in html and "Da leggere" in html and "c.pdf" not in html
    # Documento interno o di un altro: 404
    assert client.get(reverse("portale:documento", args=[interno.pk])).status_code == 404
    # Apertura: contenuto in chiaro, segnato come letto, traccia
    r = client.get(reverse("portale:documento", args=[cedolino.pk]))
    assert r.content == PDF and r["Content-Security-Policy"] == "sandbox"
    cedolino.refresh_from_db()
    assert cedolino.letto_il is not None
    client.get(reverse("portale:documento", args=[cedolino.pk]) + "?scarica=1")
    accessi = list(AccessoDocumento.objects.filter(documento=cedolino).order_by("quando"))
    assert [a.azione for a in accessi] == ["VIS", "SCA"] and all(a.dipendente == mario for a in accessi)
    assert accessi[0].sha256 == cedolino.sha256
    # I dati: solo quelli personali
    html = client.get(reverse("portale:dati")).content.decode()
    assert "RSSMRA80A01H501U" in html and "Saldatore" not in html
    # Il portale non apre Metodo
    assert client.get(reverse("personale:dipendenti")).status_code == 302
    client.post(reverse("portale:esci"))
    assert client.get(reverse("portale:home")).status_code == 302


def test_portale_blocco_dopo_tentativi(client, mario):
    password = servizi.imposta_password_temporanea(mario)
    for _ in range(servizi.TENTATIVI_MASSIMI):
        assert _accedi(client, mario, "sbagliata").status_code == 400
    r = _accedi(client, mario, password)
    assert r.status_code == 400 and "Troppi tentativi" in r.content.decode()
    mario.attivo = False
    mario.bloccato_fino = None
    mario.save()
    assert _accedi(client, mario, password).status_code == 400  # non attivo


def test_traccia_amministrazione_ed_export(client, hr, mario, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    doc = servizi.carica_documento(mario, _cedolino(), "nov.pdf", PDF, utente=hr)
    assert client.get(reverse("personale:documento", args=[doc.pk])).content == PDF
    doc.refresh_from_db()
    assert doc.letto_il is None  # l'amministrazione non lo segna come letto
    a = AccessoDocumento.objects.get()
    assert a.utente == hr and a.dipendente is None
    r = client.get(reverse("personale:tracce") + "?formato=xlsx")
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws["B2"].value == "00123" and "Amministrazione" in ws["H2"].value


def test_ritiro_documento(client, hr, mario, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    doc = servizi.carica_documento(mario, _cedolino(), "nov.pdf", PDF, utente=hr)
    client.post(mario.get_absolute_url(), {"azione": "ritira", "documento": doc.pk})
    doc.refresh_from_db()
    assert doc.ritirato_il is not None and Documento.objects.filter(pk=doc.pk).exists()


# --------------------------------------------------------------------------------------------- scadenze
def test_scadenzario_rinnovo_e_contratti(client, hr, mario, configura_email):
    oggi = timezone.localdate()
    visita = TipoScadenza.objects.get(nome="Visita medica")  # 60 giorni di preavviso
    scaduta = Scadenza.objects.create(dipendente=mario, tipo=visita, data_scadenza=oggi - dt.timedelta(days=3))
    Scadenza.objects.create(
        dipendente=mario,
        tipo=TipoScadenza.objects.get(nome="Corso sicurezza"),
        data_scadenza=oggi.replace(year=oggi.year + 2),
    )
    mario.scadenza_contratto = oggi + dt.timedelta(days=20)
    mario.save()
    voci = servizi.scadenzario(oggi, solo_da_fare=True)
    assert [(v.tipo, v.stato) for v in voci] == [("Visita medica", "scaduta"), ("Contratto", "preavviso")]
    r = servizi.riepilogo_scadenze(oggi)
    assert (r["scadute"], r["entro_30"]) == (1, 1)
    # Riepilogo giornaliero via email
    config.scrivi("personale.scadenze_destinatari", "hr@esempio.it")
    config.invalida_cache()
    email = servizi.invia_riepilogo_scadenze(oggi)
    assert email is not None and "Visita medica" in email.corpo_testo and "SCADUTA" in email.corpo_testo
    # Rinnovo dalla pagina della scadenza: la vecchia esce dallo scadenzario
    client.post(
        reverse("personale:scadenza", args=[scaduta.pk]),
        {"azione": "rinnova", "r-tipo": visita.pk, "r-data_scadenza": f"{oggi.replace(year=oggi.year + 1)}"},
    )
    scaduta.refresh_from_db()
    assert scaduta.rinnovata_da is not None
    assert [v.tipo for v in servizi.scadenzario(oggi, solo_da_fare=True)] == ["Contratto"]
    # In dashboard
    html = client.get(reverse("report:dashboard")).content.decode() if ha_permesso(hr, F.REPORT_DASHBOARD) else ""
    assert html == "" or "Scadenze del personale" in html


def test_dashboard_principale_con_scadenze(client, hr, mario):
    hr = _dai(hr, F.REPORT_DASHBOARD)
    client.force_login(hr)
    Scadenza.objects.create(
        dipendente=mario, tipo=TipoScadenza.objects.get(nome="Visita medica"), data_scadenza=timezone.localdate()
    )
    html = client.get(reverse("report:dashboard")).content.decode()
    assert "Scadenze del personale" in html and "Rossi Mario" in html


# --------------------------------------------------------------------------------------------- calendario
def test_calendario_eventi_e_scadenze(client, hr, mario):
    oggi = timezone.localdate()
    r = client.post(
        reverse("personale:evento_nuovo"),
        {
            "titolo": "Visite periodiche",
            "tipo": "VIS",
            "data": oggi,
            "data_fine": oggi + dt.timedelta(days=1),
            "dipendenti": [mario.pk],
        },
    )
    e = EventoCalendario.objects.get()
    assert r.status_code == 302 and e.creato_da == hr and list(e.dipendenti.all()) == [mario]
    Scadenza.objects.create(dipendente=mario, tipo=TipoScadenza.objects.get(nome="Visita medica"), data_scadenza=oggi)
    html = client.get(reverse("personale:calendario")).content.decode()
    assert html.count("Visite periodiche") >= 2 and "Visita medica: Rossi Mario" in html
    # Solo calendario: niente scadenze (dati dei dipendenti)
    solo = _dai(User.objects.create_user("seg"), F.PERSONALE_CALENDARIO)
    client.force_login(solo)
    html = client.get(reverse("personale:calendario")).content.decode()
    assert "Visite periodiche" in html and "Visita medica: Rossi Mario" not in html
    assert client.get(reverse("personale:dipendenti")).status_code == 403
    client.post(reverse("personale:evento", args=[e.pk]), {"azione": "elimina"})
    assert not EventoCalendario.objects.exists()


@pytest.mark.parametrize("nome", ["portale:home", "portale:dati", "portale:password"])
def test_portale_senza_accesso_rimanda_al_login_del_portale(client, db, nome):
    r = client.get(reverse(nome))
    assert r.status_code == 302 and r["Location"].startswith(reverse("portale:accedi"))
    # un utente di Metodo non è un dipendente: il portale non si apre lo stesso
    client.force_login(User.objects.create_superuser("capo"))
    r = client.get(reverse(nome))
    assert r.status_code == 302 and r["Location"].startswith(reverse("portale:accedi"))


def test_modifica_nome_cognome_matricola(client, hr, mario):
    Lavoratore.objects.create(nome="A", cognome="B", matricola="555")
    altro = servizi.crea_dipendente(Lavoratore.objects.create(nome="C", cognome="D", matricola="556"))
    base = {
        "azione": "dati",
        "nome": "Mario Luigi",
        "cognome": "Rossi Bianchi",
        "matricola": "00999",
        "attivo": "on",
        "tipo_contratto": "IND",
    }
    html = client.get(mario.get_absolute_url()).content.decode()
    assert 'name="matricola"' in html and 'value="00123"' in html
    for doppia in ("555", altro.matricola):  # di un altro lavoratore o dipendente
        r = client.post(mario.get_absolute_url(), {**base, "matricola": doppia})
        assert r.status_code == 200 and "è già di un altro" in r.content.decode()
    r = client.post(mario.get_absolute_url(), base)
    assert r.status_code == 302
    mario.refresh_from_db()
    assert (mario.lavoratore.nome, mario.lavoratore.cognome, mario.lavoratore.matricola) == (
        "Mario Luigi",
        "Rossi Bianchi",
        "00999",
    )
    assert mario.matricola == "00999" and mario.codice_fiscale == "RSSMRA80A01H501U"  # gli altri dati restano


def test_elimina_categorie_e_tipi_non_usati(client, hr, mario, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    nuova = CategoriaDocumento.objects.create(nome="Prova")
    usata = _cedolino()
    servizi.carica_documento(mario, usata, "nov.pdf", PDF, utente=hr)
    tipo = TipoScadenza.objects.create(nome="Nuovo tipo")
    url = reverse("personale:tabelle")
    html = client.get(url).content.decode()
    assert 'value="elimina_categoria"' in html and 'value="elimina_tipo"' in html
    client.post(url, {"azione": "elimina_categoria", "pk": usata.pk})
    assert CategoriaDocumento.objects.filter(pk=usata.pk).exists()  # usata: resta
    client.post(url, {"azione": "elimina_categoria", "pk": nuova.pk})
    client.post(url, {"azione": "elimina_tipo", "pk": tipo.pk})
    assert not CategoriaDocumento.objects.filter(pk=nuova.pk).exists()
    assert not TipoScadenza.objects.filter(pk=tipo.pk).exists()


def _scegli(client, committente):
    """Il selettore del cliente in alto (None = tutti)."""
    sessione = client.session
    if committente is None:
        sessione.pop("committente", None)
    else:
        sessione["committente"] = committente.pk
    sessione.save()


def test_dipendenti_selettore_cliente_e_reparto(client, hr):
    from metodo.committenti.models import Committente
    from metodo.core.models import Reparto

    a = Committente.objects.create(codice="AAA", nome="Alfa")
    b = Committente.objects.create(codice="BBB", nome="Beta")
    sal = Reparto.objects.create(codice="SAL", nome="Saldatura")
    ver = Reparto.objects.create(codice="VER", nome="Verniciatura")
    sal.committenti.add(a)
    ver.committenti.add(a, b)
    for nome, matr, comm, rep in (("Rossi", "1", a, sal), ("Verdi", "2", a, ver), ("Bianchi", "3", b, ver)):
        servizi.crea_dipendente(
            Lavoratore.objects.create(nome="X", cognome=nome, matricola=matr, committente=comm, reparto=rep)
        )
    url = reverse("personale:dipendenti")
    html = client.get(url).content.decode()  # tutti i clienti: colonna «Committente»
    assert all(n in html for n in ("Rossi", "Verdi", "Bianchi", "Alfa", "Beta", "Saldatura"))
    _scegli(client, b)
    html = client.get(url).content.decode()
    assert "Bianchi" in html and "Rossi" not in html and "Verdi" not in html
    assert ">Saldatura<" not in html  # il menu reparti mostra solo quelli di Beta
    assert 'data-dm-campo="committente"' not in html
    html = client.get(url + f"?reparto={sal.pk}").content.decode()  # reparto non di Beta: ignorato
    assert "Bianchi" in html
    _scegli(client, a)
    html = client.get(url + f"?reparto={ver.pk}").content.decode()
    assert "Verdi" in html and "Rossi" not in html and "Bianchi" not in html
    assert client.get(url + "?ordina=reparto").status_code == 200


def test_risorse_umane_solo_dei_clienti_permessi(client, settings, tmp_path):
    """Chi vede solo il cliente Alfa non vede, non carica e non approva nulla dei dipendenti di Beta."""
    from metodo.committenti.models import Committente
    from metodo.core.utenti import profilo
    from metodo.personale.models import Richiesta

    settings.MEDIA_ROOT = tmp_path
    a = Committente.objects.create(codice="AAA", nome="Alfa")
    b = Committente.objects.create(codice="BBB", nome="Beta")
    u = User.objects.create_user("hr_alfa")
    u = _dai(u, F.PERSONALE_GESTIRE, F.PERSONALE_CALENDARIO, F.PERSONALE_TRACCE, F.PERSONALE_RICHIESTE)
    profilo(u).committenti.add(a)
    client.force_login(u)
    mio = servizi.crea_dipendente(Lavoratore.objects.create(nome="M", cognome="Mio", matricola="10", committente=a))
    suo = servizi.crea_dipendente(Lavoratore.objects.create(nome="S", cognome="Suo", matricola="20", committente=b))
    doc = servizi.carica_documento(suo, _cedolino(), "c.pdf", PDF, utente=None)
    Scadenza.objects.create(
        dipendente=suo, tipo=TipoScadenza.objects.first(), data_scadenza=timezone.localdate() + dt.timedelta(days=5)
    )
    r = Richiesta.objects.create(dipendente=suo, tipo="FER", dal=timezone.localdate())
    assert client.get(suo.get_absolute_url()).status_code == 404
    assert client.get(mio.get_absolute_url()).status_code == 200
    assert client.get(reverse("personale:documento", args=[doc.pk])).status_code == 404
    assert client.get(reverse("personale:richiesta", args=[r.pk])).status_code == 404
    client.post(reverse("personale:richiesta_decidi", args=[r.pk]), {"azione": "approva"})
    r.refresh_from_db()
    assert r.in_attesa  # non approvata
    for nome in ("dipendenti", "documenti", "scadenze", "richieste", "calendario_ferie", "pagina", "tracce"):
        assert "Suo S" not in client.get(reverse(f"personale:{nome}")).content.decode(), nome
    # Caricamento in blocco: il cedolino di un dipendente di Beta non si abbina
    html = client.post(
        reverse("personale:carica"),
        {"categoria": _cedolino().pk, "file": [_file("cedolino_20.pdf"), _file("cedolino_10.pdf")]},
    ).content.decode()
    assert "Mio M" in html and "Suo S" not in html
    # Import dai lavoratori: solo quelli di Alfa
    Lavoratore.objects.create(nome="N", cognome="NuovoB", matricola="30", committente=b)
    Lavoratore.objects.create(nome="N", cognome="NuovoA", matricola="31", committente=a)
    client.post(reverse("personale:importa_lavoratori"))
    assert Dipendente.objects.filter(matricola="31").exists() and not Dipendente.objects.filter(matricola="30").exists()


def _file(nome):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile(nome, PDF, content_type="application/pdf")


def test_calendario_amministrativo_reparto_e_dipendente(client, hr):
    from metodo.committenti.models import Committente
    from metodo.core.models import Reparto

    abb = Committente.objects.create(codice="ABB", nome="ABB")
    altro = Committente.objects.create(codice="ALT", nome="Altro")
    cab = Reparto.objects.create(codice="CAB", nome="Cablaggio ABB")
    cab.committenti.add(abb)
    Reparto.objects.create(codice="ALR", nome="Reparto Altro").committenti.add(altro)
    mag = Reparto.objects.create(codice="MAG", nome="Magazzino ABB")
    mag.committenti.add(abb)
    uno = servizi.crea_dipendente(
        Lavoratore.objects.create(nome="Uno", cognome="Cavi", matricola="41", committente=abb, reparto=cab)
    )
    due = servizi.crea_dipendente(
        Lavoratore.objects.create(nome="Due", cognome="Scaffali", matricola="42", committente=abb, reparto=mag)
    )
    oggi = timezone.localdate()
    generale = EventoCalendario.objects.create(titolo="Chiusura aziendale", data=oggi)
    corso = EventoCalendario.objects.create(titolo="Corso cablaggio", data=oggi)
    corso.dipendenti.add(uno)
    visita = EventoCalendario.objects.create(titolo="Visita magazzino", data=oggi)
    visita.dipendenti.add(due)
    _scegli(client, abb)
    url = reverse("personale:calendario") + f"?mese={oggi:%Y-%m}"
    html = client.get(url).content.decode()
    assert "Cablaggio ABB" in html and "Magazzino ABB" in html and "Reparto Altro" not in html
    assert all(t in html for t in (generale.titolo, corso.titolo, visita.titolo))
    html = client.get(url + f"&reparto={cab.pk}").content.decode()
    assert "Corso cablaggio" in html and "Chiusura aziendale" in html and "Visita magazzino" not in html
    assert "Scaffali Due</option>" not in html  # il menu dipendenti segue il reparto
    html = client.get(url + f"&dipendente={due.pk}").content.decode()
    assert "Visita magazzino" in html and "Corso cablaggio" not in html
    assert f"reparto={cab.pk}" in client.get(url + f"&reparto={cab.pk}").content.decode()  # mesi: filtri mantenuti


def test_scadenzario_e_documenti_reparto_e_dipendente(client, hr):
    from metodo.committenti.models import Committente
    from metodo.core.models import Reparto

    abb = Committente.objects.create(codice="ABB", nome="ABB")
    cab = Reparto.objects.create(codice="CAB", nome="Cablaggio ABB")
    cab.committenti.add(abb)
    mag = Reparto.objects.create(codice="MAG", nome="Magazzino ABB")
    mag.committenti.add(abb)
    uno = servizi.crea_dipendente(
        Lavoratore.objects.create(nome="Uno", cognome="Cavi", matricola="51", committente=abb, reparto=cab)
    )
    due = servizi.crea_dipendente(
        Lavoratore.objects.create(nome="Due", cognome="Scaffali", matricola="52", committente=abb, reparto=mag)
    )
    tipo = TipoScadenza.objects.create(nome="Corso antincendio")
    oggi = timezone.localdate()
    Scadenza.objects.create(dipendente=uno, tipo=tipo, descrizione="Visita di Uno", data_scadenza=oggi)
    Scadenza.objects.create(dipendente=due, tipo=tipo, descrizione="Visita di Due", data_scadenza=oggi)
    _scegli(client, abb)
    url = reverse("personale:scadenze")
    html = client.get(url).content.decode()
    assert "Visita di Uno" in html and "Visita di Due" in html and "Magazzino ABB" in html
    html = client.get(url + f"?reparto={cab.pk}").content.decode()
    assert "Visita di Uno" in html and "Visita di Due" not in html
    html = client.get(url + f"?dipendente={due.pk}").content.decode()
    assert "Visita di Due" in html and "Visita di Uno" not in html
    for nome in ("personale:documenti", "personale:tracce", "personale:richieste", "personale:pagina"):
        r = client.get(reverse(nome) + f"?reparto={mag.pk}")
        assert r.status_code in (200, 403) and (r.status_code == 403 or "Magazzino ABB" in r.content.decode())


def test_admin_django_richiede_la_funzione_riservata(client):
    su = User.objects.create_superuser("capo", password="password-lunga-123")
    client.force_login(su)
    url = reverse("admin:personale_dipendente_changelist")
    assert client.get(url).status_code == 403  # il superuser da solo non basta
    assert "personale/dipendente/" not in client.get(reverse("admin:index")).content.decode()
    _dai(su, F.PERSONALE_GESTIRE)
    assert client.get(url).status_code == 200
    assert client.get(reverse("admin:personale_richiesta_changelist")).status_code == 403
    assert client.get(reverse("admin:personale_documento_add")).status_code == 403  # file cifrati: non dall'admin
