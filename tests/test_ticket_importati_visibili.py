"""Ticket importati dal vecchio Metodo (tutti chiusi, con o senza ordine): devono comparire nell'elenco."""

import datetime as dt

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from metodo.core.permessi import applica_profilo
from metodo.ticket import servizi
from metodo.ticket.models import EventoTicket, Stato, Ticket, TipoEvento
from tests.test_report import dati  # noqa: F401

pytestmark = pytest.mark.django_db


def test_ticket_chiusi_importati_nell_elenco(client, dati):  # noqa: F811
    vecchio = timezone.now() - dt.timedelta(days=400)
    for i, ordine in enumerate([None, dati["aperto"]]):
        Ticket.objects.create(
            titolo=f"Importato {i}",
            stato=Stato.CHIUSO,
            ordine=ordine,
            aperto_da=None,
            aperto_il=vecchio,
            preso_in_carico_il=vecchio,
            chiuso_il=vecchio + dt.timedelta(hours=3),
        )
    importato = Ticket.objects.get(titolo="Importato 0")
    EventoTicket.objects.create(ticket=importato, tipo=TipoEvento.APERTURA, autore=None, momento=vecchio)
    capo = User.objects.create_user("capo-nuovo")
    applica_profilo(capo, "Caporeparto")
    nuovo = servizi.apri(capo, titolo="Creato in v3", descrizione="", categoria="ALT", priorita="2")
    for profilo in ("Amministratore", "Caporeparto", "Operatore"):
        u = User.objects.create_user(f"t-{profilo.lower()}")
        applica_profilo(u, profilo)
        client.force_login(u)
        for parametri in ({"stato": ""}, {"stato": "CHI"}):
            r = client.get("/ticket/", parametri)
            html = r.content.decode()
            assert r.status_code == 200, (profilo, parametri)
            assert "Importato 0" in html and "Importato 1" in html, (profilo, parametri)
            r = client.get("/ticket/", parametri, HTTP_HX_REQUEST="true")
            assert r.status_code == 200 and "Importato 1" in r.content.decode(), (profilo, parametri)
        assert "Creato in v3" in client.get("/ticket/").content.decode(), profilo  # di base: i non chiusi
        assert client.get(importato.get_absolute_url()).status_code == 200
        assert client.get(nuovo.get_absolute_url()).status_code == 200
