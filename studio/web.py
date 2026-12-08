"""Mini-serveur web local de visualisation (Jalon 8, enrichi).

Sert une page unique qui affiche le Boss et les agents « au travail » en
lisant la session persistée (``.studio/events.jsonl``) et permet de **relancer
l'exécution depuis la page** (POST /api/action). Très léger : stdlib uniquement.

Routes :
- ``GET  /``                       page HTML (rafraîchie par le navigateur) ;
- ``GET  /api/state``              état JSON (session, tâches, rapport, en cours) ;
- ``GET  /api/events?since=<ts>``  événements postérieurs à ``ts`` ;
- ``POST /api/action``             {"action": "run" | "reprendre"}.

Le serveur est local : il exécute le contrat dans un thread et n'expose aucune
authentification (usage sur la machine de l'utilisateur uniquement).
"""

from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from studio.contract import CONTRACT_FILENAME, ContractError, load_contract
from studio.providers import LLMError, build_router
from studio.config import load_config
from studio.runner import executer_et_verifier
from studio.session import SessionStore, enregistrer_rapport, logger_vers_store, resumer_rapport
from studio.tasks import TaskState
from studio.workspace import Workspace

PAGE_HTML = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>init.sh — studio</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; font:14px/1.5 system-ui,sans-serif; background:#0f1115; color:#e6e6e6; }
  header { padding:12px 20px; background:#171a21; border-bottom:1px solid #2a2f3a;
           display:flex; gap:16px; align-items:baseline; flex-wrap:wrap; }
  h1 { font-size:16px; margin:0; }
  #projet { color:#8b949e; }
  .badge { padding:2px 8px; border-radius:10px; font-size:12px; background:#238636; color:#fff; }
  .badge.ko { background:#b62324; }
  .badge.en_cours { background:#9e6a03; }
  button { background:#21262d; color:#e6e6e6; border:1px solid #30363d; border-radius:6px;
           padding:6px 12px; cursor:pointer; font-size:13px; }
  button:hover { background:#30363d; }
  button:disabled { opacity:.5; cursor:default; }
  main { padding:20px; }
  .colonnes { display:grid; grid-template-columns: 1fr 1fr; gap:20px; }
  section { background:#171a21; border:1px solid #2a2f3a; border-radius:8px; padding:14px; }
  h2 { font-size:13px; text-transform:uppercase; letter-spacing:.05em; color:#8b949e; margin:0 0 10px; }
  #evenements { list-style:none; margin:0; padding:0; max-height:52vh; overflow:auto; }
  #evenements li { padding:4px 0; border-bottom:1px solid #21252d; }
  #evenements .t { color:#58a6ff; font-variant-numeric:tabular-nums; }
  #fichiers { margin:0; padding-left:18px; color:#c9d1d9; }
  #taches { list-style:none; margin:0; padding:0; }
  #taches li { padding:4px 0; border-bottom:1px solid #21252d; display:flex; gap:8px; align-items:center; }
  .pastille { width:9px; height:9px; border-radius:50%; display:inline-block; }
  .done { background:#3fb950; } .failed { background:#f85149; } .blocked { background:#d29922; }
  .running { background:#58a6ff; } .pending { background:#6e7681; }
  .erreur { color:#f85149; margin-top:8px; }
</style>
</head>
<body>
<header>
  <h1>init.sh — studio</h1>
  <span id="projet">…</span>
  <span id="badge"></span>
  <span style="flex:1"></span>
  <button id="btn-run" onclick="demander('run')">Relancer</button>
  <button id="btn-rep" onclick="demander('reprendre')">Reprendre</button>
</header>
<main>
  <div class="colonnes">
    <section>
      <h2>Activité (Boss · agents · vérifications)</h2>
      <ul id="evenements"></ul>
      <div id="erreur" class="erreur"></div>
    </section>
    <section>
      <h2>Tâches</h2>
      <ul id="taches"></ul>
      <h2 style="margin-top:16px">Fichiers du projet</h2>
      <ul id="fichiers"><li>…</li></ul>
    </section>
  </div>
</main>
<script>
let depuis = 0;
async function demander(action) {
  document.getElementById('erreur').textContent = '';
  try {
    const r = await fetch('/api/action', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({action: action})
    });
    const data = await r.json();
    if (!r.ok) document.getElementById('erreur').textContent = data.erreur || ('HTTP ' + r.status);
  } catch (e) { document.getElementById('erreur').textContent = String(e); }
}
async function rafraichir() {
  try {
    const r = await fetch('/api/events?since=' + depuis);
    const evs = await r.json();
    const ul = document.getElementById('evenements');
    for (const e of evs) {
      depuis = Math.max(depuis, e.timestamp);
      const li = document.createElement('li');
      const d = new Date(e.timestamp * 1000);
      const hh = String(d.getHours()).padStart(2,'0');
      const mm = String(d.getMinutes()).padStart(2,'0');
      const ss = String(d.getSeconds()).padStart(2,'0');
      li.innerHTML = '<span class="t">' + hh + ':' + mm + ':' + ss + '</span> ' +
                     '<span class="tache">[' + e.type + ']</span> ' + e.message;
      ul.appendChild(li);
    }
    ul.scrollTop = ul.scrollHeight;
  } catch (e) { /* serveur absent : on réessaiera */ }
  try {
    const s = await (await fetch('/api/state')).json();
    document.getElementById('projet').textContent = s.projet || '';
    const b = document.getElementById('badge');
    b.className = 'badge';
    if (s.en_cours) { b.textContent = 'en cours…'; b.classList.add('en_cours'); }
    else if (s.dernier_run !== null) {
      b.textContent = s.dernier_run ? 'dernier run : réussi' : 'dernier run : échec';
      if (!s.dernier_run) b.classList.add('ko');
    }
    document.getElementById('btn-run').disabled = s.en_cours;
    document.getElementById('btn-rep').disabled = s.en_cours;

    const t = document.getElementById('taches');
    t.innerHTML = (s.taches || []).map(x => {
      const st = (s.rapport && s.rapport.tasks && s.rapport.tasks[x.id])
        ? s.rapport.tasks[x.id].state : 'pending';
      return '<li><span class="pastille ' + st + '"></span>' +
             '<strong>' + x.id + '</strong> · [' + x.agent + '] ' + x.titre + '</li>';
    }).join('') || '<li>(aucune tâche)</li>';

    const f = document.getElementById('fichiers');
    f.innerHTML = s.fichiers.length
      ? s.fichiers.map(x => '<li>' + x + '</li>').join('')
      : '<li>(aucun)</li>';

    if (s.dernier_erreur) document.getElementById('erreur').textContent = s.dernier_erreur;
  } catch (e) { /* ignore */ }
}
rafraichir();
setInterval(rafraichir, 1500);
</script>
</body>
</html>
"""


@dataclass
class WebState:
    """État partagé entre le handler et le serveur."""

    workspace: Path
    en_cours: bool = False
    dernier_erreur: str | None = None
    verrou: threading.Lock = field(default_factory=threading.Lock)


def _travail(etat: WebState, reprendre: bool) -> None:
    """Exécute le contrat dans un thread (appelé depuis la page)."""
    workspace = etat.workspace
    store = SessionStore(workspace)
    try:
        arch = load_contract(workspace / CONTRACT_FILENAME)
        cfg = load_config()
        router = build_router(cfg, cache_dir=str(cfg.resolved_cache_dir()))
        pre_done: set[str] = set()
        if reprendre:
            rapport = resumer_rapport(workspace) or {}
            pre_done = {
                tid for tid, s in (rapport.get("tasks") or {}).items()
                if s.get("state") == TaskState.DONE.value
            }
        store.append(
            "boss",
            "Run demandé depuis le tableau de bord ("
            + ("reprendre" if reprendre else "complet") + ")",
        )
        report, verification = asyncio.run(
            executer_et_verifier(
                arch,
                str(workspace),
                router,
                log=logger_vers_store(store, "boss"),
                pre_done=pre_done,
            )
        )
        enregistrer_rapport(workspace, report)
        store.append(
            "boss", "Vérifications : " + ("OK" if verification.ok else "en échec")
        )
        etat.dernier_erreur = None
    except (ContractError, LLMError) as exc:
        etat.dernier_erreur = f"{type(exc).__name__}: {exc}"
        store.append("boss", f"Échec : {etat.dernier_erreur}")
    except Exception as exc:  # sécurité : ne jamais tuer le serveur
        etat.dernier_erreur = f"{type(exc).__name__}: {exc}"
        store.append("boss", f"Échec : {etat.dernier_erreur}")
    finally:
        with etat.verrou:
            etat.en_cours = False


class StudioHandler(BaseHTTPRequestHandler):
    """Gestionnaire HTTP : page, API de session et relance à chaud."""

    workspace: Path = Path(".")
    etat: WebState | None = None

    # -- utilitaires ------------------------------------------------------- #

    def _envoyer(self, code: int, corps: bytes, type_: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def _json(self, data: Any, code: int = 200) -> None:
        corps = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._envoyer(code, corps, "application/json; charset=utf-8")

    def _html(self) -> None:
        self._envoyer(200, PAGE_HTML.encode("utf-8"), "text/html; charset=utf-8")

    def _etat(self) -> WebState:
        if self.etat is None:
            self.etat = WebState(self.workspace)
        return self.etat

    # -- routes ------------------------------------------------------------ #

    def do_GET(self) -> None:  # noqa: N802 - API du serveur
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._html()
            return
        if parsed.path == "/api/state":
            self._api_state()
            return
        if parsed.path == "/api/events":
            query = parse_qs(parsed.query)
            try:
                since = float(query.get("since", ["0"])[0])
            except ValueError:
                since = 0.0
            evenements = SessionStore(self.workspace).tail(500, since=since)
            self._json(evenements)
            return
        self._json({"erreur": "route inconnue"}, 404)

    def do_POST(self) -> None:  # noqa: N802 - API du serveur
        parsed = urlparse(self.path)
        if parsed.path != "/api/action":
            self._json({"erreur": "route inconnue"}, 404)
            return
        try:
            longueur = int(self.headers.get("Content-Length", "0") or "0")
            corps = json.loads(self.rfile.read(longueur) or b"{}")
        except Exception:
            self._json({"erreur": "corps JSON invalide"}, 400)
            return

        action = corps.get("action")
        if action not in ("run", "reprendre"):
            self._json({"erreur": "action inconnue"}, 400)
            return

        etat = self._etat()
        with etat.verrou:
            if etat.en_cours:
                self._json({"erreur": "une exécution est déjà en cours"}, 409)
                return
            etat.en_cours = True
        threading.Thread(
            target=_travail, args=(etat, action == "reprendre"), daemon=True
        ).start()
        self._json({"ok": True, "action": action}, 202)

    def _api_state(self) -> None:
        etat = self._etat()
        store = SessionStore(self.workspace)
        session = store.load()
        rapport = session.get("dernier_rapport")
        fichiers = Workspace(self.workspace, allow_all=True, create=False).list_files()

        taches: list[dict[str, Any]] = []
        try:
            arch = load_contract(self.workspace / CONTRACT_FILENAME)
            taches = [
                {"id": t.id, "agent": t.agent, "titre": t.title}
                for t in arch.tasks
            ]
        except (ContractError, OSError):
            pass

        self._json(
            {
                "projet": session.get("projet", ""),
                "version_contrat": session.get("version_contrat"),
                "dernier_run": (None if rapport is None else bool(rapport.get("ok"))),
                "en_cours": etat.en_cours,
                "dernier_erreur": etat.dernier_erreur,
                "fichiers": fichiers,
                "taches": taches,
                "rapport": rapport,
                "evenements": len(store),
            }
        )

    def log_message(self, format: str, *args: Any) -> None:  # silence
        return


def creer_serveur(
    workspace: str | Path, port: int = 8080, etat: WebState | None = None
) -> ThreadingHTTPServer:
    """Crée (sans démarrer) le serveur de visualisation."""
    etat = etat or WebState(Path(workspace))
    handler = type("Handler", (StudioHandler,), {"workspace": Path(workspace), "etat": etat})
    return ThreadingHTTPServer(("0.0.0.0", port), handler)


def servir(workspace: str | Path, port: int = 8080, *, arret: threading.Event | None = None) -> None:
    """Serve jusqu'à demande d'arrêt."""
    serveur = creer_serveur(workspace, port)
    if arret is None:
        serveur.serve_forever()
        return
    thread = threading.Thread(target=serveur.serve_forever, daemon=True)
    thread.start()
    try:
        while not arret.is_set():
            arret.wait(0.5)
    finally:
        serveur.shutdown()
        thread.join(timeout=2)
