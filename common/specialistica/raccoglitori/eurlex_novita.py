"""Atti nuovi dell'Unione europea collegati a quelli degli elenchi (22/12/2026).

Le `parole_chiave` di questo raccoglitore sono i **CELEX** degli atti di base (es. 32009L0125 ecodesign,
32024R3110 prodotti da costruzione). Ogni notte si chiedono a CELLAR, il servizio dell'Ufficio delle
pubblicazioni per i programmi, regolamenti, direttive e decisioni pubblicati dall'ultimo giro che si fondano
su uno di quegli atti, lo modificano o lo abrogano. La novità porta tra le etichette il CELEX di base: così il
giro la mette solo negli elenchi che lo sorvegliano. Proposte, relazioni e documenti di lavoro restano fuori."""

from __future__ import annotations

import re
from datetime import date, timedelta

from common.fonti_esterne import eurlex
from common.specialistica.raccoglitori import Contesto, Novita, RaccoglitoreSaltato

NOME = "eurlex_novita"
PRIMA_VOLTA = 60  # giorni indietro al primo giro
MARGINE = 15  # la banca dati si completa con qualche giorno di ritardo: si rilegge anche l'ultimo tratto
A_BLOCCHI = 60
TIPI = {"R": "regolamento_ue", "L": "direttiva_ue", "D": "decisione_ue"}
RELAZIONI = {"based_on": "attua", "amends": "modifica", "repeals": "abroga"}
_CELEX_ATTO = re.compile(r"^3\d{4}([RLD])\d{4}$")


def query(basi: list[str], dal: str) -> str:
    valori = " ".join(f'"{eurlex.valida_celex(b)}"^^xsd:string' for b in basi)
    relazioni = " ".join(f"cdm:resource_legal_{r}_resource_legal" for r in RELAZIONI)
    return f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT DISTINCT ?celex ?data ?titolo ?base ?rel WHERE {{
  VALUES ?rel {{ {relazioni} }}
  VALUES ?base {{ {valori} }}
  ?b cdm:resource_legal_id_celex ?base .
  ?w ?rel ?b ; cdm:resource_legal_id_celex ?celex ; cdm:work_date_document ?data .
  FILTER(?data >= "{date.fromisoformat(dal).isoformat()}"^^xsd:date)
  OPTIONAL {{ ?e cdm:expression_belongs_to_work ?w ; cdm:expression_uses_language <{eurlex.ITA}> ;
             cdm:expression_title ?titolo . }}
}} ORDER BY DESC(?data) LIMIT 1000"""


def estremi_da(titolo: str, celex: str) -> str:
    """«Regolamento di esecuzione (UE) 2026/2520» dal titolo; se manca, dal CELEX."""
    m = re.match(r"^\s*((?:Regolamento|Direttiva|Decisione)[^,;]{0,60}?\d+/\d+(?:/\w+)?)", titolo or "", re.IGNORECASE)
    if m:
        return " ".join(m.group(1).split())
    nome = {"R": "Regolamento", "L": "Direttiva", "D": "Decisione"}[celex[5]]
    return f"{nome} (UE) {celex[1:5]}/{int(celex[6:])}"


async def raccogli(ctx: Contesto) -> list[Novita]:
    basi = [p.strip().upper() for p in ctx.parole_chiave if eurlex.CELEX.match(p.strip().upper())]
    if not basi:
        raise RaccoglitoreSaltato("nessun CELEX tra le parole chiave")
    oggi = date.today()
    ultimo = ctx.stato.get("ultimo")
    dal = (date.fromisoformat(ultimo) - timedelta(days=MARGINE)) if ultimo else oggi - timedelta(days=PRIMA_VOLTA)
    trovati: dict[str, Novita] = {}
    for i in range(0, len(basi), A_BLOCCHI):
        for riga in await eurlex._sparql(ctx.http, query(basi[i : i + A_BLOCCHI], dal.isoformat())):
            celex, base = eurlex._v(riga, "celex") or "", eurlex._v(riga, "base") or ""
            if not (m := _CELEX_ATTO.match(celex)):
                continue
            n = trovati.get(celex)
            if n is None:
                titolo = eurlex._v(riga, "titolo") or ""
                n = Novita(NOME, TIPI[m[1]], estremi_da(titolo, celex), eurlex.link_eurlex(celex), titolo[:1000] or None,
                           (eurlex._v(riga, "data") or "")[:10] or None, [], categoria="norma", fonte="eurlex",
                           confermata=True)  # fmt: skip
                n.celex, n.codice = celex, f"ue-{celex.lower()}"
                trovati[celex] = n
            nome = next((v for k, v in RELAZIONI.items() if k in (eurlex._v(riga, "rel") or "")), None)
            for etichetta in (base, nome):
                if etichetta and etichetta not in n.etichette:
                    n.etichette.append(etichetta)
    ctx.stato["ultimo"] = oggi.isoformat()
    return [n for n in trovati.values() if n.url not in ctx.url_noti]
