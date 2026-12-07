import datetime as dt
from typing import Any

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from metodo.committenti import servizi as committenti
from metodo.core.esporta import Ore, hhmm, xlsx
from metodo.core.models import Reparto
from metodo.core.permessi import F, ha_permesso, richiede_permesso
from metodo.ordini.servizi import OperazioneNonConsentita

from . import servizi
from .models import (
    Causale,
    Giustificativo,
    Identificativo,
    Lavoratore,
    ModalitaPostazione,
    Postazione,
    Timbratura,
    TipoIdentificativo,
    TipoTimbratura,
)


def _data(v: str | None, predefinita: dt.date) -> dt.date:
    try:
        return dt.date.fromisoformat(v) if v else predefinita
    except ValueError:
        return predefinita


# ------------------------------------------------------------------------------- Metodo v3: committenti
def _ids(request: HttpRequest) -> list[int]:
    """Committenti di cui mostrare lavoratori, postazioni e timbrature (selettore in alto)."""
    return committenti.ids(request)


def _aree(request: HttpRequest):
    """Aree (reparti) del committente scelto; con «Tutti i clienti» tutte quelle attive."""
    c = committenti.corrente(request)
    return servizi.reparti_del(c.pk if c else None)


def _lavoratore(request: HttpRequest, pk: Any) -> Lavoratore:
    """Il lavoratore, solo se è di un committente che l'utente può vedere (altrimenti errore)."""
    lav = Lavoratore.objects.filter(pk=pk, committente__in=committenti.accessibili(request.user)).first()
    if lav is None:
        raise OperazioneNonConsentita("Lavoratore non disponibile.")
    return lav


def _timbratura(request: HttpRequest, pk: Any) -> Timbratura:
    t = Timbratura.objects.filter(pk=pk, lavoratore__committente__in=committenti.accessibili(request.user)).first()
    if t is None:
        raise OperazioneNonConsentita("Timbratura non disponibile.")
    return t


def _committente_scelto(request: HttpRequest) -> int | None:
    """Committente per un lavoratore o una postazione nuovi: quello del modulo (se visibile) o quello corrente."""
    v = request.POST.get("committente", "")
    if v.isdigit():
        if not committenti.puo_vedere(request, int(v)):
            raise OperazioneNonConsentita("Cliente committente non disponibile.")
        return int(v)
    c = committenti.corrente(request)
    return c.pk if c else None


# ------------------------------------------------------------------------------- postazione (senza login)
def _minuscola(testo: str) -> str:
    """«Inizio lavoro – Pulsanti» → «inizio lavoro – Pulsanti» (solo la prima lettera)."""
    return testo[:1].lower() + testo[1:]


def _postazione(token: str) -> Postazione:
    p = servizi.postazione_da_token(token)
    if p is None:
        raise Http404
    return p


@require_GET
def postazione(request: HttpRequest, token: str) -> HttpResponse:
    """Pagina della postazione: va aperta dal client desktop (modalità chiosco) del PC della postazione."""
    p = _postazione(token)
    from django.conf import settings

    r = render(
        request,
        "timbrature/postazione.html",
        {"p": p, "fuso": settings.TIME_ZONE, "adesso_ms": int(timezone.now().timestamp() * 1000)},
    )
    r["Cache-Control"] = "no-store"
    r["X-Robots-Tag"] = "noindex"
    # Aprire il link associa questo PC alla postazione: da qui in poi si può usare tutto Metodo v2
    # (con il proprio utente) e tornare alla timbratura da Timbrature → Timbra.
    servizi.associa_pc(r, request, p)
    return r


@require_GET
@login_required
def timbra_qui(request: HttpRequest) -> HttpResponse:
    """Voce di menu «Timbra»: apre la timbratura della postazione a cui è associato questo PC."""
    p = servizi.postazione_del_pc(request)
    if p is None:
        messages.warning(
            request,
            "Questo PC non è associato a nessuna postazione di timbratura "
            "(Timbrature → Postazioni → Associa questo PC).",
        )
        return redirect("home")
    return redirect("timbrature:postazione", token=p.token)


@require_POST
def postazione_identifica(request: HttpRequest, token: str) -> JsonResponse:
    p = _postazione(token)
    try:
        return JsonResponse({"ok": True, **servizi.identifica(p, request.POST.get("codice", ""))})
    except OperazioneNonConsentita as exc:
        return JsonResponse({"ok": False, "errore": str(exc)}, status=400)


@require_POST
def postazione_timbra(request: HttpRequest, token: str) -> JsonResponse:
    p = _postazione(token)
    try:
        t = servizi.timbra(p, request.POST.get("codice", ""), request.POST.get("tipo", ""))
    except OperazioneNonConsentita as exc:
        return JsonResponse({"ok": False, "errore": str(exc)}, status=400)
    return JsonResponse({"ok": True, "messaggio": servizi.messaggio_timbratura(t)})


@require_POST
def postazione_rapida(request: HttpRequest, token: str) -> JsonResponse:
    """Postazione rapida: un solo POST riconosce il codice e registra la timbratura."""
    p = _postazione(token)
    try:
        return JsonResponse({"ok": True, **servizi.timbra_rapida(p, request.POST.get("codice", ""))})
    except OperazioneNonConsentita as exc:
        return JsonResponse({"ok": False, "errore": str(exc)}, status=400)


@require_GET
def postazione_offline(request: HttpRequest, token: str) -> JsonResponse:
    """Dati per timbrare senza rete (client della postazione, modalità locale): impronte dei codici, mai i codici."""
    r = JsonResponse(servizi.dati_offline(_postazione(token)))
    r["Cache-Control"] = "no-store"
    return r


MASSIMO_EVENTI_OFFLINE = 5000


@require_POST
def postazione_sincronizza(request: HttpRequest, token: str) -> JsonResponse:
    """Letture fatte dal client senza rete: si registrano al momento in cui sono avvenute."""
    import json

    p = _postazione(token)
    try:
        eventi = json.loads(request.body or b"{}").get("eventi", [])
    except (ValueError, AttributeError):
        return JsonResponse({"ok": False, "errore": "Dati non validi."}, status=400)
    if not isinstance(eventi, list) or not all(isinstance(e, dict) for e in eventi):
        return JsonResponse({"ok": False, "errore": "Dati non validi."}, status=400)
    return JsonResponse({"ok": True, "esiti": servizi.sincronizza_offline(p, eventi[:MASSIMO_EVENTI_OFFLINE])})


# ------------------------------------------------------------------------------------------- presenze
@require_GET
@richiede_permesso(F.TIMBRATURE_VEDERE)
def presenze(request: HttpRequest) -> HttpResponse:
    oggi = timezone.localdate()
    dal = _data(request.GET.get("dal"), oggi)
    al = max(_data(request.GET.get("al"), dal), dal)
    if (al - dal).days > 92:
        al = dal + dt.timedelta(days=92)
    righe, reparti = servizi.presenze(dal, al, committenti=_ids(request))
    if request.GET.get("formato") == "xlsx":
        from metodo.report.views import _xlsx

        out = [
            [
                r.lavoratore.matricola,
                str(r.lavoratore),
                Ore(r.lavorato),
                Ore(r.mensa_pausa),
                Ore(r.non_assegnato),
                *[Ore(r.per_reparto.get(rep.pk)) for rep in reparti],
                "; ".join(r.anomalie),
            ]
            for r in righe
        ]
        return _xlsx(
            f"Presenze_{dal}_{al}.xlsx",
            [
                "Matricola",
                "Lavoratore",
                "Ore lavorate",
                "Mensa e pause",
                "Non assegnate",
                *[rep.nome for rep in reparti],
                "Anomalie",
            ],
            out,
        )
    return render(
        request,
        "timbrature/presenze.html",
        {
            "righe": righe,
            "reparti": reparti,
            "dal": dal,
            "al": al,
            "un_giorno": dal == al,
            "oggi": dal <= oggi <= al,
            "presenti": sum(1 for r in righe if r.in_corso),
        },
    )


# ---------------------------------------------------------------------------------------- in impianto
@richiede_permesso(F.TIMBRATURE_VEDERE)
def in_impianto(request: HttpRequest) -> HttpResponse:
    """Chi è in impianto adesso e in quale area (reparto), in una tavola per cliente; chi gestisce le timbrature
    sposta i lavoratori trascinandoli fra le aree (o con l'elenco a selezione multipla)."""
    vuole_json = "application/json" in request.headers.get("Accept", "")
    if request.method == "POST":
        p = request.POST
        if not ha_permesso(request.user, F.TIMBRATURE_GESTIRE):
            if vuole_json:
                return JsonResponse(
                    {"ok": False, "messaggio": "Non hai il permesso di spostare i lavoratori."}, status=403
                )
            messages.error(request, "Non hai il permesso di spostare i lavoratori.")
            return redirect("timbrature:in_impianto")
        ids = [int(x) for x in p.getlist("lavoratore") if x.isdigit()]
        dove = p.get("reparto", "")
        if dove == "uscita":
            try:
                committenti.controlla_ids(request, Lavoratore.objects.all(), ids)
                ora = _ora(p.get("ora"))
                momento = timezone.make_aware(dt.datetime.combine(timezone.localdate(), ora)) if ora else None
                n = servizi.fai_uscire(request.user, ids, momento)
            except ValueError:
                messages.error(request, "Ora non valida.")
                return redirect("timbrature:in_impianto")
            except OperazioneNonConsentita as exc:
                if vuole_json:
                    return JsonResponse({"ok": False, "messaggio": str(exc)}, status=400)
                messages.error(request, str(exc))
                return redirect("timbrature:in_impianto")
            uno = n == 1
            testo = f"{n} lavorator{'e' if uno else 'i'} uscit{'o' if uno else 'i'}." if n else "Nessuno da far uscire."
            if vuole_json:
                return JsonResponse({"ok": True, "spostati": n, "uscita": True, "messaggio": testo})
            (messages.success if n else messages.info)(request, testo)
            return redirect("timbrature:in_impianto")
        try:
            committenti.controlla_ids(request, Lavoratore.objects.all(), ids)
            n = servizi.assegna_area(request.user, ids, int(dove) if dove.isdigit() else None)
        except OperazioneNonConsentita as exc:
            if vuole_json:
                return JsonResponse({"ok": False, "messaggio": str(exc)}, status=400)
            messages.error(request, str(exc))
        else:
            dest = Reparto.objects.filter(pk=dove).first() if dove.isdigit() else None
            o = "o" if n == 1 else "i"
            cosa = f"assegnat{o} a {dest.nome}" if dest else f"tolt{o} dal reparto"
            testo = f"{n} lavorator{'e' if n == 1 else 'i'} {cosa}." if n else "Nessuna modifica: era già lì."
            if vuole_json:
                return JsonResponse({"ok": True, "spostati": n, "messaggio": testo})
            if n:
                messages.success(request, testo)
            else:
                messages.info(request, "Nessuna modifica: i lavoratori scelti erano già lì o non sono più in impianto.")
        return redirect("timbrature:in_impianto")
    presenti = servizi.presenti_ora(committenti=_ids(request))
    if request.GET.get("formato") == "xlsx":
        return xlsx(
            f"InImpianto_{timezone.localtime():%Y%m%d_%H%M}.xlsx",
            ["Matricola", "Lavoratore", "Cliente", "Area adesso", "In turno dalle", "Reparto abituale"],
            [
                [
                    x.lavoratore.matricola,
                    f"{x.lavoratore.cognome} {x.lavoratore.nome}",
                    x.lavoratore.committente.nome,
                    x.descrizione or "senza area",
                    x.stato.dal,
                    x.lavoratore.reparto.nome if x.lavoratore.reparto else "",
                ]
                for x in presenti
            ],
        )
    reparti = list(_aree(request).filter(area_impianto=True))
    conteggio = {r.pk: 0 for r in reparti}
    senza = 0
    for x in presenti:
        if x.stato.reparto_id in conteggio and not (x.stato.in_mensa or x.stato.in_pausa):
            conteggio[x.stato.reparto_id] += 1
        elif not (x.stato.in_mensa or x.stato.in_pausa or x.stato.reparto_id):
            senza += 1
    return render(
        request,
        "timbrature/in_impianto.html",
        {
            "presenti": presenti,
            "reparti": reparti,
            "riepilogo": [(r, conteggio[r.pk]) for r in reparti],
            "senza_area": senza,
            "tavole": _tavole(request, presenti),
            "puo_gestire": ha_permesso(request.user, F.TIMBRATURE_GESTIRE),
        },
    )


def _tavole(request: HttpRequest, presenti: list[Any]) -> list[dict[str, Any]]:
    """Una tavola per cliente: «Senza area», le sue aree (reparti) e «Mensa e pausa», con i suoi presenti."""
    c = committenti.corrente(request)
    clienti = [c] if c is not None else list(committenti.accessibili(request.user))
    tavole = []
    for cliente in clienti:
        # Solo i reparti segnati come area di «In impianto ora»; un reparto non segnato compare solo se qualcuno
        # risulta lì adesso (per non perderlo di vista).
        aree = list(servizi.reparti_del(cliente.pk).filter(area_impianto=True))
        suoi = [x for x in presenti if x.lavoratore.committente_id == cliente.pk]
        # Un'area dove qualcuno risulta ma che non è (più) del cliente: compare lo stesso, per non perderlo.
        altre = {x.stato.reparto_id for x in suoi if x.stato.reparto_id} - {r.pk for r in aree}
        aree += list(Reparto.objects.filter(pk__in=altre).order_by("nome"))
        colonne = [{"chiave": "nessuno", "titolo": "Senza area", "reparto": None, "presenti": []}]
        colonne += [{"chiave": str(r.pk), "titolo": r.nome, "reparto": r, "presenti": []} for r in aree]
        pausa = {"chiave": "pausa", "titolo": "Mensa e pausa", "reparto": None, "presenti": [], "fissa": True}
        # Trascinandoci un lavoratore si registra la sua uscita (chi ha dimenticato di timbrare).
        uscita = {"chiave": "uscita", "titolo": "Fai uscire", "reparto": None, "presenti": [], "uscita": True}
        per_chiave = {col["chiave"]: col for col in colonne}
        for x in suoi:
            if x.stato.in_mensa or x.stato.in_pausa:
                pausa["presenti"].append(x)
            else:
                per_chiave[str(x.stato.reparto_id) if x.stato.reparto_id else "nessuno"]["presenti"].append(x)
        tavole.append({"cliente": cliente, "colonne": [*colonne, pausa, uscita], "n": len(suoi)})
    return tavole


# ----------------------------------------------------------------------------------------- timbrature
@richiede_permesso(F.TIMBRATURE_VEDERE)
def timbrature(request: HttpRequest) -> HttpResponse:
    oggi = timezone.localdate()
    if request.method == "POST":
        p = request.POST
        try:
            if p.get("azione") == "annulla":
                servizi.annulla(request.user, _timbratura(request, int(p["timbratura"])).pk, p.get("motivo", ""))
                messages.success(request, "Timbratura annullata.")
            else:
                momento = timezone.make_aware(dt.datetime.fromisoformat(p.get("momento", "")))
                servizi.timbratura_manuale(
                    request.user,
                    _lavoratore(request, int(p["lavoratore"])).pk,
                    p.get("tipo", ""),
                    momento,
                    int(p["reparto"]) if p.get("reparto", "").isdigit() else None,
                    p.get("nota", ""),
                )
                messages.success(request, "Timbratura aggiunta.")
        except (KeyError, ValueError):
            messages.error(request, "Valori non validi.")
        except OperazioneNonConsentita as exc:
            messages.error(request, str(exc))
        return redirect(request.get_full_path())
    dal = _data(request.GET.get("dal"), oggi)
    al = max(_data(request.GET.get("al"), dal), dal)
    qs = Timbratura.objects.select_related("lavoratore__committente", "postazione", "reparto", "creata_da").filter(
        momento__date__gte=dal, momento__date__lte=al, lavoratore__committente__in=_ids(request)
    )
    lav = request.GET.get("lavoratore", "")
    if lav.isdigit():
        qs = qs.filter(lavoratore_id=int(lav))
    if request.GET.get("formato") == "xlsx":
        return xlsx(
            f"Timbrature_{dal}_{al}.xlsx",
            [
                "Data e ora",
                "Matricola",
                "Lavoratore",
                "Cliente",
                "Timbratura",
                "Reparto",
                "Postazione",
                "Origine",
                "Inserita da",
                "Nota",
                "Annullata il",
                "Motivo annullamento",
            ],
            [
                [
                    t.momento,
                    t.lavoratore.matricola,
                    f"{t.lavoratore.cognome} {t.lavoratore.nome}",
                    t.lavoratore.committente.nome,
                    servizi.etichetta_timbratura(t),
                    t.reparto.nome if t.reparto else "",
                    t.postazione.nome if t.postazione else "",
                    t.get_origine_display(),
                    str(t.creata_da or ""),
                    t.nota,
                    t.annullata_il,
                    t.motivo_annullamento,
                ]
                for t in qs.order_by("momento", "id")
            ],
        )
    return render(
        request,
        "timbrature/timbrature.html",
        {
            "timbrature": qs.order_by("-momento")[:1000],
            "dal": dal,
            "al": al,
            "lavoratore": lav,
            "lavoratori": Lavoratore.objects.filter(attivo=True, committente__in=_ids(request)),
            "reparti": _aree(request),
            "tipi": TipoTimbratura.choices,
            "puo_gestire": ha_permesso(request.user, F.TIMBRATURE_GESTIRE),
            "adesso": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
        },
    )


# ----------------------------------------------------------------------------------------- lavoratori
@require_GET
@richiede_permesso(F.TIMBRATURE_VEDERE)
def lavoratori(request: HttpRequest) -> HttpResponse:
    qs = Lavoratore.objects.select_related("reparto", "committente").filter(committente__in=_ids(request))
    if request.GET.get("tutti") != "1":
        qs = qs.filter(attivo=True)
    puo_gestire = ha_permesso(request.user, F.TIMBRATURE_GESTIRE)
    if request.GET.get("formato") == "xlsx":
        return xlsx(
            "Lavoratori.xlsx",
            ["Matricola", "Cognome", "Nome", "Cliente", "Reparto abituale", "Ore giornaliere", "Stato", "Note"],
            [
                [
                    x.matricola,
                    x.cognome,
                    x.nome,
                    x.committente.nome,
                    x.reparto.nome if x.reparto else "",
                    Ore(x.ore_giornaliere),
                    "attivo" if x.attivo else "non attivo",
                    x.note,
                ]
                for x in qs
            ],
        )
    lista = list(qs)
    for lav in lista:  # il codice in chiaro lo vede solo chi gestisce i lavoratori
        lav.codice_chiaro = servizi.codice_in_chiaro(lav) if puo_gestire else None
    r = render(
        request,
        "timbrature/lavoratori.html",
        {
            "lavoratori": lista,
            "tutti": request.GET.get("tutti") == "1",
            "puo_gestire": puo_gestire,
        },
    )
    r["Cache-Control"] = "no-store"  # i codici non restano nella cache del browser
    return r


@richiede_permesso(F.TIMBRATURE_GESTIRE)
def lavoratore(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    lav = committenti.oggetto_o_404(request, Lavoratore.objects.all(), pk) if pk else None
    codice_mostrato = ""
    if request.method == "POST":
        p = request.POST
        azione = p.get("azione", "dati")
        try:
            if azione == "dati":
                dati = {**p.dict(), "attivo": "attivo" in p, "committente": _committente_scelto(request)}
                lav = servizi.salva_lavoratore(request.user, lav.pk if lav else None, dati)
                messages.success(request, f"{lav} salvato.")
                if not pk:
                    codice_mostrato = servizi.genera_codice(request.user, lav.pk)
            elif azione == "genera" and lav:
                codice_mostrato = servizi.genera_codice(request.user, lav.pk)
            elif azione == "imposta" and lav:
                servizi.imposta_codice(request.user, lav.pk, p.get("codice", ""))
                messages.success(request, "Codice impostato.")
            elif azione == "associa" and lav:
                i = servizi.aggiungi_identificativo(
                    request.user, lav.pk, p.get("tipo", ""), p.get("valore", ""), p.get("descrizione", "")
                )
                messages.success(request, f"{i.get_tipo_display()} associato a {lav}.")
            elif azione == "genera_badge" and lav:
                i = servizi.genera_badge(request.user, lav.pk)
                messages.success(request, f"Badge {i.valore} creato: stampalo.")
            elif azione in ("disattiva", "riattiva") and lav:
                i = get_object_or_404(lav.identificativi, pk=int(p.get("identificativo", "0")))
                servizi.disattiva_identificativo(request.user, i.pk, attivo=azione == "riattiva")
                messages.success(request, "Badge o tessera aggiornati.")
            elif azione == "elimina_identificativo" and lav:
                i = get_object_or_404(lav.identificativi, pk=int(p.get("identificativo", "0")))
                eliminato = servizi.elimina_identificativo(request.user, i.pk)
                messages.success(request, f"{eliminato}: associazione eliminata.")
        except OperazioneNonConsentita as exc:
            messages.error(request, str(exc))
        if not codice_mostrato and lav:
            return redirect(lav)
    r = render(
        request,
        "timbrature/lavoratore.html",
        {
            "lav": lav,
            "reparti": servizi.reparti_del(lav.committente_id) if lav else _aree(request),
            "committenti_scelta": list(committenti.accessibili(request.user)),
            "codice_mostrato": codice_mostrato,
            "codice_chiaro": servizi.codice_in_chiaro(lav) if lav else None,
            "puo_costi": ha_permesso(request.user, F.TIMBRATURE_COSTI),
            "identificativi": lav.identificativi.all() if lav else [],
            "tipi_identificativo": TipoIdentificativo.choices,
        },
    )
    r["Cache-Control"] = "no-store"  # il codice appena generato non resta nella cache del browser
    return r


# ----------------------------------------------------------------------------------------- postazioni
@richiede_permesso(F.TIMBRATURE_GESTIRE)
def postazioni(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        p = request.POST
        try:
            if p.get("postazione", "").isdigit():
                committenti.controlla_ids(request, Postazione.objects.all(), [int(p["postazione"])])
            if p.get("azione") == "elimina":
                nome = servizi.elimina_postazione(request.user, int(p["postazione"]))
                messages.success(request, f"Postazione «{nome}» eliminata: le sue timbrature restano.")
            elif p.get("azione") == "rigenera":
                servizi.rigenera_link(request.user, int(p["postazione"]))
                messages.success(request, "Nuovo link creato: aggiornalo nel client della postazione.")
            elif p.get("azione") == "associa":
                pos = get_object_or_404(Postazione, pk=int(p["postazione"]), attiva=True)
                messages.success(request, f"Questo PC ora è la postazione «{pos}»: si timbra da Timbrature → Timbra.")
                r = redirect("timbrature:postazioni")
                servizi.associa_pc(r, request, pos)
                return r
            elif p.get("azione") == "scollega":
                messages.success(request, "Questo PC non è più una postazione di timbratura.")
                r = redirect("timbrature:postazioni")
                servizi.scollega_pc(r)
                return r
            else:
                pk = int(p["postazione"]) if p.get("postazione", "").isdigit() else None
                pos = servizi.salva_postazione(
                    request.user,
                    pk,
                    p.get("nome", ""),
                    p.get("reparto"),
                    "attiva" in p or not pk,
                    {k: k in p for k in ("tastierino", "lettori", "fotocamera")},
                    p.get("modalita") or None,
                    _committente_scelto(request) if not pk else None,
                    "area_automatica" in p,
                    p.get("ripetizione_secondi"),
                )
                messages.success(request, f"Postazione «{pos}» salvata.")
        except (KeyError, ValueError):
            messages.error(request, "Valori non validi.")
        except OperazioneNonConsentita as exc:
            messages.error(request, str(exc))
        return redirect("timbrature:postazioni")
    adesso = timezone.now()
    lista = []
    for pos in Postazione.objects.select_related("reparto", "committente").filter(committente__in=_ids(request)):
        lista.append(
            {
                "p": pos,
                "link": request.build_absolute_uri(reverse("timbrature:postazione", args=[pos.token])),
                "collegata": pos.ultimo_contatto is not None
                and adesso - pos.ultimo_contatto < dt.timedelta(minutes=15),
            }
        )
    return render(
        request,
        "timbrature/postazioni.html",
        {
            "postazioni": lista,
            "reparti": _aree(request),
            "committenti_scelta": list(committenti.accessibili(request.user)),
            "modalita": ModalitaPostazione.choices,
            "questo_pc": servizi.postazione_del_pc(request),
            "indirizzo_server": request.build_absolute_uri("/"),
        },
    )


# --------------------------------------------------------------------------------------------- costi
@require_GET
@richiede_permesso(F.TIMBRATURE_COSTI)
def costi(request: HttpRequest) -> HttpResponse:
    oggi = timezone.localdate()
    inizio_mese = oggi.replace(day=1)
    dal = _data(request.GET.get("dal"), inizio_mese)
    al = max(_data(request.GET.get("al"), oggi), dal)
    if (al - dal).days > 370:
        al = dal + dt.timedelta(days=370)
    dati = servizi.costi_per_reparto(dal, al, committenti=_ids(request))
    if request.GET.get("formato") == "xlsx":
        from metodo.report.views import _xlsx

        return _xlsx(
            f"CostiPerReparto_{dal}_{al}.xlsx",
            [
                "Reparto",
                "Ore lavorate",
                "Costo (€)",
                "Ore teoriche consegnate",
                "Efficienza %",
                "Costo per ora teorica (€)",
            ],
            [
                [r["reparto"], Ore(r["ore"]), r["costo"], Ore(r["teoriche"]), r["efficienza"], r["costo_ora_teorica"]]
                for r in dati["righe"]
            ],
        )
    return render(request, "timbrature/costi.html", {**dati, "dal": dal, "al": al})


def _stampa_badge(request: HttpRequest, schede: list[dict[str, Any]], mancanti: list[Lavoratore]) -> HttpResponse:
    formato = "a4" if request.GET.get("formato") == "a4" else "tessera"
    retro = request.GET.get("retro") == "1"
    # A4: 10 badge per foglio (2 × 5); il retro va sul foglio dopo, colonne scambiate (fronte/retro sul lato lungo).
    fogli = [schede[n : n + 10] for n in range(0, len(schede), 10)] if formato == "a4" else []
    retri = [[f[i ^ 1] if (i ^ 1) < len(f) else None for i in range(len(f) + len(f) % 2)] for f in fogli]
    r = render(
        request,
        "timbrature/badge.html",
        {
            "schede": schede,
            "mancanti": mancanti,
            "formato": formato,
            "retro": retro,
            # Sul badge un solo codice: QR (anche fotocamera del tablet) oppure codice a barre.
            "simbolo": "barre" if request.GET.get("simbolo") == "barre" else "qr",
            "fogli": list(zip(fogli, retri, strict=True)),
            "parametri": request.GET.copy(),
        },
    )
    r["Cache-Control"] = "no-store"
    return r


def _scheda(lav: Lavoratore, valore: str) -> dict[str, Any]:
    return {"lav": lav, "valore": valore, "iniziali": f"{lav.nome[:1]}{lav.cognome[:1]}".upper()}


@require_GET
@richiede_permesso(F.TIMBRATURE_GESTIRE)
def badge(request: HttpRequest, pk: int) -> HttpResponse:
    """Badge stampabile di un badge o tessera associati (Identificativo): codice a barre e QR con il suo valore."""
    i = committenti.oggetto_o_404(
        request,
        Identificativo.objects.select_related("lavoratore__reparto", "lavoratore__committente").filter(
            tipo=TipoIdentificativo.BADGE
        ),
        pk,
        "lavoratore__committente",
    )
    return _stampa_badge(request, [_scheda(i.lavoratore, i.valore)], [])


@require_GET
@richiede_permesso(F.TIMBRATURE_GESTIRE)
def badge_lavoratori(request: HttpRequest) -> HttpResponse:
    """Badge professionali di uno o più lavoratori (dati della persona, codice a barre e QR).

    Il codice stampato è il codice personale (lo stesso da digitare alla postazione); se non è leggibile si usa
    il primo badge attivo del lavoratore. Chi non ha né l'uno né l'altro è elencato a parte."""
    ids = [int(v) for v in request.GET.getlist("lav") if v.isdigit()]
    if not ids:
        messages.warning(request, "Seleziona i lavoratori di cui stampare il badge.")
        return redirect("timbrature:lavoratori")
    qs = (
        Lavoratore.objects.select_related("reparto", "committente")
        .filter(pk__in=ids, committente__in=committenti.accessibili(request.user))
        .prefetch_related("identificativi")
    )
    schede, mancanti = [], []
    for lav in qs:
        valore = servizi.codice_in_chiaro(lav) or next(
            (i.valore for i in lav.identificativi.all() if i.tipo == TipoIdentificativo.BADGE and i.attivo), None
        )
        if valore:
            schede.append(_scheda(lav, valore))
        else:
            mancanti.append(lav)
    if not schede and not mancanti:
        raise Http404
    return _stampa_badge(request, schede, mancanti)


# ------------------------------------------------------------------------------------------- cartellino
def _momento(testo: str) -> dt.datetime:
    return timezone.make_aware(dt.datetime.fromisoformat(testo))


@richiede_permesso(F.TIMBRATURE_VEDERE)
def cartellino(request: HttpRequest) -> HttpResponse:
    """Giorno per giorno e lavoratore per lavoratore: entrata, uscita, ore, giustificativi, anomalie; si compila e
    si corregge direttamente nelle celle (le modifiche di riga arrivano via HTMX e ridisegnano solo la riga)."""
    if request.method == "POST":
        return _cartellino_post(request)
    oggi = timezone.localdate()
    dal = _data(request.GET.get("dal"), oggi - dt.timedelta(days=oggi.weekday()))
    al = max(_data(request.GET.get("al"), oggi), dal)
    if (al - dal).days > 62:
        al = dal + dt.timedelta(days=62)
    lav = request.GET.get("lavoratore", "")
    if request.GET.get("parte") == "totali" and lav.isdigit():  # i totali di un lavoratore, dopo una modifica
        totali = servizi.totali(servizi.cartellino(dal, al, int(lav), tutti_i_giorni=True, committenti=_ids(request)))
        return render(request, "timbrature/_totali_cartellino.html", {"totali": totali})
    filtrato = bool(request.GET)
    vista = "giorno" if request.GET.get("vista") == "giorno" else "lavoratore"
    vuoti = request.GET.get("vuoti") == "on" if filtrato else True
    solo_anomalie = request.GET.get("anomalie") == "on"
    giornate = servizi.cartellino(
        dal,
        al,
        int(lav) if lav.isdigit() else None,
        giorni_vuoti=vuoti,
        tutti_i_giorni=vista == "lavoratore",
        committenti=_ids(request),
    )
    if solo_anomalie:
        giornate = [g for g in giornate if g.anomalie]
    gruppi = []
    if vista == "lavoratore":
        per_lav: dict[int, list] = {}
        for g in giornate:
            per_lav.setdefault(g.lavoratore.pk, []).append(g)
        gruppi = [
            {"lavoratore": elenco[0].lavoratore, "giornate": elenco, "totali": servizi.totali(elenco)}
            for elenco in sorted(per_lav.values(), key=lambda x: (x[0].lavoratore.cognome, x[0].lavoratore.nome))
        ]
    reparti = {r.pk: r for r in Reparto.objects.all()}
    if request.GET.get("formato") == "xlsx":
        from metodo.report.views import _xlsx

        def ora(m: dt.datetime | None) -> str:
            return timezone.localtime(m).strftime("%H:%M") if m else ""

        return _xlsx(
            f"Cartellino_{dal}_{al}.xlsx",
            [
                "Giorno",
                "Matricola",
                "Lavoratore",
                "Entrata",
                "Uscita",
                "Ore lavorate",
                "Mensa e pause",
                "Reparti",
                "Giustificativi",
                "Ore giustificate",
                "Anomalie",
            ],
            [
                [
                    g.giorno,
                    g.lavoratore.matricola,
                    str(g.lavoratore),
                    ora(g.entrata),
                    ora(g.uscita),
                    Ore(g.lavorato),
                    Ore(g.mensa_pausa),
                    ", ".join(f"{reparti[k].nome if k in reparti else k} {hhmm(v)}" for k, v in g.per_reparto.items()),
                    ", ".join(f"{x.causale.codice} {hhmm(x.ore)}" for x in g.giustificativi),
                    Ore(g.giustificato or None),
                    "; ".join(g.anomalie),
                ]
                for g in giornate
            ],
        )
    return render(
        request,
        "timbrature/cartellino.html",
        {
            "giornate": giornate,
            "gruppi": gruppi,
            "vista": vista,
            "dal": dal,
            "al": al,
            "lavoratore": lav,
            "vuoti": vuoti,
            "solo_anomalie": solo_anomalie,
            "con_anomalie": sum(1 for g in giornate if g.anomalie),
            "lavoratori": Lavoratore.objects.filter(committente__in=_ids(request)).order_by(
                "-attivo", "cognome", "nome"
            ),
            "nomi_reparti": {k: r.nome for k, r in reparti.items()},
            **_contesto_riga(request, vista),
        },
    )


def _contesto_riga(request: HttpRequest, vista: str) -> dict:
    return {
        "vista": vista,
        "nomi_reparti": {r.pk: r.nome for r in Reparto.objects.all()},
        "reparti": list(_aree(request)),
        "causali": list(Causale.objects.filter(attiva=True)),
        "tipi": TipoTimbratura.choices,
        "puo_gestire": ha_permesso(request.user, F.TIMBRATURE_GESTIRE),
        "adesso": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
    }


def _ora(testo: str) -> dt.time | None:
    testo = (testo or "").strip()
    return dt.time.fromisoformat(testo[:5]) if testo else None


def _cartellino_post(request: HttpRequest) -> HttpResponse:
    p = request.POST
    errore = ""
    lavoratore_id, giorno = None, None
    try:
        reparto = int(p["reparto"]) if p.get("reparto", "").isdigit() else None
        if p.get("lavoratore", "").isdigit() and p.get("giorno"):
            lavoratore_id, giorno = _lavoratore(request, int(p["lavoratore"])).pk, dt.date.fromisoformat(p["giorno"])
        if p.get("timbratura", "").isdigit():
            _timbratura(request, int(p["timbratura"]))
        if (
            p.get("giustificativo", "").isdigit()
            and not Giustificativo.objects.filter(
                pk=int(p["giustificativo"]), lavoratore__committente__in=committenti.accessibili(request.user)
            ).exists()
        ):
            raise OperazioneNonConsentita("Giustificativo non disponibile.")
        # «azione» arriva dalle celle (HTMX), «op» dai moduli di correzione dentro la riga.
        match p.get("azione") or p.get("op"):
            case "orari":
                servizi.salva_orari(request.user, lavoratore_id, giorno, _ora(p.get("entrata")), _ora(p.get("uscita")))
            case "fai_uscire":
                ora = _ora(p.get("ora_uscita"))
                if ora is None:
                    raise OperazioneNonConsentita("Indica l'ora dell'uscita.")
                g = servizi.giornata(lavoratore_id, giorno)
                momento = timezone.make_aware(dt.datetime.combine(giorno, ora))
                if g.entrata and momento < g.entrata:  # turno di notte: l'uscita è il giorno dopo
                    momento += dt.timedelta(days=1)
                if not servizi.fai_uscire(request.user, [lavoratore_id], momento):
                    raise OperazioneNonConsentita("A quell'ora non risulta dentro.")
            case "giustifica":
                servizi.aggiungi_giustificativo(
                    request.user, lavoratore_id, giorno, int(p.get("causale") or 0), p.get("ore", ""), p.get("nota", "")
                )
            case "togli_giustificativo":
                servizi.togli_giustificativo(request.user, int(p["giustificativo"]))
            case "annulla":
                servizi.annulla(request.user, int(p["timbratura"]), p.get("motivo", ""))
                messages.success(request, "Timbratura annullata.")
            case "modifica":
                servizi.modifica(
                    request.user,
                    int(p["timbratura"]),
                    p.get("tipo", ""),
                    _momento(p["momento"]),
                    reparto,
                    p.get("motivo", ""),
                )
                messages.success(request, "Timbratura corretta (la precedente resta nello storico, annullata).")
            case _:
                servizi.timbratura_manuale(
                    request.user,
                    _lavoratore(request, int(p["lavoratore"])).pk,
                    p.get("tipo", ""),
                    _momento(p["momento"]),
                    reparto,
                    p.get("motivo", ""),
                )
                messages.success(request, "Timbratura aggiunta.")
    except (KeyError, ValueError, TypeError, Timbratura.DoesNotExist, Lavoratore.DoesNotExist):
        errore = "Valori non validi."
    except OperazioneNonConsentita as exc:
        errore = str(exc)
    if request.htmx and lavoratore_id and giorno:
        # Solo la riga, ridisegnata con i valori salvati (e l'eventuale errore accanto).
        risposta = render(
            request,
            "timbrature/_riga_cartellino.html",
            {
                "g": servizi.giornata(lavoratore_id, giorno),
                "errore": errore,
                **_contesto_riga(request, p.get("vista", "lavoratore")),
            },
        )
        if not errore:
            risposta["HX-Trigger"] = f"cartellino{lavoratore_id}"  # aggiorna i totali del lavoratore
        return risposta
    if errore:
        messages.error(request, errore)
    torna = p.get("torna", "")
    return redirect(torna if torna.startswith("/") and not torna.startswith("//") else request.get_full_path())


@richiede_permesso(F.TIMBRATURE_GESTIRE)
def causali(request: HttpRequest) -> HttpResponse:
    """Le causali di assenza dei giustificativi: si aggiungono, si rinominano, si disattivano (non si cancellano:
    i giustificativi già inseriti le usano)."""
    if request.method == "POST":
        p = request.POST
        codice, nome = p.get("codice", "").strip().upper()[:10], p.get("nome", "").strip()[:60]
        if not codice or not nome:
            messages.error(request, "Indica codice e nome.")
        else:
            c = Causale.objects.filter(pk=p["causale"]).first() if p.get("causale", "").isdigit() else None
            if c is None and Causale.objects.filter(codice=codice).exists():
                messages.error(request, f"Il codice {codice} esiste già.")
            else:
                c = c or Causale(ordine=Causale.objects.count())
                c.codice, c.nome = codice, nome
                c.retribuita, c.attiva = p.get("retribuita") == "on", p.get("attiva", "on") == "on"
                c.save()
                messages.success(request, f"Causale {c} salvata.")
        return redirect("timbrature:causali")
    return render(request, "timbrature/causali.html", {"causali": Causale.objects.all()})
