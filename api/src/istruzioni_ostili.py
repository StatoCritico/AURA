"""Ganci del rilevatore delle istruzioni ostili (A7, common/riservatezza/istruzioni_ostili.py) per le
rotte dell'API: avviso per l'utente e riga nel registro attività (`audit`, entità `istruzioni_ostili`,
mai gli estratti). Usati dall'assistente (api/src/routers/assistente.py, poche righe delimitate):

- `documento(nome, contenuto, estensione)` al caricamento di un documento nella sessione: analizza il
  testo quando si ricava senza servizi esterni (txt, md, docx, odt, pdf) → `{"avviso": ...}` o `{}`;
- `passaggi(passaggi_del_rag)` a ogni domanda sui documenti: analizza i passaggi trovati dal RAG (anche
  per i formati non letti al caricamento) → avvisi, uno per documento;
- `blocchi(passaggi_dello_specialistico)` a ogni risposta dello specialistico: fonti ufficiali, documenti,
  RAG e pagine web (le pagine web sono la fonte più esposta) → avvisi, uno per passaggio;
- `con_avvisi(testo, avvisi)`: la risposta del modello con gli avvisi in fondo, visibili all'utente
  anche senza modifiche all'app.

Il testo non si blocca né si modifica: la difesa resta la regola nei prompt e i delimitatori (C5);
qui la segnalazione che il modello non fa (prova del 7/12).
"""

from __future__ import annotations

import asyncio
import logging

from common.riservatezza import istruzioni_ostili as I
from deps import audit, db, utente

log = logging.getLogger("atti_api.istruzioni_ostili")


async def _registra(fonte: str, esito: I.Esito, contesto: str) -> None:
    try:
        sessione = db()
        audit(sessione, utente(), "istruzioni_ostili", fonte[:255], "RILEVATE", {"contesto": contesto, **esito.per_registro()})
        await sessione.commit()
    except Exception:  # noqa: BLE001 - il registro non deve impedire la risposta
        log.exception("Registro delle istruzioni ostili non riuscito")


async def documento(nome: str, contenuto: bytes, estensione: str) -> dict:
    """{"avviso": testo, "istruzioni_ostili": vista} se il documento caricato contiene istruzioni per
    l'IA, altrimenti {}."""
    try:
        testo = await asyncio.to_thread(I.testo_documento, contenuto, estensione)
        esito = await asyncio.to_thread(I.analizza, testo) if testo else I.Esito()
    except Exception:  # noqa: BLE001 - l'analisi non deve impedire il caricamento
        log.exception("Analisi delle istruzioni ostili non riuscita")
        return {}
    if not esito.da_segnalare:
        return {}
    await _registra(nome, esito, "documento caricato nell'assistente")
    return {"avviso": I.avviso(esito, f"il documento «{nome}»"), "istruzioni_ostili": esito.vista()}


async def passaggi(elenco: list[dict]) -> list[str]:
    """Avvisi (uno per documento) per i passaggi del RAG che contengono istruzioni per l'IA."""
    per_documento: dict[str, list[str]] = {}
    for p in elenco or []:
        per_documento.setdefault(str(p.get("file_name") or "documento"), []).append(str(p.get("content") or ""))
    avvisi = []
    for nome, testi in per_documento.items():
        esito = I.analizza("\n\n".join(testi))
        if esito.da_segnalare:
            await _registra(nome, esito, "passaggi dell'assistente")
            avvisi.append(I.avviso(esito, f"il documento «{nome}»"))
    return avvisi


async def blocchi(elenco: list[str]) -> list[str]:
    """Avvisi per i passaggi dell'assistente specialistico (fonti ufficiali, documenti, RAG, pagine
    web: blocchi `<<< [N1] intestazione >>>` di common/specialistica/contesto.py), uno per passaggio."""
    avvisi = []
    for b in elenco or []:
        intestazione, _, corpo = (b or "").partition("\n")
        corpo = corpo.removesuffix("<<< fine >>>")  # il delimitatore di chiusura messo da AURA non è un indizio
        esito = I.analizza(corpo)
        if esito.da_segnalare:
            nome = intestazione.removeprefix("<<< ").removesuffix(" >>>").strip() or "passaggio"
            await _registra(nome, esito, "passaggi dell'assistente specialistico")
            avvisi.append(I.avviso(esito, f"il passaggio {nome}"))
    return avvisi


def con_avvisi(testo: str, avvisi: list[str]) -> str:
    return testo if not avvisi else testo + "\n\n---\n" + "\n\n".join(f"**{a}**" for a in avvisi)
