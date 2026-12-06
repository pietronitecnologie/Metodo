# ruff: noqa: F811  (fixture importata)
"""Confronto dei DDT del vecchio Metodo con Metodo v3 (sola lettura)."""

from io import StringIO

import psycopg
import pytest
from django.core.management import call_command

from .test_migrazione import metodo_db  # noqa: F401  (fixture)


@pytest.mark.django_db(transaction=True)
def test_confronto_ddt_spedizione_parziale(metodo_db):
    # Seconda spedizione della stessa riga (parziale) con un altro DDT.
    with psycopg.connect(metodo_db, autocommit=True) as c:
        c.execute(
            """INSERT INTO "Prod_documentitrasporto" VALUES
            (3,'78','2024-04-20','2024-04-20','0004301','24','T1','ART-C',1.5,null,'','00040','0000001',true)"""
        )
    call_command("preleva_da_metodo", "--db", metodo_db, "--pausa", "0", "--max-kb", "0", stdout=StringIO())
    out = StringIO()
    call_command("confronta_ddt_metodo", "--db", metodo_db, "--dal", "2024-01-01", stdout=out)
    testo = out.getvalue()
    assert "Righe di DDT inviate da Metodo v1 dal 01/01/2024: 2" in testo
    assert "ok: in v3 con lo stesso DDT" in testo
    assert "NON importata: riga già consegnata in v3 con un'altra spedizione" in testo and "DDT 78/2024" in testo
    assert "0000001→77" in testo


def _preleva(url):
    call_command(
        "preleva_da_metodo", "--db", url, "--pausa", "0", "--max-kb", "0", "--dal-anno", "2024", stdout=StringIO()
    )


@pytest.mark.django_db(transaction=True)
def test_ddt_emesso_dopo_il_primo_allineamento(metodo_db):
    from metodo.consegne.models import RigaConsegnata

    with psycopg.connect(metodo_db, autocommit=True) as c:  # consegnata, DDT non ancora emesso
        c.execute("""UPDATE "Prod_documentitrasporto" SET no_ddt = NULL, inviato = false WHERE id = 1""")
    _preleva(metodo_db)
    rc = RigaConsegnata.objects.get()
    assert rc.ddt is None
    with psycopg.connect(metodo_db, autocommit=True) as c:  # più tardi Metodo emette il DDT
        c.execute("""UPDATE "Prod_documentitrasporto" SET no_ddt = '77', inviato = true WHERE id = 1""")
    _preleva(metodo_db)
    rc.refresh_from_db()
    assert rc.ddt is not None and (rc.ddt.numero, rc.ddt.origine) == ("77", "MET")


@pytest.mark.django_db(transaction=True)
def test_seconda_riga_di_documento_con_il_ddt(metodo_db):
    from metodo.consegne.models import RigaConsegnata

    with psycopg.connect(metodo_db, autocommit=True) as c:
        c.execute("""UPDATE "Prod_documentitrasporto" SET no_ddt = NULL, inviato = false WHERE id = 1""")
    _preleva(metodo_db)
    with psycopg.connect(metodo_db, autocommit=True) as c:  # Metodo scrive un'altra riga, con il DDT
        c.execute(
            """INSERT INTO "Prod_documentitrasporto" VALUES
            (3,'79','2024-04-20','2024-04-20','0004301','24','T1','ART-C',4.5,null,'','00040','0000001',true)"""
        )
    _preleva(metodo_db)
    rc = RigaConsegnata.objects.get()
    assert rc.ddt.numero == "79"
    out = StringIO()
    call_command("confronta_ddt_metodo", "--db", metodo_db, "--dal", "2024-01-01", stdout=out)
    assert "DDT con differenze: 0" in out.getvalue()


@pytest.mark.django_db(transaction=True)
def test_riga_scartata_prima_si_riprova(metodo_db):
    """Una seconda riga di documento scartata da un allineamento vecchio si riprova a quello dopo."""
    from metodo.consegne.models import RigaConsegnata
    from metodo.migrazione import prelievo

    with psycopg.connect(metodo_db, autocommit=True) as c:
        c.execute("""UPDATE "Prod_documentitrasporto" SET no_ddt = NULL, inviato = false WHERE id = 1""")
        c.execute(
            """INSERT INTO "Prod_documentitrasporto" VALUES
            (3,'79','2024-04-20','2024-04-20','0004301','24','T1','ART-C',4.5,null,'','00040','0000001',true)"""
        )
    # Simula il comportamento di prima: la seconda riga viene scartata.
    originale = prelievo.Prelievo._ddt_arrivati_dopo
    prelievo.Prelievo._ddt_arrivati_dopo = lambda self: None
    vecchio_blocco = prelievo.Prelievo._blocco_consegne

    def blocco_senza_aggancio(self, blocco):
        return vecchio_blocco(self, [d for d in blocco if d["id"] != 3])

    prelievo.Prelievo._blocco_consegne = blocco_senza_aggancio
    try:
        _preleva(metodo_db)
    finally:
        prelievo.Prelievo._ddt_arrivati_dopo = originale
        prelievo.Prelievo._blocco_consegne = vecchio_blocco
    assert RigaConsegnata.objects.get().ddt is None
    _preleva(metodo_db)  # allineamento successivo: la riga 3 si riprova e il DDT si aggancia
    assert RigaConsegnata.objects.get().ddt.numero == "79"
