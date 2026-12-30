"""`POST /api/v1/macro/bozza` {richiesta, pagina?, sorgente?} → {sorgente, valida, errori, spiegazione, avvisi} (progettazione/aura_chat_ai.md).

Il modello interno scrive o corregge una macro (common/macro/bozza.py); parser e catalogo la controllano. Non si salva e non si esegue: la
bozza torna nell'editor. Solo modello interno, come la Chat AI: 503 con il motivo. Le altre rotte di /macro stanno in macro.py."""

from __future__ import annotations

import asyncio
from http import HTTPStatus

import istruzioni_ostili
import macro_catalogo
import strumenti_chat as SC
from auth.gruppi import verifica_voce
from deps import autenticato, db, risorse, utente
from flask import Blueprint, current_app
from macro_assistente import procedure
from pydantic import BaseModel, Field
from routers.chat_ai import _motivo
from web import ErroreApi, corpo

from common import gruppi as G
from common import registro_ia
from common.llm import LlmError
from common.macro import bozza
from common.macro.catalogo import Operazione
from common.macro.limiti import MAX_SORGENTE
from common.macro.ricerca import pagina_nota
from common.models import Ruolo

bp = Blueprint("macro_bozza", __name__, url_prefix="/api/v1/macro")
VOCE = "atti.macro"  # la riga «Macro» di Atti (30/12/2026): scrivere e salvare le macro proprie resta di strumenti.macro
MAX_PARTENZA = 30_000  # caratteri della macro da correggere: di più non sta nel contesto


class BozzaIn(BaseModel):
    richiesta: str = Field(min_length=1, max_length=4_000)
    pagina: str | None = Field(None, max_length=200)
    sorgente: str | None = Field(None, max_length=MAX_SORGENTE)


def _usabile(o: Operazione, voci: dict[str, str]) -> bool:
    """L'utente ha il permesso per l'operazione, per quanto si sa dal catalogo; decide comunque la rotta quando la macro gira."""
    richieste = [v.split(" ")[0].rsplit(":", 1) for v in o.voci if v.split(":")[0] in G.VOCI]
    return not richieste or any(G.basta(voci.get(r[0]), r[1] if len(r) > 1 and r[1] in (G.USA, G.MOSTRA) else G.MOSTRA) for r in richieste)


@bp.post("/bozza")
@autenticato(modulo=None)
async def scrivi():
    """Scrive o corregge una macro con il modello interno. Non la salva e non la esegue."""
    dati = corpo(BozzaIn)
    await verifica_voce(VOCE, G.USA)
    if len(dati.richiesta.strip()) < 5:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Descrivi che cosa deve fare la macro")
    sorgente = (dati.sorgente or "").strip()
    if len(sorgente) > MAX_PARTENZA:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La macro è troppo lunga per l'assistente: dividila in procedure più piccole")
    if motivo := _motivo():
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, motivo)
    llm = risorse().llm
    interno = getattr(llm, "interno", llm)
    c = await SC.contesto()
    _, voci = await G.voci_utente(db(), utente())
    admin = Ruolo.ADMIN in (utente().ruoli or [])
    materiale = bozza.Materiale(macro_catalogo.catalogo(current_app), lambda o: admin or _usabile(o, voci))
    visibili = [(v.procedura, v.sorgente) for v in (await procedure()).values()]

    async def chiedi(sistema: str, messaggi: list[dict[str, str]], secondi: float) -> str:
        await c.libera()  # nessuna transazione aperta mentre si aspetta il modello
        try:
            return await asyncio.wait_for(interno.conversa(messaggi, sistema), max(secondi, 1))
        except TimeoutError as e:
            raise LlmError("Il modello non ha risposto in tempo: prova con una richiesta più breve") from e

    try:
        esito = await bozza.scrivi_bozza(dati.richiesta.strip(), chiedi, materiale, visibili, sorgente=sorgente,
                                         pagina=pagina_nota(None, dati.pagina))  # fmt: skip
    except LlmError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    await registro_ia.segnala(passi=esito.giri, errori_bozza=len(esito.errori))
    avvisi = await istruzioni_ostili.passaggi([{"file_name": "macro di partenza", "content": sorgente}]) if sorgente else []
    await c.libera()
    return {"sorgente": esito.sorgente, "valida": esito.valida, "errori": esito.errori, "spiegazione": esito.spiegazione, "avvisi": avvisi}
