//! Modalità locale della postazione di timbratura: si timbra anche quando Metodo non è raggiungibile.
//!
//! Quando la pagina della postazione è aperta (con la rete), Metodo manda al client l'elenco dei lavoratori della
//! postazione: per ognuno solo le IMPRONTE (SHA-256 con un "sale" della postazione) del codice personale e dei
//! badge, mai i codici. Senza rete il client mostra una pagina locale che fa solo la timbratura: riconosce il
//! lavoratore dall'impronta del codice letto e salva nel database locale (SQLite) id, ora e area. Al ritorno
//! della rete riapre la pagina della postazione, che invia le letture a Metodo; quelle arrivate si cancellano.

use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use rusqlite::{Connection, OptionalExtension, params};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use url::Url;

/// Una lettura dello stesso lavoratore entro questo tempo non conta (badge letto due volte): come sul server,
/// se i dati della postazione non indicano un altro tempo.
const RIPETIZIONE_SECONDI: i64 = 180;

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct DatiOffline {
    pub versione: u32,
    pub generato_ms: i64,
    pub sale: String,
    pub postazione: InfoPostazione,
    pub lavoratori: Vec<LavoratoreOffline>,
}

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct InfoPostazione {
    pub nome: String,
    #[serde(default)]
    pub reparto: Option<i64>,
    #[serde(default)]
    pub reparto_nome: String,
    #[serde(default)]
    pub modalita: String,
    #[serde(default)]
    pub area_automatica: bool,
    #[serde(default = "ripetizione_predefinita")]
    pub ripetizione_secondi: i64,
}

fn ripetizione_predefinita() -> i64 {
    RIPETIZIONE_SECONDI
}

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct LavoratoreOffline {
    pub id: i64,
    pub nome: String,
    pub codici: Vec<String>,
    #[serde(default)]
    pub area: Option<i64>,
    #[serde(default)]
    pub area_nome: String,
    #[serde(default)]
    pub presente: bool,
    /// Area (reparto) in cui risultava al lavoro e se era in mensa o in pausa («mensa», «pausa», «»).
    #[serde(default)]
    pub reparto: Option<i64>,
    #[serde(default)]
    pub stato: String,
}

/// Una timbratura tra cui scegliere (postazione d'area, lavoratore già al lavoro lì: mensa, pausa, uscita).
#[derive(Debug, Serialize, PartialEq, Clone)]
pub struct Scelta {
    pub tipo: String,
    pub etichetta: String,
}

/// Dove si trova il lavoratore secondo i dati della postazione e le letture fatte senza rete.
#[derive(Debug, Default, PartialEq)]
struct StatoLocale {
    presente: bool,
    reparto: Option<i64>,
    sospeso: Option<String>, // «IME» (mensa) o «IPA» (pausa)
}

/// Esito di una lettura in modalità locale (va alla pagina locale come JSON).
#[derive(Debug, Serialize, PartialEq)]
pub struct Esito {
    pub ok: bool,
    pub esito: String,
    pub nome: String,
    pub etichetta: String,
    pub momento_ms: i64,
    pub errore: String,
    pub in_sospeso: i64,
    /// Con esito «scelta»: le timbrature tra cui il lavoratore deve scegliere.
    #[serde(default)]
    pub scelte: Vec<Scelta>,
}

/// Lettura salvata da inviare a Metodo (formato di `/timbrature/p/<token>/sincronizza/`).
#[derive(Debug, Serialize)]
pub struct Lettura {
    pub id: String,
    pub lavoratore: i64,
    pub momento_ms: i64,
    pub area: Option<i64>,
    /// Timbratura vista dal client (per le postazioni d'area anche la scelta: mensa, pausa, uscita).
    pub tipo: String,
}

pub fn adesso_ms() -> i64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_millis() as i64).unwrap_or(0)
}

pub fn impronta(sale: &str, codice: &str) -> String {
    let h = Sha256::digest(format!("{sale}:{codice}").as_bytes());
    h.iter().map(|b| format!("{b:02x}")).collect()
}

/// Come `normalizza` del server: senza spazi e «:», maiuscolo (gli UID NFC arrivano in modi diversi).
pub fn normalizza(valore: &str) -> String {
    valore.chars().filter(|c| !c.is_whitespace() && *c != ':').flat_map(char::to_uppercase).take(64).collect()
}

/// Indirizzo della pagina della postazione senza query e frammento (chiave delle letture salvate).
pub fn chiave_pagina(indirizzo: &str) -> Option<String> {
    let mut u = Url::parse(indirizzo).ok()?;
    u.set_query(None);
    u.set_fragment(None);
    u.path().contains("/timbrature/p/").then(|| u.to_string())
}

fn nuovo_id(lavoratore: i64, ms: i64) -> String {
    static CONTATORE: AtomicU64 = AtomicU64::new(0);
    let nanos = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0);
    let n = CONTATORE.fetch_add(1, Ordering::Relaxed);
    impronta(&format!("{nanos}:{n}:{}", std::process::id()), &format!("{lavoratore}:{ms}"))[..32].to_string()
}

pub struct Archivio {
    db: Connection,
}

impl Archivio {
    pub fn apri(percorso: &Path) -> rusqlite::Result<Self> {
        let db = Connection::open(percorso)?;
        db.execute_batch(
            "PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
             CREATE TABLE IF NOT EXISTS postazione (
                 id INTEGER PRIMARY KEY CHECK (id = 1), url TEXT NOT NULL, dati TEXT NOT NULL, salvato_ms INTEGER NOT NULL);
             CREATE TABLE IF NOT EXISTS letture (
                 id TEXT PRIMARY KEY, url TEXT NOT NULL, lavoratore INTEGER NOT NULL, nome TEXT NOT NULL,
                 momento_ms INTEGER NOT NULL, area INTEGER, tipo TEXT NOT NULL);
             CREATE INDEX IF NOT EXISTS letture_lavoratore ON letture (lavoratore, momento_ms);",
        )?;
        Ok(Self { db })
    }

    /// Salva l'elenco dei lavoratori mandato dalla pagina della postazione (sostituisce il precedente).
    pub fn salva_postazione(&self, url: &str, dati: &DatiOffline) -> rusqlite::Result<()> {
        let testo = serde_json::to_string(dati).unwrap_or_default();
        self.db.execute(
            "INSERT INTO postazione (id, url, dati, salvato_ms) VALUES (1, ?1, ?2, ?3)
             ON CONFLICT(id) DO UPDATE SET url = ?1, dati = ?2, salvato_ms = ?3",
            params![url, testo, adesso_ms()],
        )?;
        Ok(())
    }

    /// Pagina della postazione e dati salvati, se questo PC ha mai aperto una postazione.
    pub fn postazione(&self) -> Option<(String, DatiOffline)> {
        let (url, testo): (String, String) = self
            .db
            .query_row("SELECT url, dati FROM postazione WHERE id = 1", [], |r| Ok((r.get(0)?, r.get(1)?)))
            .optional()
            .ok()??;
        Some((url, serde_json::from_str(&testo).ok()?))
    }

    pub fn in_sospeso(&self) -> i64 {
        self.db.query_row("SELECT COUNT(*) FROM letture", [], |r| r.get(0)).unwrap_or(0)
    }

    /// Letture da inviare alla pagina `url` della postazione.
    pub fn letture(&self, url: &str) -> Vec<Lettura> {
        let Ok(mut q) = self
            .db
            .prepare("SELECT id, lavoratore, momento_ms, area, tipo FROM letture WHERE url = ?1 ORDER BY momento_ms")
        else {
            return Vec::new();
        };
        q.query_map([url], |r| {
            Ok(Lettura {
                id: r.get(0)?,
                lavoratore: r.get(1)?,
                momento_ms: r.get(2)?,
                area: r.get(3)?,
                tipo: r.get(4)?,
            })
        })
        .map(|righe| righe.flatten().collect())
        .unwrap_or_default()
    }

    /// Cancella le letture arrivate a Metodo (registrate, già presenti o scartate dal server).
    pub fn elimina(&self, ids: &[String]) -> usize {
        ids.iter().filter_map(|id| self.db.execute("DELETE FROM letture WHERE id = ?1", [id]).ok()).sum()
    }

    /// Stato del lavoratore: quello dei dati della postazione, più le letture fatte senza rete dopo.
    fn stato(&self, dati: &DatiOffline, lav: &LavoratoreOffline) -> (StatoLocale, Option<(i64, String)>) {
        let mut st = StatoLocale {
            presente: lav.presente,
            reparto: lav.reparto,
            sospeso: match lav.stato.as_str() {
                "mensa" => Some("IME".into()),
                "pausa" => Some("IPA".into()),
                _ => None,
            },
        };
        let mut ultima = None;
        if let Ok(mut q) = self.db.prepare(
            "SELECT momento_ms, tipo, area FROM letture WHERE lavoratore = ?1 AND momento_ms > ?2 ORDER BY momento_ms",
        ) {
            let righe = q.query_map(params![lav.id, dati.generato_ms], |r| {
                Ok((r.get::<_, i64>(0)?, r.get::<_, String>(1)?, r.get::<_, Option<i64>>(2)?))
            });
            for (m, tipo, area) in righe.into_iter().flatten().flatten() {
                match tipo.as_str() {
                    "ENT" => st = StatoLocale { presente: true, reparto: area, sospeso: None },
                    "IRP" => st = StatoLocale { presente: true, reparto: area, sospeso: None },
                    "USC" => st = StatoLocale::default(),
                    "IME" | "IPA" => st.sospeso = Some(tipo.clone()),
                    "FME" | "FPA" => st.sospeso = None,
                    _ => {}
                }
                ultima = Some((m, tipo));
            }
        }
        (st, ultima)
    }

    /// Riconosce il lavoratore dal codice letto e salva la lettura (id, ora, area) nel database locale.
    /// Alla postazione di un'area, chi è già al lavoro lì sceglie mensa, pausa o uscita: senza ``scelta`` si
    /// risponde con esito «scelta» e l'elenco; la pagina rimanda lo stesso codice con la scelta fatta.
    pub fn registra(&self, codice: &str, momento_ms: i64, scelta: Option<&str>) -> Esito {
        let errore = |testo: &str| Esito {
            ok: false,
            esito: "errore".into(),
            nome: String::new(),
            etichetta: String::new(),
            momento_ms,
            errore: testo.into(),
            in_sospeso: self.in_sospeso(),
            scelte: Vec::new(),
        };
        let Some((url, dati)) = self.postazione() else {
            return errore("Questa postazione non ha ancora i dati per timbrare senza rete.");
        };
        let (grezzo, norm) = (codice.trim(), normalizza(codice));
        if grezzo.len() < 4 || grezzo.len() > 80 {
            return errore("Codice non valido.");
        }
        let cercate = [impronta(&dati.sale, grezzo), impronta(&dati.sale, &norm)];
        let Some(lav) = dati.lavoratori.iter().find(|l| l.codici.iter().any(|c| cercate.contains(c))) else {
            return errore("Codice non riconosciuto.");
        };
        let (st, ultima) = self.stato(&dati, lav);
        if scelta.is_none()
            && let Some((m, tipo)) = &ultima
            && (momento_ms - m).abs() < dati.postazione.ripetizione_secondi * 1000
        {
            return Esito {
                ok: true,
                esito: "ripetuta".into(),
                nome: lav.nome.clone(),
                etichetta: etichetta(tipo, &dati, lav, true),
                momento_ms: *m,
                errore: String::new(),
                in_sospeso: self.in_sospeso(),
                scelte: Vec::new(),
            };
        }
        let fine_sospensione = |s: &str| if s == "IME" { "FME" } else { "FPA" };
        let (tipo, area): (&str, Option<i64>) = if let Some(reparto) = dati.postazione.reparto {
            if let Some(sosp) = &st.sospeso {
                (fine_sospensione(sosp), None) // rientro da mensa o pausa
            } else if !st.presente || st.reparto != Some(reparto) {
                ("IRP", Some(reparto)) // entrata e inizio lavoro qui, o cambio di reparto
            } else {
                match scelta {
                    Some(t @ ("IME" | "IPA" | "USC")) => (t, None),
                    _ => {
                        return Esito {
                            ok: true,
                            esito: "scelta".into(),
                            nome: lav.nome.clone(),
                            etichetta: format!("al lavoro in {}", dati.postazione.reparto_nome),
                            momento_ms,
                            errore: String::new(),
                            in_sospeso: self.in_sospeso(),
                            scelte: [("IME", "Inizio mensa"), ("IPA", "Inizio pausa"), ("USC", "Uscita")]
                                .into_iter()
                                .map(|(t, e)| Scelta { tipo: t.into(), etichetta: e.into() })
                                .collect(),
                        };
                    }
                }
            }
        } else if let Some(sosp) = &st.sospeso {
            (fine_sospensione(sosp), None)
        } else {
            match (dati.postazione.modalita.as_str(), st.presente) {
                ("USC", false) => return errore(&format!("{}: qui non puoi uscire, non risulti entrato.", lav.nome)),
                ("ENT", true) => return errore(&format!("{}: qui non puoi entrare, risulti già dentro.", lav.nome)),
                (_, true) => ("USC", None),
                (_, false) => ("ENT", lav.area),
            }
        };
        let id = nuovo_id(lav.id, momento_ms);
        if let Err(e) = self.db.execute(
            "INSERT INTO letture (id, url, lavoratore, nome, momento_ms, area, tipo) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
            params![id, url, lav.id, lav.nome, momento_ms, area, tipo],
        ) {
            return errore(&format!("Salvataggio non riuscito: {e}"));
        }
        Esito {
            ok: true,
            esito: "fatta".into(),
            nome: lav.nome.clone(),
            etichetta: etichetta(tipo, &dati, lav, st.presente),
            momento_ms,
            errore: String::new(),
            in_sospeso: self.in_sospeso(),
            scelte: Vec::new(),
        }
    }
}

fn etichetta(tipo: &str, dati: &DatiOffline, lav: &LavoratoreOffline, presente: bool) -> String {
    match tipo {
        "USC" => "Uscita".into(),
        "IME" => "Inizio mensa".into(),
        "IPA" => "Inizio pausa".into(),
        "FME" => "Fine mensa".into(),
        "FPA" => "Fine pausa".into(),
        "IRP" if presente => format!("Inizio lavoro – {}", dati.postazione.reparto_nome),
        "IRP" => format!("Entrata e inizio lavoro – {}", dati.postazione.reparto_nome),
        _ if lav.area.is_some() && !lav.area_nome.is_empty() => format!("Entrata e inizio lavoro – {}", lav.area_nome),
        _ => "Entrata".into(),
    }
}

/// Controllo della rete in modalità locale: un thread prova a collegarsi al server ogni 20 secondi e,
/// appena risponde, avvisa il ciclo eventi (che riapre la pagina della postazione e invia le letture).
#[derive(Clone, Default)]
pub struct AttesaRete {
    obiettivo: Arc<Mutex<Option<Url>>>,
}

impl AttesaRete {
    pub fn avvia(avvisa: impl Fn(Url) + Send + 'static) -> Self {
        let a = Self::default();
        let obiettivo = a.obiettivo.clone();
        std::thread::spawn(move || {
            loop {
                std::thread::sleep(Duration::from_secs(20));
                let u = obiettivo.lock().ok().and_then(|o| o.clone());
                if let Some(u) = u
                    && crate::avvio::raggiungibile(&u).is_ok()
                {
                    if let Ok(mut o) = obiettivo.lock() {
                        *o = None;
                    }
                    avvisa(u);
                }
            }
        });
        a
    }

    pub fn imposta(&self, url: Option<Url>) {
        if let Ok(mut o) = self.obiettivo.lock() {
            *o = url;
        }
    }

    pub fn attiva(&self) -> Option<Url> {
        self.obiettivo.lock().ok().and_then(|o| o.clone())
    }
}

fn esc(s: &str) -> String {
    s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;").replace('"', "&quot;")
}

/// Pagina locale della modalità senza rete: solo la timbratura (tastierino e lettori USB).
pub fn pagina(dati: &DatiOffline, in_sospeso: i64, motivo: &str) -> String {
    let dove = if dati.postazione.reparto.is_some() {
        format!("Reparto {}", dati.postazione.reparto_nome)
    } else {
        match dati.postazione.modalita.as_str() {
            "ENT" => "Solo entrata".to_string(),
            "USC" => "Solo uscita".to_string(),
            _ => "Entrata e uscita".to_string(),
        }
    };
    PAGINA
        .replace("{{NOME}}", &esc(&dati.postazione.nome))
        .replace("{{DOVE}}", &esc(&dove))
        .replace("{{IN_SOSPESO}}", &in_sospeso.to_string())
        .replace("{{MOTIVO}}", &esc(motivo))
        .replace("{{AGGIORNATO_MS}}", &dati.generato_ms.to_string())
}

const PAGINA: &str = r##"<!doctype html><html lang="it"><head><meta charset="utf-8"><title>Timbratura senza rete</title>
<style>
  :root { --sfondo:#f3f5f8; --testo:#1c2430; --tenue:#5a6676; --ok:#1f9254; --errore:#c0392b; --giallo:#b7791f; --accento:#2f74f0; }
  * { box-sizing: border-box; } body { margin:0; font-family: system-ui, "Segoe UI", sans-serif; background: var(--sfondo); color: var(--testo); }
  header { display:flex; justify-content:space-between; align-items:center; padding:14px 22px; background:#fff; border-bottom:1px solid #dde2e8; }
  header .dove { font-weight:700; font-size:22px; } header .stato { color:#fff; background:var(--giallo); padding:6px 12px; border-radius:20px; font-weight:600; }
  main { max-width: 760px; margin: 18px auto; padding: 0 16px; }
  .pannello { background:#fff; border:1px solid #dde2e8; border-radius:12px; padding:18px 22px; margin-bottom:14px; }
  .orologio { text-align:center; font-size:56px; font-weight:700; letter-spacing:.02em; }
  .invito { text-align:center; color:var(--tenue); font-size:20px; margin-top:4px; }
  .codice { text-align:center; font-size:34px; letter-spacing:.3em; min-height:46px; margin:10px 0; }
  .tasti { display:grid; grid-template-columns: repeat(3, 1fr); gap:10px; max-width: 420px; margin: 0 auto; }
  .tasti button { font-size:28px; padding:16px 0; border-radius:10px; border:1px solid #cfd6de; background:#fff; cursor:pointer; }
  .tasti button.ok { background: var(--accento); color:#fff; border-color: var(--accento); }
  .avviso { text-align:center; padding:16px; border-radius:12px; background:#fff; border:2px solid #dde2e8; }
  .avviso .nome { font-size:26px; font-weight:700; } .avviso .testo { color:var(--tenue); font-size:18px; margin-top:4px; }
  .avviso.ok { border-color: var(--ok); } .avviso.ok .nome { color: var(--ok); }
  .avviso.ripetuta { border-color: var(--giallo); } .avviso.errore { border-color: var(--errore); } .avviso.errore .nome { color: var(--errore); }
  .scelte { display:flex; gap:10px; justify-content:center; flex-wrap:wrap; margin-top:10px; }
  .scelte button { font-size:22px; padding:14px 22px; border-radius:10px; border:1px solid var(--accento); background:#fff; color:var(--accento); cursor:pointer; }
  .scelte button:last-child { background: var(--accento); color:#fff; }
  .nota { color: var(--tenue); font-size: 14px; text-align:center; }
  .nota button { font: inherit; color: var(--accento); background: none; border: 0; text-decoration: underline; cursor: pointer; }
  ol { list-style:none; padding:0; margin:0; } li { display:flex; gap:12px; padding:6px 0; border-bottom:1px solid #eef1f4; }
  li .ora { font-variant-numeric: tabular-nums; color: var(--tenue); } li .cosa { margin-left:auto; color: var(--tenue); }
</style></head><body>
<header><div><div class="dove">{{NOME}}</div><div style="color:var(--tenue)">{{DOVE}}</div></div>
  <div class="stato">Senza rete · modalità locale</div></header>
<main>
  <section class="pannello"><div class="orologio" id="orologio">--:--</div>
    <div class="invito">Passa il badge o digita il tuo codice</div>
    <div class="codice" id="codice"></div>
    <div class="tasti">
      <button data-n="1">1</button><button data-n="2">2</button><button data-n="3">3</button>
      <button data-n="4">4</button><button data-n="5">5</button><button data-n="6">6</button>
      <button data-n="7">7</button><button data-n="8">8</button><button data-n="9">9</button>
      <button data-c="1">⌫</button><button data-n="0">0</button><button class="ok" data-ok="1">OK</button>
    </div></section>
  <section class="avviso" id="avviso"><div class="nome" id="avviso-nome">Pronta</div>
    <div class="testo" id="avviso-testo">Le timbrature si salvano su questo PC e arrivano a Metodo appena torna la rete.</div>
    <div class="scelte" id="scelte"></div></section>
  <section class="pannello"><ol id="ultime"></ol></section>
  <p class="nota"><span id="sospeso">{{IN_SOSPESO}}</span> timbrature in attesa di invio · elenco lavoratori del
    <span id="aggiornato"></span> · {{MOTIVO}} · <button type="button" id="riprova">Riprova il collegamento</button></p>
</main>
<script>
(() => {
  const $ = (id) => document.getElementById(id);
  const invia = (m) => window.ipc && window.ipc.postMessage(JSON.stringify(m));
  const ora = (ms) => new Date(ms).toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" });
  const tic = () => { $("orologio").textContent = ora(Date.now()); };
  tic(); setInterval(tic, 1000);
  $("aggiornato").textContent = new Date({{AGGIORNATO_MS}}).toLocaleString("it-IT", { dateStyle: "short", timeStyle: "short" });
  $("riprova").addEventListener("click", () => invia({ tipo: "riprova" }));
  let codice = "", ultimoTasto = 0, veloci = 0, timer = null, timerAvviso = null, audio = null;
  const scrivi = () => { $("codice").textContent = "•".repeat(codice.length); };
  const bip = (tipo) => { try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    const note = tipo === "ok" ? [[880, 0, .12]] : tipo === "ripetuta" ? [[660, 0, .1], [660, .16, .1]] : [[220, 0, .18], [180, .24, .3]];
    note.forEach(([f, da, d]) => { const o = audio.createOscillator(), g = audio.createGain(); o.frequency.value = f; g.gain.value = .15;
      o.connect(g).connect(audio.destination); o.start(audio.currentTime + da); o.stop(audio.currentTime + da + d); });
  } catch (e) {} };
  let inAttesa = "", timerScelta = null;  // codice di chi deve scegliere mensa, pausa o uscita
  const conferma = () => { clearTimeout(timer); if (codice.length >= 4) { inAttesa = codice; invia({ tipo: "timbra_locale", codice }); } codice = ""; veloci = 0; scrivi(); };
  const scegli = (tipo) => { clearTimeout(timerScelta); if (inAttesa) invia({ tipo: "timbra_locale", codice: inAttesa, scelta: tipo }); inAttesa = ""; };
  window.esitoLocale = (d) => {
    $("scelte").replaceChildren();
    if (d.esito === "scelta") {
      $("avviso").className = "avviso"; $("avviso-nome").textContent = `${d.nome} — ${d.etichetta}`;
      $("avviso-testo").textContent = "Scegli la timbratura:";
      d.scelte.forEach((s) => { const b = document.createElement("button"); b.type = "button"; b.textContent = s.etichetta;
        b.addEventListener("click", () => scegli(s.tipo)); $("scelte").append(b); });
      clearTimeout(timerScelta); timerScelta = setTimeout(() => { inAttesa = ""; $("scelte").replaceChildren();
        $("avviso-nome").textContent = "Pronta"; $("avviso-testo").textContent = "Nessuna scelta: niente è stato registrato."; }, 20000);
      return;
    }
    inAttesa = "";
    const tipo = d.ok ? (d.esito === "ripetuta" ? "ripetuta" : "ok") : "errore";
    $("avviso").className = "avviso " + tipo;
    $("avviso-nome").textContent = d.ok ? `${d.nome} — ${d.etichetta} ${ora(d.momento_ms)}` : "Timbratura non registrata";
    $("avviso-testo").textContent = d.ok ? (tipo === "ripetuta" ? "Già registrata: non serve ripassare." : "Salvata su questo PC: arriverà a Metodo appena torna la rete.") : d.errore;
    $("sospeso").textContent = d.in_sospeso;
    if (d.ok) { const li = document.createElement("li");
      [["ora", ora(d.momento_ms)], ["lav", d.nome], ["cosa", tipo === "ripetuta" ? "già fatta" : d.etichetta]].forEach(([c, t]) => {
        const x = document.createElement("span"); x.className = c; x.textContent = t; li.append(x); });
      $("ultime").prepend(li); while ($("ultime").children.length > 12) $("ultime").lastChild.remove(); }
    bip(tipo);
    clearTimeout(timerAvviso);
    timerAvviso = setTimeout(() => { $("avviso").className = "avviso"; $("avviso-nome").textContent = "Pronta";
      $("avviso-testo").textContent = "Le timbrature si salvano su questo PC e arrivano a Metodo appena torna la rete."; }, tipo === "errore" ? 7000 : 4000);
  };
  document.querySelector(".tasti").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.n !== undefined && codice.length < 64) codice += b.dataset.n;
    if (b.dataset.c) codice = codice.slice(0, -1);
    if (b.dataset.ok) return conferma();
    scrivi();
  });
  // Lettori USB (barcode, QR, NFC): scrivono come una tastiera, molto in fretta; il codice parte da solo.
  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); return conferma(); }
    if (e.key === "Backspace") { codice = codice.slice(0, -1); return scrivi(); }
    if (e.key.length !== 1 || e.ctrlKey || e.altKey || e.metaKey) return;
    const t = performance.now(); veloci = t - ultimoTasto < 40 ? veloci + 1 : 0; ultimoTasto = t;
    if (codice.length < 64) codice += e.key;
    scrivi(); clearTimeout(timer);
    if (veloci >= 3) timer = setTimeout(conferma, 120);
  });
})();
</script></body></html>"##;

#[cfg(test)]
mod test {
    use super::*;

    fn dati(modalita: &str, reparto: Option<i64>) -> DatiOffline {
        let sale = "sale-di-prova".to_string();
        DatiOffline {
            versione: 1,
            generato_ms: 1_000,
            postazione: InfoPostazione {
                nome: "Ingresso".into(),
                reparto,
                reparto_nome: if reparto.is_some() { "Cablaggi".into() } else { String::new() },
                modalita: modalita.into(),
                area_automatica: true,
                ripetizione_secondi: 180,
            },
            lavoratori: vec![
                LavoratoreOffline {
                    id: 7,
                    nome: "Mario Rossi".into(),
                    codici: vec![impronta(&sale, "1234"), impronta(&sale, "DM7KQ3XWA")],
                    area: Some(3),
                    area_nome: "Pulsanti".into(),
                    presente: false,
                    reparto: None,
                    stato: String::new(),
                },
                LavoratoreOffline {
                    id: 8,
                    nome: "Anna Bianchi".into(),
                    codici: vec![impronta(&sale, "AABBCCDD")],
                    area: None,
                    area_nome: String::new(),
                    presente: true,
                    reparto: None,
                    stato: String::new(),
                },
            ],
            sale,
        }
    }

    fn archivio(nome: &str) -> Archivio {
        let p = std::env::temp_dir().join(format!("metodo-locale-{nome}-{}.sqlite", std::process::id()));
        let _ = std::fs::remove_file(&p);
        Archivio::apri(&p).unwrap()
    }

    const URL: &str = "http://metodo.local/timbrature/p/abc/";

    #[test]
    fn entrata_uscita_area_e_ripetizione() {
        let a = archivio("rapida");
        assert!(!a.registra("1234", 5_000, None).ok); // senza dati della postazione non si timbra
        a.salva_postazione(URL, &dati("RAP", None)).unwrap();
        let e = a.registra("1234", 10_000, None);
        assert!(e.ok && e.esito == "fatta" && e.etichetta == "Entrata e inizio lavoro – Pulsanti");
        assert_eq!(a.registra(" 1234 ", 60_000, None).esito, "ripetuta"); // badge letto due volte
        let e = a.registra("dm7kq3xwa", 10_000 + 8 * 3_600_000, None); // badge, minuscolo: normalizzato
        assert!(e.ok && e.etichetta == "Uscita" && e.in_sospeso == 2);
        let e = a.registra("aa:bb:cc:dd", 20_000, None); // Anna risultava presente: esce
        assert_eq!(e.etichetta, "Uscita");
        assert_eq!(a.registra("9999", 20_000, None).errore, "Codice non riconosciuto.");
        let letture = a.letture(URL);
        assert_eq!(letture.len(), 3);
        assert_eq!((letture[0].lavoratore, letture[0].area), (7, Some(3)));
        assert_eq!(a.elimina(&[letture[0].id.clone(), "nessuno".into()]), 1);
        assert_eq!(a.in_sospeso(), 2);
    }

    #[test]
    fn solo_entrata_solo_uscita_e_reparto() {
        let a = archivio("versi");
        a.salva_postazione(URL, &dati("USC", None)).unwrap();
        assert!(a.registra("1234", 10_000, None).errore.contains("non puoi uscire"));
        a.salva_postazione(URL, &dati("ENT", None)).unwrap();
        assert!(a.registra("AABBCCDD", 10_000, None).errore.contains("non puoi entrare"));
        a.salva_postazione(URL, &dati("SCE", Some(5))).unwrap();
        let e = a.registra("1234", 10_000, None);
        assert_eq!(e.etichetta, "Entrata e inizio lavoro – Cablaggi");
        assert_eq!(a.letture(URL)[0].area, Some(5));
    }

    #[test]
    fn area_mensa_pausa_uscita_e_cambio_reparto() {
        let a = archivio("area");
        let mut d = dati("SCE", Some(5));
        a.salva_postazione(URL, &d).unwrap();
        // Fuori: entrata e inizio lavoro qui, subito.
        assert_eq!(a.registra("1234", 10_000, None).etichetta, "Entrata e inizio lavoro – Cablaggi");
        // Già al lavoro qui: si sceglie (niente salvato finché non si sceglie).
        let e = a.registra("1234", 900_000, None);
        assert_eq!(e.esito, "scelta");
        assert_eq!(e.scelte.iter().map(|s| s.tipo.as_str()).collect::<Vec<_>>(), ["IME", "IPA", "USC"]);
        assert_eq!(a.in_sospeso(), 1);
        assert_eq!(a.registra("1234", 900_000, Some("IME")).etichetta, "Inizio mensa");
        // Dalla mensa si rientra, senza scegliere.
        assert_eq!(a.registra("1234", 3_000_000, None).etichetta, "Fine mensa");
        assert_eq!(a.registra("1234", 9_000_000, Some("USC")).etichetta, "Uscita");
        let tipi: Vec<String> = a.letture(URL).into_iter().map(|l| l.tipo).collect();
        assert_eq!(tipi, ["IRP", "IME", "FME", "USC"]);
        // Anna risultava al lavoro in un'altra area (3): qui cambia reparto, subito.
        d.lavoratori[1].reparto = Some(3);
        a.salva_postazione(URL, &d).unwrap();
        let e = a.registra("AABBCCDD", 20_000, None);
        assert!(e.esito == "fatta" && e.etichetta == "Inizio lavoro – Cablaggi");
        // Risultava in pausa: rientro.
        d.lavoratori[1].stato = "pausa".into();
        d.lavoratori[1].reparto = Some(5);
        d.generato_ms = 30_000;
        a.salva_postazione(URL, &d).unwrap();
        assert_eq!(a.registra("AABBCCDD", 40_000, None).etichetta, "Fine pausa");
    }

    #[test]
    fn utilita() {
        assert_eq!(normalizza(" aa:bb cc "), "AABBCC");
        assert_eq!(
            chiave_pagina("http://x.it/timbrature/p/abc/?a=1#b").as_deref(),
            Some("http://x.it/timbrature/p/abc/")
        );
        assert!(chiave_pagina("http://x.it/ordini/").is_none());
        // Stessa impronta del server (metodo.timbrature.servizi.impronta_offline).
        assert_eq!(impronta("s", "1234"), "663e504d0f9c7f45da38f1fc40ca8c18dd1abe4614f49333762cc02ba8b47c97");
        let p = pagina(&dati("RAP", None), 3, "server spento");
        assert!(p.contains("Entrata e uscita") && p.contains(">3<") && !p.contains("{{"));
    }
}
