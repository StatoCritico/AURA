"""Procedimento → Esecuzione → Varianti (progettazione/aura_esecuzione_varianti_fascicolo.md). Tutto sotto /api/v1/esecuzione/varianti.

    GET    /<contratto_id>                          registro con verifiche, riepilogo, confronto con la Contabilità e termini
    POST   /<contratto_id>                          nuova modifica
    GET    /<contratto_id>/opzioni                  computi, quadri, nuovi prezzi, atti e file da collegare
    GET    /<contratto_id>/raffronto?prima=&dopo=   importi in più e in meno da due computi, prima di salvare
    GET    /<contratto_id>/modifiche/<id>           una modifica; PUT la cambia (con `versione`), DELETE la toglie
    POST   /<contratto_id>/modifiche/<id>/file      carica un file nella cartella della fase e lo collega
    GET    /<contratto_id>/modifiche/<id>/documento/<scheda|raffronto>?formato=xlsx|ods|pdf

Computi, quadro e nuovi prezzi restano in Contabilità: qui si leggono. I termini dei lavori li cambiano solo i verbali."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Any, Literal

import contabilita_lavori as L
from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update

from auth.gruppi import permesso, richiede_voce, verifica_voce
from common import atti_aura as aa
from common import gruppi as G
from common.contabilita import computo_bozza as B
from common.contabilita import documenti as D
from common.contabilita import prospetti as P
from common.contabilita import quadro as Q
from common.contabilita import quadro_dati as QD
from common.contabilita.modelli import BozzaComputo, FileXpwe, Prezzario, QuadroEconomico, VocePrezzario
from common.contabilita.numeri import d as numero
from common.contabilita.numeri import testo
from common.contabilita.xpwe import DocumentoXpwe
from common.dati_ente.modelli import Contratto
from common.esecuzione import termini as TE
from common.esecuzione import varianti as V
from common.esecuzione.varianti_modelli import Variante
from common.manutenzione import archivio as AM
from common.models import Bozza
from common.procedimento import regole as R
from common.procedimento.modelli import ProcedimentoVoce
from deps import audit, db, db_dati, ente_id, impostazioni, utente
from routers import procedimento as PR
from web import ErroreApi, allegato, corpo, file_caricato, nessun_contenuto

bp = Blueprint("esecuzione_varianti", __name__, url_prefix="/api/v1/esecuzione/varianti")
NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY
MAX_ATTI = 50


def _scheda(livello: str = G.MOSTRA):
    return richiede_voce("procedimento", livello, scheda=lambda _k: "esecuzione")


def _json(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _json(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_json(x) for x in v]
    return testo(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, date) else v


# --------------------------------------------------------------------------- letture


async def _righe(d: PR.Dati) -> list[Variante]:
    return list((await db().scalars(select(Variante).where(
        Variante.ente_id == ente_id(), Variante.contratto_id == d.c.id, Variante.eliminato_il.is_(None)).order_by(Variante.numero, Variante.created_at))).all())  # fmt: skip


async def _riga(d: PR.Dati, id_: str) -> Variante:
    x = await db().get(Variante, id_)
    if x is None or x.ente_id != ente_id() or x.contratto_id != d.c.id or x.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Modifica del contratto non trovata")
    return x


def _modifica(x: Variante) -> V.Modifica:
    return V.Modifica(x.id, x.numero, x.tipo, x.stato, x.in_piu, x.in_meno, x.data_approvazione, x.data_sottoscrizione, x.data_pubblicazione, x.data_anac,
                      x.data_anac_documenti, x.prevista_in_gara, x.errore_progetto, bool(x.atti), len(x.nuovi_prezzi or []))  # fmt: skip


class _Quadro:
    """Tutto ciò che serve a mostrare il registro di un contratto, letto una volta."""

    def __init__(self, d: PR.Dati, situazione: Q.Situazione, righe: list[Variante]):
        self.d, self.s, self.righe = d, situazione, righe
        self.modifiche = [_modifica(x) for x in righe]
        self.iniziale, _, self.contabilita = Q.varianti(situazione)
        a = d.affidamento
        soglia = R.soglia(a.natura, a.data) if a.natura else None
        # il valore che conta per la soglia è quello stimato all'avvio: contratto o base, con le opzioni
        valore = max((v for v in (a.importo, d["importo_base"]) if v is not None), default=None)
        self.contratto = V.Contratto(a.codice, a.natura, self.iniziale, None if soglia is None or valore is None else valore >= soglia, soglia)

    @property
    def fonte(self) -> str:
        vigente, base = self.s.vigente, self.s.di_affidamento
        if vigente and base and vigente is not base and vigente["fase"] != "iniziale":
            return f"quadro «{vigente['nome']}»"
        return "voci scritte a mano nel Riepilogo"

    def quadri(self, quadro_id: str | None) -> V.Quadri | None:
        q = next((q for q in self.s.quadri if q["id"] == quadro_id), None)
        if q is None:
            return None
        prima = next((p for p in reversed(self.s.quadri) if p["versione"] < q["versione"] and p["fase"] != "iniziale"), None)
        t, tp = Q.totali(q["voci"]), Q.totali(prima["voci"]) if prima else {}
        return V.Quadri(t["totale"] or None, t["contrattuale"], tp.get("totale") or None, tp.get("contrattuale"))

    def importo_quadro(self, x: Variante) -> dict[str, Any] | None:
        """La differenza della parte affidata nel quadro collegato contro il valore della modifica."""
        q, m = self.quadri(x.quadro_id), _modifica(x)
        if q is None or m.netto is None or q.contrattuale is None or q.contrattuale_prima is None:
            return None
        nel_quadro = q.contrattuale - q.contrattuale_prima
        return {"nel_quadro": nel_quadro, "modifica": m.netto, "uguali": abs(nel_quadro - m.netto) <= self.s.tolleranza}

    def verifiche(self, x: Variante) -> list[V.Verifica]:
        return V.verifiche(_modifica(x), self.contratto, self.modifiche, self.quadri(x.quadro_id))

    def breve(self, x: Variante) -> dict[str, Any]:
        m, tipo, ver = _modifica(x), V.TIPI[x.tipo], self.verifiche(x)
        return {**{k: getattr(x, k) for k in CAMPI}, "id": x.id, "tipo_nome": tipo.nome, "riferimento": V.riferimento(x.tipo, self.contratto.codice),
                "stato_nome": V.STATI[x.stato], "netto": m.netto, "percentuale": V.percento(m.netto, self.iniziale), "fase": tipo.fase,
                "verifiche": [v.come_dict() for v in ver], "esito": V.peggiore(ver), "importo_quadro": self.importo_quadro(x), "versione": x.versione,
                "creato_da": x.creato_da, "modificato_il": x.updated_at.isoformat() if x.updated_at else None}  # fmt: skip


CAMPI = ("numero", "tipo", "titolo", "motivo", "stato", "in_piu", "in_meno", "ribasso", "giorni", "prevista_in_gara", "errore_progetto", "data_proposta",
         "data_approvazione", "data_sottoscrizione", "data_pubblicazione", "data_anac", "data_anac_documenti", "prima_tipo", "prima_id", "dopo_tipo", "dopo_id",
         "quadro_id", "nuovi_prezzi", "note")  # fmt: skip


async def _quadro(d: PR.Dati) -> _Quadro:
    s = await QD.situazione(db(), db_dati(), ente_id(), d.c.id)
    if s is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    return _Quadro(d, s, await _righe(d))


async def _a_mano(q: _Quadro) -> list[dict[str, Any]]:
    v = ProcedimentoVoce
    righe = (await db().scalars(select(v).where(v.ente_id == ente_id(), v.contratto_id == q.d.id, v.tipo.in_(("variante", "modifica", "opzione"))).order_by(v.data, v.id))).all()
    out = [{"id": x.id, "tipo": x.tipo, "numero": x.numero, "data": x.data, "importo": x.importo, "descrizione": x.descrizione} for x in righe]
    return [x | {"modifica": V.gia_nel_registro(x, q.modifiche)} for x in out]


async def _termini(q: _Quadro) -> dict[str, Any]:
    from datetime import timedelta

    t = await TE.termini(db(), ente_id(), q.d.id)
    giorni = sum(x.giorni or 0 for x in q.righe if x.stato in V.DECISE)
    mancano = giorni - t.giorni_proroga
    return {"scadenza": t.scadenza, "giorni_proroga": t.giorni_proroga, "giorni_modifiche": giorni, "da_registrare": max(mancano, 0),
            "scadenza_proposta": t.scadenza + timedelta(days=mancano) if t.scadenza and mancano > 0 else None, "avvisi": t.avvisi}  # fmt: skip


async def _registro(d: PR.Dati) -> dict[str, Any]:
    q = await _quadro(d)
    riepilogo = V.riepilogo(q.modifiche, q.iniziale)
    a_mano = await _a_mano(q)
    avvisi = []
    if q.contratto.codice is None:
        avvisi.append("Il codice dei contratti applicabile non è indicato o è precedente al 2016: le verifiche non si possono fare.")
    if any(x["modifica"] for x in a_mano) and q.fonte.startswith("quadro"):
        avvisi.append("Nel Riepilogo c'è una voce scritta a mano già nel registro: con un quadro di variante AURA non la conta.")
    return _json(PR._testata(d) | {
        "modifiche": [q.breve(x) for x in q.righe], "riepilogo": riepilogo, "confronto": V.confronto(riepilogo, None if q.iniziale is None else q.contabilita, q.fonte, q.s.tolleranza),
        "contabilita": {"varianti": q.contabilita, "fonte": q.fonte if q.contabilita else None}, "a_mano": a_mano, "termini": await _termini(q),
        "tipi": [{"codice": k, "nome": t.nome, "aiuto": t.aiuto, "riferimento": V.riferimento(k, q.contratto.codice)} for k, t in V.tipi_ammessi(q.contratto.codice).items()],
        "stati": [{"codice": k, "nome": n} for k, n in V.STATI.items()], "avvisi": avvisi,
        "modificabile": (await PR._permessi()).contratto_visibile(d.id)})  # fmt: skip


@bp.get("/<int:contratto_id>")
@_scheda()
async def registro(contratto_id: int):
    """Il registro delle modifiche del contratto."""
    return await _registro(await PR._leggi(contratto_id))


async def _atti(d: PR.Dati, elenco: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Gli atti collegati con il nome attuale; quelli spariti restano, segnati."""
    if not elenco:
        return []
    noti = {b.id: b for b, _ in await PR._atti(d)}
    cartella, _ = await PR._cartella(d)
    p = await PR._permessi()
    out = []
    for a in elenco:
        if a["tipo"] == "atto":
            b = noti.get(a["id"])
            out.append({**a, "nome": ((b.oggetto or "").strip() or b.tipologia_atto) if b else "Atto non più in AURA", "presente": b is not None,
                        "apribile": b is not None and (p.contratto_visibile(d.id) or b.owner_id == utente().id)})  # fmt: skip
        else:
            c_e = cartella is not None and await asyncio.to_thread(_nella_cartella, cartella, a["percorso"]) is not None
            out.append({**a, "nome": a["percorso"].rsplit("/", 1)[-1], "presente": c_e, "apribile": c_e})
    return out


def _nella_cartella(cartella, percorso: str):
    try:
        x = cartella / aa.sottocartella_sicura(percorso)
    except aa.CartellaNonValida:
        return None
    return x if x.is_file() and not x.is_symlink() and aa.dentro(x, [cartella]) else None


async def _intera(d: PR.Dati, x: Variante) -> dict[str, Any]:
    return _json((await _quadro(d)).breve(x) | {"atti": await _atti(d, x.atti)})


@bp.get("/<int:contratto_id>/modifiche/<modifica_id>")
@_scheda()
async def leggi(contratto_id: int, modifica_id: str):
    """Una modifica con le verifiche e gli atti collegati."""
    d = await PR._leggi(contratto_id)
    return await _intera(d, await _riga(d, modifica_id))


# --------------------------------------------------------------------------- da collegare


COMPUTI, PREZZARI = "contabilita.computi", "contabilita.prezzari"  # gli importi di Contabilità li vede chi ha quelle schede


async def _vede(scheda: str) -> bool:
    return G.basta(await permesso(scheda), G.MOSTRA)


async def _computi(d: PR.Dati) -> list[dict[str, Any]]:
    """I computi da collegare; il totale solo a chi vede Computi e SAL."""
    totali = await _vede(COMPUTI)
    F, Z = FileXpwe, BozzaComputo
    file = (await db().scalars(select(F).where(F.ente_id == ente_id(), F.contratto_id == d.c.id, F.eliminato_il.is_(None)).order_by(F.created_at.desc()))).all()
    bozze = (await db().scalars(select(Z).where(Z.ente_id == ente_id(), Z.contratto_id == d.c.id, Z.eliminato_il.is_(None)).order_by(Z.updated_at.desc()))).all()
    return ([{"tipo": "file", "id": f.id, "nome": f.titolo or f.nome_file, "genere": f.tipo, "data": f.data_documento, "totale": f.totale if totali else None} for f in file]
            + [{"tipo": "bozza", "id": b.id, "nome": b.titolo, "genere": "in preparazione", "data": None, "totale": b.totale if totali else None} for b in bozze])  # fmt: skip


async def _prezzi(d: PR.Dati, ids: list[int] | None = None) -> list[dict[str, Any]]:
    """I nuovi prezzi con la loro analisi, dei prezzari di questo contratto o senza contratto."""
    v, z = VocePrezzario, Prezzario
    q = select(v.id, v.codice, v.descrizione, v.descrizione_ridotta, v.um, v.prezzo, z.nome).join(z, z.id == v.prezzario_id).where(
        z.ente_id == ente_id(), z.eliminato_il.is_(None), v.analisi.is_not(None), or_(z.contratto_id == d.c.id, z.contratto_id.is_(None)))  # fmt: skip
    if ids is not None:
        q = q.where(v.id.in_(ids))
    prezzi = await _vede(PREZZARI)
    return [{"voce_id": r.id, "codice": r.codice, "descrizione": (r.descrizione_ridotta or r.descrizione)[:300], "um": r.um, "prezzo": r.prezzo if prezzi else None, "prezzario": r.nome}
            for r in (await db().execute(q.order_by(v.codice).limit(500))).all()]  # fmt: skip


@bp.get("/<int:contratto_id>/opzioni")
@_scheda()
async def opzioni(contratto_id: int):
    """Che cosa si può collegare a una modifica: niente si scrive qui."""
    d = await PR._leggi(contratto_id)
    quadri = (await QD.quadri_di(db(), ente_id(), [d.c.id])).get(d.c.id, [])
    cartella, avviso = await PR._cartella(d)
    file = await asyncio.to_thread(PR._elenca, cartella) if cartella else []
    fasi = {t.fase for t in V.TIPI.values()} | {"52"}
    contratto = await L.contratto(d.c.id)
    return _json({
        "computi": await _computi(d), "quadri": [{"id": q["id"], "nome": q["nome"], "fase": q["fase"], "data": q["data"], "vigente": q["vigente"]} for q in quadri if q["fase"] != "iniziale"],
        "nuovi_prezzi": await _prezzi(d), "atti": [{"id": b.id, "nome": (b.oggetto or "").strip() or b.tipologia_atto, "fase": f} for b, f in await PR._atti(d)],
        "file": [{"percorso": p, "nome": p.rsplit("/", 1)[-1], "fase": f} for f, p, _ in file if f in fasi], "ribasso": await L.ribasso_proposto(contratto),
        "avvisi": [avviso] if avviso else []})  # fmt: skip


async def _computo(d: PR.Dati, tipo: str | None, id_: str | None, lato: str) -> tuple[str, DocumentoXpwe]:
    if tipo not in ("file", "bozza") or not id_:
        raise ErroreApi(NON_VALIDO, f"Scegli il computo «{lato}»")
    x = await L.riga(FileXpwe if tipo == "file" else BozzaComputo, id_, f"Computo «{lato}»")
    if x.contratto_id != d.c.id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, f"Computo «{lato}» non trovato in questo contratto")
    if tipo == "file":
        return x.titolo or x.nome_file, await L.documento(x)
    try:
        return f"{x.titolo} (in preparazione)", await asyncio.to_thread(B.documento, x.dati, x.oggetto or x.titolo)
    except B.BozzaNonValida as e:
        raise ErroreApi(NON_VALIDO, f"Computo «{lato}»: {e}") from e


async def _raffronto(d: PR.Dati, prima: tuple, dopo: tuple, ribasso: Decimal | None) -> tuple[V.Raffronto, str, str]:
    na, a = await _computo(d, *prima, "prima")
    nb, b = await _computo(d, *dopo, "dopo")
    if not a.voci or not b.voci:
        raise ErroreApi(NON_VALIDO, f"Il computo «{na if not a.voci else nb}» non ha voci")
    return await asyncio.to_thread(V.raffronta, a, b, ribasso), na, nb


@bp.get("/<int:contratto_id>/raffronto")
@_scheda()
async def raffronto(contratto_id: int):
    """`prima_tipo`, `prima_id`, `dopo_tipo`, `dopo_id`, `ribasso`: importi in più e in meno e voci cambiate. Non salva."""
    await verifica_voce(COMPUTI, G.MOSTRA)
    d, a = await PR._leggi(contratto_id), request.args
    ribasso = _ribasso(a.get("ribasso"))
    r, na, nb = await _raffronto(d, (a.get("prima_tipo"), a.get("prima_id")), (a.get("dopo_tipo"), a.get("dopo_id")), ribasso)
    avvisi = [*r.senza_importo]
    if ribasso is None:
        avvisi.append("Manca il ribasso: gli importi netti non si possono calcolare. Scrivi 0 se i prezzi sono già ribassati.")
    prezzi = {x["codice"].strip().upper() for x in await _prezzi(d)}
    return _json({
        "prima": na, "dopo": nb, "ribasso": ribasso, "lordo_piu": r.lordo_piu, "lordo_meno": r.lordo_meno, "sicurezza_piu": r.sicurezza_piu, "sicurezza_meno": r.sicurezza_meno,
        "in_piu": r.in_piu, "in_meno": r.in_meno, "avvisi": avvisi, "voci_nuove": len(r.nuove),
        "righe": [{"codice": x.codice, "descrizione": x.descrizione[:300], "um": x.um, "quantita_prima": x.prima.quantita, "quantita_dopo": x.dopo.quantita, "importo_prima": x.prima.importo,
                   "importo_dopo": x.dopo.importo, "differenza": x.differenza, "stato": P.F.STATI[x.stato], "con_analisi": bool(x.codice) and x.codice.strip().upper() in prezzi}
                  for x in r.righe if x.stato != P.F.UGUALE]})  # fmt: skip


def _ribasso(v: str | None) -> Decimal | None:
    try:
        r = numero(v)
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, f"Ribasso: {e}") from e
    if r is not None and not 0 <= r < 100:
        raise ErroreApi(NON_VALIDO, "Il ribasso va da 0 a meno di 100 per cento")
    return r


# --------------------------------------------------------------------------- scritture


class AttoIn(BaseModel):
    tipo: Literal["atto", "file"]
    id: str | None = Field(None, max_length=36)
    percorso: str | None = Field(None, max_length=1000)


Euro = Field(None, max_digits=16, decimal_places=2, ge=0)


class ModificaIn(BaseModel):
    numero: int | None = Field(None, ge=1, le=9999)  # vuoto: il prossimo
    tipo: Literal["opzione", "supplementare", "imprevista", "contraente", "sotto_soglia", "non_sostanziale", "quinto", "rinegoziazione"]
    titolo: str = Field(min_length=1, max_length=255)
    motivo: str | None = Field(None, max_length=10000)
    stato: Literal["istruttoria", "approvata", "respinta", "sottoscritta"] = "istruttoria"
    in_piu: Decimal | None = Euro
    in_meno: Decimal | None = Euro
    ribasso: Decimal | None = Field(None, ge=0, lt=100, max_digits=9, decimal_places=5)
    giorni: int | None = Field(None, ge=-3650, le=3650)
    prevista_in_gara: bool | None = None
    errore_progetto: bool = False
    data_proposta: date | None = None
    data_approvazione: date | None = None
    data_sottoscrizione: date | None = None
    data_pubblicazione: date | None = None
    data_anac: date | None = None
    data_anac_documenti: date | None = None
    prima_tipo: Literal["file", "bozza"] | None = None
    prima_id: str | None = Field(None, max_length=36)
    dopo_tipo: Literal["file", "bozza"] | None = None
    dopo_id: str | None = Field(None, max_length=36)
    quadro_id: str | None = Field(None, max_length=36)
    atti: list[AttoIn] = Field(default_factory=list, max_length=MAX_ATTI)
    nuovi_prezzi: list[int] = Field(default_factory=list, max_length=200)
    note: str | None = Field(None, max_length=10000)


class ModificaCon(ModificaIn):
    versione: int


async def _controlla(d: PR.Dati, m: ModificaIn, gia: Variante | None) -> dict[str, Any]:
    """I valori da scrivere, con i collegamenti verificati: ogni cosa collegata è di questo contratto e di questo ente."""
    if m.tipo not in V.tipi_ammessi(d.codice):
        raise ErroreApi(NON_VALIDO, "Il D.Lgs. 50/2016 non prevede questo tipo di modifica")
    if m.stato in V.DECISE and m.data_approvazione is None:
        raise ErroreApi(NON_VALIDO, "Scrivi la data di approvazione")
    if m.stato == V.SOTTOSCRITTA and m.data_sottoscrizione is None:
        raise ErroreApi(NON_VALIDO, "Scrivi la data di sottoscrizione")
    if m.data_sottoscrizione and m.data_approvazione and m.data_sottoscrizione < m.data_approvazione:
        raise ErroreApi(NON_VALIDO, "La sottoscrizione è prima dell'approvazione: controlla le date")
    if m.data_proposta and m.data_approvazione and m.data_approvazione < m.data_proposta:
        raise ErroreApi(NON_VALIDO, "L'approvazione è prima della proposta: controlla le date")
    v = m.model_dump(exclude={"atti", "nuovi_prezzi", "versione", "numero"})
    v["titolo"] = m.titolo.strip()
    if not v["titolo"]:
        raise ErroreApi(NON_VALIDO, "Scrivi un titolo")
    v["motivo"], v["note"] = (m.motivo or "").strip() or None, (m.note or "").strip() or None
    for lato in ("prima", "dopo"):
        tipo, id_ = v[f"{lato}_tipo"], v[f"{lato}_id"]
        if not id_:
            v[f"{lato}_tipo"] = v[f"{lato}_id"] = None
        elif gia is None or id_ != getattr(gia, f"{lato}_id") or tipo != getattr(gia, f"{lato}_tipo"):  # un computo già collegato e poi eliminato non blocca il resto
            x = await db().get(FileXpwe if tipo == "file" else BozzaComputo, id_) if tipo else None
            if x is None or x.ente_id != ente_id() or x.contratto_id != d.c.id or x.eliminato_il is not None:
                raise ErroreApi(NON_VALIDO, f"Il computo «{lato}» non è fra quelli del contratto")
    if v["quadro_id"] and (gia is None or v["quadro_id"] != gia.quadro_id):
        q = await db().get(QuadroEconomico, v["quadro_id"])
        if q is None or q.ente_id != ente_id() or q.contratto_id != d.c.id or q.eliminato_il is not None:
            raise ErroreApi(NON_VALIDO, "Il quadro economico non è fra quelli del contratto")
    v["quadro_id"] = v["quadro_id"] or None
    v["atti"] = await _atti_validi(d, m.atti, gia.atti if gia else None)
    v["nuovi_prezzi"] = await _prezzi_validi(d, m.nuovi_prezzi, gia.nuovi_prezzi if gia else None)
    return v


async def _atti_validi(d: PR.Dati, atti: list[AttoIn], gia: list | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cartella = None
    for a in atti:
        x = {"tipo": "atto", "id": a.id} if a.tipo == "atto" else {"tipo": "file", "percorso": (a.percorso or "").replace("\\", "/").strip("/")}
        if x in out:
            continue
        if x not in (gia or []):
            if a.tipo == "atto":
                b = await db().get(Bozza, a.id) if a.id else None
                if b is None or b.ente_id != ente_id() or b.contratto_id != d.id:
                    raise ErroreApi(NON_VALIDO, "Un atto collegato non è fra quelli del contratto")
            else:
                cartella = cartella or (await PR._cartella(d))[0]
                if cartella is None or not x["percorso"] or await asyncio.to_thread(_nella_cartella, cartella, x["percorso"]) is None:
                    raise ErroreApi(NON_VALIDO, "Un file collegato non è nella cartella del contratto")
        out.append(x)
    return out


async def _prezzi_validi(d: PR.Dati, ids: list[int], gia: list | None) -> list[dict[str, Any]]:
    note = {x["voce_id"]: x for x in gia or []}
    trovati = {x["voce_id"]: x for x in await _prezzi(d, ids)} if ids else {}
    out = []
    for i in dict.fromkeys(ids):
        if i in trovati:
            out.append({"voce_id": i, "codice": trovati[i]["codice"]})
        elif i in note:
            out.append(note[i])
        else:
            raise ErroreApi(NON_VALIDO, "Un nuovo prezzo non è fra quelli con l'analisi in Contabilità")
    return out


async def _numero(d: PR.Dati, chiesto: int | None, id_: str | None = None) -> int:
    """Il numero della modifica. Tiene la riga del contratto fino al commit: due registrazioni insieme non prendono lo stesso."""
    await db().execute(select(Contratto.id).where(Contratto.id == d.c.id).with_for_update())
    v = Variante
    base = (v.ente_id == ente_id(), v.contratto_id == d.c.id, v.eliminato_il.is_(None))
    if chiesto is None:
        return (await db().scalar(select(v.numero).where(*base).order_by(v.numero.desc()).limit(1).with_for_update()) or 0) + 1  # i dati di adesso
    if await db().scalar(select(v.id).where(*base, v.numero == chiesto, v.id != (id_ or "")).limit(1).with_for_update()):
        raise ErroreApi(HTTPStatus.CONFLICT, f"La modifica n. {chiesto} c'è già")
    return chiesto


@bp.post("/<int:contratto_id>")
@_scheda(G.USA)
async def nuova(contratto_id: int):
    """Registra una modifica del contratto; senza `numero` prende il prossimo."""
    m = corpo(ModificaIn)
    d = await PR._leggi(contratto_id, scrivi=True)
    valori = await _controlla(d, m, None)
    x = Variante(ente_id=ente_id(), contratto_id=d.c.id, numero=await _numero(d, m.numero), versione=1, creato_da=utente().username[:150], **valori)
    db().add(x)
    await db().flush()
    audit(db(), utente(), "esec_varianti", x.id, "CREATA", {"contratto_id": d.id, "numero": x.numero, "tipo": x.tipo, "stato": x.stato})
    await db().commit()
    await db().refresh(x)
    return await _intera(d, x), HTTPStatus.CREATED


@bp.put("/<int:contratto_id>/modifiche/<modifica_id>")
@_scheda(G.USA)
async def modifica(contratto_id: int, modifica_id: str):
    """Sostituisce tutti i campi. 409 se nel frattempo un altro ha salvato."""
    m = corpo(ModificaCon)
    d = await PR._leggi(contratto_id, scrivi=True)
    x = await _riga(d, modifica_id)
    valori = await _controlla(d, m, x)
    prima = {"stato": x.stato, "in_piu": testo(x.in_piu), "in_meno": testo(x.in_meno), "giorni": x.giorni}
    numero = await _numero(d, m.numero, x.id) if m.numero else x.numero
    r = await db().execute(update(Variante).where(Variante.id == x.id, Variante.versione == m.versione, Variante.eliminato_il.is_(None)).values(
        **valori, numero=numero, versione=m.versione + 1, modificato_da=utente().username[:150], updated_at=func.now()).execution_options(synchronize_session=False))  # fmt: skip
    if not r.rowcount:
        raise ErroreApi(HTTPStatus.CONFLICT, "La modifica è stata salvata da un'altra finestra o da un collega: riaprila prima di cambiarla")
    audit(db(), utente(), "esec_varianti", x.id, "MODIFICATA", {"contratto_id": d.id, "prima": prima, "dopo": {
        "stato": m.stato, "in_piu": testo(m.in_piu), "in_meno": testo(m.in_meno), "giorni": m.giorni}})  # fmt: skip
    await db().commit()
    await db().refresh(x)
    return await _intera(d, x)


@bp.delete("/<int:contratto_id>/modifiche/<modifica_id>")
@_scheda(G.USA)
async def elimina(contratto_id: int, modifica_id: str):
    """Toglie una modifica dal registro: file, atti e dati di Contabilità restano."""
    d = await PR._leggi(contratto_id, scrivi=True)
    x = await _riga(d, modifica_id)
    x.eliminato_il = datetime.now(UTC).replace(tzinfo=None)
    audit(db(), utente(), "esec_varianti", x.id, "ELIMINATA", {"contratto_id": d.id, "numero": x.numero, "titolo": x.titolo})
    await db().commit()
    return nessun_contenuto()


@bp.post("/<int:contratto_id>/modifiche/<modifica_id>/file")
@_scheda(G.USA)
async def carica(contratto_id: int, modifica_id: str):
    """Il file (perizia, atto firmato) va nella cartella della fase e si collega alla modifica. Non sovrascrive mai."""
    f, massimo = file_caricato(), impostazioni().upload_max_mb
    contenuto = await asyncio.to_thread(f.read, massimo * 1024 * 1024 + 1)
    if len(contenuto) > massimo * 1024 * 1024:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"File più grande di {massimo} MB")
    nome = (f.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    try:
        AM.controlla_contenuto(nome, contenuto)
    except AM.FileNonAmmesso as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    nome = AM.pulisci(nome, 150)
    d = await PR._leggi(contratto_id, scrivi=True)
    x = await _riga(d, modifica_id)
    if len(x.atti or []) >= MAX_ATTI:
        raise ErroreApi(NON_VALIDO, f"Al massimo {MAX_ATTI} atti per modifica")
    cartella, avviso = await PR._cartella(d)
    fase = next((y for y in await aa.fasi_ente(db(), ente_id()) if y.codice == V.TIPI[x.tipo].fase), None)
    if cartella is None or fase is None:
        raise ErroreApi(HTTPStatus.CONFLICT, avviso or f"Manca la fase {V.TIPI[x.tipo].fase} fra quelle dell'ente")
    dove = cartella / fase.nome_sottocartella
    if dove.is_symlink() or not aa.dentro(dove, [cartella]):
        raise ErroreApi(HTTPStatus.CONFLICT, "La cartella della fase è fuori da quella del contratto")
    try:
        scritto = await asyncio.to_thread(aa.salva_documento, dove, nome, contenuto)
    except OSError as e:
        raise ErroreApi(HTTPStatus.CONFLICT, "Non riesco a scrivere nella cartella del contratto: controlla i permessi della condivisione") from e
    percorso = scritto.relative_to(cartella).as_posix()
    await db().refresh(x, with_for_update=True)  # un collega può aver salvato intanto: si aggiunge ai suoi atti, non si sostituiscono
    x.atti = [*(x.atti or []), {"tipo": "file", "percorso": percorso}]
    x.versione += 1
    x.modificato_da = utente().username[:150]
    audit(db(), utente(), "esec_varianti", x.id, "FILE", {"contratto_id": d.id, "percorso": percorso})
    await db().commit()
    await db().refresh(x)
    return await _intera(d, x), HTTPStatus.CREATED


# --------------------------------------------------------------------------- documenti


@bp.get("/<int:contratto_id>/modifiche/<modifica_id>/documento/<nome>")
@_scheda(G.USA)
async def documento(contratto_id: int, modifica_id: str, nome: str):
    """`scheda`: riepilogo della modifica con le verifiche; `raffronto`: quadro di raffronto fra i due computi collegati."""
    formato = L.formato_chiesto()
    d = await PR._leggi(contratto_id)
    x = await _riga(d, modifica_id)
    a = L.Ambito(await L.contratto(d.c.id), None)
    dati = await L.dati_testata(a)
    if nome == "raffronto":
        await verifica_voce(COMPUTI, G.MOSTRA)
        r, na, nb = await _raffronto(d, (x.prima_tipo, x.prima_id), (x.dopo_tipo, x.dopo_id), x.ribasso)
        doc = P.raffronto(r.righe, na, nb, [*dati, ("Modifica del contratto", f"n. {x.numero} – {x.titolo}")], L.intestazione())
        doc.note += r.senza_importo
    elif nome == "scheda":
        doc = await _scheda_documento(d, x, dati)
    else:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Documento non previsto: scheda o raffronto")
    return allegato(await L.converti(doc, formato), D.FORMATI[formato], f"{L.nome_sicuro('Raffronto' if nome == 'raffronto' else 'Modifica', f'n {x.numero}', d.c.codice)}.{formato}")


async def _scheda_documento(d: PR.Dati, x: Variante, dati: list[tuple[str, Any]]) -> D.Documento:
    q = await _quadro(d)
    b, m = q.breve(x), _modifica(x)
    rie = V.riepilogo(q.modifiche, q.iniziale)
    dati = [*[(k, v) for k, v in dati if not k.startswith("Importo")], ("Modifica n.", str(x.numero)), ("Oggetto", x.titolo), ("Tipo", f"{b['tipo_nome']} ({b['riferimento']})"),
            ("Stato", b["stato_nome"]), ("Motivo", x.motivo), ("Proposta il", x.data_proposta), ("Approvata il", x.data_approvazione), ("Sottoscritta il", x.data_sottoscrizione),
            ("Giorni in più", str(x.giorni) if x.giorni is not None else None)]  # fmt: skip
    importi = D.Tabella([("Importi al netto del ribasso, IVA esclusa", "testo"), ("Euro", "importo")],
                        [["Contratto iniziale", q.iniziale], ["In più", x.in_piu], ["In meno", x.in_meno], ["Valore della modifica", m.netto],
                         ["Modifiche approvate, tutte insieme", rie["approvate"]], ["Contratto aggiornato", rie["aggiornato"]]], "Importi", larghezze=[34, 26, 60, 38])  # fmt: skip
    verifiche = D.Tabella([("Verifica", "testo"), ("Esito", "testo"), ("Spiegazione", "testo"), ("Riferimento", "testo")],
                          [[v["titolo"], v["esito_nome"], v["spiegazione"], v["riferimento"]] for v in b["verifiche"]], "Verifiche", larghezze=[34, 26, 60, 38])  # fmt: skip
    tabelle = [importi, verifiche]
    if x.nuovi_prezzi:
        noti = {p["voce_id"]: p for p in await _prezzi(d, [p["voce_id"] for p in x.nuovi_prezzi])}
        righe = [[p["codice"], (z := noti.get(p["voce_id"], {})).get("descrizione", "Voce non più nel prezzario"), z.get("um"), z.get("prezzo")] for p in x.nuovi_prezzi]
        tabelle.append(D.Tabella([("Codice", "testo"), ("Descrizione", "testo"), ("U.M.", "testo"), ("Prezzo", "importo")], righe, "Nuovi prezzi"))
    if x.atti:
        tabelle.append(D.Tabella([("Atti collegati", "testo"), ("Dove", "testo")],
                                 [[a["nome"] + ("" if a["presente"] else " (non trovato)"), a.get("percorso") or "Atti di AURA"] for a in await _atti(d, x.atti)], "Atti"))  # fmt: skip
    note = ["Le verifiche sono un aiuto calcolato da AURA sui dati inseriti: la valutazione è del RUP.", V.confronto(rie, q.contabilita if q.iniziale is not None else None, q.fonte, q.s.tolleranza)["testo"]]
    return D.Documento("Modifica del contratto", [(k, v) for k, v in dati if v not in (None, "")], tabelle, note=note, intestazione=L.intestazione(),
                       orizzontale=True, foglio="Modifica")  # fmt: skip
