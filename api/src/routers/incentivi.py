"""AURA – Contabilità → Incentivi tecnici (31/12/2026, progettazione/aura_incentivi.md): fondi dei contratti, gruppo di lavoro, attestazione
dell'attività, prospetto di liquidazione, totale per persona e anno (art. 45 e allegato I.10 D.Lgs. 36/2023).

Le tabelle si leggono e si scrivono con la griglia di Patrimonio (/api/v1/patrimonio/incentivi_...). Qui i calcoli (common/incentivi), senza IA.
Tutto sta dietro il permesso della scheda: sono dati personali. AURA non liquida: prepara il prospetto, la liquidazione la dispone il dirigente.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field

from auth.gruppi import richiede_voce
from common.contabilita.numeri import ZERO, euro, somma
from common.dati_ente import scrittura
from common.dati_ente.modelli import Contratto
from common.documenti import DocumentiError
from common.energia.registro import RegolaViolata
from common.incentivi import analisi as A
from common.incentivi import calcoli as C
from common.incentivi import modelli as M
from common.incentivi import norme as N
from common.incentivi import registro as R
from common.relazioni import html_relazione
from deps import audit, db, db_dati, ente, ente_id, richiede_ente_dati, risorse, utente
from routers.rapporti import n, rapporto
from web import ErroreApi, allegato, allegato_foglio, corpo

bp = Blueprint("incentivi", __name__, url_prefix="/api/v1/incentivi")
VOCE = M.SCHEDA
MIME = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "odt": "application/vnd.oasis.opendocument.text"}


async def _dati() -> A.Dati:
    richiede_ente_dati()
    return await A.leggi(db(), db_dati(), ente_id())


def _anno(predefinito: int | None = None) -> int | None:
    v = (request.args.get("anno") or "").strip()
    if not v:
        return predefinito
    if not v.isdigit() or not 2016 <= int(v) <= 2100:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "anno: da 2016 a 2100")
    return int(v)


def _prova(d: A.Dati) -> str:
    return f" {N.DA_SOSTITUIRE}." if d.di_prova else ""


async def _registra(azione: str, dettaglio: dict) -> None:
    """Il registro delle attività sta nel database di AURA: si salva insieme ai dati."""
    audit(db(), utente(), "incentivi", "", azione, dettaglio)
    await db_dati().commit()
    await db().commit()


# --------------------------------------------------------------------------- regole


@bp.get("/regole")
@richiede_voce(VOCE, "mostra")
async def regole():
    """Controllo delle regole: regolamento in vigore, somma delle quote per settore, valori di prova."""
    d = await _dati()
    righe = []
    for r in d.regolamenti.values():
        for s in N.SETTORI:
            quote = somma(q.quota for q in d.funzioni if q.regolamento_id == r.id and q.settore == s)
            fasce = [a for a in d.aliquote if a.regolamento_id == r.id and a.settore == s]
            manca = [x for x, c_e in (("le quote per funzione non fanno 100%", quote == 100), ("mancano le aliquote", bool(fasce))) if not c_e]
            righe.append({"id": r.id, "regolamento": r.nome, "dal": r.dal, "al": r.al, "settore": s, "aliquote": len(fasce), "quote": quote,
                          "controllo": "; ".join([*manca, *([N.DA_SOSTITUIRE.lower()] if r.provvisorio else [])]) or "completo", "gravita": "alta" if manca else ""})  # fmt: skip
    return await rapporto("incentivi_regole", VOCE, [
        ("regolamento", "Regolamento", "testo"), ("dal", "Dal", "data"), ("al", "Al", "data"), ("settore", "Settore", "testo"), ("aliquote", "Fasce", "numero"),
        ("quote", "Quote per funzione", "percento"), ("controllo", "Controllo", "testo")], righe,
        "Massimo di legge 2% della base di gara, con contributi dell'ente e IRAP; 80% al personale, 20% a innovazione e formazione." if righe else
        "Nessuna regola: scrivi quelle del regolamento o parti dai valori di prova.", vuote=not d.regolamenti)  # fmt: skip


@bp.post("/regole/prova")
@richiede_voce(VOCE, "usa")
async def valori_di_prova():
    """Scrive un regolamento di prova, se non ce n'è nessuno: aliquote, quote e riduzioni inventate, da sostituire con il regolamento."""
    d = await _dati()
    if d.regolamenti:
        raise ErroreApi(HTTPStatus.CONFLICT, "Ci sono già delle regole: correggi quelle")
    s, chi = db_dati(), utente().username
    rid = await scrittura.inserisci(s, M.Regolamento, chi, N.PROVA["regolamento"])
    for settore, oltre, fino, x in N.PROVA["aliquote"]:
        await scrittura.inserisci(s, M.Aliquota, chi, {"regolamento_id": rid, "settore": settore, "oltre": oltre, "fino": fino, "aliquota": x})
    for settore, quote in N.PROVA["funzioni"].items():
        for funzione, x in quote.items():
            await scrittura.inserisci(s, M.QuotaFunzione, chi, {"regolamento_id": rid, "settore": settore, "funzione": funzione, "quota": x})
    for causa, oltre, fino, x in N.PROVA["riduzioni"]:
        await scrittura.inserisci(s, M.Riduzione, chi, {"regolamento_id": rid, "causa": causa, "oltre": oltre, "fino": fino, "riduzione": x})
    await s.commit()
    return {"regolamento_id": rid}, HTTPStatus.CREATED


# --------------------------------------------------------------------------- fondi


@bp.get("/fondi")
@richiede_voce(VOCE, "mostra")
async def fondi():
    """Per contratto: base, fondo, parte del personale e dell'innovazione, quote assegnate, maturate e liquidate, confronto con il quadro economico."""
    d = await _dati()
    righe = A.fondi(d)
    return await rapporto("incentivi_fondi", VOCE, [
        ("contratto", "Contratto", "testo"), ("settore", "Settore", "testo"), ("base", "Base di gara", "euro"), ("aliquota", "Aliquota", "percento"), ("fondo", "Fondo", "euro"),
        ("personale", "Al personale", "euro"), ("riduzione", "Riduzione", "percento"), ("innovazione", "Innovazione", "euro"), ("assegnato", "Assegnato", "euro"),
        ("non_assegnato", "Non assegnato", "euro"), ("maturato", "Maturato", "euro"), ("liquidato", "Liquidato", "euro"), ("stanziato", "Nel quadro economico", "euro"),
        ("note", "Note", "testo")], righe,
        f"{n(len(righe), 'fondo', 'fondi')}. Gli importi comprendono contributi dell'ente e IRAP.{_prova(d)}")  # fmt: skip


@bp.get("/contratti")
@richiede_voce(VOCE, "mostra")
async def contratti():
    """Contratti senza un fondo: quelli segnati «incentivi» o con un importo; `quali=tutti` anche gli altri non esclusi."""
    d = await _dati()
    righe = await A.senza_fondo(db_dati(), d, request.args.get("quali") == "tutti")
    return await rapporto("incentivi_contratti", VOCE, [
        ("contratto", "Contratto", "testo"), ("settore", "Settore", "testo"), ("base", "Base di gara", "euro"), ("avvio", "Regole dal", "data"),
        ("previsto", "Incentivi previsti", "euro"), ("nota", "Note", "testo")], righe, f"{n(len(righe), 'contratto', 'contratti')} senza fondo.")  # fmt: skip


class ContrattiIn(BaseModel):
    contratti: list[int] = Field(min_length=1, max_length=200)


@bp.post("/contratti")
@richiede_voce(VOCE, "usa")
async def crea_fondi():
    """Crea il fondo dei contratti scelti: settore dalla natura del contratto; base e regole si leggono ogni volta dal contratto."""
    richiede_ente_dati()
    s, chi, creati = db_dati(), utente().username, 0
    for cid in dict.fromkeys(corpo(ContrattiIn).contratti):
        c = await scrittura.leggi(s, Contratto, cid, anche_chiusi=False)
        if c is None:
            raise ErroreApi(HTTPStatus.NOT_FOUND, f"Contratto {cid} non trovato")
        valori = {"contratto_id": cid, "settore": A.settore_di(c), "dec_nominato": bool(A.valore(c, "dec_nome")) or None if A.settore_di(c) == N.SERVIZI else None}
        try:
            await scrittura.inserisci(s, M.Fondo, chi, await R.prepara(s, "incentivi_fondi", valori))
        except RegolaViolata as e:
            raise ErroreApi(HTTPStatus.CONFLICT, f"{c.codice}: {e}") from e
        creati += 1
    await s.commit()
    return {"creati": creati}


# --------------------------------------------------------------------------- gruppo di lavoro


@bp.get("/proposte")
@richiede_voce(VOCE, "mostra")
async def proposte():
    """RUP, DL o DEC, CSE e ruoli interni dei contratti con un fondo, per le funzioni ancora senza una persona."""
    righe = await A.proposte(db_dati(), await _dati())
    return await rapporto("incentivi_proposte", VOCE, [
        ("contratto", "Contratto", "testo"), ("funzione", "Funzione", "testo"), ("nome", "Persona", "testo"), ("origine", "Da dove viene", "testo"), ("stato", "Elenco persone", "testo")], righe,
        f"{n(len(righe), 'proposta', 'proposte')}. Aggiungi solo i dipendenti dell'ente: gli esterni non prendono incentivi.")  # fmt: skip


class PropostaIn(BaseModel):
    fondo_id: int
    funzione: str = Field(max_length=80)


class ProposteIn(BaseModel):
    proposte: list[PropostaIn] = Field(min_length=1, max_length=300)
    dichiara_dipendenti: Literal[True]  # lo conferma una persona: le macro non possono


@bp.post("/proposte")
@richiede_voce(VOCE, "usa")
async def aggiungi_proposte():
    """Aggiunge al gruppo di lavoro le persone proposte scelte, che chi conferma dichiara dipendenti dell'ente."""
    c, d = corpo(ProposteIn), await _dati()
    s, chi, creati = db_dati(), utente().username, 0
    note = {(p["fondo_id"], p["funzione"]): p for p in await A.proposte(s, d)}
    nuove: dict[str, int] = {}
    for x in c.proposte:
        p = note.get((x.fondo_id, x.funzione))
        if p is None:
            raise ErroreApi(HTTPStatus.CONFLICT, f"«{x.funzione}» ha già una persona: ricarica l'elenco")
        chiave = (p["email"] or p["nome"]).casefold()
        pid = p["persona_id"] or nuove.get(chiave)
        if pid is None:
            pid = nuove[chiave] = await scrittura.inserisci(s, M.Persona, chi, {"nome": p["nome"], "email": p["email"], "dipendente": True})
        try:
            valori = await R.prepara(s, "incentivi_incarichi", {"fondo_id": x.fondo_id, "persona_id": pid, "funzione": x.funzione, "parte": Decimal(100)})
        except RegolaViolata as e:
            raise ErroreApi(HTTPStatus.CONFLICT, f"{p['nome']}: {e}") from e
        await scrittura.inserisci(s, M.Incarico, chi, valori)
        creati += 1
    await s.commit()
    return {"creati": creati}


@bp.get("/attivita")
@richiede_voce(VOCE, "mostra")
async def attivita():
    """Le funzioni del gruppo di lavoro con la quota e lo stato (da attestare, attestata, nel prospetto, liquidata)."""
    d = await _dati()
    righe = A.attivita(d, _anno())
    da_fare = sum(1 for r in righe if r["stato"] == "da attestare")
    return await rapporto("incentivi_attivita", VOCE, [
        ("persona", "Persona", "testo"), ("contratto", "Contratto", "testo"), ("funzione", "Funzione", "testo"), ("parte", "Parte", "percento"), ("quota", "Quota", "euro"),
        ("lordo", "Lordo", "euro"), ("svolta_dal", "Dal", "data"), ("svolta_al", "Conclusa il", "data"), ("svolta", "Svolta", "percento"), ("stato", "Stato", "testo"),
        ("attestata_da", "Attestata da", "testo"), ("attestata_il", "Il", "data"), ("note", "Note", "testo")], righe,
        f"{n(len(righe), 'incarico', 'incarichi')}, {da_fare} da attestare. La quota comprende contributi dell'ente e IRAP.{_prova(d)}")  # fmt: skip


class AttestaIn(BaseModel):
    incarichi: list[int] = Field(min_length=1, max_length=50)
    svolta: Decimal = Field(gt=0, le=100, decimal_places=3)
    svolta_dal: date | None = None
    svolta_al: date
    dichiara_svolta: Literal[True]


@bp.post("/attivita/attesta")
@richiede_voce(VOCE, "usa")
async def attesta():
    """Attestazione dell'attività svolta (art. 45, comma 4), fatta da una persona nella pagina: fissa la quota maturata. Nessuno attesta la propria."""
    c = corpo(AttestaIn)
    d, io = await _dati(), utente()
    if c.svolta_al > date.today() or c.svolta_dal and c.svolta_dal > c.svolta_al:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Controlla le date: l'attività deve essere conclusa")
    per_id = {i.id: i for i in d.incarichi}
    for iid in dict.fromkeys(c.incarichi):
        i = per_id.get(iid)
        if i is None or i.attestata_il is not None:
            raise ErroreApi(HTTPStatus.CONFLICT, "Un'attività non c'è più o è già attestata: ricarica l'elenco")
        p = d.persone.get(i.persona_id)
        if p is None or not p.dipendente:
            raise ErroreApi(HTTPStatus.CONFLICT, "Gli incentivi sono solo per i dipendenti dell'ente")
        if _stessa_persona(io, p):
            raise ErroreApi(HTTPStatus.CONFLICT, "Nessuno attesta la propria attività: la attesta il responsabile")
        dal = c.svolta_dal or i.svolta_dal
        if motivo := A.controllo_dirigente(p, dal, c.svolta_al):
            raise ErroreApi(HTTPStatus.CONFLICT, f"{p.nome}: {motivo}")
        costo, motivo = A.prevista(d, i, c.svolta)
        if costo is None:
            raise ErroreApi(HTTPStatus.CONFLICT, f"{p.nome}, {i.funzione}: {motivo}")
        r = A.regolamento_del(d, d.fondi[i.fondo_id])
        i.maturato, i.lordo = costo, C.scomponi(costo, r.oneri, r.irap)[0]
        i.svolta, i.svolta_dal, i.svolta_al, i.attestata_il, i.attestata_da = c.svolta, dal, c.svolta_al, date.today(), (io.nome_completo or io.username)[:150]
        scrittura.segna_modifica(i, io.username)
    await _registra("ATTESTATA", {"incarichi": c.incarichi, "svolta": str(c.svolta), "svolta_al": c.svolta_al.isoformat()})
    return {"attestate": len(set(c.incarichi))}


def _stessa_persona(io, p: M.Persona) -> bool:
    if p.email and io.email:
        return p.email.casefold() == io.email.casefold()
    return bool(io.nome_completo) and sorted(io.nome_completo.casefold().split()) == sorted(p.nome.casefold().split())


class AnnullaIn(BaseModel):
    incarichi: list[int] = Field(min_length=1, max_length=50)


@bp.post("/attivita/annulla")
@richiede_voce(VOCE, "usa")
async def annulla_attestazione():
    """Toglie l'attestazione, se la quota non è già in un prospetto."""
    c = corpo(AnnullaIn)
    d = await _dati()
    stati, per_id = {r["id"]: r["stato"] for r in A.attivita(d)}, {i.id: i for i in d.incarichi}
    if any(stati.get(x) != "attestata" for x in c.incarichi):
        raise ErroreApi(HTTPStatus.CONFLICT, "Si annullano solo le attestazioni che non sono in un prospetto")
    for x in c.incarichi:
        i = per_id[x]
        i.svolta = i.attestata_il = i.attestata_da = i.maturato = i.lordo = None
        scrittura.segna_modifica(i, utente().username)
    await _registra("ATTESTAZIONE_ANNULLATA", {"incarichi": c.incarichi})
    return {"annullate": len(set(c.incarichi))}


# --------------------------------------------------------------------------- liquidazione


@bp.get("/liquidabili")
@richiede_voce(VOCE, "mostra")
async def liquidabili():
    """Quote attestate non ancora in un prospetto, con il controllo del limite annuo della persona."""
    d = await _dati()
    righe = A.liquidabili(d)
    return await rapporto("incentivi_da_liquidare", VOCE, [
        ("persona", "Persona", "testo"), ("contratto", "Contratto", "testo"), ("funzione", "Funzione", "testo"), ("anno", "Anno", "anno"), ("lordo", "Lordo", "euro"),
        ("quota", "Con contributi e IRAP", "euro"), ("limite", "Limite annuo", "testo")], righe,
        f"{n(len(righe), 'quota', 'quote')}, {euro(somma(r['lordo'] for r in righe))} € lordi. Oltre il limite annuo l'eccedenza non si paga (art. 45, comma 4).{_prova(d)}")  # fmt: skip


class ProspettoIn(BaseModel):
    incarichi: list[int] = Field(min_length=1, max_length=500)


@bp.post("/prospetti")
@richiede_voce(VOCE, "usa")
async def crea_prospetto():
    """Prepara un prospetto di liquidazione con le quote attestate scelte. Non paga e non firma: lo dispone il dirigente, paga l'ufficio stipendi."""
    scelti, d = set(corpo(ProspettoIn).incarichi), await _dati()
    pronte = {r["id"]: r for r in A.liquidabili(d)}
    if any(x not in pronte for x in scelti):
        raise ErroreApi(HTTPStatus.CONFLICT, "Una quota non è attestata o è già in un prospetto: ricarica l'elenco")
    if oltre := sorted({pronte[x]["persona"] for x in scelti if not pronte[x]["pronta"]}):
        raise ErroreApi(HTTPStatus.CONFLICT, "Oltre il limite annuo: " + ", ".join(oltre[:5]))
    s, chi, oggi = db_dati(), utente().username, date.today()
    numero, per_id = A.prossimo_numero(d, oggi), {i.id: i for i in d.incarichi}
    for x in sorted(scelti):
        i, r = per_id[x], A.regolamento_del(d, d.fondi[per_id[x].fondo_id])
        lordo, oneri, irap = C.scomponi(i.maturato, r.oneri, r.irap)
        await scrittura.inserisci(s, M.Liquidazione, chi, {
            "persona_id": i.persona_id, "contratto_id": d.fondi[i.fondo_id].contratto_id, "funzione": i.funzione, "anno": i.svolta_al.year, "lordo": lordo,
            "oneri": oneri, "irap": irap, "prospetto": numero, "data_prospetto": oggi, "incarico_id": i.id})  # fmt: skip
    await _registra("PROSPETTO", {"prospetto": numero, "righe": len(scelti)})
    return {"prospetto": numero, "righe": len(scelti)}, HTTPStatus.CREATED


@bp.get("/prospetti")
@richiede_voce(VOCE, "mostra")
async def prospetti():
    """I prospetti preparati, dal più recente."""
    righe = A.prospetti(await _dati())
    return await rapporto("incentivi_prospetti", VOCE, [
        ("prospetto", "Prospetto", "testo"), ("data", "Data", "data"), ("persone", "Persone", "numero"), ("righe", "Quote", "numero"), ("lordo", "Lordo", "euro"),
        ("costo", "Costo per l'ente", "euro"), ("liquidate", "Già liquidate", "numero")], righe,
        f"{n(len(righe), 'prospetto', 'prospetti')}. Dopo il pagamento scrivi atto e data in «Liquidati».")  # fmt: skip


@bp.get("/prospetti/<int:anno>/<int:numero>")
@richiede_voce(VOCE, "usa")
async def scarica_prospetto(anno: int, numero: int):
    """Il prospetto in Excel (`formato=xlsx`, anche ods e csv), Word (docx) o ODT."""
    d = await _dati()
    nome = f"{anno}/{numero}"
    righe = A.righe_prospetto(d, nome)
    if not righe:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Prospetto non trovato")
    formato, file = request.args.get("formato") or "xlsx", f"incentivi_prospetto_{anno}_{numero}"
    campi = [("persona", "Persona"), ("matricola", "Matricola"), ("contratto", "Contratto"), ("funzione", "Funzione"), ("anno", "Anno"), ("lordo", "Lordo €"),
             ("oneri", "Contributi dell'ente €"), ("irap", "IRAP €"), ("costo", "Totale €"), ("limite", "Limite annuo")]  # fmt: skip
    totale = {**{c: None for c, _ in campi}, "persona": "Totale", **C.somme(righe, "lordo", "oneri", "irap", "costo")}
    if formato not in MIME:
        testata, corpo_ = [e for _, e in campi], [[float(v) if isinstance(v := r[c], Decimal) else v for c, _ in campi] for r in [*righe, totale]]
        if d.di_prova:  # l'avviso è la prima riga, i titoli la seconda
            testata, corpo_ = [_avviso_prova(), *[""] * (len(campi) - 1)], [testata, *corpo_]
        return allegato_foglio(testata, corpo_, file, formato, f"Prospetto {anno}-{numero}")
    pagina = _html(d, nome, righe, totale)
    ente_nome = ente().nome
    await db_dati().commit()  # niente transazioni aperte mentre converte
    await db().commit()
    try:
        contenuto = await risorse().documenti.converti(pagina.replace("§ente§", ente_nome).encode(), "prospetto.html", formato)
    except DocumentiError as e:
        raise ErroreApi(HTTPStatus.BAD_GATEWAY, str(e)) from e
    return allegato(contenuto, MIME[formato], f"{file}.{formato}")


def _avviso_prova() -> str:
    return f"Attenzione: {N.DA_SOSTITUIRE.lower()}. Non usare questo prospetto per pagare."


def _html(d: A.Dati, numero: str, righe: list[dict], totale: dict) -> str:
    def cella(r: dict, c: str):
        return euro(r[c]) if isinstance(r[c], Decimal) else r[c]

    per: dict[str, list[dict]] = {}
    for r in righe:
        per.setdefault(r["persona"], []).append(r)
    sintesi = [[p, v[0]["matricola"], *(euro(x) for x in C.somme(v, "lordo", "oneri", "irap", "costo").values())] for p, v in per.items()]
    testata = ["Persona", "Matricola", "Lordo €", "Contributi dell'ente €", "IRAP €", "Totale €"]
    avvisi = [_avviso_prova()] if d.di_prova else []
    if da_verificare := sorted({r["persona"] for r in righe if r["limite"] == C.DA_VERIFICARE}):
        avvisi.append("Limite annuo da verificare dal personale (art. 45, comma 4): " + ", ".join(da_verificare) + ".")
    return html_relazione(f"Incentivi alle funzioni tecniche – prospetto di liquidazione {numero}", "§ente§ – art. 45 D.Lgs. 36/2023", [
        {"titolo": "Riepilogo per persona", "testo": "\n".join(avvisi), "tabelle": [{"intestazioni": testata, "righe": [
            *sintesi, ["Totale", "", *(euro(totale[c]) for c in ("lordo", "oneri", "irap", "costo"))]]}]},
        {"titolo": "Quote per contratto e funzione", "testo": "", "tabelle": [{
            "intestazioni": ["Persona", "Contratto", "Funzione", "Anno", "Lordo €", "Totale €"],
            "righe": [[cella(r, c) for c in ("persona", "contratto", "funzione", "anno", "lordo", "costo")] for r in righe]}]},
        {"titolo": "Attestazione e liquidazione", "testo": "L'attività è stata attestata nelle date registrate in AURA. Il prospetto è una bozza: la liquidazione la dispone il "
         "dirigente competente, sentito il RUP.\nData: ____________    Il dirigente: ______________________________", "tabelle": []},
    ])  # fmt: skip


# --------------------------------------------------------------------------- persone


@bp.get("/persone")
@richiede_voce(VOCE, "mostra")
async def persone():
    """Per persona, nell'`anno` di competenza: maturato, liquidato, limite. In testa il totale dei dirigenti, da comunicare agli organi di controllo."""
    d, anno = await _dati(), _anno(date.today().year)
    righe = A.persone(d, anno)
    capi = [r for r in righe if r["dirigente"]]
    dirigenti = (f" Dirigenti: {len(capi)}, {euro(somma(r['liquidato'] for r in capi) or ZERO)} € liquidati, da comunicare agli organi di controllo "
                 "(art. 45, comma 4, e art. 40-bis D.Lgs. 165/2001).") if capi else ""  # fmt: skip
    return await rapporto(f"incentivi_persone_{anno}", VOCE, [
        ("persona", "Persona", "testo"), ("matricola", "Matricola", "testo"), ("maturato", "Maturato lordo", "euro"), ("nel_prospetto", "Nei prospetti", "euro"),
        ("liquidato", "Liquidato", "euro"), ("da_liquidare", "Da liquidare", "euro"), ("altri", "Da altri enti", "euro"), ("limite", "Limite", "euro"), ("esito", "Controllo", "testo")],
        righe, f"Competenza {anno}: {n(len(righe), 'persona', 'persone')}.{dirigenti}{_prova(d)}")  # fmt: skip
