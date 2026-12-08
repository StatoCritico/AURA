"""Elenco dei RUP in più formati, riconosciuti dal contenuto (progettazione/aura_rup.md):

- testo discorsivo «Il sottoscritto … individuato quale»: Word (.docx), Writer (.odt), testo semplice;
- tabella con una riga per RUP: Excel (.xlsx, .xlsm), Calc (.ods), CSV (separatore ; , o tabulazione,
  UTF-8 con o senza BOM o Windows-1252);
- vecchi .doc e .xls: li converte prima il servizio documenti (LibreOffice), fuori da qui
  (`CONVERTIRE`).

Il formato si riconosce dalla firma e dalla struttura del file, non dall'estensione (che serve solo
a distinguere .doc da .xls quando lo dice anche il contenuto). Nei tabellari la riga di intestazione
si trova da sola e le colonne si riconoscono per sinonimi; una cella con il testo «Il sottoscritto…»
passa dal lettore del testo. Nessuna macro viene eseguita (openpyxl non le esegue, .xlsm compreso),
l'XML si legge senza entità esterne né rete, con limiti di dimensione, righe e colonne.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from lxml import etree

from common.contratti import rup_import as ri

DOCX, ODT, TESTO, XLSX, ODS, CSV, DOC, XLS = "docx", "odt", "testo", "xlsx", "ods", "csv", "doc", "xls"
NOMI_FORMATI = {DOCX: "Word (.docx)", ODT: "Writer (.odt)", TESTO: "testo semplice", XLSX: "Excel (.xlsx)",
                ODS: "Calc (.ods)", CSV: "CSV", DOC: "Word 97-2003 (.doc)", XLS: "Excel 97-2003 (.xls)"}  # fmt: skip
TABELLARI = (XLSX, ODS, CSV)
# vecchi formati binari: formato di arrivo della conversione con LibreOffice
CONVERTIRE = {DOC: DOCX, XLS: XLSX}

MASSIMO_RIGHE = 5000
MASSIMO_COLONNE = 60
_MASSIMO_XML = 30 * 1024 * 1024
_PARSER = {"resolve_entities": False, "no_network": True, "huge_tree": False, "remove_comments": True}


# --- riconoscimento --------------------------------------------------------------------------


def riconosci(contenuto: bytes, nome: str = "") -> str:
    """Il formato dal contenuto; ErroreDocumento se non è un elenco leggibile."""
    est = nome.lower().rsplit(".", 1)[-1] if "." in nome else ""
    if contenuto.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
                nomi = set(z.namelist())
                if "mimetype" in nomi:
                    tipo = z.read("mimetype")[:100].decode("ascii", "ignore").strip()
                    if tipo == "application/vnd.oasis.opendocument.text":
                        return ODT
                    if tipo == "application/vnd.oasis.opendocument.spreadsheet":
                        return ODS
                if "word/document.xml" in nomi:
                    return DOCX
                if "xl/workbook.xml" in nomi:
                    return XLSX
        except zipfile.BadZipFile as e:
            raise ri.ErroreDocumento("Il file sembra un archivio Office ma è danneggiato") from e
        raise ri.ErroreDocumento("Archivio non riconosciuto: servono .docx, .odt, .xlsx, .ods o .csv")
    if contenuto.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):  # contenitore OLE dei vecchi Office
        parola = "WordDocument".encode("utf-16-le") in contenuto
        foglio = "Workbook".encode("utf-16-le") in contenuto or "Book".encode("utf-16-le") in contenuto
        if parola and not foglio:
            return DOC
        if foglio and not parola:
            return XLS
        if est in (DOC, XLS):
            return est
        raise ri.ErroreDocumento("Vecchio file Office non riconosciuto: salvalo come .docx o .xlsx")
    if contenuto[:5] == b"%PDF-":
        raise ri.ErroreDocumento("Un PDF non si legge: serve il file Word, Excel, LibreOffice o CSV")
    testo = decodifica(contenuto)
    if "\x00" in testo[:2000]:
        raise ri.ErroreDocumento("Formato del file non riconosciuto")
    sep = _separatore(testo)
    if sep is not None:
        # una riga sola con qualche virgola è testo, salvo che sia un'intestazione di colonne
        righe = [r for r in testo.splitlines() if r.strip()]
        if len(righe) >= 2 or trova_intestazione(list(csv.reader(io.StringIO(testo), delimiter=sep)))[0] is not None:
            return CSV
    return TESTO


def decodifica(contenuto: bytes) -> str:
    """UTF-8 (con o senza BOM), altrimenti Windows-1252."""
    if contenuto.startswith(b"\xef\xbb\xbf"):
        return contenuto[3:].decode("utf-8", "replace")
    try:
        return contenuto.decode("utf-8")
    except UnicodeDecodeError:
        return contenuto.decode("cp1252", "replace")


def codifica_csv(contenuto: bytes) -> str:
    if contenuto.startswith(b"\xef\xbb\xbf"):
        return "UTF-8 con BOM"
    try:
        contenuto.decode("utf-8")
        return "UTF-8"
    except UnicodeDecodeError:
        return "Windows-1252"


def _separatore(testo: str) -> str | None:
    """Il separatore che dà lo stesso numero di colonne (almeno 2) sul maggior numero di righe."""
    righe = [r for r in testo.splitlines()[:50] if r.strip()]
    if len(righe) < 1:
        return None
    migliore, punti = None, 0
    for sep in (";", "\t", ","):
        try:
            conti = [len(r) for r in csv.reader(io.StringIO("\n".join(righe)), delimiter=sep)]
        except csv.Error:
            continue
        if not conti or max(conti) < 2:
            continue
        frequente = max(set(conti), key=conti.count)
        p = conti.count(frequente) * (frequente >= 2)
        # un testo discorsivo ha virgole ma colonne irregolari: serve coerenza
        if frequente >= 2 and p >= max(1, len(conti) * 0.6) and p > punti:
            migliore, punti = sep, p
    return migliore


# --- lettura dei fogli e del testo -----------------------------------------------------------

_OFF = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
_TAB = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_TXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"


def _xml_odf(contenuto: bytes) -> etree._Element:
    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
            info = z.getinfo("content.xml")
            if info.file_size > _MASSIMO_XML:
                raise ri.ErroreDocumento("Il documento è troppo grande")
            xml = z.read(info)
        return etree.fromstring(xml, etree.XMLParser(**_PARSER))
    except (zipfile.BadZipFile, KeyError, etree.XMLSyntaxError) as e:
        raise ri.ErroreDocumento("Il file LibreOffice è danneggiato") from e


def _testo_odf(el: etree._Element) -> str:
    """Testo di un paragrafo OpenDocument: spazi (text:s), tabulazioni, a capo; senza note e
    commenti."""
    parti: list[str] = [el.text or ""]
    for figlio in el:
        tag = etree.QName(figlio).localname if isinstance(figlio.tag, str) else ""
        if tag == "s":
            parti.append(" " * int(figlio.get(f"{{{_TXT}}}c", "1") or 1))
        elif tag == "tab":
            parti.append(" ")
        elif tag == "line-break":
            parti.append("\n")
        elif tag in ("annotation", "note", "tracked-changes"):
            pass
        else:
            parti.append(_testo_odf(figlio))
        parti.append(figlio.tail or "")
    return "".join(parti)


def paragrafi_odt(contenuto: bytes) -> list[str]:
    radice = _xml_odf(contenuto)
    corpo = radice.find(f"{{{_OFF}}}body")
    if corpo is None:
        return []
    for cambi in corpo.iter(f"{{{_TXT}}}tracked-changes"):
        cambi.getparent().remove(cambi)
    return [_testo_odf(p) for p in corpo.iter(f"{{{_TXT}}}p", f"{{{_TXT}}}h")]


def righe_ods(contenuto: bytes) -> list[list[Any]]:
    """Il primo foglio con dati: date come date, numeri come numeri, il resto come testo."""
    radice = _xml_odf(contenuto)
    for tabella in radice.iter(f"{{{_TAB}}}table"):
        righe: list[list[Any]] = []
        for riga in tabella.iter(f"{{{_TAB}}}table-row"):
            ripeti_riga = min(int(riga.get(f"{{{_TAB}}}number-rows-repeated", "1") or 1), MASSIMO_RIGHE)
            celle: list[Any] = []
            for cella in riga:
                if etree.QName(cella).localname not in ("table-cell", "covered-table-cell"):
                    continue
                ripeti = min(int(cella.get(f"{{{_TAB}}}number-columns-repeated", "1") or 1), MASSIMO_COLONNE)
                tipo = cella.get(f"{{{_OFF}}}value-type")
                if tipo == "date":
                    v = cella.get(f"{{{_OFF}}}date-value", "")
                    try:
                        valore: Any = date.fromisoformat(v[:10])
                    except ValueError:
                        valore = v
                elif tipo in ("float", "percentage", "currency"):
                    valore = cella.get(f"{{{_OFF}}}value")
                else:
                    valore = "\n".join(_testo_odf(p) for p in cella.iter(f"{{{_TXT}}}p"))
                celle.extend([valore] * ripeti)
                if len(celle) >= MASSIMO_COLONNE:
                    break
            celle = celle[:MASSIMO_COLONNE]
            while celle and celle[-1] in (None, ""):
                celle.pop()
            righe.extend([list(celle)] * (ripeti_riga if celle else min(ripeti_riga, 1)))
            if len(righe) > MASSIMO_RIGHE:
                raise ri.ErroreDocumento(f"Troppe righe (più di {MASSIMO_RIGHE})")
        while righe and not righe[-1]:
            righe.pop()
        if righe:
            return righe
    return []


def righe_xlsx(contenuto: bytes) -> list[list[Any]]:
    """Il primo foglio con dati (valori, non formule; nessuna macro eseguita)."""
    try:
        from openpyxl import load_workbook
    except ImportError as e:  # pragma: no cover - dipendenza dell'API
        raise ri.ErroreDocumento("Lettura dei file Excel non disponibile (manca openpyxl)") from e
    try:
        libro = load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True, keep_vba=False)
    except Exception as e:
        raise ri.ErroreDocumento("Il file Excel è danneggiato o protetto da password") from e
    try:
        for foglio in libro.worksheets:
            righe: list[list[Any]] = []
            for riga in foglio.iter_rows(values_only=True, max_col=MASSIMO_COLONNE):
                celle = list(riga)
                while celle and celle[-1] in (None, ""):
                    celle.pop()
                righe.append(celle)
                if len(righe) > MASSIMO_RIGHE:
                    raise ri.ErroreDocumento(f"Troppe righe (più di {MASSIMO_RIGHE})")
            while righe and not righe[-1]:
                righe.pop()
            if righe:
                return righe
    finally:
        libro.close()
    return []


def righe_csv(contenuto: bytes) -> tuple[list[list[Any]], str, str]:
    testo = decodifica(contenuto)
    sep = _separatore(testo) or ";"
    righe = []
    for r in csv.reader(io.StringIO(testo), delimiter=sep):
        righe.append(r[:MASSIMO_COLONNE])
        if len(righe) > MASSIMO_RIGHE:
            raise ri.ErroreDocumento(f"Troppe righe (più di {MASSIMO_RIGHE})")
    return righe, sep, codifica_csv(contenuto)


# --- colonne -----------------------------------------------------------------------------------

# campo -> sinonimi dell'intestazione (confronto senza maiuscole, accenti, punti e spazi)
SINONIMI: dict[str, tuple[str, ...]] = {
    "titolo": ("titolo", "titolo di studio", "qualifica professionale", "tit"),
    "nome": ("nome", "nome proprio", "first name"),
    "cognome": ("cognome", "last name", "surname"),
    "nominativo": ("nome e cognome", "cognome e nome", "nominativo", "rup", "nome cognome", "cognome nome",
                   "dipendente", "responsabile"),
    "forma": ("sesso", "genere", "forma", "m f", "maschile femminile"),
    "luogo_nascita": ("luogo di nascita", "luogo nascita", "nato a", "nata a", "nato/a a", "comune di nascita",
                      "luogo"),
    "data_nascita": ("data di nascita", "data nascita", "nato il", "nata il", "nato/a il", "nascita", "data"),
    "codice_fiscale": ("codice fiscale", "cf", "c f", "cod fisc", "cod fiscale", "codicefiscale"),
    "unita_operativa": ("unita operativa", "uo", "u o", "servizio", "struttura", "in servizio presso",
                        "unita", "ufficio", "reparto"),
    "email": ("email", "e mail", "mail", "posta", "posta elettronica", "indirizzo email", "indirizzo e mail"),
}  # fmt: skip
ETICHETTE_CAMPI = {"titolo": "titolo", "nome": "nome", "cognome": "cognome", "nominativo": "nome e cognome",
                   "forma": "forma (sesso)", "luogo_nascita": "luogo di nascita", "data_nascita": "data di nascita",
                   "codice_fiscale": "codice fiscale", "unita_operativa": "unità operativa", "email": "e-mail"}  # fmt: skip


def _norm(testo: Any) -> str:
    t = ri.senza_accenti(str(testo or "")).lower()
    return " ".join(re.sub(r"[^a-z0-9/]+", " ", t).split())


_INDICE = {_norm(s): campo for campo, sinonimi in SINONIMI.items() for s in sinonimi}


def campo_colonna(intestazione: Any) -> str | None:
    n = _norm(intestazione)
    if not n:
        return None
    if n in _INDICE:
        return _INDICE[n]
    n2 = n.replace("/", " ")
    return _INDICE.get(" ".join(n2.split()))


def trova_intestazione(righe: list[list[Any]]) -> tuple[int | None, dict[int, str]]:
    """(indice della riga di intestazione, {colonna: campo}) fra le prime 20 righe: quella con più
    colonne riconosciute, almeno due (o una «nome e cognome»)."""
    migliore: tuple[int | None, dict[int, str]] = (None, {})
    for i, riga in enumerate(righe[:20]):
        mappa: dict[int, str] = {}
        for j, cella in enumerate(riga):
            campo = campo_colonna(cella) if isinstance(cella, str) else None
            if campo and campo not in mappa.values():
                mappa[j] = campo
        utile = len(mappa) >= 2 or "nominativo" in mappa.values()
        if utile and len(mappa) > len(migliore[1]):
            migliore = (i, mappa)
    return migliore


# --- valori delle celle ------------------------------------------------------------------------


def _testo(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).replace(" ", " ").split())


def data_cella(v: Any, oggi: date | None = None) -> tuple[date | None, str | None, list[str]]:
    """(data, formato, avvisi): date di Excel/Calc, numeri seriali di Excel, testo italiano."""
    if isinstance(v, datetime):
        return v.date(), ri.NUMERICO, []
    if isinstance(v, date):
        return v, ri.NUMERICO, []
    t = _testo(v)
    if not t:
        return None, None, []
    if re.fullmatch(r"\d{4,5}(\.0+)?", t):  # data numerica di Excel (giorni dal 30/12/1899)
        n = int(float(t))
        if 3000 < n < 80000:
            return date(1899, 12, 30) + timedelta(days=n), ri.NUMERICO, []
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}([ T].*)?", t):
        try:
            return date.fromisoformat(t[:10]), ri.NUMERICO, []
        except ValueError:
            return None, None, [f"la data «{t}» non esiste"]
    trovata = ri.cerca_data(t, oggi)
    if trovata is None:
        return None, None, [f"data di nascita non riconosciuta: «{t}»"]
    _m, d, formato, avvisi = trovata
    return d, formato, avvisi if d else [*avvisi]


def forma_cella(v: Any) -> str | None | bool:
    """maschile / femminile; None se vuota; False se non riconosciuta."""
    t = _norm(v)
    if not t:
        return None
    if t in ("m", "maschio", "maschile", "uomo", "il sottoscritto", "sottoscritto", "masculine", "male"):
        return ri.MASCHILE
    if t in ("f", "femmina", "femminile", "donna", "la sottoscritta", "sottoscritta", "feminine", "female"):
        return ri.FEMMINILE
    return False


# --- lettura completa --------------------------------------------------------------------------


@dataclass
class Lettura:
    formato: str
    candidati: list[ri.Candidato]
    colonne: list[dict[str, Any]] = field(default_factory=list)  # [{colonna, intestazione, campo}]
    riga_intestazione: int | None = None  # numerata da 1
    dettagli: list[str] = field(default_factory=list)  # separatore, codifica, foglio...

    def out(self) -> dict[str, Any]:
        return {"formato": self.formato, "nome_formato": NOMI_FORMATI.get(self.formato, self.formato),
                "tabellare": self.formato in TABELLARI, "colonne": self.colonne,
                "riga_intestazione": self.riga_intestazione, "dettagli": self.dettagli}  # fmt: skip


def _candidato_da_riga(indice: int, numero: int, riga: list[Any], mappa: dict[int, str], regola: str,
                       oggi: date | None) -> ri.Candidato | None:  # fmt: skip
    testo_riga = " | ".join(_testo(c) for c in riga if _testo(c))
    if not testo_riga:
        return None
    valori = {campo: riga[j] if j < len(riga) else None for j, campo in mappa.items()}
    # una cella con il testo discorsivo: il lettore del testo, poi le altre colonne completano
    discorsiva = next((c for c in riga if isinstance(c, str) and re.search(r"\b(?:il|la)\s+sottoscritt", c, re.IGNORECASE)), None)
    if discorsiva is not None:
        c = ri.analizza_blocco(indice, discorsiva, regola, oggi)
        c.testo = testo_riga
    else:
        c = ri.Candidato(indice=indice, testo=testo_riga)
    c.origine = f"riga {numero}"
    cf = ri.pulisci_cf(_testo(valori.get("codice_fiscale"))) or None
    if cf and not c.codice_fiscale:
        c.codice_fiscale = cf
        if ri.problema_cf(cf):
            c.avvisa(ri.ERRORE, f"codice fiscale non valido: {ri.problema_cf(cf)}")
    if discorsiva is None:
        nome, cognome = _testo(valori.get("nome")), _testo(valori.get("cognome"))
        titolo = _testo(valori.get("titolo")) or None
        if nome and cognome:
            # titolo scritto nella cella del nome («Ing. Mario»)
            t2, nome, _a = ri.separa_titolo(nome)
            titolo = titolo or t2
            maiuscolo = ri._tutto_maiuscolo
            c.nome = " ".join(ri._maiuscola(p) if maiuscolo(p) else p for p in nome.split())
            c.cognome = " ".join(ri._maiuscola(p) if maiuscolo(p) else p for p in cognome.split())
        elif _testo(valori.get("nominativo")) or nome or cognome:
            completo = _testo(valori.get("nominativo")) or f"{nome} {cognome}".strip()
            t2, completo, avvisi_t = ri.separa_titolo(completo)
            titolo = titolo or t2
            for a in avvisi_t:
                c.avvisa(ri.ATTENZIONE, a)
            c.nome, c.cognome, avvisi_n, info_n = ri.separa_nome(completo, cf, regola)
            for a in avvisi_n:
                c.avvisa(ri.ATTENZIONE if c.cognome else ri.ERRORE, a)
            for a in info_n:
                c.avvisa(ri.INFORMAZIONE, a)
        if not c.nome or not c.cognome:
            c.stato = ri.NON_RICONOSCIUTO
            c.avvisa(ri.ERRORE, "riga senza nome e cognome riconoscibili")
            return c
        c.titolo = titolo
        luogo = _testo(valori.get("luogo_nascita"))
        c.luogo_nascita = luogo or None
        uo = _testo(valori.get("unita_operativa"))
        if uo:
            art = re.match(rf"^(l\s*[{ri._APOSTROFI}]\s*|la\s+|il\s+|lo\s+)", uo, re.IGNORECASE)
            if art:
                scritto = art.group(1)
                c.articolo_uo = re.sub(r"\s+", "", scritto) if scritto.strip()[-1:] in ri._APOSTROFI else scritto.strip() + " "
                uo = uo[art.end():]
            c.unita_operativa = uo.strip() or None
    if valori.get("data_nascita") not in (None, "") and not c.data_nascita:
        c.data_nascita, c.data_nascita_formato, avvisi_d = data_cella(valori.get("data_nascita"), oggi)
        for a in avvisi_d:
            c.avvisa(ri.ERRORE if c.data_nascita is None else ri.ATTENZIONE, a)
    if "forma" in valori and discorsiva is None:
        f = forma_cella(valori.get("forma"))
        if f is False:
            c.avvisa(ri.ERRORE, f"sesso/forma non riconosciuto: «{_testo(valori.get('forma'))}» (M/F, maschile/femminile)")
        else:
            c.forma = f
    email = _testo(valori.get("email")).lower()
    if email:
        c.email = email if ri.email_valida(email) else None
        if c.email is None:
            c.avvisa(ri.ERRORE, f"e-mail del file non valida: «{email}»")
    ri._coerenza_cf(c)
    return c


def candidati_da_righe(righe: list[list[Any]], regola: str, oggi: date | None) -> Lettura:
    """Righe di un foglio o di un CSV -> candidati, con la mappa delle colonne."""
    i, mappa = trova_intestazione(righe)
    lettura = Lettura(formato="", candidati=[])
    if i is None:
        # senza intestazione: se le celle hanno il testo discorsivo, il lettore del testo
        testi = ["\n".join(_testo(c) for c in r if _testo(c)) for r in righe]
        if any(re.search(r"\b(?:il|la)\s+sottoscritt", t, re.IGNORECASE) for t in testi):
            lettura.candidati = ri.analizza_testo(testi, regola, oggi)
            lettura.dettagli.append("nessuna intestazione: letto il testo «Il sottoscritto…» delle celle")
            return lettura
        lettura.dettagli.append("intestazione non trovata: nessuna riga con almeno due colonne riconosciute "
                                f"({', '.join(sorted({s for v in SINONIMI.values() for s in v[:1]}))}…)")
        for n, r in enumerate(righe, 1):
            testo = " | ".join(_testo(c) for c in r if _testo(c))
            if testo:
                c = ri.Candidato(indice=len(lettura.candidati) + 1, testo=testo, stato=ri.NON_RICONOSCIUTO,
                                 origine=f"riga {n}")  # fmt: skip
                c.avvisa(ri.ERRORE, "intestazione delle colonne non trovata")
                lettura.candidati.append(c)
        return lettura
    lettura.riga_intestazione = i + 1
    intestazione = righe[i]
    for j, cella in enumerate(intestazione):
        if _testo(cella):
            lettura.colonne.append({"colonna": j + 1, "intestazione": _testo(cella), "campo": mappa.get(j),
                                    "etichetta": ETICHETTE_CAMPI.get(mappa.get(j) or "", None)})  # fmt: skip
    for n, r in enumerate(righe[:i], 1):
        testo = " | ".join(_testo(c) for c in r if _testo(c))
        if testo:
            c = ri.Candidato(indice=0, testo=testo, stato=ri.NON_RICONOSCIUTO, origine=f"riga {n}")
            c.avvisa(ri.ATTENZIONE, "testo prima dell'intestazione delle colonne")
            lettura.candidati.append(c)
    for n, r in enumerate(righe[i + 1:], i + 2):
        c = _candidato_da_riga(0, n, r, mappa, regola, oggi)
        if c is not None:
            lettura.candidati.append(c)
    for k, c in enumerate(lettura.candidati, 1):
        c.indice = k
    return lettura


def leggi(contenuto: bytes, nome: str = "", regola: str = ri.NOME_DOPPIO, oggi: date | None = None,
          formato: str | None = None) -> Lettura:  # fmt: skip
    """Il file in candidati, qualunque sia il formato riconosciuto ([formato] già noto: dopo una
    conversione). I .doc e .xls vanno prima convertiti (ErroreDocumento con il formato in
    `CONVERTIRE`)."""
    formato = formato or riconosci(contenuto, nome)
    if formato in CONVERTIRE:
        raise DaConvertire(formato)
    if formato == DOCX:
        return Lettura(formato, ri.analizza_testo(ri.paragrafi_docx(contenuto), regola, oggi))
    if formato == ODT:
        return Lettura(formato, ri.analizza_testo(paragrafi_odt(contenuto), regola, oggi))
    if formato == TESTO:
        return Lettura(formato, ri.analizza_testo(decodifica(contenuto).splitlines(), regola, oggi))
    dettagli: list[str] = []
    if formato == XLSX:
        righe = righe_xlsx(contenuto)
    elif formato == ODS:
        righe = righe_ods(contenuto)
    else:
        righe, sep, codifica = righe_csv(contenuto)
        dettagli.append(f"separatore «{ {';': 'punto e virgola', ',': 'virgola', chr(9): 'tabulazione'}[sep] }», "
                        f"codifica {codifica}")
    lettura = candidati_da_righe(righe, regola, oggi)
    lettura.formato = formato
    lettura.dettagli[:0] = dettagli
    return lettura


class DaConvertire(ri.ErroreDocumento):
    """Vecchio formato (.doc, .xls): va convertito con il servizio documenti."""

    def __init__(self, formato: str):
        super().__init__(f"{NOMI_FORMATI[formato]}: va convertito")
        self.formato = formato
