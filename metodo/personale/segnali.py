"""La matricola del dipendente segue quella del suo lavoratore."""

from __future__ import annotations

from typing import Any

from django.db.models.signals import post_save
from django.dispatch import receiver

from metodo.timbrature.models import Lavoratore


@receiver(post_save, sender=Lavoratore)
def aggiorna_matricola(sender: Any, instance: Lavoratore, **kwargs: Any) -> None:
    from .models import Dipendente

    Dipendente.objects.filter(lavoratore=instance).exclude(matricola=instance.matricola.strip()).update(
        matricola=instance.matricola.strip()
    )
