"""Vocabolario CPV e assistenza nella scelta del codice (20/12/2026, common/cpv/).

- `GET  /api/v1/cpv/albero?padre=&natura=`: figli di un codice (senza padre: le divisioni), ciascuno con
  livello, `proponibile` e il motivo se non lo è, numero di figli, coerenza con la natura;
- `GET  /api/v1/cpv/cerca?q=&natura=&limite=`: ricerca per parole o per codice (anche l'inizio);
- `GET  /api/v1/cpv/<codice>`: il codice con il percorso dalla divisione e le descrizioni in tutte le lingue;
- `POST /api/v1/cpv/suggerisci` {testo, natura, contesto?, limite?, usa_modello?}: 4-5 proposte di AURA
  (fase lessicale e, se configurato e `usa_modello`, riordino con il modello di AURA);
- amministrazione del vocabolario (Archivi → Aggiornamenti, «Usa» sulla scheda): `GET /stato`
  (versione, data, numero di codici, storico), `POST /aggiorna` (mette in coda il controllo
  della versione pubblicata nel repository di AURA: lo esegue il worker), `POST /importa` (file di TED XML, XLSX,
  XLS, CSV o ZIP: si applica subito).

Permessi: le consultazioni e le proposte chiedono «Mostra» su Contratti o su Archivi (il vocabolario
serve a chi imposta i contratti); l'aggiornamento e l'importazione «Usa» su Archivi → Aggiornamenti.
Il vocabolario è unico per tutti gli enti.
"""

from __future__ import annotations

from http import HTTPStatus
from typing import Literal

from flask import Blueprint
from pydantic import BaseModel, Field

from auth.gruppi import con_voce
from common import cpv
from common.cpv import aggiornamento as AG
from common.cpv import codici as C
from common.cpv import ricerca as R
from common.cpv.vocabolario import vocabolario
from deps import audit, autenticato, db, risorse, utente
from web import ErroreApi, corpo, file_caricato, parametri

bp = Blueprint("cpv", __name__, url_prefix="/api/v1/cpv")

_accesso = autenticato(modulo=None)
lettura = con_voce(_accesso, ("contratti", "archivi"), "mostra")
amministrazione_lettura = con_voce(_accesso, "archivi.aggiornamenti", "mostra")
amministrazione = con_voce(_accesso, "archivi.aggiornamenti", "usa")

Natura = Literal["lavori", "servizi", "servizi_intellettuali", "fornitura", "fornitura_posa"]


class AlberoIn(BaseModel):
    padre: str | None = Field(None, max_length=12)
    natura: Natura | None = None


class CercaIn(BaseModel):
    q: str = Field("", max_length=200)
    natura: Natura | None = None
    limite: int = Field(50, ge=1, le=200)


class SuggerisciIn(BaseModel):
    testo: str = Field("", max_length=20_000)
    contesto: str | None = Field(None, max_length=200_000)  # testo dei preventivi
    natura: Natura | None = None
    limite: int = Field(5, ge=1, le=10)
    usa_modello: bool = True


def _voce(voc, codice8: str, natura: str | None) -> dict:
    v = voc.voci[codice8]
    return {
        "codice": v.completo, "codice8": v.codice, "descrizione": v.descrizione, "livello": v.livello,
        "livello_nome": C.LIVELLI[v.livello], "natura": v.natura, "proponibile": v.proponibile,
        "non_proponibile": v.motivo_non_proponibile, "valido": v.valido,
        "figli": sum(1 for f in voc.figli.get(codice8, ()) if voc.voci[f].valido),
        "coerente": C.coerente(codice8, natura),
    }  # fmt: skip


@bp.get("/albero")
@lettura
async def albero():
    p = parametri(AlberoIn)
    voc = await vocabolario(db())
    padre = None
    if p.padre:
        v = voc.voce(p.padre)
        if v is None:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Codice CPV non trovato")
        padre = v.codice
    figli = [c for c in voc.figli.get(padre, []) if voc.voci[c].valido]
    return {
        "padre": voc.info(padre).come_dict() if padre else None,
        "figli": [_voce(voc, c, p.natura) for c in figli],
        "versione": voc.versione,
    }


@bp.get("/cerca")
@lettura
async def cerca():
    p = parametri(CercaIn)
    voc = await vocabolario(db())
    if len(p.q.strip()) < 2:
        return {"risultati": [], "versione": voc.versione}
    risultati = []
    for c in R.cerca(voc, p.q, p.natura, p.limite):
        d = _voce(voc, c, p.natura)
        d["percorso"] = [{"codice": k, "descrizione": x} for k, x in voc.percorso(c)]
        risultati.append(d)
    return {"risultati": risultati, "versione": voc.versione}


@bp.get("/stato")
@amministrazione_lettura
async def stato():
    return await AG.stato(db())


@bp.post("/suggerisci")
@lettura
async def suggerisci():
    dati = corpo(SuggerisciIn)
    if not (dati.testo or "").strip() and not (dati.contesto or "").strip():
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Testo mancante: indicare almeno l'oggetto")
    llm = risorse().llm if dati.usa_modello else None
    proposte = await cpv.suggerisci(dati.testo, dati.natura, dati.limite, db(), contesto=dati.contesto, llm=llm)
    return {
        "proposte": [p.come_dict() for p in proposte],
        "modello": any(p.fonte == "modello" for p in proposte),
        "avviso": "Verificare sempre che il codice sia coerente con l'oggetto del contratto, sia nella descrizione "
                  "sia nei livelli superiori dell'albero (comunicato ANAC del 9/5/2023).",
    }  # fmt: skip


@bp.post("/aggiorna")
@amministrazione
async def aggiorna():
    s = db()
    a = await AG.richiedi(s, "repository", utente().username)
    audit(s, utente(), "cpv", str(a.id), "AGGIORNA_ORA", {"fonte": "repository"})
    await s.commit()
    return {"aggiornamento": a.id, "stato": a.stato,
            "messaggio": "Controllo in coda: il worker legge entro qualche minuto la versione pubblicata nel "
                         "repository di AURA e la importa se è più nuova"}, HTTPStatus.ACCEPTED  # fmt: skip


@bp.post("/importa")
@amministrazione
async def importa():
    f = file_caricato("file")
    nome = (f.filename or "cpv").rsplit("/", 1)[-1].rsplit("\\", 1)[-1][:200]
    dati = f.read(AG.MAX_FILE + 1)
    try:
        fonte = AG.leggi_file(nome, dati)
    except (AG.ErroreFonte, ValueError, KeyError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"File non importabile: {e}") from e
    except Exception as e:  # noqa: BLE001 - file danneggiato (zip, xlsx...)
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"File non leggibile ({type(e).__name__})") from e
    s = db()
    a = await AG.richiedi(s, "file", utente().username, nome)
    audit(s, utente(), "cpv", str(a.id), "IMPORTA", {"file": nome, "codici": len(fonte.codici)})
    await s.commit()
    a = await AG.esegui(risorse().sessionmaker, a.id, fonte=fonte)
    if a.stato != "fatto":
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, a.messaggio or "Importazione non riuscita")
    return await AG.stato(s)


@bp.get("/<codice>")
@lettura
async def codice(codice: str):
    voc = await vocabolario(db())
    i = voc.info(codice)
    if i is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Codice CPV non trovato")
    d = i.come_dict(con_lingue=True)
    d["versione"] = voc.versione
    return d
