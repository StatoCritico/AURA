"""Tabelle dell'area contratti che NocoBase non ha, nel database di AURA
(deploy/k8s/sql/0050_aura_contratti_extra.sql). I contratti veri sono in NocoBase
(common/nocobase/modelli.py: contratti, operatori, tipi_contratto, classificazioni, ruoli): qui
li si collega per id e uuid, senza chiave esterna (altro database).

I codici degli appalti sono UNA sola tabella, `codici_appalti` di NocoBase (decisione dell'utente
del 29/11/2026; modello in common/nocobase/modelli.py, importato qui per compatibilità), e il
codice assegnato al contratto è contratti.codice_appalti_id di NocoBase: AURA non ne tiene copie.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id
from common.nocobase.modelli import CodiceAppalti  # noqa: F401  (compatibilità: tabella di NocoBase)

Importo = Numeric(14, 2)


class ContrattoAura(Base):
    """Dati di AURA per un contratto di NocoBase: data di nascita (avvio del procedimento) usata per
    scegliere il codice degli appalti, che si scrive in contratti.codice_appalti_id di NocoBase."""

    __tablename__ = "contratti_aura"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", name="uq_contratti_aura_contratto"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(Integer)  # contratti.id di NocoBase
    contratto_uuid: Mapped[str | None] = mapped_column(String(36))  # contratti.uuid di NocoBase
    data_nascita: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class OrdineLavoro(Base):
    """Ordine di lavoro (OdL) dentro un contratto: incarico con il suo importo, inizio e fine dei lavori.

    Dal 19/12/2026 (decisione dell'utente: «gli OdL ci sono dappertutto. Nei CA non hanno contabilità
    propria, negli altri casi sì. A questo punto gli interventi sono superati, diventano OdL per tutti»)
    l'OdL è l'unico oggetto: gli interventi della tabella `interventi` (ex Bitrix24) sono copiati qui
    dalla migrazione 0115 (`intervento_id`, `bitrix_id` e `codice_precedente` per la tracciabilità) e la
    tabella interventi resta solo in lettura. Nome: «<codice del contratto> OdL NN»
    (common/contratti/odl.py). Nei contratti applicativi SAL e certificati di pagamento seguono il
    contratto; negli altri contratti ogni OdL ha la sua contabilità (sottocartella «OdL NN» in
    49_Contab, atti contabili collegati con `bozze.ordine_id` e numerati per OdL, importi separati)."""

    __tablename__ = "ordini_lavoro"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", "numero", name="uq_odl_contratto_numero"),
                      UniqueConstraint("ente_id", "intervento_id", name="uq_odl_intervento"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    contratto_id: Mapped[int] = mapped_column(Integer)  # contratti.id di NocoBase
    contratto_uuid: Mapped[str | None] = mapped_column(String(36))
    numero: Mapped[int] = mapped_column(Integer)
    # 0064: emesso, in corso, sospeso, concluso, annullato (gli annullati non contano nell'ordinato)
    stato: Mapped[str] = mapped_column(String(20), default="emesso", server_default="emesso")
    oggetto: Mapped[str | None] = mapped_column(Text)
    progetto: Mapped[str | None] = mapped_column(String(255))
    cup: Mapped[str | None] = mapped_column(String(20))
    data_emissione: Mapped[date | None] = mapped_column(Date)
    data_avvio: Mapped[date | None] = mapped_column(Date)
    data_fine: Mapped[date | None] = mapped_column(Date)
    importo: Mapped[Decimal | None] = mapped_column(Importo)
    capitolo: Mapped[str | None] = mapped_column(String(100))
    sede_id: Mapped[int | None] = mapped_column(Integer)  # sedi.id di NocoBase
    note: Mapped[str | None] = mapped_column(Text)
    # 0114: dagli interventi (lavori, servizi, forniture), classificazione funzionale e RUP per nome
    categoria: Mapped[str | None] = mapped_column(String(10))
    classificazione_id: Mapped[int | None] = mapped_column(Integer)  # classificazioni.id
    rup_nome: Mapped[str | None] = mapped_column(String(100))
    # 0114/0115: tracciabilità degli interventi convertiti (codice dell'intervento, es. I25-12;
    # interventi.id; id dell'elemento di Bitrix24). Solo i nuovi OdL prendono la numerazione nuova.
    codice_precedente: Mapped[str | None] = mapped_column(String(30))
    intervento_id: Mapped[int | None] = mapped_column(Integer)
    bitrix_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RupAnagrafica(Base):
    """Anagrafica di un RUP per gli atti (0093, progettazione/aura_rup.md): i dati che la tabella
    `rup` dell'archivio non ha. La tabella `rup` resta com'è (nome, e-mail, titolo, nome per i
    documenti: AURA non ne altera la struttura); qui, per `rup.id`, nome e cognome separati, la
    forma del testo (maschile/femminile, come scritta nel documento), luogo e data di nascita,
    codice fiscale, unità operativa e l'origine dell'importazione.

    Codice fiscale e data di nascita sono cifrati con CHIAVE_CIFRATURA (common/cifratura.py):
    chi legge il database non li vede; l'API li decifra solo per chi ha «Usa» sulla scheda RUP e
    per gli atti. L'impronta (HMAC-SHA256 con la stessa chiave) serve a riconoscere lo stesso
    codice fiscale senza decifrare."""

    __tablename__ = "rup_anagrafica"
    __table_args__ = (UniqueConstraint("ente_id", "rup_id", name="uq_rup_anagrafica_rup"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    rup_id: Mapped[int] = mapped_column(Integer)  # rup.id della tabella dell'archivio
    email: Mapped[str | None] = mapped_column(String(255))  # copia di rup.email al momento della scrittura
    nome: Mapped[str | None] = mapped_column(String(100))
    cognome: Mapped[str | None] = mapped_column(String(150))
    titolo: Mapped[str | None] = mapped_column(String(30))
    forma: Mapped[str | None] = mapped_column(String(10))  # maschile / femminile
    luogo_nascita: Mapped[str | None] = mapped_column(String(150))
    data_nascita_cifrata: Mapped[str | None] = mapped_column(Text)
    data_nascita_formato: Mapped[str | None] = mapped_column(String(20))  # gg/mm/aaaa, g mese aaaa...
    codice_fiscale_cifrato: Mapped[str | None] = mapped_column(Text)
    codice_fiscale_impronta: Mapped[str | None] = mapped_column(String(64))
    unita_operativa: Mapped[str | None] = mapped_column(String(255))
    articolo_uo: Mapped[str | None] = mapped_column(String(10))  # «l’», «la »... come nel documento
    testo_seguente: Mapped[str | None] = mapped_column(String(500))  # dopo «individuato quale»
    fonte_import: Mapped[str | None] = mapped_column(String(255))  # nome del file Word
    importato_il: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class RupImpostazioni(Base):
    """Impostazioni dell'importazione dei RUP per ente: il modello dell'e-mail ({nome}.{cognome}@…)
    e le regole per nomi e cognomi multipli (common/contratti/rup_import.py, RegoleEmail)."""

    __tablename__ = "rup_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    impostazioni_json: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
