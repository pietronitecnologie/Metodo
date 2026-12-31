"""Menu laterale dell'applicazione: un'unica definizione, filtrata per i permessi dell'utente.

Ogni voce indica il nome dell'URL e le funzioni che la rendono visibile (basta una). La voce attiva
è quella il cui indirizzo è il prefisso più lungo dell'indirizzo della pagina.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

from django.urls import NoReverseMatch, reverse

from .permessi import F, ha_permesso


@dataclass(frozen=True)
class Voce:
    etichetta: str
    url: str
    permessi: tuple[str, ...] = ()
    solo_staff: bool = False


@dataclass(frozen=True)
class Sezione:
    titolo: str
    icona: str
    voci: tuple[Voce, ...] = field(default_factory=tuple)


MENU: tuple[Sezione, ...] = (
    Sezione(
        "Produzione",
        "produzione",
        (
            Voce("Elenco ordini", "ordini:lista", (F.ORDINI_VEDERE,)),
            Voce("Agenda pulsanti", "pianificazione:agenda_pulsanti", (F.AGENDA,)),
            Voce("Agenda ordini", "pianificazione:agenda", (F.AGENDA,)),
            Voce("Elenco articoli", "ordini:articoli", (F.ORDINI_VEDERE,)),
            Voce("Ticket", "ticket:lista", (F.TICKET_VEDERE, F.TICKET_GESTIRE)),
            Voce("Pianificazione", "pianificazione:pagina", (F.PIANIFICAZIONE,)),
            Voce("Tabulato settimanale", "pianificazione:tabulato_settimanale", (F.PIANIFICAZIONE,)),
        ),
    ),
    Sezione(
        "Spedizioni",
        "consegna",
        (
            Voce("Consegna", "consegne:pagina", (F.CONSEGNA,)),
            Voce("File tecnico", "consegne:ddt", (F.DDT,)),
            Voce("Bolle di trasporto", "consegne:bolle", (F.DDT,)),
            Voce("Numerazione delle bolle", "consegne:numerazioni_bolle", (F.DDT_NUMERAZIONI,)),
        ),
    ),
    Sezione(
        "Magazzino",
        "magazzino",
        (
            Voce("Richiesta materiali", "magazzino:richieste", (F.MAGAZZINO_RICHIESTE,)),
            Voce("Inventario", "magazzino:inventario", (F.MAGAZZINO_INVENTARIO,)),
            Voce("Distinte base", "magazzino:distinte", (F.MAGAZZINO_DISTINTE,)),
            Voce("DDT in ingresso", "magazzino:ddt_lista", (F.MAGAZZINO_DDT,)),
            Voce("Importa DDT da file", "magazzino:ddt_importa", (F.MAGAZZINO_DDT,)),
            Voce("Materiali in ingresso", "magazzino:materiali", (F.MAGAZZINO_DDT,)),
            Voce("Componenti", "magazzino:componenti", (F.MAGAZZINO_ANAGRAFICHE,)),
            Voce("Articoli finiti", "magazzino:articoli", (F.MAGAZZINO_ANAGRAFICHE,)),
        ),
    ),
    Sezione(
        "Tracciature",
        "tracciatura",
        (
            # Tracciatura configurabile: controlli qualità, lotti, operazioni, foto e documenti.
            Voce("Nuova tracciatura", "tracciatura:nuova", (F.TRACCIATURA_REGISTRA,)),
            Voce("Tracciature", "tracciatura:elenco", (F.TRACCIATURA_VEDERE,)),
            Voce("Modelli di tracciatura", "tracciatura:modelli", (F.TRACCIATURA_CONFIGURA,)),
        ),
    ),
    Sezione(
        "Timbrature",
        "timbrature",
        (
            Voce("Presenze", "timbrature:presenze", (F.TIMBRATURE_VEDERE,)),
            Voce("In impianto ora", "timbrature:in_impianto", (F.TIMBRATURE_VEDERE,)),
            Voce("Cartellino", "timbrature:cartellino", (F.TIMBRATURE_VEDERE,)),
            Voce("Timbrature e correzioni", "timbrature:timbrature", (F.TIMBRATURE_VEDERE,)),
            Voce("Costi per reparto", "timbrature:costi", (F.TIMBRATURE_COSTI,)),
            Voce("Lavoratori", "timbrature:lavoratori", (F.TIMBRATURE_VEDERE,)),
            Voce("Postazioni", "timbrature:postazioni", (F.TIMBRATURE_GESTIRE,)),
        ),
    ),
    Sezione(
        "Risorse umane",
        "persone",
        (
            Voce(
                "Cruscotto e scadenze",
                "personale:pagina",
                (F.PERSONALE_GESTIRE, F.PERSONALE_CALENDARIO, F.PERSONALE_RICHIESTE),
            ),
            Voce("Ferie, permessi e giustificativi", "personale:richieste", (F.PERSONALE_RICHIESTE,)),
            Voce("Calendario ferie e permessi", "personale:calendario_ferie", (F.PERSONALE_RICHIESTE,)),
            Voce("Dipendenti", "personale:dipendenti", (F.PERSONALE_GESTIRE,)),
            Voce("Documenti e cedolini", "personale:documenti", (F.PERSONALE_GESTIRE,)),
            Voce("Carica cedolini", "personale:carica", (F.PERSONALE_GESTIRE,)),
            Voce("Scadenzario", "personale:scadenze", (F.PERSONALE_GESTIRE,)),
            Voce("Calendario amministrativo", "personale:calendario", (F.PERSONALE_CALENDARIO,)),
            Voce("Tracce di lettura", "personale:tracce", (F.PERSONALE_TRACCE,)),
            Voce("Categorie e tipi di scadenza", "personale:tabelle", (F.PERSONALE_GESTIRE,)),
        ),
    ),
    Sezione(
        "Report",
        "report",
        (
            Voce("Dashboard", "report:dashboard", (F.REPORT_DASHBOARD,)),
            Voce("Produttività", "report:produttivita", (F.REPORT_PRODUTTIVITA,)),
            Voce("Materiale per reparto", "report:materiale", (F.REPORT_MATERIALE,)),
            Voce("In scadenza e consegnato per settimana", "report:settimane", (F.REPORT_MATERIALE,)),
            Voce("Efficienza per reparto", "report:efficienza_reparti", (F.REPORT_PRODUTTIVITA,)),
            Voce("Puntualità e arretrato", "report:puntualita", (F.REPORT_PRODUTTIVITA,)),
            Voce("Ore per lavoratore", "report:ore_lavoratori", (F.TIMBRATURE_VEDERE,)),
            Voce("Controllo prezzi", "report:prezzi", (F.REPORT_PREZZI,)),
            Voce("Dati per fatturazione", "report:fatturazione", (F.REPORT_FATTURAZIONE,)),
        ),
    ),
    Sezione(
        "Utilità",
        "utilita",
        (
            Voce("Importazione ordini", "importazione:pagina", (F.IMPORTAZIONE, F.ORDINE_MANUALE)),
            Voce("Errori di importazione", "importazione:problemi", (F.UTILITA_ERRORI_IMPORTAZIONE,)),
            Voce("Registro attività", "registro:pagina", (F.UTILITA_REGISTRO,)),
            Voce("Ristampa etichette da DDT", "utilita:ristampa_etichette", (F.UTILITA_RISTAMPA_ETICHETTE,)),
            Voce("Gestione annunci", "utilita:annunci", (F.UTILITA_ANNUNCI,)),
            Voce("Scorporazione di massa", "utilita:scorporazione", (F.UTILITA_SCORPORAZIONE,)),
            Voce("Cambia ordine", "utilita:cambia_ordine_cerca", (F.UTILITA_CAMBIA_ORDINE,)),
            Voce("Reparto degli articoli", "utilita:reparti_articoli", (F.UTILITA_REPARTI_ARTICOLI,)),
        ),
    ),
    Sezione(
        "Amministrazione",
        "impostazioni",
        (
            Voce("Configurazione", "configurazione:pagina", (F.CONFIGURAZIONE,)),
            Voce("Lavori e report programmati", "registro:lavori", (F.CONFIGURAZIONE,)),
            Voce("Aggiornamenti del client", "client:versioni", (F.CONFIGURAZIONE,)),
            Voce("Utenti e permessi", "utenti:lista", (F.UTENTI_VEDERE, F.UTENTI_GESTIRE, F.UTENTI_PERMESSI)),
            Voce("Reparti", "reparti:lista", (F.REPARTI,)),
            Voce("Clienti committenti", "committenti:lista", (F.COMMITTENTI,)),
            Voce("Funzioni e clienti", "committenti:funzioni_clienti", (F.COMMITTENTI,)),
            Voce("Admin tecnico (Django)", "admin:index", solo_staff=True),
        ),
    ),
)


# Metodo v3: sezioni i cui dati cambiano con il cliente committente. Per chi lavora con più clienti la tendina di
# queste sezioni si divide in colonne, una per cliente, ognuna con le sole funzioni attive per quel cliente.
SEZIONI_PER_CLIENTE = ("Produzione", "Spedizioni", "Magazzino", "Tracciature", "Timbrature", "Report", "Utilità")


def menu_utente(
    user: Any,
    percorso: str,
    postazione: Any = None,
    committenti: list[Any] | None = None,
    clienti: list[Any] | None = None,
    corrente: Any = None,
) -> dict[str, Any]:
    """Sezioni e voci visibili all'utente, con la voce attiva segnata.

    ``postazione``: la postazione di timbratura a cui è associato questo PC; se c'è, in Timbrature compare
    «Timbra» per chiunque usi il PC (la timbratura non richiede permessi: identifica il codice personale).
    ``committenti``: quelli su cui l'utente sta lavorando; le funzioni spente per tutti loro non compaiono.
    ``clienti``: tutti i committenti dell'utente; se sono più di uno le sezioni di ``SEZIONI_PER_CLIENTE`` hanno
    i ``gruppi`` (uno per cliente): ogni voce passa a quel cliente e apre la pagina. ``corrente``: il cliente
    scelto in alto (None = tutti)."""
    from metodo.committenti import funzioni

    if not getattr(user, "is_authenticated", False):
        return {"sezioni": [], "attiva": None}
    dividi = bool(clienti) and len(clienti) > 1
    sezioni: list[dict[str, Any]] = []
    attiva: dict[str, Any] | None = None

    def candidata(voce: dict[str, Any]) -> None:
        # La radice di un'app ("/ordini/") vale anche per le sue sottopagine, ma perde contro
        # una voce più specifica ("/ordini/agenda/").
        nonlocal attiva
        if percorso.startswith(voce["percorso"]) and (
            attiva is None or len(voce["percorso"]) > len(attiva["percorso"])
        ):
            attiva = voce

    for s in MENU:
        voci = []
        gruppi = []
        visibili = []
        for v in s.voci:
            # L'admin di Django serve solo per interventi tecnici: lo vede solo il superuser.
            visibile = user.is_superuser if v.solo_staff else ha_permesso(user, *v.permessi)
            if not visibile:
                continue
            try:
                url = reverse(v.url)
            except NoReverseMatch:
                continue
            visibili.append((v, url))
        if dividi and s.titolo in SEZIONI_PER_CLIENTE:
            for c in clienti or []:
                voci_cliente = []
                for v, url in visibili:
                    if not funzioni.attiva(c, v.url):
                        continue
                    voce = {
                        "etichetta": v.etichetta,
                        "url": f"{reverse('committenti:apri', args=[c.pk])}?{urlencode({'a': url})}",
                        "percorso": url,
                        "attiva": False,
                        "sezione": s.titolo,
                        "committente": c,
                    }
                    if corrente is not None and c.pk == corrente.pk:
                        candidata(voce)
                    voci_cliente.append(voce)
                if voci_cliente:
                    gruppi.append({"committente": c, "voci": voci_cliente})
                    voci += voci_cliente
        else:
            for v, url in visibili:
                if committenti and not funzioni.attiva_per_qualcuno(committenti, v.url):
                    continue
                voce = {"etichetta": v.etichetta, "url": url, "percorso": url, "attiva": False, "sezione": s.titolo}
                candidata(voce)
                voci.append(voce)
        if s.titolo == "Timbrature" and postazione is not None:
            url = reverse("timbrature:timbra_qui")
            timbra = {"etichetta": f"Timbra · {postazione.nome}", "url": url, "percorso": url, "attiva": False}
            voci.insert(0, {**timbra, "sezione": s.titolo})
            if gruppi:
                gruppi.insert(0, {"committente": None, "voci": [timbra]})
        if voci:
            sezioni.append({"titolo": s.titolo, "icona": s.icona, "voci": voci, "gruppi": gruppi})
    if attiva is not None:
        attiva["attiva"] = True
    for s in sezioni:
        s["aperta"] = any(v["attiva"] for v in s["voci"]) or (
            bool(s["gruppi"]) and corrente is None and any(percorso.startswith(v["percorso"]) for v in s["voci"])
        )
    return {"sezioni": sezioni, "attiva": attiva}
