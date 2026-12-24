"""Lettura di un prezzario da XPWE, foglio di calcolo (xlsx, xls, ods), CSV e XML (23/12/2026).

Un foglio o un CSV diventa una griglia: AURA riconosce la riga dei titoli e propone che cosa contiene ogni colonna; l'utente
corregge l'abbinamento nell'anteprima. L'XML «six.xsd» (radice Documento) è quello che pubblicano le Regioni con i programmi di
gestione dei prezzari (gli altri formati regionali sono in prezzari_formati.py): struttura riscontrata sull'elenco 2026 dell'Emilia-Romagna (gruppo/grpValore = capitoli; prezzario/prodotto =
voci, con prdDescrizione, incidenzaManodopera, prdGrpValore e prdQuotazione). Il campo «validita» non si usa: nel file 2026 riporta il 2025. Un altro XML si legge come griglia, una riga per
elemento ripetuto, ma si rifiuta se contiene analisi o voci annidate. Nessun dato si inventa: un prezzo o un'incidenza che non si legge
resta vuoto ed è segnalato; un'ipotesi da confermare mette `incerto`, e un risultato incerto non si importa senza una persona.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import warnings
import zipfile
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, fields
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import Any

from lxml import etree

from common.contabilita import xpwe as X
from common.contabilita.numeri import cent, d

MASSIMO_DECOMPRESSO = 400 * 1024 * 1024
MASSIMO_ALBERO = 100 * 1024 * 1024  # XML letto tutto insieme; quelli più grandi solo dai lettori in sequenza
MASSIMO_VOCI = 200_000
CODICE, ARTICOLO, DESCRIZIONE, RIDOTTA, UM, PREZZO = "codice", "articolo", "descrizione", "descrizione_ridotta", "um", "prezzo"
MANODOPERA, SICUREZZA, MATERIALI, ATTREZZATURE = "manodopera", "sicurezza", "materiali", "attrezzature"
CAPITOLO, ALTRO_PREZZO, COSTO = "capitolo", "altro_prezzo", "costo"
INCIDENZE = (MANODOPERA, SICUREZZA, MATERIALI, ATTREZZATURE)
_NUMERICI = (PREZZO, ALTRO_PREZZO, COSTO, "manodopera_euro", "sicurezza_euro", *INCIDENZE)
CORPO = {"a c": "a corpo"}  # tagliato in alcuni file
_VUOTI = {"vedi voce", "vedi voce principale", "idem", "nd"}  # testi che dicono solo «manca»
CAMPI = {CODICE: "Codice", ARTICOLO: "Articolo", DESCRIZIONE: "Descrizione", RIDOTTA: "Descrizione breve", UM: "Unità di misura",
         PREZZO: "Prezzo", ALTRO_PREZZO: "Altro prezzo", COSTO: "Prezzo senza spese generali e utile", MANODOPERA: "Manodopera %", SICUREZZA: "Sicurezza %",
         MATERIALI: "Materiali %", ATTREZZATURE: "Noli e attrezzature %", "manodopera_euro": "Manodopera in euro",
         "sicurezza_euro": "Sicurezza in euro", CAPITOLO: "Capitolo"}  # fmt: skip
PIU_COLONNE = {CAPITOLO, DESCRIZIONE, ALTRO_PREZZO}  # campi che possono venire da più colonne
OBBLIGATORI = (CODICE, DESCRIZIONE, PREZZO)
SEPARATORE = " > "

# titoli delle colonne, già normalizzati: (campo, uguali, contenuti)
_TITOLI: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (COSTO, ("totale parziale",), ("prezzo senza", "importo senza", "costo senza", "prezzo al netto di")),
    ("manodopera_euro", ("imp manod", "totale ru"), ("manodopera €", "manodopera euro", "manodopera in euro", "importo manodopera", "costo manodopera")),
    ("sicurezza_euro", (), ("sicurezza €", "sicurezza euro", "importo sicurezza", "costo sicurezza", "oneri sicurezza €")),
    (MANODOPERA, ("mdo", "m o", "mo", "% mo", "mo %", "ru", "inc mdo", "incmdo", "% mdo", "mdo %", "inc m o", "inc mo", "% m o", "m o %", "incidenza ru", "rapporto ru", "rapporto r u"), ("manodopera", "mano d opera", "mano opera")),
    (SICUREZZA, ("os", "incsic", "inc sic", "% sic"), ("sicurezza",)),
    (MATERIALI, ("mt", "mat", "incmat", "% mat", "pr", "incidenza pr"), ("materiali", "materiale %", "incidenza prodotti")),
    (ATTREZZATURE, ("at", "incattr", "nl", "noli", "incidenza at"), ("attrezzatur", "noli", "noleggi")),
    (RIDOTTA, ("desridotta", "desbreve", "titolo"), ("descrizione breve", "descrizione ridotta", "descrizione sintetica", "descrizione abbreviata")),
    (DESCRIZIONE, ("designazione", "declaratoria", "testo", "lavorazione", "lavorazioni", "voce di elenco"), ("descrizione", "designazione", "declaratoria")),
    (CAPITOLO, ("sezione", "parte", "volume", "gruppo", "famiglia", "tipologia"),
     ("capitolo", "categoria", "paragrafo", "raggruppamento", "tipologia famiglia", "descr liv")),
    (UM, ("um", "u m", "u mis", "umis", "udm", "misura", "unita", "un mis"), ("unita di misura", "unita misura", "unita mis")),
    (PREZZO, ("prezzo", "€", "euro", "valore", "importo", "prezzo 1", "prezzo1", "costo unitario", "tariffa €", "totale generale"), ("prezzo", "€ um")),
    (CODICE, ("codice", "cod", "tariffa", "voce", "n", "id", "nr", "numero", "np"), ("codice", "cod ", "tariffa")),
    (ARTICOLO, ("articolo", "art"), ("articolo",)),
)  # fmt: skip


# colonne che nominano il prezzo, la sicurezza o la voce senza contenerli
_ESCLUSI = re.compile(r"scostamento|variazione|sovrapprezz|annotazion|rilev prezzo|anderung")


class PrezzarioNonValido(ValueError):
    """Il file non si legge come prezzario: il messaggio è per l'utente."""


class SoloAnalisi(PrezzarioNonValido):
    """Il file contiene le analisi dei prezzi, non l'elenco delle voci."""


@dataclass
class Voce:
    codice: str
    descrizione: str
    articolo: str | None = None
    descrizione_ridotta: str | None = None
    um: str | None = None
    prezzo: Decimal | None = None
    altri_prezzi: dict[str, str] | None = None
    manodopera: Decimal | None = None
    sicurezza: Decimal | None = None
    materiali: Decimal | None = None
    attrezzature: Decimal | None = None
    capitolo: str | None = None
    ordine: int = 0
    origine: str = ""  # «Foglio1 riga 12»: per i problemi, non si salva


CAMPI_VOCE = tuple(f.name for f in fields(Voce) if f.name != "origine")


@dataclass
class Colonna:
    titolo: str
    esempi: list[str]
    campo: str | None = None
    piena: int = 0  # righe con un valore


@dataclass
class Prezzario:
    formato: str
    voci: list[Voce] = field(default_factory=list)
    problemi: list[dict[str, str]] = field(default_factory=list)  # {tipo, codice, origine, messaggio}
    avvisi: list[str] = field(default_factory=list)
    titolo: str | None = None
    colonne: list[Colonna] = field(default_factory=list)  # solo per griglie
    fogli: list[dict[str, Any]] = field(default_factory=list)  # {nome, righe, riga_titoli, scelto}
    formati: dict[str, set] = field(default_factory=dict)  # decimali mostrati dalle celle, per colonna
    scala: str | None = None  # come si sono lette le incidenze: «percento» o «frazione»
    righe_saltate: int = 0
    incerto: bool = False  # AURA ha fatto un'ipotesi: serve la conferma di una persona, mai un'importazione automatica

    def dubbio(self, messaggio: str) -> None:
        self.incerto = True
        self.avvisi.append(messaggio)


# --------------------------------------------------------------------------- testi e codici


def norma(v: Any) -> str:
    """Titolo confrontabile: minuscolo, senza accenti né punteggiatura («U.M.» → «u m»), i nomi composti separati."""
    t = re.sub(r"([a-zà-ù0-9])([A-ZÀ-Ù])", r"\1 \2", str(v or "").replace("MdO", "MDO"))
    t = "".join(c for c in unicodedata.normalize("NFKD", t.lower()) if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9€%]+", " ", t.replace("euro/", "€ ")).strip()
    return re.sub(r"\b(?:[a-z] ){4,}[a-z]\b", lambda m: m[0].replace(" ", ""), t)  # «D E S C R I Z I O N E»


# sigle delle Regioni e Province autonome nei codici regionali, seguite dall'anno (e dall'aggiornamento nell'anno)
_EDIZIONE = re.compile(r"^(?:abr|bas|bol|bz|cal|cam|emr|rer|er|fvg|laz|lig|lom|mar|mol|pab|pat|pie|pug|sar|sic|tos|tn|tre|umb|vda|ven)"
                       r"(?:20)?[1-4]\d\d?[_\-/.:]", re.I)


def chiave(codice: str) -> str:
    """Codice per riconoscere la stessa voce in un'altra edizione: minuscolo, senza spazi e senza il prefisso di Regione e anno
    («RER26-B01.016.015» → «b01.016.015», «TOS25_01.A03.001» → «01.a03.001»)."""
    return _EDIZIONE.sub("", re.sub(r"\s+", "", codice)).casefold().strip(".")[:80]


def _testo(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y")
    return re.sub(r"[ \t\u00a0]+", " ", str(v).replace("_x000D_", "").replace("\r\n", "\n").replace("\r", "\n")).strip()


def testo_confronto(t: str | None) -> str:
    """Descrizione senza differenze di forma: solo lettere e cifre, minuscole e senza accenti."""
    t = unicodedata.normalize("NFKD", (t or "").replace("²", "2").replace("³", "3").casefold())
    return "".join(c for c in t if c.isalnum())


_UM = {"mq": "m2", "mc": "m3", "ml": "m", "dmq": "dm2", "dmc": "dm3", "cmq": "cm2", "cmc": "cm3", "cad": "cadauno", "cadauna": "cadauno",
       "n": "cadauno", "nr": "cadauno", "ora": "h", "ore": "h", "giorno": "gg", "g": "gg", "ql": "q", "pai": "paio", "ac": "acorpo", "corpo": "acorpo",
       "€/h": "h", "ton": "t"}  # fmt: skip


def um_confronto(t: str | None) -> str:
    """Unità di misura senza differenze di scrittura: mq = m² = m2, cad = cadauno = n."""
    t = re.sub(r"[\s.^]", "", (t or "").casefold().replace("²", "2").replace("³", "3"))
    return _UM.get(t, t)


def vuoto(t: str) -> bool:
    return t.casefold() in _VUOTI or not any(c.isalnum() or c in "%°" for c in t)


def unisci(*testi: str) -> str:
    """Testi uno sotto l'altro, senza quelli vuoti o già contenuti nel successivo."""
    out = ""
    for t in testi:
        if t and not vuoto(t):
            out = con_padre(out, t)
    return out


# Toscana: i testi sono schede («Oggetto: … Compreso: …») e i livelli alti fanno parte della voce
_SCHEDA = re.compile(r"(?:^|\s)(?:Oggetto|Tipo|Compreso|Escluso): ")


def scheda(t: str) -> bool:
    return bool(_SCHEDA.search(t))


def titolo_breve(t: str) -> str:
    """Nome di capitolo da un testo lungo: la prima riga, o il primo dato di una scheda."""
    if m := re.match(r"(?s)(?:Ambito|Oggetto|Tipo): (.*?)(?=\s+[A-Z][\w ()]{1,30}: |$)", t):
        t = m[1]
    return re.sub(r"\s+", " ", t.split("\n")[0]).strip()[:150]


def con_padre(padre: str, figlia: str) -> str:
    """Testo intero di un articolo («a», «b»…) che completa la voce da cui dipende."""
    if not padre or testo_confronto(figlia).startswith(testo_confronto(padre)[:60]):
        return figlia
    return f"{padre}\n{figlia}"


# --------------------------------------------------------------------------- numeri


_MIGLIAIA = re.compile(r"[+-]?\d{1,3}(?:\.\d{3})+")


def _lettore_numeri(valori: Iterable[Any]):
    """Funzione che legge i numeri di una colonna, e True se il punto è ambiguo. In una colonna in cui almeno un valore usa la
    virgola, il punto separa le migliaia; altrimenti è il segno decimale. Se la colonna mescola i due usi («217.67» e «2.663,07»)
    un «1.234» non si può leggere: ValueError, e il numero resta vuoto."""
    testi = [re.sub(r"\s", "", v) for v in valori if isinstance(v, str) and v.strip()]
    virgola = any(re.search(r",\d{1,5}\D*$", t) for t in testi)
    col_punto = [t for t in testi if "." in t]
    ambiguo = bool(col_punto) and not virgola and all(re.fullmatch(r"\D*\d{1,3}\.\d{3}\D*", t) for t in col_punto)
    misti = virgola and any("," not in t and re.search(r"\d\.\d+\D*$", t) and not re.search(r"\d\.\d{3}\D*$", t) for t in col_punto)

    def leggi(v: Any) -> Decimal | None:
        if isinstance(v, bool) or v is None:
            return None
        if isinstance(v, int | float):
            return d(repr(v))
        t = re.sub(r"(?i)euro|eur|€|%|\s|\u00a0|(?<=\d)[´'’](?=\d{3})", "", str(v))
        if not t or t in ("-", "–", "/"):
            return None
        if "," not in t and virgola and _MIGLIAIA.fullmatch(t):
            if misti:
                raise ValueError(f"«{v}» può essere un numero con le migliaia o con i decimali")
            t = t.replace(".", "")
        return d(t)

    return leggi, ambiguo


_MASSIMO_PREZZO = Decimal(10) ** 12


def _al_centesimo(prezzi: list[Decimal]) -> bool:
    """L'elenco è al centesimo se quasi tutti i prezzi lo sono: gli altri sono formule non arrotondate (540,1037…)."""
    return bool(prezzi) and sum(-n.normalize().as_tuple().exponent <= 2 for n in prezzi) > len(prezzi) * 0.8


def _prezzo(v: Decimal | None) -> Decimal | None:
    return v.quantize(Decimal("0.00001")) if v is not None and abs(v) < _MASSIMO_PREZZO else None


def controlla(p: Prezzario, doppi: str = "prima") -> Prezzario:
    """Controlli comuni a tutti i formati, sulle voci già lette: codici doppi (resta la prima o l'ultima), prezzi mancanti, incidenze
    fuori scala, testi troppo lunghi. Riempie `problemi`."""
    viste: dict[str, Voce] = {}
    problemi, diversi, lette = p.problemi, 0, len(p.voci)

    def segnala(tipo: str, v: Voce, messaggio: str) -> None:
        problemi.append({"tipo": tipo, "codice": v.codice, "origine": v.origine, "messaggio": messaggio})

    for v in p.voci:
        if len(v.codice) > 80:
            segnala("scartata", v, "codice più lungo di 80 caratteri: voce non importata")
            continue
        if len(v.descrizione.encode()) > 65_000:
            segnala("scartata", v, "descrizione troppo lunga: voce non importata")
            continue
        k = v.codice.casefold()
        if (altra := viste.get(k)) is not None:
            uguale = altra.prezzo == v.prezzo and altra.descrizione == v.descrizione and altra.um == v.um
            diversi += altra.prezzo != v.prezzo
            quale = "la prima" if doppi == "prima" else "l'ultima"
            segnala("doppio", v, "codice ripetuto con gli stessi dati: importato una volta" if uguale else
                    f"codice ripetuto con dati diversi (prezzo {altra.prezzo or 'assente'} e {v.prezzo or 'assente'}): resta {quale}")  # fmt: skip
            if doppi == "prima":
                continue
            v.ordine = altra.ordine
        viste[k] = v
    p.voci = list(viste.values())
    if diversi > max(3, lette * 0.02):
        p.dubbio(f"{diversi} codici sono ripetuti con prezzi diversi: forse nel file manca una parte del codice, o ci sono due elenchi")
    for v in p.voci:
        if v.prezzo is None:
            segnala("senza_prezzo", v, "prezzo mancante o non leggibile")
        elif v.prezzo < 0:
            segnala("prezzo_negativo", v, f"prezzo negativo ({v.prezzo.normalize():f})")
        elif v.prezzo == 0:
            segnala("prezzo_zero", v, "prezzo uguale a zero")
        for campo in INCIDENZE:
            i = getattr(v, campo)
            if i is not None and not 0 <= i <= 100:
                segnala("incidenza", v, f"{CAMPI[campo]}: {i.normalize():f} non è una percentuale; lasciata vuota")
                setattr(v, campo, None)
        for campo, lungo in ((ARTICOLO, 80), (UM, 30), (RIDOTTA, 500), (CAPITOLO, 500)):
            t = getattr(v, campo)
            if t and len(t) > lungo:
                setattr(v, campo, t[: lungo - 1] + "…")
        if not v.descrizione:
            segnala("senza_descrizione", v, "descrizione mancante")
    return p


# --------------------------------------------------------------------------- griglie


Griglia = dict[str, list[list[Any]]]


def _zip_sicuro(contenuto: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
            if sum(i.file_size for i in z.infolist()) > MASSIMO_DECOMPRESSO:
                raise PrezzarioNonValido("Il foglio decompresso è troppo grande")
    except (zipfile.BadZipFile, OSError) as e:
        raise PrezzarioNonValido("Il foglio di calcolo è danneggiato") from e


class Fogli(dict):
    """Griglia di un foglio di calcolo con i decimali mostrati dalle celle: {foglio: {colonna: decimali, o "%"}}."""

    decimali: dict[str, dict[int, Any]]


def _formato(f: str | None) -> Any:
    f = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", (f or "").split(";")[0])
    m = re.search(r"0(?:\.([0#]+))?", f)
    return None if m is None else "%" if "%" in f else len(m[1] or "")


def _xlsx(contenuto: bytes) -> Griglia:
    import openpyxl

    _zip_sicuro(contenuto)
    with warnings.catch_warnings():  # stili e aree di stampa: non riguardano i dati
        warnings.simplefilter("ignore")
        libro = openpyxl.load_workbook(io.BytesIO(contenuto), data_only=True, read_only=True)
    out = Fogli()
    out.decimali = {}
    inizi = {}
    for f in libro.worksheets:
        f.reset_dimensions()  # alcuni programmi dichiarano dimensioni sbagliate
        formati: dict[int, Counter] = {}
        inizi[f.title] = []
        for r in f.iter_rows(max_row=400):
            inizi[f.title].append([c.value for c in r])
            for i, c in enumerate(r):
                if isinstance(c.value, int | float) and not isinstance(c.value, bool):
                    formati.setdefault(i, Counter())[_formato(c.number_format)] += 1
        out.decimali[f.title] = {i: c.most_common(1)[0][0] for i, c in formati.items()}
    _rifiuta_analisi(inizi)
    for f in libro.worksheets:
        righe, vuote = [], 0
        for r in f.iter_rows(values_only=True):
            vuote = 0 if any(v is not None for v in r) else vuote + 1
            righe.append(r)
            if vuote > 500 or len(righe) > MASSIMO_VOCI * 2:
                break
        out[f.title] = righe[: len(righe) - vuote]
    libro.close()
    return out


_ODS = {"o": "urn:oasis:names:tc:opendocument:xmlns:office:1.0", "t": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
        "x": "urn:oasis:names:tc:opendocument:xmlns:text:1.0"}  # fmt: skip


def _ods(contenuto: bytes) -> Griglia:
    """Foglio OpenDocument (OpenOffice, LibreOffice). Le celle e le righe ripetute in fondo al foglio sono vuote e si tralasciano."""
    _zip_sicuro(contenuto)
    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
            r = _radice_xml(z.read("content.xml"), grande=True)
    except (KeyError, zipfile.BadZipFile, RuntimeError, OSError) as e:
        raise PrezzarioNonValido("Il foglio .ods è danneggiato o protetto") from e
    o, t, x = (f"{{{_ODS[k]}}}" for k in "otx")

    def valore(c) -> Any:
        tipo = c.get(f"{o}value-type")
        if tipo in ("float", "currency", "percentage"):
            n = float(c.get(f"{o}value") or 0)
            return int(n) if n.is_integer() and abs(n) < 2**53 else n
        if tipo == "date":
            try:
                return datetime.fromisoformat((c.get(f"{o}date-value") or "")[:19])
            except ValueError:
                return c.get(f"{o}date-value")
        return "\n".join("".join(p.itertext()) for p in c.findall(f"{x}p")) or None

    out: Griglia = {}
    for tabella in r.iter(f"{t}table"):
        righe: list[list[Any]] = []
        vuote = 0
        for riga in tabella.iter(f"{t}table-row"):
            celle: list[Any] = []
            sospese = 0
            for c in riga:
                if c.tag not in (f"{t}table-cell", f"{t}covered-table-cell"):
                    continue
                v, n = valore(c), int(c.get(f"{t}number-columns-repeated") or 1)
                if v is None:
                    sospese += n
                    continue
                celle += [None] * min(sospese, 1000) + [v] * min(n, 1000)
                sospese = 0
            ripetute = int(riga.get(f"{t}number-rows-repeated") or 1)
            if not celle:
                vuote += ripetute
                continue
            righe += [[]] * min(vuote, 1000) + [celle] * min(ripetute, 1000)
            vuote = 0
            if len(righe) > MASSIMO_VOCI * 2:
                break
        out[tabella.get(f"{t}name") or f"Foglio{len(out) + 1}"] = righe
    return out


def _rifiuta_analisi(griglia: Griglia) -> None:
    """Le analisi hanno codici e prezzi (delle risorse) ma non sono l'elenco delle voci: tutti i fogli hanno i titoli
    «codice dettaglio» e «quantità»."""

    def analisi(righe: list) -> bool:
        piene = [r for r in righe[:60] if any(v not in (None, "") for v in r)][:6]
        return any({"codice dettaglio", "quantita"} <= {norma(v) for v in r if isinstance(v, str) and len(v) < 60} for r in piene)

    piene = [r for r in griglia.values() if any(any(v not in (None, "") for v in x) for x in r)]
    if piene and all(analisi(r) for r in piene):
        raise SoloAnalisi("Il file contiene le analisi dei prezzi, non l'elenco delle voci: carica il file delle voci (articoli)")


def _decodifica(contenuto: bytes) -> str:
    if contenuto[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return contenuto.decode("utf-16", "replace")
    try:
        return contenuto.decode("utf-8-sig")
    except UnicodeDecodeError:
        return contenuto.decode("cp1252", "replace")


def _csv(contenuto: bytes) -> Griglia:
    """I valori restano testi: un codice «1.100» non diventa un numero."""
    testo = _decodifica(contenuto)
    if "\x00" in testo[:4096]:
        raise PrezzarioNonValido("Il file non è un CSV leggibile")
    prime = testo[:20000].splitlines()[:30]
    # il separatore è quello che divide la riga dei titoli: nei testi può essercene un altro
    titoli = {s: max((len(r) for r in csv.reader(prime[:10], delimiter=s) if _titoli_in(r)), default=0) for s in ";\t|,"}
    separatore = max(titoli, key=titoli.get) if any(titoli.values()) else max(";\t|,", key=lambda s: Counter(r.count(s) for r in prime if r.count(s)).most_common(1)[0][1] if any(s in r for r in prime) else 0)
    csv.field_size_limit(1_000_000)
    try:
        return {"CSV": list(csv.reader(io.StringIO(testo, newline=""), delimiter=separatore))}
    except csv.Error as e:
        raise PrezzarioNonValido(f"Il CSV non si legge: {e}") from e


@lru_cache(maxsize=4096)
def riconosci(titolo: str) -> str | None:
    n = re.sub(r"(?<=\D) 20\d\d$", "", norma(titolo))  # «% MdO 2026»
    if not n or _ESCLUSI.search(n):
        return None
    if "di cui oneri" in n:  # parte delle spese generali: l'importo serve, la sua percentuale è un'altra cosa
        return None if "%" in n else "sicurezza_euro"
    for campo, uguali, _ in _TITOLI:
        if n in uguali:
            return campo
    for campo, _, contenuti in _TITOLI:
        if any(c in n for c in contenuti):
            return campo
    return None


_NETTA = re.compile(r"^(?:% )?(?:mdo|manodopera|mano d opera) (?:senza|al netto|escluso|esclusa) .*\d")


def _proposta(titoli: list[str]) -> dict[int, str]:
    """Colonna → campo; un campo che vale una volta sola va alla prima colonna, gli altri prezzi restano disponibili."""
    out: dict[int, str] = {}
    nomi = [norma(t) for t in titoli]
    livelli = any(n.startswith("descr liv") for n in nomi)
    for i, t in enumerate(titoli):
        campo = riconosci(t)
        if campo is None or (livelli and campo == CAPITOLO and not nomi[i].startswith("descr liv")) or (
                campo == CAPITOLO and nomi[i].startswith("codice")):  # fmt: skip
            continue
        if campo == MANODOPERA and nomi[i] == "manodopera" and any(
                out.get(j) == MANODOPERA and re.search(r"incid|quota|%", nomi[j]) for j in range(i)):  # fmt: skip
            campo = "manodopera_euro"  # accanto a «Incidenza manodopera» c'è l'importo
        if campo in out.values() and campo not in PIU_COLONNE - {DESCRIZIONE}:
            if campo != PREZZO:
                continue
            campo = ALTRO_PREZZO
        out[i] = campo
    # due colonne di manodopera, una «senza 27,60%» (spese generali e utile): quella è la quota del prezzo, che serve; l'altra, con
    # noli e materiali, è la quota del costo
    netta = next((i for i, t in enumerate(titoli) if _NETTA.search(norma(t))), None)
    if netta is not None:
        out = {i: c for i, c in out.items() if c not in INCIDENZE}
        out[netta] = MANODOPERA
    if PREZZO not in out.values() and {CODICE, DESCRIZIONE} <= set(out.values()):  # la colonna del prezzo si chiama come l'anno
        anni = [i for i, n in enumerate(nomi) if re.fullmatch(r"20\d\d", n)]
        if len(anni) == 1:
            out[anni[0]] = PREZZO
    # «Codice completo | … | Voce | Articolo»: con il codice in un'altra colonna, voce e articolo sono i testi
    if DESCRIZIONE not in out.values() and any(c == CODICE and re.search(r"cod", nomi[i]) for i, c in out.items()):
        for gruppo in (("voce principale", "voce"), ("voce", "articolo"), ("sottocapitolo", "articolo"), ("articolo",), ("voce",)):
            if set(gruppo) <= set(nomi):
                out |= {nomi.index(n): DESCRIZIONE for n in gruppo}
                break
        out = dict(sorted(out.items()))
    if CODICE not in out.values():  # «Articolo» è il codice quando è l'unico
        for i, c in out.items():
            if c == ARTICOLO:
                out[i] = CODICE
                break
    return out


_FORSE_PREZZO = re.compile(r"(?i)prez|€|eur|valore|importo|costo|tariffa|totale|^\s*20\d\d$|p\s?r\s?e\s?z|mdo|manodopera")


def _titoli_in(r) -> dict[int, str] | None:
    """Campi riconosciuti se la riga è di titoli: solo testi brevi, con il prezzo e il codice o la descrizione."""
    if not any(isinstance(v, str) and _FORSE_PREZZO.search(v) for v in r):
        return None
    testi = []
    for v in r:
        anno = v is not None and re.fullmatch(r"20[1-4]\d", str(v))
        if not anno and (v is not None and not isinstance(v, str) or _numerico(v)):
            return None
        if not anno and v and re.fullmatch(r"\S*\d\S*\.\S+", v.strip()):  # un codice: è una riga di dati
            return None
        testi.append(str(v) if v and len(str(v)) < 150 else "")
    if sum(1 for t in testi if t) < 2:
        return None
    campi = _proposta([_testo(t) for t in testi])
    nomi = set(campi.values())
    return campi if PREZZO in nomi and nomi & {CODICE, DESCRIZIONE} else None


def _riga_titoli(righe: list) -> tuple[int, dict[int, str]] | None:
    """La prima riga di titoli del foglio: prima possono esserci indice e avvertenze, dopo altre tabelle con i loro titoli."""
    return next(((i, t) for i, r in enumerate(righe[:3000]) if (t := _titoli_in(r))), None)


def _numerico(v: Any) -> bool:
    return isinstance(v, int | float) or bool(isinstance(v, str) and re.fullmatch(r"[\d.,\s€]*\d[\d.,\s€]*", v))


def _riga_ignota(righe: list) -> int:
    """Titoli che AURA non conosce: una riga di soli testi con sotto almeno un numero. -1 se il foglio comincia con i dati."""
    piene = [(i, r) for i, r in enumerate(righe[:60]) if any(v not in (None, "") for v in r)]
    for (i, r), (_, dopo) in zip(piene, piene[1:], strict=False):
        testi = [j for j, v in enumerate(r) if v not in (None, "")]
        if len(testi) >= 3 and not any(_numerico(r[j]) for j in testi) and any(j < len(dopo) and _numerico(dopo[j]) for j in testi):
            return i
    return -1


def _titoli_unici(riga, larghe: int) -> list[str]:
    out: list[str] = []
    for i in range(larghe):
        t = _testo(riga[i]) if riga is not None and i < len(riga) else ""
        t = re.sub(r"\s+", " ", t)[:100] or f"Colonna {i + 1}"
        base, n = t, 2
        while t in out:
            t = f"{base} ({n})"
            n += 1
        out.append(t)
    return out


def _dal_contenuto(righe: list, larghe: int) -> dict[int, str]:
    """Senza titoli: il testo più lungo è la descrizione, la prima colonna con cifre e lettere il codice, l'ultima numerica il prezzo."""
    campione = [r for r in righe[:400] if sum(v not in (None, "") for v in r) >= 3]
    if not campione:
        return {}
    colonne = [[_testo(r[i]) if i < len(r) else "" for r in campione] for i in range(larghe)]
    pieni = [[t for t in c if t] for c in colonne]
    medie = [sum(map(len, c)) / len(c) if len(c) > len(campione) / 2 else 0 for c in pieni]
    numeriche = [len(c) > len(campione) / 2 and all(re.fullmatch(r"[\d.,\s€-]+", t) for t in c) for c in pieni]
    out: dict[int, str] = {}
    if max(medie) > 15:
        out[medie.index(max(medie))] = DESCRIZIONE
    for i, c in enumerate(pieni):
        if i not in out and medie[i] and len(set(c)) == len(c) and all(re.search(r"\d", t) and " " not in t for t in c):
            out[i] = CODICE
            break
    prezzi = [i for i, n in enumerate(numeriche) if n and i not in out]
    if prezzi:
        out[prezzi[0]] = PREZZO
    for i, c in enumerate(pieni):
        if i not in out and 0 < medie[i] <= 8 and not numeriche[i] and len(set(c)) < max(20, len(c) / 3):
            out[i] = UM
            break
    return out


def _senza_numeri(righe: list, proposta: dict[int, str]) -> dict[int, str]:
    """Toglie dalla proposta le colonne che dovrebbero contenere numeri e contengono testi («Sicurezza»: SI/NO)."""
    out = {}
    for i, campo in proposta.items():
        if campo not in _NUMERICI:
            out[i] = campo
            continue
        valori = [r[i] for r in righe if i < len(r) and r[i] not in (None, "") and str(r[i]).strip()][:300]
        numeri = sum(isinstance(v, int | float) or bool(re.fullmatch(r"\s*€?\s*[+-]?[\d.,\s]*\d\s*[€%]?\s*", str(v))) for v in valori)
        if not valori or numeri >= len(valori) / 2:
            out[i] = campo
    return out


def _da_griglia(griglia: Griglia, formato: str, mappa: dict[str, str] | None, fogli: list[str] | None, scala: str, doppi: str) -> Prezzario:
    p = Prezzario(formato)
    _rifiuta_analisi(griglia)
    trovati: dict[str, tuple[int, dict[int, str]]] = {}
    for nome, righe in griglia.items():
        t = _riga_titoli(righe)
        if t is not None:
            trovati[nome] = (t[0], _senza_numeri(righe[t[0] + 1 :], t[1]))
    if not trovati:  # senza titoli riconosciuti: il foglio con più righe, abbinamento dal contenuto
        nome = max(griglia, key=lambda n: len(griglia[n]), default=None)
        if nome is None or not griglia[nome]:
            raise PrezzarioNonValido("Il file non contiene righe")
        larghe = max(len(r) for r in griglia[nome][:500])
        trovati[nome] = (_riga_ignota(griglia[nome]), _dal_contenuto(griglia[nome], larghe))
        avviso = "Titoli delle colonne non riconosciuti: controlla l'abbinamento"
        p.dubbio(avviso) if mappa is None else p.avvisi.append(avviso)
    scelti = [n for n in (fogli or trovati) if n in griglia]
    if not scelti:
        raise PrezzarioNonValido("Scegli almeno un foglio")
    p.fogli = [{"nome": n, "righe": len(r), "scelto": n in scelti, "riconosciuto": n in trovati} for n, r in griglia.items()]

    colonne: dict[str, Colonna] = {}
    lette: list[tuple[str, int, dict[str, list[tuple[str, Any]]]]] = []  # (foglio, riga, campo → [(titolo, valore)])
    for nome in scelti:
        righe = griglia[nome]
        i0, proposta = trovati.get(nome, (-1, {}))
        larghe = min(max((len(r) for r in righe[i0 + 1:]), default=0), 200)

        def imposta(riga_titoli, proposta, larghe=larghe) -> tuple[list[str], dict[int, tuple[str, str]]]:
            titoli, campi = _titoli_unici(riga_titoli, larghe), {}
            for i, t in enumerate(titoli):
                c = colonne.setdefault(t, Colonna(t, []))
                campo = (mappa.get(t) if mappa is not None else proposta.get(i)) or None
                if campo is not None and campo not in CAMPI:
                    raise PrezzarioNonValido(f"Colonna «{t}»: dato «{campo}» non previsto")
                c.campo = c.campo or campo
                if campo:
                    campi[i] = (t, campo)
            return titoli, campi

        titoli, campi = imposta(righe[i0] if i0 >= 0 else None, proposta)
        for i, n in getattr(griglia, "decimali", {}).get(nome, {}).items():
            if i < len(titoli):
                p.formati.setdefault(titoli[i], set()).add(n)
        for n, r in enumerate(righe[i0 + 1:], start=i0 + 2):
            if i0 >= 0 and (altra := _titoli_in(r)) is not None:  # un'altra tabella nello stesso foglio
                titoli, campi = imposta(r, altra)
                continue
            valori: dict[str, list[tuple[str, Any]]] = {}
            for i, v in enumerate(r[:larghe]):
                if v is None or v == "" or (isinstance(v, str) and not v.strip()):
                    continue
                c = colonne[titoli[i]]
                c.piena += 1
                if len(c.esempi) < 3 and (e := _testo(v)[:80]) not in c.esempi:
                    c.esempi.append(e)
                if i in campi:
                    valori.setdefault(campi[i][1], []).append((titoli[i], v))
            if valori:
                lette.append((nome, n, valori))
        if len(lette) > MASSIMO_VOCI:
            raise PrezzarioNonValido(f"Il file ha più di {MASSIMO_VOCI} righe")
    p.colonne = [c for c in colonne.values() if c.piena]
    usati = Counter(c.campo for c in p.colonne if c.campo)
    for campo, n in usati.items():
        if n > 1 and campo not in PIU_COLONNE:
            raise PrezzarioNonValido(f"«{CAMPI[campo]}» è abbinato a {n} colonne: lasciane una sola")
    if any(c.campo == MANODOPERA and _NETTA.search(norma(c.titolo)) for c in p.colonne):
        p.avvisi.append("Manodopera: letta la colonna senza spese generali e utile, cioè la quota del prezzo; le altre incidenze del foglio sono "
                        "quote del costo e non sono importate")  # fmt: skip
    if len(p.colonne) < len(OBBLIGATORI):
        raise PrezzarioNonValido("Il file non contiene una tabella con codice, descrizione e prezzo")
    if mancano := [CAMPI[c] for c in OBBLIGATORI if c not in usati]:
        p.dubbio(f"Da abbinare: {', '.join(mancano)}")
        return p
    if mappa is None and (altri := [c.titolo for c in p.colonne if c.campo == ALTRO_PREZZO]):
        scelto = next(c.titolo for c in p.colonne if c.campo == PREZZO)
        p.dubbio(f"Il file ha più colonne di prezzo: AURA propone «{scelto}»; le altre ({', '.join(altri[:5])}) restano come altri prezzi")
    _voci_griglia(p, _ricomponi(p, lette), scala, len(scelti) > 1)
    return controlla(p, doppi)


def _ricomponi(p: Prezzario, lette: list) -> list:
    """Fogli con il codice e la descrizione su una riga, unità di misura e prezzo sulla successiva: le due righe diventano una.
    Un testo senza codice sotto un titolo ne è il seguito."""
    per_foglio: dict[str, list[int]] = {}
    for foglio, _, r in lette:
        if PREZZO in r:
            per_foglio.setdefault(foglio, [0, 0])[CODICE in r] += 1
    spezzati = {f for f, (senza, con) in per_foglio.items() if senza > max(5, con)}
    if not spezzati:
        return lette
    out, unite, sospeso = [], 0, None
    for foglio, riga, r in lette:
        if foglio not in spezzati:
            out.append((foglio, riga, r))
        elif CODICE in r:
            r = {k: list(v) for k, v in r.items()}
            out.append((foglio, riga, r))
            sospeso = None if PREZZO in r else (foglio, r)
        elif sospeso is not None and sospeso[0] == foglio:
            for k, v in r.items():
                sospeso[1].setdefault(k, []).extend(v)
            if PREZZO in r:
                unite, sospeso = unite + 1, None
        else:
            out.append((foglio, riga, r))
    p.avvisi.append(f"Nel foglio il codice e il prezzo stanno su righe diverse: AURA ha unito {unite} coppie di righe")
    return out


def quota_del_costo(righe: Iterable[tuple[Decimal | None, Decimal | None, Decimal | None, Decimal | None]]) -> bool:
    """True se le percentuali della manodopera sono riferite al costo (prezzo senza spese generali e utile) e non al prezzo. Righe =
    (percentuale, importo della manodopera, costo, prezzo). Senza l'importo: quale dei due prodotti dà centesimi interi."""
    sul_costo = sul_prezzo = 0
    for q, euro, costo, prezzo in righe:
        if not q or not costo or not prezzo or q < 1 or abs(prezzo - costo) < prezzo / 50:
            continue
        if euro:
            a, b = abs(euro * 100 / costo - q), abs(euro * 100 / prezzo - q)
        else:
            a, b = (abs(x - cent(x)) for x in (q * costo / 100, q * prezzo / 100))
            if min(a, b) > Decimal("0.0001"):
                continue
        sul_costo += a < b
        sul_prezzo += b < a
    return sul_costo > 5 * sul_prezzo


def percento(n: Decimal) -> Decimal:
    return n.quantize(Decimal("0.001"), ROUND_HALF_UP) if abs(n) < 10**6 else Decimal(999999)


def porta_al_prezzo(p: Prezzario, quote: list[tuple]) -> None:
    """In AURA l'incidenza è la quota del prezzo finale: se il file la dà sul costo si riporta al prezzo. Righe = (voce, campo,
    percentuale, importo, costo, prezzo)."""
    if not quota_del_costo((q, euro, costo, prezzo) for _, campo, q, euro, costo, prezzo in quote if campo == MANODOPERA):
        return
    for v, campo, q, euro, costo, prezzo in quote:
        if costo and prezzo:
            setattr(v, campo, percento(q * costo / prezzo))
            continue
        if euro and prezzo:
            setattr(v, campo, percento(euro * 100 / prezzo))
            continue
        setattr(v, campo, None)  # senza il costo anche uno zero non dice nulla
        if q:
            p.problemi.append({"tipo": "incidenza", "codice": v.codice, "origine": v.origine,
                               "messaggio": f"{CAMPI[campo]}: {q.normalize():f}% riferita al costo, che per questa voce manca; lasciata vuota"})  # fmt: skip
    p.avvisi.append("Nel file l'incidenza della manodopera è la quota del costo senza spese generali e utile: AURA la riporta al prezzo finale "
                    "(valori più bassi di quelli pubblicati)")  # fmt: skip


def _voci_griglia(p: Prezzario, lette: list, scala: str, piu_fogli: bool) -> None:
    def colonna(campo: str):
        return [v for _, _, r in lette for _, v in r.get(campo, ())]

    lettori = {}
    for campo in _NUMERICI:
        lettori[campo], ambiguo = _lettore_numeri(colonna(campo))
        if ambiguo and campo == PREZZO:
            p.dubbio("Prezzi con il punto e tre cifre («1.234»): letti come decimali (1,234). Se sono migliaia, scrivi i numeri con la virgola")
    # incidenze: se nessun valore supera 1 sono frazioni (0,35 = 35%), come nelle celle in formato percentuale
    incidenze: list[Decimal] = []
    manodopere = 0
    for campo in INCIDENZE:  # la manodopera è la prima
        for v in colonna(campo):
            try:
                n = lettori[campo](v)
            except ValueError:
                continue
            if n:
                incidenze.append(n)
                manodopere += campo == MANODOPERA
    # celle in formato percentuale: il valore è una frazione; se lo sono solo alcune colonne, le altre contengono già percentuali
    formati = {c.campo: p.formati.get(c.titolo) == {"%"} for c in p.colonne if c.campo in INCIDENZE and p.formati.get(c.titolo)}
    if scala == "auto" and any(formati.values()):
        frazioni = {c for c in INCIDENZE if formati.get(c, True)}
    else:
        frazioni = set(INCIDENZE) if scala == "frazione" or (scala != "percento" and incidenze and max(incidenze) <= 1) else set()
    frazione = bool(frazioni)
    if incidenze:
        p.scala = "frazione" if frazione else "percento"
        piccole, quante = sum(0 < n < 1 for n in incidenze[:manodopere]), manodopere
        if frazione and scala != "frazione":
            p.avvisi.append("Incidenze scritte come frazioni (0,35): importate come percentuali (35%)")
        elif not frazione and piccole > max(3, quante * 0.1):
            p.avvisi.append(f"{piccole} incidenze sono minori di 1: controlla se nel file ci sono sia percentuali (35) sia frazioni (0,35)")

    titoli: dict[str, str] = {}  # codice delle righe senza prezzo né unità di misura → testo
    prezzi = []
    for v in colonna(PREZZO):
        try:
            n = lettori[PREZZO](v)
        except ValueError:
            continue
        if n is not None:
            prezzi.append(n)
    mostrati = set().union(*(p.formati.get(c.titolo, set()) for c in p.colonne if c.campo == PREZZO))
    # il prezzo è quello che il foglio mostra: due decimali anche se la cella ne contiene di più
    decimali = next(iter(mostrati)) if len(mostrati) == 1 and mostrati <= {2, 3, 4, 5} else 2 if _al_centesimo(prezzi) else None
    # voci in percentuale scritte come frazioni nelle celle (0,5 = 50%): tutte piccole e quasi tutte sotto l'unità
    percentuali = [abs(v) for _, _, r in lette for _, v in r.get(PREZZO, ()) if isinstance(v, int | float) and [_testo(u) for _, u in r.get(UM, ())] == ["%"]]
    centuplica = len(percentuali) > 3 and max(percentuali) <= 5 and sum(v < 1 for v in percentuali) > len(percentuali) / 2
    if centuplica:
        p.avvisi.append(f"{len(percentuali)} voci con unità «%» sono scritte come frazioni (0,5): importate come percentuali (50)")
    arrotondati, premesse, sciolta, illeggibili = 0, 0, False, 0
    unita = colonna(UM)
    uno = sum(isinstance(v, str) and bool(re.match(r"1 \D", v)) for v in unita) > len(unita) / 2  # «1 cad», «1 m²»: l'unità è cad, m²
    quote: list[tuple] = []
    for n_voce, (foglio, riga, r) in enumerate(lette):
        origine = f"{foglio} riga {riga}" if piu_fogli else f"riga {riga}"

        def testo(campo: str, unione: str = "\n") -> str:
            return unione.join(dict.fromkeys(t for _, v in r.get(campo, ()) if (t := _testo(v)) and not vuoto(t)))

        codice = re.sub(r"\s+", " ", testo(CODICE)).strip()
        descrizione = unisci(*(_testo(v) for _, v in r.get(DESCRIZIONE, ()))) or testo(RIDOTTA)
        numeri: dict[str, Any] = {}
        for campo in lettori:
            for titolo, v in r.get(campo, ()):
                try:
                    n = lettori[campo](v)
                except ValueError:
                    illeggibili += campo == PREZZO
                    if codice:
                        p.problemi.append({"tipo": "numero", "codice": codice, "origine": origine,
                                           "messaggio": f"{CAMPI[campo]}: «{_testo(v)[:40]}» non è un numero"})  # fmt: skip
                    continue
                if campo == ALTRO_PREZZO:
                    if n is not None:
                        numeri.setdefault(campo, {})[titolo] = format(n, "f")
                else:
                    numeri[campo] = n
        prezzo = numeri.get(PREZZO)
        if prezzo is not None and centuplica and testo(UM) == "%":
            prezzo = numeri[PREZZO] = prezzo * 100
        if prezzo is not None:
            prezzo = prezzo.quantize(Decimal("0.0000001"))  # 681,06499999999994 è solo il modo in cui Excel scrive 681,065
        if prezzo is not None and decimali is not None and prezzo != (tondo := prezzo.quantize(Decimal(1).scaleb(-decimali), ROUND_HALF_UP)):
            arrotondati += 1
            prezzo = tondo
        prezzo = _prezzo(prezzo)
        um = testo(UM).removeprefix("€/").strip()
        um = "" if uno and um.startswith("null") else CORPO.get(um, re.sub(r"^1 (?=\D)", "", um) if uno else um)
        if not codice:
            if (descrizione and um) or prezzo:
                p.problemi.append({"tipo": "senza_codice", "codice": "", "origine": origine, "messaggio": f"voce senza codice: «{descrizione[:60]}»" + (f", prezzo {prezzo.normalize():f}" if prezzo else "")})
            p.righe_saltate += 1
            sciolta = len(descrizione) > 40 and not descrizione.isupper()
            continue
        premesse += sciolta
        sciolta = False
        if prezzo is None and not um:  # capitolo o voce che raccoglie più articoli
            if descrizione:
                titoli[codice] = descrizione
            p.righe_saltate += 1
            continue
        padre, capitoli = _padre(codice, titoli)
        alti = [t for _, v in r.get(CAPITOLO, ()) if (t := _testo(v))]
        if schede := [t for t in alti if scheda(t)]:
            padre = unisci(*schede, padre)
        intera = con_padre(padre, descrizione)
        ridotta = testo(RIDOTTA) or (descrizione if padre and intera != descrizione else "")
        v = Voce(codice, intera, testo(ARTICOLO) or None, ridotta[:500] if ridotta and ridotta != intera else None, um or None, prezzo,
                 numeri.get(ALTRO_PREZZO), capitolo=SEPARATORE.join(dict.fromkeys(x for t in alti if (x := titolo_breve(t)))) or SEPARATORE.join(capitoli) or None, ordine=n_voce,
                 origine=origine)  # fmt: skip
        for campo in INCIDENZE:
            n = numeri.get(campo)
            euro = numeri.get(f"{campo}_euro")
            if campo == SICUREZZA and euro is not None and prezzo:  # l'importo è più preciso, e in alcuni fogli la percentuale è sbagliata
                n = euro * 100 / prezzo
            elif n is not None:
                n = n * 100 if campo in frazioni else n
                if campo != SICUREZZA:
                    quote.append((v, campo, n, euro, numeri.get(COSTO), numeri.get(PREZZO)))
            elif euro is not None and prezzo:
                n = euro * 100 / prezzo
            if n is not None:
                setattr(v, campo, percento(n))
        p.voci.append(v)
    porta_al_prezzo(p, quote)
    costi = [(numeri_costo, prezzo) for _, _, _, _, numeri_costo, prezzo in quote if numeri_costo and prezzo and prezzo > 0]
    if sum(c > x for c, x in costi) > len(costi) / 10:
        p.dubbio("Il prezzo è spesso più basso di quello senza spese generali e utile: controlla quale colonna contiene il prezzo")
    if illeggibili > max(3, len(p.voci) * 0.05):
        p.dubbio(f"{illeggibili} prezzi non si leggono come numeri: controlla quale colonna contiene il prezzo")
    if arrotondati:
        p.avvisi.append(f"{arrotondati} prezzi hanno più decimali di quelli mostrati dal foglio: arrotondati a {decimali} decimali" if mostrati else
                        f"{arrotondati} prezzi hanno più di due decimali in un elenco al centesimo: arrotondati al centesimo")  # fmt: skip
    if premesse:
        p.avvisi.append(f"{premesse} testi senza codice stanno subito sopra una voce e potrebbero esserne la premessa: non sono importati, perché il "
                        "foglio non dice a quali voci valgono. Se il prezzario c'è anche in XML o XPWE, usa quello")  # fmt: skip


_ULTIMO = re.compile(r"[.\-/ _]+([^.\-/ _]+)$")


def _antenati(codice: str) -> Iterable[str]:
    while m := _ULTIMO.search(codice):
        codice = codice[: m.start()]
        yield codice


def _padre(codice: str, titoli: dict[str, str]) -> tuple[str, list[str]]:
    """(testo della voce che l'articolo completa, titoli dei capitoli dal più ampio). Completa la voce un articolo contraddistinto da
    una lettera («A11.000.035.a») o il cui padre ha un testo lungo; gli altri antenati sono capitoli."""
    padre, capitoli = "", []
    m = _ULTIMO.search(codice)
    for n, a in enumerate(_antenati(codice)):
        t = titoli.get(a)
        if not t:
            continue
        if n == 0 and m and (m[1].isalpha() or (len(t) > 80 and not t.isupper())):
            padre = t
        else:
            capitoli.append(re.sub(r"\s+", " ", t.split("\n")[0])[:150])
    return padre, capitoli[::-1]


# --------------------------------------------------------------------------- XML


def _nome(e) -> str:
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


def _radice_xml(contenuto: bytes, grande: bool = False):
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", contenuto[:100_000], re.I):
        raise PrezzarioNonValido("Il file XML contiene una DTD: non viene letto")
    try:
        r = etree.fromstring(contenuto, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=grande,
                                                        remove_comments=True, remove_pis=True))  # fmt: skip
    except (etree.XMLSyntaxError, ValueError) as e:
        raise PrezzarioNonValido(f"Il file XML non è valido (riga {getattr(e, 'lineno', None) or '?'})") from e
    if r.getroottree().docinfo.doctype:
        raise PrezzarioNonValido("Il file XML contiene una DTD: non viene letto")
    return r


def _figli(e, nome: str) -> list:
    return [f for f in e if _nome(f) == nome]


def _descrizioni(e, nome: str) -> tuple[str, str]:
    """(breve, estesa) in italiano, o nella prima lingua presente."""
    trovate = _figli(e, nome)
    f = next((x for x in trovate if (x.get("lingua") or "it").lower().startswith("it")), trovate[0] if trovate else None)
    if f is None:
        return "", ""
    breve, estesa = _testo(f.get("breve")), _testo(f.get("estesa")) or _testo(f.text)
    return breve, estesa or breve


def _six(r) -> Prezzario:
    p = Prezzario("XML six")
    prezzari = [e for e in r.iter() if _nome(e) == "prezzario"]
    if not prezzari:
        raise PrezzarioNonValido("Il file XML non contiene un prezzario")
    if len(prezzari) > 1:
        p.dubbio(f"Il file contiene {len(prezzari)} prezzari: è letto il primo")
    prezzario = prezzari[0]
    p.titolo = _descrizioni(prezzario, "przDescrizione")[1] or None
    capitoli: dict[str, str] = {}
    for g in r.iter():
        if _nome(g) != "gruppo":
            continue
        nomi: dict[str, str] = {}
        for v in _figli(g, "grpValore"):
            nomi[v.get("vlrId") or ""] = _descrizioni(v, "vlrDescrizione")[0]
        for v in _figli(g, "grpValore"):
            pezzi = (v.get("vlrId") or "").split(".")
            percorso = [nomi.get(".".join(pezzi[: i + 1]), "") for i in range(len(pezzi))]
            capitoli.setdefault(v.get("grpValoreId") or "", SEPARATORE.join(x for x in percorso if x))
    per_codice = {m[1]: nome for p_ in capitoli.values() for nome in p_.split(SEPARATORE) if (m := re.match(r"(\S+) - ", nome))}
    um = {}
    for u in _figli(prezzario, "unitaDiMisura"):  # il simbolo può essere troncato («100» per «100 kg»): vale il nome che lo completa
        simbolo, nomi = _testo(u.get("simbolo")), (_testo(u.get("udmId")), _descrizioni(u, "udmDescrizione")[0])
        um[u.get("unitaDiMisuraId")] = max((x for x in (simbolo, *nomi) if x.startswith(simbolo)), key=len, default="")[:30]
    listini = {q.get("listaQuotazioneId"): _descrizioni(q, "lqtDescrizione")[0] or f"prezzo {n}"
               for n, q in enumerate(_figli(prezzario, "listaQuotazione"), 1)}  # fmt: skip
    # il prezzo è quello con spese generali e utile: mai un listino di prezzi netti (Bolzano)
    netti = {k for k, nome in listini.items() if re.search(r"(?i)\bnett|senza|al netto", nome)}
    primo = next((k for k in listini if k not in netti), None)
    if len(listini) > 1:
        p.avvisi.append(f"Il file ha {len(listini)} listini: il prezzo è «{listini.get(primo, 'nessuno')}», gli altri restano come altri prezzi")
    if listini and primo is None:
        p.dubbio("Il file contiene solo prezzi netti, senza spese generali e utile")
    titoli: dict[str, str] = {}
    brevi: dict[str, str] = {}
    leggi_numero, _ = _lettore_numeri(())
    prodotti = _figli(prezzario, "prodotto")
    for n, e in enumerate(prodotti):
        codice = _testo(e.get("prdId"))
        breve, estesa = _descrizioni(e, "prdDescrizione")
        quote = {q.get("listaQuotazioneId"): q for q in _figli(e, "prdQuotazione")}
        if not codice:
            p.righe_saltate += 1
            continue
        if not quote and not e.get("unitaDiMisuraId"):  # titolo o voce che raccoglie gli articoli
            if (e.get("voce") or "").lower() == "true":
                titoli[codice] = estesa
            brevi[codice] = re.sub(r"\s+", " ", breve or estesa)[:150]
            p.righe_saltate += 1
            continue
        origine = f"voce {n + 1} del file"
        contenitore = next((a for a in _antenati(codice) if a in titoli), None)
        padre = titoli.get(contenitore, "")
        intera = con_padre(padre, estesa)
        if intera != estesa:
            ridotta = estesa
        else:  # la breve tagliata dal programma non aggiunge nulla
            ridotta = "" if "..." in breve or estesa.startswith(breve) else breve
        unita = um.get(e.get("unitaDiMisuraId")) or None
        v = Voce(codice, intera, None, ridotta[:500] or None, CORPO.get(unita, unita),
                 ordine=n, origine=origine)  # fmt: skip
        for lista, q in quote.items():
            try:
                valore = _prezzo(leggi_numero(q.get("valore")))
            except ValueError:
                p.problemi.append({"tipo": "numero", "codice": codice, "origine": origine, "messaggio": f"prezzo «{q.get('valore')}» non leggibile"})
                continue
            if lista == primo or (len(quote) == 1 and lista not in netti):
                v.prezzo = valore
            elif valore is not None:
                v.altri_prezzi = {**(v.altri_prezzi or {}), listini.get(lista, str(lista)): format(valore, "f")}
        for campo, nomi in ((MANODOPERA, ("incidenzaManodopera",)), (SICUREZZA, ("incidenzaSicurezza", "onereSicurezza")),
                            (MATERIALI, ("incidenzaMateriali",)), (ATTREZZATURE, ("incidenzaAttrezzature", "incidenzaNoli"))):  # fmt: skip
            t = next((_testo(f.text) for f in e if _nome(f) in nomi and _testo(f.text)), "") or next((_testo(e.get(n)) for n in nomi if e.get(n)), "")
            if t:
                try:
                    setattr(v, campo, percento(leggi_numero(t)))
                except ValueError:
                    p.problemi.append({"tipo": "numero", "codice": codice, "origine": origine, "messaggio": f"{CAMPI[campo]} «{t[:40]}» non leggibile"})
        g = _figli(e, "prdGrpValore")
        v.capitolo = capitoli.get(g[0].get("grpValoreId") or "") if g else None
        if not v.capitolo:  # senza rimando ai capitoli: dal codice
            v.capitolo = SEPARATORE.join([per_codice[a] for a in _antenati(codice) if a in per_codice][::-1])
        if not v.capitolo:  # nessun gruppo nel file: i titoli dei codici che contengono la voce
            v.capitolo = SEPARATORE.join([brevi[a] for a in _antenati(codice) if brevi.get(a) and a != contenitore][::-1])
        v.capitolo = v.capitolo or None
        p.voci.append(v)
    if troncate := sum(bool(v.um and re.search(r"^\d+$| x$|^a c$|^pai$", v.um)) for v in p.voci):
        p.avvisi.append(f"{troncate} voci hanno l'unità di misura troncata nel file (per esempio «t x», «100»): controllale sul prezzario pubblicato")
    p.scala = "percento"
    return p


_COMPONENTI = re.compile(r"(?i)analisi|risors|componen|dettagli|elementar|sottovoc")


def _propri(e) -> dict[str, str]:
    """I dati dell'elemento: attributi, figli con un testo e figli unici con attributi o testi (unitaMisura/codice)."""
    out = {etree.QName(k).localname: v for k, v in e.attrib.items()}
    figli = [f for f in e if _nome(f)]
    quanti = Counter(_nome(f) for f in figli)
    if e.text and e.text.strip() and not figli:
        out["testo"] = e.text
    for f in figli:
        nome = _nome(f)
        if quanti[nome] > 1:
            continue
        if f.text and f.text.strip():
            out.setdefault(nome, f.text)
        for k, v in f.attrib.items():
            out.setdefault(f"{nome}.{etree.QName(k).localname}", v)
        if not any(len(x) for x in f) and len({_nome(x) for x in f}) == len(f):
            for x in f:
                if x.text and x.text.strip():
                    out.setdefault(f"{nome}.{_nome(x)}", x.text)
    return out


def _griglia_xml(r) -> tuple[Griglia, list[str]]:
    """(griglia, dubbi). Una riga per ogni elemento che si ripete e porta un codice e un prezzo; colonne = i suoi dati, più gli
    attributi degli elementi che lo contengono. Se le voci ne contengono altre (analisi, risorse) non si può sapere quale prezzo è
    quello giusto: il file è rifiutato."""
    gruppi: dict[str, list] = {}
    for e in r.iter():
        if _nome(e) and (e.attrib or len(e)):
            gruppi.setdefault(_nome(e), []).append(e)

    def punti(elementi: list) -> int:
        campi = set(_proposta(list(dict.fromkeys(k for x in elementi[:: max(1, len(elementi) // 20)][:20] for k in _propri(x)))).values())
        return len(campi) if PREZZO in campi and campi & {CODICE, DESCRIZIONE} else 0

    candidati = {k: n * len(v) for k, v in gruppi.items() if len(v) > 1 and (n := punti(v))}
    if not candidati:
        raise PrezzarioNonValido("Struttura XML non riconosciuta: usa il foglio Excel o l'XPWE dello stesso prezzario")
    nome = max(candidati, key=candidati.get)
    con_prezzo = {k for k, v in gruppi.items() if any(riconosci(t) == PREZZO for x in v[:50] for t in _propri(x))}
    sopra = {_nome(a) for e in gruppi[nome] for a in e.iterancestors()}
    sotto = {_nome(x) for e in gruppi[nome] for x in e.iterdescendants()}
    if _COMPONENTI.search(nome) or any(_COMPONENTI.search(x) for x in sopra | sotto) or sopra & con_prezzo or sotto & (con_prezzo | set(candidati)):
        raise PrezzarioNonValido("Il file XML contiene analisi o voci annidate in altre: AURA non può sapere quale prezzo è quello della voce. "
                                 "Usa il foglio Excel o l'XPWE dello stesso prezzario")  # fmt: skip
    dubbi = []
    if len(candidati) > 1:
        dubbi.append(f"Il file XML ha più elenchi possibili ({', '.join(sorted(candidati))}): AURA propone «{nome}»")
    righe: list[dict[str, str]] = []
    for e in gruppi[nome]:
        riga = _propri(e)
        padre, livello = e.getparent(), 1
        while padre is not None and livello <= 4:
            for k, v in padre.attrib.items():
                riga.setdefault(f"{_nome(padre)}/{etree.QName(k).localname}", v)
            padre, livello = padre.getparent(), livello + 1
        righe.append(riga)
    titoli = list(dict.fromkeys(k for r_ in righe for k in r_))[:200]
    return {nome: [titoli, *([r_.get(t) for t in titoli] for r_ in righe)]}, dubbi


# --------------------------------------------------------------------------- XPWE


def da_xpwe(doc: X.DocumentoXpwe) -> Prezzario:
    """Le voci dell'elenco prezzi di un XPWE (listino, computo o contabilità)."""
    p = Prezzario("XPWE", titolo=doc.dati_generali.get("oggetto") or None, avvisi=list(doc.avvisi), scala="percento")
    titoli: dict[str, str] = {}
    for n, e in enumerate(doc.elenco):
        if not e.codice:
            if e.testo:
                p.problemi.append({"tipo": "senza_codice", "codice": "", "origine": f"voce {n + 1} dell'elenco", "messaggio": f"voce senza codice: «{e.testo[:60]}»"})
            p.righe_saltate += 1
            continue
        if e.tipo or e.flags & X.SOLO_DESCRIZIONE or (e.prezzo in (None, 0) and not e.um):
            titoli[e.codice] = e.testo
            p.righe_saltate += 1
            continue
        padre = next((titoli[a] for a in _antenati(e.codice) if a in titoli), "") if e.codice[-1:].isalpha() else ""
        intera = con_padre(padre, e.testo)
        altri = {f"prezzo {i}": format(x, "f") for i, x in enumerate(e.prezzi[1:], 2) if x}
        ridotta = e.descrizione_ridotta if e.descrizione_ridotta != intera else ""
        p.voci.append(Voce(e.codice, intera, e.articolo or None, (e.testo if intera != e.testo else ridotta)[:500] or None, e.um or None,
                           _prezzo(e.prezzo), altri or None, e.manodopera, Decimal(100) if e.di_sicurezza and e.sicurezza is None else e.sicurezza, e.materiali, e.attrezzature,
                           SEPARATORE.join(x for x in e.capitolo if x) or None, n, f"voce {n + 1} dell'elenco"))  # fmt: skip
    return p


# --------------------------------------------------------------------------- ingresso


ESTENSIONI = ("xpwe", "xlsx", "xlsm", "xls", "ods", "csv", "txt", "xml", "zip")


def griglia(contenuto: bytes, nome: str) -> Griglia:
    """Righe e celle di un foglio di calcolo (.xlsx, .xls, .ods) o di un CSV."""
    estensione = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if estensione in ("csv", "txt"):
        return _csv(contenuto)
    if estensione == "ods":
        return _ods(contenuto)
    if contenuto[:4] == b"PK\x03\x04":
        try:
            return _xlsx(contenuto)
        except PrezzarioNonValido:
            raise
        except Exception as e:  # noqa: BLE001 - openpyxl solleva errori di ogni tipo su un file danneggiato
            raise PrezzarioNonValido("Il foglio di calcolo non si legge: salvalo di nuovo in .xlsx") from e
    if contenuto[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        from common.energia.importa import leggi_fogli

        try:
            return leggi_fogli(contenuto, "x.xls")
        except Exception as e:  # noqa: BLE001 - idem per xlrd
            raise PrezzarioNonValido("Il foglio di calcolo .xls non si legge: salvalo in .xlsx") from e
    raise PrezzarioNonValido("Il contenuto del file non è un foglio di calcolo Excel")


def leggi(contenuto: bytes, nome: str, mappa: dict[str, str] | None = None, fogli: list[str] | None = None, scala: str = "auto",
          doppi: str = "prima") -> Prezzario:  # fmt: skip
    """Prezzario dal contenuto di un file. `mappa` = {titolo della colonna: campo} corretta dall'utente (vuota: proposta di AURA);
    `fogli` = quelli da leggere; `scala` delle incidenze: auto, percento, frazione; `doppi`: prima o ultima voce a parità di codice.
    Un archivio .zip può contenere più file dello stesso prezzario. Se il risultato è `incerto` serve la conferma di una persona."""
    from common.contabilita import prezzari_formati as F

    estensione = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if estensione not in ESTENSIONI:
        raise PrezzarioNonValido("Formato non previsto: XPWE, Excel (.xlsx, .xls), OpenOffice (.ods), CSV o XML")
    if not contenuto.strip():
        raise PrezzarioNonValido("Il file è vuoto")
    if contenuto[:4] == b"PK\x03\x04" and estensione == "zip":
        return F.insieme(F.dallo_zip(contenuto), mappa, fogli, scala, doppi)
    try:
        if estensione == "xpwe" or (estensione == "xml" and b"<PweDocumento" in contenuto[:4096]):
            return controlla(da_xpwe(X.leggi(contenuto)), doppi)
    except X.XpweNonValido as e:
        raise PrezzarioNonValido(str(e)) from e
    if estensione == "xml":
        contenuto, avvisi = F.pulisci(contenuto)
        if formato := F.riconosci(contenuto):
            p = controlla(F.leggi_xml(contenuto, formato), doppi)
        else:
            if len(contenuto) > MASSIMO_ALBERO:
                raise PrezzarioNonValido("Il file XML è troppo grande per una struttura che AURA non conosce")
            r = _radice_xml(contenuto)
            if _nome(r) == "Documento" and any(_nome(e) == "prodotto" for e in r.iter()):
                p = controlla(_six(r), doppi)
            else:
                fogli_xml, dubbi = _griglia_xml(r)
                p = _da_griglia(fogli_xml, "XML", mappa, fogli, scala, doppi)
                for dubbio in dubbi:
                    p.dubbio(dubbio)
        p.avvisi += avvisi
        return p
    contenuti = griglia(contenuto, nome)
    if estensione in ("csv", "txt") and mappa is None and (parti := F.tariffa_per_parti(contenuti["CSV"])) is not None:
        return controlla(parti, doppi)
    tipo = {"csv": "CSV", "txt": "CSV", "ods": "OpenDocument"}.get(estensione, "Excel")
    return _da_griglia(contenuti, tipo, mappa, fogli, scala, doppi)


def leggi_insieme(files: list[tuple[bytes, str]], mappa: dict[str, str] | None = None, fogli: list[str] | None = None, scala: str = "auto",
                  doppi: str = "prima") -> Prezzario:  # fmt: skip
    """Un solo prezzario da più file (contenuto, nome) scaricati a parte: le parti si uniscono, le analisi si ignorano, e dello stesso
    elenco in più formati si legge il migliore. Gli avvisi dicono che cosa è stato usato."""
    from common.contabilita import prezzari_formati as F

    if not files:
        raise PrezzarioNonValido("Nessun file da leggere")
    if sum(len(c) for c, _ in files) > MASSIMO_DECOMPRESSO:
        raise PrezzarioNonValido("I file sono troppo grandi")
    return F.insieme([((lambda c=c: c), n) for c, n in files], mappa, fogli, scala, doppi)
