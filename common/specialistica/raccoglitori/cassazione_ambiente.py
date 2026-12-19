"""Sentenze della Corte di cassazione in materia ambientale, best effort.

SentenzeWeb (https://www.italgiure.giustizia.it/sncass/) pubblica gratuitamente le sentenze degli
ultimi anni; la pagina interroga un indice Solr. Il raccoglitore cerca, nelle sentenze penali
(i reati ambientali sono della Terza sezione penale), quelle che contengono una parola chiave
dell'argomento, dalle più recenti:

    GET <SPECIALISTICA_CASSAZIONE_URL o URL qui sotto>?q=...&wt=json&rows=..&sort=...

e compone il collegamento al PDF del provvedimento. Limiti: indirizzo e nomi dei campi dell'indice
(kind, szdec, numdec, anno, datdep, filename, ocr) non sono documentati pubblicamente e sono stati
ricavati dall'applicazione; dal container di sviluppo il sito non era raggiungibile (10/12/2026),
quindi il raccoglitore va provato in produzione. Ogni errore si registra e il giro prosegue.
"""

from __future__ import annotations

import re
from datetime import date

from common.specialistica.raccoglitori import Contesto, Novita

URL = "https://www.italgiure.giustizia.it/sncass/isapi/hc.dll/sn.solr/sn-collection/select"
PDF = "https://www.italgiure.giustizia.it/xway/application/nif/clean/hc.dll?verbo=attach&db=snpen&id=./"
SEZIONE = "3"


def _sicura(parola: str) -> str:
    """Parola per la query Solr: solo lettere, cifre e spazi."""
    return re.sub(r"[^\w ]+", " ", parola).strip()


def _v(doc: dict, nome: str):
    v = doc.get(nome)
    return v[0] if isinstance(v, list) and v else v


async def raccogli(ctx: Contesto) -> list[Novita]:
    url = getattr(ctx.impostazioni, "specialistica_cassazione_url", "") or URL
    parole = [p for p in (_sicura(x) for x in ctx.parole_chiave) if p] or ["ambiente"]
    testo = " OR ".join(f'"{p}"' for p in parole[:10])
    anno = date.today().year
    q = f"kind:snpen AND szdec:{SEZIONE} AND anno:[{anno - 1} TO {anno}] AND ocr:({testo})"
    r = await ctx.http.get(url, params={"q": q, "wt": "json", "rows": 30, "sort": "datdep desc",
                                        "fl": "id,filename,numdec,anno,datdep,szdec,kind,ocr"},
                           timeout=30, headers={"Accept": "application/json"})  # fmt: skip
    if r.status_code >= 400:
        raise ValueError(f"SentenzeWeb: HTTP {r.status_code}")
    try:
        docs = r.json()["response"]["docs"]
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError("SentenzeWeb: risposta in un formato non riconosciuto") from e
    ultimo = ctx.stato.get("ultimo_deposito") or ""
    novita: list[Novita] = []
    piu_recente = ultimo
    for d in docs:
        numero, anno_dec = _v(d, "numdec"), _v(d, "anno")
        deposito = str(_v(d, "datdep") or "")
        nome = _v(d, "filename") or _v(d, "id")
        if not numero or not nome:
            continue
        data = f"{deposito[:4]}-{deposito[4:6]}-{deposito[6:8]}" if re.fullmatch(r"\d{8}", deposito) else None
        if ultimo and deposito and deposito <= ultimo:
            continue
        piu_recente = max(piu_recente, deposito)
        link = str(nome) if str(nome).startswith("http") else PDF + str(nome).lstrip("./")
        if link in ctx.url_noti:
            continue
        trovate = ctx.corrisponde(str(_v(d, "ocr") or "")[:20000]) or parole[:1]
        estremi = f"Cass. pen., Sez. III, sent. n. {numero}/{anno_dec}" + (f", dep. {data[8:]}/{data[5:7]}/{data[:4]}" if data else "")
        novita.append(Novita("cassazione_ambiente", "sentenza_cassazione", estremi, link, None, data, trovate))
        if len(novita) >= ctx.max_novita:
            break
    if piu_recente:
        ctx.stato["ultimo_deposito"] = piu_recente
    return novita
