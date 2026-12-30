"""Limiti di una macro: memoria, giri, profondità, espressioni regolari. Una macro sbagliata o ostile si ferma con un messaggio."""

from __future__ import annotations

import re
import warnings
from functools import lru_cache
from typing import Any

from common.macro.errori import ErroreFatale

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    try:
        from re import _constants as _C, _parser as _P  # Python 3.11+
    except ImportError:  # pragma: no cover
        import sre_constants as _C
        import sre_parse as _P

MAX_SORGENTE = 200_000  # caratteri
MAX_PROFONDITA = 40  # blocchi e parentesi una dentro l'altra
MAX_GIRI = 5_000  # di un ciclo
MAX_ISTRUZIONI = 300_000  # di un'esecuzione
MAX_PILA = 10  # procedure che si chiamano
MAX_TESTO = 1_000_000  # caratteri di un testo
MAX_MEMORIA = 4_000_000  # caratteri circa di tutte le variabili di un'esecuzione
MAX_ANNIDAMENTO = 30  # liste e oggetti uno dentro l'altro
MAX_NUMERO = 1e15
MAX_EVENTI = 3_000
MAX_CARATTERI_EVENTI = 6_000_000
MAX_RIGHE_TABELLA = 5_000
MAX_OPZIONI = 2_000
MAX_CONFERME = 200  # operazioni di un ciclo confermate insieme
MAX_TESTO_CON_FORMATO = 200  # caratteri di una risposta controllata con `formato`
MIN_ELENCO = 200  # righe: sotto, chi ha scritto la macro voleva solo le prime (il motore non avvisa che ce ne sono altre)
SECONDI_AVANZA = 20


def misura(valore: Any, massimo: int = MAX_MEMORIA) -> int:
    """Caratteri circa del valore scritto in JSON. Si ferma appena supera [massimo]: un valore condiviso molte volte
    (b = [a, a], c = [b, b]…) in memoria è piccolo, ma scritto è enorme."""
    totale = 0
    coda: list[tuple[Any, int]] = [(valore, 0)]
    while coda:
        v, livello = coda.pop()
        if livello > MAX_ANNIDAMENTO:
            raise ErroreFatale(f"Troppe liste o oggetti uno dentro l'altro (al massimo {MAX_ANNIDAMENTO})")
        if isinstance(v, str):
            totale += len(v) + 2
        elif isinstance(v, dict):
            totale += 2 + sum(len(str(k)) + 4 for k in v)
            coda.extend((x, livello + 1) for x in v.values())
        elif isinstance(v, list | tuple):
            totale += 2 + len(v)
            if totale <= massimo:
                coda.extend((x, livello + 1) for x in v)
        else:
            totale += 8
        if totale > massimo:
            raise ErroreFatale(f"Troppi dati nelle variabili (al massimo {MAX_MEMORIA // 1_000_000} milioni di caratteri): "
                               "restringi la lettura con filtri o con `per_pagina`")  # fmt: skip
    return totale


def _controlla_regex(nodi, dentro: bool, conto: list[int]) -> str | None:
    for op, arg in nodi:
        if op in (_C.GROUPREF, _C.GROUPREF_EXISTS):
            return "i richiami a un gruppo (\\1) non sono ammessi"
        if op in (_C.ASSERT, _C.ASSERT_NOT):
            return "le condizioni (?=…) non sono ammesse"
        if op is _C.SUBPATTERN:
            motivo = _controlla_regex(arg[3], dentro, conto)
        elif op is _C.BRANCH:
            motivo = next((m for ramo in arg[1] if (m := _controlla_regex(ramo, dentro, conto))), None)
        elif op in (_C.MAX_REPEAT, _C.MIN_REPEAT) or getattr(op, "name", "") == "POSSESSIVE_REPEAT":
            _, massimo, corpo = arg
            if massimo > 20:
                if dentro:
                    return "una ripetizione dentro un'altra ripetizione non è ammessa"
                conto[0] += 1
                if conto[0] > 3:
                    return "al massimo tre ripetizioni senza limite (+, *)"
            motivo = _controlla_regex(corpo, dentro or massimo > 1, conto)
        else:
            motivo = None
        if motivo:
            return motivo
    return None


@lru_cache(maxsize=512)
def regex(formato: str) -> tuple[re.Pattern | None, str | None]:
    """(espressione compilata, None) o (None, motivo). Si ammettono solo quelle che non possono bloccare il server."""
    if len(formato) > 200:
        return None, "è troppo lunga (al massimo 200 caratteri)"
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            albero = _P.parse(formato)
            motivo = _controlla_regex(albero, False, [0])
            return (None, motivo) if motivo else (re.compile(formato), None)
    except (re.error, OverflowError, RecursionError) as e:
        return None, f"non è valida ({e})"
