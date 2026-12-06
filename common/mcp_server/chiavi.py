"""Chiavi personali per gli strumenti MCP: «aura_mcp_» + 43 caratteri casuali (256 bit), salvate solo
come impronta SHA-256 (una chiave casuale lunga non ha bisogno di un hash lento come le password)."""

from __future__ import annotations

import hashlib
import hmac
import secrets

PREFISSO = "aura_mcp_"
LUNGHEZZA_PREFISSO = 14  # caratteri mostrati negli elenchi (aura_mcp_ + 5)


def nuova() -> str:
    return PREFISSO + secrets.token_urlsafe(32)


def impronta(chiave: str) -> str:
    return hashlib.sha256(chiave.encode("utf-8")).hexdigest()


def prefisso(chiave: str) -> str:
    return chiave[:LUNGHEZZA_PREFISSO]


def sembra_chiave(valore: str | None) -> bool:
    return bool(valore) and valore.startswith(PREFISSO) and 30 <= len(valore) <= 200


def uguali(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)
