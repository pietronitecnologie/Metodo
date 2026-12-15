"""Portale dipendente: accesso con matricola e password propria (non è un utente di Metodo).

Il dipendente vede solo i suoi documenti delle categorie visibili e i suoi dati personali; la prima apertura
o lo scaricamento di un documento lo segna come letto e resta nella traccia di lettura.
"""

from __future__ import annotations

import datetime as dt
import time
from collections.abc import Callable
from functools import wraps
from typing import Any

from django.contrib import messages
from django.core.cache import cache
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from metodo.timbrature import servizi as timbrature

from . import richieste, servizi
from .forms import RichiestaForm
from .models import CAMPI_PERSONALI, AzioneAccesso, Dipendente, Documento, Richiesta, StatoRichiesta

CHIAVE = "personale_dipendente"
ULTIMA = "personale_ultima_attivita"
INATTIVITA = 30 * 60  # secondi
TENTATIVI_IP = 20  # per indirizzo, ogni 15 minuti


def dipendente_corrente(request: HttpRequest) -> Dipendente | None:
    pk = request.session.get(CHIAVE)
    if not pk:
        return None
    if time.time() - request.session.get(ULTIMA, 0) > INATTIVITA:
        _esci(request)
        return None
    d = Dipendente.objects.select_related("lavoratore").filter(pk=pk, attivo=True).first()
    if d is None:
        _esci(request)
        return None
    request.session[ULTIMA] = time.time()
    return d


def _esci(request: HttpRequest) -> None:
    request.session.pop(CHIAVE, None)
    request.session.pop(ULTIMA, None)


def richiede_dipendente(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    @wraps(view)
    def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        d = dipendente_corrente(request)
        if d is None:
            return redirect("portale:accedi")
        if d.deve_cambiare_password and view.__name__ != "password":
            return redirect("portale:password")
        return view(request, d, *args, **kwargs)

    return never_cache(wrapper)


@never_cache
@require_http_methods(["GET", "POST"])
def accedi(request: HttpRequest) -> HttpResponse:
    if dipendente_corrente(request) is not None:
        return redirect("portale:home")
    errore = ""
    if request.method == "POST":
        ip = request.META.get("REMOTE_ADDR") or "?"
        chiave_ip = f"personale:accessi:{ip}"
        tentativi = cache.get(chiave_ip, 0)
        if tentativi >= TENTATIVI_IP:
            errore = "Troppi tentativi da questo dispositivo: riprova fra qualche minuto."
        else:
            try:
                d = servizi.autentica(request.POST.get("matricola", ""), request.POST.get("password", ""))
            except servizi.OperazioneNonValida as exc:
                cache.set(chiave_ip, tentativi + 1, 15 * 60)
                errore = str(exc)
            else:
                request.session.cycle_key()
                request.session[CHIAVE] = d.pk
                request.session[ULTIMA] = time.time()
                return redirect("portale:password" if d.deve_cambiare_password else "portale:home")
    return render(request, "personale/portale/accedi.html", {"errore": errore}, status=400 if errore else 200)


@require_POST
def esci(request: HttpRequest) -> HttpResponse:
    _esci(request)
    return redirect("portale:accedi")


@richiede_dipendente
def home(request: HttpRequest, d: Dipendente) -> HttpResponse:
    documenti = (
        Documento.objects.filter(dipendente=d, ritirato_il=None, categoria__visibile_dipendente=True)
        .select_related("categoria")
        .order_by("letto_il", "-periodo", "-caricato_il")
    )
    categoria = request.GET.get("categoria", "")
    if categoria.isdigit():
        documenti = documenti.filter(categoria_id=int(categoria))
    tutti = list(documenti)
    non_letti = [x for x in tutti if x.letto_il is None]
    letti = sorted((x for x in tutti if x.letto_il), key=lambda x: x.periodo or x.caricato_il.date(), reverse=True)
    categorie = sorted({x.categoria for x in tutti}, key=lambda c: (c.ordine, c.nome))
    return render(
        request,
        "personale/portale/home.html",
        {"d": d, "non_letti": non_letti, "letti": letti, "categorie": categorie, "categoria": categoria},
    )


@richiede_dipendente
def documento(request: HttpRequest, d: Dipendente, pk: int) -> HttpResponse:
    from .views import risposta_file

    doc = get_object_or_404(
        Documento.objects.select_related("categoria"),
        pk=pk,
        dipendente=d,
        ritirato_il=None,
        categoria__visibile_dipendente=True,
    )
    scarica = request.GET.get("scarica") == "1"
    servizi.registra_accesso(
        doc, request, AzioneAccesso.SCARICATO if scarica else AzioneAccesso.VISUALIZZATO, dipendente=d
    )
    return risposta_file(doc, scarica)


@richiede_dipendente
def dati(request: HttpRequest, d: Dipendente) -> HttpResponse:
    campi = [(Dipendente._meta.get_field(c).verbose_name, getattr(d, c)) for c in CAMPI_PERSONALI]
    return render(request, "personale/portale/dati.html", {"d": d, "campi": campi})


@richiede_dipendente
@require_http_methods(["GET", "POST"])
def password(request: HttpRequest, d: Dipendente) -> HttpResponse:
    errore = ""
    if request.method == "POST":
        try:
            servizi.cambia_password(
                d, request.POST.get("attuale", ""), request.POST.get("nuova", ""), request.POST.get("conferma", "")
            )
        except servizi.OperazioneNonValida as exc:
            errore = str(exc)
        else:
            request.session.cycle_key()
            messages.success(request, "Password cambiata.")
            return redirect("portale:home")
    return render(request, "personale/portale/password.html", {"d": d, "errore": errore})


MESI = ["", "Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto", "Settembre",
        "Ottobre", "Novembre", "Dicembre"]  # fmt: skip
GIORNI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]


@richiede_dipendente
def timbrature_vista(request: HttpRequest, d: Dipendente) -> HttpResponse:
    """Le proprie timbrature del mese, in sola lettura; da ogni giorno si apre una richiesta di giustificativo."""
    oggi = timezone.localdate()
    v = request.GET.get("mese", "")
    try:
        mese = dt.date(int(v[:4]), int(v[5:7]), 1)
    except (ValueError, IndexError):
        mese = oggi.replace(day=1)
    mese = min(mese, oggi.replace(day=1))
    fine = min((mese + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1), oggi)
    giornate = timbrature.cartellino(mese, fine, d.lavoratore_id, giorni_vuoti=True)
    giornate.sort(key=lambda g: g.giorno, reverse=True)
    in_corso = list(
        Richiesta.objects.filter(dipendente=d, dal__lte=fine, stato=StatoRichiesta.IN_ATTESA).select_related("causale")
    )
    righe = []
    for g in giornate:
        pendenti = [r for r in in_corso if r.dal <= g.giorno <= r.ultimo_giorno]
        righe.append({"g": g, "nome_giorno": GIORNI[g.giorno.weekday()], "richieste": pendenti})
    precedente = (mese - dt.timedelta(days=1)).replace(day=1)
    successivo = (mese + dt.timedelta(days=32)).replace(day=1)
    return render(
        request,
        "personale/portale/timbrature.html",
        {
            "d": d,
            "righe": righe,
            "totali": timbrature.totali(giornate),
            "nome_mese": f"{MESI[mese.month]} {mese.year}",
            "precedente": f"{precedente:%Y-%m}",
            "successivo": f"{successivo:%Y-%m}" if successivo <= oggi else "",
        },
    )


@richiede_dipendente
@require_http_methods(["GET", "POST"])
def richieste_vista(request: HttpRequest, d: Dipendente) -> HttpResponse:
    iniziale = {k: request.GET[k] for k in ("tipo", "dal", "verso") if request.GET.get(k)}
    form = RichiestaForm(request.POST or None, initial=iniziale or {"dal": timezone.localdate()})
    errore = ""
    if request.method == "POST" and form.is_valid():
        try:
            r = richieste.crea(d, form.cleaned_data)
        except servizi.OperazioneNonValida as exc:
            errore = str(exc)
        else:
            messages.success(request, f"Richiesta inviata: {r.get_tipo_display().lower()} {r.periodo}.")
            return redirect("portale:richieste")
    elenco = Richiesta.objects.filter(dipendente=d).select_related("causale")[:100]
    return render(
        request,
        "personale/portale/richieste.html",
        {"d": d, "form": form, "errore": errore, "elenco": elenco},
        status=400 if errore or form.errors else 200,
    )


@richiede_dipendente
@require_POST
def richiesta_ritira(request: HttpRequest, d: Dipendente, pk: int) -> HttpResponse:
    r = get_object_or_404(Richiesta, pk=pk, dipendente=d)
    try:
        richieste.ritira(r, d)
    except servizi.OperazioneNonValida as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Richiesta ritirata.")
    return redirect("portale:richieste")
