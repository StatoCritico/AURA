"""Le procedure predefinite (`procedure/*.aura`), le pagine a cui appartengono e la loro descrizione per l'interfaccia."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from common.gruppi import MACRO, RIGHE_MACRO, VOCI
from common.macro import sicurezza as S
from common.macro.catalogo import Catalogo, Operazione
from common.macro.errori import ErroreSintassi
from common.macro.espressioni import in_testo
from common.macro.sintassi import Istruzione, Procedura, blocchi, separa

log = logging.getLogger("macro")
CARTELLA = Path(__file__).parent
PREDEFINITE = CARTELLA / "procedure"
PAGINE = CARTELLA / "pagine"


@dataclass(frozen=True)
class Predefinita:
    procedura: Procedura
    sorgente: str
    file: str


def leggi_file(percorso: Path) -> list[Predefinita]:
    return [Predefinita(p, s, percorso.name) for p, s in separa(percorso.read_text(encoding="utf-8"))]


@lru_cache(maxsize=1)
def predefinite() -> dict[str, Predefinita]:
    """codice -> procedura, nell'ordine dei file. Un file sbagliato (i test lo impediscono) si salta: le altre procedure restano."""
    uscita: dict[str, Predefinita] = {}
    for f in sorted(PREDEFINITE.glob("*.aura")):
        try:
            for p in leggi_file(f):
                uscita.setdefault(p.procedura.codice, p)
        except (ErroreSintassi, OSError) as e:
            log.error("Procedure predefinite di %s non leggibili: %s", f.name, e)
    return uscita


@lru_cache(maxsize=1)
def sottopagine() -> dict[str, str]:
    """pagina -> file Dart che la contiene, dai file `pagine/*.yaml`."""
    uscita: dict[str, str] = {}
    for f in sorted(PAGINE.glob("*.yaml")):
        for x in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("sottopagine") or []:
            uscita[str(x["pagina"])] = str(x.get("file") or "")
    return uscita


def pagine() -> list[str]:
    return [*(k for k in VOCI if k not in RIGHE_MACRO), *sottopagine()]


def voce_di(pagina: str) -> str:
    """La voce del menu che ha il permesso della pagina: quella prima di #."""
    return pagina.split("#", 1)[0]


def riga_macro(pagina: str) -> str | None:
    """La riga «Macro» dei permessi che regola le procedure della pagina; None per AURA-Home, che non ne ha."""
    return MACRO.get(voce_di(pagina).split(".")[0])


def per_pagina(procedure: list[Any], pagina: str, pagine_di: Callable[[Any], list[str]]) -> list[Any]:
    """Le procedure di una pagina. L'interfaccia può chiedere una sottoscheda che non ha procedure sue: valgono quelle della scheda che la
    contiene: a.b#c#d → a.b#d → a.b#c → a.b → a."""
    voce, *schede = pagina.split("#")
    chiavi = [pagina]
    while schede:
        if len(schede) > 1:  # la stessa sottoscheda in più famiglie si scrive una volta: contratti.contratti#Ordini di lavoro
            chiavi.append(f"{voce}#{schede[-1]}")
        schede = schede[:-1]
        chiavi.append("#".join([voce, *schede]))
    if "." in voce:
        chiavi.append(voce.split(".")[0])
    for chiave in chiavi:
        if trovate := [p for p in procedure if chiave in pagine_di(p)]:
            return trovate
    return []


# --------------------------------------------------------------------------- testi leggibili


def _t(e: Any) -> str:
    """Un'espressione in un testo per l'utente: le parti calcolate diventano …"""
    if e is None:
        return ""
    if e[0] == "lit":
        return in_testo(e[1])
    if e[0] == "mod":
        return "".join(p if isinstance(p, str) else "…" for p in e[1])
    return "…"


def _fisso(e: Any, chiave: str) -> Any:
    """Il valore scritto per [chiave] in un oggetto {chiave: valore}; None se si sa solo durante l'esecuzione."""
    return next((v[1] for k, v in e[1] if k == ("lit", chiave) and v[0] == "lit"), None) if e and e[0] == "ogg" else None


def _chiede_conferma(i: Istruzione, op: Operazione) -> bool:
    """Per quanto si vede dal testo: un valore calcolato si conta come compilato."""
    dati = []
    for gruppo in ("parametri", "corpo", "modulo"):
        e = i.a.get(gruppo)
        dati.append({k[1]: v[1] if v[0] == "lit" else "…" for k, v in e[1] if k[0] == "lit"} if e and e[0] == "ogg" else None)
    return S.classe_della_richiesta(op.classe, *dati, nome=op.nome) == S.CONFERMA


def racconta(i: Istruzione, catalogo: Catalogo) -> str:
    """Un'istruzione detta all'utente."""
    a = i.a
    if i.tipo in ("esegui", "attendi"):
        op = catalogo.get(a["operazione"])
        conferma = op is not None and i.tipo == "esegui" and _chiede_conferma(i, op)
        nome = op.leggibile(_fisso(a.get("percorso"), "tabella"), conferma) if op else a["operazione"]
        return f"Aspetta che sia pronto: {nome}" if i.tipo == "attendi" else nome + (" (chiede conferma)" if conferma else "")
    tipi = {
        "apri": lambda: f"Apre la pagina {nome_pagina(a['pagina'])}",
        "mostra": lambda: f"Mostra: {_t(a['testo'])}",
        "avviso": lambda: f"Avvisa: {_t(a['testo'])}",
        "tabella": lambda: f"Mostra la tabella {_t(a['titolo'])}".strip(),
        "chiedi": lambda: f"Chiede: {_t(a['etichetta'])}",
        "scegli": lambda: f"Fa scegliere: {_t(a['titolo'])}",
        "carica": lambda: f"Chiede un file ({', '.join(a['tipi'])}): {_t(a['etichetta'])}",
        "conferma": lambda: f"Chiede conferma: {_t(a['testo'])}",
        "istruzione": lambda: f"Da fare a mano: {_t(a['testo'])}",
        "scarica": lambda: "Prepara il file da scaricare",
        "imposta": lambda: f"Calcola «{a['nome']}»",
        "se": lambda: "Secondo i casi:",
        "per": lambda: f"Per ogni «{a['nome']}» dell'elenco:",
        "mentre": lambda: "Ripete finché serve:",
        "prova": lambda: "Prova, e se c'è un errore prosegue:",
        "chiama": lambda: f"Esegue la procedura «{a['procedura']}»",
        "restituisci": lambda: "Dà il risultato a chi l'ha chiamata",
        "termina": lambda: "Finisce" + (f": {_t(a['testo'])}" if a["testo"] else ""),
        "fallisci": lambda: f"Si ferma: {_t(a['testo'])}",
    }
    return tipi[i.tipo]()


def passi(p: Procedura, catalogo: Catalogo) -> list[dict[str, Any]]:
    """[{riga, testo, livello}]: la procedura raccontata; `livello` è il rientro."""
    uscita: list[dict[str, Any]] = []

    def scendi(elenco: list[Istruzione], livello: int) -> None:
        for i in elenco:
            uscita.append({"riga": i.riga, "testo": racconta(i, catalogo), "livello": livello})
            for b in blocchi(i):
                scendi(b, livello + 1)

    scendi(p.corpo, 0)
    return uscita


def nome_pagina(pagina: str) -> str:
    voce, *resto = pagina.split("#")
    pezzi = [VOCI.get(voce.split(".")[0], voce)] + ([VOCI.get(voce, voce)] if "." in voce else [])
    return " → ".join([*pezzi, *resto])


def descrivi(p: Procedura, catalogo: Catalogo) -> dict[str, Any]:
    """I campi di `Procedura` del contratto che vengono dal testo."""
    tutte = list(p.tutte())
    forzate = sum(_chiede_conferma(i, op) for i in tutte if i.tipo == "esegui" and (op := catalogo.get(i.a["operazione"])))
    return {"codice": p.codice, "titolo": p.titolo, "descrizione": p.descrizione, "pagine": p.pagine, "permesso": p.permesso,
            "durata": p.durata, "parametri": p.parametri, "gruppi": p.gruppi, "conferme": sum(i.tipo == "conferma" for i in tutte) + forzate,
            "a_mano": sum(i.tipo == "istruzione" for i in tutte)}  # fmt: skip


def operazioni(p: Procedura, catalogo: Catalogo) -> list[dict[str, str]]:
    nomi = dict.fromkeys(i.a["operazione"] for i in p.tutte() if i.tipo in ("esegui", "attendi"))
    return [{"nome": n, "classe": op.classe if (op := catalogo.get(n)) else "sconosciuta"} for n in nomi]
