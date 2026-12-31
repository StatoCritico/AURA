"""Subappalti – tabelle (migrazione 0242), con le regole delle tabelle dei dati (valido_al: nessuna riga si cancella)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from common.dati_ente.modelli import IMPORTO, BaseDati, _fk, _i, _id, _Sistema
from common.gestione import Tabella
from common.subappalti import norme as N

SCHEDA = "contratti.subappalti"


def scelta(etichetta: str, opzioni, **altro: Any) -> dict[str, Any]:
    return _i(etichetta, tipo="scelta", opzioni=list(opzioni), **altro)


class Subappalto(_Sistema, BaseDati):
    __tablename__ = "subappalti"

    id: Mapped[int] = _id()
    # nei fogli dell'ufficio c'è il codice o il CIG: AURA trova il contratto e, se non c'è, la riga resta da abbinare
    contratto: Mapped[str | None] = mapped_column(String(60), info=_i("Codice contratto o CIG", aiuto="Basta questo: AURA trova il contratto"))
    contratto_id: Mapped[int | None] = _fk("contratti", "Contratto collegato")
    tipo: Mapped[str] = mapped_column(String(30), default=N.SUBAPPALTO, info=scelta("Tipo", N.TIPI, aiuto="Il subaffidamento si comunica soltanto"))
    natura: Mapped[str | None] = mapped_column(String(40), info=scelta("Natura", N.NATURE, aiuto="Serve a distinguere subappalto e subaffidamento (art. 119 c. 2 e 3)"))
    impresa: Mapped[str] = mapped_column(String(200), info=_i("Impresa"))
    impresa_cf: Mapped[str | None] = mapped_column(String(16), info=_i("Codice fiscale o partita IVA", aiuto="Vuoto: dagli operatori, se l'impresa c'è"))
    dimensione: Mapped[str | None] = mapped_column(String(20), info=scelta("Dimensione", N.DIMENSIONI, aiuto="Per il pagamento diretto e la quota delle PMI"))
    affidante: Mapped[str | None] = mapped_column(String(200), info=_i("Affidato da", aiuto="Solo a cascata: il subappaltatore che affida"))
    lavorazioni: Mapped[str | None] = mapped_column(String(500), info=_i("Lavorazioni"))
    categoria: Mapped[str | None] = mapped_column(String(40), info=_i("Categoria", aiuto="Es. OG1, OS28, pulizie"))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo €", aiuto="IVA esclusa, con gli oneri della sicurezza"))
    sicurezza: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Oneri della sicurezza €", aiuto="Compresi nell'importo, senza ribasso"))
    manodopera: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Manodopera €", aiuto="Costo della manodopera e del personale"))
    ccnl: Mapped[str | None] = mapped_column(String(160), info=_i("CCNL"))
    protocollo: Mapped[str | None] = mapped_column(String(60), info=_i("Protocollo"))
    data_istanza: Mapped[date | None] = mapped_column(Date, info=_i("Data dell'istanza", aiuto="Data di arrivo; per i subaffidamenti, della comunicazione"))
    stato: Mapped[str] = mapped_column(String(20), default=N.DA_ISTRUIRE, info=scelta("Stato", N.STATI))
    proroga_giorni: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Proroga (giorni)", minimo=1, massimo=60, aiuto="Una sola volta, con il motivo"))
    proroga_motivo: Mapped[str | None] = mapped_column(String(500), info=_i("Motivo della proroga"))
    sospeso_dal: Mapped[date | None] = mapped_column(Date, info=_i("Termine sospeso dal", aiuto="Es. data della richiesta di integrazione"))
    sospeso_al: Mapped[date | None] = mapped_column(Date, info=_i("Termine sospeso al", aiuto="Es. arrivo dei documenti; vuoto se ancora sospeso"))
    sospeso_motivo: Mapped[str | None] = mapped_column(String(500), info=_i("Motivo della sospensione"))
    atto: Mapped[str | None] = mapped_column(String(255), info=_i("Atto", aiuto="Autorizzazione o diniego: numero"))
    data_atto: Mapped[date | None] = mapped_column(Date, info=_i("Data dell'atto"))
    data_inizio: Mapped[date | None] = mapped_column(Date, info=_i("Inizio delle prestazioni"))
    pagamento_diretto: Mapped[bool | None] = mapped_column(Boolean, info=_i("Pagamento diretto", aiuto="Art. 119 c. 11"))
    revisione_prezzi: Mapped[bool | None] = mapped_column(Boolean, info=_i("Clausola di revisione dei prezzi", aiuto="Art. 119 c. 2-bis"))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("Documento", aiuto="Percorso del file o della cartella"))


class TipoDocumento(_Sistema, BaseDati):
    """Elenco modificabile dei documenti da ricevere."""

    __tablename__ = "subappalti_tipi_documento"

    id: Mapped[int] = _id()
    nome: Mapped[str] = mapped_column(String(160), info=_i("Documento"))
    momento: Mapped[str] = mapped_column(String(30), default=N.AUTORIZZAZIONE, info=scelta("Serve per", N.MOMENTI))
    per_tipo: Mapped[str] = mapped_column(String(24), default=N.TUTTI, info=scelta("Vale per", N.PER_TIPO))
    obbligatorio: Mapped[bool] = mapped_column(Boolean, default=True, info=_i("Obbligatorio"))
    norma: Mapped[str | None] = mapped_column(String(160), info=_i("Norma"))


class DocumentoRicevuto(_Sistema, BaseDati):
    __tablename__ = "subappalti_documenti"

    id: Mapped[int] = _id()
    subappalto_id: Mapped[int] = _fk("subappalti", "Subappalto", nullable=False)
    tipo_id: Mapped[int] = _fk("subappalti_tipi_documento", "Documento", nullable=False)
    ricevuto_il: Mapped[date] = mapped_column(Date, info=_i("Ricevuto il"))
    scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Scadenza", aiuto="Es. validità del DURC"))
    protocollo: Mapped[str | None] = mapped_column(String(60), info=_i("Protocollo"))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("File", aiuto="Percorso del file"))


def etichetta(o: Any) -> str:
    return " – ".join(x for x in (o.contratto, o.impresa, o.categoria or (o.lavorazioni or "")[:60]) if x)


TABELLE: dict[str, Tabella] = {
    "subappalti": Tabella(Subappalto, SCHEDA, "data_istanza", etichetta),
    "subappalti_documenti": Tabella(DocumentoRicevuto, SCHEDA, "ricevuto_il", lambda o: f"documento del {o.ricevuto_il:%d/%m/%Y}"),
    "subappalti_tipi_documento": Tabella(TipoDocumento, SCHEDA, "id", lambda o: o.nome),
}
