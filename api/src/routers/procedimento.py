"""Procedimento di un affidamento (progettazione/aura_procedimento.md). Tutto sotto /api/v1/procedimento/<contratto_id>.

    GET  /fasi                        fasi con flag, stato, regola e riferimento; PUT /fasi/<codice> scelte dell'utente
    GET  /fasi/<codice>               documenti, atti e corrispondenza della fase
    POST /fasi/<codice>/cartella      crea la cartella della fase
    GET  /attivita                    sequenza: atti, corrispondenza, documenti, date registrate; con le fasi
    GET  /file?percorso=              un documento della cartella (PDF nel browser; gli altri formati con «Usa»)
    GET  /economico                   importi scritti a mano nel Riepilogo; POST /economico/voci, DELETE /economico/voci/<id>
    GET  /certificato                 certificato dovuto, termini, che cosa manca, modelli e bozze; PUT dati e scelte
    GET  /collegamenti                ruoli professionali del contratto di lavori (o lavori serviti da un incarico)
    GET  /collegamenti/candidati?q=   incarichi e servizi collegabili, prima quelli con lo stesso CUP
    POST /collegamenti, DELETE /collegamenti/<ruolo_id>
    GET  /api/v1/procedimento/contratti   contratti da scegliere

Letture: permesso della scheda, tutti i contratti come nella pagina Contratti; le lettere solo dei contratti visibili
all'utente. Scritture: «Usa» sulla scheda e solo sui contratti visibili (Admin e Amministrativi tutti, RUP e assistente i propri).
"""

from __future__ import annotations

import asyncio
import mimetypes
from collections import Counter
from datetime import date
from decimal import Decimal
from http import HTTPStatus
from pathlib import Path
from typing import Any, Literal

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from auth.gruppi import richiede_voce, verifica_voce
from common import atti_aura as aa
from common import gruppi as G
from common import ricerca_documenti as rd
from common.contratti import cronologia as CR
from common.contratti import famiglia, servizio_professionale, tipi_ruolo
from common.contratti.contabilita_odl import valori_atto
from common.contratti.cronologia_fonti import candidati_contratto
from common.contratti.modelli import OrdineLavoro, PropostaContratto
from common.corrispondenza import elenco as E
from common.corrispondenza import modelli as CM
from common.models import Bozza, Fase, ModelloAtto
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti, ha_colonna
from common.dati_ente.modelli import Contratto, Operatore, Ruolo, TipoContratto
from common.procedimento import economico as EC
from common.procedimento import modelli as M
from common.procedimento import regole as R
from common.procedimento import stato as S
from deps import audit, db, db_dati, db_dati_ente, ente_id, richiede_ente_dati, utente
from web import ErroreApi, allegato, corpo, nessun_contenuto

bp = Blueprint("procedimento", __name__, url_prefix="/api/v1/procedimento")


RIEPILOGO = ("procedimento.riepilogo", "contabilita.riepilogo")  # la stessa scheda nelle due voci


def _scheda(chiave: str, livello: str = G.MOSTRA):
    return richiede_voce("procedimento", livello, scheda=lambda _kwargs: chiave)


def _non_trovato(cosa: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.NOT_FOUND, f"{cosa} non trovato")


def _iso(v: Any) -> str | None:
    return v.isoformat() if v else None


# --------------------------------------------------------------------------- dati del contratto

class Dati:
    """Il contratto con le sole colonne presenti, il suo operatore, il modulo RUP, il codice e le regole."""

    def __init__(self, c: Contratto, colonne: set[str]):
        self.c, self.colonne = c, colonne
        self.famiglia: str = ""
        self.operatore: Operatore | None = None
        self.codice: str | None = None
        self.modulo: PropostaContratto | None = None
        self.dati: M.ProcedimentoDati | None = None
        self.affidamento = R.Affidamento()

    def __getitem__(self, campo: str) -> Any:
        return getattr(self.c, campo) if campo in self.colonne else None

    @property
    def id(self) -> str:
        return str(self.c.id)

    @property
    def lavori(self) -> bool:
        return self.affidamento.natura == R.LAVORI

    def certificato(self) -> R.Certificato | None:
        """Il certificato delle regole o, quando la scelta è ammessa, quello scelto dall'ente."""
        dovuto = R.certificato(self.affidamento, self.dati.esclusioni if self.dati else None)
        scelto = self.dati.tipo_certificato if self.dati else None
        if dovuto is None or not scelto or scelto == dovuto.tipo or dovuto.tipo in (R.COLLAUDO, R.CONFORMITA):
            return dovuto  # il collaudo obbligatorio non si sostituisce con il CRE
        if dovuto.tipo == R.SCELTA and scelto == R.CRE:
            return dovuto  # il CRE sopra 1 milione passa dalle esclusioni, non da una scelta
        lavori = self.lavori
        rif = "116 e allegato II.14, artt. 13-27" if lavori else "allegato II.14, artt. 36 e 37"
        return R.Certificato(
            R.COLLAUDO if lavori else R.CONFORMITA, "Scelto dall'ente al posto del certificato di regolare esecuzione.",
            f"D.Lgs. 36/2023, {'art. ' if lavori else ''}{rif}" if self.affidamento.codice == R.C36 else "D.Lgs. 50/2016, art. 102",
            "Lo emette l'organo di collaudo" if lavori else "La fa il RUP o il direttore dell'esecuzione",
            termine_mesi=6 if lavori or self.affidamento.codice == R.C50 else 0, termine_giorni=0 if lavori or self.affidamento.codice == R.C50 else 60,
            termine="entro 6 mesi dall'ultimazione" if lavori or self.affidamento.codice == R.C50 else "entro 60 giorni dall'ultimazione")  # fmt: skip


async def _leggi(contratto_id: int, *, scrivi: bool = False) -> Dati:
    richiede_ente_dati()
    dbn = db_dati()
    c = await scrittura.leggi(dbn, Contratto, contratto_id)
    if c is None:
        raise _non_trovato("Contratto")
    if scrivi and not (await _permessi()).contratto_visibile(str(contratto_id)):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Puoi modificare solo il procedimento dei tuoi contratti")
    d = Dati(c, set(await colonne_presenti(dbn, Contratto)))
    tipo = await scrittura.leggi(dbn, TipoContratto, c.tipo_contratto_id) if c.tipo_contratto_id else None
    d.famiglia = famiglia(c.categoria, tipo.sigla if tipo else None, c.padre_id, c.codice)
    d.operatore = await scrittura.leggi(dbn, Operatore, c.operatore_id) if c.operatore_id else None
    d.modulo = (await db().scalars(select(PropostaContratto).where(PropostaContratto.ente_id == ente_id(), PropostaContratto.contratto_id == c.id)
                                   .order_by(PropostaContratto.creata_il.desc()).limit(1))).first()  # fmt: skip
    d.dati = await db().scalar(select(M.ProcedimentoDati).where(M.ProcedimentoDati.ente_id == ente_id(), M.ProcedimentoDati.contratto_id == d.id))
    avvio = d["data_avvio_procedura"] or c.determina_data or c.data_inizio
    # codice scritto nel contratto; altrimenti quello in vigore all'avvio (di un applicativo conta l'accordo quadro)
    codici, _ = await aa.codici(db(), ente_id(), dbn=dbn)
    if not codici:  # tabella vuota: i codici con le loro date sono noti
        codici = [aa._codice_out(x) for x in aa.CODICI_PREDEFINITI]
    scritto = str(d["codice_appalti_id"] or "")
    nascita = avvio or (date(c.anno, 12, 31) if c.anno else None)
    if not scritto and c.padre_id and (aq := await scrittura.leggi(dbn, Contratto, c.padre_id)) is not None:
        scritto = str((aq.codice_appalti_id if "codice_appalti_id" in d.colonne else None) or "")
        nascita = (aq.data_avvio_procedura if "data_avvio_procedura" in d.colonne else None) or aq.determina_data or aq.data_inizio or date(aq.anno, 12, 31)
    v = next((x for x in codici if x["id"] == scritto), None) if scritto else aa.codice_vigente(codici, nascita) if nascita else None
    d.codice = R.codice_da(f"{v['nome']} {v['ccnn'] or ''} {v['descrizione'] or ''}" if v else None)
    natura = R.natura_da(d["natura"] or (d.modulo.natura if d.modulo else None), c.categoria)
    base = d["importo_base"] if d["importo_base"] is not None else c.importo
    valore = c.importo if c.importo is not None else base
    if valore is not None and d["importo_opzioni"]:
        valore += d["importo_opzioni"]
    intervento = d.modulo.tipo_intervento if d.modulo else None
    d.affidamento = R.Affidamento(natura, d.codice, R.procedura_da(d["procedura"], d.famiglia, natura, valore), valore,
                                  intervento.startswith("manutenzione") if intervento else None, avvio)  # fmt: skip
    return d


async def _permessi() -> rd.Permessi:
    return await rd.permessi(db(), db_dati_ente(), utente(), ente_id())


async def _cartella(d: Dati, *, anche_assente: bool = False) -> tuple[Path | None, str | None]:
    """(cartella del contratto, avviso)."""
    c = await aa.contratto(db(), ente_id(), d.id, dbn=db_dati())
    try:
        cartella = await aa.cartella_contratto(db(), c, ente_id()) if c else None
    except aa.CartellaNonValida:
        cartella = None
    if cartella is None:
        return None, "Il contratto non ha una cartella, o l'archivio CONTRATTI non è configurato"
    if not aa.dentro(cartella, await aa.radici_consentite(db(), ente_id())):
        return None, "La cartella del contratto è fuori dall'archivio"
    if not anche_assente and not await asyncio.to_thread(cartella.is_dir):
        return None, "La cartella del contratto non esiste nell'archivio"
    return cartella, None


def _elenca(cartella: Path) -> list[tuple[str, str, int]]:
    """(fase, percorso relativo, data di modifica) dei documenti nelle cartelle di fase v06."""
    from common.fasi_contratti import fase_da_cartella
    from common.testi_documenti import cartella_da_ignorare, da_ignorare

    righe = []
    for x in sorted(cartella.iterdir()):
        if not x.is_dir() or x.is_symlink() or (codice := fase_da_cartella(x.name)) is None:
            continue
        for radice, cartelle, file in x.walk():
            cartelle[:] = sorted(c for c in cartelle if not cartella_da_ignorare(c))
            for f in sorted(file):
                p = radice / f
                if not da_ignorare(f) and not p.is_symlink():
                    try:
                        righe.append((codice, p.relative_to(cartella).as_posix(), int(p.stat().st_mtime)))
                    except OSError:
                        continue
    return righe


async def _lettere(d: Dati, p: rd.Permessi) -> list[dict[str, Any]]:
    if not p.contratto_visibile(d.id):
        return []
    return (await E.elenco(db(), p, contratto_id=d.id))["righe"]


async def _atti(d: Dati) -> list[tuple[Bozza, str | None]]:
    q = (select(Bozza, Fase.codice).outerjoin(Fase, Fase.id == Bozza.fase_id).where(Bozza.ente_id == ente_id(), Bozza.contratto_id == d.id)
         .order_by(Bozza.created_at))  # fmt: skip
    return [(b, f) for b, f in (await db().execute(q)).all()]


async def _stato_fasi(d: Dati, lettere: list[dict[str, Any]]) -> tuple[list[S.Fase], dict[str, Any]]:
    cartella, avviso = await _cartella(d)
    documenti, presenti, estranee = [], set(), []
    if cartella is not None:
        presenti, estranee = await asyncio.to_thread(S.cartelle_sul_disco, cartella)
        documenti = await asyncio.to_thread(_elenca, cartella)
    avvisi = [avviso] if avviso else []
    if estranee:
        avvisi.append("Cartelle con un nome che non è una fase, non lette: " + ", ".join(estranee[:12]) + ("…" if len(estranee) > 12 else ""))
    elenco = [(f.codice, f.nome_sottocartella, f.nome, f.descrizione or "") for f in await aa.fasi_ente(db(), ente_id())]
    scelte = {x.fase: x for x in await db().scalars(select(M.ProcedimentoFase).where(
        M.ProcedimentoFase.ente_id == ente_id(), M.ProcedimentoFase.contratto_id == d.id))}  # fmt: skip
    atti = Counter(f for _, f in await _atti(d) if f)
    n_lettere = Counter(min(fasi) for r in lettere if (fasi := {(x["fase"] or "")[:2] for x in r["documenti"]} - {""}))
    fasi = S.costruisci(d.affidamento, elenco=elenco, cartelle=presenti, documenti=Counter(x[0] for x in documenti), atti=atti,
                        corrispondenza=n_lettere, scelte=scelte, certificato=d.certificato())  # fmt: skip
    return fasi, {"cartella_trovata": cartella is not None, "avvisi": avvisi, "documenti": documenti, "cartella": cartella}


def _testata(d: Dati) -> dict[str, Any]:
    return {"contratto": {"id": d.id, "codice": d.c.codice, "titolo": d.c.titolo, "operatore": d.operatore.denominazione if d.operatore else None,
                          "stato": d.c.stato, "famiglia": d.famiglia, "lavori": d.lavori}, "affidamento": R.descrivi(d.affidamento)}  # fmt: skip


# --------------------------------------------------------------------------- contratti

@bp.get("/contratti")
@richiede_voce("procedimento", G.MOSTRA)
async def contratti():
    """Tutti i contratti; `lavori`: quelli che si propongono nella scelta (gli altri si aprono dai collegamenti)."""
    from routers.contabilita_comune import solo_lavori

    dbn = db_dati_ente()
    p = await _permessi()
    elenco = await aa.contratti(db(), ente_id(), dbn=dbn) if dbn is not None else None
    lavori = set()
    if elenco:
        q = (await scrittura.seleziona(dbn, Contratto)).where(solo_lavori(await colonne_presenti(dbn, Contratto)))
        lavori = {str(i) for i in await dbn.scalars(q.with_only_columns(Contratto.id))}
    return [{"id": c["id"], "etichetta": c["etichetta"], "operatore": c["operatore"], "cig": c["cig"], "stato": c["stato"],
             "lavori": c["id"] in lavori,
             "modificabile": p.contratto_visibile(c["id"])} for c in elenco or []]  # fmt: skip


# --------------------------------------------------------------------------- fasi

@bp.get("/<int:contratto_id>/fasi")
@_scheda("fasi")
async def fasi(contratto_id: int):
    d = await _leggi(contratto_id)
    p = await _permessi()
    elenco, info = await _stato_fasi(d, await _lettere(d, p))
    return _testata(d) | {"fasi": [f.come_dict() for f in elenco], "riepilogo": S.riepilogo(elenco), "avvisi": info["avvisi"],
                          "cartella_trovata": info["cartella_trovata"], "modificabile": p.contratto_visibile(d.id)}  # fmt: skip


@bp.get("/<int:contratto_id>/fasi/<codice>")
@_scheda("fasi")
async def dettaglio_fase(contratto_id: int, codice: str):
    return await _dettaglio_fase(await _leggi(contratto_id), codice)


async def _dettaglio_fase(d: Dati, codice: str) -> dict[str, Any]:
    p = await _permessi()
    lettere = await _lettere(d, p)
    elenco, info = await _stato_fasi(d, lettere)
    f = next((x for x in elenco if x.codice == codice), None)
    if f is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fase non trovata")
    propri = p.modalita == rd.TUTTI or p.contratto_visibile(d.id)
    return {"fase": f.come_dict(), "documenti": [{"percorso": x, "nome": x.split("/")[-1], "sottocartella": "/".join(x.split("/")[1:-1]) or None,
                                                  "modificato_il": date.fromtimestamp(t).isoformat()} for c, x, t in info["documenti"] if c == codice],
            "atti": [{"id": b.id, "oggetto": (b.oggetto or "").strip() or b.tipologia_atto, "data": _iso(b.data_adozione_prevista or b.created_at.date()),
                      "apribile": propri or b.owner_id == utente().id} for b, x in await _atti(d) if x == codice],
            "corrispondenza": [r for r in lettere if any((x["fase"] or "")[:2] == codice for x in r["documenti"])]}  # fmt: skip


class SceltaFase(BaseModel):
    necessaria: bool | None = None
    completata: bool | None = None
    motivo: str | None = Field(None, max_length=1000)


@bp.put("/<int:contratto_id>/fasi/<codice>")
@_scheda("fasi", G.USA)
async def scegli_fase(contratto_id: int, codice: str):
    """Sostituisce la scelta sulla fase (tutti i campi vuoti = torna alla regola). Cambiare la necessità chiede il motivo."""
    dati = corpo(SceltaFase)
    d = await _leggi(contratto_id, scrivi=True)
    if codice not in {f.codice for f in await aa.fasi_ente(db(), ente_id())}:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fase non trovata")
    motivo = (dati.motivo or "").strip() or None
    if dati.necessaria is not None and motivo is None:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scrivi il motivo: resta agli atti del procedimento")
    F, sessione = M.ProcedimentoFase, db()
    riga = await sessione.scalar(select(F).where(F.ente_id == ente_id(), F.contratto_id == d.id, F.fase == codice))
    if dati.necessaria is None and dati.completata is None:
        if riga is not None:
            await sessione.delete(riga)
    else:
        if riga is None:
            riga = F(ente_id=ente_id(), contratto_id=d.id, fase=codice)
            sessione.add(riga)
        riga.necessaria, riga.completata, riga.motivo, riga.modificato_da = dati.necessaria, dati.completata, motivo, utente().username[:100]
    audit(sessione, utente(), "procedimento", d.id, "FASE", {"fase": codice, "necessaria": dati.necessaria, "completata": dati.completata})
    await sessione.commit()
    return await _dettaglio_fase(d, codice)


@bp.post("/<int:contratto_id>/fasi/<codice>/cartella")
@_scheda("fasi", G.USA)
async def crea_cartella(contratto_id: int, codice: str):
    d = await _leggi(contratto_id, scrivi=True)
    f = next((f for f in await aa.fasi_ente(db(), ente_id()) if f.codice == codice), None)
    if f is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fase non trovata")
    cartella, avviso = await _cartella(d)
    if cartella is None:
        raise ErroreApi(HTTPStatus.CONFLICT, avviso or "Cartella del contratto non trovata")
    try:
        await asyncio.to_thread((cartella / f.nome_sottocartella).mkdir, exist_ok=True)
    except OSError as e:
        raise ErroreApi(HTTPStatus.CONFLICT, "La cartella non si può creare: controllare i permessi della condivisione") from e
    audit(db(), utente(), "procedimento", d.id, "CREA_CARTELLA", {"fase": codice})
    await db().commit()
    return {"creata": f.nome_sottocartella}, HTTPStatus.CREATED


# --------------------------------------------------------------------------- attività e file

@bp.get("/<int:contratto_id>/attivita")
@_scheda("attivita")
async def attivita(contratto_id: int):
    d = await _leggi(contratto_id)
    p = await _permessi()
    lettere = await _lettere(d, p)
    elenco, info = await _stato_fasi(d, lettere)
    candidati = await candidati_contratto(db_dati(), db(), ente_id(), d.c)
    avvisi = list(info["avvisi"])
    file_lettere: dict[str, int] = {}
    if info["cartella"] is not None:
        documenti, altri = await asyncio.to_thread(CR.documenti_cartella, info["cartella"])
        candidati += documenti
        avvisi += [a for a in altri if not a.startswith("Cartelle non nell'elenco")]
        if lettere:  # i percorsi in corrispondenza_documenti partono dalla radice CONTRATTI
            radice = await aa.percorso(db(), aa.CHIAVE_CONTRATTI, ente_id()) or aa.radice_contratti()
            prefisso = info["cartella"].relative_to(radice).as_posix() + "/" if radice and aa.dentro(info["cartella"], [radice]) else ""
            righe = await db().execute(select(CM.CorrispondenzaDocumento.percorso, CM.CorrispondenzaDocumento.corrispondenza_id).where(
                CM.CorrispondenzaDocumento.corrispondenza_id.in_([r["id"] for r in lettere])))  # fmt: skip
            file_lettere = {x.removeprefix(prefisso): i for x, i in righe.all()}
    eventi = CR.costruisci(candidati)["eventi"]
    if not p.contratto_visibile(d.id):
        avvisi.append("La corrispondenza si vede solo per i propri contratti.")
    return _testata(d) | {"attivita": S.attivita(eventi, lettere, file_lettere), "fasi": [f.come_dict() for f in elenco],
                          "riepilogo": S.riepilogo(elenco), "avvisi": avvisi}  # fmt: skip


@bp.get("/<int:contratto_id>/file")
@richiede_voce("procedimento", G.MOSTRA)
async def file(contratto_id: int):
    from routers.corrispondenza import _nome_ascii

    d = await _leggi(contratto_id)
    try:
        relativo = aa.sottocartella_sicura(request.args.get("percorso"))
    except aa.CartellaNonValida as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    cartella, _ = await _cartella(d)
    pieno = cartella / relativo if cartella is not None and relativo.parts else None
    if pieno is None or not pieno.is_file() or pieno.is_symlink() or not aa.dentro(pieno, [cartella]):
        raise _non_trovato("Documento")
    contenuto = await asyncio.to_thread(pieno.read_bytes)
    pdf = contenuto[:1024].lstrip().startswith(b"%PDF-")
    if not pdf:  # uno scaricamento chiede «Usa»: con «Mostra» si guarda soltanto
        await verifica_voce(("procedimento.fasi", "procedimento.attivita"), G.USA)
    audit(db(), utente(), "procedimento", d.id, "APRE_FILE", {})
    await db().commit()
    return allegato(contenuto, "application/pdf" if pdf else mimetypes.guess_type(pieno.name)[0] or "application/octet-stream", _nome_ascii(pieno.name), in_linea=pdf)


# --------------------------------------------------------------------------- riepilogo economico

async def _incarichi(d: Dati) -> list[dict[str, Any]]:
    """Ruoli che servono il contratto, con il contratto dell'incarico."""
    dbn = db_dati()
    if not await ha_colonna(dbn, Ruolo, "contratto_servito_id"):
        return []
    ruoli = list(await dbn.scalars((await scrittura.seleziona(dbn, Ruolo)).where(Ruolo.contratto_servito_id == d.c.id).order_by(Ruolo.id)))
    ids = {r.contratto_id for r in ruoli if r.contratto_id}
    contratti = {c.id: c for c in await dbn.scalars((await scrittura.seleziona(dbn, Contratto, anche_chiusi=True)).where(Contratto.id.in_(ids)))} if ids else {}
    ids_op = {c.operatore_id for c in contratti.values() if c.operatore_id}
    operatori = {o.id: o.denominazione for o in await dbn.scalars((await scrittura.seleziona(dbn, Operatore, anche_chiusi=True)).where(Operatore.id.in_(ids_op)))} if ids_op else {}
    righe = []
    for r in ruoli:
        c = contratti.get(r.contratto_id)
        compenso = r.compenso if r.compenso is not None else c.importo if c is not None else None
        righe.append({"id": r.id, "tipo_ruolo": r.tipo_ruolo, "titolo": r.titolo, "nome": (operatori.get(c.operatore_id) if c else None) or r.collega_nome or r.titolo,
                      "interno": c is None and bool(r.collega_nome), "contratto_id": str(c.id) if c else None, "contratto": c.codice if c else None,
                      "oggetto": c.titolo if c else None, "stato": c.stato if c else r.stato, "data_inizio": _iso(r.data_inizio), "data_fine": _iso(r.data_fine),
                      "compenso": float(compenso) if compenso is not None else None, "importo_dal_contratto": r.compenso is None and c is not None})  # fmt: skip
    return righe


async def _economico(d: Dati) -> dict[str, Any]:
    V = M.ProcedimentoVoce
    manuali = [{"id": v.id, "tipo": v.tipo, "data": _iso(v.data), "numero": v.numero, "descrizione": v.descrizione, "importo": v.importo, "bozza_id": None}
               for v in await db().scalars(select(V).where(V.ente_id == ente_id(), V.contratto_id == d.id).order_by(V.data, V.id))]  # fmt: skip
    da_atti = EC.voci_da_atti([{"id": b.id, "oggetto": b.oggetto or b.tipologia_atto, "valori": valori_atto(b.risposte_json, b.valori_json)} for b, _ in await _atti(d)])
    EC.senza_doppioni(manuali, da_atti)
    ordini = [o.importo for o in await db().scalars(select(OrdineLavoro).where(OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id == d.c.id))
              if (o.stato or "emesso") != "annullato" and o.importo is not None]  # fmt: skip
    incarichi = await _incarichi(d) if d.lavori else []
    # un incarico con più ruoli sullo stesso contratto conta una volta
    unici: dict[Any, Decimal | None] = {}
    for x in incarichi:
        if not x["interno"]:
            chiave = x["contratto_id"] if x["importo_dal_contratto"] else f"ruolo {x['id']}"
            unici[chiave] = Decimal(str(x["compenso"])) if x["compenso"] is not None else None
    campi = {k: d[k] for k in ("importo_base", "importo", "importo_sicurezza", "importo_manodopera", "importo_opzioni", "importo_incentivi", "iva_percentuale")}
    r = EC.riepilogo(campi, manuali + da_atti, ordinato=sum(ordini, Decimal(0)) if ordini else None, incarichi=list(unici.values()),
                     importo_finale=d.dati.importo_finale if d.dati else None)  # fmt: skip
    voci = [v | {"importo": float(v["importo"]), "doppia": bool(v.get("doppia")), "etichetta": M.TIPI_VOCE[v["tipo"]]} for v in manuali + da_atti]
    return {"riepilogo": r, "voci": sorted(voci, key=lambda v: (v["data"] is None, str(v["data"] or ""))), "incarichi": incarichi}


@bp.get("/<int:contratto_id>/economico")
@richiede_voce(RIEPILOGO, G.MOSTRA)
async def economico(contratto_id: int):
    d = await _leggi(contratto_id)
    return _testata(d) | await _economico(d) | {"tipi": [{"codice": k, "nome": v} for k, v in M.TIPI_VOCE.items()],
                                                "modificabile": (await _permessi()).contratto_visibile(d.id)}  # fmt: skip


class VoceIn(BaseModel):
    tipo: Literal["variante", "modifica", "opzione", "sal", "pagamento", "anticipazione", "revisione_prezzi", "penale", "altro"]
    importo: Decimal = Field(max_digits=16, decimal_places=2)
    data: date | None = None
    numero: str | None = Field(None, max_length=40)
    descrizione: str | None = Field(None, max_length=300)


@bp.post("/<int:contratto_id>/economico/voci")
@richiede_voce(RIEPILOGO, G.USA)
async def nuova_voce(contratto_id: int):
    dati = corpo(VoceIn)
    d = await _leggi(contratto_id, scrivi=True)
    if dati.importo == 0 or (dati.importo < 0 and dati.tipo not in ("variante", "modifica", "revisione_prezzi")):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Importo non valido: negativo solo per varianti, modifiche e revisione prezzi in diminuzione")
    v = M.ProcedimentoVoce(ente_id=ente_id(), contratto_id=d.id, modificato_da=utente().username[:100], **dati.model_dump())
    db().add(v)
    audit(db(), utente(), "procedimento", d.id, "VOCE_ECONOMICA", {"tipo": dati.tipo})
    await db().commit()
    return await _economico(d), HTTPStatus.CREATED


@bp.delete("/<int:contratto_id>/economico/voci/<int:voce_id>")
@richiede_voce(RIEPILOGO, G.USA)
async def togli_voce(contratto_id: int, voce_id: int):
    d = await _leggi(contratto_id, scrivi=True)
    v = await db().get(M.ProcedimentoVoce, voce_id)
    if v is None or v.ente_id != ente_id() or v.contratto_id != d.id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Voce non trovata")
    await db().delete(v)
    audit(db(), utente(), "procedimento", d.id, "TOGLIE_VOCE", {"tipo": v.tipo, "importo": str(v.importo), "data": _iso(v.data)})
    await db().commit()
    return nessun_contenuto()


# --------------------------------------------------------------------------- CRE e collaudo

async def _date_proposte(d: Dati, cartella: Path | None) -> dict[str, dict[str, Any]]:
    """Consegna e ultimazione trovate nei documenti, con la fonte: proposte, non scritte."""
    candidati = await candidati_contratto(db_dati(), db(), ente_id(), d.c)
    if cartella is not None:
        candidati += (await asyncio.to_thread(CR.documenti_cartella, cartella))[0]
    proposte = {}
    for e in CR.unisci(candidati):
        campo = {"inizio": "data_consegna", "ultimazione": "data_ultimazione", "cre": "data_certificato", "collaudo": "data_certificato"}.get(e.tipo)
        if campo and e.data.precisione == "giorno" and campo not in proposte:
            proposte[campo] = {"data": e.data.iso(), "fonte": "dati del contratto" if e.fonti[0].tipo == "campo" else e.fonti[0].etichetta, "conflitto": bool(e.conflitto)}
    return proposte


def _controlli(d: Dati, fasi: list[S.Fase], economia: dict[str, Any], cert: R.Certificato | None) -> list[dict[str, Any]]:
    """Che cosa serve prima del certificato: esito True, False o None (da guardare)."""
    per = {f.codice: f for f in fasi}

    def fatta(c: str) -> bool:
        return c in per and per[c].stato == S.FATTA

    r, x = economia["riepilogo"], d.dati
    righe = [("Contratto firmato", fatta("29"), "Fase 29")]
    if d.lavori:
        righe += [("Verbale di consegna", fatta("47"), "Fase 47"), ("Data di consegna", bool(x and x.data_consegna), "Dati per il certificato")]
    righe += [("Data di ultimazione", bool(x and x.data_ultimazione), "Dati per il certificato")]
    if d.lavori:
        righe += [("Certificato di ultimazione", fatta("54"), "Fase 54"), ("Contabilità in cartella", fatta("49"), "Fase 49"),
                  ("Conto finale: importo finale", bool(x and x.importo_finale is not None), "Dati per il certificato")]  # fmt: skip
        for codice, nome in (("DLL", "Direttore dei lavori"), ("COLL", "Collaudatore")):
            if codice == "COLL" and (cert is None or cert.tipo != R.COLLAUDO):
                continue
            c = any(tipi_ruolo.chiave(i["tipo_ruolo"]) in _chiavi_ruolo(codice) for i in economia["incarichi"]) or (codice == "DLL" and bool(d["dec_nome"]))
            righe.append((nome, c, "Scheda Collegamenti"))
    for codice, nome in (("53", "Sospensioni: verbali di ripresa"), ("51", "Subappalti: contabilità e certificati"), ("58", "Dichiarazioni di conformità e disegni finali")):
        if codice in per and (per[codice].documenti or codice == "58"):
            righe.append((nome, None if per[codice].documenti else (False if d.lavori else None), f"Fase {codice}: controllare"))
    if r["contabilizzato"] is not None and r["importo_aggiornato"] is not None:
        righe.append(("Contabilizzato entro l'importo aggiornato", r["contabilizzato"] <= r["importo_aggiornato"], "Riepilogo"))
    return [{"nome": n, "esito": e, "dove": w} for n, e, w in righe]


def _chiavi_ruolo(codice: str) -> set[str]:
    t = next(t for t in tipi_ruolo.RIFERIMENTO if t.codice == codice)
    return {tipi_ruolo.chiave(x) for x in (t.codice, t.nome, *t.alias)}


async def _certificato(d: Dati) -> dict[str, Any]:
    cert = d.certificato()
    dovuto = R.certificato(d.affidamento, d.dati.esclusioni if d.dati else None)
    fasi, info = await _stato_fasi(d, [])
    economia = await _economico(d)
    x = d.dati
    fase_scelta = cert.fase if cert else None
    fasi_cert = {f.codice: f for f in await aa.fasi_ente(db(), ente_id()) if f.codice in ("91", "95")}
    modelli = []
    for m in await db().scalars(select(ModelloAtto).where(ModelloAtto.ente_id == ente_id(), ModelloAtto.attivo.is_(True)).order_by(ModelloAtto.titolo)):
        sue = [c for c in ((m.definizione_json or {}).get("classificazione") or {}).get("fasi") or [] if c in fasi_cert]
        if sue:
            modelli.append({"id": m.id, "codice": m.codice, "titolo": m.titolo, "fase": sue[0], "fase_id": fasi_cert[sue[0]].id, "adatto": fase_scelta in sue if fase_scelta else True})
    scade = R.scadenza(cert, x.data_ultimazione if x else None) if cert else None
    tempo = None
    if x and x.data_consegna and x.data_ultimazione and d["durata_giorni"]:
        effettivi = (x.data_ultimazione - x.data_consegna).days - (x.giorni_sospensione or 0)
        concessi = d["durata_giorni"] + (x.giorni_proroga or 0)
        tempo = {"effettivi": effettivi, "concessi": concessi, "ritardo": max(0, effettivi - concessi)}
    return _testata(d) | {
        "certificato": None if cert is None else {"tipo": cert.tipo, "nome": R.NOMI_CERTIFICATO[cert.tipo], "motivo": cert.motivo, "riferimento": cert.riferimento,
                                                  "chi": cert.chi, "termine": cert.termine, "scadenza": _iso(scade), "fase": cert.fase},
        "scelta_ammessa": bool(dovuto and dovuto.tipo == R.CRE), "esclusioni_richieste": bool(dovuto and d.lavori and d.affidamento.codice == R.C36 and d.affidamento.importo is not None
                                                                                          and 1_000_000 < d.affidamento.importo < R.soglia(R.LAVORI, d.affidamento.data)),
        "esclusioni": [{"chiave": k, "testo": t, "valore": ((x.esclusioni if x else None) or {}).get(k)} for k, t in R.ESCLUSIONI_CRE],
        "dati": {k: _iso(getattr(x, k)) if k.startswith("data_") else getattr(x, k) for k in ("data_consegna", "data_ultimazione", "data_certificato", "giorni_sospensione", "giorni_proroga")} if x
                else {}, "importo_finale": float(x.importo_finale) if x and x.importo_finale is not None else None, "tipo_scelto": x.tipo_certificato if x else None,
        "proposte": await _date_proposte(d, info["cartella"]), "tempo": tempo, "controlli": _controlli(d, fasi, economia, cert), "economico": economia["riepilogo"],
        "modelli": modelli, "bozze": [{"id": b.id, "oggetto": (b.oggetto or "").strip() or b.tipologia_atto, "fase": f, "data": _iso(b.updated_at or b.created_at)} for b, f in await _atti(d) if f in ("91", "95")],
        "modificabile": (await _permessi()).contratto_visibile(d.id),
    }  # fmt: skip


@bp.get("/<int:contratto_id>/certificato")
@_scheda("certificato")
async def certificato(contratto_id: int):
    return await _certificato(await _leggi(contratto_id))


class CertificatoIn(BaseModel):
    data_consegna: date | None = None
    data_ultimazione: date | None = None
    data_certificato: date | None = None
    giorni_sospensione: int | None = Field(None, ge=0, le=20000)
    giorni_proroga: int | None = Field(None, ge=0, le=20000)
    importo_finale: Decimal | None = Field(None, ge=0, max_digits=16, decimal_places=2)
    tipo_certificato: Literal["cre", "collaudo", "verifica_conformita"] | None = None
    esclusioni: dict[str, bool] | None = None


@bp.put("/<int:contratto_id>/certificato")
@_scheda("certificato", G.USA)
async def salva_certificato(contratto_id: int):
    dati = corpo(CertificatoIn).model_dump(exclude_unset=True)
    d = await _leggi(contratto_id, scrivi=True)
    if set(dati.get("esclusioni") or {}) - {k for k, _ in R.ESCLUSIONI_CRE}:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Caso non previsto")
    if d.dati is None:
        d.dati = M.ProcedimentoDati(ente_id=ente_id(), contratto_id=d.id)
        db().add(d.dati)
    for k, v in dati.items():
        setattr(d.dati, k, v)
    if d.dati.data_consegna and d.dati.data_ultimazione and d.dati.data_ultimazione < d.dati.data_consegna:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "L'ultimazione è prima della consegna")
    if d.dati.data_certificato and d.dati.data_ultimazione and d.dati.data_certificato < d.dati.data_ultimazione:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il certificato è prima dell'ultimazione")
    d.dati.modificato_da = utente().username[:100]
    audit(db(), utente(), "procedimento", d.id, "CERTIFICATO", {"campi": sorted(dati)})
    await db().commit()
    return await _certificato(await _leggi(contratto_id))


# --------------------------------------------------------------------------- collegamenti (ruoli professionali)

async def _collegamenti(d: Dati) -> dict[str, Any]:
    dbn = db_dati()
    risposta = _testata(d) | {"lavori": d.lavori, "modificabile": (await _permessi()).contratto_visibile(d.id)}
    if not d.lavori:  # incarico o servizio: i lavori che serve
        serviti = []
        if await ha_colonna(dbn, Ruolo, "contratto_servito_id"):
            ruoli = list(await dbn.scalars((await scrittura.seleziona(dbn, Ruolo)).where(Ruolo.contratto_id == d.c.id, Ruolo.contratto_servito_id.is_not(None))))
            ids = {r.contratto_servito_id for r in ruoli}
            cc = {c.id: c for c in await dbn.scalars((await scrittura.seleziona(dbn, Contratto, anche_chiusi=True)).where(Contratto.id.in_(ids)))} if ids else {}
            serviti = [{"id": r.id, "tipo_ruolo": r.tipo_ruolo, "contratto_id": str(r.contratto_servito_id), "contratto": cc[r.contratto_servito_id].codice,
                        "oggetto": cc[r.contratto_servito_id].titolo} for r in ruoli if r.contratto_servito_id in cc]  # fmt: skip
        return risposta | {"serviti": serviti, "ruoli": []}
    incarichi = await _incarichi(d)
    regole = R.ruoli_dei_lavori(d.affidamento, d.dati.esclusioni if d.dati else None)
    if (cert := d.certificato()) is not None and cert.tipo == R.COLLAUDO and regole["COLL"].esito != R.NECESSARIA:
        regole["COLL"] = R.Regola(R.NECESSARIA, "L'ente ha scelto il collaudo", cert.riferimento)
    usati: set[int] = set()
    ruoli = []
    for t in tipi_ruolo.RIFERIMENTO:
        if t.codice in ("IMP", "RUP", "DEC"):
            continue
        chiavi = _chiavi_ruolo(t.codice)
        suoi = [i for i in incarichi if tipi_ruolo.chiave(i["tipo_ruolo"]) in chiavi]
        usati |= {i["id"] for i in suoi}
        nome_scritto = {"DLL": d["dec_nome"], "CSE": d["cse_nome"]}.get(t.codice)
        ruoli.append({"codice": t.codice, "nome": t.nome, "regola": regole[t.codice].come_dict() if t.codice in regole else
                      R.Regola(R.SECONDO_CASI, "Se il direttore dei lavori ha un ufficio", "").come_dict(), "incarichi": suoi, "nel_contratto": nome_scritto})  # fmt: skip
    altri = [i for i in incarichi if i["id"] not in usati]
    for nome in dict.fromkeys(i["tipo_ruolo"] or "Altro" for i in altri):
        ruoli.append({"codice": None, "nome": nome, "regola": R.Regola(R.SECONDO_CASI, "").come_dict(),
                      "incarichi": [i for i in altri if (i["tipo_ruolo"] or "Altro") == nome], "nel_contratto": None})  # fmt: skip
    voci, _ = await tipi_ruolo.elenco(dbn)
    return risposta | {"ruoli": ruoli, "serviti": [], "tipi": tipi_ruolo.nomi(voci)}


@bp.get("/<int:contratto_id>/collegamenti")
@_scheda("collegamenti")
async def collegamenti(contratto_id: int):
    return await _collegamenti(await _leggi(contratto_id))


@bp.get("/<int:contratto_id>/collegamenti/candidati")
@_scheda("collegamenti")
async def candidati(contratto_id: int):
    """Incarichi professionali e servizi da collegare: prima quelli con lo stesso CUP, poi i più recenti."""
    d = await _leggi(contratto_id)
    dbn = db_dati()
    q = (await scrittura.seleziona(dbn, Contratto)).where(Contratto.id != d.c.id, or_(Contratto.categoria.in_(("I", "E", "S")), *(
        [Contratto.natura.in_(("servizi", "servizi_intellettuali"))] if "natura" in d.colonne else [])))  # fmt: skip
    operatori = {o.id: o.denominazione for o in await dbn.scalars(await scrittura.seleziona(dbn, Operatore, anche_chiusi=True))}
    parole = (request.args.get("q") or "").casefold().split()[:6]
    cup = (d.c.cup or "").strip().upper()
    trovati = []
    for c in await dbn.scalars(q):
        nome = operatori.get(c.operatore_id)
        testo = " ".join(str(x) for x in (c.codice, c.titolo, nome, c.cig, c.cup) if x).casefold()
        if all(x in testo for x in parole):
            stesso = bool(cup) and (c.cup or "").strip().upper() == cup
            trovati.append({"id": str(c.id), "codice": c.codice, "oggetto": c.titolo, "operatore": nome, "importo": float(c.importo) if c.importo is not None else None,
                            "anno": c.anno, "professionale": servizio_professionale(None, c.categoria), "stesso_cup": stesso})  # fmt: skip
    trovati.sort(key=lambda x: (not x["stesso_cup"], not x["professionale"], -(x["anno"] or 0), x["codice"] or ""))
    return trovati[:60]


class CollegamentoIn(BaseModel):
    tipo_ruolo: str = Field(min_length=2, max_length=100)
    contratto_id: int | None = None  # l'incarico
    collega: str | None = Field(None, max_length=100)  # oppure un dipendente
    data_inizio: date | None = None
    data_fine: date | None = None
    compenso: Decimal | None = Field(None, ge=0, max_digits=14, decimal_places=2)


@bp.post("/<int:contratto_id>/collegamenti")
@_scheda("collegamenti", G.USA)
async def collega(contratto_id: int):
    dati = corpo(CollegamentoIn)
    d = await _leggi(contratto_id, scrivi=True)
    if not d.lavori:
        raise ErroreApi(HTTPStatus.CONFLICT, "I ruoli professionali si collegano ai contratti di lavori: apri il contratto dei lavori")
    dbn = db_dati()
    if not await ha_colonna(dbn, Ruolo, "contratto_servito_id"):
        raise ErroreApi(HTTPStatus.CONFLICT, "Manca la migrazione v8 dell'archivio dei ruoli")
    collega_nome = (dati.collega or "").strip() or None
    if (dati.contratto_id is None) == (collega_nome is None):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli un incarico oppure scrivi il nome di un dipendente")
    if dati.data_inizio and dati.data_fine and dati.data_fine < dati.data_inizio:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La fine è prima dell'inizio")
    titolo = collega_nome
    if dati.contratto_id is not None:
        c = await scrittura.leggi(dbn, Contratto, dati.contratto_id, anche_chiusi=False)
        if c is None or c.id == d.c.id:
            raise _non_trovato("Incarico")
        o = await scrittura.leggi(dbn, Operatore, c.operatore_id) if c.operatore_id else None
        titolo = o.denominazione if o else c.titolo
    esistenti = (await scrittura.seleziona(dbn, Ruolo)).where(Ruolo.contratto_servito_id == d.c.id, Ruolo.tipo_ruolo == dati.tipo_ruolo)
    esistenti = esistenti.where(Ruolo.contratto_id == dati.contratto_id) if dati.contratto_id is not None else esistenti.where(Ruolo.collega_nome == collega_nome)
    if (await dbn.scalars(esistenti.limit(1))).first() is not None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Questo collegamento c'è già")
    nuovo = await scrittura.inserisci(dbn, Ruolo, utente().username, {
        "titolo": f"{dati.tipo_ruolo} – {titolo}"[:255], "tipo_ruolo": dati.tipo_ruolo, "contratto_id": dati.contratto_id, "contratto_servito_id": d.c.id,
        "collega_nome": collega_nome, "data_inizio": dati.data_inizio, "data_fine": dati.data_fine, "compenso": dati.compenso})  # fmt: skip
    audit(db(), utente(), "contratti.ruoli", str(nuovo), "CREA", {"contratto_id": d.c.id, "da": "procedimento"})
    await dbn.commit()
    await db().commit()
    return await _collegamenti(await _leggi(contratto_id)), HTTPStatus.CREATED


@bp.delete("/<int:contratto_id>/collegamenti/<int:ruolo_id>")
@_scheda("collegamenti", G.USA)
async def scollega(contratto_id: int, ruolo_id: int):
    d = await _leggi(contratto_id, scrivi=True)
    dbn = db_dati()
    r = await scrittura.leggi(dbn, Ruolo, ruolo_id, anche_chiusi=False) if await ha_colonna(dbn, Ruolo, "contratto_servito_id") else None
    if r is None or r.contratto_servito_id != d.c.id:
        raise _non_trovato("Collegamento")
    scrittura.chiudi(r, utente().username)  # non si cancella: resta nello storico
    audit(db(), utente(), "contratti.ruoli", str(ruolo_id), "CHIUDE", {"da": "procedimento"})
    await dbn.commit()
    await db().commit()
    return nessun_contenuto()
