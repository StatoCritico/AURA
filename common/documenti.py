"""Client del servizio interno di conversione documenti (converter): conversione di formato
con LibreOffice, testo in Markdown di un documento (PDF, ODT, DOCX, DOC, RTF) e PDF in
documento modificabile (strumenti).

Il converter non ha un OCR: per un documento con pagine scansionate risponde 422 con
`codice` PAGINE_SCANSIONATE (DocumentiError.scansionato) e le pagine le legge il RAG
dell'ente (common/scansioni.py). L'analisi della trasparenza invece le scansioni non le legge
(`markdown(..., blocca_scansioni=True)`): codice DOCUMENTO_SCANSIONATO, criticità bloccante."""

import json
import logging
import time

import httpx

log = logging.getLogger("common.documenti")

PAGINE_SCANSIONATE = "pagine_scansionate"  # come converter/src/main.py
DOCUMENTO_SCANSIONATO = "documento_scansionato"


class DocumentiError(Exception):
    """`stato`: codice HTTP del converter (None se non raggiungibile). 4xx: il documento non
    si può convertire, ritentare non serve; 5xx o None: errore temporaneo. `codice` e
    `pagine` (numerate da 1): pagine scansionate da far leggere al RAG, o che fanno del
    documento una scansione (DOCUMENTO_SCANSIONATO, con `totale` le pagine del documento)."""

    def __init__(self, messaggio: str, stato: int | None = None, codice: str | None = None,
                 pagine: list[int] | None = None, totale: int = 0):  # fmt: skip
        super().__init__(messaggio)
        self.stato = stato
        self.codice = codice
        self.pagine = pagine or []
        self.totale = totale

    @property
    def definitivo(self) -> bool:
        return self.stato is not None and 400 <= self.stato < 500

    @property
    def scansionato(self) -> bool:
        return self.codice == PAGINE_SCANSIONATE


def _errore(r: httpx.Response) -> DocumentiError:
    try:
        dati = r.json()
    except ValueError:
        return DocumentiError(r.text[:300], r.status_code)
    return DocumentiError(
        str(dati.get("detail") or r.text)[:300], r.status_code, dati.get("codice"), dati.get("pagine"),
        int(dati.get("totale") or 0),
    )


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

    async def markdown(self, contenuto: bytes, nome_file: str, blocca_scansioni: bool = False,
                       pagine_separate: bool = False) -> str:  # fmt: skip
        """Testo del documento in Markdown (per l'LLM). Pagine scansionate: DocumentiError
        con `scansionato`; con `blocca_scansioni`, con codice DOCUMENTO_SCANSIONATO. Con
        `pagine_separate` (AURA, ricerca nei documenti) le pagine dei PDF sono separate da \\f."""
        params = {"scansioni": "blocca"} if blocca_scansioni else {}
        if pagine_separate:
            params["pagine"] = "separate"
        try:
            r = await self._http.post("/markdown", params=params or None, files={"file": (nome_file, contenuto)})
        except httpx.HTTPError as e:
            raise DocumentiError(f"Servizio documenti non raggiungibile: {e}") from e
        if r.status_code != 200:
            errore = _errore(r)
            if errore.codice is None:
                errore.args = (f"Testo di {nome_file} non estratto ({r.status_code}): {errore}",)
            raise errore
        return r.json()["markdown"]

    async def editabile(
        self, contenuto: bytes, nome_file: str, formato: str, timeout: float, trascrizioni: dict[int, str] | None = None
    ) -> tuple[bytes, dict]:
        """PDF in documento modificabile (docx o odt) con immagini, intestazione e piè di
        pagina: (contenuto, statistiche {"pagine", "pagine_ocr", "immagini"}). Può durare
        minuti: `timeout` vale per questa sola chiamata. `trascrizioni`: testo delle pagine
        scansionate (numerate da 1); se ne mancano, DocumentiError con `scansionato` e `pagine`."""
        inizio = time.perf_counter()
        dati = {"trascrizioni": json.dumps({str(n): t for n, t in trascrizioni.items()})} if trascrizioni else None
        try:
            r = await self._http.post(
                "/editabile", params={"formato": formato}, files={"file": (nome_file, contenuto)}, data=dati,
                timeout=timeout,
            )  # fmt: skip
        except httpx.HTTPError as e:
            raise DocumentiError(f"Servizio documenti non raggiungibile: {e or type(e).__name__}") from e
        if r.status_code != 200:
            raise _errore(r)
        statistiche = {
            "pagine": int(r.headers.get("X-Pagine") or 0),
            "pagine_ocr": int(r.headers.get("X-Pagine-Ocr") or 0),
            "immagini": int(r.headers.get("X-Immagini") or 0),
        }
        log.debug("PDF %s reso modificabile in %.1f s (%s)", nome_file, time.perf_counter() - inizio, statistiche)
        return r.content, statistiche
