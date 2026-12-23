"""AURA - Atti: fasi del contratto e dati per "I miei atti" (progettazione/aura_atti.md).

- Fasi 00-99 v06 (sottocartelle della cartella del contratto, common/fasi_contratti.py): le vedono tutti gli utenti della
  redazione, le modifica l'amministratore. Ogni fase ha il suo gruppo di primo livello
  (`gruppo`, solo per la presentazione: GRUPPI_FASI di common/atti_aura.py, /fasi/gruppi).
- Filtro per RUP di "I miei atti" (/atti/filtro-rup): chi lo può cambiare lo decide il server.
- Contratti, codici dei contratti pubblici (con quello vigente in una data) e percorsi
  dell'archivio, per la scelta in "Nuovo atto" e il filtro dell'elenco.
- Destinazione: la cartella in cui andrà il documento di un atto (contratto + fase, oppure
  percorso configurato + sottocartella per l'atto libero).

Le bozze (creazione, collocazione, salvataggio nella cartella) restano in routers/bozze.py.
"""

from __future__ import annotations

from datetime import date, datetime
from http import HTTPStatus

from common import atti_aura as aa
from common.models import Bozza, Fase
from flask import Blueprint
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from deps import (
    audit,
    autenticato,
    db,
    db_nocobase_ente,
    ente_id,
    impostazioni,
    solo_admin,
    utente,
)
from web import ErroreApi, corpo, nessun_contenuto, parametri

bp = Blueprint("atti", __name__, url_prefix="/api/v1")

# TODO(AURA gruppi): quando c'è api/src/auth/gruppi.py usare richiede_voce('atti', 'mostra'|'usa')


# --- fasi -----------------------------------------------------------------------------------


class FaseIn(BaseModel):
    codice: str
    nome: str = Field(min_length=1, max_length=150)
    nome_sottocartella: str | None = Field(default=None, max_length=200)
    descrizione: str | None = None
    ordine: int | None = None
    attiva: bool = True

    @field_validator("codice")
    @classmethod
    def _codice(cls, v: str) -> str:
        v = v.strip().zfill(2)
        if not aa.CODICE_FASE.match(v):
            raise ValueError("il codice della fase va da 00 a 99")
        return v

    @field_validator("nome_sottocartella")
    @classmethod
    def _sottocartella(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        if len(aa.sottocartella_sicura(v).parts) != 1:
            raise ValueError("la sottocartella è un solo nome, senza barre")
        return v.strip()


class FiltroFasi(BaseModel):
    tutte: bool = False


@bp.get("/fasi")
@autenticato()
async def elenco_fasi():
    tutte = parametri(FiltroFasi).tutte
    return [aa.fase_out(f) for f in await aa.fasi_ente(db(), ente_id(), anche_inattive=tutte)]


@bp.get("/fasi/gruppi")
@autenticato()
async def gruppi_fasi():
    """Gruppi di primo livello delle fasi (intervalli di codici), solo per la presentazione."""
    return aa.gruppi_fasi_out()


async def _fase(sessione, fase_id: str) -> Fase:
    f = await sessione.get(Fase, fase_id)
    if f is None or f.ente_id != ente_id():
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fase non trovata")
    return f


async def _codice_libero(sessione, codice: str, escludi: str | None = None) -> None:
    query = select(Fase.id).where(Fase.ente_id == ente_id(), Fase.codice == codice)
    if escludi:
        query = query.where(Fase.id != escludi)
    if await sessione.scalar(query):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Esiste già la fase {codice}")


@bp.post("/fasi")
@solo_admin
async def crea_fase():
    dati = corpo(FaseIn)
    sessione = db()
    await aa.fasi_ente(sessione, ente_id())  # l'elenco provvisorio prima della prima fase nuova
    await _codice_libero(sessione, dati.codice)
    f = Fase(
        ente_id=ente_id(), codice=dati.codice, nome=dati.nome.strip(),
        nome_sottocartella=dati.nome_sottocartella or aa.sottocartella_fase(dati.codice, dati.nome.strip()),
        descrizione=dati.descrizione, ordine=dati.ordine if dati.ordine is not None else int(dati.codice) * 10,
        attiva=dati.attiva, provvisoria=False,
    )  # fmt: skip
    sessione.add(f)
    await sessione.flush()
    audit(sessione, utente(), "fase", f.id, "CREATA", {"codice": f.codice})
    await sessione.commit()
    return aa.fase_out(f), HTTPStatus.CREATED


@bp.put("/fasi/<fase_id>")
@solo_admin
async def modifica_fase(fase_id: str):
    dati = corpo(FaseIn)
    sessione = db()
    f = await _fase(sessione, fase_id)
    await _codice_libero(sessione, dati.codice, escludi=f.id)
    f.codice = dati.codice
    f.nome = dati.nome.strip()
    f.nome_sottocartella = dati.nome_sottocartella or aa.sottocartella_fase(dati.codice, f.nome)
    f.descrizione = dati.descrizione
    if dati.ordine is not None:
        f.ordine = dati.ordine
    f.attiva = dati.attiva
    f.provvisoria = False  # confermata dall'amministratore
    audit(sessione, utente(), "fase", f.id, "MODIFICATA", {"codice": f.codice})
    await sessione.commit()
    return aa.fase_out(f)


@bp.post("/fasi/conferma")
@solo_admin
async def conferma_fasi():
    """L'elenco provvisorio va bene così: tutte le fasi diventano definitive."""
    sessione = db()
    for f in await aa.fasi_ente(sessione, ente_id(), anche_inattive=True):
        f.provvisoria = False
    audit(sessione, utente(), "fase", "tutte", "CONFERMATE")
    await sessione.commit()
    return [aa.fase_out(f) for f in await aa.fasi_ente(sessione, ente_id(), anche_inattive=True)]


@bp.delete("/fasi/<fase_id>")
@solo_admin
async def elimina_fase(fase_id: str):
    sessione = db()
    f = await _fase(sessione, fase_id)
    usata = await sessione.scalar(select(func.count()).select_from(Bozza).where(Bozza.fase_id == f.id))
    if usata:
        raise ErroreApi(HTTPStatus.CONFLICT, f"La fase è usata da {usata} atti: disattivala invece di eliminarla")
    await sessione.delete(f)
    audit(sessione, utente(), "fase", fase_id, "ELIMINATA", {"codice": f.codice})
    await sessione.commit()
    return nessun_contenuto()


# --- contratti, codici, percorsi ---------------------------------------------------------------


class FiltroContratti(BaseModel):
    q: str | None = None


@bp.get("/atti/contratti")
@autenticato()
async def elenco_contratti():
    """Contratti per il filtro e per "Nuovo atto"; `disponibili` false finché l'area
    Contratti non ha creato la tabella."""
    elenco = await contratti_nocobase(db(), parametri(FiltroContratti).q)
    return {"disponibili": elenco is not None, "contratti": elenco or []}


async def contratti_nocobase(sessione, q: str | None = None) -> list[dict] | None:
    """Contratti di NocoBase (None se l'ente non ne vede i dati o la tabella non c'è)."""
    dbn = db_nocobase_ente()
    if dbn is None:
        return None
    return await aa.contratti(sessione, ente_id(), q, dbn=dbn)


async def contratto_nocobase(sessione, contratto_id: str) -> dict | None:
    dbn = db_nocobase_ente()
    if dbn is None:
        return None
    return await aa.contratto(sessione, ente_id(), contratto_id, dbn=dbn)


@bp.get("/atti/filtro-rup")
@autenticato()
async def filtro_rup():
    """Filtro per RUP di "I miei atti" per l'utente corrente: modalità (tutti / rup / propri),
    se è bloccato, il RUP fisso e i RUP tra cui scegliere."""
    return (await aa.ambito_atti(db(), db_nocobase_ente(), utente())).out()


def _oggi() -> date:
    return datetime.now(impostazioni().tz).date()


class FiltroCodici(BaseModel):
    data: date | None = None


@bp.get("/atti/codici")
@autenticato()
async def elenco_codici():
    """Codici dei contratti pubblici e quello vigente nella data (predefinito: oggi)."""
    giorno = parametri(FiltroCodici).data or _oggi()
    elenco, da_tabella = await aa.codici(db(), ente_id(), dbn=db_nocobase_ente())
    vigente = aa.codice_vigente(elenco, giorno)
    return {"data": giorno.isoformat(), "da_tabella": da_tabella, "codici": elenco,
            "vigente_id": vigente and vigente["id"]}  # fmt: skip


@bp.get("/atti/percorsi")
@autenticato()
async def elenco_percorsi():
    """Percorsi dell'archivio tra cui scegliere la cartella dell'atto libero."""
    return await aa.percorsi_configurati(db(), ente_id())


class CartellaLibera(BaseModel):
    chiave: str = Field(min_length=1, max_length=100)
    sottocartella: str | None = Field(default=None, max_length=500)


class FiltroDestinazione(BaseModel):
    contratto_id: str | None = None
    ordine_id: str | None = None
    fase_id: str | None = None
    chiave: str | None = None
    sottocartella: str | None = None


async def ordine_dell_atto(sessione, contratto: dict, ordine_id: str | None):
    """L'ordine di lavoro a cui si collega l'atto (19/12/2026, contabilità per OdL): deve essere del
    contratto e dell'ente; nei contratti applicativi gli atti contabili seguono il contratto, quindi
    l'atto non si collega all'OdL (decisione dell'utente). None se non indicato."""
    from common.contratti import contabilita_odl as codl
    from common.contratti.modelli import OrdineLavoro

    if not ordine_id:
        return None
    o = await sessione.get(OrdineLavoro, ordine_id)
    if o is None or o.ente_id != ente_id() or str(o.contratto_id) != str(contratto["id"]):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Ordine di lavoro inesistente o di un altro contratto")
    if not codl.contabilita_per_odl(contratto.get("tipo")):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nei contratti applicativi SAL e certificati di pagamento seguono "
                                                         "il contratto: l'atto non si collega all'ordine di lavoro")
    return o


async def destinazione(sessione, contratto_id: str | None, fase_id: str | None,
                       cartella: CartellaLibera | None, ordine_id: str | None = None) -> tuple[str | None, str | None]:  # fmt: skip
    """(cartella assoluta, motivo se non determinabile). Contratto: cartella del contratto più
    sottocartella della fase (con l'OdL e la fase della contabilità 49: più la sottocartella «OdL NN»,
    19/12/2026); libero: percorso configurato più sottocartella. Solleva ErroreApi per dati incoerenti."""
    fase = await _fase(sessione, fase_id) if fase_id else None
    radici = await aa.radici_consentite(sessione, ente_id())
    if contratto_id:
        c = await contratto_nocobase(sessione, contratto_id)
        if c is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Contratto inesistente")
        try:
            base = await aa.cartella_contratto(sessione, c, ente_id())
        except aa.CartellaNonValida as e:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Cartella del contratto non valida: {e}") from e
        if base is None:
            return None, "Il contratto non ha una cartella nell'archivio (percorso_cartella): indicala in Contratti"
        if fase is None:
            return None, "Scegli la fase: il documento va nella sua sottocartella"
        cartella_finale = base / aa.sottocartella_sicura(fase.nome_sottocartella)
        ordine = await ordine_dell_atto(sessione, c, ordine_id)
        if ordine is not None and fase.codice == "49":  # common/contratti/contabilita_odl.CODICE_FASE_CONTABILITA
            from common.contratti.odl import cartella_odl

            cartella_finale = cartella_finale / cartella_odl(ordine.numero)
    elif cartella is not None:
        base = await aa.percorso(sessione, cartella.chiave, ente_id())
        if base is None:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Percorso non configurato: {cartella.chiave}")
        try:
            cartella_finale = base / aa.sottocartella_sicura(cartella.sottocartella)
        except aa.CartellaNonValida as e:
            raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e
    else:
        return None, "Atto libero: scegli la cartella in cui salvarlo"
    if not aa.dentro(cartella_finale, radici):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La cartella è fuori dall'archivio")
    return str(cartella_finale), None


class FiltroOrdini(BaseModel):
    contratto_id: str


@bp.get("/atti/ordini")
@autenticato()
async def ordini_del_contratto():
    """Ordini di lavoro a cui si può collegare un atto del contratto (19/12/2026): solo dove l'OdL ha
    contabilità propria (non nei contratti applicativi: lì `contabilita_per_odl` è falso e l'elenco vuoto)."""
    from common.contratti import contabilita_odl as codl
    from common.contratti.modelli import OrdineLavoro
    from common.contratti.odl import nome_odl

    q = parametri(FiltroOrdini)
    c = await contratto_nocobase(db(), q.contratto_id)
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto inesistente")
    if not codl.contabilita_per_odl(c.get("tipo")):
        return {"contabilita_per_odl": False, "ordini": []}
    righe = await db().scalars(select(OrdineLavoro).where(
        OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id == int(c["id"])).order_by(OrdineLavoro.numero))
    return {"contabilita_per_odl": True,
            "ordini": [{"id": o.id, "numero": o.numero, "nome": nome_odl(c.get("codice"), o.numero), "oggetto": o.oggetto,
                        "stato": o.stato} for o in righe]}  # fmt: skip


class FiltroDichiaranti(BaseModel):
    contratto_id: str


@bp.get("/atti/dichiaranti")
@autenticato()
async def dichiaranti_del_contratto():
    """Chi può firmare la dichiarazione di conflitto di interessi del contratto (23/12/2026): RUP, DEC o DL, CSE; chi ha
    più ruoli compare una volta con tutti i suoi ruoli. Solo nome e ruoli, nessun dato dell'anagrafica."""
    from precompilazione import dichiaranti

    q = parametri(FiltroDichiaranti)
    return [{"sigla": p.sigla(), "ruoli": p.ruoli, "nome": p.nome or p.email, "esterno": p.esterno if noto else None}
            for p, noto in await dichiaranti(db(), q.contratto_id)]  # fmt: skip


@bp.get("/atti/destinazione")
@autenticato()
async def anteprima_destinazione():
    q = parametri(FiltroDestinazione)
    cartella = CartellaLibera(chiave=q.chiave, sottocartella=q.sottocartella) if q.chiave else None
    percorso, motivo = await destinazione(db(), q.contratto_id, q.fase_id, cartella, q.ordine_id)
    return {"percorso": percorso, "motivo": motivo}
