"""Ordini rimasti in «Evasione parziale» anche se tutte le righe non in bolla sono in evasione: vanno «In spedizione»."""

from django.db import migrations
from django.db.models import Exists, OuterRef


def correggi(apps, schema_editor):
    Ordine = apps.get_model("ordini", "Ordine")
    RigaOrdine = apps.get_model("ordini", "RigaOrdine")
    attive = RigaOrdine.objects.filter(ordine=OuterRef("pk"), stato="ATT", bolla_emessa=False)
    (
        Ordine.objects.filter(stato="SPP")
        .annotate(_in_evasione=Exists(attive.filter(in_evasione=True)), _fuori=Exists(attive.filter(in_evasione=False)))
        .filter(_in_evasione=True, _fuori=False)
        .update(stato="SPE")
    )


class Migration(migrations.Migration):
    dependencies = [("ordini", "0003_committente")]
    operations = [migrations.RunPython(correggi, migrations.RunPython.noop)]
