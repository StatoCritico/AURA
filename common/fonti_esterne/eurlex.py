"""EUR-Lex: atti dell'Unione europea in italiano dall'endpoint SPARQL pubblico di CELLAR (Ufficio delle
pubblicazioni dell'UE), come il connettore `eur-lex-ita` di BetterCallClaude Italia (CONNECTORS.md).

- [atto]: metadati di un atto per numero CELEX (titolo italiano, data, tipo, in vigore, fine
  validità, ELI, link a EUR-Lex);
- [cerca]: atti con tutte le parole indicate nel titolo italiano (ricerca a testo pieno di
  Virtuoso, `bif:contains`), facoltativamente di un tipo, dal più recente.

I valori passati nella query sono controllati (CELEX con soli caratteri ammessi, parole di sole
lettere e cifre): nessuna iniezione nella query SPARQL. Riuso dei dati: consentito con citazione della
fonte (Decisione 2011/833/UE della Commissione; avviso legale di EUR-Lex).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

import httpx

from common.fonti_esterne.rete import FonteNonRaggiunta, leggi_json

SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
CELLAR = "http://publications.europa.eu/resource/celex/"
NOME = "EUR-Lex (CELLAR, Ufficio delle pubblicazioni dell'UE)"
LICENZA = "Riuso consentito con citazione della fonte (Decisione 2011/833/UE; avviso legale di EUR-Lex)"
ITA = "http://publications.europa.eu/resource/authority/language/ITA"
TIPI_URI = "http://publications.europa.eu/resource/authority/resource-type/"
# tipo leggibile → tipi di risorsa di CELLAR
TIPI: dict[str, tuple[str, ...]] = {
    "regolamento": ("REG", "REG_IMPL", "REG_DEL"),
    "direttiva": ("DIR", "DIR_IMPL", "DIR_DEL"),
    "decisione": ("DEC", "DEC_IMPL", "DEC_DEL"),
    "raccomandazione": ("RECO",),
    "sentenza": ("JUDG",),
    "testo_consolidato": ("CONS_TEXT",),
}
CELEX = re.compile(r"^[0-9CE][0-9]{4}[A-Z]{1,2}[0-9A-Z()_.\-]{1,30}$")
MAX_PAROLE = 6
MAX_RISULTATI = 25
_VUOTE = {"del", "della", "delle", "dei", "degli", "dello", "per", "con", "che", "sul", "sulla", "sui", "nel",
          "nella", "dal", "dalla", "gli", "una", "uno", "tra", "fra", "the", "and"}


def link_eurlex(celex: str) -> str:
    return f"https://eur-lex.europa.eu/legal-content/IT/TXT/?uri=CELEX:{celex}"


def valida_celex(celex: str) -> str:
    c = (celex or "").strip().upper().replace("CELEX:", "")
    if not CELEX.match(c):
        raise ValueError(f"Numero CELEX non valido: «{celex}» (es. 32016R0679)")
    return c


def parole(testo: str) -> list[str]:
    """Parole di ricerca: solo lettere e cifre (senza accenti), da 3 caratteri, senza le più comuni."""
    semplice = unicodedata.normalize("NFKD", testo or "").encode("ascii", "ignore").decode("ascii").lower()
    uscita: list[str] = []
    for p in re.findall(r"[a-z0-9]+", semplice):
        if len(p) >= 3 and p not in _VUOTE and p not in uscita:
            uscita.append(p)
    return uscita[:MAX_PAROLE]


def _v(riga: dict, chiave: str) -> str | None:
    return (riga.get(chiave) or {}).get("value")


def _vigore(valore: str | None) -> bool | None:
    if valore is None:
        return None
    return valore.strip().lower() in ("1", "true")


def _atto_da_riga(riga: dict, celex: str | None = None) -> dict[str, Any]:
    c = celex or _v(riga, "celex")
    tipo = _v(riga, "tipo")
    fine = _v(riga, "fine")
    return {
        "celex": c,
        "titolo": _v(riga, "titolo"),
        "data": _v(riga, "data"),
        "tipo": tipo.rsplit("/", 1)[-1] if tipo else None,
        "in_vigore": _vigore(_v(riga, "vigore")),
        "fine_validita": None if fine in (None, "9999-12-31") else fine,
        "eli": _v(riga, "eli"),
        "link": link_eurlex(c) if c else None,
        "cellar": _v(riga, "work"),
    }


def query_atto(celex: str) -> str:
    return f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT DISTINCT ?work ?data ?titolo ?vigore ?eli ?tipo ?fine WHERE {{
  ?work cdm:resource_legal_id_celex "{celex}"^^xsd:string .
  OPTIONAL {{ ?work cdm:work_date_document ?data }}
  OPTIONAL {{ ?work cdm:resource_legal_in-force ?vigore }}
  OPTIONAL {{ ?work cdm:resource_legal_eli ?eli }}
  OPTIONAL {{ ?work cdm:work_has_resource-type ?tipo }}
  OPTIONAL {{ ?work cdm:resource_legal_date_end-of-validity ?fine }}
  OPTIONAL {{ ?expr cdm:expression_belongs_to_work ?work ;
             cdm:expression_uses_language <{ITA}> ;
             cdm:expression_title ?titolo . }}
}} LIMIT 20"""


def url_cellar(celex: str) -> str:
    """Testo dell'atto dal servizio di CELLAR per i programmi (la lingua e il formato si chiedono con le
    intestazioni INTESTAZIONI_TESTO). Dal 22/12/2026: eur-lex.europa.eu risponde alle richieste
    automatiche con il codice 202 e una pagina vuota."""
    return f"{CELLAR}{celex}"


INTESTAZIONI_TESTO = {"Accept": "application/xhtml+xml, text/html;q=0.8", "Accept-Language": "ita"}


def query_consolidati(celex: str) -> str:
    return f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
SELECT DISTINCT ?celex WHERE {{
  ?base cdm:resource_legal_id_celex "{celex}"^^xsd:string .
  ?work cdm:act_consolidated_consolidates_resource_legal ?base .
  ?work cdm:resource_legal_id_celex ?celex .
}} ORDER BY DESC(?celex) LIMIT 100"""


def query_cerca(parole_ricerca: list[str], tipo: str | None, limite: int) -> str:
    condizione = " AND ".join(f'"{p}"' for p in parole_ricerca)
    filtro_tipo = ""
    if tipo:
        valori = " ".join(f"<{TIPI_URI}{t}>" for t in TIPI[tipo])
        filtro_tipo = f"  VALUES ?tipo {{ {valori} }}\n  ?work cdm:work_has_resource-type ?tipo .\n"
    else:
        filtro_tipo = "  OPTIONAL { ?work cdm:work_has_resource-type ?tipo }\n"
    return f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?work ?celex ?data ?titolo ?vigore ?eli ?tipo WHERE {{
  ?expr cdm:expression_title ?titolo ;
        cdm:expression_uses_language <{ITA}> ;
        cdm:expression_belongs_to_work ?work .
  ?titolo bif:contains '{condizione}' .
  ?work cdm:resource_legal_id_celex ?celex .
{filtro_tipo}  OPTIONAL {{ ?work cdm:work_date_document ?data }}
  OPTIONAL {{ ?work cdm:resource_legal_in-force ?vigore }}
  OPTIONAL {{ ?work cdm:resource_legal_eli ?eli }}
}} ORDER BY DESC(?data) LIMIT {limite * 3}"""


async def _sparql(client: httpx.AsyncClient, query: str) -> list[dict]:
    dati = await leggi_json(client, NOME, SPARQL, {"query": query, "format": "application/sparql-results+json"},
                            accetta="application/sparql-results+json")
    try:
        return list(dati["results"]["bindings"])
    except (KeyError, TypeError) as e:
        raise FonteNonRaggiunta(NOME, "risposta SPARQL senza risultati leggibili") from e


async def atto(client: httpx.AsyncClient, celex: str) -> dict[str, Any]:
    """{trovato, atto} per il CELEX; ValueError se il CELEX non è valido."""
    c = valida_celex(celex)
    righe = await _sparql(client, query_atto(c))
    if not righe:
        return {"trovato": False, "celex": c, "atto": None, "link": link_eurlex(c)}
    # più righe per lo stesso atto (più tipi o titoli): la prima con il titolo italiano
    righe.sort(key=lambda r: (_v(r, "titolo") is None, _v(r, "tipo") or ""))
    return {"trovato": True, "celex": c, "atto": _atto_da_riga(righe[0], c)}


async def cerca(client: httpx.AsyncClient, testo: str, tipo: str | None = None, limite: int = 10) -> dict[str, Any]:
    """Atti con tutte le parole nel titolo italiano; ValueError se testo o tipo non vanno."""
    p = parole(testo)
    if not p:
        raise ValueError("Indicare almeno una parola di 3 o più lettere")
    t = (tipo or "").strip().lower() or None
    if t is not None and t not in TIPI:
        raise ValueError(f"Tipo non previsto: {tipo} (ammessi: {', '.join(TIPI)})")
    limite = max(1, min(MAX_RISULTATI, int(limite or 10)))
    righe = await _sparql(client, query_cerca(p, t, limite))
    atti: dict[str, dict] = {}
    for r in righe:
        c = _v(r, "celex")
        if c and c not in atti:
            atti[c] = _atto_da_riga(r)
        if len(atti) >= limite:
            break
    return {"parole": p, "tipo": t, "atti": list(atti.values())}


async def consolidato(client: httpx.AsyncClient, celex: str, giorno: str) -> str | None:
    """CELEX dell'ultimo testo consolidato in vigore al `giorno` (aaaa-mm-gg), es. 02008L0098-20251016;
    None se l'atto non ha testi consolidati."""
    c = valida_celex(celex)
    if not c.startswith("3"):
        return None
    limite = giorno.replace("-", "")
    trovati = []
    for riga in await _sparql(client, query_consolidati(c)):
        m = re.fullmatch(r"0[0-9]{4}[A-Z]{1,2}[0-9()]+-([0-9]{8})", _v(riga, "celex") or "")
        if m and m.group(1) <= limite and m.group(0)[1:].startswith(c[1:]):
            trovati.append((m.group(1), m.group(0)))
    return max(trovati)[1] if trovati else None
