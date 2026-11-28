"""Formati dei documenti d'ufficio accettati da AURA in caricamento e scaricamento.

Costante comune richiesta dal coordinamento (COORDINAMENTO_AGENTI.md): ovunque si caricano o
si scaricano documenti si accettano i formati Office (docx, xlsx, pptx) oltre a quelli
OpenDocument (odt, ods, odp). Il frontend ha le stesse liste in
`frontend/src/lib/util/formati.dart`, il converter in `converter/src/ufficio.py` (che non usa
`common/`): se cambiano qui, vanno cambiate anche lì.

Le estensioni sono minuscole e con il punto (".docx"), come in `pa_common.ingresso`.

    from common.formati import UFFICIO, MIME, tipo_reale
    if estensione(nome) not in UFFICIO: ...
"""

from __future__ import annotations

import io
import zipfile

# --- famiglie ------------------------------------------------------------------------------
# testi (Writer): l'OpenDocument è il formato di lavoro dei modelli e degli atti
TESTI_OPENDOCUMENT = frozenset({".odt"})
TESTI_OFFICE = frozenset({".docx"})
TESTI = TESTI_OPENDOCUMENT | TESTI_OFFICE
# fogli di calcolo (Calc)
FOGLI_OPENDOCUMENT = frozenset({".ods"})
FOGLI_OFFICE = frozenset({".xlsx"})
FOGLI = FOGLI_OPENDOCUMENT | FOGLI_OFFICE
# presentazioni (Impress)
PRESENTAZIONI_OPENDOCUMENT = frozenset({".odp"})
PRESENTAZIONI_OFFICE = frozenset({".pptx"})
PRESENTAZIONI = PRESENTAZIONI_OPENDOCUMENT | PRESENTAZIONI_OFFICE

OPENDOCUMENT = TESTI_OPENDOCUMENT | FOGLI_OPENDOCUMENT | PRESENTAZIONI_OPENDOCUMENT
OFFICE = TESTI_OFFICE | FOGLI_OFFICE | PRESENTAZIONI_OFFICE
# tutti i documenti d'ufficio modificabili
UFFICIO = OPENDOCUMENT | OFFICE

# vecchi formati binari di Office: si leggono (LibreOffice) ma non si producono
LEGACY = frozenset({".doc", ".xls", ".ppt"})

MIME = {
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odp": "application/vnd.oasis.opendocument.presentation",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".doc": "application/msword",
    ".xls": "application/vnd.ms-excel",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pdf": "application/pdf",
}

# formato equivalente nell'altra famiglia (Office <-> OpenDocument), per le conversioni
EQUIVALENTE = {
    ".docx": ".odt",
    ".odt": ".docx",
    ".xlsx": ".ods",
    ".ods": ".xlsx",
    ".pptx": ".odp",
    ".odp": ".pptx",
}

_ODF = {
    "application/vnd.oasis.opendocument.text": ".odt",
    "application/vnd.oasis.opendocument.spreadsheet": ".ods",
    "application/vnd.oasis.opendocument.presentation": ".odp",
}
_OOXML = (
    ("word/document.xml", ".docx"),
    ("xl/workbook.xml", ".xlsx"),
    ("ppt/presentation.xml", ".pptx"),
)


def mime(estensione: str) -> str:
    """Tipo MIME dell'estensione (con o senza punto); "application/octet-stream" se ignota."""
    est = estensione.lower() if estensione.startswith(".") else f".{estensione.lower()}"
    return MIME.get(est, "application/octet-stream")


def tipo_reale(contenuto: bytes) -> str | None:
    """Estensione di un documento d'ufficio riconosciuto dal contenuto (archivio zip:
    OpenDocument dal file "mimetype", Office dalla parte principale), None se non lo è.

    Completa `pa_common.ingresso.tipo_reale`, che non riconosce le presentazioni."""
    if not contenuto.startswith(b"PK\x03\x04"):
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as archivio:
            nomi = set(archivio.namelist())
            if "mimetype" in nomi:
                return _ODF.get(archivio.read("mimetype").decode("ascii", "ignore").strip())
            for parte, est in _OOXML:
                if parte in nomi:
                    return est
    except (zipfile.BadZipFile, KeyError, OSError):
        return None
    return None


def elenco(estensioni) -> str:
    """"ODT, DOCX" per i messaggi d'errore."""
    return ", ".join(sorted(e.lstrip(".").upper() for e in estensioni))
