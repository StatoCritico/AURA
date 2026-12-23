"""Web service finto del protocollo Maggioli per i test (nessuna rete): WSDL e risposte come nella documentazione
WSProtocolloDM, con dati inventati."""

from __future__ import annotations

import base64
import re
from html import escape

import httpx

from common.protocollo.maggioli import Collegamento, Protocollo

URL = "http://protocollo.example.it:50080/client/services/ProtocolloSoap"
PDF = b"%PDF-1.4 finto"
OPERAZIONI = ("leggiProtocolloString", "leggiDocumentoString", "leggiDocumentoPlus", "RicercaPerCodiceFiscaleString", "annullaDocumento")


def documento(anno, numero, data, origine, oggetto, nomi, *, id_documento=None, riservato="N", errore=""):
    return {"anno": anno, "numero": numero, "data": data, "origine": origine, "oggetto": oggetto, "nomi": nomi, "id": id_documento or numero * 10,
            "riservato": riservato, "errore": errore}  # fmt: skip


class Finto:
    def __init__(self, documenti=(), *, operazioni=OPERAZIONI, per_iva=None):
        self.documenti = {(d["anno"], d["numero"]): d for d in documenti}
        self.operazioni, self.per_iva = operazioni, per_iva or {}
        self.richieste: list[tuple[str, str]] = []
        self.guasto: Exception | None = None

    def http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self._rispondi))

    def crea(self, c: Collegamento) -> Protocollo:
        self.collegamento = c
        return Protocollo(c, http=self.http())

    def _rispondi(self, r: httpx.Request) -> httpx.Response:
        if self.guasto:
            raise self.guasto
        if r.method == "GET":
            voci = "".join(f'<w:operation name="{o}"><s:operation soapAction="urn:{o}"/></w:operation>' for o in self.operazioni)
            return httpx.Response(200, text='<w:definitions xmlns:w="http://schemas.xmlsoap.org/wsdl/" xmlns:s="http://schemas.xmlsoap.org/wsdl/soap/">'
                                  f"<w:binding>{voci}</w:binding></w:definitions>")  # fmt: skip
        corpo = r.content.decode()
        operazione = re.search(r"<soapenv:Body><tem:(\w+)>", corpo)[1]
        self.richieste.append((operazione, corpo))
        assert r.headers["SOAPAction"].strip('"').endswith(operazione)
        testo = corpo.replace("&lt;", "<").replace("&gt;", ">")

        def campo(n):
            m = re.search(rf"<(?:tem:)?{n}>([^<]*)<", testo)
            return m[1] if m else ""

        if operazione.lower().startswith("ricerca"):
            righe = "".join(f"<protocollo><IdDocumento>{d['id']}</IdDocumento><NumeroProtocollo>{d['numero']}</NumeroProtocollo><DataProtocollo>{d['data']}</DataProtocollo>"
                            f"<AnnoProtocollazione>{d['anno']}</AnnoProtocollazione><Origine>{d['origine']}</Origine><Oggetto>{escape(d['oggetto'])}</Oggetto>"
                            f"<Cognome>{escape(d['nomi'][0])}</Cognome><Nome/></protocollo>" for d in self.per_iva.get(campo("CodiceFiscale"), []))  # fmt: skip
            return self._busta(operazione, f"<ProtocolliSoggettoOut><Protocolli>{righe}</Protocolli><Messaggio/><Errore/></ProtocolliSoggettoOut>")
        if operazione.lower() == "leggidocumentostring":
            d = next((x for x in self.documenti.values() if str(x["id"]) == campo("IdDocumento")), None)
        else:
            d = self.documenti.get((int(campo("AnnoProtocollo")), int(campo("NumeroProtocollo"))))
        if d is None:
            return self._busta(operazione, "<DocumentoOut><Errore>Documento non trovato</Errore></DocumentoOut>")
        contenuto = base64.b64encode(PDF).decode() if operazione.lower() == "leggidocumentostring" else ""
        nomi = "".join(f"<MittenteDestinatario><IdSoggetto>1</IdSoggetto><CognomeNome>{escape(n)}</CognomeNome></MittenteDestinatario>" for n in d["nomi"])
        return self._busta(operazione, f"""<?xml version="1.0" encoding="ISO-8859-1"?><DocumentoOut><IdDocumento>{d['id']}</IdDocumento><AnnoProtocollo>{d['anno']}</AnnoProtocollo>
            <NumeroProtocollo>{d['numero']}</NumeroProtocollo><DataProtocollo>{d['data']}</DataProtocollo><Oggetto>{escape(d['oggetto'])}</Oggetto><Origine>{d['origine']}</Origine>
            <MittentiDestinatari>{nomi}</MittentiDestinatari><DocumentoRiservato>{d['riservato']}</DocumentoRiservato><Allegati><Allegato><TipoFile>pdf</TipoFile><ContentType>application/pdf</ContentType>
            <Image>{contenuto}</Image><IDBase>5</IDBase><NomeAllegato>lettera</NomeAllegato><Principale>S</Principale></Allegato></Allegati><Messaggio/><Errore>{d['errore']}</Errore></DocumentoOut>""")  # fmt: skip

    def _busta(self, operazione: str, risultato: str) -> httpx.Response:
        nome = operazione[0].upper() + operazione[1:]
        return httpx.Response(200, text='<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
                              f'<{nome}Response xmlns="http://tempuri.org/"><{nome}Result><![CDATA[{risultato}]]></{nome}Result></{nome}Response></soap:Body></soap:Envelope>')  # fmt: skip
