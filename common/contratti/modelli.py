"""Tabelle dell'area contratti che NocoBase non aveva, nel database di AURA
(deploy/k8s/sql/0050_aura_contratti_extra.sql, 0093, 0121). I contratti veri sono le tabelle dei dati
(common/nocobase/modelli.py: contratti, cig, cup, operatori, tipi_contratto, classificazioni, ruoli): qui
li si collega per id e uuid, senza chiave esterna (potevano stare in un altro database).

Dal 10/12/2026 (migrazione 0120) la data di nascita del contratto è contratti.data_avvio_procedura e la
tabella `contratti_aura` non c'è più; le proposte dei RUP sono in `proposte_contratto` (0121).

I codici degli appalti sono UNA sola tabella, `codici_appalti` di NocoBase (decisione dell'utente
del 29/11/2026; modello in common/nocobase/modelli.py, importato qui per compatibilità), e il
codice assegnato al contratto è contratti.codice_appalti_id di NocoBase: AURA non ne tiene copie.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id
from common.nocobase.modelli import CodiceAppalti  # noqa: F401  (compatibilità: tabella di NocoBase)

Importo = Numeric(14, 2)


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
    # migrazione 0151 (23/12/2026): strutture dell'ente in cui presta servizio, una o più (incarichi ad interim):
    # [{"struttura_id", "interim"}]; vuoto: la struttura si cerca dal testo di unita_operativa
    unita_json: Mapped[list | None] = mapped_column(JSON)
    qualifica: Mapped[str | None] = mapped_column(String(150))  # «Dirigente Ingegnere»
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
    """Modulo RUP («Contratti → Nuovi affidamenti», migrazione 0121): un affidamento diretto preparato da un
    RUP. Stati: bozza (anche incompleta, più d'una in parallelo) → inviata («Invia» con il modulo completo
    per la sua natura) → presa_in_carico (presa da un amministrativo o assegnata a un collega:
    `assegnatario_id`) → creata (riga in `contratti`, cartella, dichiarazioni, preventivi spostati) oppure
    respinta (il RUP corregge e invia di nuovo). Il titolo (`oggetto_esteso`) lo conferma l'amministrativo
    (`oggetto_confermato_il`), che imposta anche CPV e CCNL. Regole in common/contratti/proposte.py."""

    __tablename__ = "proposte_contratto"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    rup_utente_id: Mapped[str | None] = mapped_column(String(36))  # users.id
    rup_email: Mapped[str | None] = mapped_column(String(255))
    stato: Mapped[str] = mapped_column(String(20), default=BOZZA, server_default=BOZZA)
    procedura: Mapped[str | None] = mapped_column(String(40), default="affidamento_diretto")
    tipo_contratto_id: Mapped[int | None] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"))
    anno: Mapped[int | None] = mapped_column(SmallInteger)
    struttura_id: Mapped[str | None] = mapped_column(String(36))  # 0151: unità operativa dell'affidamento
    categoria: Mapped[str | None] = mapped_column(String(1))
    natura: Mapped[str | None] = mapped_column(String(30))
    dec_nome: Mapped[str | None] = mapped_column(String(150))
    dec_email: Mapped[str | None] = mapped_column(String(255))
    # 21/12/2026 (migrazione 0131): professionista esterno (True) o dipendente (False); il RUP è sempre interno
    dec_esterno: Mapped[bool | None] = mapped_column(Boolean)
    cse_nome: Mapped[str | None] = mapped_column(String(150))
    cse_email: Mapped[str | None] = mapped_column(String(255))
    cse_esterno: Mapped[bool | None] = mapped_column(Boolean)
    soa_categorie: Mapped[list | None] = mapped_column(JSON)  # OG/OS, una o più
    tipo_intervento: Mapped[str | None] = mapped_column(String(40))
    oggetto_rup: Mapped[str | None] = mapped_column(Text)
    oggetto_esteso: Mapped[str | None] = mapped_column(Text)
    oggetto_compatto: Mapped[str | None] = mapped_column(String(25))  # proposto da AURA, lo rivede l'amministrativo
    oggetto_confermato_il: Mapped[datetime | None] = mapped_column(DateTime)
    motivazione: Mapped[str | None] = mapped_column(Text)
    cup: Mapped[list | None] = mapped_column(JSON)  # codici CUP, il primo è il principale
    cpv: Mapped[str | None] = mapped_column(String(12))
    cpv_rup: Mapped[str | None] = mapped_column(String(12))  # 0139: proposto dal RUP; `cpv` lo conferma l'attivatore
    cpv_secondari: Mapped[list | None] = mapped_column(JSON)
    finanziamento: Mapped[str | None] = mapped_column(String(40))  # stato, regione, aziendale (con virgole)
    finanziamento_dettaglio: Mapped[str | None] = mapped_column(String(255))
    opzione: Mapped[bool | None] = mapped_column(Boolean)
    importo_opzioni: Mapped[Decimal | None] = mapped_column(Importo)
    data_opzione: Mapped[date | None] = mapped_column(Date)
    sicurezza: Mapped[str | None] = mapped_column(String(40))
    importo_base: Mapped[Decimal | None] = mapped_column(Importo)
    oneri_sicurezza: Mapped[Decimal | None] = mapped_column(Importo)
    # migrazione 0136 (22/12/2026): oneri in euro o in percentuale; importo a base d'asta con gli oneri compresi
    oneri_sicurezza_tipo: Mapped[str | None] = mapped_column(String(12))
    oneri_sicurezza_percentuale: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    oneri_inclusi: Mapped[bool | None] = mapped_column(Boolean)
    sconto_tipo: Mapped[str | None] = mapped_column(String(12))
    sconto_euro: Mapped[Decimal | None] = mapped_column(Importo)
    sconto_percentuale: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    importo_offerto: Mapped[Decimal | None] = mapped_column(Importo)  # 0139: sconto_tipo «offerta_pu»
    valore_complessivo: Mapped[Decimal | None] = mapped_column(Importo)
    importo_contrattuale: Mapped[Decimal | None] = mapped_column(Importo)
    manodopera_tipo: Mapped[str | None] = mapped_column(String(12))
    manodopera_euro: Mapped[Decimal | None] = mapped_column(Importo)
    manodopera_percentuale: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    iva_percentuale: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    piu_preventivi: Mapped[bool | None] = mapped_column(Boolean)
    numero_preventivi: Mapped[int | None] = mapped_column(SmallInteger)
    ccnl: Mapped[str | None] = mapped_column(String(255))
    data_completamento: Mapped[date | None] = mapped_column(Date)
    operatore_id: Mapped[int | None] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"))
    operatore_nome: Mapped[str | None] = mapped_column(String(255))
    operatore_piva: Mapped[str | None] = mapped_column(String(16))
    operatore_cf: Mapped[str | None] = mapped_column(String(16))
    importo_preventivo: Mapped[Decimal | None] = mapped_column(Importo)  # = importo_contrattuale (22/12/2026)
    dichiara_esperienze: Mapped[bool | None] = mapped_column(Boolean)
    dichiara_congruita: Mapped[bool | None] = mapped_column(Boolean)
    controllo_importi: Mapped[dict | None] = mapped_column(JSON)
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
    documenti: Mapped[list | None] = mapped_column(JSON)  # documenti scritti nella cartella del contratto
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class AllegatoProposta(Base):
    """Preventivo o altro file allegato al modulo RUP (migrazione 0121): nell'archivio dell'app
    (ARCHIVIO_DIR, `percorso`) finché il contratto non esiste, poi spostato nella sua cartella
    (`spostato_in`, fase 01_Istruttoria) e tolto dall'archivio."""

    __tablename__ = "proposte_allegati"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    proposta_id: Mapped[str] = mapped_column(ForeignKey("proposte_contratto.id", ondelete="CASCADE"))
    tipo: Mapped[str] = mapped_column(String(20), default="preventivo", server_default="preventivo")
    nome_file: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str | None] = mapped_column(String(100))
    percorso: Mapped[str | None] = mapped_column(String(400))
    sha256: Mapped[str | None] = mapped_column(String(64))
    dimensione: Mapped[int | None] = mapped_column(BigInteger().with_variant(Integer(), "sqlite"))
    testo: Mapped[str | None] = mapped_column(Text().with_variant(Text(), "sqlite"))
    spostato_in: Mapped[str | None] = mapped_column(String(400))
    caricato_da: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
