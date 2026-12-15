from __future__ import annotations

import calendar
import datetime as dt
import io

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from metodo.committenti import servizi as committenti
from metodo.core import colonne
from metodo.core.colonne import Colonna
from metodo.core.permessi import F, ha_permesso, richiede_permesso
from metodo.ordini.models import Ordine

from . import servizi
from .forms import CommentoForm, FiltriTicketForm, NuovoTicketForm
from .models import Categoria, Priorita, Stato, Ticket

_UTENTE = ("first_name", "last_name")
COLONNE = {
    "numero": Colonna("id"),
    "titolo": Colonna("titolo"),
    "ordine": Colonna.ordine_di("ordine__"),
    "categoria": Colonna("categoria", scelte=Categoria.choices),
    "priorita": Colonna("priorita", scelte=Priorita.choices),
    "stato": Colonna("stato", scelte=Stato.choices),
    "aperto": Colonna("aperto_il", tipo="dataora", testo=[f"aperto_da__{c}" for c in ("username", *_UTENTE)]),
    "assegnato": Colonna(
        "assegnato_a__username",
        testo=[f"assegnato_a__{c}" for c in _UTENTE],
        ordine=["assegnato_a__first_name", "assegnato_a__last_name", "assegnato_a__username"],
    ),
}


def _base():  # type: ignore[no-untyped-def]
    return Ticket.objects.select_related("ordine", "riga", "aperto_da", "assegnato_a", "chiuso_da")


def _visibili(request: HttpRequest, qs=None):  # type: ignore[no-untyped-def]
    """I ticket del cliente committente scelto (o di quelli dell'utente), chiunque li abbia aperti."""
    qs = qs if qs is not None else _base()
    c = committenti.corrente(request)
    visibili = [c.pk] if c is not None else committenti.accessibili(request.user)
    return qs.filter(committente__in=visibili)


MESI = ["", "Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto", "Settembre",
        "Ottobre", "Novembre", "Dicembre"]  # fmt: skip
PER_GIORNO = 5  # ticket mostrati in una casella del calendario; gli altri come «+N»


def _con_mese(request: HttpRequest, mese: dt.date | None, **altri: str) -> str:
    """La query string attuale con un altro mese (e altri parametri), senza pagina."""
    q = request.GET.copy()
    q.pop("pagina", None)
    q["mese"] = f"{mese:%Y-%m}" if mese else ""
    for k, v in altri.items():
        q[k] = v
    return q.urlencode()


def _calendario(elenco: list[Ticket], mese: dt.date) -> list[list[dict]]:
    """Settimane (lun-dom) del mese, con i ticket aperti in ciascun giorno."""
    per_giorno: dict[dt.date, list[Ticket]] = {}
    for t in sorted(elenco, key=lambda t: t.aperto_il):
        per_giorno.setdefault(timezone.localdate(t.aperto_il), []).append(t)
    oggi = timezone.localdate()
    return [
        [
            {
                "data": g,
                "nel_mese": g.month == mese.month,
                "oggi": g == oggi,
                "ticket": per_giorno.get(g, [])[:PER_GIORNO],
                "altri": max(0, len(per_giorno.get(g, [])) - PER_GIORNO),
                "totale": len(per_giorno.get(g, [])),
            }
            for g in settimana
        ]
        for settimana in calendar.Calendar(firstweekday=0).monthdatescalendar(mese.year, mese.month)
    ]


@require_GET
@richiede_permesso(F.TICKET_VEDERE, F.TICKET_GESTIRE)
def lista(request: HttpRequest) -> HttpResponse:
    mensile = request.GET.get("vista") == "mese"
    if mensile and not request.GET.get("mese"):
        dati = request.GET.copy()
        dati["mese"] = f"{timezone.localdate():%Y-%m}"  # la vista mensile parte dal mese corrente
        dati.setdefault("stato", "")
        form = FiltriTicketForm(dati)
    else:
        form = FiltriTicketForm(request.GET or None)
    qs, solo_ritardo = form.filtra(_visibili(request), request.user)
    # Non chiusi: prima i più urgenti e i più vecchi; con gli altri filtri, i più recenti.
    aperti = (request.GET.get("stato") or "aperti") in ("aperti", "ritardo") or not request.GET
    qs = qs.order_by("-priorita", "aperto_il") if aperti else qs.order_by("-aperto_il")
    elenco = servizi.con_ore(colonne.applica(qs, request, COLONNE))
    if solo_ritardo:
        elenco = [t for t in elenco if t.ore.in_ritardo]
    if request.GET.get("formato") == "xlsx":
        return _excel(elenco)
    contesto = {
        "form": form,
        "pagina": Paginator(elenco, 50).get_page(request.GET.get("pagina")),
        # Con il filtro di base («Non chiusi») vuoto, la tabella propone di vedere anche i chiusi.
        "solo_non_chiusi": aperti and not elenco,
        "totale_visibili": _visibili(request, Ticket.objects.all()).count() if aperti and not elenco else 0,
        "stat": servizi.statistiche(_visibili(request, Ticket.objects.all())),
        "mensile": mensile,
    }
    if mensile and form.is_valid() and (mese := form.cleaned_data["mese"]):
        precedente = (mese - dt.timedelta(days=1)).replace(day=1)
        successivo = (mese + dt.timedelta(days=32)).replace(day=1)
        contesto |= {
            "mese": mese,
            "nome_mese": f"{MESI[mese.month]} {mese.year}",
            "settimane": _calendario(list(elenco), mese),
            "url_precedente": _con_mese(request, precedente),
            "url_successivo": _con_mese(request, successivo),
            "url_corrente": _con_mese(request, timezone.localdate().replace(day=1)),
            "url_elenco": _con_mese(request, mese, vista=""),
        }
    elif not mensile:
        contesto["url_mensile"] = _con_mese(request, None, vista="mese", stato=request.GET.get("stato", ""))
    template = "ticket/_tabella.html" if request.htmx else "ticket/lista.html"
    return render(request, template, contesto)


@require_http_methods(["GET", "POST"])
@richiede_permesso(F.TICKET_APRIRE, F.TICKET_GESTIRE)
def nuovo(request: HttpRequest) -> HttpResponse:
    ordine = None
    if request.method == "GET" and (pk := request.GET.get("ordine", "")).isdigit():
        ordine = committenti.ordine_o_404(request, int(pk))
    form = NuovoTicketForm(
        request.POST or None,
        ordine=ordine,
        ordini=committenti.filtra(Ordine.objects.all(), request),
        corrente=committenti.corrente(request),
        clienti=committenti.accessibili(request.user),
    )
    if request.GET.get("riga", "").isdigit() and not form.is_bound:
        form.fields["riga"].initial = int(request.GET["riga"])
    if request.method == "POST" and form.is_valid():
        try:
            t = servizi.apri(request.user, **form.dati_ticket())
        except ValidationError as exc:
            form.add_error("riga", exc)
        else:
            messages.success(request, f"Ticket #{t.pk} aperto.")
            return redirect(t)
    return render(request, "ticket/nuovo.html", {"form": form, "ordine": ordine})


@require_GET
@richiede_permesso(F.TICKET_VEDERE, F.TICKET_GESTIRE)
def dettaglio(request: HttpRequest, pk: int) -> HttpResponse:
    t = get_object_or_404(_visibili(request), pk=pk)
    t.ore = servizi.ore(t)  # type: ignore[attr-defined]
    utente = request.user
    return render(
        request,
        "ticket/dettaglio.html",
        {
            "t": t,
            "eventi": t.eventi.select_related("autore"),
            "allegati": t.allegati.all(),
            "commento": CommentoForm(),
            "puo_commentare": ha_permesso(utente, F.TICKET_APRIRE, F.TICKET_GESTIRE),
            "puo_lavorare": servizi.puo_lavorare(utente, t),
            "puo_prendere": servizi.puo_prendere(utente, t),
            "puo_riaprire": t.is_chiuso and (ha_permesso(utente, F.TICKET_GESTIRE) or utente.pk == t.aperto_da_id),
            "puo_gestire": ha_permesso(utente, F.TICKET_GESTIRE),
            "incaricabili": servizi.incaricabili() if ha_permesso(utente, F.TICKET_GESTIRE) else [],
            "priorita": Priorita.choices,
            "Stato": Stato,
        },
    )


@require_GET
@richiede_permesso(F.TICKET_VEDERE, F.TICKET_GESTIRE)
def allegato(request: HttpRequest, pk: int) -> HttpResponse:
    """Un allegato arrivato per email: solo a chi vede il ticket."""
    from django.http import FileResponse, Http404

    from .models import AllegatoTicket

    a = get_object_or_404(AllegatoTicket, pk=pk)
    get_object_or_404(_visibili(request, Ticket.objects.all()), pk=a.ticket_id)
    try:
        aperto = a.file.open("rb")
    except (FileNotFoundError, OSError) as exc:
        raise Http404("File non disponibile.") from exc
    r = FileResponse(
        aperto,
        content_type=a.tipo or "application/octet-stream",
        as_attachment=request.GET.get("scarica") == "1",
        filename=a.nome or "allegato",
    )
    r["X-Content-Type-Options"] = "nosniff"
    r["Content-Security-Policy"] = "sandbox"  # un HTML allegato non esegue script nel sito
    r["Cache-Control"] = "private, max-age=3600"
    return r


@require_POST
@richiede_permesso(F.TICKET_APRIRE, F.TICKET_GESTIRE)
def azione(request: HttpRequest, pk: int) -> HttpResponse:
    t = get_object_or_404(_visibili(request, Ticket.objects.all()), pk=pk)
    cosa = request.POST.get("azione", "")
    try:
        match cosa:
            case "commenta":
                servizi.commenta(t, request.user, request.POST.get("testo", ""))
            case "stato":
                servizi.cambia_stato(t, request.user, request.POST.get("stato", ""), request.POST.get("nota", ""))
            case "assegna":
                pk_utente = request.POST.get("utente", "")
                a = get_object_or_404(servizi.incaricabili(), pk=int(pk_utente)) if pk_utente.isdigit() else None
                servizi.assegna(t, request.user, a)
            case "priorita":
                servizi.cambia_priorita(t, request.user, request.POST.get("priorita", ""))
            case _:
                messages.error(request, "Azione sconosciuta.")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return redirect(t)


@require_GET
@richiede_permesso(F.TICKET_VEDERE, F.TICKET_GESTIRE)
def pannello_ordine(request: HttpRequest, pk: int) -> HttpResponse:
    """I ticket dell'ordine, nella sua pagina (caricati a parte con HTMX)."""
    ordine = committenti.ordine_o_404(request, pk)
    elenco = servizi.con_ore(_base().filter(ordine=ordine).order_by("-aperto_il"))
    elenco.sort(key=lambda t: t.is_chiuso)  # prima quelli ancora aperti
    return render(request, "ticket/_pannello_ordine.html", {"ordine": ordine, "elenco": elenco})


def _excel(elenco: list[Ticket]) -> HttpResponse:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Ticket"
    ws.append(
        [
            "N°",
            "Titolo",
            "Ordine",
            "Riga",
            "Categoria",
            "Priorità",
            "Stato",
            "Aperto da",
            "Aperto il",
            "Assegnato a",
            "Preso in carico il",
            "Chiuso il",
            "Ore totali",
            "Ore in attesa",
            "Ore effettive",
            "Ore di risposta",
            "Ore massime",
            "In ritardo",
            "Soluzione",
        ]
    )
    for c in ws[1]:
        c.font = Font(bold=True)

    def senza_fuso(d):  # type: ignore[no-untyped-def]
        from django.utils import timezone

        return timezone.localtime(d).replace(tzinfo=None) if d else None

    for t in elenco:
        o = t.ore  # type: ignore[attr-defined]
        ws.append(
            [
                t.pk,
                t.titolo,
                t.ordine.codice if t.ordine else "",
                t.riga.n_riga if t.riga else "",
                t.get_categoria_display(),
                t.get_priorita_display(),
                t.get_stato_display(),
                servizi.nome(t.aperto_da),
                senza_fuso(t.aperto_il),
                servizi.nome(t.assegnato_a),
                senza_fuso(t.preso_in_carico_il),
                senza_fuso(t.chiuso_il),
                float(o.totali),
                float(o.attesa),
                float(o.effettive),
                float(o.risposta) if o.risposta is not None else None,
                o.soglia,
                "sì" if o.in_ritardo else "",
                t.soluzione,
            ]
        )
    buf = io.BytesIO()
    wb.save(buf)
    r = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    r["Content-Disposition"] = 'attachment; filename="Ticket.xlsx"'
    return r
