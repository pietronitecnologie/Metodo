from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import EventoTicket, Ticket


class EventoTicketInline(admin.TabularInline):
    model = EventoTicket
    extra = 0
    fields = ("momento", "tipo", "autore", "testo")
    raw_id_fields = ("autore",)


@admin.register(Ticket)
class TicketAdmin(SimpleHistoryAdmin):
    list_display = ("id", "titolo", "committente", "ordine", "stato", "priorita", "categoria", "aperto_il", "aperto_da")
    list_filter = ("committente", "stato", "priorita", "categoria")
    search_fields = ("titolo", "descrizione", "soluzione")
    date_hierarchy = "aperto_il"
    raw_id_fields = ("ordine", "riga", "aperto_da", "assegnato_a", "chiuso_da")
    list_select_related = ("committente", "ordine", "aperto_da")
    inlines = [EventoTicketInline]


@admin.register(EventoTicket)
class EventoTicketAdmin(admin.ModelAdmin):
    list_display = ("ticket", "tipo", "momento", "autore")
    list_filter = ("tipo",)
    search_fields = ("testo", "ticket__titolo")
    raw_id_fields = ("ticket", "autore")
