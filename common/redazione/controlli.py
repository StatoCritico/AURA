"""Controlli sul testo scritto dal modello: numeri, date, norme e sentenze che non sono nei dati (progettazione/aura_redazione.md)."""

from __future__ import annotations

import json
import logging
import re
from datetime import date
from typing import Any

from common.estrazione import estrai_riferimenti
from common.relazioni import numeri_da_verificare
from common.verifica import EsitoRiferimento as Esito
from common.verifica import verifica_riferimenti

log = logging.getLogger("common.redazione")

NUMERO, NORMA, SENTENZA, PERCENTUALE = "numero", "norma", "sentenza", "certezza"
_MESI = {m: i + 1 for i, m in enumerate(("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
                                          "novembre", "dicembre"))}  # fmt: skip
_IMPORTO = re.compile(r"(?<![\w.,/])\d{1,3}(?:\.\d{3})+(?:,\d+)?(?![\d/])|(?<![\w.,/])\d+,\d+")
_DATA = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
_DATA_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DATA_ESTESA = re.compile(r"\b(\d{1,2})°?\s+(" + "|".join(_MESI) + r")\s+(\d{4})\b", re.I)
_ELENCO = re.compile(r"^\s*(?:\d{1,2}[.)]|[a-z]\))\s+", re.M)
_SENTENZA = re.compile(r"\b(?:sentenza|ordinanza|sent\.|Cons(?:iglio)?\.?\s+(?:di\s+)?Stato|T\.?\s?A\.?\s?R\.?|Cass(?:azione|\.)|Corte\s+(?:dei\s+conti|costituzionale|di\s+giustizia)"
                       r"|(?:delibera(?:zione)?|parere|comunicato)\s+(?:dell['’]\s?)?(?:ANAC|MIT|Autorità))[^;\n]{0,120}?\bn\.?\s*(\d+)\s*"
                       r"(?:/|(?:,\s*)?(?:del|dell['’])\s*(?:\d{1,2}[/.\s]\s*\w+[/.\s]\s*)?)(\d{4})\b")  # fmt: skip
_CERTEZZA = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|per\s*cento)", re.I)
_ABBREVIAZIONI = re.compile(r"(?:\b(?:art|artt|n|nn|c|co|cc|lett|sez|cons|cass|sent|dott|ing|arch|geom|avv|all|cfr|pag|es|prot|sig|spa|srl|reg|dir|d|l|lgs|p|r|m)|D\.\s?Lgs|D\.\s?P\.\s?R|T\.A\.R|\b[A-Z])\.$",
                            re.I)  # fmt: skip


def _valore(n: str) -> str:
    n = n.replace(".", "").replace(",", ".")
    return n.rstrip("0").rstrip(".") if "." in n else n


def _date(testo: str) -> dict[tuple[int, int, int], str]:
    trovate = {(int(a), int(m), int(g)): x for x, g, m, a in ((r[0], *r.groups()) for r in _DATA.finditer(testo))}
    trovate.update({(int(a), int(m), int(g)): x for x, a, m, g in ((r[0], *r.groups()) for r in _DATA_ISO.finditer(testo))})
    trovate.update({(int(a), _MESI[m.lower()], int(g)): x for x, g, m, a in ((r[0], *r.groups()) for r in _DATA_ESTESA.finditer(testo))})
    return trovate


def _come_testo(fatti: Any) -> str:
    return fatti if isinstance(fatti, str) else json.dumps(fatti, ensure_ascii=False)


def numeri(testo: str, fatti: Any) -> list[str]:
    """Numeri, importi e date del testo che non sono nei [fatti] (già scritti all'italiana). Gli importi si confrontano interi, le date intere."""
    pulito, noti = _ELENCO.sub("", testo), _come_testo(fatti)
    importi = {_valore(x) for x in _IMPORTO.findall(noti)}
    # «12 maggio 2026» e 12/05/2026 sono la stessa data; se non c'è si segnala la data, non i suoi pezzi
    note = _date(noti)
    fuori = [x for k, x in _date(pulito).items() if k not in note]
    senza_date = _DATA_ESTESA.sub(" ", _DATA_ISO.sub(" ", _DATA.sub(" ", pulito)))
    interi = {_valore(x) for x in re.findall(r"\d+(?:\.\d+)?", noti)} | importi
    fuori += [x for x in dict.fromkeys(_IMPORTO.findall(senza_date)) if _valore(x) not in interi]
    resto = _IMPORTO.sub(" ", senza_date)
    # i numeri delle norme e delle sentenze li guardano gli altri controlli
    for r in estrai_riferimenti(resto):
        resto = resto.replace(r.testo, " ")
    resto = _SENTENZA.sub(" ", resto)
    return list(dict.fromkeys(fuori + numeri_da_verificare(resto, fatti)))


def frasi(testo: str) -> list[str]:
    """Le frasi con gli spazi che le seguono: unite ridanno il testo. Un punto di abbreviazione non chiude la frase."""
    pezzi = re.split(r"(?<=[.!?])(?=\s)(\s+)|(\n+)", testo)
    out: list[str] = []
    for p in (x for x in pezzi if x):
        if not p.strip():
            if out:
                out[-1] += p
            continue
        if out and "\n" not in out[-1][len(out[-1].rstrip()):] and _ABBREVIAZIONI.search(out[-1].rstrip()):
            out[-1] += p
        else:
            out.append(p)
    return out


def _chiavi(testo: str) -> set[tuple]:
    out = set()
    for r in estrai_riferimenti(testo):
        out |= {(r.tipo, r.anno, r.numero, r.articolo, r.comma), (r.tipo, r.anno, r.numero, r.articolo, None), (r.tipo, r.anno, r.numero, None, None)}
    return out


async def norme(ctx, testo: str, fatti: Any, giorno: date) -> list[dict[str, Any]]:
    """Norme del testo da controllare: non nei [fatti], inesistenti, abrogate o non verificabili. `grave`: non trovata."""
    estratti = estrai_riferimenti(testo)
    if not estratti:
        return []
    noti = _chiavi(_come_testo(fatti))
    esiti: dict[tuple, dict] = {}
    if ctx.normattiva is not None:
        try:
            for v in await verifica_riferimenti(ctx.sessione, ctx.normattiva, testo, giorno, ctx.ente_id):
                esiti.update({(i, v["articolo"]): v for i, _ in v["occorrenze"]})
        except Exception:  # noqa: BLE001 - senza Normattiva la bozza resta, con le norme da controllare
            log.warning("Norme della relazione non verificate", exc_info=True)
    out, visti = [], set()
    for r in estratti:
        chiave = (r.tipo, r.anno, r.numero, r.articolo, r.comma)
        if chiave in visti:
            continue
        visti.add(chiave)
        nei_dati, v = chiave in noti, esiti.get((r.inizio, r.articolo)) or {}
        esito = v.get("esito")
        if esito in (Esito.NON_TROVATO, Esito.PARTIZIONE_INESISTENTE):  # se è nei dati si segnala e basta: l'ha scritta AURA o l'utente
            out.append({"tipo": NORMA, "testo": r.testo.strip(), "motivo": "Non trovata su Normattiva: togliere o correggere", "grave": not nei_dati})
        elif nei_dati:
            continue  # l'ha messa la raccolta dei dati, che sa anche quando si applica un codice abrogato
        elif esito == Esito.VIGENTE:
            out.append({"tipo": NORMA, "testo": r.testo.strip(), "motivo": "Esiste ed è in vigore, ma non è fra le fonti raccolte", "grave": False})
        elif esito == Esito.ABROGATO:
            out.append({"tipo": NORMA, "testo": r.testo.strip(), "motivo": "Norma abrogata", "grave": True})
        else:
            out.append({"tipo": NORMA, "testo": r.testo.strip(), "motivo": "Non è fra le fonti raccolte e ora non è verificabile", "grave": True})
    return out


def sentenze(testo: str, fatti: Any) -> list[dict[str, Any]]:
    """Sentenze, delibere e pareri con un numero che nei [fatti] non c'è."""
    noti, out = _come_testo(fatti), []
    for m in _SENTENZA.finditer(testo):
        if not re.search(rf"\b0*{m[1]}\b.{{0,60}}?\b{m[2]}\b", noti, re.S):
            out.append({"tipo": SENTENZA, "testo": " ".join(m[0].split()), "motivo": "Provvedimento che non è fra le fonti raccolte", "grave": True})
    return out


def senza(testo: str, avvisi: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Il testo senza le frasi che contengono un avviso grave, e le frasi tolte."""
    graves = [a["testo"] for a in avvisi if a["grave"]]
    tenute, tolte = [], []
    for f in frasi(testo):
        if any(g in f or g in " ".join(f.split()) for g in graves):
            tolte.append(f.strip())
            if tenute and "\n" in f[len(f.rstrip()):]:
                tenute[-1] = tenute[-1].rstrip() + f[len(f.rstrip()):]
        else:
            tenute.append(f)
    return "".join(tenute).strip(), tolte


def senza_percentuali(testo: str) -> tuple[str, list[str]]:
    """Il grado di certezza di un parere non si dà mai in percentuale: le frasi che lo fanno si tolgono."""
    tenute, tolte = [], []
    for f in frasi(testo):
        (tolte if _CERTEZZA.search(f) and re.search(r"cert|probab|attendib|sicur", f, re.I) else tenute).append(f)
    return "".join(tenute).strip(), [x.strip() for x in tolte]
