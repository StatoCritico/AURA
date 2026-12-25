"""Scelta del modello secondo il livello di riservatezza del contenuto (relazione rev. 2, C3).

Con un modello esterno configurato (LLM_ESTERNO_*, oppure LLM_PROVIDER esterno) `crea_llm`
restituisce un [ClientInstradato]: a ogni richiesta ricava il livello del testo (quello
dichiarato nel contesto, altrimenti il rilevatore C2: forte → RISERVATO, debole → INTERNO,
niente → PUBBLICO) e sceglie il client:

- RISERVATO → solo il modello interno; se c'è solo quello esterno: errore chiaro, nessun invio;
- INTERNO → il modello esterno solo se la modalità dell'ente lo consente (C1), altrimenti
  quello interno;
- PUBBLICO → il modello esterno, se il controllo delle uscite (C1) lo consente.

Ogni invio al modello esterno passa da `consenti_uscita` (C1), che lo scrive nel registro.
Senza modello esterno `crea_llm` restituisce il client di sempre: nessuna differenza.

C4, pseudonimizzazione: se è attiva per l'ente (riservatezza_enti.pseudonimi, altrimenti
RISERVATEZZA_PSEUDONIMI, predefinita attiva) il testo che il controllo delle uscite lascia andare
al modello esterno parte con segnaposto al posto dei dati personali (common/riservatezza/
pseudonimi.py) e la risposta torna al chiamante con i valori veri; per le risposte con schema
JSON si ripristina dentro i valori di testo. La decisione (C1) si prende sempre sul testo
originale: la pseudonimizzazione non fa uscire nulla che prima restava dentro. Con
RISERVATEZZA_PSEUDONIMI_MODELLO, per i testi di livello INTERNO, i nomi di persona si chiedono
prima al modello interno (common/dati_personali.py); se non risponde si va avanti con il solo
riconoscitore. La tabella dei segnaposto resta in memoria per la sola richiesta.
"""

from __future__ import annotations

import contextvars
import logging
from contextlib import contextmanager

from common.llm import LlmClient, LlmError, testo_prompt
from common.riservatezza import pseudonimi as P
from common.riservatezza.uscite import (
    INTERNO,
    LLM,
    RISERVATO,
    Destinazione,
    contesto_corrente,
    consenti_uscita,
    livello,
    pseudonimi_con_modello,
    pseudonimi_ente,
    usa_contesto,
)

log = logging.getLogger("common.riservatezza")
NOTA_REGISTRO = "testo pseudonimizzato prima dell'invio"

_ULTIMO_MODELLO: contextvars.ContextVar[str | None] = contextvars.ContextVar("riservatezza_ultimo_modello", default=None)


class UscitaBloccata(LlmError):
    """Il contenuto non può andare al modello esterno e non c'è un modello interno."""


@contextmanager
def con_livello(livello_dichiarato: str):
    """Livello dichiarato del contenuto inviato al modello dentro il blocco (C3): prevale sul
    rilevatore. Esempio: `with con_livello(RISERVATO): await llm.scrivi(...)`."""
    with usa_contesto(livello=livello_dichiarato):
        yield


class ClientInstradato(LlmClient):
    """Client che sceglie, a ogni richiesta, il modello interno o quello esterno."""

    def __init__(self, interno: LlmClient | None, esterno: LlmClient, *, url_esterno: str | None = None):
        principale = interno or esterno
        super().__init__(principale.modello, timeout=principale.timeout,
                         timeout_redazione=principale.timeout_redazione,
                         max_caratteri_atto=principale.max_caratteri_atto)  # fmt: skip
        self.interno = interno
        self.esterno = esterno
        self.url_esterno = url_esterno

    @property
    def provider(self) -> str:  # type: ignore[override]
        return (self.interno or self.esterno).provider

    @property
    def modello(self) -> str:  # type: ignore[override]
        """Il modello dell'ultima richiesta di questo task (per `modello_llm` dei lavori)."""
        return _ULTIMO_MODELLO.get() or (self.interno or self.esterno).modello

    @modello.setter
    def modello(self, _valore: str) -> None:
        pass  # impostato da LlmClient.__init__: vale quello dei client interni

    async def close(self) -> None:
        for c in (self.interno, self.esterno):
            if c is not None:
                await c.close()

    def _destinazione(self) -> Destinazione:
        nome = f"Modello esterno {self.esterno.provider} ({self.esterno.modello})"
        return Destinazione(nome=nome, tipo=LLM, url=self.url_esterno, interna=False)

    async def scegli(self, testo: str) -> LlmClient:
        """Il client a cui mandare [testo] (solleva UscitaBloccata se nessuno è ammesso)."""
        return (await self._scegli(testo))[0]

    async def _scegli(self, testo: str) -> tuple[LlmClient, str, bool]:
        """Client, livello del testo e pseudonimizzazione (solo per il modello esterno)."""
        liv = livello(testo, contesto_corrente().livello)
        if liv == RISERVATO and self.interno is not None:
            return self.interno, liv, False
        pseudonimizza = await pseudonimi_ente(contesto_corrente().ente_id)
        decisione = await consenti_uscita(self._destinazione(), testo, livello=liv,
                                          alternativa_interna=self.interno is not None,
                                          nota=NOTA_REGISTRO if pseudonimizza else None)  # fmt: skip
        if decisione.consentita:
            return self.esterno, liv, pseudonimizza
        if self.interno is not None:
            return self.interno, liv, False
        if liv == RISERVATO:
            raise UscitaBloccata(
                "Il testo contiene dati riservati e l'unico modello configurato è esterno: non viene inviato. "
                "Serve un modello interno (LLM_PROVIDER ollama o openai_compatibile)"
            )
        raise UscitaBloccata(f"Invio al modello esterno non consentito. {decisione.motivo or ''}".strip())

    async def _chiama_modello(self, sistema, messaggi, *, formato, redazione, assistente=False) -> str:
        # il prompt di sistema è un modello fisso di AURA: si guarda il contenuto dei messaggi
        testo = "\n".join(str(m.get("content") or "") for m in messaggi)
        client, liv, pseudonimizza = await self._scegli(testo)
        if client is self.esterno and pseudonimizza:
            return await self._chiama_pseudonimizzato(sistema, messaggi, testo, liv, formato=formato,
                                                      redazione=redazione, assistente=assistente)  # fmt: skip
        _ULTIMO_MODELLO.set(client.modello)
        _per_il_registro(client, liv, esterno=client is self.esterno, pseudonimizzato=False)
        return await client._chiama(sistema, messaggi, formato=formato, redazione=redazione, assistente=assistente)

    async def passo_con_strumenti(self, sistema, messaggi, strumenti, *, solo_testo=False) -> dict:
        """Chat AI: legge i dati di AURA, quindi solo il modello interno, qualunque sia la modalità dell'ente."""
        if self.interno is None:
            raise UscitaBloccata("La Chat AI legge i dati di AURA e funziona solo con un modello interno")
        return await self.interno.passo_con_strumenti(sistema, messaggi, strumenti, solo_testo=solo_testo)

    async def _nomi_dal_modello(self, testo: str, redazione: bool) -> list:
        """Nomi e altri dati personali trovati dal modello interno (C4, facoltativo)."""
        from common.dati_personali import DatiPersonaliNonDisponibili, trova_dati_personali

        if self.interno is None:
            log.info("Pseudonimizzazione: nessun modello interno per cercare i nomi, solo il riconoscitore")
            return []
        try:
            return await trova_dati_personali(self.interno, testo, interattiva=redazione)
        except DatiPersonaliNonDisponibili:
            log.warning("Pseudonimizzazione: il modello interno non ha risposto, nomi cercati solo con il "
                        "riconoscitore (nomi preceduti da un titolo)")  # fmt: skip
            return []

    async def _chiama_pseudonimizzato(self, sistema, messaggi, testo, liv, *, formato, redazione, assistente) -> str:
        """Invio al modello esterno con i segnaposto e risposta con i valori veri (C4)."""
        extra = list(P.nomi_noti())
        if liv == INTERNO and pseudonimi_con_modello():
            extra += await self._nomi_dal_modello(testo, redazione)
        tabella = P.Tabella()
        # i segnaposto già presenti in uno qualunque dei messaggi restano e la numerazione li salta
        tabella.preesistenti = P.segnaposto_presenti(testo)
        inviati = [{**m, "content": _pseudonimizza_contenuto(m.get("content"), extra, tabella)} for m in messaggi]
        sistema_inviato = _pseudonimizza_contenuto(sistema, (), tabella)
        if tabella:
            sistema_inviato = f"{sistema_inviato}\n\n{testo_prompt('pseudonimi_sistema')}"
            log.info("Invio al modello esterno pseudonimizzato: %s", tabella.categorie())  # solo i conteggi
        _ULTIMO_MODELLO.set(self.esterno.modello)
        _per_il_registro(self.esterno, liv, esterno=True, pseudonimizzato=True)
        risposta = await self.esterno._chiama(sistema_inviato, inviati, formato=formato, redazione=redazione,
                                              assistente=assistente)  # fmt: skip
        ripristinata, sconosciuti = P.ripristina_risposta(risposta, tabella, json_atteso=formato is not None)
        if sconosciuti:
            log.warning("Risposta del modello esterno con %d segnaposto sconosciuti: %s", len(sconosciuti),
                        ", ".join(sconosciuti[:10]))  # fmt: skip
            avviso = P.avviso_sconosciuti(sconosciuti)
            P.annota_avviso(avviso)
            if formato is None:  # testo libero: la nota in fondo; il JSON con schema resta valido
                ripristinata = f"{ripristinata.rstrip()}\n\n{avviso}"
        return ripristinata


def _per_il_registro(client, liv: str, *, esterno: bool, pseudonimizzato: bool) -> None:
    """S2: modello scelto, destinazione, livello e pseudonimizzazione della richiesta in corso nel
    registro dell'IA (common/registro_ia.py); mai il contenuto."""
    from common import registro_ia

    if (chiamata := registro_ia.chiamata_in_corso()) is not None:
        chiamata.modello, chiamata.provider = client.modello, client.provider
        chiamata.destinazione = registro_ia.ESTERNO if esterno else registro_ia.INTERNO
        chiamata.livello, chiamata.pseudonimizzato = liv, pseudonimizzato


def _pseudonimizza_contenuto(contenuto, extra, tabella: P.Tabella):
    """Testo di un messaggio (stringa, o elenco di parti {"type": "text", "text": ...})."""
    if isinstance(contenuto, str):
        return P.pseudonimizza(contenuto, rilevamenti_extra=extra, tabella=tabella)[0]
    if isinstance(contenuto, list):
        return [{**p, "text": P.pseudonimizza(p["text"], rilevamenti_extra=extra, tabella=tabella)[0]}
                if isinstance(p, dict) and isinstance(p.get("text"), str) else p for p in contenuto]  # fmt: skip
    return contenuto
