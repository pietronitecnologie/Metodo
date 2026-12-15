import datetime as dt

from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from metodo.anagrafica.models import Articolo
from metodo.committenti import servizi as committenti
from metodo.core import colonne
from metodo.core.colonne import Colonna
from metodo.core.permessi import F, richiede_permesso

from . import manuale, posta, servizi
from .models import FileImportato, ProblemaImportazione, StatoCasella


def _colonne_file():  # type: ignore[no-untyped-def]
    from .models import OrigineFile, StatoFile

    return {
        "quando": Colonna("creato_il", tipo="dataora"),
        "cliente": Colonna("committente__nome"),
        "file": Colonna("nome"),
        "origine": Colonna("origine", scelte=OrigineFile.choices),
        "esito": Colonna("stato", scelte=StatoFile.choices),
        "nuovi": Colonna("ordini_creati", tipo="numero"),
        "aggiornati": Colonna("ordini_aggiornati", tipo="numero"),
        "scartati": Colonna("ordini_scartati", tipo="numero"),
    }


def _colonne_problemi():  # type: ignore[no-untyped-def]
    from .models import Livello

    return {
        "quando": Colonna("creato_il", tipo="dataora"),
        "livello": Colonna("livello", scelte=Livello.choices),
        "problema": Colonna("messaggio"),
        "file": Colonna("file__nome"),
    }


MAX_FILE_CARICATI = 20


class CaricamentoForm(forms.Form):
    def clean(self):  # type: ignore[no-untyped-def]
        files = self.files.getlist("file")
        if not files:
            raise forms.ValidationError("Seleziona almeno un file .txt.")
        if len(files) > MAX_FILE_CARICATI:
            raise forms.ValidationError(f"Massimo {MAX_FILE_CARICATI} file per volta.")
        for f in files:
            if not f.name.lower().endswith(".txt"):
                raise forms.ValidationError(f"{f.name}: sono ammessi solo file .txt.")
            if f.size > 5 * 1024 * 1024:
                raise forms.ValidationError(f"{f.name}: file troppo grande.")
        return {"file": files}


def _contesto_pagina(request: HttpRequest) -> dict:
    scelta = committenti.accessibili(request.user)
    file = committenti.filtra(
        FileImportato.objects.select_related("messaggio", "caricato_da", "committente"), request
    ).defer("contenuto")
    pagina_file = Paginator(colonne.applica(file, request, _colonne_file()), 30)
    return {
        "form": CaricamentoForm(),
        "risultati": [],
        "pagina": pagina_file.get_page(request.GET.get("pagina")),
        "problemi_aperti": committenti.filtra(
            ProblemaImportazione.objects.filter(gestito=False), request, "file__committente"
        ).count(),
        "committenti_caricamento": scelta if scelta.count() > 1 else None,
        "committente_corrente": committenti.corrente(request),
        "caselle": StatoCasella.objects.all(),
        "casella_configurata": posta.casella_configurata(),
        "scheda": "manuale" if request.GET.get("scheda") == "manuale" else "file",
        # ordine manuale
        "v": {"serie": "", "anno": timezone.localdate().year},
        "righe_manuali": [{}],
        "scadenza_predefinita": "",
        "codici_articoli": Articolo.objects.order_by("codice").values_list("codice", flat=True).distinct()[:5000],
    }


@richiede_permesso(F.IMPORTAZIONE, F.ORDINE_MANUALE)
def pagina(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        if not request.user.has_perm(f"core.{F.IMPORTAZIONE}"):
            return redirect("importazione:pagina")
        # Il caricamento passa sempre dall'anteprima: niente si salva senza conferma.
        from metodo.utilita.views import importa_ordini

        return importa_ordini(request)
    contesto = _contesto_pagina(request)
    if not request.user.has_perm(f"core.{F.IMPORTAZIONE}"):
        contesto["scheda"] = "manuale"
    return render(request, "importazione/pagina.html", contesto)


def _data_o_none(testo: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(testo.strip()) if testo and testo.strip() else None
    except ValueError:
        return None


@require_POST
@richiede_permesso(F.ORDINE_MANUALE)
def ordine_manuale(request: HttpRequest) -> HttpResponse:
    p = request.POST
    scadenza_ordine = _data_o_none(p.get("scadenza_ordine", ""))
    colonne = [p.getlist(c) for c in ("articolo", "variante", "qta", "prezzo", "scadenza")]
    righe = [
        manuale.RigaManuale(a, v, q, pr, _data_o_none(s) or scadenza_ordine)
        for a, v, q, pr, s in zip(*colonne, strict=False)
    ]
    scelta = committenti.accessibili(request.user)
    valore = p.get("committente", "")
    committente = scelta.filter(pk=int(valore)).first() if valore.isdigit() else committenti.corrente(request)
    try:
        if committente is None:
            raise manuale.OrdineManualeNonValido("Scegli il cliente committente dell'ordine.")
        ordine, _file = manuale.crea_ordine(
            request.user,
            committente,
            serie=p.get("serie", ""),
            numero=p.get("numero", ""),
            appendice=p.get("appendice", ""),
            anno=p.get("anno", ""),
            cliente=p.get("cliente", ""),
            righe=righe,
        )
    except manuale.OrdineManualeNonValido as e:
        messages.error(request, str(e))
        contesto = _contesto_pagina(request)
        contesto.update(
            scheda="manuale",
            v=p,
            scadenza_predefinita=p.get("scadenza_ordine", ""),
            righe_manuali=[
                {"articolo": a, "variante": v, "qta": q, "prezzo": pr, "scadenza": s}
                for a, v, q, pr, s in zip(*colonne, strict=False)
            ]
            or [{}],
        )
        return render(request, "importazione/pagina.html", contesto, status=400)
    messages.success(request, f"Ordine {ordine} creato a mano.")
    return redirect("ordini:dettaglio", ordine.pk)


@richiede_permesso(F.IMPORTAZIONE, F.UTILITA_ERRORI_IMPORTAZIONE)
def dettaglio_file(request: HttpRequest, pk: int) -> HttpResponse:
    file = committenti.oggetto_o_404(request, FileImportato.objects.defer("contenuto"), pk)
    return render(
        request,
        "importazione/dettaglio_file.html",
        {
            "file": file,
            "problemi": file.problemi.select_related("ordine", "gestito_da"),
        },
    )


@richiede_permesso(F.IMPORTAZIONE, F.UTILITA_ERRORI_IMPORTAZIONE)
def scarica_file(request: HttpRequest, pk: int) -> HttpResponse:
    file = committenti.oggetto_o_404(request, FileImportato.objects.all(), pk)
    risposta = HttpResponse(bytes(file.contenuto), content_type="text/plain; charset=latin-1")
    nome = file.nome.replace("/", "_").replace('"', "")
    risposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    return risposta


@require_POST
@richiede_permesso(F.IMPORTAZIONE_AVANZATA)
def rielabora(request: HttpRequest, pk: int) -> HttpResponse:
    file = committenti.oggetto_o_404(request, FileImportato.objects.all(), pk)
    file = servizi.importa(file, forza=True)
    messages.success(request, f"File rielaborato: {file.get_stato_display()}.")
    return redirect("importazione:dettaglio_file", pk=pk)


@richiede_permesso(F.IMPORTAZIONE, F.UTILITA_ERRORI_IMPORTAZIONE)
def problemi(request: HttpRequest) -> HttpResponse:
    qs = committenti.filtra(
        ProblemaImportazione.objects.select_related("file", "ordine").filter(gestito=request.GET.get("gestiti") == "1"),
        request,
        "file__committente",
    )
    return render(
        request,
        "importazione/problemi.html",
        {
            "pagina": Paginator(colonne.applica(qs, request, _colonne_problemi()), 50).get_page(
                request.GET.get("pagina")
            ),
            "gestiti": request.GET.get("gestiti") == "1",
        },
    )


@require_POST
@richiede_permesso(F.IMPORTAZIONE, F.UTILITA_ERRORI_IMPORTAZIONE)
def segna_gestito(request: HttpRequest, pk: int) -> HttpResponse:
    committenti.filtra(ProblemaImportazione.objects.filter(pk=pk, gestito=False), request, "file__committente").update(
        gestito=True, gestito_da=request.user, gestito_il=timezone.now()
    )
    torna = request.POST.get("torna", "")
    if url_has_allowed_host_and_scheme(torna, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(torna)
    return redirect("importazione:problemi")


@require_POST
@richiede_permesso(F.IMPORTAZIONE_AVANZATA)
def leggi_casella_ora(request: HttpRequest) -> HttpResponse:
    from .tasks import leggi_casella_ordini

    leggi_casella_ordini.delay()
    messages.info(request, "Lettura della casella avviata: i risultati compariranno qui tra poco.")
    return redirect("importazione:pagina")
