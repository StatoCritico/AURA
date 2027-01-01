"""Computo in Chat AI, parte pura (31/12/2026, progettazione/aura_computi_ifc_chat.md): che cosa si legge di un computo, la singola
modifica che l'utente può confermare e il controllo dei numeri.

Il modello linguistico non scrive prezzi né quantità. Qui lo si verifica, non ci si affida all'istruzione:
- `controlla_misura`: ogni numero di una misura proposta deve stare in un messaggio dell'utente, e una formula deve starci com'è scritta;
- `non_letti`: gli importi e le quantità di una risposta devono venire dai dati letti o dai messaggi dell'utente."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from common.contabilita import computo_bozza as B
from common.contabilita import computo_origini as O
from common.contabilita import confronti as F
from common.contabilita.numeri import ZERO, somma, testo
from common.contabilita.prezzari_lettura import norma
from common.contabilita.xpwe import DocumentoXpwe, VoceComputo, formula

AGGIUNGI, TOGLI, MISURA = "aggiungi_voce", "togli_voce", "cambia_misura"
AZIONI = {AGGIUNGI: "Aggiunge una voce", TOGLI: "Toglie una voce", MISURA: "Cambia una misura"}
RIGHE, MAX_RIGHE, MAX_DESCRIZIONE, MAX_MISURE = 15, 30, 240, 40


class ModificaNonValida(ValueError):
    """Messaggio per il modello e per l'utente."""


# --------------------------------------------------------------------------- lettura


def categoria(v: VoceComputo) -> str:
    return " > ".join(c for c in v.categorie if c) or "Senza categoria"


def _voce(doc: DocumentoXpwe, v: VoceComputo) -> dict[str, Any]:
    e = doc.voce_elenco(v.voce_id)
    t = " ".join((e.testo if e else "").split())
    return {"voce": v.numero, "codice": e.codice if e else None, "descrizione": t if len(t) <= MAX_DESCRIZIONE else t[:MAX_DESCRIZIONE] + "…", "categoria": categoria(v),
            "um": e.um if e else None, "prezzo": testo(e.prezzo) if e else None, "quantita": testo(doc.quantita(v)), "importo": testo(doc.importo(v)),
            "righe_di_misura": len(v.misure)}  # fmt: skip


def voci(doc: DocumentoXpwe, testo_: str = "", categoria_: str = "", ordina: str = "numero", senza_misure: bool = False, limite: int = RIGHE) -> dict[str, Any]:
    """Voci trovate, con la somma degli importi di tutte (non solo di quelle mostrate)."""
    parole, cat = norma(testo_).split(), norma(categoria_)
    trovate = []
    for v in doc.voci:
        e = doc.voce_elenco(v.voce_id)
        dove = norma(f"{e.codice} {e.testo} {e.descrizione_ridotta}" if e else "")
        if all(p in dove for p in parole) and cat in norma(categoria(v)) and (not senza_misure or not v.misure):
            trovate.append(v)
    if ordina == "importo":
        trovate.sort(key=lambda v: -(doc.importo(v) or ZERO))
    limite = max(1, min(limite, MAX_RIGHE))
    return {"righe_trovate": len(trovate), "mostrate": min(limite, len(trovate)), "importo_di_tutte_le_trovate": testo(doc.totale(trovate)),
            "totale_del_computo": testo(doc.totale()), "voci": [_voce(doc, v) for v in trovate[:limite]]}  # fmt: skip


def voce(doc: DocumentoXpwe, numero: int) -> dict[str, Any]:
    v = next((x for x in doc.voci if x.numero == numero), None)
    if v is None:
        raise ModificaNonValida(f"Il computo non ha la voce {numero}: ne ha {len(doc.voci)}")
    righe = [{"riga": i, "descrizione": m.descrizione[:MAX_DESCRIZIONE], "misura": _formula(m), "quantita": testo(m.quantita)} for i, m in enumerate(v.misure, 1)]
    return {**_voce(doc, v), "misure": righe[:MAX_MISURE], "misure_non_mostrate": max(0, len(righe) - MAX_MISURE)}


def _formula(m: Any) -> str:
    return O.formula_di({k: getattr(m, f"{k}_testo") or (testo(getattr(m, k)) or "") for k in B.FATTORI} | {"detrazione": m.segno < 0}) or ""


def totali(doc: DocumentoXpwe) -> dict[str, Any]:
    tot = doc.totale()
    per: dict[str, list[VoceComputo]] = {}
    for v in doc.voci:
        per.setdefault(categoria(v), []).append(v)

    def riga(nome: str, elenco: list[VoceComputo]) -> dict[str, Any]:
        i = doc.totale(elenco)
        return {"categoria": nome, "voci": len(elenco), "importo": testo(i), "percentuale": _percento(i, tot)}

    sicurezza = doc.totale(v for v in doc.voci if doc.di_sicurezza(v))
    return {"righe_trovate": len(per), "totale": testo(tot), "di_cui_sicurezza": testo(sicurezza), "numero_voci": len(doc.voci),
            "voci_senza_misure": sum(1 for v in doc.voci if not v.misure), "voci_senza_importo": sum(1 for v in doc.voci if doc.importo(v) is None),
            "categorie": sorted((riga(k, x) for k, x in per.items()), key=lambda r: -Decimal(r["importo"]))[:MAX_RIGHE],
            "voci_piu_pesanti": [{**{k: x[k] for k in ("voce", "codice", "descrizione", "importo")}, "percentuale": _percento(Decimal(x["importo"] or 0), tot)}
                                 for x in voci(doc, ordina="importo", limite=10)["voci"]]}  # fmt: skip


def _percento(v: Decimal, tot: Decimal) -> str | None:
    return testo((v * 100 / tot).quantize(Decimal("0.01"), ROUND_HALF_UP)) if tot else None


def confronto(a: DocumentoXpwe, b: DocumentoXpwe) -> dict[str, Any]:
    righe = F.raffronta(a, b)
    t = F.totali(righe)
    diverse = sorted((r for r in righe if r.stato != F.UGUALE), key=lambda r: -abs(r.differenza))
    return {"righe_trovate": len(diverse), **{k: testo(v) if isinstance(v, Decimal) else v for k, v in t.items() if k != "conteggi"},
            "voci_per_esito": {F.STATI[k]: n for k, n in t["conteggi"].items() if n},
            "differenze_maggiori": [{"codice": r.codice, "descrizione": r.descrizione[:MAX_DESCRIZIONE], "esito": F.STATI[r.stato], "quantita_prima": testo(r.prima.quantita),
                                     "quantita_dopo": testo(r.dopo.quantita), "um": r.um, "importo_prima": testo(r.prima.importo), "importo_dopo": testo(r.dopo.importo),
                                     "differenza": testo(r.differenza)} for r in diverse[:MAX_RIGHE]]}  # fmt: skip


# --------------------------------------------------------------------------- numeri

_UNITA = r"(?:mq|mc|ml|m²|m³|m2|m3|dm3|cm|mm|km|kg|cad(?:auno)?|pz|pezzi|metri(?:\s+(?:quadri|quadrati|cubi|lineari))?|euro|eur|€|%|m|t|q|h|ore)"
_NUMERO = r"\d{1,3}(?:[.'\u00a0\u202f ]\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?"
_RIFERIMENTI = re.compile(r"(?i)\b(?:voc[ei]|rig(?:a|he)|versione|sal|n\.|nr\.?|numero|odl|piano|livello|stanza|locale|ambulatorio|punto)\s*°?\s*\d+(?:\s*(?:,|e|o|-|–)\s*\d+(?![.,]?\d))*")
_CODICI = re.compile(r"(?<![\w.])(?![1-9]\d{0,2}(?:\.\d{3})+(?![\w.]))(?=[\w./-]*\d)(?:(?=[\w./-]*[^\W\d_])[\w]+(?:[./-][\w]+)*|\d+(?:\.\d+){2,}|\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d\d-\d\d)(?![\w])")


_PAROLE = {p: n for n, p in enumerate(("due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove", "dieci"), 2)}


def _letture(t: str) -> set[Decimal]:
    """«1.250» può essere 1250 o 1,250: valgono tutte e due."""
    t = re.sub(r"['\u00a0\u202f ]", "", t)
    forme = {t.replace(".", "").replace(",", ".")} if "," in t else {t, t.replace(".", "")} if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", t) else {t}
    out = set()
    for f in forme:
        try:
            out.add(Decimal(f))
        except InvalidOperation:
            continue
    return out


def _pulito(t: str) -> str:
    t = re.sub(r"(?<=\d)\s*[x×X]\s*(?=\d)", " × ", t)
    return re.sub(rf"(?i)(?<=\d)\s*{_UNITA}(?![\w²³])", " ", t)


def numeri(testo_: str, anche_riferimenti: bool = False) -> set[Decimal]:
    """I numeri scritti in un testo. Senza `anche_riferimenti` non contano «voce 3», i codici e le date: non sono misure."""
    t = _pulito(testo_)
    if not anche_riferimenti:
        t = _RIFERIMENTI.sub(" ", _CODICI.sub(" ", t))
    t = re.sub(rf"(?i)\b({'|'.join(_PAROLE)})\b", lambda m: str(_PAROLE[m[1].lower()]), t)
    return {n for x in re.findall(_NUMERO, t) for n in _letture(x)}


def _piatta(t: str) -> str:
    t = re.sub(r"\s", "", _pulito(t).replace(",", ".").replace("×", "*").replace("[", "(").replace("]", ")"))
    return re.sub(r"(?<=[\d)])[xX](?=[\d(])", "*", t)


def controlla_misura(misura: dict[str, Any], messaggi: Iterable[str]) -> dict[str, Any]:
    """La riga di misura, se ogni numero l'ha scritto l'utente. ModificaNonValida altrimenti."""
    messaggi = list(messaggi)
    scritti = set().union(*(numeri(m) for m in messaggi)) if messaggi else set()
    out: dict[str, Any] = {}
    for k in B.FATTORI:
        t = str(misura.get(k) or "").strip()
        if not t:
            continue
        try:
            v = formula(t)
        except ValueError as e:
            raise ModificaNonValida(f"{k}: {e}") from e
        semplice = re.fullmatch(r"\d+(?:[.,]\d+)?", t)
        if semplice and v not in scritti:
            raise ModificaNonValida(f"{k}: il numero {t} non è nei messaggi dell'utente. Le misure le dà l'utente: chiedigliele, non calcolarle e non stimarle")
        if not semplice and not any(_piatta(t) in _piatta(m) for m in messaggi):
            raise ModificaNonValida(f"{k}: la formula «{t}» non è nei messaggi dell'utente così com'è. Usa un fattore per ogni numero, oppure chiedila")
        out[k] = t.replace(".", ",")
    if not out:
        raise ModificaNonValida("Serve almeno un numero (parti, lunghezza, larghezza o altezza), scritto dall'utente")
    descrizione = " ".join(str(misura.get("descrizione") or "").split())[:200]
    if inventati := numeri(descrizione) - scritti:
        raise ModificaNonValida(f"Nella descrizione c'è un numero che l'utente non ha scritto: {testo(sorted(inventati)[0])}")
    return out | ({"descrizione": descrizione} if descrizione else {}) | ({"detrazione": True} if misura.get("detrazione") else {})


_VALORI = re.compile(rf"(?i)€\s*({_NUMERO})|({_NUMERO})\s*{_UNITA}(?![\w²³])|(?<![\w.,/])(\d{{1,3}}(?:\.\d{{3}})*,\d+|\d{{1,3}}(?:\.\d{{3}})+)(?![\w/]|[.,]\d)")


def non_letti(risposta: str, risultati: Iterable[Any], messaggi: Iterable[str]) -> list[str]:
    """Importi, quantità e percentuali della risposta che non vengono né dai dati letti né dai messaggi dell'utente. Un valore arrotondato
    vale («12.340 €» per 12340.25)."""
    noti: set[Decimal] = set()
    for r in risultati:
        noti |= {abs(n) for n in _dai_dati(r)}
    for m in messaggi:
        noti |= numeri(m, anche_riferimenti=True)
    out = []
    for m in _VALORI.finditer(risposta):
        scritto = next(g for g in m.groups() if g)
        if not any(_uguali(n, noti) for n in _letture(scritto)):
            out.append(scritto)
    return list(dict.fromkeys(out))


def _uguali(n: Decimal, noti: set[Decimal]) -> bool:
    if n in noti:
        return True
    passo = Decimal(1).scaleb(n.as_tuple().exponent)
    return any(abs(x - n) < 1 and x.quantize(passo, ROUND_HALF_UP) == n for x in noti)


def _dai_dati(r: Any) -> Iterable[Decimal]:
    if isinstance(r, dict):
        for v in r.values():
            yield from _dai_dati(v)
    elif isinstance(r, list | tuple):
        for v in r:
            yield from _dai_dati(v)
    elif isinstance(r, bool) or r is None:
        return
    elif isinstance(r, int | float | Decimal):
        yield Decimal(str(r))
    elif isinstance(r, str):
        try:
            yield Decimal(r)
        except InvalidOperation:
            yield from numeri(r, anche_riferimenti=True)


def nascondi(risposta: str, inventati: list[str]) -> str:
    """La risposta senza i numeri che non risultano dai dati."""
    for x in sorted(inventati, key=len, reverse=True):
        risposta = re.sub(rf"(?<![\d.,]){re.escape(x)}(?![\d]|[.,]\d)", "[numero non presente nei dati]", risposta)
    return risposta


# --------------------------------------------------------------------------- la modifica


def applica(dati: dict[str, Any], m: dict[str, Any], voce_prezzario: dict[str, Any] | None = None) -> dict[str, Any]:
    """La bozza con UNA modifica. `m`: {azione, voce, codice, riga, misura, categoria}; `voce_prezzario`: la voce da aggiungere, riletta
    dal database. L'origine di una riga resta: con i numeri cambiati risulterà corretta a mano."""
    voci_ = [dict(v) for v in dati.get("voci") or []]
    if m["azione"] == AGGIUNGI:
        if voce_prezzario is None:
            raise ModificaNonValida("Il codice non esiste nel prezzario del computo")
        if len(voci_) >= B.MAX_VOCI:
            raise ModificaNonValida(f"Il computo ha già {B.MAX_VOCI} voci")
        voci_.append({**voce_prezzario, "categoria": m.get("categoria") or None, "sicurezza": False, "quantita": None, "misure": [m["misura"]] if m.get("misura") else [],
                      "da_verificare": False, "motivo": None})  # fmt: skip
        return {**dati, "voci": voci_}
    n = m.get("voce")
    if not isinstance(n, int) or not 1 <= n <= len(voci_):
        raise ModificaNonValida(f"Il computo non ha la voce {n}: ne ha {len(voci_)}")
    v = voci_[n - 1]
    if norma(v.get("codice") or "") != norma(m.get("codice") or ""):
        raise ModificaNonValida(f"La voce {n} ha il codice {v.get('codice') or '(nessuno)'}, non {m.get('codice')}: rileggi il computo")
    if m["azione"] == TOGLI:
        del voci_[n - 1]
        return {**dati, "voci": voci_}
    if m["azione"] != MISURA:
        raise ModificaNonValida("Modifica non prevista")
    misure, riga = list(v.get("misure") or []), m.get("riga")
    if riga is None:
        if v.get("quantita") and not misure:
            raise ModificaNonValida(f"La voce {n} ha una quantità scritta a mano ({v['quantita']}) e nessuna riga: si cambia aprendo il computo")
        misure.append(dict(m["misura"]))
    elif isinstance(riga, int) and 1 <= riga <= len(misure):
        prima = misure[riga - 1]
        misure[riga - 1] = {**({"descrizione": prima["descrizione"]} if prima.get("descrizione") else {}), **m["misura"], **({"origine": prima["origine"]} if prima.get("origine") else {})}
    else:
        raise ModificaNonValida(f"La voce {n} non ha la riga {riga}: ne ha {len(misure)}")
    if len(misure) > B.MAX_MISURE:
        raise ModificaNonValida(f"La voce ha già {B.MAX_MISURE} righe")
    v["misure"] = misure
    return {**dati, "voci": voci_}


def effetto(dati: dict[str, Any], dopo: dict[str, Any], m: dict[str, Any]) -> dict[str, Any]:
    """Prima e dopo, per la scheda che l'utente conferma: li calcola AURA."""
    a, b = B.documento(dati), B.documento(dopo)
    n = len(b.voci) if m["azione"] == AGGIUNGI else m["voce"]
    va = a.voci[n - 1] if m["azione"] != AGGIUNGI else None
    vb = b.voci[n - 1] if m["azione"] != TOGLI else None
    e = (a if va else b).voce_elenco((va or vb).voce_id)
    righe = lambda d: d["voci"][n - 1].get("misure") or []  # noqa: E731
    riga = m.get("riga")
    return {"azione": m["azione"], "titolo": AZIONI[m["azione"]], "voce": n, "codice": e.codice, "descrizione": e.testo, "um": e.um, "prezzo": testo(e.prezzo), "riga": riga,
            "categoria": categoria(va or vb),
            "misura_prima": O.formula_di(righe(dati)[riga - 1]) if m["azione"] == MISURA and riga else None,
            "misura_dopo": O.formula_di(m["misura"]) if m.get("misura") else None,
            "quantita_prima": testo(a.quantita(va)) if va else None, "quantita_dopo": testo(b.quantita(vb)) if vb else None,
            "importo_prima": testo(a.importo(va)) if va else None, "importo_dopo": testo(b.importo(vb)) if vb else None,
            "totale_prima": testo(a.totale()), "totale_dopo": testo(b.totale()), "differenza": testo(somma([b.totale(), -a.totale()]))}  # fmt: skip


def canonica(d: dict[str, Any]) -> bytes:
    return json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str).encode()
