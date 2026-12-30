"""Che cosa serve a una procedura per arrivare in fondo: i controlli veri delle rotte che chiama (voci del menu e ruoli interni), presi dai
decoratori delle viste. Serve a non proporre una procedura che si fermerebbe con «non disponibile per il tuo gruppo» dopo aver già fatto domande
o scritto dati. Resta un aiuto: a ogni passo il controllo vero lo rifà la rotta.

Si guardano tutte le istruzioni, anche nei cicli, nei `se` e nelle procedure chiamate, tranne quelle dentro `prova` (la procedura sa già che
possono non riuscire) e i permessi che dipendono da un valore che si saprà solo eseguendo."""

from __future__ import annotations

import contextvars
import inspect
from collections.abc import Callable, Collection
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from flask import Flask

from auth.gruppi import _chiavi
from common import gruppi as G
from common.macro import procedure as P
from common.macro.catalogo import _SEGNAPOSTO, Catalogo
from common.macro.sintassi import Istruzione, Procedura, analizza, blocchi
from common.models import Ruolo

NOMI_RUOLI = {
    Ruolo.REDATTORE: "Redattore di atti", Ruolo.CONTROLLORE: "Controllore", Ruolo.GESTORE_MODELLI: "Gestore dei modelli",
    Ruolo.TRASPARENZA: "Trasparenza", Ruolo.ANTICORRUZIONE_RPCT: "Responsabile anticorruzione (RPCT)",
    Ruolo.ANTICORRUZIONE_REFERENTE: "Referente anticorruzione", Ruolo.PERFORMANCE_RESPONSABILE: "Responsabile della performance",
    Ruolo.PERFORMANCE_APPROVATORE: "Approvatore della performance", Ruolo.PERFORMANCE_AMMINISTRATORE: "Amministratore della performance",
}  # fmt: skip

# rotte che controllano nel corpo un ruolo che i decoratori non dicono
_NEL_CORPO = {"contratti.importa_tipi_ruolo": (Ruolo.ADMIN,)}
# per avere un `request` finto: quella vera, chiudendo il contesto, aspetterebbe il ciclo asincrono in cui siamo già
_VUOTA = Flask("aura_macro_permessi")


@dataclass(frozen=True)
class Controllo:
    """Un decoratore di accesso: basta uno dei [ruoli], oppure il [livello] su una delle voci."""

    ruoli: tuple[str, ...] = ()
    modulo: str | None = None  # deve essere acceso per l'ente
    voce: str | tuple[str, ...] = ()
    livello: str = ""
    scheda: Callable[[dict[str, Any]], Any] | None = None


def controlli(vista: Any, metodo: str) -> tuple[Controllo, ...]:
    """I controlli dei decoratori della vista: vanno superati tutti."""
    uscita: list[Controllo] = []
    viste: set[int] = set()

    def guarda(f: Any, livello: int = 0) -> None:
        if id(f) in viste or livello > 12 or not hasattr(f, "__code__"):
            return
        viste.add(id(f))
        celle = {}
        for n, c in zip(f.__code__.co_freevars, f.__closure__ or (), strict=True):
            try:
                celle[n] = c.cell_contents
            except ValueError:
                pass
        if "voce" in celle and "livello" in celle:
            if richiesto := celle["livello"] or (None if metodo == "GET" else G.USA):
                uscita.append(Controllo(voce=celle["voce"], livello=richiesto, scheda=celle.get("scheda")))
        elif isinstance(celle.get("ruoli"), tuple) and (celle["ruoli"] or celle.get("modulo")):
            uscita.append(Controllo(ruoli=celle["ruoli"], modulo=celle.get("modulo")))
        for v in (*celle.values(), getattr(f, "__wrapped__", None)):
            if inspect.isfunction(v):
                guarda(v, livello + 1)

    guarda(vista)
    return tuple(uscita)


@lru_cache(maxsize=4000)
def _voci(app: Any, nome: str, percorso: str, metodo: str, fissi: tuple[tuple[str, str], ...]) -> tuple[Controllo, ...]:
    """I controlli dell'operazione con le voci già scelte per i valori fissi del percorso (`tabella: "sedi"`)."""
    indirizzo = _SEGNAPOSTO.sub(lambda m: dict(fissi).get(m["nome"], "0"), percorso)

    def risolvi() -> tuple[Controllo, ...]:
        uscita = []
        with _VUOTA.test_request_context(indirizzo, method=metodo):  # alcune schede si ricavano dall'indirizzo
            if nome in _NEL_CORPO:
                uscita.append(Controllo(ruoli=_NEL_CORPO[nome]))
            for c in controlli(app.view_functions[nome], metodo):
                if c.voce:
                    try:
                        c = Controllo(voce=_chiavi(c.voce, c.scheda, dict(fissi)), livello=c.livello)
                    except Exception:  # noqa: BLE001, S112 - la scheda dipende da un valore che si saprà solo eseguendo
                        continue
                uscita.append(c)
        return tuple(uscita)

    return contextvars.Context().run(risolvi)


@lru_cache(maxsize=2000)
def _operazioni(sorgente: str, catalogo: Catalogo) -> tuple[tuple[str, tuple[tuple[str, str], ...]], ...]:
    """(operazione, valori fissi del percorso) delle istruzioni fuori da `prova`."""
    uscita: dict[tuple[str, tuple[tuple[str, str], ...]], None] = {}
    viste: set[str] = set()

    def procedura(p: Procedura) -> None:
        if p.codice not in viste:
            viste.add(p.codice)
            scendi(p.corpo)

    def scendi(elenco: list[Istruzione]) -> None:
        for i in elenco:
            if i.tipo in ("esegui", "attendi") and (op := catalogo.get(i.a["operazione"])) is not None:
                e = i.a.get("percorso")
                fissi = [(k[1], str(v[1])) for k, v in e[1] if k[0] == "lit" and v[0] == "lit"] if e and e[0] == "ogg" else []
                uscita[(op.nome, tuple(sorted(fissi)))] = None
            elif i.tipo == "chiama" and (x := P.predefinite().get(i.a["procedura"])) is not None:
                procedura(x.procedura)
            elif i.tipo != "prova":
                for b in blocchi(i):
                    scendi(b)

    procedura(analizza(sorgente)[0])
    return tuple(uscita)


def che_cosa_manca(app: Any, catalogo: Catalogo, sorgente: str, voci: dict[str, str], ruoli: Collection[str],
                   modulo_attivo: Callable[[str], bool]) -> str | None:  # fmt: skip
    """Che cosa manca all'utente per eseguire la procedura, detto all'utente; None se ha tutto."""
    admin = Ruolo.ADMIN in ruoli
    for nome, fissi in _operazioni(sorgente, catalogo):
        op = catalogo.get(nome)
        for c in _voci(app, nome, op.percorso, op.metodo, fissi):
            if c.modulo and not modulo_attivo(c.modulo):
                return "Usa una parte di AURA che per questo ente è spenta"
            if admin:
                continue
            if c.ruoli and not set(c.ruoli) & set(ruoli):
                noti = [NOMI_RUOLI[r] for r in c.ruoli if r in NOMI_RUOLI]
                return f"La può avviare solo chi ha il ruolo {' o '.join(noti)}" if noti else "La può avviare solo l'amministratore"
            if c.voce and not any(G.basta(voci.get(v), c.livello) for v in c.voce):
                livello = "Usa" if c.livello == G.USA else "Mostra"
                return f"Serve il permesso «{livello}» su {' o '.join(P.nome_pagina(v) for v in c.voce[:3])}"
    return None
