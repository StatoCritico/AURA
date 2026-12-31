"""AURA – Programmazione → Finanziamenti (31/12/2026, progettazione/aura_finanziamenti.md): quadro delle fonti, contratti e fatture collegati,
avvisi, elenco per la rendicontazione, importazione dai finanziamenti antincendio.

Le tabelle si leggono e si scrivono con la griglia di Patrimonio (/api/v1/patrimonio/finanziamenti...). Qui i calcoli (common/finanziamenti), senza IA.
"""

from __future__ import annotations

from http import HTTPStatus

from flask import Blueprint, request
from pydantic import BaseModel, Field

from auth.gruppi import richiede_voce, verifica_voce
from common import gruppi as G
from common.dati_ente import scrittura
from common.finanziamenti import analisi as A
from common.finanziamenti import modelli as M
from deps import audit, db, db_dati, ente_id, richiede_ente_dati, utente
from routers.rapporti import n, rapporto
from web import ErroreApi, corpo

bp = Blueprint("finanziamenti", __name__, url_prefix="/api/v1/finanziamenti")
VOCE = M.SCHEDA
_ANTINCENDIO = "prevenzione_incendi.programma"


async def _dati(**altro) -> A.Dati:
    richiede_ente_dati()
    return await A.leggi(db(), db_dati(), ente_id(), **altro)


def _finanziamento(obbligatorio: bool = False) -> int | None:
    v = (request.args.get("finanziamento") or "").strip()
    if not v and not obbligatorio:
        return None
    if not v.isdigit():
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli il finanziamento")
    return int(v)


@bp.get("/quadro")
@richiede_voce(VOCE, "mostra")
async def quadro():
    """Una riga per finanziamento: assegnato, ripartito, impegnato, liquidato, pagato, residuo e prossima scadenza."""
    righe = A.quadro(await _dati())
    return await rapporto("finanziamenti", VOCE, [
        ("finanziamento", "Finanziamento", "testo"), ("fonte", "Fonte", "testo"), ("stato", "Stato", "testo"), ("assegnato", "Assegnato", "euro"),
        ("ripartito", "Ripartito", "euro"), ("impegnato", "Impegnato", "euro"), ("liquidato", "Liquidato", "euro"), ("pagato", "Pagato", "euro"),
        ("residuo", "Residuo da impegnare", "euro"), ("termine", "Prossimo termine", "testo"), ("scadenza", "Entro il", "data"), ("giorni_scadenza", "Giorni", "numero"),
        ("contratti", "Contratti", "numero"), ("avvisi", "Avvisi", "numero")], righe,
        f"{n(len(righe), 'finanziamento', 'finanziamenti')}. Impegnato dai contratti affidati, liquidato e pagato dalle fatture in AURA.")  # fmt: skip


@bp.get("/avvisi")
@richiede_voce(VOCE, "mostra")
async def avvisi():
    """Riparto oltre l'assegnato, termini vicini, fatture senza fonte, CUP diversi, contratti finanziati senza riparto."""
    dati = await _dati()
    righe = A.avvisi(dati, await A.senza_riparto(db_dati(), dati))
    return await rapporto("finanziamenti_avvisi", VOCE, [
        ("gravita", "Gravità", "testo"), ("controllo", "Avviso", "testo"), ("soggetto", "Riguarda", "testo"), ("dettaglio", "Che cosa risulta", "testo")], righe,
        f"{n(len(righe), 'avviso', 'avvisi')}, {sum(1 for r in righe if r['gravita'] == 'alta')} con gravità alta. Termini nei prossimi {A.GIORNI_AVVISO} giorni o già passati.")  # fmt: skip


@bp.get("/contratti")
@richiede_voce(VOCE, "mostra")
async def contratti():
    """I contratti di ogni finanziamento con quota, impegnato, liquidato e pagato; con `finanziamento` solo i suoi."""
    righe = A.contratti(await _dati(), _finanziamento())
    return await rapporto("finanziamenti_contratti", VOCE, [
        ("finanziamento", "Finanziamento", "testo"), ("contratto", "Contratto", "testo"), ("fase", "Fase", "testo"), ("costo", "Costo del contratto", "euro"),
        ("quota", "Quota", "euro"), ("impegnato", "Impegnato", "euro"), ("liquidato", "Liquidato", "euro"), ("pagato", "Pagato", "euro"),
        ("fatture", "Fatture", "numero"), ("note", "Note", "testo")], righe, f"{n(len(righe), 'quota', 'quote')} su contratti.")  # fmt: skip


@bp.get("/fatture")
@richiede_voce(VOCE, "mostra")
async def fatture():
    """Le fatture dei contratti finanziati con la loro fonte; `quali=senza_fonte` solo quelle da sistemare."""
    dati = await _dati()
    righe = A.fatture(dati, senza_fonte=request.args.get("quali") == "senza_fonte")
    senza = sum(1 for r in righe if r["finanziamento_id"] is None)
    return await rapporto("finanziamenti_fatture", VOCE, [
        ("contratto", "Contratto", "testo"), ("fornitore", "Fornitore", "testo"), ("numero", "Fattura", "testo"), ("data", "Data", "data"),
        ("imponibile", "Imponibile", "euro"), ("stato", "Stato", "testo"), ("fonte", "Fonte", "testo")], righe,
        f"{n(len(righe), 'fattura', 'fatture')}, {senza} senza fonte. Con un solo finanziamento la fonte è quella; con più finanziamenti va scelta.")  # fmt: skip


class FonteIn(BaseModel):
    finanziamento_id: int
    fatture: list[tuple[str, int]] = Field(min_length=1, max_length=500)  # (fattura, contratto)


@bp.post("/fatture/fonte")
@richiede_voce(VOCE, "usa")
async def assegna_fonte():
    """Sceglie il finanziamento delle fatture indicate: deve essere fra quelli ripartiti sul loro contratto."""
    c = corpo(FonteIn)
    dati, s, chi = await _dati(), db_dati(), utente().username
    note = {(r["fattura_id"], r["contratto_id"]): r for r in A.fatture(dati)}
    for k in c.fatture:
        if k not in note or c.finanziamento_id not in {p["id"] for p in note[k]["possibili"]}:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il finanziamento non è ripartito sul contratto della fattura {note[k]['numero'] if k in note else k[0]}")
    vecchie = {(x.fattura_id, x.contratto_id): x for x in (await s.scalars((await scrittura.seleziona(s, M.FonteFattura)))).all()}
    for fattura, contratto in dict.fromkeys(c.fatture):
        if (x := vecchie.get((fattura, contratto))) is not None:
            x.finanziamento_id = c.finanziamento_id
            scrittura.segna_modifica(x, chi)
        else:
            await scrittura.inserisci(s, M.FonteFattura, chi, {"fattura_id": fattura, "contratto_id": contratto, "finanziamento_id": c.finanziamento_id})
    await s.commit()
    return {"fatture": len(set(c.fatture))}


@bp.get("/rendicontazione")
@richiede_voce(VOCE, "mostra")
async def rendicontazione():
    """Atti, SAL, certificati, fatture e pagamenti di un `finanziamento`, con ciò che manca."""
    fid = _finanziamento(obbligatorio=True)
    dati = await _dati(finanziamento_id=fid, pagamenti=True)
    if fid not in dati.finanziamenti:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Finanziamento non trovato")
    righe = A.rendicontazione(dati, fid)
    manca = sum(1 for r in righe if r["esito"] == A.MANCA)
    return await rapporto("rendicontazione", VOCE, [
        ("contratto", "Contratto", "testo"), ("documento", "Documento", "testo"), ("estremi", "Estremi", "testo"), ("data", "Data", "data"),
        ("importo", "Importo", "euro"), ("esito", "Esito", "testo"), ("nota", "Note", "testo")], righe,
        f"{dati.nome(fid)}: {n(len(righe), 'voce', 'voci')}, {manca} da completare. I mandati sono quelli scritti nelle fatture di AURA.", manca=manca)  # fmt: skip


@bp.get("/antincendio")
@richiede_voce(VOCE, "mostra")
async def antincendio():
    """I finanziamenti di Prev. incendi che si possono portare qui, con i contratti dei loro interventi."""
    await verifica_voce(_ANTINCENDIO, G.MOSTRA)
    richiede_ente_dati()
    righe = await A.dall_antincendio(db_dati())
    return await rapporto("finanziamenti_antincendio", VOCE, [
        ("nome", "Finanziamento", "testo"), ("codice", "Codice", "testo"), ("origine_fondi", "Fonte", "testo"), ("anno", "Anno", "numero"),
        ("importo", "Importo", "euro"), ("stato", "Stato", "testo"), ("contratti", "Contratti", "numero")], [{k: v for k, v in r.items() if k != "quote"} for r in righe],
        f"{n(len(righe), 'finanziamento', 'finanziamenti')} di Prev. incendi non ancora qui. Quelli di Prev. incendi non cambiano.")  # fmt: skip


class ImportaIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)


@bp.post("/antincendio")
@richiede_voce(VOCE, "usa")
async def importa_antincendio():
    """Crea i finanziamenti scelti da Prev. incendi con le quote dei contratti (somma degli interventi stimati, da controllare)."""
    c = corpo(ImportaIn)
    await verifica_voce(_ANTINCENDIO, G.MOSTRA)
    richiede_ente_dati()
    fatti = await A.importa_antincendio(db_dati(), set(c.ids), utente().username)
    if not fatti["finanziamenti"]:
        raise ErroreApi(HTTPStatus.CONFLICT, "Finanziamenti già importati: ricarica l'elenco")
    audit(db(), utente(), "finanziamenti", "antincendio", "IMPORTATI", fatti)
    await db_dati().commit()
    await db().commit()
    return fatti
