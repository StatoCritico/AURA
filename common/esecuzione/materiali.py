"""Procedimento → Esecuzione → Materiali e CAM: regole del registro di accettazione e dei criteri ambientali minimi. Modulo puro.

Le edizioni dei CAM stanno in dati/cam_edilizia.yaml: titoli e indicazioni sono scritti da AURA, il testo che vale è quello del decreto."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from common.esecuzione import documentazione as DOC

IN_ESAME, ACCETTATO, PRESCRIZIONI, RIFIUTATO = "in_esame", "accettato", "accettato_prescrizioni", "rifiutato"
ESITI = {IN_ESAME: "In esame", ACCETTATO: "Accettato", PRESCRIZIONI: "Accettato con prescrizioni", RIFIUTATO: "Rifiutato"}
ACCETTATI = (ACCETTATO, PRESCRIZIONI)

DOCUMENTI = {
    "scheda_tecnica": "Scheda tecnica", "dop": "DoP e marcatura CE", "certificato": "Certificato o rapporto di prova", "campionatura": "Campionatura",
    "reazione_fuoco": "Reazione o resistenza al fuoco", "cam": "Prova per i CAM", "altro": "Altro documento",
}  # fmt: skip
RICHIESTI = ("scheda_tecnica", "dop")  # proposti per ogni materiale nuovo: l'utente li cambia

RIFERIMENTO = "D.Lgs. 36/2023, allegato II.14 (accettazione dei materiali da parte del direttore dei lavori); regolamento UE sui prodotti da costruzione"


def errore_decisione(esito: str, motivo: str | None, deciso_da: str | None, deciso_il: date | None, richiesta: date | None, oggi: date) -> str | None:
    """Perché la decisione non si può scrivere così; None se va bene."""
    if esito == IN_ESAME:
        return None
    if not (deciso_da or "").strip() or deciso_il is None:
        return "Scrivi chi ha deciso e in che data"
    if deciso_il > oggi:
        return "La data della decisione è nel futuro"
    if richiesta is not None and deciso_il < richiesta:
        return "La decisione è prima della richiesta dell'impresa"
    if esito == RIFIUTATO and not (motivo or "").strip():
        return "Scrivi il motivo del rifiuto"
    if esito == PRESCRIZIONI and not (motivo or "").strip():
        return "Scrivi le prescrizioni"
    return None


def giorno_di_controllo(posa_il: date | None, oggi: date) -> date:
    """I certificati devono valere quando il materiale si posa: dopo la posa una scadenza non conta più."""
    return posa_il if posa_il is not None and posa_il <= oggi else oggi


def valuta(m: Any, documenti: Iterable[Any], oggi: date) -> dict[str, Any]:
    """Documenti e avvisi di un materiale (`m`: oggetto con esito, posa_il, deciso_il, documenti_richiesti)."""
    if m.esito == RIFIUTATO:
        avvisi = ["Materiale rifiutato ma con una data di posa: controllare"] if m.posa_il and m.posa_il <= oggi else []
        righe = DOC.controlla((), documenti, DOCUMENTI, date.min)  # i documenti restano, le scadenze non contano più
        return {"documenti": righe, "mancano": [], "avvisi": avvisi, "completo": not avvisi}
    giorno = giorno_di_controllo(m.posa_il, oggi)
    righe = DOC.controlla(m.documenti_richiesti or (), documenti, DOCUMENTI, giorno, preavviso=0 if giorno != oggi or m.posa_il == oggi else DOC.PREAVVISO)
    mancano = [f"{r['nome']}: manca" for r in righe if r["stato"] == DOC.MANCA]
    scaduti = [r for r in righe if r["stato"] == DOC.SCADUTO]
    posato = m.posa_il is not None and m.posa_il <= oggi
    mancano += [f"{r['nome']}: {'era scaduto alla posa' if posato else 'scaduto'} (il {r['scadenza']:%d/%m/%Y})" for r in scaduti]
    avvisi = [f"{r['nome']}: registrato senza file" for r in righe if r["stato"] == DOC.SENZA_FILE]
    if m.posa_il is not None and m.posa_il > oggi:
        avvisi += [f"{r['nome']}: scade il {r['scadenza']:%d/%m/%Y}, prima della posa prevista" for r in righe
                   if r["scadenza"] and r["stato"] != DOC.SCADUTO and r["scadenza"] < m.posa_il]  # fmt: skip
    if m.esito == IN_ESAME:
        mancano.append("Decisione sull'accettazione")
    if posato and m.esito == IN_ESAME:
        avvisi.insert(0, "Posato senza accettazione")
    if posato and m.esito in ACCETTATI and m.deciso_il and m.deciso_il > m.posa_il:
        avvisi.insert(0, "Accettato dopo la posa")
    return {"documenti": righe, "mancano": mancano, "avvisi": avvisi, "completo": not mancano and not avvisi}


# --------------------------------------------------------------------------- criteri ambientali minimi

ARCHIVIO = Path(__file__).parent / "dati" / "cam_edilizia.yaml"
COMPETENZE = {"progettista": "Progettista", "impresa": "Impresa", "stazione_appaltante": "Stazione appaltante"}
CAMPI = ("codice", "titolo", "verifica", "prova", "compete", "gruppo")


class ArchivioNonValido(ValueError):
    pass


@lru_cache(maxsize=2)
def _archivio(percorso: Path = ARCHIVIO) -> dict[str, dict[str, Any]]:
    dati = yaml.safe_load(percorso.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for e in dati["edizioni"]:
        codici: set[str] = set()
        for c in e["criteri"]:
            if any(not c.get(k) for k in CAMPI) or c["compete"] not in COMPETENZE or c["gruppo"] not in e["gruppi"] or c["codice"] in codici:
                raise ArchivioNonValido(f"CAM {e['codice']}, criterio {c.get('codice')}: campi mancanti, doppi o non previsti")
            codici.add(c["codice"])
            c["premiante"], c["da_verificare"] = bool(c.get("premiante")), bool(c.get("da_verificare", e.get("da_verificare")))
            c["riferimento"] = f"{e['titolo']}, criterio {c['codice']}"
        if e["codice"] in out:
            raise ArchivioNonValido(f"Edizione doppia: {e['codice']}")
        out[e["codice"]] = e
    return out


def edizioni() -> list[dict[str, Any]]:
    """Le edizioni, dalla più recente, senza i criteri. `da_confrontare`: quanti non sono stati letti nel decreto."""
    return sorted(({k: v for k, v in e.items() if k not in ("criteri", "gruppi")} | {"numero_criteri": len(e["criteri"]), "da_confrontare": sum(c["da_verificare"] for c in e["criteri"])} for e in _archivio().values()),
                  key=lambda e: e["dal"], reverse=True)  # fmt: skip


def edizione(codice: str | None) -> dict[str, Any] | None:
    return _archivio().get(codice or "")


def proposta(avvio: date | None) -> tuple[str | None, str]:
    """(edizione, spiegazione) in vigore all'avvio della procedura: una proposta, la scelta è dell'utente (c'è un regime transitorio)."""
    if avvio is None:
        return None, "Manca la data di avvio della procedura: scegli l'edizione scritta nel capitolato"
    for e in _archivio().values():
        if e["dal"] <= avvio and (e.get("al") is None or avvio <= e["al"]):
            return e["codice"], f"In vigore il {avvio:%d/%m/%Y}, avvio della procedura. Conferma guardando il capitolato: {e['transitorio']}"
    return None, f"Il {avvio:%d/%m/%Y} valeva un'edizione che AURA non ha in archivio: controlla il capitolato"


def errore_verifica(applicabile: bool | None, motivo: str | None, verificato: bool, prova: str | None, documento_id: str | None) -> str | None:
    if applicabile is False and not (motivo or "").strip():
        return "Scrivi perché il criterio non si applica"
    if verificato and applicabile is not True:
        return "Prima indica che il criterio si applica"
    if verificato and not (prova or "").strip() and not documento_id:
        return "Per segnarlo verificato collega un documento o scrivi dove si trova la prova"
    return None


def tabella(e: Mapping[str, Any], risposte: Mapping[str, Any], documenti: Mapping[str, Any] = {}) -> list[dict[str, Any]]:
    """I criteri dell'edizione con ciò che l'ufficio ha scritto. Un criterio premiante conta solo se è segnato applicabile (offerto in gara)."""
    righe = []
    for c in e["criteri"]:
        r = risposte.get(c["codice"])
        applicabile, documento = (r.applicabile if r else None), documenti.get(r.prova_documento_id) if r and r.prova_documento_id else None
        prova = bool(r and (documento is not None or (r.prova or "").strip()))
        fatto = bool(r and ((applicabile is False and (r.motivo or "").strip()) or (applicabile and r.verificato and prova)))
        conta = not c["premiante"] or applicabile is True
        if not conta:
            stato = "Solo se offerto in gara" if applicabile is None else "Non applicabile"
        elif applicabile is None:
            stato = "Da decidere"
        elif applicabile is False:
            stato = "Non applicabile"
        elif r.verificato and prova:
            stato = "Verificato"
        elif r.verificato:
            stato = "Verificato, ma la prova non c'è più"
        else:
            stato = "Da verificare"
        righe.append({k: c[k] for k in (*CAMPI, "premiante", "da_verificare", "riferimento")} | {
            "nota": c.get("nota"), "gruppo_nome": e["gruppi"][c["gruppo"]], "compete_nome": COMPETENZE[c["compete"]], "applicabile": applicabile, "motivo": r.motivo if r else None,
            "verificato": bool(r and r.verificato), "verificato_il": r.verificato_il if r else None, "verificato_da": r.verificato_da if r else None,
            "prova_testo": r.prova if r else None, "prova_documento_id": r.prova_documento_id if documento is not None else None,
            "prova_documento": documento.nome if documento is not None else None, "versione": r.versione if r else 0, "stato": stato, "conta": conta, "fatto": fatto and conta})  # fmt: skip
    return righe


def avanzamento(righe: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """La percentuale arriva a 100 solo quando ogni criterio che conta è a posto (si arrotonda per difetto)."""
    righe = list(righe)
    contano = [r for r in righe if r["conta"]]
    fatti = sum(1 for r in contano if r["fatto"])
    return {"totale": len(contano), "fatti": fatti, "da_decidere": sum(1 for r in contano if r["applicabile"] is None),
            "applicabili": sum(1 for r in contano if r["applicabile"]), "verificati": sum(1 for r in contano if r["fatto"] and r["applicabile"]),
            "non_applicabili": sum(1 for r in contano if r["applicabile"] is False), "percentuale": fatti * 100 // len(contano) if contano else 0}  # fmt: skip
