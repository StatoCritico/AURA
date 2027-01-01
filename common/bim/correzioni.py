"""BIM → Correzioni: i dati di un IFC corretti in Excel (progettazione/aura_bim_correzioni_piante.md).

1. si scelgono gli elementi (filtro di Esplora, o codici mancanti e errati) e le colonne; il servizio `bim` legge dall'IFC i valori
   veri, con il tipo di dato e la provenienza (`lettura`): l'indice di Esplora mescola tipo ed elemento e non basta;
2. si scarica l'Excel, si compila e si ricarica: `confronta_foglio` dice cella per cella che cosa cambia;
3. confermando, il worker (worker/src/bim_correzioni.py) scrive un IFC nuovo, lo riconverte e lo confronta con quello di partenza:
   una differenza non chiesta (`non_chieste`) ferma tutto e la versione non si crea.

Una cella svuotata non cancella niente, se non lo si sceglie alla conferma. Qui non c'è database né HTTP."""

from __future__ import annotations

import gzip
import io
import json
import re
import zipfile
from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from common.bim import archivio as A
from common.patrimonio import fogli

CARTELLA = "_correzioni"
RICHIESTA, LETTURA = "elementi.json.gz", "lettura.json.gz"  # l'anteprima ha un nome diverso a ogni caricamento: riepilogo["file"]
MAX_ELEMENTI, MAX_COLONNE = 20_000, 60
ATTRIBUTI = {"Name": "Nome", "Description": "Descrizione", "ObjectType": "Tipo oggetto", "Tag": "Codice", "LongName": "Nome esteso"}
# il tipo che l'utente sceglie per una proprietà nuova → tipo di dato IFC. In IFC2X3 le date sono testi
TIPI = {"testo": "IFCLABEL", "testo_lungo": "IFCTEXT", "numero": "IFCREAL", "intero": "IFCINTEGER", "si_no": "IFCBOOLEAN", "data": "IFCDATE"}
NOMI_TIPI = {"testo": "testo", "testo_lungo": "testo lungo", "numero": "numero", "intero": "numero intero", "si_no": "sì/no", "data": "data"}
FISSE = ("GUID", "Classe", "Elemento", "Piano")
PROBLEMA = "Problema"
CAMBIA, SVUOTA, ERRORE = "cambia", "svuota", "errore"
NOME_FOGLIO = "Correzioni"
# quali campi del confronto fra due versioni può cambiare un attributo (common/bim: bim/src/server/indice.js e confronto.js)
_CAMPI = {"Name": {"nome", "nome_lungo"}, "LongName": {"nome", "nome_lungo"}, "Description": {"descrizione"}, "Tag": {"codice"},
          "ObjectType": {"tipo", "tipo_predefinito"}}  # fmt: skip
_TESTI = {"IFCLABEL", "IFCTEXT", "IFCIDENTIFIER", "IFCDESCRIPTIVEMEASURE", "IFCDATE", "IFCDATETIME", "IFCTIME", "IFCDURATION", "IFCURIREFERENCE"}
_INTERI = {"IFCINTEGER", "IFCPOSITIVEINTEGER", "IFCTIMESTAMP", "IFCDIMENSIONCOUNT"}
_LOGICI = {"IFCBOOLEAN", "IFCLOGICAL"}
_CORTI = {"IFCLABEL", "IFCIDENTIFIER"}
_VERO, _FALSO = {"sì", "si", "vero", "true"}, {"no", "falso", "false"}
_ERRORI_EXCEL = {"#N/D", "#N/A", "#RIF!", "#REF!", "#VALORE!", "#VALUE!", "#DIV/0!", "#NOME?", "#NAME?", "#NUM!", "#NULLO!", "#NULL!"}
_NUMERO = re.compile(r"[-+]?(\d+([.,]\d*)?|[.,]\d+)([eE][-+]?\d+)?")
_NON_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]")
# una formula senza risultato; con t="str" il risultato vuoto è vero
_FORMULA_VUOTA = re.compile(rb'<c (?![^>]*t="str")[^>]*>\s*<f(?:\s[^>]*)?(?:/>|>[^<]*</f>)\s*(?:<v\s*/>|<v></v>)?\s*</c>')
MAX_APERTO = 400 * 1024 * 1024
_GUID = re.compile(r"[0-3][0-9A-Za-z_$]{21}")


class CorrezioneNonValida(ValueError):
    """Messaggio per l'utente."""


# --- colonne ---------------------------------------------------------------------------------------------


def titolo(colonna: dict[str, Any]) -> str:
    """L'intestazione nell'Excel, che è anche la chiave con cui si rilegge."""
    return f"{ATTRIBUTI[colonna['attributo']]} [{colonna['attributo']}]" if "attributo" in colonna else f"{colonna['pset']}.{colonna['nome']}"


def norma_colonne(colonne: Any) -> list[dict[str, Any]]:
    """[{attributo}] o [{pset, nome, tipo}], senza doppioni; il tipo (TIPI) serve solo alle proprietà che ancora non ci sono."""
    fuori: list[dict[str, Any]] = []
    for c in colonne if isinstance(colonne, list) else []:
        if not isinstance(c, dict):
            raise CorrezioneNonValida("Colonne non valide")
        if c.get("attributo"):
            if c["attributo"] not in ATTRIBUTI:
                raise CorrezioneNonValida(f"L'attributo {c['attributo']} non si può correggere: si può con {', '.join(ATTRIBUTI)}")
            nuova: dict[str, Any] = {"attributo": c["attributo"]}
        else:
            pset, nome, tipo = str(c.get("pset") or "").strip(), str(c.get("nome") or "").strip(), c.get("tipo") or None
            if not pset or not nome:
                raise CorrezioneNonValida("Di una proprietà servono il gruppo (Pset) e il nome")
            if len(pset) > 255 or len(nome) > 255 or _NON_XML.search(pset + nome) or "\n" in pset + nome:
                raise CorrezioneNonValida("Il nome di un gruppo o di una proprietà ha al massimo 255 caratteri, su una riga")
            if tipo is not None and tipo not in TIPI:
                raise CorrezioneNonValida(f"Tipo di dato sconosciuto: {tipo}")
            nuova = {"pset": pset, "nome": nome, "tipo": tipo}
        if titolo(nuova) not in {titolo(x) for x in fuori}:
            fuori.append(nuova)
    if not fuori:
        raise CorrezioneNonValida("Scegliere almeno una colonna da correggere")
    if len(fuori) > MAX_COLONNE:
        raise CorrezioneNonValida(f"Al massimo {MAX_COLONNE} colonne")
    return fuori


def da_campo(campo: str, gruppi: Iterable[str] = ()) -> dict[str, Any] | None:
    """La colonna di un campo di Esplora o di una regola dei codici; None se quel dato non si corregge (classe, piano, quantità…).
    [gruppi]: i nomi dei Pset, perché anche un nome di gruppo può avere un punto."""
    semplici = {"nome": "Name", "codice": "Tag", "nome_lungo": "LongName", "descrizione": "Description"}
    if campo in semplici:
        return {"attributo": semplici[campo]}
    if not campo.startswith("pset."):
        return None
    resto = campo[5:]
    pset = next((g for g in sorted(gruppi, key=len, reverse=True) if resto.startswith(f"{g}.") and len(resto) > len(g) + 1), resto.split(".", 1)[0])
    nome = resto[len(pset) + 1 :]
    return {"pset": pset, "nome": nome, "tipo": None} if nome and pset != "*" else None


def _nuova(intestazione: str) -> dict[str, Any] | None:
    """Una colonna aggiunta a mano nell'Excel: «Pset.Proprietà»."""
    pset, punto, nome = intestazione.partition(".")
    try:
        return norma_colonne([{"pset": pset, "nome": nome}])[0] if punto else None
    except CorrezioneNonValida:
        return None


# --- file della correzione -----------------------------------------------------------------------------------


def cartella_di(id_: str) -> str:
    return f"{CARTELLA}/{id_}"


def salva_json(base: Path, cartella: str, nome: str, dati: Any) -> None:
    A.salva_file(base, f"{cartella}/{nome}", io.BytesIO(gzip.compress(json.dumps(dati, ensure_ascii=False, separators=(",", ":")).encode(), 6, mtime=0)), A.MAX_INDICE)


def leggi_json(base: Path, cartella: str, nome: str) -> Any:
    try:
        with gzip.open(A.dentro(base, f"{cartella}/{nome}"), "rb") as f:
            return json.loads(f.read(A.MAX_INDICE))
    except FileNotFoundError as e:
        raise A.ErroreArchivio("I file di questa correzione non sono più nell'archivio: ricominciare", 410) from e
    except (ValueError, EOFError, gzip.BadGzipFile) as e:
        raise A.ErroreArchivio("I file di questa correzione sono rovinati: ricominciare", 409) from e
    except OSError as e:
        raise A.spiega(e, base) from e


# --- Excel da compilare ---------------------------------------------------------------------------------------


def _cella(v: Any) -> Any:
    """Il valore com'è nella cella: ciò che si rilegge si confronta con questo, così un dato non toccato non risulta mai cambiato."""
    if isinstance(v, bool):
        return "sì" if v else "no"
    return _NON_XML.sub("", _righe_a_capo(v))[: fogli.MAX_TESTO] if isinstance(v, str) else v


def _dato(lettura: dict[str, Any], guid: str, colonna: dict[str, Any], posto: int) -> dict[str, Any]:
    """{v, t, o, c, x} di una cella: valore, tipo IFC, origine, condivisa, motivo per cui non si cambia."""
    e = lettura["elementi"].get(guid)
    if e is None:
        return {"v": None, "x": "il GUID è ripetuto nel modello" if guid in lettura.get("ripetuti", []) else "l'elemento non si trova nell'IFC"}
    if "attributo" in colonna:
        a = colonna["attributo"]
        if a not in e["attributi"]:
            return {"v": None, "x": f"gli elementi {e['classe']} non hanno {a}"}
        return {"v": e["attributi"][a], "t": "IFCTEXT" if a == "Description" else "IFCLABEL", "o": "elemento"}
    d = dict(e["proprieta"][posto])
    if isinstance(d.get("v"), str) and len(d["v"]) > fogli.MAX_TESTO:
        d["x"] = "il testo è più lungo di una cella di Excel"
    return d


def _posti(colonne: list[dict[str, Any]]) -> list[int]:
    """Posto di ogni colonna fra le proprietà chieste al servizio (-1 per gli attributi)."""
    n, fuori = 0, []
    for c in colonne:
        fuori.append(-1 if "attributo" in c else n)
        n += "attributo" not in c
    return fuori


def proprieta_chieste(colonne: list[dict[str, Any]]) -> list[list[str]]:
    return [[c["pset"], c["nome"]] for c in colonne if "attributo" not in c]


def tipo_colonna(lettura: dict[str, Any], colonna: dict[str, Any], posto: int) -> str | None:
    """Il tipo di dato della colonna: quello che la proprietà ha già, più spesso, nel modello; altrimenti quello scelto; None se non si sa."""
    if "attributo" in colonna:
        return "IFCTEXT" if colonna["attributo"] == "Description" else "IFCLABEL"
    visti = Counter(t for e in lettura["elementi"].values() if (t := e["proprieta"][posto].get("t")))
    if visti:
        return visti.most_common(1)[0][0]
    return tipo_nuovo(colonna["tipo"], lettura.get("schema")) if colonna.get("tipo") else None


def tipo_nuovo(tipo: str, schema: str | None) -> str:
    return "IFCLABEL" if tipo == "data" and str(schema).upper().startswith("IFC2") else TIPI[tipo]


def descrivi_tipo(t: str | None) -> str:
    if t is None:
        return "testo"
    return ("sì/no" if t in _LOGICI else "numero intero" if t in _INTERI else {"IFCDATE": "data"}.get(t, "testo") if t in _TESTI else "numero")


def scrivi_excel(elementi: list[dict[str, Any]], colonne: list[dict[str, Any]], lettura: dict[str, Any], intestazione: str) -> bytes:
    """[elementi]: {guid, classe, nome, piano, problema?}. Le celle grigie non si modificano: una modifica lì si segnala e non si applica."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    grigio, testa = PatternFill("solid", fgColor="E7E6E6"), PatternFill("solid", fgColor="D9E2F3")
    problemi = any(e.get("problema") for e in elementi)
    fisse = [*FISSE, *([PROBLEMA] if problemi else [])]
    posti = _posti(colonne)
    tipi = [tipo_colonna(lettura, c, p) for c, p in zip(colonne, posti, strict=True)]
    libro = Workbook(write_only=True)
    foglio = libro.create_sheet(NOME_FOGLIO)
    foglio.freeze_panes = f"{get_column_letter(4)}2"
    for i in range(1, len(fisse) + len(colonne) + 1):
        foglio.column_dimensions[get_column_letter(i)].width = 26 if i == 1 else 40 if fisse[i - 1 : i] == [PROBLEMA] else 24

    def cella(v: Any, *, spenta: bool = False, titolo_: bool = False, testo: bool = False):
        c = WriteOnlyCell(foglio, value=_cella(v))
        if isinstance(v, str):
            fogli.cella_testo(c)  # un testo che comincia con «=» resta testo
        if testo:
            c.number_format = "@"  # 0012 resta 0012
        if spenta or titolo_:
            c.fill = testa if titolo_ and not spenta else grigio
        if titolo_:
            c.font = Font(bold=True)
        return c

    foglio.append([*[cella(t, spenta=True, titolo_=True) for t in fisse], *[cella(titolo(c), titolo_=True) for c in colonne]])
    for e in elementi:
        riga = [cella(v, spenta=True) for v in (e["guid"], e.get("classe"), e.get("nome"), e.get("piano"), *([e.get("problema")] if problemi else []))]
        for c, p, t in zip(colonne, posti, tipi, strict=True):
            d = _dato(lettura, e["guid"], c, p)
            riga.append(cella(d["v"], spenta=bool(d.get("x")), testo=(d.get("t") or t or "IFCLABEL") in _TESTI))
        foglio.append(riga)
    for i, t in enumerate(tipi, len(fisse) + 1):
        if t in _LOGICI:
            scelta = DataValidation(type="list", formula1='"sì,no"', allow_blank=True, showErrorMessage=False)
            scelta.add(f"{get_column_letter(i)}2:{get_column_letter(i)}{len(elementi) + 1}")
            foglio.data_validations.append(scelta)
    guida = libro.create_sheet("Istruzioni")
    guida.column_dimensions["A"].width, guida.column_dimensions["B"].width = 60, 90
    for r in ((intestazione,), (), ("Che cosa fare", "Correggi le celle bianche, salva e ricarica il file in AURA: prima di scrivere si vede che cosa cambia."),
              ("Non toccare", "La colonna GUID, che dice ad AURA quale elemento è, e le intestazioni. Le righe si possono ordinare o togliere: chi manca non cambia."),
              ("Celle grigie", "Dati che da qui non si modificano."),
              ("Celle svuotate", "Non cancellano il valore, a meno di sceglierlo alla conferma."),
              ("Proprietà nuove", "Si aggiunge una colonna con l'intestazione «Gruppo.Proprietà», per esempio «Gestione.Reparto»."),
              ("Numeri", "Le misure sono nell'unità del modello."), (), ("Colonna", "Che cosa contiene")):  # fmt: skip
        guida.append([_guida(guida, x, WriteOnlyCell, Alignment, Font, i == 0) for i, x in enumerate(r)])
    for c, p, t in zip(colonne, posti, tipi, strict=True):
        origini = Counter() if "attributo" in c else Counter(e["proprieta"][p].get("o") for e in lettura["elementi"].values())
        parti = [descrivi_tipo(t)]
        if origini["tipo"]:
            parti.append(f"per {origini['tipo']} elementi viene dal tipo: cambiandola diventa una proprietà del solo elemento")
        if origini[None]:
            parti.append(f"{origini[None]} elementi non ce l'hanno ancora")
        guida.append([_guida(guida, x, WriteOnlyCell, Alignment, Font, i == 0) for i, x in enumerate((titolo(c), "; ".join(parti)))])
    uscita = io.BytesIO()
    libro.save(uscita)
    return uscita.getvalue()


def _guida(foglio, testo: str, Cella, Allinea, Carattere, grassetto: bool):
    c = Cella(foglio, value=testo)
    fogli.cella_testo(c)
    c.alignment, c.font = Allinea(wrap_text=True, vertical="top"), Carattere(bold=grassetto)
    return c


# --- lettura dell'Excel compilato -----------------------------------------------------------------------------


def _righe_a_capo(v: Any) -> Any:
    return v.replace("\r\n", "\n").replace("\r", "\n") if isinstance(v, str) else v


def _uguali(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(a - b) <= 1e-12 * max(1.0, abs(a), abs(b))
    return a == b


def converti(v: Any, tipo: str) -> Any:
    """La cella nel tipo di dato IFC; ValueError con il motivo se non va bene."""
    if isinstance(v, str) and v.strip().upper() in _ERRORI_EXCEL:
        raise ValueError(f"la cella contiene un errore di Excel ({v.strip()})")
    if tipo in _LOGICI:
        t = v if isinstance(v, bool) else str(v).strip().casefold()
        if isinstance(t, bool):
            return t
        if t in _VERO | _FALSO:
            return t in _VERO
        if tipo == "IFCLOGICAL" and t == "sconosciuto":
            return t
        raise ValueError("serve sì o no")
    if tipo in _TESTI:
        return _testo(v, tipo)
    if isinstance(v, bool) or isinstance(v, date | time):
        raise ValueError("serve un numero")
    if isinstance(v, str):
        if not _NUMERO.fullmatch(v.strip()):
            raise ValueError("serve un numero, senza unità e senza punti delle migliaia")
        v = float(v.strip().replace(",", "."))
        if v in (float("inf"), float("-inf")):
            raise ValueError("numero troppo grande")
    if not isinstance(v, int | float):
        raise ValueError("serve un numero")
    if tipo in _INTERI:
        if v != int(v) or abs(v) > 2**53:
            raise ValueError("serve un numero intero")
        v = int(v)
    if "POSITIVE" in tipo and v <= 0:
        raise ValueError("serve un numero maggiore di zero")
    if "NONNEGATIVE" in tipo and v < 0:
        raise ValueError("serve un numero non negativo")
    if tipo == "IFCNORMALISEDRATIOMEASURE" and not 0 <= v <= 1:
        raise ValueError("serve un numero fra 0 e 1")
    return v


def _testo(v: Any, tipo: str) -> str:
    if isinstance(v, bool):
        raise ValueError("serve un testo, non sì/no")
    if tipo == "IFCDATE":
        if isinstance(v, datetime):
            return v.date().isoformat()
        if isinstance(v, date):
            return v.isoformat()
        t = str(v).strip()
        if m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", t):
            t = f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
        try:
            return date.fromisoformat(t).isoformat()
        except ValueError as e:
            raise ValueError("serve una data (giorno/mese/anno)") from e
    if isinstance(v, datetime) and not (v.hour or v.minute or v.second):
        v = v.date()
    if isinstance(v, date | time):
        v = v.isoformat()
    elif isinstance(v, float):
        v = str(int(v)) if v == int(v) and abs(v) < 1e15 else repr(v).replace(".", ",")
    t = _righe_a_capo(str(v))
    if tipo in _CORTI and len(t) > 255:
        raise ValueError(f"testo troppo lungo: {len(t)} caratteri, al massimo 255")
    return t


def _formule_senza_valore(contenuto: bytes) -> bool:
    """Un file scritto da un programma che non calcola ha le formule senza risultato: le celle sembrerebbero svuotate."""
    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_APERTO:
                raise CorrezioneNonValida("Il file, una volta aperto, è troppo grande")
            return any(_FORMULA_VUOTA.search(z.read(i)) for i in z.namelist() if i.startswith("xl/worksheets/sheet"))
    except (zipfile.BadZipFile, KeyError, OSError):
        return False  # lo dice la lettura del foglio


def _indovina(valori: list[Any], schema: str | None) -> str:
    """Il tipo di una colonna nuova senza tipo scelto, dalle sue celle; nel dubbio testo."""
    if valori and all(isinstance(v, bool) or (isinstance(v, str) and v.strip().casefold() in {"sì", "si", "no"}) for v in valori):
        return "IFCBOOLEAN"
    if valori and all(isinstance(v, date) for v in valori):
        return tipo_nuovo("data", schema)
    if valori and all(isinstance(v, int | float) and not isinstance(v, bool) for v in valori):
        return "IFCINTEGER" if all(isinstance(v, int) or v == int(v) for v in valori) else "IFCREAL"
    return "IFCLABEL"


def confronta_foglio(contenuto: bytes, nome: str, elementi: list[dict[str, Any]], colonne: list[dict[str, Any]],
                     lettura: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:  # fmt: skip
    """(riepilogo, righe) dell'Excel ricaricato. Ogni riga è una cella diversa da com'era: {guid, classe, elemento, campo, prima, dopo,
    esito: cambia|svuota|errore, motivo, tipo} e la colonna ({attributo} o {pset, nome})."""
    if nome.lower().endswith(".xlsx") and _formule_senza_valore(contenuto):
        raise CorrezioneNonValida("Il file contiene formule senza il risultato: aprirlo in Excel, salvarlo e ricaricarlo")
    try:
        titoli, righe = fogli.leggi(contenuto, nome, NOME_FOGLIO)
    except fogli.FoglioNonValido as e:
        raise CorrezioneNonValida(str(e)) from e
    if "GUID" not in titoli:
        raise CorrezioneNonValida("Manca la colonna GUID: serve l'Excel scaricato da questa correzione")
    doppie = [t for t, n in Counter(t for t in titoli if t).items() if n > 1]
    if doppie:
        raise CorrezioneNonValida(f"Colonne ripetute nel file: {', '.join(doppie[:5])}")
    note = {e["guid"]: e for e in elementi}
    conosciute = {titolo(c): (c, p) for c, p in zip(colonne, _posti(colonne), strict=True)}
    avvisi: list[str] = []
    scelte: list[tuple[int, dict[str, Any], int]] = []
    nuove: list[dict[str, Any]] = []
    for i, t in enumerate(titoli):
        if not t or t in (*FISSE, PROBLEMA):
            continue
        if t in conosciute:
            scelte.append((i, *conosciute[t]))
        elif any(r[i] not in (None, "") for r in righe):
            if (c := _nuova(t)) is None:
                avvisi.append(f"La colonna «{t}» non si riconosce e non si usa: per una proprietà nuova l'intestazione è «Gruppo.Proprietà»")
            else:
                scelte.append((i, c, -2))
                nuove.append(c)
    if len(scelte) > MAX_COLONNE:
        raise CorrezioneNonValida(f"Al massimo {MAX_COLONNE} colonne")
    if manca := [t for t in conosciute if t not in titoli]:
        avvisi.append(f"Colonne tolte dal file, che restano come sono: {', '.join(manca[:8])}")
    posto_guid = titoli.index("GUID")
    chiavi = [str(r[posto_guid] or "").strip() for r in righe]
    ripetuti = {g for g, n in Counter(chiavi).items() if n > 1 and g}
    schema = lettura.get("schema")
    tipi = {i: (_indovina([r[i] for r in righe if r[i] not in (None, "")], schema) if p == -2 or (t := tipo_colonna(lettura, c, p)) is None else t)
            for i, c, p in scelte}  # fmt: skip
    fuori: list[dict[str, Any]] = []
    sconosciuti: list[str] = []
    gia_detti: set[str] = set()
    fissi_cambiati = 0
    for r, guid in zip(righe, chiavi, strict=True):
        if guid not in note:
            sconosciuti.append(guid or "(vuoto)")
            continue
        e = note[guid]
        base = {"guid": guid, "classe": e.get("classe"), "elemento": e.get("nome"), "piano": e.get("piano")}
        if guid in ripetuti:
            if guid not in gia_detti:
                gia_detti.add(guid)
                fuori.append({**base, "campo": "", "prima": None, "dopo": None, "esito": ERRORE, "motivo": "il GUID è in più righe del file: non si sa quale vale"})
            continue
        fissi_cambiati += any(t in titoli and (r[titoli.index(t)] or None) != (_cella(e.get(k)) or None) for t, k in zip(FISSE[1:], ("classe", "nome", "piano"), strict=True))
        for i, c, p in scelte:
            d = _dato(lettura, guid, c, p) if p != -2 else {"v": None, "t": None, "o": None}
            v, prima = _righe_a_capo(r[i]), _righe_a_capo(_cella(d["v"]))
            # un testo vuoto (o di soli spazi) e un dato che manca, in Excel, sono la stessa cella
            vuota, era_vuota = (x is None or (isinstance(x, str) and not x.strip()) for x in (v, prima))
            if _uguali(v, prima) or (vuota and era_vuota):
                continue
            tipo = d.get("t") or tipi[i]
            riga = {**base, "campo": titolo(c), "prima": d["v"], "dopo": None, "esito": CAMBIA, "tipo": tipo, **{k: c[k] for k in ("attributo", "pset", "nome") if k in c}}
            if d.get("x"):
                riga |= {"dopo": _mostra(v), "esito": ERRORE, "motivo": f"non si può cambiare: {d['x']}"}
            elif vuota:
                if d.get("o") == "tipo":
                    riga |= {"esito": ERRORE, "motivo": "la cella è vuota, ma il valore viene dal tipo e non si può togliere dal solo elemento"}
                else:
                    riga |= {"esito": SVUOTA, "motivo": "la cella è stata svuotata"}
            else:
                try:
                    dopo = converti(v, "IFCTEXT" if c.get("attributo") == "Description" else tipo)
                    if _uguali(dopo, d["v"]) or dopo == prima:
                        continue
                    riga["dopo"] = dopo
                    if d.get("o") == "tipo":
                        riga["motivo"] = "ora viene dal tipo: diventa una proprietà di questo elemento"
                    elif d.get("o") is None and "attributo" not in c:
                        riga["motivo"] = "proprietà nuova per questo elemento"
                    elif d.get("c"):
                        riga["motivo"] = "era in comune con altri elementi, che restano come sono"
                except ValueError as x:
                    riga |= {"dopo": _mostra(v), "esito": ERRORE, "motivo": str(x)}
            fuori.append(riga)
    if fissi_cambiati:
        avvisi.append(f"In {fissi_cambiati} righe sono cambiati classe, elemento o piano, che sono in sola lettura: quelle modifiche non si usano")
    conti = Counter(x["esito"] for x in fuori)
    riepilogo = {
        "righe": len(righe), "elementi": len({x["guid"] for x in fuori if x["esito"] == CAMBIA}), "cambiano": conti[CAMBIA], "svuotate": conti[SVUOTA],
        "errori": conti[ERRORE], "sconosciuti": len(sconosciuti), "esempi_sconosciuti": sconosciuti[:20], "assenti": len(note.keys() - set(chiavi)),
        "colonne": dict(Counter(x["campo"] for x in fuori if x["esito"] == CAMBIA)), "avvisi": avvisi,
        "nuove": [{"campo": titolo(c), "tipo": descrivi_tipo(tipi[i])} for i, c, _ in scelte if c in nuove],
    }  # fmt: skip
    return riepilogo, fuori


def _mostra(v: Any) -> Any:
    return v.isoformat() if isinstance(v, date | time) else v


# --- dopo la conferma -------------------------------------------------------------------------------------------


def applicabili(righe: list[dict[str, Any]], svuota: bool) -> list[dict[str, Any]]:
    return [r for r in righe if r["esito"] == CAMBIA or (svuota and r["esito"] == SVUOTA)]


def modifiche(righe: list[dict[str, Any]], svuota: bool) -> list[dict[str, Any]]:
    """Ciò che si chiede al servizio: [{guid, attributi, proprieta}]."""
    per: dict[str, dict[str, Any]] = {}
    for r in applicabili(righe, svuota):
        m = per.setdefault(r["guid"], {"guid": r["guid"], "attributi": {}, "proprieta": []})
        valore = None if r["esito"] == SVUOTA else r["dopo"]
        if "attributo" in r:
            m["attributi"][r["attributo"]] = valore
        else:
            m["proprieta"].append({"pset": r["pset"], "nome": r["nome"], "valore": valore, "tipo": r["tipo"]})
    return list(per.values())


def non_chieste(confronto: dict[str, Any], chieste: list[dict[str, Any]]) -> list[str]:
    """Le differenze fra le due versioni che nessuno ha chiesto, in parole; vuoto se è tutto a posto."""
    permessi: dict[str, set[str]] = {}
    for m in chieste:
        campi = permessi.setdefault(m["guid"], set())
        for a in m["attributi"]:
            campi |= _CAMPI[a]
        campi |= {f"pset.{p['pset']}.{p['nome']}" for p in m["proprieta"]}
    fuori = [f"{x.get('classe')} «{x.get('nome') or x.get('guid')}» {come}" for k, come in (("aggiunti", "in più"), ("tolti", "in meno")) for x in confronto.get(k) or []]
    for x in confronto.get("modificati") or []:
        campi = [m["campo"] for m in x.get("modifiche") or [] if m["campo"] not in permessi.get(x.get("guid"), set())]
        if campi:
            fuori.append(f"{x.get('classe')} «{x.get('nome') or x.get('guid')}»: {', '.join(campi[:5])}")
    return fuori


def non_scritte(lettura: dict[str, Any], chieste: list[dict[str, Any]], proprieta: list[list[str]]) -> list[str]:
    """Le modifiche che, rileggendo il file scritto, non ci sono."""
    posti = {tuple(p): i for i, p in enumerate(proprieta)}
    fuori = []
    for m in chieste:
        e = lettura["elementi"].get(m["guid"])
        if e is None:
            fuori.append(m["guid"])
            continue
        fuori += [f"{m['guid']}: {a}" for a, v in m["attributi"].items() if e["attributi"].get(a) != v]
        fuori += [f"{m['guid']}: {p['pset']}.{p['nome']}" for p in m["proprieta"]
                  if not _uguali(e["proprieta"][posti[(p["pset"], p["nome"])]]["v"], p["valore"])]  # fmt: skip
    return fuori


def nota_versione(righe: list[dict[str, Any]], svuota: bool, numero: int, nota: str | None) -> str:
    usate = applicabili(righe, svuota)
    colonne = list(dict.fromkeys(r["campo"] for r in usate))
    elementi = len({r["guid"] for r in usate})
    vuote = sum(r["esito"] == SVUOTA for r in usate)
    testo = (f"Dati corretti da Excel sulla versione {numero}: {len(usate)} {'valore' if len(usate) == 1 else 'valori'} di {elementi} "
             f"{'elemento' if elementi == 1 else 'elementi'} ({', '.join(colonne[:8])}{f' e altre {len(colonne) - 8}' if len(colonne) > 8 else ''})")  # fmt: skip
    if vuote:
        testo += f", di cui {vuote} cancellati"
    return testo + "." + (f" {nota.strip()}" if nota and nota.strip() else "")


def nome_corretto(nome: str) -> str:
    base = re.sub(r"_corretto$", "", Path(nome).stem)
    return f"{base[:230]}_corretto.ifc"


def guid_valido(g: Any) -> bool:
    return isinstance(g, str) and bool(_GUID.fullmatch(g))
