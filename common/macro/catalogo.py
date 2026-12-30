"""Il catalogo delle operazioni: le rotte dell'API che una macro può chiamare. Lo costruisce api/src/macro_catalogo.py; la copia in
`dati/operazioni.json` serve al controllo dei file `.aura` senza avviare l'API (un test verifica che sia aggiornata)."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from common.macro.nomi import NOMI, SE_SCRIVE

FILE = Path(__file__).parent / "dati" / "operazioni.json"
_SEGNAPOSTO = re.compile(r"<(?:(?P<tipo>[a-z]+)(?:\((?P<valori>[^)]*)\))?:)?(?P<nome>[a-z_A-Z0-9]+)>")

# le rotte uguali per tutte le tabelle, dette all'utente
_GENERICHE = {"patrimonio.elenco": "Legge le righe di", "patrimonio.voci": "Legge l'elenco di", "patrimonio.scheda": "Legge una scheda di",
              "patrimonio.crea": "Crea una riga in", "patrimonio.modifica": "Modifica una riga di", "patrimonio.elimina": "Elimina una riga di",
              "patrimonio.blocco": "Modifica più righe di", "patrimonio.importa": "Confronta il foglio con la tabella", "patrimonio.esporta": "Esporta la tabella",
              "contratti.nuova_voce": "Aggiunge una voce a", "contratti.modifica_voce": "Modifica una voce di",
              "contratti.elimina_voce": "Elimina una voce di", "contratti.elenco_tabella": "Legge la tabella"}  # fmt: skip
_VERBI = {x: x.capitalize() for x in ("crea", "modifica", "aggiorna", "elimina", "salva", "importa", "esporta", "carica", "scarica", "aggiungi", "togli",
                                     "calcola", "controlla", "collega", "archivia", "leggi", "cerca", "prepara", "invia", "scrivi", "scegli")}  # fmt: skip
_VERBI |= {"nuovo": "Crea", "nuova": "Crea", "aggiungi": "Aggiunge", "togli": "Toglie", "leggi": "Legge", "invia": "Invia", "scrivi": "Scrive",
           "scegli": "Sceglie", "elenco": "Legge l'elenco:"}  # fmt: skip


@dataclass
class Campo:
    nome: str
    obbligatorio: bool = False
    tipo: str = ""  # testo, numero, intero, data, si_no, elenco, oggetto, file… (per chi scrive la macro)
    valori: list[Any] | None = None  # se è una scelta


@dataclass
class Operazione:
    nome: str  # endpoint: patrimonio.crea
    metodo: str
    percorso: str  # /api/v1/patrimonio/<any(...):tabella>
    descrizione: str = ""
    classe: str = "libera"
    voci: list[str] = field(default_factory=list)  # «voce:livello» che la rotta controlla (basta una)
    parametri: list[Campo] = field(default_factory=list)
    corpo: list[Campo] = field(default_factory=list)
    modulo: list[Campo] = field(default_factory=list)
    file: list[Campo] = field(default_factory=list)
    aperti: list[str] = field(default_factory=list)  # gruppi di campi di cui l'analisi non conosce tutti i nomi
    altri: list[str] = field(default_factory=list)  # altri percorsi della stessa operazione

    def segnaposto(self, percorso: str | None = None) -> dict[str, tuple[str, list[str] | None]]:
        """nome -> (tipo, valori ammessi) dei <segnaposto> del percorso."""
        return {m["nome"]: (m["tipo"] or "string", m["valori"].split(",") if m["valori"] else None)
                for m in _SEGNAPOSTO.finditer(percorso or self.percorso)}  # fmt: skip

    def percorso_per(self, nomi: set[str]) -> str | None:
        """Il percorso con esattamente questi segnaposto."""
        return next((p for p in (self.percorso, *self.altri) if set(self.segnaposto(p)) == nomi), None)

    def leggibile(self, tabella: Any = None, scrive: bool = False) -> str:
        """Che cosa fa, in poche parole: la prima frase della descrizione o il metodo con il percorso. [tabella]: quella scelta, se ce n'è una;
        [scrive]: la richiesta porta `conferma` o un campo delicato, quindi non è l'anteprima."""
        if scrive and self.nome in SE_SCRIVE:
            return SE_SCRIVE[self.nome] + (f" («{tabella.replace('_', ' ')}»)" if isinstance(tabella, str) and tabella else "")
        if self.nome in _GENERICHE and isinstance(tabella, str) and tabella:
            return f"{_GENERICHE[self.nome]} «{tabella.replace('_', ' ')}»"
        if self.nome in NOMI:
            return NOMI[self.nome]
        # senza una frase scritta apposta la descrizione della rotta può trarre in inganno chi deve confermare: meglio il nome
        prima = "" if self.classe == "conferma" else re.split(r"(?<=[a-zàèéìòù)»\"])[.:;](?:\s|$)", self.descrizione, maxsplit=1)[0].strip()
        if 0 < len(prima) <= 140 and not prima.startswith(("?", "{")):
            return prima.rstrip(".")
        parole = self.nome.rsplit(".", 1)[-1].split("_")
        if len(parole) > 1 and (verbo := _VERBI.get(parole[0])):  # crea_struttura: «Crea struttura»
            return f"{verbo} {' '.join(parole[1:])}"
        verbo = {"GET": "Legge", "POST": "Esegue", "PUT": "Scrive", "PATCH": "Modifica", "DELETE": "Elimina"}[self.metodo]
        pezzi = [m["nome"] if (m := _SEGNAPOSTO.fullmatch(p)) else p for p in self.percorso.removeprefix("/api/v1/").split("/")]
        return f"{verbo} {' › '.join(p.replace('-', ' ').replace('_', ' ') for p in pezzi)}"


class Catalogo:
    def __init__(self, operazioni: list[Operazione], tabelle: dict[str, list[dict[str, Any]]] | None = None):
        self.operazioni = {o.nome: o for o in operazioni}
        self.tabelle = tabelle or {}  # tabella di /patrimonio/<tabella> -> colonne (campo, etichetta, tipo, obbligatoria, sola_lettura…)

    def __contains__(self, nome: str) -> bool:
        return nome in self.operazioni

    def get(self, nome: str) -> Operazione | None:
        return self.operazioni.get(nome)

    def a_dati(self) -> dict[str, Any]:
        return {"operazioni": [_compatta(asdict(o)) for o in self.operazioni.values()], "tabelle": self.tabelle}

    @classmethod
    def da_dati(cls, dati: dict[str, Any]) -> Catalogo:
        operazioni = []
        for o in dati["operazioni"]:
            o = dict(o)
            for gruppo in ("parametri", "corpo", "modulo", "file"):
                o[gruppo] = [Campo(**c) for c in o.get(gruppo, [])]
            operazioni.append(Operazione(**o))
        return cls(operazioni, dati.get("tabelle"))


def _compatta(v: Any) -> Any:
    """Senza i campi vuoti: il file resta leggibile e le differenze in git sono di una riga per operazione."""
    if isinstance(v, dict):
        return {k: _compatta(x) for k, x in v.items() if x not in (None, "", [], False)}
    return [_compatta(x) for x in v] if isinstance(v, list) else v


@lru_cache(maxsize=1)
def dal_file() -> Catalogo:
    return Catalogo.da_dati(json.loads(FILE.read_text(encoding="utf-8")))
