"""Dati inventati per i test dell'area collegamenti: tabelle minime delle altre aree (solo se in questo ramo non
ci sono quelle vere) e un cliente finto con siti e punti."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from common.energia import cliente as C
from common.energia import registro
from common.energia.registro import Tabella
from common.nocobase.modelli import BaseNocobase, _fk, _i, _id, _Sistema
from common.patrimonio import modelli as PM


def _installa(tabella: str, scheda: str, crea) -> type:
    """Il modello vero se l'area c'è, altrimenti quello finto, registrato come farebbe l'area."""
    if tabella in PM.MODELLI:
        return PM.MODELLI[tabella]
    modello = crea()
    t = Tabella(modello, scheda, etichetta=lambda o: str(o.id))
    area = {"contatori": "forniture", "autoproduzione": "produzione", "ape": "edifici"}[scheda]
    next(a for a in registro.aree() if a.__name__.endswith(f".{area}")).TABELLE[tabella] = t
    PM.ENERGIA[tabella], PM.MODELLI[tabella] = t, modello
    return modello


def _contatori():
    class ContatoreFinto(_Sistema, BaseNocobase):
        __tablename__ = "energia_contatori"
        id: Mapped[int] = _id()
        sede_id: Mapped[int | None] = _fk("sedi", "Sede")
        vettore: Mapped[str] = mapped_column(String(30), info=_i("Vettore", tipo="scelta", opzioni=["Energia elettrica", "Gas", "Acqua"]))
        codice: Mapped[str] = mapped_column(String(40), info=_i("Codice del punto"))
        stato: Mapped[str] = mapped_column(String(10), default="attivo", info=_i("Stato", tipo="scelta", opzioni=["attivo", "cessato"]))
        matricola: Mapped[str | None] = mapped_column(String(40), info=_i("Matricola del contatore"))
        potenza_impegnata_kw: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i("Potenza impegnata (kW)"))
        fonte_sincronizzazione: Mapped[str] = mapped_column(String(10), default="manuale", info=_i("Sincronizzazione"))
        id_elyx: Mapped[str | None] = mapped_column(String(60), info=_i("ID in Elyx"))
        id_ento: Mapped[str | None] = mapped_column(String(60), info=_i("ID in Ento"))
        ultimo_aggiornamento: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Ultima sincronizzazione", sola_lettura=True))

    return ContatoreFinto


def _consumi():
    class ConsumoFinto(_Sistema, BaseNocobase):
        __tablename__ = "energia_consumi"
        id: Mapped[int] = _id()
        contatore_id: Mapped[int] = _fk("energia_contatori", "Contatore", nullable=False)
        anno: Mapped[int] = mapped_column(Integer, info=_i("Anno"))
        mese: Mapped[int] = mapped_column(Integer, default=0, info=_i("Mese"))
        consumo: Mapped[Decimal | None] = mapped_column(Numeric(16, 3), info=_i("Consumo"))
        unita: Mapped[str] = mapped_column(String(10), info=_i("Unità"))
        costo: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), info=_i("Costo"))
        fonte: Mapped[str] = mapped_column(String(20), default="foglio", info=_i("Fonte"))

    return ConsumoFinto


def _impianti():
    class ImpiantoFinto(_Sistema, BaseNocobase):
        __tablename__ = "energia_impianti"
        id: Mapped[int] = _id()
        sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
        denominazione: Mapped[str] = mapped_column(String(200), info=_i("Denominazione"))
        tipo: Mapped[str] = mapped_column(String(20), info=_i("Tipo"))
        potenza_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i("Potenza"))
        stato: Mapped[str] = mapped_column(String(20), info=_i("Stato"))
        rup: Mapped[str | None] = mapped_column(String(200), info=_i("RUP"))

    return ImpiantoFinto


def _ape():
    class ApeFinto(_Sistema, BaseNocobase):
        __tablename__ = "energia_ape"
        id: Mapped[int] = _id()
        sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
        data_redazione: Mapped[date | None] = mapped_column(Date, info=_i("Data di redazione"))
        data_scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Data di scadenza"))
        stato: Mapped[str] = mapped_column(String(20), default="Valido", info=_i("Stato"))
        professionista: Mapped[str | None] = mapped_column(String(200), info=_i("Professionista"))

    return ApeFinto


Contatore = _installa("energia_contatori", "contatori", _contatori)
Consumo = _installa("energia_consumi", "contatori", _consumi)
Impianto = _installa("energia_impianti", "autoproduzione", _impianti)
Ape = _installa("energia_ape", "ape", _ape)


class ClienteFinto(C.ClienteEnergia):
    fonte, nome, DOCUMENTATO = "elyx", "Elyx", True
    SITI: list[C.Sito] = []
    PUNTI: list[C.Punto] = []
    CONSUMI: list[C.ConsumoMensile] = []
    IMPIANTI: list[C.Impianto] = []
    CURVE: dict[tuple[str, str], list[C.ValoreCurva]] = {}  # (riferimento del punto o dell'impianto, grandezza)

    def __init__(self, configurazione=None):
        self.configurazione = configurazione

    async def siti(self):
        return list(self.SITI)

    async def punti(self):
        return list(self.PUNTI)

    async def consumi_mensili(self, anno):
        return [c for c in self.CONSUMI if c.anno == anno]

    async def curve(self, punto, grandezza, dal, al):
        return list(self.CURVE.get((punto, grandezza), []))

    async def impianti(self):
        return list(self.IMPIANTI)

    async def produzione(self, impianto, dal, al):
        return list(self.CURVE.get((impianto, "produzione"), []))


async def sedi_di_prova(sessione, n: int = 2) -> list:
    """Le prime [n] sedi del campione di common/nocobase/prova.py."""
    from sqlalchemy import select

    from common.nocobase.modelli import Sede

    return list((await sessione.scalars(select(Sede).where(Sede.valido_al.is_(None)).order_by(Sede.codice).limit(n))).all())
