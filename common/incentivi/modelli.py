"""Incentivi tecnici – tabelle (migrazione 0243), con le regole delle tabelle dei dati (valido_al: nessuna riga si cancella).

Dati personali: tutte si vedono solo con il permesso della scheda. Quelle con le persone non sono mai nel catalogo della Chat AI
(common/chat_dati.py; [CON_PERSONE], controllato da un test).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from common.dati_ente.modelli import IMPORTO, BaseDati, _fk, _i, _id, _Sistema
from common.gestione import Tabella
from common.incentivi.norme import FUNZIONI, SETTORI

SCHEDA = "contabilita.incentivi"
PERC = Numeric(6, 3)
SCAGLIONI, INTERO = "Per scaglioni", "Sull'intero importo"
RITARDO, COSTI = "Ritardo", "Aumento dei costi"


def scelta(etichetta: str, opzioni, **altro: Any) -> dict[str, Any]:
    return _i(etichetta, tipo="scelta", opzioni=list(opzioni), **altro)


def _perc(etichetta: str, **altro: Any) -> dict[str, Any]:
    return _i(etichetta, minimo=0, massimo=100, **altro)


class Regolamento(_Sistema, BaseDati):
    __tablename__ = "incentivi_regolamenti"

    id: Mapped[int] = _id()
    nome: Mapped[str] = mapped_column(String(255), info=_i("Regolamento", aiuto="Atto, numero e data"))
    dal: Mapped[date] = mapped_column(Date, info=_i("Procedure avviate dal"))
    al: Mapped[date | None] = mapped_column(Date, info=_i("al", aiuto="Vuoto se in vigore"))
    provvisorio: Mapped[bool] = mapped_column(Boolean, default=True, info=_i("Valori di prova", aiuto="Sì finché non sono quelli del regolamento approvato"))
    calcolo: Mapped[str] = mapped_column(String(20), default=SCAGLIONI, info=scelta(
        "Aliquote", (SCAGLIONI, INTERO), aiuto="Per scaglioni: ogni fascia ha la sua aliquota, come per le imposte"))  # fmt: skip
    quota_personale: Mapped[Decimal] = mapped_column(PERC, default=Decimal(80), info=_perc("Al personale %", aiuto="Art. 45, comma 3"))
    quota_innovazione: Mapped[Decimal] = mapped_column(PERC, default=Decimal(20), info=_perc("Innovazione e formazione %", aiuto="Art. 45, comma 5"))
    oneri: Mapped[Decimal] = mapped_column(PERC, info=_perc("Contributi dell'ente %", aiuto="Compresi nel fondo: si tolgono per avere il lordo della persona"))
    irap: Mapped[Decimal] = mapped_column(PERC, info=_perc("IRAP %", aiuto="Compresa nel fondo; le quote già liquidate non si ricalcolano (L. 242/2026, art. 1, comma 338)"))
    bim: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("L'ente adotta il BIM (art. 43)", aiuto="Alza del 15% il limite individuale annuo"))
    soglia_minima: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Niente incentivo sotto €", aiuto="Vuoto: nessuna soglia"))


class Aliquota(_Sistema, BaseDati):
    __tablename__ = "incentivi_aliquote"

    id: Mapped[int] = _id()
    regolamento_id: Mapped[int] = _fk("incentivi_regolamenti", "Regolamento", nullable=False)
    settore: Mapped[str] = mapped_column(String(20), info=scelta("Settore", SETTORI))
    oltre: Mapped[Decimal] = mapped_column(IMPORTO, default=Decimal(0), info=_i("Oltre €"))
    fino: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Fino a €", aiuto="Vuoto: senza limite"))
    aliquota: Mapped[Decimal] = mapped_column(PERC, info=_perc("Aliquota %", aiuto="Al massimo 2"))


class QuotaFunzione(_Sistema, BaseDati):
    __tablename__ = "incentivi_funzioni"

    id: Mapped[int] = _id()
    regolamento_id: Mapped[int] = _fk("incentivi_regolamenti", "Regolamento", nullable=False)
    settore: Mapped[str] = mapped_column(String(20), info=scelta("Settore", SETTORI))
    funzione: Mapped[str] = mapped_column(String(80), info=scelta("Funzione", FUNZIONI, aiuto="Allegato I.10"))
    quota: Mapped[Decimal] = mapped_column(PERC, info=_perc("Quota %", aiuto="Della parte al personale; la somma di ogni settore fa 100"))


class Riduzione(_Sistema, BaseDati):
    __tablename__ = "incentivi_riduzioni"

    id: Mapped[int] = _id()
    regolamento_id: Mapped[int] = _fk("incentivi_regolamenti", "Regolamento", nullable=False)
    causa: Mapped[str] = mapped_column(String(20), info=scelta("Causa", (RITARDO, COSTI)))
    oltre: Mapped[Decimal] = mapped_column(PERC, default=Decimal(0), info=_i("Oltre %", minimo=0, aiuto="Dei tempi o dei costi previsti"))
    fino: Mapped[Decimal | None] = mapped_column(PERC, info=_i("Fino a %", minimo=0, aiuto="Vuoto: senza limite"))
    riduzione: Mapped[Decimal] = mapped_column(PERC, info=_perc("Riduzione %", aiuto="Della parte al personale"))


class Fondo(_Sistema, BaseDati):
    __tablename__ = "incentivi_fondi"

    id: Mapped[int] = _id()
    contratto_id: Mapped[int] = _fk("contratti", "Contratto", nullable=False)
    codice: Mapped[str | None] = mapped_column(String(10), info=_i("Codice", sola_lettura=True, aiuto="Del contratto: lo scrive AURA"))
    settore: Mapped[str] = mapped_column(String(20), info=scelta("Settore", SETTORI))
    data_avvio: Mapped[date | None] = mapped_column(Date, info=_i("Avvio della procedura", aiuto="Vuoto: quello del contratto. Decide codice e regolamento"))
    base: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Base di calcolo €", aiuto="Vuoto: importo a base di gara più oneri della sicurezza del contratto"))
    dec_nominato: Mapped[bool | None] = mapped_column(Boolean, info=_i("DEC nominato", aiuto="Servizi e forniture: senza DEC l'incentivo non spetta"))
    vincolato: Mapped[bool | None] = mapped_column(Boolean, info=_i(
        "Fondi europei o vincolati", aiuto="Vuoto: come in Finanziamenti. Sì: non si accantona il 20%"))  # fmt: skip
    ritardo: Mapped[Decimal | None] = mapped_column(PERC, info=_i("Ritardo ingiustificato %", minimo=0, aiuto="Giorni in più sui giorni previsti: lo decide il responsabile"))
    aumento: Mapped[Decimal | None] = mapped_column(PERC, info=_i("Aumento dei costi ingiustificato %", minimo=0, aiuto="Lo decide il responsabile"))
    atto: Mapped[str | None] = mapped_column(String(255), info=_i("Atto", aiuto="Costituzione del gruppo di lavoro"))
    chiuso_il: Mapped[date | None] = mapped_column(Date, info=_i("Chiuso il"))


class Persona(_Sistema, BaseDati):
    __tablename__ = "incentivi_persone"

    id: Mapped[int] = _id()
    nome: Mapped[str] = mapped_column(String(150), info=_i("Nome e cognome"))
    matricola: Mapped[str | None] = mapped_column(String(30), info=_i("Matricola"))
    email: Mapped[str | None] = mapped_column(String(255), info=_i("E-mail"))
    dipendente: Mapped[bool] = mapped_column(Boolean, default=True, info=_i("Dipendente dell'ente", aiuto="Gli esterni non prendono incentivi"))
    dirigente: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Dirigente", aiuto="Per funzioni svolte dal 31/12/2024"))


class Limite(_Sistema, BaseDati):
    """Il limite individuale di un anno: l'importo è facoltativo, basta il controllo fatto dal personale."""

    __tablename__ = "incentivi_limiti"

    id: Mapped[int] = _id()
    persona_id: Mapped[int] = _fk("incentivi_persone", "Persona", nullable=False)
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno", minimo=2023, massimo=2100))
    # il nome comincia con «dichiara_»: una macro non lo può scrivere (common/macro/sicurezza.py)
    dichiara_verificato: Mapped[bool | None] = mapped_column(Boolean, info=_i("Limite verificato dal personale", aiuto="Sì: l'ufficio del personale ha controllato il limite"))
    verificato_il: Mapped[date | None] = mapped_column(Date, info=_i("Verificato il"))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i(
        "Trattamento annuo lordo €", aiuto="Facoltativo, solo per chi è autorizzato: AURA confronta da sola"))  # fmt: skip
    altri_incentivi: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Incentivi da altri enti €", aiuto="Contano nello stesso limite"))


class Incarico(_Sistema, BaseDati):
    """Una persona del gruppo di lavoro con la sua funzione. L'attestazione la scrive solo una persona, dalla pagina."""

    __tablename__ = "incentivi_incarichi"

    id: Mapped[int] = _id()
    fondo_id: Mapped[int] = _fk("incentivi_fondi", "Contratto", nullable=False)
    persona_id: Mapped[int] = _fk("incentivi_persone", "Persona", nullable=False)
    funzione: Mapped[str] = mapped_column(String(80), info=scelta("Funzione", FUNZIONI))
    parte: Mapped[Decimal] = mapped_column(PERC, default=Decimal(100), info=_perc("Parte della funzione %", aiuto="Se la svolgono più persone, o in più anni"))
    atto: Mapped[str | None] = mapped_column(String(255), info=_i("Incarico", aiuto="Atto di nomina"))
    svolta_dal: Mapped[date | None] = mapped_column(Date, info=_i("Svolta dal"))
    svolta_al: Mapped[date | None] = mapped_column(Date, info=_i("Conclusa il", aiuto="Decide l'anno di competenza"))
    svolta: Mapped[Decimal | None] = mapped_column(PERC, info=_i("Attività svolta %", sola_lettura=True))
    attestata_il: Mapped[date | None] = mapped_column(Date, info=_i("Attestata il", sola_lettura=True))
    attestata_da: Mapped[str | None] = mapped_column(String(150), info=_i("Attestata da", sola_lettura=True))
    maturato: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Maturato €", sola_lettura=True, aiuto="Con contributi dell'ente e IRAP, fissato all'attestazione"))
    lordo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Lordo della persona €", sola_lettura=True))


class Liquidazione(_Sistema, BaseDati):
    """Le righe dei prospetti preparati da AURA e, senza incarico, quelle degli anni passati importate dal foglio Excel."""

    __tablename__ = "incentivi_liquidazioni"

    id: Mapped[int] = _id()
    persona_id: Mapped[int] = _fk("incentivi_persone", "Persona", nullable=False)
    contratto_id: Mapped[int | None] = _fk("contratti", "Contratto")
    funzione: Mapped[str | None] = mapped_column(String(80), info=scelta("Funzione", FUNZIONI))
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno di competenza", minimo=2016, massimo=2100))
    lordo: Mapped[Decimal] = mapped_column(IMPORTO, info=_i("Lordo €"))
    oneri: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Contributi dell'ente €"))
    irap: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("IRAP €"))
    prospetto: Mapped[str | None] = mapped_column(String(20), info=_i("Prospetto", sola_lettura=True))
    data_prospetto: Mapped[date | None] = mapped_column(Date, info=_i("Data del prospetto", sola_lettura=True))
    atto: Mapped[str | None] = mapped_column(String(255), info=_i("Atto di liquidazione"))
    data_liquidazione: Mapped[date | None] = mapped_column(Date, info=_i("Liquidato il", aiuto="Vuoto: solo nel prospetto"))
    incarico_id: Mapped[int | None] = _fk("incentivi_incarichi", "Incarico", sola_lettura=True)


TABELLE: dict[str, Tabella] = {
    "incentivi_regolamenti": Tabella(Regolamento, SCHEDA, "dal", lambda o: o.nome),
    "incentivi_aliquote": Tabella(Aliquota, SCHEDA, "oltre", lambda o: f"{o.settore}, oltre {o.oltre}"),
    "incentivi_funzioni": Tabella(QuotaFunzione, SCHEDA, "id", lambda o: o.funzione),
    "incentivi_riduzioni": Tabella(Riduzione, SCHEDA, "id", lambda o: f"{o.causa}, oltre {o.oltre}%"),
    "incentivi_fondi": Tabella(Fondo, SCHEDA, "id", lambda o: o.codice or f"Contratto {o.contratto_id}"),
    "incentivi_persone": Tabella(Persona, SCHEDA, "nome", lambda o: o.nome),
    "incentivi_limiti": Tabella(Limite, SCHEDA, "anno", lambda o: str(o.anno)),
    "incentivi_incarichi": Tabella(Incarico, SCHEDA, "fondo_id", lambda o: o.funzione),
    "incentivi_liquidazioni": Tabella(Liquidazione, SCHEDA, "anno", lambda o: f"{o.anno}, {o.lordo} €"),
}  # fmt: skip
CON_PERSONE = ("incentivi_persone", "incentivi_limiti", "incentivi_incarichi", "incentivi_liquidazioni")
