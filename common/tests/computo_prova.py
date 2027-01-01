"""Un computo e un prezzario inventati, grandi quanto serve per provare i controlli dei computi (test_computi_controlli.py)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from common.contabilita import prezzari_lettura as L
from common.contabilita import xpwe as X

LAVORI = (
    ("Scavo a sezione obbligata in terreno di media consistenza", "m³", "Movimenti di terra", "35"),
    ("Demolizione di tramezzi in laterizio forato", "m²", "Demolizioni", "70"),
    ("Muratura in blocchi di laterizio", "m²", "Opere murarie", "45"),
    ("Intonaco civile per interni su pareti verticali", "m²", "Opere murarie", "60"),
    ("Pavimento in gres porcellanato incollato", "m²", "Pavimenti", "40"),
    ("Tinteggiatura con idropittura lavabile", "m²", "Pitture", "65"),
    ("Tubazione in multistrato per acqua sanitaria", "m", "Impianto idrico-sanitario", "38"),
    ("Punto luce in vista con tubo rigido", "cad", "Impianti elettrici", "50"),
)  # fmt: skip


def codice(n: int, edizione: str = "RER26") -> str:
    return f"{edizione}-{'ABCDEFGH'[n % 8]}{n // 8 % 100:02d}.{n // 800:03d}"


def listino(quante: int = 400, edizione: str = "RER26", fattore: str = "1") -> list[SimpleNamespace]:
    """Voci come quelle di prezzari_voci."""
    out = []
    for n in range(quante):
        testo, um, capitolo, mano = LAVORI[n % 8]
        out.append(SimpleNamespace(id=n + 1, codice=codice(n, edizione), chiave=L.chiave(codice(n, edizione)), descrizione=f"{testo}, tipo {n // 8 + 1}", descrizione_ridotta=None, um=um,
                                   prezzo=((Decimal(10) + Decimal(n % 97) * Decimal("1.37")) * Decimal(fattore)).quantize(Decimal("0.01")), manodopera=Decimal(mano), sicurezza=Decimal(2),
                                   materiali=None, attrezzature=None, capitolo=capitolo, analisi=None))  # fmt: skip
    return out


def computo(voci: int = 320, edizione: str = "RER26", ribasso: str = "0", articoli: int = 160) -> X.DocumentoXpwe:
    """`voci` voci misurate su `articoli` articoli, l'ultima di sicurezza; tre righe di misura, una in detrazione."""
    doc = X.DocumentoXpwe(X.COMPUTO, {"oggetto": "Riqualificazione di un poliambulatorio inventato"})
    for v in listino(articoli, edizione):
        doc.elenco.append(X.VoceElenco(v.id, v.codice, descrizione=v.descrizione, um=v.um, capitolo=("", v.capitolo, ""), manodopera=v.manodopera, sicurezza=v.sicurezza,
                                       prezzi=[(v.prezzo * (100 - Decimal(ribasso)) / 100).quantize(Decimal("0.01")), None, None, None, None]))  # fmt: skip
    doc.elenco.append(X.VoceElenco(articoli + 1, "SIC.01", descrizione="Recinzione di cantiere", um="m", capitolo=("", "Sicurezza", ""), prezzi=[Decimal("12.50"), None, None, None, None], flags=X.SICUREZZA))
    for i in range(1, voci + 1):
        sicura = i == voci
        x = X.VoceComputo(i, articoli + 1 if sicura else (i * 7) % articoli + 1, categorie=("Sicurezza" if sicura else ("Piano terra", "Piano primo")[i % 2], "", ""), numero=i)
        for testo, segno in ((f"{i % 9 + 1}", 1), ("2,5", 1), ("0,75", -1)):
            m = X.RigaMisura("tratto", parti=X.formula(testo), lunghezza=Decimal("4.2"), parti_testo=testo, lunghezza_testo="4,20", segno=segno, flags=X.NEGATIVA if segno < 0 else 0)
            m.quantita = doc.quantita_riga(m)
            x.misure.append(m)
        x.quantita = doc.quantita_misure(x)
        doc.voci.append(x)
    return doc
