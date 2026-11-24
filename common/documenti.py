"""Client del servizio interno di conversione documenti (converter): conversione di formato
con LibreOffice, testo in Markdown di un documento (PDF, ODT, DOCX, DOC, RTF) e PDF in
documento modificabile (strumenti)."""

import logging
import time

import httpx

log = logging.getLogger("common.documenti")


class DocumentiError(Exception):
    """`stato`: codice HTTP del converter (None se non raggiungibile). 4xx: il documento non
    si può convertire, ritentare non serve; 5xx o None: errore temporaneo."""

    def __init__(self, messaggio: str, stato: int | None = None):
        super().__init__(messaggio)
        self.stato = stato

    @property
    def definitivo(self) -> bool:
        return self.stato is not None and 400 <= self.stato < 500


def _dettaglio(r: httpx.Response) -> str:
    try:
        return str(r.json().get("detail") or r.text)[:300]
    except ValueError:
        return r.text[:300]


class DocumentiClient:
    def __init__(self, base_url: str, timeout: float = 150.0):
        self._http = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout)

    async def close(self) -> None:
        await self._http.aclose()

    async def converti(self, contenuto: bytes, nome_file: str, formato: str) -> bytes:
        log.debug("Conversione di %s (%d byte) in %s", nome_file, len(contenuto), formato)
        inizio = time.perf_counter()
        try:
            r = await self._http.post(
                "/converti", params={"formato": formato}, files={"file": (nome_file, contenuto)}
            )
        except httpx.HTTPError as e:
            raise DocumentiError(f"Servizio documenti non raggiungibile: {e}") from e
        if r.status_code != 200:
            raise DocumentiError(f"Conversione non riuscita ({r.status_code}): {r.text[:200]}")
        log.debug(
            "Conversione di %s completata in %.1f s (%d byte)",
            nome_file,
            time.perf_counter() - inizio,
            len(r.content),
        )
        return r.content

    async def markdown(self, contenuto: bytes, nome_file: str) -> str:
        """Testo del documento in Markdown (per l'LLM)."""
        try:
            r = await self._http.post("/markdown", files={"file": (nome_file, contenuto)})
        except httpx.HTTPError as e:
            raise DocumentiError(f"Servizio documenti non raggiungibile: {e}") from e
        if r.status_code != 200:
            raise DocumentiError(f"Testo di {nome_file} non estratto ({r.status_code}): {r.text[:200]}")
        return r.json()["markdown"]

    async def editabile(self, contenuto: bytes, nome_file: str, formato: str, timeout: float) -> tuple[bytes, dict]:
        """PDF in documento modificabile (docx o odt) con immagini, intestazione e piè di
        pagina: (contenuto, statistiche {"pagine", "pagine_ocr", "immagini"}). Può durare
        minuti: `timeout` vale per questa sola chiamata."""
        inizio = time.perf_counter()
        try:
            r = await self._http.post(
                "/editabile", params={"formato": formato}, files={"file": (nome_file, contenuto)}, timeout=timeout
            )
        except httpx.HTTPError as e:
            raise DocumentiError(f"Servizio documenti non raggiungibile: {e or type(e).__name__}") from e
        if r.status_code != 200:
            raise DocumentiError(_dettaglio(r), r.status_code)
        statistiche = {
            "pagine": int(r.headers.get("X-Pagine") or 0),
            "pagine_ocr": int(r.headers.get("X-Pagine-Ocr") or 0),
            "immagini": int(r.headers.get("X-Immagini") or 0),
        }
        log.debug("PDF %s reso modificabile in %.1f s (%s)", nome_file, time.perf_counter() - inizio, statistiche)
        return r.content, statistiche
