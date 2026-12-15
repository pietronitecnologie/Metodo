import datetime as dt

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, OuterRef, Subquery, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from metodo.committenti import servizi as committenti
from metodo.committenti.models import Committente
from metodo.core import colonne
from metodo.core.colonne import Colonna
from metodo.core.permessi import F, richiede_permesso
from metodo.ordini.models import StatoOrdine
from metodo.ordini.servizi import OperazioneNonConsentita

from . import bolle as bolle_servizi
from . import servizi
from .models import DDT, Consegna, ContatoreBolle, NumerazioneBolle, OrigineDDT, RigaConsegnata

COLONNE_CONSEGNE = {
    "numero": Colonna("id"),
    "cliente": Colonna("committente__nome"),
    "quando": Colonna("creata_il", tipo="dataora"),
    "chi": Colonna("creata_da__username", testo=["creata_da__first_name", "creata_da__last_name"]),
    "selezione": Colonna("selezione"),
    "righe": Colonna("n_righe", tipo="numero"),
    "file": Colonna("file_nome"),
}
COLONNE_DDT = {
    "ddt": Colonna("numero", testo=["anno"], ordine=["anno", "numero"]),
    "cliente": Colonna("committente__nome"),
    "data": Colonna("data", tipo="data"),
    "righe": Colonna("n_righe", tipo="numero"),
    "chi": Colonna("creato_da__username", testo=["creato_da__first_name", "creato_da__last_name"]),
    "file": Colonna("file_nome"),
}


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _download(nome: str, contenuto: bytes, tipo: str = "text/plain") -> HttpResponse:
    r = HttpResponse(bytes(contenuto), content_type=tipo)
    r["Content-Disposition"] = f'attachment; filename="{nome}"'
    return r


def _serie_scelte(request: HttpRequest) -> list[str]:
    return [s for s in request.GET.getlist("serie") if s.isdigit()][:10]


@require_GET
@richiede_permesso(F.CONSEGNA)
def pagina(request: HttpRequest) -> HttpResponse:
    serie = _serie_scelte(request)
    qs = committenti.filtra(servizi.ordini_da_consegnare(serie), request)
    # Le serie proposte sono quelle realmente presenti tra gli ordini da consegnare (in Metodo erano fisse).
    disponibili = sorted(
        {s[-2:] for s in committenti.filtra(servizi.ordini_da_consegnare(), request).values_list("serie", flat=True)}
    )
    ordini = []
    for o in qs:
        righe = servizi.righe_consegnabili(o)
        agg = righe.aggregate(n=Count("pk"), pezzi=Sum("qta"))
        ordini.append({"ordine": o, "n": agg["n"], "pezzi": agg["pezzi"] or 0})
    return render(
        request,
        "consegne/pagina.html",
        {
            "ordini": ordini,
            "serie": serie,
            "disponibili": disponibili,
            "totale_righe": sum(o["n"] for o in ordini),
        },
    )


@require_GET
@richiede_permesso(F.CONSEGNA)
def etichette(request: HttpRequest) -> HttpResponse:
    serie = _serie_scelte(request)
    qs = committenti.filtra(servizi.ordini_da_consegnare(serie), request)
    suffisso = "-".join(serie) or "Tutto"
    if request.GET.get("pulsanti"):
        qs = qs.filter(appendice__icontains="T")
        suffisso = f"T_{suffisso}"
    return _download(f"Etichette_{suffisso}.xlsx", servizi.etichette_xlsx(qs), XLSX)


@require_POST
@richiede_permesso(F.CONSEGNA)
def consegna(request: HttpRequest) -> HttpResponse:
    serie = [s for s in request.POST.getlist("serie") if s.isdigit()]
    ids = [int(i) for i in request.POST.getlist("ordine") if i.isdigit()]
    if not serie and not ids and request.POST.get("tutto") != "1":
        messages.error(request, "Selezione non valida.")
        return redirect("consegne:pagina")
    try:
        c = servizi.consegna(
            request.user,
            serie=serie,
            ordini_ids=ids,
            committenti=list(committenti.filtra(Committente.objects.all(), request, campo="pk")),
        )
    except OperazioneNonConsentita as exc:
        messages.error(request, str(exc))
        return redirect("consegne:pagina")
    messages.success(request, f"Consegna registrata: {c.righe.count()} righe. Scarica il file per il gestionale.")
    return redirect(c)


@require_POST
@richiede_permesso(F.CONSEGNA)
def rimuovi(request: HttpRequest, ordine_id: int) -> HttpResponse:
    from metodo.ordini import servizi as ordini

    try:
        ordini.cambia_stato(ordine_id, StatoOrdine.INSERITO, request.user)
    except OperazioneNonConsentita as exc:
        messages.error(request, str(exc))
    return redirect("consegne:pagina")


@richiede_permesso(F.CONSEGNA, F.DDT)
def storico(request: HttpRequest) -> HttpResponse:
    righe = Consegna.objects.filter(pk=OuterRef("pk")).annotate(n=Count("righe")).values("n")
    qs = committenti.filtra(
        Consegna.objects.select_related("creata_da", "committente")
        .defer("file_contenuto")
        .annotate(n_righe=Subquery(righe)),
        request,
    )
    qs = colonne.applica(qs.order_by("-creata_il", "-pk"), request, COLONNE_CONSEGNE)
    return render(request, "consegne/storico.html", {"pagina": Paginator(qs, 30).get_page(request.GET.get("pagina"))})


@richiede_permesso(F.CONSEGNA, F.DDT)
def dettaglio(request: HttpRequest, pk: int) -> HttpResponse:
    c = committenti.oggetto_o_404(request, Consegna.objects.defer("file_contenuto"), pk)
    righe = c.righe.select_related("riga__ordine", "ddt").order_by(
        "riga__ordine__serie", "riga__ordine__numero", "riga__n_riga"
    )
    return render(request, "consegne/dettaglio.html", {"consegna": c, "righe": righe})


@richiede_permesso(F.CONSEGNA, F.DDT)
def file_consegna(request: HttpRequest, pk: int) -> HttpResponse:
    c = committenti.oggetto_o_404(request, Consegna.objects.all(), pk)
    return _download(c.file_nome, c.file_contenuto)


# ----------------------------------------------------------------------------------------- DDT
@richiede_permesso(F.DDT)
def ddt(request: HttpRequest) -> HttpResponse:
    """Righe consegnate in attesa di DDT: si registra il numero del DDT emesso dal gestionale esterno e si invia
    il file tecnico."""
    oggi = dt.date.today()
    if request.method == "POST":
        try:
            data = dt.date.fromisoformat(request.POST.get("data_manuale", ""))
            ids = committenti.controlla_ids(
                request,
                RigaConsegnata.objects.all(),
                [int(i) for i in request.POST.getlist("riga") if i.isdigit()],
                "riga__ordine__committente",
            )
            d = servizi.registra_ddt(request.POST.get("numero", ""), data, ids, request.user)
        except ValueError:
            messages.error(request, "Data del DDT non valida.")
        except OperazioneNonConsentita as exc:
            messages.error(request, str(exc))
        else:
            if d.email:
                messages.success(request, f"{d} registrato: file tecnico in invio.")
            else:
                messages.warning(
                    request,
                    f"{d} registrato, ma il file tecnico NON è stato inviato: "
                    "imposta i destinatari nelle impostazioni del cliente (Clienti committenti).",
                )
            return redirect("consegne:ddt_storico")
    righe = committenti.filtra(servizi.righe_senza_ddt(), request, "riga__ordine__committente")
    return render(
        request,
        "consegne/ddt.html",
        {
            "righe": righe,
            "n_righe": len(righe),
            "data_manuale": request.POST.get("data_manuale", oggi.isoformat()),
            "numero": request.POST.get("numero", ""),
        },
    )


@richiede_permesso(F.DDT)
def ddt_storico(request: HttpRequest) -> HttpResponse:
    qs = (
        committenti.filtra(DDT.objects.select_related("creato_da", "email", "committente"), request)
        .defer("file_contenuto")
        .annotate(n_righe=Count("righe"))
        .order_by("-anno", "-data", "-id")
    )
    qs = colonne.applica(qs, request, COLONNE_DDT)
    return render(
        request, "consegne/ddt_storico.html", {"pagina": Paginator(qs, 30).get_page(request.GET.get("pagina"))}
    )


@richiede_permesso(F.DDT)
def ddt_file(request: HttpRequest, pk: int) -> HttpResponse:
    d = committenti.oggetto_o_404(request, DDT.objects.all(), pk)
    return _download(d.file_nome, d.file_contenuto)


@require_POST
@richiede_permesso(F.DDT_REINVIA)
def ddt_reinvia(request: HttpRequest, pk: int) -> HttpResponse:
    committenti.oggetto_o_404(request, DDT.objects.defer("file_contenuto"), pk)
    try:
        d = servizi.reinvia_file_tecnico(pk, request.user)
        messages.success(request, f"File tecnico del {d} rimesso in invio.")
    except OperazioneNonConsentita as exc:
        messages.error(request, str(exc))
    return redirect("consegne:ddt_storico")


# ----------------------------------------------------------------------------------------- bolle (emesse da Metodo)
def _cliente_scelto(request: HttpRequest, righe: list[RigaConsegnata]) -> Committente | None:
    """Il cliente della bolla: quello chiesto (se ha righe da mettere in bolla) o il primo con righe."""
    clienti = {rc.riga.ordine.committente_id: rc.riga.ordine.committente for rc in righe}
    v = request.GET.get("cliente") or request.POST.get("cliente") or ""
    if v.isdigit() and int(v) in clienti:
        return clienti[int(v)]
    return next(iter(sorted(clienti.values(), key=lambda c: c.nome)), None)


@richiede_permesso(F.DDT)
def bolle(request: HttpRequest) -> HttpResponse:
    """Emissione delle bolle: righe consegnate e non ancora in un DDT, un cliente per volta."""
    tutte = list(
        committenti.filtra(servizi.righe_senza_ddt(), request, "riga__ordine__committente").select_related(
            "riga__ordine__committente"
        )
    )
    cliente = _cliente_scelto(request, tutte)
    if request.method == "POST" and cliente is not None:
        try:
            data = dt.date.fromisoformat(request.POST.get("data", ""))
            ids = committenti.controlla_ids(
                request,
                RigaConsegnata.objects.all(),
                [int(i) for i in request.POST.getlist("riga") if i.isdigit()],
                "riga__ordine__committente",
            )
            numerazione = request.POST.get("numerazione", "")
            d = bolle_servizi.emetti(
                request.user,
                ids,
                int(numerazione) if numerazione.isdigit() else 0,
                data,
                {
                    c: request.POST.get(c, "")
                    for c in (*bolle_servizi.CAMPI_TRASPORTO, "colli", "peso", "note", "inizio_trasporto")
                },
            )
        except ValueError:
            messages.error(request, "Data della bolla non valida.")
        except OperazioneNonConsentita as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Bolla {d.numero} del {d.data:%d/%m/%Y} emessa.")
            return redirect("consegne:bolla", pk=d.pk)
    righe = [rc for rc in tutte if cliente and rc.riga.ordine.committente_id == cliente.pk]
    clienti: dict[int, tuple[Committente, int]] = {}
    for rc in tutte:
        c = rc.riga.ordine.committente
        clienti[c.pk] = (c, clienti.get(c.pk, (c, 0))[1] + 1)
    numerazioni = list(bolle_servizi.numerazioni_per(cliente.pk)) if cliente else []
    oggi = dt.date.today()
    for n in numerazioni:
        n.prossimo = bolle_servizi.prossimo_numero(n, oggi.year)
    predefinita = bolle_servizi.predefinita_per(cliente.pk) if cliente else None
    proposti = bolle_servizi.dati_trasporto_proposti(cliente.pk) if cliente else {}
    return render(
        request,
        "consegne/bolle.html",
        {
            "righe": righe,
            "cliente": cliente,
            "clienti": sorted(clienti.values(), key=lambda x: x[0].nome),
            "numerazioni": numerazioni,
            "predefinita": predefinita,
            "mittente": bolle_servizi.mittente(),
            "mancanze": bolle_servizi.mancanze(cliente) if cliente else [],
            "valori": {**proposti, "data": oggi.isoformat(), **{k: v for k, v in request.POST.items() if v}},
            "emesse": committenti.filtra(
                DDT.objects.filter(origine=OrigineDDT.INTERNO).select_related("committente", "creato_da"), request
            )
            .defer("file_contenuto")
            .order_by("-creato_il")[:30],
            "causali": bolle_servizi.CAUSALI,
            "porti": bolle_servizi.PORTI,
            "a_cura": bolle_servizi.A_CURA,
        },
    )


@richiede_permesso(F.DDT)
def bolla(request: HttpRequest, pk: int) -> HttpResponse:
    """Bolla emessa da Metodo, pronta da stampare (A4)."""
    d = committenti.oggetto_o_404(request, DDT.objects.defer("file_contenuto").filter(origine=OrigineDDT.INTERNO), pk)
    from metodo.configurazione import servizi as config

    return render(
        request,
        "consegne/bolla_stampa.html",
        {"d": d, "righe": d.righe_bolla, "nome_azienda": config.leggi("azienda.nome_fornitore") or ""},
    )


@require_POST
@richiede_permesso(F.DDT)
def bolla_annulla(request: HttpRequest, pk: int) -> HttpResponse:
    committenti.oggetto_o_404(request, DDT.objects.defer("file_contenuto"), pk)
    try:
        d = bolle_servizi.annulla(request.user, pk, request.POST.get("motivo", ""))
        messages.success(request, f"Bolla {d.numero} annullata: le sue righe tornano da mettere in bolla.")
    except OperazioneNonConsentita as exc:
        messages.error(request, str(exc))
    return redirect("consegne:bolle")


@richiede_permesso(F.DDT_NUMERAZIONI)
def numerazioni_bolle(request: HttpRequest) -> HttpResponse:
    anno = dt.date.today().year
    if request.method == "POST":
        p = request.POST
        try:
            if p.get("azione") == "ultimo":
                n = NumerazioneBolle.objects.get(pk=int(p["numerazione"]))
                c = bolle_servizi.imposta_ultimo(request.user, n.pk, int(p["anno"]), int(p["ultimo"]))
                messages.success(
                    request, f"{n}: la prossima bolla del {c.anno} sarà la {n.numero(c.ultimo + 1, c.anno)}."
                )
            else:
                pk = int(p["numerazione"]) if p.get("numerazione", "").isdigit() else None
                n = bolle_servizi.salva_numerazione(
                    request.user,
                    pk,
                    {**p.dict(), "attiva": "attiva" in p or not pk, "predefinita": "predefinita" in p},
                )
                messages.success(request, f"Numerazione «{n}» salvata.")
        except (KeyError, ValueError, NumerazioneBolle.DoesNotExist):
            messages.error(request, "Valori non validi.")
        except OperazioneNonConsentita as exc:
            messages.error(request, str(exc))
        return redirect("consegne:numerazioni_bolle")
    numerazioni = list(NumerazioneBolle.objects.select_related("committente"))
    ultimi = {(c.numerazione_id, c.anno): c.ultimo for c in ContatoreBolle.objects.filter(anno__in=[anno, anno + 1])}
    for n in numerazioni:
        n.ultimo = ultimi.get((n.pk, anno), 0)
        n.prossimo = n.numero(n.ultimo + 1, anno)
        n.emesse = n.bolle.filter(anno=anno).count()
    return render(
        request,
        "consegne/numerazioni_bolle.html",
        {"numerazioni": numerazioni, "anno": anno, "clienti": Committente.objects.filter(attivo=True)},
    )
