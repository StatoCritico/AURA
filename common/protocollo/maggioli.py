"""Client SOAP del protocollo Maggioli (J-Iride / Sicr@Web, web service WSProtocolloDM «Iride compatibile»).

Fonte: «Web Service WSProtocolloDM – documentazione», Maggioli S.p.A., pubblicata da Sardegna Ambiente
(www.sardegnaambiente.it/documenti/1_38_20190220101352.pdf, letta il 23/12/2026). Indirizzo tipico
http://<server>:50080/client/services/ProtocolloSoap, WSDL con ?wsdl, spazio dei nomi http://tempuri.org/.

Operazioni usate, tutte di lettura:
- LeggiDocumentoPlus (senza scaricare gli allegati) o LeggiProtocolloString: una registrazione per anno e numero;
- LeggiDocumentoString: la registrazione con il contenuto degli allegati (per aprirli);
- RicercaPerCodiceFiscaleString o RicercaPerCodiceFiscale: le registrazioni con un operatore, per partita IVA.
Il servizio NON offre ricerche per data, oggetto o fascicolo: per quelle AURA parte dai numeri che trova nelle cartelle.

`SOLO_LETTURA` è l'elenco chiuso delle operazioni che questo client accetta di chiamare. Le risposte variano per
versione (maiuscole dei nomi, XML in CDATA o annidato): si leggono per nome locale, senza badare alle maiuscole.
"""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import quote
from xml.sax.saxutils import escape

import httpx
from lxml import etree

SPAZIO = "http://tempuri.org/"
SOLO_LETTURA = ("LeggiDocumentoPlus", "LeggiProtocolloString", "LeggiDocumentoString", "RicercaPerCodiceFiscaleString",
                "RicercaPerCodiceFiscale")  # fmt: skip
MAX_BYTE = 120 * 1024 * 1024  # una registrazione con gli allegati in base64
VERSI = {"A": "E", "E": "E", "P": "U", "U": "U", "I": "I"}  # Maggioli: A arrivo, P partenza, I interno


class ErroreProtocollo(Exception):
    """[definitivo]: riprovare non serve (configurazione, risposta del protocollo); altrimenti rete o server."""

    def __init__(self, messaggio: str, definitivo: bool = False):
        super().__init__(messaggio)
        self.definitivo = definitivo


@dataclass
class Allegato:
    id: str | None
    nome: str
    tipo: str | None = None
    principale: bool = False
    contenuto: bytes | None = None

    def come_dict(self) -> dict[str, Any]:
        return {"id": self.id, "nome": self.nome, "tipo": self.tipo, "principale": self.principale}


@dataclass
class Registrazione:
    id_documento: int | None
    anno: int
    numero: int
    data: datetime | None = None
    verso: str | None = None
    oggetto: str | None = None
    corrispondenti: list[str] = field(default_factory=list)
    classifica: str | None = None
    tipo_documento: str | None = None
    riservato: bool = False
    allegati: list[Allegato] = field(default_factory=list)
    completa: bool = True  # False: dalla ricerca per codice fiscale (senza allegati né classifica)


@dataclass
class Collegamento:
    url: str
    utente: str = ""
    ruolo: str = ""
    codice_amministrazione: str = ""
    codice_aoo: str = ""
    cid: str = ""  # segreto: utente@connessione, può contenere una password
    azioni: dict[str, str] = field(default_factory=dict)  # operazione -> SOAPAction, dal WSDL (prova del collegamento)


# --------------------------------------------------------------------------- XML

def _analizza(dati: bytes | str) -> etree._Element:
    if isinstance(dati, str):  # la dichiarazione può indicare una codifica diversa da quella della stringa
        dati = re.sub(r"^\s*<\?xml[^>]*\?>", "", dati).encode()
    if b"<!DOCTYPE" in dati[:4096].upper():
        raise ErroreProtocollo("Risposta del protocollo non accettata (contiene un DOCTYPE)", True)
    try:
        return etree.fromstring(dati, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, recover=False))
    except etree.XMLSyntaxError as e:
        raise ErroreProtocollo("La risposta del protocollo non è XML: controllare l'indirizzo del servizio", True) from e


def _nome(e: etree._Element) -> str:
    return etree.QName(e).localname.lower() if isinstance(e.tag, str) else ""


def _figli(e: etree._Element, nome: str) -> list[etree._Element]:
    return [x for x in e if _nome(x) == nome.lower()]


def _trova(e: etree._Element, nome: str) -> list[etree._Element]:
    return [x for x in e.iter() if _nome(x) == nome.lower()]


def _testo(e: etree._Element, *nomi: str) -> str | None:
    for n in nomi:
        for x in _figli(e, n):
            if (t := (x.text or "").strip()) and t.lower() != "null":
                return t
    return None


def _intero(t: str | None) -> int | None:
    return int(t) if t and re.fullmatch(r"\d{1,18}", t.strip()) else None


def leggi_data(t: str | None) -> datetime | None:
    """yyyy-MM-dd'T'HH:mm:ss.SSSZ (predefinito, configurabile sul server) o gg/mm/aaaa [hh:mm[:ss]]."""
    t = (t or "").strip()
    if m := re.match(r"(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d))?)?", t):
        g = [int(x or 0) for x in m.groups()]
    elif m := re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2})[:.](\d\d)(?:[:.](\d\d))?)?", t):
        x = [int(v or 0) for v in m.groups()]
        g = [x[2], x[1], x[0], *x[3:]]
    else:
        return None
    try:
        return datetime(*g)
    except ValueError:
        return None


def leggi_registrazione(radice: etree._Element, *, con_contenuto: bool = False) -> Registrazione | None:
    """`DocumentoOut`; None se il protocollo non esiste. Solleva se il servizio segnala un errore."""
    doc = next(iter(_trova(radice, "DocumentoOut")), radice)
    anno, numero = _intero(_testo(doc, "AnnoProtocollo")), _intero(_testo(doc, "NumeroProtocollo"))
    if errore := _testo(doc, "Errore"):
        if re.search(r"non (?:e'|è|e) ?(?:stato )?(?:trovat|present|esist)|non trovat|inesistent|nessun document", errore, re.I):
            return None
        raise ErroreProtocollo(f"Il protocollo risponde: {errore[:300]}", True)
    if not numero or not anno:
        return None
    r = Registrazione(_intero(_testo(doc, "IdDocumento")), anno, numero, leggi_data(_testo(doc, "DataProtocollo")),
                      VERSI.get((_testo(doc, "Origine") or "")[:1].upper()), _testo(doc, "Oggetto"),
                      classifica=_testo(doc, "Classifica_Descrizione", "Classifica"),
                      tipo_documento=_testo(doc, "TipoDocumento_Descrizione", "TipoDocumento"),
                      riservato=(_testo(doc, "DocumentoRiservato") or "").lower() in ("s", "si", "sì", "true", "1"))  # fmt: skip
    r.corrispondenti = list(dict.fromkeys(n for m in _trova(doc, "MittenteDestinatario") if (n := _testo(m, "CognomeNome", "Denominazione"))))
    for i, a in enumerate(_trova(doc, "Allegato")):
        tipo = _testo(a, "TipoFile")
        nome = _testo(a, "NomeAllegato", "Commento") or f"allegato {i + 1}"
        if tipo and not re.search(r"\.\w{2,4}$", nome):
            nome = f"{nome}.{tipo.lower().lstrip('.')}"
        contenuto = None
        if con_contenuto and (b64 := _testo(a, "Image")):
            try:
                contenuto = base64.b64decode(b64)
            except (binascii.Error, ValueError):
                contenuto = None
        r.allegati.append(Allegato(_testo(a, "IDBase"), nome[:255], _testo(a, "ContentType") or tipo,
                                   (_testo(a, "Principale") or "").lower() in ("s", "si", "sì", "true", "1"), contenuto))  # fmt: skip
    return r


def leggi_ricerca(radice: etree._Element) -> list[Registrazione]:
    if errore := next((t for e in _trova(radice, "Errore") if (t := (e.text or "").strip())), None):
        if re.search(r"non trovat|nessun", errore, re.I):
            return []
        raise ErroreProtocollo(f"Il protocollo risponde: {errore[:300]}", True)
    trovate: dict[tuple[int, int], Registrazione] = {}
    for p in _trova(radice, "Protocollo"):
        anno = _intero(_testo(p, "AnnoProtocollazione", "AnnoProtocollo"))
        numero, data = _intero(_testo(p, "NumeroProtocollo")), leggi_data(_testo(p, "DataProtocollo"))
        anno = anno or (data.year if data else None)
        if not numero or not anno:
            continue
        r = trovate.setdefault((anno, numero), Registrazione(
            _intero(_testo(p, "IdDocumento")), anno, numero, data, VERSI.get((_testo(p, "Origine") or "")[:1].upper()), _testo(p, "Oggetto"),
            completa=False))  # fmt: skip
        nome = " ".join(x for x in (_testo(p, "Cognome"), _testo(p, "Nome")) if x)
        if nome and nome not in r.corrispondenti:
            r.corrispondenti.append(nome)
    return list(trovate.values())


# --------------------------------------------------------------------------- client

class Protocollo:
    def __init__(self, c: Collegamento, http: httpx.AsyncClient | None = None, timeout: float = 60):
        self.c = c
        self._http = http
        self.timeout = timeout

    async def _richiesta(self, metodo: str, url: str, **altro: Any) -> httpx.Response:
        proprio = self._http is None
        http = self._http or httpx.AsyncClient(timeout=self.timeout, trust_env=False)
        try:
            async with http.stream(metodo, url, follow_redirects=False, **altro) as r:
                pezzi, totale = [], 0
                async for x in r.aiter_bytes():
                    totale += len(x)
                    if totale > MAX_BYTE:
                        raise ErroreProtocollo("Risposta del protocollo troppo grande", True)
                    pezzi.append(x)
                return httpx.Response(r.status_code, content=b"".join(pezzi))
        except (httpx.HTTPError, httpx.InvalidURL) as e:  # mai l'indirizzo nel messaggio: può contenere il CID
            raise ErroreProtocollo(f"Protocollo non raggiungibile ({type(e).__name__})") from e
        finally:
            if proprio:
                await http.aclose()

    def _url(self, *, wsdl: bool = False) -> str:
        parametri = ["wsdl"] if wsdl else []
        if self.c.cid:
            parametri.append("CID=" + quote(self.c.cid, safe="@"))
        return self.c.url.rstrip("?") + ("?" + "&".join(parametri) if parametri else "")

    async def operazioni(self) -> dict[str, str]:
        """{operazione: SOAPAction} dal WSDL del servizio."""
        r = await self._richiesta("GET", self._url(wsdl=True))
        if r.status_code >= 400:
            raise ErroreProtocollo(f"Il WSDL non si legge: HTTP {r.status_code}", r.status_code < 500)
        radice = _analizza(r.content)
        trovate: dict[str, str] = {}
        for o in _trova(radice, "operation"):
            if nome := o.get("name"):
                trovate.setdefault(nome, "")
                for x in _figli(o, "operation"):  # soap:operation dentro il binding
                    if x.get("soapAction"):
                        trovate[nome] = x.get("soapAction")
        if not trovate:
            raise ErroreProtocollo("All'indirizzo indicato non c'è il WSDL di un web service SOAP", True)
        return trovate

    def _nome_operazione(self, operazione: str) -> str | None:
        """Il nome come lo scrive il servizio (LeggiProtocolloString o leggiProtocolloString); None se non c'è."""
        if not self.c.azioni:
            return operazione
        return next((n for n in self.c.azioni if n.lower() == operazione.lower()), None)

    def offre(self, operazione: str) -> bool:
        return self._nome_operazione(operazione) is not None

    async def _chiama(self, operazione: str, campi: list[tuple[str, Any]]) -> etree._Element:
        if operazione not in SOLO_LETTURA:
            raise ErroreProtocollo(f"Operazione non ammessa: {operazione} (AURA legge soltanto)", True)
        nome = self._nome_operazione(operazione)
        if nome is None:
            raise ErroreProtocollo(f"Il servizio del protocollo non offre {operazione}", True)
        corpo = "".join(f"<tem:{k}>{escape(str(v))}</tem:{k}>" for k, v in campi)
        busta = ('<?xml version="1.0" encoding="utf-8"?><soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
                 f'xmlns:tem="{SPAZIO}"><soapenv:Header/><soapenv:Body><tem:{nome}>{corpo}</tem:{nome}></soapenv:Body></soapenv:Envelope>')  # fmt: skip
        azione = self.c.azioni.get(nome) or SPAZIO + nome
        r = await self._richiesta("POST", self._url(), content=busta.encode(),
                                  headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{azione}"'})  # fmt: skip
        if r.status_code in (401, 403):
            raise ErroreProtocollo(f"Il protocollo rifiuta l'accesso (HTTP {r.status_code})", True)
        if r.status_code >= 400 and b"Fault" not in r.content:
            raise ErroreProtocollo(f"Il protocollo risponde HTTP {r.status_code}", r.status_code < 500)
        radice = _analizza(r.content)
        if guasti := _trova(radice, "Fault"):
            testo = _testo(guasti[0], "faultstring") or next((x.text for x in _trova(guasti[0], "Text") if x.text), "") or "errore SOAP"
            raise ErroreProtocollo(f"Il protocollo risponde: {testo.strip()[:300]}", True)
        esito = next((x for x in radice.iter() if _nome(x).endswith(("result", "return"))), None)
        if esito is None:
            raise ErroreProtocollo("Risposta del protocollo senza risultato", True)
        interno = (esito.text or "").strip()
        return _analizza(interno) if interno.startswith("<") else esito

    def _accesso(self) -> list[tuple[str, Any]]:
        return [("Utente", self.c.utente), ("Ruolo", self.c.ruolo)]

    def _ente(self) -> list[tuple[str, Any]]:
        return [("CodiceAmministrazione", self.c.codice_amministrazione), ("CodiceAOO", self.c.codice_aoo)]

    async def leggi(self, anno: int, numero: int) -> Registrazione | None:
        """La registrazione, senza il contenuto degli allegati; None se il numero non esiste."""
        if self.offre("LeggiDocumentoPlus") and self.c.azioni:
            campi = [("AnnoProtocollo", anno), ("NumeroProtocollo", numero), *self._accesso(), ("DownloadAllegati", "N")]
            filtro = "<FiltroDocumentoIn>" + "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in campi) + "</FiltroDocumentoIn>"
            r = leggi_registrazione(await self._chiama("LeggiDocumentoPlus", [("FiltroDocumento", filtro), *self._ente()]))
        else:
            r = leggi_registrazione(await self._chiama("LeggiProtocolloString", [("AnnoProtocollo", anno), ("NumeroProtocollo", numero),
                                                                                 *self._accesso(), *self._ente()]))  # fmt: skip
        if r is not None and (r.anno, r.numero) != (anno, numero):
            raise ErroreProtocollo("Il protocollo ha risposto con un altro numero", True)
        return r

    async def con_allegati(self, id_documento: int) -> Registrazione | None:
        return leggi_registrazione(await self._chiama("LeggiDocumentoString", [("IdDocumento", id_documento), *self._accesso(), *self._ente()]),
                                   con_contenuto=True)  # fmt: skip

    async def per_partita_iva(self, codice: str) -> list[Registrazione]:
        """Le registrazioni con un operatore economico. Solo 11 cifre: mai il codice fiscale di una persona, perché il
        protocollo dell'ente contiene anche pratiche di cittadini e dipendenti."""
        if not re.fullmatch(r"\d{11}", codice or ""):
            raise ErroreProtocollo("Ricerca ammessa solo per partita IVA o codice fiscale di impresa (11 cifre)", True)
        campi = [("CodiceFiscale", codice), ("SoloProtocollo", "S"), *self._accesso()]
        if self.offre("RicercaPerCodiceFiscaleString"):
            return leggi_ricerca(await self._chiama("RicercaPerCodiceFiscaleString", [*campi, *self._ente()]))
        return leggi_ricerca(await self._chiama("RicercaPerCodiceFiscale", campi))


