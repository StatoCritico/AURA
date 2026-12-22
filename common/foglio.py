"""AURA, modelli Excel (22/12/2026): compila il foglio di calcolo di un modello di atto.

Un modello con il blocco `foglio` (common/modelli.Foglio) produce un foglio invece di un testo: il
file .xlsx con intestazione, formule e formati sta nel modello (`contenuto`, base64) e AURA scrive
solo le celle indicate in `celle` ed `elenchi`. Le formule restano formule: chi apre il file in
Excel o LibreOffice può ancora correggerlo e i totali si ricalcolano.

Si modifica direttamente l'XML del file, cella per cella: loghi, bordi, caratteri e impostazioni di
stampa restano quelli del file di partenza e non serve Pillow (openpyxl senza Pillow perde le
immagini). I risultati delle formule li calcola LibreOffice (`con_risultati`), così si vedono anche
nelle anteprime e nella visualizzazione protetta di Excel.
"""

from __future__ import annotations

import base64
import binascii
import io
import posixpath
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from lxml import etree

if TYPE_CHECKING:
    from common.modelli import Valutazione

FORMATI = ("xlsx", "ods", "pdf", "pdfa")
MAX_BYTE = 5 * 1024 * 1024  # file di partenza
MAX_BYTE_DECOMPRESSI = 40 * 1024 * 1024

_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS = {"s": _S}
_XML_SPAZI = "{http://www.w3.org/XML/1998/namespace}space"
CELLA = re.compile(r"(?:(?P<foglio>[^!]+)!)?(?P<colonna>[A-Z]{1,3})(?P<riga>[1-9]\d{0,6})")
# caratteri non ammessi in XML 1.0 (possono arrivare da un copia e incolla)
_NON_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


class FoglioNonValido(ValueError):
    """Il file del modello o i dati non permettono di compilare il foglio."""


@dataclass
class Formula:
    testo: str  # senza il segno di uguale


def _colonna(lettere: str) -> int:
    n = 0
    for c in lettere:
        n = n * 26 + ord(c) - 64
    return n


def _xml(dati: bytes):
    return etree.fromstring(dati, etree.XMLParser(resolve_entities=False, no_network=True))


class Cartella:
    """Una cartella di lavoro .xlsx di cui si riscrivono alcune celle."""

    def __init__(self, contenuto: bytes):
        try:
            with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_BYTE_DECOMPRESSI:
                    raise FoglioNonValido("il file Excel del modello è troppo grande")
                self.parti = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
            self.libro = _xml(self.parti["xl/workbook.xml"])
            relazioni = _xml(self.parti["xl/_rels/workbook.xml.rels"])
        except (zipfile.BadZipFile, KeyError, etree.XMLSyntaxError) as e:
            raise FoglioNonValido("il file del modello non è un foglio Excel (.xlsx) leggibile") from e
        destinazioni = {r.get("Id"): r.get("Target") for r in relazioni}
        self.percorsi: dict[str, str] = {}
        for f in self.libro.iterfind(".//s:sheets/s:sheet", _NS):
            t = destinazioni.get(f.get(f"{{{_R}}}id")) or ""
            self.percorsi[f.get("name")] = t.lstrip("/") if t.startswith("/") else posixpath.normpath(f"xl/{t}")
        self.fogli: dict[str, Any] = {}

    @property
    def nomi(self) -> list[str]:
        return list(self.percorsi)

    def foglio(self, nome: str | None):
        nome = nome or self.nomi[0]
        if nome not in self.percorsi:
            raise FoglioNonValido(f"il file Excel del modello non ha il foglio {nome!r}")
        if nome not in self.fogli:
            self.fogli[nome] = _xml(self.parti[self.percorsi[nome]])
        return self.fogli[nome]

    def _cella(self, riferimento: str):
        m = CELLA.fullmatch(riferimento)
        if not m:
            raise FoglioNonValido(f"cella {riferimento!r} non valida")
        dati = self.foglio(m["foglio"]).find("s:sheetData", _NS)
        numero, colonna = int(m["riga"]), _colonna(m["colonna"])
        riga = None
        for posto, r in enumerate(dati):
            n = int(r.get("r"))
            if n == numero:
                riga = r
                break
            if n > numero:
                riga = etree.Element(f"{{{_S}}}row", r=str(numero))
                dati.insert(posto, riga)
                break
        if riga is None:
            riga = etree.SubElement(dati, f"{{{_S}}}row", r=str(numero))
        nome = f"{m['colonna']}{numero}"
        for posto, c in enumerate(riga):
            altra = _colonna(re.match(r"[A-Z]+", c.get("r")).group())
            if altra == colonna:
                return c
            if altra > colonna:
                nuova = etree.Element(f"{{{_S}}}c", r=nome)
                riga.insert(posto, nuova)
                return nuova
        return etree.SubElement(riga, f"{{{_S}}}c", r=nome)

    def scrivi(self, riferimento: str, valore: Any) -> None:
        """Scrive il valore nella cella lasciandone il formato. None: cella vuota. Il testo resta
        testo anche se comincia con «=» (solo il modello può contenere formule)."""
        c = self._cella(riferimento)
        f = c.find("s:f", _NS)
        if f is not None and f.get("ref"):
            raise FoglioNonValido(
                f"cella {riferimento}: nel file Excel del modello la formula è condivisa con altre celle"
            )
        for figlio in list(c):
            c.remove(figlio)
        c.attrib.pop("t", None)
        if valore is None or valore == "":
            return
        if isinstance(valore, Formula):
            etree.SubElement(c, f"{{{_S}}}f").text = _NON_XML.sub("", valore.testo)
        elif isinstance(valore, date):
            etree.SubElement(c, f"{{{_S}}}v").text = str((valore - date(1899, 12, 30)).days)
        elif isinstance(valore, int | Decimal):
            etree.SubElement(c, f"{{{_S}}}v").text = f"{valore:f}" if isinstance(valore, Decimal) else str(valore)
        else:
            c.set("t", "inlineStr")
            t = etree.SubElement(etree.SubElement(c, f"{{{_S}}}is"), f"{{{_S}}}t")
            t.text = _NON_XML.sub("", str(valore)).replace("\r\n", "\n")
            t.set(_XML_SPAZI, "preserve")

    def risultati(self, calcolato: bytes) -> None:
        """Mette accanto a ogni formula il risultato letto dalla copia calcolata da LibreOffice."""
        import openpyxl

        copia = openpyxl.load_workbook(io.BytesIO(calcolato), data_only=True)
        for nome in self.nomi:
            if nome not in copia.sheetnames:
                continue
            valori = copia[nome]
            for f in self.foglio(nome).iterfind("s:sheetData/s:row/s:c/s:f", _NS):
                c = f.getparent()
                cella = valori[c.get("r")]
                for v in c.findall("s:v", _NS):
                    c.remove(v)
                c.attrib.pop("t", None)
                valore = cella.value
                if valore is None:
                    continue
                if isinstance(valore, bool):
                    c.set("t", "b")
                    valore = int(valore)
                elif cella.data_type == "e":
                    c.set("t", "e")
                elif isinstance(valore, str):
                    c.set("t", "str")
                elif not isinstance(valore, int | float):
                    continue  # date calcolate: le ricalcola Excel all'apertura
                etree.SubElement(c, f"{{{_S}}}v").text = _NON_XML.sub("", str(valore))

    def salva(self) -> bytes:
        parti = dict(self.parti)
        # l'ordine di calcolo salvato non vale più: Excel lo ricostruisce
        if parti.pop("xl/calcChain.xml", None) is not None:
            for nome, attributo in (("[Content_Types].xml", "PartName"), ("xl/_rels/workbook.xml.rels", "Target")):
                x = _xml(parti[nome])
                for el in [e for e in x if (e.get(attributo) or "").endswith("calcChain.xml")]:
                    x.remove(el)
                parti[nome] = _byte(x)
        calcolo = self.libro.find("s:calcPr", _NS)
        if calcolo is None:
            calcolo = etree.Element(f"{{{_S}}}calcPr")
            prima = [self.libro.find(f"s:{t}", _NS) for t in ("definedNames", "externalReferences", "sheets")]
            next(p for p in prima if p is not None).addnext(calcolo)
        calcolo.set("fullCalcOnLoad", "1")
        parti["xl/workbook.xml"] = _byte(self.libro)
        for nome, x in self.fogli.items():
            parti[self.percorsi[nome]] = _byte(x)
        uscita = io.BytesIO()
        with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED) as z:
            for nome, dati in parti.items():
                z.writestr(nome, dati)
        return uscita.getvalue()


def _byte(x) -> bytes:
    return etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)


def leggi_base64(contenuto: str) -> bytes:
    try:
        dati = base64.b64decode("".join(contenuto.split()), validate=True)
    except (binascii.Error, ValueError) as e:
        raise FoglioNonValido("il file Excel nel modello è incompleto (base64 non valido)") from e
    if len(dati) > MAX_BYTE:
        raise FoglioNonValido("il file Excel del modello supera i 5 MB")
    return dati


def controlla(contenuto: str, riferimenti: list[str]) -> list[str]:
    """Errori del file e delle celle indicate dal modello (per common/modelli._controlla)."""
    try:
        cartella = Cartella(leggi_base64(contenuto))
        if not cartella.nomi:
            return ["il file Excel del modello non ha fogli"]
        for r in riferimenti:
            cartella.scrivi(r, None)
    except FoglioNonValido as e:
        return [str(e)]
    return []


# --- valori ----------------------------------------------------------------------------------


def _tipizzato(tipo: str, valore: Any) -> Any:
    """Il valore come lo vuole Excel: numero, percentuale (21,2 -> 0,212), data o testo."""
    from common.modelli import _testo_valore, importo_da_testo, percentuale_da_testo

    numerico = isinstance(valore, Decimal | int) and not isinstance(valore, bool)
    if tipo in ("importo", "numero", "percentuale") or numerico:
        n = percentuale_da_testo(valore) if tipo == "percentuale" else importo_da_testo(str(valore))
        if n is None:
            raise FoglioNonValido(f"«{valore}» non è un numero")
        return n / 100 if tipo == "percentuale" else n
    if tipo == "data":
        try:
            return date.fromisoformat(str(valore)[:10])
        except ValueError as e:
            raise FoglioNonValido(f"«{valore}» non è una data") from e
    return _testo_valore(tipo, valore)


def _dato(v: Valutazione, nome: str) -> tuple[str, Any, bool]:
    """Tipo, valore e obbligatorietà di un campo, di una domanda o di un derivato."""
    campo = v.m.d.campi.get(nome)
    if campo is None:
        domanda = next((q for q in v.m.d.domande if q.id == nome), None)
        tipo = domanda.tipo if domanda and domanda.tipo in ("importo", "numero") else "testo"
        return tipo, v.v.get(nome), domanda is not None
    return campo.tipo, v.valore(nome), campo.obbligatorio


def _in_formula(v: Valutazione, nome: str) -> str:
    tipo, valore, obbligatorio = _dato(v, nome)
    if valore in (None, ""):
        return "NA()" if obbligatorio else "0"  # un dato mancante si deve vedere nei totali
    x = _tipizzato(tipo, valore)
    if isinstance(x, date):
        return f"DATE({x.year},{x.month},{x.day})"
    if isinstance(x, Decimal):
        return f"{x:f}"
    return '"' + str(x).replace('"', '""') + '"'


def valore_cella(v: Valutazione, regola: str | list) -> Any:
    """Valore di una cella: `{{campo}}` da solo conserva il tipo (numero, data, percentuale); un
    testo che comincia con «=» è una formula; il resto è testo con i segnaposto sostituiti. Una
    lista di casi `{se, valore}` vale come nei derivati: il primo vero, altrimenti cella vuota."""
    from common.modelli import MANCANTE, SEGNAPOSTO

    if isinstance(regola, list):
        regola = next((c.valore for c in regola if v.m.vero(c.se, v.v)), "")
    if regola.startswith("="):
        return Formula(SEGNAPOSTO.sub(lambda m: _in_formula(v, m.group(1)), regola[1:]))
    solo = SEGNAPOSTO.fullmatch(regola)
    if solo and not solo.group(2) and not solo.group(3):
        tipo, valore, obbligatorio = _dato(v, solo.group(1))
        if valore in (None, ""):
            return MANCANTE.format(solo.group(1)) if obbligatorio else None
        return _tipizzato(tipo, valore)
    return v._sostituisci(regola)


def compila(v: Valutazione) -> bytes:
    """Il foglio del modello con i dati dell'atto (.xlsx, formule ancora da calcolare)."""
    foglio = v.m.d.foglio
    if foglio is None:
        raise FoglioNonValido("il modello non è un foglio di calcolo")
    cartella = Cartella(leggi_base64(foglio.contenuto))
    for riferimento, regola in foglio.celle.items():
        cartella.scrivi(riferimento, valore_cella(v, regola))
    for e in foglio.elenchi:
        campo = v.m.d.campi[e.campo]
        righe = v.valore(e.campo) if v.m.vero(e.se, v.v) else []
        righe = [r for r in (righe if isinstance(righe, list) else []) if any(x not in (None, "") for x in r.values())]
        if len(righe) > e.massimo:
            raise FoglioNonValido(f"{campo.etichetta}: il foglio ha posto per {e.massimo} righe, ce ne sono {len(righe)}")
        prefisso = f"{e.foglio}!" if e.foglio else ""
        for i in range(e.massimo):
            for colonna, sotto in e.colonne.items():
                valore = None
                if i < len(righe) and righe[i].get(sotto) not in (None, ""):
                    valore = _tipizzato(campo.sottocampi[sotto].tipo, righe[i][sotto])
                cartella.scrivi(f"{prefisso}{colonna}{e.riga + i}", valore)
    return cartella.salva()


def con_risultati(xlsx: bytes, calcolato: bytes) -> bytes:
    """Il foglio compilato con i risultati delle formule letti dalla copia calcolata."""
    cartella = Cartella(xlsx)
    cartella.risultati(calcolato)
    return cartella.salva()
