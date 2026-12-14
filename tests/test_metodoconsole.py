"""MetodoConsole: le parti che non richiedono Docker (rotazione, avvisi, backup su disco, configurazione)."""

import contextlib
import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "metodoconsole", Path(__file__).resolve().parent.parent / "MetodoConsole" / "metodoconsole.py"
)
mc = importlib.util.module_from_spec(_spec)
sys.modules["metodoconsole"] = mc  # serve alle dataclass del modulo
_spec.loader.exec_module(mc)


def _b(quando: str, nota: str = "") -> "mc.Backup":
    d = dt.datetime.strptime(quando, "%Y-%m-%d %H:%M")
    nome = d.strftime(mc.FORMATO_NOME) + (f"-{nota}" if nota else "")
    return mc.Backup(nome, Path(nome), d, 1, {})


def test_rotazione_giorni_settimane_mesi():
    # un backup al giorno per 120 giorni, dal più recente
    oggi = dt.datetime(2026, 11, 20, 2, 30)
    elenco = [_b((oggi - dt.timedelta(days=i)).strftime("%Y-%m-%d %H:%M")) for i in range(120)]
    via = {b.nome for b in mc.da_eliminare(elenco, 7, 4, 3)}
    tenuti = [b for b in elenco if b.nome not in via]
    assert elenco[0] in tenuti and all(b in tenuti for b in elenco[:7])  # ultimi 7 giorni
    assert len(tenuti) <= 7 + 4 + 3 and elenco[-1].nome in via
    mesi = {(b.quando.year, b.quando.month) for b in tenuti}
    assert len(mesi) == 3
    # Predefiniti: 1 giornaliero, 3 settimanali, 1 mensile (ven 20/11: la settimana corrente e le 2 prima).
    tenuti = [b.quando.strftime("%d/%m") for b in elenco if b not in mc.da_eliminare(elenco, 1, 3, 1)]
    assert tenuti == ["20/11", "15/11", "08/11"]


def test_un_solo_backup_prima_dell_aggiornamento_e_ultimo_mai_eliminato():
    elenco = [
        _b("2026-11-20 10:00", "prima-di-abc"),
        _b("2026-11-20 02:30"),
        _b("2026-11-19 16:00", "prima-di-xyz"),
        _b("2026-11-19 02:30"),
        _b("2026-11-01 09:00", "prima-di-vecchio"),
    ]
    via = [b.nome for b in mc.da_eliminare(elenco, 1, 0, 0)]
    assert via == [elenco[2].nome, elenco[3].nome, elenco[4].nome]
    assert mc.da_eliminare(elenco[:1], 0, 0, 0) == []


@pytest.mark.parametrize(
    ("precedente", "esito", "firma", "trascorse_ore", "atteso"),
    [
        ({}, mc.OK, "", 0, None),
        ({}, mc.ERRORE, "web:errore", 0, "problema"),
        ({"esito": mc.ERRORE, "firma": "web:errore", "avvisato_il": 0}, mc.ERRORE, "web:errore", 1, None),
        ({"esito": mc.ERRORE, "firma": "web:errore", "avvisato_il": 0}, mc.ERRORE, "web:errore", 7, "problema"),
        ({"esito": mc.ERRORE, "firma": "web:errore", "avvisato_il": 0}, mc.ERRORE, "db:errore", 1, "problema"),
        ({"esito": mc.ATTENZIONE, "firma": "x", "avvisato_il": 0}, mc.OK, "", 1, "risolto"),
    ],
)
def test_quando_avvisare(precedente, esito, firma, trascorse_ore, atteso):
    adesso = precedente.get("avvisato_il", 0) + trascorse_ore * 3600
    assert mc.decidi_avviso(precedente, esito, firma, adesso, 6) == atteso


def _crea_backup(cartella: Path, nome: str, contenuto: bytes = b"PGDMP...") -> Path:
    p = cartella / nome
    p.mkdir(parents=True)
    (p / "database.dump").write_bytes(contenuto)
    manifesto = {"file": {"database.dump": {"sha256": mc.impronta(p / "database.dump"), "byte": len(contenuto)}}}
    (p / "manifesto.json").write_text(json.dumps(manifesto))
    return p


def test_elenco_ricerca_e_verifica(tmp_path):
    conf = mc.Conf(backup_cartella=tmp_path)
    _crea_backup(tmp_path, "20261119-023000")
    p = _crea_backup(tmp_path, "20261120-023000-prima-di-abc1234")
    (tmp_path / ".20261120-030000.incompleto").mkdir()  # backup interrotto: ignorato
    assert [b.nome for b in mc.elenca_backup(conf)] == ["20261120-023000-prima-di-abc1234", "20261119-023000"]
    assert mc.trova_backup(conf, "ultimo").percorso == p
    assert mc.trova_backup(conf, "20261119").nome == "20261119-023000"
    assert mc.trova_backup(conf, "abc1234").percorso == p  # parte della nota
    with pytest.raises(mc.Errore, match="indica 2 backup"):
        mc.trova_backup(conf, "2026")
    b = mc.trova_backup(conf, "ultimo")
    assert mc.verifica_backup(conf, None, b) == []
    (p / "database.dump").write_bytes(b"alterato")
    assert "alterato" in mc.verifica_backup(conf, None, b)[0]


def test_configurazione(tmp_path):
    f = tmp_path / "mc.conf"
    f.write_text(
        "[metodo]\ncartella = /srv/dm\nfile_compose = compose.yaml compose.prod.yaml\n"
        "[backup]\nconserva_giornalieri = 3\ncopia_remota = nas:/backup\n[avvisi]\nemail = no\n"
    )
    c = mc.leggi_conf(str(f))
    assert c.cartella == Path("/srv/dm") and c.file_compose == ["compose.yaml", "compose.prod.yaml"]
    assert c.conserva_giornalieri == 3 and c.conserva_settimanali == 3 and c.conserva_mensili == 1
    assert c.copia_remota == "nas:/backup"
    assert c.avvisi_email is False
    base = mc.Compose(c).base()
    assert base[:4] == ["docker", "compose", "--project-directory", "/srv/dm"] and "/srv/dm/compose.prod.yaml" in base
    with pytest.raises(mc.Errore):
        mc.leggi_conf(str(tmp_path / "manca.conf"))


def test_riga_di_comando():
    a = mc.parser().parse_args(["ripristina", "ultimo", "--solo-database", "--si"])
    assert a.funzione is mc.cmd_ripristina and a.solo_database and a.si
    assert mc.parser().parse_args(["avvia", "--ricostruisci"]).ricostruisci


# ------------------------------------------------------------------------------------- prelievo da Metodo
class _ComposeFinto:
    def __init__(self):
        self.chiamate = []

    def __call__(self, *argomenti, **kw):
        self.chiamate.append((argomenti, kw))
        return mc.subprocess.CompletedProcess(argomenti, 0, "", "")

    def servizi(self):
        return {"web": {"State": "running"}, "db": {"State": "running"}}


def _conf(tmp_path, env=""):
    (tmp_path / ".env").write_text(env)
    return mc.Conf(cartella=tmp_path, cartella_stato=tmp_path / "stato", progetto="metodo")


def test_prelievo_avvia_con_backup_e_opzioni(tmp_path, monkeypatch):
    conf = _conf(tmp_path, "METODO_DB_URL='postgres://u:p@metodo/db'\n")
    dc = _ComposeFinto()
    backup = []
    monkeypatch.setattr(mc, "stato_container", lambda nome: None)
    monkeypatch.setattr(
        mc, "esegui_backup", lambda c, d, nota, con_file: backup.append(nota) or mc.Backup("b", tmp_path, None, 0, {})
    )
    a = mc.parser().parse_args(["prelievo", "avvia", "--max-kb", "256", "--pausa", "1", "--ricomincia", "ordini"])
    assert mc.cmd_prelievo(conf, dc, a) == 0
    assert backup == ["prima-del-prelievo"]
    ((argomenti, kw),) = dc.chiamate
    assert argomenti[:4] == ("run", "-d", "--name", "metodo-prelievo") and "-e" not in argomenti
    assert argomenti[argomenti.index("--max-kb") + 1] == "256.0" and "--ricomincia" in argomenti
    assert "--log" in argomenti and kw["ambiente"] == {}  # URL già nel .env: non passa dalla riga di comando


def test_prelievo_non_parte_due_volte_e_url_mancante(tmp_path, monkeypatch):
    conf = _conf(tmp_path)
    monkeypatch.setattr(mc, "stato_container", lambda nome: {"Running": True})
    a = mc.parser().parse_args(["prelievo", "avvia"])
    with pytest.raises(mc.Errore, match="già in corso"):
        mc.cmd_prelievo(conf, _ComposeFinto(), a)
    monkeypatch.delenv("METODO_DB_URL", raising=False)
    monkeypatch.setattr(mc.sys.stdin, "isatty", lambda: False)
    with pytest.raises(mc.Errore, match="METODO_DB_URL"):
        mc.url_metodo(conf)
    monkeypatch.setenv("METODO_DB_URL", "postgres://x")
    assert mc.url_metodo(conf) == {"METODO_DB_URL": "postgres://x"}


def test_allinea_in_primo_piano_senza_backup(tmp_path, monkeypatch):
    conf = _conf(tmp_path, "METODO_DB_URL='postgres://u:p@metodo/db'\n")
    dc = _ComposeFinto()
    monkeypatch.setattr(mc, "stato_container", lambda nome: None)
    monkeypatch.setattr(mc, "esegui_backup", lambda *a, **k: pytest.fail("niente backup senza --backup"))
    a = mc.parser().parse_args(["allinea", "--giorni", "30"])
    assert a.funzione is mc.cmd_allinea and mc.cmd_allinea(conf, dc, a) == 0
    ((argomenti, kw),) = dc.chiamate
    assert argomenti[:3] == ("run", "--rm", "-T") and "preleva_da_metodo" in argomenti
    assert argomenti[argomenti.index("--giorni") + 1] == "30" and kw["uscita"] is None and kw["ambiente"] == {}
    assert "--dal-anno" not in argomenti  # di base: solo l'anno in corso
    dc.chiamate.clear()
    mc.cmd_allinea(conf, dc, mc.parser().parse_args(["allinea", "--dal-anno", "2025"]))
    ((argomenti, _),) = dc.chiamate
    assert argomenti[argomenti.index("--dal-anno") + 1] == "2025"
    # Con un prelievo completo in corso non parte.
    monkeypatch.setattr(mc, "stato_container", lambda nome: {"Running": True})
    with pytest.raises(mc.Errore, match="prelievo completo"):
        mc.cmd_allinea(conf, dc, a)


def test_allinea_non_riuscito_e_avvisa(tmp_path, monkeypatch):
    conf = _conf(tmp_path, "METODO_DB_URL='postgres://u:p@metodo/db'\n")
    avvisi = []
    monkeypatch.setattr(mc, "stato_container", lambda nome: None)
    monkeypatch.setattr(mc, "invia_avviso", lambda c, d, oggetto, testo: avvisi.append(oggetto) or True)

    class Fallisce(_ComposeFinto):
        def __call__(self, *argomenti, **kw):
            return mc.subprocess.CompletedProcess(argomenti, 1, "", "")

    with pytest.raises(mc.Errore, match="non riuscito"):
        mc.cmd_allinea(conf, Fallisce(), mc.parser().parse_args(["allinea", "--avvisa"]))
    assert avvisi == ["Allineamento con Metodo NON riuscito"]


def test_allinea_automatico_all_orario_scelto(tmp_path, monkeypatch):
    comandi = []
    monkeypatch.setattr(
        mc, "esegui", lambda cmd, **kw: comandi.append(cmd) or mc.subprocess.CompletedProcess(cmd, 0, "", "")
    )
    monkeypatch.setattr(mc, "SYSTEMD", tmp_path)
    monkeypatch.setattr(mc, "root", lambda: False)
    with pytest.raises(mc.Errore, match="Serve root"):
        mc.cmd_allinea(None, None, mc.parser().parse_args(["allinea", "--automatico", "03:15"]))
    monkeypatch.setattr(mc, "root", lambda: True)
    assert mc.cmd_allinea(None, None, mc.parser().parse_args(["allinea", "--automatico", "3:15"])) == 0
    timer = (tmp_path / mc.TIMER_ALLINEA).read_text()
    assert "OnCalendar=*-*-* 03:15:00 Europe/Rome" in timer and "Persistent=true" in timer
    assert (tmp_path / "metodoconsole-allinea.service").exists()
    assert ["systemctl", "enable", mc.TIMER_ALLINEA] in comandi
    mc.cmd_allinea(None, None, mc.parser().parse_args(["allinea", "--automatico", "13:30, 06:00"]))
    timer = (tmp_path / mc.TIMER_ALLINEA).read_text()
    assert timer.index("06:00:00") < timer.index("13:30:00")
    for sbagliato in ("25:00", "3", "ogni ora", "on"):
        with pytest.raises(mc.Errore, match="Orario non valido"):
            mc.orari_allinea(sbagliato)
    mc.cmd_allinea(None, None, mc.parser().parse_args(["allinea", "--automatico", "off"]))
    assert ["systemctl", "disable", "--now", mc.TIMER_ALLINEA] in comandi


def test_allinea_v1_verso_il_vecchio_metodo(tmp_path, monkeypatch):
    conf = _conf(tmp_path, "METODO_DB_URL='postgres://u:p@metodo/db'\n")
    dc = _ComposeFinto()
    monkeypatch.setattr(mc, "stato_container", lambda nome: None)
    mc.cmd_allinea(conf, dc, mc.parser().parse_args(["allinea", "v1", "--prova"]))
    ((argomenti, _),) = dc.chiamate
    assert "allinea_metodo_v1" in argomenti and "--prova" in argomenti and "preleva_da_metodo" not in argomenti
    assert "--conferma" not in argomenti and "--log" not in argomenti
    dc.chiamate.clear()
    mc.cmd_allinea(conf, dc, mc.parser().parse_args(["allinea", "v1", "--conferma", "--dal-anno", "2025"]))
    ((argomenti, _),) = dc.chiamate
    assert "--conferma" in argomenti and argomenti[argomenti.index("--dal-anno") + 1] == "2025"
    # «allinea v3» (e «allinea» da solo, come prima) è il prelievo da Metodo v1; --forza passa al comando.
    dc.chiamate.clear()
    mc.cmd_allinea(conf, dc, mc.parser().parse_args(["allinea", "v3", "--forza"]))
    ((argomenti, _),) = dc.chiamate
    assert "preleva_da_metodo" in argomenti and "--forza" in argomenti
    with pytest.raises(SystemExit):
        mc.parser().parse_args(["allinea", "v2"])


def test_allinea_automatico_nel_verso_scelto(tmp_path, monkeypatch):
    monkeypatch.setattr(mc, "esegui", lambda cmd, **kw: mc.subprocess.CompletedProcess(cmd, 0, "", ""))
    monkeypatch.setattr(mc, "SYSTEMD", tmp_path)
    monkeypatch.setattr(mc, "root", lambda: True)
    mc.cmd_allinea(None, None, mc.parser().parse_args(["allinea", "v1", "--automatico", "03:15"]))
    assert (
        "ExecStart=/usr/local/bin/metodoconsole allinea v1 --avvisa"
        in (tmp_path / "metodoconsole-allinea.service").read_text()
    )
    mc.cmd_allinea(None, None, mc.parser().parse_args(["allinea", "--automatico", "03:15"]))
    assert "allinea v3 --avvisa" in (tmp_path / "metodoconsole-allinea.service").read_text()


def test_prelievo_nella_diagnostica():
    assert mc.descrivi_prelievo(None) is None
    assert mc.descrivi_prelievo({"Running": True, "StartedAt": "2026-11-22T20:00:00.1Z"}).esito == mc.OK
    e = mc.descrivi_prelievo({"Running": False, "ExitCode": 1, "FinishedAt": "2026-11-22T21:00:00Z"})
    assert e.esito == mc.ATTENZIONE and "prelievo avvia" in e.dettaglio
    assert mc.descrivi_prelievo({"Running": False, "ExitCode": 0, "FinishedAt": "x"}).dettaglio == "completato il x"


# --------------------------------------------------------------------- codice aggiornato, immagine vecchia
def test_immagine_vecchia_spiegata(tmp_path, monkeypatch):
    conf = _conf(tmp_path, "METODO_DB_URL='postgres://u:p@metodo/db'\n")
    monkeypatch.setattr(mc, "stato_container", lambda nome: None)
    monkeypatch.setattr(mc, "versione_codice", lambda c: "abc1234")
    monkeypatch.setattr(mc, "versione_immagine", lambda: "0ld0000")
    with pytest.raises(mc.Errore, match="metodoconsole aggiorna"):
        mc.cmd_allinea(conf, _ComposeFinto(), mc.parser().parse_args(["allinea"]))
    with pytest.raises(mc.Errore, match="ricostruiscilo"):
        mc.cmd_prelievo(conf, _ComposeFinto(), mc.parser().parse_args(["prelievo", "avvia"]))
    monkeypatch.setattr(mc, "versione_immagine", lambda: "abc1234")
    mc.controlla_immagine(conf)  # stessa versione: va bene
    monkeypatch.setattr(mc, "versione_immagine", lambda: None)
    mc.controlla_immagine(conf)  # versione sconosciuta: non si blocca


def test_aggiorna_ricostruisce_se_solo_l_immagine_e_vecchia(tmp_path, monkeypatch):
    conf = _conf(tmp_path)
    comandi = []

    def esegui(cmd, **kw):
        comandi.append(cmd)
        uscita = "abc1234\n" if "rev-parse" in cmd else ""
        return mc.subprocess.CompletedProcess(cmd, 0, uscita, "")

    monkeypatch.setattr(mc, "esegui", esegui)
    monkeypatch.setattr(mc, "versione_immagine", lambda: "0ld0000")
    dc = _ComposeFinto()
    a = mc.parser().parse_args(["aggiorna", "--senza-backup"])
    with contextlib.suppress(Exception):  # la parte dopo la ricostruzione (attesa, diagnostica) qui non conta
        mc.cmd_aggiorna(conf, dc, a)
    assert any(c[0][:3] == ("up", "-d", "--build") for c in dc.chiamate)

    dc = _ComposeFinto()
    monkeypatch.setattr(mc, "versione_immagine", lambda: "abc1234")
    assert mc.cmd_aggiorna(conf, dc, a) == 0 and not dc.chiamate  # davvero già aggiornato
