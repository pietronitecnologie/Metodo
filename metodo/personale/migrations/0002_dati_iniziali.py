from django.db import migrations

CATEGORIE = [
    # nome, visibile al dipendente, con mese di riferimento
    ("Cedolino", True, True),
    ("CU (Certificazione Unica)", True, False),
    ("Comunicazione", True, False),
    ("Contratto", False, False),
    ("Attestato di corso", False, False),
    ("Idoneità medica", False, False),
    ("Altro", False, False),
]
TIPI = [
    ("Visita medica", 60),
    ("Corso di formazione", 60),
    ("Corso sicurezza", 60),
    ("Permesso di soggiorno", 90),
    ("Patente / abilitazione", 60),
    ("Altro", 30),
]


def crea(apps, schema_editor):
    Categoria = apps.get_model("personale", "CategoriaDocumento")
    Tipo = apps.get_model("personale", "TipoScadenza")
    for i, (nome, visibile, periodo) in enumerate(CATEGORIE):
        Categoria.objects.get_or_create(
            nome=nome, defaults={"visibile_dipendente": visibile, "con_periodo": periodo, "ordine": i}
        )
    for i, (nome, giorni) in enumerate(TIPI):
        Tipo.objects.get_or_create(nome=nome, defaults={"giorni_preavviso": giorni, "ordine": i})


class Migration(migrations.Migration):
    dependencies = [("personale", "0001_initial")]
    operations = [migrations.RunPython(crea, migrations.RunPython.noop)]
