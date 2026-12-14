"""Utilità → Importa ordini da file: anteprima senza salvare niente, poi conferma; più file insieme."""

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile

from metodo.comunicazioni.models import EmailInUscita
from metodo.configurazione import servizi as config
from metodo.core.permessi import applica_profilo
from metodo.importazione.models import FileImportato
from metodo.ordini.models import Ordine, RigaOrdine
from metodo.registro.models import Attivita

from .test_importazione import file_txt, importa, riga

pytestmark = pytest.mark.django_db
URL = "/utilita/importa-ordini/"


@pytest.fixture
def utente(client):
    u = User.objects.create_user("imp")
    applica_profilo(u, "Operatore")
    client.force_login(u)
    return u


def _carica(client, *file):
    return client.post(URL, {"file": [SimpleUploadedFile(n, c) for n, c in file]})


def test_anteprima_di_piu_file_senza_salvare_niente(client, utente):
    importa(file_txt(riga(ordine="0004300")))  # ordine già presente: il secondo file lo aggiornerà
    config.scrivi("importazione.notifica_errori", ["it@esempio.it"])
    config.invalida_cache()
    prima = (
        FileImportato.objects.count(),
        Ordine.objects.count(),
        RigaOrdine.objects.count(),
        Attivita.objects.count(),
    )
    r = _carica(
        client,
        ("nuovo.TXT", file_txt(riga(ordine="0004400"), riga(ordine="0004400", n="0000002", art="ART-2", qta="5"))),
        ("aggiorna.TXT", file_txt(riga(ordine="0004300", qta="9"))),
        ("rotto.TXT", b"non sono un file d'ordine"),
    )
    pagina = r.content.decode()
    assert r.status_code == 200 and "niente è stato ancora salvato" in pagina
    assert "00040.0004400-2024" in pagina and "nuovo" in pagina and "aggiorna l'ordine" in pagina
    assert "File non valido" in pagina
    # Niente salvato: né file, né ordini, né righe, né registro, né email di notifica degli errori
    assert (
        FileImportato.objects.count(),
        Ordine.objects.count(),
        RigaOrdine.objects.count(),
        Attivita.objects.count(),
    ) == prima
    assert not EmailInUscita.objects.exists()
    # Il file rotto non è proposto: solo i primi due sono già spuntati
    assert pagina.count('name="scelto"') == 3 and pagina.count("checked>") == 2

    token = client.session["importazione_in_attesa"]["token"]
    r = client.post(URL, {"azione": "conferma", "token": token, "scelto": ["0", "1"]})
    assert r.status_code == 200 and "Importazione completata" in r.content.decode()
    assert Ordine.objects.filter(numero="0004400").exists()
    assert RigaOrdine.objects.get(ordine__numero="0004300", stato="ATT").qta == 9
    assert set(FileImportato.objects.values_list("nome", flat=True)) == {"OCL_4300_40.TXT", "nuovo.TXT", "aggiorna.TXT"}
    # L'anteprima non si riusa: una seconda conferma non importa di nuovo
    r = client.post(URL, {"azione": "conferma", "token": token, "scelto": ["0"]}, follow=True)
    assert "Anteprima scaduta" in r.content.decode() and FileImportato.objects.count() == 3


def test_annulla_e_duplicati(client, utente):
    importa(file_txt(riga()), nome="gia.TXT")
    r = _carica(client, ("copia.TXT", file_txt(riga())))
    assert "già stato importato" in r.content.decode() and "checked>" not in r.content.decode()
    r = client.post(URL, {"azione": "annulla"}, follow=True)
    assert "nessun file salvato" in r.content.decode() and "importazione_in_attesa" not in client.session
    assert FileImportato.objects.count() == 1


def test_validazione_e_permessi(client, utente):
    r = _carica(client, ("virus.exe", b"MZ"))
    assert "solo file .txt" in r.content.decode()
    assert "Importazione ordini" in client.get("/utilita/").content.decode()
    cliente = User.objects.create_user("cli")
    applica_profilo(cliente, "Cliente")
    client.force_login(cliente)
    assert client.get(URL).status_code == 403
