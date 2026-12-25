"""Energia → Cabine e depositi (funzione del 23/12/2026): cabine di media tensione (le verifiche stanno nel
gestionale tecnico dell'ente: utente, 25/12/2026), depositi di carburante con i serbatoi e gli adempimenti verso l'Agenzia delle dogane.

Le officine elettriche e i dati dei POD sono di altre schede di Energia. Le licenze con una scadenza (o le pratiche in
corso) stanno anche nel registro delle autorizzazioni, materia «energia»."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione import figlie as F
from common.manutenzione.base import STATI_IMPIANTO, Impianto, InSede, RegolaViolata, Tabella
from common.nocobase.modelli import BaseNocobase, _fk, _i, _id, _Sistema

# --------------------------------------------------------------------------- cabine

SEMPLIFICATI_MAX_KW = Decimal(400)  # regolazione ARERA della qualità (TIQD): deroga fino a 400 kW compresi

ORDINARI = "ordinari (dispositivo e protezione generale)"
SEMPLIFICATI = "semplificati (IMS con fusibili o interruttore a olio ridotto)"
SPI_ASSENTE, SPI_ESTERNA, SPI_INTEGRATA = "assente", "esterna", "integrata con autotest"
ADEGUATEZZA = ("da fare", "inviata al distributore", "revocata", "non necessaria (connessione chiesta dopo il 16/11/2006)")


class Cabina(_Sistema, Impianto, BaseNocobase):
    __tablename__ = "mt_cabine"

    id: Mapped[int] = _id()
    pod: Mapped[str | None] = mapped_column(String(20), info=_i("POD"))
    distributore: Mapped[str | None] = mapped_column(String(100), info=_i("Distributore"))
    tensione_kv: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), info=_i("Tensione (kV)"))
    potenza_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i("Potenza disponibile (kW)", aiuto="Quella del contratto in prelievo"))
    in_esercizio_dal: Mapped[date | None] = mapped_column(Date, info=_i("In esercizio dal"))
    requisiti: Mapped[str] = mapped_column(String(80), default=ORDINARI, info=_i(
        "Requisiti", tipo="scelta", opzioni=[ORDINARI, SEMPLIFICATI], aiuto="Semplificati solo fino a 400 kW"))
    protezione_generale: Mapped[str | None] = mapped_column(String(150), info=_i("Protezione generale", aiuto="Marca, modello del relè, regolazioni"))
    pg_installata_il: Mapped[date | None] = mapped_column(Date, info=_i(
        "Protezione generale del", aiuto="Installazione o sostituzione"))
    interfaccia: Mapped[str] = mapped_column(String(30), default=SPI_ASSENTE, info=_i(
        "Protezione di interfaccia", tipo="scelta", opzioni=[SPI_ASSENTE, SPI_ESTERNA, SPI_INTEGRATA], aiuto="Solo con impianti di produzione (es. fotovoltaico)"))
    spi_installata_il: Mapped[date | None] = mapped_column(Date, info=_i("Interfaccia del", aiuto="Installazione o sostituzione"))
    adeguatezza: Mapped[str] = mapped_column(String(80), default="da fare", info=_i(
        "Dichiarazione di adeguatezza", tipo="scelta", opzioni=list(ADEGUATEZZA),
        aiuto="Non obbligatoria e senza scadenza; senza, niente indennizzi per le interruzioni e si paga il corrispettivo CTS"))
    adeguatezza_del: Mapped[date | None] = mapped_column(Date, info=_i(
        "Dichiarazione del", aiuto="Va rifatta se si sostituiscono il dispositivo o la protezione generale"))
    da_fare: Mapped[str | None] = mapped_column(String(500), info=_i("Da sistemare", sola_lettura=True))


def stato_cabina(c: Any) -> dict[str, Any]:
    """Che cosa manca nei dati della cabina. Prove, controlli e manutenzioni stanno nel gestionale tecnico dell'ente."""
    if c.stato == "dismesso":
        return {"da_fare": None}
    note: list[str] = []
    if c.requisiti == SEMPLIFICATI and c.potenza_kw is not None and F.numero(c.potenza_kw) > SEMPLIFICATI_MAX_KW:
        note.append("requisiti semplificati ammessi solo fino a 400 kW")
    if c.adeguatezza in ("da fare", "revocata"):
        note.append("dichiarazione di adeguatezza " + ("da inviare" if c.adeguatezza == "da fare" else "revocata"))
    elif c.adeguatezza == ADEGUATEZZA[1] and c.adeguatezza_del and c.pg_installata_il and c.pg_installata_il > c.adeguatezza_del:
        note.append("dichiarazione di adeguatezza da rifare: protezione generale sostituita dopo")
    return {"da_fare": F.testo(note)}


async def prepara_cabina(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    F.non_negativi(valori, potenza_kw="Potenza", tensione_kv="Tensione")
    if valori.get("pod"):
        valori["pod"] = valori["pod"].replace(" ", "").upper()
    return valori


async def dopo_cabina(sessione, o) -> None:
    F.imposta(o, stato_cabina(o))
    await sessione.flush()


# --------------------------------------------------------------------------- depositi di carburante

# D.Lgs. 504/1995 (testo unico accise), art. 25 commi 2 e 4; circolare dell'Agenzia delle dogane 47/2020:
# deposito privato oltre 10 m3 e distributore privato oltre 5 m3: comunicazione di attività e registro semplificato;
# oltre 25 e oltre 10 m3: denuncia, licenza fiscale e registro. I valori esatti stanno nella fascia inferiore.
TENUTA_MESI = 60  # prova di tenuta dei serbatoi: ogni 5 anni (utente, 25/12/2026)
DEPOSITO = "deposito (gruppi elettrogeni, centrali)"
DISTRIBUTORE = "distributore privato (rifornisce automezzi)"
FASCE = {DEPOSITO: (Decimal(10), Decimal(25)), DISTRIBUTORE: (Decimal(5), Decimal(10))}
NESSUNO = "nessuno"
COMUNICAZIONE = "comunicazione di attività e registro semplificato"
LICENZA = "denuncia, licenza fiscale e registro"
LICENZA_SENZA_REGISTRO = "denuncia e licenza fiscale (registro non dovuto)"

OLIO = "olio combustibile"
GPL = "GPL per combustione"
PRODOTTI = ("gasolio", "gasolio per riscaldamento", OLIO, "benzina", GPL, "olio lubrificante", "prodotto denaturato", "altro prodotto energetico")
NON_CONTANO = (GPL, "olio lubrificante", "prodotto denaturato")  # circolare 47/2020: fuori dalla capacità dei depositi minori
USI = ("gruppo elettrogeno", "centrale termica", "gruppo elettrogeno e centrale", "automezzi", "altro")
REGISTRO = ("non tenuto", "cartaceo", "informatico")


class DepositoCarburante(_Sistema, InSede, BaseNocobase):
    __tablename__ = "mt_depositi"

    id: Mapped[int] = _id()
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione"))
    tipo: Mapped[str] = mapped_column(String(60), default=DEPOSITO, info=_i(
        "Tipo", tipo="scelta", opzioni=[DEPOSITO, DISTRIBUTORE], aiuto="Un solo deposito per tutti i serbatoi della stessa area: le capacità si sommano"))
    stato: Mapped[str] = mapped_column(String(20), default="in esercizio", info=_i("Stato", tipo="scelta", opzioni=list(STATI_IMPIANTO)))
    capacita_m3: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), info=_i(
        "Capacità complessiva (m³)", sola_lettura=True, aiuto="Somma dei serbatoi non dismessi; esclusi GPL per combustione, lubrificanti e denaturati"))
    adempimento: Mapped[str | None] = mapped_column(String(80), info=_i(
        "Adempimento dovuto", sola_lettura=True, aiuto="Art. 25 del testo unico accise. L'esenzione delle amministrazioni dello Stato non vale per le aziende sanitarie"))
    ufficio: Mapped[str | None] = mapped_column(String(100), info=_i("Ufficio delle dogane"))
    presentata_il: Mapped[date | None] = mapped_column(Date, info=_i("Comunicazione o denuncia del"))
    codice_ditta: Mapped[str | None] = mapped_column(String(60), info=_i("Codice identificativo o licenza", aiuto="La licenza vale fino a revoca"))
    licenza_del: Mapped[date | None] = mapped_column(Date, info=_i("Licenza del"))
    registro: Mapped[str] = mapped_column(String(20), default="non tenuto", info=_i(
        "Registro di carico e scarico", tipo="scelta", opzioni=list(REGISTRO), aiuto="Si conserva 5 anni"))
    registro_dove: Mapped[str | None] = mapped_column(String(150), info=_i("Dove si trova il registro"))
    prospetto_anno: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Ultimo prospetto annuale (anno)", minimo=2020, massimo=2100,
        aiuto="Anno solare dell'ultimo prospetto inviato. Depositi e distributori minori: entro febbraio dell'anno dopo, via PEC"))
    prossimo_termine: Mapped[date | None] = mapped_column(Date, info=_i("Prossimo termine", sola_lettura=True, aiuto="Prospetto annuale o prova di tenuta di un serbatoio"))
    termine_di: Mapped[str | None] = mapped_column(String(150), info=_i("Che cosa scade", sola_lettura=True))
    da_fare: Mapped[str | None] = mapped_column(String(500), info=_i("Da sistemare", sola_lettura=True))


class Serbatoio(_Sistema, BaseNocobase):
    __tablename__ = "mt_depositi_serbatoi"

    id: Mapped[int] = _id()
    deposito_id: Mapped[int] = _fk("mt_depositi", "Deposito", nullable=False, fisso=True)
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione", aiuto="Es. serbatoio 1, matricola"))
    codice_impianto: Mapped[str | None] = mapped_column(String(30), info=_i("Codice impianto", aiuto="Codice nel gestionale tecnico dell'ente"))
    posizione: Mapped[str] = mapped_column(String(20), default="interrato", info=_i("Posizione", tipo="scelta", opzioni=["interrato", "fuori terra"]))
    parete: Mapped[str | None] = mapped_column(String(20), info=_i("Parete", tipo="scelta", opzioni=["singola", "doppia"]))
    capacita_m3: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), info=_i("Capacità (m³)", aiuto="Geometrica, non il carburante presente. 1000 litri = 1 m³"))
    prodotto: Mapped[str] = mapped_column(String(40), default="gasolio", info=_i("Prodotto", tipo="scelta", opzioni=list(PRODOTTI)))
    uso: Mapped[str | None] = mapped_column(String(40), info=_i("Uso", tipo="scelta", opzioni=list(USI)))
    installato_il: Mapped[date | None] = mapped_column(Date, info=_i("Installato il"))
    stato: Mapped[str] = mapped_column(String(20), default="in esercizio", info=_i("Stato", tipo="scelta", opzioni=list(STATI_IMPIANTO)))
    tenuta_mesi: Mapped[int | None] = mapped_column(SmallInteger, default=TENUTA_MESI, info=_i(
        "Prova di tenuta ogni (mesi)", minimo=1, massimo=240, aiuto="Scelta dell'ente: 60 (5 anni). Si cambia se il regolamento comunale, l'atto o il fabbricante ne danno un'altra; vuoto se non serve"))
    ultima_tenuta: Mapped[date | None] = mapped_column(Date, info=_i("Ultima prova di tenuta"))
    esito_tenuta: Mapped[str | None] = mapped_column(String(20), info=_i("Esito della prova", tipo="scelta", opzioni=["positivo", "negativo"]))
    prossima_tenuta: Mapped[date | None] = mapped_column(Date, info=_i("Prossima prova di tenuta", sola_lettura=True))


def adempimento(tipo: str, capacita: Decimal, prodotti: set[str]) -> str:
    minimo, massimo = FASCE[tipo]
    if capacita <= minimo:
        return NESSUNO
    if capacita <= massimo:
        return COMUNICAZIONE
    # comma 4: esonerati dal registro i depositi di oli combustibili per uso privato o industriale
    return LICENZA_SENZA_REGISTRO if tipo == DEPOSITO and prodotti == {OLIO} else LICENZA


def fine_febbraio(anno: int) -> date:
    return date(anno, 3, 1) - timedelta(days=1)


def tenuta(s: Any) -> date | None:
    return None if s.stato == "dismesso" else F.dopo_mesi(s.ultima_tenuta or s.installato_il, s.tenuta_mesi)


def stato_deposito(d: Any, serbatoi: list[Any]) -> dict[str, Any]:
    r: dict[str, Any] = {"capacita_m3": None, "adempimento": None, "prossimo_termine": None, "termine_di": None, "da_fare": None}
    vivi = [s for s in serbatoi if s.stato != "dismesso"]
    contano = [s for s in vivi if s.prodotto not in NON_CONTANO]
    if any(s.capacita_m3 is not None for s in contano):
        r["capacita_m3"] = sum((F.numero(s.capacita_m3) for s in contano if s.capacita_m3 is not None), Decimal(0))
    if d.stato == "dismesso":
        return r
    note: list[str] = []
    termini: list[tuple[date | None, str]] = []
    if not vivi:
        note.append("nessun serbatoio")
    if any(s.capacita_m3 is None for s in vivi):
        note.append("manca la capacità di un serbatoio (la somma è parziale)")
    if r["capacita_m3"] is not None:
        r["adempimento"] = dovuto = adempimento(d.tipo, r["capacita_m3"], {s.prodotto for s in contano})
        if dovuto != NESSUNO:
            if not d.presentata_il:
                note.append("comunicazione di attività da presentare alle dogane" if dovuto == COMUNICAZIONE else "denuncia da presentare alle dogane")
            if dovuto != COMUNICAZIONE and not d.licenza_del:
                note.append("manca la licenza fiscale")
            if dovuto != LICENZA_SENZA_REGISTRO and d.registro == "non tenuto":
                note.append("registro di carico e scarico da tenere")
        if dovuto == COMUNICAZIONE and (d.prospetto_anno or d.presentata_il):
            anno = d.prospetto_anno + 1 if d.prospetto_anno else d.presentata_il.year
            termini.append((fine_febbraio(anno + 1), f"prospetto annuale {anno} alle dogane"))
    if sum((F.numero(s.capacita_m3) for s in vivi if s.prodotto == GPL and s.capacita_m3 is not None), Decimal(0)) > FASCE[DEPOSITO][0]:
        note.append("GPL oltre 10 m³: chiedi all'ufficio delle dogane quale adempimento serve")
    for s in vivi:
        nome = (s.descrizione or f"serbatoio {s.id}")[:60]
        termini.append((tenuta(s), f"prova di tenuta: {nome}"))
        if s.esito_tenuta == "negativo":
            note.append(f"{nome}: prova di tenuta negativa")
    r["prossimo_termine"], r["termine_di"] = F.primo_termine(termini)
    r["da_fare"] = F.testo(note)
    return r


async def prepara_deposito(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    F.non_futura(valori, presentata_il="Comunicazione o denuncia", licenza_del="Licenza")
    if valori.get("prospetto_anno") and valori["prospetto_anno"] >= date.today().year:
        raise RegolaViolata("Ultimo prospetto annuale: l'anno deve essere già concluso")
    return valori


async def prepara_serbatoio(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    if attuale is None:
        await F.padre(sessione, DepositoCarburante, valori.get("deposito_id"), "Deposito")
    F.non_negativi(valori, capacita_m3="Capacità")
    F.non_futura(valori, ultima_tenuta="Prova di tenuta")
    return valori


async def ricalcola_deposito(sessione, id_: int) -> None:
    from common.nocobase import scrittura

    d = await scrittura.leggi(sessione, DepositoCarburante, id_, anche_chiusi=False)
    if d is None:
        return
    serbatoi = await F.valide(sessione, Serbatoio, "deposito_id", id_)
    for s in serbatoi:
        F.imposta(s, {"prossima_tenuta": None if d.stato == "dismesso" else tenuta(s)})
    F.imposta(d, stato_deposito(d, serbatoi))
    await sessione.flush()


async def dopo_deposito(sessione, o) -> None:
    await ricalcola_deposito(sessione, o.id)


async def dopo_serbatoio(sessione, o) -> None:
    await ricalcola_deposito(sessione, o.deposito_id)


async def eliminato_deposito(sessione, o) -> None:
    await F.chiudi_figlie(sessione, Serbatoio, "deposito_id", o)


_SCHEDA = "energia.cabine_depositi"
TABELLE = [
    Tabella("mt_cabine", Cabina, _SCHEDA, "energia", "Cabine di media tensione",
            lambda o: " – ".join(x for x in (o.descrizione or f"cabina {o.id}", o.pod, o.codice_impianto) if x)[:120],
            prepara=prepara_cabina, dopo=dopo_cabina),
    Tabella("mt_depositi", DepositoCarburante, _SCHEDA, "energia", "Depositi di carburante",
            lambda o: (o.descrizione or f"deposito {o.id}")[:120], ordine="prossimo_termine", scadenza="prossimo_termine",
            prepara=prepara_deposito, dopo=dopo_deposito, dopo_elimina=eliminato_deposito),
    Tabella("mt_depositi_serbatoi", Serbatoio, _SCHEDA, "energia", "Serbatoi",
            lambda o: (o.descrizione or f"serbatoio {o.id}")[:120], ordine="deposito_id", scadenza="prossima_tenuta",
            prepara=prepara_serbatoio, dopo=dopo_serbatoio, dopo_elimina=dopo_serbatoio),
]  # fmt: skip
