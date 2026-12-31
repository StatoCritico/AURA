"""INAIL (rifatto il 24/12/2026): registro delle pratiche presentate con il portale CIVA, per sede o padiglione. Gli impianti di ogni
pratica stanno in inail_impianti.py (31/12/2026).

Decisione dell'utente (24/12/2026): le pratiche riguardano un edificio e stanno in AURA; gli impianti censiti hanno qui solo
mappatura e documenti (tecnici.py) e le loro verifiche periodiche stanno nel gestionale tecnico dell'ente.
Norme (controllate il 23/12/2026): D.M. 1/12/1975, art. 18 (denuncia oltre 35 kW, prima dell'installazione); D.Lgs. 81/2008,
art. 71, c. 11 (prima verifica INAIL entro 45 giorni dalla richiesta); D.M. 329/2004, art. 6 (messa in servizio);
D.P.R. 462/2001, artt. 2 e 5 (invio entro 30 giorni) e 8 (variazioni)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione.base import InSede, RegolaViolata, Tabella, data, unito
from common.manutenzione.figlie import gma, non_futura
from common.manutenzione.inail_impianti import controlla_pratica, eliminata_pratica
from common.dati_ente.modelli import ID, BaseDati, _i, _id, _Sistema

RISCALDAMENTO, PRESSIONE, SOLLEVAMENTO = "riscaldamento ad acqua calda", "attrezzatura a pressione", "apparecchio di sollevamento"
TERRA, FULMINI = "impianto di messa a terra", "protezione dalle scariche atmosferiche"
ESPLOSIONE = "impianto elettrico in luogo con pericolo di esplosione"
RIGUARDA = (RISCALDAMENTO, PRESSIONE, SOLLEVAMENTO, TERRA, FULMINI, ESPLOSIONE, "altro")
PRIMA_VERIFICA = "richiesta di prima verifica periodica"
TIPI_PRATICA = ("denuncia dell'impianto", "immatricolazione", "dichiarazione di messa in servizio", "richiesta di verifica di messa in servizio",
                "invio della dichiarazione di conformità", PRIMA_VERIFICA, "comunicazione dell'organismo incaricato",
                "variazione o trasferimento", "cessazione o demolizione", "altro")  # fmt: skip
DA_PRESENTARE = "da presentare"
ACCOLTA, SCADUTA = "accolta", "scaduta"  # scaduta: superata, di solito da una pratica nuova sugli stessi impianti
CHIUSE = frozenset({ACCOLTA, "respinta", "annullata", SCADUTA})
STATI = (DA_PRESENTARE, "in corso", "integrazione richiesta", *sorted(CHIUSE))
GIORNI_INAIL = 45


class PraticaInail(_Sistema, InSede, BaseDati):
    __tablename__ = "mt_inail_pratiche"

    id: Mapped[int] = _id()
    riguarda: Mapped[str] = mapped_column(String(60), info=_i("Riguarda", tipo="scelta", opzioni=list(RIGUARDA)))
    tipo: Mapped[str] = mapped_column(String(60), info=_i("Pratica", tipo="scelta", opzioni=list(TIPI_PRATICA)))
    oggetto: Mapped[str | None] = mapped_column(String(255), info=_i("Oggetto", aiuto="Es. centrale termica del padiglione B, 2 caldaie"))
    matricola: Mapped[str | None] = mapped_column(String(100), info=_i("Matricola INAIL", aiuto="Anche ex ISPESL, ANCC o ENPI; più matricole separate da virgola"))
    codice_impianto: Mapped[str | None] = mapped_column(String(60), info=_i("Codice impianto", aiuto="Facoltativo: codice nel gestionale tecnico dell'ente"))
    stato: Mapped[str] = mapped_column(String(30), default="in corso", info=_i("Stato", tipo="scelta", opzioni=list(STATI)))
    data: Mapped[date | None] = mapped_column(Date, info=_i("Presentata il"))
    protocollo: Mapped[str | None] = mapped_column(String(100), info=_i("Protocollo", aiuto="Numero della pratica o ricevuta CIVA"))
    n_impianti: Mapped[int] = mapped_column(Integer, default=0, info=_i(
        "Impianti collegati", sola_lettura=True, aiuto="Si scelgono nella scheda della pratica: uno o più, della stessa tipologia"))
    impianto_termico_id: Mapped[int | None] = mapped_column(ID, info=_i("Impianto CRITER", sola_lettura=True, aiuto="L'impianto termico di CRITER da cui è nata la riga"))
    data_esito: Mapped[date | None] = mapped_column(Date, info=_i("Data dell'esito"))
    termine: Mapped[date | None] = mapped_column(Date, info=_i(
        "Termine", aiuto="Entro quando presentarla, integrarla o avere risposta. Prima verifica: se manca, 45 giorni dalla richiesta"))


async def prepara(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    non_futura(valori, data="Pratica")
    await controlla_pratica(sessione, valori, attuale)
    u = unito(valori, attuale, "tipo", "stato", "data", "data_esito", "termine")
    quando, esito = data(u["data"]), data(u["data_esito"])
    if quando is None and (u["stato"] or "in corso") != DA_PRESENTARE:
        raise RegolaViolata("Indica quando è stata presentata, o metti lo stato «da presentare»")
    if quando and esito and esito < quando:
        raise RegolaViolata(f"La data dell'esito è prima della presentazione ({gma(quando)})")
    if u["tipo"] == PRIMA_VERIFICA and quando and not u["termine"]:
        valori["termine"] = quando + timedelta(days=GIORNI_INAIL)
    return valori


def etichetta(o: PraticaInail) -> str:
    return " – ".join(x for x in (o.tipo, o.riguarda, o.matricola, f"del {gma(o.data)}" if o.data else None) if x)[:120]


TABELLE = [Tabella("mt_inail_pratiche", PraticaInail, "manutenzione.inail", "inail", "Pratiche INAIL (CIVA)", etichetta,
                   ordine="termine", scadenza="termine", prepara=prepara, dopo_elimina=eliminata_pratica)]  # fmt: skip
