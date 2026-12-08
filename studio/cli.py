"""Interface en ligne de commande du studio (Jalons 0 à 9).

Commandes principales :
    studio demande "..."   Soumettre une demande : l'Architecte produit le contrat,
                           le Boss le valide, ARCHITECTURE.json est écrit.
    studio run             Exécuter un contrat : les agents produisent les fichiers
                           dans leur périmètre, le Boss vérifie.
    studio selftest        Test de bout en bout (simulation, --reel pour un appel réel).

Suivi :
    studio plan            Ordonnancement d'un contrat
    studio valider         Vérifier un projet sans exécuter
    studio status          État du workspace et de la session
    studio logs            Journal de session
    studio watch           Visualisation web locale (Boss et agents au travail)
    studio tui             Interface terminale (Textual)
    studio ask "..."       Tester un appel LLM via le routeur
    studio info            Configuration détectée
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

from dataclasses import replace

from studio import __version__
from studio.config import Config, load_config
from studio.contract import CONTRACT_FILENAME, ContractError, dump_contract, load_contract
from studio.orchestrator import elaborer_contrat, planifier
from studio.providers import ChatMessage, LLMError, Router, build_router
from studio.projects import ProjectRegistry
from studio.runner import executer_et_verifier
from studio.simulation import SimulatedProvider
from studio.session import (
    SessionStore,
    enregistrer_rapport,
    logger_vers_store,
    resumer_rapport,
)
from studio.tasks import TaskState
from studio.verifier import verifier_contrat
from studio.workspace import Workspace


def _cmd_demande(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    store = SessionStore(workspace)
    store.append("boss", f"Demande : {args.texte}")

    cfg = _config(args)
    try:
        router = build_router(
            cfg,
            cache_dir=args.cache_dir or str(cfg.resolved_cache_dir()),
            max_calls=args.max_appels,
        )
    except LLMError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        store.append("boss", f"Échec : {exc}")
        return 2

    print(f"Demande : {args.texte}")
    try:
        arch = asyncio.run(
            planifier(
                args.texte,
                str(workspace),
                router,
                max_rounds=args.max_rounds,
                log=logger_vers_store(store, "boss"),
            )
        )
    except (LLMError, ContractError) as exc:
        print(f"Échec : {exc}", file=sys.stderr)
        store.append("boss", f"Échec : {exc}")
        return 1
    store.update(projet=arch.name, version_contrat=arch.version)
    _enregistrer_projet(args, arch.name, workspace, arch.version)

    print()
    print(f"Contrat : {arch.name} (version {arch.version})")
    print(f"Stack   : {', '.join(arch.stack) or '—'}")
    print(f"Agents  : {', '.join(a.name for a in arch.agents)}")
    print(f"Fichiers: {len(arch.files)}")
    for t in arch.tasks:
        deps = f" (après {', '.join(t.depends_on)})" if t.depends_on else ""
        print(f"  [{t.agent}] {t.id} — {t.title}{deps}")
    return 0


def _cmd_info(args: argparse.Namespace) -> int:
    cfg = _config(args)
    print(f"studio {__version__}")
    print(f"Fournisseurs prioritaires : {', '.join(cfg.provider_priority)}")
    if cfg.is_configured():
        print(f"Fournisseurs configurés  : {', '.join(cfg.available_providers())}")
    else:
        print("Fournisseurs configurés  : aucun (ajoutez une clé dans .env)")
    print(f"Niveau de log            : {cfg.log_level}")
    print(f"Répertoire d'état        : {cfg.resolved_state_dir()}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace)
    contrat = workspace / args.contrat
    try:
        arch = load_contract(contrat)
    except ContractError as exc:
        print(f"Contrat invalide : {exc}", file=sys.stderr)
        return 2

    cfg = _config(args)
    try:
        router = build_router(
            cfg,
            cache_dir=args.cache_dir or str(cfg.resolved_cache_dir()),
            max_calls=args.max_appels,
        )
    except LLMError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2

    pre_done: set[str] = set()
    if args.reprendre:
        rapport = resumer_rapport(workspace)
        taches = (rapport or {}).get("tasks", {})
        pre_done = {tid for tid, s in taches.items() if s.get("state") == "done"}
        if pre_done:
            print(f"Reprise : {len(pre_done)} tâche(s) déjà réussie(s) non relancée(s).")

    store = SessionStore(workspace)
    store.update(projet=arch.name, version_contrat=arch.version)
    store.append("boss", f"Exécution de {arch.name} (version {arch.version})")

    print(f"Exécution de {arch.name} (version {arch.version}) — {len(arch.tasks)} tâche(s)")
    report, verification = asyncio.run(
        executer_et_verifier(
            arch,
            str(workspace),
            router,
            concurrency=args.concurrence,
            log=logger_vers_store(store, "boss"),
            pre_done=pre_done,
        )
    )

    for tid, status in report.statuses.items():
        marque = {
            TaskState.DONE: "✔",
            TaskState.FAILED: "✘",
            TaskState.BLOCKED: "⊘",
            TaskState.RUNNING: "…",
            TaskState.PENDING: "·",
        }.get(status.state, "?")
        print(f"  {marque} {tid} ({status.state.value})")
        if status.error:
            print(f"      {status.error}")

    print("\nVérifications :")
    for check in verification.checks:
        marque = "✔" if check.ok else "✘"
        print(f"  {marque} {check.nom}")
        if not check.ok and check.sortie.strip():
            print(f"      {check.sortie.strip()[:300]}")

    ws = workspace / (arch.root if arch.root != "." else "")
    print(f"\nFichiers :\n{Workspace(ws, allow_all=True).tree()}")

    enregistrer_rapport(workspace, report)
    _enregistrer_projet(
        args,
        arch.name,
        workspace,
        arch.version,
        dernier_run=("réussi" if (report.ok and verification.ok) else "échec"),
    )
    store.append(
        "boss",
        "Vérifications : " + ("OK" if verification.ok else "en échec"),
    )
    return 0 if (report.ok and verification.ok) else 1


def _cmd_selftest(args: argparse.Namespace) -> int:
    """Test de bout en bout : simulation complète, puis appel réel si demandé."""
    workspace = Path(args.workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    store = SessionStore(workspace)
    store.append("boss", "Selftest de bout en bout (simulation)")

    router = Router([SimulatedProvider()])

    print("[1/4] Architecte simulé — élaboration du contrat…")
    try:
        arch = asyncio.run(
            elaborer_contrat(
                "une page web de présentation (simulation)",
                router,
                log=logger_vers_store(store, "boss"),
            )
        )
    except ContractError as exc:
        print(f"Échec du contrat : {exc}", file=sys.stderr)
        return 1
    dump_contract(arch, workspace / CONTRACT_FILENAME)
    store.update(projet=arch.name, version_contrat=arch.version)
    _enregistrer_projet(args, arch.name, workspace, arch.version, dernier_run="simulation OK")
    print(f"      Contrat {arch.name} (version {arch.version}) écrit.")

    print("[2/4] Exécution des agents + vérifications…")
    report, verification = asyncio.run(
        executer_et_verifier(
            arch, str(workspace), router, log=logger_vers_store(store, "boss")
        )
    )
    enregistrer_rapport(workspace, report)

    print("[3/4] Reprise (tâches déjà réussies non relancées)…")
    pre_done = {
        tid for tid, s in report.statuses.items() if s.state == TaskState.DONE
    }
    report2, verification2 = asyncio.run(
        executer_et_verifier(
            arch,
            str(workspace),
            router,
            log=logger_vers_store(store, "boss"),
            pre_done=pre_done,
        )
    )

    print("[4/4] Synthèse…")
    ws = workspace / (arch.root if arch.root != "." else "")
    fichiers = Workspace(ws, allow_all=True).list_files()
    print(f"      Fichiers : {', '.join(fichiers) or '—'}")
    print(
        "      Simulation : "
        + ("OK" if (report.ok and verification.ok) else "EN ÉCHEC")
    )
    print(
        "      Reprise    : "
        + ("OK" if (report2.ok and verification2.ok) else "EN ÉCHEC")
    )
    print(f"      Routeur    : {router.stats()}")

    if args.reel:
        cfg = _config(args)
        try:
            router_reel = build_router(
                cfg, cache_dir=str(cfg.resolved_cache_dir())
            )
        except LLMError as exc:
            print(
                f"\nAppel réel impossible : {exc}\n"
                "Ajoutez une clé gratuite dans .env pour tester le routeur réel.",
                file=sys.stderr,
            )
            return 2
        print("\n[appel réel] Question au modèle…")
        resultat = asyncio.run(
            router_reel.complete(
                [ChatMessage("user", "Dis bonjour en un mot.")], temperature=0.2
            )
        )
        print(f"      Réponse : {resultat.text}")
        print(
            f"      [{resultat.provider} · {resultat.model} · "
            f"entrée={resultat.input_tokens} sortie={resultat.output_tokens}]"
        )

    ok = report.ok and verification.ok and report2.ok and verification2.ok
    return 0 if ok else 1


def _cmd_watch(args: argparse.Namespace) -> int:
    """Sert la visualisation web locale (et exécute le contrat si ``--run``)."""
    from studio.web import servir

    workspace = Path(args.workspace)
    arret = None
    if args.run:
        chemin = workspace / args.contrat
        try:
            arch = load_contract(chemin)
        except ContractError as exc:
            print(f"Contrat invalide : {exc}", file=sys.stderr)
            return 2
        cfg = _config(args)
        try:
            router = build_router(cfg)
        except LLMError as exc:
            print(f"Erreur : {exc}", file=sys.stderr)
            return 2

        import threading

        arret = threading.Event()

        def job() -> None:
            store = SessionStore(workspace)
            store.append("boss", "Exécution lancée (watch)")
            try:
                asyncio.run(
                    executer_et_verifier(
                        arch,
                        str(workspace),
                        router,
                        concurrency=args.concurrence,
                        log=logger_vers_store(store, "boss"),
                    )
                )
            finally:
                store.append("boss", "Exécution terminée")

        threading.Thread(target=job, daemon=True).start()

    print(f"Visualisation : http://localhost:{args.port}  (Ctrl+C pour arrêter)")
    try:
        servir(workspace, args.port)
    except KeyboardInterrupt:
        print("\nArrêt du serveur.")
    return 0


def _cmd_tui(args: argparse.Namespace) -> int:
    """Lance la TUI Textual (extra ``tui`` requis)."""
    try:
        from studio.tui import StudioApp
    except ImportError:
        print(
            "Textual n'est pas installé : pip install -e \".[tui]\"",
            file=sys.stderr,
        )
        return 2
    StudioApp(args.workspace).run()
    return 0


def _config(args: argparse.Namespace) -> Config:
    """Configuration effective, avec ``--state-dir`` prioritaire."""
    cfg = load_config()
    if getattr(args, "state_dir", None):
        cfg = replace(cfg, state_dir=args.state_dir)
    return cfg


def _registry(args: argparse.Namespace) -> ProjectRegistry:
    return ProjectRegistry(config=_config(args))


def _enregistrer_projet(
    args: argparse.Namespace, nom: str, workspace: Path, version: int | None, dernier_run: str | None = None
) -> None:
    try:
        _registry(args).enregistrer(
            nom, str(workspace), version=version, dernier_run=dernier_run
        )
    except Exception:
        pass  # le registre ne doit jamais bloquer une exécution


def _formater_evenement(e: dict) -> str:
    """Affiche ``[type] message`` sans doublon si le message porte déjà ``[type]``."""
    prefix = f"[{e['type']}]"
    message = str(e["message"])
    doublon = message.lower().startswith(prefix.lower())
    return message if doublon else f"{prefix} {message}"


def _cmd_diagnostic(args: argparse.Namespace) -> int:
    """Vérifie clés (sans les afficher) et joignabilité des fournisseurs."""
    from studio.health import diagnostic

    cfg = _config(args)
    resultats = diagnostic(cfg)
    if not resultats:
        print("Aucun fournisseur dans la priorité configurée.")
        return 1

    for r in resultats:
        cle = f"présente ({r.cle_longueur} car.)" if r.cle_presente else "absente"
        if r.joignable is None:
            reseau = "hôte inconnu"
        elif r.joignable:
            reseau = "joignable"
        else:
            reseau = f"bloqué ({r.detail})"
        print(f"  {r.name:<12} clé={cle:<24} modèle={r.modele:<32} {r.hote:<36} {reseau}")

    if not cfg.is_configured():
        print(
            "\nAucune clé configurée. Copiez .env.example vers .env et renseignez "
            "STUDIO_GROQ_API_KEY, STUDIO_OPENROUTER_API_KEY ou STUDIO_GOOGLE_API_KEY."
        )
        return 1
    if any(r.joignable is False for r in resultats):
        print(
            "\nAu moins un fournisseur est injoignable depuis cette machine "
            "(réseau, proxy ou pare-feu)."
        )
        return 1
    print("\nDiagnostic : prêt pour un appel réel.")
    return 0


def _cmd_projets(args: argparse.Namespace) -> int:
    """Liste les projets enregistrés (ou en retire un)."""
    registry = _registry(args)
    if args.retirer:
        if registry.retirer(args.retirer):
            print(f"Projet '{args.retirer}' retiré du registre.")
        else:
            print(f"Projet '{args.retirer}' introuvable.")
    projets = registry.lister()
    if not projets:
        print("Aucun projet enregistré.")
        return 0
    print(f"{len(projets)} projet(s) :")
    for p in projets:
        version = f"v{p.version}" if p.version is not None else "?"
        etat = p.dernier_run or "aucun run"
        print(f"  • {p.name} ({version}) — {p.workspace}")
        print(f"      dernier run : {etat}")
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    """Affiche l'état d'un workspace (contrat, session, derniers événements)."""
    workspace = Path(args.workspace)
    store = SessionStore(workspace)
    session = store.load()

    chemin = workspace / args.contrat
    if chemin.exists():
        try:
            arch = load_contract(chemin)
            print(f"Projet   : {arch.name} (version {arch.version})")
            print(f"Stack    : {', '.join(arch.stack) or '—'}")
            print(f"Agents   : {', '.join(a.name for a in arch.agents)}")
            print(f"Tâches   : {len(arch.tasks)} — Fichiers : {len(arch.files)}")
        except ContractError as exc:
            print(f"Contrat  : invalide ({str(exc).splitlines()[0]})")
    else:
        print("Contrat  : absent")

    ws = workspace
    fichiers = Workspace(ws, allow_all=True).list_files()
    print(f"Fichiers : {len(fichiers)} sur le disque")

    rapport = session.get("dernier_rapport")
    if rapport:
        print(f"Dernier run : {'réussi' if rapport.get('ok') else 'en échec'}")
    else:
        print("Dernier run : aucun")

    evenements = store.tail(5)
    if evenements:
        print("\nDerniers événements :")
        for e in evenements:
            horodatage = time.strftime("%H:%M:%S", time.localtime(e["timestamp"]))
            print(f"  [{horodatage}] {_formater_evenement(e)}")
    return 0


def _cmd_logs(args: argparse.Namespace) -> int:
    """Affiche le journal de session."""
    store = SessionStore(args.workspace)
    evenements = store.tail(args.n)
    if not evenements:
        print("Aucun événement.")
        return 0
    for e in evenements:
        horodatage = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e["timestamp"]))
        print(f"[{horodatage}] {_formater_evenement(e)}")
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    """Affiche l'ordonnancement d'un contrat sans l'exécuter."""
    chemin = Path(args.workspace) / args.contrat
    try:
        arch = load_contract(chemin)
    except ContractError as exc:
        print(f"Contrat invalide : {exc}", file=sys.stderr)
        return 2
    from studio.tasks import topological_order

    ordre = topological_order(arch.tasks)
    print(f"Projet : {arch.name} (version {arch.version})")
    print(f"Stack  : {', '.join(arch.stack) or '—'}")
    for rang, tid in enumerate(ordre, start=1):
        t = next(t for t in arch.tasks if t.id == tid)
        deps = f" — après {', '.join(t.depends_on)}" if t.depends_on else ""
        print(f"  {rang}. [{t.agent}] {t.id} : {t.title} ({', '.join(t.files)}){deps}")
    return 0


def _cmd_valider(args: argparse.Namespace) -> int:
    """Vérifie un workspace déjà produit (sans exécuter les agents)."""
    chemin = Path(args.workspace) / args.contrat
    try:
        arch = load_contract(chemin)
    except ContractError as exc:
        print(f"Contrat invalide : {exc}", file=sys.stderr)
        return 2
    rapport = asyncio.run(verifier_contrat(arch, args.workspace))
    for check in rapport.checks:
        marque = "✔" if check.ok else "✘"
        print(f"  {marque} {check.nom}")
        if not check.ok and check.sortie.strip():
            print(f"      {check.sortie.strip()[:300]}")
    print("Vérifications : " + ("OK" if rapport.ok else "en échec"))
    return 0 if rapport.ok else 1


def _cmd_ask(args: argparse.Namespace) -> int:
    cfg = _config(args)
    try:
        router = build_router(cfg)
    except LLMError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    try:
        result = asyncio.run(
            router.complete([ChatMessage("user", args.texte)], temperature=0.2)
        )
    except LLMError as exc:
        print(f"Échec de l'appel : {exc}", file=sys.stderr)
        return 1
    print(result.text)
    print(
        f"\n[{result.provider} · {result.model} · "
        f"entrée={result.input_tokens} sortie={result.output_tokens} · "
        f"{result.latency_ms:.0f} ms]",
        file=sys.stderr,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="studio",
        description=(
            "Studio de développement piloté par une équipe d'agents IA, "
            "à partir d'un contrat ARCHITECTURE.json."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"studio {__version__}"
    )
    parser.add_argument(
        "--state-dir",
        default=None,
        help="Répertoire d'état (cache, registre) — défaut : ~/.cache/init-studio",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_demande = sub.add_parser(
        "demande", help="Soumettre une demande (créer une page, un script...)"
    )
    p_demande.add_argument("texte", help="Description du projet à réaliser")
    p_demande.add_argument(
        "--workspace",
        default="studio_out",
        help="Répertoire du projet cible (défaut : studio_out)",
    )
    p_demande.add_argument(
        "--max-rounds",
        type=int,
        default=3,
        help="Tours de correction maximum (défaut : 3)",
    )
    p_demande.add_argument(
        "--cache-dir",
        default=None,
        help="Répertoire du cache LLM persistant (défaut : ~/.cache/init-studio)",
    )
    p_demande.add_argument(
        "--max-appels",
        type=int,
        default=None,
        help="Plafond d'appels LLM pour cette session",
    )
    p_demande.set_defaults(func=_cmd_demande)

    p_info = sub.add_parser("info", help="Afficher la configuration détectée")
    p_info.set_defaults(func=_cmd_info)

    p_ask = sub.add_parser(
        "ask", help="Tester un appel LLM via le routeur (nécessite une clé)"
    )
    p_ask.add_argument("texte", help="Question à poser au modèle")
    p_ask.set_defaults(func=_cmd_ask)

    p_run = sub.add_parser("run", help="Exécuter un contrat ARCHITECTURE.json")
    p_run.add_argument(
        "--workspace",
        default=".",
        help="Répertoire contenant le contrat et les fichiers (défaut : .)",
    )
    p_run.add_argument(
        "--contrat",
        default=CONTRACT_FILENAME,
        help="Nom du contrat dans le workspace (défaut : ARCHITECTURE.json)",
    )
    p_run.add_argument(
        "--concurrence",
        type=int,
        default=2,
        help="Tâches simultanées maximum (défaut : 2)",
    )
    p_run.add_argument(
        "--reprendre",
        action="store_true",
        help="Ne pas relancer les tâches déjà réussies au dernier run",
    )
    p_run.add_argument(
        "--cache-dir",
        default=None,
        help="Répertoire du cache LLM persistant (défaut : ~/.cache/init-studio)",
    )
    p_run.add_argument(
        "--max-appels",
        type=int,
        default=None,
        help="Plafond d'appels LLM pour cette session",
    )
    p_run.set_defaults(func=_cmd_run)

    p_plan = sub.add_parser("plan", help="Afficher l'ordonnancement d'un contrat")
    p_plan.add_argument("--workspace", default=".", help="Répertoire du projet")
    p_plan.add_argument(
        "--contrat", default=CONTRACT_FILENAME, help="Nom du contrat"
    )
    p_plan.set_defaults(func=_cmd_plan)

    p_valider = sub.add_parser(
        "valider", help="Vérifier un projet déjà produit (sans exécuter)"
    )
    p_valider.add_argument("--workspace", default=".", help="Répertoire du projet")
    p_valider.add_argument(
        "--contrat", default=CONTRACT_FILENAME, help="Nom du contrat"
    )
    p_valider.set_defaults(func=_cmd_valider)

    p_status = sub.add_parser("status", help="État du workspace et de la session")
    p_status.add_argument("--workspace", default=".", help="Répertoire du projet")
    p_status.add_argument(
        "--contrat", default=CONTRACT_FILENAME, help="Nom du contrat"
    )
    p_status.set_defaults(func=_cmd_status)

    p_logs = sub.add_parser("logs", help="Journal de session")
    p_logs.add_argument("--workspace", default=".", help="Répertoire du projet")
    p_logs.add_argument("-n", type=int, default=50, help="Nombre de lignes")
    p_logs.set_defaults(func=_cmd_logs)

    p_watch = sub.add_parser(
        "watch", help="Visualisation web locale (Boss et agents au travail)"
    )
    p_watch.add_argument("--workspace", default=".", help="Répertoire du projet")
    p_watch.add_argument("--port", type=int, default=8080, help="Port (défaut 8080)")
    p_watch.add_argument(
        "--run", action="store_true", help="Exécuter le contrat en même temps"
    )
    p_watch.add_argument("--contrat", default=CONTRACT_FILENAME, help="Nom du contrat")
    p_watch.add_argument("--concurrence", type=int, default=2)
    p_watch.set_defaults(func=_cmd_watch)

    p_tui = sub.add_parser("tui", help="Interface terminale (Textual)")
    p_tui.add_argument("--workspace", default=".", help="Répertoire du projet")
    p_tui.set_defaults(func=_cmd_tui)

    p_selftest = sub.add_parser(
        "selftest", help="Test de bout en bout (simulation, --reel pour un vrai appel)"
    )
    p_selftest.add_argument(
        "--workspace",
        default="studio_out/selftest",
        help="Workspace du test (défaut : studio_out/selftest)",
    )
    p_selftest.add_argument(
        "--reel",
        action="store_true",
        help="Tenter en plus un appel LLM réel (nécessite une clé)",
    )
    p_selftest.set_defaults(func=_cmd_selftest)

    p_diag = sub.add_parser(
        "diagnostic", help="Vérifier clés et joignabilité (sans afficher les clés)"
    )
    p_diag.set_defaults(func=_cmd_diagnostic)

    p_projets = sub.add_parser("projets", help="Projets enregistrés")
    p_projets.add_argument(
        "--retirer", default=None, help="Retirer un projet du registre"
    )
    p_projets.set_defaults(func=_cmd_projets)

    # ``--state-dir`` est accepté avant ou après la sous-commande.
    # SUPPRESS : ne pas écraser la valeur du parser principal si absent ici.
    for subparser in sub.choices.values():
        subparser.add_argument(
            "--state-dir",
            default=argparse.SUPPRESS,
            help="Répertoire d'état (cache, registre)",
        )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:  # pragma: no cover - interruption utilisateur
        print("\nInterrompu.", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
