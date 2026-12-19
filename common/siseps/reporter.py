"""Client del servizio JSON di ReportER (Regione Emilia-Romagna), la reportistica di SISEPS.

Verificato il 19/12/2026 (nessuna chiave, nessun login: è il servizio che usa la pagina pubblica
https://reporter.regione.emilia-romagna.it/ReportER):

    GET  {base}/stats/flows/{flusso}/macroscopes/{m}/scopes/{s}/tabs/{t}
         descrizione del report: filtri con i valori ammessi (anni, regime...), variabili di riga e colonna
    POST {base}/stats/report/TABLE
         il report: {flowId, macroScopeId, scopeId, tabId, activeFilterList, selectedRowVariable,
         selectedColumnVariable, selectedAnalysisVariables, rowDrillStatus...}; risposta con la tabella
         (righe anche gerarchiche, colonne, celle come testo «1.012», «.» = nessun valore) e i metadati
         (`lastUpdateDate`, la data dell'ultimo caricamento dei dati, e le note)
    GET  {base}/viewer/ViewerWizard?id=1002     filtri dell'anagrafe «Ospedali» (aziende con codice, distretti)
    POST {base}/viewer/ViewerResult?id=1002     ospedali (stabilimenti) con indirizzo, tipo, reparti

`base` = https://reporter.regione.emilia-romagna.it/ReportERHomeService/methods (SISEPS_URL). Il servizio
non dà ETag né Last-Modified: le variazioni si riconoscono dalla data `lastUpdateDate` dei metadati e
dall'impronta dei dati a livello di azienda (common/siseps/aggiorna.py).

Report usati (codici del catalogo di ReportER, STATS-flusso-macroambito-ambito-scheda):
- STATS-13-1-1-1 «Posti Letto per Bilancio Annuale» (Anagrafe strutture): posti letto al 31/12 di ogni anno,
  per l'anno in corso all'ultimo giorno dell'ultimo mese; pubblici (compresi quelli a pagamento) e privati
  accreditati (solo accreditati); esclusi OBI e nido. Righe fino a presidio → stabilimento → disciplina
  (variabile «Presidio, stabilimento e disciplina»), colonne per regime (day hospital, ordinario, day surgery).
- STATS-10-2-1-2 «Giornate» e STATS-10-2-1-1 «Dimessi» (banca dati SDO): per anno di dimissione (l'anno in
  corso è provvisorio), gerarchia area vasta → azienda → presidio → stabilimento → disciplina di dimissione,
  colonne degenza ordinaria e day hospital (in day hospital le «giornate» sono accessi). Esclusi i neonati sani.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any

import httpx

BASE = "https://reporter.regione.emilia-romagna.it/ReportERHomeService/methods"
AGENTE = "AURA-siseps/1.0 (ufficio tecnico; copia dei dati pubblici di ReportER)"
OSPEDALI = 1002  # anagrafe «Ospedali» (viewer)
TUTTI = "-5"  # valore «Tutti» dei filtri
TOTALE = "TOTALE"
TENTATIVI_VUOTA = 2  # nuovi tentativi quando ReportER risponde con una tabella vuota


class ErroreReporter(Exception):
    """ReportER non raggiungibile o risposta inattesa."""


@dataclass(frozen=True)
class Sorgente:
    fonte: str
    flusso: int
    macroambito: int
    ambito: int
    scheda: int
    filtro_anno: str  # nome del filtro dell'anno
    righe: str  # variabile di riga
    colonne: str  # variabile di colonna
    analisi: str  # variabile di analisi
    livello_azienda: int  # livello dell'azienda nella gerarchia di riga

    @property
    def codice(self) -> str:
        return f"STATS-{self.flusso}-{self.macroambito}-{self.ambito}-{self.scheda}"


POSTI_LETTO = Sorgente("posti_letto", 13, 1, 1, 1, "Data rilevazione", "Gerarchia di erogazione",
                       "Regime di ricovero", "Posti letto", 0)  # fmt: skip
GIORNATE = Sorgente("giornate", 10, 2, 1, 2, "Anno di dimissione", "Gerarchia di ricovero",
                    "Regime di ricovero", "Giornate-Accessi", 1)  # fmt: skip
DIMESSI = Sorgente("dimessi", 10, 2, 1, 1, "Anno di dimissione", "Gerarchia di ricovero",
                   "Regime di ricovero", "Dimessi", 1)  # fmt: skip
# righe gerarchiche presidio → stabilimento → disciplina dei posti letto (tutta la regione, una chiamata)
RIGHE_PL_DETTAGLIO = "Presidio, stabilimento e disciplina"
# livelli della gerarchia delle SDO sotto l'azienda
LIVELLI_SDO = ("Presidio di ricovero", "Stabilimento di ricovero", "Disciplina di dimissione")
LIVELLI_PL = ("Presidio di erogazione", "Stabilimento di erogazione")


# --------------------------------------------------------------------------- lettura dei valori

def numero(valore: Any) -> int:
    """Cella di ReportER → intero: «1.012» → 1012, «.» o vuoto → 0 (nessun valore)."""
    if valore is None:
        return 0
    if isinstance(valore, int | float):
        return int(valore)
    testo = str(valore).strip().replace(".", "").replace("\u00a0", "").replace(" ", "")
    if not testo or testo in ("-",):
        return 0
    testo = testo.split(",")[0]  # decimali (non usati dai conteggi)
    try:
        return int(testo)
    except ValueError:
        return 0


_DISCIPLINA = re.compile(r"^\s*(\d{2,3})\s*-\s*(.+?)\s*$")


def disciplina(etichetta: str) -> tuple[str, str]:
    """«008 - CARDIOLOGIA   » → («008», «CARDIOLOGIA»); senza codice: («», etichetta)."""
    m = _DISCIPLINA.match(etichetta or "")
    if m:
        return m.group(1).zfill(3), m.group(2)
    return "", (etichetta or "").strip()


def pulisci(testo: str | None) -> str:
    return re.sub(r"\s+", " ", (testo or "")).strip()


def anno_da_etichetta(valore: str, etichetta: str) -> int | None:
    m = re.search(r"(19|20)\d{2}", valore or "") or re.search(r"(19|20)\d{2}", etichetta or "")
    return int(m.group(0)) if m else None


def tabella(contenuto: dict[str, Any]) -> tuple[list[str], list[tuple[list[str], list[str]]]]:
    """Tabella di una risposta /report/TABLE: (colonne di valore, [(percorso delle righe, celle)]).
    Le righe gerarchiche (children) si appiattiscono: le celle corrispondono alle foglie, nell'ordine."""
    try:
        tab = contenuto["content"]["content"][0]
    except (KeyError, IndexError, TypeError) as e:
        raise ErroreReporter("Risposta di ReportER senza tabella") from e
    colonne = [pulisci(c.get("name")) for c in (tab.get("cols") or [])[1:]]
    foglie: list[list[str]] = []

    def visita(righe: list[dict[str, Any]], percorso: list[str]) -> None:
        for r in righe or []:
            nome = pulisci(r.get("name"))
            if r.get("children"):
                visita(r["children"], [*percorso, nome])
            else:
                foglie.append([*percorso, nome])

    visita(tab.get("rows") or [], [])
    dati = tab.get("data") or []
    if len(dati) != len(foglie):
        raise ErroreReporter(f"Tabella di ReportER incoerente: {len(foglie)} righe e {len(dati)} righe di dati")
    return colonne, list(zip(foglie, dati, strict=True))


def metadati(contenuto: dict[str, Any]) -> dict[str, Any]:
    return contenuto.get("metadata") or {}


def colonna(colonne: list[str], *nomi: str) -> int | None:
    norm = [c.upper().replace("-", " ") for c in colonne]
    for nome in nomi:
        n = nome.upper().replace("-", " ")
        if n in norm:
            return norm.index(n)
    return None


# --------------------------------------------------------------------------- client

class ClientReporter:
    """Chiamate al servizio JSON di ReportER, con una pausa tra l'una e l'altra (servizio pubblico)."""

    def __init__(self, http: httpx.AsyncClient | None = None, base: str = BASE, pausa: float = 0.3,
                 timeout: float = 90.0):  # fmt: skip
        self._proprio = http is None
        self.http = http or httpx.AsyncClient(timeout=timeout, headers={"User-Agent": AGENTE}, follow_redirects=True)
        self.base = (base or BASE).rstrip("/")
        self.pausa = pausa
        self.richieste = 0
        self.pausa_vuota = 3.0 if pausa else 0.0  # attesa prima di riprovare una tabella vuota
        self._schede: dict[str, dict[str, Any]] = {}

    async def chiudi(self) -> None:
        if self._proprio:
            await self.http.aclose()

    async def _json(self, metodo: str, url: str, **kw) -> dict[str, Any]:
        if self.richieste and self.pausa:
            await asyncio.sleep(self.pausa)
        self.richieste += 1
        try:
            r = await self.http.request(metodo, url, **kw)
        except httpx.HTTPError as e:
            raise ErroreReporter(f"ReportER non raggiungibile: {e.__class__.__name__}") from e
        if r.status_code >= 400:
            dettaglio = ""
            try:
                dettaglio = str(r.json().get("content") or "")[:200]
            except ValueError:
                pass
            raise ErroreReporter(f"ReportER: HTTP {r.status_code} {dettaglio}".strip())
        try:
            dati = r.json()
        except ValueError as e:
            raise ErroreReporter("ReportER: risposta non JSON") from e
        if not isinstance(dati, dict) or dati.get("status") not in (None, "OK"):
            raise ErroreReporter(f"ReportER: esito {dati.get('status') if isinstance(dati, dict) else '?'}")
        return dati

    async def scheda(self, s: Sorgente) -> dict[str, Any]:
        """Descrizione del report (filtri e valori ammessi), letta una volta per client."""
        if s.codice not in self._schede:
            url = f"{self.base}/stats/flows/{s.flusso}/macroscopes/{s.macroambito}/scopes/{s.ambito}/tabs/{s.scheda}"
            self._schede[s.codice] = (await self._json("GET", url)).get("content") or {}
        return self._schede[s.codice]

    async def anni(self, s: Sorgente) -> list[tuple[int, str, str]]:
        """Anni disponibili, dal più recente: (anno, valore del filtro, etichetta).
        Posti letto: etichetta = data di rilevazione (31/12/2025, 30/11/2026); SDO: «2026 (provvisorio)»."""
        filtro = next((f for f in (await self.scheda(s)).get("filterList") or [] if f.get("name") == s.filtro_anno), None)
        if filtro is None:
            raise ErroreReporter(f"ReportER: filtro «{s.filtro_anno}» non trovato in {s.codice}")
        risultato = []
        for v in filtro.get("values") or []:
            valore = str(v.get("value") or "").strip()
            if valore == TUTTI:
                continue
            anno = anno_da_etichetta(valore, v.get("label") or "")
            if anno:
                risultato.append((anno, valore, pulisci(v.get("label"))))
        return sorted(risultato, key=lambda x: x[0], reverse=True)

    async def _filtri(self, s: Sorgente, valore_anno: str) -> list[dict[str, Any]]:
        filtri = []
        for f in (await self.scheda(s)).get("filterList") or []:
            valori = f.get("values") or []
            if f.get("name") == s.filtro_anno:
                scelto = next((v for v in valori if str(v.get("value")).strip() == valore_anno), None)
                if scelto is None:
                    raise ErroreReporter(f"ReportER: anno {valore_anno} non disponibile in {s.codice}")
            else:
                scelto = next((v for v in valori if str(v.get("value")).strip() == TUTTI), valori[0] if valori else None)
            if scelto is None:
                continue
            filtri.append({"id": f["id"], "name": f["name"], "type": f.get("type") or "STANDARD",
                           "values": [{"value": scelto["value"], "label": scelto.get("label")}]})  # fmt: skip
        return filtri

    async def report(self, s: Sorgente, valore_anno: str, *, righe: str | None = None,
                     percorso: list[str] | None = None, livello: str | None = None) -> dict[str, Any]:  # fmt: skip
        """Report in tabella. Con [percorso] (valori dei livelli, dall'azienda in giù) scende nella
        gerarchia di riga fino a [livello] (nome del livello sotto l'ultimo valore)."""
        corpo: dict[str, Any] = {
            "macroareaId": 1, "flowId": s.flusso, "macroScopeId": s.macroambito, "scopeId": s.ambito,
            "tabId": s.scheda, "representationType": "TABLE", "activeFilterList": await self._filtri(s, valore_anno),
            "selectedPageVariable": None, "selectedRowVariable": righe or s.righe,
            "selectedColumnVariable": s.colonne, "selectedAnalysisVariables": [s.analisi],
            "pageDrillStatus": None, "rowDrillStatus": None, "columnDrillStatus": None, "saved": False,
        }  # fmt: skip
        if percorso:
            filtri = [{"livello": i} for i in range(s.livello_azienda)]
            # un valore None scende di livello senza filtrare (tutti i presidi, per esempio)
            filtri += [{"livello": s.livello_azienda + i} | ({"value": v} if v is not None else {})
                       for i, v in enumerate(percorso)]  # fmt: skip
            corpo["rowDrillStatus"] = [{"name": livello, "drillLevel": len(filtri), "drillVar": 0, "filters": filtri}]
        # ReportER a volte risponde con una tabella vuota a una richiesta valida (visto il 19/12/2026 sulle SDO):
        # si riprova fino a due volte; se resta vuota, tabella() lo segnala come errore
        for tentativo in range(TENTATIVI_VUOTA + 1):
            contenuto = (await self._json("POST", f"{self.base}/stats/report/TABLE", json=corpo)).get("content") or {}
            if (contenuto.get("content") or {}).get("content") or tentativo == TENTATIVI_VUOTA:
                return contenuto
            await asyncio.sleep(self.pausa_vuota)
        return contenuto

    async def ospedali_filtri(self) -> dict[str, Any]:
        return (await self._json("GET", f"{self.base}/viewer/ViewerWizard", params={"id": OSPEDALI})).get("content") or {}

    async def ospedali(self, filtri: dict[str, list[str]] | None = None) -> list[dict[str, Any]]:
        dati = await self._json("POST", f"{self.base}/viewer/ViewerResult", params={"id": OSPEDALI}, json=filtri or {})
        contenuto = dati.get("content")
        return contenuto if isinstance(contenuto, list) else []


# --------------------------------------------------------------------------- anagrafe «Ospedali»

def aziende_e_distretti(filtri: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{nome azienda: {codice, distretti: {codice: nome}}} dai filtri dell'anagrafe Ospedali
    (Azienda di ubicazione → Distretto di ubicazione)."""
    risultato: dict[str, dict[str, Any]] = {}
    for gruppo in filtri.get("promptGroups") or []:
        for p in gruppo.get("prompts") or []:
            if p.get("name") != "Azienda di ubicazione":
                continue
            figli = (p.get("childFilterList") or [{}])[0]
            nomi_distretti = {str(v.get("value")).strip(): pulisci(v.get("label")) for v in figli.get("values") or []}
            chiave_figlio = figli.get("id")
            for v in p.get("values") or []:
                codice = str(v.get("value")).strip()
                if codice == TUTTI:
                    continue
                distretti = [str(x).strip() for x in (v.get("childrenValues") or {}).get(chiave_figlio, [])]
                risultato[pulisci(v.get("label")).upper()] = {
                    "codice": codice, "filtro": p.get("id"), "filtro_distretto": chiave_figlio,
                    "distretti": {d: nomi_distretti.get(d, d) for d in distretti if d != TUTTI},
                }  # fmt: skip
    return risultato


_INDIRIZZO = re.compile(r"^(?P<via>.*?),\s*(?P<cap>\d{5})\s*-\s*(?P<comune>.+?)\s*\((?P<prov>[A-Z]{2})\)\s*$")


def ospedale(voce: dict[str, Any]) -> dict[str, Any]:
    """Una voce dell'anagrafe Ospedali → {nome, tipo, pubblica, indirizzo, cap, comune, provincia, telefono}."""
    campi = {c.get("title"): c for c in voce.get("content") or []}
    indirizzo = campi.get("Indirizzo") or {}
    testo = pulisci(indirizzo.get("label") or "")
    m = _INDIRIZZO.match(testo)
    tipo = pulisci(voce.get("subTitle"))
    return {
        "nome": pulisci(voce.get("title")),
        "tipo": tipo or None,
        "pubblica": pubblica(pulisci(voce.get("title")), tipo),
        "indirizzo": pulisci(m.group("via")) if m else (testo or None),
        "cap": m.group("cap") if m else None,
        "comune": pulisci(m.group("comune")) if m else None,
        "provincia": m.group("prov") if m else None,
        "telefono": pulisci((campi.get("Telefono") or {}).get("value")) or None,
    }


def pubblica(nome: str, tipo: str | None = None) -> bool | None:
    """Pubblico o privato: dal tipo dell'anagrafe («... (pubblico)», «... (privato accreditato)»), altrimenti
    dal nome (OSP. PRIVATO, POLIAMBULATORIO)."""
    t = (tipo or "").lower()
    if "(pubblico)" in t:
        return True
    if "privat" in t:
        return False
    n = (nome or "").upper()
    if n.startswith(("OSP. PRIVATO", "OSPEDALE PRIVATO", "POLIAMBULATORIO", "CASA DI CURA")):
        return False
    if n.startswith(("OSPEDALE ", "PRESIDIO OSPEDALIERO")):
        return True
    return None
