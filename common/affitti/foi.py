"""Affitti – indice FOI automatico (24/12/2026): la variazione annua senza tabacchi si legge dall'API dell'ISTAT con il server MCP
di onData «istat_mcp_server» (MIT), configurato in Archivi → Server MCP (codice `istat`, servizio mcp-istat).

Il worker controlla ogni giorno se manca il mese che dovrebbe essere già pubblicato, oppure subito con «Aggiorna da ISTAT».
Si aggiungono solo i mesi che mancano: un valore diverso da quello inserito si segnala, non si sovrascrive.
Escono dall'ente solo i codici della serie e il periodo, nessun dato dell'ente.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import select

from common import mcp_client
from common.affitti.impostazioni import impostazioni
from common.affitti.modelli import IndiceFoi
from common.archivi.modelli import ServerMcp
from common.models import StrumentoMcp
from common.dati_ente import scrittura

CODICE_SERVER = "istat"
OK, ERRORE, IN_CORSO = "OK", "ERRORE", "IN_CORSO"
GIORNO_USCITA = 17  # l'ISTAT pubblica il FOI definitivo verso metà del mese dopo
TIMEOUT = 240.0  # il server MCP rispetta il limite dell'ISTAT: la prima richiesta dura anche un minuto e mezzo
PRIMO_MESE = (2026, 1)  # la serie in base 2025 comincia qui; i mesi prima sono fra i dati iniziali
UTENTE = "istat"

# FOI, base 2025: mensile, Italia, variazione % sullo stesso mese dell'anno prima, indice generale senza tabacchi
FLUSSO = "169_748_DF_DCSP_FOI1B2025_1"
SERIE = {"FREQ": "M", "REF_AREA": "IT", "DATA_TYPE": "101", "MEASURE": "7", "ECOICOP_2": "00ST"}

Mesi = Mapping[tuple[int, int], Decimal]


class FoiNonDisponibile(Exception):
    """Messaggio da mostrare: perché l'indice non si è aggiornato."""


def mese_atteso(oggi: date) -> tuple[int, int]:
    """L'ultimo mese che dovrebbe essere già pubblicato."""
    n = oggi.year * 12 + oggi.month - 1 - (1 if oggi.day >= GIORNO_USCITA else 2)
    return n // 12, n % 12 + 1


def leggi(testo: str) -> dict[tuple[int, int], Decimal]:
    """La tabella del server (colonne separate da tabulazioni, poi una riga «---» e le note): solo le righe della [SERIE]."""
    uscita: dict[tuple[int, int], Decimal] = {}
    colonne: list[str] | None = None
    for riga in testo.splitlines():
        celle = [c.strip() for c in riga.split("\t")]
        if colonne is None:
            if "TIME_PERIOD" in celle and "OBS_VALUE" in celle:
                colonne = celle
            continue
        if len(celle) != len(colonne):
            break
        r = dict(zip(colonne, celle))
        if any(r.get(k, v) != v for k, v in SERIE.items()) or not r["OBS_VALUE"]:
            continue
        try:
            anno, mese = (int(x) for x in r["TIME_PERIOD"].split("-"))
            valore = Decimal(r["OBS_VALUE"])
        except (ValueError, InvalidOperation) as e:
            raise FoiNonDisponibile(f"Risposta dell'ISTAT non leggibile: {riga[:120]}") from e
        if not 1 <= mese <= 12 or not valore.is_finite() or abs(valore) > 100:
            raise FoiNonDisponibile(f"Valore dell'ISTAT non plausibile: {riga[:120]}")
        uscita[(anno, mese)] = valore
    if not uscita:
        raise FoiNonDisponibile(f"Nessun indice nella risposta del server MCP ISTAT: {testo.strip()[:200] or 'vuota'}")
    return uscita


async def scarica(db, ente_id: str, settings, oggi: date, http: httpx.AsyncClient | None = None) -> dict[tuple[int, int], Decimal]:
    server = await db.scalar(select(ServerMcp).where(ServerMcp.codice == CODICE_SERVER))
    if server is None or not server.attivo or not server.url:
        raise FoiNonDisponibile("Il server MCP «ISTAT» non è attivo in Archivi → Server MCP")
    argomenti = {"id_dataflow": FLUSSO, "dimension_filters": {k: [v] for k, v in SERIE.items()},
                 "start_period": f"{PRIMO_MESE[0]}-{PRIMO_MESE[1]:02d}", "end_period": f"{oggi.year}-{oggi.month:02d}"}  # fmt: skip
    # il server non dichiara che i suoi strumenti sono di sola lettura, perciò AURA li classifica «scrittura»: `get_data` legge e
    # basta (codice controllato, versione fissata nel Dockerfile). Si rispetta solo la scelta di disattivarlo.
    if (await db.scalars(select(StrumentoMcp.id).where(StrumentoMcp.ente_id == ente_id, StrumentoMcp.server_id == server.id,
                                                       StrumentoMcp.nome == "get_data", StrumentoMcp.attivo.is_(False)))).first():  # fmt: skip
        raise FoiNonDisponibile("Lo strumento «get_data» del server MCP «ISTAT» è disattivato in Archivi → Server MCP")
    intestazioni = mcp_client.intestazioni(server.intestazione, server.segreto_cifrato, getattr(settings, "chiave_cifratura", "") or "")
    try:
        async with mcp_client.Connessione(server.url, intestazioni, http=http, timeout=TIMEOUT) as c:
            dati = await c.chiama("get_data", argomenti)
    except (mcp_client.ErroreMcp, httpx.HTTPError) as e:
        raise FoiNonDisponibile(f"Il server MCP «ISTAT» non risponde: {str(e)[:300] or type(e).__name__}") from e
    return leggi(str(dati.get("testo") or ""))


def confronta(presenti: Mesi, letti: Mesi) -> tuple[list[tuple[int, int]], list[str]]:
    """(mesi da aggiungere, differenze da segnalare)."""
    nuovi = sorted(k for k in letti if k not in presenti)
    diversi = [f"{m:02d}/{a}: in AURA {_it(presenti[(a, m)])}%, ISTAT {_it(v)}%" for (a, m), v in sorted(letti.items())
               if (a, m) in presenti and Decimal(str(presenti[(a, m)])) != v]  # fmt: skip
    return nuovi, diversi


def _it(v) -> str:
    return f"{float(v):g}".replace(".", ",")


async def presenti(dbn) -> dict[tuple[int, int], Decimal]:
    return {(a, m): v for a, m, v in (await dbn.execute(select(IndiceFoi.anno, IndiceFoi.mese, IndiceFoi.variazione).where(IndiceFoi.valido_al.is_(None)))).all()}


async def aggiorna(db, dbn, ente_id: str, settings, adesso: datetime, http: httpx.AsyncClient | None = None) -> str:
    """Legge l'ISTAT, aggiunge i mesi che mancano e scrive l'esito nelle impostazioni. Conferma le due sessioni."""
    i = await impostazioni(db, ente_id, crea=True)
    i.foi_richiesto, i.foi_ultimo, i.foi_esito = None, adesso, IN_CORSO
    await db.commit()  # la lettura può durare un minuto: nessuna transazione aperta, e nessun altro giro uguale
    try:
        letti = await scarica(db, ente_id, settings, adesso.date(), http)
        ci_sono = await presenti(dbn)
        nuovi, diversi = confronta(ci_sono, letti)
        for a, m in nuovi:
            await scrittura.inserisci(dbn, IndiceFoi, UTENTE, {"anno": a, "mese": m, "variazione": letti[(a, m)]})
        await dbn.commit()
        ultimo = max(letti)
        esito, messaggio = OK, (f"Aggiunti: {', '.join(f'{m:02d}/{a}' for a, m in nuovi)}." if nuovi else "Nessun mese nuovo.") + (
            f" Ultimo mese pubblicato: {ultimo[1]:02d}/{ultimo[0]} ({_it(letti[ultimo])}%).") + (
            f" Valori diversi, da controllare: {'; '.join(diversi)}." if diversi else "")  # fmt: skip
    except FoiNonDisponibile as e:
        esito, messaggio = ERRORE, str(e)
    i = await impostazioni(db, ente_id, crea=True)
    i.foi_esito, i.foi_messaggio = esito, messaggio
    await db.commit()
    return esito


async def da_fare(db, dbn, ente_id: str, adesso: datetime) -> bool:
    """Subito se richiesto; altrimenti una volta al giorno, dalle 8, finché manca il mese atteso. Gli errori si ritentano ogni sei ore."""
    i = await impostazioni(db, ente_id)
    if i is not None and i.foi_richiesto is not None:
        return True
    ore = (adesso - i.foi_ultimo).total_seconds() / 3600 if i is not None and i.foi_ultimo else 1000
    if adesso.hour < 8 or ore < (6 if i is not None and i.foi_esito == ERRORE else 20):
        return False
    return mese_atteso(adesso.date()) not in await presenti(dbn)
