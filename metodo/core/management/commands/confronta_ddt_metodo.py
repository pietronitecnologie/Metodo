"""Confronta i DDT del vecchio Metodo (v1) con quelli di Metodo v3, riga per riga, e dice perché un DDT inviato da
Metodo v1 non risulta (o risulta diverso) in v3. Legge Metodo v1 in sola lettura; non cambia niente.

    metodoconsole manage confronta_ddt_metodo --dal 2026-11-01
    metodoconsole manage confronta_ddt_metodo --dal 2026-11-01 --tutte     (anche le righe a posto)
"""

import datetime as dt
import os
from collections import Counter, defaultdict
from typing import Any

import psycopg
from django.core.management.base import BaseCommand, CommandError
from psycopg.rows import dict_row

from metodo.consegne.models import DDT, RigaConsegnata
from metodo.migrazione.importatore import _testo, numeri_metodo
from metodo.migrazione.models import Corrispondenza
from metodo.migrazione.riporto import Riporto
from metodo.ordini.models import Ordine, RigaOrdine

from .preleva_da_metodo import controlla_url


class Command(BaseCommand):
    help = "Confronta i DDT inviati dal vecchio Metodo con quelli di Metodo v3 (sola lettura)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--db", default=os.environ.get("METODO_DB_URL", ""), help="URL del database di Metodo v1")
        parser.add_argument("--dal", default="", help="Data dei DDT da cui partire (AAAA-MM-GG), di base 30 giorni fa")
        parser.add_argument("--tutte", action="store_true", help="Elenca anche le righe a posto")

    def handle(self, *args: Any, **opts: Any) -> None:
        if not opts["db"]:
            raise CommandError("Manca METODO_DB_URL (il database del vecchio Metodo).")
        controlla_url(opts["db"])
        try:
            dal = dt.date.fromisoformat(opts["dal"]) if opts["dal"] else dt.date.today() - dt.timedelta(days=30)
        except ValueError as exc:
            raise CommandError("Data non valida: AAAA-MM-GG.") from exc
        with psycopg.connect(opts["db"], row_factory=dict_row, connect_timeout=15) as c:
            c.execute("SET default_transaction_read_only = on")
            query = (
                'SELECT * FROM "Prod_documentitrasporto" WHERE inviato AND data_ddt >= %s ORDER BY data_ddt, no_ddt, id'
            )
            documenti = c.execute(query, (dal,)).fetchall()
        mappa = dict(
            Corrispondenza.objects.filter(
                tabella="Prod_documentitrasporto", id_metodo__in=[d["id"] for d in documenti]
            ).values_list("id_metodo", "id_locale")
        )
        rc_per_pk = RigaConsegnata.objects.select_related("ddt", "riga__ordine").in_bulk(list(mappa.values()))
        chiavi = {d["id"]: Riporto._chiave_record(d) for d in documenti}
        ordini = {
            (o.serie, o.numero, o.appendice, o.anno): o
            for o in Ordine.objects.filter(numero__in={k[1] for k in chiavi.values() if k})
        }
        righe: dict[int, list[RigaOrdine]] = defaultdict(list)
        for r in RigaOrdine.objects.filter(ordine__in=ordini.values()).select_related("consegnata__ddt"):
            righe[r.ordine_id].append(r)

        esiti: Counter[str] = Counter()
        per_ddt: dict[str, Counter[str]] = defaultdict(Counter)
        dettagli: list[str] = []
        for d in documenti:
            numero = f"{_testo(d.get('no_ddt'))}/{d['data_ddt']:%Y}"
            appendice = _testo(d.get("appendice"))
            rif = (
                f"DDT {numero} del {d['data_ddt']:%d/%m/%Y} · ordine "
                f"{_testo(d.get('serie'))}.{_testo(d.get('rif_ordine'))}"
                f"{('-' + appendice) if appendice not in ('', '0') else ''} "
                f"riga {_testo(d.get('n_riga'))} {_testo(d.get('articolo'))} × {d.get('qta')}"
            )
            rc = rc_per_pk.get(mappa.get(d["id"], 0))
            if rc is not None:
                if rc.ddt and rc.ddt.numero == _testo(d.get("no_ddt")):
                    esito = "ok: in v3 con lo stesso DDT"
                elif rc.ddt is None:
                    esito = "in v3 consegnata ma SENZA DDT (compare in Spedizioni → DDT)"
                else:
                    esito = f"in v3 con un ALTRO DDT ({rc.ddt.numero}/{rc.ddt.anno})"
            else:
                o = ordini.get(chiavi.get(d["id"]))  # type: ignore[arg-type]
                if o is None:
                    esito = "NON importata: ordine non presente in v3"
                else:
                    candidate = [
                        r
                        for r in righe[o.pk]
                        if _testo(d.get("n_riga")) in numeri_metodo(r.n_riga)
                        and r.articolo == _testo(d.get("articolo"))
                    ]
                    libere = [r for r in candidate if not hasattr(r, "consegnata")]
                    if not candidate:
                        esito = "NON importata: riga d'ordine non trovata in v3"
                    elif libere:
                        esito = "NON importata: la riga in v3 c'è ed è libera (rilanciare l'allineamento)"
                    else:
                        altri = ", ".join(
                            f"{r.n_riga}→{r.consegnata.ddt.numero if r.consegnata.ddt else 'senza DDT'}"
                            f" (qtà {r.consegnata.qta})"
                            for r in candidate
                        )
                        esito = f"NON importata: riga già consegnata in v3 con un'altra spedizione [{altri}]"
            chiave_esito = esito.split(" (")[0].split(" [")[0]
            esiti[chiave_esito] += 1
            per_ddt[numero][chiave_esito] += 1
            if opts["tutte"] or not esito.startswith("ok"):
                dettagli.append(f"  {rif}\n      → {esito}")

        self.stdout.write(f"Righe di DDT inviate da Metodo v1 dal {dal:%d/%m/%Y}: {len(documenti)}")
        for e, n in esiti.most_common():
            self.stdout.write(f"  {n:>5}  {e}")
        problemi = {k: v for k, v in per_ddt.items() if set(v) != {"ok: in v3 con lo stesso DDT"}}
        self.stdout.write(f"\nDDT con differenze: {len(problemi)} su {len(per_ddt)}")
        presenti = {f"{x.numero}/{x.anno}": x for x in DDT.objects.filter(anno__gte=dal.year).select_related("email")}
        for numero, c in sorted(problemi.items()):
            v3 = presenti.get(numero)
            if v3 is None:
                stato_v3 = "non c'è in v3"
            elif v3.email:
                stato_v3 = f"in v3, file tecnico {v3.email.get_stato_display()}"
            elif v3.origine == "MET":
                stato_v3 = "in v3, dal vecchio Metodo (file tecnico inviato da Metodo v1)"
            else:
                stato_v3 = "in v3, file tecnico non inviato da v3"
            self.stdout.write(f"  DDT {numero}: {dict(c)} · {stato_v3}")
        if dettagli:
            self.stdout.write("\nDettaglio:")
            self.stdout.write("\n".join(dettagli))
