"""Ticket da email: la casella dei ticket apre ticket, le risposte diventano commenti."""

import datetime as dt
from email.message import EmailMessage

import pytest
from django.test import override_settings
from django.utils import timezone

from metodo.comunicazioni.models import EmailInUscita
from metodo.configurazione import servizi as config
from metodo.importazione.models import StatoCasella
from metodo.ticket import posta
from metodo.ticket.models import AllegatoTicket, EventoTicket, Ticket

from .test_posta import FakeIMAP

pytestmark = pytest.mark.django_db


def _imposta(valori):
    config.scrivi_molti(valori)
    config.invalida_cache()  # nei test la transazione non si chiude: la cache si svuota a mano


def _mail(mittente, oggetto, testo="Non funziona la pressa", message_id=None, allegati=None, intestazioni=None):
    m = EmailMessage()
    m["From"], m["Subject"] = mittente, oggetto
    m["Message-ID"] = message_id or f"<{abs(hash((mittente, oggetto, testo)))}@example.com>"
    for k, v in (intestazioni or {}).items():
        m[k] = v
    m.set_content(testo)
    for nome, dati in (allegati or {}).items():
        m.add_attachment(dati, maintype="application", subtype="pdf", filename=nome)
    return m.as_bytes()


@pytest.fixture
def casella(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _imposta(
        {
            "ticket.casella_server": "imap.example.com",
            "ticket.casella_utente": "ticket@example.com",
            "ticket.casella_password": "segreta",
            "ticket.notifica_nuovi": ["assistenza@example.com"],
        }
    )
    c = posta.parametri()
    StatoCasella.objects.create(casella=posta.nome_casella(c), letto_fino_al=timezone.now() - dt.timedelta(hours=2))
    return c


def _leggi(messaggi):
    imap = FakeIMAP(dict(enumerate(messaggi, start=1)))
    return posta.leggi_casella(client_factory=lambda: imap)


@override_settings(CELERY_TASK_ALWAYS_EAGER=False)
def test_email_apre_ticket_con_allegati_e_conferma(casella, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks():
        esito = _leggi(
            [_mail("Mario Rossi <mario@cliente.it>", "Pressa ferma", allegati={"foto.pdf": b"%PDF-1.4 prova"})]
        )
    assert esito.eseguita and esito.aperti == 1
    t = Ticket.objects.get()
    assert t.titolo == "Pressa ferma" and "pressa" in t.descrizione and t.email_mittente == "mario@cliente.it"
    assert t.aperto_da is None and t.committente.predefinito
    a = AllegatoTicket.objects.get()
    assert a.nome == "foto.pdf" and a.ticket == t and a.file.read() == b"%PDF-1.4 prova"
    conferma = EmailInUscita.objects.get(destinatari=["mario@cliente.it"])
    assert conferma.oggetto == f"[Ticket #{t.pk}] Pressa ferma" and conferma.rispondi_a == ["ticket@example.com"]
    assert EmailInUscita.objects.filter(destinatari=["assistenza@example.com"]).exists()
    # rilettura: nessun doppione
    _leggi([_mail("Mario Rossi <mario@cliente.it>", "Pressa ferma", allegati={"foto.pdf": b"%PDF-1.4 prova"})])
    assert Ticket.objects.count() == 1


def test_risposta_diventa_commento(casella):
    _leggi([_mail("mario@cliente.it", "Pressa ferma")])
    t = Ticket.objects.get()
    _leggi([_mail("mario@cliente.it", f"Re: [Ticket #{t.pk}] Pressa ferma", "Ora fa anche rumore", "<r1@x>")])
    assert Ticket.objects.count() == 1
    commento = EventoTicket.objects.get(ticket=t, message_id="<r1@x>")
    assert "Ora fa anche rumore" in commento.testo and "mario@cliente.it" in commento.testo


def test_risposte_automatiche_e_mittenti_non_ammessi(casella, utente_factory=None):
    from django.contrib.auth.models import User

    _imposta({"ticket.casella_mittenti": ["ammesso@cliente.it"]})
    User.objects.create_user("interno", email="interno@azienda.it")
    _leggi(
        [
            _mail("ignoto@spam.it", "Offerta imperdibile"),
            _mail("ammesso@cliente.it", "Fuori sede", intestazioni={"Auto-Submitted": "auto-replied"}),
            _mail("MAILER-DAEMON@example.com", "Undelivered"),
            _mail("ticket@example.com", "Da me stessa"),
            _mail("ammesso@cliente.it", "Richiesta vera"),
            _mail("Interno <INTERNO@azienda.it>", "Da un utente di Metodo"),
        ]
    )
    titoli = set(Ticket.objects.values_list("titolo", flat=True))
    assert titoli == {"Richiesta vera", "Da un utente di Metodo"}
    assert Ticket.objects.get(titolo="Da un utente di Metodo").aperto_da.username == "interno"


def test_casella_spenta_o_non_configurata(settings):
    assert posta.leggi_casella().motivo == "casella dei ticket non configurata"
    _imposta(
        {
            "ticket.casella_server": "imap.example.com",
            "ticket.casella_utente": "t@example.com",
            "ticket.casella_password": "x",
            "ticket.casella_attiva": False,
        }
    )
    assert posta.leggi_casella().motivo == "lettura automatica disattivata"


def test_prima_lettura_parte_da_adesso(settings):
    _imposta(
        {"ticket.casella_server": "imap.example.com", "ticket.casella_utente": "t@x.it", "ticket.casella_password": "x"}
    )
    esito = _leggi([_mail("mario@cliente.it", "Vecchia")])
    assert "prima lettura" in esito.motivo and not Ticket.objects.exists()


def test_html_senza_testo_semplice():
    m = EmailMessage()
    m["From"], m["Subject"] = "a@b.it", "x"
    m.set_content("<p>Ciao<br>riga 2</p><script>alert(1)</script>", subtype="html")
    assert posta.testo_del_messaggio(m) == "Ciao\nriga 2"


def test_pagina_allegato_e_configurazione(client, casella, caporeparto, admin_client):
    _leggi([_mail("mario@cliente.it", "Con allegato", allegati={"doc.pdf": b"%PDF"})])
    t, a = Ticket.objects.get(), AllegatoTicket.objects.get()
    client.force_login(caporeparto)
    pagina = client.get(t.get_absolute_url()).content.decode()
    assert "doc.pdf" in pagina and "mario@cliente.it" in pagina
    r = client.get(f"/ticket/allegato/{a.pk}/?scarica=1")
    assert r.status_code == 200 and b"".join(r.streaming_content) == b"%PDF"
    assert r["Content-Security-Policy"] == "sandbox"
    assert "Prova connessione" in admin_client.get("/configurazione/").content.decode()
    from unittest import mock

    with mock.patch("metodo.importazione.posta._client", side_effect=OSError("rifiutata")):
        r = admin_client.post("/configurazione/casella-ticket/prova/", {})
    assert "rifiutata" in r.content.decode()
