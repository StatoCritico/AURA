"""Lettura delle fatture elettroniche (FatturaPA FPA12 e fra privati FPR12, tracciato 1.2.x; 23/12/2026).

`leggi_file` accetta l'XML, la busta di firma .p7m (DER o base64, anche annidata), lo zip con più file e il PDF (che
restituisce com'è: lo legge fattura_pdf.py). Gli elementi si cercano per nome locale, quindi con qualunque prefisso di
namespace. Un file può contenere un lotto: ogni FatturaElettronicaBody diventa una [FatturaLetta]. I file di metadati e le
notifiche del Sistema di Interscambio non sono fatture: se ne tiene solo l'identificativo SdI.

Gli importi restano come nel file (positivi anche nelle note di credito: il segno è in `segno`). L'IBAN non esce da qui
intero: si conserva solo mascherato. Tutto il contenuto è materiale esterno: niente entità, DTD o rete, limiti di
dimensione. Specifiche: Allegato A dell'Agenzia delle entrate e regole tecniche FatturaPA (progettazione/aura_contabilita.md).
"""

from __future__ import annotations

import base64
import binascii
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath
from typing import Any

from lxml import etree

from common.contabilita.numeri import ZERO, somma, testo
from common.contratti.cig import cig_valido, cup_valido, normalizza

MASSIMO_ZIP_FILE = 500
MASSIMO_IMPORTO = Decimal(10000000000000)
TIPI_DOCUMENTO = {
    "TD01": "Fattura", "TD02": "Acconto o anticipo su fattura", "TD03": "Acconto o anticipo su parcella",
    "TD04": "Nota di credito", "TD05": "Nota di debito", "TD06": "Parcella",
    "TD16": "Integrazione fattura, reverse charge interno", "TD17": "Integrazione o autofattura per servizi dall'estero",
    "TD18": "Integrazione per acquisto di beni intracomunitari", "TD19": "Integrazione o autofattura per beni",
    "TD20": "Autofattura per regolarizzazione", "TD21": "Autofattura per splafonamento",
    "TD22": "Estrazione di beni da deposito IVA", "TD23": "Estrazione di beni da deposito IVA con versamento dell'IVA",
    "TD24": "Fattura differita, lettera a", "TD25": "Fattura differita, lettera b",
    "TD26": "Cessione di beni ammortizzabili", "TD27": "Autoconsumo o cessioni gratuite",
    "TD28": "Acquisti da San Marino con IVA", "TD29": "Comunicazione di omessa o irregolare fattura",
}  # fmt: skip
NOTA_CREDITO = "TD04"
# documenti emessi dal cessionario o fuori dal rapporto con il fornitore: non entrano nel quadro economico da soli
NON_DEL_FORNITORE = {"TD16", "TD17", "TD18", "TD19", "TD20", "TD21", "TD22", "TD23", "TD27", "TD28", "TD29"}
MODALITA_PAGAMENTO = {
    "MP01": "contanti", "MP02": "assegno", "MP03": "assegno circolare", "MP04": "contanti presso Tesoreria", "MP05": "bonifico",
    "MP06": "vaglia cambiario", "MP07": "bollettino bancario", "MP08": "carta di pagamento", "MP09": "RID", "MP10": "RID utenze",
    "MP11": "RID veloce", "MP12": "RIBA", "MP13": "MAV", "MP14": "quietanza erario", "MP15": "giroconto su conti di contabilità speciale",
    "MP16": "domiciliazione bancaria", "MP17": "domiciliazione postale", "MP18": "bollettino postale", "MP19": "SEPA Direct Debit",
    "MP20": "SEPA Direct Debit CORE", "MP21": "SEPA Direct Debit B2B", "MP22": "trattenuta su somme già riscosse", "MP23": "PagoPA",
}  # fmt: skip
# i cinque blocchi che possono portare CIG e CUP
BLOCCHI_RIFERIMENTI = {"DatiOrdineAcquisto": "ordine", "DatiContratto": "contratto", "DatiConvenzione": "convenzione",
                       "DatiRicezione": "ricezione", "DatiFattureCollegate": "fattura_collegata"}  # fmt: skip
# radici dei file dello SdI che non sono fatture
_SDI = {"MetadatiInvioFile", "FileMetadati", "RicevutaConsegna", "NotificaMancataConsegna", "RicevutaImpossibilitaRecapito",
        "NotificaScarto", "RicevutaScarto", "NotificaEsito", "NotificaDecorrenzaTermini", "AttestazioneTrasmissioneFattura",
        "NotificaEsitoCommittente", "ScartoEsitoCommittente"}  # fmt: skip
_CIG_NEL_TESTO = re.compile(r"\bC\.?I\.?G\.?\s*(?:n\.?|nr\.?|:|=|-)?\s*([A-Z0-9]{10})\b", re.IGNORECASE)
_CUP_NEL_TESTO = re.compile(r"\bC\.?U\.?P\.?\s*(?:n\.?|nr\.?|:|=|-)?\s*([A-Z]\d{2}[A-Z]\d{11})\b", re.IGNORECASE)
_RITENUTA_050 = re.compile(r"ritenut\w*[^.;]{0,60}(?:0[,.]50?\s*%|infortun)|(?:0[,.]50?\s*%)[^.;]{0,60}ritenut", re.IGNORECASE)
_IBAN_IT = re.compile(r"\bIT\s?\d{2}\s?[A-Z](?:\s?\d){10}(?:\s?[A-Z0-9]){12}\b", re.IGNORECASE)
_IBAN_ESTERO = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b|\b[A-Z]{2}\d{2}(?: [A-Z0-9]{4}){2,7}(?: [A-Z0-9]{1,3})?\b")


class FatturaNonLeggibile(ValueError):
    """Il file non è una fattura elettronica leggibile: il messaggio è per l'utente."""


@dataclass
class FatturaLetta:
    """I dati di un documento, con i nomi delle colonne di `fatture`."""

    numero: str = ""
    tipo_documento: str | None = None
    segno: int = 1
    data: date | None = None
    fornitore: str | None = None
    fornitore_piva: str | None = None
    fornitore_cf: str | None = None
    causale: str | None = None
    cig: list[str] = field(default_factory=list)
    cup: list[str] = field(default_factory=list)
    imponibile: Decimal | None = None
    iva: Decimal | None = None
    totale: Decimal | None = None
    cassa: Decimal | None = None
    ritenuta: Decimal | None = None
    bollo: Decimal | None = None
    split_payment: bool | None = None
    netto_a_pagare: Decimal | None = None
    data_scadenza: date | None = None
    riepiloghi: list[dict[str, Any]] = field(default_factory=list)
    righe: list[dict[str, Any]] = field(default_factory=list)
    dati: dict[str, Any] = field(default_factory=dict)
    avvisi: list[str] = field(default_factory=list)  # dati non letti
    posizione: int = 1  # nel lotto, da 1


@dataclass
class FileLetto:
    nome: str
    tipo: str  # xml, p7m, pdf
    contenuto: bytes  # come ricevuto
    xml: bytes | None = None  # senza busta di firma
    fatture: list[FatturaLetta] = field(default_factory=list)
    identificativo_sdi: str | None = None


@dataclass
class Lettura:
    file: list[FileLetto] = field(default_factory=list)
    metadati: dict[str, str] = field(default_factory=dict)  # nome del file della fattura (minuscolo) → identificativo SdI
    avvisi: list[tuple[str, str]] = field(default_factory=list)  # (nome del file, messaggio)


# --------------------------------------------------------------------------- file, firme, zip


def leggi_file(contenuto: bytes, nome: str, massimo: int = 50 * 1024 * 1024) -> Lettura:
    """Il contenuto di un file caricato. [massimo]: byte dopo la decompressione (zip). Un file che non si legge solleva
    FatturaNonLeggibile; dentro uno zip diventa un avviso e gli altri si leggono lo stesso."""
    nome = PurePosixPath((nome or "file").replace("\\", "/")).name or "file"
    if not contenuto:
        raise FatturaNonLeggibile("Il file è vuoto")
    esito = Lettura()
    if contenuto.startswith(b"PK\x03\x04") or nome.lower().endswith(".zip"):
        _leggi_zip(contenuto, massimo, esito)
    else:
        _leggi_uno(contenuto, nome, esito)
    abbina_metadati(esito.file, esito.metadati)
    return esito


def abbina_metadati(file: list[FileLetto], metadati: dict[str, str]) -> None:
    for f in file:
        f.identificativo_sdi = f.identificativo_sdi or metadati.get(radice_nome(f.nome))


def radice_nome(nome: str) -> str:
    return nome.lower().removesuffix(".p7m").removesuffix(".xml")


def _leggi_zip(contenuto: bytes, massimo: int, esito: Lettura) -> None:
    try:
        z = zipfile.ZipFile(io.BytesIO(contenuto))
        voci = [i for i in z.infolist() if not i.is_dir() and not PurePosixPath(i.filename).name.startswith((".", "~"))
                and not i.filename.startswith("__MACOSX/")]  # fmt: skip
    except (zipfile.BadZipFile, ValueError, OSError) as e:
        raise FatturaNonLeggibile("L'archivio zip non si apre") from e
    if len(voci) > MASSIMO_ZIP_FILE:
        raise FatturaNonLeggibile(f"L'archivio contiene {len(voci)} file: il massimo è {MASSIMO_ZIP_FILE}")
    resta = massimo
    for i in voci:
        nome = PurePosixPath(i.filename.replace("\\", "/")).name
        try:
            with z.open(i) as f:  # si legge davvero al massimo `resta`: la dimensione dichiarata può mentire
                interno = f.read(resta + 1)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, ValueError) as e:
            cifrato = isinstance(e, RuntimeError) and "password" in str(e).lower()
            esito.avvisi.append((nome, "File protetto da password" if cifrato else "File danneggiato nell'archivio"))
            continue
        except Exception as e:  # zlib.error e simili: archivio danneggiato
            esito.avvisi.append((nome, f"File danneggiato nell'archivio ({type(e).__name__})"))
            continue
        resta -= len(interno)
        if resta < 0:
            raise FatturaNonLeggibile("L'archivio decompresso è troppo grande: dividilo in più archivi")
        if interno.startswith(b"PK\x03\x04"):
            esito.avvisi.append((nome, "Archivio dentro l'archivio: estrailo e caricalo a parte"))
            continue
        try:
            _leggi_uno(interno, nome, esito)
        except FatturaNonLeggibile as e:
            esito.avvisi.append((nome, str(e)))
    if not esito.file and not esito.avvisi:
        raise FatturaNonLeggibile("L'archivio è vuoto")


def _leggi_uno(contenuto: bytes, nome: str, esito: Lettura) -> None:
    xml, firmato = sbusta(contenuto)
    if xml.lstrip()[:5] == b"%PDF-":
        esito.file.append(FileLetto(nome, "pdf", xml))
        return
    radice = _radice_xml(xml)
    locale = etree.QName(radice).localname
    if locale in _SDI:
        sdi, rif = _t(radice, "IdentificativoSdI"), _t(radice, "NomeFile")
        if sdi and rif:
            esito.metadati[radice_nome(rif)] = sdi[:40]
        esito.avvisi.append((nome, "File del Sistema di Interscambio (metadati o notifica), non è una fattura"
                             + (f": identificativo SdI {sdi} per {rif}" if sdi and rif else "")))  # fmt: skip
        return
    if locale == "FatturaElettronicaSemplificata":
        raise FatturaNonLeggibile("Fattura semplificata: il tracciato è diverso, inserisci i dati a mano")
    if locale != "FatturaElettronica":
        raise FatturaNonLeggibile(f"Non è una fattura elettronica (elemento principale «{locale[:60]}»)")
    fatture = _fatture(radice)
    esito.file.append(FileLetto(nome, "p7m" if firmato else "xml", contenuto, xml, fatture))


def sbusta(contenuto: bytes) -> tuple[bytes, bool]:
    """(documento, era firmato): toglie le buste CAdES, anche annidate o in base64. Non dice se la firma è valida."""
    from pa_common.errori import BustaNonValida
    from pa_common.ingresso import sbusta_p7m

    firmato = False
    for _ in range(4):
        try:
            interno = sbusta_p7m(contenuto)
        except BustaNonValida as e:
            raise FatturaNonLeggibile(str(e)) from e
        if interno is None:
            return contenuto, firmato
        contenuto, firmato = interno, True
    raise FatturaNonLeggibile("Troppe buste di firma annidate")


def _radice_xml(xml: bytes):
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", xml.replace(b"\x00", b"")[:200_000], re.IGNORECASE):
        raise FatturaNonLeggibile("Il file contiene una dichiarazione DOCTYPE, non ammessa in una fattura elettronica")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False, remove_comments=True,
                             remove_pis=True)  # fmt: skip
    try:
        radice = etree.fromstring(xml.lstrip() if xml[:1] != b"\xff" and xml[:1] != b"\xfe" else xml, parser)
    except (etree.XMLSyntaxError, ValueError) as e:
        raise FatturaNonLeggibile("Il file non è un XML leggibile, un PDF o una busta di firma .p7m") from e
    if radice is None or radice.getroottree().docinfo.doctype:
        raise FatturaNonLeggibile("Il file contiene una dichiarazione DOCTYPE, non ammessa in una fattura elettronica")
    return radice


# --------------------------------------------------------------------------- XML


def _figli(n, *percorso: str) -> list:
    nodi = [n] if n is not None else []
    for nome in percorso:
        nodi = [f for x in nodi for f in x if isinstance(f.tag, str) and etree.QName(f).localname == nome]
    return nodi


def _uno(n, *percorso: str):
    return next(iter(_figli(n, *percorso)), None)


def _t(n, *percorso: str) -> str | None:
    x = _uno(n, *percorso)
    v = " ".join((x.text or "").split()) if x is not None else ""
    return v or None


def _numero(n, *percorso: str) -> Decimal | None:
    v = _t(n, *percorso)
    if v is None:
        return None
    try:
        x = Decimal(v.replace(",", ".") if "." not in v else v)
    except InvalidOperation as e:
        raise FatturaNonLeggibile(f"{percorso[-1]}: «{v[:40]}» non è un numero") from e
    if not x.is_finite() or abs(x) > MASSIMO_IMPORTO:
        raise FatturaNonLeggibile(f"{percorso[-1]}: «{v[:40]}» non è un importo plausibile")
    return x


def _data(n, *percorso: str) -> date | None:
    try:
        return date.fromisoformat((_t(n, *percorso) or "")[:10])
    except ValueError:
        return None


def iban_mascherato(iban: str | None) -> str | None:
    """«IT60 … 3456»: abbastanza per riconoscerlo, non per usarlo."""
    v = re.sub(r"\s", "", iban or "")
    return f"{v[:4]} … {v[-4:]}" if len(v) >= 12 else ("…" if v else None)


def senza_iban(t: str | None) -> str | None:
    """Il testo con gli IBAN mascherati (quelli esteri solo se il codice di controllo torna)."""
    if not t:
        return t
    from common.riservatezza.rilevatore import iban_valido

    t = _IBAN_IT.sub(lambda m: iban_mascherato(m.group()) or "…", t)
    return _IBAN_ESTERO.sub(lambda m: iban_mascherato(m.group()) or "…" if iban_valido(re.sub(r"\s", "", m.group())) else m.group(), t)


def _soggetto(n) -> dict[str, str | None]:
    """Denominazione, partita IVA (senza IT, con il paese se estera) e codice fiscale di cedente o cessionario."""
    a = _uno(n, "DatiAnagrafici")
    paese, codice = _t(a, "IdFiscaleIVA", "IdPaese"), _t(a, "IdFiscaleIVA", "IdCodice")
    piva = None
    if codice:
        piva = re.sub(r"[\s.]", "", codice).upper()
        piva = piva.removeprefix("IT") if (paese or "IT").upper() == "IT" else f"{paese.upper()}{piva.removeprefix(paese.upper())}"
    nome = _t(a, "Anagrafica", "Denominazione") or " ".join(
        x for x in (_t(a, "Anagrafica", "Cognome"), _t(a, "Anagrafica", "Nome")) if x)
    cf = _t(a, "CodiceFiscale")
    return {"nome": nome or None, "piva": piva, "cf": cf.upper() if cf else None, "regime": _t(a, "RegimeFiscale")}


def _fatture(radice) -> list[FatturaLetta]:
    testata = _uno(radice, "FatturaElettronicaHeader")
    corpi = _figli(radice, "FatturaElettronicaBody")
    if testata is None or not corpi:
        raise FatturaNonLeggibile("La fattura elettronica è incompleta: manca la testata o il corpo")
    cedente = _soggetto(_uno(testata, "CedentePrestatore"))
    cessionario = _soggetto(_uno(testata, "CessionarioCommittente"))
    trasmissione = _uno(testata, "DatiTrasmissione")
    comuni = {
        "formato": _t(trasmissione, "FormatoTrasmissione") or radice.get("versione"),
        "progressivo_invio": _t(trasmissione, "ProgressivoInvio"),
        "codice_destinatario": _t(trasmissione, "CodiceDestinatario"),
        "cessionario": {k: cessionario[k] for k in ("nome", "piva", "cf")},
        "regime_fiscale": cedente["regime"],
    }
    return [_fattura(c, cedente, comuni, i, len(corpi)) for i, c in enumerate(corpi, 1)]


def _fattura(corpo, cedente: dict, comuni: dict, posizione: int, totale_corpi: int) -> FatturaLetta:
    g = _uno(corpo, "DatiGenerali")
    doc = _uno(g, "DatiGeneraliDocumento")
    tipo = _t(doc, "TipoDocumento")
    f = FatturaLetta(numero=_t(doc, "Numero") or "", tipo_documento=(tipo or "")[:4] or None, segno=-1 if tipo == NOTA_CREDITO else 1,
                     data=_data(doc, "Data"), fornitore=cedente["nome"], fornitore_piva=cedente["piva"], fornitore_cf=cedente["cf"],
                     posizione=posizione)  # fmt: skip
    if not f.numero or f.data is None:
        raise FatturaNonLeggibile("La fattura non ha il numero o la data")
    causali = [" ".join((c.text or "").split()) for c in _figli(doc, "Causale")]
    f.causale = senza_iban("\n".join(c for c in causali if c)) or None
    f.ritenuta = _somma(_figli(doc, "DatiRitenuta"), "ImportoRitenuta")
    f.cassa = _somma(_figli(doc, "DatiCassaPrevidenziale"), "ImportoContributoCassa")
    f.bollo = _numero(doc, "DatiBollo", "ImportoBollo")
    arrotondamento = _numero(doc, "Arrotondamento")

    riferimenti, da_righe = _riferimenti(g)
    for r in riferimenti:
        for chiave, elenco in (("cig", f.cig), ("cup", f.cup)):
            if r.get(chiave) and r[chiave] not in elenco:
                elenco.append(r[chiave])
    f.righe = _righe(corpo)
    if not f.cig or not f.cup:  # scritti nella causale o nelle descrizioni invece che nel loro campo
        testo_libero = " ".join([f.causale or "", *(r["descrizione"] or "" for r in f.righe[:200])])
        for chiave, elenco, espressione, valido in (("cig", f.cig, _CIG_NEL_TESTO, cig_valido), ("cup", f.cup, _CUP_NEL_TESTO, cup_valido)):
            if not elenco:
                trovati = list(dict.fromkeys(x for m in espressione.finditer(testo_libero) if valido(x := normalizza(m.group(1)))))
                elenco += trovati
                if trovati:
                    f.dati[f"{chiave}_dal_testo"] = True
    f.riepiloghi = [
        {"aliquota": testo(_numero(r, "AliquotaIVA")), "natura": _t(r, "Natura"), "imponibile": testo(_numero(r, "ImponibileImporto")),
         "imposta": testo(_numero(r, "Imposta")), "esigibilita": _t(r, "EsigibilitaIVA"),
         "arrotondamento": testo(_numero(r, "Arrotondamento")), "spese_accessorie": testo(_numero(r, "SpeseAccessorie")),
         "riferimento": (_t(r, "RiferimentoNormativo") or "")[:120] or None}
        for r in _figli(corpo, "DatiBeniServizi", "DatiRiepilogo")]  # fmt: skip
    if not f.riepiloghi:
        raise FatturaNonLeggibile("La fattura non ha i dati di riepilogo dell'IVA")
    imponibili, imposte = ([Decimal(r[k]) if r[k] else None for r in f.riepiloghi] for k in ("imponibile", "imposta"))
    f.imponibile, f.iva = somma(imponibili), somma(imposte)
    f.totale = _numero(doc, "ImportoTotaleDocumento")
    if f.totale is None:
        f.totale = f.imponibile + f.iva + (arrotondamento or ZERO)
        f.dati["totale_calcolato"] = True
    con_iva = [r["esigibilita"] for r, i in zip(f.riepiloghi, imposte, strict=True) if i]
    f.split_payment = "S" in con_iva if con_iva else False
    iva_fornitore = somma(i for r, i in zip(f.riepiloghi, imposte, strict=True) if r["esigibilita"] != "S")
    f.netto_a_pagare = f.imponibile + iva_fornitore - (f.ritenuta or ZERO)

    pagamenti = [
        {"condizioni": _t(p, "CondizioniPagamento"), "modalita": _t(d, "ModalitaPagamento"), "scadenza": _iso(_data(d, "DataScadenzaPagamento")),
         "importo": testo(_numero(d, "ImportoPagamento")), "iban": iban_mascherato(_t(d, "IBAN"))}
        for p in _figli(corpo, "DatiPagamento") for d in _figli(p, "DettaglioPagamento")]  # fmt: skip
    scadenze = [p["scadenza"] for p in pagamenti if p["scadenza"]]
    f.data_scadenza = date.fromisoformat(min(scadenze)) if scadenze else None  # la prima rata; le altre in `dati`
    if f.segno < 0 and f.imponibile < 0:  # nota di credito scritta con importi negativi: qui il segno è uno solo
        f.imponibile, f.iva, f.netto_a_pagare = -f.imponibile, -f.iva, -f.netto_a_pagare
        f.totale = abs(f.totale)
        f.dati["importi_negativi"] = True
    f.dati.update({
        **comuni, "lotto": {"posizione": posizione, "totale": totale_corpi} if totale_corpi > 1 else None,
        "divisa": _t(doc, "Divisa"), "arrotondamento": testo(arrotondamento),
        "riferimenti": riferimenti, "cig_per_riga": da_righe or None,
        "sal": [x for s in _figli(g, "DatiSAL") if (x := _t(s, "RiferimentoFase"))],
        "ritenute": [{"tipo": _t(r, "TipoRitenuta"), "importo": testo(_numero(r, "ImportoRitenuta")), "aliquota": testo(_numero(r, "AliquotaRitenuta")),
                      "causale": _t(r, "CausalePagamento")} for r in _figli(doc, "DatiRitenuta")],
        "casse": [{"tipo": _t(r, "TipoCassa"), "aliquota": testo(_numero(r, "AlCassa")), "importo": testo(_numero(r, "ImportoContributoCassa")),
                   "aliquota_iva": testo(_numero(r, "AliquotaIVA")), "natura": _t(r, "Natura")} for r in _figli(doc, "DatiCassaPrevidenziale")],
        "sconti": [{"tipo": _t(r, "Tipo"), "percentuale": testo(_numero(r, "Percentuale")), "importo": testo(_numero(r, "Importo"))}
                   for r in _figli(doc, "ScontoMaggiorazione")],
        "pagamenti_previsti": pagamenti,
        "allegati": [{k: v for k, v in a.items() if k != "nodo"} for a in _allegati(corpo)],
        "ritenuta_050_esposta": _ritenuta_esposta(corpo, f),
    })  # fmt: skip
    f.dati = {k: v for k, v in f.dati.items() if v not in (None, [], {})}
    return f


def _iso(v: date | None) -> str | None:
    return v.isoformat() if v else None


def _somma(nodi: list, campo: str) -> Decimal | None:
    valori = [x for n in nodi if (x := _numero(n, campo)) is not None]
    return somma(valori) if valori else None


def _riferimenti(generali) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """I riferimenti a ordini, contratti, convenzioni, ricezioni e fatture collegate; {numero della riga: CIG}."""
    trovati, per_riga = [], {}
    for blocco, tipo in BLOCCHI_RIFERIMENTI.items():
        for r in _figli(generali, blocco):
            cig, cup = normalizza(_t(r, "CodiceCIG")), normalizza(_t(r, "CodiceCUP"))
            linee = [x for n in _figli(r, "RiferimentoNumeroLinea") if (x := (n.text or "").strip()).isdigit()]
            voce = {"tipo": tipo, "documento": _t(r, "IdDocumento"), "data": _iso(_data(r, "Data")), "riga_documento": _t(r, "NumItem"),
                    "commessa": _t(r, "CodiceCommessaConvenzione"), "cig": cig or None, "cup": cup or None, "righe": linee}  # fmt: skip
            trovati.append({k: v for k, v in voce.items() if v})
            if cig:
                per_riga.update({n: cig for n in linee})
    return trovati[:200], per_riga


def _righe(corpo) -> list[dict[str, Any]]:
    righe = []
    for r in _figli(corpo, "DatiBeniServizi", "DettaglioLinee"):
        numero = _t(r, "NumeroLinea")
        righe.append({
            "numero": int(numero) if (numero or "").isdigit() and len(numero) < 9 else None, "descrizione": senza_iban(_t(r, "Descrizione")),
            "quantita": _numero(r, "Quantita"), "um": _t(r, "UnitaMisura"), "prezzo": _numero(r, "PrezzoUnitario"),
            "totale": _numero(r, "PrezzoTotale"), "aliquota": _numero(r, "AliquotaIVA"), "natura": _t(r, "Natura"),
            "sconti": [(_t(s, "Tipo"), _numero(s, "Percentuale"), _numero(s, "Importo")) for s in _figli(r, "ScontoMaggiorazione")],
        })  # fmt: skip
    return righe


def _ritenuta_esposta(corpo, f: FatturaLetta) -> bool:
    """La ritenuta dello 0,50% (art. 11, comma 6, D.Lgs. 36/2023) nominata nella causale, nelle righe o negli altri dati."""
    altri = [_t(a, "RiferimentoTesto") for r in _figli(corpo, "DatiBeniServizi", "DettaglioLinee") for a in _figli(r, "AltriDatiGestionali")]
    return any(_RITENUTA_050.search(t) for t in [f.causale, *(r["descrizione"] for r in f.righe), *altri] if t)


def _allegati(corpo) -> list[dict[str, Any]]:
    out = []
    for n in _figli(corpo, "Allegati"):
        dati = _uno(n, "Attachment")
        lunghezza = len(dati.text or "") * 3 // 4 if dati is not None else 0
        out.append({"nome": PurePosixPath((_t(n, "NomeAttachment") or "allegato").replace("\\", "/")).name[:120],
                    "formato": (_t(n, "FormatoAttachment") or "")[:10] or None, "dimensione": lunghezza, "nodo": dati})  # fmt: skip
    return out


def allegato(xml: bytes, posizione: int, indice: int) -> tuple[str, bytes]:
    """(nome, contenuto) dell'allegato [indice] (da 0) del documento [posizione] (da 1) del file."""
    corpi = _figli(_radice_xml(xml), "FatturaElettronicaBody")
    elenco = _allegati(corpi[posizione - 1]) if 0 < posizione <= len(corpi) else []
    if not 0 <= indice < len(elenco) or elenco[indice]["nodo"] is None:
        raise FatturaNonLeggibile("Allegato non trovato nella fattura")
    try:
        return elenco[indice]["nome"], base64.b64decode(elenco[indice]["nodo"].text or "", validate=False)
    except (binascii.Error, ValueError) as e:
        raise FatturaNonLeggibile("L'allegato non si legge") from e


def pdf_allegato(xml: bytes, posizione: int) -> bytes | None:
    """Il primo PDF incorporato nella fattura, se c'è."""
    corpi = _figli(_radice_xml(xml), "FatturaElettronicaBody")
    for i in range(len(_allegati(corpi[posizione - 1]))):
        try:
            contenuto = allegato(xml, posizione, i)[1]
        except FatturaNonLeggibile:
            continue
        if contenuto.startswith(b"%PDF-"):
            return contenuto
    return None
