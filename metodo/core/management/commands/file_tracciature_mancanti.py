"""Elenca i file delle tracciature registrati nel database ma assenti nell'archivio dei file (MEDIA_ROOT).

Serve a MetodoConsole (``allinea v3``, ``v1 copia-file``) per copiare dalla cartella media di Metodo v1 i file
delle tracciature importate: un percorso per riga, relativo a MEDIA_ROOT."""

from __future__ import annotations

from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand

from metodo.tracciatura.models import Valore


class Command(BaseCommand):
    help = "Elenca i file delle tracciature che mancano nell'archivio dei file (un percorso per riga)."

    def handle(self, *args, **opzioni) -> None:
        percorsi = Valore.objects.exclude(file="").values_list("file", flat=True).distinct().order_by("file")
        for p in percorsi.iterator():
            if ".." in p.split("/") or p.startswith("/"):
                continue
            if not default_storage.exists(p):
                self.stdout.write(p)
