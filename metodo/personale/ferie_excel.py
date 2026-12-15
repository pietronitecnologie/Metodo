"""Calendario ferie e permessi in Excel: esportazione (elenco importabile + tabellone del periodo) e importazione.

Il foglio «Richieste» ha le stesse colonne in uscita e in entrata: si esporta, si modifica o si compila (anche da
zero, partendo dal modello), si reimporta. Il foglio «Tabellone» è solo da leggere (dipendenti × giorni).

In importazione ogni riga diventa una richiesta inserita dall'ufficio; se lo stato è «Approvata» viene anche
approvata, quindi scritta nel cartellino. Righe uguali a richieste già in attesa o approvate vengono saltate.
"""

from __future__ import annotations

import datetime as dt
import io
from dataclasses import dataclass, field
from typing import Any

from django.db import transaction

from metodo.timbrature.models import Causale

from . import richieste
from .models import SIGLA_RICHIESTA, Dipendente, Richiesta, StatoRichiesta, TipoRichiesta, VersoTimbratura
from .servizi import OperazioneNonValida

COLONNE = [
    "Matricola",
    "Cognome",
    "Nome",
    "Tipo",
    "Dal",
    "Al",
    "Ora",
    "Manca",
    "Ore",
    "Causale",
    "Stato",
    "Motivazione",
    "Risposta",
]
SIGLA = SIGLA_RICHIESTA  # sigle del tabellone (accettate anche nella colonna «Tipo»)
MASSIMO_RIGHE = 5000


def _norm(v: Any) -> str:
    return " ".join(str(v or "").split()).strip().lower()


TIPI = {}
for _t in TipoRichiesta:
    TIPI[_norm(_t.value)] = _t
    TIPI[_norm(_t.label)] = _t
    TIPI[_norm(_t.label.split(" (")[0])] = _t
    TIPI[_norm(SIGLA[_t])] = _t
TIPI.update({"permesso": TipoRichiesta.PERMESSO, "malattia": TipoRichiesta.ASSENZA, "assenza": TipoRichiesta.ASSENZA})
STATI = {_norm(s.label): s for s in StatoRichiesta} | {_norm(s.value): s for s in StatoRichiesta}
VERSI = {_norm(v.label): v for v in VersoTimbratura} | {_norm(v.value): v for v in VersoTimbratura}


# --------------------------------------------------------------------------------------------- esportazione
def _riga(r: Richiesta) -> list[Any]:
    lav = r.dipendente.lavoratore
    return [
        r.dipendente.matricola,
        lav.cognome,
        lav.nome,
        r.get_tipo_display(),
        r.dal,
        r.al,
        r.ora.strftime("%H:%M") if r.ora else "",
        r.get_verso_display() if r.verso else "",
        float(r.ore) if r.ore is not None else None,
        r.causale.codice if r.causale else "",
        r.get_stato_display(),
        r.motivazione,
        r.risposta,
    ]


def esporta(elenco: list[Richiesta], dal: dt.date, al: dt.date, dipendenti: list[Dipendente]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Richieste"
    ws.append(COLONNE)
    for r in elenco:
        ws.append(_riga(r))
    for riga in ws.iter_rows(min_row=2):
        for c in (riga[4], riga[5]):
            c.number_format = "DD/MM/YYYY"
    for c in ws[1]:
        c.font = Font(bold=True)
    for i, w in enumerate([10, 16, 14, 26, 11, 11, 7, 9, 6, 8, 11, 40, 30], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    # Tabellone: una riga per dipendente, una colonna per giorno.
    tb = wb.create_sheet("Tabellone")
    giorni = [dal + dt.timedelta(days=i) for i in range((al - dal).days + 1)]
    tb.append(["Matricola", "Dipendente", *[g.strftime("%d/%m") for g in giorni]])
    for c in tb[1]:
        c.font = Font(bold=True)
        c.alignment = Alignment(horizontal="center")
    verde = PatternFill("solid", fgColor="C6EFCE")
    giallo = PatternFill("solid", fgColor="FFEB9C")
    grigio = PatternFill("solid", fgColor="EDEDED")
    per_dip: dict[int, list[Richiesta]] = {}
    for r in elenco:
        if r.stato in (StatoRichiesta.IN_ATTESA, StatoRichiesta.APPROVATA):
            per_dip.setdefault(r.dipendente_id, []).append(r)
    for d in dipendenti:
        tb.append([d.matricola, str(d.lavoratore)])
        riga = tb.max_row
        for j, g in enumerate(giorni, start=3):
            cella = tb.cell(riga, j)
            if g.weekday() >= 5:
                cella.fill = grigio
            voci = [r for r in per_dip.get(d.pk, []) if r.dal <= g <= r.ultimo_giorno]
            if voci and g.weekday() < 5:
                cella.value = "/".join(SIGLA[TipoRichiesta(r.tipo)] + ("?" if r.in_attesa else "") for r in voci)
                cella.fill = giallo if any(r.in_attesa for r in voci) else verde
            cella.alignment = Alignment(horizontal="center")
    tb.column_dimensions["B"].width = 24
    for j in range(3, len(giorni) + 3):
        tb.column_dimensions[get_column_letter(j)].width = 6
    tb.freeze_panes = "C2"
    tb.append([])
    tb.append(["Legenda", " ".join(f"{s} = {TipoRichiesta(t).label}" for t, s in SIGLA.items()) + "; ? = in attesa"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------------------------- importazione
@dataclass
class RigaImportata:
    numero: int
    valori: dict[str, Any]
    dipendente: Dipendente | None = None
    dati: dict[str, Any] = field(default_factory=dict)
    approvata: bool = False
    errore: str = ""
    avviso: str = ""

    @property
    def ok(self) -> bool:
        return not self.errore


def _data(v: Any) -> dt.date | None:
    if v in (None, ""):
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    t = str(v).strip()
    for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(t, formato).date()
        except ValueError:
            continue
    raise OperazioneNonValida(f"data non valida: {t}")


def _ora(v: Any) -> dt.time | None:
    if v in (None, ""):
        return None
    if isinstance(v, dt.datetime):
        return v.time().replace(second=0, microsecond=0)
    if isinstance(v, dt.time):
        return v.replace(second=0, microsecond=0)
    t = str(v).strip().replace(".", ":")
    try:
        return dt.datetime.strptime(t, "%H:%M").time()
    except ValueError:
        raise OperazioneNonValida(f"ora non valida: {t}") from None


def leggi(contenuto: bytes, committenti: list[int] | None = None) -> list[RigaImportata]:
    """Legge il foglio «Richieste» (o il primo) e controlla ogni riga senza salvare nulla.

    ``committenti``: si riconoscono solo i dipendenti di questi committenti (quelli del selettore in alto)."""
    from openpyxl import load_workbook

    from .servizi import nel_perimetro

    try:
        wb = load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True)
    except Exception as exc:  # file non Excel o rovinato
        raise OperazioneNonValida("Il file non è un foglio Excel (.xlsx) leggibile.") from exc
    ws = wb["Richieste"] if "Richieste" in wb.sheetnames else wb.worksheets[0]
    righe = ws.iter_rows(values_only=True)
    intestazione = [_norm(c) for c in next(righe, [])]
    mancanti = [c for c in ("Matricola", "Tipo", "Dal") if _norm(c) in intestazione] != ["Matricola", "Tipo", "Dal"]
    if mancanti:
        raise OperazioneNonValida("Mancano le colonne obbligatorie: Matricola, Tipo, Dal (usa il modello).")
    indice = {c: intestazione.index(_norm(c)) for c in COLONNE if _norm(c) in intestazione}
    dipendenti = {d.matricola: d for d in nel_perimetro(Dipendente.objects.select_related("lavoratore"), committenti)}
    causali = {_norm(c.codice): c for c in Causale.objects.filter(attiva=True)}
    risultato: list[RigaImportata] = []
    for n, valori in enumerate(righe, start=2):
        if not any(v not in (None, "") for v in valori):
            continue
        if len(risultato) >= MASSIMO_RIGHE:
            raise OperazioneNonValida(f"Al massimo {MASSIMO_RIGHE} righe per volta.")
        v = {c: (valori[i] if i < len(valori) else None) for c, i in indice.items()}
        riga = RigaImportata(n, v)
        risultato.append(riga)
        try:
            matricola = str(v.get("Matricola") or "").strip()
            if matricola.endswith(".0"):
                matricola = matricola[:-2]
            riga.dipendente = dipendenti.get(matricola) or dipendenti.get(matricola.lstrip("0"))
            if riga.dipendente is None:
                cand = [d for m, d in dipendenti.items() if m.lstrip("0") == matricola.lstrip("0") and matricola]
                riga.dipendente = cand[0] if len(cand) == 1 else None
            if riga.dipendente is None:
                raise OperazioneNonValida(
                    f"nessun dipendente con matricola {matricola or '(vuota)'} fra quelli del cliente scelto"
                )
            tipo = TIPI.get(_norm(v.get("Tipo")))
            if tipo is None:
                raise OperazioneNonValida(f"tipo sconosciuto: {v.get('Tipo')}")
            stato = STATI.get(_norm(v.get("Stato")) or _norm(StatoRichiesta.IN_ATTESA.label))
            if stato not in (StatoRichiesta.IN_ATTESA, StatoRichiesta.APPROVATA):
                riga.avviso = "saltata: si importano solo richieste in attesa o approvate"
                continue
            riga.approvata = stato == StatoRichiesta.APPROVATA
            causale = None
            if _norm(v.get("Causale")):
                causale = causali.get(_norm(v.get("Causale")))
                if causale is None:
                    raise OperazioneNonValida(f"causale sconosciuta: {v.get('Causale')}")
            ore = v.get("Ore")
            riga.dati = {
                "tipo": tipo.value,
                "dal": _data(v.get("Dal")),
                "al": _data(v.get("Al")),
                "ora": _ora(v.get("Ora")),
                "verso": VERSI.get(_norm(v.get("Manca")), ""),
                "ore": str(ore).replace(".", ",") if ore not in (None, "") else "",
                "causale": causale,
                "motivazione": str(v.get("Motivazione") or "").strip(),
                "risposta": str(v.get("Risposta") or "").strip(),
            }
            if riga.dati["dal"] is None:
                raise OperazioneNonValida("manca la data «Dal»")
            gia = Richiesta.objects.filter(
                dipendente=riga.dipendente,
                tipo=tipo,
                dal=riga.dati["dal"],
                stato__in=[StatoRichiesta.IN_ATTESA, StatoRichiesta.APPROVATA],
            )
            al = riga.dati["al"] if riga.dati["al"] != riga.dati["dal"] else None
            if gia.filter(al=al, ora=riga.dati["ora"]).exists():
                riga.avviso = "già presente: saltata"
        except OperazioneNonValida as exc:
            riga.errore = str(exc)
    return risultato


def importa(righe: list[RigaImportata], utente: Any) -> dict[str, int]:
    """Salva le righe valide (ognuna per conto suo: un errore su una riga non ferma le altre)."""
    conti = {"create": 0, "approvate": 0, "saltate": 0, "errori": 0}
    for riga in righe:
        if riga.errore or riga.avviso or riga.dipendente is None:
            conti["saltate" if riga.avviso else "errori"] += 1
            continue
        try:
            with transaction.atomic():
                dati = {k: v for k, v in riga.dati.items() if k != "risposta"}
                r = richieste.crea(riga.dipendente, dati, ufficio=utente)
                conti["create"] += 1
                if riga.approvata:
                    richieste.approva(r, utente, risposta=riga.dati.get("risposta", ""))
                    conti["approvate"] += 1
        except OperazioneNonValida as exc:
            riga.errore = str(exc)
            conti["errori"] += 1
    return conti


def modello() -> bytes:
    """Foglio vuoto con le colonne e un esempio per tipo."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Richieste"
    ws.append(COLONNE)
    for c in ws[1]:
        c.font = Font(bold=True)
    esempi = [
        ["00123", "Rossi", "Mario", "Ferie", "10/08/2027", "21/08/2027", "", "", None, "FER", "Approvata", "", ""],
        ["00123", "Rossi", "Mario", "Permesso a ore", "03/09/2027", "", "15:00", "", 2, "ROL", "In attesa", "", ""],
        ["00123", "Rossi", "Mario", "Mancata timbratura", "02/09/2027", "", "17:00", "Uscita", None, "", "", "", ""],
    ]
    for e in esempi:
        ws.append(e)
    ws.append([])
    ws.append(["Tipi: " + ", ".join(t.label for t in TipoRichiesta) + ". Stato vuoto = In attesa."])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
