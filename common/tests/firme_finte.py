"""Firme CAdES e PAdES per i test, con certificati creati sul momento. Persone e codici fiscali inventati."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID


class Persona:
    def __init__(self, nome: str, cognome: str, cf: str | None = None, *, ellittica: bool = True, giorni: int = 365, uso_firma: bool = True):
        self.chiave = ec.generate_private_key(ec.SECP256R1()) if ellittica else rsa.generate_private_key(65537, 2048)
        A = x509.NameAttribute
        soggetto = [A(NameOID.COMMON_NAME, f"{nome} {cognome}".upper()), A(NameOID.GIVEN_NAME, nome.upper()), A(NameOID.SURNAME, cognome.upper())]
        if cf:
            soggetto.append(A(NameOID.SERIAL_NUMBER, f"TINIT-{cf}"))
        emittente = x509.Name([A(NameOID.ORGANIZATION_NAME, "Prestatore di prova"), A(NameOID.COMMON_NAME, "CA di prova")])
        adesso = datetime.now(UTC)
        fine = adesso + timedelta(days=giorni)
        self.cert = (x509.CertificateBuilder().subject_name(x509.Name(soggetto)).issuer_name(emittente).public_key(self.chiave.public_key())
                     .serial_number(x509.random_serial_number()).not_valid_before(min(adesso, fine) - timedelta(days=700)).not_valid_after(fine)
                     .add_extension(x509.KeyUsage(not uso_firma, uso_firma, False, False, False, False, False, False, False), True)
                     .sign(self.chiave, hashes.SHA256()))  # fmt: skip

    def cades(self, contenuto: bytes, base64: bool = False) -> bytes:
        return self._cms(contenuto, [pkcs7.PKCS7Options.Binary], serialization.Encoding.PEM if base64 else serialization.Encoding.DER)

    def _cms(self, contenuto: bytes, opzioni, codifica=serialization.Encoding.DER) -> bytes:
        return pkcs7.PKCS7SignatureBuilder().set_data(contenuto).add_signer(self.cert, self.chiave, hashes.SHA256()).sign(codifica, opzioni)

    def pades(self, pdf: bytes) -> bytes:
        """Firma in coda al PDF (aggiornamento incrementale), con un campo firma sulla prima pagina."""
        radice = int(re.findall(rb"/Root (\d+) 0 R", pdf)[-1])
        quanti = int(re.findall(rb"/Size (\d+)", pdf)[-1])
        prima = int(re.findall(rb"startxref\s+(\d+)", pdf)[-1])
        n = int(re.search(rb"/Kids \[(\d+) 0 R", pdf)[1])
        vecchia = re.search(rb"\n%d 0 obj\n<<(.*?)>>\nendobj" % n, pdf, re.DOTALL)[1]
        catalogo = re.search(rb"\n%d 0 obj\n<<(.*?)>>\nendobj" % radice, pdf, re.DOTALL)[1]
        campo, firma, spazio = quanti, quanti + 1, 20000
        oggetti = {
            radice: b"<<" + catalogo + b" /AcroForm << /Fields [%d 0 R] /SigFlags 3 >> >>" % campo,
            n: b"<<" + vecchia + b" /Annots [%d 0 R] >>" % campo,
            campo: b"<< /Type /Annot /Subtype /Widget /FT /Sig /T (Firma1) /Rect [0 0 0 0] /P %d 0 R /V %d 0 R >>" % (n, firma),
            firma: b"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /ETSI.CAdES.detached /ByteRange [0 0000000000 0000000000 0000000000] /Contents <"
                   + b"0" * spazio + b"> /M (D:20261201101500+01'00') >>",
        }  # fmt: skip
        uscita, posizioni = bytearray(pdf), {}
        for k, v in oggetti.items():
            posizioni[k] = len(uscita)
            uscita += b"%d 0 obj\n" % k + v + b"\nendobj\n"
        xref = len(uscita)
        uscita += b"xref\n" + b"".join(b"%d 1\n%010d 00000 n \n" % (k, p) for k, p in sorted(posizioni.items()))
        uscita += b"trailer\n<< /Size %d /Root %d 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n" % (quanti + 2, radice, prima, xref)
        inizio = uscita.index(b"/Contents <" + b"0" * 100) + len(b"/Contents ")
        fine = inizio + spazio + 2
        intervallo = b"[0 %010d %010d %010d]" % (inizio, fine, len(uscita) - fine)
        dove = uscita.rindex(b"[0 0000000000 0000000000 0000000000]")
        uscita[dove : dove + len(intervallo)] = intervallo
        cms = self._cms(bytes(uscita[:inizio] + uscita[fine:]), [pkcs7.PKCS7Options.Binary, pkcs7.PKCS7Options.DetachedSignature])
        esa = cms.hex().encode()
        uscita[inizio + 1 : inizio + 1 + len(esa)] = esa
        return bytes(uscita)
