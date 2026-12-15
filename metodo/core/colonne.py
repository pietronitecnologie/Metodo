"""Ordinamento e filtri dalle intestazioni delle tabelle, fatti dal server sull'intero elenco (non sulla sola pagina).

Nella tabella: ``data-dm-url="{{ request.get_full_path }}"`` sul ``<table>`` e ``data-dm-campo="nome"`` sulle colonne.
Nella vista: ``qs = colonne.applica(qs, request, {"nome": Colonna("campo__percorso"), ...})`` prima di paginare.

Parametri: ``ordina=nome`` (``-nome`` decrescente) e ``f_nome=testo``. Nel testo ``*`` è il jolly
(``*/11/*`` = tutte le date di novembre, ``AB*`` = che iniziano per AB); senza ``*`` basta che il testo sia contenuto.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.db.models import Case, F, Func, Q, QuerySet, TextField, Value, When
from django.db.models.functions import Cast, Coalesce, Concat, Right

PARAMETRO_ORDINE = "ordina"
PREFISSO_FILTRO = "f_"


@dataclass(frozen=True)
class Colonna:
    """Una colonna ordinabile e filtrabile.

    ``campo``: percorso del campo (per ordinare e, se ``testo`` manca, per filtrare).
    ``tipo``: ``"data"`` (gg/mm/aaaa), ``"dataora"`` (gg/mm/aaaa hh:mm), ``"numero"`` o ``"testo"``.
    ``scelte``: le choices del campo, per filtrare sull'etichetta mostrata («Chiuso») e non sul codice («CHI»).
    ``testo``: altri campi in cui cercare il testo filtrato (es. nome e cognome dell'utente).
    ``ordine``: altri campi con cui ordinare al posto di ``campo``.
    """

    campo: str
    tipo: str = "testo"
    scelte: Sequence[tuple[Any, Any]] | None = None
    testo: Sequence[str] = ()
    ordine: Sequence[str] = ()

    @classmethod
    def ordine_di(cls, prefisso: str = "") -> Colonna:
        """La colonna con il codice breve di un ordine (``40.0004300-2026``); ``prefisso`` es. ``"ordine__"``."""
        return cls(
            f"{prefisso}numero",
            tipo="ordine",
            ordine=[f"{prefisso}anno", f"{prefisso}serie", f"{prefisso}numero", f"{prefisso}appendice"],
        )


def _come_testo(percorso: str, tipo: str) -> Any:
    if tipo == "data":
        return Func(
            F(percorso), Value("DD/MM/YYYY", output_field=TextField()), function="to_char", output_field=TextField()
        )
    if tipo == "dataora":
        return Func(
            F(percorso),
            template=f"to_char(%(expressions)s AT TIME ZONE '{settings.TIME_ZONE}', 'DD/MM/YYYY HH24:MI')",
            output_field=TextField(),
        )
    if tipo == "ordine":  # come Ordine.codice_breve
        p = percorso.removesuffix("numero")
        appendice = Case(
            When(**{f"{p}appendice": ""}, then=Value("")),
            default=Concat(Value("-"), F(f"{p}appendice")),
            output_field=TextField(),
        )
        return Concat(
            Right(F(f"{p}serie"), 2),
            Value("."),
            F(f"{p}numero"),
            appendice,
            Value("-"),
            Cast(F(f"{p}anno"), TextField()),
            output_field=TextField(),
        )
    if tipo == "numero":
        # come lo mostra la pagina: virgola decimale
        return Func(
            Cast(F(percorso), TextField()), Value("."), Value(","), function="replace", output_field=TextField()
        )
    return Coalesce(Cast(F(percorso), TextField()), Value(""), output_field=TextField())


def regex_jolly(testo: str) -> str | None:
    """``*`` → qualsiasi sequenza di caratteri, sull'intero valore. ``None`` se il testo non ha jolly."""
    if "*" not in testo:
        return None
    return "^" + ".*".join(re.escape(p) for p in testo.split("*")) + "$"


def corrisponde(valore: str, testo: str) -> bool:
    """Lo stesso criterio del filtro, in Python (per gli elenchi già calcolati e per le scelte)."""
    valore, testo = (valore or "").strip().lower(), testo.strip().lower()
    regex = regex_jolly(testo)
    return bool(re.match(regex, valore, re.S)) if regex else testo in valore


def _filtro(colonna: Colonna, nome: str, testo: str) -> tuple[dict[str, Any], Q]:
    if colonna.scelte is not None:
        valori = [v for v, etichetta in colonna.scelte if corrisponde(str(etichetta), testo)]
        return {}, Q(**{f"{colonna.campo}__in": valori})
    regex = regex_jolly(testo)
    annotazioni: dict[str, Any] = {}
    q = Q()
    for i, percorso in enumerate([colonna.campo, *colonna.testo]):
        alias = f"_dm_f_{nome}_{i}"
        annotazioni[alias] = _come_testo(percorso, colonna.tipo if i == 0 else "testo")
        q |= Q(**{f"{alias}__iregex": regex}) if regex else Q(**{f"{alias}__icontains": testo})
    return annotazioni, q


def filtri_attivi(request: Any, colonne: dict[str, Colonna]) -> dict[str, str]:
    return {
        nome: v.strip()
        for nome in colonne
        if (v := request.GET.get(f"{PREFISSO_FILTRO}{nome}", "")) and v.strip() and v.strip() != "*"
    }


def ordine_chiesto(request: Any, colonne: Iterable[str]) -> tuple[str, bool] | None:
    valore = request.GET.get(PARAMETRO_ORDINE, "")
    nome = valore.lstrip("-")
    return (nome, valore.startswith("-")) if nome in colonne else None


def applica(qs: QuerySet[Any], request: Any, colonne: dict[str, Colonna]) -> QuerySet[Any]:
    """Filtri per colonna e ordinamento chiesti dall'utente; senza, l'ordine della vista resta quello."""
    for nome, testo in filtri_attivi(request, colonne).items():
        annotazioni, q = _filtro(colonne[nome], nome, testo)
        qs = qs.alias(**annotazioni).filter(q) if annotazioni else qs.filter(q)
    if chiesto := ordine_chiesto(request, colonne):
        nome, decrescente = chiesto
        c = colonne[nome]
        campi = list(c.ordine) or [c.campo]
        espressioni = [F(x).desc(nulls_last=True) if decrescente else F(x).asc(nulls_last=True) for x in campi]
        qs = qs.order_by(*espressioni, "-pk" if decrescente else "pk")
    return qs


def applica_elenco(
    elenco: list[Any], request: Any, chiavi: dict[str, Callable[[Any], Any]], testi: dict[str, Callable[[Any], str]]
) -> list[Any]:
    """Come ``applica`` per un elenco già calcolato (colonne che non sono campi, es. le ore dei ticket)."""
    for nome, testo in filtri_attivi(request, testi).items():
        elenco = [x for x in elenco if corrisponde(testi[nome](x), testo)]
    if chiesto := ordine_chiesto(request, chiavi):
        nome, decrescente = chiesto
        presenti = [x for x in elenco if chiavi[nome](x) is not None]
        mancanti = [x for x in elenco if chiavi[nome](x) is None]
        elenco = sorted(presenti, key=chiavi[nome], reverse=decrescente) + mancanti
    return elenco
