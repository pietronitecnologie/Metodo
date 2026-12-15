import logging

from celery import shared_task

from . import posta

logger = logging.getLogger(__name__)


@shared_task(ignore_result=True)
def leggi_casella_ticket() -> str:
    """Pianificato con Celery beat (default ogni 5 minuti): le email alla casella dei ticket aprono ticket."""
    esito = posta.leggi_casella()
    if not esito.eseguita:
        msg = f"saltata: {esito.motivo}"
    elif esito.motivo:
        msg = esito.motivo
    else:
        msg = f"{esito.messaggi} messaggi, {esito.aperti} ticket aperti, {esito.commenti} commenti"
    logger.info("Lettura casella ticket: %s", msg)
    return msg
