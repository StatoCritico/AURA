"""Tabelle del Patrimonio.

Le tabelle autorevoli (ambiti, comuni, sedi, padiglioni, catasto) sono quelle
(common/dati_ente/modelli.py): AURA le legge e le scrive direttamente, con le regole di
common/dati_ente/scrittura.py. Qui restano solo le tabelle proprie di AURA, nel database di
AURA (migrazione deploy/k8s/sql/0030_aura_patrimonio_extra.sql; 0111 Identifica; 0113 lavori e documenti
delle visure da SISTER, `visure_lavori` e `visure_documenti`):

- `visure`: visure richieste a visura-api o archiviate nella cartella del catasto;
- `catasto_visure`: dati dell'ultima visura di un'unità della tabella `catasto` che
  la tabella reale non ha (catasto F/T, classe, consistenza, rendita, redditi, titolarità...).

Ogni colonna porta in `info` i dati della vista tabellare generica (common/patrimonio/tabelle.py).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, Double, ForeignKey, Integer, SmallInteger, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione.registri import REGISTRI
from common.models import Base
from common.dati_ente import modelli as nb
from common import gestione as _gestione
from common.affitti import registro as _affitti
from common.energia import registro as _energia
from common.prevenzione_incendi import strategia as _strategia
from common.prevenzione_incendi import modelli as pi

TIPI_CATASTO = ("F", "T")  # Fabbricati, Terreni
STATI_VISURA = ("da_scaricare", "in_coda", "scaricata", "allineata", "errore")
TIPI_VISURA = ("attuale", "storica")


def _i(etichetta: str, **altro: Any) -> dict[str, Any]:
    return {"etichetta": etichetta, **altro}


_ENTE = {"nascosta": True}
_SISTEMA = {"sistema": True}


class Visura(Base):
    """Visura richiesta o archiviata: il file (PDF o JSON di visura-api) sta nella cartella del
    catasto (Archivi → Percorsi, chiave "catasto"); qui lo stato e la sede."""

    __tablename__ = "visure"
    __table_args__ = (UniqueConstraint("ente_id", "impronta", name="uq_visure_impronta"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, info=_i("ID", **_SISTEMA))
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), info=_ENTE)
    # sede (sedi.id): nessuna chiave esterna
    sede_id: Mapped[int | None] = mapped_column(Integer, info=_i("Sede", tipo="rif", rif="sedi"))
    tipo: Mapped[str] = mapped_column(String(10), default="attuale", info=_i("Tipo", tipo="scelta", opzioni=list(TIPI_VISURA)))
    catasto: Mapped[str | None] = mapped_column(String(1), info=_i("Catasto (F/T)", tipo="scelta", opzioni=list(TIPI_CATASTO)))
    provincia: Mapped[str | None] = mapped_column(String(100), info=_i("Provincia"))
    comune: Mapped[str | None] = mapped_column(String(150), info=_i("Comune"))
    sezione: Mapped[str | None] = mapped_column(String(5), info=_i("Sezione"))
    foglio: Mapped[str | None] = mapped_column(String(10), info=_i("Foglio"))
    particella: Mapped[str | None] = mapped_column(String(20), info=_i("Particella"))
    subalterno: Mapped[str | None] = mapped_column(String(10), info=_i("Subalterno"))
    stato: Mapped[str] = mapped_column(String(20), default="da_scaricare", info=_i(
        "Stato", tipo="scelta", opzioni=list(STATI_VISURA), sola_lettura=True))
    richiesta_id: Mapped[str | None] = mapped_column(String(100), info=_i("ID richiesta visura-api", **_SISTEMA))
    percorso: Mapped[str | None] = mapped_column(String(500), info=_i("File (nella cartella catasto)", **_SISTEMA))
    formato: Mapped[str | None] = mapped_column(String(10), info=_i("Formato", **_SISTEMA))  # pdf, json
    impronta: Mapped[str | None] = mapped_column(String(64), info=_i("Impronta SHA-256", **_SISTEMA))
    unita_lette: Mapped[int | None] = mapped_column(Integer, info=_i("Unità lette", **_SISTEMA))
    errore: Mapped[str | None] = mapped_column(Text, info=_i("Errore", **_SISTEMA))
    data_visura: Mapped[date | None] = mapped_column(Date, info=_i("Data visura", **_SISTEMA))
    scaricata_il: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Scaricata il", **_SISTEMA))
    allineata_il: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Allineata il", **_SISTEMA))
    utente_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), info=_ENTE)
    note: Mapped[str | None] = mapped_column(Text, info=_i("Note", tipo="testo_lungo"))
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSON, info=_i("Altri dati", **_SISTEMA))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(),
                                                 info=_i("Creato il", **_SISTEMA))  # fmt: skip
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, server_default=func.now(),
                                                        onupdate=datetime.now, info=_i("Modificato il", **_SISTEMA))  # fmt: skip


class CatastoVisura(Base):
    """Dati di visura di un'unità della tabella `catasto` (una riga per unità, quella
    dell'ultima visura allineata). Dati personali: gli intestatari NON si salvano, solo la
    titolarità ("Proprietà per 1/1") e se l'intestatario è l'ente."""

    __tablename__ = "catasto_visure"
    __table_args__ = (UniqueConstraint("ente_id", "catasto_uuid", name="uq_catasto_visure_uuid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, info=_i("ID", **_SISTEMA))
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), info=_ENTE)
    # unità catastale: id per i collegamenti, uuid come chiave stabile
    catasto_id: Mapped[int] = mapped_column(Integer, info=_i("Unità catastale", tipo="rif", rif="catasto", sola_lettura=True))
    catasto_uuid: Mapped[str] = mapped_column(String(36), info=_i("UUID dell'unità", **_SISTEMA))
    tipo_catasto: Mapped[str | None] = mapped_column(String(1), info=_i(
        "Catasto (F/T)", tipo="scelta", opzioni=list(TIPI_CATASTO)))
    comune: Mapped[str | None] = mapped_column(String(150), info=_i("Comune (visura)"))
    codice_comune: Mapped[str | None] = mapped_column(String(4), info=_i("Codice comune (Belfiore)"))
    sezione: Mapped[str | None] = mapped_column(String(5), info=_i("Sezione"))
    classe: Mapped[str | None] = mapped_column(String(10), info=_i("Classe"))
    consistenza: Mapped[float | None] = mapped_column(Double, info=_i("Consistenza"))
    unita_consistenza: Mapped[str | None] = mapped_column(String(10), info=_i("Unità consistenza"))
    rendita: Mapped[float | None] = mapped_column(Double, info=_i("Rendita €"))
    zona_censuaria: Mapped[str | None] = mapped_column(String(10), info=_i("Zona censuaria"))
    microzona: Mapped[str | None] = mapped_column(String(10), info=_i("Microzona"))
    indirizzo: Mapped[str | None] = mapped_column(String(255), info=_i("Indirizzo (visura)"))
    piano: Mapped[str | None] = mapped_column(String(100), info=_i("Piano"))
    qualita: Mapped[str | None] = mapped_column(String(100), info=_i("Qualità (terreni)"))
    classe_terreno: Mapped[str | None] = mapped_column(String(10), info=_i("Classe (terreni)"))
    superficie_m2: Mapped[float | None] = mapped_column(Double, info=_i("Superficie m² (terreni)"))
    reddito_dominicale: Mapped[float | None] = mapped_column(Double, info=_i("Reddito dominicale €"))
    reddito_agrario: Mapped[float | None] = mapped_column(Double, info=_i("Reddito agrario €"))
    titolarita: Mapped[str | None] = mapped_column(String(150), info=_i("Titolarità"))
    intestata_ente: Mapped[bool | None] = mapped_column(Boolean, info=_i("Intestata all'ente"))
    soppressa: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Non più in visura"))
    fonte: Mapped[str | None] = mapped_column(String(20), info=_i("Fonte", **_SISTEMA))  # visura_pdf, visura_api
    visura_id: Mapped[int | None] = mapped_column(ForeignKey("visure.id", ondelete="SET NULL"), info=_i(
        "Visura", tipo="rif", rif="visure", sola_lettura=True))
    data_visura: Mapped[date | None] = mapped_column(Date, info=_i("Data visura", **_SISTEMA))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now(),
                                                 info=_i("Creato il", **_SISTEMA))  # fmt: skip
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, server_default=func.now(),
                                                        onupdate=datetime.now, info=_i("Modificato il", **_SISTEMA))  # fmt: skip


STATI_MAPPA = ("inclusa", "esclusa")


class CatastoMappa(Base):
    """Particella catastale scelta (o tolta) sulla mappa per una sede, Patrimonio → Identifica
    (18/12/2026, migrazione 0111): riferimento nazionale AdE con il codice Belfiore, geometria letta
    dal WFS, stato inclusa/esclusa, righe della tabella `catasto` create (uuid). Il contorno della
    sede sulla mappa si disegna da qui (contorni.py)."""

    __tablename__ = "catasto_mappa"
    __table_args__ = (UniqueConstraint("ente_id", "sede_id", "rif", name="uq_catasto_mappa"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    sede_id: Mapped[int] = mapped_column(Integer)
    rif: Mapped[str] = mapped_column(String(40))
    belfiore: Mapped[str] = mapped_column(String(4))
    sezione: Mapped[str | None] = mapped_column(String(2))
    foglio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[str] = mapped_column(String(10))
    stato: Mapped[str] = mapped_column(String(10), default="inclusa")
    geometria: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    geometria_il: Mapped[datetime | None] = mapped_column(DateTime)
    catasto_uuid: Mapped[list[str] | None] = mapped_column(JSON)
    utente_id: Mapped[str | None] = mapped_column(String(36))
    utente: Mapped[str | None] = mapped_column(String(100))
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, server_default=func.now(),
                                                        onupdate=datetime.now)  # fmt: skip


class CatastoFoglio(Base):
    """Foglio di mappa del WFS dell'Agenzia (CadastralZoning) con il riquadro (22/12/2026, migrazione 0133):
    trovato a riquadri sul comune, serve a chiedere le particelle di un foglio (catasto_ricerca.py)."""

    __tablename__ = "catasto_fogli"
    __table_args__ = (UniqueConstraint("ente_id", "rif", name="uq_catasto_fogli"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    rif: Mapped[str] = mapped_column(String(20))
    belfiore: Mapped[str] = mapped_column(String(4))
    foglio: Mapped[int] = mapped_column(Integer)
    riquadro: Mapped[list[float]] = mapped_column(JSON)
    letto_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class CatastoParticella(Base):
    """Forma e centro di una particella delle unità del catasto, dal WFS (22/12/2026, migrazione 0133)."""

    __tablename__ = "catasto_particelle"
    __table_args__ = (UniqueConstraint("ente_id", "rif", name="uq_catasto_particelle"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    rif: Mapped[str] = mapped_column(String(40))
    belfiore: Mapped[str] = mapped_column(String(4))
    foglio: Mapped[int] = mapped_column(Integer)
    numero: Mapped[str] = mapped_column(String(10))
    geometria: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    lat: Mapped[float | None] = mapped_column(Double)
    lon: Mapped[float | None] = mapped_column(Double)
    letta_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


STATI_RICERCA_CATASTO = ("da_fare", "in_corso", "fatta", "errore")


class CatastoRicerca(Base):
    """Avanzamento della ricerca dei fogli e delle particelle di un comune (22/12/2026, migrazione 0133)."""

    __tablename__ = "catasto_ricerche"
    __table_args__ = (UniqueConstraint("ente_id", "belfiore", name="uq_catasto_ricerche"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    belfiore: Mapped[str] = mapped_column(String(4))
    stato: Mapped[str] = mapped_column(String(12), default="da_fare")
    riquadri_fatti: Mapped[int] = mapped_column(Integer, default=0)
    riquadri_totali: Mapped[int] = mapped_column(Integer, default=0)
    trovate: Mapped[int] = mapped_column(Integer, default=0)
    mancanti: Mapped[int] = mapped_column(Integer, default=0)
    iniziata_il: Mapped[datetime | None] = mapped_column(DateTime)
    finita_il: Mapped[datetime | None] = mapped_column(DateTime)
    errore: Mapped[str | None] = mapped_column(String(500))


CANALI_VISURE = ("sister", "personale")
STATI_LAVORO_VISURE = ("in_coda", "in_corso", "completato", "fermato", "errore")
ESITI_DOCUMENTO = ("ok", "non_disponibile", "errore")


class VisuraLavoro(Base):
    """Lavoro di scarico di visure e mappe con il servizio visure-sister (19/12/2026, migrazione 0113,
    progettazione/aura_visure_sister.md): utente, canale, sessione e lavoro del servizio, stato e contatori;
    `richiesta` tiene documenti, catasto, sedi ed elementi (con sede e riga catasto di ogni chiave)."""

    __tablename__ = "visure_lavori"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    utente_id: Mapped[str | None] = mapped_column(String(36))
    utente: Mapped[str | None] = mapped_column(String(100))
    canale: Mapped[str] = mapped_column(String(10))
    sessione_servizio: Mapped[str | None] = mapped_column(String(100))
    lavoro_servizio: Mapped[str | None] = mapped_column(String(100))
    stato: Mapped[str] = mapped_column(String(12), default="in_coda")
    messaggio: Mapped[str | None] = mapped_column(String(500))
    richiesta: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    totale: Mapped[int] = mapped_column(Integer, default=0)
    fatti: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[int] = mapped_column(Integer, default=0)
    non_disponibili: Mapped[int] = mapped_column(Integer, default=0)
    errori: Mapped[int] = mapped_column(Integer, default=0)
    creato_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
    aggiornato_il: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, server_default=func.now(),
                                                           onupdate=datetime.now)  # fmt: skip
    concluso_il: Mapped[datetime | None] = mapped_column(DateTime)


class VisuraDocumento(Base):
    """Esito di un documento di un elemento di un lavoro (migrazione 0113): file archiviato nella cartella
    `visure` (percorso relativo, unico per ente) o esito `non_disponibile` / `errore` senza file."""

    __tablename__ = "visure_documenti"
    __table_args__ = (UniqueConstraint("ente_id", "percorso", name="uq_visure_documenti_percorso"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    lavoro_id: Mapped[int | None] = mapped_column(ForeignKey("visure_lavori.id", ondelete="SET NULL"))
    sede_id: Mapped[int | None] = mapped_column(Integer)
    catasto_id: Mapped[int | None] = mapped_column(Integer)
    chiave: Mapped[str | None] = mapped_column(String(100))
    documento: Mapped[str] = mapped_column(String(20))
    formato: Mapped[str | None] = mapped_column(String(5))
    percorso: Mapped[str | None] = mapped_column(String(500))
    sha256: Mapped[str | None] = mapped_column(String(64))
    byte: Mapped[int | None] = mapped_column(BigInteger)
    esito: Mapped[str] = mapped_column(String(16), default="ok")
    messaggio: Mapped[str | None] = mapped_column(String(500))
    scaricato_il: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())


FORME_TETTO = ("auto", "capanna", "padiglione", "monofalda", "piano", "falde")
# colonne della migrazione 0149: facoltative finché non è eseguita (le rotte dei tetti leggono e scrivono solo quelle presenti)
_FALDE = {"facoltativa": "0149_tetti_falde"}


class TettoScelto(Base):
    """Tetto disegnato da un utente nella vista «Modello» della mappa (18/12/2026, migrazione 0111): corpo di un archivio
    3D di EuGEnio (archivio come nella chiave di EuGEnio, es. «cc-by/er/cesena», e id del corpo), forma e inclinazione.
    Dal 23/12/2026 (migrazione 0149) anche quarti di giro della forma, quota di gronda e falde disegnate a mano
    (forma «falde»; common/patrimonio/tetti.py). Vale per tutti gli utenti dell'ente e prevale sulle stime."""

    __tablename__ = "tetti_scelti"
    __table_args__ = (UniqueConstraint("ente_id", "archivio", "corpo_id", name="uq_tetti_scelti"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    archivio: Mapped[str] = mapped_column(String(200))
    corpo_id: Mapped[str] = mapped_column(String(80))
    forma: Mapped[str] = mapped_column(String(12), default="auto")
    inclinazione: Mapped[float | None] = mapped_column(Double)
    giro: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0", deferred=True, info=_FALDE)
    gronda: Mapped[float | None] = mapped_column(Double, deferred=True, info=_FALDE)
    falde: Mapped[list | None] = mapped_column(JSON(none_as_null=True), deferred=True, info=_FALDE)
    utente_id: Mapped[str | None] = mapped_column(String(36))
    utente: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, server_default=func.now(),
                                                        onupdate=datetime.now)  # fmt: skip


# Tabelle della voce Patrimonio: nome nell'API -> modello. Le prime cinque sono.
MODELLI: dict[str, type] = {
    "ambiti": nb.Ambito,
    "comuni": nb.Comune,
    "sedi": nb.Sede,
    "padiglioni": nb.Padiglione,
    "catasto": nb.Catasto,
    "visure": Visura,
    "catasto_visure": CatastoVisura,
    # prevenzione incendi (21/12/2026, migrazione 0132): stesse regole delle tabelle dei dati (valido_al)
    "pi_attivita": pi.AttivitaPI,
    "sedi_attivita_pi": pi.SedeAttivitaPI,
    "pi_pratiche": pi.PraticaPI,
    "pi_fasi_2015": pi.Fase2015,
    # manutenzione: autorizzazioni e registri (23/12/2026, migrazioni 0160-0169, common/manutenzione)
    **{t.nome: t.modello for t in REGISTRI.values()},
}
# Energia (23/12/2026): le tabelle di ogni area (common/energia/registro.py)
ENERGIA = _energia.tabelle()
AFFITTI = _affitti.tabelle()  # Affitti (23/12/2026, migrazione 0200)
GESTIONE = _gestione.tabelle()  # Finanziamenti, Garanzie, Subappalti, Incentivi (31/12/2026)
REGISTRI = {**ENERGIA, **AFFITTI, **GESTIONE}  # tabelle con le regole nel registro della loro voce
MODELLI.update({nome: t.modello for nome, t in REGISTRI.items()})
# Strategia antincendio, adeguamento e SGSA (23/12/2026, migrazione 0190)
STRATEGIA = _strategia.TABELLE
MODELLI.update({nome: t.modello for nome, t in STRATEGIA.items()})
# tabelle a cui le altre si riferiscono ma che Patrimonio non mostra né modifica: solo nome e scelta (GET /contratti/voci)
SOLO_RIFERIMENTI: dict[str, type] = {"contratti": nb.Contratto}
TABELLE_AURA = ("visure", "catasto_visure")
# tabelle che non si modificano dalla griglia (scritte solo dall'allineamento delle visure)
TABELLE_SOLA_LETTURA = ("catasto_visure", *(n for n, t in REGISTRI.items() if t.sola_lettura))


def tabella_dei_dati(tabella: str) -> bool:
    return tabella not in TABELLE_AURA
