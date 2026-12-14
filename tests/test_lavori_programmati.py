"""Lavori e report programmati: accendere/spegnere, orario e frequenza, esecuzione immediata; il comando di
configurazione non cancella le scelte fatte dalla pagina. Menu Utilità con tutte le utilità."""

from io import StringIO

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django_celery_beat.models import PeriodicTask

from metodo.configurazione import servizi as config
from metodo.core.menu import menu_utente
from metodo.core.permessi import applica_profilo

pytestmark = pytest.mark.django_db
URL = "/registro/lavori/"


@pytest.fixture
def admin(client):
    u = User.objects.create_user("admin-lav")
    applica_profilo(u, "Amministratore")
    u = User.objects.get(pk=u.pk)
    client.force_login(u)
    call_command("configura_pianificazioni", stdout=StringIO())
    return u


def _lavoro(nome):
    return PeriodicTask.objects.select_related("crontab", "interval").get(name=nome)


def test_pagina_accendi_spegni_orario_frequenza(client, admin):
    pagina = client.get(URL).content.decode()
    assert "Report pianificazione" in pagina and "lun-ven alle 6:00" in pagina and "ogni 30 minuti" in pagina
    report = _lavoro("Report pianificazione")
    # Spento qui = spento anche in Configurazione (niente doppio interruttore)
    client.post(URL, {"lavoro": report.pk, "azione": "disattiva"})
    config.invalida_cache()
    assert not _lavoro("Report pianificazione").enabled and config.leggi("pianificazione.report_automatico") is False
    client.post(URL, {"lavoro": report.pk, "azione": "attiva"})
    config.invalida_cache()
    assert _lavoro("Report pianificazione").enabled and config.leggi("pianificazione.report_automatico") is True
    # Nuovo orario e giorni
    client.post(URL, {"lavoro": report.pk, "azione": "orario", "ora": "07:45", "giorni": ["1", "3", "5"]})
    r = _lavoro("Report pianificazione")
    assert (r.crontab.hour, r.crontab.minute, r.crontab.day_of_week, r.crontab.timezone.key) == (
        "7",
        "45",
        "1,3,5",
        "Europe/Rome",
    )
    assert "lun, mer, ven alle 7:45" in client.get(URL).content.decode()
    # Frequenza della casella
    casella = _lavoro("Lettura casella ordini")
    client.post(URL, {"lavoro": casella.pk, "azione": "intervallo", "minuti": "10"})
    assert _lavoro("Lettura casella ordini").interval.every == 10
    r = client.post(URL, {"lavoro": casella.pk, "azione": "intervallo", "minuti": "0"}, follow=True)
    assert "da 1 a 1440" in r.content.decode()
    # Esecuzione immediata
    r = client.post(URL, {"lavoro": _lavoro("Pulizia del registro").pk, "azione": "esegui"}, follow=True)
    assert "avviato" in r.content.decode()

    # Un aggiornamento (configura_pianificazioni) non rimette gli orari predefiniti...
    call_command("configura_pianificazioni", stdout=StringIO())
    assert (
        _lavoro("Report pianificazione").crontab.hour == "7" and _lavoro("Lettura casella ordini").interval.every == 10
    )
    # ...a meno di chiederlo
    call_command("configura_pianificazioni", "--ripristina", stdout=StringIO())
    assert (
        _lavoro("Report pianificazione").crontab.hour == "6" and _lavoro("Lettura casella ordini").interval.every == 30
    )


def test_permessi(client, admin):
    op = User.objects.create_user("op-lav")
    applica_profilo(op, "Operatore")
    client.force_login(op)
    assert client.get(URL).status_code == 403


def test_menu_utilita_con_tutte_le_utilita(admin):
    menu = menu_utente(admin, "/", None)
    [utilita] = [s for s in menu["sezioni"] if s["titolo"] == "Utilità"]
    voci = [v["etichetta"] for v in utilita["voci"]]
    assert voci == [
        "Importazione ordini",
        "Errori di importazione",
        "Registro attività",
        "Ristampa etichette da DDT",
        "Gestione annunci",
        "Scorporazione di massa",
        "Cambia ordine",
        "Reparto degli articoli",
    ]
    [amm] = [s for s in menu["sezioni"] if s["titolo"] == "Amministrazione"]
    assert "Lavori e report programmati" in [v["etichetta"] for v in amm["voci"]]
