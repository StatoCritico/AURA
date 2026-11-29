"""Censimento MEF dell'ente nel database: salvataggio delle righe (tabella mef_immobili) e
popolamento di sedi e catasto (tabelle del patrimonio) con common/patrimonio/import_mef.py.
Usato dall'API (file caricato, pulsanti "Popola") e dal worker (scaricamento dal sito del MEF)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.archivi.modelli import MefImmobile
from common.patrimonio import import_mef

TABELLA_SEDI = "sedi"
TABELLA_UNITA = "catasto_unita"


async def salva_censimento(db: AsyncSession, ente_id: str, anno: int, righe: list[dict[str, Any]]) -> int:
    """Sostituisce le righe dell'ente per l'anno con quelle date (già filtrate per l'ente)."""
    await db.execute(delete(MefImmobile).where(MefImmobile.ente_id == ente_id, MefImmobile.anno == anno))
    for r in righe:
        db.add(MefImmobile.da_riga(ente_id, anno, r))
    await db.flush()
    return len(righe)


async def riepilogo(db: AsyncSession, ente_id: str) -> dict[str, Any]:
    """Anni importati con numero di righe, fabbricati, terreni e data dell'ultima importazione."""
    q = (select(MefImmobile.anno, MefImmobile.natura, func.count(), func.max(MefImmobile.importato_il),
                func.max(MefImmobile.amministrazione))
         .where(MefImmobile.ente_id == ente_id)
         .group_by(MefImmobile.anno, MefImmobile.natura))
    anni: dict[int, dict[str, Any]] = {}
    for anno, natura, n, quando, amministrazione in (await db.execute(q)).all():
        a = anni.setdefault(anno, {"anno": anno, "righe": 0, "fabbricati": 0, "terreni": 0, "importato_il": None,
                                   "amministrazione": amministrazione})
        a["righe"] += n
        if (natura or "").upper() == "FABBRICATO":
            a["fabbricati"] += n
        elif (natura or "").upper() == "TERRENO":
            a["terreni"] += n
        if quando and (a["importato_il"] is None or quando > a["importato_il"]):
            a["importato_il"] = quando
    return {"anni": sorted(anni.values(), key=lambda a: -a["anno"])}


async def righe_censimento(db: AsyncSession, ente_id: str, anno: int) -> list[dict[str, Any]]:
    q = select(MefImmobile).where(MefImmobile.ente_id == ente_id, MefImmobile.anno == anno).order_by(MefImmobile.id)
    return [m.come_riga() for m in (await db.scalars(q)).all()]


async def ultimo_anno(db: AsyncSession, ente_id: str) -> int | None:
    return await db.scalar(select(func.max(MefImmobile.anno)).where(MefImmobile.ente_id == ente_id))


async def popola_sedi(db: AsyncSession, ente_id: str, anno: int) -> dict[str, Any]:
    righe = await righe_censimento(db, ente_id, anno)
    sedi = import_mef.sedi_da_mef(righe, anno)
    conn = await db.connection()
    collegamenti = {}
    colonne = await import_mef.colonne_tabella(conn, TABELLA_SEDI)
    if colonne is not None and any(c["name"] == "comune_id" for c in colonne):
        collegamenti["comune_id"] = ("comune", await _comuni(conn, ente_id, sedi))
    esito = await import_mef.scrivi_adattando(conn, TABELLA_SEDI, sedi, import_mef.COLONNE_SEDI, ente_id,
                                              collegamenti=collegamenti)
    return esito.come_dict() | {"proposte": len(sedi), "anno": anno}


async def _comuni(conn, ente_id: str, sedi: list[dict[str, Any]]) -> dict[str, Any]:
    """{NOME COMUNE: id} della tabella comuni dell'ente (Patrimonio), creando i comuni del
    censimento che mancano (nome, codice catastale, provincia)."""
    from sqlalchemy import text

    colonne = await import_mef.colonne_tabella(conn, "comuni")
    if colonne is None or not {"id", "nome"} <= {c["name"] for c in colonne}:
        return {}
    nomi = {c["name"] for c in colonne}
    con_ente = "ente_id" in nomi
    sql = "SELECT id, nome FROM comuni" + (" WHERE ente_id = :e" if con_ente else "")
    ids = {import_mef._norma(n): i for i, n in (await conn.execute(text(sql), {"e": ente_id})).all()}
    nuovi: dict[str, dict[str, Any]] = {}
    for s in sedi:
        k = import_mef._norma(s.get("comune"))
        if k and k not in ids and k not in nuovi:
            nuovi[k] = {"nome": str(s["comune"]).strip().title(), "codice_catastale": s.get("comune_catastale") or None,
                        "provincia": (str(s.get("provincia") or "")[:2] or None)}
    for k, v in nuovi.items():
        campi = {c: v[c] for c in ("nome", "codice_catastale", "provincia") if c in nomi}
        if con_ente:
            campi["ente_id"] = ente_id
        await conn.execute(text(f"INSERT INTO comuni ({', '.join(campi)}) VALUES ({', '.join(':' + c for c in campi)})"),
                           campi)
    if nuovi:
        ids = {import_mef._norma(n): i for i, n in (await conn.execute(text(sql), {"e": ente_id})).all()}
    return ids


async def popola_catasto(db: AsyncSession, ente_id: str, anno: int) -> dict[str, Any]:
    righe = await righe_censimento(db, ente_id, anno)
    unita = import_mef.unita_da_mef(righe, anno)
    conn = await db.connection()
    collegamenti = {}
    colonne_sedi = await import_mef.colonne_tabella(conn, TABELLA_SEDI)
    if colonne_sedi is not None:
        mappa = import_mef.mappa_colonne([c["name"] for c in colonne_sedi], import_mef.COLONNE_SEDI)
        if "codice_mef" in mappa:
            collegamenti["sede_id"] = await import_mef.mappa_codici(conn, TABELLA_SEDI, mappa["codice_mef"], ente_id)
    esito = await import_mef.scrivi_adattando(conn, TABELLA_UNITA, unita, import_mef.COLONNE_UNITA, ente_id,
                                              collegamenti=collegamenti)
    risultato = esito.come_dict() | {"proposte": len(unita), "anno": anno}
    if esito.esiste and "sede_id" in collegamenti and not collegamenti["sede_id"]:
        risultato["avvisi"].append("Nessuna sede dal censimento: popolare prima le sedi per collegare le unità")
    return risultato


async def stato_tabelle(db: AsyncSession) -> dict[str, Any]:
    """Per la pagina: tabelle del patrimonio presenti e colonne riconosciute/mancanti."""
    conn = await db.connection()
    stato = {}
    for tabella, attese in ((TABELLA_SEDI, import_mef.COLONNE_SEDI), (TABELLA_UNITA, import_mef.COLONNE_UNITA)):
        colonne = await import_mef.colonne_tabella(conn, tabella)
        if colonne is None:
            stato[tabella] = {"esiste": False, "colonne_usate": {}, "colonne_mancanti": list(attese)}
        else:
            mappa = import_mef.mappa_colonne([c["name"] for c in colonne], attese)
            stato[tabella] = {"esiste": True, "colonne_usate": mappa,
                              "colonne_mancanti": [k for k in attese if k not in mappa]}
        stato[tabella]["attese"] = import_mef.descrizione_colonne(attese)
    return stato
