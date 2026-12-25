"""Tabelle dei collegamenti con ACDat esterni (deploy/k8s/sql/0213_acdat.sql). Stessa Base di common/models.py.
I segreti stanno in colonne `*_cifrato` (common/cifratura.py): non escono mai dall'API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, _creato, _ente, _id, adesso
from common.models import Base

# modi di accesso
OAUTH2, CLIENT_CREDENTIALS, BEARER, BASIC = "oauth2", "client_credentials", "bearer", "basic"
ACCESSI = (OAUTH2, CLIENT_CREDENTIALS, BEARER, BASIC)
# stato di un collegamento dopo una verifica
MAI, OK, PARZIALE, DA_COLLEGARE, NON_RAGGIUNGIBILE, NON_VALIDO = "mai", "ok", "parziale", "da_collegare", "non_raggiungibile", "non_valido"
# documenti
PROPOSTO, IN_CODA, IN_CORSO, IMPORTATO, ERRORE, INVIATO, IGNORATO = ("proposto", "in_coda", "in_corso", "importato", "errore", "inviato",
                                                                     "ignorato")  # fmt: skip
ENTRATA, USCITA = "entrata", "uscita"
# segnalazioni
ALLINEATA, MODIFICATA_QUI, CONFLITTO, ELIMINATA_QUI, SPARITA = "allineata", "modificata_qui", "conflitto", "eliminata_qui", "sparita"
# operazioni
ACCESSO, SELEZIONE, INVIO_DOCUMENTI, INVIO_SEGNALAZIONI = "accesso", "selezione", "invio_documenti", "invio_segnalazioni"
ANTEPRIMA, ATTESA, PRONTA, FATTA, ANNULLATA = "anteprima", "attesa", "pronta", "fatta", "annullata"


class AcdatCollegamento(Base):
    __tablename__ = "acdat_collegamenti"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    nome: Mapped[str] = mapped_column(String(150))
    url_base: Mapped[str] = mapped_column(String(500))
    tipo_accesso: Mapped[str] = mapped_column(String(30), default=OAUTH2)
    client_id: Mapped[str | None] = mapped_column(String(255))  # o nome utente, con basic
    segreto_cifrato: Mapped[str | None] = mapped_column(Text)  # client secret, token o password
    ambito: Mapped[str | None] = mapped_column(String(500))  # scope di OAuth2
    segreto_nel_corpo: Mapped[bool] = mapped_column(Boolean, default=False)  # client_secret_post al posto di HTTP Basic
    host_ammessi: Mapped[list[Any] | None] = mapped_column(JSON)
    rete_interna: Mapped[bool] = mapped_column(Boolean, default=False)
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)
    massimo_mb: Mapped[int] = mapped_column(Integer, default=500)
    accesso_servizio: Mapped[str | None] = mapped_column(String(36))  # acdat_accessi usato dai lavori automatici
    capacita: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    prove: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # capacità provate usandole
    stato: Mapped[str] = mapped_column(String(20), default=MAI)
    esito: Mapped[str | None] = mapped_column(Text)
    verificato_il: Mapped[datetime | None] = mapped_column(DateTime)  # ultimo tentativo
    riuscito_il: Mapped[datetime | None] = mapped_column(DateTime)  # ultima matrice completa
    prossima_verifica: Mapped[datetime | None] = mapped_column(DateTime)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime)


class AcdatAccesso(Base):
    """Token di una persona (OAuth2, authorization code) o del servizio (`user_id` vuoto, client credentials)."""

    __tablename__ = "acdat_accessi"
    __table_args__ = (UniqueConstraint("collegamento_id", "user_id", name="uq_acdat_accessi"),)

    id: Mapped[str] = _id()
    collegamento_id: Mapped[str] = mapped_column(ForeignKey("acdat_collegamenti.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(String(36), default="")
    username: Mapped[str | None] = mapped_column(String(255))
    account: Mapped[str | None] = mapped_column(String(255))  # chi è nell'ACDat (current-user)
    token_cifrato: Mapped[str | None] = mapped_column(Text)
    ambito: Mapped[str | None] = mapped_column(String(500))
    scade_il: Mapped[datetime | None] = mapped_column(DateTime)
    valido: Mapped[bool] = mapped_column(Boolean, default=True)
    creato_il: Mapped[datetime] = _creato()
    rinnovato_il: Mapped[datetime | None] = mapped_column(DateTime)


class AcdatProgetto(Base):
    __tablename__ = "acdat_progetti"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    collegamento_id: Mapped[str] = mapped_column(ForeignKey("acdat_collegamenti.id", ondelete="CASCADE"))
    esterno_id: Mapped[str | None] = mapped_column(String(191))  # project_id della BCF API; vuoto: solo documenti
    nome: Mapped[str] = mapped_column(String(255))
    sede_id: Mapped[int | None] = mapped_column(INTERO)
    contratto_id: Mapped[int | None] = mapped_column(INTERO)
    disciplina: Mapped[str] = mapped_column(String(20), default="altro")
    fase: Mapped[str] = mapped_column(String(20), default="progetto")
    contesto_documenti: Mapped[str | None] = mapped_column(Text)  # server_context, opaco
    importa_nuovi: Mapped[bool] = mapped_column(Boolean, default=False)
    allinea_segnalazioni: Mapped[bool] = mapped_column(Boolean, default=True)
    ogni_minuti: Mapped[int] = mapped_column(Integer, default=60)  # 0 = solo a mano
    prossimo_il: Mapped[datetime | None] = mapped_column(DateTime)
    allineato_il: Mapped[datetime | None] = mapped_column(DateTime)
    esito: Mapped[str | None] = mapped_column(Text)
    estensioni: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()


class AcdatDocumento(Base):
    """Una versione di un documento dell'ACDat; è anche la coda degli scaricamenti del worker."""

    __tablename__ = "acdat_documenti"
    __table_args__ = (UniqueConstraint("collegamento_id", "esterno_id", "versione_esterna", name="uq_acdat_documenti"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    collegamento_id: Mapped[str] = mapped_column(ForeignKey("acdat_collegamenti.id", ondelete="CASCADE"))
    progetto_id: Mapped[str | None] = mapped_column(String(36))
    esterno_id: Mapped[str] = mapped_column(String(255))  # document_id
    versione_esterna: Mapped[str] = mapped_column(String(100))  # version_number
    indice_esterno: Mapped[int] = mapped_column(Integer, default=0)  # version_index
    titolo: Mapped[str] = mapped_column(String(255))
    nome_file: Mapped[str] = mapped_column(String(255))
    dimensione: Mapped[int | None] = mapped_column(INTERO)
    creato_esterno: Mapped[datetime | None] = mapped_column(DateTime)
    link: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    metadati: Mapped[list[Any] | None] = mapped_column(JSON)
    direzione: Mapped[str] = mapped_column(String(10), default=ENTRATA)
    segue: Mapped[bool] = mapped_column(Boolean, default=True)
    opzioni: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # modello_id, titolo, disciplina, fase scelti
    stato: Mapped[str] = mapped_column(String(20), default=PROPOSTO)
    errore: Mapped[str | None] = mapped_column(Text)
    tentativi: Mapped[int] = mapped_column(Integer, default=0)
    prossimo_il: Mapped[datetime | None] = mapped_column(DateTime)
    battito_il: Mapped[datetime | None] = mapped_column(DateTime)
    worker: Mapped[str | None] = mapped_column(String(255))
    modello_id: Mapped[str | None] = mapped_column(String(36))  # bim_modelli
    versione_id: Mapped[str | None] = mapped_column(String(36))  # bim_versioni
    percorso: Mapped[str | None] = mapped_column(String(600))  # file in archivio, relativo alla cartella «bim»
    sha256: Mapped[str | None] = mapped_column(String(64))
    richiesto_da: Mapped[str | None] = mapped_column(String(36))  # users.id: vale il suo accesso; vuoto = lavoro automatico
    richiesto_nome: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    finito_il: Mapped[datetime | None] = mapped_column(DateTime)


class AcdatSegnalazione(Base):
    """Un topic BCF dell'ACDat e la segnalazione di AURA. `base`: i campi all'ultimo allineamento, uguali dalle due parti; dal
    confronto con quelli di adesso si capisce chi ha cambiato che cosa."""

    __tablename__ = "acdat_segnalazioni"
    __table_args__ = (UniqueConstraint("progetto_id", "guid", name="uq_acdat_segnalazioni"),)

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    progetto_id: Mapped[str] = mapped_column(ForeignKey("acdat_progetti.id", ondelete="CASCADE"))
    guid: Mapped[str] = mapped_column(String(36))
    guid_esterno: Mapped[str] = mapped_column(String(100))  # come lo scrive il servizio (maiuscole)
    segnalazione_id: Mapped[str | None] = mapped_column(String(36))
    id_server: Mapped[str | None] = mapped_column(String(100))
    base: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    remota: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # campi letti l'ultima volta
    remoto_modificato: Mapped[str | None] = mapped_column(String(50))
    stato: Mapped[str] = mapped_column(String(20), default=ALLINEATA)
    guid_diversi: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # {guid del servizio: guid di AURA} se ne ha assegnati altri
    allineata_il: Mapped[datetime | None] = mapped_column(DateTime)


class AcdatOperazione(Base):
    """Una cosa cominciata da una persona e finita dopo un passaggio nel browser dell'ACDat o una conferma."""

    __tablename__ = "acdat_operazioni"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    collegamento_id: Mapped[str] = mapped_column(ForeignKey("acdat_collegamenti.id", ondelete="CASCADE"))
    progetto_id: Mapped[str | None] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(String(36))
    username: Mapped[str] = mapped_column(String(255))
    tipo: Mapped[str] = mapped_column(String(30))
    stato: Mapped[str] = mapped_column(String(20), default=ATTESA)
    impronta: Mapped[str | None] = mapped_column(String(64))  # dell'anteprima mostrata
    gettone: Mapped[str | None] = mapped_column(String(64))  # SHA-256 di quello nel cookie del browser
    dati: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    segreti_cifrati: Mapped[str | None] = mapped_column(Text)  # code_verifier, indirizzi già autenticati
    esito: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    errore: Mapped[str | None] = mapped_column(Text)
    scade_il: Mapped[datetime] = mapped_column(DateTime)
    battito_il: Mapped[datetime | None] = mapped_column(DateTime)
    worker: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    finita_il: Mapped[datetime | None] = mapped_column(DateTime)


class AcdatRegistro(Base):
    """Chi, che cosa, verso dove, con che esito. Mai contenuti, token o indirizzi completi."""

    __tablename__ = "acdat_registro"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = _ente()
    collegamento_id: Mapped[str | None] = mapped_column(String(36))
    collegamento: Mapped[str | None] = mapped_column(String(150))
    utente: Mapped[str | None] = mapped_column(String(255))  # vuoto: lavoro automatico
    azione: Mapped[str] = mapped_column(String(40))
    direzione: Mapped[str | None] = mapped_column(String(10))
    destinazione: Mapped[str | None] = mapped_column(String(255))  # host
    oggetto: Mapped[str | None] = mapped_column(String(500))
    dettaglio: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    esito: Mapped[str] = mapped_column(String(20), default="ok")  # ok, parziale, errore
    creato_il: Mapped[datetime] = _creato()


def registra(db, c: AcdatCollegamento, azione: str, *, utente: str | None = None, direzione: str | None = None, oggetto: str | None = None,
             esito: str = "ok", dettaglio: dict[str, Any] | None = None) -> None:  # fmt: skip
    from common.acdat.rete import origine

    db.add(AcdatRegistro(ente_id=c.ente_id, collegamento_id=c.id, collegamento=c.nome, utente=utente, azione=azione, direzione=direzione,
                         destinazione=origine(c.url_base)[1][:255], oggetto=(oggetto or "")[:500] or None, esito=esito, dettaglio=dettaglio,
                         creato_il=adesso()))  # fmt: skip
