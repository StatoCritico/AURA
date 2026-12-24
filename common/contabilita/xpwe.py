"""Lettore e scrittore del formato XPWE di PriMus (tracciato pubblico ACCA 5.05, 23/12/2026).

Il file porta l'elenco prezzi e le voci del computo o della contabilità con le misure; NON porta SAL, ribasso, ritenute,
anticipazione né certificati: quelli li indica l'utente. `leggi` non corregge nulla e segnala in `avvisi` ciò che non
torna; `scrivi` crea sempre un file nuovo, con gli identificativi rinumerati da 1.

Regole riscontrate sui file di PriMus: una riga vale il prodotto dei fattori presenti arrotondato ai decimali della
quantità (di norma 2), la voce è la somma delle righe, l'importo è quantità × prezzo al centesimo; con unità di misura
«%» il prezzo è diviso per 100. Il numero di una voce è la sua posizione nel file, non l'identificativo.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, DecimalException, InvalidOperation, localcontext

from lxml import etree

from common.contabilita.numeri import ZERO, cent, somma

LISTINO, COMPUTO, CONTABILITA = "listino", "computo", "contabilita"
TIPI = {"0": LISTINO, "1": COMPUTO, "2": CONTABILITA}
# flags delle voci di elenco (VoceElenco) e di computo (VoceComputo)
SOLO_DESCRIZIONE, ANALISI, SICUREZZA = 1 << 10, 1 << 17, 1 << 27  # il bit 27 non è nel tracciato: lo usano i programmi
PROVVISORIA_INSERITA, PROVVISORIA_DETRATTA, VEDI_VOCE = 1 << 4, 1 << 5, 1 << 15
NEGATIVA, PARZIALE = 1 << 0, 1 << 1  # delle righe di misura
ESTENSIONI = (".xpwe", ".xml", ".zip")
MASSIMO_DECOMPRESSO = 200 * 1024 * 1024
_DATA_VUOTA = "30/12/1899"
_FATTORI = (("parti", "PartiUguali"), ("lunghezza", "Lunghezza"), ("larghezza", "Larghezza"), ("altezza", "HPeso"))
_GENERALI = (("perc_prezzi", "PercPrezzi"), ("comune", "Comune"), ("provincia", "Provincia"), ("oggetto", "Oggetto"),
             ("committente", "Committente"), ("impresa", "Impresa"), ("parte_opera", "ParteOpera"))  # fmt: skip
_CAPITOLI = ("SuperCapitoli", "Capitoli", "SubCapitoli")
_CATEGORIE = ("SuperCategorie", "Categorie", "SubCategorie")
_NUMERI = {"Divisa": "euro", "ConversioniIN": "lire", "FattoreConversione": "1936.27", "Cambio": "1", "PartiUguali": "8.3|0",
           "Lunghezza": "9.3|0", "Larghezza": "9.3|0", "HPeso": "10.3|0", "Quantita": "11.2|1", "Prezzi": "10.2|1",
           "PrezziTotale": "14.2|1", "ConvPrezzi": "11.2|1", "ConvPrezziTotale": "15.2|1", "IncidenzaPercentuale": "7.3|0",
           "Aliquote": "7.3|0"}  # fmt: skip
_INVALIDI = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_MASSIMO = Decimal(10) ** 15


class XpweNonValido(ValueError):
    """Il file non è un XPWE leggibile: il messaggio è per l'utente."""


# --------------------------------------------------------------------------- struttura


@dataclass
class VoceElenco:
    """Voce dell'elenco prezzi. `capitolo`: (super capitolo, capitolo, sotto capitolo), vuoti se assenti."""

    id: int
    codice: str = ""  # Tariffa
    articolo: str = ""
    descrizione: str = ""  # DesEstesa
    descrizione_ridotta: str = ""
    um: str = ""
    prezzi: list[Decimal | None] = field(default_factory=lambda: [None] * 5)
    sicurezza: Decimal | None = None  # incidenze percentuali sul prezzo; None = non indicata nel file
    manodopera: Decimal | None = None
    materiali: Decimal | None = None
    attrezzature: Decimal | None = None
    capitolo: tuple[str, ...] = ("", "", "")
    tipo: int = 0  # 0 voce, 1 gruppo, 2 sottogruppo
    flags: int = 0
    data: date | None = None
    analisi: dict | None = None  # {"dati": {...}, "righe": [{...}]} con i nomi del tracciato

    @property
    def prezzo(self) -> Decimal | None:
        return self.prezzi[0] if self.prezzi else None

    @property
    def testo(self) -> str:
        return self.descrizione or self.descrizione_ridotta

    @property
    def di_sicurezza(self) -> bool:
        return bool(self.flags & SICUREZZA)


@dataclass
class RigaMisura:
    """Riga di misura. I fattori sono i valori delle formule scritte nei campi `*_testo`; None = fattore assente (vale 1).
    `quantita` ha già il segno; `vedi_voce` è l'id della VoceComputo richiamata."""

    descrizione: str = ""
    parti: Decimal | None = None
    lunghezza: Decimal | None = None
    larghezza: Decimal | None = None
    altezza: Decimal | None = None
    parti_testo: str = ""
    lunghezza_testo: str = ""
    larghezza_testo: str = ""
    altezza_testo: str = ""
    quantita: Decimal | None = None  # dichiarata nel file
    vedi_voce: int | None = None
    segno: int = 1
    flags: int = 0

    @property
    def fattori(self) -> list[Decimal]:
        return [v for v in (self.parti, self.lunghezza, self.larghezza, self.altezza) if v is not None]

    @property
    def parziale(self) -> bool:  # subtotale di stampa: non si somma
        return bool(self.flags & PARZIALE)

    @property
    def commento(self) -> bool:
        return not self.fattori and not self.quantita and self.vedi_voce is None


@dataclass
class VoceComputo:
    """Voce misurata. `voce_id` è VoceElenco.id; `numero` la posizione nel file, da 1 (quella che PriMus stampa)."""

    id: int
    voce_id: int
    quantita: Decimal | None = None
    data: date | None = None
    categorie: tuple[str, ...] = ("", "", "")
    wbs: str = ""
    flags: int = 0
    misure: list[RigaMisura] = field(default_factory=list)
    numero: int = 0


@dataclass
class Gruppo:
    """Capitolo o categoria."""

    nome: str
    descrizione: str = ""
    codice: str = ""


@dataclass
class DocumentoXpwe:
    tipo: str = COMPUTO
    dati_generali: dict[str, str] = field(default_factory=dict)  # comune, provincia, oggetto, committente, impresa, parte_opera
    capitoli: tuple[list[Gruppo], list[Gruppo], list[Gruppo]] = field(default_factory=lambda: ([], [], []))
    categorie: tuple[list[Gruppo], list[Gruppo], list[Gruppo]] = field(default_factory=lambda: ([], [], []))
    elenco: list[VoceElenco] = field(default_factory=list)
    voci: list[VoceComputo] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)
    wbs: list[dict[str, str]] = field(default_factory=list)  # cu, padre, titolo, codice, codice_est
    configurazione: dict[str, str] = field(default_factory=dict)  # PweDGConfigNumeri
    analisi: dict[str, str] = field(default_factory=dict)  # PweDGAnalisi: percentuali delle analisi dei prezzi
    versione: str = ""
    programma: str = ""  # chi ha scritto il file

    def __post_init__(self):
        self._indice: dict[int, VoceElenco] = {}
        self._indice_voci: dict[int, VoceComputo] = {}

    def voce_elenco(self, id_: int) -> VoceElenco | None:
        if len(self._indice) != len(self.elenco):
            self._indice = {}
            for e in self.elenco:
                self._indice.setdefault(e.id, e)
        return self._indice.get(id_)

    def voce_computo(self, id_: int) -> VoceComputo | None:
        if len(self._indice_voci) != len(self.voci):
            self._indice_voci = {}
            for v in self.voci:
                self._indice_voci.setdefault(v.id, v)
        return self._indice_voci.get(id_)

    @property
    def decimali_quantita(self) -> int:
        return _decimali(self.configurazione.get("Quantita"), 2)

    def quantita_riga(self, r: RigaMisura, _visti: frozenset = frozenset()) -> Decimal | None:
        """Quantità ricalcolata dalla riga: prodotto dei fattori (per la voce richiamata, se è un «vedi voce»)."""
        if r.vedi_voce is not None:
            v = self.voce_computo(r.vedi_voce)
            if v is None or v.id in _visti:
                return r.quantita
            base = v.quantita if v.quantita is not None else self.quantita_misure(v, _visti | {v.id})
            if base is None:
                return r.quantita
        elif not r.fattori:
            return r.quantita
        else:
            base = Decimal(1)
        for f in r.fattori:
            base *= f
        base = base.quantize(Decimal(1).scaleb(-self.decimali_quantita), ROUND_HALF_UP)
        return -abs(base) if r.segno < 0 else base

    def quantita_misure(self, v: VoceComputo, _visti: frozenset = frozenset()) -> Decimal | None:
        """Somma delle righe ricalcolate; None se la voce non ha righe con una quantità."""
        righe = [q for r in v.misure if not r.parziale and (q := self.quantita_riga(r, _visti)) is not None]
        return somma(righe) if righe else None

    def quantita(self, v: VoceComputo) -> Decimal | None:
        """Quella dichiarata; se manca, la somma delle misure."""
        return v.quantita if v.quantita is not None else self.quantita_misure(v)

    def importo(self, v: VoceComputo, prezzo: int = 1) -> Decimal | None:
        """Quantità × prezzo (1-5) al centesimo; None se manca la quantità, la voce di elenco o il prezzo."""
        e, q = self.voce_elenco(v.voce_id), self.quantita(v)
        p = e.prezzi[prezzo - 1] if e and len(e.prezzi) >= prezzo else None
        if q is None or p is None:
            return None
        return cent(q * p / 100 if e.um.strip() == "%" else q * p)

    def di_sicurezza(self, v: VoceComputo) -> bool:
        e = self.voce_elenco(v.voce_id)
        return bool(v.flags & SICUREZZA) or bool(e and e.di_sicurezza)

    def totale(self, voci: Iterable[VoceComputo] | None = None) -> Decimal:
        """Somma degli importi arrotondati; le voci senza prezzo o quantità non contano (le segnala controlli.py)."""
        return somma(self.importo(v) for v in (self.voci if voci is None else voci))

    def con_voci(self, voci: list[VoceComputo], elenco_intero: bool = False) -> DocumentoXpwe:
        """Copia con le sole voci indicate e le voci di elenco che usano (o tutto l'elenco)."""
        usate = {v.voce_id for v in voci}
        return replace(self, voci=list(voci), elenco=list(self.elenco) if elenco_intero else self._con_analisi(usate), avvisi=[])

    def con_elenco(self, elenco: list[VoceElenco]) -> DocumentoXpwe:
        """Copia come listino: le voci di elenco indicate e nessuna voce di computo."""
        return replace(self, tipo=LISTINO, voci=[], elenco=self._con_analisi({e.id for e in elenco}), avvisi=[])

    def _con_analisi(self, usate: set[int]) -> list[VoceElenco]:
        da_vedere = list(usate)
        while da_vedere:  # le analisi richiamano altre voci di elenco
            e = self.voce_elenco(da_vedere.pop())
            for r in (e.analisi or {}).get("righe", []) if e else []:
                n = _intero(r.get("IDEP"))
                if n is not None and n > 0 and n not in usate:
                    usate.add(n)
                    da_vedere.append(n)
        return [e for e in self.elenco if e.id in usate]


# --------------------------------------------------------------------------- numeri e formule


def _decimali(formato: str | None, predefinito: int) -> int:
    m = re.match(r"\s*\d+\.(\d)", formato or "")
    return int(m[1]) if m else predefinito


def _intero(t: str | None) -> int | None:
    try:
        return int((t or "").strip())
    except ValueError:
        return None


def numero(t: str | None) -> Decimal | None:
    """Numero del file: decimale con il punto (o la virgola), migliaia separate da spazi. «1.000» è uno."""
    t = re.sub(r"[\s\u00a0\u202f']", "", t or "")
    if not t:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rindex(",") > t.rindex(".") else t.replace(",", "")
    try:
        n = Decimal(t.replace(",", "."))
    except InvalidOperation:
        return None
    return n if n.is_finite() and abs(n) < _MASSIMO else None


_SEGNI = re.compile(r"\d+(?:[.,]\d*)?|[.,]\d+|[-+*/^()]")


def formula(t: str | None) -> Decimal | None:
    """Valore di una formula di misura: numeri, + - * / ^ e parentesi. None se vuota; ValueError se non è una formula."""
    t = re.sub(r"[\s\u00a0\u202f]", "", t or "")
    if not t:
        return None
    if len(t) > 1000:
        raise ValueError("formula troppo lunga")
    t = re.sub(r"(?<=[\d)])[xX×](?=[\d(.,+-])", "*", t).replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")").lstrip("=")
    segni = _SEGNI.findall(t)
    if "".join(segni) != t:
        raise ValueError(f"«{t[:60]}» non è una formula")
    i = 0

    def prossimo() -> str:
        return segni[i] if i < len(segni) else ""

    def valore(v: Decimal) -> Decimal:
        if not v.is_finite() or abs(v) >= _MASSIMO:
            raise ValueError("valore fuori misura")
        return v

    def espressione(livello: int) -> Decimal:
        nonlocal i
        v = termine(livello)
        while prossimo() in ("+", "-"):
            i += 1
            v = valore(v + termine(livello) if segni[i - 1] == "+" else v - termine(livello))
        return v

    def termine(livello: int) -> Decimal:
        nonlocal i
        v = segnato(livello)
        while prossimo() in ("*", "/"):
            i += 1
            v = valore(v * segnato(livello) if segni[i - 1] == "*" else v / segnato(livello))
        return v

    def segnato(livello: int) -> Decimal:
        nonlocal i
        meno = False
        while prossimo() in ("+", "-"):
            meno ^= segni[i] == "-"
            i += 1
        v = potenza(livello)
        return -v if meno else v

    def potenza(livello: int) -> Decimal:
        nonlocal i
        v = atomo(livello)
        if prossimo() == "^":
            i += 1
            e = segnato(livello)
            if abs(e) > 20:
                raise ValueError("esponente troppo grande")
            v = valore(v**e)
        return v

    def atomo(livello: int) -> Decimal:
        nonlocal i
        s = prossimo()
        i += 1
        if s == "(":
            if livello > 30:
                raise ValueError("troppe parentesi")
            v = espressione(livello + 1)
            if prossimo() != ")":
                raise ValueError("parentesi non chiusa")
            i += 1
            return v
        if not s or s in "+-*/^)":
            raise ValueError("formula incompleta")
        return Decimal(s.replace(",", "."))

    try:
        with localcontext() as c:
            c.prec = 28
            v = valore(espressione(0))
    except (DecimalException, ZeroDivisionError) as e:
        raise ValueError("formula senza risultato") from e
    if i != len(segni):
        raise ValueError("formula non valida")
    return v


# --------------------------------------------------------------------------- lettura


def _t(e, nome: str) -> str:
    f = e.find(nome)
    return ("".join(f.itertext()) if len(f) else f.text or "").strip() if f is not None else ""


def _data(t: str) -> date | None:
    m = re.match(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", t)
    if not m or t.startswith(_DATA_VUOTA):
        return None
    try:
        return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        return None


def _decomprimi(contenuto: bytes, massimo: int) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
            nomi = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith((".xpwe", ".xml"))]
            nomi = [i for i in nomi if i.filename.lower().endswith(".xpwe")] or nomi
            if len(nomi) != 1:
                raise XpweNonValido("L'archivio compresso deve contenere un solo file XPWE" if nomi else "L'archivio compresso non contiene file XPWE")
            if nomi[0].flag_bits & 1:
                raise XpweNonValido("L'archivio compresso è protetto da password")
            with z.open(nomi[0]) as f:
                dati = f.read(massimo + 1)
    except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError, RuntimeError) as e:
        raise XpweNonValido("Archivio compresso danneggiato") from e
    if len(dati) > massimo:
        raise XpweNonValido("Il file decompresso è troppo grande")
    return dati


def _radice(contenuto: bytes):
    parser = {"resolve_entities": False, "no_network": True, "load_dtd": False, "huge_tree": False, "remove_comments": True}
    if re.search(rb"<!(DOCTYPE|ENTITY)", contenuto, re.I):
        raise XpweNonValido("Il file contiene una DTD, che un XPWE non ha: non viene letto")
    try:
        r = etree.fromstring(contenuto, etree.XMLParser(**parser))
    except (etree.XMLSyntaxError, ValueError):
        # file scritti da altri programmi: codifica di Windows non dichiarata o caratteri di controllo nel testo
        try:
            testo = contenuto.decode("utf-8-sig")
        except UnicodeDecodeError:
            testo = contenuto.decode("utf-16", "replace") if contenuto[:2] in (b"\xff\xfe", b"\xfe\xff") else contenuto.decode("cp1252", "replace")
        testo = _INVALIDI.sub(" ", re.sub(r"^\s*<\?xml[^>]*\?>", "", testo))
        testo = re.sub(r"&#(x[0-9a-fA-F]+|\d+);", lambda m: " " if _INVALIDI.match(_chr(m[1])) else m[0], testo)
        if re.search(r"<!(DOCTYPE|ENTITY)", testo, re.I):
            raise XpweNonValido("Il file contiene una DTD, che un XPWE non ha: non viene letto") from None
        try:
            r = etree.fromstring(testo.encode(), etree.XMLParser(**parser, encoding="utf-8"))
        except (etree.XMLSyntaxError, ValueError) as e:
            raise XpweNonValido(f"Il file non è un XPWE leggibile (XML non valido alla riga {getattr(e, 'lineno', None) or '?'})") from e
    if r.tag != "PweDocumento":
        raise XpweNonValido("Il file è XML ma non è un XPWE di PriMus: manca «PweDocumento»")
    if r.getroottree().docinfo.doctype:
        raise XpweNonValido("Il file contiene una DTD, che un XPWE non ha: non viene letto")
    return r


def _chr(t: str) -> str:
    n = int(t[1:], 16) if t[0] in "xX" else int(t)
    return chr(n) if n < 0x110000 else "\x00"


def _gruppi(radice, nomi: tuple[str, ...]) -> tuple[tuple, list[dict[int, str]]]:
    elenchi, indici = [], []
    for nome in nomi:
        elenco, indice = [], {}
        for g in radice.iterfind(f"PweDatiGenerali/PweDGCapitoliCategorie/PweDG{nome}/DG{nome}Item"):
            testo = _t(g, "DesSintetica") or _t(g, "DesEstesa")
            n = _intero(g.get("ID"))
            if n is None or not testo:
                continue
            indice.setdefault(n, testo)
            if all(x.nome != testo for x in elenco):
                elenco.append(Gruppo(testo, _t(g, "DesEstesa"), _t(g, "Codice")))
        elenchi.append(elenco)
        indici.append(indice)
    return tuple(elenchi), indici


def _rimandi(e, campi: tuple[str, ...], indici: list[dict[int, str]]) -> tuple[str, ...]:
    return tuple(ind.get(_intero(_t(e, c)) or 0, "") for c, ind in zip(campi, indici, strict=True))


def leggi(contenuto: bytes, massimo: int = MASSIMO_DECOMPRESSO) -> DocumentoXpwe:
    """Documento dal contenuto di un file .xpwe, anche compresso in .zip. XpweNonValido con un messaggio per l'utente."""
    if contenuto[:4] == b"PK\x03\x04":
        contenuto = _decomprimi(contenuto, massimo)
    if len(contenuto) > massimo:
        raise XpweNonValido("Il file è troppo grande")
    if contenuto[:8] == b"AAMVHFSS":
        raise XpweNonValido("Questo è un documento .dcf di PriMus: aprilo in PriMus e salvalo in formato XPWE")
    if not contenuto.strip():
        raise XpweNonValido("Il file è vuoto")
    r = _radice(contenuto)
    doc = DocumentoXpwe(versione=_t(r, "Versione"), programma=" ".join(x for x in (_t(r, "SourceNome"), _t(r, "SourceVersione")) if x))
    tipo = _t(r, "TipoDocumento")
    doc.tipo = TIPI.get(tipo, COMPUTO)
    if tipo not in TIPI:
        doc.avvisi.append(f"Tipo di documento non riconosciuto («{tipo}»): letto come computo")
    generali = r.find("PweDatiGenerali/PweDGProgetto/PweDGDatiGenerali")
    if generali is not None:
        doc.dati_generali = {k: t for k, nome in _GENERALI if (t := _t(generali, nome))}
    for destinazione, percorso in ((doc.configurazione, "PweDGConfigurazione/PweDGConfigNumeri"), (doc.analisi, "PweDGModuli/PweDGAnalisi")):
        nodo = r.find(f"PweDatiGenerali/{percorso}")
        if nodo is not None:
            destinazione.update({x.tag: (x.text or "").strip() for x in nodo if isinstance(x.tag, str)})
    doc.capitoli, ind_cap = _gruppi(r, _CAPITOLI)
    doc.categorie, ind_cat = _gruppi(r, _CATEGORIE)
    for w in r.iterfind("PweDatiGenerali/PweDGWBS/DGWBSItem"):
        doc.wbs.append({"cu": _t(w, "CU"), "padre": _t(w, "CUParent"), "titolo": _t(w, "TITOLO") or _t(w, "Titolo"),
                        "codice": _t(w, "CODICE") or _t(w, "Codice"), "codice_est": _t(w, "CodiceExt")})  # fmt: skip
    usati: set[int] = set()
    for e in r.iterfind("PweMisurazioni/PweElencoPrezzi/EPItem"):
        if len(e):
            doc.elenco.append(_voce_elenco(e, ind_cap, usati, doc.avvisi))
    usati = set()
    for e in r.iterfind("PweMisurazioni/PweVociComputo/VCItem"):
        if len(e):  # i listini possono avere una voce vuota
            doc.voci.append(_voce_computo(e, ind_cat, usati, len(doc.voci) + 1, doc.avvisi))
    if not doc.elenco and not doc.voci:
        doc.avvisi.append("Il file non contiene voci")
    return doc


def _id(e, usati: set[int], avvisi: list[str], cosa: str) -> int:
    n = _intero(e.get("ID"))
    if n is None or n in usati:
        avvisi.append(f"{cosa}: identificativo {'mancante' if n is None else f'{n} ripetuto'} nel file")
        n = min(usati, default=0) - 1 if usati and min(usati) < 0 else -1000
    usati.add(n)
    return n


def _voce_elenco(e, indici, usati, avvisi) -> VoceElenco:
    codice = _t(e, "Tariffa")
    v = VoceElenco(
        id=_id(e, usati, avvisi, f"Voce di elenco «{codice}»"), codice=codice, articolo=_t(e, "Articolo"),
        descrizione=_t(e, "DesEstesa"), descrizione_ridotta=_t(e, "DesRidotta") or _t(e, "DesBreve"), um=_t(e, "UnMisura"),
        prezzi=[numero(_t(e, f"Prezzo{i}")) for i in range(1, 6)],
        sicurezza=numero(_t(e, "IncSIC")), manodopera=numero(_t(e, "IncMDO")), materiali=numero(_t(e, "IncMAT")),
        attrezzature=numero(_t(e, "IncATTR")), capitolo=_rimandi(e, ("IDSpCap", "IDCap", "IDSbCap"), indici),
        tipo=_intero(_t(e, "TipoEP")) or 0, flags=_intero(_t(e, "Flags")) or 0, data=_data(_t(e, "Data")),
    )  # fmt: skip
    a = e.find("PweEPAnalisi")
    if a is not None and len(a):
        v.analisi = {"dati": {x.tag: (x.text or "").strip() for x in a if isinstance(x.tag, str) and x.tag != "PweEPAR"},
                     "righe": [{x.tag: (x.text or "").strip() for x in r if isinstance(x.tag, str)} for r in a.iterfind("PweEPAR/EPARItem")]}  # fmt: skip
    return v


def _voce_computo(e, indici, usati, posizione, avvisi) -> VoceComputo:
    v = VoceComputo(
        id=_id(e, usati, avvisi, f"Voce {posizione}"), voce_id=_intero(_t(e, "IDEP")) or 0, quantita=numero(_t(e, "Quantita")),
        data=_data(_t(e, "DataMis")), categorie=_rimandi(e, ("IDSpCat", "IDCat", "IDSbCat"), indici), wbs=_t(e, "CodiceWBS"),
        flags=_intero(_t(e, "Flags")) or 0, numero=posizione,
    )  # fmt: skip
    for r in e.iterfind("PweVCMisure/RGItem"):
        m = RigaMisura(descrizione=_t(r, "Descrizione"), quantita=numero(_t(r, "Quantita")), flags=_intero(_t(r, "Flags")) or 0)
        for attributo, nome in _FATTORI:
            testo = _t(r, nome)
            setattr(m, f"{attributo}_testo", testo)
            try:
                setattr(m, attributo, formula(testo))
            except ValueError:
                avvisi.append(f"Voce {posizione}: la misura «{testo[:60]}» non si calcola, vale la quantità scritta nel file")
        vv = _intero(_t(r, "IDVV"))
        m.vedi_voce = vv if vv is not None and vv > 0 else None
        m.segno = -1 if m.flags & NEGATIVA or (m.quantita is not None and m.quantita < 0) else 1
        if m.quantita is not None and m.segno < 0:
            m.quantita = -abs(m.quantita)
        v.misure.append(m)
    return v


# --------------------------------------------------------------------------- scrittura


def _n(v: Decimal | None) -> str:
    if v is None:
        return ""
    return format(v.normalize(), "f") if v else "0"


def _f(padre, nome: str, testo: object = "") -> etree._Element:
    x = etree.SubElement(padre, nome)
    testo = _INVALIDI.sub(" ", "" if testo is None else str(testo))
    if testo:
        x.text = testo.replace("\r\n", "\n").replace("\r", "\n")
    return x


def _raccogli(gruppi: list[Gruppo], usati: Iterable[str]) -> list[Gruppo]:
    """I gruppi del documento e quelli che le voci nominano senza che siano nell'elenco."""
    out = [g for g in gruppi if g.nome]
    noti = {g.nome for g in out}
    for nome in usati:
        if nome and nome not in noti:
            noti.add(nome)
            out.append(Gruppo(nome))
    return out


def _livelli(t: tuple[str, ...]) -> tuple[str, str, str]:
    return (*(x or "" for x in t[:3]), "", "", "")[:3]


def scrivi(doc: DocumentoXpwe) -> bytes:
    """File XPWE nuovo, apribile da PriMus e dagli altri programmi che leggono il tracciato. Non si scrivono dati che AURA
    ha letto e non riconosciuto."""
    r = etree.Element("PweDocumento")
    _f(r, "CopyRight", "Copyright ACCA software S.p.A.")  # stringa fissa del tracciato
    _f(r, "TipoDocumento", {v: k for k, v in TIPI.items()}.get(doc.tipo, "1"))
    _f(r, "TipoFormato", "XMLPwe")
    _f(r, "Versione", "5.04")
    _f(r, "SourceVersione", "1.0")
    _f(r, "SourceNome", "AURA")
    _f(r, "FileNameDocumento")
    generali = _f(r, "PweDatiGenerali")
    progetto = _f(_f(generali, "PweDGProgetto"), "PweDGDatiGenerali")
    for k, nome in _GENERALI:
        _f(progetto, nome, doc.dati_generali.get(k) or ("0" if k == "perc_prezzi" else ""))
    cc = _f(generali, "PweDGCapitoliCategorie")
    indici: list[dict[str, int]] = []
    percorsi = [[_livelli(e.capitolo) for e in doc.elenco], [_livelli(v.categorie) for v in doc.voci]]
    for nomi, gruppi, usati in ((_CAPITOLI, doc.capitoli, percorsi[0]), (_CATEGORIE, doc.categorie, percorsi[1])):
        for i, nome in enumerate(nomi):
            elenco = _raccogli(gruppi[i] if len(gruppi) > i else [], (p[i] for p in usati))
            contenitore = _f(cc, f"PweDG{nome}")
            for n, g in enumerate(elenco, 1):
                x = _f(contenitore, f"DG{nome}Item")
                x.set("ID", str(n))
                for campo, valore in (("DesSintetica", g.nome), ("DesEstesa", g.descrizione), ("DataInit", _DATA_VUOTA), ("Durata", "0"),
                                      ("CodFase", ""), ("Percentuale", "0"), ("Codice", g.codice)):  # fmt: skip
                    _f(x, campo, valore)
            indici.append({g.nome: n for n, g in reversed(list(enumerate(elenco, 1)))})
    if doc.wbs:
        w = _f(generali, "PweDGWBS")
        for n, nodo in enumerate(doc.wbs, 1):
            x = _f(w, "DGWBSItem")
            x.set("ID", str(n))
            for campo, k in (("CU", "cu"), ("CUParent", "padre"), ("TITOLO", "titolo"), ("CODICE", "codice")):
                _f(x, campo, nodo.get(k))
            if nodo.get("codice_est"):
                _f(x, "CodiceExt", nodo["codice_est"])
    if doc.analisi:
        x = _f(_f(generali, "PweDGModuli"), "PweDGAnalisi")
        for k, v in doc.analisi.items():
            _f(x, k, v)
    x = _f(_f(generali, "PweDGConfigurazione"), "PweDGConfigNumeri")
    for k, v in {**_NUMERI, **{k: v for k, v in doc.configurazione.items() if k in _NUMERI and v}}.items():
        _f(x, k, v)

    misurazioni = _f(r, "PweMisurazioni")
    ep, vc = {}, {}
    for n, e in enumerate(doc.elenco, 1):
        ep.setdefault(e.id, n)
    for n, v in enumerate(doc.voci, 1):
        vc.setdefault(v.id, n)
    contenitore = _f(misurazioni, "PweElencoPrezzi")
    for n, (e, livelli) in enumerate(zip(doc.elenco, percorsi[0], strict=True), 1):
        _scrivi_elenco(contenitore, n, e, [ind.get(nome, 0) for nome, ind in zip(livelli, indici[:3], strict=True)], ep)
    contenitore = _f(misurazioni, "PweVociComputo")
    for n, (v, livelli) in enumerate(zip(doc.voci, percorsi[1], strict=True), 1):
        if v.voce_id not in ep:
            raise ValueError(f"La voce {v.numero or n} richiama una voce che non è nell'elenco prezzi")
        _scrivi_voce(contenitore, n, v, [ind.get(nome, 0) for nome, ind in zip(livelli, indici[3:], strict=True)], ep, vc)
    return b'<?mso-application progid="PriMus.Document.XPWE"?>' + etree.tostring(r, encoding="utf-8")


def _scrivi_elenco(padre, n: int, e: VoceElenco, capitoli: list[int], ep: dict[int, int]) -> None:
    x = _f(padre, "EPItem")
    x.set("ID", str(n))
    ridotta = e.descrizione_ridotta or e.descrizione[:120]
    for campo, valore in (("TipoEP", e.tipo), ("Tariffa", e.codice), ("Articolo", e.articolo), ("DesRidotta", ridotta),
                          ("DesEstesa", e.descrizione or ridotta), ("DesBreve", ridotta), ("UnMisura", e.um)):  # fmt: skip
        _f(x, campo, valore)
    for i in range(5):
        p = e.prezzi[i] if len(e.prezzi) > i else None
        _f(x, f"Prezzo{i + 1}", _n(p) or ("" if i == 0 else "0"))
    for campo, valore in zip(("IDSpCap", "IDCap", "IDSbCap"), capitoli, strict=True):
        _f(x, campo, valore)
    _f(x, "Flags", e.flags)
    _f(x, "Data", e.data.strftime("%d/%m/%Y") if e.data else _DATA_VUOTA)
    _f(x, "AdrInternet")
    for campo, valore in (("IncSIC", e.sicurezza), ("IncMDO", e.manodopera), ("IncMAT", e.materiali), ("IncATTR", e.attrezzature)):
        if valore is not None:  # un'incidenza che manca non diventa zero
            _f(x, campo, _n(valore))
    a = _f(x, "PweEPAnalisi")
    if e.analisi:
        for k, v in e.analisi.get("dati", {}).items():
            _f(a, k, v)
        righe = _f(a, "PweEPAR")
        for i, r in enumerate(e.analisi.get("righe", []), 1):
            y = _f(righe, "EPARItem")
            y.set("ID", str(i))
            for k, v in r.items():
                _f(y, k, ep.get(_intero(v) or 0, -2) if k == "IDEP" else v)


def _scrivi_voce(padre, n: int, v: VoceComputo, categorie: list[int], ep: dict[int, int], vc: dict[int, int]) -> None:
    x = _f(padre, "VCItem")
    x.set("ID", str(n))
    for campo, valore in (("IDEP", ep[v.voce_id]), ("Quantita", _n(v.quantita)), ("DataMis", v.data.strftime("%d/%m/%Y") if v.data else _DATA_VUOTA),
                          ("Flags", v.flags), *zip(("IDSpCat", "IDCat", "IDSbCat"), categorie, strict=True), ("CodiceWBS", v.wbs)):  # fmt: skip
        _f(x, campo, valore)
    misure = _f(x, "PweVCMisure")
    for i, m in enumerate(v.misure, 1):
        y = _f(misure, "RGItem")
        y.set("ID", str(i))
        richiamata = vc.get(m.vedi_voce, -2) if m.vedi_voce is not None else -2
        _f(y, "IDVV", richiamata)
        _f(y, "Descrizione", m.descrizione)
        for attributo, nome in _FATTORI:
            _f(y, nome, getattr(m, f"{attributo}_testo") or _n(getattr(m, attributo)))
        _f(y, "Quantita", _n(m.quantita))
        flags = m.flags
        prodotto = ZERO
        if m.fattori:
            prodotto = Decimal(1)
            for f in m.fattori:
                prodotto *= f
        if m.segno < 0 and prodotto >= 0:  # fattori positivi e quantità in detrazione
            flags |= NEGATIVA
        if m.vedi_voce is not None:
            flags = flags | VEDI_VOCE if richiamata > 0 else flags & ~VEDI_VOCE
            if richiamata < 0:  # la voce richiamata non è nel file: la quantità resta scritta come numero
                y.find("PartiUguali").text = _n(abs(m.quantita)) if m.quantita is not None else None
                for nome in ("Lunghezza", "Larghezza", "HPeso"):
                    y.find(nome).text = None
        _f(y, "Flags", flags)
