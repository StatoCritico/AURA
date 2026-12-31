"""Garanzie e polizze – tabelle (migrazione 0241). Il registro ha le regole delle tabelle dei dati (valido_al: nessuna riga si cancella); gli esami delle
polizze (macro M7) sono righe di AURA, con il file nell'archivio."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from common.dati_ente.modelli import IMPORTO, BaseDati, _fk, _i, _id, _Sistema
from common.gestione import Tabella
from common.models import Base, nuovo_id

PERC = Numeric(6, 3)
IdLungo = BigInteger().with_variant(Integer(), "sqlite")

PROVVISORIA, DEFINITIVA, ANTICIPAZIONE, RATA_SALDO = "Provvisoria", "Definitiva", "Anticipazione", "Rata di saldo"
BUON_ADEMPIMENTO, RISOLUZIONE = "Buon adempimento", "Per la risoluzione"
CAR, DECENNALE, PROFESSIONALE, ALTRA = "CAR e RCT", "Postuma decennale", "Responsabilità professionale", "Altra"
FIDEIUSSORIE = (PROVVISORIA, DEFINITIVA, ANTICIPAZIONE, RATA_SALDO, BUON_ADEMPIMENTO, RISOLUZIONE)
TIPI = (*FIDEIUSSORIE, CAR, DECENNALE, PROFESSIONALE, ALTRA)
RITENUTA = "Ritenuta sui SAL"
FORME = ("Polizza fideiussoria", "Fideiussione bancaria", "Cauzione", "Polizza assicurativa", RITENUTA)
ATTIVA, NON_RICHIESTA = "Attiva", "Non richiesta"
STATI = (ATTIVA, "Svincolata", "Sostituita", "Escussa", NON_RICHIESTA)
NESSUNA, ISO, PMI = "Nessuna", "ISO 9000 (30%)", "Micro, piccola e media impresa (50%)"
DA_FARE, CONFERMATA, NON_CONFERMATA = "Da fare", "Confermata", "Non confermata"
CONTROLLI = (DA_FARE, "Chiesto", CONFERMATA, NON_CONFERMATA)


def _scelta(etichetta: str, opzioni, **altro: Any) -> dict[str, Any]:
    return _i(etichetta, tipo="scelta", opzioni=list(opzioni), **altro)


class Garanzia(_Sistema, BaseDati):
    """`sinonimi`: altri titoli della colonna accettati nell'importazione dal foglio dell'ufficio."""

    __tablename__ = "garanzie"

    id: Mapped[int] = _id()
    contratto_id: Mapped[int] = _fk("contratti", "Contratto", nullable=False, aiuto="Nel foglio basta il codice del contratto o il CIG",
                                    sinonimi=["Codice"])  # fmt: skip
    tipo: Mapped[str] = mapped_column(String(40), default=DEFINITIVA, info=_scelta("Tipo", TIPI, sinonimi=["Tipo di garanzia", "Tipo garanzia"]))
    stato: Mapped[str] = mapped_column(String(20), default=ATTIVA, info=_scelta(
        "Stato", STATI, aiuto="«Non richiesta»: garanzia definitiva non chiesta sotto soglia, con la motivazione nelle note"))
    forma: Mapped[str | None] = mapped_column(String(30), info=_scelta("Forma", FORME))
    garante: Mapped[str | None] = mapped_column(String(255), info=_i("Garante", sinonimi=["Compagnia", "Banca o compagnia", "Fideiussore", "Assicurazione"]))
    numero: Mapped[str | None] = mapped_column(String(80), info=_i("Numero", sinonimi=["N. polizza", "Numero polizza", "Polizza n."]))
    importo_dovuto: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i(
        "Importo dovuto €", minimo=0, aiuto="Vuoto: lo calcola AURA (Calcoli). Se lo scrivi, vale il tuo", sinonimi=["Dovuto", "Importo dovuto"]))
    importo_prestato: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i(
        "Importo prestato €", minimo=0, aiuto="Quello iniziale della polizza, prima degli svincoli",
        sinonimi=["Importo", "Importo polizza", "Importo garantito", "Somma garantita", "Somma assicurata", "Importo prestato"]))  # fmt: skip
    decorrenza: Mapped[date | None] = mapped_column(Date, info=_i("Decorrenza", sinonimi=["Data di emissione", "Data polizza", "Dal"]))
    scadenza: Mapped[date | None] = mapped_column(Date, info=_i(
        "Scadenza", aiuto="Vuoto se vale fino al collaudo o allo svincolo", sinonimi=["Data scadenza", "Scadenza polizza", "Al"]))
    svincolato: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Svincolato €", minimo=0, sinonimi=["Svincolato", "Importo svincolato"]))
    svincolato_il: Mapped[date | None] = mapped_column(Date, info=_i("Svincolata il", sinonimi=["Data svincolo", "Svincolato il"]))
    base_importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i(
        "Importo da garantire €", minimo=0, aiuto="Anticipazione erogata o rata di saldo; vuoto: AURA lo cerca nella contabilità"))
    mesi_interessi: Mapped[int | None] = mapped_column(Integer, info=_i(
        "Mesi per gli interessi", minimo=0, massimo=240, aiuto="Anticipazione: mesi per il recupero. Rata di saldo: vuoto = 24"))
    massimale_rct: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Massimale RCT €", minimo=0))
    ribasso: Mapped[Decimal | None] = mapped_column(PERC, info=_i("Ribasso %", minimo=0, massimo=100, aiuto="Vuoto: dagli importi del contratto"))
    riduzione: Mapped[str | None] = mapped_column(String(40), info=_scelta("Riduzione", (NESSUNA, ISO, PMI), aiuto="Solo sopra soglia (art. 106 c. 8)"))
    digitale: Mapped[bool | None] = mapped_column(Boolean, info=_i("Verificabile in rete (−10%)", aiuto="Fideiussione digitale, art. 106 cc. 3 e 8"))
    altre_certificazioni: Mapped[Decimal | None] = mapped_column(PERC, info=_i(
        "Altre certificazioni %", minimo=0, massimo=20, aiuto="Fino al 20%, se previste negli atti di gara (allegato II.13)"))
    controllo: Mapped[str] = mapped_column(String(20), default=DA_FARE, info=_scelta("Controllo presso il garante", CONTROLLI))
    controllo_data: Mapped[date | None] = mapped_column(Date, info=_i("Data del controllo"))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("Documento", aiuto="Nome o percorso del file"))


def _etichetta(g: Garanzia) -> str:
    return " – ".join(x for x in (g.tipo, g.garante, f"n. {g.numero}" if g.numero else None) if x)


TABELLE: dict[str, Tabella] = {"garanzie": Tabella(Garanzia, "contratti.garanzie", "scadenza", _etichetta)}


class EsameGaranzia(Base):
    """Esame di una polizza: il file, il contratto e l'esito punto per punto. `stato` come i lavori del worker (common/models.StatoVerifica)."""

    __tablename__ = "garanzie_esami"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), index=True)
    utente_id: Mapped[str | None] = mapped_column(String(36))
    contratto_id: Mapped[int] = mapped_column(IdLungo, index=True)
    garanzia_id: Mapped[int | None] = mapped_column(IdLungo, index=True)  # garanzie.id, quando è nel registro
    tipo: Mapped[str | None] = mapped_column(String(40))  # vuoto: lo cerca AURA nel testo
    nome: Mapped[str] = mapped_column(String(255))
    percorso: Mapped[str] = mapped_column(String(400))  # nell'archivio dell'app
    sha256: Mapped[str] = mapped_column(String(64))
    stato: Mapped[str] = mapped_column(String(20), default="IN_CODA")
    esito: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    errore: Mapped[str | None] = mapped_column(Text)
    tentativi: Mapped[int] = mapped_column(Integer, default=0)
    creato_da: Mapped[str | None] = mapped_column(String(150))
    avviato_il: Mapped[datetime | None] = mapped_column(DateTime)
    completato_il: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
