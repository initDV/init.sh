"""Mini-serveur web local de visualisation (Jalon 8).

Sert une page unique qui affiche le Boss et les agents « au travail » en
lisant la session persistée (``.studio/events.jsonl``). Très léger : stdlib
uniquement, pas de base de données.

Routes :
- ``GET /``           page HTML (rafraîchie par le navigateur) ;
- ``GET /api/state``  état JSON (session, fichiers, dernier rapport) ;
- ``GET /api/events?since=<ts>``  événements postérieurs à ``ts``.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from studio.session import SessionStore
from studio.workspace import Workspace

PAGE_HTML = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>init.sh — studio</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; font:14px/1.5 system-ui,sans-serif; background:#0f1115; color:#e6e6e6; }
  header { padding:12px 20px; background:#171a21; border-bottom:1px solid #2a2f3a; display:flex; gap:16px; align-items:baseline; }
  h1 { font-size:16px; margin:0; }
  #projet { color:#8b949e; }
  main { padding:20px; }
  .colonnes { display:grid; grid-template-columns: 1fr 1fr; gap:20px; }
  section { background:#171a21; border:1px solid #2a2f3a; border-radius:8px; padding:14px; }
  h2 { font-size:13px; text-transform:uppercase; letter-spacing:.05em; color:#8b949e; margin:0 0 10px; }
  #evenements { list-style:none; margin:0; padding:0; max-height:60vh; overflow:auto; }
  #evenements li { padding:4px 0; border-bottom:1px solid #21252d; }
  #evenements .t { color:#58a6ff; font-variant-numeric:tabular-nums; }
  #evenements .tache { color:#d2a8ff; }
  #fichiers { margin:0; padding-left:18px; color:#c9d1d9; }
  .badge { padding:2px 8px; border-radius:10px; font-size:12px; background:#238636; color:#fff; }
  .badge.ko { background:#b62324; }
</style>
</head>
<body>
<header>
  <h1>init.sh — studio</h1>
  <span id="projet">…</span>
  <span id="badge"></span>
</header>
<main>
  <div class="colonnes">
    <section>
      <h2>Activité (Boss · agents · vérifications)</h2>
      <ul id="evenements"></ul>
    </section>
    <section>
      <h2>Fichiers du projet</h2>
      <ul id="fichiers"><li>…</li></ul>
    </section>
  </div>
</main>
<script>
let depuis = 0;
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
    if (s.dernier_run !== null) {
      b.textContent = s.dernier_run ? 'dernier run : réussi' : 'dernier run : échec';
      b.className = 'badge' + (s.dernier_run ? '' : ' ko');
    }
    const f = document.getElementById('fichiers');
    f.innerHTML = s.fichiers.length
      ? s.fichiers.map(x => '<li>' + x + '</li>').join('')
      : '<li>(aucun)</li>';
  } catch (e) { /* ignore */ }
}
rafraichir();
setInterval(rafraichir, 1500);
</script>
</body>
</html>
"""


class StudioHandler(BaseHTTPRequestHandler):
    """Gestionnaire HTTP : page + API de session."""

    workspace: Path = Path(".")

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

    def do_GET(self) -> None:  # noqa: N802 - API du serveur
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._html()
            return
        if parsed.path == "/api/state":
            store = SessionStore(self.workspace)
            session = store.load()
            rapport = session.get("dernier_rapport")
            fichiers = Workspace(self.workspace, allow_all=True, create=False).list_files()
            self._json(
                {
                    "projet": session.get("projet", ""),
                    "version_contrat": session.get("version_contrat"),
                    "dernier_run": (None if rapport is None else bool(rapport.get("ok"))),
                    "fichiers": fichiers,
                    "evenements": len(store),
                }
            )
            return
        if parsed.path == "/api/events":
            query = parse_qs(parsed.query)
            since_raw = query.get("since", ["0"])[0]
            try:
                since = float(since_raw)
            except ValueError:
                since = 0.0
            evenements = SessionStore(self.workspace).tail(500, since=since)
            self._json(evenements)
            return
        self._json({"erreur": "route inconnue"}, 404)

    def log_message(self, format: str, *args: Any) -> None:  # silence
        return


def creer_serveur(workspace: str | Path, port: int = 8080) -> ThreadingHTTPServer:
    """Crée (sans démarrer) le serveur de visualisation."""
    handler = type("Handler", (StudioHandler,), {"workspace": Path(workspace)})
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
