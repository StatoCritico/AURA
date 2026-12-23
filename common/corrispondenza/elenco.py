"""Lettura della corrispondenza con i permessi sui contratti (gli stessi della ricerca nei documenti: Admin e Amministrativi
tutti i contratti, RUP e assistente al RUP i propri, gli altri nessuno) e collegamento delle risposte."""

from __future__ import annotations

import asyncio
import csv
import io
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common import atti_aura as aa
from common.corrispondenza import modelli as M
from common.ricerca_documenti import PROPRI, TUTTI, Permessi

C, D, P = M.Corrispondenza, M.CorrispondenzaDocumento, M.ProtocolloRegistrazione
VERSI = {"E": "Ingresso", "U": "Uscita", "I": "Interna"}
MASSIMO = 3000


def visibili(p: Permessi) -> list:
    base = [C.ente_id == p.ente_id]
    if p.modalita != TUTTI:
        base.append(C.contratto_id.in_(sorted(p.contratti) or ["-"]))
    return base


def _testo_data(c: M.Corrispondenza) -> str | None:
    if c.data is None:
        return None
    return {"giorno": c.data.strftime("%d/%m/%Y"), "mese": c.data.strftime("%m/%Y"), "anno": str(c.data.year)}.get(c.precisione)


def riga_out(c: M.Corrispondenza, documenti: list[M.CorrispondenzaDocumento], reg: M.ProtocolloRegistrazione | None) -> dict[str, Any]:
    return {
        "id": c.id, "contratto_id": c.contratto_id, "verso": c.verso, "data": c.data.isoformat() if c.data else None,
        "data_testo": _testo_data(c), "fonte_data": c.fonte_data, "numero": c.numero, "anno": c.anno,
        "protocollo": f"{c.numero}/{c.anno}" if c.numero and c.anno else str(c.numero) if c.numero else None,
        "oggetto": c.oggetto, "corrispondente": c.corrispondente, "email": c.email, "da_verificare": c.da_verificare,
        "esito_protocollo": c.esito_protocollo, "riservato": bool(reg and reg.riservato), "collegata": c.collegata, "esclusa": c.esclusa,
        "corretta": sorted(c.manuale or {}), "nota": c.nota, "citati": c.citati or [],
        "documenti": [{"id": d.documento_id, "nome": d.nome, "fase": d.fase, "formato": d.formato} for d in documenti],
        "allegati_protocollo": [] if reg is None or reg.riservato else reg.allegati or [], "in_risposta_a": None, "risposte": [],
    }  # fmt: skip


def collega_risposte(righe: list[dict[str, Any]]) -> None:
    """«In risposta a»: la riga dello stesso contratto con il protocollo citato, non successiva."""
    per_numero: dict[tuple[str, int], list[dict]] = {}
    for r in righe:
        if r["numero"]:
            per_numero.setdefault((r["contratto_id"], r["numero"]), []).append(r)
    for r in righe:
        for x in r["citati"]:
            candidati = [y for y in per_numero.get((r["contratto_id"], x["numero"]), [])
                         if y is not r and (not x.get("anno") or not y["anno"] or x["anno"] == y["anno"])
                         and (not y["data"] or not r["data"] or y["data"] <= r["data"])]  # fmt: skip
            if len(candidati) == 1:
                r["in_risposta_a"] = candidati[0]["id"]
                candidati[0]["risposte"].append(r["id"])
                break


async def elenco(db: AsyncSession, p: Permessi, *, contratto_id: str | None = None, verso: str | None = None, dal: date | None = None,
                 al: date | None = None, testo: str | None = None, da_verificare: bool = False, escluse: bool = False,
                 massimo: int = MASSIMO) -> dict[str, Any]:  # fmt: skip
    if p.modalita == PROPRI:
        return {"righe": [], "conteggi": {"E": 0, "U": 0, "I": 0, "": 0}, "da_verificare": 0, "limitato": False, "senza_contratti": True}
    q = select(C).where(*visibili(p), C.esclusa.is_(escluse))
    if contratto_id:
        q = q.where(C.contratto_id == contratto_id)
    righe_db = (await db.scalars(q.order_by(C.data.is_(None), C.data, C.numero.is_(None), C.anno, C.numero, C.id))).all() if contratto_id else None
    if righe_db is None:  # tutti i contratti: i filtri li fa il database, le più recenti prima
        if dal:
            q = q.where(C.data >= dal)
        if al:
            q = q.where(C.data <= al)
        if verso:
            q = q.where(C.verso.is_(None) if verso == "?" else C.verso == verso)
        if da_verificare:
            q = q.where(C.da_verificare.is_(True))
        for parola in (testo or "").split()[:8]:
            q = q.where(_contiene(parola))
        righe_db = (await db.scalars(q.order_by(C.data.is_(None), C.data.desc(), C.id.desc()).limit(massimo + 1))).all()
    limitato = len(righe_db) > massimo
    righe_db = righe_db[:massimo]
    righe = await _complete(db, p.ente_id, righe_db)
    collega_risposte(righe)
    if contratto_id:  # i collegamenti si calcolano su tutto il contratto, poi si filtra
        parole = [x.casefold() for x in (testo or "").split()]
        righe = [r for r in righe if (not dal or (r["data"] or "") >= dal.isoformat()) and (not al or (r["data"] and r["data"] <= al.isoformat()))
                 and (not verso or r["verso"] == (None if verso == "?" else verso)) and (not da_verificare or r["da_verificare"])
                 and all(x in _testo_riga(r) for x in parole)]  # fmt: skip
    conteggi = {"E": 0, "U": 0, "I": 0, "": 0}
    for r in righe:
        conteggi[r["verso"] or ""] += 1
    return {"righe": righe, "conteggi": conteggi, "da_verificare": sum(r["da_verificare"] for r in righe), "limitato": limitato,
            "senza_contratti": False}  # fmt: skip


def _testo_riga(r: dict[str, Any]) -> str:
    return " ".join(str(x) for x in (r["oggetto"], r["corrispondente"], r["protocollo"], *(d["nome"] for d in r["documenti"])) if x).casefold()


def _contiene(parola: str):
    condizioni = [C.oggetto.icontains(parola, autoescape=True), C.corrispondente.icontains(parola, autoescape=True),
                  C.id.in_(select(D.corrispondenza_id).where(D.corrispondenza_id.is_not(None), D.nome.icontains(parola, autoescape=True)))]  # fmt: skip
    numero = parola.split("/")[0].lstrip("0")
    if numero.isdigit() and len(numero) < 10:
        condizioni.append(C.numero == int(numero))
    return or_(*condizioni)


async def _complete(db: AsyncSession, ente_id: str, righe: list[M.Corrispondenza]) -> list[dict[str, Any]]:
    documenti: dict[int, list] = {}
    registrazioni: dict[int, M.ProtocolloRegistrazione] = {}
    ids = [c.id for c in righe]
    reg = [c.registrazione_id for c in righe if c.registrazione_id]
    for i in range(0, len(ids), 500):
        for d in (await db.scalars(select(D).where(D.corrispondenza_id.in_(ids[i:i + 500])).order_by(D.percorso))).all():
            documenti.setdefault(d.corrispondenza_id, []).append(d)
    for i in range(0, len(reg), 500):
        registrazioni |= {x.id: x for x in (await db.scalars(select(P).where(P.ente_id == ente_id, P.id.in_(reg[i:i + 500])))).all()}
    return [riga_out(c, _primo_da_aprire(documenti.get(c.id, [])), registrazioni.get(c.registrazione_id)) for c in righe]


def _primo_da_aprire(documenti: list[M.CorrispondenzaDocumento]) -> list[M.CorrispondenzaDocumento]:
    """Prima il PDF (si apre nel browser), poi l'e-mail, poi gli altri."""
    def peso(d: M.CorrispondenzaDocumento) -> int:
        n = d.nome.lower()
        return 0 if n.endswith(".pdf") else 1 if n.endswith((".pdf.p7m", ".eml", ".msg")) else 2

    return sorted(documenti, key=lambda d: (peso(d), d.percorso))


async def riga(db: AsyncSession, p: Permessi, id_: int) -> M.Corrispondenza | None:
    return None if p.modalita == PROPRI else await db.scalar(select(C).where(*visibili(p), C.id == id_))


async def riga_completa(db: AsyncSession, p: Permessi, id_: int) -> dict[str, Any] | None:
    c = await riga(db, p, id_)
    return (await _complete(db, p.ente_id, [c]))[0] if c is not None else None


async def file_documento(db: AsyncSession, p: Permessi, documento_id: str) -> tuple[M.CorrispondenzaDocumento, Path] | None:
    """Il file di un documento di corrispondenza visibile, se è ancora nella cartella CONTRATTI."""
    if p.modalita == PROPRI:
        return None
    d = await db.scalar(select(D).join(C, C.id == D.corrispondenza_id).where(*visibili(p), D.documento_id == documento_id))
    if d is None:
        return None
    radice = await aa.percorso(db, aa.CHIAVE_CONTRATTI, p.ente_id) or aa.radice_contratti()
    if radice is None:
        return None
    try:
        relativo = aa.sottocartella_sicura(d.percorso)
    except aa.CartellaNonValida:
        return None
    pieno = radice / relativo
    esiste = await asyncio.to_thread(lambda: pieno.is_file() and not pieno.is_symlink() and aa.dentro(pieno, [radice]))
    return (d, pieno) if esiste else None


async def contratti_con_corrispondenza(db: AsyncSession, p: Permessi) -> dict[str, int]:
    if p.modalita == PROPRI:
        return {}
    righe = await db.execute(select(C.contratto_id, func.count(C.id)).where(*visibili(p), C.esclusa.is_(False)).group_by(C.contratto_id))
    return {str(c): int(n) for c, n in righe.all()}


async def da_collegare(db: AsyncSession, ente_id: str, contratto_id: str, operatore_id: int | None) -> list[M.ProtocolloRegistrazione]:
    """Registrazioni con l'operatore del contratto che non sono in nessun contratto."""
    if operatore_id is None:
        return []
    usate = select(C.registrazione_id).where(C.ente_id == ente_id, C.registrazione_id.is_not(None))
    nel_contratto = {(a, n) for a, n in (await db.execute(select(C.anno, C.numero).where(
        C.ente_id == ente_id, C.contratto_id == contratto_id, C.numero.is_not(None)))).all()}  # fmt: skip
    trovate = (await db.scalars(select(P).where(P.ente_id == ente_id, P.operatore_id == operatore_id, P.riservato.is_(False), P.id.not_in(usate))
                                .order_by(P.data.desc(), P.id.desc()).limit(1000))).all()  # fmt: skip
    return [r for r in trovate if (r.anno, r.numero) not in nel_contratto]


def registrazione_out(r: M.ProtocolloRegistrazione) -> dict[str, Any]:
    return {"id": r.id, "anno": r.anno, "numero": r.numero, "protocollo": f"{r.numero}/{r.anno}", "data": r.data.date().isoformat() if r.data else None,
            "verso": r.verso, "oggetto": r.oggetto, "corrispondenti": r.corrispondenti or [], "classifica": r.classifica,
            "riservato": r.riservato, "allegati": r.allegati or []}  # fmt: skip


def csv_elenco(righe: list[dict[str, Any]], etichette: dict[str, str]) -> str:
    """Per Excel italiano: punto e virgola, BOM; le celle che iniziano come una formula restano testo."""
    def cella(v: Any) -> str:
        s = "" if v is None else str(v)
        return "'" + s if s[:1] in ("=", "+", "-", "@", "\t") else s

    per_id = {r["id"]: r for r in righe}
    f = io.StringIO()
    w = csv.writer(f, delimiter=";", lineterminator="\r\n")
    w.writerow(["Contratto", "Data", "Verso", "Protocollo", "Mittente o destinatario", "Oggetto", "In risposta a", "Documenti", "Da verificare", "Nota"])
    for r in righe:
        origine = per_id.get(r["in_risposta_a"])
        w.writerow([cella(x) for x in (
            etichette.get(r["contratto_id"], r["contratto_id"]), r["data_testo"], VERSI.get(r["verso"], "Da verificare"), r["protocollo"],
            r["corrispondente"], r["oggetto"], (origine["protocollo"] or origine["data_testo"]) if origine else None,
            ", ".join(d["nome"] for d in r["documenti"]), "sì" if r["da_verificare"] else None, r["nota"])])  # fmt: skip
    return "\ufeff" + f.getvalue()
