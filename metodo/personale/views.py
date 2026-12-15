"""Risorse umane, lato amministrazione: tutte le pagine richiedono le funzioni riservate del personale."""

from __future__ import annotations

import calendar
import contextlib
import datetime as dt
from collections import defaultdict
from typing import Any
from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from metodo.core import colonne
from metodo.core.colonne import Colonna
from metodo.core.esporta import xlsx
from metodo.core.permessi import F, ha_permesso, richiede_permesso
from metodo.timbrature.models import Lavoratore

from . import richieste, servizi
from .forms import (
    CaricaDocumentoForm,
    DecisioneForm,
    DipendenteForm,
    EventoForm,
    NuovoDipendenteForm,
    ScadenzaForm,
)
from .models import (
    CAMPI_PERSONALI,
    SIGLA_RICHIESTA,
    AccessoDocumento,
    AzioneAccesso,
    CategoriaDocumento,
    Dipendente,
    Documento,
    EventoCalendario,
    Richiesta,
    Scadenza,
    StatoRichiesta,
    TipoContratto,
    TipoRichiesta,
    TipoScadenza,
)

MESI = [
    "",
    "Gennaio",
    "Febbraio",
    "Marzo",
    "Aprile",
    "Maggio",
    "Giugno",
    "Luglio",
    "Agosto",
    "Settembre",
    "Ottobre",
    "Novembre",
    "Dicembre",
]


def _permessi(request: HttpRequest) -> dict[str, bool]:
    """Per i template: le funzioni riservate non si leggono con ``perms`` (che darebbe tutto al superuser)."""
    u = request.user
    return {
        "ru_gestire": ha_permesso(u, F.PERSONALE_GESTIRE),
        "ru_calendario": ha_permesso(u, F.PERSONALE_CALENDARIO),
        "ru_tracce": ha_permesso(u, F.PERSONALE_TRACCE),
        "ru_richieste": ha_permesso(u, F.PERSONALE_RICHIESTE),
    }


def _render(request: HttpRequest, template: str, contesto: dict[str, Any], status: int = 200) -> HttpResponse:
    return render(request, template, {**_permessi(request), **contesto}, status=status)


def _data(valore: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat(valore) if valore else None
    except ValueError:
        return None


def _ambito(request: HttpRequest) -> list[int]:
    """I committenti del selettore in alto: il cliente scelto, oppure («Tutti») quelli che l'utente può vedere.

    Tutte le pagine delle Risorse umane mostrano e modificano solo i dipendenti dei loro lavoratori."""
    from metodo.committenti import servizi as committenti

    return committenti.ids(request)


def _perimetro(request: HttpRequest, qs: Any, campo: str = "") -> Any:
    """``qs`` limitato ai dipendenti dell'ambito; ``campo`` è il percorso verso il dipendente (es. ``dipendente__``)."""
    return servizi.nel_perimetro(qs, _ambito(request), campo)


def _dipendenti(request: HttpRequest) -> Any:
    return _perimetro(request, Dipendente.objects.all())


def _eventi(request: HttpRequest) -> Any:
    """Eventi del calendario: quelli generali (senza dipendenti) e quelli con almeno un dipendente dell'ambito."""
    return EventoCalendario.objects.filter(Q(dipendenti=None) | Q(dipendenti__in=_dipendenti(request))).distinct()


_NOME = ["dipendente__lavoratore__cognome", "dipendente__lavoratore__nome"]
COLONNE_DIPENDENTI = {
    "matricola": Colonna("matricola"),
    "nome": Colonna(
        "lavoratore__cognome", testo=["lavoratore__nome"], ordine=["lavoratore__cognome", "lavoratore__nome"]
    ),
    "committente": Colonna("lavoratore__committente__nome"),
    "reparto": Colonna("lavoratore__reparto__nome"),
    "mansione": Colonna("mansione"),
    "contratto": Colonna("tipo_contratto", scelte=TipoContratto.choices),
    "assunzione": Colonna("data_assunzione", tipo="data"),
    "accesso": Colonna("ultimo_accesso", tipo="dataora"),
    "non_letti": Colonna("non_letti", tipo="numero"),
}
COLONNE_DOCUMENTI = {
    "dipendente": Colonna("dipendente__lavoratore__cognome", testo=[*_NOME, "dipendente__matricola"], ordine=_NOME),
    "titolo": Colonna("titolo", testo=["nome_file"]),
    "categoria": Colonna("categoria__nome"),
    "periodo": Colonna("periodo", tipo="data"),
    "caricato": Colonna("caricato_il", tipo="dataora"),
    "letto": Colonna("letto_il", tipo="dataora"),
}
COLONNE_TRACCE = {
    "quando": Colonna("quando", tipo="dataora"),
    "dipendente": Colonna(
        "documento__dipendente__lavoratore__cognome",
        testo=["documento__dipendente__lavoratore__nome", "documento__dipendente__matricola"],
        ordine=["documento__dipendente__lavoratore__cognome", "documento__dipendente__lavoratore__nome"],
    ),
    "documento": Colonna("documento__titolo", testo=["documento__categoria__nome"]),
    "azione": Colonna("azione", scelte=AzioneAccesso.choices),
    "ip": Colonna("ip"),
}


# --------------------------------------------------------------------------------------------- cruscotto
@richiede_permesso(F.PERSONALE_GESTIRE, F.PERSONALE_CALENDARIO, F.PERSONALE_TRACCE, F.PERSONALE_RICHIESTE)
def pagina(request: HttpRequest) -> HttpResponse:
    rd = _reparto_dipendente(request, solo_attivi=False)
    mirati = rd["mirati"]
    contesto: dict[str, Any] = {"f": rd}
    if ha_permesso(request.user, F.PERSONALE_GESTIRE):
        oggi = timezone.localdate()
        scadenze = servizi.riepilogo_scadenze(oggi, committenti=_ambito(request))
        if rd["filtrato"]:
            ids_mirati = set(mirati.values_list("pk", flat=True))
            voci = [v for v in scadenze["voci"] if v.dipendente.pk in ids_mirati]
            scadenze = {
                "scadute": sum(1 for v in voci if v.giorni < 0),
                "entro_30": sum(1 for v in voci if 0 <= v.giorni <= 30),
                "entro_90": sum(1 for v in voci if 30 < v.giorni <= 90),
                "voci": voci,
            }
        contesto["scadenze"] = scadenze
        contesto["n_dipendenti"] = mirati.filter(attivo=True).count()
        contesto["senza_password"] = mirati.filter(attivo=True, password="").count()
        visibili = Documento.objects.filter(
            ritirato_il=None, categoria__visibile_dipendente=True, dipendente__in=mirati
        )
        contesto["non_letti"] = visibili.filter(letto_il=None).count()
        contesto["ultimi_documenti"] = visibili.select_related("dipendente__lavoratore", "categoria").order_by(
            "-caricato_il"
        )[:8]
    if ha_permesso(request.user, F.PERSONALE_RICHIESTE):
        in_attesa = Richiesta.objects.filter(stato=StatoRichiesta.IN_ATTESA, dipendente__in=mirati)
        contesto["richieste_in_attesa"] = in_attesa.select_related("dipendente__lavoratore").order_by("creata_il")[:10]
        contesto["n_richieste"] = in_attesa.count()
    if ha_permesso(request.user, F.PERSONALE_CALENDARIO):
        oggi = timezone.localdate()
        eventi = _eventi(request)
        if rd["filtrato"]:
            eventi = eventi.filter(Q(dipendenti=None) | Q(dipendenti__in=mirati)).distinct()
        contesto["prossimi_eventi"] = (
            eventi.filter(Q(data__gte=oggi) | Q(data_fine__gte=oggi))
            .prefetch_related("dipendenti__lavoratore")
            .order_by("data", "ora_inizio")[:8]
        )
    return _render(request, "personale/pagina.html", contesto)


# --------------------------------------------------------------------------------------------- dipendenti
@richiede_permesso(F.PERSONALE_GESTIRE)
def dipendenti(request: HttpRequest) -> HttpResponse:
    qs = (
        _dipendenti(request)
        .select_related("lavoratore", "lavoratore__reparto", "lavoratore__committente")
        .annotate(
            non_letti=Count(
                "documenti",
                filter=Q(
                    documenti__letto_il=None,
                    documenti__ritirato_il=None,
                    documenti__categoria__visibile_dipendente=True,
                ),
            )
        )
    )
    qs = qs.order_by("lavoratore__cognome", "lavoratore__nome", "pk")
    q = (request.GET.get("q") or "").strip()
    if q:
        qs = qs.filter(
            Q(matricola__icontains=q)
            | Q(lavoratore__cognome__icontains=q)
            | Q(lavoratore__nome__icontains=q)
            | Q(mansione__icontains=q)
            | Q(codice_fiscale__icontains=q)
        )
    stato = request.GET.get("stato", "attivi")
    if stato == "attivi":
        qs = qs.filter(attivo=True)
    elif stato == "cessati":
        qs = qs.filter(attivo=False)
    f = _cascata(request, qs)
    qs = f.pop("qs")
    pagina = Paginator(colonne.applica(qs, request, COLONNE_DIPENDENTI), 50).get_page(request.GET.get("pagina"))
    return _render(request, "personale/dipendenti.html", {"pagina": pagina, "q": q, "stato": stato, "f": f})


@richiede_permesso(F.PERSONALE_GESTIRE)
@require_http_methods(["GET", "POST"])
def nuovo(request: HttpRequest) -> HttpResponse:
    form = NuovoDipendenteForm(
        request.POST or None,
        non_attivi=request.GET.get("non_attivi") == "1",
        committenti=_ambito(request),
    )
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            with transaction.atomic():
                lavoratore = d["lavoratore"]
                if lavoratore is None:
                    matricola = d["matricola"].strip()
                    if Lavoratore.objects.filter(matricola=matricola).exists():
                        raise servizi.OperazioneNonValida(
                            f"Esiste già un lavoratore con matricola {matricola}: sceglilo dall'elenco."
                        )
                    lavoratore = Lavoratore.objects.create(
                        nome=d["nome"].strip(),
                        cognome=d["cognome"].strip(),
                        matricola=matricola,
                        committente=d["committente"],
                    )
                dip = servizi.crea_dipendente(lavoratore)
        except servizi.OperazioneNonValida as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"{dip} è ora un dipendente: completa l'anagrafica.")
            return redirect(dip.get_absolute_url())
    return _render(request, "personale/nuovo.html", {"form": form})


SCHEDE = ("anagrafica", "documenti", "scadenze")
CAMPI_AZIENDALI = (
    "mansione",
    "livello",
    "ccnl",
    "tipo_contratto",
    "data_assunzione",
    "scadenza_contratto",
    "data_cessazione",
)


@richiede_permesso(F.PERSONALE_GESTIRE)
@require_http_methods(["GET", "POST"])
def dipendente(request: HttpRequest, pk: int) -> HttpResponse:
    dip = get_object_or_404(_dipendenti(request).select_related("lavoratore"), pk=pk)
    scheda = request.GET.get("scheda") if request.GET.get("scheda") in SCHEDE else "anagrafica"
    form = DipendenteForm(instance=dip)
    carica = CaricaDocumentoForm()
    scadenza_form = ScadenzaForm(dipendente=dip)
    password_nuova = None
    if request.method == "POST":
        azione = request.POST.get("azione")
        if azione == "dati":
            form = DipendenteForm(request.POST, instance=dip)
            if form.is_valid():
                with transaction.atomic():
                    form.save()
                messages.success(request, "Anagrafica salvata.")
                return redirect(f"{dip.get_absolute_url()}?scheda=anagrafica")
        elif azione == "password":
            password_nuova = servizi.imposta_password_temporanea(dip)
            messages.warning(request, "Nuova password del portale creata: consegnala al dipendente, non si rivedrà.")
        elif azione == "carica":
            scheda = "documenti"
            carica = CaricaDocumentoForm(request.POST, request.FILES)
            if carica.is_valid():
                d = carica.cleaned_data
                try:
                    servizi.carica_documento(
                        dip,
                        d["categoria"],
                        d["file"].name,
                        d["file"].read(),
                        utente=request.user,
                        titolo=d["titolo"],
                        periodo=d["periodo"],
                    )
                except servizi.OperazioneNonValida as exc:
                    messages.error(request, str(exc))
                else:
                    messages.success(request, "Documento caricato.")
                    return redirect(f"{dip.get_absolute_url()}?scheda=documenti")
        elif azione == "ritira":
            doc = get_object_or_404(Documento, pk=request.POST.get("documento"), dipendente=dip)
            servizi.ritira(doc, request.user)
            messages.success(request, f"«{doc.titolo}» ritirato: non è più visibile al dipendente.")
            return redirect(f"{dip.get_absolute_url()}?scheda=documenti")
        elif azione == "scadenza":
            scheda = "scadenze"
            scadenza_form = ScadenzaForm(request.POST, dipendente=dip)
            if scadenza_form.is_valid():
                s = scadenza_form.save(commit=False)
                s.dipendente = dip
                s.save()
                messages.success(request, "Scadenza aggiunta.")
                return redirect(f"{dip.get_absolute_url()}?scheda=scadenze")
    documenti = dip.documenti.select_related("categoria", "caricato_da").annotate(n_accessi=Count("accessi"))
    return _render(
        request,
        "personale/dipendente.html",
        {
            "dip": dip,
            "scheda": scheda,
            "form": form,
            "campi_personali": [form[c] for c in ("cognome", "nome", "matricola", *CAMPI_PERSONALI)],
            "campi_aziendali": [form[c] for c in CAMPI_AZIENDALI],
            "carica": carica,
            "scadenza_form": scadenza_form,
            "password_nuova": password_nuova,
            "documenti": documenti,
            "scadenze": dip.scadenze.select_related("tipo", "documento").order_by("rinnovata_da", "data_scadenza"),
            "voci_scadenza": servizi.scadenzario(dipendente=dip),
        },
    )


# --------------------------------------------------------------------------------------------- documenti
@richiede_permesso(F.PERSONALE_GESTIRE)
def documento(request: HttpRequest, pk: int) -> HttpResponse:
    """Il documento per l'amministrazione: anche questo accesso resta nella traccia."""
    doc = get_object_or_404(_perimetro(request, Documento.objects.select_related("dipendente"), "dipendente__"), pk=pk)
    scarica = request.GET.get("scarica") == "1"
    servizi.registra_accesso(
        doc, request, AzioneAccesso.SCARICATO if scarica else AzioneAccesso.VISUALIZZATO, utente=request.user
    )
    return risposta_file(doc, scarica)


def risposta_file(doc: Documento, scarica: bool) -> HttpResponse:
    from django.utils.http import content_disposition_header

    try:
        dati = servizi.contenuto(doc)
    except (OSError, ValueError) as exc:
        raise Http404("Documento non disponibile.") from exc
    except Exception as exc:  # chiave cambiata: InvalidToken
        raise Http404("Documento non leggibile (chiave di cifratura cambiata?).") from exc
    r = HttpResponse(dati, content_type=doc.tipo or "application/octet-stream")
    r["Content-Disposition"] = content_disposition_header(scarica, doc.nome_file)
    r["X-Content-Type-Options"] = "nosniff"
    r["Content-Security-Policy"] = "sandbox"
    r["Cache-Control"] = "private, no-store"
    return r


@richiede_permesso(F.PERSONALE_GESTIRE)
def documenti(request: HttpRequest) -> HttpResponse:
    """Tutti i documenti, con chi li ha letti: es. «cedolini di novembre: chi non li ha ancora aperti»."""
    qs = _perimetro(request, Documento.objects.select_related("dipendente__lavoratore", "categoria"), "dipendente__")
    qs = qs.filter(ritirato_il=None)
    rd = _reparto_dipendente(request, solo_attivi=False)
    if rd["filtrato"]:
        qs = qs.filter(dipendente__in=rd["mirati"])
    categoria = request.GET.get("categoria", "")
    if categoria.isdigit():
        qs = qs.filter(categoria_id=int(categoria))
    periodo = (request.GET.get("periodo") or "").strip()
    if len(periodo) == 7:
        with contextlib.suppress(ValueError):
            qs = qs.filter(periodo=dt.date(int(periodo[:4]), int(periodo[5:7]), 1))
    letti = request.GET.get("letti", "")
    if letti == "no":
        qs = qs.filter(letto_il=None, categoria__visibile_dipendente=True)
    elif letti == "si":
        qs = qs.exclude(letto_il=None)
    if q := (request.GET.get("q") or "").strip():
        qs = qs.filter(
            Q(titolo__icontains=q)
            | Q(dipendente__matricola__icontains=q)
            | Q(dipendente__lavoratore__cognome__icontains=q)
        )
    qs = colonne.applica(qs.order_by("-caricato_il"), request, COLONNE_DOCUMENTI)
    pagina = Paginator(qs, 50).get_page(request.GET.get("pagina"))
    return _render(
        request,
        "personale/documenti.html",
        {
            "pagina": pagina,
            "categorie": CategoriaDocumento.objects.all(),
            "f": {"categoria": categoria, "periodo": periodo, "letti": letti, "q": request.GET.get("q", "")},
            "rd": rd,
        },
    )


@richiede_permesso(F.PERSONALE_GESTIRE)
@require_http_methods(["GET", "POST"])
def carica(request: HttpRequest) -> HttpResponse:
    """Caricamento in blocco: i file (o uno ZIP) si abbinano al dipendente dalla matricola nel nome."""
    categorie = CategoriaDocumento.objects.all()
    abbinati: list[servizi.FileDaAbbinare] = []
    caricati = 0
    if request.method == "POST":
        categoria = get_object_or_404(CategoriaDocumento, pk=request.POST.get("categoria"))
        periodo = None
        if (p := request.POST.get("periodo", "")).strip():
            try:
                periodo = dt.date(int(p[:4]), int(p[5:7]), 1)
            except (ValueError, IndexError):
                messages.error(request, "Mese di riferimento non valido.")
                return redirect("personale:carica")
        try:
            file: list[tuple[str, bytes]] = []
            for f in request.FILES.getlist("file"):
                file += servizi.espandi(f.name, f.read())
            abbinati = servizi.abbina(file, _ambito(request))
            if request.POST.get("conferma") == "1":
                with transaction.atomic():
                    for a in abbinati:
                        if a.dipendente is not None:
                            servizi.carica_documento(
                                a.dipendente, categoria, a.nome, a.contenuto, utente=request.user, periodo=periodo
                            )
                            caricati += 1
                non_abbinati = [a.nome for a in abbinati if a.dipendente is None]
                messages.success(request, f"{caricati} documenti caricati.")
                if non_abbinati:
                    messages.warning(request, "Senza dipendente (non caricati): " + ", ".join(non_abbinati))
                return redirect(f"{reverse('personale:documenti')}?categoria={categoria.pk}")
        except servizi.OperazioneNonValida as exc:
            messages.error(request, str(exc))
    return _render(
        request,
        "personale/carica.html",
        {"categorie": categorie, "abbinati": abbinati, "post": request.POST},
    )


# --------------------------------------------------------------------------------------------- tracce
@richiede_permesso(F.PERSONALE_TRACCE)
def tracce(request: HttpRequest) -> HttpResponse:
    qs = _perimetro(
        request,
        AccessoDocumento.objects.select_related(
            "documento__categoria", "documento__dipendente__lavoratore", "dipendente__lavoratore", "utente"
        ),
        "documento__dipendente__",
    )
    rd = _reparto_dipendente(request, solo_attivi=False)
    if rd["filtrato"]:
        qs = qs.filter(documento__dipendente__in=rd["mirati"])
    if (doc := request.GET.get("documento", "")).isdigit():
        qs = qs.filter(documento_id=int(doc))
    if (cat := request.GET.get("categoria", "")).isdigit():
        qs = qs.filter(documento__categoria_id=int(cat))
    chi = request.GET.get("chi", "")
    if chi == "dipendente":
        qs = qs.exclude(dipendente=None)
    elif chi == "amministrazione":
        qs = qs.filter(dipendente=None)
    dal, al = _data(request.GET.get("dal")), _data(request.GET.get("al"))
    if dal:
        qs = qs.filter(quando__date__gte=dal)
    if al:
        qs = qs.filter(quando__date__lte=al)
    qs = colonne.applica(qs, request, COLONNE_TRACCE)
    if request.GET.get("formato") == "xlsx":
        righe = [
            [
                timezone.localtime(a.quando),
                a.documento.dipendente.matricola,
                f"{a.documento.dipendente.cognome} {a.documento.dipendente.nome}",
                a.documento.categoria.nome,
                a.documento.titolo,
                a.documento.nome_file,
                a.get_azione_display(),
                "Dipendente" if a.dipendente_id else f"Amministrazione ({a.utente})",
                a.ip or "",
                a.user_agent,
                a.sha256,
            ]
            for a in qs[:50000]
        ]
        return xlsx(
            f"TracceLettura_{timezone.localdate():%Y%m%d}.xlsx",
            [
                "Quando",
                "Matricola",
                "Dipendente",
                "Categoria",
                "Documento",
                "File",
                "Azione",
                "Da chi",
                "IP",
                "Browser",
                "Impronta SHA-256 del file",
            ],
            righe,
            foglio="Tracce di lettura",
        )
    pagina = Paginator(qs, 100).get_page(request.GET.get("pagina"))
    return _render(
        request,
        "personale/tracce.html",
        {
            "pagina": pagina,
            "categorie": CategoriaDocumento.objects.all(),
            "rd": rd,
            "f": request.GET,
        },
    )


# --------------------------------------------------------------------------------------------- scadenze
@richiede_permesso(F.PERSONALE_GESTIRE)
def scadenze(request: HttpRequest) -> HttpResponse:
    entro = request.GET.get("entro", "90")
    voci = servizi.scadenzario(entro_giorni=int(entro) if entro.isdigit() else None, committenti=_ambito(request))
    f = _reparto_dipendente(request)
    if f["filtrato"]:
        ids_mirati = set(f["mirati"].values_list("pk", flat=True))
        voci = [v for v in voci if v.dipendente.pk in ids_mirati]
    if (tipo := request.GET.get("tipo", "")) and tipo != "":
        voci = [v for v in voci if v.tipo == tipo]
    if request.GET.get("formato") == "xlsx":
        return xlsx(
            f"Scadenze_{timezone.localdate():%Y%m%d}.xlsx",
            ["Scadenza", "Giorni", "Stato", "Matricola", "Dipendente", "Tipo", "Descrizione"],
            [
                [v.data, v.giorni, v.stato, v.dipendente.matricola, str(v.dipendente.lavoratore), v.tipo, v.descrizione]
                for v in voci
            ],
            foglio="Scadenze",
        )
    tipi = ["Contratto", *TipoScadenza.objects.values_list("nome", flat=True)]
    return _render(
        request, "personale/scadenze.html", {"voci": voci, "entro": entro, "tipo": tipo, "tipi": tipi, "f": f}
    )


@richiede_permesso(F.PERSONALE_GESTIRE)
@require_http_methods(["GET", "POST"])
def scadenza(request: HttpRequest, pk: int) -> HttpResponse:
    s = get_object_or_404(
        _perimetro(request, Scadenza.objects.select_related("dipendente__lavoratore", "tipo"), "dipendente__"), pk=pk
    )
    form = ScadenzaForm(request.POST or None, instance=s, dipendente=s.dipendente)
    rinnovo = ScadenzaForm(
        request.POST if request.POST.get("azione") == "rinnova" else None,
        dipendente=s.dipendente,
        initial={"tipo": s.tipo_id, "descrizione": s.descrizione},
        prefix="r",
    )
    if request.method == "POST":
        azione = request.POST.get("azione")
        if azione == "salva" and form.is_valid():
            form.save()
            messages.success(request, "Scadenza salvata.")
            return redirect(f"{s.dipendente.get_absolute_url()}?scheda=scadenze")
        if azione == "elimina":
            s.delete()
            messages.success(request, "Scadenza eliminata.")
            return redirect(f"{s.dipendente.get_absolute_url()}?scheda=scadenze")
        if azione == "rinnova" and rinnovo.is_valid():
            d = rinnovo.cleaned_data
            try:
                servizi.rinnova(
                    s,
                    data_scadenza=d["data_scadenza"],
                    data_svolgimento=d["data_svolgimento"],
                    descrizione=d["descrizione"],
                    documento=d["documento"],
                    note=d["note"],
                )
            except servizi.OperazioneNonValida as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, "Rinnovo registrato: la scadenza precedente esce dallo scadenzario.")
                return redirect(f"{s.dipendente.get_absolute_url()}?scheda=scadenze")
    return _render(request, "personale/scadenza.html", {"s": s, "form": form, "rinnovo": rinnovo})


# --------------------------------------------------------------------------------------------- tabelle
@richiede_permesso(F.PERSONALE_GESTIRE)
@require_http_methods(["GET", "POST"])
def tabelle(request: HttpRequest) -> HttpResponse:
    """Categorie dei documenti (visibili o no al dipendente) e tipi di scadenza (con il preavviso)."""
    if request.method == "POST":
        azione = request.POST.get("azione")
        nome = (request.POST.get("nome") or "").strip()[:60]
        if azione == "categoria" and nome:
            CategoriaDocumento.objects.update_or_create(
                nome=nome,
                defaults={
                    "visibile_dipendente": request.POST.get("visibile") == "1",
                    "con_periodo": request.POST.get("con_periodo") == "1",
                },
            )
            messages.success(request, f"Categoria «{nome}» salvata.")
        elif azione == "tipo" and nome:
            giorni = request.POST.get("giorni", "30")
            TipoScadenza.objects.update_or_create(
                nome=nome, defaults={"giorni_preavviso": int(giorni) if giorni.isdigit() else 30}
            )
            messages.success(request, f"Tipo di scadenza «{nome}» salvato.")
        elif azione in ("elimina_categoria", "elimina_tipo"):
            modello = CategoriaDocumento if azione == "elimina_categoria" else TipoScadenza
            voce = get_object_or_404(modello.objects.annotate(usi=Count(_USI[modello])), pk=request.POST.get("pk"))
            if voce.usi:
                messages.error(request, f"«{voce}» è usata ({voce.usi}): non si può eliminare.")
            else:
                voce.delete()
                messages.success(request, f"«{voce}» eliminata.")
        return redirect("personale:tabelle")
    return _render(
        request,
        "personale/tabelle.html",
        {
            "categorie": CategoriaDocumento.objects.annotate(usi=Count("documenti")),
            "tipi": TipoScadenza.objects.annotate(usi=Count("scadenze")),
        },
    )


_USI = {CategoriaDocumento: "documenti", TipoScadenza: "scadenze"}


# --------------------------------------------------------------------------------------------- calendario
def _mese(request: HttpRequest) -> dt.date:
    v = request.GET.get("mese", "")
    try:
        return dt.date(int(v[:4]), int(v[5:7]), 1)
    except (ValueError, IndexError):
        return timezone.localdate().replace(day=1)


@richiede_permesso(F.PERSONALE_CALENDARIO)
def calendario_vista(request: HttpRequest) -> HttpResponse:
    mese = _mese(request)
    settimane_mese = calendar.Calendar(firstweekday=0).monthdatescalendar(mese.year, mese.month)
    inizio, fine = settimane_mese[0][0], settimane_mese[-1][-1]
    per_giorno: dict[dt.date, list[dict[str, Any]]] = defaultdict(list)
    eventi = (
        _eventi(request)
        .filter(data__lte=fine)
        .filter(Q(data_fine__gte=inizio) | Q(data_fine=None, data__gte=inizio))
        .prefetch_related("dipendenti__lavoratore")
    )
    tipo = request.GET.get("tipo", "")
    if tipo:
        eventi = eventi.filter(tipo=tipo)
    # Reparto e dipendente (a cascata, nel cliente del selettore in alto): restano gli eventi generali e quelli
    # che riguardano i dipendenti scelti; scadenze e assenze solo di quei dipendenti.
    f = _reparto_dipendente(request)
    mirati, dipendente = f["mirati"], f["dipendente"]
    if f["filtrato"]:
        eventi = eventi.filter(Q(dipendenti=None) | Q(dipendenti__in=mirati)).distinct()
    ids_mirati = set(mirati.values_list("pk", flat=True))
    for e in eventi:
        giorno = max(e.data, inizio)
        while giorno <= min(e.ultimo_giorno, fine):
            per_giorno[giorno].append({"evento": e, "url": reverse("personale:evento", args=[e.pk])})
            giorno += dt.timedelta(days=1)
    # Scadenze del personale (solo a chi gestisce il personale: sono dati dei dipendenti).
    con_scadenze = ha_permesso(request.user, F.PERSONALE_GESTIRE) and request.GET.get("scadenze") != "0"
    if con_scadenze:
        for v in servizi.scadenzario(committenti=_ambito(request)):
            if inizio <= v.data <= fine and v.dipendente.pk in ids_mirati:
                per_giorno[v.data].append({"scadenza": v, "url": v.dipendente.get_absolute_url() + "?scheda=scadenze"})
    # Ferie e assenze approvate (a chi gestisce il personale o approva le richieste).
    con_assenze = ha_permesso(request.user, F.PERSONALE_GESTIRE, F.PERSONALE_RICHIESTE) and not tipo
    if con_assenze:
        assenze = (
            _perimetro(request, Richiesta.objects.all(), "dipendente__")
            .filter(stato=StatoRichiesta.APPROVATA, dal__lte=fine, dipendente__in=mirati)
            .exclude(tipo=TipoRichiesta.MANCATA)
            .filter(Q(al__gte=inizio) | Q(al=None, dal__gte=inizio))
            .select_related("dipendente__lavoratore")
        )
        for r in assenze:
            giorno = max(r.dal, inizio)
            while giorno <= min(r.ultimo_giorno, fine):
                if giorno.weekday() < 5:
                    per_giorno[giorno].append({"assenza": r, "url": r.get_absolute_url()})
                giorno += dt.timedelta(days=1)
    oggi = timezone.localdate()
    settimane = [
        [{"giorno": g, "nel_mese": g.month == mese.month, "oggi": g == oggi, "voci": per_giorno.get(g, [])} for g in s]
        for s in settimane_mese
    ]
    precedente = (mese - dt.timedelta(days=1)).replace(day=1)
    successivo = (mese + dt.timedelta(days=32)).replace(day=1)
    return _render(
        request,
        "personale/calendario.html",
        {
            "settimane": settimane,
            "nome_mese": f"{MESI[mese.month]} {mese.year}",
            "mese": mese,
            "precedente": f"{precedente:%Y-%m}",
            "successivo": f"{successivo:%Y-%m}",
            "corrente": f"{oggi:%Y-%m}",
            "tipo": tipo,
            "tipi": EventoCalendario._meta.get_field("tipo").choices,
            "con_scadenze": con_scadenze,
            "puo_scadenze": ha_permesso(request.user, F.PERSONALE_GESTIRE),
            "f": f,
            "filtri": urlencode(
                {
                    k: v
                    for k, v in (
                        ("tipo", tipo),
                        ("scadenze", "" if con_scadenze else "0"),
                        ("reparto", f["reparto"]),
                        ("dipendente", dipendente),
                    )
                    if v
                }
            ),
        },
    )


@richiede_permesso(F.PERSONALE_CALENDARIO)
@require_http_methods(["GET", "POST"])
def evento(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    e = get_object_or_404(_eventi(request), pk=pk) if pk else None
    iniziale = {"data": _data(request.GET.get("data")) or timezone.localdate()} if e is None else None
    form = EventoForm(request.POST or None, instance=e, initial=iniziale, dipendenti=_dipendenti(request))
    # Dipendenti di altri clienti già legati all'evento: non si vedono e non si perdono salvando.
    altri = list(e.dipendenti.exclude(pk__in=_dipendenti(request))) if e is not None else []
    if request.method == "POST":
        if e is not None and request.POST.get("azione") == "elimina":
            e.delete()
            messages.success(request, "Evento eliminato.")
            return redirect(f"{reverse('personale:calendario')}?mese={e.data:%Y-%m}")
        if form.is_valid():
            nuovo_evento = form.save(commit=False)
            if e is None:
                nuovo_evento.creato_da = request.user
            nuovo_evento.save()
            form.save_m2m()
            if altri:
                nuovo_evento.dipendenti.add(*altri)
            messages.success(request, "Evento salvato.")
            return redirect(f"{reverse('personale:calendario')}?mese={nuovo_evento.data:%Y-%m}")
    return _render(request, "personale/evento.html", {"form": form, "e": e})


@require_POST
@richiede_permesso(F.PERSONALE_GESTIRE)
def importa_lavoratori(request: HttpRequest) -> HttpResponse:
    """Tutti i lavoratori attivi con matricola diventano dipendenti (salta chi lo è già o ha una matricola doppia)."""
    creati, saltati = 0, []
    da_importare = Lavoratore.objects.filter(attivo=True, dipendente__isnull=True, committente__in=_ambito(request))
    for lav in da_importare.exclude(matricola=""):
        try:
            servizi.crea_dipendente(lav)
            creati += 1
        except servizi.OperazioneNonValida as exc:
            saltati.append(str(exc))
    messages.success(request, f"{creati} lavoratori sono ora dipendenti.")
    if saltati:
        messages.warning(request, " ".join(saltati[:10]))
    return redirect("personale:dipendenti")


# --------------------------------------------------------------------------------------------- richieste
COLONNE_RICHIESTE = {
    "creata": Colonna("creata_il", tipo="dataora"),
    "dipendente": Colonna(
        "dipendente__lavoratore__cognome",
        testo=["dipendente__lavoratore__nome", "dipendente__matricola"],
        ordine=["dipendente__lavoratore__cognome", "dipendente__lavoratore__nome"],
    ),
    "tipo": Colonna("tipo", scelte=TipoRichiesta.choices),
    "dal": Colonna("dal", tipo="data"),
    "stato": Colonna("stato", scelte=StatoRichiesta.choices),
}


@richiede_permesso(F.PERSONALE_RICHIESTE)
def richieste_vista(request: HttpRequest) -> HttpResponse:
    stato = request.GET.get("stato", StatoRichiesta.IN_ATTESA)
    qs = _perimetro(
        request, Richiesta.objects.select_related("dipendente__lavoratore", "causale", "decisa_da"), "dipendente__"
    )
    if stato:
        qs = qs.filter(stato=stato)
    rd = _reparto_dipendente(request, solo_attivi=False)
    if rd["filtrato"]:
        qs = qs.filter(dipendente__in=rd["mirati"])
    qs = colonne.applica(qs.order_by("-creata_il", "-pk"), request, COLONNE_RICHIESTE)
    pagina_ = Paginator(qs, 50).get_page(request.GET.get("pagina"))
    return _render(
        request,
        "personale/richieste.html",
        {
            "pagina": pagina_,
            "stato": stato,
            "stati": StatoRichiesta.choices,
            "rd": rd,
        },
    )


@richiede_permesso(F.PERSONALE_RICHIESTE)
@require_http_methods(["GET", "POST"])
def richiesta(request: HttpRequest, pk: int) -> HttpResponse:
    from metodo.timbrature import servizi as timbrature

    r = get_object_or_404(
        _perimetro(
            request, Richiesta.objects.select_related("dipendente__lavoratore", "causale", "decisa_da"), "dipendente__"
        ),
        pk=pk,
    )
    form = DecisioneForm(
        request.POST or None,
        initial={"causale": r.causale_id, "ore": f"{r.ore}".replace(".", ",") if r.ore else ""},
    )
    if request.method == "POST" and form.is_valid():
        try:
            if request.POST.get("azione") == "approva":
                richieste.approva(
                    r,
                    request.user,
                    causale=form.cleaned_data["causale"],
                    ore=form.cleaned_data["ore"],
                    risposta=form.cleaned_data["risposta"],
                )
                messages.success(request, "Richiesta approvata e registrata nel cartellino.")
            else:
                richieste.respingi(r, request.user, form.cleaned_data["risposta"])
                messages.success(request, "Richiesta respinta.")
        except servizi.OperazioneNonValida as exc:
            messages.error(request, str(exc))
        else:
            return redirect("personale:richieste")
    # Il cartellino dei giorni interessati (al massimo due settimane), per decidere con le timbrature sotto gli occhi.
    al = min(r.ultimo_giorno, r.dal + dt.timedelta(days=13), timezone.localdate())
    giornate = timbrature.cartellino(r.dal, al, r.dipendente.lavoratore_id, tutti_i_giorni=True) if r.dal <= al else []
    altre = (
        Richiesta.objects.filter(dipendente=r.dipendente)
        .exclude(pk=r.pk)
        .select_related("causale")
        .order_by("-creata_il")[:10]
    )
    return _render(
        request,
        "personale/richiesta.html",
        {
            "r": r,
            "form": form,
            "giornate": giornate,
            "altre": altre,
            "con_causale": r.tipo != TipoRichiesta.MANCATA,
            "url_cartellino": f"{reverse('timbrature:cartellino')}?lavoratore={r.dipendente.lavoratore_id}"
            f"&dal={r.dal:%Y-%m-%d}&al={r.ultimo_giorno:%Y-%m-%d}",
        },
    )


# --------------------------------------------------------------------------------------------- calendario ferie
CHIAVE_IMPORT = "personale_import_ferie"
MASSIMO_IMPORT = 2 * 1024 * 1024


def _richieste_periodo(dal: dt.date, al: dt.date, stati: list[str], dipendenti: Any):
    return (
        Richiesta.objects.filter(stato__in=stati, dal__lte=al, dipendente__in=dipendenti)
        .filter(Q(al__gte=dal) | Q(al=None, dal__gte=dal))
        .select_related("dipendente__lavoratore", "causale")
        .order_by("dal", "dipendente__lavoratore__cognome", "pk")
    )


def _cascata(request: HttpRequest, base: Any) -> dict[str, Any]:
    """Filtro per reparto su un elenco di dipendenti già limitato al cliente del selettore in alto.

    I reparti proposti sono quelli del cliente (anche senza dipendenti); un reparto che non c'entra viene ignorato."""
    from metodo.committenti import servizi as committenti
    from metodo.core.models import Reparto

    base = servizi.nel_perimetro(base, _ambito(request))
    # I reparti del cliente (configurati per lui o per tutti i clienti), anche se non hanno ancora dipendenti,
    # più quelli dove lavora già qualche dipendente dell'ambito.
    reparti = (
        Reparto.objects.filter(
            Q(attivo=True, committenti__in=_ambito(request))
            | Q(attivo=True, committenti=None)
            | Q(pk__in=base.values("lavoratore__reparto"))
        )
        .distinct()
        .order_by("nome")
    )
    reparto = request.GET.get("reparto", "")
    if not (reparto.isdigit() and reparti.filter(pk=int(reparto)).exists()):
        reparto = ""
    if reparto:
        base = base.filter(lavoratore__reparto_id=int(reparto))
    # La colonna «Committente» serve solo vedendo più clienti insieme («Tutti» nel selettore).
    piu_clienti = committenti.corrente(request) is None and committenti.accessibili(request.user).count() > 1
    return {"reparto": reparto, "reparti": reparti, "piu_clienti": piu_clienti, "qs": base}


def _reparto_dipendente(request: HttpRequest, solo_attivi: bool = True) -> dict[str, Any]:
    """Il filtro comune a tutte le sezioni: reparto → dipendente, nel cliente del selettore in alto.

    ``mirati`` sono i dipendenti scelti (tutti quelli dell'ambito se non si filtra); ``filtrato`` dice se è stato
    scelto un reparto o un dipendente. Il template è ``personale/_filtro_rd.html``."""
    base = Dipendente.objects.select_related("lavoratore")
    if solo_attivi:
        base = base.filter(attivo=True)
    c = _cascata(request, base)
    scelta = c.pop("qs").order_by("lavoratore__cognome", "lavoratore__nome", "pk")
    dipendente = request.GET.get("dipendente", "")
    if not (dipendente.isdigit() and scelta.filter(pk=int(dipendente)).exists()):
        dipendente = ""
    return {
        **c,
        "dipendente": dipendente,
        "scelta_dipendenti": scelta,
        "mirati": scelta.filter(pk=int(dipendente)) if dipendente else scelta,
        "filtrato": bool(c["reparto"] or dipendente),
    }


def _filtri_ferie(request: HttpRequest) -> dict[str, Any]:
    """Filtri del calendario ferie, a cascata: committente → reparto → dipendente."""
    stato = request.GET.get("stato", "")
    stati = {"attesa": [StatoRichiesta.IN_ATTESA], "approvate": [StatoRichiesta.APPROVATA]}.get(
        stato, [StatoRichiesta.IN_ATTESA, StatoRichiesta.APPROVATA]
    )
    rd = _reparto_dipendente(request)
    return {
        **rd,
        "stato": stato,
        "stati": stati,
        "solo_con": request.GET.get("solo_con") == "1",
        "dipendenti": rd["mirati"],
    }


@richiede_permesso(F.PERSONALE_RICHIESTE)
def calendario_ferie(request: HttpRequest) -> HttpResponse:
    """Tabellone del mese: una riga per dipendente, una colonna per giorno; richieste in attesa e approvate."""

    mese = _mese(request)
    fine = (mese + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    f = _filtri_ferie(request)
    elenco = list(_richieste_periodo(mese, fine, f["stati"], f["dipendenti"]))
    dipendenti = f["dipendenti"]
    con_richieste = {r.dipendente_id for r in elenco}
    if f["solo_con"]:
        dipendenti = dipendenti.filter(pk__in=con_richieste)
    giorni = [mese + dt.timedelta(days=i) for i in range((fine - mese).days + 1)]
    oggi = timezone.localdate()
    per_dip: dict[int, list[Richiesta]] = defaultdict(list)
    for r in elenco:
        per_dip[r.dipendente_id].append(r)
    righe = []
    for d in dipendenti.order_by("lavoratore__cognome", "lavoratore__nome", "pk"):
        celle = []
        for g in giorni:
            voci = [r for r in per_dip.get(d.pk, []) if r.dal <= g <= r.ultimo_giorno]
            if g.weekday() >= 5:
                voci = [r for r in voci if r.tipo not in (TipoRichiesta.FERIE, TipoRichiesta.ASSENZA)]
            celle.append({"giorno": g, "voci": voci, "festivo": g.weekday() >= 5, "oggi": g == oggi})
        assenze = sum(1 for c in celle if any(r.stato == StatoRichiesta.APPROVATA for r in c["voci"]))
        righe.append({"d": d, "celle": celle, "giorni_assenza": assenze})
    # Quanti assenti per giorno (approvate), per vedere a colpo d'occhio i giorni scoperti.
    assenti = [
        sum(1 for riga in righe if any(r.stato == "APP" for r in riga["celle"][i]["voci"])) for i in range(len(giorni))
    ]
    precedente = (mese - dt.timedelta(days=1)).replace(day=1)
    successivo = (mese + dt.timedelta(days=32)).replace(day=1)
    in_attesa = [r for r in elenco if r.in_attesa]
    return _render(
        request,
        "personale/calendario_ferie.html",
        {
            "giorni": [
                {"g": g, "festivo": g.weekday() >= 5, "oggi": g == oggi, "assenti": n}
                for g, n in zip(giorni, assenti, strict=True)
            ],
            "righe": righe,
            "in_attesa": in_attesa,
            "nome_mese": f"{MESI[mese.month]} {mese.year}",
            "mese": mese,
            "precedente": f"{precedente:%Y-%m}",
            "successivo": f"{successivo:%Y-%m}",
            "corrente": f"{oggi:%Y-%m}",
            "f": f,
            "legenda": [(v, TipoRichiesta(k).label) for k, v in SIGLA_RICHIESTA.items()],
        },
    )


@require_POST
@richiede_permesso(F.PERSONALE_RICHIESTE)
def richiesta_decidi(request: HttpRequest, pk: int) -> HttpResponse:
    """Approvazione rapida dal calendario (causale e ore richieste); per respingere serve la nota."""
    r = get_object_or_404(_perimetro(request, Richiesta.objects.all(), "dipendente__"), pk=pk)
    try:
        if request.POST.get("azione") == "approva":
            richieste.approva(r, request.user, risposta=request.POST.get("risposta", ""))
            messages.success(request, f"Approvata: {r.dipendente.lavoratore} · {r.get_tipo_display()} {r.periodo}.")
        else:
            richieste.respingi(r, request.user, request.POST.get("risposta", ""))
            messages.success(request, f"Respinta: {r.dipendente.lavoratore} · {r.get_tipo_display()} {r.periodo}.")
    except servizi.OperazioneNonValida as exc:
        messages.error(request, str(exc))
    indietro = request.POST.get("indietro", "")
    if indietro.startswith("/") and not indietro.startswith("//"):
        return redirect(indietro)
    return redirect("personale:calendario_ferie")


@richiede_permesso(F.PERSONALE_RICHIESTE)
def ferie_excel(request: HttpRequest) -> HttpResponse:
    from .ferie_excel import esporta, modello

    if request.GET.get("modello") == "1":
        contenuto, nome = modello(), "modello-ferie-permessi.xlsx"
    else:
        f = _filtri_ferie(request)
        dal = _data(request.GET.get("dal")) or _mese(request)
        al = _data(request.GET.get("al")) or ((dal + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1))
        al = min(max(al, dal), dal + dt.timedelta(days=400))
        elenco = list(_richieste_periodo(dal, al, f["stati"], f["dipendenti"]))
        dipendenti = list(f["dipendenti"])
        contenuto, nome = esporta(elenco, dal, al, dipendenti), f"ferie-permessi-{dal:%Y%m%d}-{al:%Y%m%d}.xlsx"
    r = HttpResponse(contenuto, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    r["Content-Disposition"] = f'attachment; filename="{nome}"'
    return r


@richiede_permesso(F.PERSONALE_RICHIESTE)
@require_http_methods(["GET", "POST"])
def ferie_importa(request: HttpRequest) -> HttpResponse:
    """Importazione da Excel in due passi: anteprima con gli errori riga per riga, poi conferma."""
    import base64

    from .ferie_excel import importa, leggi

    righe = []
    nome_file = ""
    if request.method == "POST":
        try:
            if request.POST.get("conferma") == "1":
                salvato = request.session.get(CHIAVE_IMPORT)
                if not salvato:
                    raise servizi.OperazioneNonValida("Anteprima scaduta: carica di nuovo il file.")
                righe = leggi(base64.b64decode(salvato["dati"]), _ambito(request))
                conti = importa(righe, request.user)
                request.session.pop(CHIAVE_IMPORT, None)
                messages.success(
                    request,
                    f"Importate {conti['create']} richieste ({conti['approvate']} approvate e registrate nel "
                    f"cartellino); saltate {conti['saltate']}, con errori {conti['errori']}.",
                )
                errate = [r for r in righe if r.errore]
                if not errate:
                    return redirect("personale:calendario_ferie")
                righe, nome_file = errate, salvato["nome"]
            else:
                f = request.FILES.get("file")
                if f is None:
                    raise servizi.OperazioneNonValida("Scegli il file Excel.")
                if f.size > MASSIMO_IMPORT:
                    raise servizi.OperazioneNonValida("File troppo grande (massimo 2 MB).")
                dati = f.read()
                righe = leggi(dati, _ambito(request))
                nome_file = f.name
                request.session[CHIAVE_IMPORT] = {"nome": f.name, "dati": base64.b64encode(dati).decode()}
        except servizi.OperazioneNonValida as exc:
            messages.error(request, str(exc))
    valide = [r for r in righe if r.ok and not r.avviso]
    return _render(
        request,
        "personale/ferie_importa.html",
        {"righe": righe, "valide": valide, "nome_file": nome_file, "confermato": request.POST.get("conferma") == "1"},
    )
