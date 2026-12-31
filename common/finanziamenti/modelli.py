"""Finanziamenti – tabelle (migrazione 0240), con le regole delle tabelle dei dati (valido_al: nessuna riga si cancella).

I finanziamenti dell'antincendio (pi_finanziamenti) restano in Prev. incendi: qui si importano con il collegamento, senza riscriverli.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, String
from sqlalchemy.orm import Mapped, mapped_column

from common.dati_ente.modelli import FORMATO_CUP, IMPORTO, BaseDati, _fk, _i, _id, _Sistema
from common.gestione import Tabella

SCHEDA = "programmazione.finanziamenti"
FONTI = ("Stato", "Regione", "Unione europea", "Azienda", "Altro")
ASSEGNATO, CHIUSI = "Assegnato", ("Chiuso", "Revocato")
STATI = ("Richiesto", ASSEGNATO, "In rendicontazione", *CHIUSI)
IVA_COMPRESA, IVA_ESCLUSA = "IVA compresa", "IVA esclusa"
IMPEGNO, SPESA, RENDICONTAZIONE = "Impegno", "Spesa", "Rendicontazione"
TIPI_SCADENZA = (IMPEGNO, SPESA, RENDICONTAZIONE, "Altro")
UNO, OGNI_CONTRATTO = "Una volta", "Per ogni contratto"


def scelta(etichetta: str, opzioni, **altro: Any) -> dict[str, Any]:
    return _i(etichetta, tipo="scelta", opzioni=list(opzioni), **altro)


class Finanziamento(_Sistema, BaseDati):
    __tablename__ = "finanziamenti"

    id: Mapped[int] = _id()
    nome: Mapped[str] = mapped_column(String(255), info=_i("Finanziamento"))
    codice: Mapped[str | None] = mapped_column(String(60), info=_i("Codice"))
    fonte: Mapped[str] = mapped_column(String(20), info=scelta("Fonte", FONTI))
    programma: Mapped[str | None] = mapped_column(String(150), info=_i("Programma", aiuto="Es. art. 20 L. 67/1988, PNRR, fondi propri"))
    atto: Mapped[str | None] = mapped_column(String(255), info=_i("Atto di assegnazione"))
    data_atto: Mapped[date | None] = mapped_column(Date, info=_i("Data dell'atto"))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo assegnato €"))
    iva: Mapped[str] = mapped_column(String(12), default=IVA_COMPRESA, info=scelta(
        "Importi con IVA", (IVA_COMPRESA, IVA_ESCLUSA), aiuto="Come si contano contratti e fatture su questo finanziamento"))  # fmt: skip
    vincolato: Mapped[bool | None] = mapped_column(Boolean, info=_i(
        "Destinazione vincolata", aiuto="Sì per i fondi europei o vincolati: non si accantona il 20% degli incentivi tecnici"))
    cup: Mapped[str | None] = mapped_column(String(15), info=_i("CUP", formato=FORMATO_CUP, aiuto="15 caratteri; vuoto se serve più progetti"))
    responsabile: Mapped[str | None] = mapped_column(String(255), info=_i("Responsabile (e-mail)", aiuto="Riceve le scadenze"))
    stato: Mapped[str] = mapped_column(String(20), default=ASSEGNATO, info=scelta("Stato", STATI))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("Documento", aiuto="Percorso del file o della cartella"))
    pi_finanziamento_id: Mapped[int | None] = _fk("pi_finanziamenti", "Da Prev. incendi", sola_lettura=True)


class Riparto(_Sistema, BaseDati):
    """Quota di un finanziamento su un contratto: un contratto può avere più fonti."""

    __tablename__ = "finanziamenti_riparto"

    id: Mapped[int] = _id()
    finanziamento_id: Mapped[int] = _fk("finanziamenti", "Finanziamento", nullable=False)
    contratto_id: Mapped[int] = _fk("contratti", "Contratto", nullable=False)
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Quota €", aiuto="Vuoto se copre tutto il contratto"))
    atto: Mapped[str | None] = mapped_column(String(255), info=_i("Atto"))


class FonteFattura(_Sistema, BaseDati):
    """La fonte scelta per una fattura di un contratto con più finanziamenti: la scrive solo AURA, non è nella griglia."""

    __tablename__ = "finanziamenti_fatture"

    id: Mapped[int] = _id()
    fattura_id: Mapped[str] = mapped_column(String(36))  # fatture.id, nel database di AURA
    contratto_id: Mapped[int] = _fk("contratti", "Contratto", nullable=False)
    finanziamento_id: Mapped[int] = _fk("finanziamenti", "Finanziamento", nullable=False)


class Termine(_Sistema, BaseDati):
    __tablename__ = "finanziamenti_scadenze"

    id: Mapped[int] = _id()
    finanziamento_id: Mapped[int] = _fk("finanziamenti", "Finanziamento", nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), info=scelta("Termine di", TIPI_SCADENZA))
    data: Mapped[date] = mapped_column(Date, info=_i("Entro il"))
    importo: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Importo da raggiungere €", aiuto="Vuoto: tutto l'assegnato"))
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione"))
    fatto_il: Mapped[date | None] = mapped_column(Date, info=_i("Fatto il", aiuto="Chiude la scadenza"))


class DocumentoRichiesto(_Sistema, BaseDati):
    __tablename__ = "finanziamenti_documenti"

    id: Mapped[int] = _id()
    finanziamento_id: Mapped[int] = _fk("finanziamenti", "Finanziamento", nullable=False)
    documento: Mapped[str] = mapped_column(String(255), info=_i("Documento richiesto"))
    quando: Mapped[str] = mapped_column(String(20), default=UNO, info=scelta(
        "Serve", (UNO, OGNI_CONTRATTO), aiuto="Per ogni contratto: una riga per contratto, con il contratto indicato, quando c'è"))  # fmt: skip
    contratto_id: Mapped[int | None] = _fk("contratti", "Contratto")
    disponibile_il: Mapped[date | None] = mapped_column(Date, info=_i("Disponibile dal", aiuto="Vuoto: manca ancora"))
    percorso: Mapped[str | None] = mapped_column(String(400), info=_i("Percorso", aiuto="Dove si trova il file"))


def _del(o, campo: str) -> str:
    v = getattr(o, campo)
    return f"{v:%d/%m/%Y}" if v else ""


TABELLE: dict[str, Tabella] = {
    "finanziamenti": Tabella(Finanziamento, SCHEDA, "nome", lambda o: " – ".join(x for x in (o.codice, o.nome) if x)),
    "finanziamenti_riparto": Tabella(Riparto, SCHEDA, "finanziamento_id", lambda o: f"Quota n. {o.id}"),
    "finanziamenti_scadenze": Tabella(Termine, SCHEDA, "data", lambda o: f"{o.tipo} entro il {_del(o, 'data')}"),
    "finanziamenti_documenti": Tabella(DocumentoRichiesto, SCHEDA, "finanziamento_id", lambda o: o.documento),
}  # fmt: skip
