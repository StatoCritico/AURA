"""Energia – importazione delle forniture dai fogli dell'ufficio (common/energia/importa.py).

- [IMPORTATORI]: anagrafica dei contatori dal foglio dei consumi (POD, PDR, acqua, teleriscaldamento), dai moduli di adesione compilati
  e dagli elenchi delle agevolazioni IVA e accise.
- [leggi_consumi]: consumi per anno e mese dallo stesso foglio. Le fatture si sommano come fanno le formule del foglio:
  righe «consumo» (codice …-1-mese) per i kWh, tutte le righe per il costo.

Una cella con un errore di Excel (#N/D nel foglio dell'acqua, anno non ancora disponibile) è un dato mancante, non un
numero: leggi_fogli la dà vuota per i .xls, come testo «#N/A» per i .xlsx.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from common.energia.importa import (
    Fogli,
    Importatore,
    RigaImportata,
    codice_testo,
    intestazioni,
    pdr,
    pod,
)
from common.energia.moduli_adesione import chiave_punto, norma, riconosci

ELETTRICITA, GAS, ACQUA = "Energia elettrica", "Gas", "Acqua"  # vettori di energia_contatori
TLR, TAF, VAPORE = "Teleriscaldamento", "Teleraffrescamento", "Vapore"
_VETTORI = (ELETTRICITA, GAS, ACQUA, TLR, TAF, VAPORE)
TOPONIMI = ("via", "viale", "v.le", "vicolo", "piazza", "piazzale", "p.zza", "p.le", "corso", "c.so", "largo", "strada",
            "contrada", "localita'", "località", "borgo", "circonvallazione", "lungomare", "salita", "traversa")  # fmt: skip
_ESTESI = {"v.le": "Viale", "p.zza": "Piazza", "p.le": "Piazzale", "c.so": "Corso", "localita'": "Località"}


def _cella(r: list[Any], col: dict[str, int], nome: str) -> Any:
    j = col.get(nome)
    v = r[j] if j is not None and j < len(r) else None
    return None if isinstance(v, str) and (not v.strip() or v.startswith("#")) else v


def _numero(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def _taglia(v: Any, n: int) -> str | None:
    t = codice_testo(v)
    return re.sub(r"\s+", " ", t)[:n] if t else None


def separa_indirizzo(testo: Any) -> dict[str, str | None]:
    """«Viale Rossi, 12/A» → toponimo, indirizzo, civico. Quello che non si riconosce resta nell'indirizzo."""
    t = re.sub(r"\s+", " ", str(testo or "")).strip(" ,-")
    if not t:
        return {}
    civico = None
    if m := re.fullmatch(r"(.+?)(?:\s*,\s*|\s+n\.?\s*|\s+)(\d+(?:\s?/\s?\w+|[a-zA-Z])?|snc|s\.n\.c\.?)", t, re.IGNORECASE):
        t, civico = m[1].strip(" ,"), m[2]
    primo, _, resto = t.partition(" ")
    if primo.lower() in TOPONIMI and resto:
        return {"toponimo": _ESTESI.get(primo.lower(), primo.capitalize()), "indirizzo": resto[:200], "civico": civico}
    return {"toponimo": None, "indirizzo": t[:200], "civico": civico}


def _riga(vettore: str, codice: str, valori: dict[str, Any], origine: str, avvisi: list[str] | None = None) -> RigaImportata:
    valori = {k: v for k, v in valori.items() if v is not None}
    return RigaImportata("energia_contatori", {"vettore": vettore, "codice": codice, **valori}, ("vettore", "codice"), origine,
                         avvisi or [])  # fmt: skip


def _senza_ripetuti(righe: list[RigaImportata]) -> list[RigaImportata]:
    """Un punto ripetuto nello stesso file è un errore del file (ufficio, 23/12/2026): resta la prima riga."""
    visti: dict[tuple[str, str], RigaImportata] = {}
    uscita = []
    for r in righe:
        k = (r.valori["vettore"], chiave_punto(r.valori["codice"]))
        if k[1] and k in visti:
            visti[k].avvisi.append(_ripetuto(visti[k], r))
        else:
            visti[k] = r
            uscita.append(r)  # le righe senza un codice valido si segnalano tutte
    return uscita


def _ripetuto(prima: RigaImportata, altra: RigaImportata) -> str:
    nome = {ELETTRICITA: "POD", GAS: "PDR", ACQUA: "contratto"}.get(prima.valori["vettore"], "punto")
    diversi = sorted(k for k, v in altra.valori.items() if k in prima.valori and prima.valori[k] != v)
    return (f"Errore nel file: {nome} {prima.valori['codice']} ripetuto in {altra.origine}. Tenuta la prima riga, l'altra ignorata"
            + (f"; hanno valori diversi in: {', '.join(diversi)}" if diversi else ""))  # fmt: skip


# ------------------------------------------------------------- foglio dei consumi: anagrafica

_POD = {"pod", "indirizzo forn", "comune fornitura", "sede"}
_PDR = {"pdr", "indirizzo fornitura", "comune", "remi", "sede"}
_H2O = {"contratto", "cod", "impianto", "numero di serie", "descrizione categoria tariffa"}
_ACQUA = {"cod", "contratto", "servizio", "matricola contatore", "descrizione categoria tariffa"}
_TLR = {"fattura", "tipo", "mese", "ann", "consumi", "€ parziale"}
RIF_TLR = "Teleriscaldamento (foglio TLR)"  # il foglio non dice la sede: si abbina una volta nella finestra di importazione
_PUNTI_TLR = {"C": (TLR, "TLR-CALDO", "Teleriscaldamento (caldo)"), "F": (TAF, "TLR-FREDDO", "Teleraffrescamento (freddo)"),
              "V": (VAPORE, "TLR-VAPORE", "Vapore")}  # fmt: skip


def _riconosce_consumi(fogli: Fogli) -> bool:
    return any(intestazioni(r, s, 3) for r in fogli.values() for s in (_POD, _PDR, _H2O, _ACQUA, _TLR))


def _leggi_consumi_anagrafica(fogli: Fogli) -> list[RigaImportata]:
    uscita: list[RigaImportata] = []
    acqua: dict[str, RigaImportata] = {}
    for nome, righe in fogli.items():
        for attese, leggi in ((_POD, _pod), (_PDR, _pdr), (_ACQUA, _acqua), (_H2O, _h2o)):
            if not (t := intestazioni(righe, attese, 3)):
                continue
            i, col = t
            for n, r in enumerate(righe[i + 1:], start=i + 2):
                x = leggi(r, col, f"{nome} riga {n}")
                if x is None:
                    continue
                if x.valori["vettore"] != ACQUA:
                    uscita.append(x)
                elif (gia := acqua.get(x.valori["codice"])) is None:
                    acqua[x.valori["codice"]] = x
                elif gia.origine.split(" riga")[0] == nome:
                    gia.avvisi.append(_ripetuto(gia, x))
                else:  # lo stesso contratto nei due fogli dell'acqua: il più ricco (con i consumi) prevale
                    pieno, altro = (x, gia) if leggi is _acqua else (gia, x)
                    acqua[x.valori["codice"]] = RigaImportata(pieno.tabella, {**altro.valori, **pieno.valori}, pieno.chiave,
                                                              pieno.origine, gia.avvisi + x.avvisi)  # fmt: skip
            break
    uscita = _senza_ripetuti(uscita)
    return uscita + _solo_consumi(fogli, {(r.valori["vettore"], r.valori["codice"]) for r in uscita}) + list(acqua.values()) + _punti_tlr(fogli)


def _punti_tlr(fogli: Fogli) -> list[RigaImportata]:
    """Un punto per il caldo, uno per il freddo e uno per il vapore: il foglio TLR è di un sito solo."""
    for nome, righe in fogli.items():
        if t := intestazioni(righe, _TLR, 3):
            tipi = {str(_cella(r, t[1], "tipo") or "").strip().upper() for r in righe[t[0] + 1:] if _numero(_cella(r, t[1], "ann")) == 1}
            return [_riga(v, codice, {"sede_codice": RIF_TLR, "descrizione": testo}, f"Foglio {nome}")
                    for k, (v, codice, testo) in _PUNTI_TLR.items() if k in tipi]  # fmt: skip
    return []


def _solo_consumi(fogli: Fogli, presenti: set[tuple[str, str]]) -> list[RigaImportata]:
    """Punti che hanno consumi o fatture ma non stanno nell'elenco dei POD e dei PDR: senza sede, con un avviso."""
    trovati: dict[tuple[str, str], RigaImportata] = {}
    for nome, righe in fogli.items():
        for attese, vettore, codice_di, via in ((_ELET, ELETTRICITA, pod, "indirizzo forn"), (_SE, GAS, pdr, "indirizzo fornitura"),
                                                (_GAS, GAS, pdr, "indirizzo fornitura")):  # fmt: skip
            if not (t := intestazioni(righe, attese, 3)):
                continue
            for n, r in enumerate(righe[t[0] + 1:], start=t[0] + 2):
                codice = codice_di(_cella(r, t[1], "pod" if vettore == ELETTRICITA else "pdr"))
                if codice and (vettore, codice) not in presenti:  # l'ultima riga è la più recente
                    trovati[(vettore, codice)] = _riga(vettore, codice, {
                        **separa_indirizzo(_cella(r, t[1], via)),
                        "comune": _taglia(_cella(r, t[1], "comune fornitura" if vettore == ELETTRICITA else "comune"), 100),
                    }, f"{nome} riga {n}", ["Punto presente solo nei consumi: sede da indicare"])  # fmt: skip
            break
    return list(trovati.values())


def _pod(r, col, origine) -> RigaImportata | None:
    grezzo = _cella(r, col, "pod")
    codice = pod(grezzo)
    if codice is None:
        return _scartata(ELETTRICITA, grezzo, origine)
    v = _numero(_cella(r, col, "v"))
    tensione = str(_cella(r, col, "tensione") or "").strip().upper()
    # nell'elenco dei POD il codice della sede ha la sua colonna e «Sede» è il nome
    sede, nome = ("codice", "sede") if "codice" in col else ("sede", None)
    return _riga(ELETTRICITA, codice, {
        "sede_codice": codice_testo(_cella(r, col, sede)), "descrizione": _taglia(_cella(r, col, nome), 255) if nome else None,
        "classe_tensione": tensione if tensione in ("BT", "MT", "AT") else None, **separa_indirizzo(_cella(r, col, "indirizzo forn")),
        "comune": _taglia(_cella(r, col, "comune fornitura"), 100), "tensione_v": int(v) if v else None,
        "potenza_impegnata_kw": _numero(_cella(r, col, "pimp")), "potenza_disponibile_kw": _numero(_cella(r, col, "pdisp") or _cella(r, col, "potenza disponibile (kw)")),
    }, origine)  # fmt: skip


_USI_GAS = {"car": "CAR", "se": "Servizio energia", "gas": "Fornitura diretta"}


def _pdr(r, col, origine) -> RigaImportata | None:
    grezzo = _cella(r, col, "pdr")
    codice = pdr(grezzo)
    if codice is None:
        return _scartata(GAS, grezzo, origine)
    uso = norma(r[5] if len(r) > 5 else None)  # la colonna dell'uso ha per titolo il primo valore («CAR»)
    return _riga(GAS, codice, {
        "sede_codice": codice_testo(_cella(r, col, "sede")), **separa_indirizzo(_cella(r, col, "indirizzo fornitura")),
        "comune": _taglia(_cella(r, col, "comune"), 100), "remi": _taglia(_cella(r, col, "remi"), 20),
        "uso": _USI_GAS.get(uso), "cogeneratore": True if uso == "car" else None,
    }, origine)  # fmt: skip


def _acqua(r, col, origine) -> RigaImportata | None:
    codice = codice_testo(_cella(r, col, "contratto"))
    if codice is None:
        return None
    fine = _cella(r, col, "data cessazione contratto")
    cessato = isinstance(fine, datetime) and fine.year < 9000  # 31/12/9999 = contratto in corso
    inizio = _cella(r, col, "data attivazione contratto")
    return _riga(ACQUA, codice[:40], {
        "sede_codice": codice_testo(_cella(r, col, "cod")), **_via(_cella(r, col, "via")),
        "civico": _taglia(_cella(r, col, "n. civico"), 20), "cap": _cap(_cella(r, col, "cap")),
        "comune": _taglia(_cella(r, col, "località"), 100), "provincia": _provincia(_cella(r, col, "provincia")),
        "codice_impianto": _taglia(_cella(r, col, "impianto"), 40), "matricola": _taglia(_cella(r, col, "matricola contatore"), 40),
        "uso": _uso_acqua(_cella(r, col, "descrizione categoria tariffa")),
        "data_attivazione": inizio if isinstance(inizio, datetime) else None,
        "data_cessazione": fine if cessato else None, "stato": "cessato" if cessato and fine.date() <= date.today() else "attivo",
    }, origine)  # fmt: skip


def _h2o(r, col, origine) -> RigaImportata | None:
    codice = codice_testo(_cella(r, col, "contratto"))
    if codice is None:
        return None
    return _riga(ACQUA, codice[:40], {
        "sede_codice": codice_testo(_cella(r, col, "cod")), **_via(_cella(r, col, "indirizzo")),
        "civico": _taglia(_cella(r, col, "n"), 20), "cap": _cap(_cella(r, col, "cap")),
        "comune": _taglia(_cella(r, col, "località"), 100), "provincia": _provincia(_cella(r, col, "provincia")),
        "codice_impianto": _taglia(_cella(r, col, "impianto"), 40), "matricola": _taglia(_cella(r, col, "numero di serie"), 40),
        "uso": _uso_acqua(_cella(r, col, "descrizione categoria tariffa")),
        "classe_misuratore": _taglia(_cella(r, col, "calibro contatore"), 40), "centro_costo": _taglia(_cella(r, col, "cdc"), 40),
    }, origine)  # fmt: skip


def _via(v: Any) -> dict[str, Any]:
    x = separa_indirizzo(v)
    x.pop("civico", None)
    return x


def _uso_acqua(v: Any) -> str | None:
    t = _taglia(v, 200)
    return re.sub(r"^utenza civile\s*-\s*", "", t, flags=re.IGNORECASE)[:100] if t else None


def _cap(v: Any) -> str | None:
    t = codice_testo(v)
    return t.zfill(5) if t and t.isdigit() and len(t) <= 5 else None


def _provincia(v: Any) -> str | None:
    t = str(v or "").strip().upper()
    return t if re.fullmatch(r"[A-Z]{2}", t) else None


def _scartata(vettore: str, grezzo: Any, origine: str) -> RigaImportata | None:
    """Riga con un testo al posto del codice («in attivazione»): si segnala, non si importa. Righe vuote: niente."""
    if grezzo in (None, ""):
        return None
    r = _riga(vettore, "", {}, origine, ["Codice del punto non valido: riga da completare a mano"])
    r.valori["codice"] = None
    return r


# ------------------------------------------------------------- moduli di adesione ed elenchi delle agevolazioni

_DIRETTI = ("toponimo", "indirizzo", "civico", "comune", "remi", "potenza_impegnata_kw", "potenza_disponibile_kw", "matricola",
            "matricola_correttore", "classe_misuratore", "categoria_uso", "tipo_utilizzo", "capacita_giornaliera", "consumo_annuo",
            "centro_costo", "fornitore")  # fmt: skip
_NUMERI = {"potenza_impegnata_kw", "potenza_disponibile_kw", "capacita_giornaliera", "consumo_annuo"}
_LUNGHEZZE = {"toponimo": 40, "indirizzo": 200, "civico": 20, "comune": 100, "remi": 20, "matricola": 40, "matricola_correttore": 40,
              "classe_misuratore": 40, "categoria_uso": 150, "tipo_utilizzo": 60, "centro_costo": 40, "fornitore": 150}  # fmt: skip


def _riconosce_moduli(fogli: Fogli) -> bool:
    return any(riconosci(r) for r in fogli.values())


def _leggi_moduli(fogli: Fogli) -> list[RigaImportata]:
    """Anagrafica dei punti dai moduli di adesione compilati (anche dell'anno prima)."""
    uscita = []
    for nome, righe in fogli.items():
        if not (t := riconosci(righe)):
            continue
        vettore, codice_di = (ELETTRICITA, pod) if t.tipo == "POD" else (GAS, pdr)
        for n, r in enumerate(righe[t.riga:], start=t.riga + 1):
            grezzo = r[t.colonna_codice - 1] if t.colonna_codice <= len(r) else None
            if grezzo in (None, "") or norma(grezzo).startswith(("obbligator", "facoltativ", "non modificare")):
                continue
            codice = codice_di(grezzo)
            if codice is None:
                uscita.append(_scartata(vettore, grezzo, f"{nome} riga {n}"))
                continue
            valori: dict[str, Any] = {}
            for j, c in t.colonne.items():
                v = r[j - 1] if j <= len(r) else None
                if c.campo and v not in (None, "") and not str(v).startswith("#") and c.campo not in valori:
                    valori[c.campo] = v
            uscita.append(_riga(vettore, codice, _da_modulo(valori), f"{nome} riga {n}"))
    return _senza_ripetuti(uscita)


def _da_modulo(v: dict[str, Any]) -> dict[str, Any]:
    x: dict[str, Any] = {c: _numero(v.get(c)) if c in _NUMERI else _taglia(v.get(c), _LUNGHEZZE[c]) for c in _DIRETTI}
    x["cap"], x["provincia"] = _cap(v.get("cap")), _provincia(v.get("provincia"))
    for c in ("disalimentabile", "cogeneratore", "trifase"):
        t = norma(v.get(c))
        x[c] = {"si": True, "no": False}.get(t.split(" ")[0] if t else "")
    for c in ("cifre_contatore", "cifre_correttore", "tensione_v"):
        t = codice_testo(v.get(c)) or ""
        x[c] = int(t) if t.isdigit() else None
    if m := re.match(r"\d+", codice_testo(v.get("aliquota_iva")) or ""):
        x["aliquota_iva"] = int(m[0])
    accise = norma(v.get("accise"))
    x["accise"] = ("Agevolate" if accise.startswith(("si", "agevolat")) else "Esente" if accise.startswith("esent")
                   else "Ordinarie" if accise.startswith(("no", "ordinari")) else None)  # fmt: skip
    cuu = codice_testo(v.get("cuu")) or ""
    x["cuu"] = cuu.upper() if re.fullmatch(r"[A-Za-z0-9]{6}", cuu) else None
    if d := codice_testo(v.get("distributore")):  # «001 - 01234567890 - NOME»: il numero progressivo non serve
        x["distributore"] = re.sub(r"^\d+\s*-\s*\d{11}\s*-\s*", "", d)[:150]
    return x


_AGEVOLAZIONI = "codice pdr (obbligatorio)"


def _riconosce_agevolazioni(fogli: Fogli) -> bool:
    return any(intestazioni(r, {_AGEVOLAZIONI}) for r in fogli.values()) and not _riconosce_moduli(fogli)


def _leggi_agevolazioni(fogli: Fogli) -> list[RigaImportata]:
    """Elenchi dei PDR con l'accisa agevolata (hanno la colonna della licenza) o con l'IVA ridotta."""
    uscita = []
    for nome, righe in fogli.items():
        if not (t := intestazioni(righe, {_AGEVOLAZIONI})):
            continue
        i, col = t
        per_nome = {("attivita" if k.startswith("attivit") else k): j for k, j in col.items()}
        accise = "licenza" in col
        titolo = norma(" ".join(str(v) for r in righe[:i] for v in r if v))
        ridotta = not accise and "iva" in titolo.split()
        for n, r in enumerate(righe[i + 1:], start=i + 2):
            grezzo = _cella(r, col, _AGEVOLAZIONI)
            if (codice := pdr(grezzo)) is None:
                if x := _scartata(GAS, grezzo, f"{nome} riga {n}") if grezzo else None:
                    uscita.append(x)
                continue
            uscita.append(_riga(GAS, codice, {
                "attivita_agevolata": _taglia(_cella(r, per_nome, "attivita"), 255), "licenza": _taglia(_cella(r, col, "licenza"), 150),
                "ufficio_adm": _taglia(_cella(r, col, "agenzia dogane"), 100), "accise": "Agevolate" if accise else None,
                "aliquota_iva": 10 if ridotta else None,
            }, f"{nome} riga {n}"))  # fmt: skip
    return _senza_ripetuti(uscita)


IMPORTATORI = [
    Importatore("contatori_consumi", "Contatori dal foglio dei consumi (POD, PDR, acqua, teleriscaldamento)", "contatori", _riconosce_consumi,
                _leggi_consumi_anagrafica),
    Importatore("contatori_moduli", "Contatori da un modulo di adesione compilato", "contatori", _riconosce_moduli, _leggi_moduli),
    Importatore("contatori_agevolazioni", "Agevolazioni IVA e accise del gas", "contatori", _riconosce_agevolazioni, _leggi_agevolazioni),
]  # fmt: skip


# ------------------------------------------------------------- consumi

@dataclass
class ConsumoLetto:
    vettore: str
    codice: str
    anno: int
    mese: int
    valori: dict[str, float | None]


@dataclass
class ConsumiLetti:
    righe: list[ConsumoLetto] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)


_ELET = {"pod", "consumi(k wh) f1", "consumi(k wh) f2", "consumi(k wh) f3", "totale (€)"}
_GAS = {"pdr", "numero fattura", "consumo (sm3)", "totale con iva (€)"}
_SE = {"anno", "contratto", "pdr", "gennaio", "dicembre"}
_CHIAVE_EE = re.compile(r"(IT\w+)-(\d{4})-(\d+)-(\d{1,2})", re.IGNORECASE)
_CHIAVE_GAS = re.compile(r"(\d+)-(\d{4})-(\d{1,2})")
_MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre",
         "dicembre")  # fmt: skip


def leggi_consumi(fogli: Fogli) -> ConsumiLetti:
    esito = ConsumiLetti()
    _csv_di_aura(fogli, esito)
    for nome, righe in fogli.items():
        for attese, leggi in ((_ELET, _fatture_ee), (_GAS, _fatture_gas), (_SE, _gas_mensile), (_ACQUA, _acqua_annuale), (_TLR, _tlr)):
            if t := intestazioni(righe, attese, 3):
                leggi(nome, righe[t[0] + 1:], t[1], esito)
                break
    visti: dict[tuple, ConsumoLetto] = {}
    for r in esito.righe:  # lo stesso mese dalle fatture e dal riepilogo mensile: prevalgono le fatture (hanno il costo)
        k = (r.vettore, r.codice, r.anno, r.mese)
        if k not in visti or "costo" in r.valori and "costo" not in visti[k].valori:
            visti[k] = r
    if doppi := len(esito.righe) - len(visti):
        esito.avvisi.append(f"{doppi} mesi presenti in due fogli: tenuto quello delle fatture")
    esito.righe = list(visti.values())
    return esito


def _csv_di_aura(fogli: Fogli, esito: ConsumiLetti) -> None:
    """CSV con la colonna «tabella» = energia_consumi (common/energia/tabelle_csv.py): una riga per contatore e mese; mese 0
    o vuoto = totale dell'anno."""
    from common.energia import tabelle_csv as TC
    from common.patrimonio.tabelle import ValoreNonValido, numero_italiano

    for nome, n, r in TC.righe(fogli, TC.CONSUMI):
        try:
            vettore = next(v for v in _VETTORI if norma(v) == norma(r.get("vettore")))
            codice = {ELETTRICITA: pod, GAS: pdr}.get(vettore, codice_testo)(r.get("codice"))
            anno, mese = int(r["anno"]), int(r.get("mese") or 0)
            valori = {k: numero_italiano(str(r[k])) for k in ("consumo", "f1", "f2", "f3", "reattiva", "potenza_max", "costo") if k in r}
        except (StopIteration, KeyError, ValueError, ValoreNonValido):
            codice = None
        if not codice or not 0 <= mese <= 12:
            esito.avvisi.append(f"{nome} riga {n}: vettore, codice, anno o valori non validi, non letta")
            continue
        esito.righe.append(ConsumoLetto(vettore, codice, anno, mese, valori))


def _somma(gruppo: dict, k: str, v: float | None) -> None:
    if v is not None:
        gruppo[k] = round(gruppo.get(k, 0.0) + v, 3)


def _fatture_ee(nome: str, righe, col, esito: ConsumiLetti) -> None:
    g: dict[tuple[str, int, int], dict[str, float]] = defaultdict(dict)
    scartate = 0
    for r in righe:
        if (m := _CHIAVE_EE.fullmatch(str(r[0] or "").strip())) is None or not 1 <= int(m[4]) <= 12 or (codice := pod(m[1])) is None:
            scartate += any(v not in (None, "") for v in r)
            continue
        x = g[(codice, int(m[2]), int(m[4]))]
        if m[3] == "1":  # riga di consumo; le altre (note di credito, ricalcoli) contano solo per il costo
            for f in ("f1", "f2", "f3"):
                _somma(x, f, _numero(_cella(r, col, f"consumi(k wh) {f}")))
            _somma(x, "f0", _numero(_cella(r, col, "consumi(k wh) f0")))
            for f in ("f0", "f1", "f2", "f3"):
                _somma(x, "reattiva", _numero(_cella(r, col, f"consumo energia reattiva (k varh) {f}")))
            if (p := _numero(_cella(r, col, "picco di potenza(k w)"))) is not None:
                x["potenza_max"] = max(p, x.get("potenza_max", 0.0))
        _somma(x, "costo", _numero(_cella(r, col, "totale (€)")))
    for (codice, anno, mese), x in g.items():
        f0 = x.pop("f0", None)
        if any(k in x for k in ("f1", "f2", "f3")) or f0 is not None:
            x["consumo"] = round(sum(x.get(k, 0.0) for k in ("f1", "f2", "f3")) + (f0 or 0.0), 3)
        esito.righe.append(ConsumoLetto(ELETTRICITA, codice, anno, mese, dict(x)))
    if scartate:
        esito.avvisi.append(f"Foglio {nome}: {scartate} righe senza un codice POD-anno-tipo-mese, non lette")


def _fatture_gas(nome: str, righe, col, esito: ConsumiLetti) -> None:
    g: dict[tuple[str, int, int], dict[str, float]] = defaultdict(dict)
    scartate = 0
    for r in righe:
        if (m := _CHIAVE_GAS.fullmatch(str(r[0] or "").strip())) is None or not 1 <= int(m[3]) <= 12 or (codice := pdr(m[1])) is None:
            scartate += any(v not in (None, "") for v in r)
            continue
        x = g[(codice, int(m[2]), int(m[3]))]
        _somma(x, "consumo", _numero(_cella(r, col, "consumo (sm3)")))
        _somma(x, "costo", _numero(_cella(r, col, "totale con iva (€)")))
    esito.righe += [ConsumoLetto(GAS, c, a, m, dict(x)) for (c, a, m), x in g.items()]
    if scartate:
        esito.avvisi.append(f"Foglio {nome}: {scartate} righe senza un codice PDR-anno-mese, non lette")


def _gas_mensile(nome: str, righe, col, esito: ConsumiLetti) -> None:
    g: dict[tuple[str, int, int], dict[str, float]] = defaultdict(dict)
    righe_viste: dict[tuple[str, int], int] = defaultdict(int)
    scartate = 0
    for r in righe:
        codice, anno = pdr(_cella(r, col, "pdr")), _numero(_cella(r, col, "anno"))
        if codice is None or not anno:
            scartate += any(v not in (None, "") for v in r)
            continue
        righe_viste[(codice, int(anno))] += 1
        for i, mese in enumerate(_MESI, start=1):
            v = _cella(r, col, mese)
            if isinstance(v, str):
                scartate += 1
            _somma(g[(codice, int(anno), i)], "consumo", _numero(v))
    esito.righe += [ConsumoLetto(GAS, c, a, m, dict(x)) for (c, a, m), x in g.items() if x]
    if n := sum(v > 1 for v in righe_viste.values()):
        esito.avvisi.append(f"Foglio {nome}: {n} PDR con due righe nello stesso anno, sommate")
    if scartate:
        esito.avvisi.append(f"Foglio {nome}: {scartate} righe o celle senza un PDR o un numero, non lette")


def _tlr(nome: str, righe, col, esito: ConsumiLetti) -> None:
    """Fatture del teleriscaldamento: Tipo C caldo, F freddo, V vapore (kWh termici). Ann = 0: annullata o stornata."""
    g: dict[tuple[str, int, int], dict[str, float]] = defaultdict(dict)
    quante: dict[tuple[str, int, int], int] = defaultdict(int)
    elettriche = annullate = scartate = vuote = 0
    for r in righe:
        tipo = str(_cella(r, col, "tipo") or "").strip().upper()
        if tipo == "E":
            elettriche += 1
        elif tipo in _PUNTI_TLR:
            if _numero(_cella(r, col, "ann")) != 1:
                annullate += 1
                continue
            mese = _cella(r, col, "mese")
            if not isinstance(mese, date):  # datetime è una date; senza la data vale il codice «AAAA-M-T-1»
                m = re.fullmatch(r"(\d{4})-(\d{1,2})-\w+-\d+", str(r[0] or "").strip())
                mese = date(int(m[1]), int(m[2]), 1) if m and 1 <= int(m[2]) <= 12 else None
            consumo, costo = _numero(_cella(r, col, "consumi")), _numero(_cella(r, col, "€ parziale"))
            if mese is None:
                scartate += 1
            elif consumo is None and costo is None:
                vuote += 1  # mese preparato, senza ancora la fattura
            else:
                k = (tipo, mese.year, mese.month)
                quante[k] += consumo is not None
                _somma(g[k], "consumo", consumo)
                _somma(g[k], "costo", costo)
        elif tipo != "TOTALE":  # righe con la somma della fattura
            scartate += any(v not in (None, "") for v in r[1:])
    esito.righe += [ConsumoLetto(*_PUNTI_TLR[t][:2], a, m, dict(x)) for (t, a, m), x in g.items()]
    for n, testo in ((elettriche, "di energia elettrica del gestore del calore (tipo E, senza POD): non importate"),
                     (annullate, "annullate o stornate (Ann diverso da 1): non importate"), (vuote, "senza ancora consumo né importo"),
                     (scartate, "senza un tipo o un mese riconosciuto: non lette")):  # fmt: skip
        if n:
            esito.avvisi.append(f"Foglio {nome}: {n} righe {testo}")
    if doppi := [f"{_PUNTI_TLR[t][0].lower()} {m:02d}/{a}" for (t, a, m), n in sorted(quante.items()) if n > 1]:
        esito.avvisi.append(f"Foglio {nome}: due consumi validi nello stesso mese, sommati: controlla {', '.join(doppi)}")


def _acqua_annuale(nome: str, righe, col, esito: ConsumiLetti) -> None:
    anni = {int(m[1]): j for k, j in col.items() if (m := re.fullmatch(r"m3 anno (\d{4})", k))}
    costi = {int(m[1]): j for k, j in col.items() if (m := re.fullmatch(r"fatturato € anno (\d{4})", k))}
    vuote: dict[int, int] = defaultdict(int)
    for r in righe:
        codice = codice_testo(_cella(r, col, "contratto"))
        if codice is None:
            continue
        for a in sorted(set(anni) | set(costi)):
            x = {n: _numero(r[j]) for n, j in (("consumo", anni.get(a)), ("costo", costi.get(a))) if j is not None and j < len(r)}
            x = {k: round(v, 3) for k, v in x.items() if v is not None}
            if x:
                esito.righe.append(ConsumoLetto(ACQUA, codice[:40], a, 0, x))
            else:
                vuote[a] += 1
    for a, n in sorted(vuote.items()):
        esito.avvisi.append(f"Foglio {nome}, anno {a}: {n} contratti senza dato (cella vuota o #N/D), non importati")
