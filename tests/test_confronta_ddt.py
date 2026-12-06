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
