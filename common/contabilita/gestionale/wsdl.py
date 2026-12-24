"""Descrizione di un web service dal suo WSDL 1.1: servizi, porte, operazioni e campi (dagli XSD), in un dizionario che si
salva con la configurazione, così le chiamate non rileggono il WSDL.

Struttura: {"titolo", "operazioni": [{"chiave": "Servizio/Porta/Operazione", "servizio", "porta", "nome", "testo",
"endpoint", "soap": "1.1|1.2", "azione", "stile": "document|rpc", "uso": "literal|encoded", "ingresso": M, "uscita": M}], "avvisi"}
con M = {"involucro": [namespace, nome] | None, "campi": [campo]} e campo = {"n" nome, "ns", "t" tipo semplice, "q" tipo XSD
[namespace, nome], "min", "rip" ripetuto, "nil", "attr", "valori", "figli"}.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Awaitable, Callable
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urljoin, urlsplit

from lxml import etree

from common.contabilita.gestionale.soap import SOAP_ENC, XSD, ErroreSoap, leggi_xml, locale

WSDL = "http://schemas.xmlsoap.org/wsdl/"
_SOAP = {"http://schemas.xmlsoap.org/wsdl/soap/": "1.1", "http://schemas.xmlsoap.org/wsdl/soap12/": "1.2"}
MAX_DOCUMENTI = 40
MAX_BYTE = 5 * 1024 * 1024  # per documento
MAX_TOTALE = 20 * 1024 * 1024
MAX_OPERAZIONI = 500
MAX_CAMPI = 1500  # per messaggio
MAX_CAMPI_TOTALI = 40000
MAX_PROFONDITA = 10

Scarica = Callable[[str], Awaitable[bytes]]
_w = lambda n: f"{{{WSDL}}}{n}"  # noqa: E731
_x = lambda n: f"{{{XSD}}}{n}"  # noqa: E731


def _qn(e: etree._Element, valore: str | None) -> tuple[str, str] | None:
    """«prefisso:nome» → (namespace, nome) con le dichiarazioni dell'elemento."""
    if not valore:
        return None
    p, _, n = valore.strip().rpartition(":")
    return e.nsmap.get(p or None) or "", n


class _Insieme:
    """Documenti raggiunti da import e include: dallo stesso sito o dai file caricati insieme."""

    def __init__(self, scarica: Scarica | None, file: dict[str, bytes]):
        self.scarica, self.file = scarica, {PurePosixPath(k.replace("\\", "/")).name.lower(): v for k, v in file.items()}
        self.avvisi: list[str] = []
        self.wsdl: list[etree._Element] = []
        self.schemi: list[tuple[etree._Element, str]] = []  # (schema, namespace)
        self.visti: set[str] = set()
        self.totale = 0
        self.sito: tuple | None = None

    async def _leggi(self, indirizzo: str) -> bytes | None:
        nome = PurePosixPath(urlsplit(indirizzo).path.replace("\\", "/")).name.lower()
        if nome in self.file:
            dati = self.file[nome]
        elif self.scarica and self.sito:
            u = urlsplit(indirizzo)
            if (u.scheme, u.hostname, u.port) != self.sito:
                self.avvisi.append(f"Non letto perché su un altro sito: {indirizzo[:200]}")
                return None
            dati = await self.scarica(indirizzo)
        else:
            self.avvisi.append(f"Manca il file {nome or indirizzo[:100]}: caricalo insieme al WSDL")
            return None
        self.totale += len(dati)
        if len(dati) > MAX_BYTE or self.totale > MAX_TOTALE:
            raise ErroreSoap(f"WSDL o schema troppo grande (al massimo {MAX_BYTE // 1048576} MB per file, {MAX_TOTALE // 1048576} in tutto)")
        return dati

    async def aggiungi(self, base: str, dove: str | None, ns: str | None = None) -> None:
        if not dove or dove.startswith(("http://schemas.xmlsoap.org/", "http://www.w3.org/", "https://www.w3.org/")):
            return  # schemi standard: già noti
        indirizzo = urljoin(base, dove)
        chiave = f"{indirizzo}|{ns or ''}"
        if chiave in self.visti:
            return
        if len(self.visti) >= MAX_DOCUMENTI:
            raise ErroreSoap(f"Il WSDL rimanda a più di {MAX_DOCUMENTI} documenti")
        self.visti.add(chiave)
        if (dati := await self._leggi(indirizzo)) is not None:
            await self.documento(leggi_xml(dati, f"Il documento {dove[:80]}"), indirizzo, ns)

    async def documento(self, radice: etree._Element, base: str, ns: str | None = None) -> None:
        if radice.tag == _x("schema"):
            return await self._schema(radice, base, ns)
        if radice.tag != _w("definitions"):
            if locale(radice) == "description":
                raise ErroreSoap("È un WSDL 2.0: AURA legge solo il WSDL 1.1. Chiedi al fornitore la versione 1.1")
            raise ErroreSoap(f"Non è un WSDL: l'elemento principale è «{locale(radice)}»")
        self.wsdl.append(radice)
        for s in radice.findall(f"{_w('types')}/{_x('schema')}"):
            await self._schema(s, base)
        for i in radice.findall(_w("import")):
            await self.aggiungi(base, i.get("location"))

    async def _schema(self, s: etree._Element, base: str, ns: str | None = None) -> None:
        proprio = s.get("targetNamespace") or ns or ""
        self.schemi.append((s, proprio))
        for i in s:
            if i.tag == _x("import"):
                await self.aggiungi(base, i.get("schemaLocation"))
            elif i.tag in (_x("include"), _x("redefine")):
                await self.aggiungi(base, i.get("schemaLocation"), proprio)


class _Tipi:
    """Campi dei messaggi dagli schemi XSD."""

    def __init__(self, schemi: list[tuple[etree._Element, str]], avvisi: list[str]):
        self.def_: dict[str, dict[tuple[str, str], tuple[etree._Element, bool]]] = {k: {} for k in (
            "element", "complexType", "simpleType", "group", "attribute", "attributeGroup")}  # fmt: skip
        self.avvisi, self.totale, self.conto = avvisi, 0, 0
        for s, ns in schemi:
            qualificati = s.get("elementFormDefault") == "qualified"
            for e in s:
                if isinstance(e.tag, str) and locale(e) in self.def_ and e.get("name"):
                    self.def_[locale(e)].setdefault((ns, e.get("name")), (e, qualificati))
            for e in s.iter(_x("element")):  # il namespace e la forma servono anche ai locali
                e.set("aura_ns", ns)
                e.set("aura_q", "1" if (e.get("form") or ("qualified" if qualificati else "")) == "qualified" else "")

    def _avvisa(self, t: str) -> None:
        if t not in self.avvisi and len(self.avvisi) < 50:
            self.avvisi.append(t)

    def elemento(self, qn: tuple[str, str]) -> dict[str, Any]:
        trovato = self.def_["element"].get(qn)
        if trovato is None:
            self._avvisa(f"Elemento «{qn[1]}» non trovato negli schemi")
            return {"n": qn[1], "ns": qn[0], "t": "any"}
        return self._elemento(trovato[0], 0, (), globale=True)

    def _spazio(self) -> bool:
        self.conto += 1
        self.totale += 1
        if self.conto > MAX_CAMPI or self.totale > MAX_CAMPI_TOTALI:
            self._avvisa("Il WSDL ha messaggi molto grandi: alcuni campi non sono elencati")
            return False
        return True

    def _elemento(self, e: etree._Element, prof: int, pila: tuple, globale: bool = False, extra_min: int | None = None) -> dict[str, Any]:
        rif = _qn(e, e.get("ref"))
        vero, ns, qualificato = e, e.get("aura_ns") or "", globale or bool(e.get("aura_q"))
        if rif:
            t = self.def_["element"].get(rif)
            if t is None:
                self._avvisa(f"Elemento «{rif[1]}» non trovato negli schemi")
                return {"n": rif[1], "ns": rif[0], "t": "any"}
            vero, ns, qualificato = t[0], rif[0], True
        c: dict[str, Any] = {"n": vero.get("name") or "", "ns": ns if qualificato else None}
        c["min"] = 0 if extra_min == 0 or e.get("minOccurs") == "0" else 1
        if e.get("maxOccurs") not in (None, "0", "1"):
            c["rip"] = True
        if vero.get("nillable") in ("true", "1"):
            c["nil"] = True
        tipo = _qn(vero, vero.get("type"))
        if tipo:
            c |= self.tipo(tipo, prof, pila)
        elif (t := vero.find(_x("complexType"))) is not None:
            c |= self._complesso(t, prof, pila)
        elif (t := vero.find(_x("simpleType"))) is not None:
            c |= self._semplice(t)
        else:
            c["t"] = "any" if not globale else ""
        return c

    def tipo(self, qn: tuple[str, str], prof: int, pila: tuple) -> dict[str, Any]:
        if qn[0] in (XSD, SOAP_ENC):
            return {"t": "any" if qn[1] == "Array" else qn[1], "q": [XSD if qn[0] == SOAP_ENC and qn[1] != "Array" else qn[0], qn[1]]}
        if t := self.def_["simpleType"].get(qn):
            return self._semplice(t[0]) | {"q": list(qn)}
        t = self.def_["complexType"].get(qn)
        if t is None:
            self._avvisa(f"Tipo «{qn[1]}» non trovato negli schemi")
            return {"t": "any", "q": list(qn)}
        if qn in pila or prof >= MAX_PROFONDITA:  # tipo che contiene se stesso
            return {"t": "any", "q": list(qn)}
        return self._complesso(t[0], prof, (*pila, qn)) | {"q": list(qn)}

    def _semplice(self, t: etree._Element, giro: int = 0) -> dict[str, Any]:
        r = t.find(_x("restriction"))
        if r is None:
            return {"t": "string"}
        base = _qn(r, r.get("base"))
        uscita: dict[str, Any] = {"t": "string"}
        if base and base[0] == XSD:
            uscita["t"] = base[1]
        elif base and giro < 10 and (altro := self.def_["simpleType"].get(base)):
            uscita = self._semplice(altro[0], giro + 1)
        if valori := [x.get("value") for x in r.findall(_x("enumeration"))]:
            uscita["valori"] = valori[:60]
        return uscita

    def _complesso(self, t: etree._Element, prof: int, pila: tuple) -> dict[str, Any]:
        figli: list[dict] = []
        uscita: dict[str, Any] = {"t": ""}
        for x in t:
            nome = locale(x)
            if nome in ("complexContent", "simpleContent"):
                d = next((y for y in x if locale(y) in ("extension", "restriction")), None)
                if d is None:
                    continue
                base = _qn(d, d.get("base"))
                if base == (SOAP_ENC, "Array"):
                    return self._array(d, prof, pila)
                if base and locale(d) == "extension":
                    sotto = self.tipo(base, prof, pila)
                    figli += sotto.get("figli") or []
                    uscita["t"] = sotto.get("t", "")
                    if sotto.get("t") == "any" and not sotto.get("figli"):
                        figli.append({"n": "*", "ns": None, "t": "any", "min": 0})
                elif base and nome == "simpleContent":
                    uscita["t"] = self.tipo(base, prof, pila).get("t", "")
                figli += self._gruppo(d, prof, pila)
            else:
                figli += self._gruppo(t, prof, pila, solo=x)
        if figli:
            uscita["figli"] = figli
        return uscita

    def _array(self, d: etree._Element, prof: int, pila: tuple) -> dict[str, Any]:
        """Array SOAP-ENC (rpc/encoded): gli elementi hanno nome libero, quindi «*»."""
        tipo = None
        for a in d.iter(_x("attribute")):
            if v := a.get(f"{{{WSDL}}}arrayType"):
                tipo = _qn(a, v.split("[")[0])
        voce: dict[str, Any] = {"n": "*", "ns": None, "min": 0, "rip": True}
        voce |= self.tipo(tipo, prof + 1, pila) if tipo else {"t": "any"}
        return {"t": "", "figli": [voce]}

    def _gruppo(self, t: etree._Element, prof: int, pila: tuple, solo=None, facoltativo: bool = False, ripetuto: bool = False,
                giro: int = 0) -> list[dict]:  # fmt: skip
        figli: list[dict] = []
        if giro > 20:
            return figli
        for x in [solo] if solo is not None else t:
            nome = locale(x)
            opz = facoltativo or x.get("minOccurs") == "0" or nome == "choice"
            rip = ripetuto or x.get("maxOccurs") not in (None, "0", "1")
            if nome in ("sequence", "all", "choice"):
                figli += self._gruppo(x, prof, pila, facoltativo=opz, ripetuto=rip, giro=giro + 1)
            elif nome in ("group", "attributeGroup"):
                if g := self.def_[nome].get(_qn(x, x.get("ref")) or ("", "")):
                    figli += self._gruppo(g[0], prof, pila, facoltativo=opz, ripetuto=rip, giro=giro + 1)
            elif nome == "element" and x.get("maxOccurs") != "0" and self._spazio():
                c = self._elemento(x, prof + 1, pila, extra_min=0 if facoltativo else None)
                if ripetuto:
                    c["rip"] = True
                figli.append(c)
            elif nome == "any":
                figli.append({"n": "*", "ns": None, "t": "any", "min": 0})
            elif nome == "attribute" and x.get("use") != "prohibited" and self._spazio():
                rif = _qn(x, x.get("ref"))
                vero = self.def_["attribute"].get(rif, (x, False))[0] if rif else x
                a: dict[str, Any] = {"n": vero.get("name") or (rif[1] if rif else ""), "ns": rif[0] if rif else None, "attr": True,
                                     "min": 1 if x.get("use") == "required" else 0, "t": "string"}  # fmt: skip
                if tipo := _qn(vero, vero.get("type")):
                    a["t"] = self.tipo(tipo, MAX_PROFONDITA, pila).get("t") or "string"
                figli.append(a)
        return figli


def file_caricati(file: list[tuple[str, bytes]]) -> dict[str, bytes]:
    """WSDL e XSD caricati, anche in uno zip; nomi senza cartelle."""
    uscita: dict[str, bytes] = {}
    for nome, dati in file:
        if not nome.lower().endswith(".zip"):
            uscita[nome] = dati
            continue
        try:
            with zipfile.ZipFile(io.BytesIO(dati)) as z:
                voci = [i for i in z.infolist() if i.filename.lower().endswith((".wsdl", ".xsd", ".xml"))]
                if len(voci) > MAX_DOCUMENTI or sum(i.file_size for i in voci) > MAX_TOTALE:
                    raise ErroreSoap(f"Lo zip contiene troppi file o è troppo grande (al massimo {MAX_DOCUMENTI} file)")
                for i in voci:
                    with z.open(i) as f:
                        uscita[i.filename] = f.read(MAX_BYTE + 1)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
            raise ErroreSoap(f"{nome} non è uno zip leggibile") from e
    return uscita


async def leggi(url: str = "", scarica: Scarica | None = None, file: dict[str, bytes] | None = None) -> dict[str, Any]:
    """Struttura del servizio da un indirizzo o dai file caricati (il WSDL e i suoi schemi)."""
    insieme = _Insieme(scarica, file or {})
    if file:
        radici = [(n, leggi_xml(d, n)) for n, d in file.items() if len(d) <= MAX_BYTE]
        wsdl = [(n, r) for n, r in radici if r.tag == _w("definitions") or locale(r) == "description"]
        if not wsdl:
            raise ErroreSoap("Tra i file caricati non c'è un WSDL (elemento «definitions») o supera il limite di dimensione")
        # il WSDL principale è quello con il servizio: gli altri arrivano dagli import, ma si aggiungono comunque
        for n, r in sorted(wsdl, key=lambda x: x[1].find(_w("service")) is None):
            nome = PurePosixPath(n.replace("\\", "/")).name
            if f"{nome}|" not in insieme.visti:
                insieme.visti.add(f"{nome}|")
                await insieme.documento(r, nome)
    else:
        if not scarica:
            raise ErroreSoap("Manca l'indirizzo del WSDL")
        u = urlsplit(url)
        insieme.sito = (u.scheme, u.hostname, u.port)
        await insieme.aggiungi(url, url)
    return _descrivi(insieme)


def _indice(insieme: _Insieme, nome: str) -> dict[tuple[str, str], etree._Element]:
    return {(w.get("targetNamespace") or "", e.get("name")): e for w in insieme.wsdl for e in w.findall(_w(nome)) if e.get("name")}


def _soap(e: etree._Element, nome: str) -> tuple[etree._Element, str] | None:
    for x in e:
        if isinstance(x.tag, str) and locale(x) == nome and (v := _SOAP.get(etree.QName(x).namespace)):
            return x, v
    return None


def _descrivi(insieme: _Insieme) -> dict[str, Any]:
    tipi = _Tipi(insieme.schemi, insieme.avvisi)
    messaggi, porte, binding = (_indice(insieme, n) for n in ("message", "portType", "binding"))
    operazioni: list[dict[str, Any]] = []
    viste: set[tuple] = set()
    titolo = ""
    for w in insieme.wsdl:
        for servizio in w.findall(_w("service")):
            titolo = titolo or servizio.get("name") or ""
            for porta in servizio.findall(_w("port")):
                b = binding.get(_qn(porta, porta.get("binding")) or ("", ""))
                indirizzo, sb = _soap(porta, "address"), _soap(b, "binding") if b is not None else None
                if b is None or sb is None or indirizzo is None:
                    continue  # porte HTTP GET/POST o senza SOAP
                pt = porte.get(_qn(b, b.get("type")) or ("", ""))
                for bo in b.findall(_w("operation")):
                    if (k := (servizio.get("name"), porta.get("name"), bo.get("name"))) in viste:
                        continue
                    viste.add(k)
                    if len(operazioni) >= MAX_OPERAZIONI:
                        tipi._avvisa(f"Elencate solo le prime {MAX_OPERAZIONI} operazioni")
                        break
                    operazioni.append(_operazione(bo, pt, sb, servizio, porta, indirizzo[0], messaggi, tipi))
    if not operazioni:
        raise ErroreSoap("Il WSDL non descrive nessuna operazione SOAP" + (f" ({insieme.avvisi[0]})" if insieme.avvisi else ""))
    return {"titolo": titolo, "operazioni": operazioni, "avvisi": insieme.avvisi}


def _operazione(bo, pt, sb, servizio, porta, indirizzo, messaggi, tipi: _Tipi) -> dict[str, Any]:
    nome = bo.get("name") or ""
    so = _soap(bo, "operation")
    stile = (so[0].get("style") if so else None) or sb[0].get("style") or "document"
    corpi, usi = {}, {}
    for verso in ("input", "output"):
        x = bo.find(_w(verso))
        c = None if x is None else next((y for y in x.iter() if isinstance(y.tag, str) and locale(y) == "body" and etree.QName(y).namespace in _SOAP), None)
        corpi[verso], usi[verso] = c, (c.get("use") if c is not None else None) or "literal"
    astratta = next((o for o in (pt.findall(_w("operation")) if pt is not None else []) if o.get("name") == nome), None)
    uscita = {"chiave": f"{servizio.get('name')}/{porta.get('name')}/{nome}", "servizio": servizio.get("name"), "porta": porta.get("name"),
              "nome": nome, "testo": "", "endpoint": (indirizzo.get("location") or "").strip(), "soap": sb[1],
              "azione": (so[0].get("soapAction") if so else None) or "", "stile": stile, "uso": usi["input"]}  # fmt: skip
    if astratta is not None and (doc := astratta.find(_w("documentation"))) is not None:
        uscita["testo"] = " ".join("".join(doc.itertext()).split())[:500]
    for verso, chiave in (("input", "ingresso"), ("output", "uscita")):
        x = astratta.find(_w(verso)) if astratta is not None else None
        m = messaggi.get(_qn(x, x.get("message")) or ("", "")) if x is not None else None
        uscita[chiave] = _messaggio(m, corpi[verso], stile, nome + ("Response" if verso == "output" else ""), tipi)
    return uscita


def _messaggio(m, corpo, stile: str, nome: str, tipi: _Tipi) -> dict[str, Any]:
    tipi.conto = 0
    parti = [] if m is None else m.findall(_w("part"))
    if corpo is not None and corpo.get("parts") is not None:
        volute = corpo.get("parts").split()
        parti = [p for p in parti if p.get("name") in volute]
    campi = []
    for p in parti:
        if el := _qn(p, p.get("element")):
            campi.append(tipi.elemento(el))
        elif t := _qn(p, p.get("type")):
            campi.append({"n": p.get("name"), "ns": None, "min": 1, **tipi.tipo(t, 0, ())})
    if stile == "rpc":
        ns = corpo.get("namespace") if corpo is not None else None
        return {"involucro": [ns or "", nome], "campi": campi}
    if len(campi) == 1 and (campi[0].get("figli") or not campi[0].get("t")):  # l'elemento unico fa da involucro
        return {"involucro": [campi[0]["ns"] or "", campi[0]["n"]], "campi": campi[0].get("figli") or []}
    return {"involucro": None, "campi": campi}


def piatti(campi: list[dict], prima: str = "", ripetuto: str = "") -> list[dict[str, Any]]:
    """Campi in elenco, con il percorso: per scegliere e per le proposte. `elenco` = percorso dell'elemento ripetuto più vicino."""
    uscita = []
    for c in campi:
        nome = f"@{c['n']}" if c.get("attr") else c["n"]
        p = f"{prima}{nome}"
        vicino = p if c.get("rip") else ripetuto
        uscita.append({"percorso": p, "nome": c["n"], "tipo": c.get("t") or ("gruppo" if c.get("figli") else "string"), "obbligatorio": bool(c.get("min")),
                       "ripetuto": bool(c.get("rip")), "elenco": vicino, "foglia": not c.get("figli"), "valori": c.get("valori")})  # fmt: skip
        uscita += piatti(c.get("figli") or [], f"{p}/", vicino)
    return uscita


def operazione(struttura: dict[str, Any] | None, chiave: str) -> dict[str, Any]:
    o = next((x for x in (struttura or {}).get("operazioni", []) if x["chiave"] == chiave), None)
    if o is None:
        raise ErroreSoap(f"L'operazione «{chiave}» non c'è nel WSDL letto: rileggi il WSDL o correggi la mappatura")
    return o
