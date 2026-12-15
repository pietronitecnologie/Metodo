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


def _b(quando: str, nota: str = "", tipo: str = "differenziale") -> "mc.Backup":
    d = dt.datetime.strptime(quando, "%Y-%m-%d %H:%M")
    nome = d.strftime(mc.FORMATO_NOME) + (f"-{nota}" if nota else "")
    return mc.Backup(nome, Path(nome), d, 1, {"tipo": tipo})


def test_rotazione_oggi_ieri_altro_ieri():
    # due backup al giorno per 20 giorni, dal più recente; il completo è di 10 giorni fa
    oggi = dt.datetime(2026, 11, 20, 14, 0)
    elenco = [
        _b(
            (oggi - dt.timedelta(hours=12 * i)).strftime("%Y-%m-%d %H:%M"),
            tipo="completo" if i == 20 else "differenziale",
        )
        for i in range(40)
    ]
    tenuti = [b.quando.strftime("%d/%m %H") for b in elenco if b not in mc.da_eliminare(elenco, 3)]
    # l'ultimo di oggi, di ieri e dell'altro ieri + il completo, base dei differenziali
    assert tenuti == ["20/11 14", "19/11 14", "18/11 14", "10/11 14"]


def test_rotazione_conta_i_giorni_con_un_backup():
    # backup fermi da una settimana: gli ultimi tre giorni con un backup restano
    elenco = [_b("2026-11-10 02:30"), _b("2026-11-09 02:30"), _b("2026-11-08 02:30"), _b("2026-11-07 02:30")]
    assert [b.nome for b in mc.da_eliminare(elenco, 3)] == [elenco[3].nome]


def test_un_solo_backup_prima_dell_aggiornamento_e_ultimo_mai_eliminato():
    elenco = [
        _b("2026-11-20 10:00", "prima-di-abc"),
        _b("2026-11-20 02:30"),
        _b("2026-11-19 16:00", "prima-di-xyz"),
        _b("2026-11-19 02:30"),
        _b("2026-11-01 09:00", "prima-di-vecchio"),
    ]
    via = [b.nome for b in mc.da_eliminare(elenco, 1)]
    assert via == [elenco[2].nome, elenco[3].nome, elenco[4].nome]
    assert mc.da_eliminare(elenco[:1], 1) == []


class _TarFinto:
    """«docker compose exec web tar …» sostituito da un tar locale sulla cartella ``sorgente``."""

    def __init__(self, sorgente):
        self.sorgente = sorgente

    def base(self):
        return ["sh", "-c", f'tar -C "{self.sorgente}" -cf - .', "finto"]


def test_differenziale_collega_i_file_uguali_al_completo(tmp_path):
    import os

    media = tmp_path / "media"
    (media / "foto").mkdir(parents=True)
    (media / "foto" / "a.jpg").write_bytes(b"A" * 1000)
    (media / "b.pdf").write_bytes(b"B" * 500)
    dc = _TarFinto(media)
    completo = tmp_path / "completo"
    conta = mc.copia_media(dc, completo, None)
    assert conta == {"file": 2, "byte": 1500, "copiati": 2, "collegati": 0}

    (media / "b.pdf").write_bytes(b"C" * 600)  # cambiato
    os.utime(media / "b.pdf", (2_000_000_000, 2_000_000_000))
    (media / "nuovo.txt").write_text("nuovo")
    diff = tmp_path / "diff"
    conta = mc.copia_media(dc, diff, completo)
    assert conta == {"file": 3, "byte": 1605, "copiati": 2, "collegati": 1}
    assert (diff / "foto" / "a.jpg").stat().st_ino == (completo / "foto" / "a.jpg").stat().st_ino
    assert (diff / "b.pdf").read_bytes() == b"C" * 600 and (completo / "b.pdf").read_bytes() == b"B" * 500
    # eliminare il completo non tocca il differenziale: resta ripristinabile da solo
    import shutil

    shutil.rmtree(completo)
    assert (diff / "foto" / "a.jpg").read_bytes() == b"A" * 1000


def test_elenco_conta_solo_lo_spazio_proprio_e_elimina(tmp_path):
    import os

    conf = mc.Conf(backup_cartella=tmp_path)
    for nome in ("20261119-023000", "20261120-023000"):
        (tmp_path / nome / "file").mkdir(parents=True)
        (tmp_path / nome / "manifesto.json").write_text(json.dumps({"tipo": "completo"}))
    (tmp_path / "20261119-023000" / "file" / "grande.bin").write_bytes(b"x" * 10_000)
    os.link(tmp_path / "20261119-023000" / "file" / "grande.bin", tmp_path / "20261120-023000" / "file" / "grande.bin")
    (tmp_path / "20261120-023000" / "file" / "nuovo.bin").write_bytes(b"y" * 100)
    elenco = {b.nome: b for b in mc.elenca_backup(conf)}
    recente = elenco["20261120-023000"]
    assert recente.totale >= 10_100 and recente.dimensione < 1_000  # il file condiviso non conta
    mc.elimina_backup(conf, "20261119-023000")
    assert [b.nome for b in mc.elenca_backup(conf)] == ["20261120-023000"]
    with pytest.raises(mc.Errore, match="unico backup"):
        mc.elimina_backup(conf, "20261120-023000")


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
        "[backup]\nconserva_giornalieri = 14\nconserva_giorni = 2\ncopia_remota = nas:/backup\n[avvisi]\nemail = no\n"
    )
    c = mc.leggi_conf(str(f))
    assert c.cartella == Path("/srv/dm") and c.file_compose == ["compose.yaml", "compose.prod.yaml"]
    assert c.conserva_giorni == 2  # conserva_giornalieri delle versioni precedenti non vale più
    assert mc.Conf().conserva_giorni == 3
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


# --------------------------------------------------------------------- codice aggiornato, immagine vecchia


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
