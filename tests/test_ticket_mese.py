"""Ticket: filtro per data di apertura e visualizzazione mensile (calendario)."""

import datetime as dt

import pytest
from django.utils import timezone

from metodo.ticket import servizi
from metodo.ticket.models import Stato, Ticket
from metodo.ticket.views import MESI

pytestmark = pytest.mark.django_db


def _ticket(utente, titolo, giorno, stato=Stato.APERTO):
    t = servizi.apri(utente, titolo=titolo)
    momento = timezone.make_aware(dt.datetime.combine(giorno, dt.time(10)))
    Ticket.objects.filter(pk=t.pk).update(aperto_il=momento, stato=stato)
    return t


def test_filtro_per_data_e_mese(client, caporeparto):
    _ticket(caporeparto, "Di marzo", dt.date(2026, 3, 10), Stato.CHIUSO)
    _ticket(caporeparto, "Di aprile", dt.date(2026, 4, 2))
    client.force_login(caporeparto)
    marzo = client.get("/ticket/", {"stato": "", "mese": "2026-03"}).content.decode()
    assert "Di marzo" in marzo and "Di aprile" not in marzo
    intervallo = client.get("/ticket/", {"stato": "", "dal": "2026-04-01", "al": "2026-04-30"}).content.decode()
    assert "Di aprile" in intervallo and "Di marzo" not in intervallo
    errato = client.get("/ticket/", {"mese": "2026-13"})
    assert errato.status_code == 200 and "Mese non valido" in errato.content.decode()


def test_vista_mensile(client, caporeparto):
    _ticket(caporeparto, "Chiuso a marzo", dt.date(2026, 3, 10), Stato.CHIUSO)
    _ticket(caporeparto, "Aperto ad aprile", dt.date(2026, 4, 2))
    client.force_login(caporeparto)
    pagina = client.get("/ticket/", {"vista": "mese", "mese": "2026-03", "stato": ""}).content.decode()
    assert "Marzo 2026" in pagina and "dm-calendario-ticket" in pagina
    assert "Chiuso a marzo" in pagina and "Aperto ad aprile" not in pagina
    assert "mese=2026-02" in pagina and "mese=2026-04" in pagina  # mese precedente e successivo
    # htmx: solo la tabella (calendario), dal pulsante «Mese» si parte dal mese corrente con tutti gli stati
    oggi = timezone.localdate()
    corrente = client.get("/ticket/", {"vista": "mese"}, HTTP_HX_REQUEST="true").content.decode()
    assert "dm-calendario-ticket" in corrente and f"{MESI[oggi.month]} {oggi.year}" in corrente
    elenco = client.get("/ticket/").content.decode()
    assert "vista=mese" in elenco and "dm-calendario-ticket" not in elenco


def test_giorno_affollato_rimanda_all_elenco(client, caporeparto):
    for i in range(7):
        _ticket(caporeparto, f"Pieno {i}", dt.date(2026, 5, 6))
    client.force_login(caporeparto)
    pagina = client.get("/ticket/", {"vista": "mese", "mese": "2026-05", "stato": ""}).content.decode()
    assert "+2 altri" in pagina and "dal=2026-05-06" in pagina
