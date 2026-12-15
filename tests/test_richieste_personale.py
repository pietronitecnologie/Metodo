"""Portale del dipendente: timbrature in sola lettura, richieste di ferie, permessi e giustificativi, approvazione."""

import datetime as dt
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission, User
from django.urls import reverse
from django.utils import timezone

from metodo.comunicazioni.models import EmailInUscita
from metodo.configurazione import servizi as config
from metodo.core.permessi import F, ha_permesso
from metodo.personale import richieste, servizi
from metodo.personale.models import Richiesta, StatoRichiesta
from metodo.timbrature.models import Causale, Giustificativo, Lavoratore, OrigineTimbratura, Timbratura

pytestmark = pytest.mark.django_db


def _dai(user, *codici):
    user.user_permissions.add(*Permission.objects.filter(content_type__model="funzionalita", codename__in=codici))
    return User.objects.get(pk=user.pk)


@pytest.fixture
def mario():
    lav = Lavoratore.objects.create(nome="Mario", cognome="Rossi", matricola="00123", ore_giornaliere=8)
    d = servizi.crea_dipendente(lav, email="mario@example.com")
    d.password = ""
    return d


@pytest.fixture
def portale(client, mario):
    """Client collegato al portale come Mario (password già cambiata)."""
    pw = servizi.imposta_password_temporanea(mario)
    mario.refresh_from_db()
    mario.deve_cambiare_password = False
    mario.save()
    client.post(reverse("portale:accedi"), {"matricola": mario.matricola, "password": pw})
    return client


@pytest.fixture
def ufficio():
    u = User.objects.create_user("ufficio", password="password-lunga-123")
    return _dai(u, F.PERSONALE_RICHIESTE)


def _lunedi_scorso():
    oggi = timezone.localdate()
    return oggi - dt.timedelta(days=oggi.weekday() + 7)


def _timbra(lav, giorno, ora, tipo):
    return Timbratura.objects.create(
        lavoratore=lav, tipo=tipo, momento=timezone.make_aware(dt.datetime.combine(giorno, ora))
    )


def test_permesso_riservato_e_menu(client, ufficio):
    root = User.objects.create_superuser("root")
    assert not ha_permesso(root, F.PERSONALE_RICHIESTE)
    client.force_login(root)
    assert client.get(reverse("personale:richieste")).status_code == 403
    client.force_login(ufficio)
    html = client.get(reverse("personale:pagina")).content.decode()
    assert "Ferie, permessi e giustificativi" in html and "Richieste in attesa" in html
    assert client.get(reverse("personale:dipendenti")).status_code == 403  # solo le richieste


def test_timbrature_in_sola_lettura(portale, mario):
    lun = _lunedi_scorso()
    _timbra(mario.lavoratore, lun, dt.time(8, 0), "ENT")
    _timbra(mario.lavoratore, lun, dt.time(17, 0), "USC")
    _timbra(mario.lavoratore, lun + dt.timedelta(days=1), dt.time(8, 0), "ENT")  # uscita dimenticata
    altro = Lavoratore.objects.create(nome="Anna", cognome="Bianchi", matricola="777")
    _timbra(altro, lun, dt.time(6, 30), "ENT")
    r = portale.get(reverse("portale:timbrature") + f"?mese={lun:%Y-%m}")
    html = r.content.decode()
    assert r.status_code == 200 and "Entrata 08:00" in html and "Uscita 17:00" in html
    assert "06:30" not in html  # solo le proprie
    assert "tipo=MAN&verso=USC" in html  # dal giorno senza uscita si apre la richiesta giusta
    assert html.count("<details") >= 2 and "<details open" not in html  # giorni chiusi, si aprono al clic
    # Nessun modo di modificarle: nessuna vista del portale scrive timbrature
    n = Timbratura.objects.count()
    portale.post(reverse("portale:timbrature"), {"tipo": "ENT"})
    assert Timbratura.objects.count() == n


def test_ferie_approvate_diventano_giustificativi(client, portale, mario, ufficio, configura_email):
    config.scrivi("personale.richieste_destinatari", ["hr@example.com"])
    config.invalida_cache()
    lun = timezone.localdate() + dt.timedelta(days=7 - timezone.localdate().weekday())
    dati = {"tipo": "FER", "dal": lun.isoformat(), "al": (lun + dt.timedelta(days=6)).isoformat(), "motivazione": ""}
    r = portale.post(reverse("portale:richieste"), dati)
    assert r.status_code == 302
    rich = Richiesta.objects.get()
    assert rich.stato == StatoRichiesta.IN_ATTESA and rich.causale.codice == "FER"
    avviso = EmailInUscita.objects.get(riferimento=f"personale:richiesta:{rich.pk}")
    assert avviso.destinatari == ["hr@example.com"] and "Nuova richiesta" in avviso.oggetto
    assert portale.post(reverse("portale:richieste"), dati).status_code == 400  # doppione
    # L'ufficio approva
    client.force_login(ufficio)
    assert client.get(rich.get_absolute_url()).status_code == 200
    r = client.post(rich.get_absolute_url(), {"azione": "approva", "causale": rich.causale_id, "ore": ""})
    assert r.status_code == 302
    rich.refresh_from_db()
    assert rich.stato == StatoRichiesta.APPROVATA and rich.decisa_da == ufficio
    gg = Giustificativo.objects.filter(lavoratore=mario.lavoratore).order_by("giorno")
    assert [g.giorno.weekday() for g in gg] == [0, 1, 2, 3, 4]  # sabato e domenica no
    assert all(g.ore == Decimal("8.00") and g.causale.codice == "FER" for g in gg)
    assert f"Richiesta n. {rich.pk}" in gg[0].nota
    # Esito al dipendente solo se attivato (di base no)
    assert not EmailInUscita.objects.filter(riferimento__endswith=":esito").exists()
    # Nel calendario dell'ufficio con permesso di gestione
    client.force_login(_dai(ufficio, F.PERSONALE_CALENDARIO))
    html = client.get(reverse("personale:calendario") + f"?mese={lun:%Y-%m}").content.decode()
    assert "Rossi" in html


def test_mancata_timbratura_approvata_aggiunge_la_timbratura(client, portale, mario, ufficio, configura_email):
    config.scrivi("personale.avvisa_esito_richieste", True)
    config.invalida_cache()
    lun = _lunedi_scorso()
    _timbra(mario.lavoratore, lun, dt.time(8, 0), "ENT")
    base = {"tipo": "MAN", "dal": lun.isoformat(), "verso": "USC", "ora": "17:00"}
    r = portale.post(reverse("portale:richieste"), base)
    assert r.status_code == 400 and "Spiega" in r.content.decode()  # motivazione obbligatoria
    domani = timezone.localdate() + dt.timedelta(days=1)
    r = portale.post(reverse("portale:richieste"), {**base, "dal": domani.isoformat(), "motivazione": "x"})
    assert r.status_code == 400 and "futuro" in r.content.decode()
    portale.post(reverse("portale:richieste"), {**base, "motivazione": "Badge dimenticato"})
    rich = Richiesta.objects.get()
    client.force_login(ufficio)
    client.post(rich.get_absolute_url(), {"azione": "approva"})
    t = Timbratura.objects.filter(lavoratore=mario.lavoratore, tipo="USC").get()
    assert timezone.localtime(t.momento).time() == dt.time(17, 0)
    assert t.origine == OrigineTimbratura.MANUALE and t.creata_da == ufficio and "Badge dimenticato" in t.nota
    esito = EmailInUscita.objects.get(riferimento=f"personale:richiesta:{rich.pk}:esito")
    assert "approvata" in esito.oggetto and esito.destinatari == ["mario@example.com"]
    html = portale.get(reverse("portale:timbrature") + f"?mese={lun:%Y-%m}").content.decode()
    assert "Uscita 17:00 ✎" in html


def test_uscita_anticipata_respinta_e_ritiro(client, portale, mario, ufficio):
    lun = _lunedi_scorso()
    portale.post(
        reverse("portale:richieste"),
        {"tipo": "USC", "dal": lun.isoformat(), "ora": "15:00", "ore": "2:00", "motivazione": "Visita"},
    )
    rich = Richiesta.objects.get()
    assert rich.ore == Decimal("2.00") and rich.causale.codice == "ROL"
    client.force_login(ufficio)
    client.post(rich.get_absolute_url(), {"azione": "respingi", "risposta": ""})
    rich.refresh_from_db()
    assert rich.in_attesa  # senza motivo non si respinge
    client.post(rich.get_absolute_url(), {"azione": "respingi", "risposta": "Serve il certificato"})
    rich.refresh_from_db()
    assert rich.stato == StatoRichiesta.RESPINTA and not Giustificativo.objects.exists()
    html = portale.get(reverse("portale:richieste")).content.decode()
    assert "Respinta" in html and "Serve il certificato" in html
    # Permesso a ore: l'ufficio cambia causale e ore approvando
    portale.post(reverse("portale:richieste"), {"tipo": "PER", "dal": lun.isoformat(), "ore": "3", "motivazione": ""})
    per = Richiesta.objects.get(tipo="PER")
    banca = Causale.objects.get(codice="BOR")
    client.post(per.get_absolute_url(), {"azione": "approva", "causale": banca.pk, "ore": "2,5"})
    g = Giustificativo.objects.get()
    assert g.causale == banca and g.ore == Decimal("2.50")
    # Ritiro: solo le proprie e solo in attesa
    portale.post(reverse("portale:richieste"), {"tipo": "ASS", "dal": lun.isoformat(), "motivazione": "Malattia"})
    ass = Richiesta.objects.get(tipo="ASS")
    portale.post(reverse("portale:richiesta_ritira", args=[per.pk]))
    per.refresh_from_db()
    assert per.stato == StatoRichiesta.APPROVATA
    portale.post(reverse("portale:richiesta_ritira", args=[ass.pk]))
    ass.refresh_from_db()
    assert ass.stato == StatoRichiesta.RITIRATA
    with pytest.raises(servizi.OperazioneNonValida):
        richieste.approva(ass, ufficio)


def test_richieste_di_un_altro_non_si_toccano(client, portale, mario):
    altro = servizi.crea_dipendente(Lavoratore.objects.create(nome="Anna", cognome="Bianchi", matricola="777"))
    r = Richiesta.objects.create(dipendente=altro, tipo="FER", dal=timezone.localdate())
    assert portale.post(reverse("portale:richiesta_ritira", args=[r.pk])).status_code == 404
    assert "Bianchi" not in portale.get(reverse("portale:richieste")).content.decode()


def test_portale_senza_accesso(client):
    for nome in ("portale:timbrature", "portale:richieste"):
        assert client.get(reverse(nome)).url == reverse("portale:accedi")


def test_calendario_ferie_approvazione_ed_excel(client, portale, mario, ufficio):
    import io

    from openpyxl import Workbook, load_workbook

    lun = timezone.localdate() + dt.timedelta(days=7 - timezone.localdate().weekday())
    portale.post(
        reverse("portale:richieste"),
        {"tipo": "FER", "dal": lun.isoformat(), "al": (lun + dt.timedelta(days=2)).isoformat()},
    )
    rich = Richiesta.objects.get()
    client.force_login(ufficio)
    url = reverse("personale:calendario_ferie") + f"?mese={lun:%Y-%m}"
    html = client.get(url).content.decode()
    assert "Rossi Mario" in html and "F?" in html and "Da approvare in questo mese (1)" in html
    # Approvazione dal calendario
    r = client.post(reverse("personale:richiesta_decidi", args=[rich.pk]), {"azione": "approva", "indietro": url})
    assert r.status_code == 302 and r.url == url
    rich.refresh_from_db()
    assert rich.stato == StatoRichiesta.APPROVATA and Giustificativo.objects.count() == 3
    html = client.get(url).content.decode()
    assert "F?" not in html and "dm-ok" in html
    # Esportazione: foglio importabile + tabellone
    r = client.get(reverse("personale:ferie_excel") + f"?mese={lun:%Y-%m}")
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Richieste", "Tabellone"]
    righe = list(wb["Richieste"].iter_rows(values_only=True))
    assert righe[0][:5] == ("Matricola", "Cognome", "Nome", "Tipo", "Dal") and righe[1][0] == "00123"
    assert righe[1][10] == "Approvata"
    assert client.get(reverse("personale:ferie_excel") + "?modello=1").status_code == 200
    # Importazione: anteprima, poi conferma
    nuovo = Workbook()
    ws = nuovo.active
    ws.title = "Richieste"
    ws.append(["Matricola", "Tipo", "Dal", "Al", "Ore", "Causale", "Stato"])
    ws.append(["123", "Permesso a ore", lun + dt.timedelta(days=3), None, 2, "ROL", "Approvata"])  # zeri tolti
    ws.append(["00123", "F", "01/03/2020", "03/03/2020", None, "", ""])  # passato: dall'ufficio si può
    ws.append(["999", "Ferie", lun, None, None, "", ""])  # matricola sconosciuta
    ws.append(["00123", "Ferie", lun, lun + dt.timedelta(days=2), None, "FER", "Approvata"])  # già presente
    ws.append(["00123", "Boh", lun, None, None, "", ""])  # tipo sconosciuto
    buf = io.BytesIO()
    nuovo.save(buf)
    buf.seek(0)
    buf.name = "ferie.xlsx"
    html = client.post(reverse("personale:ferie_importa"), {"file": buf}).content.decode()
    assert "2 righe da importare su 5" in html and "nessun dipendente con matricola 999" in html
    assert "già presente" in html and "tipo sconosciuto" in html and Richiesta.objects.count() == 1
    r = client.post(reverse("personale:ferie_importa"), {"conferma": "1"})
    assert Richiesta.objects.count() == 3
    per = Richiesta.objects.get(tipo="PER")
    assert per.stato == StatoRichiesta.APPROVATA and per.inserita_da == ufficio
    assert Giustificativo.objects.filter(causale__codice="ROL", ore=Decimal("2.00")).exists()
    vecchie = Richiesta.objects.get(dal=dt.date(2020, 3, 1))
    assert vecchie.in_attesa and vecchie.al == dt.date(2020, 3, 3)
    # Senza il permesso: niente
    client.force_login(User.objects.create_superuser("root"))
    assert client.get(reverse("personale:calendario_ferie")).status_code == 403
    assert client.get(reverse("personale:ferie_excel")).status_code == 403


def test_calendario_ferie_selettore_cliente(client, ufficio):
    import io

    from openpyxl import load_workbook

    from metodo.committenti.models import Committente
    from metodo.core.models import Reparto

    a = Committente.objects.create(codice="AAA", nome="Alfa")
    b = Committente.objects.create(codice="BBB", nome="Beta")
    saldatura = Reparto.objects.create(codice="SAL", nome="Saldatura")
    verniciatura = Reparto.objects.create(codice="VER", nome="Verniciatura")
    saldatura.committenti.add(a)
    verniciatura.committenti.add(b)
    rossi = servizi.crea_dipendente(
        Lavoratore.objects.create(nome="Mario", cognome="Rossi", matricola="1", committente=a, reparto=saldatura)
    )
    servizi.crea_dipendente(
        Lavoratore.objects.create(nome="Anna", cognome="Bianchi", matricola="2", committente=b, reparto=verniciatura)
    )
    Richiesta.objects.create(dipendente=rossi, tipo="FER", dal=timezone.localdate())
    client.force_login(ufficio)
    url = reverse("personale:calendario_ferie")
    html = client.get(url).content.decode()
    assert "Saldatura" in html and "Verniciatura" in html and "Rossi Mario" in html and "Bianchi Anna" in html
    sessione = client.session
    sessione["committente"] = b.pk  # selettore in alto: Beta
    sessione.save()
    html = client.get(url).content.decode()
    assert "Verniciatura" in html and "Saldatura" not in html and "Bianchi Anna" in html and "Rossi" not in html
    html = client.get(url + f"?reparto={saldatura.pk}").content.decode()  # reparto non di Beta: ignorato
    assert "Bianchi Anna" in html
    r = client.get(reverse("personale:ferie_excel"))
    righe = list(load_workbook(io.BytesIO(r.content))["Richieste"].iter_rows(values_only=True))
    assert len(righe) == 1  # solo l'intestazione: la richiesta è di un dipendente di Alfa


def test_calendario_ferie_reparti_del_cliente_anche_vuoti(client, ufficio):
    from metodo.committenti.models import Committente
    from metodo.core.models import Reparto

    a = Committente.objects.create(codice="AAA", nome="Alfa")
    abb = Committente.objects.create(codice="ABB", nome="ABB")
    cablaggio = Reparto.objects.create(codice="CAB", nome="Cablaggio ABB")
    cablaggio.committenti.add(abb)
    di_alfa = Reparto.objects.create(codice="ALF", nome="Reparto Alfa")
    di_alfa.committenti.add(a)
    client.force_login(ufficio)
    sessione = client.session
    sessione["committente"] = abb.pk
    sessione.save()
    html = client.get(reverse("personale:calendario_ferie")).content.decode()
    assert "Cablaggio ABB" in html and "Reparto Alfa" not in html  # nessun dipendente, ma è del cliente
    assert client.get(reverse("personale:calendario_ferie") + f"?reparto={cablaggio.pk}").status_code == 200
