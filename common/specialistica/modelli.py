"""Modelli ORM dell'assistente specialistico, allineati a deploy/k8s/sql/0096_specialistica.sql e
0097_specialistica_regioni.sql (normativa regionale). Usano la stessa Base di common/models.py
(stesso metadata)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, FileBinario, TestoLungo, nuovo_id

# categorie delle fonti
NORMA = "norma"
DOCUMENTO = "documento"

# origine delle fonti
PACCHETTO = "pacchetto"
MANUALE = "manuale"
NOTTURNO = "notturno"
CARTELLA = "cartella"  # documenti dell'ente nella cartella NORMATIVA, solo per «Integra con il RAG» (cartella.py)
ORIGINI = (PACCHETTO, MANUALE, NOTTURNO, CARTELLA)

# stato delle fonti
VIGENTE = "vigente"
ABROGATO = "abrogato"
DA_VERIFICARE = "da_verificare"
STATI = (VIGENTE, ABROGATO, DA_VERIFICARE)

# ambito delle fonti (0097): nazionale (Stato, norme tecniche, documenti), ue, regionale
NAZIONALE = "nazionale"
UE = "ue"
REGIONALE = "regionale"
AMBITI = (NAZIONALE, UE, REGIONALE)
NESSUNA_REGIONE = ""  # `regione` delle fonti non regionali (MySQL: l'unicità con NULL non vale)
REGIONE_PREDEFINITA = "emilia_romagna"

# bandi (documenti con tipo `bando`)
BANDO = "bando"
APERTO = "aperto"
CHIUSO = "chiuso"
IN_ARRIVO = "in_arrivo"
STATI_BANDO = (APERTO, CHIUSO, IN_ARRIVO)
ENTI_PUBBLICI = "enti_pubblici"

# stato dei giri di aggiornamento
IN_CODA = "IN_CODA"
IN_CORSO = "IN_CORSO"
COMPLETATO = "COMPLETATO"
ERRORE = "ERRORE"


def adesso() -> datetime:
    """Valore lato applicazione: con MySQL (senza RETURNING) quello del server resterebbe da
    rileggere dopo il commit."""
    return datetime.now().replace(microsecond=0)


class SpecArgomento(Base):
    __tablename__ = "spec_argomenti"
    __table_args__ = (UniqueConstraint("ente_id", "codice", name="uq_spec_argomenti"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    codice: Mapped[str] = mapped_column(String(40))
    nome: Mapped[str] = mapped_column(String(100))
    descrizione: Mapped[str | None] = mapped_column(Text)
    ordine: Mapped[int] = mapped_column(Integer, default=0)
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)
    versione: Mapped[str | None] = mapped_column(String(50))
    pacchetto: Mapped[str | None] = mapped_column(String(200))
    impronta: Mapped[str | None] = mapped_column(String(64))
    # fonti_aggiornamento dell'elenco: [{raccoglitore, parole_chiave}] per il giro notturno
    sorveglianza: Mapped[list[Any] | None] = mapped_column(JSON)
    # 0138: [{codice, nome, parole, sempre}] (sottoargomenti.py); None = l'argomento non ne ha
    sottoargomenti: Mapped[list[Any] | None] = mapped_column(JSON)
    aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)


class SpecFonte(Base):
    __tablename__ = "spec_fonti"
    # 0097: la stessa chiave può stare nell'elenco nazionale e in quelli regionali dell'argomento
    __table_args__ = (UniqueConstraint("argomento_id", "regione", "chiave", name="uq_spec_fonti_regione"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    argomento_id: Mapped[str] = mapped_column(ForeignKey("spec_argomenti.id", ondelete="CASCADE"))
    categoria: Mapped[str] = mapped_column(String(20))
    chiave: Mapped[str] = mapped_column(String(120))
    tipo: Mapped[str] = mapped_column(String(40))
    estremi: Mapped[str] = mapped_column(String(500))
    titolo: Mapped[str | None] = mapped_column(Text)
    breve: Mapped[str | None] = mapped_column(String(300))
    urn: Mapped[str | None] = mapped_column(String(255))
    celex: Mapped[str | None] = mapped_column(String(40))
    url: Mapped[str | None] = mapped_column(String(1000))
    fonte: Mapped[str | None] = mapped_column(String(30))
    data: Mapped[str | None] = mapped_column(String(10))
    stato: Mapped[str] = mapped_column(String(20), default=VIGENTE)
    sostituito_da: Mapped[str | None] = mapped_column(String(300))
    etichette: Mapped[list[Any] | None] = mapped_column(JSON)
    tecnodb: Mapped[list[Any] | None] = mapped_column(JSON)
    origine: Mapped[str] = mapped_column(String(20), default=PACCHETTO)
    confermata: Mapped[bool] = mapped_column(Boolean, default=True)
    raccoglitore: Mapped[str | None] = mapped_column(String(40))
    urn_atto: Mapped[str | None] = mapped_column(String(255))
    impronta_pacchetto: Mapped[str | None] = mapped_column(String(64))
    impronta_testo: Mapped[str | None] = mapped_column(String(64))
    testo_aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime)
    ultimo_controllo: Mapped[datetime | None] = mapped_column(DateTime)
    errore: Mapped[str | None] = mapped_column(Text)
    dettagli: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    note: Mapped[str | None] = mapped_column(Text)
    creato_da: Mapped[str | None] = mapped_column(String(100))
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    valido_al: Mapped[datetime | None] = mapped_column(DateTime)
    # 0097: normativa regionale e bandi
    ambito: Mapped[str] = mapped_column(String(20), default=NAZIONALE)
    regione: Mapped[str] = mapped_column(String(40), default=NESSUNA_REGIONE)
    scadenza: Mapped[date | None] = mapped_column(Date)
    apertura: Mapped[date | None] = mapped_column(Date)
    destinatari: Mapped[list[Any] | None] = mapped_column(JSON)
    stato_bando: Mapped[str | None] = mapped_column(String(20))
    programma: Mapped[str | None] = mapped_column(String(200))
    dotazione: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)

    @property
    def usabile(self) -> bool:
        """La fonte entra nelle risposte: non cancellata e confermata (le notturne da verificare no)."""
        return self.valido_al is None and self.confermata

    @property
    def bando(self) -> bool:
        return self.categoria == DOCUMENTO and self.tipo == BANDO

    @property
    def regione_o_none(self) -> str | None:
        return self.regione or None

    def bando_usabile(self, oggi: date) -> bool:
        """Un bando entra nelle risposte solo se aperto (o in arrivo), per gli enti pubblici e con la
        scadenza non passata (null = a sportello senza data)."""
        return (self.stato_bando in (APERTO, IN_ARRIVO) and ENTI_PUBBLICI in (self.destinatari or [])
                and (self.scadenza is None or self.scadenza >= oggi))  # fmt: skip


class SpecPassaggio(Base):
    __tablename__ = "spec_passaggi"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True,
                                    autoincrement=True)  # fmt: skip
    fonte_id: Mapped[str] = mapped_column(ForeignKey("spec_fonti.id", ondelete="CASCADE"))
    argomento_id: Mapped[str] = mapped_column(String(36))
    ordine: Mapped[int] = mapped_column(Integer)
    riferimento: Mapped[str | None] = mapped_column(String(200))
    testo: Mapped[str] = mapped_column(TestoLungo)
    termini: Mapped[str | None] = mapped_column(TestoLungo)
    impronta: Mapped[str] = mapped_column(String(64))
    vettore: Mapped[bytes | None] = mapped_column(FileBinario, deferred=True)
    modello_vettore: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)


class SpecAggiornamento(Base):
    __tablename__ = "spec_aggiornamenti"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    origine: Mapped[str] = mapped_column(String(20))
    stato: Mapped[str] = mapped_column(String(20), default=IN_CODA)
    richiesto_da: Mapped[str | None] = mapped_column(String(100))
    worker: Mapped[str | None] = mapped_column(String(100))
    inizio: Mapped[datetime | None] = mapped_column(DateTime)
    fine: Mapped[datetime | None] = mapped_column(DateTime)
    esito: Mapped[str | None] = mapped_column(String(20))
    dettagli: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)


class SpecRegione(Base):
    """Regioni e province autonome (0097), dal pacchetto (specialistica/regioni.yaml), per ente."""

    __tablename__ = "spec_regioni"
    __table_args__ = (UniqueConstraint("ente_id", "codice", name="uq_spec_regioni"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    codice: Mapped[str] = mapped_column(String(40))
    nome: Mapped[str] = mapped_column(String(100))
    ordine: Mapped[int] = mapped_column(Integer, default=0)
    elenchi: Mapped[bool] = mapped_column(Boolean, default=False)
    fonti: Mapped[list[Any] | None] = mapped_column(JSON)  # [{nome, url, raccoglitore}]
    versione: Mapped[str | None] = mapped_column(String(50))
    pacchetto: Mapped[str | None] = mapped_column(String(200))
    impronta: Mapped[str | None] = mapped_column(String(64))  # regioni.yaml come importato
    aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime)


class SpecElencoRegionale(Base):
    """Elenco regionale di un argomento (0097): specialistica/regioni/<regione>/<argomento>.yaml come
    importato (versione, impronta) e le fonti da sorvegliare la notte."""

    __tablename__ = "spec_elenchi_regionali"
    __table_args__ = (UniqueConstraint("argomento_id", "regione", name="uq_spec_elenchi_regionali"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    argomento_id: Mapped[str] = mapped_column(ForeignKey("spec_argomenti.id", ondelete="CASCADE"))
    regione: Mapped[str] = mapped_column(String(40))
    attivo: Mapped[bool] = mapped_column(Boolean, default=True)
    versione: Mapped[str | None] = mapped_column(String(50))
    pacchetto: Mapped[str | None] = mapped_column(String(200))
    impronta: Mapped[str | None] = mapped_column(String(64))
    sorveglianza: Mapped[list[Any] | None] = mapped_column(JSON)
    aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=adesso)


class SpecImpostazioni(Base):
    __tablename__ = "spec_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    server_url: Mapped[str | None] = mapped_column(String(500))
    server_ultimo_controllo: Mapped[datetime | None] = mapped_column(DateTime)
    server_versione_disponibile: Mapped[str | None] = mapped_column(String(50))
    server_zip: Mapped[str | None] = mapped_column(String(1000))
    server_sha256: Mapped[str | None] = mapped_column(String(64))
    server_note: Mapped[str | None] = mapped_column(Text)
    server_errore: Mapped[str | None] = mapped_column(Text)
    versione_installata: Mapped[str | None] = mapped_column(String(50))
    ricerca_provider: Mapped[str] = mapped_column(String(20), default="nessuno")
    ricerca_chiave_cifrata: Mapped[str | None] = mapped_column(Text)
    ricerca_domini: Mapped[list[Any] | None] = mapped_column(JSON)
    ricerca_max_risultati: Mapped[int] = mapped_column(Integer, default=5)
    # 0119: motore SearXNG (indirizzo del server e chiave facoltativa, cifrata)
    ricerca_indirizzo: Mapped[str | None] = mapped_column(String(500))
    ricerca_searxng_chiave_cifrata: Mapped[str | None] = mapped_column(Text)
    raccoglitori: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # 0097: regione in cui opera l'ente (Archivi → Argomenti), predefinita l'Emilia-Romagna
    regione: Mapped[str] = mapped_column(String(40), default=REGIONE_PREDEFINITA)
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)


async def impostazioni(db, ente_id: str, crea: bool = False) -> SpecImpostazioni | None:
    """Impostazioni dell'ente (con [crea] la riga nasce se manca, senza commit)."""
    riga = await db.get(SpecImpostazioni, ente_id)
    if riga is None and crea:
        riga = SpecImpostazioni(ente_id=ente_id, ricerca_provider="nessuno", ricerca_max_risultati=5,
                                regione=REGIONE_PREDEFINITA)  # fmt: skip
        db.add(riga)
    return riga
