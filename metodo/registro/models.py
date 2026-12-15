"""Registro delle attività dell'applicazione (non del server): lavori programmati, importazione degli ordini,
casella email, prelievo dal vecchio Metodo, email in uscita. Serve a capire, dall'applicazione, se le cose
automatiche funzionano."""

from django.db import models


class Area(models.TextChoices):
    LAVORI = "LAV", "Lavori programmati"
    CASELLA = "CAS", "Casella ordini"
    IMPORTAZIONE = "IMP", "Importazione ordini"
    EMAIL = "EML", "Email in uscita"
    PRELIEVO = "PRE", "Prelievo e allineamento da Metodo"
    TICKET = "TIK", "Ticket da email"


class Livello(models.TextChoices):
    INFO = "INF", "Informazione"
    OK = "OK", "Riuscito"
    AVVISO = "AVV", "Avviso"
    ERRORE = "ERR", "Errore"


class Attivita(models.Model):
    momento = models.DateTimeField(auto_now_add=True, db_index=True)
    area = models.CharField(max_length=3, choices=Area.choices, db_index=True)
    livello = models.CharField(max_length=3, choices=Livello.choices, db_index=True)
    titolo = models.CharField(max_length=300)
    dettaglio = models.TextField(blank=True, default="")
    lavoro = models.CharField("lavoro programmato", max_length=150, blank=True, default="", db_index=True)
    durata = models.FloatField("durata (secondi)", null=True, blank=True)
    collegamento = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        verbose_name = "attività"
        verbose_name_plural = "attività"
        ordering = ["-momento", "-pk"]

    def __str__(self) -> str:
        return f"{self.momento:%d/%m %H:%M} [{self.get_livello_display()}] {self.titolo}"
