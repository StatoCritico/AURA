"""Strumenti della Chat AI (25/12/2026, progettazione/aura_chat_ai.md): tutti di sola lettura.

Li esegue routers/chat_ai.py con l'utente e l'ente della richiesta, quindi con i suoi permessi. Quelli sulle tabelle
stanno in common/chat_dati.py, quelli sui modelli BIM in strumenti_chat_bim.py, quelli sui computi in strumenti_chat_computo.py; quelli già pronti per il server MCP (sede, contratto, atti del contratto, articolo
vigente, termini) sono gli stessi oggetti di strumenti_mcp.py. Quelli nuovi NON si aggiungono al server MCP: una
chiave personale data a un programma esterno non deve aprire più dati di prima. Quelli sulle procedure guidate
(cercarle, leggerne i passi, proporne una) stanno in macro_assistente.py.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.exc import DBAPIError

import macro_assistente as MA
import strumenti_chat_bim as SB
import strumenti_chat_computo as SCO
import strumenti_mcp as S
from common import chat_dati as D
from common import gruppi as G
from common import ricerca_documenti as rd
from common.corrispondenza import elenco as corrispondenza
from common.mcp_server.protocollo import ErroreStrumento, Strumento
from common.models import Ruolo
from deps import audit, db, db_dati_ente, ente_id, utente

MAX_CORRISPONDENZA = 30
CARATTERI_DOCUMENTI = 8_000
DEL_SERVER_MCP = ("sede", "contratto", "atti_del_contratto", "articolo_vigente", "calcola_termine")


async def contesto() -> D.Contesto:
    """Sessioni e permessi dell'utente della richiesta."""
    u = utente()
    admin = Ruolo.ADMIN in (u.ruoli or [])
    _, voci = await G.voci_utente(db(), u)
    return D.Contesto(db(), db_dati_ente(), ente_id(), lambda v: admin or G.basta(voci.get(v), G.MOSTRA))


async def struttura_dati(a: dict[str, Any]) -> dict[str, Any]:
    return await _dati(D.struttura, a.get("tabella"))


async def interroga_dati(a: dict[str, Any]) -> dict[str, Any]:
    return await _dati(D.interroga, a)


async def _dati(funzione, argomento) -> dict[str, Any]:
    c = await contesto()
    try:
        return await funzione(c, argomento)
    except D.RichiestaNonValida as e:
        raise ErroreStrumento(str(e)) from e
    except DBAPIError as e:
        await c.db.rollback()
        if c.dbn is not None:
            await c.dbn.rollback()
        raise ErroreStrumento("Il database non ha eseguito la richiesta: prova con filtri più semplici") from e


async def _permessi() -> rd.Permessi:
    return await rd.permessi(db(), db_dati_ente(), utente(), ente_id())


async def corrispondenza_del_contratto(a: dict[str, Any]) -> dict[str, Any]:
    c = await S._contratto_per_codice(a.get("codice"))
    p = await _permessi()
    if not p.contratto_visibile(str(c.id)):
        raise ErroreStrumento(f"La corrispondenza del contratto {c.codice} non è visibile a questo utente")
    r = await corrispondenza.elenco(db(), p, contratto_id=str(c.id), testo=(a.get("testo") or "").strip() or None)
    righe = [{"data": x["data"], "verso": corrispondenza.VERSI.get(x["verso"], x["verso"]), "protocollo": x["protocollo"], "oggetto": x["oggetto"],
              "corrispondente": x["corrispondente"]} for x in sorted(r["righe"], key=lambda x: x["data"] or "", reverse=True) if not x["riservato"]]  # fmt: skip
    return {"contratto": c.codice, "righe_trovate": len(righe), "righe": righe[:MAX_CORRISPONDENZA],
            "avviso": f"Solo le {MAX_CORRISPONDENZA} più recenti" if len(righe) > MAX_CORRISPONDENZA else None}


async def cerca_nei_documenti(a: dict[str, Any]) -> dict[str, Any]:
    testo = (a.get("testo") or "").strip()
    if len(testo) < 3:
        raise ErroreStrumento("Indica le parole da cercare")
    contratto = await S._contratto_per_codice(a["contratto"]) if a.get("contratto") else None
    ambito = rd.Ambito.da_valori(contratto_id=contratto.id if contratto else None)
    try:
        e = await rd.estratti_per_assistente(db(), await _permessi(), ambito, testo, budget=CARATTERI_DOCUMENTI)
    except (rd.RicercaNonValida, rd.RicercaTroppoLunga) as x:
        raise ErroreStrumento(str(x)) from x
    audit(db(), utente(), "documenti", ambito.contratto_id or ambito.tipo, "CERCA_ASSISTENTE",
          {"ambito": ambito.out(), "documenti": len(e.documenti)})  # fmt: skip
    return {"documenti_trovati": len(e.documenti), "nota": e.nota(),
            "estratti": [{"documento": d["nome"], "pagina": s.get("pagina"), "testo": s["testo"]} for d in e.documenti.values() for s in d["sezioni"]]}


_CAMPO = {"type": "string", "maxLength": 120}
_INTERROGA = S._schema({
    "tabella": {"type": "string", "maxLength": 60, "description": "Nome della tabella, dall'elenco"},
    "filtri": {
        "type": "array", "maxItems": 10, "description": "Condizioni, tutte vere insieme",
        "items": {"type": "object", "properties": {
            "campo": {**_CAMPO, "description": "Campo, o riferimento seguito con il punto (sede.comune)"},
            "operatore": {"type": "string", "enum": list(D.OPERATORI)},
            "valore": {"type": "string", "maxLength": 200, "description": "Date AAAA-MM-GG, numeri con il punto, si/no; più alternative con |"},
        }, "required": ["campo", "operatore"]},
    },
    "testo": {"type": "string", "maxLength": 120, "description": "Parole da cercare in tutti i campi di testo"},
    "campi": {"type": "array", "maxItems": 15, "items": _CAMPO, "description": "Campi da leggere; vuoto = tutti"},
    "ordina_per": _CAMPO,
    "decrescente": {"type": "boolean"},
    "limite": {"type": "integer", "minimum": 1, "maximum": D.MAX_RIGHE, "description": f"Righe da leggere (predefinito {D.RIGHE})"},
    "funzione": {"type": "string", "enum": list(D.FUNZIONI), "description": "Calcolo su tutte le righe trovate, al posto dell'elenco"},
    "campo_calcolo": {**_CAMPO, "description": "Campo numerico per somma, media, minimo, massimo"},
    "raggruppa_per": {**_CAMPO, "description": "Un risultato per ogni valore del campo; per le date «data_fine:anno»"},
}, ("tabella",))  # fmt: skip

PROPRI: list[Strumento] = [
    Strumento("struttura_dati", "Campi di una tabella",
              "I campi di una tabella di AURA con tipo, significato e valori ammessi. Da usare prima di interroga_dati.",
              S._schema({"tabella": {"type": "string", "maxLength": 60}}, ("tabella",)), struttura_dati),
    Strumento("interroga_dati", "Interroga i dati",
              "Legge le righe di una tabella di AURA con filtri e ordine, oppure calcola conteggi, somme, medie, minimi e massimi, anche per gruppi. "
              "`righe_trovate` è sempre il totale vero.", _INTERROGA, interroga_dati),
    Strumento("corrispondenza_del_contratto", "Corrispondenza del contratto",
              "Lettere e PEC in ingresso e in uscita di un contratto: data, protocollo, oggetto, corrispondente.",
              S._schema({"codice": {"type": "string", "maxLength": 10}, "testo": {"type": "string", "maxLength": 100}}, ("codice",)),
              corrispondenza_del_contratto, voci=("procedimento.corrispondenza",)),
    Strumento("cerca_nei_documenti", "Cerca nel testo dei documenti",
              "Cerca parole nel testo dei documenti e degli atti dell'archivio visibili all'utente; restituisce gli estratti. Con `contratto` (codice) "
              "cerca solo nei suoi documenti.",
              S._schema({"testo": {"type": "string", "maxLength": 200}, "contratto": {"type": "string", "maxLength": 10}}, ("testo",)),
              cerca_nei_documenti),
]  # fmt: skip
STRUMENTI: list[Strumento] = [*PROPRI, *MA.STRUMENTI, *SB.STRUMENTI, *SCO.STRUMENTI, *(s for s in S.STRUMENTI if s.nome in DEL_SERVER_MCP)]
