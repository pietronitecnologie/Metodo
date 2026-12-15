"""Metodo v3: i ticket seguono i clienti committenti dell'ordine."""

import pytest

from metodo.core.utenti import profilo
from metodo.ticket import servizi
from metodo.ticket.models import Ticket

from .test_committenti import _ordine, abb, dmg  # noqa: F401

pytestmark = pytest.mark.django_db


def test_ticket_solo_dei_committenti_visibili(client, dmg, abb, operatore, caporeparto):  # noqa: F811
    o_dmg, o_abb = _ordine(dmg, "0000100"), _ordine(abb, "0000200")
    t_dmg = servizi.apri(caporeparto, titolo="Su DMG", ordine=o_dmg)
    t_abb = servizi.apri(caporeparto, titolo="Su ABB", ordine=o_abb)
    servizi.apri(caporeparto, titolo="Senza ordine")
    profilo(operatore).committenti.set([dmg])
    client.force_login(operatore)
    elenco = client.get("/ticket/").content.decode()
    assert "Su DMG" in elenco and "Senza ordine" in elenco and "Su ABB" not in elenco
    assert client.get(t_dmg.get_absolute_url()).status_code == 200
    assert client.get(t_abb.get_absolute_url()).status_code == 404
    assert client.post(f"/ticket/{t_abb.pk}/azione/", {"azione": "commenta", "testo": "x"}).status_code == 404
    assert client.get(f"/ticket/ordine/{o_abb.pk}/").status_code == 404
    assert client.get(f"/ticket/nuovo/?ordine={o_abb.pk}").status_code == 404
    r = client.post("/ticket/nuovo/", {"titolo": "Furbo", "categoria": "ALT", "priorita": "2", "ordine": o_abb.pk})
    assert r.status_code == 200 and not Ticket.objects.filter(titolo="Furbo").exists()


def test_ticket_del_cliente_non_dell_utente(client, dmg, abb, operatore, caporeparto):  # noqa: F811
    """Senza ordine il ticket è del cliente su cui si lavora; lo vedono tutti gli utenti di quel cliente."""
    t_abb = servizi.apri(caporeparto, titolo="Pressa ABB", committente=abb)
    t_ord = servizi.apri(caporeparto, titolo="Su ordine ABB", ordine=_ordine(abb, "0000300"), committente=dmg)
    assert t_abb.committente == abb and t_ord.committente == abb  # con l'ordine vince il cliente dell'ordine
    assert servizi.apri(caporeparto, titolo="Predefinito").committente == dmg
    profilo(operatore).committenti.set([dmg])
    client.force_login(operatore)
    elenco = client.get("/ticket/", {"stato": ""}).content.decode()
    assert "Predefinito" in elenco and "Pressa ABB" not in elenco and "Su ordine ABB" not in elenco
    profilo(operatore).committenti.set([abb])
    client.force_login(operatore)
    elenco = client.get("/ticket/", {"stato": ""}).content.decode()
    assert "Pressa ABB" in elenco and "Su ordine ABB" in elenco and "Predefinito" not in elenco


def test_nuovo_ticket_sceglie_il_cliente_su_tutti(client, dmg, abb, caporeparto):  # noqa: F811
    client.force_login(caporeparto)
    pagina = client.get("/ticket/nuovo/").content.decode()
    assert 'name="committente"' in pagina
    r = client.post("/ticket/nuovo/", {"titolo": "Per ABB", "categoria": "ALT", "priorita": "2", "committente": abb.pk})
    assert r.status_code == 302 and Ticket.objects.get(titolo="Per ABB").committente == abb


def test_admin_ticket(admin_client, caporeparto):
    t = servizi.apri(caporeparto, titolo="In admin")
    assert admin_client.get("/admin/ticket/ticket/").status_code == 200
    assert admin_client.get(f"/admin/ticket/ticket/{t.pk}/change/").status_code == 200
    assert admin_client.get("/admin/ticket/eventoticket/").status_code == 200


def test_migrazione_assegna_il_cliente_dell_ordine(dmg, abb, caporeparto):  # noqa: F811
    import importlib

    from django.apps import apps

    migrazione = importlib.import_module("metodo.ticket.migrations.0002_committente")
    t = servizi.apri(caporeparto, titolo="Vecchio", ordine=_ordine(abb, "0000400"))
    senza = servizi.apri(caporeparto, titolo="Senza ordine")
    Ticket.objects.filter(pk=t.pk).update(committente=dmg)
    migrazione.dal_ordine(apps, None)
    t.refresh_from_db()
    senza.refresh_from_db()
    assert t.committente == abb and senza.committente == dmg
