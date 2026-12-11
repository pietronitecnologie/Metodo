"""MetodoConsole: il vecchio Metodo (v1) sullo stesso server: backup, ripristino, passaggio del dominio a v3,
ritorno e eliminazione. I comandi di sistema (systemctl, PostgreSQL, nginx) sono finti; tar e i file sono veri."""

import json
import subprocess
from pathlib import Path

import pytest

from .test_metodoconsole import _ComposeFinto, mc

DOMINIO = "metodo.esempio.it"


@pytest.fixture
def server(tmp_path, monkeypatch):
    """Un server finto: vecchio Metodo in /srv/Metodo, sito nginx del suo dominio, Metodo v3 in /opt/metodo."""
    v1 = tmp_path / "srv" / "Metodo"
    (v1 / "Prod").mkdir(parents=True)
    (v1 / "Plan").mkdir()
    (v1 / "manage.py").write_text("")
    (v1 / "Prod" / "models.py").write_text("")
    (v1 / "Metodo").mkdir()
    (v1 / "Metodo" / "settings.py").write_text(f"ALLOWED_HOSTS = ['127.0.0.1', '{DOMINIO}', '1.2.3.4']\n")
    nginx = tmp_path / "nginx"
    (nginx / "sites-available").mkdir(parents=True)
    (nginx / "sites-enabled").mkdir()
    vecchio = nginx / "sites-available" / "metodo"
    vecchio.write_text(
        f"server {{ listen 443 ssl; server_name {DOMINIO};\n    ssl_certificate /etc/le/{DOMINIO}/fullchain.pem;\n"
        f"    ssl_certificate_key /etc/le/{DOMINIO}/privkey.pem;\n"
        "    location / { proxy_pass http://unix:/run/g.sock; } }\n"
    )
    (nginx / "sites-enabled" / "metodo").symlink_to(vecchio)
    (nginx / "sites-enabled" / "altro").write_text("server { server_name altro.esempio.it; }\n")
    v3 = tmp_path / "opt" / "metodo"
    v3.mkdir(parents=True)
    (v3 / ".env").write_text(
        "DJANGO_ALLOWED_HOSTS=metodo3.esempio.it\nDJANGO_CSRF_TRUSTED_ORIGINS=https://metodo3.esempio.it\n"
        "SITE_URL=https://metodo3.esempio.it\nMETODO_PORTA=8100\n"
    )
    conf = mc.Conf(cartella=v3, cartella_stato=tmp_path / "stato", progetto="metodo")
    conf.ini.read_string(f"[metodo1]\ncartella = {v1}\nservizio = gunicorn_metodo\nbackup = {tmp_path / 'backup-v1'}\n")
    comandi = []
    database = {"metodo"}
    acceso = {"servizio": True, "riavvia": False}

    def esegui(cmd, **kw):
        comandi.append(cmd)
        if cmd[0] == "tar":
            return subprocess.run(cmd, check=True, capture_output=True, text=True)
        uscita = ""
        if "pg_dump" in cmd:
            kw["uscita"].write(b"DUMP")
        elif "dropdb" in cmd:
            database.discard(cmd[-1])
        elif "pg_restore" in cmd:
            database.add("metodo")
        elif "psql" in cmd:
            uscita = "".join(f"{d}|postgres|UTF8\n" for d in database)
        elif cmd[:2] == ["systemctl", "show"] and "-pTriggeredBy" in cmd:
            uscita = "gunicorn_metodo.socket\n"  # il servizio si riaccende dal suo socket
        elif cmd[:2] == ["systemctl", "show"]:
            uscita = "FragmentPath="
        elif cmd[:2] == ["systemctl", "is-active"]:
            uscita = "active\n" if acceso["servizio"] else "inactive\n"
        if cmd[:3] == ["systemctl", "disable", "--now"] and cmd[3] == "gunicorn_metodo":
            acceso["servizio"] = acceso["riavvia"]
        return subprocess.CompletedProcess(cmd, 0, uscita, "")

    monkeypatch.setattr(mc, "esegui", esegui)
    monkeypatch.setattr(mc, "root", lambda: True)
    monkeypatch.setattr(mc, "SITI_NGINX", (nginx / "sites-enabled",))
    monkeypatch.setattr(mc, "SITI_APACHE", (tmp_path / "apache" / "sites-enabled",))
    monkeypatch.setattr(mc, "_server_web", lambda: "nginx")
    monkeypatch.setattr(mc, "controlla_dns", lambda d: "DNS ok")
    return {
        "conf": conf,
        "v1": v1,
        "nginx": nginx,
        "comandi": comandi,
        "database": database,
        "v3": v3,
        "acceso": acceso,
    }


def _v1(server, *argomenti):
    a = mc.parser().parse_args(["v1", *argomenti, "--si"])
    return mc.cmd_v1(server["conf"], _ComposeFinto(), a)


def test_rileva_il_vecchio_metodo(server):
    m = mc.metodo1(server["conf"])
    assert (m.cartella, m.servizio, m.database, m.dominio) == (server["v1"], "gunicorn_metodo", "metodo", DOMINIO)
    server["conf"].ini["metodo1"]["database"] = "metodo; drop"
    with pytest.raises(mc.Errore, match="non valido"):
        mc.metodo1(server["conf"])


def test_sito_e_env_per_v3():
    s = mc.sito_v3("nginx", DOMINIO, "8100", "/c.pem", "/k.pem")
    assert f"server_name {DOMINIO}" in s and "proxy_pass http://127.0.0.1:8100" in s and "ssl_certificate /c.pem" in s
    assert "return 301 https://" in s
    a = mc.sito_v3("apache", DOMINIO, "8100", "", "")
    assert "<VirtualHost *:80>" in a and "ProxyPass / http://127.0.0.1:8100/" in a and "443" not in a
    env = mc.aggiungi_dominio_env("DJANGO_ALLOWED_HOSTS=a.it\nSITE_URL=https://a.it\n# SITE_URL=x\n", DOMINIO)
    assert f"DJANGO_ALLOWED_HOSTS=a.it,{DOMINIO}" in env and f"SITE_URL=https://{DOMINIO}" in env
    assert f"DJANGO_CSRF_TRUSTED_ORIGINS=https://{DOMINIO}" in env and "# SITE_URL=x" in env
    assert mc.aggiungi_dominio_env(env, DOMINIO) == env  # rilanciato non cambia


def test_passaggio_del_dominio_a_v3_e_ritorno(server):
    nginx, comandi = server["nginx"], server["comandi"]
    assert _v1(server, "passa-a-v3") == 0
    assert not (nginx / "sites-enabled" / "metodo").exists()  # il vecchio sito è spento (non cancellato)
    # ...e spostato FUORI da sites-enabled: nginx include sites-enabled/*, anche i file rinominati.
    assert sorted(f.name for f in (nginx / "sites-enabled").iterdir()) == ["altro", f"metodo-v3-{DOMINIO}"]
    assert (nginx / "metodoconsole-disattivati" / "sites-enabled" / "metodo").is_symlink()
    nuovo = (nginx / "sites-enabled" / f"metodo-v3-{DOMINIO}").read_text()
    assert "proxy_pass http://127.0.0.1:8100" in nuovo and f"ssl_certificate /etc/le/{DOMINIO}/fullchain.pem" in nuovo
    assert (nginx / "sites-enabled" / "altro").exists()  # gli altri siti non si toccano
    env = (server["v3"] / ".env").read_text()
    assert f"metodo3.esempio.it,{DOMINIO}" in env and f"SITE_URL=https://{DOMINIO}" in env
    assert ["nginx", "-t"] in comandi and ["systemctl", "disable", "--now", "gunicorn_metodo"] in comandi
    # Anche il socket che lo riaccenderebbe, prima del servizio.
    i_socket = comandi.index(["systemctl", "disable", "--now", "gunicorn_metodo.socket"])
    assert i_socket < comandi.index(["systemctl", "disable", "--now", "gunicorn_metodo"])
    with pytest.raises(mc.Errore, match="già passato"):
        _v1(server, "passa-a-v3")
    # Ritorno: tutto come prima.
    assert _v1(server, "torna-a-v1") == 0
    assert (nginx / "sites-enabled" / "metodo").is_symlink()
    assert not (nginx / "sites-enabled" / f"metodo-v3-{DOMINIO}").exists()
    assert "SITE_URL=https://metodo3.esempio.it" in (server["v3"] / ".env").read_text()
    assert ["systemctl", "enable", "--now", "gunicorn_metodo"] in comandi
    assert ["systemctl", "enable", "--now", "gunicorn_metodo.socket"] in comandi


def test_v1_ferma_sposta_i_siti_solo_rinominati(server):
    """Passaggio fatto con la versione che rinominava il sito dentro sites-enabled: nginx lo serviva ancora."""
    nginx = server["nginx"]
    _v1(server, "passa-a-v3")
    f_stato = server["conf"].cartella_stato / mc.STATO_PASSAGGIO
    p = json.loads(f_stato.read_text())
    [d] = p["disattivati"]
    vecchio = nginx / "sites-enabled" / ("metodo" + mc.DISATTIVATO)
    Path(d["disattivato"]).rename(vecchio)
    d["disattivato"] = str(vecchio)
    f_stato.write_text(json.dumps(p))
    assert _v1(server, "ferma") == 0
    assert not vecchio.is_symlink() and (nginx / "metodoconsole-disattivati" / "sites-enabled" / "metodo").is_symlink()
    assert json.loads(f_stato.read_text())["disattivati"][0]["disattivato"].endswith("sites-enabled/metodo")
    assert _v1(server, "torna-a-v1") == 0
    assert (nginx / "sites-enabled" / "metodo").is_symlink()


def test_v1_ferma_dopo_il_passaggio(server):
    _v1(server, "passa-a-v3")
    # Passaggio fatto con una versione che fermava solo il servizio: è ancora acceso.
    server["acceso"]["servizio"] = True
    assert _v1(server, "ferma") == 0
    assert not server["acceso"]["servizio"]
    stato = json.loads((server["conf"].cartella_stato / mc.STATO_PASSAGGIO).read_text())
    assert set(stato["unita_fermate"]) == {"gunicorn_metodo", "gunicorn_metodo.socket"}
    # Se qualcos'altro lo riaccende, lo dice.
    server["acceso"].update(servizio=True, riavvia=True)
    with pytest.raises(mc.Errore, match="ancora acceso"):
        _v1(server, "ferma")


def test_configurazione_web_non_valida_annulla_il_passaggio(server, monkeypatch):
    def rifiuta(web):
        raise mc.Errore("La configurazione di nginx non è valida")

    monkeypatch.setattr(mc, "_ricarica_web", rifiuta)
    with pytest.raises(mc.Errore, match="non è valida"):
        _v1(server, "passa-a-v3")
    assert (server["nginx"] / "sites-enabled" / "metodo").is_symlink()
    assert not (server["nginx"] / "sites-enabled" / f"metodo-v3-{DOMINIO}").exists()
    assert "metodo3.esempio.it\n" in (server["v3"] / ".env").read_text()


def test_backup_ripristino_ed_eliminazione(server):
    v1 = server["v1"]
    assert _v1(server, "backup", "--nota", "Prima del passaggio") == 0
    [b] = (server["conf"].ini["metodo1"]["backup"],)
    [cartella] = list(Path(b).iterdir())
    man = json.loads((cartella / "manifesto.json").read_text())
    assert cartella.name.endswith("-prima-del-passaggio") and set(man["file"]) >= {
        "database.dump",
        "applicazione.tar.gz",
        "sito-0.conf",
    }
    # Eliminare prima del passaggio del dominio non si può.
    with pytest.raises(mc.Errore, match="passa-a-v3"):
        _v1(server, "elimina")
    _v1(server, "passa-a-v3")
    assert _v1(server, "elimina") == 0
    assert not v1.exists() and "metodo" not in server["database"]
    assert ["systemctl", "disable", "--now", mc.TIMER_ALLINEA] in server["comandi"]
    # Ripristino dal backup fatto prima di eliminare: applicazione e database tornano.
    assert _v1(server, "ripristina") == 0
    assert (v1 / "Prod" / "models.py").exists() and "metodo" in server["database"]
    # Un backup alterato non si ripristina.
    ultimo = sorted(Path(b).iterdir())[-1]
    (ultimo / "database.dump").write_bytes(b"ALTERATO")
    with pytest.raises(mc.Errore, match="non è integro"):
        _v1(server, "ripristina", ultimo.name)


def test_eliminazione_rifiutata_se_la_cartella_non_e_metodo(server):
    (server["v1"] / "Prod" / "models.py").unlink()
    _v1(server, "passa-a-v3")
    with pytest.raises(mc.Errore, match="non sembra la cartella"):
        _v1(server, "elimina")
    assert server["v1"].exists()


def test_copia_dei_file_delle_tracciature_da_v1(tmp_path):
    """I file delle tracciature importate (percorso «file/…» di v1) si copiano nell'archivio dei file di v3."""
    v1 = tmp_path / "root" / "Metodo"
    (v1 / "Metodo").mkdir(parents=True)
    (v1 / "Metodo" / "settings.py").write_text("MEDIA_ROOT = os.path.join(BASE_DIR, 'media')\n")
    media = v1 / "Metodo" / "media" / "file"
    media.mkdir(parents=True)
    (media / "foto1.jpg").write_bytes(b"JPG")
    (tmp_path / "root" / "segreto").write_text("no")
    m = mc.Metodo1(cartella=v1, servizio="", database="metodo", dominio="", backup=tmp_path / "b")
    assert v1 / "Metodo" / "media" in mc.cartelle_media_v1(m)
    estratti = {}

    class Dc(_ComposeFinto):
        def __call__(self, *argomenti, **kw):
            super().__call__(*argomenti, **kw)
            if "file_tracciature_mancanti" in argomenti:
                return subprocess.CompletedProcess(argomenti, 0, "file/foto1.jpg\nfile/manca.pdf\n../segreto\n", "")
            if "tar" in argomenti:
                import tarfile

                with tarfile.open(fileobj=kw["entrata"], mode="r:gz") as t:
                    estratti.update({x.name: t.extractfile(x).read() for x in t.getmembers()})
            return subprocess.CompletedProcess(argomenti, 0, "", "")

    dc = Dc()
    assert mc.copia_file_v1(dc, m) == (1, 1)
    assert estratti == {"file/foto1.jpg": b"JPG"}
    tar = next(a for a, _ in dc.chiamate if "tar" in a)
    assert tar[-2:] == ("-C", "/app/media")
    # Niente da copiare: non si apre nessun archivio.
    dc = _ComposeFinto()
    assert mc.copia_file_v1(dc, m) == (0, 0)
