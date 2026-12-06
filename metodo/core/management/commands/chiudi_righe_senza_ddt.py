"""Toglie dalle pagine DDT e Bolle le righe consegnate senza DDT prima di una data (di base: prima del 2026).

Sono di solito dati storici (dal vecchio Metodo) che non andranno mai in un DDT. Le righe restano consegnate e
negli ordini: smettono solo di comparire fra quelle «in attesa di DDT» e non si possono più mettere in bolla.

    python manage.py chiudi_righe_senza_ddt --prova                 # mostra quante e quali, senza cambiare niente
    python manage.py chiudi_righe_senza_ddt                         # le chiude (consegnate prima del 2026)
    python manage.py chiudi_righe_senza_ddt --prima-del 2025-07-01  # un'altra data
    python manage.py chiudi_righe_senza_ddt --riapri                # le rimette in attesa di DDT

La data della riga è quella di consegna della riga; se manca, quella dell'ordine; se manca anche quella, conta
l'anno dell'ordine.
"""

import datetime as dt
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from metodo.consegne.models import RigaConsegnata


def righe_da_chiudere(prima_del: dt.date):  # type: ignore[no-untyped-def]
    vecchie = (
        Q(riga__data_consegna__lt=prima_del)
        | Q(riga__data_consegna__isnull=True, riga__ordine__data_consegna__lt=prima_del)
        | Q(
            riga__data_consegna__isnull=True,
            riga__ordine__data_consegna__isnull=True,
            riga__ordine__anno__lt=prima_del.year,
        )
    )
    return RigaConsegnata.objects.filter(ddt__isnull=True, chiusa_senza_ddt=False).filter(vecchie)


class Command(BaseCommand):
    help = "Toglie dalle pagine DDT e Bolle le righe consegnate senza DDT prima di una data (di base il 2026)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--prima-del", default="2026-01-01", help="Data AAAA-MM-GG (esclusa), di base 2026-01-01")
        parser.add_argument("--prova", action="store_true", help="Mostra cosa cambierebbe, senza cambiare niente")
        parser.add_argument("--riapri", action="store_true", help="Rimette in attesa di DDT le righe chiuse")

    def handle(self, *args: Any, **opts: Any) -> None:
        try:
            prima_del = dt.date.fromisoformat(opts["prima_del"])
        except ValueError as exc:
            raise CommandError("Data non valida: scrivila AAAA-MM-GG, es. 2026-01-01.") from exc
        if opts["riapri"]:
            qs = RigaConsegnata.objects.filter(chiusa_senza_ddt=True)
            n = qs.count()
            if not opts["prova"]:
                qs.update(chiusa_senza_ddt=False)
            self.stdout.write(f"{'Si riaprirebbero' if opts['prova'] else 'Riaperte'} {n} righe consegnate senza DDT.")
            return
        qs = righe_da_chiudere(prima_del).select_related("riga__ordine")
        n = qs.count()
        ordini = qs.values("riga__ordine").distinct().count()
        self.stdout.write(f"Righe consegnate senza DDT prima del {prima_del:%d/%m/%Y}: {n} (in {ordini} ordini).")
        for rc in qs.order_by("riga__ordine__anno", "riga__ordine__numero", "riga__n_riga")[:20]:
            self.stdout.write(f"  {rc.riga.ordine.codice_breve} riga {rc.riga.n_riga} {rc.riga.articolo} × {rc.qta}")
        if n > 20:
            self.stdout.write(f"  … e altre {n - 20}")
        if opts["prova"]:
            self.stdout.write(self.style.WARNING("Prova: niente è stato cambiato."))
            return
        qs.update(chiusa_senza_ddt=True)
        self.stdout.write(self.style.SUCCESS(f"{n} righe tolte dalle pagine DDT e Bolle (--riapri per annullare)."))
