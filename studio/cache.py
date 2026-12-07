"""Cache persistant des réponses LLM (Jalon 9).

Les réponses identiques (même messages, même modèle) sont réutilisées sans
nouvel appel : c'est le levier principal de la gratuité permanente, surtout
lors d'une reprise après interruption.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from studio.providers import ChatResult, ResponseCache


class FileResponseCache(ResponseCache):
    """``ResponseCache`` sérialisé en JSON sur disque."""

    def __init__(self, path: str | Path | None = None) -> None:
        super().__init__()
        self.path = Path(path) if path else None
        if self.path and self.path.exists():
            self._charger()

    def _charger(self) -> None:
        assert self.path is not None
        try:
            data: dict[str, Any] = json.loads(
                self.path.read_text(encoding="utf-8")
            )
        except Exception:
            return
        for key, brut in data.items():
            self._store[key] = ChatResult(
                text=brut.get("text", ""),
                provider=brut.get("provider", ""),
                model=brut.get("model", ""),
                input_tokens=int(brut.get("input_tokens", 0) or 0),
                output_tokens=int(brut.get("output_tokens", 0) or 0),
            )

    def _sauver(self) -> None:
        assert self.path is not None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            key: {
                "text": r.text,
                "provider": r.provider,
                "model": r.model,
                "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens,
            }
            for key, r in self._store.items()
        }
        self.path.write_text(
            json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8"
        )

    def set(self, key: str, result: ChatResult) -> None:
        super().set(key, result)
        self._sauver()

    def reinitialiser(self) -> None:
        self._store.clear()
        self.hits = 0
        self.misses = 0
        if self.path and self.path.exists():
            self.path.unlink()
