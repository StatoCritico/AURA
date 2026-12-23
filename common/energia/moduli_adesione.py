"""Energia – compilazione dei moduli Excel di adesione alle convenzioni di fornitura.

L'utente carica il modulo della centrale di committenza (vuoto o quello dell'anno prima): [Modulo] riconosce la riga
delle intestazioni dei punti di fornitura e la compila con i dati di AURA. La corrispondenza intestazione → dato sta in
moduli_adesione.yaml.

Il file non passa da openpyxl in scrittura: openpyxl perde le convalide «estensione» (gli elenchi a discesa che leggono
da un altro foglio), presenti in tutti e quattro i moduli esaminati. Si modifica solo l'XML dei fogli compilati, cella
per cella; ogni altra parte del pacchetto resta identica byte per byte, tranne workbook.xml (ricalcolo all'apertura) e,
se cambia l'elenco delle formule, calcChain.xml, che Excel ricrea da sé.

Regole: le formule del modulo non si toccano; nessun dato inventato: quello che manca si elenca ([Esito.mancanti]); un
valore che non è nell'elenco a discesa della cella non si scrive e si segnala.
"""

from __future__ import annotations

import re
import unicodedata
import warnings
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any

import yaml
from lxml import etree
from openpyxl import load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.cell import coordinate_from_string, range_boundaries
from openpyxl.utils.datetime import to_excel

MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
        "novembre", "dicembre")  # fmt: skip
MAX_ESPANSO = 200 * 1024 * 1024  # byte del pacchetto decompresso
_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_N = f"{{{_NS}}}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_XM = "{http://schemas.microsoft.com/office/excel/2006/main}"
_X14 = "{http://schemas.microsoft.com/office/spreadsheetml/2009/9/main}"
_LIBERI = {"consumo_annuo", "potenza_impegnata_kw", "potenza_disponibile_kw", "capacita_giornaliera", "data_inizio", "data_fine",
           "determina", "data_determina", "determina_e_data", "numero_ordine"}  # fmt: skip
_ISTRUZIONE = re.compile(r"^(obbligator|facoltativ|non modificare|calcolo automatico|automatic)", re.IGNORECASE)


class ModuloNonValido(ValueError):
    """Il file non è un modulo compilabile (messaggio per l'utente)."""


def norma(v: Any) -> str:
    """Testo confrontabile: minuscolo, senza accenti né punteggiatura."""
    return _norma(str(v if v is not None else ""))


@lru_cache(maxsize=20_000)
def _norma(testo: str) -> str:
    t = unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


@lru_cache(maxsize=1)
def regole() -> dict[str, Any]:
    return yaml.safe_load((Path(__file__).with_name("moduli_adesione.yaml")).read_text(encoding="utf-8"))


@dataclass
class Colonna:
    indice: int  # da 1
    intestazione: str
    sezione: str = ""
    campo: str | None = None
    obbligatoria: bool = False
    condizione: str | None = None  # testo delle istruzioni, se l'obbligo è condizionato
    formula: bool = False
    suggerito: Any = None  # valore uguale in tutte le righe del modulo caricato
    sempre: bool = False  # il valore suggerito prevale sul dato di AURA
    alternativa: str | None = None
    opzioni: list[Any] | None = None

    @property
    def lettera(self) -> str:
        return get_column_letter(self.indice)

    @property
    def chiave(self) -> str:
        """Identifica la colonna nella mappatura della convenzione (le intestazioni si ripetono fra le sezioni)."""
        return f"{norma(self.sezione)}|{norma(self.intestazione)}"


@dataclass
class Intestazioni:
    riga: int  # da 1
    tipo: str  # POD o PDR
    colonna_codice: int
    colonne: dict[int, Colonna]

    @property
    def note(self) -> int:
        """Colonne riconosciute, senza i dodici mesi: un riepilogo di consumi mensili non è un modulo di adesione."""
        return sum(c.campo is not None and not c.campo.startswith("mese:") for c in self.colonne.values())


def _corrisponde(intestazione: str, sinonimi: list[str]) -> bool:
    return any(intestazione.startswith(s[:-1]) if s.endswith("*") else intestazione == s for s in sinonimi)


def _campo(intestazione: str, sezione: str) -> dict[str, Any] | None:
    """Regola della colonna; {"campo": "mese:N"} per i consumi mensili («Gennaio 2027»)."""
    h, s = norma(intestazione), norma(sezione)
    if m := re.fullmatch(rf"(?:vol(?:ume)? )?({'|'.join(MESI)})(?: \d{{4}})?", h):
        return {"campo": f"mese:{MESI.index(m[1]) + 1}"}
    con = [r for r in regole()["colonne"] if r.get("sezione") and r["sezione"] in s]
    for r in con + [r for r in regole()["colonne"] if not r.get("sezione")]:
        if _corrisponde(h, r["intestazioni"]):
            return r
    return None


def riconosci(righe: list[list[Any]], minimo: int = 6) -> Intestazioni | None:
    """Riga delle intestazioni dei punti di fornitura fra le prime 40: contiene il POD o il PDR e almeno [minimo]
    intestazioni conosciute. `righe`: valori delle celle, dalla prima riga del foglio."""
    migliore: Intestazioni | None = None
    for i, riga in enumerate(righe[:40]):
        nomi = [norma(v) for v in riga]
        chiave = next(((t, j) for t, s in regole()["codice"].items() for j, n in enumerate(nomi) if n in s), None)
        if chiave is None:
            continue
        sopra = righe[i - 1] if i else []
        colonne: dict[int, Colonna] = {}
        sezione = ""
        for j in range(max(len(riga), len(sopra))):
            su = sopra[j] if j < len(sopra) else None
            if su not in (None, ""):
                sezione = str(su)
            v = riga[j] if j < len(riga) else None
            if v in (None, ""):
                if su in (None, "") or norma(su) in ("n",) or len(norma(su)) > 60:
                    continue
                v, sez = su, ""  # intestazione su due righe unite (es. «Eventuali note»)
            else:
                sez = sezione
            c = Colonna(j + 1, re.sub(r"\s+", " ", str(v)).strip(), sez)
            if chiave[1] == j:
                c.campo, c.obbligatoria = "codice", True
            elif r := _campo(c.intestazione, sez):
                c.campo, c.obbligatoria = r["campo"], bool(r.get("obbligatoria"))
                c.alternativa, c.sempre = r.get("alternativa"), bool(r.get("sempre"))
            colonne[j + 1] = c
        trovata = Intestazioni(i + 1, chiave[0], chiave[1] + 1, colonne)
        if trovata.note >= minimo and (migliore is None or trovata.note > migliore.note):
            migliore = trovata
    return migliore


def _istruzioni(c: Colonna, testo: str) -> None:
    """«Obbligatorio», «Obbligatorio solo se presente», «Facoltativo»…: obbligo e condizione della colonna."""
    t = norma(testo)
    c.obbligatoria = t.startswith("obbligator")
    if c.obbligatoria and re.match(r"obbligator\w+ (solo )?(se|per)\b", t):
        c.obbligatoria, c.condizione = False, re.sub(r"\s+", " ", testo).strip()


@dataclass
class Punto:
    """Punto di fornitura da scrivere: `valori` campo → valore (chiavi di moduli_adesione.yaml), `nome` per i messaggi."""

    nome: str
    valori: dict[str, Any]


@dataclass
class Esito:
    contenuto: bytes
    punti: int
    mancanti: list[dict[str, Any]] = field(default_factory=list)  # colonna obbligatoria senza dato, con i punti
    avvisi: list[str] = field(default_factory=list)
    testata: list[dict[str, Any]] = field(default_factory=list)


class Modulo:
    """Modulo Excel caricato dall'utente."""

    def __init__(self, contenuto: bytes):
        try:
            self._zip = zipfile.ZipFile(BytesIO(contenuto))
            if sum(i.file_size for i in self._zip.infolist()) > MAX_ESPANSO:
                raise ModuloNonValido("Il file è troppo grande")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # convalide «estensione»: si leggono e si conservano dall'XML
                self.libro = load_workbook(BytesIO(contenuto))
        except ModuloNonValido:
            raise
        except Exception as e:
            raise ModuloNonValido("Il file non è un foglio di calcolo .xlsx: se è un .xls salvalo come .xlsx") from e
        self._percorsi = self._percorsi_fogli()
        self._alberi: dict[str, Any] = {}
        self._convalide: dict[str, list[tuple[list[tuple[int, int, int, int]], str, str, str | None]]] = {}
        self._indice: dict[str, tuple[Any, dict[int, Any]]] = {}  # foglio → sheetData e righe per numero
        self._celle: dict[tuple[str, int], dict[int, Any]] = {}
        self._elenchi: dict[tuple[str, str], list[Any] | None] = {}
        self._cambiate: set[str] = set()
        self._formule_cambiate = False
        self.foglio, self.int = self._trova()
        self.prima = self._prima_riga()
        self._completa_colonne()

    # ---------------------------------------------------------------- lettura

    def _percorsi_fogli(self) -> dict[str, str]:
        """Nome del foglio → parte XML del pacchetto."""
        rel = {r.get("Id"): r.get("Target") for r in etree.fromstring(self._zip.read("xl/_rels/workbook.xml.rels"))}
        wb = etree.fromstring(self._zip.read("xl/workbook.xml"))
        uscita = {}
        for s in wb.iter(_N + "sheet"):
            t = rel.get(s.get(_R + "id")) or ""
            uscita[s.get("name")] = t.lstrip("/") if t.startswith("/") else f"xl/{t}"
        return uscita

    def _righe(self, nome: str, quante: int = 40) -> list[list[Any]]:
        ws = self.libro[nome]
        return [list(r) for r in ws.iter_rows(min_row=1, max_row=min(ws.max_row, quante), max_col=min(ws.max_column, 400),
                                              values_only=True)]  # fmt: skip

    def _trova(self) -> tuple[str, Intestazioni]:
        trovati = [(ws.title, x) for ws in self.libro.worksheets if (x := riconosci(self._righe(ws.title)))]
        if not trovati:
            raise ModuloNonValido("Nessun foglio con l'elenco dei punti di fornitura: non trovo una riga di intestazioni con "
                                  "il POD o il PDR e i dati dell'indirizzo e della fornitura")  # fmt: skip
        return max(trovati, key=lambda x: x[1].note)

    @property
    def ws(self):
        return self.libro[self.foglio]

    def _prima_riga(self) -> int:
        """Prima riga dei punti: salta la riga delle istruzioni («Obbligatorio…») sotto le intestazioni."""
        r = self.int.riga + 1
        while r < self.int.riga + 4 and sum(bool(_ISTRUZIONE.match(str(self.ws.cell(r, c).value or ""))) for c in self.int.colonne) >= 3:
            r += 1
        return r

    def _completa_colonne(self) -> None:
        ws, col = self.ws, self.int.colonne
        if self.prima > self.int.riga + 1:  # istruzioni sotto le intestazioni
            for j, c in col.items():
                _istruzioni(c, str(ws.cell(self.int.riga + 1, j).value or ""))
        elif elenco := self._foglio_istruzioni():
            for j, c in col.items():
                c.obbligatoria = j in elenco
        k = self.int.colonna_codice
        ultima = min(ws.max_row, self.prima + 5000)
        self.piene = [r for r in range(self.prima, ultima + 1) if ws.cell(r, k).value not in (None, "")]
        self.vuote = [r for r in range(self.prima, min(ultima, self.prima + 1100) + 1) if r not in set(self.piene)]
        self._convalide_di(self.foglio)
        for j, c in col.items():
            valori = [ws.cell(r, j).value for r in self.piene]
            c.formula = any(_formula_viva(v) for v in valori) or any(_formula_viva(ws.cell(r, j).value) for r in self.vuote[:3])
            c.opzioni = self._opzioni(self.foglio, self.prima, j)[0]
            regola = _campo(c.intestazione, c.sezione) or {}
            if c.campo and not regola.get("suggerisci"):
                continue
            usati = valori or [ws.cell(r, j).value for r in self.vuote[:3]]
            pieni = [v for v in usati if v not in (None, "")]
            if pieni and len(pieni) == len(usati) and not _formula(pieni[0]) and len(set(map(str, pieni))) == 1:
                c.suggerito = _con_zeri(c.campo, pieni[0])
        # colonna del numero progressivo e valori già scritti nelle righe libere: restano
        self.progressivo = next((j for j in range(1, k) if j not in col and self._progressiva(j)), None)
        self.predefiniti = {j: v for j in col if self.vuote and (v := ws.cell(self.vuote[0], j).value) not in (None, "")
                            and not _formula(v)}  # fmt: skip

    def _progressiva(self, j: int) -> bool:
        v = [str(self.ws.cell(self.prima + i, j).value or "").removesuffix(".0") for i in range(3)]
        return v == ["1", "2", "3"]

    def _foglio_istruzioni(self) -> set[int] | None:
        """Foglio che elenca le colonne da compilare con la loro lettera («B», «AI-AT»)."""
        for ws in self.libro.worksheets:
            righe = self._righe(ws.title, 200)
            i = next((i for i, r in enumerate(righe) if norma(r[0] if r else "").startswith("colonna da compilare")), None)
            if i is None:
                continue
            uscita: set[int] = set()
            for r in righe[i + 1:]:
                if m := re.fullmatch(r"([A-Z]{1,3})(?:\s*[-:]\s*([A-Z]{1,3}))?", str(r[0] or "").strip()):
                    uscita |= set(range(column_index_from_string(m[1]), column_index_from_string(m[2] or m[1]) + 1))
            return uscita
        return None

    @property
    def capienza(self) -> int:
        """Punti che il modulo può contenere: fin dove arrivano la numerazione, la tabella e i totali del modulo."""
        ws, fine = self.ws, [self.prima + 9999]
        if self.progressivo:
            r = self.prima
            while str(ws.cell(r + 1, self.progressivo).value or "").removesuffix(".0") == str(r + 2 - self.prima):
                r += 1
            fine.append(r)
        for t in ws.tables.values():
            c1, r1, c2, r2 = range_boundaries(t.ref)
            if r1 <= self.int.riga <= r2 and c1 <= self.int.colonna_codice <= c2:
                fine.append(r2)
        for riga in ws.iter_rows(min_row=1, max_row=self.int.riga):
            for c in riga:
                m = re.search(r"SUM\(\$?[A-Z]+\$?(\d+):\$?[A-Z]+\$?(\d+)\)", str(c.value), re.IGNORECASE) if _formula(c.value) else None
                if m and int(m[1]) >= self.prima:
                    fine.append(int(m[2]))
        return min(fine) - self.prima + 1

    # ---------------------------------------------------------------- convalide (elenchi a discesa)

    def _convalide_di(self, foglio: str) -> list:
        if foglio not in self._convalide:
            uscita = []
            radice = self._albero(foglio)
            for d in radice.iter(_N + "dataValidation", _X14 + "dataValidation"):
                x14 = d.tag.startswith(_X14)
                ambito = d.findtext(_XM + "sqref") if x14 else d.get("sqref")
                f = [e.findtext(_XM + "f") if x14 else e.text
                     for e in (d.find((_X14 if x14 else _N) + n) for n in ("formula1", "formula2")) if e is not None]  # fmt: skip
                if d.get("type") in ("list", "textLength") and ambito and f and f[0]:
                    aree = [range_boundaries(a) for a in ambito.split()]
                    uscita.append((aree, d.get("type"), f[0], (f[1] if len(f) > 1 else None), d.get("operator") or "between"))
            self._convalide[foglio] = uscita
        return self._convalide[foglio]

    def _opzioni(self, foglio: str, riga: int, colonna: int) -> tuple[list[Any] | None, bool]:
        """Voci dell'elenco a discesa della cella e True; se la cella non ce l'ha, quelle delle altre righe della
        colonna (utili per scrivere il valore come vuole il modulo, non per rifiutarlo) e False."""
        della_colonna = None
        for aree, tipo, f1, _f2, _op in self._convalide_di(foglio):
            if tipo != "list":
                continue
            for c1, r1, c2, r2 in aree:
                if c1 <= colonna <= c2 and (o := self._voci(foglio, f1)):
                    if r1 <= riga <= r2:
                        return o, True
                    if foglio == self.foglio and r1 >= self.prima:
                        della_colonna = della_colonna or o
        return della_colonna, False

    def _voci(self, foglio: str, formula: str) -> list[Any] | None:
        """Voci di un elenco: testo fra virgolette, intervallo o nome definito. None se non si leggono (altri file)."""
        if (foglio, formula) not in self._elenchi:
            self._elenchi[(foglio, formula)] = self._leggi_voci(foglio, formula)
        return self._elenchi[(foglio, formula)]

    def _leggi_voci(self, foglio: str, formula: str) -> list[Any] | None:
        f = formula.strip().lstrip("=")
        if f.startswith('"'):
            return [x.strip() for x in f.strip('"').split(",") if x.strip()]
        if "#REF!" in f or "[" in f:
            return None
        if (nome := self.libro.defined_names.get(f)) is not None:
            return self._voci(foglio, nome.attr_text) if nome.attr_text != f else None
        m = re.fullmatch(r"(?:'((?:[^']|'')+)'|([^'!]+))?!?(\$?[A-Z]+\$?\d+(?::\$?[A-Z]+\$?\d+)?)", f)
        if not m:
            return None
        altro = (m[1] or m[2] or foglio).replace("''", "'")
        if altro not in self.libro.sheetnames:
            return None
        c1, r1, c2, r2 = range_boundaries(m[3].replace("$", ""))
        return [v for r in self.libro[altro].iter_rows(min_row=r1, max_row=r2, min_col=c1, max_col=c2, values_only=True)
                for v in r if v not in (None, "")] or None  # fmt: skip

    def _lunghezza_errata(self, foglio: str, riga: int, colonna: int, valore: Any) -> str | None:
        n = len(str(valore))
        for aree, tipo, f1, f2, op in self._convalide_di(foglio):
            if tipo != "textLength" or not any(c1 <= colonna <= c2 and r1 <= riga <= r2 for c1, r1, c2, r2 in aree):
                continue
            if not f1.isdigit():
                continue
            a = int(f1)
            b = int(f2) if f2 and f2.isdigit() else a
            if op == "equal" and n != a or op == "between" and not a <= n <= b:
                return f"{a} caratteri" if a == b or op == "equal" else f"da {a} a {b} caratteri"
        return None

    # ---------------------------------------------------------------- descrizione per la pagina

    def descrivi(self) -> dict[str, Any]:
        return {
            "foglio": self.foglio, "riga_intestazioni": self.int.riga, "prima_riga": self.prima, "tipo_codice": self.int.tipo,
            "capienza": self.capienza, "punti_presenti": len(self.piene),
            "colonne": [{
                "chiave": c.chiave, "colonna": c.lettera, "intestazione": c.intestazione, "sezione": c.sezione, "campo": c.campo,
                "obbligatoria": c.obbligatoria, "condizione": c.condizione, "formula": c.formula, "sempre": c.sempre,
                "suggerito": _json(c.suggerito), "opzioni": [_json(o) for o in c.opzioni[:300]] if c.opzioni else None,
            } for c in self.int.colonne.values()],
            "anni_mesi": sorted({int(m[1]) for c in self.int.colonne.values() if str(c.campo).startswith("mese:")
                                 and (m := re.search(r"(\d{4})", c.intestazione))}),
            "testata": [{k: v for k, v in t.items() if k != "vuota"} for t in self._testata({}, scrivi=False)],
        }  # fmt: skip

    # ---------------------------------------------------------------- compilazione

    def compila(self, punti: list[Punto], comuni: dict[str, Any], *, valori: dict[str, Any] | None = None,
                campi: dict[str, str] | None = None) -> Esito:
        """Copia del modulo con i [punti] al posto di quelli presenti. `comuni`: dati uguali per tutti (ente.*,
        convenzione). `valori`: chiave della colonna → valore, usato quando AURA non ha il dato (o sempre, per le
        colonne senza un dato di AURA e quelle `sempre`). `campi`: chiave della colonna → campo, per correggere la
        corrispondenza."""
        if not punti:
            raise ModuloNonValido("Nessun punto di fornitura da scrivere")
        unici = {}
        for p in punti:
            unici.setdefault(chiave_punto(p.valori.get("codice") or p.nome), p)
        ripetuti, punti = len(punti) - len(unici), list(unici.values())
        if len(punti) > self.capienza:
            raise ModuloNonValido(f"Il modulo ha posto per {self.capienza} punti e ne hai scelti {len(punti)}: dividili in più moduli")
        valori, campi = valori or {}, campi or {}
        esito = Esito(b"", len(punti))
        if ripetuti:
            esito.avvisi.append(f"{ripetuti} punti ripetuti fra quelli scelti: scritti una volta sola")
        for c in self.int.colonne.values():
            if c.chiave in campi:
                c.campo = campi[c.chiave] or None
        self._svuota(self.prima + len(punti), esito)
        mancanti: dict[int, list[str]] = {}
        rifiutati: dict[tuple[int, str], list[str]] = {}
        for i, p in enumerate(punti):
            self._scrivi_punto(self.prima + i, p, comuni, valori, mancanti, rifiutati)
        for j, nomi in sorted(mancanti.items()):
            c = self.int.colonne[j]
            esito.mancanti.append({"colonna": c.lettera, "intestazione": c.intestazione, "chiave": c.chiave, "campo": c.campo,
                                   "quanti": len(nomi), "punti": nomi[:20]})  # fmt: skip
        for (j, motivo), nomi in sorted(rifiutati.items()):
            c = self.int.colonne[j]
            esito.avvisi.append(f"{c.lettera} «{c.intestazione}»: {motivo} ({len(nomi)} punti: {', '.join(nomi[:5])}"
                                f"{'…' if len(nomi) > 5 else ''})")  # fmt: skip
        esito.testata = self._testata(comuni, scrivi=True)
        for t in esito.testata:
            if t["vuota"] and t["obbligatoria"]:
                esito.mancanti.append({"colonna": t["cella"], "intestazione": t["etichetta"], "chiave": None, "campo": t["campo"],
                                       "quanti": 1, "punti": []})  # fmt: skip
            if t.get("rifiutato"):
                esito.avvisi.append(f"{t['cella']} «{t['etichetta']}»: {t['rifiutato']}")
        esito.contenuto = self._salva()
        return esito

    def _svuota(self, libera: int, esito: Esito) -> None:
        """Toglie i punti presenti nel modulo caricato (l'anno prima), non le formule né la numerazione. Le righe che
        restano libere (da [libera]) tornano come le altre righe libere del modulo, anche senza formule se quelle non ne
        hanno."""
        ws, fuori = self.ws, 0
        larghezza = ws.max_column
        for r in self.piene:
            for c in (ws.cell(r, j) for j in range(1, larghezza + 1)):
                formula = _formula_viva(c.value)
                if formula and r >= libera and self.vuote and not _formula(ws.cell(self.vuote[0], c.column).value):
                    self._scrivi(self.foglio, r, c.column, None)
                    continue
                if c.value in (None, "") or formula or c.column == self.progressivo:
                    continue
                fuori += c.column not in self.int.colonne
                self._scrivi(self.foglio, r, c.column, self.predefiniti.get(c.column))
        if self.piene:
            esito.avvisi.append(f"Tolti i {len(self.piene)} punti già presenti nel modulo caricato"
                                + (f" e {fuori} annotazioni accanto alla tabella" if fuori else ""))  # fmt: skip

    def _scrivi_punto(self, r: int, p: Punto, comuni, valori, mancanti, rifiutati) -> None:
        dati = {**comuni, **{k: v for k, v in p.valori.items() if v not in (None, "")}}
        sezioni_toponimo = {c.sezione for c in self.int.colonne.values() if str(c.campo).endswith("toponimo")}
        scritti: set[str] = set()
        for j, c in self.int.colonne.items():
            if _formula_viva(self.ws.cell(r, j).value):
                scritti.add(c.campo or "")
                continue
            if c.formula and self._copia_formula(r, j):
                scritti.add(c.campo or "")
                continue
            scelto = valori.get(c.chiave)
            grezzo = _componi(c.campo, dati, c.sezione not in sezioni_toponimo) if c.campo else None
            if c.alternativa and c.alternativa in scritti and scelto in (None, "", self.predefiniti.get(j)):
                grezzo = None
            v = scelto if scelto not in (None, "") and (c.sempre or grezzo in (None, "")) else grezzo
            if v in (None, "") and j in self.predefiniti:
                v = self.predefiniti[j]  # valore che il modulo propone già nelle righe libere
            if v in (None, ""):
                self._scrivi(self.foglio, r, j, None)
                if c.obbligatoria and not (c.alternativa and c.alternativa in scritti):
                    mancanti.setdefault(j, []).append(p.nome)
                continue
            v, motivo = self._adatta(self.foglio, r, j, c.campo, v)
            if motivo:
                rifiutati.setdefault((j, motivo), []).append(p.nome)
            self._scrivi(self.foglio, r, j, v)
            if v is None and c.obbligatoria:
                mancanti.setdefault(j, []).append(p.nome)
            elif v is not None:
                scritti.add(c.campo or "")

    def _adatta(self, foglio: str, r: int, j: int, campo: str | None, v: Any) -> tuple[Any, str | None]:
        """Valore come lo vuole la cella: voce dell'elenco a discesa, lunghezza ammessa. (valore, motivo del rifiuto)."""
        opzioni, vincolo = self._opzioni(foglio, r, j)
        if opzioni:
            scelta = scegli_voce(opzioni, campo, v)
            if scelta is None and vincolo:
                motivo = f"«{_testo(v)}» non è fra le voci dell'elenco a discesa"
                # quantità e date non si scelgono da un elenco: se non ci sono è l'elenco del modulo a essere sbagliato
                if campo in _LIBERI or str(campo).startswith("mese:"):
                    return v, f"{motivo} del modulo, scritto comunque: da controllare"
                return None, motivo
            if scelta is not None:
                return scelta, None
        if isinstance(v, bool):
            return ("SI" if v else "NO"), None
        if l_ := self._lunghezza_errata(foglio, r, j, v):
            return v, f"«{_testo(v)}» deve avere {l_}"
        return v, None

    # ---------------------------------------------------------------- testata

    def _testata(self, comuni: dict[str, Any], *, scrivi: bool) -> list[dict[str, Any]]:
        """Dati dell'ordine e dell'ente fuori dalla tabella dei punti."""
        uscita = []
        for ws in self.libro.worksheets:
            if ws.sheet_state != "visible":
                continue
            fine = self.int.riga - 1 if ws.title == self.foglio else 60
            if ws.title != self.foglio and not any(str(r[0] or "").strip().endswith(":") for r in self._righe(ws.title, 60) if r):
                continue
            for riga in ws.iter_rows(min_row=1, max_row=min(fine, ws.max_row), max_col=min(ws.max_column, 60)):
                for c in riga:
                    if not isinstance(c.value, str) or _formula(c.value) or _ISTRUZIONE.match(c.value):
                        continue
                    if t := self._voce_testata(ws, c, comuni, scrivi):
                        uscita.append(t)
        return uscita

    def _voce_testata(self, ws, c, comuni, scrivi: bool) -> dict[str, Any] | None:
        testo = c.value.strip()
        regola = next((r for r in regole()["testata"] if _corrisponde(norma(testo), r["intestazioni"])), None)
        sotto = str(ws.cell(c.row + 1, c.column).value or "")
        istruzione = sotto if _ISTRUZIONE.match(sotto) else ""
        destra = testo.endswith(":")
        if not (istruzione or destra or regola) or ws.title != self.foglio and not destra:
            return None
        r, j = (c.row, c.column + 1) if destra else (c.row + (2 if istruzione else 1), c.column)
        if ws.title == self.foglio and r >= self.int.riga:
            return None
        cella = ws.cell(r, j)
        prova = Colonna(j, testo)
        _istruzioni(prova, istruzione)
        bloccata = bool(re.match(r"(non modificare|calcolo|automatic)", norma(istruzione)))
        t = {"foglio": ws.title, "cella": f"{get_column_letter(j)}{r}", "etichetta": testo.rstrip(": "), "campo": regola and regola["campo"],
             "obbligatoria": prova.obbligatoria, "presente": cella.value not in (None, ""), "scritto": False}  # fmt: skip
        nuovo = _componi(t["campo"], comuni, False) if t["campo"] else None
        if scrivi and nuovo not in (None, "") and not _formula(cella.value) and not (bloccata and t["presente"]):
            if t["campo"] == "determina" and str(nuovo).isdigit():
                nuovo = int(nuovo)
            v, motivo = self._adatta(ws.title, r, j, t["campo"], nuovo)
            if motivo:
                t["rifiutato"] = motivo
            if v is not None:
                self._scrivi(ws.title, r, j, v)
                t["scritto"] = True
        t["vuota"] = not t["presente"] and not t["scritto"]
        return t

    # ---------------------------------------------------------------- scrittura dell'XML

    def _albero(self, foglio: str):
        if foglio not in self._alberi:
            p = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
            self._alberi[foglio] = etree.fromstring(self._zip.read(self._percorsi[foglio]), p)
            dati = self._alberi[foglio].find(_N + "sheetData")
            self._indice[foglio] = (dati, {int(r.get("r")): r for r in dati})
            # formule condivise (la prima cella ha il testo, le altre un rimando): ognuna prende il suo testo, già
            # calcolato da openpyxl, così svuotare o scrivere una cella non rompe quelle che rimandano a lei
            ws = self.libro[foglio]
            for f in dati.iter(_N + "f"):
                if f.get("t") == "shared":
                    f.text = str(ws[f.getparent().get("r")].value)[1:]
                    for a in ("t", "si", "ref"):
                        f.attrib.pop(a, None)
        return self._alberi[foglio]

    def _riga(self, foglio: str, r: int):
        self._albero(foglio)
        dati, indice = self._indice[foglio]
        if r not in indice:
            nuova = etree.Element(_N + "row", r=str(r))
            modello = indice.get(self.prima) if foglio == self.foglio and r > self.prima else None
            if modello is not None:  # riga oltre quelle preparate: stessi stili della prima
                for a in ("s", "customFormat", "ht", "customHeight"):
                    if modello.get(a) is not None:
                        nuova.set(a, modello.get(a))
                for c in modello:
                    e = etree.SubElement(nuova, _N + "c", r=f"{coordinate_from_string(c.get('r'))[0]}{r}")
                    if c.get("s"):
                        e.set("s", c.get("s"))
            dopo = next((x for x in dati if int(x.get("r")) > r), None)
            if dopo is None:
                dati.append(nuova)
            else:
                dopo.addprevious(nuova)
            indice[r] = nuova
        return indice[r]

    def _cella(self, foglio: str, r: int, j: int, crea: bool = True):
        riga = self._riga(foglio, r)
        celle = self._celle.get((foglio, r))
        if celle is None:
            celle = {column_index_from_string(coordinate_from_string(c.get("r"))[0]): c for c in riga}
            self._celle[(foglio, r)] = celle
        if j not in celle and crea:
            nuova = etree.Element(_N + "c", r=f"{get_column_letter(j)}{r}")
            dopo = min((k for k in celle if k > j), default=None)
            if dopo is None:
                riga.append(nuova)
            else:
                celle[dopo].addprevious(nuova)
            celle[j] = nuova
        return celle.get(j)

    def _scrivi(self, foglio: str, r: int, j: int, v: Any) -> None:
        """Valore nella cella, con lo stile che ha già. Il testo è scritto nella cella (inlineStr): sharedStrings.xml
        resta com'è. Un numero lungo o con lo zero davanti (PDR, partita IVA, CAP) arriva come testo e resta testo."""
        c = self._cella(foglio, r, j, crea=v is not None)
        if c is None:
            return
        self._formule_cambiate |= c.find(_N + "f") is not None
        for figlio in list(c):
            c.remove(figlio)
        c.attrib.pop("t", None)
        self._cambiate.add(foglio)
        self.libro[foglio].cell(r, j).value = v if not isinstance(v, Decimal) else float(v)
        if v is None:
            return
        if isinstance(v, date | datetime):
            if self._stile_data(foglio, r, j, c):
                etree.SubElement(c, _N + "v").text = f"{to_excel(v):.10g}"
                return
            v = v.strftime("%d/%m/%Y")
        if isinstance(v, int | float | Decimal):
            etree.SubElement(c, _N + "v").text = f"{float(v):.15g}"
            return
        c.set("t", "inlineStr")
        t = etree.SubElement(etree.SubElement(c, _N + "is"), _N + "t")
        t.text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v))
        if t.text != t.text.strip():
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")

    def _stile_data(self, foglio: str, r: int, j: int, c) -> bool:
        """La cella mostra una data? Altrimenti prende lo stile della prima riga dei punti, se è di tipo data."""
        ws = self.libro[foglio]
        if _formato_data(ws.cell(r, j).number_format):
            return True
        if foglio == self.foglio and r >= self.prima and _formato_data(ws.cell(self.prima, j).number_format):
            prima = self._cella(foglio, self.prima, j, crea=False)
            if prima is not None and prima.get("s"):
                c.set("s", prima.get("s"))
                return True
        return False

    def _copia_formula(self, r: int, j: int) -> bool:
        """Riga preparata senza la formula che le altre hanno in questa colonna: la si copia, spostata."""
        origine = next((x for x in (*self.piene, *self.vuote[:3]) if _formula_viva(self.ws.cell(x, j).value)), None)
        if origine is None:
            return False
        lettera = get_column_letter(j)
        testo = Translator(_testo_formula(self.ws.cell(origine, j).value), f"{lettera}{origine}").translate_formula(f"{lettera}{r}")
        c = self._cella(self.foglio, r, j)
        for figlio in list(c):
            c.remove(figlio)
        c.attrib.pop("t", None)
        etree.SubElement(c, _N + "f").text = testo[1:]
        self.ws.cell(r, j).value = testo
        self._formule_cambiate = True
        self._cambiate.add(self.foglio)
        return True

    def _salva(self) -> bytes:
        nuove: dict[str, bytes] = {}
        for foglio in self._cambiate:
            albero = self._albero(foglio)
            for c in self._indice[foglio][0].iter(_N + "c"):  # valori calcolati superati: si ricalcolano all'apertura
                f = c.find(_N + "f")
                if f is not None and "[" not in (f.text or "") and (v := c.find(_N + "v")) is not None:
                    c.remove(v)
                    c.attrib.pop("t", None)
            self._estendi_dimensione(albero, foglio)
            nuove[self._percorsi[foglio]] = etree.tostring(albero, xml_declaration=True, encoding="UTF-8", standalone=True)
        wb = etree.fromstring(self._zip.read("xl/workbook.xml"))
        calc = wb.find(_N + "calcPr")
        if calc is None:
            calc = etree.Element(_N + "calcPr")
            prima = next((e for e in reversed(wb) if etree.QName(e).localname in ("definedNames", "externalReferences", "sheets")), None)
            prima.addnext(calc)
        calc.set("fullCalcOnLoad", "1")
        nuove["xl/workbook.xml"] = etree.tostring(wb, xml_declaration=True, encoding="UTF-8", standalone=True)
        tolte: set[str] = set()
        if self._formule_cambiate and "xl/calcChain.xml" in self._zip.namelist():
            tolte = {"xl/calcChain.xml"}
            for parte, attributo in (("[Content_Types].xml", "PartName"), ("xl/_rels/workbook.xml.rels", "Target")):
                x = etree.fromstring(self._zip.read(parte))
                for e in list(x):
                    if (e.get(attributo) or "").endswith("calcChain.xml"):
                        x.remove(e)
                nuove[parte] = etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)
        uscita = BytesIO()
        with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED) as z:
            for i in self._zip.infolist():
                if i.filename not in tolte:
                    z.writestr(i, nuove.get(i.filename, self._zip.read(i.filename)), zipfile.ZIP_DEFLATED)
        return uscita.getvalue()

    def _estendi_dimensione(self, albero, foglio: str) -> None:
        d = albero.find(_N + "dimension")
        ultima = max(self._indice[foglio][1], default=1)
        if d is not None and ":" in (d.get("ref") or ""):
            c1, r1, c2, r2 = range_boundaries(d.get("ref"))
            if ultima > r2:
                d.set("ref", f"{get_column_letter(c1)}{r1}:{get_column_letter(c2)}{ultima}")


# -------------------------------------------------------------------- valori

def _con_zeri(campo: str | None, v: Any) -> Any:
    """Partita IVA, codice fiscale e CAP scritti come numeri nel modulo dell'anno prima: si rimettono gli zeri iniziali."""
    cifre = {"ente.partita_iva": 11, "ente.codice_fiscale": 11, "ente.cap": 5}.get(campo or "")
    return str(v).zfill(cifre) if cifre and str(v).isdigit() else v


def _formula(v: Any) -> bool:
    return isinstance(v, str) and v.startswith("=") or v.__class__.__name__ in ("ArrayFormula", "DataTableFormula")


def _formula_viva(v: Any) -> bool:
    """Formula che il modulo sa calcolare da solo. Quella che legge da un altro file («[1]Foglio») è un residuo di un
    copia e incolla: fuori dal computer di chi l'ha scritta dà #N/D, quindi al suo posto si scrive il dato."""
    return _formula(v) and "[" not in str(getattr(v, "text", v))


def _testo_formula(v: Any) -> str:
    return v if isinstance(v, str) else (v.text if v.text.startswith("=") else f"={v.text}")


def _formato_data(formato: str | None) -> bool:
    f = re.sub(r"\[[^\]]*\]|\"[^\"]*\"", "", (formato or "").lower())
    return "y" in f or "a" in f and "g" in f or ("d" in f and "m" in f)


def _json(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.date().isoformat()
    return v.isoformat() if isinstance(v, date) else v


def _testo(v: Any) -> str:
    if isinstance(v, bool):
        return "sì" if v else "no"
    if isinstance(v, date | datetime):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, float | Decimal):
        return f"{float(v):g}"
    return str(v)


def _componi(campo: str, dati: dict[str, Any], intero: bool) -> Any:
    """Valore del campo; l'indirizzo comprende toponimo e civico se la sezione del modulo non li chiede a parte."""
    prefisso, _, nome = campo.rpartition(".")
    p = f"{prefisso}." if prefisso else ""
    if nome == "indirizzo_completo" or nome == "indirizzo" and intero:
        return " ".join(str(x) for x in (dati.get(f"{p}{k}") for k in ("toponimo", "indirizzo", "civico")) if x not in (None, "")) or None
    return dati.get(campo)


def chiave_punto(codice: Any) -> str:
    """Codice confrontabile: il quindicesimo carattere del POD (controllo) è facoltativo, lo stesso punto può averlo o no."""
    t = re.sub(r"\s", "", str(codice or "")).upper()
    return t[:14] if re.fullmatch(r"IT\d{3}E\d{8}[A-Z0-9]", t) else t


def classe_tensione(volt: Any) -> str:
    """BT fino a 1 kV, MT fino a 35 kV, AT oltre."""
    v = float(volt)
    return "BT" if v <= 1000 else "MT" if v <= 35000 else "AT"


def _candidati(campo: str | None, v: Any) -> list[str]:
    r = regole()["valori"]
    if isinstance(v, bool):
        return r["si"] if v else r["no"]
    if campo == "accise":
        # «NO»/«SI» in un modulo dell'anno prima: l'agevolazione, dove altri moduli chiedono Ordinarie/Agevolate
        nome = {"no": "Ordinarie", "si": "Agevolate"}.get(norma(v), str(v))
        return [norma(v), *r["accise"].get(nome, [])]
    if campo == "aliquota_iva":
        return [_testo(v), f"{_testo(v)} *"]
    if campo == "tensione_v" and str(v).replace(".", "").isdigit():
        return [_testo(v), classe_tensione(v).lower()]
    if campo == "lotto":
        return [norma(v), f"lotto {norma(v)}"]
    if isinstance(v, date | datetime):
        return [v.strftime("%d/%m/%Y")]
    return [norma(_testo(v))]


_FORME = re.compile(r"\b(s ?p ?a|s ?r ?l|societa|per azioni|in breve|soc coop)\b")


def scegli_voce(opzioni: list[Any], campo: str | None, v: Any) -> Any:
    """Voce dell'elenco che corrisponde al valore, scritta com'è nell'elenco; None se nessuna o più d'una."""
    if isinstance(v, date | datetime):
        g = v.date() if isinstance(v, datetime) else v
        for o in opzioni:
            if isinstance(o, datetime) and o.date() == g:
                return o
    norme = [(norma(_testo(o)), o) for o in opzioni]
    cerca: list[Callable[[str, str], bool]] = [
        lambda n, c: n == c,
        lambda n, c: n.replace(" ", "") == c.replace(" ", ""),
        lambda n, c: _FORME.sub("", n).split() == _FORME.sub("", c).split() and bool(_FORME.sub("", c).strip()),
    ]
    for c in _candidati(campo, v):
        if c.endswith(" *"):
            trovate = [o for n, o in norme if n.startswith(c[:-1])]
            if trovate:
                return trovate[0]
            continue
        c = norma(c)
        if not c:
            continue
        for uguale in cerca:
            if trovate := [o for n, o in norme if uguale(n, c)]:
                return trovate[0]
        if campo == "distributore" and len(trovate := [o for n, o in norme if f" {c} " in f" {n} "]) == 1:
            return trovate[0]
        # «C1 - Riscaldamento» anche se l'elenco scrive la descrizione in altro modo
        if campo == "categoria_uso" and (m := re.match(r"([ct]\d)\b", c)) and len(
                trovate := [o for n, o in norme if re.match(rf"{m[1]}\b", n)]) == 1:  # fmt: skip
            return trovate[0]
    return None
