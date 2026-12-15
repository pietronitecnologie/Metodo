"""Richieste dei dipendenti dal portale: ferie, permessi, assenze, mancate timbrature, uscite e entrate fuori orario.

Il dipendente vede le sue timbrature ma non le modifica: invia una richiesta. Solo chi ha la funzione riservata
*Approvare ferie, permessi e giustificativi* la approva, e l'approvazione scrive nel cartellino:

- ferie e assenze → un giustificativo per ogni giorno feriale del periodo (ore giornaliere previste);
- permesso, uscita anticipata, entrata posticipata → un giustificativo con le ore indicate;
- mancata timbratura → una timbratura inserita a mano (origine «manuale», con il riferimento alla richiesta).
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from metodo.comunicazioni import email
from metodo.configurazione import servizi as config
from metodo.core.esporta import leggi_ore
from metodo.timbrature.models import Causale, Giustificativo, OrigineTimbratura, Timbratura, TipoTimbratura

from .models import Dipendente, Richiesta, StatoRichiesta, TipoRichiesta, VersoTimbratura
from .servizi import OperazioneNonValida

T = TipoRichiesta
MASSIMO_GIORNI = 90  # durata massima di una richiesta di ferie o assenza
INDIETRO = 120  # giorni: non si giustifica oltre
# Causale proposta per ogni tipo (chi approva può cambiarla).
CAUSALE_PROPOSTA = {T.FERIE: "FER", T.PERMESSO: "ROL", T.USCITA: "ROL", T.ENTRATA: "ROL", T.ASSENZA: "MAL"}
CON_ORE = (T.PERMESSO, T.USCITA, T.ENTRATA)
CON_PERIODO = (T.FERIE, T.ASSENZA)


def _ore(valore: Any) -> Decimal:
    try:
        ore = leggi_ore(valore)
    except ValueError as exc:
        raise OperazioneNonValida("Ore non valide (es. 2:30 o 2,5).") from exc
    if not Decimal(0) < ore <= 24:
        raise OperazioneNonValida("Le ore devono essere fra 0 e 24.")
    return ore.quantize(Decimal("0.01"))


def _momento(giorno: dt.date, ora: dt.time) -> dt.datetime:
    return timezone.make_aware(dt.datetime.combine(giorno, ora))


def giorni_feriali(dal: dt.date, al: dt.date) -> list[dt.date]:
    giorni, g = [], dal
    while g <= al:
        if g.weekday() < 5:
            giorni.append(g)
        g += dt.timedelta(days=1)
    return giorni


@transaction.atomic
def crea(dipendente: Dipendente, dati: dict[str, Any], *, ufficio: Any = None) -> Richiesta:
    """Nuova richiesta dal portale; ``dati`` già convertiti (date, ore) dal form.

    Con ``ufficio`` (l'utente che importa o inserisce) non valgono il limite sui giorni passati né la motivazione
    obbligatoria, e non parte l'avviso all'ufficio."""
    tipo = dati.get("tipo")
    if tipo not in T.values:
        raise OperazioneNonValida("Scegli il tipo di richiesta.")
    dal: dt.date | None = dati.get("dal")
    if dal is None:
        raise OperazioneNonValida("Indica il giorno.")
    oggi = timezone.localdate()
    if ufficio is None and dal < oggi - dt.timedelta(days=INDIETRO):
        raise OperazioneNonValida(f"Non si possono fare richieste per più di {INDIETRO} giorni fa.")
    motivazione = (dati.get("motivazione") or "").strip()[:500]
    r = Richiesta(dipendente=dipendente, tipo=tipo, dal=dal, motivazione=motivazione, inserita_da=ufficio)
    if tipo in CON_PERIODO:
        al = dati.get("al") or dal
        if al < dal:
            raise OperazioneNonValida("La data di fine è prima di quella di inizio.")
        if (al - dal).days >= MASSIMO_GIORNI:
            raise OperazioneNonValida(f"Una richiesta copre al massimo {MASSIMO_GIORNI} giorni: dividila.")
        if not giorni_feriali(dal, al):
            raise OperazioneNonValida("Il periodo non contiene giorni lavorativi.")
        r.al = al if al != dal else None
    if tipo in CON_ORE:
        r.ore = _ore(dati.get("ore"))
        r.ora = dati.get("ora")
    if tipo == T.MANCATA:
        if not dati.get("ora"):
            raise OperazioneNonValida("Indica l'ora in cui sei entrato o uscito.")
        if dati.get("verso") not in VersoTimbratura.values:
            raise OperazioneNonValida("Indica se manca l'entrata o l'uscita.")
        r.ora, r.verso = dati["ora"], dati["verso"]
        if _momento(dal, r.ora) > timezone.now():
            raise OperazioneNonValida("Una timbratura mancante non può essere nel futuro.")
        if not motivazione and ufficio is None:
            raise OperazioneNonValida("Spiega perché manca la timbratura.")
    if tipo == T.ASSENZA and not dati.get("causale") and not motivazione and ufficio is None:
        raise OperazioneNonValida("Indica il motivo dell'assenza.")
    causale = dati.get("causale")
    if causale is None and tipo in CAUSALE_PROPOSTA:
        causale = Causale.objects.filter(codice=CAUSALE_PROPOSTA[tipo], attiva=True).first()
    r.causale = causale
    doppia = Richiesta.objects.filter(
        dipendente=dipendente,
        tipo=tipo,
        dal=r.dal,
        al=r.al,
        ora=r.ora,
        stato__in=[StatoRichiesta.IN_ATTESA, StatoRichiesta.APPROVATA],
    )
    if doppia.exists():
        raise OperazioneNonValida("Esiste già una richiesta uguale (in attesa o approvata).")
    r.save()
    if ufficio is None:
        _avvisa_amministrazione(r)
    return r


def ritira(richiesta: Richiesta, dipendente: Dipendente) -> None:
    """Il dipendente ritira una sua richiesta ancora in attesa."""
    if richiesta.dipendente_id != dipendente.pk or not richiesta.in_attesa:
        raise OperazioneNonValida("Si possono ritirare solo le richieste in attesa.")
    richiesta.stato = StatoRichiesta.RITIRATA
    richiesta.decisa_il = timezone.now()
    richiesta.save(update_fields=["stato", "decisa_il"])


@transaction.atomic
def approva(
    richiesta: Richiesta, utente: Any, *, causale: Causale | None = None, ore: Any = None, risposta: str = ""
) -> Richiesta:
    """Approva e scrive nel cartellino. ``causale`` e ``ore`` (se dati) correggono quelli richiesti."""
    r = Richiesta.objects.select_for_update().select_related("dipendente__lavoratore").get(pk=richiesta.pk)
    if not r.in_attesa:
        raise OperazioneNonValida("La richiesta è già stata decisa o ritirata.")
    lav = r.dipendente.lavoratore
    nota = f"Richiesta n. {r.pk}" + (f": {r.motivazione}" if r.motivazione else "")
    if r.tipo == T.MANCATA:
        momento = _momento(r.dal, r.ora)  # type: ignore[arg-type]
        if momento > timezone.now():
            raise OperazioneNonValida("La timbratura sarebbe nel futuro.")
        tipo = TipoTimbratura.ENTRATA if r.verso == VersoTimbratura.ENTRATA else TipoTimbratura.USCITA
        Timbratura.objects.create(
            lavoratore=lav,
            tipo=tipo,
            momento=momento,
            origine=OrigineTimbratura.MANUALE,
            nota=nota[:200],
            creata_da=utente,
        )
        r.effetti = f"{tipo.label} alle {r.ora:%H:%M} del {r.dal:%d/%m/%Y}"
    else:
        causale = causale or r.causale
        if causale is None:
            raise OperazioneNonValida("Scegli la causale con cui registrare l'assenza.")
        valore = _ore(ore) if ore not in (None, "") else r.ore
        giorni = giorni_feriali(r.dal, r.ultimo_giorno) if r.tipo in CON_PERIODO else [r.dal]
        if r.tipo in CON_PERIODO and len(giorni) > 1:
            valore = None  # più giorni: la giornata intera prevista
        fatti = 0
        for g in giorni:
            if Giustificativo.objects.filter(lavoratore=lav, giorno=g, causale=causale).exists():
                continue
            Giustificativo.objects.create(
                lavoratore=lav,
                giorno=g,
                causale=causale,
                ore=valore or lav.ore_giornaliere,
                nota=nota[:200],
                creato_da=utente,
            )
            fatti += 1
        r.causale = causale
        if valore and r.tipo in CON_ORE:
            r.ore = valore
        quante = f"{valore} h" if valore else "giornata intera"
        r.effetti = f"{causale.codice} · {fatti} giorn{'o' if fatti == 1 else 'i'} ({quante})"
    r.stato = StatoRichiesta.APPROVATA
    r.decisa_il, r.decisa_da, r.risposta = timezone.now(), utente, (risposta or "").strip()[:300]
    r.save()
    _avvisa_dipendente(r)
    return r


@transaction.atomic
def respingi(richiesta: Richiesta, utente: Any, risposta: str) -> Richiesta:
    r = Richiesta.objects.select_for_update().get(pk=richiesta.pk)
    if not r.in_attesa:
        raise OperazioneNonValida("La richiesta è già stata decisa o ritirata.")
    risposta = (risposta or "").strip()
    if not risposta:
        raise OperazioneNonValida("Scrivi il motivo: il dipendente lo vedrà nel portale.")
    r.stato = StatoRichiesta.RESPINTA
    r.decisa_il, r.decisa_da, r.risposta = timezone.now(), utente, risposta[:300]
    r.save()
    _avvisa_dipendente(r)
    return r


def _mittente() -> str:
    return config.leggi("email.mittente") or settings.DEFAULT_FROM_EMAIL


def _avvisa_amministrazione(r: Richiesta) -> None:
    destinatari = config.leggi("personale.richieste_destinatari") or []
    if not destinatari:
        return
    contesto = {"r": r, "url": settings.SITE_URL + r.get_absolute_url()}
    email.accoda(
        oggetto=f"Nuova richiesta: {r.get_tipo_display()} – {r.dipendente.lavoratore}",
        corpo_testo=render_to_string("personale/email_nuova_richiesta.txt", contesto),
        mittente=_mittente(),
        destinatari=list(destinatari),
        riferimento=f"personale:richiesta:{r.pk}",
    )


def _avvisa_dipendente(r: Richiesta) -> None:
    if not config.leggi("personale.avvisa_esito_richieste") or not r.dipendente.email:
        return
    contesto = {"r": r, "url": settings.SITE_URL + "/personale/richieste/"}
    email.accoda(
        oggetto=f"La tua richiesta di {r.get_tipo_display().lower()} è stata {r.get_stato_display().lower()}",
        corpo_testo=render_to_string("personale/email_esito_richiesta.txt", contesto),
        mittente=_mittente(),
        destinatari=[r.dipendente.email],
        riferimento=f"personale:richiesta:{r.pk}:esito",
    )
