"""Motore comune dei registri della manutenzione: descrizione delle tabelle, colonne ricorrenti, stato di una scadenza."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import String
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from common.dati_ente.modelli import _fk, _i

# materie delle autorizzazioni e cartelle dei documenti (archivio.py): chiave -> etichetta
MATERIE: dict[str, str] = {
    "aua": "AUA ed emissioni", "scarichi": "Scarichi, fosse e pozzi",
    "ascensori": "Ascensori", "impianti_terra": "Impianti di terra", "atex": "ATEX",
    "illum": "Illuminazione di emergenza", "irai": "Rivelazione incendi (IRAI)", "quadri": "Quadri elettrici",
    "scariche_atm": "Scariche atmosferiche", "ups_ge": "UPS e gruppi elettrogeni",
    "inail": "INAIL", "ped": "PED", "criter": "CRITER", "fgas": "F-gas", "uta": "UTA",
    "sollevamento": "Apparecchi di sollevamento", "locali_medici": "Locali medici", "acqua": "Acque a uso umano", "sanitaria": "Accreditamento",
    "energia": "Cabine e depositi", "altro": "Altro",
}  # fmt: skip
STATI_IMPIANTO = ("in esercizio", "in allestimento", "fermo", "dismesso")
STATI_CHIUSI = frozenset({"dismesso", "cessata", "annullata", "non dovuta"})  # non contano nelle scadenze
PREAVVISO_GIORNI = 180


class RegolaViolata(ValueError):
    """Valore rifiutato da una regola di un registro (messaggio per l'utente)."""


@dataclass(frozen=True)
class Tabella:
    """Una tabella di un registro.

    nome      nome della tabella (prefisso mt_), usato anche nell'indirizzo della griglia;
    modello   classe ORM (_Sistema + BaseDati);
    scheda    chiave della voce del menu che dà il permesso (es. "manutenzione.inail");
    materia   chiave di MATERIE;
    titolo    nome per l'utente (plurale);
    etichetta riga -> testo nei selettori; ordine: campo dell'ordinamento predefinito;
    scadenza  campo Date con il prossimo termine (None: la tabella non ha scadenze); lo stato della sede
              (stato.py) guarda solo le tabelle che hanno questo campo e `sede_id`;
    prepara   async (sessione, valori, riga attuale o None) -> valori: completa e controlla prima di salvare;
    dopo      async (sessione, riga salvata) -> None: aggiorna la riga padre (es. la prossima verifica);
    attesi    tipi di documento (documenti.TIPI) che ogni riga dovrebbe avere: per gli impianti censiti AURA tiene la mappatura
              e la documentazione, e dice che cosa manca (colonne di ConDocumenti);
    dopo_elimina  come `dopo`, quando la riga è stata chiusa (valido_al)."""

    nome: str
    modello: type
    scheda: str
    materia: str
    titolo: str
    etichetta: Callable[[Any], str]
    ordine: str = "id"
    decrescente: bool = False
    scadenza: str | None = None
    prepara: Callable[..., Awaitable[dict[str, Any]]] | None = None
    dopo: Callable[..., Awaitable[None]] | None = None
    dopo_elimina: Callable[..., Awaitable[None]] | None = None
    attesi: tuple[str, ...] = ()


def _prima(colonna: Any, posto: int) -> Any:
    """Colonna dei mixin prima di quelle proprie della tabella (ordine nella griglia)."""
    colonna._sort_order = posto
    return colonna


class InSede:
    """Colonne delle righe che stanno in una sede (padiglione facoltativo)."""

    @declared_attr
    def sede_id(cls) -> Mapped[int]:
        return _prima(_fk("sedi", "Sede", nullable=False), -20)

    @declared_attr
    def padiglione_id(cls) -> Mapped[int | None]:
        return _prima(_fk("padiglioni", "Padiglione", aiuto="Facoltativo: il padiglione dove si trova"), -19)


class Impianto(InSede):
    """Colonne di un impianto o apparecchio soggetto a un adempimento."""

    codice_impianto: Mapped[str | None] = mapped_column(String(30), sort_order=-10, info=_i(
        "Codice impianto", aiuto="Codice dell'impianto nel gestionale tecnico dell'ente (non si censisce due volte)"))
    descrizione: Mapped[str | None] = mapped_column(String(255), sort_order=-9, info=_i("Descrizione"))
    ubicazione: Mapped[str | None] = mapped_column(String(150), sort_order=-8, info=_i("Ubicazione", aiuto="Piano, locale tecnico"))
    stato: Mapped[str] = mapped_column(String(20), default="in esercizio", sort_order=-7, info=_i(
        "Stato", tipo="scelta", opzioni=list(STATI_IMPIANTO)))


class ConDocumenti:
    """Colonne degli impianti censiti: i documenti che ci sono e quelli attesi che mancano. Le scrive AURA."""

    doc_presenti: Mapped[str | None] = mapped_column(String(255), sort_order=40, info=_i("Documenti presenti", sola_lettura=True))
    doc_mancanti: Mapped[str | None] = mapped_column(String(255), sort_order=41, info=_i(
        "Documenti mancanti", sola_lettura=True, aiuto="Documenti attesi per questo impianto e non ancora collegati alla riga"))


def data(v: Any) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):  # una data e ora non si confronta con una data
        return v.date()
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def aggiungi_mesi(d: date, mesi: int) -> date:
    """d + mesi; a fine mese l'ultimo giorno del mese di arrivo (31/1 + 1 mese = 28 o 29/2)."""
    m = d.month - 1 + mesi
    anno, mese = d.year + m // 12, m % 12 + 1
    ultimo = (date(anno + mese // 12, mese % 12 + 1, 1) - timedelta(days=1)).day
    return date(anno, mese, min(d.day, ultimo))


def esito_scadenza(scadenza: date | None, oggi: date | None = None, preavviso: int = PREAVVISO_GIORNI) -> str:
    """"scaduta" | "in_scadenza" | "ok" | "senza_data"."""
    if scadenza is None:
        return "senza_data"
    giorni = (scadenza - (oggi or date.today())).days
    return "scaduta" if giorni < 0 else "in_scadenza" if giorni <= preavviso else "ok"


def unito(valori: dict[str, Any], attuale: Any, *campi: str) -> dict[str, Any]:
    """Valori della riga come saranno dopo il salvataggio (nuovi sopra gli attuali), per i soli [campi]."""
    return {c: valori[c] if c in valori else getattr(attuale, c, None) for c in campi}
