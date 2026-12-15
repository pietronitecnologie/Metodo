"""Timbrature: lavoratori con un codice personale, postazioni (nel client desktop) e timbrature.

Una postazione SENZA reparto è l'ingresso/uscita dello stabilimento; una postazione di reparto registra
l'inizio e la fine del lavoro in quel reparto. Le ore per reparto (e quindi i costi) si ricavano dalla
sequenza delle timbrature: vedi ``calcolo.py``.

Metodo v3: lavoratori e postazioni sono di un cliente committente; le timbrature seguono il lavoratore. Le aree
sono i reparti del committente (``Reparto.committenti``; vuoto = reparto di tutti).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.urls import reverse
from simple_history.models import HistoricalRecords

from metodo.committenti.models import predefinito_id
from metodo.core.models import ModelloTemporale


class Lavoratore(ModelloTemporale):
    nome = models.CharField("nome", max_length=60)
    cognome = models.CharField("cognome", max_length=60)
    matricola = models.CharField("matricola", max_length=30)
    committente = models.ForeignKey(
        "committenti.Committente",
        on_delete=models.PROTECT,
        related_name="lavoratori",
        default=predefinito_id,
        verbose_name="cliente committente",
    )
    reparto = models.ForeignKey(
        "core.Reparto",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="reparto abituale",
    )
    costo_orario = models.DecimalField(
        "costo orario (€)",
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Costo aziendale di un'ora di lavoro: serve alle metriche di costo per reparto.",
    )
    # Il codice personale si riconosce dalla sua impronta (HMAC); per mostrarlo e stamparlo sul badge se ne
    # conserva anche una copia cifrata (Fernet, chiave nel file .env): chi legge solo il database non lo ricava.
    codice_impronta = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)
    codice_cifrato = models.TextField(blank=True, default="", editable=False)
    codice_impostato_il = models.DateTimeField(null=True, blank=True, editable=False)
    attivo = models.BooleanField("attivo", default=True)
    note = models.CharField("note", max_length=200, blank=True, default="")
    ore_giornaliere = models.DecimalField(
        "ore giornaliere previste",
        max_digits=4,
        decimal_places=2,
        default=8,
        help_text="Orario normale di una giornata: è la durata proposta per un giustificativo di giornata intera.",
    )

    history = HistoricalRecords(excluded_fields=["codice_cifrato"])  # i codici passati non restano nello storico

    class Meta:
        verbose_name = "lavoratore"
        verbose_name_plural = "lavoratori"
        ordering = ["cognome", "nome"]
        constraints = [
            models.UniqueConstraint(fields=["committente", "matricola"], name="lavoratore_matricola_per_committente")
        ]

    def __str__(self) -> str:
        return f"{self.cognome} {self.nome}"

    def get_absolute_url(self) -> str:
        return reverse("timbrature:lavoratore", args=[self.pk])


class TipoIdentificativo(models.TextChoices):
    BADGE = "BDG", "Badge (codice a barre / QR)"
    NFC = "NFC", "Tessera NFC / RFID"


class Identificativo(models.Model):
    """Badge o tessera del lavoratore, letti alla postazione da un lettore (barcode, QR, NFC) o dalla fotocamera.

    Il valore è quello stampato sul badge o scritto nella tessera: non è un segreto (è sul supporto fisico) e
    si conserva in chiaro, normalizzato, per poter ristampare il badge. Il codice personale da digitare invece
    resta solo come impronta (``Lavoratore.codice_impronta``)."""

    lavoratore = models.ForeignKey(Lavoratore, on_delete=models.CASCADE, related_name="identificativi")
    tipo = models.CharField(max_length=3, choices=TipoIdentificativo.choices)
    valore = models.CharField(max_length=64, unique=True)
    descrizione = models.CharField(max_length=60, blank=True, default="")
    attivo = models.BooleanField(default=True)
    creato_il = models.DateTimeField(auto_now_add=True)
    ultimo_uso = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "badge o tessera"
        verbose_name_plural = "badge e tessere"
        ordering = ["lavoratore", "tipo", "creato_il"]

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} {self.valore}"


class ModalitaPostazione(models.TextChoices):
    SCELTA = "SCE", "Con scelta dell'azione (si conferma con un pulsante)"
    RAPIDA = "RAP", "Rapida: entrata se fuori, uscita se dentro"
    SOLO_ENTRATA = "ENT", "Rapida: solo entrata"
    SOLO_USCITA = "USC", "Rapida: solo uscita"


class Postazione(ModelloTemporale):
    nome = models.CharField("nome", max_length=60, help_text="Unico per cliente committente.")
    committente = models.ForeignKey(
        "committenti.Committente",
        on_delete=models.PROTECT,
        related_name="postazioni",
        default=predefinito_id,
        verbose_name="cliente committente",
        help_text="Alla postazione timbrano solo i lavoratori di questo cliente.",
    )
    reparto = models.ForeignKey(
        "core.Reparto",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Vuoto = postazione di ingresso e uscita dallo stabilimento.",
    )
    token = models.CharField(max_length=64, unique=True, editable=False)
    attiva = models.BooleanField("attiva", default=True)
    # Come ci si identifica alla postazione.
    usa_tastierino = models.BooleanField("tastierino sullo schermo", default=True)
    usa_lettori = models.BooleanField(
        "tastiera e lettori USB (codici a barre, QR, tessere NFC)",
        default=True,
        help_text="I lettori USB scrivono il codice letto come una tastiera, seguito da Invio.",
    )
    usa_fotocamera = models.BooleanField(
        "fotocamera per i QR", default=False, help_text="Per tablet o PC con webcam: si inquadra il QR del badge."
    )
    # Solo per le postazioni di ingresso e uscita: nelle modalità rapide il codice timbra subito, senza pulsanti,
    # e la pagina è subito pronta per il codice successivo (molte persone in fila a inizio e fine turno).
    modalita = models.CharField(
        "modalità", max_length=3, choices=ModalitaPostazione.choices, default=ModalitaPostazione.SCELTA
    )
    # Timbratura veloce: all'entrata il lavoratore inizia subito il lavoro nella sua area abituale (reparto
    # abituale), senza sceglierla; la seconda lettura (lavoratore presente) registra l'uscita.
    area_automatica = models.BooleanField(
        "area automatica",
        default=False,
        help_text="Solo ingresso e uscita: l'entrata apre anche il lavoro nel reparto abituale del lavoratore.",
    )
    ripetizione_secondi = models.PositiveIntegerField(
        "seconda lettura ignorata entro (secondi)",
        default=180,
        help_text="Postazioni rapide: se la stessa persona ripassa entro questo tempo non si registra niente "
        "(badge letto due volte). 0 = mai ignorata.",
    )
    ultimo_contatto = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "postazione"
        verbose_name_plural = "postazioni"
        ordering = ["reparto__nome", "nome"]
        constraints = [
            models.UniqueConstraint(fields=["committente", "nome"], name="postazione_nome_unico_per_committente")
        ]

    def __str__(self) -> str:
        return self.nome

    @property
    def is_ingresso(self) -> bool:
        return self.reparto_id is None

    @property
    def is_rapida(self) -> bool:
        return self.is_ingresso and self.modalita != ModalitaPostazione.SCELTA


class TipoTimbratura(models.TextChoices):
    ENTRATA = "ENT", "Entrata"
    USCITA = "USC", "Uscita"
    INIZIO_REPARTO = "IRP", "Inizio lavoro in reparto"
    FINE_REPARTO = "FRP", "Fine lavoro in reparto"
    INIZIO_MENSA = "IME", "Inizio mensa"
    FINE_MENSA = "FME", "Fine mensa"
    INIZIO_PAUSA = "IPA", "Inizio pausa"
    FINE_PAUSA = "FPA", "Fine pausa"


class OrigineTimbratura(models.TextChoices):
    POSTAZIONE = "POS", "Postazione"
    MANUALE = "MAN", "Inserita a mano"
    METODO = "MET", "Importata da Metodo"
    OFFLINE = "OFF", "Postazione senza rete (sincronizzata)"


class Timbratura(models.Model):
    lavoratore = models.ForeignKey(Lavoratore, on_delete=models.PROTECT, related_name="timbrature")
    tipo = models.CharField(max_length=3, choices=TipoTimbratura.choices)
    momento = models.DateTimeField(db_index=True)
    postazione = models.ForeignKey(Postazione, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reparto = models.ForeignKey("core.Reparto", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    origine = models.CharField(max_length=3, choices=OrigineTimbratura.choices, default=OrigineTimbratura.POSTAZIONE)
    nota = models.CharField(max_length=200, blank=True, default="")
    creata_il = models.DateTimeField(auto_now_add=True)
    creata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    annullata_il = models.DateTimeField(null=True, blank=True)
    annullata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    motivo_annullamento = models.CharField(max_length=200, blank=True, default="")
    # Timbratura registrata dal client senza rete (modalità locale): id dato dal client, così una sincronizzazione
    # ripetuta (rete caduta a metà invio) non la registra due volte.
    id_locale = models.CharField(max_length=48, unique=True, null=True, blank=True, editable=False)

    history = HistoricalRecords()

    class Meta:
        verbose_name = "timbratura"
        verbose_name_plural = "timbrature"
        ordering = ["momento", "id"]
        indexes = [models.Index(fields=["lavoratore", "momento"])]

    def __str__(self) -> str:
        return f"{self.lavoratore} {self.get_tipo_display()} {self.momento:%d/%m/%Y %H:%M}"

    @property
    def annullata(self) -> bool:
        return self.annullata_il is not None


class Causale(models.Model):
    """Causale di assenza (ferie, ROL, malattia, L.104…): si sceglie nei giustificativi del cartellino."""

    codice = models.CharField("codice", max_length=10, unique=True)
    nome = models.CharField("nome", max_length=60)
    retribuita = models.BooleanField("retribuita", default=True)
    attiva = models.BooleanField("attiva", default=True)
    ordine = models.PositiveSmallIntegerField("ordine", default=100)

    class Meta:
        verbose_name = "causale di assenza"
        verbose_name_plural = "causali di assenza"
        ordering = ["ordine", "nome"]

    def __str__(self) -> str:
        return f"{self.codice} · {self.nome}"


class Giustificativo(models.Model):
    """Ore di assenza giustificate di un lavoratore in un giorno (anche più causali nello stesso giorno)."""

    lavoratore = models.ForeignKey(Lavoratore, on_delete=models.PROTECT, related_name="giustificativi")
    giorno = models.DateField("giorno", db_index=True)
    causale = models.ForeignKey(Causale, on_delete=models.PROTECT, related_name="+")
    ore = models.DecimalField("ore", max_digits=5, decimal_places=2)
    nota = models.CharField("nota", max_length=200, blank=True, default="")
    creato_il = models.DateTimeField(auto_now_add=True)
    creato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = "giustificativo"
        verbose_name_plural = "giustificativi"
        ordering = ["giorno", "pk"]
        indexes = [models.Index(fields=["lavoratore", "giorno"])]

    def __str__(self) -> str:
        return f"{self.lavoratore} {self.giorno:%d/%m/%Y} {self.causale.codice} {self.ore} h"
