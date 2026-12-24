"""Copia leggibile di una fattura e foglio di attestazione in PDF (23/12/2026), dai dati registrati in `fatture`.

Il documento di partenza resta il file XML (o p7m): la copia ne riporta nome e impronta SHA-256, così chi la firma sa a quale
file si riferisce. L'IBAN è mascherato come nel resto di AURA.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita.fatturapa import MODALITA_PAGAMENTO, TIPI_DOCUMENTO
from common.contabilita.modelli import Fattura, RigaFattura
from common.contabilita.numeri import euro
from common.contabilita.pdf_semplice import Pdf


def _giorno(v: Any) -> str:
    if isinstance(v, str) and len(v) >= 10:
        v = date.fromisoformat(v[:10])
    return f"{v:%d/%m/%Y}" if v else ""


def _numero(v: Decimal | None) -> str:
    """Quantità e prezzi: almeno due decimali, fino a cinque."""
    if v is None:
        return ""
    t = euro(v, 5)
    while t[-1] == "0" and len(t.split(",")[1]) > 2:
        t = t[:-1]
    return t


def _e(v: Any) -> str:
    return f"{euro(Decimal(str(v)))} €" if v not in (None, "") else ""


def _corta(t: str | None) -> str | None:
    """Il tracciato ammette al massimo 1000 caratteri: un testo molto più lungo è anomalo e si taglia dicendolo."""
    return t if not t or len(t) <= 5000 else t[:5000] + " [...] (testo completo nel file originale)"


def titolo(f: Fattura) -> str:
    return f"{TIPI_DOCUMENTO.get(f.tipo_documento or '', 'Fattura')} n. {f.numero} del {_giorno(f.data)}"


def _pagine_fattura(p: Pdf, f: Fattura, righe: Sequence[RigaFattura], codice: str) -> None:
    d = f.dati or {}
    p.paragrafo(titolo(f), 14, True)
    p.paragrafo(f"Copia leggibile della fattura elettronica, codice AURA {codice}", 8.5)
    p.linea()
    p.dati([("Fornitore", f.fornitore), ("Partita IVA", f.fornitore_piva), ("Codice fiscale", f.fornitore_cf),
            ("CIG", ", ".join(f.cig or [])), ("CUP", ", ".join(f.cup or [])), ("Causale", _corta(f.causale)),
            ("Identificativo SdI", f.identificativo_sdi), ("Ricevuta il", _giorno(f.data_ricezione))])  # fmt: skip
    riferimenti = [f"{r['tipo'].replace('_', ' ').capitalize()} {r.get('documento', '')}{' del ' + _giorno(r['data']) if r.get('data') else ''}"
                   for r in d.get("riferimenti", []) if r.get("documento")]  # fmt: skip
    p.dati([("Riferimenti", "; ".join(dict.fromkeys(riferimenti))), ("SAL", ", ".join(str(x) for x in d.get("sal", [])))])
    p.salto()
    if righe:
        p.tabella(["N.", "Descrizione", "Quantità", "UM", "Prezzo", "Totale", "IVA"],
                  [[r.numero, _corta(r.descrizione), _numero(r.quantita), r.um, _numero(r.prezzo), _numero(r.totale),
                    r.natura or (f"{r.aliquota.normalize():f}%".replace(".", ",") if r.aliquota is not None else "")] for r in righe],
                  [5, 46, 11, 6, 12, 13, 7], {2, 4, 5, 6})  # fmt: skip
        p.salto()
    if f.riepiloghi:
        p.tabella(["Aliquota", "Natura", "Imponibile", "Imposta", "Esigibilità"],
                  [[f"{str(r.get('aliquota') or '').replace('.', ',')}%" if r.get("aliquota") else "", r.get("natura"), _e(r.get("imponibile")), _e(r.get("imposta")),
                    {"S": "scissione dei pagamenti", "I": "immediata", "D": "differita"}.get(r.get("esigibilita") or "", "")] for r in f.riepiloghi],
                  [12, 10, 22, 22, 34], {2, 3})  # fmt: skip
        p.salto()
    p.dati([("Imponibile", _e(f.imponibile)), ("IVA", _e(f.iva)), ("Cassa previdenziale", _e(f.cassa)), ("Bollo", _e(f.bollo)),
            ("Ritenuta", _e(f.ritenuta)), ("Totale documento", _e(f.totale)), ("Netto da pagare", _e(f.netto_a_pagare))], 10)  # fmt: skip
    if f.segno < 0:
        p.paragrafo("Nota di credito: gli importi riducono quanto dovuto al fornitore.", 9, True)
    pagamenti = d.get("pagamenti_previsti", [])
    if pagamenti:
        p.salto()
        p.tabella(["Pagamento", "Scadenza", "Importo", "IBAN"], [[MODALITA_PAGAMENTO.get(x.get("modalita") or "", x.get("modalita")), _giorno(x.get("scadenza")),
                                                                  _e(x.get("importo")), x.get("iban")] for x in pagamenti], [30, 15, 20, 35], {2})  # fmt: skip
    if allegati := [a.get("nome") for a in d.get("allegati", []) if a.get("nome")]:
        p.salto()
        p.paragrafo("Allegati nel file della fattura: " + "; ".join(allegati), 8.5)
    p.salto()
    p.paragrafo(f"File originale: {f.nome_file or ''} - SHA-256 {f.sha256 or ''}" + (
        f" - documento {d['lotto']['posizione']} di {d['lotto']['totale']} nel file" if d.get("lotto") else ""), 7.5)  # fmt: skip


def _pagina_attestazione(p: Pdf, f: Fattura, codice: str, ente: str, attestazione: dict[str, Any], contratti: list[str], firmatario: str | None) -> None:
    p.paragrafo(ente, 11, True, centro=True)
    p.salto(14)
    p.paragrafo(attestazione["titolo"], 14, True, centro=True)
    p.salto(14)
    p.dati([("Fattura", titolo(f)), ("Fornitore", f.fornitore), ("Partita IVA", f.fornitore_piva), ("CIG", ", ".join(f.cig or [])),
            ("CUP", ", ".join(f.cup or [])), ("Contratto", "\n".join(contratti)), ("Imponibile", _e(f.imponibile)), ("IVA", _e(f.iva)),
            ("Totale", _e(f.totale)), ("Codice AURA", codice)], 10)  # fmt: skip
    p.salto(14)
    if attestazione.get("premessa"):
        p.paragrafo(attestazione["premessa"], 11)
        p.salto(4)
    for v in attestazione["voci"]:
        p.paragrafo(v, 11, rientro=14, segno="-")
        p.salto(3)
    p.salto(22)
    p.paragrafo(firmatario or "", 11, True)
    p.paragrafo("Documento da firmare digitalmente: senza firma non ha valore.", 8.5)


def pdf_fattura(f: Fattura, righe: Sequence[RigaFattura], codice: str) -> bytes:
    p = Pdf(titolo(f), f"{codice} - {f.fornitore or ''} - {titolo(f)}")
    _pagine_fattura(p, f, righe, codice)
    return p.byte()


def pdf_con_attestazione(f: Fattura, righe: Sequence[RigaFattura], codice: str, ente: str, attestazione: dict[str, Any], contratti: list[str],
                         firmatario: str | None, originale_pdf: bytes | None = None) -> bytes:  # fmt: skip
    """Attestazione seguita dalla fattura: le pagine di AURA o, se la fattura è arrivata in PDF, quelle del suo PDF."""
    p = Pdf(f"Attestazione - {titolo(f)}", f"{codice} - {f.fornitore or ''} - {titolo(f)}")
    _pagina_attestazione(p, f, codice, ente, attestazione, contratti, firmatario)
    if originale_pdf is None:
        p.nuova_pagina(sezione=True)
        _pagine_fattura(p, f, righe, codice)
        return p.byte()
    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PyPdfError

    try:
        w = PdfWriter(clone_from=PdfReader(io.BytesIO(p.byte())))
        w.append(PdfReader(io.BytesIO(originale_pdf)), import_outline=False)
        b = io.BytesIO()
        w.write(b)
    except (PyPdfError, ValueError, KeyError, TypeError, OSError) as e:
        raise ValueError("Il PDF della fattura non si può unire all'attestazione (protetto o rovinato): firma il file originale") from e
    return b.getvalue()
