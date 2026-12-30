"""AURA – Energia (23/12/2026): scheda energetica di una sede (sezioni di ogni area, secondo i permessi) e
importazione dei fogli di calcolo dell'ufficio con anteprima e abbinamento delle sedi.

Le tabelle si leggono e si scrivono con la griglia di Patrimonio (/api/v1/patrimonio/<tabella>); le rotte proprie di
ogni area stanno in routers/energia_<area>.py. Registro delle aree: common/energia/registro.py.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from auth.gruppi import permesso, richiede_voce
from deps import db_dati, richiede_ente_dati, utente
from web import ErroreApi, allegato
from common import gruppi as G
from common.energia import importa as I
from common.energia import registro as R
from common.energia import tabelle_csv as TC
from common.energia.edifici import padiglioni_di, superficie_di
from common.energia.codici import CodiceSede, Sedi, ricorda
from common.dati_ente import scrittura
from common.dati_ente.modelli import Comune, Sede
from common.patrimonio import fogli as F
from common.patrimonio import sede_ambito as SA
from common.patrimonio import tabelle as T
from common.patrimonio.in_costruzione import segnata
from common.patrimonio.modelli import MODELLI

log = logging.getLogger("atti_api.energia")
bp = Blueprint("energia", __name__, url_prefix="/api/v1/energia")
MAX_ANTEPRIMA = 500
IMPIANTI = "energia_impianti"  # senza la sede vanno sulla sede di ambito, da associare in Autoproduzione
AMBITO_NOME = "Ambito {nome} – da associare"
AMBITO_NOTE = "Creata da AURA (Energia): impianti importati e non ancora associati a una sede"


@bp.get("/sedi/<int:sede_id>")
@richiede_voce("energia", "mostra")
async def scheda_sede(sede_id: int):
    """Scheda energetica della sede: solo le sezioni delle schede di Energia che l'utente può vedere."""
    richiede_ente_dati()
    s = db_dati()
    sede = (await s.scalars((await scrittura.seleziona(s, Sede)).where(Sede.id == sede_id))).first()
    if sede is None or sede.valido_al is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Sede non trovata")
    comune = await s.get(Comune, sede.comune_id) if sede.comune_id else None
    vedo: dict[str, bool] = {}
    sezioni = []
    for z in await R.scheda_sede(s, sede):
        if z.scheda not in vedo:
            vedo[z.scheda] = G.basta(await permesso(f"energia.{z.scheda}"), G.MOSTRA)
        if vedo[z.scheda]:
            sezioni.append(z.come_dict())
    mq, quale = superficie_di(sede)
    return {"sede": {"id": sede.id, "codice": sede.codice, "denominazione": sede.denominazione, "indirizzo": sede.indirizzo,
                     "in_costruzione": segnata(sede),
                     "comune": comune.denominazione if comune else None,
                     "superficie_mq": mq, "superficie_tipo": quale},
            "sezioni": sezioni}  # fmt: skip


def _importatori() -> list[I.Importatore]:
    return [x for a in R.aree() for x in getattr(a, "IMPORTATORI", [])] + TC.importatori()


@bp.get("/importa")
@richiede_voce("energia", "mostra")
async def importatori():
    """Importatori e tabelle di cui si può scaricare il modello CSV (con «Usa» sulla scheda)."""
    voci = {**TC.tabelle(), TC.CONSUMI: ("contatori", "Consumi")}
    return {"importatori": [{"codice": x.codice, "nome": x.nome, "scheda": x.scheda} for x in _importatori()],
            "modelli_csv": [{"tabella": t, "scheda": s, "nome": n} for t, (s, n) in sorted(voci.items(), key=lambda v: v[1][1])
                            if G.basta(await permesso(f"energia.{s}"), G.USA)]}  # fmt: skip


@bp.get("/importa/modello")
@richiede_voce("energia", "mostra")
async def modello_csv():
    """Modello vuoto del CSV di AURA per `tabella`: solo l'intestazione, più una riga con il nome della tabella."""
    tabella = request.args.get("tabella") or ""
    scheda = "contatori" if tabella == TC.CONSUMI else TC.tabelle().get(tabella, ("",))[0]
    if not scheda:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Tabella non importabile da CSV")
    if not G.basta(await permesso(f"energia.{scheda}"), G.USA):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Serve «Usa» sulla scheda corrispondente di Energia")
    titoli = TC.titoli(tabella)
    return allegato(F.scrivi("csv", titoli, [[tabella] + [None] * (len(titoli) - 1)]), F.FORMATI["csv"], f"{tabella}.csv")


@bp.post("/importa")
@richiede_voce("energia", "mostra")  # il permesso «usa» si controlla sulla scheda di ogni importatore riconosciuto
async def importa():
    """Carica un foglio di calcolo o un CSV (`file`): anteprima; con `conferma=1` salva. `abbinamenti` = JSON {riferimento:
    sede_id} scelti dall'utente (alla conferma si ricordano). Le righe senza sede o con errori non si salvano e
    restano elencate; quelle già presenti (stessa chiave) si aggiornano solo nelle colonne compilate del file, o con
    `solo_vuoti=1` solo nelle colonne vuote di AURA. Un impianto senza sede va sulla sede di ambito riconosciuta nel
    file o scelta in `ambiti` = JSON {riferimento: numero dell'ambito}."""
    richiede_ente_dati()
    f = request.files.get("file")
    if f is None or not f.filename:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli un file .xlsx, .xls o .csv")
    try:
        fogli = I.leggi_fogli(f.read(), f.filename)
    except Exception as e:  # noqa: BLE001 - file non leggibile come foglio di calcolo
        log.info("Importazione energia: file non leggibile (%s)", type(e).__name__)
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il file non si legge come foglio di calcolo .xlsx, .xls o .csv") from e
    trovati = [x for x in _importatori() if x.riconosce(fogli)]
    if not trovati:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessun foglio riconosciuto: le intestazioni non corrispondono a "
                        "nessuno dei tipi di file di Energia")  # fmt: skip
    ammessi = [x for x in trovati if G.basta(await permesso(f"energia.{x.scheda}"), G.USA)]
    if not ammessi:
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Per importare questo file serve «Usa» sulla scheda corrispondente di Energia")
    scelti, scelti_ambiti = _scelte("abbinamenti", "id della sede"), _scelte("ambiti", "numero dell'ambito")
    conferma = request.form.get("conferma") == "1"
    s = db_dati()
    giro = Giro(await Sedi.carica(s, scelti), await SA.Ambiti.carica(s), scelti_ambiti, conferma,
                request.form.get("solo_vuoti") == "1")  # fmt: skip
    ambiti = [{"numero": a.numero, "nome": a.nome} for a in giro.ambiti.ambiti]
    esiti, conteggi = [], {"nuove": 0, "aggiornate": 0, "invariate": 0, "senza_sede": 0, "errori": 0}
    codici_nuovi = False
    for imp in ammessi:
        for r in imp.leggi(fogli):
            if conferma and r.tabella != CodiceSede.__tablename__ and codici_nuovi:
                giro.sedi, codici_nuovi = await Sedi.carica(s, scelti), False  # i codici vecchi dello stesso file valgono subito
            esito = await _riga(s, giro, r)
            codici_nuovi = codici_nuovi or (r.tabella == CodiceSede.__tablename__ and esito["esito"] in ("nuove", "aggiornate"))
            conteggi[esito["esito"]] += 1
            esiti.append({"importatore": imp.codice, **esito})
    if conferma:
        for rif, sede_id in scelti.items():
            await ricorda(s, rif, sede_id, utente().username)
        await s.commit()
    else:
        await s.rollback()
    if len(esiti) > MAX_ANTEPRIMA:  # le righe da controllare non restano fuori dall'anteprima
        esiti.sort(key=lambda x: x["esito"] != "errori" and not x["avvisi"])
    return {"importatori": [{"codice": x.codice, "nome": x.nome} for x in ammessi],
            "conteggi": {**conteggi, "da_associare": giro.da_associare, "campi_tenuti": giro.campi_tenuti},
            "righe": esiti[:MAX_ANTEPRIMA], "totale": len(esiti), "sedi_mancanti": list(giro.mancanti.values()),
            "ambiti": ambiti, "applicata": conferma}  # fmt: skip


def _scelte(campo: str, cosa: str) -> dict[str, int]:
    try:
        return {str(k): int(v) for k, v in json.loads(request.form.get(campo) or "{}").items() if v}
    except (ValueError, TypeError, AttributeError) as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{campo}: JSON {{riferimento: {cosa}}}") from e


@dataclass
class Giro:
    """Dati di una richiesta di importazione, uguali per tutte le righe."""

    sedi: Sedi
    ambiti: SA.Ambiti
    scelti_ambiti: dict[str, int]
    conferma: bool
    solo_vuoti: bool
    mancanti: dict[str, dict] = field(default_factory=dict)
    da_associare: int = 0
    campi_tenuti: int = 0

    padiglioni: dict[int, dict[str, int]] = field(default_factory=dict)

    async def padiglione(self, s, sede_id: int, testo: str) -> int | None:
        """Padiglione della sede con questo codice (anche solo i 3 caratteri finali) o nome."""
        if sede_id not in self.padiglioni:
            voci: dict[str, int] = {}
            for p in await padiglioni_di(s, sede_id):
                for k in (p.codice, p.codice[-3:], p.nome):
                    if k:
                        voci.setdefault(I.norma(k), p.id)
            self.padiglioni[sede_id] = voci
        return self.padiglioni[sede_id].get(I.norma(testo))

    def manca(self, rif: Any, impianto: bool = False, ambito=None) -> None:
        m = self.mancanti.setdefault(str(rif), {"riferimento": str(rif), "righe": 0, "proposte": self.sedi.proposte(rif),
                                                "ambito": None, "ambiti_ammessi": False})  # fmt: skip
        m["righe"] += 1
        m["ambiti_ammessi"] = m["ambiti_ammessi"] or impianto
        if ambito is not None:
            m["ambito"] = {"numero": ambito.numero, "nome": ambito.nome}


async def _riga(s, giro: Giro, r: I.RigaImportata) -> dict:
    """Controlla e (alla conferma) salva una riga; gli errori non fermano le altre."""
    base = {"tabella": r.tabella, "origine": r.origine, "avvisi": list(r.avvisi)}
    grezzi = dict(r.valori)
    valori: dict = {}
    rif = grezzi.pop("sede_codice", None)
    sede_id = giro.sedi.id(rif) if rif not in (None, "") else None
    padiglione = grezzi.pop("padiglione_codice", None)
    if padiglione and sede_id is not None:
        if (p := await giro.padiglione(s, sede_id, padiglione)) is not None:
            valori["padiglione_id"] = p
        else:
            base["avvisi"].append(f"Padiglione «{padiglione}» non trovato in questa sede (Patrimonio → Padiglioni): importata senza padiglione")
    if r.tabella == IMPIANTI:
        grezzi["riferimento_sede"] = str(rif)[:200] if rif else None
    elif rif not in (None, ""):
        if sede_id is None:
            giro.manca(rif)
            return {**base, "esito": "senza_sede", "messaggio": f"Sede «{rif}» da abbinare"}
        valori["sede_id"] = sede_id
    modello = MODELLI[r.tabella]
    ambito = None
    try:
        for campo, v in grezzi.items():
            if v is not None:
                valori[campo] = T.converti(r.tabella, campo, v)
        q = select(modello).where(modello.valido_al.is_(None))
        for c in r.chiave:
            q = q.where(getattr(modello, c) == valori.get(c) if valori.get(c) is not None else getattr(modello, c).is_(None))
        attuale = (await s.scalars(q.limit(1))).first()
        if r.tabella == IMPIANTI:
            sede_id, ambito = _sede_impianto(giro, r, rif, sede_id, attuale)
            if ambito is not None:
                giro.da_associare += 1
                if rif:
                    giro.manca(rif, True, ambito)
                if giro.conferma and sede_id is None:
                    async with s.begin_nested():
                        sede_id = await SA.sede_ambito(s, ambito.numero, utente().username, giro.sedi.sedi, giro.ambiti.ambiti,
                                                       denominazione=AMBITO_NOME, note=AMBITO_NOTE)  # fmt: skip
                    giro.sedi.di_ambito[sede_id] = ambito.numero
                base["avvisi"].append(f"Sede da associare: per ora sulla sede di ambito {SA.codice_ambito(ambito.numero)} ({ambito.nome})")
                if (altro := giro.ambiti.da_colonna(r.ambito)) and altro is not ambito and str(rif) not in giro.scelti_ambiti:
                    base["avvisi"].append(f"La colonna Ambito del file dice «{r.ambito}», il luogo è nell'ambito {ambito.nome}: controlla")
            elif sede_id is None and rif:
                giro.manca(rif, True)
                return {**base, "esito": "senza_sede", "messaggio": f"Sede «{rif}» da abbinare: scegli la sede o almeno l'ambito"}
            if sede_id is not None:
                valori["sede_id"] = sede_id
        if attuale is not None:
            diversi = {k: v for k, v in valori.items() if T.serializza(getattr(attuale, k)) != T.serializza(v)}
            if giro.solo_vuoti:  # le colonne compilate restano; la sede di ambito vale come vuota
                tenuti = [k for k in diversi if getattr(attuale, k) not in (None, "")
                          and not (k == "sede_id" and attuale.sede_id in giro.sedi.di_ambito)]  # fmt: skip
                giro.campi_tenuti += len(tenuti)
                diversi = {k: v for k, v in diversi.items() if k not in tenuti}
            if not diversi:
                return {**base, "esito": "invariate", "etichetta": T.etichetta(r.tabella, attuale)}
            if giro.conferma:
                async with s.begin_nested():
                    diversi = await R.prepara(s, r.tabella, diversi, attuale)
                    for k, v in diversi.items():
                        setattr(attuale, k, v)
                    scrittura.segna_modifica(attuale, utente().username)
                    await s.flush()
                    await R.dopo(s, r.tabella, attuale)
            return {**base, "esito": "aggiornate", "etichetta": T.etichetta(r.tabella, attuale), "campi": sorted(diversi)}
        obbligatori = [c["etichetta"] for c in T.descrivi(r.tabella) if c["obbligatoria"] and valori.get(c["campo"]) in (None, "")
                       and not (c["campo"] == "sede_id" and ambito is not None)]  # fmt: skip
        if obbligatori:
            return {**base, "esito": "errori", "messaggio": f"Manca: {', '.join(obbligatori)}"}
        if giro.conferma:
            async with s.begin_nested():
                valori = await R.prepara(s, r.tabella, valori, None)
                nuovo = await scrittura.inserisci(s, modello, utente().username, valori)
                await s.flush()
                await R.dopo(s, r.tabella, await s.get(modello, nuovo))
        return {**base, "esito": "nuove", "etichetta": " · ".join(R.testo(valori.get(c)) for c in r.chiave if c != "sede_id")}
    except (T.ValoreNonValido, R.RegolaViolata) as e:
        return {**base, "esito": "errori", "messaggio": str(e)}
    except DBAPIError as e:
        return {**base, "esito": "errori", "messaggio": f"Il database ha rifiutato la riga: {type(e.orig).__name__}"}


def _sede_impianto(giro: Giro, r: I.RigaImportata, rif, sede_id: int | None, attuale) -> tuple[int | None, Any]:
    """(sede, ambito): l'ambito c'è solo se l'impianto resta da associare. Un impianto già su una sede vera ci rimane:
    lo sposta solo un codice di sede scritto nel file, non un nome di luogo, che può valere per più sedi."""
    di_ambito = giro.sedi.di_ambito
    if sede_id is not None and sede_id not in di_ambito and str(rif).strip().upper() in giro.sedi.per_codice:
        return sede_id, None
    if attuale is not None and attuale.sede_id not in di_ambito:
        return attuale.sede_id, None
    if sede_id is not None and sede_id not in di_ambito:
        return sede_id, None
    ora = attuale.sede_id if attuale is not None else sede_id
    numero = giro.scelti_ambiti.get(str(rif)) or di_ambito.get(ora)
    ambito = giro.ambiti.per_numero.get(numero) if numero else giro.ambiti.riconosci(r.luoghi, r.ambito)
    if ambito is None:
        return None, None
    return next((i for i, n in di_ambito.items() if n == ambito.numero), None), ambito
