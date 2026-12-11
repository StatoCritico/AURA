"""A2 - aggancio della ricerca nei documenti all'assistente (routers/assistente.py, poche righe).

Con `ambito_ricerca` nel POST /api/v1/assistente/messaggi ({"contratto_id": …[, "fase": …]},
{"documento_id": …}, "miei_atti" o "tutti") i migliori estratti dell'archivio dei documenti visibili
all'utente (common/ricerca_documenti.py: prima i permessi) si aggiungono ai passaggi del RAG, tra i
delimitatori <<< >>> con il nome del documento e la pagina, seguiti dalla copertura della ricerca;
la risposta porta `copertura`, `ricerca` e `documenti_archivio` ({id: {nome, …, sezioni: [{pagina,
inizio, fine, testo}]}}: gli estratti dati al modello, per verificare le citazioni) e le fonti con
`origine: "archivio"`.

Riservatezza: il testo va al modello con le regole di sempre (common/riservatezza: instradamento
interno/esterno, controllo delle uscite, pseudonimi); in più i documenti dell'archivio sono
dichiarati almeno INTERNO (mai «pubblici»), RISERVATO se il rilevatore lo dice.
"""

from __future__ import annotations

import contextlib
import os
from http import HTTPStatus
from typing import Any, Literal

from common import ricerca_documenti as rd
from common.llm import testo_prompt
from deps import audit, db, db_nocobase_ente, ente_id, risorse, utente
from web import ErroreApi

AmbitoRicerca = dict[str, Any] | Literal["miei_atti", "tutti"] | None

NESSUN_PASSAGGIO = "(nessun passaggio pertinente trovato nei documenti selezionati né nell'archivio)"


def _ambito(valore: AmbitoRicerca) -> rd.Ambito:
    if valore == "miei_atti":
        return rd.Ambito("atti")
    if valore == "tutti":
        return rd.Ambito("tutti")
    if not isinstance(valore, dict) or not ({"contratto_id", "documento_id"} & set(valore)):
        raise rd.RicercaNonValida("ambito_ricerca: {\"contratto_id\": …}, {\"documento_id\": …}, \"miei_atti\" o \"tutti\"")
    return rd.Ambito.da_valori(None, valore.get("contratto_id"), valore.get("fase"), valore.get("documento_id"))


def _budget() -> int:
    try:
        propria = int(os.environ.get("RICERCA_DOCUMENTI_CARATTERI_ASSISTENTE") or 8000)
    except ValueError:
        propria = 8000
    return max(1000, min(propria, risorse().settings.assistente_caratteri_passaggi))


async def aggiungi_archivio(valore: AmbitoRicerca, domanda_ricerca: str, domanda: str, messaggi: list[dict],
                            blocchi_rag: str, fonti: list[dict]) -> rd.EstrattiArchivio | None:  # fmt: skip
    """Cerca nell'archivio e riscrive l'ultimo messaggio con i passaggi del RAG (se ci sono) e gli
    estratti; aggiunge le fonti. None senza `ambito_ricerca`."""
    if valore is None:
        return None
    try:
        ambito = _ambito(valore)
        p = await rd.permessi(db(), db_nocobase_ente(), utente(), ente_id())
        estratti = await rd.estratti_per_assistente(db(), p, ambito, domanda_ricerca, budget=_budget())
    except rd.RicercaNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    except rd.RicercaTroppoLunga as e:
        raise ErroreApi(HTTPStatus.SERVICE_UNAVAILABLE, str(e)) from e
    passaggi = "\n\n".join(x for x in (blocchi_rag, estratti.blocchi) if x) or NESSUN_PASSAGGIO
    messaggi[-1]["content"] = testo_prompt("assistente_documenti", passaggi=f"{passaggi}\n\n{estratti.nota()}",
                                           domanda=domanda)  # fmt: skip
    fonti.extend(estratti.fonti)
    audit(db(), utente(), "documenti", ambito.contratto_id or ambito.tipo, "CERCA_ASSISTENTE",
          {"ambito": ambito.out(), "documenti": len(estratti.documenti)})  # fmt: skip
    await db().commit()
    return estratti


def livello(estratti: rd.EstrattiArchivio | None, messaggi: list[dict]):
    """Contesto della chiamata al modello. Riservatezza: con estratti dell'archivio il testo è
    almeno INTERNO (RISERVATO se il rilevatore trova dati forti). Registro IA (S2): compito
    «assistente_ricerca» quando la domanda usa l'archivio."""
    if estratti is None:
        return contextlib.nullcontext()
    from common import registro_ia, riservatezza

    pila = contextlib.ExitStack()
    pila.enter_context(registro_ia.contesto_ia(compito="assistente_ricerca"))
    if estratti.documenti:
        rilevato = riservatezza.livello("\n".join(str(m.get("content") or "") for m in messaggi))
        dichiarato = riservatezza.RISERVATO if rilevato == riservatezza.RISERVATO else riservatezza.INTERNO
        pila.enter_context(riservatezza.usa_contesto(livello=dichiarato))  # come instradamento.con_livello
    return pila


def passaggi_per_controlli(estratti: rd.EstrattiArchivio | None) -> list[dict]:
    """Gli estratti nel formato dei passaggi del RAG (file_name, content), per il controllo delle
    istruzioni ostili (A7, istruzioni_ostili.passaggi)."""
    if not estratti:
        return []
    return [{"file_name": d["nome"], "content": s["testo"], "doc_id": doc_id}
            for doc_id, d in estratti.documenti.items() for s in d["sezioni"]]  # fmt: skip


def segnalazioni(estratti: rd.EstrattiArchivio | None) -> dict:
    """Per il registro IA (S2): solo il conteggio dei documenti trovati, mai testi né nomi."""
    return {} if estratti is None else {"documenti_trovati": len(estratti.documenti)}


def altre_fonti(estratti: rd.EstrattiArchivio | None) -> dict:
    """Le fonti per le citazioni verificate (A1: `citazioni_della_risposta(..., altre_fonti=...)`):
    {id: common.citazioni.Fonte} con il testo delle pagine da cui vengono gli estratti."""
    if not estratti or not estratti.testi:
        return {}
    from common.citazioni import Fonte

    fonti = {}
    for doc_id, t in estratti.testi.items():
        fonte = Fonte(doc_id, t["nome"], senza_parti=t["senza_parti"])
        fonte.aggiungi(t["sezioni"], completa=t["senza_parti"])
        fonti[doc_id] = fonte
    return fonti


async def completa(risposta: dict, estratti: rd.EstrattiArchivio | None, fonti: list[dict]) -> dict:
    """La risposta con copertura, ricerca e documenti dell'archivio (le citazioni le verifica già
    `messaggio()` con `altre_fonti`)."""
    if estratti is None:
        return risposta
    return risposta | {"fonti": fonti} | estratti.risposta()
