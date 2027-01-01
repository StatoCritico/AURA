"""Tabelle della voce «Contabilità» (migrazioni 0170-0173, 23/12/2026; progettazione/aura_contabilita.md).

Stanno nel database di AURA con `ente_id`. `contratto_id` è contratti.id e `ordine_id` ordini_lavoro.id (OdL con
contabilità propria; vuoto = tutto il contratto), senza chiave esterna come in bozze e proposte. Gli importi sono
DECIMAL: mai float nei calcoli. I file stanno nell'archivio dell'app (common/archivio.py), qui il percorso relativo.
Le righe tolte dall'utente si segnano con `eliminato_il`, non si cancellano.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

Importo = Numeric(16, 2)
Prezzo = Numeric(18, 5)
Quantita = Numeric(18, 5)
IdLungo = BigInteger().with_variant(Integer(), "sqlite")
TestoLungo = Text().with_variant(LONGTEXT(), "mysql")


class _Comune:
    """Colonne di tutte le tabelle principali."""

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    note: Mapped[str | None] = mapped_column(Text)
    creato_da: Mapped[str | None] = mapped_column(String(150))  # username
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)


def _ente():
    return mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))


# --------------------------------------------------------------------------- computi e SAL (0170)

COMPUTO, CONTABILITA, VARIANTE = "computo", "contabilita", "variante"
TIPI_FILE = (COMPUTO, CONTABILITA, VARIANTE)


class FileXpwe(_Comune, Base):
    """File XPWE archiviato, com'è: AURA lo legge e non lo modifica. `riepilogo`: totali per categoria e capitolo,
    numero di voci, dati generali; `avvisi`: esito dei controlli al caricamento."""

    __tablename__ = "contab_file"

    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int | None] = mapped_column(IdLungo, index=True)
    ordine_id: Mapped[str | None] = mapped_column(String(36))
    tipo: Mapped[str] = mapped_column(String(12), default=COMPUTO)
    titolo: Mapped[str | None] = mapped_column(String(255))
    nome_file: Mapped[str] = mapped_column(String(255))
    percorso: Mapped[str] = mapped_column(String(400))
    sha256: Mapped[str] = mapped_column(String(64))
    dimensione: Mapped[int] = mapped_column(IdLungo)
    data_documento: Mapped[date | None] = mapped_column(Date)
    totale: Mapped[Decimal | None] = mapped_column(Importo)  # lordo, dalla somma delle voci
    riepilogo: Mapped[dict | None] = mapped_column(JSON)
    avvisi: Mapped[list | None] = mapped_column(JSON)


class Sal(_Comune, Base):
    """Stato di avanzamento di un contratto (o OdL), ricavato da un file XPWE o scritto a mano. Importi PROGRESSIVI
    dall'inizio dei lavori, IVA esclusa."""

    __tablename__ = "contab_sal"

    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int] = mapped_column(IdLungo, index=True)
    ordine_id: Mapped[str | None] = mapped_column(String(36))
    numero: Mapped[int] = mapped_column(SmallInteger)  # unico per contratto/OdL fra i non eliminati (controllo nell'API)
    data: Mapped[date | None] = mapped_column(Date)
    file_id: Mapped[str | None] = mapped_column(String(36))  # contab_file.id
    criterio: Mapped[dict | None] = mapped_column(JSON)  # come si è ricavato dal file (tutto, fino alla data, differenza...)
    lavori_lordo: Mapped[Decimal | None] = mapped_column(Importo)  # soggetti a ribasso
    ribasso: Mapped[Decimal | None] = mapped_column(Numeric(9, 5))  # percentuale
    lavori_netto: Mapped[Decimal | None] = mapped_column(Importo)
    sicurezza: Mapped[Decimal | None] = mapped_column(Importo)  # non ribassabile
    altri_non_ribassabili: Mapped[Decimal | None] = mapped_column(Importo)
    totale: Mapped[Decimal | None] = mapped_column(Importo)  # netto + sicurezza + altri
    ripartizione: Mapped[list | None] = mapped_column(JSON)  # [{"voce", "importo", "aliquota_iva"}]


BOZZA, EMESSO, ANNULLATO = "bozza", "emesso", "annullato"


class BozzaComputo(_Comune, Base):
    """Computo in preparazione (0221): voci scelte da UN prezzario con le misure. `dati`: {"voci": [...]}, vedi computo_bozza.py. Finito, si
    archivia come FileXpwe. `versione` cresce a ogni salvataggio: due persone non si sovrascrivono."""

    __tablename__ = "contab_bozze"

    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int | None] = mapped_column(IdLungo, index=True)
    ordine_id: Mapped[str | None] = mapped_column(String(36))
    prezzario_id: Mapped[str] = mapped_column(String(36), index=True)  # prezzari.id
    titolo: Mapped[str] = mapped_column(String(255))
    oggetto: Mapped[str | None] = mapped_column(String(1000))
    dati: Mapped[dict] = mapped_column(JSON, default=dict)
    totale: Mapped[Decimal | None] = mapped_column(Importo)
    versione: Mapped[int] = mapped_column(Integer, default=1)


class ClassificazioneVoce(Base):
    """TOL o categoria SOA confermata per un articolo (o una categoria) di un computo, file o bozza (0274). `chiave`: impronta di
    classificazione.py. `valore` vuoto: tolta, la riga resta con chi e quando. `versione` cresce a ogni modifica."""

    __tablename__ = "contab_classificazioni"
    __table_args__ = (UniqueConstraint("oggetto_id", "tipo", "ambito", "chiave", name="uq_contab_classificazioni"),
                      Index("ix_contab_classificazioni_codice", "ente_id", "tipo", "chiave_prezzario"))  # fmt: skip

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = _ente()
    oggetto: Mapped[str] = mapped_column(String(5))  # file, bozza
    oggetto_id: Mapped[str] = mapped_column(String(36))  # contab_file.id, contab_bozze.id
    tipo: Mapped[str] = mapped_column(String(4))  # tol, soa
    ambito: Mapped[str] = mapped_column(String(10), default="articolo")  # articolo, categoria (del computo)
    chiave: Mapped[str] = mapped_column(String(64))
    codice: Mapped[str | None] = mapped_column(String(80))
    chiave_prezzario: Mapped[str | None] = mapped_column(String(80))  # come prezzari_voci.chiave: la stessa voce negli altri computi
    descrizione: Mapped[str | None] = mapped_column(String(500))  # dell'articolo, o il nome della categoria
    capitolo: Mapped[str | None] = mapped_column(String(500))
    valore: Mapped[str | None] = mapped_column(String(10))  # 1-20, OG1, OS28...
    origine: Mapped[str] = mapped_column(String(15), default="manuale")  # da dove veniva la proposta confermata
    versione: Mapped[int] = mapped_column(Integer, default=1)
    confermata_da: Mapped[str | None] = mapped_column(String(150))
    confermata_il: Mapped[datetime] = mapped_column(DateTime)


class Certificato(_Comune, Base):
    """Certificato di pagamento. `dati`: valori scelti dall'utente; `calcolo`: tutti i passaggi del conto, con le
    formule in parole, fissati all'emissione. Un certificato emesso non si modifica: si annulla."""

    __tablename__ = "contab_certificati"

    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int] = mapped_column(IdLungo, index=True)
    ordine_id: Mapped[str | None] = mapped_column(String(36))
    sal_id: Mapped[str | None] = mapped_column(String(36))
    numero: Mapped[int] = mapped_column(SmallInteger)
    data: Mapped[date | None] = mapped_column(Date)
    stato: Mapped[str] = mapped_column(String(12), default=BOZZA)
    dati: Mapped[dict | None] = mapped_column(JSON)
    calcolo: Mapped[dict | None] = mapped_column(JSON)
    importo: Mapped[Decimal | None] = mapped_column(Importo)  # credito dell'impresa, IVA esclusa
    iva: Mapped[Decimal | None] = mapped_column(Importo)
    totale: Mapped[Decimal | None] = mapped_column(Importo)
    ritenuta: Mapped[Decimal | None] = mapped_column(Importo)  # infortuni 0,50% progressiva
    recupero_anticipazione: Mapped[Decimal | None] = mapped_column(Importo)  # progressivo, come la ritenuta
    emesso_il: Mapped[datetime | None] = mapped_column(DateTime)
    emesso_da: Mapped[str | None] = mapped_column(String(150))


class Firmato(Base):
    """Copia firmata digitalmente (fuori da AURA) di un SAL, di un certificato o di una revisione. Se ne possono caricare più d'una:
    ogni firma in più produce un altro file."""

    __tablename__ = "contab_firmati"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = _ente()
    tipo: Mapped[str] = mapped_column(String(12))  # sal, certificato, revisione
    oggetto_id: Mapped[str] = mapped_column(String(36), index=True)
    nome: Mapped[str] = mapped_column(String(255))
    percorso: Mapped[str] = mapped_column(String(400))  # nell'archivio dell'app
    sha256: Mapped[str] = mapped_column(String(64))
    dimensione: Mapped[int] = mapped_column(IdLungo)
    firme: Mapped[list | None] = mapped_column(JSON)  # firmatari e controlli (common/contabilita/firma.py)
    caricato_da: Mapped[str | None] = mapped_column(String(150))
    caricato_il: Mapped[datetime] = mapped_column(DateTime)


class Revisione(_Comune, Base):
    """Revisione dei prezzi di un periodo (SAL revisionale): `dati` = parametri del contratto e indici scritti
    dall'utente, `calcolo` = passaggi (common/contabilita/revisione.py). Migrazione 0174."""

    __tablename__ = "contab_revisioni"

    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int] = mapped_column(IdLungo, index=True)
    ordine_id: Mapped[str | None] = mapped_column(String(36))
    sal_numero: Mapped[int | None] = mapped_column(SmallInteger)
    titolo: Mapped[str] = mapped_column(String(150))
    data: Mapped[date | None] = mapped_column(Date)
    dati: Mapped[dict] = mapped_column(JSON)
    calcolo: Mapped[dict] = mapped_column(JSON)
    importo: Mapped[Decimal | None] = mapped_column(Importo)  # negativo = a favore dell'ente


class Adeguamento(_Comune, Base):
    """Adeguamento straordinario dei prezzi di un periodo (L. 199/2025, c. 490): `dati` = righe del file, date, ribasso e
    scelte dell'utente, `calcolo` = passaggi (common/contabilita/adeguamento.py). Migrazione 0176."""

    __tablename__ = "contab_adeguamenti"

    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int] = mapped_column(IdLungo, index=True)
    prezzario_id: Mapped[str | None] = mapped_column(String(36))  # prezzari.id
    sal_numero: Mapped[int | None] = mapped_column(SmallInteger)
    titolo: Mapped[str] = mapped_column(String(150))
    nome_file: Mapped[str | None] = mapped_column(String(255))
    dati: Mapped[dict] = mapped_column(JSON)
    calcolo: Mapped[dict] = mapped_column(JSON)
    importo: Mapped[Decimal | None] = mapped_column(Importo)


class IndiceTol(Base):
    """Indice ISTAT di una TOL in un mese, importato o scritto dall'ente: prevale su quelli di indici_tol.NOTI. Migrazione 0176."""

    __tablename__ = "contab_indici_tol"
    __table_args__ = (UniqueConstraint("ente_id", "tol", "mese"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = _ente()
    tol: Mapped[int] = mapped_column(SmallInteger)  # 1-20
    mese: Mapped[str] = mapped_column(String(7))  # aaaa-mm
    valore: Mapped[Decimal] = mapped_column(Numeric(9, 3))
    fonte: Mapped[str | None] = mapped_column(String(255))
    modificato_da: Mapped[str | None] = mapped_column(String(150))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


# --------------------------------------------------------------------------- prezzari (0171)


class Prezzario(_Comune, Base):
    __tablename__ = "prezzari"

    ente_id: Mapped[str] = _ente()
    nome: Mapped[str] = mapped_column(String(255))
    territorio: Mapped[str | None] = mapped_column(String(100))  # regione o ente
    anno: Mapped[int | None] = mapped_column(SmallInteger)
    valido_dal: Mapped[date | None] = mapped_column(Date)
    valido_al: Mapped[date | None] = mapped_column(Date)
    tipo: Mapped[str] = mapped_column(String(20), default="regionale")  # regionale, contratto, nuovi_prezzi, altro
    contratto_id: Mapped[int | None] = mapped_column(IdLungo)  # elenco prezzi di un contratto
    fonte: Mapped[str | None] = mapped_column(String(500))
    nome_file: Mapped[str | None] = mapped_column(String(255))
    percorso: Mapped[str | None] = mapped_column(String(400))
    sha256: Mapped[str | None] = mapped_column(String(64))
    numero_voci: Mapped[int] = mapped_column(Integer, default=0)


class VocePrezzario(Base):
    __tablename__ = "prezzari_voci"
    __table_args__ = (UniqueConstraint("prezzario_id", "codice", name="uq_prezzari_voci"),
                      Index("ix_prezzari_voci_chiave", "chiave", "prezzario_id"))  # fmt: skip

    id: Mapped[int] = mapped_column(IdLungo, primary_key=True, autoincrement=True)
    prezzario_id: Mapped[str] = mapped_column(ForeignKey("prezzari.id", ondelete="CASCADE"))
    codice: Mapped[str] = mapped_column(String(80))
    chiave: Mapped[str] = mapped_column(String(80))  # codice senza il prefisso dell'edizione: la stessa voce negli altri prezzari
    articolo: Mapped[str | None] = mapped_column(String(80))
    descrizione: Mapped[str] = mapped_column(Text)
    descrizione_ridotta: Mapped[str | None] = mapped_column(String(500))
    um: Mapped[str | None] = mapped_column(String(30))
    prezzo: Mapped[Decimal | None] = mapped_column(Prezzo)
    altri_prezzi: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    manodopera: Mapped[Decimal | None] = mapped_column(Numeric(9, 5))  # percentuale
    sicurezza: Mapped[Decimal | None] = mapped_column(Numeric(9, 5))  # percentuale
    materiali: Mapped[Decimal | None] = mapped_column(Numeric(9, 5))
    attrezzature: Mapped[Decimal | None] = mapped_column(Numeric(9, 5))
    capitolo: Mapped[str | None] = mapped_column(String(500))  # percorso dei capitoli, « > »
    ordine: Mapped[int] = mapped_column(Integer, default=0)
    analisi: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))  # nuovo prezzo: righe, percentuali e risultato (analisi_prezzi.py)


class FontePrezzario(Base):
    """Scelte dell'ente su una fonte del catalogo (fonti_prezzari.yaml) ed esito dell'ultimo controllo. Migrazione 0177."""

    __tablename__ = "prezzari_fonti"
    __table_args__ = (UniqueConstraint("ente_id", "sigla", name="uq_prezzari_fonti"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = _ente()
    sigla: Mapped[str] = mapped_column(String(10))
    attiva: Mapped[bool] = mapped_column(Boolean, default=False)
    importa: Mapped[bool] = mapped_column(Boolean, default=True)  # aggiunge da sola le edizioni lette senza dubbi
    variante: Mapped[str | None] = mapped_column(String(60))  # zona, dove il prezzario ha un file per provincia
    varianti: Mapped[list | None] = mapped_column(JSON)
    da_controllare: Mapped[bool] = mapped_column(Boolean, default=False)
    ultimo_controllo: Mapped[datetime | None] = mapped_column(DateTime)
    esito: Mapped[str | None] = mapped_column(String(20))
    messaggio: Mapped[str | None] = mapped_column(Text)
    errori: Mapped[int] = mapped_column(Integer, default=0)  # controlli falliti di seguito


class EdizionePrezzario(Base):
    """Edizione scaricata da una fonte: i file stanno nell'archivio dell'app. `motivo`: prima, nuova, corretta."""

    __tablename__ = "prezzari_edizioni"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = _ente()
    sigla: Mapped[str] = mapped_column(String(10))
    variante: Mapped[str | None] = mapped_column(String(60))
    anno: Mapped[int] = mapped_column(SmallInteger)
    formato: Mapped[str | None] = mapped_column(String(10))
    file: Mapped[list] = mapped_column(JSON)  # [{url, nome, percorso, sha256, byte, firma}]
    motivo: Mapped[str] = mapped_column(String(20))
    stato: Mapped[str] = mapped_column(String(20))  # scaricata, in_coda, importata, da_vedere, annunciata, ignorata
    voci: Mapped[int | None] = mapped_column(Integer)
    messaggio: Mapped[str | None] = mapped_column(Text)
    prezzario_id: Mapped[str | None] = mapped_column(String(36))
    trovata_il: Mapped[datetime] = mapped_column(DateTime)


# --------------------------------------------------------------------------- fatture e quadro economico (0172)

ORIGINI_FATTURA = ("xml", "p7m", "pdf", "nfs", "manuale")
STATI_FATTURA = ("ricevuta", "verificata", "contestata", "rifiutata", "liquidata", "pagata")


class Fattura(_Comune, Base):
    """Fattura passiva. Gli importi di una nota di credito (TD04) restano positivi come nel file: `segno` = -1."""

    __tablename__ = "fatture"
    __table_args__ = (UniqueConstraint("ente_id", "chiave", name="uq_fatture_chiave"),)

    ente_id: Mapped[str] = _ente()
    chiave: Mapped[str] = mapped_column(String(190))  # partita IVA|numero|data[|TD04] (eliminati: + |id)
    origine: Mapped[str] = mapped_column(String(10), default="xml")
    tipo_documento: Mapped[str | None] = mapped_column(String(4))  # TD01...
    segno: Mapped[int] = mapped_column(SmallInteger, default=1)
    numero: Mapped[str] = mapped_column(String(60))
    data: Mapped[date | None] = mapped_column(Date, index=True)
    fornitore: Mapped[str | None] = mapped_column(String(255))
    fornitore_piva: Mapped[str | None] = mapped_column(String(28), index=True)
    fornitore_cf: Mapped[str | None] = mapped_column(String(16))
    operatore_id: Mapped[int | None] = mapped_column(IdLungo)  # operatori.id
    causale: Mapped[str | None] = mapped_column(Text)
    cig: Mapped[list | None] = mapped_column(JSON)
    cup: Mapped[list | None] = mapped_column(JSON)
    imponibile: Mapped[Decimal | None] = mapped_column(Importo)
    iva: Mapped[Decimal | None] = mapped_column(Importo)
    totale: Mapped[Decimal | None] = mapped_column(Importo)
    cassa: Mapped[Decimal | None] = mapped_column(Importo)
    ritenuta: Mapped[Decimal | None] = mapped_column(Importo)
    bollo: Mapped[Decimal | None] = mapped_column(Importo)
    split_payment: Mapped[bool | None] = mapped_column(Boolean)
    netto_a_pagare: Mapped[Decimal | None] = mapped_column(Importo)
    riepiloghi: Mapped[list | None] = mapped_column(JSON)  # per aliquota/natura
    dati: Mapped[dict | None] = mapped_column(JSON)  # altri dati letti dal file (ordini, SAL, scadenze, fatture collegate)
    stato: Mapped[str] = mapped_column(String(12), default="ricevuta")
    data_ricezione: Mapped[date | None] = mapped_column(Date)
    data_scadenza: Mapped[date | None] = mapped_column(Date)
    identificativo_sdi: Mapped[str | None] = mapped_column(String(40))
    riferimento_esterno: Mapped[str | None] = mapped_column(String(100))  # id nel gestionale contabile
    nome_file: Mapped[str | None] = mapped_column(String(255))
    percorso: Mapped[str | None] = mapped_column(String(400))
    percorso_pdf: Mapped[str | None] = mapped_column(String(400))
    sha256: Mapped[str | None] = mapped_column(String(64))
    avvisi: Mapped[list | None] = mapped_column(JSON)
    da_confermare: Mapped[bool] = mapped_column(Boolean, default=False)  # dati letti da un PDF e non ancora confermati


class RigaFattura(Base):
    __tablename__ = "fatture_righe"

    id: Mapped[int] = mapped_column(IdLungo, primary_key=True, autoincrement=True)
    fattura_id: Mapped[str] = mapped_column(ForeignKey("fatture.id", ondelete="CASCADE"), index=True)
    numero: Mapped[int | None] = mapped_column(Integer)
    descrizione: Mapped[str | None] = mapped_column(TestoLungo)
    quantita: Mapped[Decimal | None] = mapped_column(Quantita)
    um: Mapped[str | None] = mapped_column(String(20))
    prezzo: Mapped[Decimal | None] = mapped_column(Prezzo)
    totale: Mapped[Decimal | None] = mapped_column(Prezzo)
    aliquota: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    natura: Mapped[str | None] = mapped_column(String(5))


class QuotaFattura(Base):
    """Parte di una fattura imputata a un contratto (o OdL), a un certificato e a una voce del quadro economico. Una
    fattura può avere più quote (più CIG); la somma non supera l'imponibile. Importi positivi: il segno è della fattura."""

    __tablename__ = "fatture_quote"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    fattura_id: Mapped[str] = mapped_column(ForeignKey("fatture.id", ondelete="CASCADE"), index=True)
    contratto_id: Mapped[int] = mapped_column(IdLungo, index=True)
    ordine_id: Mapped[str | None] = mapped_column(String(36))
    certificato_id: Mapped[str | None] = mapped_column(String(36))
    voce_quadro: Mapped[str | None] = mapped_column(String(20))  # quadri_voci.codice
    imponibile: Mapped[Decimal] = mapped_column(Importo)
    iva: Mapped[Decimal | None] = mapped_column(Importo)
    proposta: Mapped[bool] = mapped_column(Boolean, default=False)  # abbinata da AURA (CIG), da confermare
    creato_da: Mapped[str | None] = mapped_column(String(150))


class PagamentoFattura(Base):
    __tablename__ = "fatture_pagamenti"
    __table_args__ = (UniqueConstraint("fattura_id", "riferimento", name="uq_fatture_pagamenti"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    fattura_id: Mapped[str] = mapped_column(ForeignKey("fatture.id", ondelete="CASCADE"), index=True)
    data: Mapped[date | None] = mapped_column(Date)
    importo: Mapped[Decimal] = mapped_column(Importo)
    riferimento: Mapped[str | None] = mapped_column(String(60))  # numero del mandato
    origine: Mapped[str] = mapped_column(String(10), default="manuale")  # manuale, nfs


class ImpostazioniFatture(Base):
    """Regole dell'ente per fatture e quadrature: una riga per ente, valori predefiniti se manca."""

    __tablename__ = "fatture_impostazioni"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    giorni_pagamento: Mapped[int] = mapped_column(SmallInteger, default=60)  # dalla data della fattura
    fine_mese: Mapped[bool] = mapped_column(Boolean, default=True)  # la scadenza va all'ultimo del mese
    scadenza_dal_file: Mapped[bool] = mapped_column(Boolean, default=False)  # vale prima quella scritta dal fornitore
    tolleranza: Mapped[Decimal] = mapped_column(Importo, default=Decimal("1.00"))  # scarto ammesso nelle quadrature
    partita_iva: Mapped[str | None] = mapped_column(String(11))  # dell'ente: riconosce le fatture intestate ad altri
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    aggiornato_da: Mapped[str | None] = mapped_column(String(150))


FASI_QUADRO = ("iniziale", "affidamento", "variante", "assestato")


class QuadroEconomico(_Comune, Base):
    """Versione del quadro economico di un contratto: iniziale, dopo l'affidamento, dopo ogni variante. Una sola vigente
    per contratto; le precedenti restano."""

    __tablename__ = "quadri_economici"

    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int | None] = mapped_column(IdLungo, index=True)  # vuoto: scritto prima dell'appalto, da collegare
    oggetto: Mapped[str | None] = mapped_column(String(255))  # del lavoro, finché manca il contratto
    cup: Mapped[str | None] = mapped_column(String(15))
    versione: Mapped[int] = mapped_column(SmallInteger, default=1)
    nome: Mapped[str] = mapped_column(String(150))
    tipo: Mapped[str] = mapped_column(String(20), default="lavori")  # lavori, servizi_forniture
    fase: Mapped[str] = mapped_column(String(12), default="affidamento")  # FASI_QUADRO
    data: Mapped[date | None] = mapped_column(Date)
    atto: Mapped[str | None] = mapped_column(String(255))
    importo_atto: Mapped[Decimal | None] = mapped_column(Importo)  # totale scritto nell'atto, IVA compresa: si confronta
    vigente: Mapped[bool] = mapped_column(Boolean, default=True)


class ContrattoDelQuadro(Base):
    """Incarico o servizio pagato con le somme a disposizione del quadro di un altro contratto: voce e parte che lo riguarda."""

    __tablename__ = "quadri_contratti"
    __table_args__ = (UniqueConstraint("ente_id", "contratto_id", "collegato_id", name="uq_quadri_contratti"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = _ente()
    contratto_id: Mapped[int] = mapped_column(IdLungo)
    collegato_id: Mapped[int] = mapped_column(IdLungo)
    voce: Mapped[str | None] = mapped_column(String(20))
    percentuale: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal(100))
    escluso: Mapped[bool] = mapped_column(Boolean, default=False)
    creato_da: Mapped[str | None] = mapped_column(String(150))


class VoceQuadro(Base):
    __tablename__ = "quadri_voci"
    __table_args__ = (UniqueConstraint("quadro_id", "codice", name="uq_quadri_voci"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    quadro_id: Mapped[str] = mapped_column(ForeignKey("quadri_economici.id", ondelete="CASCADE"))
    codice: Mapped[str] = mapped_column(String(20))  # A1, A2, B1...
    sezione: Mapped[str] = mapped_column(String(1), default="A")
    descrizione: Mapped[str] = mapped_column(String(255))
    importo: Mapped[Decimal | None] = mapped_column(Importo)  # IVA esclusa; vuoto = da compilare
    aliquota_iva: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    contrattuale: Mapped[bool] = mapped_column(Boolean, default=False)  # fa parte dell'importo affidato all'operatore
    fonte: Mapped[str | None] = mapped_column(String(150))  # da dove viene l'importo (contratto, modulo del RUP, utente)
    ordine: Mapped[int] = mapped_column(SmallInteger, default=0)
