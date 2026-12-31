"""Controlli deterministici sul testo di un atto: dati uguali a quelli del contratto, conti, parti vuote, allegati. Senza rete e senza modello.

Ogni funzione restituisce (controllo, rilievi). Un controllo che non si può fare lo dice (`non_fatto`) e l'esito non può essere il migliore."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita.lettere import in_lettere
from common.contratti.cig import cig_valido, normalizza
from common.controllo_firma.esito import (
    BLOCCANTE, CON_RILIEVI, DA_CORREGGERE, DA_VALUTARE, NON_APPLICABILE, NON_FATTO, SUPERATO, controllo, rilievo,
)  # fmt: skip
from common.letture import Punto, data_it, date_nel_testo, euro, importi_nel_testo
from common.odt import NON_COMPILATO, SEGNAPOSTO
from common.testi_documenti import pagina_di

Esito = tuple[dict[str, Any], list[dict[str, Any]]]
SENZA_CONTRATTO = "L'atto non è collegato a un contratto di AURA: i dati non si possono confrontare"
CENT = Decimal("0.01")
TOLLERANZA_IVA = Decimal("0.02")  # arrotondamento per riga


@dataclass
class DatiContratto:
    codice: str = ""
    cig: list[str] = field(default_factory=list)  # il principale per primo
    cup: list[str] = field(default_factory=list)
    importo: Decimal | None = None
    operatori: list[str] = field(default_factory=list)  # affidatario ed eventuale esecutrice
    rup: str | None = None
    determina_numero: str | None = None
    determina_data: date | None = None
    inizio: date | None = None
    fine: date | None = None


@dataclass
class Atto:
    testo: str
    sezioni: list[dict] | None = None
    contratto: DatiContratto | None = None
    allegati_noti: list[str] | None = None  # nomi dei file del fascicolo e allegati dichiarati; None: non si sa che cosa c'è
    mancanze: list[str] = field(default_factory=list)  # campi e domande vuoti della bozza

    def rilievo(self, codice: str, gravita: str, titolo: str, dettaglio: str, dove: tuple[int, int] | None = None, **altro) -> dict[str, Any]:
        return rilievo(codice, gravita, titolo, dettaglio, dove, testo=self.testo, pagina=pagina_di(self.sezioni, dove[0]) if dove else None, **altro)


def _chiudi(codice: str, rilievi: list[dict[str, Any]], nota: str = "") -> Esito:
    return controllo(codice, CON_RILIEVI if rilievi else SUPERATO, nota), rilievi


# --- CIG e CUP ---------------------------------------------------------------------------------------------

_CIG = re.compile(r"\b(?:Smart\s?)?C\.?\s?I\.?\s?G\.?(?!\w)[^\w\n]{0,8}(?:(?:n\.?|numero|derivato|padre|master)[^\w\n]{0,4})?([A-Z0-9]{8,12})\b")
_CUP = re.compile(r"\bC\.?\s?U\.?\s?P\.?(?!\w)[^\w\n]{0,8}(?:(?:n\.?|numero)[^\w\n]{0,4})?([A-Z]\d{2}[A-Z0-9]{8,14})\b")


def codici(a: Atto) -> Esito:
    c, r = a.contratto, []
    for nome, espressione, attesi in (("CIG", _CIG, c.cig if c else []), ("CUP", _CUP, c.cup if c else [])):
        trovati = [m for m in espressione.finditer(a.testo) if any(x.isdigit() for x in m[1])]
        for m in trovati:
            codice = normalizza(m[1])
            if attesi and codice in attesi:
                continue
            if attesi:
                r.append(a.rilievo("codici", BLOCCANTE, f"{nome} diverso da quello del contratto", f"Nell'atto {codice}, nel contratto {', '.join(attesi)}",
                                   m.span(1), atteso=attesi[0], da=m[1], a=attesi[0] if len(attesi) == 1 else None))  # fmt: skip
            elif c:
                r.append(a.rilievo("codici", DA_VALUTARE, f"{nome} non registrato", f"{codice} è nell'atto ma il contratto in AURA non ha un {nome}", m.span(1)))
            elif nome == "CIG" and not cig_valido(codice):
                r.append(a.rilievo("codici", DA_CORREGGERE, "CIG con un errore di battitura", f"Il codice di controllo di {codice} non torna", m.span(1)))
        if attesi and not trovati:
            r.append(a.rilievo("codici", DA_CORREGGERE, f"Manca il {nome}", f"Il contratto ha il {nome} {attesi[0]}, l'atto non lo riporta", atteso=attesi[0]))
    if c is None:
        return controllo("codici", NON_FATTO, SENZA_CONTRATTO), r
    return _chiudi("codici", r, "" if c.cig else "Il contratto in AURA non ha un CIG")


# --- importi ---------------------------------------------------------------------------------------------------

_IMPORTO_CONTRATTO = re.compile(
    r"(?:importo\s+(?:netto\s+)?(?:contrattuale|(?:complessivo\s+)?del\s+contratto|(?:complessivo\s+)?dell['’]\s?affidamento)|contratto\s+(?:dell['’]\s?importo|di\s+importo))",
    re.IGNORECASE)  # fmt: skip


def importi(a: Atto) -> Esito:
    if a.contratto is None:
        return controllo("importi", NON_FATTO, SENZA_CONTRATTO), []
    atteso = a.contratto.importo
    if atteso is None:
        return controllo("importi", NON_FATTO, "Il contratto in AURA non ha l'importo"), []
    trovati, r = importi_nel_testo(a.testo), []
    for m in _IMPORTO_CONTRATTO.finditer(a.testo):
        p = next((p for p in trovati if 0 <= p.inizio - m.end() <= 90 and not re.search(r"[;\n]|\.\s", a.testo[m.end() : p.inizio])), None)
        if p and p.valore != atteso:
            r.append(a.rilievo("importi", BLOCCANTE, "Importo diverso da quello del contratto", f"Nell'atto {p.testo} €, nel contratto {euro(atteso)} €",
                               (p.inizio, p.fine), atteso=euro(atteso), da=p.testo, a=euro(atteso)))  # fmt: skip
    if not trovati:
        return controllo("importi", NON_APPLICABILE, "L'atto non riporta importi"), []
    if not r and not any(p.valore == atteso for p in trovati):
        r.append(a.rilievo("importi", DA_VALUTARE, "L'importo del contratto non compare", f"In AURA è {euro(atteso)} €: controlla che gli importi dell'atto siano altri",
                           atteso=euro(atteso)))  # fmt: skip
    return _chiudi("importi", r)


# --- nomi ----------------------------------------------------------------------------------------------------------

_FORME = re.compile(r"\b(?:s\.?\s?r\.?\s?l\.?\s?s?|s\.?\s?p\.?\s?a|s\.?\s?n\.?\s?c|s\.?\s?a\.?\s?s|soc(?:ieta)?\.?\s?coop(?:erativa)?|societa|unipersonale|impresa|ditta)\b\.?", re.IGNORECASE)
_RUP = re.compile(r"\bR\.?U\.?P\.?\b|responsabile\s+unico", re.IGNORECASE)
_TITOLI = {"ing", "arch", "geom", "dott", "dottssa", "dr", "p", "i", "per", "ind", "avv"}


def _nome(t: str) -> str:
    from common.ricerca import normalizza as senza_accenti

    return " ".join(re.findall(r"\w+", _FORME.sub(" ", senza_accenti(t))))


def nomi(a: Atto) -> Esito:
    if a.contratto is None:
        return controllo("nomi", NON_FATTO, SENZA_CONTRATTO), []
    testo, r, note = f" {_nome(a.testo)} ", [], []
    operatori = [o for o in a.contratto.operatori if _nome(o)]
    if not operatori:
        note.append("il contratto non ha l'operatore")
    elif not any(f" {_nome(o)} " in testo for o in operatori):
        r.append(a.rilievo("nomi", DA_CORREGGERE, "L'operatore del contratto non compare", f"In AURA è «{operatori[0]}»: nell'atto manca o è scritto in modo diverso",
                           atteso=operatori[0]))  # fmt: skip
    if m := _RUP.search(a.testo):
        parole = [p for p in _nome(a.contratto.rup or "").split() if p not in _TITOLI and len(p) > 1]
        if not parole:
            note.append("il contratto non ha il RUP")
        elif not all(f" {p} " in testo for p in parole):
            r.append(a.rilievo("nomi", DA_CORREGGERE, "Il RUP del contratto non compare", f"L'atto cita il RUP, ma non «{a.contratto.rup}»", m.span(), atteso=a.contratto.rup))
    if note and not operatori:
        return controllo("nomi", NON_FATTO, "; ".join(note).capitalize()), r
    return _chiudi("nomi", r, "; ".join(note).capitalize())


# --- date ---------------------------------------------------------------------------------------------------------------

_INIZIO = re.compile(r"\b(?:a\s+)?decorre(?:nza|re)\b|\bdata\s+di\s+(?:inizio|avvio|consegna)\b|\binizio\s+del\s+contratto\b", re.IGNORECASE)
_FINE = re.compile(r"\bdata\s+di\s+(?:fine|scadenza|ultimazione)\b|\bscadenza\s+(?:del\s+contratto|contrattuale)\b|\bfine\s+del\s+contratto\b", re.IGNORECASE)


def _dopo(m: re.Match, trovate: list[Punto], testo: str, entro: int = 60) -> Punto | None:
    return next((p for p in trovate if 0 <= p.inizio - m.end() <= entro and not re.search(r"[;\n]", testo[m.end() : p.inizio])), None)


def date_(a: Atto) -> Esito:
    trovate, r = date_nel_testo(a.testo), []
    for p in trovate:
        if p.valore is None:
            r.append(a.rilievo("date", DA_CORREGGERE, "Data inesistente", f"«{p.testo}» non è una data del calendario", (p.inizio, p.fine)))
    c = a.contratto
    if c is None:
        return controllo("date", NON_FATTO, SENZA_CONTRATTO), r
    if c.determina_numero and c.determina_data:
        numero = re.escape(re.sub(r"\D.*$", "", c.determina_numero.strip()) or c.determina_numero.strip())
        for m in re.finditer(rf"\b(?:determin\w+|provvedimento|atto)\b[^\n;]{{0,40}}?\bn(?:\.|°|umero)?\s*{numero}(?!\d)", a.testo, re.IGNORECASE):
            p = _dopo(m, trovate, a.testo, 20)
            if p and p.valore and p.valore != c.determina_data:
                r.append(a.rilievo("date", DA_CORREGGERE, "Data della determina diversa", f"In AURA la determina n. {c.determina_numero} è del {data_it(c.determina_data)}",
                                   (p.inizio, p.fine), atteso=data_it(c.determina_data), da=p.testo, a=data_it(c.determina_data)))  # fmt: skip
    for espressione, atteso, nome in ((_INIZIO, c.inizio, "inizio"), (_FINE, c.fine, "fine")):
        for m in espressione.finditer(a.testo) if atteso else ():
            p = _dopo(m, trovate, a.testo)
            if p and p.valore and p.valore != atteso:
                r.append(a.rilievo("date", DA_CORREGGERE, f"Data di {nome} diversa da quella del contratto", f"Nell'atto {data_it(p.valore)}, in AURA {data_it(atteso)}",
                                   (p.inizio, p.fine), atteso=data_it(atteso), da=p.testo, a=data_it(atteso)))  # fmt: skip
    return _chiudi("date", r, "" if c.inizio or c.fine or c.determina_data else "Il contratto in AURA non ha date: controllate solo le date inesistenti")


# --- somme, IVA, lettere ---------------------------------------------------------------------------------------------------

_IVA = re.compile(r"\bI\.?V\.?A\.?\s*(?:\(?\s*(?:al(?:l['’])?|del)?\s*)?(\d{1,2}(?:,\d{1,2})?)\s*%\)?", re.IGNORECASE)
_LETTERE = re.compile(r"\(\s*(?:diconsi\s+)?(?:euro\s+)?([a-zàèéìòù\s]+?)\s*(?:[/,]\s*(\d{2}))\s*(?:euro)?\s*\)", re.IGNORECASE)
_TOTALE = re.compile(r"\b(?:totale|complessiv\w+|per\s+un\s+totale)\b", re.IGNORECASE)


def _capoversi(testo: str) -> list[tuple[int, int]]:
    return [m.span() for m in re.finditer(r"[^\n]+", testo)]


def conti(a: Atto) -> Esito:
    """Imponibile × aliquota, imponibile più IVA, somma delle righe di un elenco, importo in cifre e in lettere."""
    trovati, r = importi_nel_testo(a.testo), []
    if not trovati:
        return controllo("conti", NON_APPLICABILE, "L'atto non riporta importi"), []
    fatti = 0
    righe = []
    for inizio, fine in _capoversi(a.testo):
        qui = [p for p in trovati if inizio <= p.inizio < fine]
        righe.append((inizio, fine, qui))
        for m in _IVA.finditer(a.testo, inizio, fine):
            base = next((p for p in reversed(qui) if p.fine <= m.start()), None)
            imposta = next((p for p in qui if 0 <= p.inizio - m.end() <= 40), None)
            if base is None or imposta is None or _TOTALE.search(a.testo[m.end() : imposta.inizio]):
                continue
            fatti += 1
            giusta = (base.valore * Decimal(m[1].replace(",", ".")) / 100).quantize(CENT)
            if abs(giusta - imposta.valore) > TOLLERANZA_IVA:
                r.append(a.rilievo("conti", BLOCCANTE, "IVA sbagliata", f"Il {m[1]}% di {euro(base.valore)} € è {euro(giusta)} €, nell'atto {imposta.testo} €",
                                   (imposta.inizio, imposta.fine), atteso=euro(giusta), da=imposta.testo, a=euro(giusta)))  # fmt: skip
            totale = next((p for p in qui if p.inizio >= imposta.fine and _TOTALE.search(a.testo[imposta.fine : p.inizio])), None)
            if totale and abs(base.valore + imposta.valore - totale.valore) > TOLLERANZA_IVA:
                somma = euro(base.valore + imposta.valore)
                r.append(a.rilievo("conti", BLOCCANTE, "Totale sbagliato", f"{euro(base.valore)} € più {euro(imposta.valore)} € fa {somma} €, nell'atto {totale.testo} €",
                                   (totale.inizio, totale.fine), atteso=somma, da=totale.testo, a=somma))  # fmt: skip
        for p in qui:
            m = _LETTERE.match(a.testo, p.fine + len(re.match(r"\s*(?:€|euro)?\s*", a.testo[p.fine : p.fine + 8], re.IGNORECASE)[0]))
            if not m:
                continue
            fatti += 1
            giuste = in_lettere(p.valore)
            if re.sub(r"\s", "", m[1]).lower().replace("é", "e") != giuste.split("/")[0].replace("é", "e") or m[2] != giuste.split("/")[1]:
                r.append(a.rilievo("conti", BLOCCANTE, "Cifre e lettere diverse", f"{p.testo} € in lettere è «{giuste}», nell'atto «{m[1].strip()}/{m[2]}»", m.span(),
                                   atteso=giuste))  # fmt: skip
    r += (somme := _somme(a, righe))[0]
    return _chiudi("conti", r, f"Conti controllati: {fatti + somme[1]}" if fatti + somme[1] else "Nell'atto non ci sono conti da rifare")


def _somme(a: Atto, righe: list[tuple[int, int, list[Punto]]]) -> tuple[list[dict[str, Any]], int]:
    """Un elenco di almeno due righe con un importo ciascuna, chiuso da una riga «Totale»."""
    r, voci, fatti = [], [], 0
    for inizio, fine, qui in righe:
        testo = a.testo[inizio:fine].strip(" |*-•\t")
        if re.fullmatch(r"[\s|:\-–]*", testo):  # riga di separazione di una tabella
            continue
        if len(qui) == 1 and re.match(r"(?:totale|somma(?:no)?)\b(?!\s+(?:generale|complessivo)?\s*con)", testo, re.IGNORECASE):
            if len(voci) >= 2:
                fatti += 1
                somma = sum(p.valore for p in voci)
                if abs(somma - qui[0].valore) > TOLLERANZA_IVA:
                    r.append(a.rilievo("conti", BLOCCANTE, "Somma sbagliata", f"Le {len(voci)} voci sopra fanno {euro(somma)} €, nell'atto {qui[0].testo} €",
                                       (qui[0].inizio, qui[0].fine), atteso=euro(somma), da=qui[0].testo, a=euro(somma)))  # fmt: skip
            voci = [qui[0]]  # un totale può essere la prima voce del conto successivo (imponibile, IVA, totale)
        elif len(qui) == 1 and a.testo[qui[0].fine : fine].strip(" |*€.;,)\t").lower() in ("", "euro"):
            voci.append(qui[0])
        else:
            voci = []
    return r, fatti


# --- parti vuote -----------------------------------------------------------------------------------------------------------------

_VUOTI = re.compile(r"_{3,}|\.{5,}|\bX{3,}\b|\[\s*(?:da\s+(?:compilare|completare|inserire)|inserire|completare|omissis\s*\?)[^\]\n]{0,80}\]|\bda verificare\s*:|"
                    r"\bn\.\s*(?:del\b\s*(?=$|\n|_|\.{2})|/)", re.IGNORECASE)  # fmt: skip
_FUORI = re.compile(r"…{2,}")  # dato che si assegna dopo (numero dell'atto), scritto dal modello di AURA


def vuoti(a: Atto) -> Esito:
    r = []
    for espressione in (SEGNAPOSTO, NON_COMPILATO):
        for m in espressione.finditer(a.testo):
            r.append(a.rilievo("vuoti", BLOCCANTE, "Dato mancante", f"Il campo «{m[1]}» non è compilato", m.span()))
    for m in _VUOTI.finditer(a.testo):
        r.append(a.rilievo("vuoti", BLOCCANTE, "Parte vuota", "Il testo ha uno spazio da compilare", m.span()))
    for x in a.mancanze:
        r.append(a.rilievo("vuoti", BLOCCANTE, "Dato obbligatorio mancante", x))
    if not a.testo.strip():
        r.append(a.rilievo("vuoti", BLOCCANTE, "Atto vuoto", "Non c'è testo"))
    dopo = len(_FUORI.findall(a.testo))
    return _chiudi("vuoti", r, f"{dopo} dati si assegnano dopo (numero dell'atto e simili)" if dopo else "")


# --- allegati ---------------------------------------------------------------------------------------------------------------------------

_ALLEGATO = re.compile(r"\b(?:allegat[oi]|all\.)\s+(?:n\.?\s*|sub\s+)?[«“\"']?([A-Z](?!\w|\.\d)|\d{1,2}(?![\w/]|[.,]\d))[»”\"']?", re.IGNORECASE)
_DI_UNA_NORMA = re.compile(r"\s*(?:,\s*)?(?:al|del|dell['’]|alla|della)\s*(?:d\.?\s?lgs|decreto|codice|regolamento|direttiva|d\.?\s?p\.?\s?r|d\.?\s?m\b|legge|l\.)", re.IGNORECASE)
_ELENCO = re.compile(r"^\W{0,4}(?:elenco\s+(?:degli\s+)?allegati|allegati)\s*:?", re.IGNORECASE | re.MULTILINE)


def allegati(a: Atto) -> Esito:
    """Gli allegati indicati con una lettera o un numero, cercati fra i file del fascicolo e nell'elenco in fondo all'atto."""
    citati: dict[str, re.Match] = {}
    inizio_elenco = max((m.start() for m in _ELENCO.finditer(a.testo) if m.start() > len(a.testo) // 2), default=None)
    elencati = {m[1].upper() for m in _ALLEGATO.finditer(a.testo, inizio_elenco)} if inizio_elenco is not None else set()
    for m in _ALLEGATO.finditer(a.testo, 0, inizio_elenco if inizio_elenco is not None else len(a.testo)):
        if m[1].islower() and not m[1].isdigit() or _DI_UNA_NORMA.match(a.testo, m.end()):
            continue
        citati.setdefault(m[1].upper(), m)
    if not citati:
        return controllo("allegati", NON_APPLICABILE, "L'atto non cita allegati numerati"), []
    if a.allegati_noti is None:
        return controllo("allegati", NON_FATTO, f"Citati: {', '.join(sorted(citati))}. AURA non sa quali file accompagnano l'atto: indicali e ripeti il controllo"), []
    r = []
    for sigla, m in citati.items():
        nome = re.compile(rf"(?:^|[^a-z])(?:allegato|all)[\s._\-]*(?:n[.\s]*)?0?{re.escape(sigla.lower())}(?![a-z0-9])")
        if any(nome.search(x.lower()) or x.strip().lower() == sigla.lower() for x in a.allegati_noti):
            continue
        elencato = sigla in elencati
        r.append(a.rilievo("allegati", DA_CORREGGERE, f"Allegato {sigla} non trovato",
                           f"L'atto cita l'allegato {sigla}{', che è nell’elenco finale' if elencato else ''}, ma non c'è un file con questo nome", m.span()))  # fmt: skip
    return _chiudi("allegati", r, f"Citati: {', '.join(sorted(citati))}")


DETERMINISTICI = (codici, importi, nomi, date_, conti, vuoti, allegati)


# --- premesse e dispositivo --------------------------------------------------------------------------------------------------------------------

_FORMULA = r"(?:DETERMINA|DELIBERA|DECRETA|DISPONE|ORDINA|AUTORIZZA|D\sE\sT\sE\sR\sM\sI\sN\sA)"
# la formula da sola nella riga, o seguita dal testo («DETERMINA di affidare»), ma non nel titolo («DETERMINA N. 12», «DETERMINA DIRIGENZIALE»)
_DISPOSITIVO = re.compile(rf"^\W{{0,4}}{_FORMULA}(?:\W{{0,4}}$|\b(?!\s+(?:[nN][.°]|[A-Z]{{2}})))", re.MULTILINE)


def dividi(testo: str) -> tuple[str, str] | None:
    """(premesse, dispositivo) alla riga con la sola formula; None se l'atto non ha un dispositivo."""
    m = _DISPOSITIVO.search(testo)
    return (testo[: m.start()].strip(), testo[m.end() :].strip()) if m else None
