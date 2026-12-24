"""Tabelle della scheda Contabilità → Liquidazione (migrazione 0175, 23/12/2026): dal prelievo delle fatture alla firma del
RUP e alla trasmissione agli amministrativi.

Una fattura senza [Pratica] è «da esaminare»: la pratica nasce alla prima operazione. Lo stato mostrato tiene conto anche di
quello della fattura (liquidazione.stato_giro). I file stanno nell'archivio dell'app, qui il percorso relativo e l'impronta.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, SmallInteger, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.contabilita.modelli import IdLungo, Importo, _ente
from common.models import Base, nuovo_id

DA_ESAMINARE, IN_FIRMA, FIRMATA, TRASMESSA, LIQUIDATA, RESPINTA, CONTESTATA = (
    "da_esaminare", "in_firma", "firmata", "trasmessa", "liquidata", "respinta", "contestata")  # fmt: skip
STATI = {DA_ESAMINARE: "Da esaminare", IN_FIRMA: "In firma", FIRMATA: "Firmata", TRASMESSA: "Trasmessa", LIQUIDATA: "Liquidata",
         RESPINTA: "Respinta", CONTESTATA: "Contestata"}  # fmt: skip

PDF, ATTESTAZIONE, ORIGINALE = "pdf", "attestazione", "originale"
CONTENUTI = {PDF: "PDF leggibile della fattura", ATTESTAZIONE: "Attestazione e fattura in un unico PDF",
             ORIGINALE: "File originale (XML, p7m o PDF)"}  # fmt: skip


class Pratica(Base):
    """Giro di una fattura. `codice`: codice breve che resta uguale in ogni file prodotto (F-7K3Q)."""

    __tablename__ = "liquidazione_pratiche"
    __table_args__ = (UniqueConstraint("fattura_id", name="uq_liquidazione_pratiche_fattura"),
                      UniqueConstraint("ente_id", "codice", name="uq_liquidazione_pratiche_codice"))  # fmt: skip

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = _ente()
    fattura_id: Mapped[str] = mapped_column(ForeignKey("fatture.id", ondelete="CASCADE"))
    codice: Mapped[str] = mapped_column(String(8))
    stato: Mapped[str] = mapped_column(String(12), default=DA_ESAMINARE)
    motivo: Mapped[str | None] = mapped_column(Text)  # di contestazione, rifiuto o rinvio al RUP
    rimandata: Mapped[bool] = mapped_column(Boolean, default=False)  # dagli amministrativi: il motivo è il loro
    senza_cig_motivo: Mapped[str | None] = mapped_column(Text)  # perché si trasmette senza un contratto
    documento_id: Mapped[str | None] = mapped_column(String(36))  # liquidazione_documenti: quello in corso
    trasmissione_id: Mapped[str | None] = mapped_column(String(36))  # l'ultima; presa prima dell'invio, evita i doppi
    data_liquidazione: Mapped[date | None] = mapped_column(Date)
    atto: Mapped[str | None] = mapped_column(String(100))  # numero dell'atto di liquidazione o del mandato
    importo_liquidato: Mapped[Decimal | None] = mapped_column(Importo)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    aggiornato_da: Mapped[str | None] = mapped_column(String(150))


class Lotto(Base):
    """Documenti scaricati insieme per la firma. `attestazione`: le sole frasi confermate dal RUP con la spunta."""

    __tablename__ = "liquidazione_lotti"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = _ente()
    nome: Mapped[str] = mapped_column(String(40))  # aaaa-mm-gg_NN
    utente: Mapped[str] = mapped_column(String(150), index=True)  # username
    firmatario: Mapped[str | None] = mapped_column(String(255))
    contenuto: Mapped[str] = mapped_column(String(12), default=PDF)
    attestazione: Mapped[dict | None] = mapped_column(JSON)  # {"titolo", "premessa", "voci": [...]}
    stato: Mapped[str] = mapped_column(String(10), default="aperto")  # aperto, chiuso, annullato
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    chiuso_il: Mapped[datetime | None] = mapped_column(DateTime)


class Documento(Base):
    """File da firmare di una fattura e, dopo il ricarico, il file firmato. `sha256` vuoto = ancora da preparare."""

    __tablename__ = "liquidazione_documenti"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    lotto_id: Mapped[str] = mapped_column(ForeignKey("liquidazione_lotti.id", ondelete="CASCADE"), index=True)
    fattura_id: Mapped[str] = mapped_column(ForeignKey("fatture.id", ondelete="CASCADE"), index=True)
    nome_file: Mapped[str] = mapped_column(String(200))
    percorso: Mapped[str | None] = mapped_column(String(400))
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    dimensione: Mapped[int | None] = mapped_column(IdLungo)
    errore: Mapped[str | None] = mapped_column(Text)  # perché non si è potuto preparare
    annullato: Mapped[bool] = mapped_column(Boolean, default=False)
    firmato_nome: Mapped[str | None] = mapped_column(String(255))
    firmato_percorso: Mapped[str | None] = mapped_column(String(400))
    firmato_sha256: Mapped[str | None] = mapped_column(String(64))
    firmato_dimensione: Mapped[int | None] = mapped_column(IdLungo)
    verifica: Mapped[dict | None] = mapped_column(JSON)  # esito dei controlli sulla firma (common/contabilita/firma.py)
    firmato_il: Mapped[datetime | None] = mapped_column(DateTime)  # quando è stato ricaricato
    firmato_da: Mapped[str | None] = mapped_column(String(150))  # chi l'ha ricaricato
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


IN_CORSO, INVIATA, PARZIALE, NON_INVIATA = "in_corso", "inviata", "parziale", "non_inviata"


class Trasmissione(Base):
    """Invio agli amministrativi. `chiave`: la crea l'app con l'anteprima; la stessa chiave non invia due volte."""

    __tablename__ = "liquidazione_trasmissioni"
    __table_args__ = (UniqueConstraint("ente_id", "chiave", name="uq_liquidazione_trasmissioni_chiave"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = _ente()
    chiave: Mapped[str] = mapped_column(String(64))
    canale: Mapped[str] = mapped_column(String(12), default="email")
    stato: Mapped[str] = mapped_column(String(12), default=IN_CORSO)
    nuovo_invio: Mapped[bool] = mapped_column(Boolean, default=False)  # chiesto con «Invia di nuovo»
    utente: Mapped[str] = mapped_column(String(150), index=True)
    mittente: Mapped[str | None] = mapped_column(String(255))  # nome del RUP
    rispondi_a: Mapped[str | None] = mapped_column(String(255))
    destinatari: Mapped[list | None] = mapped_column(JSON)  # indirizzi
    oggetto: Mapped[str | None] = mapped_column(String(255))
    testo: Mapped[str | None] = mapped_column(Text)  # aggiunto dal RUP
    # [{"parte", "stato", "quando", "errore", "rifiutati", "fatture": [id], "allegati": [{"nome", "sha256", "dimensione", "fattura_id"}]}]
    messaggi: Mapped[list | None] = mapped_column(JSON)
    precedenti: Mapped[dict | None] = mapped_column(JSON)  # con «Invia di nuovo»: {pratica: trasmissione di prima}
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    conclusa_il: Mapped[datetime | None] = mapped_column(DateTime)


class Presa(Base):
    """Registro dei file già presi da una fonte, per impronta: lo stesso file non si riprende."""

    __tablename__ = "liquidazione_prese"
    __table_args__ = (UniqueConstraint("ente_id", "sha256", name="uq_liquidazione_prese"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = _ente()
    sha256: Mapped[str] = mapped_column(String(64))
    fonte: Mapped[str] = mapped_column(String(10))  # cartella, soap
    riferimento: Mapped[str] = mapped_column(String(400))  # percorso nella cartella o identificativo nel gestionale
    versione: Mapped[str | None] = mapped_column(String(40))  # dimensione e data del file: se non cambiano non si rilegge
    esito: Mapped[str] = mapped_column(String(12))  # registrata, ignorata, scartata
    messaggio: Mapped[str | None] = mapped_column(Text)
    fatture: Mapped[list | None] = mapped_column(JSON)
    presa_il: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    utente: Mapped[str | None] = mapped_column(String(150))


class Evento(Base):
    """Registro della fattura: chi, quando, che cosa."""

    __tablename__ = "liquidazione_eventi"

    id: Mapped[int] = mapped_column(IdLungo, primary_key=True, autoincrement=True)
    fattura_id: Mapped[str] = mapped_column(ForeignKey("fatture.id", ondelete="CASCADE"), index=True)
    azione: Mapped[str] = mapped_column(String(40))
    descrizione: Mapped[str] = mapped_column(Text)
    dettaglio: Mapped[dict | None] = mapped_column(JSON)
    utente: Mapped[str | None] = mapped_column(String(150))
    quando: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ImpostazioniLiquidazione(Base):
    """Scelte dell'ente: una riga, valori predefiniti se manca (liquidazione.IMPOSTAZIONI)."""

    __tablename__ = "liquidazione_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    contenuto: Mapped[str] = mapped_column(String(12), default=PDF)  # che cosa si firma, se non si sceglie altro
    attestazione: Mapped[dict | None] = mapped_column(JSON)  # testo proposto; vuoto = quello di AURA
    max_mb: Mapped[int] = mapped_column(SmallInteger, default=15)  # di una e-mail, codifica degli allegati compresa
    oltre: Mapped[str] = mapped_column(String(12), default="dividi")  # dividi, collegamento
    salva_nel_contratto: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    aggiornato_da: Mapped[str | None] = mapped_column(String(150))
