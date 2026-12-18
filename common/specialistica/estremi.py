"""Estremi degli atti citati in un titolo o in un collegamento (raccoglitore «portali», 18/12/2026).

Le pagine dei portali tematici (ministeri, Vigili del fuoco, Regione...) elencano gli atti con titoli
come «D.M. 22 gennaio 2008, n. 37», «DLgs 81/2008», «Decreto 3 agosto 2015 – Codice di prevenzione
incendi», «Legge regionale 30 luglio 2015, n. 13», «Direttiva (UE) 2024/1275». Da questi titoli (e dai
collegamenti a Normattiva o a EUR-Lex, quando la pagina li usa) si ricavano **solo gli estremi**: tipo,
data, numero e anno, con la URN NIR per gli atti dello Stato da cercare su Normattiva e il numero CELEX
per gli atti dell'Unione. Riconoscimento deterministico (espressioni regolari), nessun modello.

Lo stesso riconoscitore, in forma autonoma, è in deploy/manutenzione/inventario_technodb.py.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from urllib.parse import unquote

from common.normattiva.urn import Urn

MESI = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
    "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
    "gen": 1, "feb": 2, "mar": 3, "apr": 4, "mag": 5, "giu": 6, "lug": 7, "ago": 8,
    "set": 9, "sett": 9, "ott": 10, "nov": 11, "dic": 12,
}  # fmt: skip
NOMI_MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
             "ottobre", "novembre", "dicembre"]  # fmt: skip


@dataclass(frozen=True)
class Tipo:
    codice: str  # tipo degli elenchi dell'assistente (common/specialistica/formato.py)
    sigla: str  # sigla per i nomi dei file dell'archivio e per la citazione
    citazione: str  # forma abbreviata della citazione
    urn: str | None = None  # tipo leggibile per Urn.per_tipo (atti dello Stato su Normattiva)
    categoria: str = "norma"  # norma | documento


# (espressione del tipo, Tipo). L'ordine conta: le forme più lunghe prima delle più corte.
_TIPI: list[tuple[str, Tipo]] = [
    (r"legge\s+costituzionale", Tipo("legge", "LCOST", "L. cost.", "legge costituzionale")),
    (r"legge\s+regionale|l\.\s?r\.|l\.r(?=\s)|lr(?=[\s_.\-]*(?:n|\d))", Tipo("legge_regionale", "LR", "L.R.")),
    (r"regolamento\s+regionale|r\.\s?r\.(?=\s*(?:n|\d))|rr(?=[\s_.\-]*\d)", Tipo("regolamento_regionale", "RR", "R.R.")),
    (r"decreto\s+legislativo|d\.?\s?lgs\.?|dlgs|d\.?\s?l\.?\s?vo|dlvo", Tipo("decreto_legislativo", "DLGS", "D.Lgs.",
                                                                          "decreto legislativo")),
    (r"decreto[\s-]+legge|d\.\s?l\.(?=\s*(?:n|\d))|dl(?=[\s_.\-]*\d)", Tipo("decreto_legge", "DL", "D.L.", "decreto-legge")),
    (r"decreto\s+del\s+presidente\s+della\s+repubblica|d\.?\s?p\.?\s?r\.?|dpr",
     Tipo("dpr", "DPR", "D.P.R.", "decreto del presidente della repubblica")),
    (r"decreto\s+del\s+presidente\s+del\s+consiglio(?:\s+dei\s+ministri)?|d\.?\s?p\.?\s?c\.?\s?m\.?|dpcm",
     Tipo("dpcm", "DPCM", "D.P.C.M.", "decreto del presidente del consiglio dei ministri")),
    (r"decreto\s+interministeriale|d\.\s?i\.(?=\s*\d)|d\.?\s?i\.?\s?m\.(?=\s*\d)|dim(?=[\s_.\-]*\d)",
     Tipo("di", "DI", "D.I.", "decreto interministeriale")),
    (r"decreto\s+ministeriale|decreto\s+(?:del\s+)?ministr[oi]|d\.\s?m\.|dm(?=[\s_.\-]*\d)|ddmm",
     Tipo("dm", "DM", "D.M.", "decreto ministeriale")),
    (r"decreto\s+direttoriale|d\.\s?d\.(?=\s*\d)", Tipo("prassi", "DD", "D.D.", categoria="documento")),
    (r"regio\s+decreto|r\.\s?d\.(?=\s*\d)|rd(?=[\s_.\-]*\d)", Tipo("regio_decreto", "RD", "R.D.", "regio decreto")),
    (r"deliberazione\s+(?:della\s+)?giunta\s+regionale|delibera\s+(?:di\s+)?giunta(?:\s+regionale)?|d\.?\s?g\.?\s?r\.?(?=[\s_.\-]*(?:n|\d))",
     Tipo("dgr", "DGR", "D.G.R.")),
    (r"lettera\s+circolare|l\.\s?c\.(?=\s*(?:n|prot|\d))", Tipo("circolare", "LC", "Lettera circolare",
                                                              categoria="documento")),
    (r"circolare|circ\.(?=\s*(?:n|\d))", Tipo("circolare", "CIRC", "Circolare", categoria="documento")),
    (r"direttiva(?:\s+\(?(?:ue|ce|cee)\)?)?|dir\.\s?\(?(?:ue|ce)\)?", Tipo("direttiva_ue", "DIR", "Direttiva")),
    (r"regolamento\s+(?:delegato\s+|di\s+esecuzione\s+)?\(?(?:ue|ce|cee)\)?|reg\.\s?\(?(?:ue|ce)\)?",
     Tipo("regolamento_ue", "REG", "Regolamento")),
    (r"decreto(?=\s+\d)", Tipo("dm", "DM", "D.M.", "decreto ministeriale")),  # «Decreto 3 agosto 2015»
    (r"legge|l\.(?=\s*\d)|l(?=[\s_]\d)", Tipo("legge", "L", "L.", "legge")),
    (r"uni\s+en\s+iso|uni\s+en|uni\s+iso|uni|cei\s+en|cei", Tipo("norma_tecnica", "UNI", "")),
]
_TIPI_RE = [(re.compile(rf"(?<![a-z0-9])(?:{rx})(?![a-z])", re.IGNORECASE), t) for rx, t in _TIPI]

_MESI_RX = "|".join(sorted(MESI, key=len, reverse=True))
_DATA_ESTESA = re.compile(rf"(?<!\d)(\d{{1,2}})\s*(?:°|º)?\s+({_MESI_RX})\.?\s+(\d{{4}}|\d{{2}})(?!\d)", re.IGNORECASE)
_DATA_NUM = re.compile(r"(?<!\d)(\d{1,2})[-./ ](\d{1,2})[-./ ](\d{4}|\d{2})(?!\d)")
_DATA_ISO = re.compile(r"(?<!\d)((?:19|20)\d{2})[-./](\d{2})[-./](\d{2})(?!\d)")
_NUMERO_N = re.compile(r"(?:\bn\.?|\bnr\.?|\bnum\.?|\bnumero|\bn°)\s*(\d{1,5})"
                       r"(?:\s*/\s*((?:19|20)\d{2}|\d{2})(?!\d)|\s+del(?:l')?\s*((?:19|20)\d{2})(?!\d))?", re.IGNORECASE)  # fmt: skip
_NUMERO_ANNO = re.compile(r"(?<![\d/.-])(\d{1,5})(?:\s*[/-]\s*((?:19|20)\d{2}|\d{2})|\s+(?:del(?:l')?\s*)?((?:19|20)\d{2}))"
                          r"(?![\d/.-])", re.IGNORECASE)  # fmt: skip
_NUMERO_SOLO = re.compile(r"^\s*[,:]?\s*(?:n\.?\s*)?(\d{1,5})(?![\d/.-])", re.IGNORECASE)
_NUMERO_UE = re.compile(r"(?<!\d)(\d{1,5})\s*[/ -]\s*(\d{1,5})(?:\s*/\s*(ue|ce|cee))?", re.IGNORECASE)
_NT_CODICE = re.compile(r"((?:uni|cei)(?:\s+(?:en|iso|ts|tr|cei))*)\s*[-_ ]?\s*(\d{2,5}(?:[-_.:]\d{1,4})*)", re.IGNORECASE)
_URN = re.compile(r"urn:nir:[a-z0-9.+]+:[a-z.]+:\d{4}(?:-\d{2}-\d{2})?(?:;[\w-]+)?", re.IGNORECASE)
_CELEX = re.compile(r"celex[:=](\d{5}[a-z]\d{4}(?:\(\d+\))?)", re.IGNORECASE)


@dataclass
class Estremi:
    tipo: Tipo
    data: str | None = None  # aaaa-mm-gg
    anno: str | None = None
    numero: str | None = None
    urn: str | None = None  # atti dello Stato (Normattiva)
    celex: str | None = None  # atti dell'Unione (EUR-Lex)
    testo: str = ""  # parte del titolo riconosciuta
    da_collegamento: bool = False

    @property
    def completi(self) -> bool:
        """Estremi sufficienti per identificare l'atto: data completa o numero con anno."""
        return bool(self.data or (self.numero and self.anno) or self.urn or self.celex)

    def citazione(self) -> str:
        """Es. «D.M. 22 gennaio 2008, n. 37», «L.R. n. 24/2017», «Direttiva (UE) 2024/1275»."""
        t = self.tipo
        if t.codice == "norma_tecnica":
            return self.numero or self.testo
        if t.codice in ("direttiva_ue", "regolamento_ue"):
            if not (self.anno and self.numero):
                return self.testo or t.citazione
            if int(self.anno) >= 2015:  # dal 2015 numerazione unica (UE) anno/numero
                return f"{t.citazione} (UE) {self.anno}/{self.numero}"
            if t.codice == "regolamento_ue":
                return f"{t.citazione} (CE) n. {self.numero}/{self.anno}"
            return f"{t.citazione} {self.anno}/{self.numero}"
        parti = [t.citazione]
        if self.data:
            g = date.fromisoformat(self.data)
            parti.append(f"{g.day} {NOMI_MESI[g.month - 1]} {g.year}")
            if self.numero:
                parti[-1] += f", n. {self.numero}"
        elif self.numero and self.anno:
            parti.append(f"n. {self.numero}/{self.anno}")
        elif self.numero:
            parti.append(f"n. {self.numero}")
        return " ".join(parti)


def _anno4(a: str) -> int:
    n = int(a)
    if len(a) == 4:
        return n
    return 1900 + n if n >= 40 else 2000 + n


def _data_valida(a: int, m: int, g: int) -> str | None:
    try:
        d = date(a, m, g)
    except ValueError:
        return None
    return d.isoformat() if 1861 <= d.year <= date.today().year + 1 else None


def normalizza(testo: str) -> str:
    t = unicodedata.normalize("NFKC", testo or "")
    t = t.replace("_", " ").replace("+", " ").replace("\u2019", "'")
    return re.sub(r"\s+", " ", t).strip()


def _trova_data(s: str) -> tuple[str | None, int, int]:
    """(data ISO, inizio, fine) della prima data nel testo."""
    trovate = []
    for m in _DATA_ESTESA.finditer(s):
        if iso := _data_valida(_anno4(m.group(3)), MESI[m.group(2).lower()], int(m.group(1))):
            trovate.append((m.start(), iso, m.end()))
    for m in _DATA_ISO.finditer(s):
        if iso := _data_valida(int(m.group(1)), int(m.group(2)), int(m.group(3))):
            trovate.append((m.start(), iso, m.end()))
    for m in _DATA_NUM.finditer(s):
        if iso := _data_valida(_anno4(m.group(3)), int(m.group(2)), int(m.group(1))):
            trovate.append((m.start(), iso, m.end()))
    if not trovate:
        return None, -1, -1
    inizio, iso, fine = min(trovate)
    return iso, inizio, fine


def _e_anno(x: str) -> bool:
    return len(x) == 4 and 1950 <= int(x) <= date.today().year + 1


def _celex(tipo: Tipo, anno: str, numero: str) -> str:
    return f"3{anno}{'L' if tipo.codice == 'direttiva_ue' else 'R'}{int(numero):04d}"


def da_collegamento(url: str) -> Estremi | None:
    """Estremi da un collegamento a Normattiva (URN) o a EUR-Lex (CELEX)."""
    u = unquote(url or "")
    if m := _URN.search(u):
        try:
            urn = Urn.parse(m.group(0).lower())
        except ValueError:
            return None
        tipo = _PER_DENOMINAZIONE.get(urn.denominazione)
        if tipo is None:
            return None
        data = urn.data if len(urn.data) == 10 else None
        return Estremi(tipo, data, urn.data[:4], urn.numero, str(urn), testo=m.group(0), da_collegamento=True)
    if m := _CELEX.search(u):
        celex = m.group(1).upper()
        tipo = _TIPO["DIR"] if celex[5] == "L" else _TIPO["REG"] if celex[5] == "R" else None
        if tipo is None:
            return None
        return Estremi(tipo, None, celex[1:5], str(int(celex[6:10])), celex=celex, testo=m.group(0),
                       da_collegamento=True)  # fmt: skip
    return None


# tipo per sigla (la prima voce con quella sigla) e per denominazione della URN
_TIPO = {}
for _rx, _t in _TIPI:
    _TIPO.setdefault(_t.sigla, _t)
_PER_DENOMINAZIONE = {
    "legge": _TIPO["L"], "legge.costituzionale": _TIPO["LCOST"], "decreto.legislativo": _TIPO["DLGS"],
    "decreto.legge": _TIPO["DL"], "decreto.del.presidente.della.repubblica": _TIPO["DPR"],
    "decreto.del.presidente.del.consiglio.dei.ministri": _TIPO["DPCM"], "decreto": _TIPO["DM"],
    "regio.decreto": _TIPO["RD"],
}  # fmt: skip


def riconosci(testo: str) -> Estremi | None:
    """Estremi del primo atto citato nel testo, o None se il testo non cita un atto riconoscibile."""
    s = normalizza(testo)
    migliore = None
    for rx, tipo in _TIPI_RE:
        m = rx.search(s)
        if m and (migliore is None or m.start() < migliore[0].start()):
            migliore = (m, tipo)
    if migliore is None:
        return None
    m, tipo = migliore
    coda = s[m.end(): m.end() + 80]

    if tipo.codice == "norma_tecnica":
        n = _NT_CODICE.match(s[m.start():])
        if not n:
            return None
        sigla = re.sub(r"\s+", " ", n.group(1).upper())
        anno = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", s[n.end(): n.end() + 12])
        return Estremi(tipo, None, anno.group(1) if anno else None, f"{sigla} {n.group(2).replace('_', '-')}",
                       testo=n.group(0))  # fmt: skip

    if tipo.codice in ("direttiva_ue", "regolamento_ue"):
        u = _NUMERO_UE.search(coda[:30])
        if not u:
            return None
        a, b = u.group(1), u.group(2)
        anno, numero = (b, a) if _e_anno(b) and not _e_anno(a) else (a, b)
        if not _e_anno(anno):
            return None
        return Estremi(tipo, None, anno, str(int(numero)), celex=_celex(tipo, anno, numero),
                       testo=s[m.start(): m.end() + u.end()])  # fmt: skip

    data, d_ini, d_fine = _trova_data(coda)
    if data is None:
        prima, _, _ = _trova_data(s[: m.start()])  # «2008-04-09 DLgs 81»
        if prima:
            data, d_ini, d_fine = prima, -1, -1
    numero = anno = None
    if n := _NUMERO_N.search(coda):
        numero = n.group(1)
        if n.group(2) or n.group(3):
            anno = str(_anno4(n.group(2) or n.group(3)))
    else:
        for cand in _NUMERO_ANNO.finditer(coda):
            if d_ini >= 0 and d_ini <= cand.start() < d_fine:
                continue  # pezzo della data già trovata
            numero, anno = cand.group(1), str(_anno4(cand.group(2) or cand.group(3)))
            break
        else:
            if data and (solo := _NUMERO_SOLO.match(coda)) and not (d_ini >= 0 and d_ini <= solo.start(1) < d_fine):
                numero = solo.group(1)
    if data:
        anno = data[:4]
    if numero:
        numero = numero.lstrip("0") or numero
    if not (data or numero):
        return None
    fine = max([x for x in (d_fine, n.end() if n else -1) if x >= 0] or [0])
    e = Estremi(tipo, data, anno, numero, testo=s[m.start(): m.end() + fine].strip())
    if tipo.urn and (data or anno):
        # gli atti senza numero (decreti ministeriali) si cercano per data; con il solo anno serve il numero
        if numero or data:
            try:
                e.urn = str(Urn.per_tipo(tipo.urn, data or anno, numero or "")).rstrip(";")
            except ValueError:
                e.urn = None
            if e.urn and not numero:
                e.urn = e.urn.split(";")[0]
            if e.urn and not data and not numero:
                e.urn = None
    return e


def estremi(testo: str, url: str | None = None) -> Estremi | None:
    """Estremi dal collegamento (URN o CELEX, più affidabili) o, in mancanza, dal titolo."""
    return (da_collegamento(url) if url else None) or riconosci(testo)
