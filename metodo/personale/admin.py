"""Risorse umane nell'admin Django.

Le funzioni del modulo sono RISERVATE: anche nell'admin ogni modello si vede (e si modifica) solo se, oltre
ai permessi Django, l'utente ha la funzione riservata corrispondente — il superuser da solo non basta.
I file dei documenti sono cifrati: dall'admin non si caricano (si usa la pagina del dipendente) e gli accessi
sono in sola lettura, perché sono la traccia di chi ha letto cosa.
"""

from typing import Any

from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from metodo.core.permessi import F, ha_permesso

from .models import (
    AccessoDocumento,
    CategoriaDocumento,
    Dipendente,
    Documento,
    EventoCalendario,
    Richiesta,
    Scadenza,
    TipoScadenza,
)


class _Riservato:
    """Aggiunge ai permessi Django il controllo della funzione riservata del modulo."""

    funzione = F.PERSONALE_GESTIRE

    def _ammesso(self, request: Any) -> bool:
        return ha_permesso(request.user, self.funzione)

    def has_module_permission(self, request: Any) -> bool:
        return self._ammesso(request) and super().has_module_permission(request)  # type: ignore[misc]

    def has_view_permission(self, request: Any, obj: Any = None) -> bool:
        return self._ammesso(request) and super().has_view_permission(request, obj)  # type: ignore[misc]

    def has_add_permission(self, request: Any, *args: Any) -> bool:
        return self._ammesso(request) and super().has_add_permission(request, *args)  # type: ignore[misc]

    def has_change_permission(self, request: Any, obj: Any = None) -> bool:
        return self._ammesso(request) and super().has_change_permission(request, obj)  # type: ignore[misc]

    def has_delete_permission(self, request: Any, obj: Any = None) -> bool:
        return self._ammesso(request) and super().has_delete_permission(request, obj)  # type: ignore[misc]


class _SolaLettura(_Riservato):
    def has_add_permission(self, request: Any, *args: Any) -> bool:
        return False

    def has_change_permission(self, request: Any, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: Any, obj: Any = None) -> bool:
        return False


@admin.register(Dipendente)
class DipendenteAdmin(_Riservato, SimpleHistoryAdmin):
    list_display = ("matricola", "cognome", "nome", "mansione", "tipo_contratto", "data_assunzione", "attivo")
    list_filter = ("attivo", "tipo_contratto", "lavoratore__committente")
    search_fields = ("matricola", "lavoratore__cognome", "lavoratore__nome", "codice_fiscale", "email")
    raw_id_fields = ("lavoratore",)
    list_select_related = ("lavoratore",)
    readonly_fields = ("matricola", "deve_cambiare_password", "tentativi_falliti", "bloccato_fino", "ultimo_accesso")

    @admin.display(description="cognome", ordering="lavoratore__cognome")
    def cognome(self, obj: Dipendente) -> str:
        return obj.lavoratore.cognome

    @admin.display(description="nome", ordering="lavoratore__nome")
    def nome(self, obj: Dipendente) -> str:
        return obj.lavoratore.nome


@admin.register(CategoriaDocumento)
class CategoriaDocumentoAdmin(_Riservato, admin.ModelAdmin):
    list_display = ("nome", "visibile_dipendente", "con_periodo", "ordine")
    list_editable = ("ordine",)
    search_fields = ("nome",)


class AccessoDocumentoInline(admin.TabularInline):
    model = AccessoDocumento
    extra = 0
    can_delete = False
    fields = ("quando", "azione", "dipendente", "utente", "ip")
    readonly_fields = fields

    def has_add_permission(self, request: Any, obj: Any = None) -> bool:
        return False

    def has_change_permission(self, request: Any, obj: Any = None) -> bool:
        return False


@admin.register(Documento)
class DocumentoAdmin(_Riservato, admin.ModelAdmin):
    list_display = ("titolo", "dipendente", "categoria", "periodo", "caricato_il", "letto_il", "ritirato_il")
    list_filter = ("categoria", "dipendente__lavoratore__committente")
    search_fields = ("titolo", "nome_file", "dipendente__matricola", "dipendente__lavoratore__cognome")
    date_hierarchy = "caricato_il"
    raw_id_fields = ("dipendente", "caricato_da", "ritirato_da")
    list_select_related = ("dipendente__lavoratore", "categoria")
    readonly_fields = (
        "file",
        "nome_file",
        "tipo",
        "dimensione",
        "sha256",
        "caricato_da",
        "caricato_il",
        "letto_il",
        "avvisato_il",
    )
    inlines = [AccessoDocumentoInline]

    def has_add_permission(self, request: Any, *args: Any) -> bool:
        return False  # il file va cifrato: si carica dalla pagina del dipendente


@admin.register(AccessoDocumento)
class AccessoDocumentoAdmin(_SolaLettura, admin.ModelAdmin):
    funzione = F.PERSONALE_TRACCE
    list_display = ("quando", "documento", "azione", "dipendente", "utente", "ip")
    list_filter = ("azione",)
    search_fields = ("documento__titolo", "dipendente__matricola", "utente__username", "ip")
    date_hierarchy = "quando"
    list_select_related = ("documento", "dipendente__lavoratore", "utente")


@admin.register(TipoScadenza)
class TipoScadenzaAdmin(_Riservato, admin.ModelAdmin):
    list_display = ("nome", "giorni_preavviso", "ordine")
    list_editable = ("giorni_preavviso", "ordine")
    search_fields = ("nome",)


@admin.register(Scadenza)
class ScadenzaAdmin(_Riservato, SimpleHistoryAdmin):
    list_display = ("dipendente", "tipo", "descrizione", "data_svolgimento", "data_scadenza")
    list_filter = ("tipo", "dipendente__lavoratore__committente")
    search_fields = ("descrizione", "note", "dipendente__matricola", "dipendente__lavoratore__cognome")
    date_hierarchy = "data_scadenza"
    raw_id_fields = ("dipendente", "documento", "rinnovata_da")
    list_select_related = ("dipendente__lavoratore", "tipo")


@admin.register(EventoCalendario)
class EventoCalendarioAdmin(_Riservato, SimpleHistoryAdmin):
    funzione = F.PERSONALE_CALENDARIO
    list_display = ("titolo", "tipo", "data", "data_fine", "ora_inizio", "ora_fine")
    list_filter = ("tipo",)
    search_fields = ("titolo", "descrizione")
    date_hierarchy = "data"
    raw_id_fields = ("creato_da",)
    filter_horizontal = ("dipendenti",)


@admin.register(Richiesta)
class RichiestaAdmin(_Riservato, SimpleHistoryAdmin):
    funzione = F.PERSONALE_RICHIESTE
    list_display = ("id", "dipendente", "tipo", "dal", "al", "ora", "stato", "creata_il", "decisa_il")
    list_filter = ("stato", "tipo", "dipendente__lavoratore__committente")
    search_fields = ("motivazione", "risposta", "dipendente__matricola", "dipendente__lavoratore__cognome")
    date_hierarchy = "dal"
    raw_id_fields = ("dipendente", "causale", "inserita_da", "decisa_da")
    list_select_related = ("dipendente__lavoratore",)
    readonly_fields = ("creata_il", "decisa_il", "effetti")
