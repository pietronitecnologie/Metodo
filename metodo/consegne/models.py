"""Consegne (bolle) e DDT.

In Metodo la consegna era una GET che scriveva il file al volo: un doppio clic, un prefetch del
browser o due utenti insieme potevano generare bolle doppie o segnare righe mai scaricate. Il file
non veniva conservato. Le righe consegnate finivano in ``DocumentiTrasporto`` legate all'ordine
per stringhe, e il numero DDT era libero (riutilizzabile, senza anno).

Ora: ``Consegna`` conserva il file generato (riscaricabile); ``RigaConsegnata`` collega la riga
d'ordine (e quindi l'ordine) con una ForeignKey e ne fotografa quantità e prezzo; ``DDT`` ha
numero+anno univoci e conserva il file tecnico inviato.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.urls import reverse

from metodo.committenti.models import predefinito_id


class Consegna(models.Model):
    creata_il = models.DateTimeField(auto_now_add=True)
    creata_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    selezione = models.CharField(max_length=100, blank=True, default="")
    committente = models.ForeignKey(
        "committenti.Committente",
        on_delete=models.PROTECT,
        related_name="consegne",
        default=predefinito_id,
        verbose_name="cliente committente",
    )
    tracciato = models.CharField("tracciato usato", max_length=100, blank=True, default="")
    file_nome = models.CharField(max_length=200)
    file_contenuto = models.BinaryField()

    class Meta:
        verbose_name = "consegna"
        verbose_name_plural = "consegne"
        ordering = ["-creata_il", "-id"]

    def __str__(self) -> str:
        return f"Consegna {self.pk} del {self.creata_il:%d/%m/%Y %H:%M}"

    def get_absolute_url(self) -> str:
        return reverse("consegne:dettaglio", args=[self.pk])


class OrigineDDT(models.TextChoices):
    ESTERNO = "EST", "Numero dal gestionale esterno"
    INTERNO = "DUM", "Bolla emessa da Metodo"
    METODO = "MET", "Dal vecchio Metodo (file tecnico inviato da Metodo v1)"


class NumerazioneBolle(models.Model):
    """Serie di numerazione delle bolle (DDT) emesse da Metodo: es. «Bolle» {numero}/{anno}, «Bolle ABB» B{numero}.

    Il progressivo riparte da 1 ogni anno, o dal numero indicato per quell'anno (ContatoreBolle). Una numerazione
    può valere per un solo cliente committente o per tutti. Il numero formattato è unico nell'anno fra tutti i
    DDT: due numerazioni attive devono avere formati diversi."""

    nome = models.CharField("nome", max_length=60, unique=True)
    formato = models.CharField(
        "formato",
        max_length=30,
        unique=True,
        default="{numero}",
        help_text="{numero} = progressivo dell'anno, {anno} = anno (es. {numero}/{anno}, B{numero}).",
    )
    committente = models.ForeignKey(
        "committenti.Committente",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="numerazioni_bolle",
        verbose_name="cliente committente",
        help_text="Vuoto = per tutti i clienti.",
    )
    predefinita = models.BooleanField("predefinita", default=False)
    attiva = models.BooleanField("attiva", default=True)

    class Meta:
        verbose_name = "numerazione delle bolle"
        verbose_name_plural = "numerazioni delle bolle"
        ordering = ["-predefinita", "nome"]

    def __str__(self) -> str:
        return self.nome

    def numero(self, progressivo: int, anno: int) -> str:
        return self.formato.replace("{numero}", str(progressivo)).replace("{anno}", str(anno))


class ContatoreBolle(models.Model):
    """Ultimo progressivo usato da una numerazione in un anno (riga bloccata all'emissione: niente buchi né doppi).

    Per partire da un numero (es. 120, perché fino al 119 le bolle le faceva un altro programma): ultimo = 119."""

    numerazione = models.ForeignKey(NumerazioneBolle, on_delete=models.CASCADE, related_name="contatori")
    anno = models.PositiveSmallIntegerField("anno")
    ultimo = models.PositiveIntegerField("ultimo numero usato", default=0)

    class Meta:
        verbose_name = "contatore delle bolle"
        verbose_name_plural = "contatori delle bolle"
        constraints = [models.UniqueConstraint(fields=["numerazione", "anno"], name="contatore_bolle_unico")]

    def __str__(self) -> str:
        return f"{self.numerazione} {self.anno}: {self.ultimo}"


class DDT(models.Model):
    """DDT delle righe consegnate.

    Il numero è quello del DDT emesso dal gestionale esterno (Spedizioni → DDT); Metodo v2 genera e invia il file
    tecnico. L'origine «Emesso da Metodo v2» resta solo per i DDT storici della sezione Gestionale, eliminata.
    """

    numero = models.CharField("numero DDT", max_length=20)
    anno = models.PositiveSmallIntegerField("anno")
    data = models.DateField("data DDT")
    # Una bolla è di un solo cliente committente: quello degli ordini delle sue righe.
    committente = models.ForeignKey(
        "committenti.Committente",
        on_delete=models.PROTECT,
        related_name="ddt",
        default=predefinito_id,
        verbose_name="cliente committente",
    )
    creato_il = models.DateTimeField(auto_now_add=True)
    creato_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    file_nome = models.CharField(max_length=200, blank=True, default="")
    file_contenuto = models.BinaryField(default=b"")
    email = models.ForeignKey(
        "comunicazioni.EmailInUscita", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    origine = models.CharField(max_length=3, choices=OrigineDDT.choices, default=OrigineDDT.ESTERNO)
    annullato_il = models.DateTimeField(null=True, blank=True)
    annullato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    motivo_annullamento = models.CharField(max_length=200, blank=True, default="")
    # --- Bolla emessa da Metodo (origine INTERNO): numerazione e dati del documento di trasporto.
    numerazione = models.ForeignKey(
        NumerazioneBolle, on_delete=models.PROTECT, null=True, blank=True, related_name="bolle"
    )
    progressivo = models.PositiveIntegerField(null=True, blank=True)
    # Intestazioni fotografate all'emissione: una bolla stampata resta uguale anche se le anagrafiche cambiano.
    mittente = models.JSONField(default=dict, blank=True)
    destinatario = models.JSONField(default=dict, blank=True)
    destinazione = models.JSONField(default=dict, blank=True)
    causale = models.CharField("causale del trasporto", max_length=60, blank=True, default="")
    porto = models.CharField("porto", max_length=30, blank=True, default="")
    trasporto_a_cura = models.CharField("trasporto a cura del", max_length=20, blank=True, default="")
    vettore = models.CharField("vettore", max_length=120, blank=True, default="")
    aspetto = models.CharField("aspetto esteriore dei beni", max_length=60, blank=True, default="")
    colli = models.PositiveIntegerField("numero colli", null=True, blank=True)
    peso = models.DecimalField("peso (kg)", max_digits=10, decimal_places=2, null=True, blank=True)
    inizio_trasporto = models.DateTimeField("inizio del trasporto", null=True, blank=True)
    note = models.TextField("annotazioni", blank=True, default="")
    # Righe come stampate (ordine, articolo, descrizione, quantità): restano anche se la bolla viene annullata.
    righe_bolla = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "DDT"
        verbose_name_plural = "DDT"
        ordering = ["-anno", "-data", "-id"]
        constraints = [models.UniqueConstraint(fields=["numero", "anno"], name="ddt_numero_anno_unico")]

    def __str__(self) -> str:
        return f"DDT {self.numero}/{self.anno}"

    @property
    def emesso_da_metodo(self) -> bool:
        return self.origine == OrigineDDT.INTERNO

    @property
    def annullato(self) -> bool:
        return self.annullato_il is not None


class RigaConsegnata(models.Model):
    consegna = models.ForeignKey(Consegna, on_delete=models.PROTECT, related_name="righe")
    riga = models.OneToOneField("ordini.RigaOrdine", on_delete=models.PROTECT, related_name="consegnata")
    qta = models.DecimalField(max_digits=14, decimal_places=3)
    prezzo_unitario = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    ddt = models.ForeignKey(DDT, on_delete=models.PROTECT, null=True, blank=True, related_name="righe")
    # Righe vecchie consegnate senza DDT in Metodo (es. dati storici del vecchio Metodo): non vanno più messe in
    # un DDT o in una bolla e non compaiono più nelle pagine DDT e Bolle (vedi il comando chiudi_righe_senza_ddt).
    chiusa_senza_ddt = models.BooleanField(default=False)

    class Meta:
        verbose_name = "riga consegnata"
        verbose_name_plural = "righe consegnate"
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.riga} (consegna {self.consegna_id})"
