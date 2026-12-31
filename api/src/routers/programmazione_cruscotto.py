"""Cruscotto della direzione (31/12/2026, progettazione/aura_cruscotto.md): Programmazione → Cruscotto. Chi lo vede vede tutti i contratti, come in
Contratti e in Contabilità: in AURA la lettura dei contratti non è limitata per RUP (lo sono documenti e corrispondenza, che qui non ci sono)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from pydantic import BaseModel, ConfigDict, Field

from auth.gruppi import richiede_voce
from common import collegamenti
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.numeri import testo
from common.contratti.proposte import FINANZIAMENTI
from common.cruscotto import dati as D
from common.cruscotto import regole as R
from common.cruscotto.modelli import ImpostazioniCruscotto
from common.models import Ruolo
from common.scadenzario import vista as V
from common.scadenzario.esistenti import schede_contratto
from deps import audit, autenticato, db, ente_id, richiede_ente_dati, risorse, utente
from web import ErroreApi, allegato_foglio, corpo

bp = Blueprint("cruscotto", __name__, url_prefix="/api/v1/cruscotto")
VOCE = "programmazione.cruscotto"
NOMI = {"rosso": "Rosso", "giallo": "Giallo", "verde": "Verde", "non_valutabile": "Non valutabile"}
FILTRI = ("ambito", "sede", "rup", "finanziamento", "categoria", "stato", "semaforo", "q")
NELLA_PAGINA = 18  # contratti nella pagina per la riunione: di più, in una pagina sola, non si leggerebbero
LARGHEZZE = [13, 40, 22, 18, 80]


async def _soglie() -> dict[str, int]:
    i = await db().get(ImpostazioniCruscotto, ente_id())
    return R.soglie(i.soglie if i else None)


async def _righe() -> tuple[list[dict[str, Any]], list[dict[str, Any]], D.Lettura]:
    """(tutti i contratti con i semafori, quelli del filtro, la lettura)."""
    richiede_ente_dati()
    a = request.args
    area, _, livello = (a.get("semaforo") or "").rpartition(":")
    if livello and livello not in R.LIVELLI or area and area not in R.AREE:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Semaforo non valido")
    lettura = await D.in_memoria(risorse().sessionmaker, ente_id(), chiusi=a.get("chiusi") == "1", aggiorna=a.get("aggiorna") == "1")
    tutte = D.con_semafori(lettura.contratti, await _soglie())
    return tutte, D.filtra(tutte, {k: v for k in FILTRI if (v := a.get(k))}), lettura


def _json(v: Any) -> Any:
    if isinstance(v, Decimal):
        return testo(v)
    if isinstance(v, dict):
        return {k: _json(x) for k, x in v.items()}
    return [_json(x) for x in v] if isinstance(v, list) else v


@bp.get("")
@richiede_voce(VOCE, "mostra")
async def cruscotto():
    """Indicatori e contratti con i semafori di tempi, costi e documenti. Filtri: ambito, sede, rup, finanziamento, categoria, stato, semaforo (`rosso`
    o `tempi:rosso`), q; `chiusi`=1 comprende quelli chiusi; `pagina` (50 contratti); `aggiorna`=1 rilegge subito. I peggiori per primi."""
    tutte, righe, lettura = await _righe()
    try:
        pagina = max(int(request.args.get("pagina", 1)), 1)
    except ValueError as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Pagina non valida") from e
    chi = await V.chi(db(), utente())
    riepilogo, scheda = chi.vede("procedimento.riepilogo"), chi.vede("contratti.contratti")

    def percorso(r: dict[str, Any]) -> str | None:
        """Il riepilogo economico per i lavori, altrimenti la scheda del contratto; None se l'utente non vede nessuna delle due pagine."""
        if r["lavori"] and riepilogo:
            return collegamenti.percorso("procedimento", "Riepilogo", id=r["id"])
        return collegamenti.percorso("contratti", *schede_contratto(r["famiglia"]), id=r["id"]) if scheda else None

    ordinate = _peggiori_prima(righe)
    campi = ("id", "codice", "titolo", "operatore", "stato", "categoria_nome", "rup", "fine", "ultimazione", "avanzamento", "semafori", "peggiore")
    return _json({
        "indicatori": D.indicatori(righe), "totale": len(righe), "pagina": pagina, "per_pagina": 50, "filtri": D.scelte(tutte),
        "contratti": [{**{k: r[k] for k in campi}, "sedi": [s["nome"] for s in r["sedi"]], "percorso": percorso(r)} for r in ordinate[(pagina - 1) * 50 : pagina * 50]],
        "non_letti": lettura.mancanti, "letta_il": lettura.letta_il.isoformat(), "soglie": await _soglie(), "amministratore": chi.admin,
    })  # fmt: skip


_ORDINE = {"rosso": 0, "giallo": 1, "non_valutabile": 2, "verde": 3}


def _peggiori_prima(righe: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(righe, key=lambda r: (_ORDINE[r["peggiore"]], -sum(s["livello"] == "rosso" for s in r["semafori"].values())))


@bp.get("/esporta")
@richiede_voce(VOCE, "usa")
async def esporta():
    """La tabella con gli stessi filtri: `formato` xlsx, ods o csv."""
    _, righe, _ = await _righe()
    titoli = ["Contratto", "Titolo", "Operatore", "RUP", "Categoria", "Fase", "Sedi", "Finanziamento", "Fine prevista", "Ultimazione", "Importo aggiornato €", "Modifiche €",
              "Contabilizzato €", "Fatturato €", "Pagato €", "Tempi", "Tempi: motivo", "Costi", "Costi: motivo", "Documenti", "Documenti: motivo"]  # fmt: skip
    dati = [[r["codice"], r["titolo"], r["operatore"], r["rup"], r["categoria_nome"], r["stato"], "; ".join(s["nome"] for s in r["sedi"]),
             ", ".join(FINANZIAMENTI.get(f, f) for f in r["finanziamenti"]), r["fine"], r["ultimazione"],
             *(None if (v := r["avanzamento"][k]) is None else float(v) for k in ("aggiornato", "varianti", "contabilizzato", "fatturato", "pagato")),
             *(x for a in R.AREE for x in (NOMI[r["semafori"][a]["livello"]], r["semafori"][a]["motivo"]))] for r in righe]  # fmt: skip
    return allegato_foglio(titoli, dati, "cruscotto_contratti", foglio="Contratti")


@bp.get("/riunione")
@richiede_voce(VOCE, "usa")
async def riunione():
    """Una pagina per la riunione (`formato` pdf, predefinito, xlsx o ods): indicatori, semafori e i contratti da guardare per primi."""
    from routers.contabilita_comune import intestazione, rispondi

    tutte, righe, lettura = await _righe()
    i, nomi = D.indicatori(righe), D.scelte(tutte)
    scelti = [next((x["nome"] for x in nomi.get(k, []) if x["valore"] == v), v) for k in FILTRI if (v := request.args.get(k))]
    da_guardare = [r for r in _peggiori_prima(righe) if r["peggiore"] in ("rosso", "giallo")]
    semafori = Tabella([("Semaforo", "testo"), *((NOMI[x], "intero") for x in R.LIVELLI)],
                       [[a.capitalize(), *(i["semafori"][a][x] for x in R.LIVELLI)] for a in R.AREE], titolo="Semafori", larghezze=LARGHEZZE)  # fmt: skip
    elenco = Tabella([("Contratto", "testo"), ("Titolo", "testo"), ("RUP", "testo"), ("Importo €", "importo"), ("Che cosa guardare", "testo")],
                     [[r["codice"], (r["titolo"] or "")[:70], r["rup"], r["avanzamento"]["aggiornato"],
                       " · ".join(f"{a.capitalize()}: {s['motivo']}" for a, s in r["semafori"].items() if s["livello"] == r["peggiore"])[:170]] for r in da_guardare[:NELLA_PAGINA]],
                     titolo="Da guardare per primi", larghezze=LARGHEZZE)  # fmt: skip
    note = ["Importi IVA esclusa. Un contratto senza dati è «non valutabile», mai verde. Gli accordi quadro non sono sommati: ci sono i loro applicativi."]
    if len(da_guardare) > NELLA_PAGINA:
        note.insert(0, f"Altri {len(da_guardare) - NELLA_PAGINA} contratti in rosso o in giallo nel cruscotto.")
    if lettura.mancanti:
        note.insert(0, f"Non letti: {', '.join(lettura.mancanti)}.")
    return await rispondi(Documento(
        titolo="Cruscotto dei contratti", intestazione=intestazione(), orizzontale=True, una_pagina=True, foglio="Cruscotto", note=note,
        dati=[("Situazione al", date.today()), ("Contratti", f"{i['contratti']}" + (f" ({', '.join(scelti)})" if scelti else "")), ("Importo totale €", i["importo"]),
              ("Contabilizzato €", i["contabilizzato"]), ("Pagato €", i["pagato"]), ("In ritardo", str(i["in_ritardo"]))],
        tabelle=[semafori, elenco] if da_guardare else [semafori]), "cruscotto_contratti")  # fmt: skip


# --------------------------------------------------------------------------- soglie


def _vista_soglie(valori: dict[str, int]) -> dict[str, Any]:
    return {"soglie": [{"codice": k, "nome": n, "nota": nota, "valore": valori[k], "predefinito": p, "minimo": a, "massimo": b} for k, (p, a, b, n, nota) in R.SOGLIE.items()]}


class SoglieIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    giorni_preavviso: int = Field(ge=1, le=730)
    modifiche_giallo: int = Field(ge=1, le=100)
    modifiche_rosso: int = Field(ge=1, le=200)


@bp.get("/soglie")
@richiede_voce(VOCE, "mostra")
async def leggi_soglie():
    """Le soglie dei semafori con il loro perché."""
    return _vista_soglie(await _soglie())


@bp.put("/soglie")
@autenticato(Ruolo.ADMIN, modulo=None)
async def salva_soglie():
    """Cambia le soglie dei semafori: solo l'amministratore."""
    dati = corpo(SoglieIn)
    if dati.modifiche_rosso <= dati.modifiche_giallo:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La soglia del rosso deve essere più alta di quella del giallo")
    i = await db().get(ImpostazioniCruscotto, ente_id())
    if i is None:
        i = ImpostazioniCruscotto(ente_id=ente_id())
        db().add(i)
    i.soglie, i.aggiornato_da = dati.model_dump(), utente().username[:100]
    audit(db(), utente(), "cruscotto", ente_id(), "SOGLIE", i.soglie)
    await db().commit()
    return _vista_soglie(await _soglie())
