"""Copia locale dei contratti dell'ente dagli open data di ANAC (la chiama il worker, worker/src/anac.py).

Il primo giro parte SOLO da «Aggiorna ora» (circa 6,5 GB da leggere, un file alla volta, nessun file resta sul
disco). Poi, ogni tre notti, si chiedono ad ANAC data e dimensione dei file e si leggono solo quelli nuovi o
cambiati (ANAC pubblica a inizio mese). Ogni file si salva da solo: se il giro si interrompe, il successivo
riprende da dove era arrivato; un file che non si legge non ferma gli altri e si riprova la notte dopo.

Lo stesso CIG compare in più file: vale il dato del file più recente. Nessuna riga si cancella.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from common.anac import lettura as L
from common.anac import modelli as M
from common.archivi.anac import norma_cf
from common.models import Ente
from common.patrimonio import allinea

log = logging.getLogger("anac")

BLOCCO = 500  # CIG per lettura/scrittura del database
GIORNI_CONTROLLO = 3  # circa 400 richieste per controllo: ANAC aggiorna una volta al mese
SCADUTO = timedelta(hours=12)  # un giro «in corso» da più tempo si è interrotto (worker riavviato)


@dataclass
class Esito:
    enti: int = 0
    file: int = 0
    righe: int = 0
    errori: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- conversioni

def numero(v: Any) -> Decimal | None:
    try:
        n = Decimal(str(v).strip().replace(",", ".")) if v not in (None, "") else None
    except InvalidOperation:
        return None
    return n.quantize(Decimal("0.01")) if n is not None and abs(n) < Decimal("1e13") else None


def giorno(v: Any) -> date | None:
    """Data ISO plausibile (ANAC pubblica anche anni come 0202 o 2099)."""
    try:
        d = date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None
    return d if 2000 <= d.year <= 2090 else None


def _taglia(v: str | None, n: int) -> str | None:
    return (v or "").strip()[:n] or None


def voce_cig(r: dict[str, str], smartcig: bool) -> dict[str, Any]:
    data = giorno(r.get("data_comunicazione" if smartcig else "data_pubblicazione"))
    anno = r.get("anno_comunicazione" if smartcig else "anno_pubblicazione") or ""
    cpv = r.get("cod_cpv") or ""
    usati = {"cig", "oggetto_lotto", "oggetto_gara", "cod_cpv", "descrizione_cpv", "flag_prevalente"}
    return {
        "cig": r["cig"].upper(), "smartcig": smartcig,
        "anno": int(anno) if anno.isdigit() else (data.year if data else None), "data_pubblicazione": data,
        "oggetto": r.get("oggetto_lotto") or r.get("oggetto_gara") or None, "oggetto_gara": r.get("oggetto_gara") or None,
        "natura": _taglia(r.get("oggetto_principale_contratto"), 30), "importo": numero(r.get("importo_lotto")),
        "importo_sicurezza": numero(r.get("importo_sicurezza")), "procedura": _taglia(r.get("tipo_scelta_contraente"), 200),
        "stato": _taglia(r.get("stato"), 60), "esito": _taglia(r.get("esito"), 100),
        "centro_costo": _taglia(r.get("denominazione_centro_costo"), 255), "numero_gara": _taglia(r.get("numero_gara"), 40),
        "cig_accordo_quadro": _taglia(r.get("cig_accordo_quadro"), 10),
        "cpv": _taglia(cpv, 12) if not cpv.startswith("99999999") else None, "cui": _taglia(r.get("cui_programma"), 40),
        "pnrr": (r["flag_pnrr_pnc"] == "1") if r.get("flag_pnrr_pnc") else None,
        "dati": {k: v for k, v in r.items() if v and k not in usati},
    }  # fmt: skip


def raccogli_cig(righe: Iterable[dict[str, str]], smartcig: bool) -> dict[str, dict[str, Any]]:
    """Una voce per CIG: ANAC ripete la riga per ogni CPV, si tiene il prevalente e l'elenco di tutti."""
    trovati: dict[str, dict[str, Any]] = {}
    for r in righe:
        if not re.fullmatch(r"[0-9A-Z]{10}", (r.get("cig") or "").upper()):
            continue
        v = voce_cig(r, smartcig)
        prima = trovati.get(v["cig"])
        elenco = prima["dati"].get("cpv", []) if prima else []
        codice = {"codice": r.get("cod_cpv"), "descrizione": r.get("descrizione_cpv") or None}
        if codice["codice"] and codice not in elenco:
            elenco = [*elenco, codice]
        if prima is None or r.get("flag_prevalente") == "1":
            trovati[v["cig"]] = prima = v
        if elenco:
            prima["dati"]["cpv"] = elenco
    return trovati


def chiave_scheda(tipo: str, r: dict[str, str]) -> str:
    parti = [r.get(c) or "" for c in M.TIPI_SCHEDA[tipo]]
    return hashlib.sha1(json.dumps(parti, ensure_ascii=False).encode()).hexdigest()


# --------------------------------------------------------------------------- salvataggio

def _blocchi(voci: list, n: int = BLOCCO):
    for i in range(0, len(voci), n):
        yield voci[i:i + n]


def _vecchio(fonte: date | None, attuale: date | None) -> bool:
    return attuale is not None and (fonte is None or fonte < attuale)


async def salva_cig(db: AsyncSession, ente_id: str, voci: dict[str, dict], fonte: date | None) -> None:
    for blocco in _blocchi(sorted(voci)):
        esistenti = dict((await db.execute(select(M.AnacCig.cig, M.AnacCig.data_fonte).where(
            M.AnacCig.ente_id == ente_id, M.AnacCig.cig.in_(blocco)))).all())  # fmt: skip
        nuovi = [{"ente_id": ente_id, "data_fonte": fonte, **voci[c]} for c in blocco if c not in esistenti]
        if nuovi:
            await db.execute(insert(M.AnacCig), nuovi)
        for c in blocco:
            if c in esistenti and not _vecchio(fonte, esistenti[c]):
                await db.execute(update(M.AnacCig).where(M.AnacCig.ente_id == ente_id, M.AnacCig.cig == c)
                                 .values(data_fonte=fonte, **voci[c]))  # fmt: skip


async def salva_schede(db: AsyncSession, ente_id: str, tipo: str, righe: list[dict[str, str]], fonte: date | None) -> int:
    voci = {(r["cig"].upper(), chiave_scheda(tipo, r)): {k: v for k, v in r.items() if v and k != "cig"} for r in righe}
    per_cig: dict[str, list[str]] = {}
    for cig, chiave in voci:
        per_cig.setdefault(cig, []).append(chiave)
    for blocco in _blocchi(sorted(per_cig)):
        esistenti = {(c, k): (i, d) for i, c, k, d in (await db.execute(
            select(M.AnacScheda.id, M.AnacScheda.cig, M.AnacScheda.chiave, M.AnacScheda.data_fonte).where(
                M.AnacScheda.ente_id == ente_id, M.AnacScheda.tipo == tipo, M.AnacScheda.cig.in_(blocco)))).all()}  # fmt: skip
        nuove = []
        for cig in blocco:
            for chiave in per_cig[cig]:
                dati = voci[(cig, chiave)]
                gia = esistenti.get((cig, chiave))
                if gia is None:
                    nuove.append({"ente_id": ente_id, "cig": cig, "tipo": tipo, "chiave": chiave, "dati": dati,
                                  "data_fonte": fonte})  # fmt: skip
                elif not _vecchio(fonte, gia[1]):
                    await db.execute(update(M.AnacScheda).where(M.AnacScheda.id == gia[0])
                                     .values(dati=dati, data_fonte=fonte))  # fmt: skip
        if nuove:
            await db.execute(insert(M.AnacScheda), nuove)
    return len(voci)


# --------------------------------------------------------------------------- giro

def codice_fiscale(imp: M.AnacImpostazioni, ente: Ente) -> str:
    return norma_cf(imp.codice_fiscale or allinea.cf_predefinito(ente))


def dovuto(imp: M.AnacImpostazioni, adesso: datetime, ora: int) -> bool:
    """«Aggiorna ora», oppure il controllo periodico di notte. Prima del primo «Aggiorna ora» non parte nulla: la
    riga delle impostazioni può esistere già (codice fiscale salvato), ma `ultima_verifica` è vuota."""
    if not imp.attivo:
        return False
    if imp.in_corso_dal is not None:
        return adesso - imp.in_corso_dal > SCADUTO
    if imp.richiesto_il is not None:
        return True
    if imp.ultima_verifica is None or adesso.hour < ora:
        return False
    attesa = GIORNI_CONTROLLO if imp.esito == M.COMPLETATO else 1  # dopo un errore si riprova la notte dopo
    return (adesso.date() - imp.ultima_verifica.date()).days >= attesa


async def _imposta(sessioni: async_sessionmaker[AsyncSession], ente_id: str, **valori: Any) -> None:
    async with sessioni() as db:
        await db.execute(update(M.AnacImpostazioni).where(M.AnacImpostazioni.ente_id == ente_id).values(**valori))
        await db.commit()


async def _leggi_file(sessioni: async_sessionmaker[AsyncSession], ente_id: str, f: L.FileAnac, percorso: Path, cf: str,
                      altri_cig: set[str]) -> int:  # fmt: skip
    if f.dataset in (L.CIG, L.SMARTCIG):
        voci = await asyncio.to_thread(
            lambda: raccogli_cig(L.righe(percorso, "cf_amministrazione_appaltante", {cf}), f.dataset == L.SMARTCIG))
        async with sessioni() as db:
            await salva_cig(db, ente_id, voci, f.data)
            await _segna_file(db, ente_id, f, len(voci))
            await db.commit()
        return len(voci)
    async with sessioni() as db:
        dell_ente = set((await db.scalars(select(M.AnacCig.cig).where(M.AnacCig.ente_id == ente_id))).all())
    righe = await asyncio.to_thread(lambda: list(L.righe(percorso, "cig", dell_ente | altri_cig)))
    async with sessioni() as db:
        n = await salva_schede(db, ente_id, f.dataset, righe, f.data)
        await _segna_file(db, ente_id, f, n)
        await db.commit()
    return n


async def _segna_file(db: AsyncSession, ente_id: str, f: L.FileAnac, righe: int) -> None:
    riga = await db.scalar(select(M.AnacFile).where(M.AnacFile.ente_id == ente_id, M.AnacFile.nome == f.nome))
    if riga is None:
        riga = M.AnacFile(ente_id=ente_id, nome=f.nome, dataset=f.dataset)
        db.add(riga)
    riga.data_fonte, riga.byte, riga.righe, riga.letto_il = f.data, f.byte, righe, M.adesso()


async def aggiorna_ente(sessioni: async_sessionmaker[AsyncSession], ente_id: str, http: httpx.AsyncClient, *,
                        altri_cig: set[str] | None = None, cartella: str | None = None, pausa: float = 0.3,
                        adesso: Callable[[], datetime] = M.adesso) -> Esito:  # fmt: skip
    """[altri_cig]: CIG dei contratti di AURA, di cui si tengono le schede anche se mancano dall'anagrafica di
    ANAC (succede con i micro-affidamenti)."""
    esito = Esito(enti=1)
    async with sessioni() as db:
        imp = await M.impostazioni(db, ente_id, crea=True)
        cf = codice_fiscale(imp, await db.get(Ente, ente_id))
        dal = imp.dal_anno
        imp.in_corso_dal, imp.richiesto_il, imp.avanzamento = adesso(), None, "Controllo dei file pubblicati da ANAC"
        letti = {x.nome: (x.data_fonte, x.byte) for x in (await db.scalars(
            select(M.AnacFile).where(M.AnacFile.ente_id == ente_id))).all()}  # fmt: skip
        await db.commit()
    if not cf:
        messaggio = "Codice fiscale dell'ente non indicato (qui o in Amministrazione → Organizzazione → Profilo dell'ente)"
        await _imposta(sessioni, ente_id, in_corso_dal=None, avanzamento=None, esito=M.ERRORE, messaggio=messaggio,
                       ultima_verifica=adesso())  # fmt: skip
        esito.errori.append(messaggio)
        return esito

    da_leggere: list[L.FileAnac] = []
    dimensioni: dict[str, set[tuple]] = {}
    for f in L.candidati(dal, adesso().date()):
        try:
            trovato = await L.sonda(http, f)
        except (httpx.HTTPError, L.ErroreAnac, ValueError) as e:
            esito.errori.append(str(e) or type(e).__name__)
            if len(esito.errori) >= 5 and not da_leggere:
                break  # il portale non risponde: inutile insistere
            continue
        finally:
            await asyncio.sleep(pausa)
        if trovato is None:
            continue
        # gli aggiornamenti degli SmartCIG si ripetono identici ogni mese: stessa dimensione = già letto
        gemelli = dimensioni.setdefault(f.dataset, {b for n, (_d, b) in letti.items() if n.endswith(f"-{f.dataset}_csv")})
        ripetuto = f.dataset == L.SMARTCIG and "-" in f.nome and trovato.byte in gemelli
        if letti.get(f.nome) != (trovato.data, trovato.byte) and not ripetuto:
            da_leggere.append(trovato)
            if "-" in f.nome:
                gemelli.add(trovato.byte)

    for i, f in enumerate(da_leggere, 1):
        await _imposta(sessioni, ente_id, avanzamento=f"File {i} di {len(da_leggere)}: {f.nome} "
                                                      f"({(f.byte or 0) / 1e6:.0f} MB)"[:300])
        with tempfile.TemporaryDirectory(dir=cartella) as tmp:
            for tentativo in (1, 2):
                try:
                    percorso = await L.scarica(http, f, tmp)
                    esito.righe += await _leggi_file(sessioni, ente_id, f, percorso, cf, altri_cig or set())
                    esito.file += 1
                    break
                except (httpx.HTTPError, L.ErroreAnac, OSError, ValueError) as e:
                    if tentativo == 2:
                        esito.errori.append(f"{f.nome}: {e or type(e).__name__}")
                        log.warning("ANAC: file %s non letto: %s", f.nome, e)
                    await asyncio.sleep(pausa)

    if esito.errori:
        stato = M.PARZIALE if esito.file or letti else M.ERRORE
        messaggio = f"{len(esito.errori)} file non letti, si riprova la prossima notte: {'; '.join(esito.errori[:5])}"
    else:
        stato = M.COMPLETATO
        messaggio = f"{esito.file} file letti" if esito.file else "Nessun file nuovo da ANAC"
    valori: dict[str, Any] = {"ultimo_scaricamento": adesso()} if esito.file else {}
    await _imposta(sessioni, ente_id, in_corso_dal=None, avanzamento=None, esito=stato, messaggio=messaggio[:2000],
                   ultima_verifica=adesso(), **valori)  # fmt: skip
    return esito


async def giro(sessioni: async_sessionmaker[AsyncSession], *, ora: int = 4, http: httpx.AsyncClient | None = None,
               altri_cig: Callable[[str], Any] | None = None, cartella: str | None = None, pausa: float = 0.3,
               adesso: Callable[[], datetime] = M.adesso) -> Esito:  # fmt: skip
    """Giro degli enti a cui tocca; [altri_cig] dà i CIG dei contratti di AURA dato il codice dell'ente."""
    totale = Esito()
    async with sessioni() as db:
        righe = (await db.execute(select(M.AnacImpostazioni, Ente).join(Ente, Ente.id == M.AnacImpostazioni.ente_id)
                                  .where(Ente.attivo.is_(True)))).all()  # fmt: skip
        da_fare = [(e.id, e.codice) for imp, e in righe if dovuto(imp, adesso(), ora)]
    if not da_fare:
        return totale
    proprio = http is None
    http = http or httpx.AsyncClient(timeout=httpx.Timeout(60, read=300))
    try:
        for ente_id, codice in da_fare:
            altri = await altri_cig(codice) if altri_cig else set()
            e = await aggiorna_ente(sessioni, ente_id, http, altri_cig=altri, cartella=cartella, pausa=pausa, adesso=adesso)
            totale.enti += 1
            totale.file += e.file
            totale.righe += e.righe
            totale.errori += e.errori
    finally:
        if proprio:
            await http.aclose()
    return totale
