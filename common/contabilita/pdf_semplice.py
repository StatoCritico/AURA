"""PDF di solo testo e tabelle scritto da AURA (23/12/2026): copia leggibile delle fatture e foglio di attestazione.

Serve quando i documenti sono tanti (fino a centinaia in un lotto da firmare) e passare dal convertitore richiederebbe minuti.
Carattere Helvetica del lettore PDF, codifica Windows-1252: gli altri caratteri diventano «?». Niente immagini.
"""

from __future__ import annotations

import re
import zlib
from datetime import datetime

A4 = (595.28, 841.89)
A4_ORIZZONTALE, A3_ORIZZONTALE = (841.89, 595.28), (1190.55, 841.89)
MARGINE = 42.0
# larghezze di Helvetica in millesimi (32-126), dalle metriche pubbliche dei 14 caratteri base; le accentate come la lettera
_LARGHEZZE = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, *[556] * 10, 278, 278, 584, 584, 584, 556, 1015, 667, 667,
              722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469,
              556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500,
              334, 260, 334, 584]  # fmt: skip
_ACCENTI = str.maketrans("àáâäãåèéêëìíîïòóôöõùúûüçñÀÁÂÄÃÅÈÉÊËÌÍÎÏÒÓÔÖÕÙÚÛÜÇÑ", "aaaaaaeeeeiiiiooooouuuucnAAAAAAEEEEIIIIOOOOOUUUUCN")


def larghezza(testo: str, corpo: float, grassetto: bool = False) -> float:
    piano = testo.translate(_ACCENTI)
    return sum(_LARGHEZZE[ord(c) - 32] if 32 <= ord(c) < 127 else 556 for c in piano) * corpo / 1000 * (1.07 if grassetto else 1)


def a_capo(testo: str, largo: float, corpo: float, grassetto: bool = False) -> list[str]:
    righe = []
    for paragrafo in str(testo or "").splitlines() or [""]:
        riga = ""
        for parola in re.sub(r"[\x00-\x1f]", " ", paragrafo).split(" "):
            prova = f"{riga} {parola}" if riga else parola
            if larghezza(prova, corpo, grassetto) <= largo:
                riga = prova
                continue
            if riga:
                righe.append(riga)
            occupato, inizio = 0.0, 0
            for i, c in enumerate(parola):  # parola più larga della colonna: si spezza
                w = larghezza(c, corpo, grassetto)
                if occupato + w > largo and i > inizio:
                    righe.append(parola[inizio:i])
                    occupato, inizio = 0.0, i
                occupato += w
            parola = parola[inizio:]
            riga = parola
        righe.append(riga)
    return righe


def _stringa(testo: str) -> bytes:
    grezzo = testo.replace("\u2019", "'").encode("cp1252", "replace")
    return b"(" + grezzo.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


class Pdf:
    """Si scrive dall'alto in basso; le pagine si aggiungono da sole. `piede`: testo a sinistra del numero di pagina."""

    def __init__(self, titolo: str, piede: str = "", foglio: tuple[float, float] = A4):
        self.titolo, self.piede, self.foglio = titolo, piede, foglio
        self.largo = foglio[0] - 2 * MARGINE
        self.pagine: list[list[bytes]] = []
        self.sezioni: list[int] = []  # pagina da cui riparte la numerazione
        self.nuova_pagina()
        self.sezioni.append(0)

    def nuova_pagina(self, sezione: bool = False) -> None:
        if sezione:
            self.sezioni.append(len(self.pagine))
        self.pagine.append([])
        self.y = self.foglio[1] - MARGINE

    def _spazio(self, alto: float) -> bool:
        if self.y - alto >= MARGINE + 18:
            return False
        self.nuova_pagina()
        return True

    def _testo(self, x: float, y: float, testo: str, corpo: float, grassetto: bool) -> None:
        if testo:
            self.pagine[-1].append(b"BT /%s %.1f Tf %.2f %.2f Td %s Tj ET" % (b"F2" if grassetto else b"F1", corpo, x, y, _stringa(testo)))

    def salto(self, alto: float = 8) -> None:
        self.y -= alto

    def paragrafo(self, testo: str, corpo: float = 10, grassetto: bool = False, *, centro: bool = False, rientro: float = 0, segno: str = "") -> None:
        for i, riga in enumerate(a_capo(testo, self.largo - rientro, corpo, grassetto)):
            self._spazio(corpo * 1.35)
            self.y -= corpo * 1.35
            x = MARGINE + rientro + ((self.largo - larghezza(riga, corpo, grassetto)) / 2 if centro else 0)
            if segno and i == 0:
                self._testo(MARGINE + 2, self.y, segno, corpo, True)
            self._testo(x, self.y, riga, corpo, grassetto)

    def linea(self) -> None:
        self.y -= 5
        self.pagine[-1].append(b"0.6 w 0.6 G %.2f %.2f m %.2f %.2f l S" % (MARGINE, self.y, self.foglio[0] - MARGINE, self.y))
        self.y -= 3

    def dati(self, coppie: list[tuple[str, str | None]], corpo: float = 9.5, etichetta: float = 120) -> None:
        """Etichetta e valore; le coppie senza valore si saltano."""
        for nome, valore in coppie:
            if valore in (None, ""):
                continue
            righe = a_capo(valore, self.largo - etichetta, corpo)
            nomi = a_capo(nome, etichetta - 6, corpo, True)
            for i in range(max(len(righe), len(nomi))):
                self._spazio(corpo * 1.35)
                self.y -= corpo * 1.35
                self._testo(MARGINE, self.y, nomi[i] if i < len(nomi) else "", corpo, True)
                self._testo(MARGINE + etichetta, self.y, righe[i] if i < len(righe) else "", corpo, False)

    def tabella(self, titoli: list[str], righe: list[list[str]], parti: list[float], destra: set[int] = frozenset(), corpo: float = 8.5) -> None:
        """[parti]: larghezze relative; [destra]: colonne allineate a destra. L'intestazione si ripete su ogni pagina."""
        totale = sum(parti)
        larghe = [self.largo * p / totale for p in parti]

        def riga(celle: list[str], grassetto: bool) -> None:
            testi = [a_capo(c, w - 6, corpo, grassetto) for c, w in zip(celle, larghe, strict=True)]
            fatto, quante = 0, max(len(t) for t in testi)
            while fatto < quante:
                libere = int((self.y - MARGINE - 18 - 6) / (corpo * 1.3))
                if libere < min(quante - fatto, 4):
                    self.nuova_pagina()
                    if not grassetto:
                        riga(titoli, True)
                    continue
                n = min(libere, quante - fatto)
                alto, x = n * corpo * 1.3 + 5, MARGINE
                if grassetto:
                    self.pagine[-1].append(b"0.92 g %.2f %.2f %.2f %.2f re f 0 g" % (MARGINE, self.y - alto, self.largo, alto))
                for i, (t, w) in enumerate(zip(testi, larghe, strict=True)):
                    self.pagine[-1].append(b"0.5 w 0.7 G %.2f %.2f %.2f %.2f re S" % (x, self.y - alto, w, alto))
                    for j, pezzo in enumerate(t[fatto : fatto + n]):
                        dx = w - 3 - larghezza(pezzo, corpo, grassetto) if i in destra else 3
                        self._testo(x + dx, self.y - (j + 1) * corpo * 1.3 + 1, pezzo, corpo, grassetto)
                    x += w
                self.y -= alto
                fatto += n

        riga(titoli, True)
        for r in righe:
            riga([str(c or "") for c in r], False)

    def byte(self) -> bytes:
        oggetti: list[bytes] = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
                                b"<< /Title %s /Producer (AURA) /CreationDate (D:%s) >>" % (_stringa(self.titolo), f"{datetime.now():%Y%m%d%H%M%S}".encode())]  # fmt: skip
        figli = []
        for i, comandi in enumerate(self.pagine):
            inizio = max(s for s in self.sezioni if s <= i)
            fine = min([s for s in self.sezioni if s > i] or [len(self.pagine)])
            numero = f"Pagina {i - inizio + 1} di {fine - inizio}"
            piede = [b"BT /F1 7.5 Tf %.2f %.2f Td %s Tj ET" % (MARGINE, MARGINE - 12, _stringa(a_capo(self.piede, self.largo - 80, 7.5)[0])),
                     b"BT /F1 7.5 Tf %.2f %.2f Td %s Tj ET" % (self.foglio[0] - MARGINE - larghezza(numero, 7.5), MARGINE - 12, _stringa(numero))]
            flusso = zlib.compress(b"\n".join([*comandi, *piede]))
            oggetti.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(flusso) + flusso + b"\nendstream")
            oggetti.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R >>"
                           % (*self.foglio, len(oggetti)))  # fmt: skip
            figli.append(b"%d 0 R" % len(oggetti))
        oggetti[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        oggetti[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(figli), len(figli))
        uscita, posizioni = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for n, o in enumerate(oggetti, 1):
            posizioni.append(len(uscita))
            uscita += b"%d 0 obj\n" % n + o + b"\nendobj\n"
        inizio = len(uscita)
        uscita += b"xref\n0 %d\n0000000000 65535 f \n" % (len(oggetti) + 1) + b"".join(b"%010d 00000 n \n" % p for p in posizioni)
        uscita += b"trailer\n<< /Size %d /Root 1 0 R /Info 5 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(oggetti) + 1, inizio)
        return bytes(uscita)
