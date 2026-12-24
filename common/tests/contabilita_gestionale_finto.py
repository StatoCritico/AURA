"""Gestionale contabile SIMULATO per i test: WSDL, risposte e fatture inventati. Nessun nome viene da un prodotto vero.

Tre servizi nello stesso WSDL: `Documenti` document/literal con XSD importato e date all'italiana; `Mandati` rpc/literal in SOAP 1.2;
`Storico` rpc/encoded con accesso a sessione, XML dentro una stringa e multiRef.
"""

from __future__ import annotations

import base64
import re

import httpx
from lxml import etree

HOST = "gestionale-finto"
BASE = f"http://{HOST}:8080"
WSDL_URL = f"{BASE}/ws?wsdl"
UTENTE, PASSWORD = "aura_lettura", "S3greta&<prova>"

XSD_TIPI = b"""<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:c="urn:finto:comuni" targetNamespace="urn:finto:comuni" elementFormDefault="qualified">
  <xs:simpleType name="Stato"><xs:restriction base="xs:string"><xs:enumeration value="R"/><xs:enumeration value="L"/><xs:enumeration value="P"/></xs:restriction></xs:simpleType>
  <xs:complexType name="Base"><xs:sequence><xs:element name="IdDocumento" type="xs:string"/></xs:sequence></xs:complexType>
  <xs:complexType name="Fattura"><xs:complexContent><xs:extension base="c:Base"><xs:sequence>
    <xs:element name="NumeroFattura" type="xs:string"/><xs:element name="DataFattura" type="xs:string"/>
    <xs:element name="Fornitore"><xs:complexType><xs:sequence><xs:element name="RagioneSociale" type="xs:string"/><xs:element name="PIva" type="xs:string"/></xs:sequence></xs:complexType></xs:element>
    <xs:element name="CodiceCIG" type="xs:string" minOccurs="0"/><xs:element name="ImportoTotale" type="xs:string"/>
    <xs:element name="StatoFattura" type="c:Stato"/><xs:element name="Collegata" type="c:Fattura" minOccurs="0"/>
  </xs:sequence><xs:attribute name="anno" type="xs:int"/></xs:extension></xs:complexContent></xs:complexType>
</xs:schema>"""

WSDL = f"""<?xml version="1.0"?>
<w:definitions xmlns:w="http://schemas.xmlsoap.org/wsdl/" xmlns:s="http://schemas.xmlsoap.org/wsdl/soap/" xmlns:s12="http://schemas.xmlsoap.org/wsdl/soap12/"
  xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:t="urn:finto:ws" xmlns:c="urn:finto:comuni" xmlns:enc="http://schemas.xmlsoap.org/soap/encoding/"
  targetNamespace="urn:finto:ws" name="Finto">
 <w:types><xs:schema targetNamespace="urn:finto:ws" elementFormDefault="qualified">
   <xs:import namespace="urn:finto:comuni" schemaLocation="/ws?xsd=1"/>
   <xs:element name="ListaFatture"><xs:complexType><xs:sequence>
     <xs:element name="Filtro"><xs:complexType><xs:sequence>
       <xs:element name="CodiceCIG" type="xs:string" minOccurs="0"/><xs:element name="DataDa" type="xs:date" minOccurs="0"/><xs:element name="DataA" type="xs:date" minOccurs="0"/>
     </xs:sequence></xs:complexType></xs:element>
     <xs:element name="NumPagina" type="xs:int"/><xs:element name="RighePerPagina" type="xs:int"/><xs:element name="Lingua" type="xs:string"/>
   </xs:sequence></xs:complexType></xs:element>
   <xs:element name="ListaFattureResponse"><xs:complexType><xs:sequence>
     <xs:element name="Esito" type="xs:string"/><xs:element name="Messaggio" type="xs:string" minOccurs="0"/><xs:element name="TotaleRighe" type="xs:int"/>
     <xs:element name="Fatture"><xs:complexType><xs:sequence><xs:element name="Fattura" type="c:Fattura" minOccurs="0" maxOccurs="unbounded"/></xs:sequence></xs:complexType></xs:element>
   </xs:sequence></xs:complexType></xs:element>
   <xs:element name="FileFattura"><xs:complexType><xs:sequence><xs:element name="IdDocumento" type="xs:string"/></xs:sequence></xs:complexType></xs:element>
   <xs:element name="FileFatturaResponse"><xs:complexType><xs:sequence><xs:element name="NomeFile" type="xs:string"/><xs:element name="ContenutoFile" type="xs:base64Binary"/></xs:sequence></xs:complexType></xs:element>
   <xs:element name="InserisciFattura"><xs:complexType><xs:sequence><xs:element name="Xml" type="xs:string"/></xs:sequence></xs:complexType></xs:element>
   <xs:element name="RegistraLiquidazione"><xs:complexType><xs:sequence><xs:element name="IdDocumento" type="xs:string"/><xs:element name="DataLiquidazione" type="xs:date"/><xs:element name="ImportoLiquidato" type="xs:decimal"/><xs:element name="Atto" type="xs:string"/><xs:element name="Utente" type="xs:string"/></xs:sequence></xs:complexType></xs:element>
   <xs:element name="RegistraLiquidazioneResponse"><xs:complexType><xs:sequence><xs:element name="Esito" type="xs:string"/><xs:element name="NumLiquidazione" type="xs:string" minOccurs="0"/><xs:element name="Messaggio" type="xs:string" minOccurs="0"/></xs:sequence></xs:complexType></xs:element>
   <xs:complexType name="ElencoMandati"><xs:complexContent><xs:restriction base="enc:Array"><xs:attribute ref="enc:arrayType" w:arrayType="t:Mandato[]"/></xs:restriction></xs:complexContent></xs:complexType>
   <xs:complexType name="Mandato"><xs:sequence><xs:element name="NumMandato" type="xs:int" form="unqualified"/><xs:element name="DataMandato" type="xs:string" form="unqualified"/><xs:element name="ImpMandato" type="xs:decimal" form="unqualified"/></xs:sequence></xs:complexType>
 </xs:schema></w:types>
 <w:message name="LfIn"><w:part name="p" element="t:ListaFatture"/></w:message><w:message name="LfOut"><w:part name="p" element="t:ListaFattureResponse"/></w:message>
 <w:message name="FfIn"><w:part name="p" element="t:FileFattura"/></w:message><w:message name="FfOut"><w:part name="p" element="t:FileFatturaResponse"/></w:message>
 <w:message name="InIn"><w:part name="p" element="t:InserisciFattura"/></w:message>
 <w:message name="LiIn"><w:part name="p" element="t:RegistraLiquidazione"/></w:message><w:message name="LiOut"><w:part name="p" element="t:RegistraLiquidazioneResponse"/></w:message>
 <w:message name="StIn"><w:part name="IdDocumento" type="xs:string"/></w:message>
 <w:message name="StOut"><w:part name="StatoFattura" type="xs:string"/><w:part name="DataLiquidazione" type="xs:string"/><w:part name="NumMandato" type="xs:string"/><w:part name="ImportoPagato" type="xs:string"/></w:message>
 <w:message name="EnIn"><w:part name="Nome" type="xs:string"/><w:part name="Parola" type="xs:string"/></w:message><w:message name="EnOut"><w:part name="IdSessione" type="xs:string"/></w:message>
 <w:message name="MaIn"><w:part name="IdSessione" type="xs:string"/><w:part name="IdDocumento" type="xs:string"/></w:message><w:message name="MaOut"><w:part name="Mandati" type="t:ElencoMandati"/></w:message>
 <w:message name="BuIn"><w:part name="IdSessione" type="xs:string"/><w:part name="XmlIn" type="xs:string"/></w:message><w:message name="BuOut"><w:part name="Stato" type="xs:int"/><w:part name="XmlOut" type="xs:string"/></w:message>
 <w:portType name="DocPT">
   <w:operation name="ListaFatture"><w:documentation>Elenco
     delle fatture</w:documentation><w:input message="t:LfIn"/><w:output message="t:LfOut"/></w:operation>
   <w:operation name="FileFattura"><w:input message="t:FfIn"/><w:output message="t:FfOut"/></w:operation>
   <w:operation name="InserisciFattura"><w:input message="t:InIn"/></w:operation>
   <w:operation name="RegistraLiquidazione"><w:input message="t:LiIn"/><w:output message="t:LiOut"/></w:operation>
 </w:portType>
 <w:portType name="ManPT"><w:operation name="StatoFattura"><w:input message="t:StIn"/><w:output message="t:StOut"/></w:operation></w:portType>
 <w:portType name="StoPT">
   <w:operation name="ENTRA"><w:input message="t:EnIn"/><w:output message="t:EnOut"/></w:operation>
   <w:operation name="LEGGIMANDATI"><w:input message="t:MaIn"/><w:output message="t:MaOut"/></w:operation>
   <w:operation name="LEGGIBUDGET"><w:input message="t:BuIn"/><w:output message="t:BuOut"/></w:operation>
 </w:portType>
 <w:binding name="DocB" type="t:DocPT"><s:binding style="document" transport="http://schemas.xmlsoap.org/soap/http"/>
   <w:operation name="ListaFatture"><s:operation soapAction="urn:lista"/><w:input><s:body use="literal"/></w:input><w:output><s:body use="literal"/></w:output></w:operation>
   <w:operation name="FileFattura"><s:operation soapAction="urn:file"/><w:input><s:body use="literal"/></w:input><w:output><s:body use="literal"/></w:output></w:operation>
   <w:operation name="InserisciFattura"><s:operation soapAction="urn:ins"/><w:input><s:body use="literal"/></w:input></w:operation>
   <w:operation name="RegistraLiquidazione"><s:operation soapAction="urn:liq"/><w:input><s:body use="literal"/></w:input><w:output><s:body use="literal"/></w:output></w:operation>
 </w:binding>
 <w:binding name="ManB" type="t:ManPT"><s12:binding style="rpc" transport="http://schemas.xmlsoap.org/soap/http"/>
   <w:operation name="StatoFattura"><s12:operation soapAction="urn:stato"/><w:input><s12:body use="literal" namespace="urn:finto:rpc"/></w:input><w:output><s12:body use="literal" namespace="urn:finto:rpc"/></w:output></w:operation>
 </w:binding>
 <w:binding name="StoB" type="t:StoPT"><s:binding style="rpc" transport="http://schemas.xmlsoap.org/soap/http"/>
   {"".join(f'<w:operation name="{n}"><s:operation soapAction=""/><w:input><s:body use="encoded" encodingStyle="http://schemas.xmlsoap.org/soap/encoding/" namespace="urn:finto:sto"/></w:input><w:output><s:body use="encoded" encodingStyle="http://schemas.xmlsoap.org/soap/encoding/" namespace="urn:finto:sto"/></w:output></w:operation>' for n in ("ENTRA", "LEGGIMANDATI", "LEGGIBUDGET"))}
 </w:binding>
 <w:service name="Finto">
   <w:port name="Documenti" binding="t:DocB"><s:address location="{BASE}/ws"/></w:port>
   <w:port name="Mandati" binding="t:ManB"><s12:address location="{BASE}/ws"/></w:port>
   <w:port name="Storico" binding="t:StoB"><s:address location="{BASE}/ws"/></w:port>
 </w:service>
</w:definitions>""".encode()  # noqa: E501

DOC, MAN, STO = "Finto/Documenti", "Finto/Mandati", "Finto/Storico"

MAPPATURA = {
    "nome": "Servizio finto",
    "sessione": {"operazione": f"{STO}/ENTRA", "utente": "Nome", "password": "Parola", "identificativo": "IdSessione", "nome": "IdSessione",
                 "scaduta": ["sessione scaduta"]},
    "funzioni": {
        "elenco_fatture": {
            "operazione": f"{DOC}/ListaFatture", "fissi": {"Lingua": "it"}, "elenco": "Fatture/Fattura",
            "parametri": {"cig": {"percorso": "Filtro/CodiceCIG"}, "dal": {"percorso": "Filtro/DataDa"}, "al": {"percorso": "Filtro/DataA"},
                          "pagina": {"percorso": "NumPagina"}, "per_pagina": {"percorso": "RighePerPagina"}},
            "campi": {"id": {"percorso": "IdDocumento"}, "numero": {"percorso": "NumeroFattura"}, "data": {"percorso": "DataFattura", "formato": "gg/mm/aaaa"},
                      "fornitore": {"percorso": "Fornitore/RagioneSociale"}, "partita_iva": {"percorso": "Fornitore/PIva"}, "cig": {"percorso": "CodiceCIG"},
                      "totale": {"percorso": "ImportoTotale", "formato": "virgola"},
                      "stato": {"percorso": "StatoFattura", "valori": {"R": "ricevuta", "L": "liquidata", "P": "pagata"}}},
            "esito": {"percorso": "Esito", "buoni": ["OK"], "messaggio": "Messaggio"}, "pagine": {"righe": 2, "totale": "TotaleRighe"}},
        "fattura_xml": {"operazione": f"{DOC}/FileFattura", "parametri": {"id": {"percorso": "IdDocumento"}},
                        "campi": {"contenuto": {"percorso": "ContenutoFile"}, "nome_file": {"percorso": "NomeFile"}}},
        "stato_fattura": {"operazione": f"{MAN}/StatoFattura", "parametri": {"id": {"percorso": "IdDocumento"}},
                          "campi": {"stato": {"percorso": "StatoFattura", "valori": {"P": "pagata", "L": "liquidata", "R": "ricevuta"}},
                                    "liquidazione_data": {"percorso": "DataLiquidazione"}, "mandato_numero": {"percorso": "NumMandato"},
                                    "importo_pagato": {"percorso": "ImportoPagato", "formato": "centesimi"}}},
    },
}  # fmt: skip
MAPPATURA_SESSIONE = {**MAPPATURA, "funzioni": {
    "pagamenti": {"operazione": f"{STO}/LEGGIMANDATI", "elenco": "Mandati/*", "parametri": {"id": {"percorso": "IdDocumento"}},
                  "campi": {"mandato_numero": {"percorso": "NumMandato"}, "data": {"percorso": "DataMandato"}, "importo": {"percorso": "ImpMandato"}}},
    "autorizzazioni_spesa": {"operazione": f"{STO}/LEGGIBUDGET", "elenco": "XmlOut/xml()/RISPOSTA/BUDGET", "parametri": {"codice": {"percorso": "XmlIn/xml()/RICHIESTA/CODICE"}},
                             "campi": {"codice": {"percorso": "@cod"}, "importo": {"percorso": "IMPORTO", "formato": "virgola"},
                                       "residuo": {"percorso": "RESIDUO", "formato": "virgola"}, "descrizione": {"percorso": "/XmlOut/xml()/RISPOSTA/TITOLO"}},
                             "esito": {"percorso": "Stato", "buoni": ["0"], "messaggio": "XmlOut"}}}}  # fmt: skip


def fattura_xml(numero: str, data: str, imponibile: str, cig: str = "", piva: str = "01234567897", tipo: str = "TD01") -> bytes:
    """FatturaPA inventata, minima, con prefisso di namespace insolito."""
    iva = f"{float(imponibile) * 0.22:.2f}"
    totale = f"{float(imponibile) + float(iva):.2f}"
    rif = f"<DatiContratto><IdDocumento>1</IdDocumento><CodiceCIG>{cig}</CodiceCIG></DatiContratto>" if cig else ""
    sede = "<Sede><Indirizzo>Via di prova</Indirizzo><CAP>00000</CAP><Comune>Prova</Comune><Nazione>IT</Nazione></Sede>"
    return f"""<?xml version="1.0" encoding="UTF-8"?><zz:FatturaElettronica xmlns:zz="http://ivaservizi.agenziaentrate.gov.it/docs/xsd/fatture/v1.2" versione="FPA12"><FatturaElettronicaHeader>
<DatiTrasmissione><IdTrasmittente><IdPaese>IT</IdPaese><IdCodice>{piva}</IdCodice></IdTrasmittente><ProgressivoInvio>1</ProgressivoInvio><FormatoTrasmissione>FPA12</FormatoTrasmissione><CodiceDestinatario>ABC123</CodiceDestinatario></DatiTrasmissione>
<CedentePrestatore><DatiAnagrafici><IdFiscaleIVA><IdPaese>IT</IdPaese><IdCodice>{piva}</IdCodice></IdFiscaleIVA><CodiceFiscale>RSSMRA80A01H501U</CodiceFiscale><Anagrafica><Denominazione>Impresa di prova srl</Denominazione></Anagrafica><RegimeFiscale>RF01</RegimeFiscale></DatiAnagrafici>{sede}</CedentePrestatore>
<CessionarioCommittente><DatiAnagrafici><CodiceFiscale>00000000000</CodiceFiscale><Anagrafica><Denominazione>Ente di prova</Denominazione></Anagrafica></DatiAnagrafici>{sede}</CessionarioCommittente></FatturaElettronicaHeader>
<FatturaElettronicaBody><DatiGenerali><DatiGeneraliDocumento><TipoDocumento>{tipo}</TipoDocumento><Divisa>EUR</Divisa><Data>{data}</Data><Numero>{numero}</Numero><ImportoTotaleDocumento>{totale}</ImportoTotaleDocumento></DatiGeneraliDocumento>{rif}</DatiGenerali>
<DatiBeniServizi><DettaglioLinee><NumeroLinea>1</NumeroLinea><Descrizione>Lavori di prova</Descrizione><PrezzoUnitario>{imponibile}</PrezzoUnitario><PrezzoTotale>{imponibile}</PrezzoTotale><AliquotaIVA>22.00</AliquotaIVA></DettaglioLinee>
<DatiRiepilogo><AliquotaIVA>22.00</AliquotaIVA><ImponibileImporto>{imponibile}</ImponibileImporto><Imposta>{iva}</Imposta><EsigibilitaIVA>S</EsigibilitaIVA></DatiRiepilogo></DatiBeniServizi>
<DatiPagamento><CondizioniPagamento>TP02</CondizioniPagamento><DettaglioPagamento><ModalitaPagamento>MP05</ModalitaPagamento><DataScadenzaPagamento>2026-12-31</DataScadenzaPagamento><ImportoPagamento>{imponibile}</ImportoPagamento><IBAN>IT60X0542811101000000123456</IBAN></DettaglioPagamento></DatiPagamento></FatturaElettronicaBody></zz:FatturaElettronica>""".encode()  # noqa: E501


def busta(corpo: str, v: str = "1.1", stato: int = 200) -> httpx.Response:
    ns = "http://schemas.xmlsoap.org/soap/envelope/" if v == "1.1" else "http://www.w3.org/2003/05/soap-envelope"
    return httpx.Response(stato, text=f'<?xml version="1.0"?><SOAP-ENV:Envelope xmlns:SOAP-ENV="{ns}"><SOAP-ENV:Header/><SOAP-ENV:Body>{corpo}</SOAP-ENV:Body></SOAP-ENV:Envelope>',
                          headers={"content-type": "text/xml; charset=utf-8"})  # fmt: skip


class Gestionale:
    """Trasporto httpx: risponde come il servizio e tiene le richieste. `fatture` = [(id, numero, gg/mm/aaaa, cig, totale, stato)]."""

    def __init__(self, fatture: list[tuple] | None = None, file: dict[str, bytes] | None = None):
        self.fatture, self.file = fatture or [], file or {}
        self.richieste: list[httpx.Request] = []
        self.sessioni: list[str] = []
        self.valida = ""
        self.mtom = False
        self.guasto: httpx.Response | Exception | None = None

    def http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))

    def __call__(self, r: httpx.Request) -> httpx.Response:
        self.richieste.append(r)
        if r.method == "GET":
            return httpx.Response(200, content=XSD_TIPI if "xsd" in r.url.query.decode() else WSDL)
        if isinstance(self.guasto, Exception):
            raise self.guasto
        if self.guasto is not None:
            return self.guasto
        radice = etree.fromstring(r.content)
        corpo = next(x for x in radice if etree.QName(x).localname == "Body")[0]
        dati = {etree.QName(e).localname: (e.text or "") for e in corpo.iter()}
        return getattr(self, "_" + etree.QName(corpo).localname.lower())(dati, corpo)

    def _listafatture(self, d, corpo):
        assert etree.QName(corpo).namespace == "urn:finto:ws" and d["Lingua"] == "it"
        if d.get("CodiceCIG") == "ERRORE0000":
            return busta('<r:ListaFattureResponse xmlns:r="urn:finto:ws"><r:Esito>KO</r:Esito><r:Messaggio>CIG non trovato</r:Messaggio><r:TotaleRighe>0</r:TotaleRighe><r:Fatture/></r:ListaFattureResponse>')
        tutte = [f for f in self.fatture if not d.get("CodiceCIG") or f[3] == d["CodiceCIG"]]
        n, p = int(d["RighePerPagina"]), int(d["NumPagina"])
        righe = "".join(f'<k:Fattura anno="2026" xmlns:k="urn:finto:comuni"><k:IdDocumento>{i}</k:IdDocumento><k:NumeroFattura>{num}</k:NumeroFattura><k:DataFattura>{data}</k:DataFattura>'
                        f"<k:Fornitore><k:RagioneSociale>Impresa &amp; figli</k:RagioneSociale><k:PIva>01234567897</k:PIva></k:Fornitore><k:CodiceCIG>{cig}</k:CodiceCIG><k:ImportoTotale>{tot}</k:ImportoTotale>"
                        f"<k:StatoFattura>{st}</k:StatoFattura></k:Fattura>" for i, num, data, cig, tot, st in tutte[(p - 1) * n:p * n])  # fmt: skip
        return busta(f'<r:ListaFattureResponse xmlns:r="urn:finto:ws"><r:Esito>OK</r:Esito><r:TotaleRighe>{len(tutte)}</r:TotaleRighe><r:Fatture>{righe}</r:Fatture></r:ListaFattureResponse>')

    def _registraliquidazione(self, d, _):
        raise AssertionError("AURA non scrive nel gestionale")

    def _filefattura(self, d, _):
        dati = self.file.get(d["IdDocumento"])
        if dati is None:
            return busta('<SOAP-ENV:Fault><faultcode>SOAP-ENV:Client</faultcode><faultstring>Documento inesistente</faultstring><detail><e xmlns="urn:x">D404</e></detail></SOAP-ENV:Fault>', stato=500)
        testa = '<FileFatturaResponse xmlns="urn:finto:ws"><NomeFile>IT01234567897_{}.xml</NomeFile><ContenutoFile>{}</ContenutoFile></FileFatturaResponse>'
        if not self.mtom:
            return busta(testa.format(d["IdDocumento"], base64.b64encode(dati).decode()))
        principale = busta(testa.format(d["IdDocumento"], '<xop:Include xmlns:xop="http://www.w3.org/2004/08/xop/include" href="cid:file%40finto"/>')).content
        corpo = (b"--ZZ\r\nContent-Type: application/xop+xml\r\nContent-ID: <radice@finto>\r\n\r\n" + principale +
                 b"\r\n--ZZ\r\nContent-Type: application/octet-stream\r\nContent-Transfer-Encoding: binary\r\nContent-ID: <file@finto>\r\n\r\n" + dati + b"\r\n--ZZ--\r\n")  # fmt: skip
        return httpx.Response(200, content=corpo, headers={"content-type": 'multipart/related; type="application/xop+xml"; start="<radice@finto>"; boundary="ZZ"'})

    def _statofattura(self, d, corpo):
        assert etree.QName(corpo).namespace == "urn:finto:rpc"
        stato = next((f[5] for f in self.fatture if f[0] == d["IdDocumento"]), None)
        if stato is None:
            return busta("<SOAP-ENV:Fault><SOAP-ENV:Code><SOAP-ENV:Value>SOAP-ENV:Sender</SOAP-ENV:Value></SOAP-ENV:Code><SOAP-ENV:Reason><SOAP-ENV:Text xml:lang='it'>Fattura sconosciuta</SOAP-ENV:Text></SOAP-ENV:Reason></SOAP-ENV:Fault>", "1.2", 500)
        pagata = stato == "P"
        return busta(f'<x:StatoFatturaResponse xmlns:x="urn:finto:rpc"><StatoFattura>{stato}</StatoFattura><DataLiquidazione>{"20261105" if stato != "R" else ""}</DataLiquidazione>'
                     f'<NumMandato>{"M-77" if pagata else ""}</NumMandato><ImportoPagato>{"100000" if pagata else ""}</ImportoPagato></x:StatoFatturaResponse>', "1.2")  # fmt: skip

    # --- rpc/encoded a sessione

    def _entra(self, d, corpo):
        assert corpo[0].get("{http://www.w3.org/2001/XMLSchema-instance}type", "").endswith(":string")
        if (d["Nome"], d["Parola"]) != (UTENTE, PASSWORD):
            return busta("<SOAP-ENV:Fault><faultcode>SOAP-ENV:Server</faultcode><faultstring>Utente o password errati</faultstring></SOAP-ENV:Fault>", stato=500)
        self.valida = f"SESS{len(self.sessioni) + 1:04d}"
        self.sessioni.append(self.valida)
        return busta(f'<m:ENTRAResponse xmlns:m="urn:finto:sto" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><IdSessione xsi:type="xsd:string" xmlns:xsd="http://www.w3.org/2001/XMLSchema">{self.valida}</IdSessione></m:ENTRAResponse>')

    def _leggimandati(self, d, _):
        if d["IdSessione"] != self.valida:
            return busta("<SOAP-ENV:Fault><faultcode>SOAP-ENV:Server</faultcode><faultstring>Sessione scaduta</faultstring></SOAP-ENV:Fault>", stato=500)
        return busta('<m:LEGGIMANDATIResponse xmlns:m="urn:finto:sto"><Mandati href="#id0"/></m:LEGGIMANDATIResponse>'
                     '<multiRef id="id0"><item href="#id1"/><item href="#id2"/></multiRef>'
                     "<multiRef id=\"id1\"><NumMandato>10</NumMandato><DataMandato>05/11/2026</DataMandato><ImpMandato>600.00</ImpMandato></multiRef>"
                     "<multiRef id=\"id2\"><NumMandato>11</NumMandato><DataMandato>2026-11-20T00:00:00</DataMandato><ImpMandato>400.00</ImpMandato></multiRef>")  # fmt: skip

    def _leggibudget(self, d, _):
        if d["IdSessione"] != self.valida:
            return busta('<m:LEGGIBUDGETResponse xmlns:m="urn:finto:sto"><Stato>-9</Stato><XmlOut>Sessione scaduta</XmlOut></m:LEGGIBUDGETResponse>')
        assert re.fullmatch(r"<RICHIESTA><CODICE>[^<]+</CODICE></RICHIESTA>", d["XmlIn"]), d["XmlIn"]
        dentro = '<?xml version="1.0" encoding="ISO-8859-1"?><RISPOSTA><TITOLO>Manutenzioni</TITOLO><BUDGET cod="2026-12-1"><IMPORTO>10.000,00</IMPORTO><RESIDUO>2.500,50</RESIDUO></BUDGET></RISPOSTA>'
        return busta(f'<m:LEGGIBUDGETResponse xmlns:m="urn:finto:sto"><Stato>0</Stato><XmlOut><![CDATA[{dentro}]]></XmlOut></m:LEGGIBUDGETResponse>')
