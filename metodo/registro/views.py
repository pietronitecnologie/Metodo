from __future__ import annotations

import datetime as dt
from typing import Any

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET

from metodo.core import colonne
from metodo.core.colonne import Colonna
from metodo.core.permessi import F, richiede_permesso

from .lavori import DESCRIZIONI, nome
from .models import Area, Attivita, Livello

COLONNE_ATTIVITA = {
    "quando": Colonna("momento", tipo="dataora"),
    "area": Colonna("area", scelte=Area.choices),
    "esito": Colonna("livello", scelte=Livello.choices),
    "cosa": Colonna("titolo", testo=["dettaglio"]),
}


def _colonne_email():  # type: ignore[no-untyped-def]
    from metodo.comunicazioni.models import StatoEmail

    return {
        "creata": Colonna("creata_il", tipo="dataora"),
        "stato": Colonna("stato", scelte=StatoEmail.choices),
        "inviata": Colonna("inviata_il", tipo="dataora"),
        "oggetto": Colonna("oggetto", testo=["ultimo_errore"]),
        "destinatari": Colonna("destinatari", testo=["cc"]),
    }


GIORNI_SETTIMANA = {"*": "ogni giorno", "1-5": "lun-ven", "0,6": "sab-dom", "1-6": "lun-sab"}


def descrivi_pianificazione(t: Any) -> tuple[str, dt.timedelta | None]:
    """(testo in italiano, intervallo atteso tra due esecuzioni) di un PeriodicTask."""
    if t.interval_id:
        unita = {"minutes": ("minuto", "minuti"), "hours": ("ora", "ore"), "days": ("giorno", "giorni")}
        sing, plur = unita.get(t.interval.period, (t.interval.period, t.interval.period))
        testo = f"ogni {sing}" if t.interval.every == 1 else f"ogni {t.interval.every} {plur}"
        secondi = {"minutes": 60, "hours": 3600, "days": 86400}.get(t.interval.period, 1) * t.interval.every
        return testo, dt.timedelta(seconds=secondi)
    if t.crontab_id:
        c = t.crontab
        ora = f"{c.hour}:{int(c.minute):02d}" if c.hour.isdigit() and c.minute.isdigit() else f"{c.hour}h {c.minute}m"
        nomi = dict(GIORNI)
        giorni = GIORNI_SETTIMANA.get(
            c.day_of_week, ", ".join(nomi[g] for g, _ in GIORNI if g in _giorni_scelti(c.day_of_week))
        )
        attesa = dt.timedelta(days=3) if c.day_of_week == "1-5" else dt.timedelta(days=1)
        return f"{giorni} alle {ora}", attesa
    return "—", None


def stato_lavori() -> list[dict[str, Any]]:
    """I lavori programmati con l'ultima esecuzione e il suo esito; «in ritardo» se non gira da troppo."""
    try:
        from django_celery_beat.models import PeriodicTask
    except ImportError:
        return []
    adesso = timezone.now()
    out = []
    for t in PeriodicTask.objects.exclude(name__startswith="celery.").select_related("interval", "crontab"):
        quando, attesa = descrivi_pianificazione(t)
        ultimo = Attivita.objects.filter(lavoro=t.task).first()
        riferimento = ultimo.momento if ultimo else t.last_run_at
        in_ritardo = bool(
            t.enabled and attesa and riferimento and adesso - riferimento > attesa * 2 + dt.timedelta(minutes=5)
        )
        mai = t.enabled and riferimento is None
        out.append(
            {
                "nome": t.name or nome(t.task),
                "attivo": t.enabled,
                "quando": quando,
                "ultima": riferimento,
                "esecuzioni": t.total_run_count,
                "ultimo": ultimo,
                "in_ritardo": in_ritardo,
                "mai": mai,
            }
        )
    return out


def stato_caselle() -> list[Any]:
    try:
        from metodo.importazione.models import StatoCasella
    except ImportError:
        return []
    return list(StatoCasella.objects.all())


@require_GET
@richiede_permesso(F.UTILITA_REGISTRO)
def pagina(request: HttpRequest) -> HttpResponse:
    g = request.GET
    giorni = int(g["giorni"]) if g.get("giorni", "").isdigit() else 7
    if g.get("area") == Area.EMAIL:
        return _pagina_email(request, giorni)
    qs = Attivita.objects.filter(momento__gte=timezone.now() - dt.timedelta(days=giorni))
    if g.get("area") in Area.values:
        qs = qs.filter(area=g["area"])
    match g.get("livello"):
        case "problemi":
            qs = qs.filter(livello__in=[Livello.AVVISO, Livello.ERRORE])
        case "errori":
            qs = qs.filter(livello=Livello.ERRORE)
    if cerca := g.get("cerca", "").strip():
        qs = qs.filter(Q(titolo__icontains=cerca) | Q(dettaglio__icontains=cerca))
    contesto = {
        "pagina": Paginator(colonne.applica(qs, request, COLONNE_ATTIVITA), 100).get_page(g.get("pagina")),
        "aree": Area.choices,
        "giorni": giorni,
        "filtri": g,
    }
    if request.htmx:
        return render(request, "registro/_tabella.html", contesto)
    return _pagina_intera(request, contesto)


def _pagina_intera(request: HttpRequest, contesto: dict[str, Any]) -> HttpResponse:
    ultime_24 = Attivita.objects.filter(momento__gte=timezone.now() - dt.timedelta(hours=24))
    conteggi = dict(ultime_24.values_list("livello").annotate(n=Count("pk")))
    return render(
        request,
        "registro/pagina.html",
        {
            **contesto,
            "lavori": stato_lavori(),
            "caselle": stato_caselle(),
            "errori_24": conteggi.get(Livello.ERRORE, 0),
            "avvisi_24": conteggi.get(Livello.AVVISO, 0),
            "importati_24": ultime_24.filter(area=Area.IMPORTAZIONE).exclude(livello=Livello.ERRORE).count(),
        },
    )


def _pagina_email(request: HttpRequest, giorni: int) -> HttpResponse:
    """Area «Email in uscita»: le email della coda (inviate, in coda, in errore), non solo gli errori registrati."""
    from metodo.comunicazioni.models import EmailInUscita, Nota, StatoEmail

    g = request.GET
    qs = EmailInUscita.objects.filter(creata_il__gte=timezone.now() - dt.timedelta(days=giorni)).defer(
        "corpo_testo", "corpo_html"
    )
    match g.get("livello"):
        case "problemi":
            qs = qs.exclude(stato=StatoEmail.INVIATA)
        case "errori":
            qs = qs.filter(stato__in=[StatoEmail.ERRORE, StatoEmail.FALLITA])
    if cerca := g.get("cerca", "").strip():
        qs = qs.filter(
            Q(oggetto__icontains=cerca)
            | Q(destinatari__icontains=cerca)
            | Q(ultimo_errore__icontains=cerca)
            | Q(riferimento__icontains=cerca)
        )
    qs = colonne.applica(qs.order_by("-creata_il", "-pk"), request, _colonne_email())
    pagina = Paginator(qs, 100).get_page(g.get("pagina"))
    # Le email delle note portano all'ordine della nota.
    note = [int(e.riferimento[5:]) for e in pagina if e.riferimento.startswith("nota:") and e.riferimento[5:].isdigit()]
    ordini = dict(Nota.objects.filter(pk__in=note).values_list("pk", "ordine_id"))
    for e in pagina:
        chiave = e.riferimento[5:]
        e.ordine_id = ordini.get(int(chiave)) if e.riferimento.startswith("nota:") and chiave.isdigit() else None
    contesto = {
        "pagina": pagina,
        "email": True,
        "aree": Area.choices,
        "giorni": giorni,
        "filtri": g,
        "da_inviare": EmailInUscita.objects.exclude(stato=StatoEmail.INVIATA).count(),
    }
    if request.htmx:
        return render(request, "registro/_email.html", contesto)
    return _pagina_intera(request, contesto)


# ------------------------------------------------------------------------------------------ lavori programmati
GIORNI = [("1", "lun"), ("2", "mar"), ("3", "mer"), ("4", "gio"), ("5", "ven"), ("6", "sab"), ("0", "dom")]


def _giorni_crontab(scelti: list[str]) -> str:
    scelti = sorted({g for g in scelti if g in {"0", "1", "2", "3", "4", "5", "6"}})
    if len(scelti) == 7 or not scelti:
        return "*"
    if scelti == ["1", "2", "3", "4", "5"]:
        return "1-5"
    return ",".join(scelti)


def _giorni_scelti(testo: str) -> set[str]:
    if testo in ("*", ""):
        return {g for g, _ in GIORNI}
    scelti: set[str] = set()
    for parte in testo.split(","):
        if "-" in parte:
            a, b = (int(x) for x in parte.split("-"))
            scelti |= {str(x % 7) for x in range(a, b + 1)}
        elif parte.strip().isdigit():
            scelti.add(str(int(parte) % 7))
    return scelti


@richiede_permesso(F.CONFIGURAZIONE)
def lavori_programmati(request: HttpRequest) -> HttpResponse:
    """Accendere, spegnere, cambiare orario o frequenza dei lavori e dei report programmati, ed eseguirli subito."""
    from django_celery_beat.models import CrontabSchedule, IntervalSchedule, PeriodicTask

    from metodo.configurazione import servizi as config

    if request.method == "POST":
        t = get_object_or_404(PeriodicTask, pk=request.POST.get("lavoro") or 0)
        p = request.POST
        etichetta = t.name or nome(t.task)
        match p.get("azione"):
            case "attiva" | "disattiva":
                t.enabled = p["azione"] == "attiva"
                t.save(update_fields=["enabled"])
                interruttore = DESCRIZIONI.get(t.task, ("", ""))[1]
                if interruttore:  # l'interruttore in Configurazione segue: niente doppio sì/no che si contraddice
                    config.scrivi(interruttore, t.enabled, utente=request.user)
                messages.success(request, f"{etichetta}: {'attivato' if t.enabled else 'spento'}.")
            case "orario":
                try:
                    ora, minuto = (int(x) for x in p.get("ora", "").split(":"))
                    if not (0 <= ora < 24 and 0 <= minuto < 60):
                        raise ValueError
                except ValueError:
                    messages.error(request, "Orario non valido.")
                    return redirect("registro:lavori")
                t.crontab, _ = CrontabSchedule.objects.get_or_create(
                    minute=str(minuto),
                    hour=str(ora),
                    day_of_week=_giorni_crontab(p.getlist("giorni")),
                    day_of_month="*",
                    month_of_year="*",
                    timezone="Europe/Rome",
                )
                t.interval = None
                t.save()
                messages.success(request, f"{etichetta}: {descrivi_pianificazione(t)[0]}.")
            case "intervallo":
                minuti = int(p.get("minuti") or 0) if (p.get("minuti") or "").isdigit() else 0
                if not 1 <= minuti <= 1440:
                    messages.error(request, "La frequenza va da 1 a 1440 minuti.")
                    return redirect("registro:lavori")
                t.interval, _ = IntervalSchedule.objects.get_or_create(every=minuti, period=IntervalSchedule.MINUTES)
                t.crontab = None
                t.save()
                messages.success(request, f"{etichetta}: {descrivi_pianificazione(t)[0]}.")
            case "esegui":
                from config.celery import app

                app.loader.import_default_modules()
                lavoro = app.tasks.get(t.task)
                if lavoro is None:
                    messages.error(request, f"Lavoro {t.task} non trovato.")
                else:
                    lavoro.delay()
                    messages.success(request, f"{etichetta}: avviato. L'esito compare nel Registro attività.")
        return redirect("registro:lavori")

    elenco = []
    stato = {x["nome"]: x for x in stato_lavori()}
    for t in PeriodicTask.objects.exclude(name__startswith="celery.").select_related("interval", "crontab"):
        descrizione, interruttore = DESCRIZIONI.get(t.task, ("", ""))
        acceso_in_config = config.leggi(interruttore) if interruttore else True
        elenco.append(
            {
                "t": t,
                "nome": t.name or nome(t.task),
                "descrizione": descrizione,
                "quando": descrivi_pianificazione(t)[0],
                "stato": stato.get(t.name or nome(t.task)),
                "ora": f"{int(t.crontab.hour):02d}:{int(t.crontab.minute):02d}"
                if t.crontab_id and t.crontab.hour.isdigit() and t.crontab.minute.isdigit()
                else "",
                "giorni": _giorni_scelti(t.crontab.day_of_week) if t.crontab_id else set(),
                "minuti": t.interval.every if t.interval_id and t.interval.period == "minutes" else "",
                "spento_in_config": t.enabled and not acceso_in_config,
            }
        )
    return render(request, "registro/lavori.html", {"lavori": elenco, "giorni": GIORNI})
