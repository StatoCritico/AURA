"""Client SOAP 1.1/1.2 minimo, senza dipendenze nuove (httpx + lxml).

Stili: document/literal (con o senza involucro), rpc/literal, rpc/encoded (xsi:type; in lettura href/multiRef). Accesso:
nessuno, Basic, chiave in un'intestazione, WS-Security UsernameToken (testo o digest), sessione (un'operazione di accesso
restituisce un identificativo da passare a ogni chiamata; se scade si rinnova una volta). Allegati MTOM/XOP.

Perché non zeep: rpc/encoded vi è trattato solo in parte, scarica da sé gli import (niente controllo SSRF) e i messaggi
dei fornitori spesso portano XML dentro una stringa; qui serve una parte piccola del protocollo, tutta verificabile.

Percorsi dei campi: nomi separati da «/», senza namespace, dal primo elemento utile del messaggio (l'involucro non si
scrive). `@nome` = attributo, `*` = qualunque elemento, `xml()` = l'elemento contiene altro XML come testo, `.` = il
nodo stesso, «/» iniziale = dall'inizio della risposta (per i dati fuori dall'elenco).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import os
import re
import ssl
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, unquote, urlsplit, urlunsplit
from xml.sax.saxutils import escape

import httpx
from lxml import etree

from common.energia import cliente as C

log = logging.getLogger("contabilita.gestionale")

XSD = "http://www.w3.org/2001/XMLSchema"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
SOAP_ENC = "http://schemas.xmlsoap.org/soap/encoding/"
BUSTA = {"1.1": "http://schemas.xmlsoap.org/soap/envelope/", "1.2": "http://www.w3.org/2003/05/soap-envelope"}
XOP = "http://www.w3.org/2004/08/xop/include"
WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
WSU = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
_PROFILO = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0"
_BASE64 = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary"

MAX_RISPOSTA = 30 * 1024 * 1024
MAX_PERCORSO = 15
ACCESSI = ("nessuna", "basic", "chiave", "wsse_testo", "wsse_digest", "sessione")
TESTI = ("string", "normalizedString", "token", "anyType", "anySimpleType", "")


class ErroreSoap(C.ErroreCollegamento):
    """Chiamata non riuscita: messaggio per l'utente, senza segreti."""


class FaultSoap(ErroreSoap):
    def __init__(self, codice: str, testo: str, dettaglio: str = ""):
        self.codice, self.testo, self.dettaglio = codice, testo, dettaglio
        super().__init__(f"Il servizio ha risposto con un errore: {testo or codice or 'senza spiegazione'}"
                         + (f" ({codice})" if codice and testo else "") + (f". Dettaglio: {dettaglio}" if dettaglio else ""))  # fmt: skip


class SessioneScaduta(ErroreSoap):
    pass


class ErroreHttp(ErroreSoap):
    """Risposta HTTP di errore senza un Fault."""

    def __init__(self, stato: int):
        self.stato = stato
        super().__init__(_http(stato))


# --------------------------------------------------------------------------- XML non fidato


def leggi_xml(contenuto: bytes | str, cosa: str = "La risposta") -> etree._Element:
    """XML senza DTD, entità né rete."""
    if isinstance(contenuto, str):  # una dichiarazione di codifica dentro un testo già decodificato non vale più
        contenuto = re.sub(r"^\s*<\?xml[^>]*\?>", "", contenuto.lstrip("\ufeff"), count=1).strip().encode()
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False, remove_comments=True,
                             remove_pis=True)  # fmt: skip
    try:
        radice = etree.fromstring(contenuto, parser)
    except (etree.XMLSyntaxError, ValueError) as e:
        raise ErroreSoap(f"{cosa} non è XML valido: {str(e)[:200]}") from e
    if radice.getroottree().docinfo.internalDTD is not None:
        raise ErroreSoap(f"{cosa} contiene un DOCTYPE: non ammesso")
    return radice


def locale(e: etree._Element) -> str:
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


# --------------------------------------------------------------------------- lettura per percorsi

_SEGMENTO = re.compile(r"^(?:@?[\w.\-]{1,120}|\*|xml\(\))$")


def valida_percorso(p: str) -> str:
    t = (p or "").strip()
    parti = [x for x in t.lstrip("/").split("/")]
    if t == ".":
        return t
    if not t or len(parti) > MAX_PERCORSO or not all(_SEGMENTO.match(x) and x != ".." for x in parti):
        raise ValueError(f"percorso non valido: «{t[:80]}»")
    return t


class Albero:
    """Risposta da leggere per percorsi: i riferimenti href/multiRef si seguono al momento, senza copiare nodi."""

    def __init__(self, radice: etree._Element, contesto: etree._Element | None = None):
        self.radice = radice
        intero = radice if contesto is None else contesto
        self._id = {i: e for e in intero.iter(etree.Element) if (i := e.get("id") or e.get(f"{{{BUSTA['1.2']}}}id"))}

    def vero(self, e: etree._Element) -> etree._Element:
        for _ in range(10):
            rif = e.get("href") or e.get("{http://www.w3.org/2003/05/soap-encoding}ref") or ""
            if not rif or len(e) or (altro := self._id.get(rif.lstrip("#"))) is None:
                return e
            e = altro
        raise ErroreSoap("La risposta contiene riferimenti circolari")

    def trova(self, percorso: str, da: etree._Element | None = None) -> list[Any]:
        """Elementi o testi (attributi) al percorso; elenco vuoto se non c'è."""
        nodi: list[Any] = [self.radice if da is None or percorso.startswith("/") else da]
        for passo in [] if percorso == "." else percorso.strip("/").split("/"):
            nuovi: list[Any] = []
            for n in nodi:
                if isinstance(n, str):
                    continue
                n = self.vero(n)
                if passo == "xml()":
                    if t := (n.text or "").strip():
                        finto = etree.Element("contenuto")
                        finto.append(leggi_xml(t, f"Il contenuto di {locale(n)}"))
                        nuovi.append(finto)
                    elif len(n):  # alcuni servizi mandano l'XML vero invece del testo
                        nuovi.append(n)
                elif passo.startswith("@"):
                    nuovi += [v for k, v in n.attrib.items() if etree.QName(k).localname == passo[1:]]
                else:
                    figli = [f for f in n if isinstance(f.tag, str)]
                    trovati = figli if passo == "*" else [f for f in figli if locale(f) == passo]
                    nuovi += trovati or [f for f in figli if locale(f).lower() == passo.lower()]
            nodi = nuovi
        return nodi

    def testo(self, percorso: str, da: etree._Element | None = None) -> str | None:
        """Testo del primo valore al percorso; None se manca, è vuoto o xsi:nil."""
        for n in self.trova(percorso, da):
            if isinstance(n, str):
                return n.strip() or None
            n = self.vero(n)
            if (n.get(f"{{{XSI}}}nil") or "").lower() in ("true", "1"):
                continue
            t = "".join(n.itertext()) if not len(n) else etree.tostring(n, encoding="unicode", with_tail=False)
            if t.strip():
                return t.strip()
        return None


# --------------------------------------------------------------------------- costruzione della busta


def _annida(valori: dict[str, Any]) -> dict[str, Any]:
    albero: dict[str, Any] = {}
    for percorso, v in valori.items():
        if v is None or v == []:
            continue
        nodo, parti = albero, percorso.strip("/").split("/")
        for p in parti[:-1]:
            nodo = nodo.setdefault(p, {})
            if not isinstance(nodo, dict):
                raise ErroreSoap(f"Il campo «{percorso}» sta dentro un campo che ha già un valore")
        if isinstance(nodo.get(parti[-1]), dict):
            raise ErroreSoap(f"Il campo «{percorso}» contiene altri campi")
        nodo[parti[-1]] = v
    return albero


def _scrivi(e: etree._Element, v: Any) -> None:
    try:
        e.text = ("true" if v else "false") if isinstance(v, bool) else str(v)
    except ValueError as x:
        raise ErroreSoap(f"Il valore di «{locale(e)}» contiene caratteri non ammessi") from x


def _libero(padre: etree._Element, nome: str, v: Any, ns: str | None = None) -> None:
    """Elemento senza descrizione: XML dentro una stringa o contenuto libero."""
    if nome.startswith("@"):
        padre.set(nome[1:], str(v))
    elif isinstance(v, list):
        for x in v:
            _libero(padre, nome, x, ns)
    else:
        e = etree.SubElement(padre, f"{{{ns}}}{nome}" if ns else nome)
        if isinstance(v, dict):
            _contenuto(e, v, ns)
        else:
            _scrivi(e, v)


def _contenuto(e: etree._Element, v: dict[str, Any], ns: str | None = None) -> None:
    if "xml()" in v:
        dentro = v["xml()"]
        if not isinstance(dentro, dict) or len(dentro) != 1:
            raise ErroreSoap(f"L'XML dentro «{locale(e)}» deve avere un solo elemento principale")
        finto = etree.Element("x")
        for k, x in dentro.items():
            _libero(finto, k, x)
        e.text = etree.tostring(finto[0], encoding="unicode")
        return
    for k, x in v.items():
        _libero(e, k, x, ns)


def _campi(padre: etree._Element, campi: list[dict], valori: dict[str, Any], codificato: bool, dove: str = "") -> None:
    valori = dict(valori)
    for c in campi:
        nome = c["n"]
        chiave = f"@{nome}" if c.get("attr") else nome
        v = valori.pop(chiave, None)
        if c.get("attr"):
            if v is not None:
                padre.set(f"{{{c['ns']}}}{nome}" if c.get("ns") else nome, str(v))
            continue
        if v is None and not c.get("min", 0):
            continue
        for x in v if isinstance(v, list) else [v]:
            _campo(padre, c, x, codificato, f"{dove}{nome}/")
    if valori:
        if any(c.get("t") == "any" for c in campi):
            for k, x in valori.items():
                _libero(padre, k, x)
        else:
            raise ErroreSoap(f"Campo non previsto dal WSDL: «{dove}{next(iter(valori))}»")


def _campo(padre: etree._Element, c: dict, v: Any, codificato: bool, dove: str) -> None:
    if c.get("t") == "any":
        return
    tag, tipo = f"{{{c['ns']}}}{c['n']}" if c.get("ns") else c["n"], c.get("q")
    if v is None and not c.get("figli") and not c.get("nil") and c.get("t") not in TESTI:
        return  # obbligatorio senza valore: un numero o una data vuoti non sono validi, decide il servizio
    e = etree.SubElement(padre, tag, nsmap={"q": tipo[0]} if codificato and tipo else None)
    if codificato and tipo:
        e.set(f"{{{XSI}}}type", f"q:{tipo[1]}")
    if v is None and c.get("nil"):
        e.set(f"{{{XSI}}}nil", "true")
    elif isinstance(v, dict) and "xml()" in v:
        _contenuto(e, v)
    elif c.get("figli"):
        if v is not None and not isinstance(v, dict):
            raise ErroreSoap(f"«{dove[:-1]}» contiene altri campi: indica quale")
        _campi(e, c["figli"], v or {}, codificato, dove)
    elif isinstance(v, dict):
        _contenuto(e, v, c.get("ns"))
    elif v is not None:
        _scrivi(e, v)


def costruisci(op: dict[str, Any], valori: dict[str, Any], intestazioni: list[etree._Element] | None = None) -> bytes:
    """Busta della richiesta: `valori` = {percorso: valore o elenco di valori}."""
    ns = BUSTA[op["soap"]]
    busta = etree.Element(f"{{{ns}}}Envelope", nsmap={"soap": ns, "xsi": XSI, "xsd": XSD})
    if intestazioni:
        testa = etree.SubElement(busta, f"{{{ns}}}Header")
        testa.extend(intestazioni)
    corpo = etree.SubElement(busta, f"{{{ns}}}Body")
    codificato = op["uso"] == "encoded"
    dove = corpo
    if inv := op["ingresso"].get("involucro"):
        dove = etree.SubElement(corpo, f"{{{inv[0]}}}{inv[1]}" if inv[0] else inv[1], nsmap={"ns0": inv[0]} if inv[0] else None)
        if codificato:
            dove.set(f"{{{ns}}}encodingStyle", SOAP_ENC)
    _campi(dove, op["ingresso"]["campi"], _annida(valori), codificato)
    return etree.tostring(busta, xml_declaration=True, encoding="UTF-8")


def username_token(utente: str, segreto: str, digest: bool, adesso: datetime | None = None, nonce: bytes | None = None) -> etree._Element:
    """WS-Security UsernameToken Profile 1.0, con Timestamp di 5 minuti."""
    adesso, nonce = adesso or datetime.now(UTC), nonce or os.urandom(16)
    creato = adesso.strftime("%Y-%m-%dT%H:%M:%SZ")
    s = etree.Element(f"{{{WSSE}}}Security", nsmap={"wsse": WSSE, "wsu": WSU})
    t = etree.SubElement(s, f"{{{WSU}}}Timestamp")
    etree.SubElement(t, f"{{{WSU}}}Created").text = creato
    etree.SubElement(t, f"{{{WSU}}}Expires").text = (adesso + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    u = etree.SubElement(s, f"{{{WSSE}}}UsernameToken")
    etree.SubElement(u, f"{{{WSSE}}}Username").text = utente
    p = etree.SubElement(u, f"{{{WSSE}}}Password", Type=f"{_PROFILO}#Password{'Digest' if digest else 'Text'}")
    p.text = base64.b64encode(hashlib.sha1(nonce + creato.encode() + segreto.encode()).digest()).decode() if digest else segreto  # noqa: S324
    etree.SubElement(u, f"{{{WSSE}}}Nonce", EncodingType=_BASE64).text = base64.b64encode(nonce).decode()
    etree.SubElement(u, f"{{{WSU}}}Created").text = creato
    return s


# --------------------------------------------------------------------------- risposta


def _parti(tipo: str, corpo: bytes) -> tuple[bytes, dict[str, bytes]]:
    """Parte principale e allegati di una risposta multipart/related (MTOM o SOAP con allegati)."""
    m = re.search(r'boundary="?([^";]+)"?', tipo, re.IGNORECASE)
    if not m:
        raise ErroreSoap("Risposta a più parti senza separatore")
    pezzi = (b"\r\n" + corpo).split(b"\r\n--" + m.group(1).encode())
    parti: list[tuple[str, bytes]] = []
    for z in pezzi[1:101]:
        if z.startswith(b"--"):
            break
        testa, _, dati = z.lstrip(b" \t").removeprefix(b"\r\n").partition(b"\r\n\r\n")
        h = {k.strip().lower(): v.strip() for k, _, v in (r.partition(":") for r in testa.decode("latin-1").splitlines())}
        if h.get("content-transfer-encoding", "").lower() == "base64":
            dati = base64.b64decode(dati)
        parti.append((h.get("content-id", "").strip("<>"), dati))
    if not parti:
        raise ErroreSoap("Risposta a più parti vuota")
    inizio = re.search(r'start="?<?([^">;]+)', tipo, re.IGNORECASE)
    principale = next((d for i, d in parti if inizio and i == inizio.group(1)), parti[0][1])
    return principale, {i: d for i, d in parti if i}


@dataclass
class Risposta:
    corpo: Albero  # dal primo elemento utile (senza involucro)
    grezza: bytes
    stato: int = 200


def interpreta(contenuto: bytes, tipo: str, stato: int, involucro: bool) -> Risposta:
    allegati: dict[str, bytes] = {}
    if tipo.lower().startswith("multipart/"):
        contenuto, allegati = _parti(tipo, contenuto)
    try:
        radice = leggi_xml(contenuto)
    except ErroreSoap as e:
        if stato >= 400:
            raise ErroreHttp(stato) from e
        raise ErroreSoap(f"La risposta non è un messaggio SOAP: {e}") from e
    if locale(radice) != "Envelope" or etree.QName(radice).namespace not in BUSTA.values():
        raise ErroreHttp(stato) if stato >= 400 else ErroreSoap(f"La risposta non è un messaggio SOAP (elemento «{locale(radice)}»)")
    corpo = next((x for x in radice if locale(x) == "Body"), None)
    if corpo is None:
        raise ErroreSoap("Il messaggio SOAP non ha il corpo (Body)")
    for e in list(corpo.iter(etree.Element)):
        cid = e.get("href", "") if e.tag == f"{{{XOP}}}Include" or e.get("href", "").startswith("cid:") else ""
        if cid.startswith("cid:"):
            dati = allegati.get(unquote(cid[4:]))
            if dati is None:
                raise ErroreSoap("La risposta rimanda a un allegato che non c'è")
            dove = e.getparent() if e.tag == f"{{{XOP}}}Include" else e
            for f in list(dove):
                dove.remove(f)
            dove.attrib.pop("href", None)
            dove.text = base64.b64encode(dati).decode()
    figli = [x for x in corpo if isinstance(x.tag, str)]
    if figli and locale(figli[0]) == "Fault":
        raise _fault(figli[0])
    if stato >= 400:
        raise ErroreHttp(stato)
    # con multiRef il primo elemento è la risposta, gli altri gli oggetti a cui rimanda
    return Risposta(Albero(figli[0] if involucro and figli else corpo, corpo), contenuto, stato)


def _http(stato: int) -> str:
    return {401: "Credenziali rifiutate dal servizio (HTTP 401)", 403: "Accesso negato dal servizio (HTTP 403)",
            404: "Indirizzo del servizio non trovato (HTTP 404)"}.get(stato, f"Il servizio risponde con un errore (HTTP {stato})")  # fmt: skip


def _fault(f: etree._Element) -> FaultSoap:
    a = Albero(f)
    testo = lambda *p: next((t for x in p if (t := a.testo(x))), "")  # noqa: E731
    dettaglio = next((x for x in f if locale(x).lower() == "detail"), None)
    d = " ".join(" ".join(dettaglio.itertext()).split())[:500] if dettaglio is not None else ""
    return FaultSoap(testo("faultcode", "Code/Subcode/Value", "Code/Value")[:100], testo("faultstring", "Reason/Text")[:1000], d)


# --------------------------------------------------------------------------- pulizia per la prova e per i messaggi

_TAG_SEGRETI = re.compile(r"(<(?:[\w.\-]+:)?[\w.\-]*(?:passw|pwd|token|secret|segret|sessi|nonce|chiave|apikey)[\w.\-]*(?:\s[^<>]*)?>)([^<]+)(</)",
                          re.IGNORECASE)  # fmt: skip
_TAG_SEGRETI_TESTO = re.compile(r"(&lt;[\w.:\-]*(?:passw|pwd|token|secret|segret|sessi|nonce|chiave|apikey)[\w.\-]*&gt;)(.*?)(&lt;/)", re.IGNORECASE | re.S)
_IBAN = re.compile(r"\bIT\d{2}\s?[A-Z]\s?\d{3}(?:\s?[0-9A-Z]{4}){4}\s?[0-9A-Z]{3}\b|\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
_LUNGO = re.compile(r"[A-Za-z0-9+/=\r\n]{400,}")


def ripulisci(testo: str | bytes, segreti: list[str | None] = (), limite: int = 20000) -> str:
    """Messaggio da mostrare all'amministratore: via credenziali, sessioni, IBAN e file."""
    t = testo.decode("utf-8", "replace") if isinstance(testo, bytes) else testo
    for s in sorted({x for x in segreti if x}, key=len, reverse=True):
        for forma in {s, escape(s), escape(escape(s)), base64.b64encode(s.encode()).decode()}:
            t = t.replace(forma, "***")
    t = _TAG_SEGRETI_TESTO.sub(r"\1***\3", _TAG_SEGRETI.sub(r"\1***\3", t))
    t = _LUNGO.sub(lambda m: f"[file: {len(m.group())} caratteri]", _IBAN.sub("[IBAN]", t))
    return t if len(t) <= limite else t[:limite] + f"\n… (altri {len(t) - limite} caratteri)"


# --------------------------------------------------------------------------- trasporto


def motivo_rifiuto(url: str, host_interni: str = "") -> str | None:
    """Come per i collegamenti dell'energia (https pubblico, o host interno elencato in CONTABILITA_HOST_INTERNI), ma un WSDL
    può avere parametri (?wsdl, ?xsd=1): non quelli che sembrano credenziali. Bloccante (DNS)."""
    try:
        p = urlsplit((url or "").strip())
    except ValueError:
        return "Indirizzo non valido"
    if any(re.search(r"pass|pwd|token|key|secret|user|utente", k, re.IGNORECASE) for k, _ in parse_qsl(p.query, keep_blank_values=True)):
        return "Niente credenziali nell'indirizzo: usa i campi dell'accesso"
    motivo = C.motivo_rifiuto(urlunsplit(p._replace(query="")), host_interni)
    if motivo and "rete interna" in motivo or motivo == "Verso l'esterno è ammesso solo https://":
        motivo += ". Se è un server dell'ente, chi gestisce l'installazione lo aggiunge a CONTABILITA_HOST_INTERNI"
    return motivo


def contesto_tls(certificato: str = "", chiave: str = "", password: str = "", ca: str = "") -> ssl.SSLContext | bool:
    """Certificato client e autorità interna, dai percorsi delle variabili CONTABILITA_*; True = predefinito."""
    if not (certificato or ca):
        return True
    try:
        ctx = ssl.create_default_context()
        if ca:
            ctx.load_verify_locations(ca)
        if certificato:
            ctx.load_cert_chain(certificato, chiave or None, password or None)
        return ctx
    except (OSError, ssl.SSLError) as e:
        raise ErroreSoap(f"Certificato del collegamento non leggibile ({type(e).__name__}): controlla le variabili CONTABILITA_CERTIFICATO e "
                         "CONTABILITA_CA") from e  # fmt: skip


def crea_http(host_interni: str = "", timeout: float = 30.0, tls: ssl.SSLContext | bool = True) -> httpx.AsyncClient:
    trasporto = C.TrasportoProtetto(host_interni, httpx.AsyncHTTPTransport(verify=tls))
    return httpx.AsyncClient(transport=trasporto, timeout=timeout, follow_redirects=False, trust_env=False)


def crea_http_da(s) -> httpx.AsyncClient:
    """Client dalle impostazioni (common/config.py)."""
    return crea_http(s.contabilita_host_interni, s.contabilita_timeout,
                     contesto_tls(s.contabilita_certificato, s.contabilita_certificato_chiave, s.contabilita_certificato_password, s.contabilita_ca))


async def scarica(http: httpx.AsyncClient, metodo: str, url: str, max_byte: int, **kw) -> tuple[int, str, bytes]:
    """(stato, tipo, contenuto) con limite di dimensione sul contenuto decompresso."""
    try:
        async with http.stream(metodo, url, **kw) as r:
            if r.is_redirect:
                raise ErroreSoap(f"Il servizio rimanda a un altro indirizzo (HTTP {r.status_code}): scrivi quello definitivo")
            dati = bytearray()
            async for z in r.aiter_bytes():
                dati += z
                if len(dati) > max_byte:
                    raise ErroreSoap(f"Risposta oltre il limite di {max_byte // (1024 * 1024) or 1} MB")
            return r.status_code, r.headers.get("content-type", ""), bytes(dati)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.UnsupportedProtocol, httpx.InvalidURL) as e:
        raise ErroreSoap(f"Servizio non raggiungibile: {str(e)[:200] or type(e).__name__}") from e
    except httpx.TimeoutException as e:
        raise ErroreSoap("Il servizio non ha risposto in tempo") from e
    except httpx.HTTPError as e:
        raise ErroreSoap(f"Servizio non raggiungibile: {str(e)[:200] or type(e).__name__}") from e


@dataclass(repr=False)
class Accesso:
    tipo: str = "nessuna"
    utente: str = ""
    segreto: str = ""
    intestazione: str = ""  # nome dell'intestazione HTTP della chiave


@dataclass
class Sessione:
    """Accesso a sessione, dalla mappatura: vedi mappatura.SessioneMappa."""

    operazione: dict[str, Any]
    valori: dict[str, Any]  # parametri dell'accesso già pronti (utente e password compresi)
    percorso_id: str
    posizione: str = "parametro"  # parametro | intestazione_soap | intestazione_http
    nome: str = ""
    ns: str = ""
    durata: int = 20  # minuti
    scaduta: list[str] = field(default_factory=list)


# chiave (servizio, utente, impronta del segreto) -> (identificativo, scadenza)
_SESSIONI: dict[tuple[str, str, str], tuple[str, float]] = {}


class ClienteSoap:
    def __init__(self, http: httpx.AsyncClient, endpoint: str, accesso: Accesso | None = None, sessione: Sessione | None = None,
                 max_risposta: int = MAX_RISPOSTA):  # fmt: skip
        self.http, self.endpoint, self.accesso, self.sessione = http, endpoint, accesso or Accesso(), sessione
        self.max_risposta = max_risposta
        self.ultima_richiesta = b""
        self.ultima_risposta = b""
        self._serratura = asyncio.Lock()
        a = self.accesso
        self._chiave = endpoint, a.utente, hashlib.sha256(f"{a.utente}\0{a.segreto}".encode()).hexdigest()

    def segreti(self) -> list[str | None]:
        return [self.accesso.segreto, _SESSIONI.get(self._chiave, ("", 0))[0]]

    async def _posta(self, op: dict[str, Any], valori: dict[str, Any], id_sessione: str | None = None) -> Risposta:
        a, s, h, testa = self.accesso, self.sessione, {}, []
        if a.tipo in ("wsse_testo", "wsse_digest"):
            t = username_token(a.utente, a.segreto, a.tipo == "wsse_digest")
            t.set(f"{{{BUSTA[op['soap']]}}}mustUnderstand", "1")
            testa.append(t)
        elif a.tipo == "chiave":
            h[a.intestazione or "Authorization"] = a.segreto
        if id_sessione and s:
            if s.posizione == "parametro":
                primo = s.nome.strip("/").split("/")[0]  # un'operazione che non ha il parametro non vuole la sessione
                if any(c["n"] in (primo, "*") for c in op["ingresso"]["campi"]):
                    valori = {**valori, s.nome: id_sessione}
            elif s.posizione == "intestazione_soap":
                e = etree.Element(f"{{{s.ns}}}{s.nome}" if s.ns else s.nome)
                e.text = id_sessione
                testa.append(e)
            else:
                h[s.nome] = id_sessione
        corpo = costruisci(op, valori, testa)
        azione = op.get("azione") or ""
        if op["soap"] == "1.2":
            h["Content-Type"] = "application/soap+xml; charset=utf-8" + (f'; action="{azione}"' if azione else "")
        else:
            h |= {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{azione}"'}
        self.ultima_richiesta, self.ultima_risposta = corpo, b""
        inizio = time.monotonic()
        kw = {"auth": httpx.BasicAuth(a.utente, a.segreto)} if a.tipo == "basic" else {}
        stato, tipo, dati = await scarica(self.http, "POST", self.endpoint, self.max_risposta, content=corpo, headers=h, **kw)
        self.ultima_risposta = dati
        log.info("SOAP %s: HTTP %d, %d byte, %d ms", op["nome"], stato, len(dati), (time.monotonic() - inizio) * 1000)
        try:
            return interpreta(dati, tipo, stato, bool(op["uscita"].get("involucro")))
        except ErroreSoap as e:
            if s and id_sessione and (stato == 401 or self.scaduta(str(e))):
                raise SessioneScaduta(str(e)) from e
            raise

    def scaduta(self, messaggio: str) -> bool:
        t = messaggio.lower()
        return bool(self.sessione) and any(x.lower() in t for x in self.sessione.scaduta if x)

    async def accedi(self, nuovo: bool = False) -> str:
        """Identificativo di sessione, dalla memoria del processo o con l'operazione di accesso."""
        s = self.sessione
        async with self._serratura:
            id_, fine = _SESSIONI.get(self._chiave, ("", 0.0))
            if id_ and not nuovo and time.monotonic() < fine:
                return id_
            _SESSIONI.pop(self._chiave, None)
            r = await self._posta(s.operazione, s.valori)
            id_ = r.corpo.testo(s.percorso_id)
            if not id_:
                raise ErroreSoap("L'operazione di accesso non ha restituito l'identificativo di sessione: credenziali rifiutate o percorso "
                                 "sbagliato nella mappatura")  # fmt: skip
            if len(_SESSIONI) > 50:
                _SESSIONI.clear()
            _SESSIONI[self._chiave] = id_, time.monotonic() + s.durata * 60
            return id_

    async def chiama(self, op: dict[str, Any], valori: dict[str, Any], controlla=None) -> Risposta:
        """Chiamata con sessione, se serve. `controlla(risposta)`: esito applicativo (può sollevare ErroreSoap); se dice che la
        sessione è scaduta si rientra una volta sola."""
        for giro in (0, 1):
            id_ = await self.accedi(nuovo=giro == 1) if self.sessione else None
            try:
                r = await self._posta(op, valori, id_)
                if controlla:
                    controlla(r)
                return r
            except ErroreSoap as e:
                if giro or not self.sessione or not (isinstance(e, SessioneScaduta) or self.scaduta(str(e))):
                    raise
        raise AssertionError
