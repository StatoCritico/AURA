"""AURA: conversioni dei fogli di calcolo e delle presentazioni con LibreOffice.

pa-common (`pa_common.conversione.libreoffice`) converte solo i testi (Writer: ODT, DOCX,
DOC, RTF, HTML). AURA accetta in caricamento e scaricamento anche i formati Office e
OpenDocument di Calc e Impress (xlsx/ods, pptx/odp): qui si aggiungono

- la conversione in PDF/PDF-A con i filtri di Calc e Impress;
- la conversione tra il formato Office e quello OpenDocument della stessa famiglia
  (xlsx <-> ods, pptx <-> odp; per i testi odt <-> docx lo fa già pa-common);
- il testo in Markdown delle presentazioni (passando dal PDF: pa-common legge già i PDF e i
  fogli di calcolo, non le presentazioni).

Le liste dei formati sono le stesse di `common/formati.py` (il converter non usa `common/`).
Serve LibreOffice con Calc e Impress (pacchetti libreoffice-calc-nogui e
libreoffice-impress-nogui nel Dockerfile).
"""

from __future__ import annotations

import logging
import subprocess
import tempfile
import time
from pathlib import Path

from pa_common.conversione.libreoffice import FILTRI as FILTRI_TESTI
from pa_common.conversione.libreoffice import INGRESSI as INGRESSI_TESTI
from pa_common.conversione.libreoffice import LibreOffice, Occupato
from pa_common.errori import ConversioneNonRiuscita, FormatoNonSupportato, TempoScaduto

log = logging.getLogger("documenti.ufficio")

# famiglie dei documenti d'ufficio (come common/formati.py), più i vecchi formati binari in lettura
FOGLI = {".xlsx", ".ods", ".xls"}
PRESENTAZIONI = {".pptx", ".odp", ".ppt"}
# OpenDocument e Office di Writer, Calc e Impress: ciò che AURA accetta e produce
UFFICIO = {".odt", ".docx", ".ods", ".xlsx", ".odp", ".pptx"}

_PDF = '{"SelectPdfVersion":{"type":"long","value":"0"}}'
_PDFA = '{"SelectPdfVersion":{"type":"long","value":"2"}}'
FILTRI_FOGLI = {
    "pdf": f"pdf:calc_pdf_Export:{_PDF}",
    "pdfa": f"pdf:calc_pdf_Export:{_PDFA}",
    "ods": "ods",
    "xlsx": "xlsx:Calc MS Excel 2007 XML",
}
# impostazioni italiane del profilo di LibreOffice: senza, il server scrive i numeri e le date dei
# fogli all'inglese (436,707.77) nei PDF e nei testi composti dalle formule (FISSO, TESTO)
_PROFILO_ITALIANO = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Setup/L10N"><prop oor:name="ooSetupSystemLocale" oor:op="fuse">
<value>it-IT</value></prop></item>
</oor:items>
"""
FILTRI_PRESENTAZIONI = {
    "pdf": f"pdf:impress_pdf_Export:{_PDF}",
    "pdfa": f"pdf:impress_pdf_Export:{_PDFA}",
    "odp": "odp",
    "pptx": "pptx:Impress MS PowerPoint 2007 XML",
}

# tutti i formati in ingresso di /converti e tutti i formati di uscita
INGRESSI = set(INGRESSI_TESTI) | FOGLI | PRESENTAZIONI
FORMATI_USCITA = set(FILTRI_TESTI) | set(FILTRI_FOGLI) | set(FILTRI_PRESENTAZIONI)

MIME = {
    "pdf": "application/pdf",
    "pdfa": "application/pdf",
    "odt": "application/vnd.oasis.opendocument.text",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def filtri(estensione: str) -> dict[str, str]:
    """Formati di uscita possibili per un documento con questa estensione."""
    if estensione in FOGLI:
        return FILTRI_FOGLI
    if estensione in PRESENTAZIONI:
        return FILTRI_PRESENTAZIONI
    if estensione in INGRESSI_TESTI:
        return FILTRI_TESTI
    return {}


class LibreOfficeUfficio(LibreOffice):
    """LibreOffice di pa-common con i fogli di calcolo e le presentazioni: stessi limiti
    (semaforo delle conversioni parallele, tempo massimo, profilo separato)."""

    def converti(self, contenuto: bytes, estensione: str, formato: str) -> bytes:
        if estensione in INGRESSI_TESTI:
            return super().converti(contenuto, estensione, formato)
        disponibili = filtri(estensione)
        if not disponibili:
            raise FormatoNonSupportato(f"Formato non supportato da LibreOffice: {estensione or 'sconosciuto'}")
        if formato not in disponibili:
            raise FormatoNonSupportato(f"Formato di uscita non valido per {estensione}: {formato}")
        if not self._semaforo.acquire(timeout=self.attesa):
            log.warning("Conversione rifiutata: troppe in corso da oltre %.0f s", self.attesa)
            raise Occupato("Servizio di conversione occupato, riprovare")
        try:
            return self._esegui_filtro(contenuto, estensione, formato, disponibili[formato])
        finally:
            self._semaforo.release()

    def _esegui_filtro(self, contenuto: bytes, estensione: str, formato: str, filtro: str) -> bytes:
        inizio = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="conv-") as cartella:
            base = Path(cartella)
            sorgente = base / f"documento{estensione}"
            sorgente.write_bytes(contenuto)
            uscita = base / "uscita"
            if estensione in FOGLI:
                (base / "profilo" / "user").mkdir(parents=True)
                (base / "profilo" / "user" / "registrymodifications.xcu").write_text(_PROFILO_ITALIANO, encoding="utf-8")
            comando = [
                self.soffice,
                f"-env:UserInstallation={(base / 'profilo').as_uri()}",
                "--headless",
                "--norestore",
                "--nolockcheck",
                "--convert-to",
                filtro,
                "--outdir",
                str(uscita),
                str(sorgente),
            ]
            try:
                processo = subprocess.run(comando, check=False, capture_output=True, timeout=self.timeout)
            except subprocess.TimeoutExpired as e:
                log.warning("Conversione %s -> %s interrotta dopo %.0f s", estensione, formato, self.timeout)
                raise TempoScaduto("Conversione troppo lunga") from e
            except FileNotFoundError as e:
                raise ConversioneNonRiuscita(f"LibreOffice non installato ({self.soffice})") from e
            risultato = uscita / f"documento.{'pdf' if formato.startswith('pdf') else formato}"
            if processo.returncode != 0 or not risultato.exists():
                log.error("Conversione fallita: %s", processo.stderr.decode(errors="replace")[:500])
                raise ConversioneNonRiuscita("Il documento non può essere convertito")
            dati = risultato.read_bytes()
        log.debug("Conversione %s -> %s in %.1f s (%d byte)", estensione, formato, time.perf_counter() - inizio, len(dati))
        return dati
