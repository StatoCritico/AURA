"""Energia – area curve (vedi common/energia/registro.py): indice delle curve quartorarie e lavori di scarico dai
portali con l'accesso dell'utente. Le misure stanno nei file (common/energia/curve_dati.py); qui un mese = una riga.
Progetto: progettazione/aura_energia_curve.md.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, Numeric, String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from common.energia import curve_dati as CD
from common.energia import fonti as FO
from common.energia.registro import Sezione, Tabella
from common.dati_ente import scrittura
from common.dati_ente.modelli import ID, BaseDati, _fk, _i, _id, _Sistema

FONTI = FO.PREDEFINITI[FO.CURVE]
MESI_ATTESI = 12  # mesi chiusi controllati nella scheda della sede
MISURA = Numeric(16, 3)
SCRITTURA = asyncio.Lock()  # i file dei mesi si leggono e riscrivono: uno alla volta (per processo)
STATI_REALIZZATI = ("allacciamento", "esercizio", "dismesso")  # anche i dismessi: il portale va indietro di 18 mesi


class Curva(_Sistema, BaseDati):
    """Un mese di una grandezza di un punto (POD o impianto di produzione)."""

    __tablename__ = "energia_curve"
    __table_args__ = (UniqueConstraint("codice", "grandezza", "mese", name="uq_energia_curve"),)

    id: Mapped[int] = _id()
    sede_id: Mapped[int | None] = _fk("sedi", "Sede")
    codice: Mapped[str] = mapped_column(String(40), info=_i("Punto", aiuto="POD, o IMP e numero dell'impianto per la produzione"))
    # chiave esterna su energia_impianti nella migrazione 0144 (la tabella è dell'area produzione)
    impianto_id: Mapped[int | None] = mapped_column(ID, info=_i("Impianto", tipo="rif", rif="energia_impianti"))
    grandezza: Mapped[str] = mapped_column(String(30), info=_i("Grandezza", tipo="scelta", opzioni=list(CD.GRANDEZZE)))
    mese: Mapped[str] = mapped_column(String(7), info=_i("Mese"))
    passo_minuti: Mapped[int] = mapped_column(Integer, default=CD.PASSO, info=_i("Passo (minuti)"))
    intervalli_attesi: Mapped[int] = mapped_column(Integer, info=_i("Intervalli attesi", aiuto="23 e 25 ore al cambio dell'ora"))
    intervalli_presenti: Mapped[int] = mapped_column(Integer, info=_i("Intervalli presenti"))
    totale: Mapped[Decimal] = mapped_column(MISURA, info=_i("Totale", aiuto="kWh, o kvarh per la reattiva"))
    massimo: Mapped[Decimal | None] = mapped_column(MISURA, info=_i("Massimo in un intervallo", aiuto="Con le misure ogni 15 minuti × 4 = potenza media in kW; con quelle orarie è già la potenza media"))
    massimo_il: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Massimo il"))
    f1: Mapped[Decimal] = mapped_column(MISURA, info=_i("F1"))
    f2: Mapped[Decimal] = mapped_column(MISURA, info=_i("F2"))
    f3: Mapped[Decimal] = mapped_column(MISURA, info=_i("F3"))
    fonte: Mapped[str] = mapped_column(String(20), info=_i("Fonte", tipo="scelta", opzioni=list(FONTI)))
    impronta: Mapped[str] = mapped_column(String(64), info=_i("Impronta", sistema=True))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, info=_i("Aggiornato il"))


class PortaleLavoro(_Sistema, BaseDati):
    """Un lavoro di scarico da un portale (servizio portali-energia). Nessuna credenziale, mai."""

    __tablename__ = "energia_portali_lavori"

    id: Mapped[int] = _id()
    utente_id: Mapped[str] = mapped_column(String(36), info=_i("Utente (id)", sistema=True))
    utente: Mapped[str] = mapped_column(String(100), info=_i("Utente"))
    canale: Mapped[str] = mapped_column(String(20), info=_i("Portale"))
    lavoro_servizio: Mapped[str | None] = mapped_column(String(100), info=_i("Lavoro del servizio", sistema=True))
    stato: Mapped[str] = mapped_column(String(12), default="in_coda", info=_i("Stato"))
    messaggio: Mapped[str | None] = mapped_column(String(500), info=_i("Messaggio"))
    richiesta: Mapped[dict | None] = mapped_column(JSON, info=_i("Richiesta", sistema=True))
    risultati: Mapped[list | None] = mapped_column(JSON, info=_i("Risultati", sistema=True))
    totale: Mapped[int] = mapped_column(Integer, default=0, info=_i("Mesi chiesti"))
    fatti: Mapped[int] = mapped_column(Integer, default=0, info=_i("Mesi fatti"))
    concluso_il: Mapped[datetime | None] = mapped_column(DateTime, info=_i("Concluso il"))


TABELLE: dict[str, Tabella] = {
    "energia_curve": Tabella(Curva, "curve", "mese", lambda o: f"{o.codice} · {o.grandezza} · {o.mese}", sola_lettura=True),
    "energia_portali_lavori": Tabella(PortaleLavoro, "curve", "id", lambda o: f"{o.canale} {o.id} ({o.stato})", sola_lettura=True),
}


# --------------------------------------------------------------------------- punti

@dataclass
class Punto:
    codice: str
    tipo: str  # pod | impianto
    descrizione: str = ""
    sede_id: int | None = None
    impianto_id: int | None = None
    grandezze: dict[str, dict[str, Any]] = field(default_factory=dict)
    tensione: str | None = None  # BT, MT, AT: classe del contatore
    immette: bool = False  # sede con impianti realizzati: può avere energia immessa (solo un suggerimento)


def _modello(tabella: str):
    from common.energia.registro import tabelle  # import qui: il registro importa questo modulo

    t = tabelle().get(tabella)
    return t.modello if t else None


def codice_impianto(impianto_id: int) -> str:
    return f"IMP{impianto_id}"


def _pod(v: Any) -> str | None:
    """POD a 14 caratteri: il quindicesimo, di controllo, non cambia il punto."""
    from common.energia.importa import pod

    p = pod(v)
    return p[:14] if p else None


async def punti(sessione, sede_id: int | None = None) -> dict[str, Punto]:
    """Punti con curve o che possono averne: contatori elettrici, impianti di produzione e POD già in archivio.
    Contatori e impianti sono di altre aree: finché le loro tabelle non ci sono, si usano solo le curve presenti."""
    uscita: dict[str, Punto] = {}
    sedi_impianti: set[int] = set()
    contatore, impianto = _modello("energia_contatori"), _modello("energia_impianti")
    if contatore is not None:
        for c in (await sessione.scalars(select(contatore).where(contatore.valido_al.is_(None)))).all():
            if c.vettore == "Energia elettrica" and (p := _pod(c.codice)):
                uscita.setdefault(p, Punto(p, "pod", c.descrizione or "", c.sede_id, tensione=getattr(c, "classe_tensione", None)))
    if impianto is not None:
        for i in (await sessione.scalars(select(impianto).where(impianto.valido_al.is_(None)))).all():
            if getattr(i, "stato", "esercizio") in STATI_REALIZZATI:
                sedi_impianti.add(i.sede_id)
            nome = i.denominazione or i.codice or f"{i.tipo} {i.id}"
            uscita[codice_impianto(i.id)] = Punto(codice_impianto(i.id), "impianto", nome, i.sede_id, i.id)
            if p := _pod(i.pod):
                uscita.setdefault(p, Punto(p, "pod", f"Punto di {nome}", i.sede_id))
    for c in (await sessione.scalars(select(Curva).where(Curva.valido_al.is_(None)).order_by(Curva.mese))).all():
        p = uscita.setdefault(c.codice, Punto(c.codice, "impianto" if c.impianto_id else "pod", "", c.sede_id, c.impianto_id))
        p.sede_id = p.sede_id or c.sede_id
        g = p.grandezze.setdefault(c.grandezza, {"primo": c.mese, "ultimo": c.mese, "mesi": 0, "incompleti": 0})
        g["ultimo"] = c.mese
        g["mesi"] += 1
        g["incompleti"] += c.intervalli_presenti < c.intervalli_attesi
    for p in uscita.values():
        p.immette = p.tipo == "pod" and p.sede_id in sedi_impianti
    return {k: p for k, p in sorted(uscita.items()) if sede_id is None or p.sede_id == sede_id}


# --------------------------------------------------------------------------- archiviazione

DA_REGISTRARE, REGISTRATO = "da registrare", "registrato"  # misure uguali a quelle del file, ma il mese non è nell'indice


async def registra(sessione, radice: Path, punto: Punto, grandezza: str, serie: CD.Serie, fonte: str,
                   utente: str, *, prova: bool = False, sostituisci: bool = False, passo: int = CD.PASSO) -> list[dict[str, Any]]:  # fmt: skip
    """Scrive nell'archivio i mesi di `serie` e aggiorna l'indice; con `prova` dice solo che cosa cambierebbe.
    Se il mese in archivio viene da una fonte che prevale (fonti.py) si aggiungono solo gli intervalli mancanti, salvo
    `sostituisci`: file caricato a mano e confermato dall'utente.
    `passo`: minuti fra le misure. Un mese non mescola passi diversi: le misure quartorarie sostituiscono quelle orarie, e
    quelle orarie non toccano un mese quartorario, salvo che l'altro mese abbia meno di metà delle ore."""
    esiti = []
    fonti = await FO.ordine(sessione, FO.CURVE)
    for mese, nuova in CD.per_mese(serie).items():
        riga = (await sessione.scalars(select(Curva).where(
            Curva.codice == punto.codice, Curva.grandezza == grandezza, Curva.mese == mese))).first()  # fmt: skip
        vecchia = CD.leggi_mese(radice, punto.codice, grandezza, mese)
        archiviata = riga.fonte if riga is not None and riga.valido_al is None and vecchia else None
        passo_mese, da_capo = passo, False
        if vecchia and (p_vecchio := riga.passo_minuti if riga is not None else CD.passo_di(vecchia)) != passo:
            nuove, vecchie = len(nuova) * passo, len(vecchia) * p_vecchio
            da_capo = nuove * 2 >= vecchie if passo < p_vecchio else vecchie * 2 < nuove
            if not da_capo:
                r = CD.riepiloga(vecchia, mese, p_vecchio)
                quali = "quartorarie" if p_vecchio < passo else "orarie, più complete"
                esiti.append({"mese": mese, "esito": "invariato", "presenti": r.presenti, "attesi": r.attesi, "totale": float(r.totale),
                              "rettificati": 0, "conservati": 0, "passo": p_vecchio, "avviso": f"in archivio ci sono misure {quali}"})  # fmt: skip
                continue
            vecchia, archiviata = {}, None
        diversi = sum(1 for t, v in nuova.items() if t in vecchia and vecchia[t] != v)
        prevale = archiviata is not None and FO.posto(fonti, archiviata) < FO.posto(fonti, fonte)
        conservati, avviso = 0, ""
        if prevale and sostituisci:
            avviso = f"in archivio c'è {FO.NOMI.get(archiviata, archiviata)}, fonte che prevale: {diversi} valori diversi sostituiti"
        elif prevale:
            nuova, conservati = {t: v for t, v in nuova.items() if t not in vecchia}, diversi
            avviso = f"in archivio c'è {FO.NOMI.get(archiviata, archiviata)}, fonte che prevale: {diversi} valori diversi non sostituiti"
        if not diversi:
            avviso = ""
        if prova:
            completa, cambiata, impronta = {**vecchia, **nuova}, {**vecchia, **nuova} != vecchia, ""
        else:
            completa, impronta, cambiata = CD.scrivi_mese(radice, punto.codice, grandezza, mese, nuova, not da_capo)
        r = CD.riepiloga(completa, mese, passo_mese)
        rettificati = diversi - conservati
        # il file del mese c'è ma l'indice no (database ripristinato): confermando si rimette, quindi non è «invariato»
        esito = "nuovo" if not vecchia and not da_capo else "aggiornato" if cambiata else "invariato"
        if esito == "invariato" and (riga is None or riga.valido_al is not None):
            esito = DA_REGISTRARE if prova else REGISTRATO
        esiti.append({"mese": mese, "esito": esito,
                      "presenti": r.presenti, "attesi": r.attesi, "totale": float(r.totale), "rettificati": rettificati,
                      "conservati": conservati, "passo": passo_mese,
                      "avviso": "le misure quartorarie sostituiscono quelle orarie" if da_capo and passo < p_vecchio else avviso})  # fmt: skip
        if prova:
            continue
        valori = {"passo_minuti": passo_mese, "sede_id": punto.sede_id, "impianto_id": punto.impianto_id, "intervalli_attesi": r.attesi,
                  "intervalli_presenti": r.presenti, "totale": r.totale, "massimo": r.massimo, "massimo_il": r.massimo_il,
                  "f1": r.fasce["F1"], "f2": r.fasce["F2"], "f3": r.fasce["F3"], "impronta": impronta}  # fmt: skip
        if riga is None:
            await scrittura.inserisci(sessione, Curva, utente, {
                "codice": punto.codice, "grandezza": grandezza, "mese": mese, "fonte": fonte,
                "aggiornato_il": datetime.now().replace(microsecond=0), **valori})  # fmt: skip
        else:
            if riga.impronta != impronta:
                valori["aggiornato_il"] = datetime.now().replace(microsecond=0)
            # la fonte del mese è quella che prevale fra quelle che l'hanno scritto, o il file confermato a mano
            if (cambiata and not (prevale and not sostituisci)) or FO.posto(fonti, fonte) < FO.posto(fonti, archiviata):
                valori["fonte"] = fonte
            for k, v in valori.items():
                setattr(riga, k, v)
            riga.valido_al = None
            scrittura.segna_modifica(riga, utente)
    await sessione.flush()
    return esiti


def copertura(righe: Iterable[Curva], dal: str, al: str) -> list[dict[str, Any]]:
    """Stato di ogni mese da `dal` ad `al`: completo, incompleto o mancante."""
    per_mese = {r.mese: r for r in righe}
    uscita = []
    for m in CD.mesi_tra(dal, al):
        r = per_mese.get(m)
        if r is None:
            uscita.append({"mese": m, "stato": "mancante"})
            continue
        uscita.append({"mese": m, "stato": "completo" if r.intervalli_presenti >= r.intervalli_attesi else "incompleto",
                       "presenti": r.intervalli_presenti, "attesi": r.intervalli_attesi, "totale": float(r.totale),
                       "massimo": float(r.massimo) if r.massimo is not None else None, "passo": r.passo_minuti,
                       "potenza": float(r.massimo) * 60 / r.passo_minuti if r.massimo is not None else None,
                       "massimo_il": r.massimo_il.isoformat(timespec="minutes") if r.massimo_il else None,
                       "f1": float(r.f1), "f2": float(r.f2), "f3": float(r.f3), "fonte": r.fonte,
                       "aggiornato_il": r.aggiornato_il.isoformat(timespec="minutes")})  # fmt: skip
    return uscita


def ultimo_mese_chiuso(oggi: date | None = None) -> str:
    return CD.sposta_mese(f"{oggi or date.today():%Y-%m}", -1)


# --------------------------------------------------------------------------- scheda della sede

async def scheda_sede(sessione, sede) -> list[Sezione]:
    """Ultime curve della sede e buchi degli ultimi 12 mesi chiusi. Senza curve in archivio, nessuna sezione."""
    righe = (await sessione.scalars(select(Curva).where(Curva.sede_id == sede.id, Curva.valido_al.is_(None))
                                    .order_by(Curva.codice, Curva.grandezza, Curva.mese))).all()  # fmt: skip
    if not righe:
        return []
    gruppi: dict[tuple[str, str], list[Curva]] = {}
    for r in righe:
        gruppi.setdefault((r.codice, r.grandezza), []).append(r)
    al = ultimo_mese_chiuso()
    tabella, buchi = [], 0
    for (codice, grandezza), rr in gruppi.items():
        stati = [x["stato"] for x in copertura(rr, CD.sposta_mese(al, 1 - MESI_ATTESI), al)]
        n = sum(s != "completo" for s in stati)
        buchi += n
        nome, unita = CD.GRANDEZZE[grandezza]
        tabella.append([codice, nome, rr[-1].mese, f"{_it(rr[-1].totale)} {unita}", n or "nessuno"])
    return [Sezione("Curve di carico", "curve", "attenzione" if buchi else "ok",
                    f"{buchi} mesi mancanti o incompleti negli ultimi {MESI_ATTESI}" if buchi else None,
                    colonne=["Punto", "Grandezza", "Ultimo mese", "Totale del mese", "Mesi con buchi"], righe=tabella)]  # fmt: skip


def _it(v: Decimal) -> str:
    from common.energia.registro import testo

    return testo(v)
