"""Crea i lavori periodici in Celery beat, se mancano (idempotente).

Sostituisce APScheduler di Metodo, che partiva dentro OGNI processo web: con più worker
la lettura della posta e il report giravano più volte in parallelo.

Gira a ogni avvio (servizio «migrate»): crea solo i lavori che mancano e aggiorna il nome tecnico del
lavoro, ma NON tocca orario, frequenza e attivazione di quelli esistenti, che si cambiano da
Amministrazione → Lavori e report programmati. Con --ripristina rimette gli orari predefiniti.
"""

from typing import Any

from django.core.management.base import BaseCommand
from django_celery_beat.models import CrontabSchedule, IntervalSchedule, PeriodicTask

FUSO = "Europe/Rome"
# (nome, lavoro, ("intervallo", minuti) | ("orario", minuto, ora, giorni della settimana))
LAVORI: list[tuple[str, str, tuple[Any, ...]]] = [
    ("Lettura casella ordini", "metodo.importazione.tasks.leggi_casella_ordini", ("intervallo", 30)),
    ("Lettura casella ticket", "metodo.ticket.tasks.leggi_casella_ticket", ("intervallo", 5)),
    ("Ritenta email in coda", "metodo.comunicazioni.tasks.ritenta_email_in_coda", ("intervallo", 5)),
    ("Report pianificazione", "metodo.pianificazione.tasks.invia_report_pianificazione", ("orario", "0", "6", "1-5")),
    ("Scadenze del personale", "metodo.personale.tasks.invia_scadenze", ("orario", "40", "6", "1-5")),
    ("Pulizia del registro", "metodo.registro.tasks.pulisci_registro", ("orario", "17", "3", "*")),
]
# Lavori di versioni precedenti, da togliere se ancora presenti.
OBSOLETI = ["Work order batterie"]


def pianificazione(regola: tuple[Any, ...]) -> dict[str, Any]:
    if regola[0] == "intervallo":
        intervallo, _ = IntervalSchedule.objects.get_or_create(every=regola[1], period=IntervalSchedule.MINUTES)
        return {"interval": intervallo, "crontab": None}
    _, minuto, ora, giorni = regola
    orario, _ = CrontabSchedule.objects.get_or_create(
        minute=minuto, hour=ora, day_of_week=giorni, day_of_month="*", month_of_year="*", timezone=FUSO
    )
    return {"crontab": orario, "interval": None}


class Command(BaseCommand):
    help = "Crea i lavori periodici mancanti (lettura ordini e ticket, coda email, report, pulizia del registro)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--ripristina", action="store_true", help="Rimette orari e frequenze predefiniti")

    def handle(self, *args: object, **options: Any) -> None:
        PeriodicTask.objects.filter(name__in=OBSOLETI).delete()
        for nome, task, regola in LAVORI:
            esistente = PeriodicTask.objects.filter(name=nome).first()
            if esistente is None:
                PeriodicTask.objects.create(name=nome, task=task, **pianificazione(regola))
                self.stdout.write(f"creato: {nome}")
            elif options.get("ripristina"):
                for campo, valore in {"task": task, **pianificazione(regola)}.items():
                    setattr(esistente, campo, valore)
                esistente.save()
                self.stdout.write(f"ripristinato: {nome}")
            elif esistente.task != task:
                esistente.task = task
                esistente.save(update_fields=["task"])
                self.stdout.write(f"aggiornato: {nome}")
            else:
                self.stdout.write(f"già presente: {nome} (lasciato com'è)")
