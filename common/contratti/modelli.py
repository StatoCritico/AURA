"""Tabelle dell'area contratti che NocoBase non aveva, nel database di AURA
(deploy/k8s/sql/0050_aura_contratti_extra.sql, 0093, 0099). I contratti veri sono le tabelle dei dati
(common/nocobase/modelli.py: contratti, cig, cup, operatori, tipi_contratto, classificazioni, ruoli): qui
li si collega per id e uuid, senza chiave esterna (potevano stare in un altro database).

Dal 10/12/2026 (migrazione 0098) la data di nascita del contratto è contratti.data_avvio_procedura e la
tabella `contratti_aura` non c'è più; le proposte dei RUP sono in `proposte_contratto` (0099).

I codici degli appalti sono UNA sola tabella, `codici_appalti` di NocoBase (decisione dell'utente
del 29/11/2026; modello in common/nocobase/modelli.py, importato qui per compatibilità), e il
codice assegnato al contratto è contratti.codice_appalti_id di NocoBase: AURA non ne tiene copie.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, BigInteger, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id
from common.nocobase.modelli import CodiceAppalti  # noqa: F401  (compatibilità: tabella di NocoBase)

Importo = Numeric(14, 2)


class OrdineLavoro(Base):
    """Ordine di lavoro (OdL) dentro un affidamento o un contratto applicativo di NocoBase:
    incarico distinto per progetto e avvio, ma l'oggetto contrattuale resta il contratto (ruoli e
    contabilità sono del contratto; l'OdL porta il capitolo contabile). Gli interventi di Bitrix24
    (tabella interventi di NocoBase) hanno solo il numero dell'OdL come testo."""

    __tablename__ = "ordini_lavoro"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", "numero", name="uq_odl_contratto_numero"),)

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


# stati del modulo RUP (proposte_contratto.stato)
BOZZA, INVIATA, PRESA_IN_CARICO, RESPINTA, CREATA = "bozza", "inviata", "presa_in_carico", "respinta", "creata"
STATI_PROPOSTA = (BOZZA, INVIATA, PRESA_IN_CARICO, RESPINTA, CREATA)


class PropostaContratto(Base):
    """Modulo RUP: proposta di contratto scritta da un RUP (migrazione 0099, progettazione/aura_contratti.md).
    Stati: bozza → inviata («Crea» con i campi obbligatori) → presa_in_carico (presa da un amministrativo
    o assegnata a un collega: `assegnatario_id`) → creata (riga in `contratti`, cartella e dichiarazioni
    di conflitto di interessi) oppure respinta (il RUP corregge e preme di nuovo «Crea»). L'oggetto esteso
    lo conferma l'amministrativo (`oggetto_confermato_il`); `sedi` non si usa più (11/12/2026).
    Regole e controlli in common/contratti/proposte.py."""

    __tablename__ = "proposte_contratto"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    rup_utente_id: Mapped[str | None] = mapped_column(String(36))  # users.id
    rup_email: Mapped[str | None] = mapped_column(String(255))
    stato: Mapped[str] = mapped_column(String(20), default=BOZZA, server_default=BOZZA)
    categoria: Mapped[str | None] = mapped_column(String(1))
    tipo_contratto_id: Mapped[int | None] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"))
    padre_id: Mapped[int | None] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"))
    anno: Mapped[int | None] = mapped_column(SmallInteger)
    oggetto_rup: Mapped[str | None] = mapped_column(Text)
    oggetto_esteso: Mapped[str | None] = mapped_column(Text)
    oggetto_compatto: Mapped[str | None] = mapped_column(String(25))  # generato dall'oggetto esteso
    oggetto_confermato_il: Mapped[datetime | None] = mapped_column(DateTime)  # l'amministrativo ha confermato l'esteso
    motivazione: Mapped[str | None] = mapped_column(Text)
    importo_stimato: Mapped[Decimal | None] = mapped_column(Importo)
    importo_opzioni: Mapped[Decimal | None] = mapped_column(Importo)
    procedura: Mapped[str | None] = mapped_column(String(40))
    finanziamento: Mapped[str | None] = mapped_column(String(40))
    finanziamento_dettaglio: Mapped[str | None] = mapped_column(String(255))
    cup: Mapped[list | None] = mapped_column(JSON)  # codici CUP, il primo è il principale
    cui: Mapped[str | None] = mapped_column(String(21))
    ambito: Mapped[str | None] = mapped_column(String(20))
    sedi: Mapped[list | None] = mapped_column(JSON)  # non più usata (decisione dell'11/12/2026)
    dec_nome: Mapped[str | None] = mapped_column(String(150))
    dec_email: Mapped[str | None] = mapped_column(String(255))
    durata_giorni: Mapped[int | None] = mapped_column(Integer)
    data_avvio_prevista: Mapped[date | None] = mapped_column(Date)
    operatore_proposto: Mapped[str | None] = mapped_column(String(255))
    note_rup: Mapped[str | None] = mapped_column(Text)
    note_amministrativo: Mapped[str | None] = mapped_column(Text)
    motivo_respinta: Mapped[str | None] = mapped_column(Text)
    inviata_il: Mapped[datetime | None] = mapped_column(DateTime)
    presa_da: Mapped[str | None] = mapped_column(String(36))  # users.id
    presa_il: Mapped[datetime | None] = mapped_column(DateTime)
    assegnatario_id: Mapped[str | None] = mapped_column(String(36))  # users.id (sigla e referente)
    contratto_id: Mapped[int | None] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"))
    creata_il: Mapped[datetime | None] = mapped_column(DateTime)
    cartella: Mapped[str | None] = mapped_column(String(400))
    documenti: Mapped[list | None] = mapped_column(JSON)  # percorsi delle dichiarazioni create
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
