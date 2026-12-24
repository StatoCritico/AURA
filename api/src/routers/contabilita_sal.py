"""AURA – Contabilità: stati di avanzamento (23/12/2026), sul blueprint di contabilita_computi.py.

Il formato XPWE non porta i SAL: l'utente sceglie il criterio (common/contabilita/sal.py), di norma «fino alla voce n.», e
conferma il totale con quello stampato da PriMus. Gli importi sono progressivi, IVA esclusa."""

from __future__ import annotations

import asyncio
import io
import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Any, Literal

import contabilita_lavori as L
from auth.gruppi import richiede_voce
from deps import audit, db, ente_id, utente
from flask import request
from pydantic import BaseModel, Field
from routers.contabilita_computi import NON_VALIDO, SCHEDA, Numero, bp, certificati_per_sal, elenco, numero, originale, sal_out
from sqlalchemy import select
from web import ErroreApi, allegato, corpo, nessun_contenuto

from common.contabilita import controlli as K
from common.contabilita import documenti as D
from common.contabilita import prospetti as P
from common.contabilita import sal as S
from common.contabilita.certificati import per_json
from common.contabilita.modelli import BOZZA, COMPUTO, EMESSO, Certificato, FileXpwe, Sal
from common.contabilita.numeri import ZERO, euro


class Regola(BaseModel):
    flag: bool = False
    categorie: list[str] = Field(default_factory=list, max_length=500)
    capitoli: list[str] = Field(default_factory=list, max_length=500)
    codici: list[str] = Field(default_factory=list, max_length=2000)


class Criterio(BaseModel):
    modo: Literal["voci", "tutto", "data", "differenza"] = "voci"
    fino_voce: int | None = None
    fino_data: date | None = None
    altro_file_id: str | None = None
    prezzi_ribassati: bool | None = None  # da chiedere sempre: Prezzo1 di norma è lordo
    sicurezza: Regola = Field(default_factory=Regola)
    altri: Regola = Field(default_factory=Regola)
    incidenza_sicurezza: bool = False
    manodopera_esclusa: bool = False
    aliquota: Numero = None
    aliquote: dict[str, Numero] = Field(default_factory=dict)
    totale_stampa: Numero = None  # totale lordo del SAL stampato da PriMus


class Quota(BaseModel):
    voce: str = Field(max_length=200)
    importo: Numero
    aliquota_iva: Numero = None


class DatiSal(BaseModel):
    contratto_id: int
    ordine_id: str | None = None
    numero: int = Field(ge=1, le=999)
    data: date | None = None
    file_id: str | None = None
    criterio: Criterio | None = None
    ribasso: Numero = None
    # senza file: importi progressivi scritti a mano
    lavori_lordo: Numero = None
    sicurezza: Numero = None
    altri_non_ribassabili: Numero = None
    ripartizione: list[Quota] | None = Field(None, max_length=50)  # se manca la ricava AURA
    note: str | None = Field(None, max_length=5000)


def _nota(gravita: str, controllo: str, messaggio: str) -> dict[str, Any]:
    return {"gravita": gravita, "controllo": controllo, "messaggio": messaggio, "voce": None, "codice": None}


def _a_mano(m: DatiSal, ribasso: Decimal, criterio: dict) -> dict[str, Any]:
    lordo, sicurezza, altri = (numero(v, n) for v, n in ((m.lavori_lordo, "Lavori"), (m.sicurezza, "Sicurezza"), (m.altri_non_ribassabili, "Altri importi")))
    if lordo is None:
        raise ErroreApi(NON_VALIDO, "Scegli il file del SAL o scrivi l'importo dei lavori")
    if not ZERO <= ribasso < 100:
        raise ErroreApi(NON_VALIDO, "Il ribasso va da 0 a meno di 100 per cento")
    r = S.componi(lordo, ribasso, sicurezza or ZERO, altri or ZERO)
    al = numero(criterio.get("aliquota"), "Aliquota IVA")
    quote = (("Lavori al netto del ribasso", "lavori_netto"), ("Sicurezza", "sicurezza"), ("Altri importi non soggetti a ribasso", "altri_non_ribassabili"))
    return {**r, "ripartizione": [{"voce": n, "importo": r[k], "aliquota_iva": al} for n, k in quote if r[k]], "avvisi": []}


def _riscontro(criterio: dict[str, Any], calcolato: Decimal, atteso: Decimal | None) -> list[dict[str, Any]]:
    criterio["riscontro"] = per_json(S.riscontro(calcolato, atteso))
    if atteso is None:
        return [_nota(K.AVVISO, "riscontro", "Manca il totale stampato da PriMus: senza riscontro lo dirà anche il certificato")]
    if atteso != calcolato:
        return [_nota(K.ERRORE, "riscontro", f"Il totale lordo delle voci è {euro(calcolato)} euro, quello stampato da PriMus {euro(atteso)}: controlla quali voci entrano nel SAL")]
    return []


async def _prepara(m: DatiSal, escluso: str | None = None) -> tuple[L.Ambito, dict[str, Any]]:
    """Importi, avvisi e confronto con il SAL precedente: gli stessi conti per l'anteprima e per il salvataggio."""
    a = await L.ambito(m.contratto_id, m.ordine_id)
    criterio = per_json(m.criterio.model_dump()) if m.criterio else {}
    if m.file_id and criterio.get("prezzi_ribassati") is None:
        raise ErroreApi(NON_VALIDO, "Indica se i prezzi del file sono già ribassati")
    ribasso = ZERO if m.file_id and criterio["prezzi_ribassati"] else numero(m.ribasso, "Ribasso")
    if ribasso is None:
        raise ErroreApi(NON_VALIDO, "Indica il ribasso (0 se non c'è)")
    file_, doc, altro, voci, controlli = None, None, None, None, []
    try:
        if m.file_id:
            file_ = await L.riga(FileXpwe, m.file_id, "File")
            if (file_.contratto_id, file_.ordine_id) != (a.contratto.id, a.ordine_id):
                raise ErroreApi(NON_VALIDO, "Il file è di un altro contratto o ordine di lavoro")
            doc = await L.documento(file_)
            if criterio["modo"] == S.DIFFERENZA:
                altro = await L.documento(await L.riga(FileXpwe, criterio.get("altro_file_id"), "File da togliere"))
            r = await asyncio.to_thread(S.ricava, doc, criterio, ribasso, altro)
            voci = S.voci(doc, criterio)
            controlli += _riscontro(criterio, r["lordo_voci"], numero(m.criterio.totale_stampa, "Totale stampato da PriMus"))
        else:
            r = _a_mano(m, ribasso, criterio)
        if m.ripartizione:
            r["ripartizione"] = [{"voce": q.voce, "importo": numero(q.importo, q.voce) or ZERO, "aliquota_iva": numero(q.aliquota_iva, "Aliquota IVA")} for q in m.ripartizione]
            S.verifica_ripartizione(r["ripartizione"], r["totale"])
    except ValueError as e:
        raise ErroreApi(NON_VALIDO, str(e)) from e
    altri = [s for s in await elenco(Sal, a, Sal.numero) if s.id != escluso]
    if any(s.numero == m.numero for s in altri):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il SAL n. {m.numero} c'è già")
    precedente = next((s for s in reversed(altri) if s.numero < m.numero), None)
    seguente = next((s for s in altri if s.numero > m.numero), None)
    controlli += [_nota(K.AVVISO, "sal", t) for t in r.pop("avvisi")]
    controlli += K.sal(m.numero, r["totale"], (precedente.numero, precedente.totale) if precedente else None, a.importo)
    if seguente and seguente.totale is not None and seguente.totale < r["totale"]:
        controlli += K.sal(seguente.numero, seguente.totale, (m.numero, r["totale"]), None)
    if a.importo is None:
        controlli.append(_nota(K.NOTA, "contratto", "Il contratto non ha l'importo: il SAL non si può confrontare con l'affidato"))
    if voci is not None:
        if precedente is not None and precedente.file_id:
            prima = await L.documento(await L.riga(FileXpwe, precedente.file_id, "File del SAL precedente"))
            controlli += await asyncio.to_thread(K.periodo, prima, S.voci(prima, precedente.criterio), doc, voci)
        if (base := await L.file_del_contratto(a, COMPUTO)) and base.id != file_.id:
            controlli += await asyncio.to_thread(K.contro_computo, doc.con_voci(voci), await L.documento(base))
    r |= {"criterio": criterio, "precedente": {"numero": precedente.numero, "totale": precedente.totale} if precedente else None,
          "nel_periodo": r["totale"] - ((precedente.totale or ZERO) if precedente else ZERO), "avvisi": K.ordina(controlli)}  # fmt: skip
    return a, r


@bp.post("/sal/calcola")
@richiede_voce(SCHEDA, "mostra")
async def calcola_sal():
    """Anteprima del SAL: importi, ripartizione, differenza dal precedente e controlli. Non salva."""
    return per_json((await _prepara(corpo(DatiSal), request.args.get("sal_id")))[1])


async def _libero(s: Sal) -> None:
    c = (await db().scalars(select(Certificato).where(Certificato.sal_id == s.id, Certificato.stato == EMESSO, Certificato.eliminato_il.is_(None)).limit(1))).first()
    if c:
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il certificato n. {c.numero} è già stato emesso su questo SAL: per cambiarlo annulla prima il certificato")


async def _salva(s: Sal | None):
    m, nuovo = corpo(DatiSal), s is None
    if s is not None:
        await _libero(s)
        if (s.contratto_id, s.ordine_id) != (m.contratto_id, m.ordine_id or None):
            raise ErroreApi(NON_VALIDO, "Il SAL non si sposta su un altro contratto")
    a, r = await _prepara(m, s.id if s else None)
    s = s or Sal(ente_id=ente_id(), contratto_id=a.contratto.id, ordine_id=a.ordine_id, creato_da=utente().username)
    s.numero, s.data, s.file_id, s.criterio, s.note = m.numero, m.data, m.file_id or None, r["criterio"] or None, m.note
    for k in ("lavori_lordo", "ribasso", "lavori_netto", "sicurezza", "altri_non_ribassabili", "totale"):
        setattr(s, k, r[k])
    s.ripartizione = per_json(r["ripartizione"])
    db().add(s)
    await db().flush()
    audit(db(), utente(), "contab_sal", s.id, "CREATO" if nuovo else "MODIFICATO", {"contratto_id": s.contratto_id, "numero": s.numero, "totale": str(s.totale)})
    await db().commit()
    await db().refresh(s)
    return {**sal_out(s, await certificati_per_sal(a)), "avvisi": per_json(r["avvisi"])}, HTTPStatus.CREATED if nuovo else HTTPStatus.OK


@bp.post("/sal")
@richiede_voce(SCHEDA, "usa")
async def crea_sal():
    return await _salva(None)


@bp.put("/sal/<sal_id>")
@richiede_voce(SCHEDA, "usa")
async def modifica_sal(sal_id: str):
    return await _salva(await L.riga(Sal, sal_id, "SAL"))


@bp.delete("/sal/<sal_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina_sal(sal_id: str):
    s = await L.riga(Sal, sal_id, "SAL")
    await _libero(s)
    if (await db().scalars(select(Certificato.id).where(Certificato.sal_id == s.id, Certificato.stato == BOZZA, Certificato.eliminato_il.is_(None)).limit(1))).first():
        raise ErroreApi(HTTPStatus.CONFLICT, "C'è una bozza di certificato su questo SAL: elimina prima la bozza")
    s.eliminato_il = datetime.now(UTC).replace(tzinfo=None)
    audit(db(), utente(), "contab_sal", s.id, "ELIMINATO", {"numero": s.numero})
    await db().commit()
    return nessun_contenuto()


@bp.get("/sal/<sal_id>")
@richiede_voce(SCHEDA, "mostra")
async def leggi_sal(sal_id: str):
    s = await L.riga(Sal, sal_id, "SAL")
    c = await L.contesto_sal(s)
    r = await asyncio.to_thread(P.riepilogo, c.doc, c.voci) if c.voci else None
    return {**sal_out(s, await certificati_per_sal(await L.ambito(s.contratto_id, s.ordine_id))), "riepilogo": per_json(r)}


# ------------------------------------------------------------------ documenti


async def _documenti(s: Sal, nomi: tuple[str, ...]) -> dict[str, D.Documento]:
    c = await L.contesto_sal(s)
    if not c.voci:
        nomi = tuple(n for n in nomi if n in ("sal", "situazione"))
        if not nomi:
            raise ErroreApi(NON_VALIDO, "Il SAL è scritto a mano: senza il file ci sono solo lo stato di avanzamento e la situazione contabile")
    return {n: await asyncio.to_thread(P.COSTRUTTORI[n], c) for n in nomi}


def _nome(a: L.Ambito, s: Sal, documento: str) -> str:
    return f"{a.nome} SAL {s.numero:02d} {P.TITOLI[documento]}"


async def _richiesto(sal_id: str, documento: str | None = None) -> tuple[Sal, L.Ambito, str]:
    if documento is not None and documento not in P.DEL_SAL:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Prospetto non previsto")
    s, formato = await L.riga(Sal, sal_id, "SAL"), L.formato_chiesto()
    return s, await L.ambito(s.contratto_id, s.ordine_id), formato


@bp.get("/sal/<sal_id>/documenti/<nome>")
@richiede_voce(SCHEDA, "usa")
async def documento_sal(sal_id: str, nome: str):
    s, a, formato = await _richiesto(sal_id, nome)
    doc = (await _documenti(s, (nome,)))[nome]
    return allegato(await L.converti(doc, formato), D.FORMATI[formato], f"{L.nome_sicuro(_nome(a, s, nome))}.{formato}")


@bp.post("/sal/<sal_id>/documenti/<nome>/archivia")
@richiede_voce(SCHEDA, "usa")
async def archivia_documento_sal(sal_id: str, nome: str):
    """Salva il prospetto nella cartella 49_Contab del contratto, senza sovrascrivere."""
    s, a, formato = await _richiesto(sal_id, nome)
    await L.cartella_contabilita(a)  # prima di convertire
    doc = (await _documenti(s, (nome,)))[nome]
    percorso = await L.archivia(a, await L.converti(doc, formato), _nome(a, s, nome), formato)
    audit(db(), utente(), "contab_sal", s.id, "ARCHIVIATO", {"documento": nome, "percorso": percorso})
    await db().commit()
    return {"percorso": percorso}


@bp.get("/sal/<sal_id>/fascicolo")
@richiede_voce(SCHEDA, "usa")
async def fascicolo(sal_id: str):
    """Zip con i prospetti del SAL, il file XPWE com'è e, se ci sono, i certificati di pagamento non annullati."""
    from routers.contabilita_certificati import documento_certificato

    s, a, formato = await _richiesto(sal_id)
    documenti = {_nome(a, s, n): x for n, x in (await _documenti(s, P.DEL_SAL)).items()}
    for c in await elenco(Certificato, a, Certificato.numero):
        if c.sal_id == s.id and c.stato in (BOZZA, EMESSO):
            documenti[f"{a.nome} Certificato di pagamento {c.numero:02d}{' BOZZA' if c.stato == BOZZA else ''}"] = await documento_certificato(c)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, doc in documenti.items():
            z.writestr(f"{L.nome_sicuro(nome)}.{formato}", await L.converti(doc, formato))
        if s.file_id:
            f = await L.riga(FileXpwe, s.file_id, "File del SAL")
            z.writestr(L.nome_sicuro(f.nome_file), await originale(f))
    return allegato(b.getvalue(), "application/zip", f"{L.nome_sicuro(a.nome, f'SAL {s.numero:02d}', 'fascicolo')}.zip")
