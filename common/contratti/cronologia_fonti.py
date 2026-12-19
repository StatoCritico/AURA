"""Fonti strutturate della cronologia del contratto (common/contratti/cronologia.py): i campi
datati delle tabelle di NocoBase e di AURA, ciascuno con tabella, campo e riga come fonte
(affidabilità «alta», precisione al giorno; le date e ore si riducono al giorno).

  NocoBase  contratti (avvio della procedura, determina, inizio, fine), contratti_storico (cambi di
            fase, importo, chiusura), contratti applicativi di un accordo quadro, ruoli (prima
            specchio di Bitrix24, dal 18/12/2026 scritti in AURA);
  AURA      contratti_aura (data di nascita), ordini_lavoro (emissione, avvio, fine; dal 19/12/2026
            anche gli interventi convertiti dalla migrazione 0115: la tabella interventi non si legge
            più, per non avere ogni evento due volte), bozze degli atti legate al contratto (data
            dell'atto indicata, altrimenti creazione della bozza; con l'OdL se collegate).

Le colonne facoltative di NocoBase si leggono solo se ci sono (colonne_presenti).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.contratti.cronologia import Candidato, DataParziale, Fonte


def _giorno(v) -> DataParziale | None:
    if isinstance(v, datetime):
        return DataParziale(v.date())
    if isinstance(v, date):
        return DataParziale(v)
    return None


def _euro(v: Decimal | float | None) -> str:
    if v is None:
        return ""
    testo = f"{float(v):,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return f"{testo} €"


def _campo(tipo: str, valore, descrizione: str, tabella: str, campo: str, riga_id, etichetta_tabella: str | None = None):
    data = _giorno(valore)
    if data is None:
        return None
    fonte = Fonte("campo", f"{etichetta_tabella or tabella}.{campo} (riga {riga_id})", "alta", data,
                  tabella=tabella, campo=campo, riga_id=str(riga_id))  # fmt: skip
    return Candidato(tipo, data, descrizione, fonte)


async def candidati_contratto(dbn: AsyncSession, db: AsyncSession | None, ente_id: str | None, c) -> list[Candidato]:
    """Candidati dai dati strutturati del contratto [c] (modello Contratto di NocoBase)."""
    from common.nocobase import scrittura
    from common.nocobase.db import colonne_presenti, ha_colonna
    from common.nocobase.modelli import Contratto, ContrattoStorico, Ruolo

    colonne = set(await colonne_presenti(dbn, Contratto))
    out: list[Candidato | None] = []
    t = "contratti"
    if "data_avvio_procedura" in colonne:
        out.append(_campo("avvio_procedura", c.data_avvio_procedura, "Avvio della procedura", t, "data_avvio_procedura", c.id))
    determina = "Determina di affidamento" + (f" n. {c.determina_numero}" if c.determina_numero else "")
    if c.importo is not None:
        determina += f" (importo contrattuale {_euro(c.importo)})"
    out.append(_campo("affidamento", c.determina_data, determina, t, "determina_data", c.id))
    out.append(_campo("inizio", c.data_inizio, "Inizio del contratto", t, "data_inizio", c.id))
    out.append(_campo("fine", c.data_fine, "Fine prevista del contratto", t, "data_fine", c.id))

    # storico (trigger di NocoBase): cambi di fase, d'importo, chiusura
    q = (await scrittura.seleziona(dbn, ContrattoStorico, anche_chiusi=True)).where(
        ContrattoStorico.contratto_id == c.id, ContrattoStorico.campo.in_(("stato", "importo", "valido_al")))
    for s in await dbn.scalars(q.order_by(ContrattoStorico.id)):
        if s.campo == "stato":
            tipo, testo = "cambio_fase", f"Fase: {s.valore_prima or '—'} → {s.valore_dopo or '—'}"
        elif s.campo == "importo":
            tipo, testo = "modifica", f"Importo contrattuale: {s.valore_prima or '—'} → {s.valore_dopo or '—'}"
        else:
            tipo, testo = "cambio_fase", "Contratto chiuso in archivio (fine validità)"
        candidato = _campo(tipo, s.creato_il, testo, "contratti_storico", "creato_il", s.id)
        if candidato is not None:
            candidato.fonte.nota = f"modifica di contratti.{s.campo} registrata dal trigger: è la data della registrazione"
        out.append(candidato)

    # contratti applicativi di un accordo quadro
    q = (await scrittura.seleziona(dbn, Contratto)).where(Contratto.padre_id == c.id)
    for a in await dbn.scalars(q.order_by(Contratto.id)):
        nome = f"Contratto applicativo {a.codice or a.id}: {a.titolo}"
        out.append(_campo("applicativo", a.data_inizio, f"{nome} (inizio)", t, "data_inizio", a.id))
        out.append(_campo("applicativo", a.data_fine, f"{nome} (fine prevista)", t, "data_fine", a.id))

    # ruoli (gli interventi sono OdL dal 19/12/2026: si leggono da ordini_lavoro)
    condizione = Ruolo.contratto_id == c.id
    if await ha_colonna(dbn, Ruolo, "contratto_servito_id"):
        condizione = condizione | (Ruolo.contratto_servito_id == c.id)
    q = (await scrittura.seleziona(dbn, Ruolo)).where(condizione)
    for r in await dbn.scalars(q.order_by(Ruolo.id)):
        nome = f"{r.tipo_ruolo or 'Ruolo'}: {r.titolo}"
        out.append(_campo("ruolo", r.data_inizio, f"{nome} (inizio)", "ruoli", "data_inizio", r.id))
        out.append(_campo("ruolo", r.data_fine, f"{nome} (fine)", "ruoli", "data_fine", r.id))

    if db is not None and ente_id is not None:
        out.extend(await _candidati_aura(db, ente_id, c))
    return [x for x in out if x is not None]


async def _candidati_aura(db: AsyncSession, ente_id: str, c) -> list[Candidato | None]:
    from common.contratti.modelli import ContrattoAura, OrdineLavoro
    from common.contratti.odl import nome_odl
    from common.models import Bozza, Fase

    out: list[Candidato | None] = []
    aura = await db.scalar(select(ContrattoAura).where(ContrattoAura.ente_id == ente_id, ContrattoAura.contratto_id == c.id))
    if aura is not None:
        out.append(_campo("avvio_procedura", aura.data_nascita, "Avvio del procedimento (data di nascita in AURA)",
                          "contratti_aura", "data_nascita", aura.id))  # fmt: skip
    q = select(OrdineLavoro).where(OrdineLavoro.ente_id == ente_id, OrdineLavoro.contratto_id == c.id)
    nomi_odl: dict[str, str] = {}
    for o in await db.scalars(q.order_by(OrdineLavoro.numero)):
        nomi_odl[o.id] = nome_odl(c.codice, o.numero)
        nome = nomi_odl[o.id] + (f" ({o.oggetto})" if o.oggetto else "")
        if o.codice_precedente:
            nome += f", già intervento {o.codice_precedente}"
        if o.stato == "annullato":
            nome += ", annullato"
        importo = f", {_euro(o.importo)}" if o.importo is not None else ""
        out.append(_campo("ordine", o.data_emissione, f"{nome}: emissione{importo}", "ordini_lavoro", "data_emissione", o.id))
        out.append(_campo("ordine", o.data_avvio, f"{nome}: avvio", "ordini_lavoro", "data_avvio", o.id))
        out.append(_campo("ordine", o.data_fine, f"{nome}: fine prevista", "ordini_lavoro", "data_fine", o.id))
    q = (select(Bozza, Fase).outerjoin(Fase, Fase.id == Bozza.fase_id)
         .where(Bozza.ente_id == ente_id, Bozza.contratto_id == str(c.id)))  # fmt: skip
    for b, fase in (await db.execute(q.order_by(Bozza.created_at))).all():
        nome = f"Atto «{(b.oggetto or '').strip() or b.tipologia_atto}»" + (f" (fase {fase.codice}_{fase.nome})" if fase else "")
        if b.ordine_id and b.ordine_id in nomi_odl:
            nome += f", {nomi_odl[b.ordine_id]}"
        if b.data_adozione_prevista is not None:
            candidato = _campo("atto", b.data_adozione_prevista, nome, "bozze", "data_adozione_prevista", b.id)
            candidato.fonte.nota = "data dell'atto indicata nella bozza di AURA"
        else:
            candidato = _campo("atto", b.created_at, f"{nome}: bozza creata", "bozze", "created_at", b.id)
        if candidato is not None:
            candidato.fonte.tipo = "atto"
            candidato.fase = fase.codice if fase else None
            candidato.fonte.percorso = None
        out.append(candidato)
    return out
