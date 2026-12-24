"""Fatture elettroniche inventate per i test: nessun dato vero. Le partite IVA e i CIG hanno solo la forma valida."""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from decimal import Decimal

CUP1, CUP2 = "J11B26000010001", "J11B26000020002"
PIVA_IMPRESA, PIVA_STUDIO, PIVA_ENTE, PIVA_ESTRANEA = "01234567897", "09876543217", "11223344554", "05556667771"
IBAN = "IT60X0542811101000000123456"
NS = "http://ivaservizi.agenziaentrate.gov.it/docs/xsd/fatture/v1.2"


def cig(n: int) -> str:
    """CIG della serie B con il codice di controllo giusto."""
    return f"B{n:06X}{(n * 211 + 422) % 4091:03X}"


CIG1, CIG2, CIG3 = cig(0x1A2B3C), cig(0x4D5E6F), cig(0x0F1E2D)


def riga(n: int, descrizione: str, totale: str, *, quantita: str | None = "1.00", prezzo: str | None = None, aliquota="22.00", natura=None, extra="") -> str:
    q = f"<Quantita>{quantita}</Quantita><UnitaMisura>cad</UnitaMisura>" if quantita else ""
    return (f"<DettaglioLinee><NumeroLinea>{n}</NumeroLinea><Descrizione>{descrizione}</Descrizione>{q}<PrezzoUnitario>{prezzo or totale}</PrezzoUnitario>"
            f"{extra}<PrezzoTotale>{totale}</PrezzoTotale><AliquotaIVA>{aliquota}</AliquotaIVA>"
            f"{f'<Natura>{natura}</Natura>' if natura else ''}</DettaglioLinee>")  # fmt: skip


def riepilogo(imponibile: str, imposta: str, *, aliquota="22.00", natura=None, esigibilita: str | None = "S") -> str:
    return (f"<DatiRiepilogo><AliquotaIVA>{aliquota}</AliquotaIVA>{f'<Natura>{natura}</Natura>' if natura else ''}"
            f"<ImponibileImporto>{imponibile}</ImponibileImporto><Imposta>{imposta}</Imposta>"
            f"{f'<EsigibilitaIVA>{esigibilita}</EsigibilitaIVA>' if esigibilita else ''}</DatiRiepilogo>")  # fmt: skip


def corpo(numero: str, data: str, righe: list[str], riepiloghi: list[str], *, totale: str | None, tipo="TD01", generali="", altri="", pagamento="",
          allegati="") -> str:  # fmt: skip
    t = f"<ImportoTotaleDocumento>{totale}</ImportoTotaleDocumento>" if totale else ""
    return (f"<FatturaElettronicaBody><DatiGenerali><DatiGeneraliDocumento><TipoDocumento>{tipo}</TipoDocumento><Divisa>EUR</Divisa>"
            f"<Data>{data}</Data><Numero>{numero}</Numero>{generali}{t}</DatiGeneraliDocumento>{altri}</DatiGenerali>"
            f"<DatiBeniServizi>{''.join(righe)}{''.join(riepiloghi)}</DatiBeniServizi>{pagamento}{allegati}</FatturaElettronicaBody>")  # fmt: skip


def fattura(*corpi: str, piva=PIVA_IMPRESA, nome="Impresa Esempio S.r.l.", formato="FPA12") -> bytes:
    """Senza prefissi: `con_prefisso` li aggiunge come fanno i diversi programmi."""
    return (f'<?xml version="1.0" encoding="UTF-8"?><FatturaElettronica xmlns="{NS}" versione="{formato}"><FatturaElettronicaHeader xmlns="">'
            f"<DatiTrasmissione><IdTrasmittente><IdPaese>IT</IdPaese><IdCodice>{PIVA_ESTRANEA}</IdCodice></IdTrasmittente>"
            f"<ProgressivoInvio>00001</ProgressivoInvio><FormatoTrasmissione>{formato}</FormatoTrasmissione><CodiceDestinatario>ABC123</CodiceDestinatario>"
            "</DatiTrasmissione><CedentePrestatore><DatiAnagrafici><IdFiscaleIVA><IdPaese>IT</IdPaese>"
            f"<IdCodice>{piva}</IdCodice></IdFiscaleIVA><CodiceFiscale>{piva}</CodiceFiscale><Anagrafica><Denominazione>{nome}</Denominazione></Anagrafica>"
            "<RegimeFiscale>RF01</RegimeFiscale></DatiAnagrafici><Sede><Indirizzo>Via Prova 1</Indirizzo><CAP>00000</CAP><Comune>Esempio</Comune>"
            "<Nazione>IT</Nazione></Sede></CedentePrestatore><CessionarioCommittente><DatiAnagrafici><IdFiscaleIVA><IdPaese>IT</IdPaese>"
            f"<IdCodice>{PIVA_ENTE}</IdCodice></IdFiscaleIVA><Anagrafica><Denominazione>Ente di prova</Denominazione></Anagrafica></DatiAnagrafici>"
            "<Sede><Indirizzo>Piazza Prova 2</Indirizzo><CAP>00000</CAP><Comune>Esempio</Comune><Nazione>IT</Nazione></Sede></CessionarioCommittente>"
            f"</FatturaElettronicaHeader>{''.join(c.replace('<FatturaElettronicaBody>', '<FatturaElettronicaBody xmlns="">', 1) for c in corpi)}"
            "</FatturaElettronica>").encode()  # fmt: skip


def contratto(cig_: str | None = None, cup: str | None = None, *, blocco="DatiContratto", righe=(), documento="CTR-1") -> str:
    r = "".join(f"<RiferimentoNumeroLinea>{n}</RiferimentoNumeroLinea>" for n in righe)
    return (f"<{blocco}>{r}<IdDocumento>{documento}</IdDocumento>{f'<CodiceCUP>{cup}</CodiceCUP>' if cup else ''}"
            f"{f'<CodiceCIG>{cig_}</CodiceCIG>' if cig_ else ''}</{blocco}>")  # fmt: skip


def pagamento(importo: str, scadenza: str | None = None, iban: str = IBAN) -> str:
    s = f"<DataScadenzaPagamento>{scadenza}</DataScadenzaPagamento>" if scadenza else ""
    return (f"<DatiPagamento><CondizioniPagamento>TP02</CondizioniPagamento><DettaglioPagamento><ModalitaPagamento>MP05</ModalitaPagamento>{s}"
            f"<ImportoPagamento>{importo}</ImportoPagamento><IBAN>{iban}</IBAN></DettaglioPagamento></DatiPagamento>")  # fmt: skip


def semplice(numero="12/PA", data="2026-03-10", imponibile="10000.00", *, cig_: str | None = CIG1, cup: str | None = CUP1, piva=PIVA_IMPRESA, sal: int | None = None,
             scadenza: str | None = "2026-05-09", tipo="TD01", nome="Impresa Esempio S.r.l.", collegata: str | None = None) -> bytes:  # fmt: skip
    """Una riga, IVA al 22% in scissione dei pagamenti."""
    i = Decimal(imponibile)
    iva = (i * 22 / 100).quantize(Decimal("0.01"))
    altri = contratto(cig_, cup) if cig_ or cup else ""
    altri += contratto(documento=collegata, blocco="DatiFattureCollegate") if collegata else ""
    altri += f"<DatiSAL><RiferimentoFase>{sal}</RiferimentoFase></DatiSAL>" if sal else ""
    return fattura(corpo(numero, data, [riga(1, "Lavori di manutenzione", imponibile)], [riepilogo(imponibile, str(iva))], totale=str(i + iva), tipo=tipo,
                         altri=altri, pagamento=pagamento(imponibile, scadenza)), piva=piva, nome=nome)  # fmt: skip


def lotto() -> bytes:
    """Due documenti nello stesso file, su due contratti."""
    a = corpo("L/1", "2026-04-01", [riga(1, "Canone gennaio", "500.00")], [riepilogo("500.00", "110.00")], totale="610.00", altri=contratto(CIG1))
    b = corpo("L/2", "2026-04-01", [riga(1, "Canone febbraio", "700.00")], [riepilogo("700.00", "154.00")], totale="854.00", altri=contratto(CIG2))
    return fattura(a, b)


def parcella() -> bytes:
    """Professionista: cassa 4%, ritenuta d'acconto 20%, IVA non in scissione, bollo assente, totale calcolabile."""
    generali = ("<DatiRitenuta><TipoRitenuta>RT01</TipoRitenuta><ImportoRitenuta>200.00</ImportoRitenuta><AliquotaRitenuta>20.00</AliquotaRitenuta>"
                "<CausalePagamento>A</CausalePagamento></DatiRitenuta><DatiCassaPrevidenziale><TipoCassa>TC04</TipoCassa><AlCassa>4.00</AlCassa>"
                "<ImportoContributoCassa>40.00</ImportoContributoCassa><AliquotaIVA>22.00</AliquotaIVA></DatiCassaPrevidenziale>")  # fmt: skip
    return fattura(corpo("7", "2026-02-20", [riga(1, "Progetto esecutivo", "1000.00", quantita=None)], [riepilogo("1040.00", "228.80", esigibilita="I")],
                         totale=None, tipo="TD06", generali=generali, altri=contratto(CIG3), pagamento=pagamento("1068.80")),
                   piva=PIVA_STUDIO, nome="Studio Esempio")  # fmt: skip


def con_prefisso(xml: bytes, prefisso: str) -> bytes:
    """La stessa fattura con il prefisso di namespace sulla radice («p:», «ns2:», «b:»...)."""
    t = xml.decode().replace(f'<FatturaElettronica xmlns="{NS}"', f'<{prefisso}:FatturaElettronica xmlns:{prefisso}="{NS}"')
    return t.replace("</FatturaElettronica>", f"</{prefisso}:FatturaElettronica>").replace(' xmlns=""', "").encode()


def con_tutto_prefissato(xml: bytes, prefisso: str = "n0") -> bytes:
    """Tutti gli elementi nel namespace, con il prefisso: non è previsto dallo schema ma si incontra."""
    from lxml import etree

    radice = etree.fromstring(xml)
    nuova = etree.Element(f"{{{NS}}}FatturaElettronica", nsmap={prefisso: NS}, versione="FPA12")

    def copia(da, a):
        for x in da:
            y = etree.SubElement(a, f"{{{NS}}}{etree.QName(x).localname}")
            y.text = x.text
            copia(x, y)

    copia(radice, nuova)
    return etree.tostring(nuova, xml_declaration=True, encoding="UTF-8")


def allegato(nome: str, contenuto: bytes, formato="PDF") -> str:
    return (f"<Allegati><NomeAttachment>{nome}</NomeAttachment><FormatoAttachment>{formato}</FormatoAttachment>"
            f"<Attachment>{base64.b64encode(contenuto).decode()}</Attachment></Allegati>")  # fmt: skip


def firma(contenuto: bytes) -> bytes:
    """Busta CAdES (DER) con un certificato di prova creato sul momento."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import pkcs7
    from cryptography.x509.oid import NameOID

    chiave = ec.generate_private_key(ec.SECP256R1())
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Firma di prova")])
    cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(chiave.public_key()).serial_number(1)
            .not_valid_before(datetime(2026, 1, 1, tzinfo=UTC)).not_valid_after(datetime(2036, 1, 1, tzinfo=UTC)).sign(chiave, hashes.SHA256()))  # fmt: skip
    return (pkcs7.PKCS7SignatureBuilder().set_data(contenuto).add_signer(cert, chiave, hashes.SHA256())
            .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.Binary]))  # fmt: skip


def metadati(nome_file: str, sdi: str) -> bytes:
    return (f'<?xml version="1.0"?><types:MetadatiInvioFile xmlns:types="http://www.fatturapa.gov.it/sdi/messaggi/v1.0" versione="1.0">'
            f"<IdentificativoSdI>{sdi}</IdentificativoSdI><NomeFile>{nome_file}</NomeFile><CodiceDestinatario>ABC123</CodiceDestinatario>"
            "</types:MetadatiInvioFile>").encode()  # fmt: skip


def pdf(testo: str) -> bytes:
    """PDF minimo con una riga di testo per riga (Helvetica, WinAnsi)."""
    comandi = "BT /F1 10 Tf 40 800 Td 14 TL " + " ".join(
        f"({r.replace(chr(92), '').replace('(', '[').replace(')', ']')}) Tj T*" for r in testo.splitlines()) + " ET"
    flusso = comandi.encode("cp1252")
    oggetti = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
               b"<< /Length %d >>\nstream\n" % len(flusso) + flusso + b"\nendstream"]  # fmt: skip
    out, posizioni = b"%PDF-1.4\n", []
    for i, o in enumerate(oggetti, 1):
        posizioni.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    inizio = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in posizioni)
    return out + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % inizio


PDF_COMPLETO = f"""Impresa Esempio S.r.l. - Via Prova 1, Esempio
P.IVA {PIVA_IMPRESA}
Spett.le Ente di prova
Partita IVA {PIVA_ENTE}
Fattura n. 45/2026 del 15/04/2026
CIG: {CIG1} CUP: {CUP1}
Lavori di manutenzione 2.000,00
Totale imponibile 2.000,00
IVA 22% 440,00
Totale documento 2.440,00
IBAN {IBAN}"""
