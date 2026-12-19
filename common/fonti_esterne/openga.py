"""OpenGA: open data della Giustizia amministrativa (catalogo CKAN, openga.giustizia-amministrativa.it).

Che cosa c'è davvero (verificato il 06/12/2026 con le API CKAN `package_show` e `datastore_search`):
per ogni sede (Consiglio di Stato, CGA Sicilia, TAR e sezioni staccate) un dataset «<sede>-sentenze»
con una risorsa per periodo (es. «2017-2024», «2025», «2026») in CSV, JSON e ODS, caricata nel
DataStore. Le righe sono i METADATI dei provvedimenti: sede, sezione, numero del provvedimento e del
ricorso, date di pubblicazione e di deposito, tipo di udienza e di ricorso, esito e OGGETTO DEL
RICORSO. Il testo delle sentenze NON c'è: la ricerca a testo pieno del DataStore (`q`) lavora su
questi campi (in pratica sull'oggetto del ricorso). Il testo si legge sul sito della Giustizia
amministrativa partendo da sede, numero e anno.

Licenza: CC BY 4.0, dichiarata nella pagina «Informazioni» del portale («salvo ove diversamente
indicato») e nelle risorse (`license_type` = A21_CCBY40 del vocabolario DCAT-AP_IT).
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from typing import Any

import httpx

from common.fonti_esterne.rete import FonteNonRaggiunta, leggi_json

BASE = "https://openga.giustizia-amministrativa.it"
API = f"{BASE}/api/3/action"
NOME = "OpenGA – open data della Giustizia amministrativa"
LICENZA = "CC BY 4.0"
# organizzazioni del catalogo (organization_list del 06/12/2026): il dataset delle sentenze è «<sede>-sentenze»
SEDI = (
    "cds", "cga-sicilia", "tar-abruzzo-l-aquila", "tar-abruzzo-pescara", "tar-basilicata", "tar-calabria-catanzaro",
    "tar-calabria-reggio-calabria", "tar-campania-napoli", "tar-campania-salerno", "tar-emilia-romagna-bologna",
    "tar-emilia-romagna-parma", "tar-friuli-venezia-giulia", "tar-lazio-latina", "tar-lazio-roma", "tar-liguria",
    "tar-lombardia-brescia", "tar-lombardia-milano", "tar-marche", "tar-molise", "tar-piemonte", "tar-puglia-bari",
    "tar-puglia-lecce", "tar-sardegna", "tar-sicilia-catania", "tar-sicilia-palermo", "tar-toscana", "tar-umbria",
    "tar-valle-d-aosta", "tar-veneto", "trga-bolzano", "trga-trento",
)  # fmt: skip
# senza sede: il Consiglio di Stato e le sedi di OPENGA_SEDI_PREDEFINITE (codici separati da virgole,
# es. il TAR competente per il territorio dell'ente: «tar-toscana,cds»)
SEDI_PREDEFINITE = ("cds",)


def sedi_predefinite() -> list[str]:
    """Sedi interrogate quando la richiesta non ne indica una: OPENGA_SEDI_PREDEFINITE (solo i
    codici del catalogo) oppure il Consiglio di Stato."""
    scelte = [x.strip().lower() for x in os.environ.get("OPENGA_SEDI_PREDEFINITE", "").split(",") if x.strip()]
    valide = [x for x in dict.fromkeys(scelte) if x in SEDI]
    return valide or list(SEDI_PREDEFINITE)
_SINONIMI = {"consiglio di stato": "cds", "consiglio-di-stato": "cds", "cga": "cga-sicilia"}
MAX_RISORSE = 3  # periodi letti per sede senza anno (i più recenti)
MAX_RISULTATI = 25
_PERIODO = re.compile(r"(\d{4})(?:\s*-\s*(\d{4}))?\s*(?:CSV|JSON|ODS)?\s*$", re.IGNORECASE)


def _semplice(testo: str) -> str:
    t = unicodedata.normalize("NFKD", testo or "").encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def risolvi_sede(sede: str | None) -> list[str]:
    """Organizzazioni da interrogare: quella indicata (codice o parte del nome, es. «Bologna»,
    «Consiglio di Stato») o le predefinite. ValueError se non si trova o è ambigua."""
    if not sede or not sede.strip():
        return sedi_predefinite()
    s = _SINONIMI.get(sede.strip().lower()) or _semplice(sede)
    if s in SEDI:
        return [s]
    trovate = [o for o in SEDI if s in o] or [o for o in SEDI if all(p in o for p in s.split("-"))]
    if len(trovate) == 1:
        return trovate
    if not trovate:
        raise ValueError(f"Sede non trovata nel catalogo OpenGA: «{sede}» (es. cds, tar-lazio-roma)")
    raise ValueError(f"Sede ambigua: «{sede}» può essere {', '.join(trovate)}")


def periodo(nome_risorsa: str) -> tuple[int, int] | None:
    m = _PERIODO.search(nome_risorsa or "")
    if not m:
        return None
    da = int(m.group(1))
    return da, int(m.group(2) or da)


def risorse_da_leggere(pacchetto: dict, anno: int | None) -> list[dict]:
    """Risorse CSV nel DataStore, dalla più recente; con l'anno, solo quella che lo comprende."""
    scelte = []
    for r in pacchetto.get("resources") or []:
        p = periodo(r.get("name") or "")
        if not r.get("datastore_active") or (r.get("format") or "").upper() != "CSV" or p is None:
            continue
        if anno is not None and not p[0] <= anno <= p[1]:
            continue
        scelte.append((p, r))
    scelte.sort(key=lambda x: x[0], reverse=True)
    return [r for _, r in scelte[: (1 if anno is not None else MAX_RISORSE)]]


def numero(valore: Any) -> str | None:
    """202300432 → «432/2023» (anno nelle prime quattro cifre)."""
    testo = str(valore or "")
    if not re.fullmatch(r"\d{5,}", testo):
        return testo or None
    return f"{int(testo[4:])}/{testo[:4]}"


def _provvedimento(r: dict, dataset: str) -> dict[str, Any]:
    return {
        "tipo": r.get("TIPO_PROVVEDIMENTO"),
        "sede": r.get("NOME_SEDE"),
        "sezione": r.get("NOME_SEZIONE"),
        "numero": numero(r.get("NUMERO_PROVVEDIMENTO")),
        "numero_ricorso": numero(r.get("NUMERO_RICORSO")),
        "data_pubblicazione": r.get("DATA_PUBBLICAZIONE"),
        "data_deposito_ricorso": r.get("DATA_DEPOSITO_RICORSO"),
        "esito": r.get("ESITO_PROVVEDIMENTO"),
        "oggetto_ricorso": r.get("OGGETTO_RICORSO"),
        "tipo_ricorso": r.get("TIPO_RICORSO"),
        "tipo_udienza": r.get("TIPO_UDIENZA"),
        "dataset": f"{BASE}/dataset/{dataset}",
    }


async def cerca(client: httpx.AsyncClient, testo: str, anno: int | None = None, sede: str | None = None,
                limite: int = 10) -> dict[str, Any]:
    """Provvedimenti (sentenze) il cui oggetto o altri metadati contengono il testo."""
    q = " ".join((testo or "").split())[:200]
    if len(q) < 3:
        raise ValueError("Indicare un testo di almeno 3 caratteri")
    if anno is not None and not 2000 <= int(anno) <= 2100:
        raise ValueError("Anno non valido")
    limite = max(1, min(MAX_RISULTATI, int(limite or 10)))
    sedi = risolvi_sede(sede)
    risultati: list[dict] = []
    lette: list[dict] = []
    non_raggiunte: list[str] = []
    for org in sedi:
        dataset = f"{org}-sentenze"
        try:
            pacchetto = await leggi_json(client, NOME, f"{API}/package_show", {"id": dataset})
        except FonteNonRaggiunta as e:
            non_raggiunte.append(f"{dataset}: {e.motivo}")
            continue
        if not pacchetto.get("success"):
            non_raggiunte.append(f"{dataset}: dataset non disponibile")
            continue
        for risorsa in risorse_da_leggere(pacchetto.get("result") or {}, anno):
            if len(risultati) >= limite:
                break
            parametri = {"resource_id": risorsa["id"], "q": q, "limit": limite - len(risultati)}
            if anno is not None:
                parametri["filters"] = json.dumps({"ANNO_PUBBLICAZIONE": int(anno)})
            try:
                dati = await leggi_json(client, NOME, f"{API}/datastore_search", parametri)
            except FonteNonRaggiunta as e:
                non_raggiunte.append(f"{risorsa.get('name')}: {e.motivo}")
                continue
            ris = dati.get("result") or {}
            lette.append({"dataset": dataset, "risorsa": risorsa.get("name"), "trovati": ris.get("total")})
            risultati.extend(_provvedimento(r, dataset) for r in ris.get("records") or [])
    if not lette and non_raggiunte:
        raise FonteNonRaggiunta(NOME, "; ".join(non_raggiunte)[:500])
    return {
        "testo": q, "anno": anno, "sedi": sedi, "provvedimenti": risultati[:limite], "risorse_lette": lette,
        "non_raggiunte": non_raggiunte,
        "nota": "OpenGA pubblica i metadati dei provvedimenti (oggetto del ricorso, esito, numeri, date), non il "
                "testo delle sentenze: la ricerca è su questi campi.",
    }  # fmt: skip
