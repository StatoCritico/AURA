"""Scarichi, fosse e pozzi (23/12/2026). I titoli (autorizzazione allo scarico, concessione di derivazione) stanno in
mt_autorizzazioni, materia «scarichi» (o «aua» se lo scarico è dentro l'AUA).

Norme (controllate il 23/12/2026):
- art. 124 D.Lgs. 152/2006: autorizzazione per tutti gli scarichi (c. 1); le acque reflue domestiche in rete fognaria sono
  sempre ammesse nel rispetto del regolamento del gestore (c. 4); durata quattro anni, rinnovo chiesto un anno prima (c. 8);
  dentro l'AUA valgono 15 anni e sei mesi (D.P.R. 59/2013, artt. 3 e 5);
- svuotamento delle fosse: è manutenzione, sta nel gestionale tecnico dell'ente (utente, 25/12/2026);
- frequenza degli autocontrolli: la fissano il titolo e le norme regionali, qui nessun valore predefinito;
- art. 95 D.Lgs. 152/2006: misuratori dei prelievi e trasmissione dei volumi; il termine è nel disciplinare della concessione
  (in Emilia-Romagna R.R. 41/2001, art. 19 c. 2 lett. n; di solito il 31 gennaio). Rinnovo della concessione: domanda prima
  della scadenza (art. 27), 60 giorni prima per le concessioni semplificate (art. 36 c. 9)."""

from __future__ import annotations

import re
from calendar import monthrange
from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, Date, Integer, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione.base import (
    Impianto,
    RegolaViolata,
    Tabella,
    aggiungi_mesi,
    data,
    unito,
)
from common.manutenzione.eventi import (
    controlla_padre,
    da_ricalcolare,
    figlie,
    mesi_positivi,
    non_futura,
    non_negativo,
    prima_scadenza,
)
from common.nocobase.modelli import BaseNocobase, _fk, _i, _id, _Sistema

SCHEDA = "manutenzione.autorizzazioni"
ACQUE = ("domestiche", "assimilate alle domestiche", "industriali", "meteoriche o di prima pioggia")
FOGNATURA = "pubblica fognatura"
RECAPITI = (FOGNATURA, "corpo idrico superficiale", "suolo", "altro")
TRATTAMENTI = ("nessuno", "fossa settica", "fossa Imhoff", "degrassatore", "disoleatore", "depuratore", "disinfezione", "altro")
AUTOCONTROLLO = "autocontrollo"
TIPI_INTERVENTO = (AUTOCONTROLLO, "controllo dell'ente", "altro")
USI_POZZO = ("igienico e assimilati", "irrigazione aree verdi", "antincendio", "industriale", "scambio termico", "consumo umano", "altro")


class Scarico(_Sistema, Impianto, BaseNocobase):
    __tablename__ = "mt_scarichi"

    id: Mapped[int] = _id()
    sigla: Mapped[str | None] = mapped_column(String(30), info=_i("Punto di scarico", aiuto="Sigla nell'autorizzazione (es. S1)"))
    acque: Mapped[str] = mapped_column(String(40), info=_i("Acque reflue", tipo="scelta", opzioni=list(ACQUE)))
    recapito: Mapped[str] = mapped_column(String(40), info=_i("Recapito", tipo="scelta", opzioni=list(RECAPITI)))
    trattamento: Mapped[str] = mapped_column(String(30), default="nessuno", info=_i("Trattamento", tipo="scelta", opzioni=list(TRATTAMENTI)))
    volume_mc: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), info=_i("Volume della vasca (m³)"))
    autorizzazione_id: Mapped[int | None] = _fk("mt_autorizzazioni", "Autorizzazione", aiuto="Autorizzazione allo scarico (48 mesi, rinnovo 12 mesi prima) o AUA (180 e 6)")
    titolo: Mapped[str | None] = mapped_column(String(120), info=_i("Titolo richiesto", sola_lettura=True, aiuto="Art. 124 D.Lgs. 152/2006, c. 1 e 4"))
    autocontrollo_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Autocontrollo ogni (mesi)", aiuto="Come scritto nell'autorizzazione; vuoto se non previsto"))
    ultimo_autocontrollo: Mapped[date | None] = mapped_column(Date, info=_i("Ultimo autocontrollo", sola_lettura=True))
    prossimo_autocontrollo: Mapped[date | None] = mapped_column(Date, info=_i("Prossimo autocontrollo", sola_lettura=True))
    prossima_scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Prossima scadenza", sola_lettura=True))
    prossimo_adempimento: Mapped[str | None] = mapped_column(String(120), info=_i("Che cosa scade", sola_lettura=True))
    da_completare: Mapped[str | None] = mapped_column(String(255), info=_i("Da completare", sola_lettura=True))


class InterventoScarico(_Sistema, BaseNocobase):
    __tablename__ = "mt_scarichi_interventi"

    id: Mapped[int] = _id()
    scarico_id: Mapped[int] = _fk("mt_scarichi", "Scarico", nullable=False)
    tipo: Mapped[str] = mapped_column(String(30), info=_i("Tipo", tipo="scelta", opzioni=list(TIPI_INTERVENTO)))
    data: Mapped[date] = mapped_column(Date, info=_i("Data"))
    esito: Mapped[str | None] = mapped_column(String(30), info=_i("Esito", tipo="scelta", opzioni=["conforme", "non conforme", "in attesa"]))
    ditta: Mapped[str | None] = mapped_column(String(100), info=_i("Laboratorio o ente"))
    documento: Mapped[str | None] = mapped_column(String(100), info=_i("Documento", aiuto="Rapporto di prova o verbale"))


PRELIEVI_ENTRO = "31/01"  # comunicazione dei volumi dei pozzi (utente, 25/12/2026)


class Pozzo(_Sistema, Impianto, BaseNocobase):
    __tablename__ = "mt_pozzi"

    id: Mapped[int] = _id()
    pratica: Mapped[str | None] = mapped_column(String(50), info=_i("Codice della pratica", aiuto="Codice della concessione presso l'ente"))
    autorizzazione_id: Mapped[int | None] = _fk("mt_autorizzazioni", "Concessione", aiuto="La concessione di derivazione, con la scadenza")
    uso: Mapped[str | None] = mapped_column(String(30), info=_i("Uso", tipo="scelta", opzioni=list(USI_POZZO)))
    profondita_m: Mapped[Decimal | None] = mapped_column(Numeric(7, 2), info=_i("Profondità (m)"))
    portata_ls: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), info=_i("Portata massima (l/s)"))
    volume_annuo_mc: Mapped[int | None] = mapped_column(Integer, info=_i("Volume concesso (m³/anno)"))
    misuratore: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Misuratore", aiuto="Contatore dei volumi (art. 95 D.Lgs. 152/2006)"))
    matricola_misuratore: Mapped[str | None] = mapped_column(String(50), info=_i("Matricola del misuratore"))
    comunicazione_entro: Mapped[str | None] = mapped_column(String(5), default=PRELIEVI_ENTRO, info=_i(
        "Comunicare i prelievi entro (gg/mm)", aiuto="Ogni 31 gennaio, per i volumi dell'anno prima. Si cambia se il disciplinare della concessione dice altro; vuoto se non dovuta"))
    primo_anno: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Primo anno da comunicare", aiuto="Serve finché non c'è una lettura registrata", minimo=1950, massimo=2100))
    anno_da_comunicare: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Anno da comunicare", sola_lettura=True, aiuto="Il primo anno senza comunicazione"))
    prossima_scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Prossima comunicazione", sola_lettura=True))
    da_completare: Mapped[str | None] = mapped_column(String(255), info=_i("Da completare", sola_lettura=True))


class Prelievo(_Sistema, BaseNocobase):
    __tablename__ = "mt_pozzi_prelievi"

    id: Mapped[int] = _id()
    pozzo_id: Mapped[int] = _fk("mt_pozzi", "Pozzo", nullable=False)
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno", minimo=1950, massimo=2100, aiuto="Anno dei volumi prelevati, una riga per anno"))
    lettura: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i("Lettura del misuratore"))
    volume_mc: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i("Volume prelevato (m³)"))
    comunicato_il: Mapped[date | None] = mapped_column(Date, info=_i("Comunicato il"))
    protocollo: Mapped[str | None] = mapped_column(String(100), info=_i("Protocollo"))
    oltre_concessione: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Oltre il volume concesso", sola_lettura=True))


# ------------------------------------------------------------------ regole

def titolo_richiesto(acque: str | None, recapito: str | None) -> str | None:
    if not acque or not recapito:
        return None
    if recapito == FOGNATURA and acque == "domestiche":
        return "sempre ammesso con il regolamento del gestore (art. 124 c. 4)"
    if recapito == FOGNATURA and acque == "assimilate alle domestiche":
        return "da verificare: regolamento del gestore e norme regionali"
    if acque == "meteoriche o di prima pioggia":
        return "da verificare: norme regionali (art. 113)"
    return "autorizzazione (art. 124 c. 1)"


def _prossima(ultima: date | None, mesi: int | None) -> date | None:
    return aggiungi_mesi(ultima, mesi) if ultima and mesi else None


async def ricalcola_scarico(sessione, scarico_id: int) -> None:
    o = await sessione.get(Scarico, scarico_id)
    if o is None:
        return
    righe = await figlie(sessione, InterventoScarico, "scarico_id", o.id)
    o.titolo = titolo_richiesto(o.acque, o.recapito)
    o.ultimo_autocontrollo = max((r.data for r in righe if r.tipo == AUTOCONTROLLO), default=None)
    o.prossimo_autocontrollo = _prossima(o.ultimo_autocontrollo, o.autocontrollo_mesi)
    if o.stato == "dismesso":
        o.prossima_scadenza = o.prossimo_adempimento = o.da_completare = None
        return
    o.prossima_scadenza, o.prossimo_adempimento = prima_scadenza([
        (o.prossimo_autocontrollo, "autocontrollo dello scarico")])
    mancanti = [t for v, t in (
        (o.autocontrollo_mesi and not o.ultimo_autocontrollo, "ultimo autocontrollo"),
        (o.titolo and o.titolo.startswith("autorizzazione") and not o.autorizzazione_id, "autorizzazione allo scarico")) if v]  # fmt: skip
    o.da_completare = "; ".join(mancanti) or None


def giorno_mese(testo: str | None) -> tuple[int, int] | None:
    """"31/01" -> (31, 1); 29/02 ammesso (negli anni non bisestili diventa il 28)."""
    if not testo:
        return None
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})", testo.strip())
    if not m or not 1 <= int(m[2]) <= 12 or not 1 <= int(m[1]) <= monthrange(2024, int(m[2]))[1]:
        raise RegolaViolata("Comunicare i prelievi entro: scrivi giorno e mese, es. 31/01")
    return int(m[1]), int(m[2])


def anno_scoperto(primo: int | None, righe: list[tuple[int, date | None]]) -> int | None:
    """Il primo anno senza comunicazione, dal primo anno indicato o registrato."""
    anni = [a for a, _ in righe]
    if primo is None and not anni:
        return None
    anno = primo if primo is not None else min(anni)
    comunicati = {a for a, il in righe if il}
    while anno in comunicati:
        anno += 1
    return anno


async def ricalcola_pozzo(sessione, pozzo_id: int) -> None:
    o = await sessione.get(Pozzo, pozzo_id)
    if o is None:
        return
    righe = await figlie(sessione, Prelievo, "pozzo_id", o.id)
    for r in righe:
        r.oltre_concessione = bool(o.volume_annuo_mc is not None and r.volume_mc is not None and r.volume_mc > o.volume_annuo_mc)
    termine = giorno_mese(o.comunicazione_entro)
    if o.stato == "dismesso" or termine is None:
        o.anno_da_comunicare = o.prossima_scadenza = o.da_completare = None
        if o.stato != "dismesso" and not o.autorizzazione_id:
            o.da_completare = "concessione"
        return
    o.anno_da_comunicare = anno = anno_scoperto(o.primo_anno, [(r.anno, r.comunicato_il) for r in righe])
    o.prossima_scadenza = date(anno + 1, termine[1], min(termine[0], monthrange(anno + 1, termine[1])[1])) if anno else None
    mancanti = [t for v, t in ((not o.autorizzazione_id, "concessione"), (not anno, "primo anno da comunicare")) if v]
    o.da_completare = "; ".join(mancanti) or None


async def prepara_scarico(sessione, valori, attuale=None):
    mesi_positivi(valori, "autocontrollo_mesi")
    non_negativo(valori, volume_mc="Volume")
    return valori


async def prepara_intervento(sessione, valori, attuale=None):
    await controlla_padre(sessione, valori, attuale, "scarico_id", Scarico, "Scarico")
    non_futura(valori, "data", "Data")
    return valori


async def prepara_pozzo(sessione, valori, attuale=None):
    if valori.get("comunicazione_entro"):
        g, m = giorno_mese(valori["comunicazione_entro"])
        valori["comunicazione_entro"] = f"{g:02d}/{m:02d}"
    non_negativo(valori, profondita_m="Profondità", portata_ls="Portata", volume_annuo_mc="Volume concesso")
    return valori


async def prepara_prelievo(sessione, valori, attuale=None):
    await controlla_padre(sessione, valori, attuale, "pozzo_id", Pozzo, "Pozzo")
    non_futura(valori, "comunicato_il", "Comunicato il")
    non_negativo(valori, volume_mc="Volume prelevato", lettura="Lettura")
    u = unito(valori, attuale, "pozzo_id", "anno", "comunicato_il")
    if u["comunicato_il"] and u["anno"] and data(u["comunicato_il"]).year < u["anno"]:
        raise RegolaViolata(f"I prelievi del {u['anno']} non possono essere stati comunicati prima di quell'anno")
    if u["pozzo_id"] and u["anno"]:
        for r in await figlie(sessione, Prelievo, "pozzo_id", int(u["pozzo_id"])):
            if r.anno == u["anno"] and r.id != getattr(attuale, "id", None):
                raise RegolaViolata(f"Il {u['anno']} è già registrato per questo pozzo: correggi quella riga")
    return valori


async def dopo_scarico(sessione, o):
    await ricalcola_scarico(sessione, o.id)


async def dopo_intervento(sessione, r):
    for i in da_ricalcolare(sessione, Scarico, r.scarico_id):
        await ricalcola_scarico(sessione, i)


async def dopo_pozzo(sessione, o):
    await ricalcola_pozzo(sessione, o.id)


async def dopo_prelievo(sessione, r):
    for i in da_ricalcolare(sessione, Pozzo, r.pozzo_id):
        await ricalcola_pozzo(sessione, i)


def _nome(o, *campi: str) -> str:
    return " – ".join(str(getattr(o, c)) for c in campi if getattr(o, c))[:120] + f" (n. {o.id})"


TABELLE = [
    Tabella("mt_scarichi", Scarico, SCHEDA, "scarichi", "Scarichi e fosse", lambda o: _nome(o, "sigla", "acque", "descrizione"),
            ordine="sede_id", scadenza="prossima_scadenza", prepara=prepara_scarico, dopo=dopo_scarico),
    Tabella("mt_scarichi_interventi", InterventoScarico, SCHEDA, "scarichi", "Autocontrolli",
            lambda o: f"{o.tipo} del {data(o.data):%d/%m/%Y}", ordine="data", decrescente=True,
            prepara=prepara_intervento, dopo=dopo_intervento, dopo_elimina=dopo_intervento),
    Tabella("mt_pozzi", Pozzo, SCHEDA, "scarichi", "Pozzi", lambda o: _nome(o, "pratica", "descrizione", "uso"),
            ordine="sede_id", scadenza="prossima_scadenza", prepara=prepara_pozzo, dopo=dopo_pozzo),
    Tabella("mt_pozzi_prelievi", Prelievo, SCHEDA, "scarichi", "Prelievi dai pozzi", lambda o: f"Anno {o.anno}", ordine="anno", decrescente=True,
            prepara=prepara_prelievo, dopo=dopo_prelievo, dopo_elimina=dopo_prelievo),
]  # fmt: skip
