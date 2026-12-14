"""Registro delle attività: lavori programmati, importazione ordini, casella, email, prelievo; pagina e permessi."""

import datetime as dt
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from metodo.core.permessi import applica_profilo
from metodo.registro import lavori
from metodo.registro.models import Area, Attivita, Livello
from metodo.registro.servizi import pulisci, registra

from .test_importazione import file_txt, importa, riga

pytestmark = pytest.mark.django_db


def test_registra_e_pulizia():
    a = registra(Area.CASELLA, Livello.OK, "x" * 400, "dettaglio")
    assert a.titolo == "x" * 300
    vecchia = registra(Area.LAVORI, Livello.OK, "vecchia")
    errore_vecchio = registra(Area.LAVORI, Livello.ERRORE, "errore vecchio")
    Attivita.objects.filter(pk__in=[vecchia.pk, errore_vecchio.pk]).update(
        momento=timezone.now() - dt.timedelta(days=100)
    )
    assert pulisci() == 1  # gli errori si tengono più a lungo
    assert set(Attivita.objects.values_list("titolo", flat=True)) == {"x" * 300, "errore vecchio"}


def _esegui(nome, ritorno=None, errore=None):
    task = SimpleNamespace(name=nome)
    lavori._prima(task_id="t1", task=task)
    if errore:
        lavori._errore(task_id="t1", exception=errore, einfo="Traceback…\nValueError: guasto")
        lavori._dopo(task_id="t1", task=task, retval=errore, state="FAILURE")
    else:
        lavori._dopo(task_id="t1", task=task, retval=ritorno, state="SUCCESS")


def test_lavori_programmati_registrati_da_soli():
    _esegui("metodo.importazione.tasks.leggi_casella_ordini", "2 messaggi nuovi, 1 file d'ordine")
    a = Attivita.objects.get()
    assert a.titolo == "Lettura casella ordini: 2 messaggi nuovi, 1 file d'ordine" and a.livello == Livello.OK
    assert a.lavoro == "metodo.importazione.tasks.leggi_casella_ordini" and a.durata is not None
    _esegui("metodo.importazione.tasks.leggi_casella_ordini", "saltata: lettura automatica disattivata")
    assert Attivita.objects.first().livello == Livello.INFO
    _esegui("metodo.importazione.tasks.leggi_casella_ordini", errore=ValueError("guasto"))
    e = Attivita.objects.first()
    assert e.livello == Livello.ERRORE and "guasto" in e.titolo and "Traceback" in e.dettaglio
    n = Attivita.objects.count()
    _esegui("metodo.comunicazioni.tasks.ritenta_email_in_coda", 0)  # ogni 5 minuti senza niente da fare: niente
    _esegui("metodo.comunicazioni.tasks.invia_email", None)  # la singola email: niente
    assert Attivita.objects.count() == n
    _esegui("metodo.comunicazioni.tasks.ritenta_email_in_coda", 3)
    assert Attivita.objects.first().titolo == "Invio email in coda: 3"


def test_ogni_file_importato_nel_registro():
    importa(file_txt(riga(), riga(n="0000002", art="ART-2")))
    a = Attivita.objects.get(area=Area.IMPORTAZIONE)
    assert a.livello == Livello.OK and "1 ordini nuovi" in a.titolo and a.collegamento.startswith("/importazione/file/")
    importa(file_txt(riga(), riga(n="0000002", art="ART-2")), nome="copia.TXT")  # stesso contenuto: duplicato
    assert Attivita.objects.filter(area=Area.IMPORTAZIONE).first().livello == Livello.INFO
    importa(b"contenuto che non e' un file d'ordine", nome="rotto.TXT")
    rotto = Attivita.objects.filter(area=Area.IMPORTAZIONE).first()
    assert rotto.livello == Livello.ERRORE and "rotto.TXT" in rotto.titolo and "Problemi" in rotto.dettaglio


def test_email_della_casella_non_importate():
    from email.message import EmailMessage

    from metodo.importazione import posta
    from metodo.importazione.models import EsitoMessaggio

    msg = EmailMessage()
    msg["From"], msg["Subject"], msg["Message-ID"] = "x@altro.it", "Ordine 4300", "<1@x>"
    posta._registra("ordini@esempio.it", 1, 7, msg, timezone.now(), EsitoMessaggio.SCARTATO, "mittente non ammesso")
    a = Attivita.objects.get(area=Area.CASELLA)
    assert a.livello == Livello.AVVISO and "Ordine 4300" in a.titolo and "mittente non ammesso" in a.dettaglio


def test_pagina_e_permessi(client):
    from django_celery_beat.models import IntervalSchedule, PeriodicTask

    ogni = IntervalSchedule.objects.create(every=30, period=IntervalSchedule.MINUTES)
    PeriodicTask.objects.create(
        name="Lettura casella ordini", task="metodo.importazione.tasks.leggi_casella_ordini", interval=ogni
    )
    _esegui("metodo.importazione.tasks.leggi_casella_ordini", "nessun messaggio nuovo")
    Attivita.objects.update(momento=timezone.now() - dt.timedelta(hours=3))  # da 3 ore non gira: beat fermo?
    registra(Area.IMPORTAZIONE, Livello.ERRORE, "ordini.TXT: file non valido")
    u = User.objects.create_user("capo")
    applica_profilo(u, "Amministratore")
    client.force_login(u)
    pagina = client.get("/registro/").content.decode()
    assert "ogni 30 minuti" in pagina and "nessun messaggio nuovo" in pagina and "non gira da troppo" in pagina
    assert "ordini.TXT: file non valido" in pagina
    solo = client.get("/registro/", {"livello": "errori"}, HTTP_HX_REQUEST="true").content.decode()
    assert "ordini.TXT" in solo and "nessun messaggio nuovo" not in solo
    assert "Registro attività" in client.get("/utilita/").content.decode()
    cliente = User.objects.create_user("cliente")
    applica_profilo(cliente, "Cliente")
    client.force_login(cliente)
    assert client.get("/registro/").status_code == 403


def test_area_email_in_uscita_mostra_la_coda(client):
    from metodo.comunicazioni.models import EmailInUscita, StatoEmail

    inviata = EmailInUscita.objects.create(
        oggetto="[Metodo][Nota ordine X]",
        corpo_testo="t",
        mittente="m@esempio.it",
        destinatari=["cliente@esempio.it"],
        stato=StatoEmail.INVIATA,
        inviata_il=timezone.now(),
    )
    EmailInUscita.objects.create(
        oggetto="Report settimanale",
        corpo_testo="t",
        mittente="m@esempio.it",
        destinatari=["capo@esempio.it"],
        stato=StatoEmail.FALLITA,
        tentativi=5,
        ultimo_errore="SMTPRecipientsRefused: indirizzo rifiutato",
    )
    EmailInUscita.objects.filter(pk=inviata.pk).update(creata_il=timezone.now() - dt.timedelta(days=20))
    u = User.objects.create_user("capo")
    applica_profilo(u, "Amministratore")
    client.force_login(u)
    pagina = client.get("/registro/", {"area": "EML"}).content.decode()
    assert "Report settimanale" in pagina and "indirizzo rifiutato" in pagina and "capo@esempio.it" in pagina
    assert "[Metodo][Nota ordine X]" not in pagina  # fuori dagli ultimi 7 giorni
    tutte = client.get("/registro/", {"area": "EML", "giorni": "30"}, HTTP_HX_REQUEST="true").content.decode()
    assert "[Metodo][Nota ordine X]" in tutte and "Inviata" in tutte and "cliente@esempio.it" in tutte
    errori = client.get(
        "/registro/", {"area": "EML", "giorni": "30", "livello": "errori"}, HTTP_HX_REQUEST="true"
    ).content.decode()
    assert "Report settimanale" in errori and "[Metodo][Nota ordine X]" not in errori
    cerca = client.get("/registro/", {"area": "EML", "giorni": "30", "cerca": "cliente@"}).content.decode()
    assert "[Metodo][Nota ordine X]" in cerca and "Report settimanale" not in cerca
