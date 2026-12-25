"""Prospetti dei lavori ricavati da un file XPWE e dai dati del SAL: ognuno è un `Documento` (common/contabilita/documenti.py).

Seguono i contenuti dell'art. 12 dell'allegato II.14 al D.Lgs. 36/2023 per ciò che il file contiene e dicono in nota che cosa
manca. Sono copie di lavoro: non sostituiscono i documenti contabili tenuti e firmati dal direttore dei lavori."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita import confronti as F
from common.contabilita import sal as S
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.norme import norma
from common.contabilita.numeri import ZERO, cent, d, euro, somma
from common.contabilita.xpwe import DocumentoXpwe, VoceComputo

AVVERTENZA = ("Prospetto ricavato da AURA dal file XPWE: non sostituisce il documento contabile tenuto dal direttore dei lavori e firmato "
              "secondo l'art. 12 dell'allegato II.14 al D.Lgs. 36/2023.")  # fmt: skip
AVVERTENZA_BOZZA = "Computo preparato in AURA con i prezzi del prezzario indicato: bozza da verificare e firmare a cura del progettista."
TITOLI = {
    "sal": "Stato di avanzamento dei lavori", "libretto": "Libretto delle misure", "registro": "Registro di contabilità",
    "sommario": "Sommario del registro di contabilità", "elenco_prezzi": "Elenco dei prezzi", "computo": "Computo metrico estimativo",
    "situazione": "Situazione contabile", "manodopera": "Incidenza di manodopera e sicurezza", "conto_finale": "Voci per il conto finale",
}  # fmt: skip
DEL_SAL = ("sal", "libretto", "registro", "sommario", "situazione", "manodopera", "conto_finale")
MISURE = [("N.", "intero"), ("Data", "data"), ("Codice", "testo"), ("Lavorazione e misure", "testo"), ("Parti", "testo"), ("Lungh.", "testo"),
          ("Largh.", "testo"), ("Alt./peso", "testo"), ("Quantità", "quantita"), ("In detrazione", "quantita")]  # fmt: skip


@dataclass
class Contesto:
    """Ciò che serve a tutti i prospetti: file, voci comprese, dati del contratto e del SAL."""

    doc: DocumentoXpwe
    voci: list[VoceComputo]
    dati: list[tuple[str, Any]] = field(default_factory=list)  # intestazione: contratto, CIG, impresa...
    intestazione: str | None = None
    nome_file: str = ""
    sal: dict[str, Any] | None = None  # numero, data, criterio e importi (Decimal)
    computo: DocumentoXpwe | None = None  # quantità di contratto, se c'è
    precedenti: list[dict[str, Any]] = field(default_factory=list)  # certificati emessi: numero, data, importo
    importo_contratto: Decimal | None = None

    def importo(self, v: VoceComputo) -> Decimal | None:
        return self.doc.importo(v)

    def elenco(self, v: VoceComputo):
        return self.doc.voce_elenco(v.voce_id)


def _base(c: Contesto, nome: str, note: list[str], **altro) -> Documento:
    dati = list(c.dati)
    if c.sal:
        dati.append(("Stato di avanzamento", f"n. {c.sal['numero']}" + (f" a tutto il {c.sal['data']:%d/%m/%Y}" if c.sal.get("data") else "")))
        dati.append(("Voci comprese", S.descrivi(c.sal.get("criterio"))))
    if c.nome_file:
        dati.append(("File", c.nome_file))
    return Documento(TITOLI[nome], dati, note=[*note, AVVERTENZA], intestazione=c.intestazione, foglio=nome.replace("_", " ").capitalize(), **altro)


def _testo(e) -> str:
    return e.testo if e else "Voce che non è nell'elenco prezzi del file"


def _fattore(testo: str, valore: Decimal | None) -> str:
    """La formula com'è scritta (il risultato lo dà la quantità), con la virgola."""
    if valore is None:
        return testo
    return testo.replace(".", ",") if any(x in testo for x in "+-*/^(") and not testo.startswith("-") else euro(valore, max(2, -valore.normalize().as_tuple().exponent))


def libretto(c: Contesto) -> Documento:
    righe: list[list[Any]] = []
    for v in c.voci:
        e = c.elenco(v)
        righe.append([v.numero, v.data, e.codice if e else "", _testo(e), "", "", "", "", None, None])
        for m in v.misure:
            q = c.doc.quantita_riga(m)
            nome = m.descrizione or ("vedi voce" if m.vedi_voce is not None else "")
            if m.vedi_voce is not None and (altra := c.doc.voce_computo(m.vedi_voce)):
                nome += f" (voce n. {altra.numero})"
            if m.parziale:
                nome = f"{nome or 'Parziale'}: {euro(m.quantita)} (non si somma)"
                q = None
            elif m.commento:
                q = None
            righe.append([None, None, "", nome, _fattore(m.parti_testo, m.parti), _fattore(m.lunghezza_testo, m.lunghezza),
                          _fattore(m.larghezza_testo, m.larghezza), _fattore(m.altezza_testo, m.altezza),
                          q if q is not None and q >= 0 else None, -q if q is not None and q < 0 else None])  # fmt: skip
        righe.append([None, None, "", f"Totale {e.um if e else ''}".strip(), "", "", "", "", c.doc.quantita(v), None])
    note = ["Il file non contiene: firme dell'impresa e del direttore dei lavori, disegni quotati, quote percentuali delle lavorazioni a corpo."]
    return _base(c, "libretto", note, orizzontale=True, tabelle=[Tabella(MISURE, righe, larghezze=[6, 11, 16, 60, 10, 10, 10, 10, 13, 13])])


def _riga_voce(c: Contesto, v: VoceComputo) -> list[Any]:
    e = c.elenco(v)
    return [v.numero, v.data, e.codice if e else "", _testo(e), e.um if e else "", c.doc.quantita(v), e.prezzo if e else None, c.importo(v)]


VOCI = [("N.", "intero"), ("Data", "data"), ("Codice", "testo"), ("Lavorazione", "testo"), ("U.M.", "testo"), ("Quantità", "quantita"),
        ("Prezzo", "importo"), ("Importo", "importo")]  # fmt: skip
LARGHEZZE = [6, 11, 16, 60, 8, 12, 12, 14]


def registro(c: Contesto) -> Documento:
    righe, progressivo = [], ZERO
    for v in sorted(c.voci, key=lambda v: (v.data or date.max, v.numero)):
        riga = _riga_voce(c, v)
        progressivo += riga[-1] or ZERO
        righe.append([*riga, progressivo])
    note = ["Voci in ordine di data. Il file non contiene: firme, riserve e domande dell'impresa con le deduzioni del direttore dei lavori, "
            "annotazione dei certificati di pagamento, liste settimanali e fatture."]  # fmt: skip
    return _base(c, "registro", note, orizzontale=True, tabelle=[Tabella(
        [*VOCI, ("Progressivo", "importo")], righe, totali=[["", None, "", "Totale lordo", "", None, None, progressivo, None]], larghezze=[*LARGHEZZE, 14])])  # fmt: skip


def computo(c: Contesto) -> Documento:
    righe = [_riga_voce(c, v) for v in c.voci]
    tabelle = [Tabella(VOCI, righe, totali=[["", None, "", "Totale", "", None, None, somma(r[-1] for r in righe)]], larghezze=LARGHEZZE)]
    for nome, chiave in (("Riepilogo per categoria", "categorie"), ("Riepilogo per capitolo", "capitoli")):
        gruppi = per_gruppo(c, chiave)
        if len(gruppi) > 1 or (gruppi and gruppi[0]["nome"]):
            tabelle.append(Tabella([("N.", "intero"), ("Voci", "intero"), ("", "testo"), ("Gruppo", "testo"), ("", "testo"), ("%", "percento"), ("", "testo"), ("Importo", "importo")],
                                   [[i, g["voci"], "", g["nome"] or "Senza gruppo", "", g["percentuale"], "", g["importo"]] for i, g in enumerate(gruppi, 1)], nome))  # fmt: skip
    return _base(c, "computo", [], orizzontale=True, tabelle=tabelle)


def computo_con_misure(c: Contesto) -> Documento:
    """Il computo con le righe di misura sotto ogni voce, prezzo e importo sulla riga del totale."""
    lib = libretto(c).tabelle[0]
    voci, righe = iter(c.voci), [[*r, None, None] for r in lib.righe]
    # la riga del totale è l'ultima di ogni voce: subito prima della voce dopo, o in fondo
    inizi = [i for i, r in enumerate(righe) if r[0] is not None] + [len(righe)]
    for i in inizi[1:]:
        v = next(voci)
        e = c.elenco(v)
        righe[i - 1][10:12] = [e.prezzo if e else None, c.importo(v)]
    totale = [None, None, "", "Totale", "", "", "", "", None, None, None, c.doc.totale(c.voci)]
    d_ = _base(c, "computo", [], orizzontale=True, tabelle=[Tabella([*MISURE, ("Prezzo", "quantita"), ("Importo", "importo")], righe, totali=[totale],
                                                                    larghezze=[6, 11, 16, 54, 9, 9, 9, 9, 12, 12, 11, 14])])  # fmt: skip
    d_.titolo = "Computo metrico estimativo con le misure"
    return d_


def _articoli(c: Contesto) -> list[F.Riga]:
    vuoto = c.computo or DocumentoXpwe()
    return [r for r in F.raffronta(vuoto, c.doc, voci_b=c.voci) if r.dopo.voci or c.computo]


def sommario(c: Contesto) -> Documento:
    """Partite per articolo di elenco: quantità e importi di tutte le voci, con quelle di contratto se c'è il computo."""
    righe = []
    for r in _articoli(c):
        righe.append([r.codice, r.descrizione, r.um, r.prima.quantita, r.dopo.quantita, r.dopo.prezzo, r.dopo.importo,
                      (r.dopo.quantita or ZERO) * 100 / r.prima.quantita if r.prima.quantita else None, ", ".join(map(str, r.dopo.voci))])  # fmt: skip
        if righe[-1][7] is not None:
            righe[-1][7] = cent(righe[-1][7])
    note = [] if c.computo else ["Le quantità di contratto mancano: carica anche il computo del contratto."]
    if any(r[5] is None and r[4] is not None for r in righe):
        note.append("Dove il prezzo manca, l'articolo compare nel file con prezzi diversi: l'importo è la somma delle singole voci.")
    return _base(c, "sommario", note, orizzontale=True, tabelle=[Tabella(
        [("Codice", "testo"), ("Lavorazione", "testo"), ("U.M.", "testo"), ("Quantità di contratto", "quantita"), ("Quantità eseguita", "quantita"),
         ("Prezzo", "importo"), ("Importo", "importo"), ("Eseguito", "percento"), ("Voci", "testo")],
        righe, totali=[["", "Totale lordo", "", None, None, None, somma(r[6] for r in righe), None, ""]], larghezze=[16, 60, 8, 12, 12, 12, 14, 10, 16])])  # fmt: skip


def elenco_prezzi(c: Contesto) -> Documento:
    usate = {v.voce_id for v in c.voci}
    voci = [e for e in c.doc.elenco if not c.doc.voci or e.id in usate]
    righe = [[e.codice, e.testo, e.um, e.prezzo, e.manodopera, e.sicurezza] for e in voci]
    note = ["Manodopera e sicurezza sono le incidenze percentuali scritte nel file; vuote se il file non le ha."]
    return _base(c, "elenco_prezzi", note, tabelle=[Tabella(
        [("Codice", "testo"), ("Lavorazione", "testo"), ("U.M.", "testo"), ("Prezzo", "importo"), ("Manodopera", "percento"), ("Sicurezza", "percento")],
        righe, larghezze=[18, 70, 8, 12, 12, 12])])  # fmt: skip


def righe_sal(sal: dict[str, Any]) -> list[list[Any]]:
    ribasso = sal.get("ribasso") or ZERO
    return [x for x in (
        ["Lavori soggetti a ribasso", sal["lavori_lordo"]],
        [f"Ribasso del {format(ribasso.normalize(), 'f').replace('.', ',')}%", (sal["lavori_netto"] or ZERO) - (sal["lavori_lordo"] or ZERO)],
        ["Lavori al netto del ribasso", sal["lavori_netto"]], ["Sicurezza, non soggetta a ribasso", sal["sicurezza"]],
        ["Altri importi non soggetti a ribasso", sal["altri_non_ribassabili"]],
    ) if x[1]]  # fmt: skip


def stato_avanzamento(c: Contesto) -> Documento:
    """Tutto l'eseguito dall'inizio, il corrispettivo maturato, gli acconti già certificati e la differenza."""
    tabelle = []
    if c.voci:
        righe = [[r.codice, r.descrizione, r.um, r.dopo.quantita, r.dopo.prezzo, r.dopo.importo] for r in F.raffronta(DocumentoXpwe(), c.doc, voci_b=c.voci)]
        tabelle.append(Tabella([("Codice", "testo"), ("Lavorazione", "testo"), ("U.M.", "testo"), ("Quantità", "quantita"), ("Prezzo", "importo"), ("Importo", "importo")],
                               righe, "Lavori eseguiti dall'inizio", [["", "Totale lordo", "", None, None, somma(r[5] for r in righe)]], [16, 62, 8, 12, 12, 14]))  # fmt: skip
    note = ["Il file non contiene: firme, riserve, materiali a piè d'opera, ritenute e anticipazione (sono nel certificato di pagamento)."]
    if c.sal:
        maturato, gia = c.sal["totale"], somma(p["importo"] for p in c.precedenti)
        righe = [[x[0], x[1]] for x in righe_sal(c.sal)]
        totali = [["Corrispettivo maturato, IVA esclusa", maturato]]
        for p in c.precedenti:
            totali.append([f"Già certificato: n. {p['numero']}" + (f" del {p['data']:%d/%m/%Y}" if p.get("data") else ""), -p["importo"]])
        totali.append(["Differenza, prima di ritenute e recupero dell'anticipazione", maturato - gia])
        if c.importo_contratto:
            totali.append(["Avanzamento sul contratto (%)", cent(maturato * 100 / c.importo_contratto)])
        tabelle.append(Tabella([("Riepilogo", "testo"), ("Importo", "importo")], righe, "Riepilogo", totali, [70, 18]))
    return _base(c, "sal", note, orizzontale=bool(c.voci), tabelle=_affianca(tabelle), firme=["Il direttore dei lavori"])


def _affianca(tabelle: list[Tabella]) -> list[Tabella]:
    """Le tabelle piccole prendono le colonne della più larga: l'importo resta in fondo e il testo nella colonna larga."""
    larga = max((len(t.colonne) for t in tabelle), default=0)
    if larga < 6:
        return tabelle
    out = []
    for t in tabelle:
        if len(t.colonne) == 2:
            def allarga(r, n=larga):
                return ["", r[0], *[None] * (n - 3), r[1]]

            t = Tabella([("", "testo"), t.colonne[0], *[("", "testo")] * (larga - 3), t.colonne[1]], [allarga(r) for r in t.righe], t.titolo,
                        [allarga(r) for r in t.totali], [])  # fmt: skip
        out.append(t)
    return out


def situazione(c: Contesto) -> Documento:
    """Quadro breve: maturato, certificato, residuo del contratto."""
    righe: list[list[Any]] = [["Voci misurate nel file", Decimal(len(c.voci))], ["Importo lordo delle voci", somma(c.importo(v) for v in c.voci)]]
    if c.sal:
        righe = [["Importo lordo delle voci", somma(c.importo(v) for v in c.voci)] if c.voci else None, *righe_sal(c.sal), ["Maturato, IVA esclusa", c.sal["totale"]]]
        righe = [r for r in righe if r]
        gia = somma(p["importo"] for p in c.precedenti)
        righe += [["Certificati emessi", gia], ["Maturato non ancora certificato (comprese ritenute e recuperi)", c.sal["totale"] - gia]]
        if c.importo_contratto:
            righe += [["Importo del contratto", c.importo_contratto], ["Residuo del contratto", c.importo_contratto - c.sal["totale"]],
                      ["Avanzamento (%)", cent(c.sal["totale"] * 100 / c.importo_contratto)]]  # fmt: skip
    tabelle = [Tabella([("Dato", "testo"), ("Importo", "importo")], righe, larghezze=[70, 20])]
    if c.voci:
        tabelle.append(Tabella([("Categoria", "testo"), ("Importo lordo", "importo")], [[g["nome"] or "Senza categoria", g["importo"]] for g in per_gruppo(c, "categorie")],
                               "Per categoria"))  # fmt: skip
    return _base(c, "situazione", [], tabelle=tabelle)


def manodopera(c: Contesto) -> Documento:
    m = incidenze(c)
    righe = [[x["codice"], x["descrizione"], x["importo"], x["manodopera_percentuale"], x["manodopera"], x["sicurezza_percentuale"], x["sicurezza"]] for x in m["voci"]]
    note = ["La quota per la sicurezza delle voci segnate nel file come sicurezza è l'intero importo: il segno è una proposta da confermare.",
            f"{m['senza_manodopera']} articoli non hanno nel file l'incidenza della manodopera, {m['senza_sicurezza']} quella della sicurezza: non sono nei totali."]  # fmt: skip
    return _base(c, "manodopera", note, orizzontale=True, tabelle=[Tabella(
        [("Codice", "testo"), ("Lavorazione", "testo"), ("Importo lordo", "importo"), ("Manod. %", "percento"), ("Manodopera", "importo"), ("Sicur. %", "percento"), ("Sicurezza", "importo")],
        righe, totali=[["", "Totale", m["importo"], m["manodopera_media"], m["manodopera"], None, m["sicurezza"]]], larghezze=[16, 60, 14, 10, 14, 10, 14])])  # fmt: skip


def conto_finale(c: Contesto) -> Documento:
    righe = [[r.codice, r.descrizione, r.um, r.prima.quantita, r.dopo.quantita, r.dopo.prezzo, r.dopo.importo, r.differenza if c.computo else None] for r in _articoli(c)]
    tabelle = [Tabella([("Codice", "testo"), ("Lavorazione", "testo"), ("U.M.", "testo"), ("Quantità di contratto", "quantita"), ("Quantità finale", "quantita"), ("Prezzo", "importo"),
                        ("Importo", "importo"), ("Differenza sul computo", "importo")], righe,
                       totali=[["", "Totale lordo", "", None, None, None, somma(r[6] for r in righe), somma(r[7] for r in righe) if c.computo else None]],
                       larghezze=[16, 58, 8, 12, 12, 12, 14, 14])]  # fmt: skip
    if c.sal:
        tabelle.append(Tabella([("Riepilogo", "testo"), ("Importo", "importo")], righe_sal(c.sal), "Riepilogo", [
            ["Importo netto dei lavori, IVA esclusa", c.sal["totale"]], ["Certificati emessi", -somma(p["importo"] for p in c.precedenti)],
            ["Resta da certificare, prima di altre trattenute", c.sal["totale"] - somma(p["importo"] for p in c.precedenti)]]))  # fmt: skip
    note = ["Elenco di lavoro per il conto finale: la relazione del direttore dei lavori e i suoi allegati (verbali, varianti, riserve, "
            "sospensioni, ordini di servizio, infortuni) non sono nel file."]  # fmt: skip
    return _base(c, "conto_finale", note, orizzontale=True, tabelle=_affianca(tabelle))


COSTRUTTORI = {"sal": stato_avanzamento, "libretto": libretto, "registro": registro, "sommario": sommario, "elenco_prezzi": elenco_prezzi,
               "computo": computo, "situazione": situazione, "manodopera": manodopera, "conto_finale": conto_finale}  # fmt: skip


def raffronto(righe: list[F.Riga], nome_a: str, nome_b: str, dati: list[tuple[str, Any]], intestazione: str | None = None) -> Documento:
    t = F.totali(righe)
    colonne = [("Codice", "testo"), ("Lavorazione", "testo"), ("U.M.", "testo"), ("Quantità A", "quantita"), ("Quantità B", "quantita"), ("Prezzo A", "importo"), ("Prezzo B", "importo"),
               ("Importo A", "importo"), ("Importo B", "importo"), ("In più", "importo"), ("In meno", "importo"), ("Scost. %", "percento"), ("Esito", "testo")]  # fmt: skip
    corpo = [[r.codice, (f"[{r.categoria}] " if r.categoria else "") + r.descrizione, r.um, r.prima.quantita, r.dopo.quantita, r.prima.prezzo, r.dopo.prezzo, r.prima.importo, r.dopo.importo,
              r.differenza if r.differenza > 0 else None, -r.differenza if r.differenza < 0 else None, r.scostamento, F.STATI[r.stato]] for r in righe]  # fmt: skip
    return Documento("Quadro di raffronto", [*dati, ("A", nome_a), ("B", nome_b)], [Tabella(
        colonne, corpo, totali=[["", "Totale", "", None, None, None, None, t["prima"], t["dopo"], t["in_piu"], t["in_meno"], t["scostamento"], ""]],
        larghezze=[15, 48, 7, 11, 11, 11, 11, 13, 13, 13, 13, 9, 13])],
        note=["Importi lordi, prima del ribasso. Dove il prezzo manca, l'articolo compare con prezzi diversi nello stesso file.", AVVERTENZA],
        intestazione=intestazione, orizzontale=True, foglio="Raffronto")  # fmt: skip


def certificato(numero: int, giorno: date | None, bozza: bool, dati: list[tuple[str, Any]], calcolo: dict[str, Any], elenco: list[dict[str, Any]],
                sal: dict[str, Any] | None, intestazione: str | None, rup: str | None, note_utente: str | None = None) -> Documento:  # fmt: skip
    """Certificato di pagamento. `calcolo` è quello di certificati.calcola, anche letto dal JSON."""
    segni = {"-": -1}
    passaggi = [[p["etichetta"], p["come"], (d(p["importo"]) or ZERO) * segni.get(p["segno"], 1)] for p in calcolo["passaggi"]]
    credito, iva = d(calcolo["credito"]), d(calcolo["iva"])
    testa = [*dati]
    if sal:
        testa.append(("Stato di avanzamento", f"n. {sal['numero']}" + (f" a tutto il {sal['data']:%d/%m/%Y}" if sal.get("data") else "")))
    saldo = calcolo.get("tipo") == "saldo"
    testo = (f"Visto lo stato di avanzamento dei lavori{f' n. {sal["numero"]}' if sal else ''}, il responsabile unico del progetto certifica, ai sensi "
             f"dell'{norma('saldo' if saldo else 'certificato', giorno)}, che si può pagare all'impresa la rata di {'saldo' if saldo else 'acconto'} n. {numero} di euro {euro(credito)} "
             f"({calcolo['importo_in_lettere']}), IVA esclusa.")  # fmt: skip
    dichiarazioni, note = [testo, calcolo["dicitura_iva"]], []
    if calcolo.get("subappaltatori"):
        dichiarazioni.append("Della rata, da pagare direttamente: " + "; ".join(f"{x['nome']} euro {euro(d(x['importo']))}" for x in calcolo["subappaltatori"])
                    + f". All'impresa: euro {euro(d(calcolo['impresa']))}.")  # fmt: skip
    if e := calcolo.get("termini"):
        note.append(f"Termini: certificato entro il {_it(e['certificato'])}, pagamento entro il {_it(e['pagamento'])}, contati dal"
                    f"{' collaudo o certificato di regolare esecuzione' if saldo else "l'adozione del SAL"}.")
    if note_utente:
        note.append(note_utente)
    mancano = [v["etichetta"] for v in elenco if v["serve"] and not v["fatta"]]
    if mancano:
        note.append("ATTENZIONE, verifiche non spuntate: " + "; ".join(mancano) + ".")
    note += [f"Nota: {a}" for a in calcolo.get("avvisi") or []]
    tabelle = [Tabella([("Calcolo del credito", "testo"), ("Come", "testo"), ("Euro", "importo")], passaggi, larghezze=[44, 46, 16])]
    verifiche = [[v["etichetta"], v.get("nota") or "", "non serve" if not v["serve"] else
                  ("sì" + (f", {_it(v['data'])}" if v.get("data") else "") if v["fatta"] else "NO")] for v in elenco]  # fmt: skip
    if verifiche:
        tabelle.append(Tabella([("Verifiche prima dell'emissione", "testo"), ("Nota", "testo"), ("Fatta", "testo")], verifiche))
    if iva is not None and len(calcolo["iva_righe"]) > 1:
        tabelle.insert(1, Tabella([("Aliquota IVA", "percento"), ("Imponibile", "importo"), ("IVA", "importo")],
                                  [[d(r["aliquota"]), d(r["imponibile"]), d(r["iva"])] for r in calcolo["iva_righe"]]))  # fmt: skip
    return Documento(f"Certificato di pagamento n. {numero}{' – rata di saldo' if saldo else ''}", [*testa, ("Data", giorno)], tabelle, note, [f"Il responsabile unico del progetto\n{rup or ''}".strip()],
                     intestazione, foglio=f"Certificato {numero}", bozza=bozza, testo=dichiarazioni)  # fmt: skip


def _it(t: Any) -> str:
    t = str(t or "")
    return f"{t[8:10]}/{t[5:7]}/{t[:4]}" if len(t) >= 10 else t


# --------------------------------------------------------------------------- riepiloghi (anche per le schermate)


def per_gruppo(c: Contesto, chiave: str) -> list[dict[str, Any]]:
    """Importi per percorso di categoria o capitolo, nell'ordine del file."""
    gruppi: dict[str, dict[str, Any]] = {}
    for v in c.voci:
        e = c.elenco(v)
        nome = S.percorso(v.categorie if chiave == "categorie" else (e.capitolo if e else ()))
        g = gruppi.setdefault(nome, {"nome": nome, "voci": 0, "importo": ZERO})
        g["voci"] += 1
        g["importo"] += c.importo(v) or ZERO
    totale = somma(g["importo"] for g in gruppi.values())
    for g in gruppi.values():
        g["percentuale"] = cent(g["importo"] * 100 / totale) if totale else None
    return list(gruppi.values())


def incidenze(c: Contesto) -> dict[str, Any]:
    """Manodopera e sicurezza per articolo: importo × incidenza del file. Un'incidenza che manca non vale zero."""
    voci: dict[int, dict[str, Any]] = {}
    for v in c.voci:
        e, imp = c.elenco(v), c.importo(v)
        if e is None or imp is None:
            continue
        s = Decimal(100) if c.doc.di_sicurezza(v) and not e.sicurezza else e.sicurezza
        x = voci.setdefault(e.id, {"codice": e.codice, "descrizione": e.testo, "importo": ZERO, "manodopera_percentuale": e.manodopera, "sicurezza_percentuale": s})
        x["importo"] += imp
    for x in voci.values():
        for k in ("manodopera", "sicurezza"):
            p = x[f"{k}_percentuale"]
            x[k] = None if p is None else cent(x["importo"] * p / 100)
    elenco = list(voci.values())
    importo = somma(x["importo"] for x in elenco)
    mano, sicurezza = (somma(x[k] for x in elenco) if any(x[k] is not None for x in elenco) else None for k in ("manodopera", "sicurezza"))
    return {"voci": elenco, "importo": importo, "manodopera": mano, "sicurezza": sicurezza,
            "manodopera_media": cent(mano * 100 / importo) if importo and mano is not None else None,
            "senza_manodopera": sum(1 for x in elenco if x["manodopera"] is None), "senza_sicurezza": sum(1 for x in elenco if x["sicurezza"] is None)}  # fmt: skip


def riepilogo(doc: DocumentoXpwe, voci: list[VoceComputo] | None = None, pesanti: int = 10) -> dict[str, Any]:
    """Riepilogo di un file o di un SAL per le schermate e per contab_file.riepilogo."""
    c = Contesto(doc, doc.voci if voci is None else voci)
    m = incidenze(c)
    articoli = sorted(F.raffronta(DocumentoXpwe(), doc, voci_b=c.voci), key=lambda r: -r.dopo.importo)
    totale = doc.totale(c.voci)
    date_ = [v.data for v in c.voci if v.data]
    return {
        "tipo_file": doc.tipo, "programma": doc.programma, "versione": doc.versione, "dati_generali": doc.dati_generali, "numero_voci": len(c.voci),
        "numero_prezzi": len(doc.elenco), "totale": totale, "sicurezza_segnata": doc.totale(v for v in c.voci if doc.di_sicurezza(v)),
        "manodopera": m["manodopera"], "manodopera_media": m["manodopera_media"], "senza_manodopera": m["senza_manodopera"],
        "sicurezza": m["sicurezza"], "senza_sicurezza": m["senza_sicurezza"], "dal": min(date_, default=None), "al": max(date_, default=None),
        "categorie": per_gruppo(c, "categorie"), "capitoli": per_gruppo(c, "capitoli"),
        "pesanti": [{"codice": r.codice, "descrizione": r.descrizione[:300], "um": r.um, "quantita": r.dopo.quantita, "importo": r.dopo.importo,
                     "percentuale": cent(r.dopo.importo * 100 / totale) if totale else None} for r in articoli[:pesanti]],
    }  # fmt: skip


def esporta_voci(c: Contesto) -> tuple[list[tuple[str, str]], list[list[Any]]]:
    """Colonne e righe per XLSX e CSV: una riga per voce, con categorie, WBS e incidenze."""
    colonne = [*VOCI, ("Sicurezza", "testo"), ("Super categoria", "testo"), ("Categoria", "testo"), ("Sotto categoria", "testo"), ("WBS", "testo"), ("Capitolo", "testo"),
               ("Manodopera %", "percento"), ("Sicurezza %", "percento")]  # fmt: skip
    righe = []
    for v in c.voci:
        e = c.elenco(v)
        cat = (*v.categorie, "", "", "")[:3]
        righe.append([*_riga_voce(c, v), "sì" if c.doc.di_sicurezza(v) else "", *cat, v.wbs, S.percorso(e.capitolo) if e else "", e.manodopera if e else None, e.sicurezza if e else None])
    return colonne, righe
