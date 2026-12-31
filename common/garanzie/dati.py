"""Garanzie: lettura in blocco dei contratti, dei SAL e delle garanzie (una interrogazione per tabella). Solo lettura."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select

from common import atti_aura as aa
from common.affitti.modelli import TassoLegale
from common.contabilita.contratti_dati import blocchi
from common.contabilita.modelli import EMESSO, Certificato, Sal
from common.contratti import MACRO_ACCORDO_QUADRO, MACRO_APPLICATIVO, famiglia
from common.dati_ente import scrittura
from common.dati_ente.modelli import Cig, Contratto, ContrattoStorico, Operatore, TipoContratto
from common.garanzie.calcolo import ZERO, Posizione
from common.garanzie.modelli import Garanzia
from common.procedimento import regole as R
from common.procedimento.modelli import ProcedimentoDati, ProcedimentoVoce

# fasi in cui la garanzia serve: prima non c'è il contratto, dopo la chiusura si è già svincolata
FASI = ("affidamento", "esecuzione", "sospensione", "collaudo", "verifica", "consegna")
SENZA_GARANZIA = ("U", "P")  # utenze e patrimonio: niente appalto
_AGGIUNTE = ("variante", "modifica", "opzione")  # la revisione dei prezzi non conta (progettazione/aura_garanzie.md, ipotesi 3)


@dataclass
class Dati:
    posizioni: dict[int, Posizione] = field(default_factory=dict)
    garanzie: list[Garanzia] = field(default_factory=list)
    tassi: dict[int, Decimal] = field(default_factory=dict)
    oggi: date = field(default_factory=date.today)

    def di(self, contratto_id: int) -> list[Garanzia]:
        return self._per_contratto.get(contratto_id, [])

    def __post_init__(self) -> None:
        self._per_contratto: dict[int, list[Garanzia]] = defaultdict(list)
        for g in self.garanzie:
            self._per_contratto[g.contratto_id].append(g)


def _d(v: Any) -> Decimal | None:
    try:
        return None if v in (None, "") else Decimal(str(v))
    except InvalidOperation:
        return None


async def leggi(sessione, dbd, ente_id: str, contratti: Iterable[int] | None = None) -> Dati:
    """[contratti] None: quelli nelle fasi in cui la garanzia serve, più quelli che ne hanno una nel registro."""
    q = await scrittura.seleziona(dbd, Garanzia)
    if contratti is None:
        garanzie = list((await dbd.scalars(q.order_by(Garanzia.id))).all())
        base = await scrittura.seleziona(dbd, Contratto)
        righe = list((await dbd.scalars(base.where(Contratto.stato.in_(FASI), Contratto.categoria.not_in(SENZA_GARANZIA)))).all())
        ids = {g.contratto_id for g in garanzie} - {c.id for c in righe}
    else:
        garanzie, righe, ids = [], [], set(contratti)
        for b in blocchi(ids):
            garanzie += (await dbd.scalars(q.where(Garanzia.contratto_id.in_(b)).order_by(Garanzia.id))).all()
    base = await scrittura.seleziona(dbd, Contratto)
    for b in blocchi(ids):
        righe += (await dbd.scalars(base.where(Contratto.id.in_(b)))).all()
    d = Dati(garanzie=garanzie)
    if not righe:
        return d
    d.tassi = {t.anno: t.tasso for t in (await dbd.scalars(await scrittura.seleziona(dbd, TassoLegale))).all()}
    tipi = dict((await dbd.execute(select(TipoContratto.id, TipoContratto.sigla))).all())
    codici, _ = await aa.codici(sessione, ente_id, dbn=dbd)
    codici = codici or [aa._codice_out(x) for x in aa.CODICI_PREDEFINITI]
    padri = {c.id: c.__dict__ for c in righe}
    for b in blocchi({c.padre_id for c in righe if c.padre_id} - set(padri)):
        padri |= {c.id: c.__dict__ for c in (await dbd.scalars((await scrittura.seleziona(dbd, Contratto, anche_chiusi=True)).where(Contratto.id.in_(b)))).all()}
    operatori = {}
    for b in blocchi(c.operatore_id for c in righe if c.operatore_id):
        operatori |= dict((await dbd.execute(select(Operatore.id, Operatore.denominazione).where(Operatore.id.in_(b)))).all())
    for c in righe:
        d.posizioni[c.id] = _posizione(c.__dict__, tipi, codici, padri, operatori)
    await _altro(sessione, dbd, ente_id, d)
    return d


def _codice(x: dict[str, Any], codici: list[dict], padri: dict[int, dict]) -> tuple[str | None, bool]:
    """(codice, vero se ricavato dalla data): quello scritto nel contratto o, se manca, quello in vigore all'avvio (di un applicativo conta l'accordo quadro)."""
    y = x if x.get("codice_appalti_id") else padri.get(x.get("padre_id"), x)
    scritto = str(y.get("codice_appalti_id") or "")
    giorno = y.get("data_avvio_procedura") or y.get("determina_data") or y.get("data_inizio") or (date(y["anno"], 12, 31) if y.get("anno") else None)
    v = next((c for c in codici if c["id"] == scritto), None) if scritto else aa.codice_vigente(codici, giorno) if giorno else None
    return R.codice_da(f"{v['nome']} {v['ccnn'] or ''} {v['descrizione'] or ''}" if v else None), not scritto


def _posizione(x: dict[str, Any], tipi: dict, codici: list[dict], padri: dict, operatori: dict) -> Posizione:
    f = famiglia(x["categoria"], tipi.get(x.get("tipo_contratto_id")), x.get("padre_id"), x.get("codice"))
    codice, ricavato = _codice(x, codici, padri)
    p = Posizione(
        x["id"], x.get("codice") or "senza codice", x.get("titolo") or x.get("oggetto_breve") or "", x.get("stato") or "", R.natura_da(x.get("natura"), x["categoria"]), codice,
        f == MACRO_ACCORDO_QUADRO, f == MACRO_APPLICATIVO, x.get("data_avvio_procedura") or x.get("determina_data") or x.get("data_inizio"), _d(x.get("importo")),
        _d(x.get("importo")), importo_base=_d(x.get("importo_base")), sicurezza=_d(x.get("importo_sicurezza")), opzioni=_d(x.get("importo_opzioni")),
        fine=x.get("data_fine"), operatore=operatori.get(x.get("operatore_id")), cig=[x["cig"]] if x.get("cig") else [], rup_email=x.get("rup_email"))  # fmt: skip
    if codice and ricavato:
        p.avvertenze.append(f"Codice applicabile (D.Lgs. {codice}) ricavato dalla data: nel contratto non è scritto.")
    if p.fine is None and x.get("data_inizio") and x.get("durata_giorni"):
        p.fine = x["data_inizio"] + timedelta(days=x["durata_giorni"])
    return p


async def _altro(sessione, dbd, ente_id: str, d: Dati) -> None:
    sal: dict[tuple[int, Any], tuple] = {}
    sal_mano: dict[int, tuple] = {}
    antic, recuperi = defaultdict(lambda: ZERO), {}
    for b in blocchi(d.posizioni):
        for i, cig in (await dbd.execute(select(Cig.contratto_id, Cig.cig).where(Cig.contratto_id.in_(b), Cig.valido_al.is_(None)))).all():
            if cig not in d.posizioni[i].cig:
                d.posizioni[i].cig.append(cig)
        # il primo valore dell'importo prima delle modifiche: se il contratto è aumentato la garanzia va integrata
        q = select(ContrattoStorico.contratto_id, ContrattoStorico.valore_prima).where(
            ContrattoStorico.contratto_id.in_(b), ContrattoStorico.campo == "importo", ContrattoStorico.valore_prima.is_not(None)).order_by(ContrattoStorico.id.desc())  # fmt: skip
        for i, prima in (await dbd.execute(q)).all():
            if (v := _d(prima)) is not None and v > 0:
                d.posizioni[i].importo_iniziale = v
        chiavi = [str(x) for x in b]
        for x in (await sessione.scalars(select(ProcedimentoDati).where(ProcedimentoDati.ente_id == ente_id, ProcedimentoDati.contratto_id.in_(chiavi)))).all():
            p = d.posizioni[int(x.contratto_id)]
            p.consegna, p.ultimazione, p.certificato = x.data_consegna, x.data_ultimazione, x.data_certificato
            if x.data_ultimazione:
                p.fine = x.data_ultimazione
        q = select(ProcedimentoVoce.contratto_id, ProcedimentoVoce.tipo, ProcedimentoVoce.importo, ProcedimentoVoce.data).where(
            ProcedimentoVoce.ente_id == ente_id, ProcedimentoVoce.contratto_id.in_(chiavi), ProcedimentoVoce.tipo.in_((*_AGGIUNTE, "sal", "anticipazione")))  # fmt: skip
        for i, tipo, importo, giorno in (await sessione.execute(q)).all():
            i, importo = int(i), Decimal(str(importo))
            if tipo == "sal":
                sal_mano[i] = max(sal_mano.get(i, (ZERO, None)), (importo, giorno), key=lambda x: x[0])
            elif tipo == "anticipazione":
                antic[i] += importo
            else:
                d.posizioni[i].aggiunte += importo
        q = select(Sal.contratto_id, Sal.ordine_id, Sal.totale, Sal.data).where(
            Sal.ente_id == ente_id, Sal.contratto_id.in_(b), Sal.eliminato_il.is_(None), Sal.totale.is_not(None))  # fmt: skip
        for i, ordine, totale, giorno in (await sessione.execute(q)).all():
            sal[i, ordine] = max(sal.get((i, ordine), (ZERO, None)), (Decimal(str(totale)), giorno), key=lambda x: x[0])
        q = select(Certificato.contratto_id, Certificato.ordine_id, Certificato.recupero_anticipazione, Certificato.dati).where(
            Certificato.ente_id == ente_id, Certificato.contratto_id.in_(b), Certificato.stato == EMESSO, Certificato.eliminato_il.is_(None))  # fmt: skip
        for i, ordine, recupero, dati in (await sessione.execute(q)).all():
            erogata = _d(((dati or {}).get("anticipazione") or {}).get("importo"))
            if recupero is not None or erogata:
                vecchio = recuperi.get((i, ordine), (ZERO, ZERO))
                recuperi[i, ordine] = (max(vecchio[0], Decimal(str(recupero or 0))), max(vecchio[1], erogata or ZERO))
    for i, p in d.posizioni.items():
        ordini = [v for (c, _), v in sal.items() if c == i]  # importi progressivi: si sommano solo quelli di ordini di lavoro diversi
        p.sal, p.sal_data = (sum((v for v, _ in ordini), ZERO), max((g for _, g in ordini if g), default=None)) if ordini else (None, None)
        if i in sal_mano and (p.sal is None or sal_mano[i][0] > p.sal):
            p.sal, p.sal_data = sal_mano[i]
        r = [v for (c, _), v in recuperi.items() if c == i]
        p.anticipazione = antic.get(i) or sum((e for _, e in r), ZERO) or None
        p.recuperato = sum((v for v, _ in r), ZERO) if r else None
