"""Documenti allegati alle righe dei registri (23/12/2026): verbali, denunce, ricevute, autorizzazioni.

Un documento appartiene a UNA riga di UNA tabella dei registri (`tabella` + `riga_id`, senza vincolo nel database: le
tabelle sono molte). Il file sta nella cartella dell'ambito della sede (archivio.py) e il suo percorso è scritto nella
riga. `mt_documenti` non è una tabella della griglia (TABELLE è vuota): si scrive solo dalle rotte di
/api/v1/manutenzione/documenti, che controllano il permesso della scheda del registro e il percorso del file."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, Integer, String, or_, select
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione.base import RegolaViolata, Tabella
from common.manutenzione.inail import ESPLOSIONE, FULMINI, PRESSIONE, SOLLEVAMENTO, TERRA
from common.nocobase.modelli import BaseNocobase, _fk, _i, _id, _Sistema

TABELLE: list[Tabella] = []  # niente griglia: si scrive solo dalle rotte dei documenti

TIPI = ("verbale di verifica", "dichiarazione di conformità", "dichiarazione di rispondenza", "denuncia o comunicazione", "ricevuta", "autorizzazione",
        "domanda", "libretto", "rapporto di controllo", "certificato", "progetto o disegno", "contratto o incarico",
        "fotografia", "altro")  # fmt: skip

# un documento atteso si può avere anche in un'altra forma: impianti vecchi con la dichiarazione di rispondenza (utente, 25/12/2026)
VALE_ANCHE = {"dichiarazione di conformità": ("dichiarazione di rispondenza",)}


class Documento(_Sistema, BaseNocobase):
    __tablename__ = "mt_documenti"

    id: Mapped[int] = _id()
    tabella: Mapped[str] = mapped_column(String(64), info=_i("Registro", aiuto="Tabella del registro (mt_...)"))
    riga_id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), info=_i("Riga", aiuto="ID della riga del registro"))
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False, aiuto="Sede della riga quando il file è stato archiviato")
    materia: Mapped[str] = mapped_column(String(20), info=_i("Materia"))
    tipo: Mapped[str] = mapped_column(String(40), default="altro", info=_i("Tipo di documento", tipo="scelta", opzioni=list(TIPI)))
    nome: Mapped[str] = mapped_column(String(255), info=_i("Nome del file"))
    percorso: Mapped[str] = mapped_column(String(700), info=_i(
        "Percorso", aiuto="Relativo all'archivio, o //server/condivisione/...: resta valido anche se cambia la suddivisione in cartelle"))
    sha256: Mapped[str] = mapped_column(String(64), info=_i("Impronta SHA-256"))
    byte: Mapped[int] = mapped_column(BigInteger, info=_i("Dimensione (byte)"))
    data: Mapped[date | None] = mapped_column(Date, info=_i("Data del documento"))
    scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Scadenza del documento", aiuto="Facoltativa"))
    collegato: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Collegato", aiuto="Sì: il file c'era già nella cartella, non è stato caricato da AURA"))


def valido(modello: Any, oggi: date | None = None):
    """Condizione delle righe non chiuse (non si cancella mai una riga)."""
    return or_(modello.valido_al.is_(None), modello.valido_al > (oggi or date.today()))


def padre(t: Tabella) -> tuple[str, str] | None:
    """(colonna, tabella) del registro padre di una tabella figlia: la prima colonna `rif` verso un altro registro."""
    from common.manutenzione.registri import REGISTRI

    for c in t.modello.__table__.columns:
        rif = (c.info or {}).get("rif")
        if rif and rif != t.nome and rif in REGISTRI:
            return c.name, rif
    return None


async def luogo(sessione, t: Tabella, riga: Any) -> tuple[int | None, int | None]:
    """(sede, padiglione) di una riga: le sue colonne o, per le tabelle figlie (verifiche, controlli), quelle del padre."""
    from common.manutenzione.registri import REGISTRI

    for _ in range(5):  # figli di figli: al più pochi livelli
        if getattr(riga, "sede_id", None) is not None:
            return riga.sede_id, getattr(riga, "padiglione_id", None)
        p = padre(t)
        if p is None or getattr(riga, p[0], None) is None:
            return None, None
        t = REGISTRI[p[1]]
        riga = await sessione.get(t.modello, getattr(riga, p[0]))
        if riga is None:
            return None, None
    return None, None


_MATERIA_DELLA_PRATICA = {TERRA: "impianti_terra", FULMINI: "scariche_atm", ESPLOSIONE: "atex", PRESSIONE: "ped", SOLLEVAMENTO: "sollevamento"}


def materia(t: Tabella, riga: Any) -> str:
    """Materia della riga: la sua colonna `materia` se c'è (titoli, adempimenti), altrimenti quella della tabella. Le pratiche
    INAIL vanno con gli impianti che riguardano, così i loro documenti finiscono nella stessa cartella."""
    if t.nome == "mt_inail_pratiche" and riga.riguarda in _MATERIA_DELLA_PRATICA:
        return _MATERIA_DELLA_PRATICA[riga.riguarda]
    return getattr(riga, "materia", None) or t.materia


async def aggiorna_documenti(sessione, t: Tabella, riga: Any) -> None:
    """Riscrive i documenti presenti e quelli attesi che mancano di un impianto censito (niente per le altre tabelle)."""
    if not t.attesi or riga is None:
        return
    tipi = {d.tipo for d in await della_riga(sessione, t.nome, riga.id)}
    for campo, voci in (("doc_presenti", [x for x in TIPI if x in tipi]), ("doc_mancanti", [x for x in t.attesi if not tipi & {x, *VALE_ANCHE.get(x, ())}])):
        testo = ", ".join(voci)[:255] or None
        if getattr(riga, campo) != testo:
            setattr(riga, campo, testo)
    await sessione.flush()


async def della_riga(sessione, tabella: str, riga_id: int) -> list[Documento]:
    return list((await sessione.scalars(
        select(Documento).where(Documento.tabella == tabella, Documento.riga_id == riga_id, valido(Documento))
        .order_by(Documento.data.is_(None), Documento.data.desc(), Documento.id.desc()))).all())  # fmt: skip


async def delle_righe(sessione, righe: dict[str, list[int]]) -> dict[tuple[str, int], list[Documento]]:
    """Documenti di molte righe con una lettura per tabella (a blocchi di 500 identificativi)."""
    uscita: dict[tuple[str, int], list[Documento]] = {}
    for tabella, ids in righe.items():
        for i in range(0, len(ids), 500):
            q = select(Documento).where(Documento.tabella == tabella, Documento.riga_id.in_(ids[i:i + 500]), valido(Documento))
            for d in (await sessione.scalars(q.order_by(Documento.data.desc(), Documento.id))).all():
                uscita.setdefault((d.tabella, d.riga_id), []).append(d)
    return uscita


def controlla_dati(tipo: str | None, data: date | None, scadenza: date | None) -> str:
    """Tipo ammesso e date coerenti; restituisce il tipo."""
    tipo = (tipo or "altro").strip()
    if tipo not in TIPI:
        raise RegolaViolata(f"Tipo di documento non valido: {', '.join(TIPI)}")
    if data and scadenza and scadenza < data:
        raise RegolaViolata("La scadenza del documento è prima della sua data")
    return tipo
