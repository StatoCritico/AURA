"""Il contratto per le relazioni guidate: dati, codice applicabile, importi, tempi, cronologia. Solo lettura, un blocco per scheda: quello che chi
chiede non può vedere non si legge e si scrive fra i mancanti."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from common import atti_aura as aa
from common import ricerca_documenti as rd
from common.contratti import cronologia as CR
from common.contratti import famiglia
from common.contratti.contabilita_odl import valori_atto
from common.contratti.cronologia_fonti import candidati_contratto
from common.contratti.modelli import PropostaContratto
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti
from common.dati_ente.modelli import Contratto, Operatore, Ruolo, Rup, TipoContratto
from common.models import Bozza, Fase
from common.procedimento import economico as EC
from common.procedimento import modelli as PM
from common.procedimento import regole as R
from common.procedimento import stato as S
from common.redazione.base import Contesto, Fonte

log = logging.getLogger("common.redazione")

SCHEDA = "contratti.contratti"
ECONOMICO = ("procedimento.riepilogo", "contabilita.riepilogo")
QUADRO = ("procedimento.quadro", "contabilita.riepilogo")
FATTURE, SAL, CORRISPONDENZA, FASI = "contabilita.fatture", "contabilita.computi", "procedimento.corrispondenza", "procedimento.fasi"
PROCEDURE = {R.DIRETTO: "affidamento diretto", R.NEGOZIATA: "procedura negoziata", R.APERTA: "procedura aperta", R.APPLICATIVO: "contratto applicativo di un accordo quadro",
             R.ADESIONE: "adesione a una convenzione o a un accordo quadro"}  # fmt: skip


async def puo(ctx: Contesto, *voci: str) -> bool:
    for v in voci:
        if await ctx.permesso(v):
            return True
    return False


@dataclass
class DatiContratto:
    c: Any
    colonne: set[str]
    operatore: str | None = None
    rup: str | None = None
    famiglia: str = ""
    codice: str | None = None  # R.C36, R.C50 o None
    natura: str | None = None
    procedura: str | None = None
    avvio: date | None = None  # data che decide il codice e la soglia europea
    dati: PM.ProcedimentoDati | None = None
    voci: list[dict[str, Any]] = field(default_factory=list)  # voci economiche, senza doppioni
    economico: dict[str, Any] | None = None  # None: non visibile
    ruoli: list[str] = field(default_factory=list)
    cartella: Any = None

    def __getitem__(self, campo: str) -> Any:
        return getattr(self.c, campo) if campo in self.colonne else None

    @property
    def id(self) -> int:
        return self.c.id

    @property
    def nome(self) -> str:
        return self.c.codice or str(self.c.id)

    @property
    def lavori(self) -> bool:
        return self.natura == R.LAVORI

    def fonte(self) -> Fonte:
        return Fonte(f"Contratto {self.nome}", SCHEDA, self.id)

    def codice_testo(self) -> str:
        return f"D.Lgs. {self.codice}" if self.codice else "codice dei contratti non determinato"

    def fine_aggiornata(self) -> date | None:
        """Fine del contratto con le proroghe e le sospensioni registrate in CRE e collaudo."""
        if self.c.data_fine is None:
            return None
        giorni = ((self.dati.giorni_proroga or 0) + (self.dati.giorni_sospensione or 0)) if self.dati else 0
        return self.c.data_fine + timedelta(days=giorni)


async def leggi(ctx: Contesto, contratto_id: int) -> DatiContratto:
    from common.redazione.motore import ErroreRelazione

    s, dbd, ente = ctx.sessione, ctx.dbd, ctx.ente_id
    c = await scrittura.leggi(dbd, Contratto, contratto_id) if dbd is not None else None
    if c is None:
        raise ErroreRelazione("Contratto non trovato", 404)
    d = DatiContratto(c, set(await colonne_presenti(dbd, Contratto)))
    t = await scrittura.leggi(dbd, TipoContratto, c.tipo_contratto_id) if c.tipo_contratto_id else None
    d.famiglia = famiglia(c.categoria, t.sigla if t else None, c.padre_id, c.codice)
    if c.operatore_id and (o := await scrittura.leggi(dbd, Operatore, c.operatore_id)) is not None:
        d.operatore = o.denominazione
    if c.rup_email:
        d.rup = await dbd.scalar(select(Rup.nome).where(Rup.email == c.rup_email).limit(1)) or c.rup_email
    P = PropostaContratto
    modulo = (await s.scalars(select(P).where(P.ente_id == ente, P.contratto_id == c.id).order_by(P.creata_il.desc()).limit(1))).first()
    d.dati = await s.scalar(select(PM.ProcedimentoDati).where(PM.ProcedimentoDati.ente_id == ente, PM.ProcedimentoDati.contratto_id == str(c.id)))
    d.natura = R.natura_da(d["natura"] or (modulo.natura if modulo else None), c.categoria)
    d.procedura = R.procedura_da(d["procedura"], d.famiglia, d.natura, c.importo)
    await _codice(ctx, d)
    q = (await scrittura.seleziona(dbd, Ruolo)).where(Ruolo.contratto_servito_id == c.id) if "contratto_servito_id" in await colonne_presenti(dbd, Ruolo) else None
    if q is not None:
        d.ruoli = [f"{r.tipo_ruolo}: {r.collega_nome or r.titolo}" for r in await dbd.scalars(q.order_by(Ruolo.id)) if r.collega_nome or r.titolo]
    if await puo(ctx, *ECONOMICO):
        await _economico(ctx, d)
    return d


async def _codice(ctx: Contesto, d: DatiContratto) -> None:
    """Il codice scritto nel contratto o, senza, quello in vigore all'avvio della procedura (di un applicativo conta l'accordo quadro)."""
    c, dbd = d.c, ctx.dbd
    elenco, _ = await aa.codici(ctx.sessione, ctx.ente_id, dbn=dbd)
    elenco = elenco or [aa._codice_out(x) for x in aa.CODICI_PREDEFINITI]
    fonte, colonne = c, d.colonne
    if c.padre_id and not d["codice_appalti_id"] and (aq := await scrittura.leggi(dbd, Contratto, c.padre_id)) is not None:
        fonte = aq
    avvio = fonte.data_avvio_procedura if "data_avvio_procedura" in colonne else None
    d.avvio = avvio or fonte.determina_data or fonte.data_inizio
    scritto = str((fonte.codice_appalti_id if "codice_appalti_id" in colonne else None) or "")
    giorno = d.avvio or (date(fonte.anno, 12, 31) if fonte.anno else None)
    v = next((x for x in elenco if x["id"] == scritto), None) if scritto else aa.codice_vigente(elenco, giorno) if giorno else None
    d.codice = R.codice_da(f"{v['nome']} {v['ccnn'] or ''} {v['descrizione'] or ''}" if v else None)


async def _atti(ctx: Contesto, d: DatiContratto) -> list[tuple[Bozza, str | None]]:
    q = (select(Bozza, Fase.codice).outerjoin(Fase, Fase.id == Bozza.fase_id).where(Bozza.ente_id == ctx.ente_id, Bozza.contratto_id == str(d.id))
         .order_by(Bozza.created_at))  # fmt: skip
    return [(b, f) for b, f in (await ctx.sessione.execute(q)).all()]


async def _economico(ctx: Contesto, d: DatiContratto) -> None:
    V = PM.ProcedimentoVoce
    a_mano = [{"tipo": v.tipo, "data": v.data, "numero": v.numero, "descrizione": v.descrizione, "importo": v.importo}
              for v in await ctx.sessione.scalars(select(V).where(V.ente_id == ctx.ente_id, V.contratto_id == str(d.id)).order_by(V.data, V.id))]  # fmt: skip
    a_mano = await _con_il_registro(ctx, d, a_mano)
    atti = EC.voci_da_atti([{"id": b.id, "oggetto": b.oggetto or b.tipologia_atto, "valori": valori_atto(b.risposte_json, b.valori_json)} for b, _ in await _atti(ctx, d)])
    EC.senza_doppioni(a_mano, atti)
    d.voci = [v for v in a_mano + atti if not v.get("doppia")]
    campi = {k: d[k] for k in ("importo_base", "importo", "importo_sicurezza", "importo_manodopera", "importo_opzioni", "importo_incentivi", "iva_percentuale")}
    d.economico = EC.riepilogo(campi, d.voci, importo_finale=d.dati.importo_finale if d.dati else None)


async def _con_il_registro(ctx: Contesto, d: DatiContratto, a_mano: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Le modifiche approvate del registro (Procedimento → Esecuzione → Varianti) fra le voci economiche: una voce scritta a mano che ripete una
    modifica del registro non si conta due volte. Senza il permesso su Esecuzione restano solo le voci scritte a mano."""
    from common.esecuzione import varianti as VA
    from common.esecuzione.varianti_modelli import Variante as M

    if not await puo(ctx, "procedimento.esecuzione"):
        return a_mano
    righe = [r for r in await ctx.sessione.scalars(select(M).where(M.ente_id == ctx.ente_id, M.contratto_id == d.id, M.eliminato_il.is_(None)).order_by(M.numero))
             if r.stato in VA.DECISE and (r.in_piu is not None or r.in_meno is not None)]
    registro = [{"tipo": "opzione" if r.tipo == VA.OPZIONE else "variante" if r.tipo == VA.IMPREVISTA else "modifica", "data": r.data_approvazione or r.data_sottoscrizione, "numero": str(r.numero),
                 "descrizione": r.titolo, "importo": (r.in_piu or Decimal(0)) - (r.in_meno or Decimal(0))} for r in righe]

    def ripete(v: dict[str, Any]) -> bool:
        return v["tipo"] in ("variante", "modifica", "opzione") and any(
            v["importo"] == r["importo"] and (str(v["numero"] or "").strip().lower().lstrip("n.° 0") == r["numero"] or (v["data"] and v["data"] == r["data"])) for r in registro)

    return [v for v in a_mano if not ripete(v)] + registro


async def cartella(ctx: Contesto, d: DatiContratto) -> Any:
    """La cartella del contratto se c'è ed è dentro l'archivio."""
    if d.cartella is None:
        c = await aa.contratto(ctx.sessione, ctx.ente_id, str(d.id), dbn=ctx.dbd)
        try:
            p = await aa.cartella_contratto(ctx.sessione, c, ctx.ente_id) if c else None
        except aa.CartellaNonValida:
            p = None
        if p is not None and aa.dentro(p, await aa.radici_consentite(ctx.sessione, ctx.ente_id)) and await asyncio.to_thread(p.is_dir):
            d.cartella = p
    return d.cartella


async def cronologia(ctx: Contesto, d: DatiContratto) -> tuple[dict[str, Any], list[CR.Candidato]]:
    """(cronologia, documenti delle cartelle di fase)."""
    candidati = await candidati_contratto(ctx.dbd, ctx.sessione, ctx.ente_id, d.c)
    p = await cartella(ctx, d)
    documenti = (await asyncio.to_thread(CR.documenti_cartella, p))[0] if p is not None else []
    return CR.costruisci(candidati + documenti, aperto=d.c.stato not in CR.FASI_CHIUSE), documenti


async def fasi(ctx: Contesto, d: DatiContratto, documenti: list[CR.Candidato]) -> list[S.Fase]:
    Scelta = PM.ProcedimentoFase
    scelte = {x.fase: x for x in await ctx.sessione.scalars(select(Scelta).where(Scelta.ente_id == ctx.ente_id, Scelta.contratto_id == str(d.id)))}
    elenco = [(f.codice, f.nome_sottocartella, f.nome, f.descrizione or "") for f in await aa.fasi_ente(ctx.sessione, ctx.ente_id)]
    presenti = (await asyncio.to_thread(S.cartelle_sul_disco, d.cartella))[0] if d.cartella is not None else set()
    a = R.Affidamento(d.natura, d.codice, d.procedura, d.c.importo, None, d.avvio)
    return S.costruisci(a, elenco=elenco or None, cartelle=presenti, documenti=Counter(x.fase for x in documenti if x.fase),
                        atti=Counter(f for _, f in await _atti(ctx, d) if f), scelte=scelte,
                        certificato=R.certificato(a, d.dati.esclusioni if d.dati else None))  # fmt: skip


async def lettere(ctx: Contesto, d: DatiContratto, dal: date | None, al: date | None) -> list[dict[str, Any]] | None:
    """La corrispondenza del periodo; None se chi chiede non vede quella di questo contratto."""
    from common.corrispondenza import elenco as E

    p = await rd.permessi(ctx.sessione, ctx.dbd, ctx.utente, ctx.ente_id)
    if not p.contratto_visibile(str(d.id)):
        return None
    return (await E.elenco(ctx.sessione, p, contratto_id=str(d.id), dal=dal, al=al))["righe"]


async def situazione(ctx: Contesto, d: DatiContratto):
    """SAL, fatture, certificati e quadri economici (common/contabilita/quadro.Situazione), o None."""
    from common.contabilita import quadro_dati

    return await quadro_dati.situazione(ctx.sessione, ctx.dbd, ctx.ente_id, d.id)


async def segnali(ctx: Contesto, d: DatiContratto) -> list[tuple[str, Any]]:
    """Segnali di garanzie e subappalti (common/cruscotto/base.FONTI) rossi e gialli, solo delle schede visibili."""
    from importlib import import_module

    from common.cruscotto.base import FONTI, GIALLO, ROSSO

    out = []
    for fonte, modulo in FONTI.items():
        voce = f"contratti.{fonte}"
        if await ctx.permesso(voce):
            try:
                trovati = (await import_module(modulo).segnali(ctx.sessione, ctx.dbd, ctx.ente_id, [d.id])).get(d.id, [])
            except Exception:  # noqa: BLE001 - un modulo che non risponde non ferma la relazione
                log.warning("Segnali di %s non letti", fonte, exc_info=True)
                continue
            out += [(voce, x) for x in trovati if x.livello in (ROSSO, GIALLO)]
    return out


async def sede(ctx: Contesto, contratto_id: int) -> int | None:
    """La sede del contratto, se interventi e ordini di lavoro ne indicano una sola."""
    from common.contratti.modelli import OrdineLavoro
    from common.dati_ente.modelli import Intervento

    a = await ctx.dbd.scalars(select(Intervento.sede_id).where(Intervento.contratto_id == contratto_id, Intervento.sede_id.is_not(None), Intervento.valido_al.is_(None)))
    b = await ctx.sessione.scalars(select(OrdineLavoro.sede_id).where(OrdineLavoro.ente_id == ctx.ente_id, OrdineLavoro.contratto_id == contratto_id, OrdineLavoro.sede_id.is_not(None)))
    trovate = {*a, *b}
    return trovate.pop() if len(trovate) == 1 else None


def varianti(d: DatiContratto) -> list[dict[str, Any]]:
    return [v for v in d.voci if v["tipo"] in ("variante", "modifica")]


def importo_varianti(d: DatiContratto) -> Decimal:
    return sum((Decimal(str(v["importo"])) for v in varianti(d)), Decimal(0))


def euro(v: Any) -> str:
    return "" if v is None else f"{Decimal(str(v)):,.2f}".translate(str.maketrans(",.", ".,")) + " €"
