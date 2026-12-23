"""AURA, «Nuovo atto»: raccoglie i dati già presenti nel database per l'atto che si sta creando (23/12/2026).

- [raccogli]: contratto, accordo quadro, operatore, modulo del RUP, anagrafica del RUP e unità operativa, per le
  regole di common/contratti/precompilazione.py;
- [altri_atti]: risposte e valori degli altri atti dello stesso contratto, solo quelli che l'utente può vedere;
- [dichiaranti]: le persone che dichiarano l'assenza di conflitti di interessi (RUP, DEC o DL, CSE), con tutti i loro
  ruoli, e [compila_dichiarante] con i dati di quella scelta.
"""

from __future__ import annotations

from typing import Any

from common.contratti import dichiarazioni as D
from common.contratti import famiglia
from common.contratti import precompilazione as PC
from common.contratti import rup_anagrafica as RA
from common.contratti import unita as UO
from common.contratti.modelli import PropostaContratto
from common.models import Bozza, Struttura, User
from common.nocobase import scrittura
from common.nocobase.db import colonne_presenti
from common.nocobase.modelli import Contratto, Operatore, TipoContratto
from sqlalchemy import func, select

import ambito_bozze as ab
from deps import db_nocobase_ente, ente_id, risorse, utente

DOMANDE_RUOLI = ("ruoli", "dichiarante_ruolo")
MASSIMO_ALTRI_ATTI = 30


async def _riga(modello, id_: int | None) -> dict[str, Any]:
    """La riga come dizionario delle sole colonne presenti nel database ({} se non c'è)."""
    dbn = db_nocobase_ente()
    if dbn is None or id_ is None:
        return {}
    r = await scrittura.leggi(dbn, modello, id_)
    return {k: getattr(r, k) for k in await colonne_presenti(dbn, modello)} if r is not None else {}


async def _contratto(contratto_id: str) -> dict[str, Any]:
    try:
        return await _riga(Contratto, int(contratto_id))
    except ValueError:
        return {}


async def _modulo_rup(sessione, contratto: dict[str, Any]) -> dict[str, Any]:
    """Il modulo del RUP da cui è nato il contratto."""
    q = select(PropostaContratto).where(PropostaContratto.ente_id == ente_id(), PropostaContratto.contratto_id == contratto["id"])
    p = (await sessione.scalars(q.order_by(PropostaContratto.creata_il.desc()).limit(1))).first()
    return {c.key: getattr(p, c.key) for c in PropostaContratto.__table__.columns} if p is not None else {}


async def _scheda_rup(sessione, email: str | None, *, riservati: bool = False) -> dict[str, Any] | None:
    chiave = (risorse().settings.chiave_cifratura or None) if riservati else None
    return await D.scheda_dipendente(sessione, db_nocobase_ente(), ente_id(), None, email, chiave) if email else None


async def _strutture(sessione) -> list[Struttura]:
    return list(await sessione.scalars(select(Struttura).where(Struttura.ente_id == ente_id()).order_by(Struttura.ordine)))


async def _pec_professionista(nome: str | None) -> str | None:
    o = await D.operatore_esterno(db_nocobase_ente(), nome)
    return o.pec if o is not None else None


async def _procedimento(sessione, contratto_id: str) -> dict[str, Any]:
    """Date e importi per CRE e collaudo dalla voce Procedimento (23/12/2026); {} se non c'è niente."""
    from decimal import Decimal

    from common.contratti.tipi_ruolo import chiave
    from common.procedimento.modelli import ProcedimentoDati, ProcedimentoVoce
    from routers.procedimento import _chiavi_ruolo, _economico, _incarichi, _leggi

    x = await sessione.scalar(select(ProcedimentoDati).where(ProcedimentoDati.ente_id == ente_id(), ProcedimentoDati.contratto_id == contratto_id))
    voci = await sessione.scalar(select(func.count(ProcedimentoVoce.id)).where(ProcedimentoVoce.ente_id == ente_id(), ProcedimentoVoce.contratto_id == contratto_id,
                                                                              ProcedimentoVoce.tipo.in_(("variante", "modifica"))))  # fmt: skip
    if x is None and not voci:
        return {}
    d = await _leggi(int(contratto_id))
    pagato = (await _economico(d))["riepilogo"]["pagato"]
    finale = x.importo_finale if x is not None else None
    collaudatori = [i["nome"] for i in await _incarichi(d) if chiave(i["tipo_ruolo"]) in _chiavi_ruolo("COLL")]
    return {"data_consegna_lavori": x.data_consegna if x else None, "data_ultimazione": x.data_ultimazione if x else None, "importo_finale": finale,
            "importo_pagato": Decimal(str(pagato)) if pagato is not None else None, "atti_aggiuntivi": bool(voci),
            "sospensioni": bool(x is not None and (x.giorni_sospensione or x.giorni_proroga)),
            "importo_saldo": finale - Decimal(str(pagato)) if finale is not None and pagato is not None else None,
            "collaudatore_nome": ", ".join(collaudatori) or None}  # fmt: skip


async def raccogli(sessione, contratto_id: str, codice_appalti: str | None) -> PC.Dati | None:
    c = await _contratto(contratto_id)
    if not c:
        return None
    tipo = await _riga(TipoContratto, c.get("tipo_contratto_id"))
    modulo = await _modulo_rup(sessione, c)
    scheda = await _scheda_rup(sessione, c.get("rup_email"))
    d = PC.Dati(
        contratto=c, famiglia=famiglia(c.get("categoria"), tipo.get("sigla"), c.get("padre_id"), c.get("codice")),
        codice_appalti=codice_appalti, operatore=await _riga(Operatore, c.get("operatore_id")),
        esecutrice=await _riga(Operatore, c.get("esecutrice_id")), accordo_quadro=await _riga(Contratto, c.get("padre_id")),
        modulo_rup=modulo, dl_pec=await _pec_professionista(c.get("dec_nome")), cse_pec=await _pec_professionista(c.get("cse_nome")),
    )  # fmt: skip
    d.procedimento = await _procedimento(sessione, contratto_id)
    if scheda:
        strutture = await _strutture(sessione)
        unita = UO.unita(scheda, strutture)
        struttura_id = modulo.get("struttura_id") or (unita[0]["id"] if unita else None)
        dati = D.dati_da_anagrafica(scheda, unita, struttura_id)
        d.rup_nome, d.rup_qualifica, d.rup_servizio = (dati["dichiarante_nome"], dati["dichiarante_qualifica"],
                                                       dati["dichiarante_servizio"])  # fmt: skip
        d.rup_femminile = {"f": True, "m": False}.get(dati["_genere"])
        s = next((s for s in strutture if s.id == struttura_id), None)
        if s is not None:
            d.unita_nome, d.unita_direttore = s.descrizione, s.responsabile
    if email := c.get("referente_amministrativo"):
        q = select(User).where(User.ente_id == ente_id(), func.lower(User.email) == email.lower())
        if (u := (await sessione.scalars(q.limit(1))).first()) is not None:
            d.referente_nome = u.nome_completo
    return d


async def altri_atti(sessione, contratto_id: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(risposte, valori) degli altri atti del contratto che l'utente vede in «I miei atti», dal più recente."""
    q = select(Bozza.risposte_json, Bozza.valori_json).where(Bozza.ente_id == ente_id(), Bozza.contratto_id == contratto_id)
    condizione, _ = await ab.filtro_visibili(sessione)
    if condizione is not None:
        q = q.where(condizione)
    righe = (await sessione.execute(q.order_by(Bozza.updated_at.desc()).limit(MASSIMO_ALTRI_ATTI))).all()
    return [(r or {}, v or {}) for r, v in righe]


# --- dichiarazioni di assenza di conflitto di interessi -------------------------------------------


async def dichiaranti(sessione, contratto_id: str) -> list[tuple[D.Dichiarante, bool]]:
    """Le persone che dichiarano per il contratto, prima il RUP, e se si sa che sono interne o esterne."""
    c = await _contratto(contratto_id)
    if not c or not c.get("rup_email"):
        return []
    modulo = await _modulo_rup(sessione, c)
    scheda = await _scheda_rup(sessione, c["rup_email"])
    dati: dict[str, Any] = {
        "rup_nome": D.dati_da_anagrafica(scheda)["dichiarante_nome"] if scheda else None, "rup_email": c["rup_email"],
        "natura": PC.natura(PC.Dati(contratto=c, modulo_rup=modulo)),
    }  # fmt: skip
    noto: dict[str, bool] = {}
    for p in ("dec", "cse"):
        nome, email = c.get(f"{p}_nome"), c.get(f"{p}_email")
        esterno = None
        # la scelta fatta nel modulo vale se la persona è ancora quella
        if modulo and (modulo.get(f"{p}_nome"), modulo.get(f"{p}_email")) == (nome, email):
            esterno = modulo.get(f"{p}_esterno")
        if esterno is None and (nome or email):
            if await D.scheda_dipendente(sessione, db_nocobase_ente(), ente_id(), nome, email, None):
                esterno = False
            elif await D.operatore_esterno(db_nocobase_ente(), nome):
                esterno = True
        noto[p] = esterno is not None
        dati.update({f"{p}_nome": nome, f"{p}_email": email, f"{p}_esterno": esterno})
    return [(x, D.RUP in x.ruoli or any(noto["cse" if r == D.CSE else "dec"] for r in x.ruoli)) for x in D.dichiaranti(dati)]


def chiede_dichiarante(definizione: dict[str, Any]) -> bool:
    """Il modello è una dichiarazione in cui si sceglie il ruolo (o i ruoli) di chi dichiara."""
    return "dichiarante_nome" in (definizione.get("campi") or {}) and any(
        q["id"] in DOMANDE_RUOLI for q in definizione.get("domande") or [])  # fmt: skip


async def compila_dichiarante(sessione, definizione: dict[str, Any], contratto_id: str, sigla: str | None,
                              risposte: dict[str, Any], valori: dict[str, Any]) -> tuple[dict, dict]:  # fmt: skip
    """Ruoli e dati del dichiarante: quello scelto in «Nuovo atto» ([sigla], es. «RUP-DEC»), altrimenti chi sta creando
    l'atto se è uno dei dichiaranti, altrimenti il RUP. I dati personali vengono dall'anagrafica (dipendenti) o da
    Operatori (esterni) e restano nell'atto, che il dichiarante firma."""
    risposte, valori = dict(risposte), dict(valori)
    campi = definizione.get("campi") or {}
    if "dichiarante_nome" not in campi:
        return risposte, valori
    persone = await dichiaranti(sessione, contratto_id)
    if not persone:
        return risposte, valori
    io = (utente().email or "").lower()
    persona, noto = persone[0]
    if chiede_dichiarante(definizione):
        scelta = next((x for x in persone if x[0].sigla() == sigla), None)
        mia = next((x for x in persone if io and (x[0].email or "").lower() == io), None)
        persona, noto = scelta or mia or persone[0]
    if persona.esterno:
        o = await D.operatore_esterno(db_nocobase_ente(), persona.nome)
        dati = D.dati_da_operatore(o) if o is not None else {}
    else:
        chiave = risorse().settings.chiave_cifratura or None
        scheda = await D.scheda_dipendente(sessione, db_nocobase_ente(), ente_id(), persona.nome, persona.email, chiave)
        dati = {}
        if scheda:
            modulo = await _modulo_rup(sessione, await _contratto(contratto_id)) if D.RUP in persona.ruoli else {}
            dati = D.dati_da_anagrafica(scheda, UO.unita(scheda, await _strutture(sessione)), modulo.get("struttura_id"))
    nuove, dati_atto = D.risposte_e_valori(persona, {}, dati)
    for k, v in dati_atto.items():
        if k in campi:
            valori.setdefault(k, v)
    genere = nuove["genere"] if nuove["genere"] != "n" else None
    note = {"ruoli": nuove["ruoli"], "dichiarante_ruolo": nuove["ruoli"], "genere": genere, "dichiarante_genere": genere,
            "esterno": persona.esterno if noto else None}  # fmt: skip
    for q in definizione.get("domande") or []:
        v = note.get(q["id"])
        if q.get("tipo") == "scelta" and isinstance(v, list):  # modelli con un solo ruolo
            v = v[0]
        if v is not None and (x := PC._opzione(q, v)) is not None:
            risposte.setdefault(q["id"], x)
    return risposte, valori
