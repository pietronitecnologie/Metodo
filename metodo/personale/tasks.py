from celery import shared_task


@shared_task(name="metodo.personale.tasks.invia_scadenze")
def invia_scadenze() -> str:
    from .servizi import invia_riepilogo_scadenze

    email = invia_riepilogo_scadenze()
    return "email accodata" if email else "niente da inviare"
