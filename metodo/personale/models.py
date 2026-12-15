"""Risorse umane: dipendenti, documenti (cedolini e comunicazioni), tracce di lettura, scadenze e calendario.

Un dipendente è sempre un ``Lavoratore`` delle timbrature (da cui prende nome, cognome e matricola); non tutti i
lavoratori sono dipendenti. I file dei documenti sono cifrati sul disco (``cifratura``) e si leggono solo dalle
viste che controllano i permessi; ogni apertura o scaricamento lascia una traccia (``AccessoDocumento``).
"""

from __future__ import annotations

import uuid
from pathlib import PurePath

from django.conf import settings
from django.db import models
from django.urls import reverse
from simple_history.models import HistoricalRecords

from metodo.core.models import ModelloTemporale


class TipoContratto(models.TextChoices):
    INDETERMINATO = "IND", "Tempo indeterminato"
    DETERMINATO = "DET", "Tempo determinato"
    APPRENDISTATO = "APP", "Apprendistato"
    SOMMINISTRATO = "SOM", "Somministrazione"
    STAGE = "STG", "Stage / tirocinio"
    ALTRO = "ALT", "Altro"


# Campi dell'anagrafica che il dipendente vede nel portale (i "dati non aziendali").
CAMPI_PERSONALI = (
    "codice_fiscale",
    "data_nascita",
    "luogo_nascita",
    "indirizzo",
    "cap",
    "citta",
    "provincia",
    "telefono",
    "email",
    "iban",
)


class Dipendente(ModelloTemporale):
    lavoratore = models.OneToOneField(
        "timbrature.Lavoratore", on_delete=models.PROTECT, related_name="dipendente", verbose_name="lavoratore"
    )
    # Copia della matricola del lavoratore: è l'identificativo del portale, unico in tutta l'azienda.
    matricola = models.CharField("matricola", max_length=30, unique=True, editable=False)
    # --- dati personali (visibili al dipendente)
    codice_fiscale = models.CharField("codice fiscale", max_length=16, blank=True, default="")
    data_nascita = models.DateField("data di nascita", null=True, blank=True)
    luogo_nascita = models.CharField("luogo di nascita", max_length=80, blank=True, default="")
    indirizzo = models.CharField("indirizzo", max_length=120, blank=True, default="")
    cap = models.CharField("CAP", max_length=10, blank=True, default="")
    citta = models.CharField("città", max_length=80, blank=True, default="")
    provincia = models.CharField("provincia", max_length=2, blank=True, default="")
    telefono = models.CharField("telefono", max_length=30, blank=True, default="")
    email = models.EmailField(
        "email personale", blank=True, default="", help_text="Per l'avviso dei nuovi documenti (se attivo)."
    )
    iban = models.CharField("IBAN", max_length=34, blank=True, default="")
    # --- dati aziendali (solo amministrazione)
    mansione = models.CharField("mansione", max_length=80, blank=True, default="")
    livello = models.CharField("livello", max_length=30, blank=True, default="")
    ccnl = models.CharField("CCNL", max_length=80, blank=True, default="")
    tipo_contratto = models.CharField(
        "tipo di contratto", max_length=3, choices=TipoContratto.choices, default=TipoContratto.INDETERMINATO
    )
    data_assunzione = models.DateField("data di assunzione", null=True, blank=True)
    scadenza_contratto = models.DateField(
        "scadenza del contratto", null=True, blank=True, help_text="Compare nello scadenzario."
    )
    data_cessazione = models.DateField("data di cessazione", null=True, blank=True)
    note_interne = models.TextField("note interne", blank=True, default="")
    attivo = models.BooleanField("attivo", default=True, help_text="Un dipendente non attivo non entra nel portale.")
    # --- accesso al portale (password propria, non è un utente di Metodo)
    password = models.CharField(max_length=128, blank=True, default="", editable=False)
    deve_cambiare_password = models.BooleanField(default=True, editable=False)
    tentativi_falliti = models.PositiveSmallIntegerField(default=0, editable=False)
    bloccato_fino = models.DateTimeField(null=True, blank=True, editable=False)
    ultimo_accesso = models.DateTimeField(null=True, blank=True, editable=False)

    history = HistoricalRecords(excluded_fields=["password", "tentativi_falliti", "bloccato_fino", "ultimo_accesso"])

    class Meta:
        verbose_name = "dipendente"
        verbose_name_plural = "dipendenti"
        ordering = ["lavoratore__cognome", "lavoratore__nome"]

    def __str__(self) -> str:
        return f"{self.lavoratore.cognome} {self.lavoratore.nome} ({self.matricola})"

    @property
    def nome(self) -> str:
        return self.lavoratore.nome

    @property
    def cognome(self) -> str:
        return self.lavoratore.cognome

    @property
    def ha_password(self) -> bool:
        return bool(self.password)

    def save(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self.matricola = self.lavoratore.matricola.strip()
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("personale:dipendente", args=[self.pk])


class CategoriaDocumento(models.Model):
    nome = models.CharField("nome", max_length=60, unique=True)
    visibile_dipendente = models.BooleanField(
        "visibile al dipendente", default=False, help_text="Se sì, il dipendente la vede e la scarica dal portale."
    )
    con_periodo = models.BooleanField("ha un mese di riferimento", default=False, help_text="Es. i cedolini.")
    ordine = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "categoria di documento"
        verbose_name_plural = "categorie di documento"
        ordering = ["ordine", "nome"]

    def __str__(self) -> str:
        return self.nome


def percorso_documento(instance: Documento, nome: str) -> str:
    """Nome casuale fuori dalle cartelle pubbliche; il contenuto è cifrato (estensione .bin)."""
    return f"personale/{instance.dipendente_id}/{uuid.uuid4().hex}.bin"


class Documento(models.Model):
    dipendente = models.ForeignKey(Dipendente, on_delete=models.PROTECT, related_name="documenti")
    categoria = models.ForeignKey(CategoriaDocumento, on_delete=models.PROTECT, related_name="documenti")
    titolo = models.CharField("titolo", max_length=150)
    periodo = models.DateField("mese di riferimento", null=True, blank=True)
    file = models.FileField(upload_to=percorso_documento, max_length=200)
    nome_file = models.CharField("nome del file", max_length=200)
    tipo = models.CharField(max_length=100, blank=True, default="")
    dimensione = models.PositiveIntegerField(default=0)
    sha256 = models.CharField("impronta SHA-256", max_length=64)
    caricato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    caricato_il = models.DateTimeField("caricato il", auto_now_add=True)
    letto_il = models.DateTimeField("letto il", null=True, blank=True, help_text="Prima apertura del dipendente.")
    avvisato_il = models.DateTimeField(null=True, blank=True)
    # Un documento non si cancella (conservazione): si ritira, e sparisce dal portale.
    ritirato_il = models.DateTimeField(null=True, blank=True)
    ritirato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        verbose_name = "documento"
        verbose_name_plural = "documenti"
        ordering = ["-caricato_il"]

    def __str__(self) -> str:
        return self.titolo

    @property
    def estensione(self) -> str:
        return PurePath(self.nome_file).suffix.lower()

    @property
    def visibile_dipendente(self) -> bool:
        return self.categoria.visibile_dipendente and self.ritirato_il is None


class AzioneAccesso(models.TextChoices):
    VISUALIZZATO = "VIS", "Visualizzato"
    SCARICATO = "SCA", "Scaricato"


class AccessoDocumento(models.Model):
    """Traccia di lettura: ogni apertura o scaricamento, del dipendente o dell'amministrazione."""

    documento = models.ForeignKey(Documento, on_delete=models.PROTECT, related_name="accessi")
    dipendente = models.ForeignKey(Dipendente, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    utente = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    azione = models.CharField(max_length=3, choices=AzioneAccesso.choices)
    quando = models.DateTimeField(auto_now_add=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True, default="")
    sha256 = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        verbose_name = "accesso a un documento"
        verbose_name_plural = "accessi ai documenti"
        ordering = ["-quando"]

    def __str__(self) -> str:
        return f"{self.get_azione_display()} {self.documento_id} il {self.quando:%d/%m/%Y %H:%M}"

    @property
    def chi(self) -> str:
        if self.dipendente_id:
            return f"Dipendente {self.dipendente}"
        return f"Amministrazione: {self.utente}" if self.utente_id else "—"


class TipoScadenza(models.Model):
    nome = models.CharField("nome", max_length=60, unique=True)
    giorni_preavviso = models.PositiveSmallIntegerField("giorni di preavviso", default=30)
    ordine = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "tipo di scadenza"
        verbose_name_plural = "tipi di scadenza"
        ordering = ["ordine", "nome"]

    def __str__(self) -> str:
        return self.nome


class Scadenza(ModelloTemporale):
    dipendente = models.ForeignKey(Dipendente, on_delete=models.CASCADE, related_name="scadenze")
    tipo = models.ForeignKey(TipoScadenza, on_delete=models.PROTECT, related_name="scadenze")
    descrizione = models.CharField("descrizione", max_length=150, blank=True, default="")
    data_svolgimento = models.DateField("svolta il", null=True, blank=True)
    data_scadenza = models.DateField("valida fino al")
    documento = models.ForeignKey(
        Documento, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="attestato"
    )
    # Rinnovata: c'è una scadenza più recente che la sostituisce (non compare più nello scadenzario).
    rinnovata_da = models.OneToOneField(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="rinnova"
    )
    note = models.CharField("note", max_length=200, blank=True, default="")

    history = HistoricalRecords()

    class Meta:
        verbose_name = "scadenza"
        verbose_name_plural = "scadenze"
        ordering = ["data_scadenza"]

    def __str__(self) -> str:
        return f"{self.tipo} – {self.dipendente}"


class TipoEvento(models.TextChoices):
    GENERICO = "GEN", "Generico"
    VISITA = "VIS", "Visita medica"
    CORSO = "COR", "Corso / formazione"
    COLLOQUIO = "COL", "Colloquio"
    SCADENZA = "SCA", "Adempimento"
    CHIUSURA = "CHI", "Chiusura / ferie collettive"


class EventoCalendario(ModelloTemporale):
    titolo = models.CharField("titolo", max_length=150)
    tipo = models.CharField("tipo", max_length=3, choices=TipoEvento.choices, default=TipoEvento.GENERICO)
    data = models.DateField("dal")
    data_fine = models.DateField("al", null=True, blank=True, help_text="Vuoto: un giorno solo.")
    ora_inizio = models.TimeField("dalle", null=True, blank=True, help_text="Vuoto: tutto il giorno.")
    ora_fine = models.TimeField("alle", null=True, blank=True)
    descrizione = models.TextField("descrizione", blank=True, default="")
    dipendenti = models.ManyToManyField(Dipendente, blank=True, related_name="eventi", verbose_name="dipendenti")
    creato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = "evento"
        verbose_name_plural = "eventi del calendario"
        ordering = ["data", "ora_inizio"]

    def __str__(self) -> str:
        return self.titolo

    @property
    def ultimo_giorno(self):  # type: ignore[no-untyped-def]
        return self.data_fine or self.data


# --------------------------------------------------------------------------------------------- richieste
class TipoRichiesta(models.TextChoices):
    FERIE = "FER", "Ferie"
    PERMESSO = "PER", "Permesso a ore"
    ASSENZA = "ASS", "Assenza (malattia, visita…)"
    MANCATA = "MAN", "Mancata timbratura"
    USCITA = "USC", "Uscita anticipata"
    ENTRATA = "ENT", "Entrata posticipata"


SIGLA_RICHIESTA = {
    TipoRichiesta.FERIE: "F",
    TipoRichiesta.PERMESSO: "P",
    TipoRichiesta.ASSENZA: "A",
    TipoRichiesta.MANCATA: "T",
    TipoRichiesta.USCITA: "U",
    TipoRichiesta.ENTRATA: "E",
}


class StatoRichiesta(models.TextChoices):
    IN_ATTESA = "ATT", "In attesa"
    APPROVATA = "APP", "Approvata"
    RESPINTA = "RES", "Respinta"
    RITIRATA = "RIT", "Ritirata"


class VersoTimbratura(models.TextChoices):
    ENTRATA = "ENT", "Entrata"
    USCITA = "USC", "Uscita"


class Richiesta(models.Model):
    """Richiesta del dipendente dal portale: ferie, permessi, assenze e giustificativi di timbrature.

    Il dipendente non tocca mai le timbrature: chiede, e solo l'approvazione scrive nel cartellino (giustificativi
    di assenza o timbrature inserite a mano, con il riferimento alla richiesta)."""

    dipendente = models.ForeignKey(Dipendente, on_delete=models.PROTECT, related_name="richieste")
    tipo = models.CharField("tipo", max_length=3, choices=TipoRichiesta.choices)
    dal = models.DateField("giorno")
    al = models.DateField("fino al", null=True, blank=True)
    ora = models.TimeField("ora", null=True, blank=True)
    verso = models.CharField("timbratura", max_length=3, choices=VersoTimbratura.choices, blank=True, default="")
    ore = models.DecimalField("ore", max_digits=5, decimal_places=2, null=True, blank=True)
    causale = models.ForeignKey(
        "timbrature.Causale", on_delete=models.PROTECT, null=True, blank=True, related_name="+", verbose_name="causale"
    )
    motivazione = models.CharField("motivazione", max_length=500, blank=True, default="")
    stato = models.CharField(
        "stato", max_length=3, choices=StatoRichiesta.choices, default=StatoRichiesta.IN_ATTESA, db_index=True
    )
    creata_il = models.DateTimeField("inviata il", auto_now_add=True)
    inserita_da = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        help_text="Vuoto: inviata dal dipendente dal portale; altrimenti inserita o importata dall'ufficio.",
    )
    decisa_il = models.DateTimeField("decisa il", null=True, blank=True)
    decisa_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    risposta = models.CharField("risposta", max_length=300, blank=True, default="")
    effetti = models.CharField("registrato nel cartellino", max_length=300, blank=True, default="")

    history = HistoricalRecords()

    class Meta:
        verbose_name = "richiesta del dipendente"
        verbose_name_plural = "richieste dei dipendenti"
        ordering = ["-creata_il"]

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} – {self.dipendente} ({self.periodo})"

    def get_absolute_url(self) -> str:
        return reverse("personale:richiesta", args=[self.pk])

    @property
    def ultimo_giorno(self):  # type: ignore[no-untyped-def]
        return self.al or self.dal

    @property
    def periodo(self) -> str:
        testo = f"{self.dal:%d/%m/%Y}"
        if self.al and self.al != self.dal:
            testo += f" – {self.al:%d/%m/%Y}"
        if self.ora:
            testo += f" ore {self.ora:%H:%M}"
        return testo

    @property
    def in_attesa(self) -> bool:
        return self.stato == StatoRichiesta.IN_ATTESA

    @property
    def sigla(self) -> str:
        """Lettera del tabellone ferie (F, P, A, T, U, E)."""
        return SIGLA_RICHIESTA.get(self.tipo, "?")
