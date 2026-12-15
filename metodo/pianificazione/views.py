import datetime as dt

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from metodo.committenti import servizi as committenti
from metodo.committenti.models import Committente
from metodo.core.models import Reparto
from metodo.core.permessi import F, richiede_permesso
from metodo.ordini.models import Ordine
from metodo.ordini.servizi import OperazioneNonConsentita

from . import bloccate, calendario, piano, servizi


def _reparti(request: HttpRequest):  # type: ignore[no-untyped-def]
    """Reparti attivi; con un cliente scelto in alto, solo quelli del suo flusso (e quelli di tutti)."""
    from django.db.models import Q

    qs = Reparto.objects.filter(attivo=True)
    c = committenti.filtrato(request)
    return qs.filter(Q(committenti=None) | Q(committenti=c)).distinct() if c is not None else qs


def _data(valore: str | None, default: dt.date) -> dt.date:
    try:
        return dt.date.fromisoformat(valore) if valore else default
    except ValueError:
        return default


def _xlsx(nome: str, contenuto: bytes) -> HttpResponse:
    r = HttpResponse(contenuto, content_type=servizi.XLSX)
    r["Content-Disposition"] = f'attachment; filename="{nome}"'
    return r


@require_GET
@richiede_permesso(F.PIANIFICAZIONE)
def pagina(request: HttpRequest) -> HttpResponse:
    ids = committenti.ids(request)
    p = piano.calcola(committenti=ids)
    voci = servizi.commesse_bloccate(ids)
    return render(
        request,
        "pianificazione/piano.html",
        {
            "piano": p,
            "bloccate": voci,
            "peso_bloccate": bloccate.riepilogo(voci, ids),
            "reparti": _reparti(request),
            "colonne_settimane": list(zip(p.etichette, range(len(p.settimane)), strict=True)),
            "committente_filtrato": committenti.filtrato(request),
        },
    )


@require_POST
@richiede_permesso(F.PIANIFICAZIONE_CAPACITA)
def soglie(request: HttpRequest) -> HttpResponse:
    errori = 0
    for reparto in Reparto.objects.filter(attivo=True):
        chiave = f"soglia_{reparto.pk}"
        if chiave not in request.POST:
            continue
        try:
            servizi.aggiorna_soglia(reparto.pk, request.POST[chiave], request.user)
        except OperazioneNonConsentita as exc:
            errori += 1
            messages.error(request, f"{reparto}: {exc}")
    if not errori:
        messages.success(request, "Capacità dei reparti aggiornate.")
    return redirect("pianificazione:pagina")


@require_GET
@richiede_permesso(F.PIANIFICAZIONE)
def export(request: HttpRequest) -> HttpResponse:
    nome, contenuto, _ = servizi.genera_xlsx(committenti=committenti.ids(request))
    return _xlsx(nome, contenuto)


@require_POST
@richiede_permesso(F.PIANIFICAZIONE)
def invia_report(request: HttpRequest) -> HttpResponse:
    try:
        cliente = committenti.corrente(request)
        if cliente is None and committenti.accessibili(request.user).count() > 1:
            raise OperazioneNonConsentita("Scegli in alto il cliente di cui inviare il report.")
        multi = Committente.objects.filter(attivo=True).count() > 1
        e = servizi.invia_report(
            request.user,
            destinatari=request.POST.get("destinatari"),
            oggetto=request.POST.get("oggetto", ""),
            messaggio=request.POST.get("messaggio", ""),
            committente=cliente if multi else None,
        )
        messages.success(request, f"Report in invio a {', '.join(e.destinatari)}.")
    except OperazioneNonConsentita as exc:
        messages.error(request, str(exc))
    return redirect("pianificazione:pagina")


def _filtra_agenda(request: HttpRequest):  # type: ignore[no-untyped-def]
    qs = committenti.filtra(Ordine.objects.all(), request)
    for campo, lookup in (
        ("q", "numero__icontains"),
        ("serie", "serie__icontains"),
        ("appendice", "appendice__icontains"),
        ("anno", "anno"),
    ):
        valore = request.GET.get(campo, "").strip()
        if valore and (campo != "anno" or valore.isdigit()):
            qs = qs.filter(**{lookup: valore})
    return qs


@require_GET
@richiede_permesso(F.AGENDA)
def agenda(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "pianificazione/agenda.html",
        {
            "colonne": servizi.agenda(_filtra_agenda(request)),
            "titolo": "Agenda ordini",
            "pulsanti": False,
        },
    )


@require_GET
@richiede_permesso(F.AGENDA)
def agenda_pulsanti(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "pianificazione/agenda.html",
        {
            "colonne": servizi.agenda_pulsanti(_filtra_agenda(request)),
            "titolo": "Agenda pulsanti",
            "pulsanti": True,
        },
    )


def _tabulato(request: HttpRequest, tipo: str) -> HttpResponse:
    reparti = _reparti(request)
    reparto = (
        get_object_or_404(reparti, pk=request.GET["reparto"]) if request.GET.get("reparto", "").isdigit() else None
    )
    lunedi = calendario.lunedi(_data(request.GET.get("settimana"), timezone.localdate()))
    voci, totale = (
        ([], 0) if reparto is None else servizi.tabulato_settimanale(reparto, lunedi, committenti.ids(request))
    )
    contesto = {
        "tipo": tipo,
        "reparti": reparti,
        "reparto": reparto,
        "lunedi": lunedi,
        "domenica": lunedi + dt.timedelta(days=6),
        "voci": voci,
        "totale": totale,
        "precedente": lunedi - dt.timedelta(weeks=1),
        "successiva": lunedi + dt.timedelta(weeks=1),
    }
    if reparto and request.GET.get("formato") == "xlsx":
        from metodo.core.esporta import Ore, xlsx

        return xlsx(
            f"Tabulato_{tipo}_{reparto.codice}_{lunedi:%Y%m%d}.xlsx",
            ["Reparto", "Articolo", "Variante", "Ordine", "Quantità", "Tempo (ore:min)"],
            [
                [reparto.nome, v.articolo, v.variante, v.ordine.codice_breve if v.ordine else "", v.qta, Ore(v.ore)]
                for v in voci
            ],
        )
    template = (
        "pianificazione/tabulato_stampa.html"
        if request.GET.get("formato") == "stampa"
        else "pianificazione/tabulato.html"
    )
    return render(request, template, contesto)


@require_GET
@richiede_permesso(F.PIANIFICAZIONE)
def tabulato_settimanale(request: HttpRequest) -> HttpResponse:
    return _tabulato(request, "settimanale")
