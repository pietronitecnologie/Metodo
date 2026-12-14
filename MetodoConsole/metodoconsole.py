#!/usr/bin/env python3
"""MetodoConsole: diagnostica del server e gestione di Metodo v2 (Docker Compose su Debian/Ubuntu).

Diagnostica a tutto tondo di qualunque server, per aree che si attivano da sole (vedi controlli/): sistema,
sicurezza, web (nginx/Apache e certificati), posta, database installati sul server, applicazioni Django senza
container, Docker; in più, se c'è, Metodo v2: stato dei servizi, backup / verifica / ripristino del database
PostgreSQL e dei file caricati, aggiornamento, prelievo e allineamento dal vecchio Metodo, avvisi via email.
Solo libreria standard di Python (3.10 o più recente: Debian 12, Ubuntu 22.04 e successivi).

    metodoconsole stato
    metodoconsole diagnostica [--area posta web …] [--json]   (--elenco: aree trovate sul server)
    metodoconsole backup [--nota TESTO]
    metodoconsole ripristina NOME
    metodoconsole prelievo avvia    (dati da Metodo: verifica | avvia | stato | log | ferma)
    metodoconsole allinea v3        (coesistenza: dati nuovi da Metodo v1 verso v3, ordini vivi riallineati)
    metodoconsole allinea v1        (dopo il passaggio: da v3 verso Metodo v1, che resta in consultazione)
    metodoconsole v1 stato          (vecchio Metodo: backup | elenco | ripristina | passa-a-v3 | torna-a-v1 | elimina)
    metodoconsole                   (da un terminale: interfaccia a schermo intero, anche via SSH)
    metodoconsole --help            (tutti i comandi)

Configurazione: /etc/metodoconsole/metodoconsole.conf (vedi metodoconsole.conf.example).
"""

from __future__ import annotations

import argparse
import configparser
import contextlib
import datetime as dt
import fcntl
import getpass
import hashlib
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Il pacchetto dei controlli sta accanto a questo file (anche quando lo si lancia dal collegamento in /usr/local/bin).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from controlli import AREE, NOMI_GRUPPI, Contesto, esegui_aree, rilevate
from controlli.base import ATTENZIONE, ERRORE, GRAVITA, OK, Esito

VERSIONE = "1.2.0"
CONF_PREDEFINITA = "/etc/metodoconsole/metodoconsole.conf"
SERVIZI = ("db", "redis", "web", "worker", "beat")
FORMATO_NOME = "%Y%m%d-%H%M%S"


class Errore(Exception):
    """Errore da mostrare all'utente così com'è (senza traceback)."""


# ================================================================================================ output
COLORE = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
_TINTE = {OK: "32", ATTENZIONE: "33", ERRORE: "31", "titolo": "1", "tenue": "2"}


def tinta(testo: str, tipo: str) -> str:
    return f"\033[{_TINTE[tipo]}m{testo}\033[0m" if COLORE else testo


def info(testo: str) -> None:
    print(testo, flush=True)


def passo(testo: str) -> None:
    print(tinta("» ", "titolo") + testo, flush=True)


def avviso(testo: str) -> None:
    print(tinta("! " + testo, ATTENZIONE), file=sys.stderr, flush=True)


ETICHETTA = {OK: "OK ", ATTENZIONE: "!! ", ERRORE: "ERR"}


def stampa_esiti(esiti: list[Esito]) -> None:
    gruppo = None
    for e in esiti:
        if e.gruppo != gruppo:
            gruppo = e.gruppo
            info(tinta("\n" + NOMI_GRUPPI.get(gruppo, gruppo), "titolo"))
        info(f"  {tinta(ETICHETTA[e.esito], e.esito)}  {e.nome:<34} {e.dettaglio}")


def peggiore(esiti: list[Esito]) -> str:
    return max((e.esito for e in esiti), key=GRAVITA.__getitem__, default=OK)


def misura(n: float) -> str:
    for unita in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unita == "TB":
            return f"{n:.0f} {unita}" if unita in ("B", "KB") else f"{n:.1f} {unita}"
        n /= 1024
    return str(n)


def eta(secondi: float) -> str:
    if secondi < 3600:
        return f"{secondi / 60:.0f} min"
    if secondi < 172800:
        return f"{secondi / 3600:.0f} ore"
    return f"{secondi / 86400:.0f} giorni"


# ========================================================================================= configurazione
@dataclass
class Conf:
    cartella: Path = Path("/opt/metodo")
    file_compose: list[str] = field(default_factory=lambda: ["compose.yaml"])
    progetto: str = ""
    url_pubblico: str = ""
    db_nome: str = "metodo"
    db_utente: str = "metodo"
    backup_cartella: Path = Path("/var/backups/metodo")
    conserva_giornalieri: int = 1
    conserva_settimanali: int = 3
    conserva_mensili: int = 1
    backup_massima_eta_ore: int = 26
    copia_remota: str = ""
    spazio_minimo_gb: float = 5.0
    avvisi_email: bool = True
    avvisi_ripeti_ore: int = 6
    cartella_stato: Path = Path("/var/lib/metodoconsole")
    avvisi_destinatari: list[str] = field(default_factory=list)
    avvisi_livello: str = ATTENZIONE  # da che livello parte l'email
    # Tutto il file: le aree di diagnostica leggono le loro sezioni ([diagnostica], [posta], [web], [app:…]).
    ini: configparser.ConfigParser = field(default_factory=configparser.ConfigParser)


def leggi_conf(percorso: str | None) -> Conf:
    c = Conf()
    p = Path(percorso or os.environ.get("METODOCONSOLE_CONF") or CONF_PREDEFINITA)
    if not p.exists():
        if percorso:
            raise Errore(f"File di configurazione non trovato: {p}")
        return c
    ini = configparser.ConfigParser()
    ini.read(p, encoding="utf-8")
    c.ini = ini
    # [dumetodo]: nome della sezione prima della rinomina in Metodo v2 (ancora accettato).
    sezione = "metodo" if ini.has_section("metodo") or not ini.has_section("dumetodo") else "dumetodo"
    d, b, a = (ini[x] if ini.has_section(x) else {} for x in (sezione, "backup", "avvisi"))
    c.cartella = Path(d.get("cartella", str(c.cartella)))
    c.file_compose = d.get("file_compose", "compose.yaml").split()
    c.progetto = d.get("progetto", "")
    c.url_pubblico = d.get("url_pubblico", "").strip().rstrip("/")
    if c.url_pubblico and "://" not in c.url_pubblico:  # «metodo2.esempio.it» → https://metodo2.esempio.it
        c.url_pubblico = "https://" + c.url_pubblico
    c.db_nome = d.get("db_nome", c.db_nome)
    c.db_utente = d.get("db_utente", c.db_utente)
    c.backup_cartella = Path(b.get("cartella", str(c.backup_cartella)))
    c.conserva_giornalieri = int(b.get("conserva_giornalieri", c.conserva_giornalieri))
    c.conserva_settimanali = int(b.get("conserva_settimanali", c.conserva_settimanali))
    c.conserva_mensili = int(b.get("conserva_mensili", c.conserva_mensili))
    c.backup_massima_eta_ore = int(b.get("massima_eta_ore", c.backup_massima_eta_ore))
    c.copia_remota = b.get("copia_remota", "").strip()
    c.spazio_minimo_gb = float(b.get("spazio_minimo_gb", c.spazio_minimo_gb))
    c.avvisi_email = a.get("email", "si").strip().lower() in ("si", "sì", "yes", "true", "1")
    c.avvisi_ripeti_ore = int(a.get("ripeti_ore", c.avvisi_ripeti_ore))
    c.cartella_stato = Path(a.get("cartella_stato", str(c.cartella_stato)))
    c.avvisi_destinatari = [x for x in re.split(r"[\s,;]+", a.get("destinatari", "")) if x]
    c.avvisi_livello = ERRORE if a.get("livello", "").strip().lower() == ERRORE else ATTENZIONE
    return c


# ================================================================================================ docker
def esegui(
    cmd: list[str],
    *,
    entrata: Any = None,
    uscita: Any = subprocess.PIPE,
    controlla: bool = True,
    timeout: float | None = None,
    testo: bool = True,
    ambiente: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    try:
        r = subprocess.run(
            cmd,
            stdin=entrata,
            stdout=uscita,
            # Con uscita=None (comandi lunghi) anche gli avanzamenti di docker vanno direttamente a schermo.
            stderr=None if uscita is None else subprocess.PIPE,
            text=testo,
            timeout=timeout,
            env={**os.environ, **(ambiente or {})},
        )
    except FileNotFoundError:
        raise Errore(f"Comando non trovato: {cmd[0]}") from None
    except subprocess.TimeoutExpired:
        raise Errore(f"Tempo scaduto: {' '.join(cmd[:4])}…") from None
    if controlla and r.returncode != 0:
        err = r.stderr.decode(errors="replace") if isinstance(r.stderr, bytes) else (r.stderr or "")
        raise Errore(f"{' '.join(cmd[:6])} non riuscito (codice {r.returncode}): {(err or '').strip()[-800:]}")
    return r


class Compose:
    def __init__(self, conf: Conf) -> None:
        self.conf = conf

    def base(self) -> list[str]:
        cmd = ["docker", "compose", "--project-directory", str(self.conf.cartella)]
        for f in self.conf.file_compose:
            cmd += ["-f", str(self.conf.cartella / f)]
        if self.conf.progetto:
            cmd += ["-p", self.conf.progetto]
        return cmd

    def __call__(self, *argomenti: str, **kw: Any) -> subprocess.CompletedProcess:
        return esegui(self.base() + list(argomenti), **kw)

    def exec(self, servizio: str, *cmd: str, **kw: Any) -> subprocess.CompletedProcess:
        return self("exec", "-T", servizio, *cmd, **kw)

    def servizi(self) -> dict[str, dict[str, Any]]:
        """Stato dei container: nome servizio -> {State, Health, Status, ...}."""
        r = self("ps", "--all", "--format", "json", controlla=False, timeout=30)
        if r.returncode != 0:
            raise Errore(f"docker compose non risponde: {r.stderr.strip()[-400:]}")
        righe = r.stdout.strip()
        if not righe:
            return {}
        elementi = (
            json.loads(righe) if righe.startswith("[") else [json.loads(x) for x in righe.splitlines() if x.strip()]
        )
        # Il container del prelievo (docker compose run) usa l'immagine di «web»: non va confuso con il servizio.
        return {e["Service"]: e for e in elementi if not str(e.get("Name", "")).endswith("-prelievo")}

    def manage(self, *argomenti: str, **kw: Any) -> subprocess.CompletedProcess:
        return self.exec("web", "python", "manage.py", *argomenti, **kw)

    def attendi_sani(self, servizi: tuple[str, ...] = ("db", "web"), secondi: int = 180) -> bool:
        fine = time.time() + secondi
        while time.time() < fine:
            s = self.servizi()
            if all(
                s.get(x, {}).get("State") == "running" and s.get(x, {}).get("Health", "healthy") in ("healthy", "")
                for x in servizi
            ):
                return True
            time.sleep(3)
        return False


# ============================================================================================== diagnostica
def controlli_server(conf: Conf, dc: Compose) -> list[Esito]:
    esiti: list[Esito] = []
    agg = esiti.append

    r = esegui(["docker", "info", "--format", "{{.ServerVersion}}|{{.DockerRootDir}}"], controlla=False, timeout=20)
    if r.returncode != 0:
        agg(Esito("Docker", ERRORE, "il servizio Docker non risponde (systemctl status docker)"))
        return esiti
    versione_docker, radice_docker = r.stdout.strip().split("|", 1)
    agg(Esito("Docker", OK, f"versione {versione_docker}"))

    if not (conf.cartella / conf.file_compose[0]).exists():
        agg(
            Esito(
                "Installazione",
                ERRORE,
                f"{conf.cartella / conf.file_compose[0]} non trovato (vedi [metodo] cartella)",
            )
        )
        return esiti
    env = conf.cartella / ".env"
    if not env.exists():
        agg(Esito("File .env", ERRORE, f"{env} mancante"))
    elif env.stat().st_mode & 0o077:
        agg(Esito("File .env", ATTENZIONE, f"contiene password ma è leggibile da altri utenti: chmod 600 {env}"))
    else:
        agg(Esito("File .env", OK, "presente, permessi 600"))

    try:
        servizi = dc.servizi()
    except Errore as exc:
        agg(Esito("Servizi", ERRORE, str(exc)))
        return esiti
    for nome in SERVIZI:
        s = servizi.get(nome)
        if s is None:
            agg(Esito(f"Servizio {nome}", ERRORE, "non creato (metodoconsole avvia)"))
            continue
        stato, salute = s.get("State", "?"), s.get("Health", "")
        riavvii = _riavvii(s.get("Name", ""))
        dettaglio = s.get("Status", stato) + (f", {riavvii} riavvii" if riavvii else "")
        if stato != "running" or salute == "unhealthy":
            agg(Esito(f"Servizio {nome}", ERRORE, dettaglio))
        elif salute == "starting" or riavvii > 3:
            agg(Esito(f"Servizio {nome}", ATTENZIONE, dettaglio))
        else:
            agg(Esito(f"Servizio {nome}", OK, dettaglio))
    migrate = servizi.get("migrate")
    if migrate and migrate.get("State") == "exited" and migrate.get("ExitCode", 0) not in (0, None):
        agg(
            Esito(
                "Migrazione all'avvio",
                ERRORE,
                f"terminata con codice {migrate.get('ExitCode')}: metodoconsole log migrate",
            )
        )

    if servizi.get("web", {}).get("State") == "running":
        agg(_salute_web(dc))
        agg(_errori_nei_log(dc))
    if conf.url_pubblico:
        agg(_url_pubblico(conf.url_pubblico))

    for etichetta, percorso in (  # il disco di sistema e gli altri sono nell'area «sistema»
        ("Disco Docker", radice_docker),
        ("Disco backup", str(conf.backup_cartella)),
    ):
        p = Path(percorso)
        while not p.exists() and p != p.parent:
            p = p.parent
        u = shutil.disk_usage(p)
        libero = u.free / u.total
        esito = (
            ERRORE
            if libero < 0.05 or u.free < 1 << 30
            else ATTENZIONE
            if libero < 0.15 or u.free < conf.spazio_minimo_gb * (1 << 30)
            else OK
        )
        agg(Esito(etichetta, esito, f"{misura(u.free)} liberi su {misura(u.total)} ({libero:.0%}) — {p}"))

    agg(_ultimo_backup(conf))
    prelievo = descrivi_prelievo(stato_container(nome_prelievo(conf)))
    if prelievo is not None:
        agg(prelievo)
    return esiti


def _riavvii(container: str) -> int:
    if not container:
        return 0
    r = esegui(["docker", "inspect", "--format", "{{.RestartCount}}", container], controlla=False, timeout=15)
    try:
        return int(r.stdout.strip())
    except ValueError:
        return 0


def _salute_web(dc: Compose) -> Esito:
    script = (
        "import json,urllib.request\n"
        "try:\n r=urllib.request.urlopen('http://127.0.0.1:8000/salute/',timeout=10);print(r.read().decode())\n"
        "except urllib.error.HTTPError as e:print(e.read().decode())\n"
    )
    r = dc.exec("web", "python", "-c", script, controlla=False, timeout=30)
    try:
        dati = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return Esito("Risposta web (/salute/)", ERRORE, (r.stderr or r.stdout or "nessuna risposta").strip()[-200:])
    if dati.get("stato") != "ok":
        guasti = ", ".join(k for k, v in dati.get("componenti", {}).items() if not v)
        return Esito("Risposta web (/salute/)", ERRORE, f"non rispondono: {guasti}")
    return Esito("Risposta web (/salute/)", OK, f"versione {dati.get('versione', '?')}")


def _errori_nei_log(dc: Compose) -> Esito:
    r = dc("logs", "--since", "1h", "--no-color", "web", "worker", "beat", controlla=False, timeout=60)
    righe = (r.stdout or "").splitlines()
    errori = [x for x in righe if "Traceback" in x or " ERROR" in x or "CRITICAL" in x]
    if not errori:
        return Esito("Errori nei log (1 ora)", OK, "nessuno")
    return Esito("Errori nei log (1 ora)", ATTENZIONE, f"{len(errori)} righe: metodoconsole log --errori")


def _url_pubblico(url: str) -> Esito:
    import urllib.request

    try:
        r = urllib.request.urlopen(url + "/salute/", timeout=15)  # noqa: S310 - indirizzo dalla configurazione
        dati = json.loads(r.read().decode())
        esito = OK if dati.get("stato") == "ok" else ERRORE
        dettaglio = f"{url} risponde"
    except Exception as exc:
        return Esito("Indirizzo pubblico", ERRORE, f"{url}: {exc}")
    parti = urllib.parse.urlsplit(url)
    if parti.scheme == "https":
        giorni = _giorni_certificato(parti.hostname or "", parti.port or 443)
        if giorni is not None:
            dettaglio += f", certificato valido ancora {giorni} giorni"
            if giorni < 7:
                esito = ERRORE
            elif giorni < 21 and esito == OK:
                esito = ATTENZIONE
    return Esito("Indirizzo pubblico", esito, dettaglio)


def _giorni_certificato(host: str, porta: int) -> int | None:
    try:
        contesto = ssl.create_default_context()
        with (
            socket.create_connection((host, porta), timeout=10) as s,
            contesto.wrap_socket(s, server_hostname=host) as t,
        ):
            scadenza = ssl.cert_time_to_seconds(t.getpeercert()["notAfter"])
        return int((scadenza - time.time()) // 86400)
    except Exception:
        return None


def _ultimo_backup(conf: Conf) -> Esito:
    elenco = elenca_backup(conf)
    if not elenco:
        return Esito("Ultimo backup", ERRORE, f"nessun backup in {conf.backup_cartella}")
    ultimo = elenco[0]
    ore = (time.time() - ultimo.quando.timestamp()) / 3600
    esito = (
        OK if ore <= conf.backup_massima_eta_ore else ATTENZIONE if ore <= conf.backup_massima_eta_ore * 2 else ERRORE
    )
    return Esito("Ultimo backup", esito, f"{ultimo.nome}, {eta(ore * 3600)} fa, {misura(ultimo.dimensione)}")


def controlli_app(dc: Compose) -> list[Esito]:
    r = dc.manage("diagnostica", "--json", controlla=False, timeout=120)
    try:
        dati = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return [Esito("Diagnostica applicazione", ERRORE, (r.stderr or "nessuna risposta").strip()[-300:], "app")]
    return [Esito(c["nome"], c["esito"], c["dettaglio"], "app") for c in dati["controlli"]]


def metodo_installato(conf: Conf) -> bool:
    return (conf.cartella / conf.file_compose[0]).exists()


def aree_disponibili(conf: Conf) -> list[str]:
    """Le aree che la diagnostica controlla su questo server (Metodo v2 compreso, se c'è)."""
    return (["metodo"] if metodo_installato(conf) else []) + rilevate(Contesto(conf.ini))


def diagnostica_completa(conf: Conf, dc: Compose, aree: list[str] | None = None) -> list[Esito]:
    """Metodo v2 (se installato) e tutte le aree trovate sul server; con ``aree`` solo quelle."""
    scelte = list(aree or [])
    esiti: list[Esito] = []
    if (not scelte or "metodo" in scelte) and metodo_installato(conf):
        esiti += controlli_server(conf, dc)
        if any(e.nome == "Servizio web" and e.esito != ERRORE for e in esiti) or any(
            e.nome == "Risposta web (/salute/)" and e.esito == OK for e in esiti
        ):
            esiti += controlli_app(dc)
    altre = [a for a in scelte if a != "metodo"]
    if not scelte or altre:
        esiti += esegui_aree(Contesto(conf.ini), altre or None)
    return esiti


# ================================================================================================= backup
@dataclass
class Backup:
    nome: str
    percorso: Path
    quando: dt.datetime
    dimensione: int
    manifesto: dict[str, Any]


def elenca_backup(conf: Conf) -> list[Backup]:
    risultato = []
    if not conf.backup_cartella.is_dir():
        return []
    for p in conf.backup_cartella.iterdir():
        m = p / "manifesto.json"
        if not p.is_dir() or not m.exists():
            continue
        try:
            manifesto = json.loads(m.read_text(encoding="utf-8"))
            quando = dt.datetime.strptime(p.name[:15], FORMATO_NOME)
        except (ValueError, OSError):
            continue
        dimensione = sum(f.stat().st_size for f in p.iterdir() if f.is_file())
        risultato.append(Backup(p.name, p, quando, dimensione, manifesto))
    return sorted(risultato, key=lambda b: b.quando, reverse=True)


def trova_backup(conf: Conf, nome: str) -> Backup:
    elenco = elenca_backup(conf)
    if nome == "ultimo" and elenco:
        return elenco[0]
    for b in elenco:
        if b.nome == nome:
            return b
    # Anche solo l'inizio del nome (la data) o una parte della nota, purché indichi un solo backup.
    trovati = [b for b in elenco if b.nome.startswith(nome)] or [b for b in elenco if nome in b.nome]
    if len(trovati) == 1:
        return trovati[0]
    if trovati:
        raise Errore(f"«{nome}» indica {len(trovati)} backup: " + ", ".join(b.nome for b in trovati[:5]))
    raise Errore(f"Backup «{nome}» non trovato in {conf.backup_cartella} (metodoconsole backup-elenco)")


def impronta(percorso: Path) -> str:
    h = hashlib.sha256()
    with open(percorso, "rb") as f:
        for blocco in iter(lambda: f.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()


@contextlib.contextmanager
def lucchetto(conf: Conf, nome: str):
    """Un solo backup / ripristino / aggiornamento alla volta."""
    conf.cartella_stato.mkdir(parents=True, exist_ok=True)
    with open(conf.cartella_stato / f"{nome}.lock", "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Errore("Un'altra operazione di MetodoConsole è in corso: riprova tra poco.") from None
        yield


def versione_codice(conf: Conf) -> str:
    r = esegui(["git", "-C", str(conf.cartella), "rev-parse", "--short", "HEAD"], controlla=False, timeout=10)
    return r.stdout.strip() if r.returncode == 0 else "sconosciuta"


IMMAGINE = "metodo:locale"  # compose.yaml: l'immagine di web, worker, beat e migrate


def versione_immagine() -> str | None:
    """Versione con cui è stata costruita l'immagine di Metodo v2 (None se non c'è o non si sa)."""
    r = esegui(
        ["docker", "image", "inspect", IMMAGINE, "--format", "{{range .Config.Env}}{{println .}}{{end}}"],
        controlla=False,
        timeout=20,
    )
    for riga in r.stdout.splitlines() if r.returncode == 0 else []:
        if riga.startswith("METODO_VERSIONE="):
            v = riga.split("=", 1)[1].strip()
            return None if v in ("", "sconosciuta") else v
    return None


def controlla_immagine(conf: Conf) -> None:
    """Errore chiaro se il codice è stato aggiornato (git pull) ma l'immagine Docker no."""
    immagine, codice = versione_immagine(), versione_codice(conf)
    if immagine and codice != "sconosciuta" and not codice.startswith(immagine) and not immagine.startswith(codice):
        raise Errore(
            f"Il codice è aggiornato ({codice}) ma Metodo v2 gira ancora sulla versione {immagine}: "
            "ricostruiscilo con «sudo metodoconsole aggiorna» (o «metodoconsole avvia --ricostruisci»)."
        )


def esegui_backup(conf: Conf, dc: Compose, nota: str = "", *, con_file: bool = True) -> Backup:
    servizi = dc.servizi()
    if servizi.get("db", {}).get("State") != "running":
        raise Errore("Il database non è in esecuzione: impossibile fare il backup (metodoconsole avvia).")
    adesso = dt.datetime.now()
    suffisso = "".join(c if c.isalnum() or c in "-_" else "-" for c in nota.strip())[:40]
    nome = adesso.strftime(FORMATO_NOME) + (f"-{suffisso}" if suffisso else "")
    conf.backup_cartella.mkdir(parents=True, exist_ok=True)
    os.chmod(conf.backup_cartella, 0o700)
    temporanea = conf.backup_cartella / f".{nome}.incompleto"
    temporanea.mkdir(mode=0o700)
    try:
        passo("Database (pg_dump)…")
        with open(temporanea / "database.dump", "wb") as f:
            dc.exec(
                "db",
                "pg_dump",
                "-U",
                conf.db_utente,
                "-d",
                conf.db_nome,
                "--format=custom",
                "--compress=6",
                uscita=f,
                testo=False,
                timeout=3600,
            )
        with open(temporanea / "database.dump", "rb") as f:
            r = dc.exec("db", "pg_restore", "--list", entrata=f, testo=False, timeout=600)
        tabelle = sum(1 for x in r.stdout.decode(errors="replace").splitlines() if " TABLE DATA " in x)
        file_media = 0
        if con_file and servizi.get("web", {}).get("State") == "running":
            passo("File caricati (foto, allegati, bolle)…")
            with open(temporanea / "file.tar.gz", "wb") as f:
                dc.exec("web", "tar", "-C", "/app/media", "-czf", "-", ".", uscita=f, testo=False, timeout=3600)
            r = esegui(["tar", "-tzf", str(temporanea / "file.tar.gz")])
            file_media = sum(1 for x in r.stdout.splitlines() if not x.endswith("/"))
        elif con_file:
            avviso("Il servizio web è fermo: backup dei soli dati del database (senza i file caricati).")
        env = conf.cartella / ".env"
        if env.exists():
            shutil.copy2(env, temporanea / "env")
            os.chmod(temporanea / "env", 0o600)
        r = dc.exec(
            "db", "psql", "-U", conf.db_utente, "-d", conf.db_nome, "-tAc", "SHOW server_version", controlla=False
        )
        manifesto = {
            "creato_il": adesso.isoformat(timespec="seconds"),
            "creato_da": f"MetodoConsole {VERSIONE}",
            "host": socket.gethostname(),
            "versione_metodo": versione_codice(conf),
            "postgresql": r.stdout.strip(),
            "database": conf.db_nome,
            "tabelle_con_dati": tabelle,
            "file_caricati": file_media,
            "nota": nota,
            "file": {
                f.name: {"sha256": impronta(f), "byte": f.stat().st_size}
                for f in sorted(temporanea.iterdir())
                if f.is_file()
            },
        }
        (temporanea / "manifesto.json").write_text(
            json.dumps(manifesto, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        definitiva = conf.backup_cartella / nome
        temporanea.rename(definitiva)
    except BaseException:
        shutil.rmtree(temporanea, ignore_errors=True)
        raise
    b = trova_backup(conf, nome)
    info(tinta(f"Backup {nome} creato: {misura(b.dimensione)}, {tabelle} tabelle, {file_media} file.", OK))
    return b


def verifica_backup(conf: Conf, dc: Compose | None, b: Backup) -> list[str]:
    """Problemi trovati (lista vuota = backup integro)."""
    problemi = []
    for nome, atteso in b.manifesto.get("file", {}).items():
        f = b.percorso / nome
        if not f.exists():
            problemi.append(f"{nome}: mancante")
        elif impronta(f) != atteso["sha256"]:
            problemi.append(f"{nome}: contenuto alterato (impronta diversa)")
    if "database.dump" not in b.manifesto.get("file", {}):
        problemi.append("database.dump assente dal manifesto")
    elif dc is not None and not problemi:
        with open(b.percorso / "database.dump", "rb") as f:
            r = dc.exec("db", "pg_restore", "--list", entrata=f, testo=False, controlla=False, timeout=600)
        if r.returncode != 0:
            problemi.append("database.dump non leggibile da pg_restore")
    return problemi


PREFISSO_AGGIORNAMENTO = "prima-di-"  # backup fatti da «aggiorna» (prima-di-<versione>)


def _e_di_aggiornamento(b: Backup) -> bool:
    return b.nome[16:].startswith(PREFISSO_AGGIORNAMENTO)


def da_eliminare(elenco: list[Backup], giornalieri: int, settimanali: int, mensili: int) -> list[Backup]:
    """Rotazione: l'ultimo backup di ognuno degli ultimi N giorni, N settimane e N mesi; il resto si elimina.
    Dei backup fatti prima di un aggiornamento (``prima-di-<versione>``) resta solo il più recente, fuori dal
    conteggio. L'ultimo backup non si elimina mai. ``elenco`` va dal più recente."""
    tenere: set[str] = set()
    aggiornamento = next((b for b in elenco if _e_di_aggiornamento(b)), None)
    if aggiornamento is not None:
        tenere.add(aggiornamento.nome)
    normali = [b for b in elenco if not _e_di_aggiornamento(b)]
    for chiave, quanti in (
        (lambda d: d.date(), giornalieri),
        (lambda d: d.isocalendar()[:2], settimanali),
        (lambda d: (d.year, d.month), mensili),
    ):
        visti: list[Any] = []
        for b in normali:  # dal più recente
            k = chiave(b.quando)
            if k not in visti:
                if len(visti) >= quanti:
                    break
                visti.append(k)
                tenere.add(b.nome)
    if elenco:
        tenere.add(elenco[0].nome)  # mai eliminare l'ultimo
    return [b for b in elenco if b.nome not in tenere]


def ruota_backup(conf: Conf) -> None:
    for b in da_eliminare(
        elenca_backup(conf), conf.conserva_giornalieri, conf.conserva_settimanali, conf.conserva_mensili
    ):
        shutil.rmtree(b.percorso)
        info(tinta(f"  eliminato il backup vecchio {b.nome}", "tenue"))


def copia_remota(conf: Conf) -> None:
    if not conf.copia_remota:
        return
    passo(f"Copia dei backup su {conf.copia_remota}…")
    esegui(
        ["rsync", "-a", "--delete", "--exclude", ".*", f"{conf.backup_cartella}/", conf.copia_remota], timeout=6 * 3600
    )


# ================================================================================================= avvisi
def invia_con_sendmail(destinatari: list[str], oggetto: str, testo: str) -> bool:
    """Avviso tramite il server di posta locale (sendmail di Postfix/Exim): per i server senza Metodo v2."""
    sendmail = shutil.which("sendmail") or ("/usr/sbin/sendmail" if Path("/usr/sbin/sendmail").exists() else None)
    if not sendmail or not destinatari:
        return False
    mittente = f"metodoconsole@{socket.getfqdn()}"
    messaggio = (
        f"From: MetodoConsole <{mittente}>\nTo: {', '.join(destinatari)}\n"
        f"Subject: [{socket.gethostname()}] {oggetto}\nContent-Type: text/plain; charset=utf-8\n\n{testo}"
    )
    try:
        r = subprocess.run([sendmail, "-t", "-oi"], input=messaggio, text=True, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def invia_avviso(conf: Conf, dc: Compose, oggetto: str, testo: str) -> bool:
    if not conf.avvisi_email:
        return False
    if not metodo_installato(conf):
        if invia_con_sendmail(conf.avvisi_destinatari, oggetto, testo):
            return True
        avviso("Avviso email non inviato: senza Metodo v2 servono [avvisi] destinatari e un sendmail locale")
        return False
    try:
        p = subprocess.run(
            dc.base() + ["exec", "-T", "web", "python", "manage.py", "avviso_server", "--oggetto", oggetto],
            input=testo,
            text=True,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        p = None
    if p is None or p.returncode != 0:
        if invia_con_sendmail(conf.avvisi_destinatari, oggetto, testo):
            return True
        avviso("Avviso email non inviato" + (f": {p.stderr.strip()[-300:]}" if p else ""))
        return False
    return True


def stato_avvisi(conf: Conf) -> dict[str, Any]:
    try:
        return json.loads((conf.cartella_stato / "avvisi.json").read_text())
    except (OSError, ValueError):
        return {}


def salva_stato_avvisi(conf: Conf, dati: dict[str, Any]) -> None:
    conf.cartella_stato.mkdir(parents=True, exist_ok=True)
    (conf.cartella_stato / "avvisi.json").write_text(json.dumps(dati))


def decidi_avviso(precedente: dict[str, Any], esito: str, firma: str, adesso: float, ripeti_ore: int) -> str | None:
    """'problema', 'risolto' o None.

    Avvisa quando le cose peggiorano o cambiano, poi ogni `ripeti_ore` finché durano, e quando si risolvono.
    """
    era = precedente.get("esito", OK)
    if esito == OK:
        return "risolto" if era != OK else None
    if esito != era or firma != precedente.get("firma"):
        return "problema"
    if adesso - precedente.get("avvisato_il", 0) >= ripeti_ore * 3600:
        return "problema"
    return None


# ================================================================================================ comandi
def cmd_stato(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    servizi = dc.servizi()
    info(tinta(f"Metodo v2 su {socket.gethostname()} — {conf.cartella} (codice {versione_codice(conf)})", "titolo"))
    if not servizi:
        info("  Nessun container: metodoconsole avvia")
        return 2
    for nome in SERVIZI + ("migrate",):
        s = servizi.get(nome)
        if not s:
            continue
        salute = s.get("Health") or ""
        tipo = (
            OK
            if s.get("State") == "running" and salute in ("", "healthy")
            else (OK if nome == "migrate" and s.get("ExitCode") == 0 else ERRORE)
        )
        info(f"  {tinta(ETICHETTA[tipo], tipo)}  {nome:<8} {s.get('Status', s.get('State'))}")
    elenco = elenca_backup(conf)
    info(f"\n  Backup: {len(elenco)} in {conf.backup_cartella}" + (f", ultimo {elenco[0].nome}" if elenco else ""))
    return 0


def cmd_diagnostica(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    if getattr(a, "elenco", False):
        trovate = set(aree_disponibili(conf))
        info(tinta("Aree di diagnostica (✔ = trovata su questo server e controllata di base)", "titolo"))
        tutte = {
            "metodo": "Metodo v2: servizi Docker, backup, applicazione",
            **{n: x.descrizione for n, x in AREE.items()},
        }
        for nome, descrizione in tutte.items():
            info(f"  {'✔' if nome in trovate else ' '} {nome:<10} {descrizione}")
        info("\nSolo alcune: metodoconsole diagnostica --area posta web · sempre le stesse: [diagnostica] aree")
        return 0
    esiti = diagnostica_completa(conf, dc, getattr(a, "area", None))
    esito = peggiore(esiti)
    if a.json:
        print(json.dumps({"esito": esito, "controlli": [asdict(e) for e in esiti]}, ensure_ascii=False, indent=2))
    elif not getattr(a, "silenzioso", False) or esito != OK:
        stampa_esiti(esiti)
        info(f"\nEsito: {tinta(esito.upper(), esito)}")
    if getattr(a, "avvisa", False):
        soglia = GRAVITA[conf.avvisi_livello]
        problemi = [e for e in esiti if GRAVITA[e.esito] >= soglia]
        livello = peggiore(problemi) if problemi else OK
        firma = "|".join(sorted(f"{e.nome}:{e.esito}" for e in problemi))
        prec = stato_avvisi(conf)
        decisione = decidi_avviso(prec, livello, firma, time.time(), conf.avvisi_ripeti_ore)
        nuovo = {"esito": livello, "firma": firma, "avvisato_il": prec.get("avvisato_il", 0)}
        if decisione:
            if decisione == "risolto":
                oggetto, testo = "Problemi risolti", "Tutti i controlli di MetodoConsole sono tornati OK.\n"
            else:
                oggetto = f"{livello.upper()}: " + ", ".join(e.nome for e in problemi if e.esito == livello)[:120]
                testo = (
                    "MetodoConsole ha trovato questi problemi:\n\n"
                    + "\n".join(f"[{e.esito.upper()}] {e.nome}: {e.dettaglio}" for e in problemi)
                    + f"\n\nServer: {socket.gethostname()}\nPer i dettagli: metodoconsole diagnostica\n"
                )
            if invia_avviso(conf, dc, oggetto, testo):
                nuovo["avvisato_il"] = time.time()
        salva_stato_avvisi(conf, nuovo)
    return GRAVITA[esito]


def cmd_backup(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    with lucchetto(conf, "operazione"):
        try:
            b = esegui_backup(conf, dc, a.nota or "", con_file=not a.solo_database)
            problemi = verifica_backup(conf, dc, b)
            if problemi:
                raise Errore("Backup creato ma non integro: " + "; ".join(problemi))
            ruota_backup(conf)
            copia_remota(conf)
        except Errore as exc:
            if a.avvisa:
                invia_avviso(conf, dc, "Backup NON riuscito", f"Il backup di Metodo v2 non è riuscito:\n\n{exc}\n")
            raise
    return 0


def versione_backup(m: dict[str, Any]) -> str:
    """Versione di Metodo v2 con cui è stato fatto il backup (i backup di DuMetodo usavano un'altra chiave)."""
    return str(m.get("versione_metodo") or m.get("versione_dumetodo") or "?")


def cmd_backup_elenco(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    elenco = elenca_backup(conf)
    if not elenco:
        info(f"Nessun backup in {conf.backup_cartella}")
        return 0
    info(f"{'NOME':<34} {'DIMENSIONE':>10}  {'VERSIONE':<9} NOTA")
    for b in elenco:
        m = b.manifesto
        info(f"{b.nome:<34} {misura(b.dimensione):>10}  {versione_backup(m):<9} {m.get('nota', '')}")
    return 0


def cmd_backup_verifica(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    b = trova_backup(conf, a.nome)
    problemi = verifica_backup(conf, dc, b)
    if problemi:
        for p in problemi:
            info(tinta(f"  ERR  {p}", ERRORE))
        return 2
    m = b.manifesto
    info(
        tinta(f"Backup {b.nome} integro", OK)
        + f": {m.get('tabelle_con_dati')} tabelle, {m.get('file_caricati')} file, "
        f"versione {versione_backup(m)}, PostgreSQL {m.get('postgresql')}"
    )
    return 0


def conferma(domanda: str, parola: str, forzato: bool) -> None:
    if forzato:
        return
    if not sys.stdin.isatty():
        raise Errore("Conferma richiesta: rilancia da terminale oppure aggiungi --si.")
    risposta = input(f"{domanda}\nScrivi {parola} per confermare: ").strip()
    if risposta != parola:
        raise Errore("Operazione annullata.")


def cmd_ripristina(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    b = trova_backup(conf, a.nome)
    problemi = verifica_backup(conf, dc, b)
    if problemi:
        raise Errore("Il backup non è integro, ripristino annullato: " + "; ".join(problemi))
    m = b.manifesto
    info(tinta(f"Ripristino del backup {b.nome}", "titolo"))
    info(f"  creato il {m.get('creato_il')} su {m.get('host')}, versione Metodo v2 {versione_backup(m)}")
    info(f"  {m.get('tabelle_con_dati')} tabelle, {m.get('file_caricati')} file caricati")
    con_file = "file.tar.gz" in m.get("file", {}) and not a.solo_database
    conferma(
        tinta(
            "TUTTI i dati attuali di Metodo v2 saranno sostituiti"
            + (" (anche i file caricati)" if con_file else "")
            + " con quelli del backup.",
            ATTENZIONE,
        ),
        "RIPRISTINA",
        a.si,
    )
    with lucchetto(conf, "operazione"):
        if not a.senza_backup_sicurezza:
            passo("Backup di sicurezza dei dati attuali…")
            esegui_backup(conf, dc, "prima-del-ripristino")
        passo("Fermo web, worker e beat…")
        dc("stop", "web", "worker", "beat", timeout=180)
        passo("Ricreo il database…")
        psql = ["psql", "-v", "ON_ERROR_STOP=1", "-U", conf.db_utente, "-d", "postgres", "-c"]
        dc.exec("db", *psql, f'DROP DATABASE IF EXISTS "{conf.db_nome}" WITH (FORCE)', timeout=300)
        dc.exec("db", *psql, f'CREATE DATABASE "{conf.db_nome}" OWNER "{conf.db_utente}"', timeout=300)
        passo("Carico i dati (pg_restore)…")
        with open(b.percorso / "database.dump", "rb") as f:
            dc.exec(
                "db",
                "pg_restore",
                "-U",
                conf.db_utente,
                "-d",
                conf.db_nome,
                "--no-owner",
                f"--role={conf.db_utente}",
                "--exit-on-error",
                entrata=f,
                testo=False,
                timeout=6 * 3600,
            )
        if con_file:
            passo("Ripristino i file caricati…")
            with open(b.percorso / "file.tar.gz", "rb") as f:
                dc(
                    "run",
                    "--rm",
                    "--no-deps",
                    "-T",
                    "--entrypoint",
                    "sh",
                    "web",
                    "-c",
                    "find /app/media -mindepth 1 -delete && tar -xzf - -C /app/media",
                    entrata=f,
                    testo=False,
                    timeout=6 * 3600,
                )
        passo("Riavvio Metodo v2 (con le migrazioni del codice attuale)…")
        dc("up", "-d", timeout=900)
        if not dc.attendi_sani():
            avviso("Metodo v2 non è tornato in salute entro 3 minuti: metodoconsole diagnostica")
            return 2
    env_backup = b.percorso / "env"
    if (
        env_backup.exists()
        and (conf.cartella / ".env").exists()
        and impronta(env_backup) != impronta(conf.cartella / ".env")
    ):
        avviso(
            f"Il file .env del backup è diverso da quello attuale. Se il backup viene da un altro server, "
            f"la password della casella ordini (cifrata con DJANGO_SECRET_KEY) va reinserita in Configurazione, "
            f"oppure copia {env_backup} in {conf.cartella / '.env'}."
        )
    info(tinta(f"Ripristino del backup {b.nome} completato.", OK))
    return 0


def cmd_aggiorna(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    with lucchetto(conf, "operazione"):
        prima = versione_codice(conf)
        sporco = esegui(
            ["git", "-C", str(conf.cartella), "status", "--porcelain", "--untracked-files=no"]
        ).stdout.strip()
        if sporco:
            raise Errore(f"Ci sono file modificati in {conf.cartella}: aggiornamento annullato.\n{sporco}")
        git = ["git", "-C", str(conf.cartella)]
        passo("Controllo se c'è codice nuovo (git fetch)…")
        esegui([*git, "fetch", "--quiet"], timeout=300)
        dopo = esegui([*git, "rev-parse", "--short", "@{u}"]).stdout.strip()
        immagine = versione_immagine()
        if dopo == prima and not a.forza:
            if immagine is None or immagine == prima:
                info(f"Già aggiornato (versione {dopo}).")
                return 0
            # Es. dopo un «git pull» a mano: il codice è nuovo ma i container girano sull'immagine vecchia.
            info(f"Il codice è già alla versione {dopo}, ma Metodo v2 gira ancora sulla {immagine}: lo ricostruisco.")
        backup = None
        if not a.senza_backup:
            # Prima di toccare il codice: il backup porta la versione con cui i dati sono stati scritti.
            passo("Backup prima dell'aggiornamento…")
            backup = esegui_backup(conf, dc, f"{PREFISSO_AGGIORNAMENTO}{dopo}")
            ruota_backup(conf)  # dei backup «prima di un aggiornamento» resta solo questo
        passo(f"Aggiorno il codice ({prima} → {dopo})…")
        esegui([*git, "merge", "--ff-only", "--quiet", "@{u}"], timeout=300)
        passo("Ricostruisco e riavvio…")
        dc("up", "-d", "--build", "--remove-orphans", ambiente={"METODO_VERSIONE": dopo}, uscita=None, timeout=3600)
        if not dc.attendi_sani():
            indietro = f"git -C {conf.cartella} reset --hard {prima} && metodoconsole avvia --ricostruisci"
            if backup:
                indietro += f" && metodoconsole ripristina {backup.nome}"
            avviso(f"Metodo v2 non è tornato in salute (metodoconsole diagnostica). Per tornare indietro: {indietro}")
            return 2
    info(tinta(f"Aggiornato alla versione {dopo}.", OK))
    return cmd_diagnostica(conf, dc, argparse.Namespace(json=False, silenzioso=False, avvisa=False))


def cmd_avvia(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    extra = ["--build"] if a.ricostruisci else []
    dc("up", "-d", *extra, *a.servizi, ambiente={"METODO_VERSIONE": versione_codice(conf)}, uscita=None, timeout=3600)
    return 0 if dc.attendi_sani() else 2


def cmd_ferma(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    dc("stop", *a.servizi, uscita=None, timeout=300)
    return 0


def cmd_riavvia(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    dc("restart", *a.servizi, uscita=None, timeout=300)
    return 0 if dc.attendi_sani() else 2


def cmd_log(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    argomenti = ["logs", "--no-color", "--tail", str(a.righe)]
    if a.segui:
        argomenti.append("--follow")
    if a.errori:
        r = dc(*argomenti, "--since", a.da or "24h", *a.servizi, controlla=False)
        for riga in r.stdout.splitlines():
            if any(x in riga for x in ("Traceback", " ERROR", "CRITICAL", "Error:", "Exception")):
                info(riga)
        return 0
    if a.da:
        argomenti += ["--since", a.da]
    with contextlib.suppress(KeyboardInterrupt):
        subprocess.run(dc.base() + argomenti + a.servizi)
    return 0


def cmd_manage(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    return subprocess.run(dc.base() + ["exec", "web", "python", "manage.py", *a.argomenti]).returncode


def cmd_psql(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    return subprocess.run(dc.base() + ["exec", "db", "psql", "-U", conf.db_utente, "-d", conf.db_nome]).returncode


VENV_INTERFACCIA = Path("/opt/metodoconsole/venv")


def cmd_pannello(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    """Interfaccia a schermo intero (Textual, nel pacchetto tui/ accanto a questo file).

    Textual non fa parte della libreria standard: installa.sh lo mette in un ambiente dedicato
    (/opt/metodoconsole/venv). Se il Python attuale non lo trova, si rilancia con quello."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Errore("L'interfaccia va aperta da un terminale (anche via SSH: ssh -t server metodoconsole).")
    cartella = str(Path(__file__).resolve().parent)
    if cartella not in sys.path:
        sys.path.insert(0, cartella)
    try:
        import textual  # noqa: F401
    except ImportError:
        python = VENV_INTERFACCIA / "bin" / "python"
        if python.exists() and Path(sys.executable).resolve() != python.resolve():
            os.execv(str(python), [str(python), str(Path(__file__).resolve()), *sys.argv[1:]])  # noqa: S606
        raise Errore(
            "Manca Textual per l'interfaccia: sudo ./MetodoConsole/installa.sh (oppure pip install textual). "
            "I comandi da riga di comando funzionano anche senza."
        ) from None
    from tui import app

    return app.avvia(conf, dc, sys.modules[__name__])


# ============================================================================== vecchio Metodo (v1)
# Il vecchio Metodo (v1) gira sullo stesso server senza container: un servizio systemd (gunicorn…), una cartella
# con manage.py, un database PostgreSQL locale e un sito di nginx/Apache per il suo dominio. Questi comandi lo
# salvano, lo ripristinano, spostano il suo dominio su Metodo v3 (oscurandolo) e alla fine lo eliminano.
#
#     [metodo1]                              ; in metodoconsole.conf (tutto facoltativo: si rileva da solo)
#     cartella = /root/Metodo                ; dove c'è manage.py
#     servizio = gunicorn_metodo             ; unità systemd
#     database = metodo                      ; database PostgreSQL locale
#     dominio = metodo.gekotecnologie.com
#     backup = /var/backups/metodo-v1
STATO_PASSAGGIO = "metodo1-passaggio.json"
SITI_NGINX = (Path("/etc/nginx/sites-enabled"), Path("/etc/nginx/conf.d"))
SITI_APACHE = (Path("/etc/apache2/sites-enabled"),)
DISATTIVATO = ".disattivato-da-metodoconsole"


@dataclass
class Metodo1:
    cartella: Path | None
    servizio: str
    database: str
    dominio: str
    backup: Path


def _firma_metodo1(cartella: Path) -> bool:
    """Una cartella del vecchio Metodo: manage.py con le app Prod e Plan."""
    return (
        (cartella / "manage.py").exists()
        and (cartella / "Prod" / "models.py").exists()
        and (cartella / "Plan").is_dir()
    )


def metodo1(conf: Conf) -> Metodo1:
    s = conf.ini["metodo1"] if conf.ini.has_section("metodo1") else {}
    cartella = Path(s["cartella"]) if s.get("cartella") else None
    servizio = s.get("servizio", "").strip()
    if cartella is None or not servizio:
        from controlli.base import unita_attive
        from controlli.django import da_unita

        with contextlib.suppress(Exception):
            for unita in unita_attive():
                app = da_unita(unita)
                if app is not None and app.cartella is not None and _firma_metodo1(app.cartella):
                    cartella, servizio = cartella or app.cartella, servizio or unita
                    break
    dominio = s.get("dominio", "").strip()
    if not dominio and cartella is not None:
        # Il primo nome «vero» di ALLOWED_HOSTS nelle impostazioni del vecchio Metodo.
        impostazioni = next(iter(sorted(cartella.glob("*/settings.py"))), None)
        testo = impostazioni.read_text(errors="replace") if impostazioni else ""
        m = re.search(r"ALLOWED_HOSTS\s*=\s*\[([^\]]*)\]", testo)
        nomi = re.findall(r"['\"]([^'\"]+)['\"]", m.group(1)) if m else []
        dominio = next((n for n in nomi if "." in n and not re.fullmatch(r"[\d.]+", n)), "")
    database = s.get("database", "metodo").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+", database):
        raise Errore(f"Nome del database del vecchio Metodo non valido: {database!r}")
    return Metodo1(
        cartella=cartella,
        servizio=servizio,
        database=database,
        dominio=dominio,
        backup=Path(s.get("backup", "/var/backups/metodo-v1")),
    )


def _serve(m: Metodo1, *cosa: str) -> None:
    mancano = [c for c in cosa if not getattr(m, c)]
    if mancano:
        raise Errore(
            f"Del vecchio Metodo non trovo: {', '.join(mancano)}. Indicalo nella sezione [metodo1] di "
            f"{CONF_PREDEFINITA} (cartella, servizio, database, dominio)."
        )


def _postgres(*cmd: str, **kw: Any) -> subprocess.CompletedProcess:
    """Comandi di PostgreSQL come utente postgres (il database del vecchio Metodo è sul server, non in Docker)."""
    prefisso = [] if os.environ.get("USER") == "postgres" else ["runuser", "-u", "postgres", "--"]
    return esegui([*prefisso, *cmd], **kw)


def _database_locali() -> set[str]:
    r = _postgres("psql", "-lqtA", controlla=False, timeout=60)
    return {riga.split("|", 1)[0] for riga in r.stdout.splitlines() if "|" in riga}


def _sha256(percorso: Path) -> str:
    h = hashlib.sha256()
    with percorso.open("rb") as f:
        for blocco in iter(lambda: f.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()


def _siti_del_dominio(dominio: str) -> list[Path]:
    """Siti attivi di nginx/Apache che rispondono al dominio (server_name / ServerName / ServerAlias)."""
    trovati = []
    for cartella in (*SITI_NGINX, *SITI_APACHE):
        if not cartella.is_dir():
            continue
        for f in sorted(cartella.iterdir()):
            if not f.is_file() or f.name.endswith(DISATTIVATO):
                continue
            testo = f.read_text(errors="replace")
            if re.search(rf"(server_name|ServerName|ServerAlias)\b[^;\n]*\b{re.escape(dominio)}\b", testo):
                trovati.append(f)
    return trovati


def _posto_disattivato(sito: Path) -> Path:
    """Dove spostare un sito spento: FUORI dalla sua cartella, perché nginx include tutto sites-enabled/*
    (un sito solo rinominato lì dentro resta attivo). Es. /etc/nginx/metodoconsole-disattivati/sites-enabled/."""
    cartella = sito.parent.parent / "metodoconsole-disattivati" / sito.parent.name
    cartella.mkdir(parents=True, exist_ok=True)
    return cartella / sito.name.removesuffix(DISATTIVATO)


def _siti_rimasti_accesi(p: dict[str, Any]) -> list[dict[str, str]]:
    """Siti «spenti» da una versione precedente solo rinominandoli: sono ancora nella cartella dei siti attivi."""
    return [
        d
        for d in p.get("disattivati", [])
        if Path(d["disattivato"]).name.endswith(DISATTIVATO)
        and (Path(d["disattivato"]).exists() or Path(d["disattivato"]).is_symlink())
    ]


def sposta_siti_rimasti_accesi(conf: Conf, p: dict[str, Any]) -> int:
    rimasti = _siti_rimasti_accesi(p)
    for d in rimasti:
        nuovo = _posto_disattivato(Path(d["originale"]))
        Path(d["disattivato"]).rename(nuovo)
        d["disattivato"] = str(nuovo)
        info(f"  sito del vecchio Metodo spostato fuori dai siti attivi: {nuovo}")
    if rimasti:
        (conf.cartella_stato / STATO_PASSAGGIO).write_text(json.dumps(p, indent=2))
        _ricarica_web(p.get("web", "nginx"))
    return len(rimasti)


def _server_web() -> str:
    if shutil.which("nginx") and Path("/etc/nginx").is_dir():
        return "nginx"
    if shutil.which("apache2ctl") or shutil.which("apachectl"):
        return "apache"
    raise Errore("Non trovo né nginx né Apache su questo server.")


def _certificato(dominio: str, siti: list[Path]) -> tuple[str, str]:
    """Certificato HTTPS già usato dal dominio (dal suo sito) o quello di certbot in /etc/letsencrypt."""
    for f in siti:
        testo = f.read_text(errors="replace")
        cert = re.search(r"^\s*(?:ssl_certificate|SSLCertificateFile)\s+(\S+?);?\s*$", testo, re.M)
        chiave = re.search(r"^\s*(?:ssl_certificate_key|SSLCertificateKeyFile)\s+(\S+?);?\s*$", testo, re.M)
        if cert and chiave:
            return cert.group(1), chiave.group(1)
    live = Path("/etc/letsencrypt/live") / dominio
    if (live / "fullchain.pem").exists():
        return str(live / "fullchain.pem"), str(live / "privkey.pem")
    return "", ""


def sito_v3(web: str, dominio: str, porta: str, cert: str, chiave: str) -> str:
    """Sito di nginx o Apache che porta il dominio a Metodo v3 (stesse impostazioni di produzione/*.conf)."""
    if web == "nginx":
        proxy = (
            "    client_max_body_size 30m;\n\n    location / {\n"
            f"        proxy_pass http://127.0.0.1:{porta};\n"
            "        proxy_set_header Host $host;\n        proxy_set_header X-Forwarded-Proto $scheme;\n"
            "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            "        proxy_set_header X-Real-IP $remote_addr;\n        proxy_read_timeout 120s;\n"
            "        proxy_send_timeout 120s;\n        proxy_buffering off;\n    }\n"
        )
        testa = f"# Creato da MetodoConsole (v1 passa-a-v3): {dominio} -> Metodo v3 (porta {porta})\n"
        if not cert:
            return testa + f"server {{\n    listen 80;\n    listen [::]:80;\n    server_name {dominio};\n{proxy}}}\n"
        return (
            testa
            + f"server {{\n    listen 80;\n    listen [::]:80;\n    server_name {dominio};\n"
            + "    return 301 https://$host$request_uri;\n}\n\n"
            + f"server {{\n    listen 443 ssl;\n    listen [::]:443 ssl;\n    server_name {dominio};\n"
            + f"    ssl_certificate {cert};\n    ssl_certificate_key {chiave};\n{proxy}}}\n"
        )
    proxy = (
        "    ProxyPreserveHost On\n    ProxyTimeout 120\n"
        f"    ProxyPass / http://127.0.0.1:{porta}/\n    ProxyPassReverse / http://127.0.0.1:{porta}/\n"
        '    RequestHeader set X-Forwarded-Proto "https"\n    LimitRequestBody 31457280\n'
    )
    testa = f"# Creato da MetodoConsole (v1 passa-a-v3): {dominio} -> Metodo v3 (porta {porta})\n"
    if not cert:
        return testa + f"<VirtualHost *:80>\n    ServerName {dominio}\n{proxy}</VirtualHost>\n"
    return (
        testa
        + f"<VirtualHost *:80>\n    ServerName {dominio}\n    Redirect permanent / https://{dominio}/\n</VirtualHost>\n\n"
        + f"<VirtualHost *:443>\n    ServerName {dominio}\n    SSLEngine on\n    SSLCertificateFile {cert}\n"
        + f"    SSLCertificateKeyFile {chiave}\n{proxy}</VirtualHost>\n"
    )


def aggiungi_dominio_env(testo: str, dominio: str) -> str:
    """Il .env di Metodo v3 accetta anche il dominio del vecchio Metodo e lo usa per i link (email, PDF…)."""

    def con(valore: str, nuovo: str) -> str:
        voci = [v.strip() for v in valore.split(",") if v.strip()]
        return ",".join(voci if nuovo in voci else [*voci, nuovo])

    righe, visti = [], set()
    for riga in testo.splitlines():
        chiave, _, valore = riga.partition("=")
        k = chiave.strip()
        if k == "DJANGO_ALLOWED_HOSTS" and not riga.lstrip().startswith("#"):
            riga, _ = f"{chiave}={con(valore.strip(chr(39) + chr(34)), dominio)}", visti.add(k)
        elif k == "DJANGO_CSRF_TRUSTED_ORIGINS" and not riga.lstrip().startswith("#"):
            riga, _ = f"{chiave}={con(valore.strip(chr(39) + chr(34)), 'https://' + dominio)}", visti.add(k)
        elif k == "SITE_URL" and not riga.lstrip().startswith("#"):
            riga, _ = f"{chiave}=https://{dominio}", visti.add(k)
        righe.append(riga)
    for k, v in (
        ("DJANGO_ALLOWED_HOSTS", dominio),
        ("DJANGO_CSRF_TRUSTED_ORIGINS", f"https://{dominio}"),
        ("SITE_URL", f"https://{dominio}"),
    ):
        if k not in visti:
            righe.append(f"{k}={v}")
    return "\n".join(righe) + "\n"


def _ricarica_web(web: str) -> None:
    prova = ["nginx", "-t"] if web == "nginx" else [shutil.which("apache2ctl") or "apachectl", "configtest"]
    r = esegui(prova, controlla=False, timeout=60)
    if r.returncode != 0:
        raise Errore(f"La configurazione di {web} non è valida: {(r.stderr or r.stdout).strip()[-600:]}")
    esegui(["systemctl", "reload", "nginx" if web == "nginx" else "apache2"], timeout=60)


def _ip_del_server() -> set[str]:
    r = esegui(["hostname", "-I"], controlla=False, timeout=10)
    return set(r.stdout.split()) if r.returncode == 0 else set()


def controlla_dns(dominio: str) -> str:
    try:
        indirizzi = {i[4][0] for i in socket.getaddrinfo(dominio, 443)}
    except OSError:
        return tinta(f"Il nome {dominio} non si risolve: va creato il record DNS (A) verso questo server.", ATTENZIONE)
    nostri = _ip_del_server()
    if nostri and not indirizzi & nostri:
        return tinta(
            f"Il DNS di {dominio} punta a {', '.join(sorted(indirizzi))}, non a questo server "
            f"({', '.join(sorted(nostri))}): cambia il record A dal pannello del provider del dominio.",
            ATTENZIONE,
        )
    return tinta(f"DNS: {dominio} punta a questo server ({', '.join(sorted(indirizzi))}).", OK)


def _passaggio(conf: Conf) -> dict[str, Any] | None:
    f = conf.cartella_stato / STATO_PASSAGGIO
    return json.loads(f.read_text()) if f.exists() else None


# ------------------------------------------------------------------------------------------- comandi v1
def cmd_v1(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    m = metodo1(conf)
    azioni = {
        "stato": v1_stato,
        "backup": v1_backup,
        "elenco": v1_elenco,
        "ripristina": v1_ripristina,
        "passa-a-v3": v1_passa_a_v3,
        "torna-a-v1": v1_torna_a_v1,
        "elimina": v1_elimina,
        "copia-file": v1_copia_file,
        "ferma": v1_ferma,
    }
    if a.azione not in ("stato", "elenco") and not root():
        raise Errore(f"Serve root: sudo metodoconsole v1 {a.azione}")
    return azioni[a.azione](conf, dc, a, m)


# ------------------------------------------------------------------------------- file delle tracciature da v1
def cartelle_media_v1(m: Metodo1) -> list[Path]:
    """Dove il vecchio Metodo può tenere i file caricati: il MEDIA_ROOT delle sue impostazioni (se si legge),
    poi le cartelle «media» abituali."""
    if m.cartella is None:
        return []
    candidate: list[Path] = []
    for impostazioni in sorted(m.cartella.glob("*/settings.py")):
        testo = impostazioni.read_text(errors="replace")
        r = re.search(r"^MEDIA_ROOT\s*=\s*(.+)$", testo, re.M)
        parti = re.findall(r"['\"]([^'\"]+)['\"]", r.group(1)) if r else []
        if parti:
            base = Path(parti[0]) if parti[0].startswith("/") else m.cartella
            candidate.append(base.joinpath(*(x for x in parti if not x.startswith("/"))))
    candidate += [m.cartella / "media", m.cartella.parent / "media", *sorted(m.cartella.glob("*/media"))]
    return list(dict.fromkeys(c for c in candidate if c.is_dir()))


def copia_file_v1(dc: Compose, m: Metodo1) -> tuple[int, int]:
    """Copia nell'archivio dei file di v3 i file delle tracciature importate da Metodo v1 che mancano
    (foto e documenti degli ordini): v3 li chiede con il percorso che avevano in v1. → (copiati, non trovati)."""
    r = dc("exec", "-T", "web", "python", "manage.py", "file_tracciature_mancanti", timeout=600)
    mancanti = [
        x.strip() for x in (r.stdout or "").splitlines() if x.strip() and not x.startswith("/") and ".." not in x
    ]
    if not mancanti:
        return 0, 0
    radici = cartelle_media_v1(m)
    if not radici:
        avviso(f"Non trovo la cartella dei file di Metodo v1: {len(mancanti)} file delle tracciature restano senza.")
        return 0, len(mancanti)

    def presenti(radice: Path) -> list[str]:
        base = radice.resolve()
        return [p for p in mancanti if (radice / p).is_file() and (radice / p).resolve().is_relative_to(base)]

    radice = max(radici, key=lambda x: len(presenti(x)))
    trovati = presenti(radice)
    if trovati:
        with tempfile.TemporaryFile() as f:
            with tarfile.open(fileobj=f, mode="w:gz") as tar:
                for p in trovati:
                    tar.add(radice / p, arcname=p, recursive=False)
            f.seek(0)
            dc("exec", "-T", "web", "tar", "-xzf", "-", "-C", "/app/media", entrata=f, testo=False, timeout=3600)
    return len(trovati), len(mancanti) - len(trovati)


def esegui_copia_file_v1(dc: Compose, m: Metodo1) -> None:
    passo("Copio i file delle tracciature da Metodo v1…")
    copiati, assenti = copia_file_v1(dc, m)
    if not copiati and not assenti:
        info("  nessun file mancante.")
        return
    info(tinta(f"  {copiati} file copiati.", OK))
    if assenti:
        avviso(f"  {assenti} file non trovati nella cartella dei file di Metodo v1 (sono mancanti anche lì).")


def v1_copia_file(conf: Conf, dc: Compose, a: argparse.Namespace, m: Metodo1) -> int:
    _serve(m, "cartella")
    esegui_copia_file_v1(dc, m)
    return 0


def v1_stato(conf: Conf, dc: Compose, a: argparse.Namespace, m: Metodo1) -> int:
    info(tinta("Vecchio Metodo (v1)", "titolo"))
    info(f"  cartella:  {m.cartella or 'non trovata'}")
    stato = ""
    if m.servizio:
        r = esegui(["systemctl", "is-active", m.servizio], controlla=False, timeout=15)
        stato = r.stdout.strip()
    info(f"  servizio:  {m.servizio or 'non trovato'}{f' ({stato})' if stato else ''}")
    info(f"  database:  {m.database}")
    info(f"  dominio:   {m.dominio or 'non trovato'}")
    p = _passaggio(conf)
    if p:
        info(tinta(f"  il dominio è passato a Metodo v3 il {p.get('quando', '?')} (torna-a-v1 per annullare)", OK))
        if _siti_rimasti_accesi(p):
            info(
                tinta(
                    "  ma il sito del vecchio Metodo è ancora attivo in nginx: sudo metodoconsole v1 ferma", ATTENZIONE
                )
            )
        elif stato == "active":
            info(tinta("  ma il servizio del vecchio Metodo è ancora acceso: sudo metodoconsole v1 ferma", ATTENZIONE))
    elif m.dominio:
        siti = _siti_del_dominio(m.dominio)
        info(f"  siti web del dominio: {', '.join(map(str, siti)) or 'nessuno'}")
    if m.dominio:
        info("  " + controlla_dns(m.dominio))
    backup = sorted(m.backup.glob("*/manifesto.json")) if m.backup.is_dir() else []
    info(f"  backup:    {len(backup)} in {m.backup}" + (f" (ultimo {backup[-1].parent.name})" if backup else ""))
    return 0


def esegui_backup_v1(m: Metodo1, nota: str = "") -> Path:
    _serve(m, "cartella", "database")
    assert m.cartella is not None
    nome = dt.datetime.now().strftime(FORMATO_NOME) + (
        f"-{re.sub(r'[^a-z0-9-]+', '-', nota.lower())[:40]}" if nota else ""
    )
    dest = m.backup / nome
    dest.mkdir(parents=True, exist_ok=False)
    os.chmod(dest, 0o700)
    passo(f"Backup del vecchio Metodo in {dest}…")
    info("  database…")
    with (dest / "database.dump").open("wb") as f:
        _postgres("pg_dump", "-Fc", m.database, uscita=f, testo=False, timeout=3600)
    info("  applicazione (cartella, file caricati, ambiente Python)…")
    esegui(
        [
            "tar",
            "--exclude=__pycache__",
            "-czf",
            str(dest / "applicazione.tar.gz"),
            "-C",
            str(m.cartella.parent),
            m.cartella.name,
        ],
        timeout=3600,
    )
    file_extra: dict[str, str] = {}
    if m.servizio:
        r = esegui(["systemctl", "show", m.servizio, "-pFragmentPath"], controlla=False, timeout=15)
        unita = Path(r.stdout.strip().partition("=")[2]) if r.returncode == 0 else None
        if unita and unita.is_file():
            shutil.copy2(unita, dest / "servizio.service")
            file_extra["servizio.service"] = str(unita)
    for i, sito in enumerate(_siti_del_dominio(m.dominio) if m.dominio else []):
        shutil.copy2(sito, dest / f"sito-{i}.conf")
        file_extra[f"sito-{i}.conf"] = str(sito.resolve())
    manifesto = {
        "tipo": "metodo-v1",
        "creato_il": dt.datetime.now().isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "cartella": str(m.cartella),
        "servizio": m.servizio,
        "database": m.database,
        "dominio": m.dominio,
        "nota": nota,
        "originali": file_extra,
        "file": {f.name: _sha256(f) for f in sorted(dest.iterdir()) if f.is_file()},
    }
    (dest / "manifesto.json").write_text(json.dumps(manifesto, indent=2, ensure_ascii=False))
    dimensione = sum(f.stat().st_size for f in dest.iterdir())
    info(tinta(f"Backup del vecchio Metodo completato: {dest.name} ({misura(dimensione)}).", OK))
    return dest


def v1_backup(conf: Conf, dc: Compose, a: argparse.Namespace, m: Metodo1) -> int:
    esegui_backup_v1(m, a.nota or "")
    return 0


def v1_elenco(conf: Conf, dc: Compose, a: argparse.Namespace, m: Metodo1) -> int:
    elenco = sorted(m.backup.glob("*/manifesto.json"), reverse=True) if m.backup.is_dir() else []
    if not elenco:
        info(f"Nessun backup del vecchio Metodo in {m.backup}.")
    for f in elenco:
        man = json.loads(f.read_text())
        dimensione = sum(x.stat().st_size for x in f.parent.iterdir() if x.is_file())
        info(f"  {f.parent.name:<40} {misura(dimensione):>9}  {man.get('nota', '')}")
    return 0


def _trova_backup_v1(m: Metodo1, nome: str) -> tuple[Path, dict[str, Any]]:
    elenco = sorted(m.backup.glob("*/manifesto.json"), reverse=True) if m.backup.is_dir() else []
    scelto = next((f for f in elenco if nome == "ultimo" or f.parent.name == nome), None)
    if scelto is None:
        raise Errore(f"Backup del vecchio Metodo non trovato: {nome} (metodoconsole v1 elenco).")
    man = json.loads(scelto.read_text())
    for nome_file, impronta in man.get("file", {}).items():
        f = scelto.parent / nome_file
        if not f.exists() or _sha256(f) != impronta:
            raise Errore(f"Il backup {scelto.parent.name} non è integro ({nome_file}): ripristino annullato.")
    return scelto.parent, man


def v1_ripristina(conf: Conf, dc: Compose, a: argparse.Namespace, m: Metodo1) -> int:
    cartella_b, man = _trova_backup_v1(m, a.nome or "ultimo")
    cartella = Path(man["cartella"])
    database, servizio = man.get("database") or m.database, man.get("servizio") or m.servizio
    fai_db, fai_app = not a.solo_applicazione, not a.solo_database
    cosa = " e ".join(x for x, s in (("il database", fai_db), ("l'applicazione", fai_app)) if s)
    conferma(
        tinta(
            f"Ripristino del vecchio Metodo dal backup {cartella_b.name}: {cosa} attuali saranno sostituiti.",
            ATTENZIONE,
        ),
        "RIPRISTINA",
        a.si,
    )
    if servizio:
        esegui(["systemctl", "stop", servizio], controlla=False, timeout=120)
    if fai_db:
        passo(f"Database {database}…")
        _postgres("dropdb", "--if-exists", database, timeout=600)
        # --create ricrea il database con il suo proprietario originale, poi lo riempie.
        _postgres(
            "pg_restore", "--create", "-d", "postgres", str(cartella_b / "database.dump"), timeout=3600, controlla=False
        )
        if database not in _database_locali():
            raise Errore("Il database non è stato ricreato: guarda i messaggi di pg_restore qui sopra.")
    if fai_app:
        passo(f"Applicazione in {cartella}…")
        if cartella.exists():
            vecchia = cartella.with_name(f"{cartella.name}.prima-del-ripristino-{dt.datetime.now():%Y%m%d-%H%M%S}")
            cartella.rename(vecchia)
            info(f"  la cartella attuale resta in {vecchia}")
        esegui(["tar", "-xzf", str(cartella_b / "applicazione.tar.gz"), "-C", str(cartella.parent)], timeout=3600)
    originali = man.get("originali", {})
    if "servizio.service" in originali and not Path(originali["servizio.service"]).exists():
        shutil.copy2(cartella_b / "servizio.service", originali["servizio.service"])
        esegui(["systemctl", "daemon-reload"], timeout=60)
        info(f"  servizio ripristinato: {originali['servizio.service']}")
    if servizio:
        esegui(["systemctl", "enable", "--now", servizio], timeout=120)
    if _passaggio(conf):
        info("Il dominio resta su Metodo v3: per riportarlo al vecchio Metodo «metodoconsole v1 torna-a-v1».")
    else:
        web, rimessi = None, []
        for nome_file, origine in originali.items():
            if nome_file.startswith("sito-") and not Path(origine).exists():
                shutil.copy2(cartella_b / nome_file, origine)
                rimessi.append(origine)
        if rimessi:
            web = _server_web()
            _ricarica_web(web)
            info(f"  siti web ripristinati: {', '.join(rimessi)}")
    info(tinta("Vecchio Metodo ripristinato.", OK))
    return 0


def ferma_servizio_v1(servizio: str) -> tuple[list[str], str]:
    """Ferma e disattiva il servizio del vecchio Metodo e i socket che lo riaccendono (gunicorn_x.socket):
    altrimenti systemd lo riavvia alla prima richiesta. → (unità fermate, stato finale del servizio)."""
    unita = [servizio]
    r = esegui(["systemctl", "show", servizio, "-pTriggeredBy", "--value"], controlla=False, timeout=15)
    unita += [u for u in (r.stdout or "").split() if u.endswith(".socket")]
    socket = servizio.removesuffix(".service") + ".socket"
    r = esegui(["systemctl", "list-unit-files", socket, "--no-legend"], controlla=False, timeout=15)
    if socket not in unita and (r.stdout or "").strip().startswith(socket):
        unita.append(socket)
    # Prima i socket, poi il servizio.
    for u in sorted(unita, key=lambda x: not x.endswith(".socket")):
        esegui(["systemctl", "disable", "--now", u], controlla=False, timeout=120)
    stato = esegui(["systemctl", "is-active", servizio], controlla=False, timeout=15).stdout.strip()
    return unita, stato


def v1_passa_a_v3(conf: Conf, dc: Compose, a: argparse.Namespace, m: Metodo1) -> int:
    dominio = a.dominio or m.dominio
    if not dominio:
        raise Errore("Indica il dominio: metodoconsole v1 passa-a-v3 --dominio metodo.esempio.it")
    if _passaggio(conf):
        raise Errore("Il dominio è già passato a Metodo v3 (metodoconsole v1 stato).")
    env = leggi_env(conf)
    porta = env.get("METODO_PORTA", "8000")
    web = _server_web()
    siti = _siti_del_dominio(dominio)
    cert, chiave = _certificato(dominio, siti)
    info(tinta(f"Passaggio di {dominio} a Metodo v3", "titolo"))
    info(f"  oggi lo servono: {', '.join(map(str, siti)) or 'nessun sito di ' + web}")
    info(f"  diventerà: {web} -> Metodo v3 (127.0.0.1:{porta}){', HTTPS con ' + cert if cert else ', solo http'}")
    info(f"  il vecchio Metodo ({m.servizio or 'servizio non trovato'}) viene fermato: resta installato")
    conferma(tinta("Gli utenti che aprono il dominio vedranno Metodo v3.", ATTENZIONE), "PASSA", a.si)
    conf.cartella_stato.mkdir(parents=True, exist_ok=True)
    salvati = conf.cartella_stato / f"metodo1-siti-{dt.datetime.now():%Y%m%d-%H%M%S}"
    salvati.mkdir()
    disattivati = []
    for sito in siti:
        shutil.copy2(sito, salvati / sito.name, follow_symlinks=True)
        nuovo = _posto_disattivato(sito)
        sito.rename(nuovo)
        disattivati.append({"originale": str(sito), "disattivato": str(nuovo)})
    cartella_siti = (SITI_NGINX if web == "nginx" else SITI_APACHE)[0].parent / "sites-available"
    if not cartella_siti.is_dir():
        cartella_siti = siti[0].parent if siti else SITI_NGINX[1]
    nome_sito = f"metodo-v3-{dominio}" + (".conf" if web == "apache" or cartella_siti.name == "conf.d" else "")
    nuovo_sito = cartella_siti / nome_sito
    nuovo_sito.write_text(sito_v3(web, dominio, porta, cert, chiave))
    attivo = nuovo_sito
    if cartella_siti.name == "sites-available":
        attivo = cartella_siti.parent / "sites-enabled" / nome_sito
        if not attivo.exists():
            attivo.symlink_to(nuovo_sito)
    stato = {
        "quando": dt.datetime.now().isoformat(timespec="seconds"),
        "dominio": dominio,
        "web": web,
        "disattivati": disattivati,
        "creati": [str(nuovo_sito), str(attivo)],
        "copie": str(salvati),
        "servizio": m.servizio,
        "env_prima": str(salvati / "env-v3"),
    }
    try:
        _ricarica_web(web)
    except Errore:
        for f in {Path(x) for x in stato["creati"]}:
            f.unlink(missing_ok=True)
        for d in disattivati:
            Path(d["disattivato"]).rename(d["originale"])
        raise
    file_env = conf.cartella / ".env"
    if file_env.exists():
        shutil.copy2(file_env, salvati / "env-v3")
        file_env.write_text(aggiungi_dominio_env(file_env.read_text(), dominio))
        passo("Riavvio di Metodo v3 con il nuovo dominio…")
        dc("up", "-d", uscita=None, timeout=600)
    acceso = ""
    if m.servizio:
        stato["unita_fermate"], acceso = ferma_servizio_v1(m.servizio)
    (conf.cartella_stato / STATO_PASSAGGIO).write_text(json.dumps(stato, indent=2))
    if acceso == "active":
        avviso(f"Il servizio {m.servizio} è ancora acceso: sudo metodoconsole v1 ferma (o systemctl status).")
    info(tinta(f"{dominio} ora porta a Metodo v3; il vecchio Metodo è fermo (oscurato).", OK))
    info("  " + controlla_dns(dominio))
    info(f"  In {CONF_PREDEFINITA} metti url_pubblico = https://{dominio} nella sezione [metodo].")
    info("  Per tornare indietro: sudo metodoconsole v1 torna-a-v1")
    return 0


def v1_ferma(conf: Conf, dc: Compose, a: argparse.Namespace, m: Metodo1) -> int:
    """Ferma il servizio del vecchio Metodo (e i suoi socket), anche dopo passa-a-v3."""
    p = _passaggio(conf)
    servizio = m.servizio or (p or {}).get("servizio", "")
    if not servizio:
        raise Errore("Non trovo il servizio del vecchio Metodo: indicalo in [metodo1] servizio = …")
    if not p:
        conferma(
            tinta("Il dominio porta ancora al vecchio Metodo: fermandolo non risponderà più.", ATTENZIONE),
            "FERMA",
            a.si,
        )
    if p is not None:
        sposta_siti_rimasti_accesi(conf, p)
    unita, stato = ferma_servizio_v1(servizio)
    if p is not None:
        p["unita_fermate"] = list(dict.fromkeys([*p.get("unita_fermate", []), *unita]))
        (conf.cartella_stato / STATO_PASSAGGIO).write_text(json.dumps(p, indent=2))
    if stato == "active":
        raise Errore(
            f"{servizio} è ancora acceso: qualcos'altro lo riavvia. "
            f"Guarda: systemctl status {servizio} e systemctl list-dependencies --reverse {servizio}"
        )
    info(tinta(f"Vecchio Metodo fermo e disattivato ({', '.join(unita)}).", OK))
    return 0


def v1_torna_a_v1(conf: Conf, dc: Compose, a: argparse.Namespace, m: Metodo1) -> int:
    p = _passaggio(conf)
    if not p:
        raise Errore("Il dominio non è mai passato a Metodo v3 con MetodoConsole: niente da annullare.")
    conferma(tinta(f"{p['dominio']} tornerà al vecchio Metodo.", ATTENZIONE), "TORNA", a.si)
    for f in {Path(x) for x in p["creati"]}:
        f.unlink(missing_ok=True)
    for d in p["disattivati"]:
        if Path(d["disattivato"]).exists() or Path(d["disattivato"]).is_symlink():
            Path(d["disattivato"]).rename(d["originale"])
    _ricarica_web(p["web"])
    for u in p.get("unita_fermate") or ([p["servizio"]] if p.get("servizio") else []):
        esegui(["systemctl", "enable", "--now", u], controlla=False, timeout=120)
    env_prima = Path(p.get("env_prima", ""))
    if env_prima.is_file():
        shutil.copy2(env_prima, conf.cartella / ".env")
        dc("up", "-d", uscita=None, timeout=600)
    (conf.cartella_stato / STATO_PASSAGGIO).unlink()
    info(tinta(f"{p['dominio']} porta di nuovo al vecchio Metodo.", OK))
    return 0


def v1_elimina(conf: Conf, dc: Compose, a: argparse.Namespace, m: Metodo1) -> int:
    _serve(m, "cartella", "database")
    assert m.cartella is not None
    cartella = m.cartella.resolve()
    if not _firma_metodo1(cartella) or cartella in (Path("/"), Path.home(), conf.cartella.resolve()):
        raise Errore(f"{cartella} non sembra la cartella del vecchio Metodo: eliminazione annullata.")
    p = _passaggio(conf)
    if p is None and not a.senza_passaggio:
        raise Errore(
            "Il dominio del vecchio Metodo non è ancora passato a Metodo v3: prima «metodoconsole v1 passa-a-v3» "
            "(oppure --senza-passaggio se il dominio non serve più)."
        )
    info(tinta("Eliminazione COMPLETA del vecchio Metodo", "titolo"))
    info(f"  cartella {cartella} · database {m.database} · servizio {m.servizio or '-'}")
    if p:
        info(f"  siti web disattivati del dominio {p['dominio']}")
    conferma(
        tinta(
            "Applicazione e database del vecchio Metodo saranno cancellati dal server (prima si fa un backup).", ERRORE
        ),
        "ELIMINA",
        a.si,
    )
    backup = esegui_backup_v1(m, "prima-di-eliminare")
    servizio = m.servizio or (_passaggio(conf) or {}).get("servizio", "")
    if servizio:
        for nome in ferma_servizio_v1(servizio)[0]:
            r = esegui(["systemctl", "show", nome, "-pFragmentPath"], controlla=False, timeout=15)
            unita = Path(r.stdout.strip().partition("=")[2]) if r.returncode == 0 else None
            if unita and unita.is_file() and str(unita).startswith("/etc/systemd/"):
                unita.unlink()
                info(f"  servizio rimosso: {unita}")
        esegui(["systemctl", "daemon-reload"], timeout=60)
    # Niente più allineamenti né ponte verso il database del vecchio Metodo.
    for unita in (TIMER_ALLINEA, "metodoconsole-ponte-db.service"):
        esegui(["systemctl", "disable", "--now", unita], controlla=False, timeout=60)
    passo(f"Database {m.database}…")
    _postgres("dropdb", "--if-exists", m.database, timeout=600)
    passo(f"Cartella {cartella}…")
    shutil.rmtree(cartella)
    if p:
        for d in p["disattivati"]:
            Path(d["disattivato"]).unlink(missing_ok=True)
    info(tinta("Vecchio Metodo eliminato: sul server resta solo Metodo v3.", OK))
    info(f"  Backup per ogni evenienza: {backup} (sudo metodoconsole v1 ripristina {backup.name}).")
    if leggi_env(conf).get("METODO_DB_URL"):
        info(f"  Togli METODO_DB_URL da {conf.cartella / '.env'} (non serve più) e riavvia Metodo v3.")
    return 0


def cmd_versione(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    info(f"MetodoConsole {VERSIONE} — Metodo v2 {versione_codice(conf)} in {conf.cartella}")
    return 0


# ============================================================================================ prelievo
LOG_PRELIEVO = "/app/media/prelievo-metodo.log"  # nel volume dei file: resta anche dopo il container


def nome_prelievo(conf: Conf) -> str:
    """Container dedicato al prelievo: separato da «web», continua anche se si chiude la sessione SSH."""
    base = conf.progetto or conf.cartella.name or "metodo"
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in base.lower()) + "-prelievo"


def leggi_env(conf: Conf) -> dict[str, str]:
    valori: dict[str, str] = {}
    env = conf.cartella / ".env"
    if not env.exists():
        return valori
    for riga in env.read_text(encoding="utf-8", errors="replace").splitlines():
        riga = riga.strip()
        if riga and not riga.startswith("#") and "=" in riga:
            k, v = riga.split("=", 1)
            valori[k.strip()] = v.strip().strip("'\"")
    return valori


def url_metodo(conf: Conf, *, chiedi: bool = True) -> dict[str, str]:
    """Ambiente da passare al container: vuoto se METODO_DB_URL è già nel .env di Metodo v2.

    In alternativa si legge dall'ambiente o si chiede (senza eco): l'URL contiene una password e così non
    finisce né nella riga di comando (visibile con ps) né nella cronologia della shell."""
    if leggi_env(conf).get("METODO_DB_URL"):
        return {}
    if os.environ.get("METODO_DB_URL"):
        return {"METODO_DB_URL": os.environ["METODO_DB_URL"]}
    if not chiedi or not sys.stdin.isatty():
        raise Errore(
            f"Manca l'indirizzo del database di Metodo: aggiungi METODO_DB_URL a {conf.cartella / '.env'} "
            "(vedi .env.example) oppure esporta la variabile prima del comando."
        )
    url = getpass.getpass("Database di Metodo (postgres://utente:password@host:porta/nome): ").strip()
    if not url.startswith(("postgres://", "postgresql://")):
        raise Errore("Indirizzo non valido: deve iniziare con postgres://")
    return {"METODO_DB_URL": url}


def stato_container(nome: str) -> dict[str, Any] | None:
    r = esegui(["docker", "inspect", "--format", "{{json .State}}", nome], controlla=False, timeout=20)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    return json.loads(r.stdout)


def _ora_docker(testo: str) -> str:
    try:
        # timezone.utc e non datetime.UTC: MetodoConsole gira anche con Python 3.10 (Ubuntu 22.04)
        quando = dt.datetime.fromisoformat(testo[:19]).replace(tzinfo=dt.timezone.utc).astimezone()  # noqa: UP017
    except ValueError:
        return testo
    return quando.strftime("%d/%m/%Y %H:%M")


def descrivi_prelievo(st: dict[str, Any] | None) -> Esito | None:
    if st is None:
        return None
    if st.get("Running"):
        return Esito("Prelievo da Metodo", OK, f"in corso dal {_ora_docker(st.get('StartedAt', ''))}", "app")
    codice = st.get("ExitCode")
    fine = _ora_docker(st.get("FinishedAt", ""))
    if codice == 0:
        return Esito("Prelievo da Metodo", OK, f"completato il {fine}", "app")
    return Esito(
        "Prelievo da Metodo",
        ATTENZIONE,
        f"interrotto il {fine} (codice {codice}): metodoconsole prelievo log, poi prelievo avvia per riprendere",
        "app",
    )


def opzioni_prelievo(a: argparse.Namespace) -> list[str]:
    opzioni = ["--log", LOG_PRELIEVO]
    for nome in ("blocco", "max_kb", "pausa", "timeout", "tentativi"):
        valore = getattr(a, nome, None)
        if valore is not None:
            opzioni += [f"--{nome.replace('_', '-')}", str(valore)]
    if getattr(a, "solo", None):
        opzioni += ["--solo", *a.solo]
    if getattr(a, "ricomincia", None):
        opzioni += ["--ricomincia", *a.ricomincia]
    if getattr(a, "giorni", None) is not None:
        opzioni += ["--giorni", str(a.giorni)]
    if getattr(a, "dal_anno", None):
        opzioni += ["--dal-anno", str(a.dal_anno)]
    return opzioni


TIMER_ALLINEA = "metodoconsole-allinea.timer"


def root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def cmd_allinea(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    """Allineamento tra Metodo v1 (il vecchio Metodo) e v3, nei due versi.

    * ``allinea v3`` (coesistenza, vale Metodo v1): porta in v3 i record nuovi e rilegge gli ordini vivi.
    * ``allinea v1`` (dopo il passaggio, vale v3): riporta in Metodo v1 ordini, righe, note e storico scadenze
      cambiati in v3; Metodo v1 resta in consultazione. Dopo il primo, ``allinea v3`` si rifiuta (``--forza``).

    Resta in primo piano e finisce in pochi minuti: si può lanciare spesso, anche in automatico ogni giorno a un
    orario scelto (--automatico 03:15)."""
    verso = getattr(a, "verso", None) or "v3"
    if a.automatico:
        return _allinea_automatico(a.automatico, verso)
    st = stato_container(nome_prelievo(conf))
    if st and st.get("Running"):
        raise Errore("È in corso un prelievo completo: aspetta che finisca (metodoconsole prelievo stato).")
    controlla_immagine(conf)
    amb = url_metodo(conf, chiedi=sys.stdin.isatty())
    with lucchetto(conf, "allinea"):
        if a.backup:
            with lucchetto(conf, "operazione"):
                passo("Backup di sicurezza prima dell'allineamento…")
                info(f"  backup {esegui_backup(conf, dc, 'prima-dell-allineamento', con_file=False).nome}")
        anni = f"dal {a.dal_anno}" if a.dal_anno else "dell'anno in corso"
        opzioni = ["--giorni", str(a.giorni)]
        if a.dal_anno:
            opzioni += ["--dal-anno", str(a.dal_anno)]
        if verso == "v1":
            passo(f"Allineo Metodo v1 con v3 (ordini {anni} aperti, degli ultimi {a.giorni} giorni o cambiati)…")
            comando = "allinea_metodo_v1"
            opzioni += [f"--{x}" for x in ("prova", "conferma") if getattr(a, x, False)]
        else:
            passo(f"Allineo v3 con Metodo v1 (dati nuovi; ordini {anni} aperti o degli ultimi {a.giorni} giorni)…")
            comando = "preleva_da_metodo"
            # Utenti e lavoratori si gestiscono in Metodo v3: l'allineamento non li importa.
            opzioni += ["--log", LOG_PRELIEVO, "--senza-anagrafiche"]
            for nome in ("max_kb", "pausa", "tentativi"):
                if getattr(a, nome, None) is not None:
                    opzioni += [f"--{nome.replace('_', '-')}", str(getattr(a, nome))]
            if getattr(a, "forza", False):
                opzioni.append("--forza")
        r = dc(
            "run",
            "--rm",
            "-T",
            *(["-e", "METODO_DB_URL"] if amb else []),
            "web",
            "python",
            "manage.py",
            comando,
            *opzioni,
            ambiente=amb,
            uscita=None,
            controlla=False,
            timeout=a.durata_massima * 60,
        )
    if r.returncode != 0:
        if verso == "v1":
            if a.avvisa:
                invia_avviso(conf, dc, "Allineamento verso Metodo v1 NON riuscito", "Vedi il registro di Metodo v3.\n")
            raise Errore("Allineamento verso Metodo v1 non riuscito (vedi il messaggio sopra; rilancialo quando vuoi).")
        if a.avvisa:
            invia_avviso(conf, dc, "Allineamento con Metodo NON riuscito", "Vedi: metodoconsole prelievo log\n")
        raise Errore("Allineamento non riuscito: metodoconsole prelievo log (rilancialo: riprende da dov'era).")
    if verso != "v1":
        # Le tracciature importate puntano ai file di Metodo v1: si copiano quelli che mancano in v3.
        try:
            m = metodo1(conf)
            if m.cartella is not None:
                esegui_copia_file_v1(dc, m)
        except Exception as exc:
            avviso(f"Copia dei file da Metodo v1 non riuscita: {exc} (rilancia: metodoconsole v1 copia-file)")
    info(tinta("Allineamento completato.", OK))
    return 0


SYSTEMD = Path("/etc/systemd/system")
# Gli orari sono quelli italiani (come in Metodo v2), anche se il server è in UTC: systemd li converte da sé.
FUSO_ORARIO = "Europe/Rome"
ORARIO = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def orari_allinea(testo: str) -> list[str]:
    """«3:15» → ["03:15"]; «06:00,13:30» → ["06:00", "13:30"] (più volte al giorno). Errore se non valido."""
    orari = []
    for parte in testo.replace(" ", "").split(","):
        m = ORARIO.match(parte)
        if not m:
            raise Errore(f"Orario non valido: «{parte}». Scrivilo come HH:MM, es. 03:15 (o più orari: 06:00,13:30).")
        orari.append(f"{int(m.group(1)):02d}:{m.group(2)}")
    return sorted(set(orari))


def servizio_allinea(verso: str) -> str:
    return (
        "[Unit]\n"
        f"Description=MetodoConsole: allineamento automatico (allinea {verso})\n"
        "After=docker.service\nRequires=docker.service\n\n"
        "[Service]\nType=oneshot\n"
        f"ExecStart=/usr/local/bin/metodoconsole allinea {verso} --avvisa\n"
        "Nice=10\nIOSchedulingClass=idle\n"
    )


def timer_allinea(orari: list[str]) -> str:
    calendari = "\n".join(f"OnCalendar=*-*-* {o}:00 {FUSO_ORARIO}" for o in orari)
    return (
        "[Unit]\n"
        f"Description=MetodoConsole: allineamento con Metodo ogni giorno alle {', '.join(orari)} (ora italiana)\n\n"
        "[Timer]\n"
        f"{calendari}\n"
        "# Se il server era spento a quell'ora, l'allineamento parte appena si riaccende.\n"
        "Persistent=true\n\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )


def _allinea_automatico(scelta: str, verso: str = "v3") -> int:
    scelta = scelta.strip().lower()
    if scelta == "stato":
        r = esegui(["systemctl", "list-timers", TIMER_ALLINEA, "--all", "--no-pager"], controlla=False, timeout=30)
        attivo = esegui(["systemctl", "is-active", TIMER_ALLINEA], controlla=False, timeout=30).stdout.strip()
        info(f"Allineamento automatico: {'acceso' if attivo == 'active' else 'spento'}")
        if attivo == "active":
            info(r.stdout.rstrip())
        return 0
    if not root():
        raise Errore(f"Serve root: sudo metodoconsole allinea {verso} --automatico HH:MM (oppure off)")
    if scelta == "off":
        esegui(["systemctl", "disable", "--now", TIMER_ALLINEA], timeout=60, controlla=False)
        info("Allineamento automatico spento.")
        return 0
    orari = orari_allinea(scelta)
    # Un solo allineamento automatico: nel verso scelto (prima del passaggio v3, dopo v1).
    (SYSTEMD / "metodoconsole-allinea.service").write_text(servizio_allinea(verso))
    (SYSTEMD / TIMER_ALLINEA).write_text(timer_allinea(orari))
    esegui(["systemctl", "daemon-reload"], timeout=60)
    esegui(["systemctl", "enable", TIMER_ALLINEA], timeout=60)
    esegui(["systemctl", "restart", TIMER_ALLINEA], timeout=60)  # riprende subito il nuovo orario
    info(tinta(f"Allineamento automatico ({verso}) acceso: ogni giorno alle {', '.join(orari)} (ora italiana).", OK))
    info("  Quando:  sudo metodoconsole allinea --automatico stato")
    info("  Esito:   journalctl -u metodoconsole-allinea --since yesterday")
    if "02:30" in orari:
        info(tinta("  Alle 02:30 parte anche il backup notturno: meglio un altro orario.", ATTENZIONE))
    return 0


def cmd_prelievo(conf: Conf, dc: Compose, a: argparse.Namespace) -> int:
    nome = nome_prelievo(conf)
    st = stato_container(nome)
    in_corso = bool(st and st.get("Running"))

    if a.azione == "verifica":
        amb = url_metodo(conf)
        cmd = ["run", "--rm", "-T", *(["-e", "METODO_DB_URL"] if amb else []), "web"]
        return dc(
            *cmd,
            "python",
            "manage.py",
            "preleva_da_metodo",
            "--verifica",
            # Una verifica deve rispondere subito: 2 tentativi, non i molti del prelievo vero e proprio.
            "--tentativi",
            str(a.tentativi or 2),
            ambiente=amb,
            uscita=None,
            controlla=False,
            timeout=600,
        ).returncode

    if a.azione == "avvia":
        controlla_immagine(conf)
        if in_corso:
            raise Errore("Un prelievo è già in corso: metodoconsole prelievo stato / prelievo log -f")
        amb = url_metodo(conf)
        if not a.senza_backup:
            with lucchetto(conf, "operazione"):
                passo("Backup di sicurezza prima del prelievo…")
                b = esegui_backup(conf, dc, "prima-del-prelievo", con_file=False)
                info(f"  backup {b.nome}")
        if st is not None:
            esegui(["docker", "rm", nome], timeout=60)  # il container del prelievo precedente, già fermo
        passo("Avvio il prelievo in un container dedicato…")
        dc(
            "run",
            "-d",
            "--name",
            nome,
            *(["-e", "METODO_DB_URL"] if amb else []),
            "web",
            "python",
            "manage.py",
            "preleva_da_metodo",
            *opzioni_prelievo(a),
            ambiente=amb,
            timeout=600,
        )
        info(tinta("Prelievo avviato: continua anche se chiudi la sessione.", OK))
        info("  Avanzamento:  metodoconsole prelievo log -f")
        info("  Stato:        metodoconsole prelievo stato")
        info("  Interrompi:   metodoconsole prelievo ferma   (poi «prelievo avvia» riprende da dove era)")
        return 0

    if a.azione == "stato":
        e = descrivi_prelievo(st)
        if e is None:
            info("Nessun prelievo avviato con MetodoConsole.")
        else:
            info(f"  {tinta(ETICHETTA[e.esito], e.esito)}  {e.dettaglio}")
        if dc.servizi().get("web", {}).get("State") == "running":
            info(tinta("\nAvanzamento salvato in Metodo v2", "titolo"))
            r = dc.manage("preleva_da_metodo", "--stato", controlla=False, timeout=60)
            info(r.stdout.rstrip() or r.stderr.strip())
        if st is not None:
            info(tinta("\nUltime righe del log", "titolo"))
            r = esegui(["docker", "logs", "--tail", "8", nome], controlla=False, timeout=30)
            info((r.stdout + r.stderr).rstrip())
        return 0

    if st is None:
        info("Nessun prelievo avviato con MetodoConsole.")
        return 0

    if a.azione == "log":
        argomenti = ["docker", "logs", "--tail", str(a.righe)] + (["--follow"] if a.segui else []) + [nome]
        with contextlib.suppress(KeyboardInterrupt):
            subprocess.run(argomenti)
        return 0

    # ferma: Ctrl+C al comando, che chiude il blocco in corso e stampa il riepilogo
    if not in_corso:
        info("Il prelievo non è in corso.")
        return 0
    passo("Interrompo il prelievo…")
    esegui(["docker", "kill", "--signal", "SIGINT", nome], controlla=False, timeout=30)
    fine = time.time() + 120
    while time.time() < fine and (stato_container(nome) or {}).get("Running"):
        time.sleep(2)
    if (stato_container(nome) or {}).get("Running"):
        esegui(["docker", "stop", nome], controlla=False, timeout=120)
    info("Prelievo interrotto. Rilancia «metodoconsole prelievo avvia» per riprendere da dove era arrivato.")
    return 0


# ================================================================================================== main
def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="metodoconsole", description="Controllo del server Metodo v2 (Docker su Debian).")
    p.add_argument("--conf", help=f"file di configurazione (predefinito {CONF_PREDEFINITA})")
    s = p.add_subparsers(dest="comando", required=True, metavar="COMANDO")

    def sub(nome: str, funzione: Any, aiuto: str) -> argparse.ArgumentParser:
        x = s.add_parser(nome, help=aiuto, description=aiuto)
        x.set_defaults(funzione=funzione)
        return x

    sub("stato", cmd_stato, "servizi in esecuzione e ultimo backup")
    x = sub(
        "diagnostica",
        cmd_diagnostica,
        "controllo del server per aree: sistema, sicurezza, web, posta, database, django, docker, metodo (0/1/2)",
    )
    x.add_argument("--json", action="store_true")
    x.add_argument("--area", nargs="+", choices=["metodo", *AREE], metavar="AREA", help="solo queste aree")
    x.add_argument("--elenco", action="store_true", help="mostra le aree e quali sono state trovate sul server")
    x.add_argument("--avvisa", action="store_true", help="invia un'email se ci sono problemi (o quando si risolvono)")
    x.add_argument("--silenzioso", action="store_true", help="stampa solo se qualcosa non va")
    x = sub("backup", cmd_backup, "backup di database, file caricati e .env, con verifica e rotazione")
    x.add_argument("--nota", help="breve descrizione (i backup con nota non vengono ruotati automaticamente)")
    x.add_argument("--solo-database", action="store_true", help="senza i file caricati")
    x.add_argument("--avvisa", action="store_true", help="email se il backup non riesce")
    sub("backup-elenco", cmd_backup_elenco, "elenco dei backup")
    x = sub("backup-verifica", cmd_backup_verifica, "controlla integrità e leggibilità di un backup")
    x.add_argument("nome", help="nome del backup (anche solo l'inizio) o «ultimo»")
    x = sub("ripristina", cmd_ripristina, "ripristina database e file da un backup (fa prima un backup di sicurezza)")
    x.add_argument("nome", help="nome del backup (anche solo l'inizio) o «ultimo»")
    x.add_argument("--solo-database", action="store_true", help="lascia i file caricati come sono")
    x.add_argument("--senza-backup-sicurezza", action="store_true")
    x.add_argument("--si", action="store_true", help="non chiedere conferma")
    x = sub("aggiorna", cmd_aggiorna, "git pull, backup, ricostruzione e riavvio, diagnostica")
    x.add_argument("--senza-backup", action="store_true")
    x.add_argument("--forza", action="store_true", help="ricostruisci anche se il codice non è cambiato")
    for nome, funzione, aiuto in (
        ("avvia", cmd_avvia, "avvia Metodo v2 (o i servizi indicati)"),
        ("ferma", cmd_ferma, "ferma Metodo v2 (o i servizi indicati)"),
        ("riavvia", cmd_riavvia, "riavvia Metodo v2 (o i servizi indicati)"),
    ):
        x = sub(nome, funzione, aiuto)
        x.add_argument("servizi", nargs="*", metavar="SERVIZIO")
        if nome == "avvia":
            x.add_argument("--ricostruisci", action="store_true", help="ricostruisci l'immagine dal codice attuale")
    x = sub("log", cmd_log, "log dei servizi")
    x.add_argument("servizi", nargs="*", metavar="SERVIZIO")
    x.add_argument("-f", "--segui", action="store_true")
    x.add_argument("-n", "--righe", type=int, default=200)
    x.add_argument("--da", help="es. 2h, 30m, 2026-01-31")
    x.add_argument("--errori", action="store_true", help="solo righe di errore (ultime 24 ore)")
    x = sub("manage", cmd_manage, "esegue un comando di Django (es. manage createsuperuser)")
    x.add_argument("argomenti", nargs=argparse.REMAINDER)
    sub("psql", cmd_psql, "console SQL del database")
    x = sub("prelievo", cmd_prelievo, "preleva i dati dal Metodo in produzione (a blocchi, riprendibile)")
    x.add_argument(
        "azione",
        choices=("verifica", "avvia", "stato", "log", "ferma"),
        help="verifica: connessione e volumi · avvia: avvia o riprende · stato · log · ferma",
    )
    x.add_argument("--max-kb", type=float, help="banda massima in KB/s (predefinito 1024, 0 = nessun limite)")
    x.add_argument("--pausa", type=float, help="secondi di pausa tra due letture (predefinito 0.2)")
    x.add_argument("--blocco", type=int, help="record per lettura (predefinito 2000)")
    x.add_argument("--timeout", type=int, help="durata massima di una lettura su Metodo, in secondi")
    x.add_argument("--tentativi", type=int, help="tentativi se Metodo non risponde")
    x.add_argument("--solo", nargs="+", metavar="PASSO", help="solo questi passi (es. ordini righe)")
    x.add_argument("--ricomincia", nargs="+", metavar="PASSO", help="rilegge e aggiorna (ordini righe consegne…)")
    x.add_argument("--senza-backup", action="store_true", help="avvia senza il backup di sicurezza")
    x.add_argument("-f", "--segui", action="store_true", help="con «log»: segue l'avanzamento")
    x.add_argument("-n", "--righe", type=int, default=50, help="con «log»: righe da mostrare")
    x.add_argument("--giorni", type=int, help="allineamento: ordini degli ultimi N giorni (predefinito 60)")
    x.add_argument("--dal-anno", type=int, help="allineamento: anche gli ordini degli anni precedenti, da questo")
    x = sub(
        "allinea",
        cmd_allinea,
        "v3: da Metodo v1 verso v3 (coesistenza) · v1: da v3 verso Metodo v1 (dopo il passaggio a v3)",
    )
    x.add_argument(
        "verso",
        nargs="?",
        choices=("v3", "v1"),
        default="v3",
        help="v3 = allinea v3 con Metodo v1 (predefinito) · v1 = allinea Metodo v1 con v3",
    )
    x.add_argument("--prova", action="store_true", help="con v1: mostra cosa cambierebbe, senza scrivere niente")
    x.add_argument("--conferma", action="store_true", help="con v1, la prima volta: da qui in poi vale v3")
    x.add_argument("--forza", action="store_true", help="con v3: anche se v3 è già il riferimento (dopo allinea v1)")
    x.add_argument("--giorni", type=int, default=60, help="oltre agli aperti, ordini degli ultimi N giorni (60)")
    x.add_argument(
        "--dal-anno",
        type=int,
        help="allinea anche gli ordini degli anni precedenti, da questo (di base: anno in corso)",
    )
    x.add_argument("--backup", action="store_true", help="fa prima un backup del database")
    x.add_argument("--max-kb", type=float, help="banda massima in KB/s (predefinito 1024, 0 = nessun limite)")
    x.add_argument("--pausa", type=float, help="secondi di pausa tra due letture (predefinito 0.2)")
    x.add_argument("--tentativi", type=int, help="tentativi se Metodo non risponde")
    x.add_argument("--durata-massima", type=int, default=120, help="minuti dopo cui interrompere (120)")
    x.add_argument("--avvisa", action="store_true", help="email agli amministratori se non riesce")
    x.add_argument(
        "--automatico",
        metavar="HH:MM|off|stato",
        help="ogni giorno a quell'ora (es. 03:15; più orari: 06:00,13:30), off per spegnerlo, stato per vederlo",
    )
    x = sub("v1", cmd_v1, "vecchio Metodo (v1) sullo stesso server: backup, ripristino, passaggio a v3, eliminazione")
    x.add_argument(
        "azione",
        choices=(
            "stato",
            "backup",
            "elenco",
            "ripristina",
            "passa-a-v3",
            "torna-a-v1",
            "elimina",
            "copia-file",
            "ferma",
        ),
        help="stato · backup · elenco · ripristina [NOME] · passa-a-v3: il dominio porta a v3 e v1 si ferma · "
        "torna-a-v1: annulla il passaggio · elimina: cancella applicazione e database di v1 · "
        "copia-file: copia in v3 i file delle tracciature (foto e documenti degli ordini) che mancano · "
        "ferma: ferma e disattiva il servizio del vecchio Metodo (e i suoi socket)",
    )
    x.add_argument("nome", nargs="?", help="con ripristina: nome del backup (predefinito: l'ultimo)")
    x.add_argument("--nota", help="con backup: testo nel nome del backup")
    x.add_argument("--dominio", help="con passa-a-v3: dominio da portare a v3 (predefinito: quello di v1)")
    x.add_argument("--solo-database", action="store_true", help="con ripristina: solo il database")
    x.add_argument("--solo-applicazione", action="store_true", help="con ripristina: solo l'applicazione")
    x.add_argument("--senza-passaggio", action="store_true", help="con elimina: anche se il dominio non è passato")
    x.add_argument("--si", action="store_true", help="non chiede conferma")
    sub("pannello", cmd_pannello, "interfaccia a schermo intero: Docker, sicurezza, disco, backup (anche via SSH)")
    sub("versione", cmd_versione, "versione di MetodoConsole e di Metodo v2")
    return p


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv and sys.stdin.isatty() and sys.stdout.isatty():
        argv = ["pannello"]  # «metodoconsole» da solo, in un terminale, apre il pannello
    a = parser().parse_args(argv)
    try:
        conf = leggi_conf(a.conf)
        return a.funzione(conf, Compose(conf), a)
    except Errore as exc:
        print(tinta(f"Errore: {exc}", ERRORE), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrotto.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
