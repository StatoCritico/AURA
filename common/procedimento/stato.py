"""Stato delle fasi e sequenza delle attività di un contratto. Modulo puro: riceve i dati già letti."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from common.fasi_contratti import FASI_V06, cartella_fuori_elenco, fase_da_cartella, gruppo
from common.procedimento import regole as R

FATTA, SALTATA, DA_FARE, NON_NECESSARIA, SECONDO_CASI = "FATTA", "SALTATA", "DA_FARE", "NON_NECESSARIA", "SECONDO_CASI"
# fasi che non dicono a che punto è il procedimento: un documento qui non rende «saltate» quelle prima
_FUORI_SEQUENZA = frozenset({"00", "02", "09", "25", "26", "44", "98", "99"})


@dataclass
class Fase:
    codice: str
    cartella: str
    nome: str
    contenuto: str = ""
    regola: R.Regola = field(default_factory=lambda: R.Regola(R.SECONDO_CASI, ""))
    cartella_creata: bool = False
    documenti: int = 0
    atti: int = 0  # atti di AURA collocati nella fase
    corrispondenza: int = 0
    necessaria: bool | None = None  # scelta dell'utente
    completata: bool | None = None
    motivo: str | None = None
    stato: str = SECONDO_CASI

    @property
    def esito(self) -> str:
        """Necessità dopo la scelta dell'utente."""
        if self.necessaria is None:
            return self.regola.esito
        return R.NECESSARIA if self.necessaria else R.NON_NECESSARIA

    def come_dict(self) -> dict[str, Any]:
        return {"codice": self.codice, "cartella": self.cartella, "nome": self.nome, "contenuto": self.contenuto, "gruppo": gruppo(self.codice),
                "stato": self.stato, "necessita": self.esito, "regola": self.regola.come_dict(), "scelta_utente": self.necessaria is not None or self.completata is not None,
                "necessaria_scelta": self.necessaria, "completata_scelta": self.completata, "motivo_scelta": self.motivo,
                "cartella_creata": self.cartella_creata, "documenti": self.documenti, "atti": self.atti, "corrispondenza": self.corrispondenza}  # fmt: skip


def cartelle_sul_disco(cartella: Path | None) -> tuple[set[str], list[str]]:
    """(codici delle fasi con la cartella, cartelle con un nome che non è una fase v06). Legge il disco."""
    if cartella is None or not cartella.is_dir():
        return set(), []
    trovate, estranee = set(), []
    for x in sorted(cartella.iterdir()):
        if x.is_dir() and not x.is_symlink():
            if c := fase_da_cartella(x.name):
                trovate.add(c)
            elif cartella_fuori_elenco(x.name):
                estranee.append(x.name)
    return trovate, estranee


def costruisci(a: R.Affidamento, *, elenco: Iterable[tuple[str, str, str, str]] | None = None, cartelle: set[str] = frozenset(),
               documenti: Mapping[str, int] = {}, atti: Mapping[str, int] = {}, corrispondenza: Mapping[str, int] = {},
               scelte: Mapping[str, Any] = {}, certificato: R.Certificato | None = None) -> list[Fase]:  # fmt: skip
    """Le fasi con flag e stato. [elenco]: (codice, cartella, nome, contenuto), le fasi dell'ente (predefinite: v06); [scelte]:
    codice -> oggetto con necessaria, completata, motivo."""
    fasi = []
    for codice, nome_cartella, nome, contenuto in sorted(elenco or [(f.codice, f.cartella, f.nome, f.descrizione) for f in FASI_V06]):
        f = Fase(codice, nome_cartella, nome, contenuto, R.fase(codice, a), codice in cartelle, documenti.get(codice, 0), atti.get(codice, 0),
                 corrispondenza.get(codice, 0))  # fmt: skip
        if (s := scelte.get(codice)) is not None:
            f.necessaria, f.completata, f.motivo = s.necessaria, s.completata, s.motivo
        fasi.append(f)
    _un_solo_certificato(fasi, certificato)
    ultima = max((f.codice for f in fasi if f.documenti and f.codice not in _FUORI_SEQUENZA), default="")
    for f in fasi:
        f.stato = _stato(f, ultima)
    return fasi


def _un_solo_certificato(fasi: list[Fase], c: R.Certificato | None) -> None:
    """CRE e collaudo sono alternativi: vale quello scelto dall'ente o già in cartella."""
    per_codice = {f.codice: f for f in fasi}
    cre, coll = per_codice.get("91"), per_codice.get("95")
    if cre is None or coll is None:
        return
    scelto = c.fase if c is not None else None
    if bool(cre.documenti) != bool(coll.documenti):
        scelto = "91" if cre.documenti else "95"
    for f, altra in ((cre, coll), (coll, cre)):
        if scelto == altra.codice:
            nome = "il certificato di regolare esecuzione" if altra is cre else "il collaudo o la verifica di conformità"
            f.regola = R.Regola(R.NON_NECESSARIA, f"C'è o è stato scelto {nome}", f.regola.riferimento)
        elif scelto == f.codice and f.regola.esito != R.NECESSARIA:
            f.regola = R.Regola(R.NECESSARIA, c.motivo if c is not None and c.fase == scelto else "È il certificato presente in cartella",
                                c.riferimento if c is not None else f.regola.riferimento)  # fmt: skip


def _stato(f: Fase, ultima: str) -> str:
    if f.codice in ("02", "99"):  # raccolte di materiale: non sono un passo del procedimento
        return NON_NECESSARIA
    if f.completata:
        return FATTA
    if f.completata is None and f.documenti:
        return FATTA
    if f.esito == R.NON_NECESSARIA:
        return NON_NECESSARIA
    if f.esito == R.NECESSARIA:
        return SALTATA if f.codice < ultima and f.completata is None else DA_FARE
    return SECONDO_CASI


def riepilogo(fasi: list[Fase]) -> dict[str, int]:
    n = {s: 0 for s in (FATTA, SALTATA, DA_FARE, NON_NECESSARIA, SECONDO_CASI)}
    for f in fasi:
        n[f.stato] += 1
    necessarie = [f for f in fasi if f.esito == R.NECESSARIA]
    return {**{k.lower(): v for k, v in n.items()}, "necessarie": len(necessarie), "necessarie_fatte": sum(f.stato == FATTA for f in necessarie)}


# --------------------------------------------------------------------------- sequenza delle attività

ATTO, LETTERA, DOCUMENTO, DATO = "atto", "corrispondenza", "documento", "dato"


def attivita(eventi: list[dict[str, Any]], lettere: list[dict[str, Any]], file_lettere: Mapping[str, int]) -> list[dict[str, Any]]:
    """Un solo elenco in ordine di data. [eventi]: quelli della cronologia (common/contratti/cronologia.costruisci); [lettere]: righe
    di common/corrispondenza/elenco; [file_lettere]: percorso nella cartella del contratto -> id della lettera, per non
    ripetere come documento un file che è già una lettera."""
    righe = []
    for e in eventi:
        if e.get("indicativa"):
            continue
        fonti = e["fonti"]
        file = [f["percorso"] for f in fonti if f["tipo"] == "file" and f.get("percorso")]
        if file and len(file) == len(fonti) and all(x in file_lettere for x in file):
            continue
        tipo = ATTO if any(f["tipo"] == "atto" for f in fonti) else DOCUMENTO if file else DATO
        righe.append({"tipo": tipo, "data": e["dal"], "data_testo": e["data_testo"], "certa": e["affidabilita"] != "bassa", "titolo": e["descrizione"],
                      "etichetta": e["tipo_etichetta"], "fase": e.get("fase"), "file": file[0] if file else None,
                      "bozza_id": next((f.get("riga_id") for f in fonti if f["tipo"] == "atto"), None), "lettera": None, "verso": None})  # fmt: skip
    for r in lettere:
        fasi = {(d["fase"] or "")[:2] for d in r["documenti"]} - {""}
        titolo = r["oggetto"] or (r["documenti"][0]["nome"] if r["documenti"] else "Corrispondenza senza oggetto")
        righe.append({"tipo": LETTERA, "data": r["data"], "data_testo": r["data_testo"], "certa": r["fonte_data"] != "file", "titolo": titolo,
                      "etichetta": {"E": "Ricevuta", "U": "Inviata", "I": "Interna"}.get(r["verso"], "Verso da verificare"),
                      "fase": min(fasi) if fasi else None, "file": None, "bozza_id": None, "lettera": r, "verso": r["verso"]})  # fmt: skip
    return sorted(righe, key=lambda x: (x["data"] is None, x["data"] or "", x["fase"] or "", x["titolo"]))
