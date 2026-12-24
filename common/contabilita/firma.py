"""Firme digitali dei documenti ricaricati (23/12/2026): riconoscimento e controllo di integrità.

[analizza] apre un file firmato CAdES (.p7m, anche in base64 o annidato) o PAdES (PDF) e controlla, per ogni firma: impronta
del contenuto, firma crittografica con la chiave del certificato, firmatario, data dichiarata, certificato non scaduto a
quella data. AURA NON verifica la catena di fiducia, l'elenco dei prestatori qualificati (eIDAS) né la revoca: l'esito è
«integra», non «valida legalmente». Tutto il contenuto è materiale esterno.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from asn1crypto import cms, core, tsp, x509  # noqa: F401 - tsp: riconosce le marche temporali
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.serialization import load_der_public_key

AVVERTENZA = ("AURA controlla che la firma sia integra (il documento non è cambiato e la firma corrisponde al certificato). Non verifica la "
              "catena di fiducia né la revoca del certificato: per il valore legale usa il software di firma.")  # fmt: skip
MAX_LIVELLI = 4
MAX_FIRME = 20
_IMPRONTE = {"sha256": hashes.SHA256, "sha384": hashes.SHA384, "sha512": hashes.SHA512, "sha1": hashes.SHA1, "sha224": hashes.SHA224}
_CF = re.compile(r"[A-Z]{6}[0-9LMNPQRSTUV]{2}[A-EHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]")
_BYTERANGE = re.compile(rb"/ByteRange\s*\[\s*(\d{1,12})\s+(\d{1,12})\s+(\d{1,12})\s+(\d{1,12})\s*\]")


class FirmaNonLeggibile(ValueError):
    pass


@dataclass
class Firma:
    tipo: str  # cades, pades
    firmatario: str | None = None
    codice_fiscale: str | None = None  # solo per il confronto: non esce mai da qui
    data: datetime | None = None  # dichiarata nella firma (senza fuso, ora italiana)
    emittente: str | None = None
    scadenza: datetime | None = None
    errori: list[str] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)
    livello: int = 0  # quante buste stanno fuori da questa
    fine: int = 0  # PAdES: dove finiscono i byte firmati

    @property
    def integra(self) -> bool:
        return not self.errori

    def vista(self) -> dict[str, Any]:
        return {"tipo": "CAdES (p7m)" if self.tipo == "cades" else "PAdES (PDF)", "firmatario": self.firmatario,
                "data": self.data.isoformat(timespec="seconds") if self.data else None, "emittente": self.emittente,
                "scadenza_certificato": self.scadenza.date().isoformat() if self.scadenza else None, "integra": self.integra,
                "errori": self.errori, "avvisi": self.avvisi}  # fmt: skip


@dataclass
class FileFirmato:
    firme: list[Firma] = field(default_factory=list)
    contenuti: list[bytes] = field(default_factory=list)  # dal file com'è fino al documento più interno

    @property
    def documento(self) -> bytes:
        return self.contenuti[-1]


# --------------------------------------------------------------------------- lettura


def analizza(contenuto: bytes, adesso: datetime | None = None) -> FileFirmato:
    """Tutte le firme del file. FirmaNonLeggibile se è una busta rovinata; senza firme `firme` è vuoto."""
    adesso = adesso or datetime.now(UTC)
    esito = FileFirmato(contenuti=[contenuto])
    for livello in range(MAX_LIVELLI + 1):
        busta = _busta(contenuto)
        if busta is None:
            break
        if livello == MAX_LIVELLI:
            raise FirmaNonLeggibile("Troppe buste di firma una dentro l'altra")
        incapsulato = busta["encap_content_info"]["content"]
        interno = bytes(incapsulato) if not isinstance(incapsulato, core.Void) and incapsulato.contents is not None else b""
        if not interno:
            raise FirmaNonLeggibile("La busta contiene la firma ma non il documento (firma separata): firma con il documento incluso")
        esito.firme += _firme(busta, interno, "cades", adesso, livello)
        contenuto = interno
        esito.contenuti.append(contenuto)
    if contenuto.startswith(b"%PDF-"):
        esito.firme += _firme_pdf(contenuto, adesso, len(esito.contenuti) - 1)
    return esito


def _busta(contenuto: bytes) -> cms.SignedData | None:
    der = contenuto
    if contenuto[:1] != b"\x30":
        t = contenuto.strip()
        if t.startswith(b"-----BEGIN"):
            t = b"".join(r for r in t.splitlines() if not r.startswith(b"-----"))
        if not t.startswith(b"MI"):
            return None
        try:
            der = base64.b64decode(t, validate=False)
        except (binascii.Error, ValueError):
            return None
    try:
        info = cms.ContentInfo.load(der)
        if info["content_type"].native != "signed_data":
            return None
        busta = info["content"]
        busta["signer_infos"], busta["encap_content_info"]["content"]  # noqa: B018 - legge davvero
        return busta
    except Exception as e:  # noqa: BLE001 - qualunque errore ASN.1
        if contenuto[:1] == b"\x30":
            raise FirmaNonLeggibile("La busta di firma è rovinata o incompleta") from e
        return None


def _firme(busta: cms.SignedData, dati: bytes, tipo: str, adesso: datetime, livello: int, dichiarata: datetime | None = None) -> list[Firma]:
    certificati = []
    if busta["certificates"].native is not None:
        certificati = [c.chosen for c in busta["certificates"] if c.name == "certificate"]
    uscita = []
    for s in list(busta["signer_infos"])[:MAX_FIRME]:
        f = Firma(tipo, livello=livello)
        try:
            _controlla(f, s, certificati, dati, adesso, dichiarata)
        except (InvalidSignature, UnsupportedAlgorithm, ValueError, TypeError, KeyError, NotImplementedError, OverflowError) as e:
            if not isinstance(e, InvalidSignature) and not f.errori:
                f.errori.append("Firma non controllabile: algoritmo o struttura non previsti")
            elif isinstance(e, InvalidSignature):
                f.errori.append("La firma non corrisponde al certificato: il file è stato modificato o rovinato")
        uscita.append(f)
    return uscita


def _controlla(f: Firma, s: cms.SignerInfo, certificati: list[x509.Certificate], dati: bytes, adesso: datetime, dichiarata: datetime | None) -> None:
    cert = _certificato(s, certificati)
    if cert is None:
        f.errori.append("Il certificato del firmatario non è nel file")
        return
    _firmatario(f, cert)
    nome_impronta = s["digest_algorithm"]["algorithm"].native
    if nome_impronta not in _IMPRONTE:
        raise UnsupportedAlgorithm(nome_impronta)
    if nome_impronta == "sha1":
        f.avvisi.append("Usa l'impronta SHA-1, non più ammessa per le firme digitali")
    impronta = hashlib.new(nome_impronta, dati).digest()
    attributi, firmati, quando = s["signed_attrs"], dati, dichiarata
    if attributi.native:
        valori = {a["type"].native: a["values"] for a in attributi}
        if "message_digest" not in valori or valori["message_digest"][0].native != impronta:
            f.errori.append("Il documento è stato modificato dopo la firma: l'impronta non corrisponde")
        if "signing_time" in valori:
            quando = valori["signing_time"][0].native
        _certificato_firmato(f, valori, cert)
        firmati = b"\x31" + attributi.dump()[1:]  # nella firma l'insieme ha il tag SET, non quello implicito [0]
    _verifica(s, cert, firmati, nome_impronta)
    riferimento = quando or adesso
    if riferimento.tzinfo is None:
        riferimento = riferimento.replace(tzinfo=UTC)
    if quando is None:
        f.avvisi.append("La firma non dichiara la data: il certificato è controllato a oggi")
    else:
        f.data = riferimento.astimezone(_roma()).replace(tzinfo=None)
        if (riferimento - adesso).total_seconds() > 86400:
            f.avvisi.append("La data dichiarata nella firma è nel futuro")
    validita = cert["tbs_certificate"]["validity"]
    dal, al = validita["not_before"].native, validita["not_after"].native
    f.scadenza = al.astimezone(_roma()).replace(tzinfo=None)
    if riferimento > al:
        f.errori.append(f"Il certificato era scaduto alla data della firma (scadenza {f.scadenza:%d/%m/%Y})")
    elif riferimento < dal:
        f.errori.append("Il certificato non era ancora valido alla data della firma")
    uso = cert.key_usage_value
    if uso is not None and "non_repudiation" not in uso.native:
        f.avvisi.append("Il certificato non è per la firma di documenti (forse è quello di autenticazione della carta): controlla nel software di firma")


def _roma():
    from zoneinfo import ZoneInfo

    return ZoneInfo("Europe/Rome")


def _certificato(s: cms.SignerInfo, certificati: list[x509.Certificate]) -> x509.Certificate | None:
    sid = s["sid"]
    for c in certificati:
        if sid.name == "issuer_and_serial_number":
            if c.serial_number == sid.chosen["serial_number"].native and c.issuer == sid.chosen["issuer"]:
                return c
        elif c.key_identifier == sid.chosen.native:
            return c
    return None


def _certificato_firmato(f: Firma, valori: dict[str, Any], cert: x509.Certificate) -> None:
    """L'attributo signing-certificate(-v2) lega la firma a un certificato: se c'è deve essere quello trovato."""
    for nome, predefinita in (("signing_certificate_v2", "sha256"), ("signing_certificate", "sha1")):
        if nome in valori:
            primo = valori[nome][0]["certs"][0]
            algoritmo = primo["hash_algorithm"]["algorithm"].native if nome.endswith("v2") else predefinita
            if primo["cert_hash"].native != hashlib.new(algoritmo, cert.dump()).digest():
                f.errori.append("Il certificato nel file non è quello usato per la firma")
            return


def _verifica(s: cms.SignerInfo, cert: x509.Certificate, dati: bytes, nome_impronta: str) -> None:
    chiave = load_der_public_key(cert.public_key.dump())
    algoritmo, firma = s["signature_algorithm"], s["signature"].native
    tipo = algoritmo["algorithm"].native
    if isinstance(chiave, rsa.RSAPublicKey):
        if tipo == "rsassa_pss":
            p = algoritmo["parameters"]
            h = _IMPRONTE[p["hash_algorithm"]["algorithm"].native]()
            mgf = _IMPRONTE[p["mask_gen_algorithm"]["parameters"]["algorithm"].native]()
            chiave.verify(firma, dati, padding.PSS(padding.MGF1(mgf), p["salt_length"].native), h)
        else:
            chiave.verify(firma, dati, padding.PKCS1v15(), _IMPRONTE[_impronta_firma(algoritmo, nome_impronta)]())
    elif isinstance(chiave, ec.EllipticCurvePublicKey):
        chiave.verify(firma, dati, ec.ECDSA(_IMPRONTE[_impronta_firma(algoritmo, nome_impronta)]()))
    else:
        raise UnsupportedAlgorithm("chiave")


def _impronta_firma(algoritmo, predefinita: str) -> str:
    try:
        return algoritmo.hash_algo
    except ValueError:  # «rsaEncryption» senza impronta: vale quella del documento
        return predefinita


def _firmatario(f: Firma, cert: x509.Certificate) -> None:
    def testo(v: Any) -> str:
        return " ".join(str(x) for x in (v if isinstance(v, list) else [v]) if x).strip()

    s = cert.subject.native
    nome = testo(f"{testo(s.get('given_name'))} {testo(s.get('surname'))}".strip() or s.get("common_name") or s.get("organization_name"))
    for v in (s.get("serial_number"), s.get("dn_qualifier"), s.get("common_name")):
        if m := _CF.search(testo(v).upper()):
            f.codice_fiscale = m.group(0)
            break
    f.firmatario = _CF.sub("", nome.upper()).strip(" /-") if _CF.search(nome.upper()) else nome or None
    e = cert.issuer.native
    f.emittente = testo(e.get("organization_name") or e.get("common_name")) or None


# --------------------------------------------------------------------------- PDF


def _firme_pdf(pdf: bytes, adesso: datetime, livello: int) -> list[Firma]:
    firme, fine = [], 0
    trovate = [tuple(int(x) for x in m.groups()) + (m.start(),) for m in _BYTERANGE.finditer(pdf)]
    for a, b, c, d, posizione in trovate[:MAX_FIRME]:
        if a == b == c == d == 0:
            continue  # campo preparato e non firmato
        f = Firma("pades", livello=livello)
        buco = pdf[b:c]
        if a != 0 or c < b or c + d > len(pdf) or buco[:1] != b"<" or buco[-1:] != b">":
            f.errori.append("L'area firmata del PDF non è coerente: file modificato o rovinato")
            firme.append(f)
            continue
        fine = max(fine, c + d)
        try:
            grezzo = binascii.unhexlify(re.sub(rb"\s", b"", buco[1:-1]))
            busta = cms.ContentInfo.load(grezzo)["content"]
            if busta["encap_content_info"]["content_type"].native == "tst_info":
                continue  # marca temporale del documento, non una firma
        except Exception:  # noqa: BLE001 - qualunque errore ASN.1
            f.errori.append("La firma dentro il PDF non si legge o è di un tipo non previsto")
            firme.append(f)
            continue
        nuove = _firme(busta, pdf[:b] + pdf[c : c + d], "pades", adesso, livello, _data_pdf(pdf, posizione, b, c))
        for f in nuove:
            f.fine = c + d
        firme += nuove
    if firme and pdf[fine:].strip():
        firme[-1].avvisi.append("Dopo l'ultima firma il file ha altri dati (es. marca temporale o dati di verifica)")
    return firme


def _data_pdf(pdf: bytes, posizione: int, b: int, c: int) -> datetime | None:
    """La data /M del dizionario della firma, per le firme che non la scrivono negli attributi."""
    inizio, fine = pdf.rfind(b"obj", 0, min(posizione, b)), pdf.find(b"endobj", max(posizione, c))
    zona = pdf[max(inizio, 0) : b] + pdf[c : fine if fine > 0 else c]
    m = re.search(rb"/M\s*\(D:(\d{14})(?:([+\-Z])(\d{2})?'?(\d{2})?)?", zona)
    if not m:
        return None
    fuso = f"{m[2].decode()}{(m[3] or b'00').decode()}{(m[4] or b'00').decode()}" if m[2] and m[2] != b"Z" else "+0000"
    try:
        return datetime.strptime(m[1].decode() + fuso, "%Y%m%d%H%M%S%z")
    except ValueError:
        return None


def impronta_pagine(pdf: bytes) -> str | None:
    """Impronta di ciò che si vede nelle pagine (testo, immagini e moduli), senza le firme: riconosce un documento che il
    programma di firma ha riscritto invece di aggiungere in fondo. None se il PDF non si legge."""
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, StreamObject

    h = hashlib.sha256()

    def risorse(o: Any, visti: set[int], profondita: int = 0) -> None:
        if profondita > 12:
            return
        if isinstance(o, IndirectObject):
            if o.idnum in visti:
                return
            visti.add(o.idnum)
            o = o.get_object()
        if isinstance(o, DictionaryObject):
            for k in sorted(o):
                if k in ("/Parent", "/P", "/Length", "/Filter", "/DecodeParms", "/Metadata"):
                    continue
                h.update(k.encode())
                risorse(o.raw_get(k), visti, profondita + 1)
            if isinstance(o, StreamObject):
                h.update(o.get_data())
        elif isinstance(o, ArrayObject):
            for x in list.__iter__(o):
                risorse(x, visti, profondita + 1)
        elif o is not None:
            h.update(str(o).encode())

    try:
        lettore = PdfReader(io.BytesIO(pdf))
        for p in lettore.pages:
            h.update(f"|{[float(x) for x in p.mediabox]}{p.rotation}".encode())
            contenuto = p.get_contents()
            h.update(contenuto.get_data() if contenuto is not None else b"")
            risorse(p.get("/Resources"), set())
            for a in p.get("/Annots") or []:  # un'annotazione aggiunta cambia quello che si vede; il riquadro della firma no
                a = a.get_object()
                if a.get("/FT") != "/Sig":
                    risorse(a, set())
    except Exception:  # noqa: BLE001 - PDF esterno, qualunque errore di lettura
        return None
    return h.hexdigest()


# --------------------------------------------------------------------------- confronto con il documento e con la persona


def corrisponde(f: FileFirmato, sha256: str, dimensione: int, pagine: str | None = None) -> tuple[int, bool] | None:
    """(livello del contenuto che è il documento scaricato, riscritto): uguale per impronta, o PDF firmato in coda ai byte originali, o PDF riscritto
    con le stesse pagine ([pagine] = impronta_pagine del documento). None se non è quel documento."""
    for i, c in enumerate(f.contenuti):
        if len(c) >= dimensione and hashlib.sha256(memoryview(c)[:dimensione]).hexdigest() == sha256:
            if len(c) == dimensione or c.startswith(b"%PDF-"):
                return i, False
    if pagine and f.documento.startswith(b"%PDF-") and any(x.tipo == "pades" for x in f.firme) and impronta_pagine(f.documento) == pagine:
        return len(f.contenuti) - 1, True
    return None


def firme_del_documento(f: FileFirmato, livello: int, dimensione: int) -> list[Firma]:
    """Le firme messe sul documento scaricato: le buste intorno e quelle aggiunte nel PDF dopo i byte originali (non le firme che il
    documento aveva già prima)."""
    return [x for x in f.firme if x.livello < livello or (x.tipo == "pades" and x.livello == livello and x.fine > dimensione)]


def aggiunte_innocue(originale: bytes, firmato: bytes) -> bool:
    """Un PDF firmato in coda all'originale mostra ancora le stesse pagine."""
    prima = impronta_pagine(originale)
    return prima is None or prima == impronta_pagine(firmato)


def parole(nome: str | None) -> set[str]:
    piano = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().upper()
    return {p for p in re.findall(r"[A-Z]+", piano) if p not in {"ING", "ARCH", "GEOM", "DOTT", "SSA", "DR", "AVV", "PER", "IND", "PROF"}}


def stessa_persona(f: Firma, cf_uguale: bool | None, nome: str | None) -> bool | None:
    """[cf_uguale]: esito del confronto dei codici fiscali, None se manca da una parte: allora vale il nome. None se non si può dire."""
    if cf_uguale is not None:
        return cf_uguale
    a, b = parole(f.firmatario), parole(nome)
    if len(a) < 2 or len(b) < 2:
        return None
    return a <= b or b <= a
