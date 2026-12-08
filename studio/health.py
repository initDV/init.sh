"""Diagnostic de configuration et de connectivité (pré-vol).

Permet de vérifier, sans afficher les clés :
- quels fournisseurs sont configurés (clé présente, longueur, modèle) ;
- si leurs hôtes sont joignables (TCP 443) depuis cette machine.
"""

from __future__ import annotations

import socket
import ssl
from dataclasses import dataclass

from studio.config import Config, PROVIDER_ENVS

PROVIDER_HOSTS = {
    "groq": "api.groq.com",
    "openrouter": "openrouter.ai",
    "google": "generativelanguage.googleapis.com",
}


@dataclass
class ProviderHealth:
    name: str
    cle_presente: bool
    cle_longueur: int
    modele: str
    hote: str
    joignable: bool | None
    detail: str = ""

    def as_dict(self) -> dict:
        return {
            "provider": self.name,
            "cle_presente": self.cle_presente,
            "cle_longueur": self.cle_longueur,
            "modele": self.modele,
            "hote": self.hote,
            "joignable": self.joignable,
            "detail": self.detail,
        }


def tester_tls(hote: str, port: int = 443, timeout: float = 5.0) -> tuple[bool, str]:
    """Test TCP + handshake TLS (sans clé) : la machine peut-elle vraiment joindre l'API ?"""
    contexte = ssl.create_default_context()
    try:
        with socket.create_connection((hote, port), timeout=timeout) as sock:
            with contexte.wrap_socket(sock, server_hostname=hote):
                return True, ""
    except OSError as exc:
        return False, f"{type(exc).__name__}: {exc}"


def tester_tcp(hote: str, port: int = 443, timeout: float = 5.0) -> tuple[bool, str]:
    """Test TCP simple (le TLS est testé par :func:`tester_tls`)."""
    try:
        with socket.create_connection((hote, port), timeout=timeout):
            return True, ""
    except OSError as exc:
        return False, f"{type(exc).__name__}: {exc}"


def diagnostic(config: Config, *, timeout: float = 5.0) -> list[ProviderHealth]:
    resultats: list[ProviderHealth] = []
    for name in config.provider_priority:
        if name not in PROVIDER_ENVS:
            continue
        cles = config.api_keys.get(name, [])
        hote = PROVIDER_HOSTS.get(name, "")
        joignable: bool | None = None
        detail = ""
        if hote:
            joignable, detail = tester_tls(hote, 443, timeout)
        resultats.append(
            ProviderHealth(
                name=name,
                cle_presente=bool(cles),
                cle_longueur=len(cles[0]) if cles else 0,
                modele=config.models.get(name, ""),
                hote=hote,
                joignable=joignable,
                detail=detail,
            )
        )
    return resultats
