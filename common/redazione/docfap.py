"""DOCFAP guidato (31/12/2026): documento di fattibilità delle alternative progettuali, D.Lgs. 36/2023, allegato I.7, art. 2.

Metodo ripreso dalle skill dell'ufficio per fotovoltaico e cogenerazione e reso generale: quadro esigenziale, opzione zero sempre presente,
alternative di chi compila, confronto con VAN, tempo di ritorno, costo del ciclo di vita e sensitività, ipotesi dichiarate, documenti che
mancano, controlli di qualità, firma lasciata alla persona. Ciò che cambia da un tipo d'intervento all'altro è in progetto.yaml; i conti in
convenienza.py. AURA non inventa soluzioni né stime: senza i dati di un'alternativa scrive che cosa manca.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from common.contabilita.numeri import ZERO
from common.redazione import convenienza as C
from common.redazione import progetto as P
from common.redazione import schede_sede as SC
from common.redazione.base import Contesto, Domanda, Raccolta, Sezione, Tipo
from common.redazione.dati_sede import DatiSede, leggi
from common.redazione.progetto import ALL_I7, CODICE, Risposte, eur, num
from common.relazioni import Tabella

MAX_ALTERNATIVE = 3
PARAMETRI = ("tasso", "anni", "tecniche", "imprevisti", "iva_lavori", "iva_servizi", "rinnovo", "anno_rinnovo")
COPERTURA = P.Copertura(f"{ALL_I7}, art. 2, comma 4", {
    "a": ("stato di fatto dell'area o dell'opera", ("stato_fatto",)),
    "b": ("inquadramento territoriale, urbanistica, archeologia e vincoli", ("inquadramento",)),
    "c": ("alternative progettuali e confronto", ("alternative", "descrizione")),
    "d": ("schemi grafici", ("schemi",)),
    "e": ("tempi di attuazione", ("tempi",)),
    "f": ("stima sommaria dei costi con prezzi parametrici", ("costi",)),
    "g": ("confronto comparato con uno strumento di supporto alle decisioni", ("confronto",)),
})  # fmt: skip


def _domande_alternativa(i: int, proposta: str | None) -> list[Domanda]:
    n = f"Alternativa {i}"
    return [
        Domanda(f"a{i}_nome", f"{n}: nome?", aiuto=f"Per esempio: {proposta}" if proposta else ""),
        Domanda(f"a{i}_descrizione", f"{n}: che cosa prevede, con pregi e limiti?", "testo_lungo"),
        Domanda(f"a{i}_lavori", f"{n}: costo dei lavori, IVA esclusa (€)?", "numero", aiuto="Con prezzi parametrici: indicare la fonte nella descrizione"),
        Domanda(f"a{i}_costi", f"{n}: costi annui dopo l'intervento, IVA compresa (€)?", "numero", aiuto="Energia, gestione, manutenzione, canoni"),
        Domanda(f"a{i}_ricavi", f"{n}: ricavi annui, se ci sono (€)?", "numero", ipotesi="0", aiuto="Vendita di energia, incentivi, contributi annui"),
        Domanda(f"a{i}_mesi", f"{n}: mesi per realizzarla, dalla progettazione al collaudo?", "numero"),
    ]


def elenco_domande(soggetto: Mapping[str, Any]) -> list[Domanda]:
    """Prima le domande generali; quando si sanno tipo d'intervento, numero di alternative e modalità, le altre."""
    date_finora = soggetto.get("risposte") or {}
    codice = P.tipo_da(soggetto)
    out = [
        P.domanda_tipo(),
        Domanda("titolo", "Oggetto dell'intervento, in una riga?", obbligatoria=True),
        Domanda("obiettivi", "Che cosa si vuole ottenere?", "testo_lungo", obbligatoria=True),
        Domanda("fabbisogni", "Fabbisogni ed esigenze da soddisfare, con le quantità?", "testo_lungo"),
        Domanda("importo_lavori", "Importo previsto dei lavori (€)?", "numero", aiuto="Serve a sapere se il DOCFAP è obbligatorio; altrimenti si usa l'alternativa più costosa"),
        Domanda("numero_alternative", "Quante alternative si confrontano, oltre all'opzione zero?", "scelta", tuple((str(i), str(i)) for i in range(1, MAX_ALTERNATIVE + 1)), ipotesi="2"),
        Domanda("modalita", "Come si realizzerebbe?", "scelta", (("appalto", "Appalto"), ("ppp", "Partenariato pubblico-privato")), ipotesi="appalto"),
    ]  # fmt: skip
    if codice is None:
        return out
    t = P.tipi()[codice]
    n = quante(date_finora)
    out += P.domande_tipo(codice)
    out += [
        Domanda("urbanistica", "Classificazione urbanistica dell'area e compatibilità dell'intervento?", "testo_lungo"),
        Domanda("archeologia", "Potenziale o rischio archeologico secondo la carta, se esiste?"),
        Domanda("vincoli", "Altri vincoli: paesaggio, beni culturali, acque, fasce di rispetto, sottoservizi?", "testo_lungo"),
        Domanda("costo_attuale", "Opzione zero: quanto costa oggi all'anno ciò che l'intervento cambierebbe (€, IVA compresa)?", "numero",
                aiuto="Energia, gestione, manutenzione, canoni. Senza questo dato non si calcolano VAN e tempo di ritorno"),
    ]  # fmt: skip
    for i in range(1, n + 1):
        out += _domande_alternativa(i, t["alternative"][i - 1] if i <= len(t["alternative"]) else None)
    if date_finora.get("modalita") == "ppp":
        out += [
            Domanda("ppp_alternativa", "Quale alternativa si realizzerebbe in partenariato?", "scelta", tuple((str(i), f"Alternativa {i}") for i in range(1, n + 1)), ipotesi="1"),
            Domanda("ppp_canone", "Canone del primo anno, IVA compresa (€)?", "numero"),
            Domanda("ppp_indicizzato", "Quota del canone che segue l'inflazione (%)?", "numero", ipotesi=P.ipotesi("canone_indicizzato")),
            Domanda("ppp_residui", "Costi annui che restano all'ente anche con il canone (€)?", "numero", ipotesi="0"),
            Domanda("ppp_rischi", "Extracosti dell'appalto che il partenariato trasferisce al privato (% dei lavori)?", "numero", ipotesi=P.ipotesi("rischi")),
        ]  # fmt: skip
    r = t.get("rinnovo") or {}
    out += [
        Domanda("tasso", "Tasso di attualizzazione (%)?", "numero", ipotesi=P.ipotesi("tasso")),
        Domanda("anni", "Durata dell'analisi (anni, massimo 50)?", "numero", ipotesi=P.ipotesi("anni")),
        Domanda("tecniche", "Spese tecniche (% dei lavori)?", "numero", ipotesi=P.ipotesi("tecniche")),
        Domanda("imprevisti", "Imprevisti (% dei lavori)?", "numero", ipotesi=P.ipotesi("imprevisti")),
        Domanda("iva_lavori", "IVA sui lavori (%)?", "numero", ipotesi=P.ipotesi("iva_lavori")),
        Domanda("iva_servizi", "IVA sui servizi (%)?", "numero", ipotesi=P.ipotesi("iva_servizi")),
        Domanda("rinnovo", "Rinnovo a metà vita di parti dell'opera (% dei lavori)?", "numero", ipotesi=str(r.get("percento", 0))),
        Domanda("anno_rinnovo", "Anno del rinnovo (0 = nessuno)?", "numero", ipotesi=str(r.get("anno", 0))),
        Domanda("documenti", "Quali documenti ci sono già, fuori da AURA? Uno per riga", "testo_lungo",
                aiuto="Per esempio: " + "; ".join(x["nome"] for x in P.configurazione()["documenti_comuni"][2:3] + t["documenti"][:2] if "dato" not in x)),
        Domanda("soluzione", "Quale soluzione propone il RUP?", "scelta",
                (("0", "Opzione zero"), *((str(i), f"Alternativa {i}") for i in range(1, n + 1)), ("no", "Non ancora decisa")), ipotesi="no"),
        Domanda("motivazione", "Perché questa soluzione?", "testo_lungo"),
    ]  # fmt: skip
    return out


async def domande(c: Contesto, soggetto: dict[str, Any]) -> list[Domanda]:
    return elenco_domande(soggetto)


# --------------------------------------------------------------------------- dati economici


def quante(risposte: Mapping[str, Any]) -> int:
    v = str(risposte.get("numero_alternative") or "2")
    return min(max(int(v), 1), MAX_ALTERNATIVE) if v.isdigit() else 2


def alternative(r: Risposte) -> tuple[list[tuple[int, str]], list[C.Alternativa], list[str]]:
    """(tutte: numero e nome; quelle con lavori e costi annui, che si possono confrontare; che cosa manca)."""
    tutte, complete, mancanti = [], [], []
    for i in range(1, quante(r.valori) + 1):
        nome = r(f"a{i}_nome") or f"Alternativa {i}"
        tutte.append((i, nome))
        mancanti += r.senza_risposta(*(f"a{i}_{x}" for x in ("nome", "descrizione", "lavori", "costi", "mesi")))
        lavori, costi = r(f"a{i}_lavori"), r(f"a{i}_costi")
        if lavori is not None and costi is not None:
            complete.append(C.Alternativa(str(i), nome, lavori, costi, r(f"a{i}_ricavi") or ZERO, r(f"a{i}_mesi")))
    return tutte, complete, mancanti


def parametri(r: Risposte) -> C.Parametri:
    """Le risposte vuote valgono l'ipotesi della domanda; la durata sta fra 1 e 50 anni come nel foglio Excel."""

    def v(codice: str) -> Decimal:
        x = r(codice)
        q = r.domande.get(codice)
        return x if x is not None else Decimal(q.ipotesi if q and q.ipotesi else 0)

    return C.Parametri(v("tasso"), min(max(int(v("anni")), 1), 50), v("iva_lavori"), v("iva_servizi"), v("tecniche"), v("imprevisti"), v("rinnovo"),
                       int(v("anno_rinnovo")), v("ppp_rischi"), Decimal(P.ipotesi("inflazione")))  # fmt: skip


def foglio_calcolo(soggetto: Mapping[str, Any], risposte: Mapping[str, Any]) -> tuple[str, bytes]:
    """(nome, contenuto) del foglio Excel con le formule. LookupError se nessuna alternativa ha lavori e costi annui."""
    from common.redazione.convenienza_excel import foglio

    r = Risposte(elenco_domande({**soggetto, "risposte": risposte}), risposte)
    _, complete, _ = alternative(r)
    if not complete:
        raise LookupError("Per il foglio di calcolo servono lavori e costi annui di almeno un'alternativa")
    nome = re.sub(r"[^\w -]", "", r("titolo") or "intervento").strip()[:60] or "intervento"
    return f"DOCFAP - {nome} - calcoli.xlsx", foglio(f"DOCFAP – {r('titolo') or ''} – calcoli", complete, r("costo_attuale"), parametri(r), Decimal(P.configurazione()["variazioni"]["scarto"]))


# --------------------------------------------------------------------------- sezioni


def _anni(v: Decimal | None, p: C.Parametri) -> str:
    return f"{num(v, 1)} anni" if v is not None else f"oltre {p.anni} anni"


def _cap1(r: Risposte, d: DatiSede | None, t: dict[str, Any], lavori: Decimal | None) -> list[Sezione]:
    titolo = r("titolo") or t["nome"]
    dove = f" presso la sede {d.nome}" if d else ""
    premessa = (f"Il documento confronta le alternative per l'intervento «{titolo}»{dove}. È redatto secondo l'art. 2 dell'allegato I.7 al D.Lgs. 36/2023, "
                f"nel rispetto del quadro esigenziale, e precede il documento di indirizzo alla progettazione (DIP). {P.docfap_dovuto(lavori)} "
                "La profondità dell'analisi è proporzionata al tipo e alla dimensione dell'intervento.")  # fmt: skip
    obiettivi = [[a, b, "da definire"] for a, b in t["obiettivi"]]
    return [
        Sezione("premessa", "1.1 Premessa e oggetto", testo=premessa, fonti=[d.fonte()] if d else []),
        Sezione("obiettivi", "1.2 Obiettivi e indicatori", {"intervento": titolo, "tipo": t["nome"], "obiettivi_indicati": r("obiettivi")},
                [Tabella("Obiettivi e indicatori di prestazione proposti", ["Obiettivo", "Indicatore", "Valore atteso"], obiettivi)],
                istruzioni="Spiega gli obiettivi indicati dal committente, senza aggiungerne altri. Un paragrafo.",
                testo=r("obiettivi") or "Da verificare: obiettivi non indicati.", da_verificare=["Da verificare: valori attesi degli indicatori, a cura del RUP."]),
        Sezione("fabbisogni", "1.3 Fabbisogni ed esigenze", {"fabbisogni": r("fabbisogni")} if r("fabbisogni") else {},
                istruzioni="Riordina i fabbisogni e le esigenze indicati, con le loro quantità. Non aggiungere stime." if r("fabbisogni") else "",
                testo=r("fabbisogni") or "Da verificare: fabbisogni non indicati. Il quadro esigenziale è di competenza del committente.",
                da_verificare=r.senza_risposta("fabbisogni")),
    ]  # fmt: skip


SCHEDE_STATO = ("sede", "titolo", "superfici", "antincendio", "impianti", "energia", "contratti", "bim")


def stato_di_fatto(d: DatiSede | None, titolo: str, extra: Mapping[str, Any]) -> Sezione:
    """Lo stato dei luoghi con ciò che AURA sa della sede; serve anche al DIP. [extra]: risposte che descrivono l'esistente."""
    detto = [f"{k} {v}" for k, v in extra.items() if v]
    if d is None:
        return Sezione("stato_fatto", titolo, dict(extra), testo="\n".join(detto) or "Da verificare: stato di fatto da descrivere, l'intervento non è collegato a una sede di AURA.",
                       da_verificare=["Da verificare: sede o area dell'intervento."])  # fmt: skip
    schede = [SC.SCHEDE[k](d) for k in SCHEDE_STATO]
    return Sezione("stato_fatto", titolo, {"riepilogo": [s.testo for s in schede], **{s.chiave: s.dati for s in schede if not s.vuota}, **({"dettagli": dict(extra)} if detto else {})},
                   [x for s in schede for x in s.tabelle], [f for s in schede for f in s.fonti],
                   "Descrivi lo stato di fatto in due o tre paragrafi: sede, dimensioni, situazione antincendio, impianti ed energia. Rinvia alle tabelle per il dettaglio.",
                   "\n".join([s.testo for s in schede] + detto), [s.testo for s in schede if s.vuota])  # fmt: skip


def inquadramento(r: Risposte, d: DatiSede | None, titolo: str) -> Sezione:
    cat = SC.catasto(d) if d else None
    righe = [["Strumento urbanistico", r("urbanistica") or "Da verificare"], ["Carta archeologica", r("archeologia") or "Da verificare"], ["Altri vincoli", r("vincoli") or "Da verificare"]]
    testo = " ".join(x for x in (f"L'area è in {d.indirizzo}." if d and d.indirizzo else "", cat.testo if cat else "",
                                 "Compatibilità urbanistica, archeologia e vincoli sono nella tabella; le voci da verificare si controllano prima di approvare il documento.") if x)  # fmt: skip
    return Sezione("inquadramento", titolo, tabelle=[Tabella("Compatibilità e vincoli", ["Tema", "Situazione"], righe), *(cat.tabelle if cat else [])],
                   fonti=cat.fonti if cat else [], testo=testo, da_verificare=r.senza_risposta("urbanistica", "archeologia", "vincoli")
                   + ["Da verificare: allegare corografia e stralcio dello strumento urbanistico comunale."])  # fmt: skip


def _cap3_4(r: Risposte, t: dict[str, Any], tutte: list[tuple[int, str]], complete: list[C.Alternativa], p: C.Parametri, mancanti: list[str]) -> list[Sezione]:
    attuale = r("costo_attuale")
    zero = f"L'opzione zero è la non realizzazione dell'intervento. {t['opzione_zero']}"
    if attuale is not None:
        zero += f" Costa oggi {eur(attuale)} all'anno, cioè {eur(C.ciclo_zero(attuale, p))} in valore attuale su {p.anni} anni."
    descr = {n: r(f"a{n}_descrizione") for n, _ in tutte}
    esempi = "; ".join(t["alternative"])
    senza = all(r(f"a{n}_nome") is None for n, _ in tutte)
    esiti = [C.calcola(a, attuale, p) for a in complete]
    parti = [f"Alternativa {n}, {nome}: {descr[n] or 'da verificare, descrizione non indicata.'}" for n, nome in tutte]
    return [
        Sezione("opzione_zero", "3.1 Opzione zero", testo=zero, da_verificare=r.senza_risposta("costo_attuale")),
        Sezione("alternative", "3.2 Alternative considerate", tabelle=[Tabella("Alternative", ["N.", "Alternativa"], [["0", "Opzione zero"], *[[str(n), nome] for n, nome in tutte]])],
                testo="Le alternative sono quelle indicate da chi redige il documento; l'opzione zero è sempre compresa."
                + (f" Da verificare: le alternative non sono ancora definite. Per questo tipo d'intervento si considerano di solito: {esempi}." if senza else ""),
                da_verificare=[f"Da verificare: indicare le alternative (di solito: {esempi})."] if senza else []),
        Sezione("schemi", "3.3 Schemi grafici", testo="Da verificare: allegare per ogni alternativa uno schema grafico che ne mostri le caratteristiche essenziali. AURA non produce gli elaborati grafici.",
                da_verificare=["Da verificare: schemi grafici delle alternative."]),
        Sezione("descrizione", "4.1 Descrizione delle alternative", {"alternative": [{"numero": n, "nome": nome, "descrizione": descr[n]} for n, nome in tutte]},
                istruzioni="Descrivi ogni alternativa con pregi e limiti indicati, un paragrafo ciascuna. Non inventare soluzioni tecniche." if any(descr.values()) else "",
                testo="\n".join(parti), da_verificare=[x for x in mancanti if "nome?" in x or "prevede" in x]),
        Sezione("autorizzazioni", "4.2 Autorizzazioni e pareri", tabelle=[Tabella("Titoli da confermare con il progettista", ["Titolo o parere"], [[x] for x in t["autorizzazioni"]])],
                testo="I titoli abilitativi e i pareri probabili sono nella tabella; quelli effettivi dipendono dalla soluzione e dai vincoli.",
                da_verificare=["Da verificare: titoli abilitativi e pareri per la soluzione scelta."]),
        Sezione("tempi", "4.3 Tempi di attuazione", tabelle=[Tabella("Durata prevista", ["Alternativa", "Mesi"], [["Opzione zero", "nessuno"], *[[nome, num(r(f"a{n}_mesi"))] for n, nome in tutte]])],
                testo="I mesi comprendono progettazione, affidamento, lavori e collaudo.", da_verificare=[x for x in mancanti if "mesi" in x]),
        Sezione("costi", "4.4 Stima sommaria dei costi",
                tabelle=[Tabella("Investimento", ["Alternativa", "Lavori, IVA esclusa €", "Spese tecniche %", "Imprevisti %", "Investimento, IVA compresa €"],
                                 [[e.alternativa.nome, e.alternativa.lavori, num(p.tecniche), num(p.imprevisti), e.investimento] for e in esiti])] if esiti else [],
                testo="I costi dei lavori sono quelli indicati da chi redige il documento, da prezzi parametrici; AURA aggiunge spese tecniche, imprevisti e IVA."
                if esiti else "Da verificare: nessuna alternativa ha il costo dei lavori e i costi annui.",
                da_verificare=[x for x in mancanti if "(€)" in x] + r.da_confermare("tecniche", "imprevisti", "iva_lavori", "iva_servizi") + _imprevisti(p)),
    ]  # fmt: skip


def _imprevisti(p: C.Parametri) -> list[str]:
    n = P.norma("imprevisti")
    basso, alto = n.valore
    return [] if basso <= p.imprevisti <= alto else [f"Da verificare: imprevisti {num(p.imprevisti)}%, fuori dai limiti fra {num(basso)}% e {num(alto)}% ({n.riferimento})."]


def _cap5(r: Risposte, complete: list[C.Alternativa], p: C.Parametri) -> list[Sezione]:
    attuale, v = r("costo_attuale"), P.configurazione()["variazioni"]
    metodo = (f"I flussi annui di ogni alternativa si confrontano con l'opzione zero su {p.anni} anni, a prezzi costanti, con un tasso di attualizzazione del {num(p.tasso)}%. "
              "L'IVA è un costo per l'ente. Il costo del ciclo di vita somma investimento, costi annui e rinnovo, meno i ricavi. "
              + (f"È previsto un rinnovo del {num(p.rinnovo)}% dei lavori all'anno {p.anno_rinnovo}. " if p.rinnovo and p.anno_rinnovo else "")
              + "Non si assegna un valore economico agli effetti sociali e ambientali.")  # fmt: skip
    out = [Sezione("metodo", "5.1 Metodo e ipotesi", testo=metodo, da_verificare=r.da_confermare("tasso", "anni", "rinnovo", "anno_rinnovo"))]
    if not complete:
        return [*out, Sezione("indicatori", "5.2 Indicatori economici", testo="Da verificare: il confronto economico si calcola quando almeno un'alternativa ha lavori e costi annui.",
                              da_verificare=["Da verificare: lavori e costi annui delle alternative."])]  # fmt: skip
    esiti = [C.calcola(a, attuale, p) for a in complete]
    righe = [["Investimento €", ZERO, *[e.investimento for e in esiti]], ["Costo annuo netto €", attuale, *[e.alternativa.costi - e.alternativa.ricavi for e in esiti]],
             ["Costo del ciclo di vita €", None if attuale is None else C.ciclo_zero(attuale, p), *[e.ciclo_di_vita for e in esiti]],
             ["Costo annuo equivalente €", attuale, *[e.annuo_equivalente for e in esiti]]]  # fmt: skip
    if attuale is not None:
        righe += [["Beneficio annuo €", ZERO, *[e.beneficio_annuo for e in esiti]], ["Valore attuale netto €", ZERO, *[e.van for e in esiti]],
                  ["Tasso interno di rendimento", "—", *["—" if e.tir is None else f"{num(e.tir)}%" for e in esiti]],
                  ["Tempo di ritorno", "—", *[_anni(e.ritorno, p) for e in esiti]]]  # fmt: skip
    nomi = [e.alternativa.nome for e in esiti]
    frasi = []
    for e in esiti:
        f = f"{e.alternativa.nome}: investimento di {eur(e.investimento)} e costo del ciclo di vita di {eur(e.ciclo_di_vita)}"
        frasi.append(f + (f"; valore attuale netto di {eur(e.van)}, tempo di ritorno: {_anni(e.ritorno, p)}." if e.van is not None else "."))
    out += [
        Sezione("indicatori", "5.2 Indicatori economici", {"risultati": frasi, "anni": p.anni}, [Tabella("Indicatori", ["Grandezza", "Opzione zero", *nomi], righe)],
                istruzioni="Commenta i risultati riportando gli importi esatti. Un valore attuale netto negativo significa che la spesa non è recuperata: dillo senza attenuarlo.",
                testo="\n".join(frasi), da_verificare=r.senza_risposta("costo_attuale")),
        Sezione("sensitivita", "5.3 Analisi di sensitività",
                tabelle=[Tabella("Valore attuale netto €" if attuale is not None else "Costo del ciclo di vita €", ["Ipotesi cambiata", *nomi],
                                 [[n, *x] for n, x in C.sensitivita(complete, attuale, p, [Decimal(str(t)) for t in v["tassi"]], Decimal(v["scarto"]))])],
                testo="La tabella mostra come cambia il risultato se cambia una sola ipotesi per volta. Il foglio di calcolo permette altre prove."),
    ]  # fmt: skip
    return out


def _partenariato(r: Risposte, complete: list[C.Alternativa], p: C.Parametri) -> Sezione:
    fp = P.norma("finanza_progetto")
    base = (f"Per gli interventi in partenariato il documento contiene anche l'analisi costi-ricavi ({ALL_I7}, art. 2, comma 8). Prima di ricorrervi serve la valutazione "
            f"preliminare di convenienza e fattibilità, che confronta partenariato e appalto sullo stesso periodo (art. 175, comma 2, {CODICE}). {fp.valore} ({fp.riferimento}).")  # fmt: skip
    mancano = r.senza_risposta("ppp_canone", "costo_attuale")
    a = next((x for x in complete if x.codice == str(r("ppp_alternativa") or "1")), None)
    resto = ["Da verificare: idoneità al finanziamento privato, matrice dei rischi, soluzioni innovative ed effetti sul bilancio."]
    if mancano or a is None:
        return Sezione("ppp", "5.4 Partenariato pubblico-privato", testo=f"{base}\nDa verificare: il confronto si calcola con canone, costo annuo attuale e dati dell'alternativa.",
                       da_verificare=mancano + resto)  # fmt: skip
    e = C.ppp(a, r("costo_attuale"), r("ppp_canone"), r("ppp_indicizzato") or ZERO, r("ppp_residui") or ZERO, p)
    differenza = e.appalto - e.costo
    testo = (f"{base}\nPer l'alternativa «{a.nome}», il partenariato costa {eur(e.costo)} in valore attuale su {p.anni} anni; l'appalto {eur(e.appalto)}, compresi i rischi che resterebbero "
             f"all'ente. " + (f"Il partenariato costa {eur(abs(differenza))} {'in meno' if differenza > 0 else 'in più'} dell'appalto. " if differenza else "I due costi sono uguali. ")
             + f"Rispetto all'opzione zero il valore attuale netto è di {eur(e.van)}. Il canone del primo anno che pareggia i conti è di {eur(e.pareggio)}.")  # fmt: skip
    return Sezione("ppp", "5.4 Partenariato pubblico-privato", tabelle=[Tabella("Appalto e partenariato, valori attuali", ["Grandezza", "€"], [
        ["Costo dell'appalto con i rischi", e.appalto], ["Costo del partenariato", e.costo], ["Valore attuale netto del partenariato", e.van], ["Somma dei canoni", e.canoni],
        ["Canone di pareggio, primo anno", e.pareggio]])], testo=testo, da_verificare=r.da_confermare("ppp_alternativa", "ppp_indicizzato", "ppp_residui", "ppp_rischi") + resto)  # fmt: skip


def _cap6(r: Risposte, t: dict[str, Any], tutte: list[tuple[int, str]], complete: list[C.Alternativa], p: C.Parametri) -> list[Sezione]:
    attuale = r("costo_attuale")
    esiti = {e.alternativa.codice: e for e in (C.calcola(a, attuale, p) for a in complete)}
    nomi = {"0": "Opzione zero", **{str(n): nome for n, nome in tutte}}
    codice, perche = C.migliore(list(esiti.values()), attuale, t["regola"])
    matrice = [["Costo del ciclo di vita €", None if attuale is None else C.ciclo_zero(attuale, p), *[esiti[str(n)].ciclo_di_vita if str(n) in esiti else "Da verificare" for n, _ in tutte]]]
    if attuale is not None:
        matrice.append(["Valore attuale netto €", ZERO, *[esiti[str(n)].van if str(n) in esiti else "Da verificare" for n, _ in tutte]])
    matrice += [["Mesi per realizzarla", "nessuno", *[num(r(f"a{n}_mesi")) for n, _ in tutte]]]
    matrice += [[x, *["valuta il RUP"] * (len(tutte) + 1)] for x in P.configurazione()["criteri"]]
    incomplete = [nome for n, nome in tutte if str(n) not in esiti]
    criterio = ("L'intervento è un investimento: conviene se il valore attuale netto è positivo." if t["regola"] == "van"
                else "L'intervento risponde a un'esigenza da soddisfare: fra le soluzioni ammissibili si confronta il costo del ciclo di vita.")  # fmt: skip
    conto = (f"Secondo i soli conti la soluzione preferibile è «{nomi[codice]}». {perche}" if codice else f"Da verificare: {perche[0].lower()}{perche[1:]}")
    if codice and incomplete:
        conto += f" Restano fuori dal confronto economico, perché incomplete: {', '.join(incomplete)}."
    scelta = r("soluzione") or "no"
    dv, motivo = [], r("motivazione")
    if scelta == "no":
        fine = "Da verificare: il RUP deve ancora indicare la soluzione con il miglior rapporto tra costi e benefici."
        dv.append(fine)
    else:
        fine = f"La soluzione proposta è «{nomi[scelta]}»." + (f" {motivo}" if motivo else "")
        if not motivo:
            dv += r.senza_risposta("motivazione")
        if codice and scelta != codice:
            dv.append(f"Da verificare: la soluzione proposta («{nomi[scelta]}») non è quella preferita dai conti («{nomi[codice]}»): la motivazione deve dirne il perché.")
    fatti = {"esito_dei_conti": conto, "soluzione_proposta": nomi.get(scelta), "motivazione": motivo}
    return [
        Sezione("confronto", "6.1 Criteri e matrice di confronto", tabelle=[Tabella("Matrice di confronto", ["Criterio", *nomi.values()], matrice)],
                testo=f"{criterio} La matrice è lo strumento di supporto alla decisione: AURA compila le righe economiche e i tempi, le altre le valuta il RUP. {conto}",
                da_verificare=["Da verificare: valutazione del RUP sui criteri non economici."] + ([f"Da verificare: dati economici di {', '.join(incomplete)}."] if incomplete else [])),
        P.con_dopo(Sezione("conclusioni", "6.2 Soluzione proposta", fatti,
                           istruzioni="Scrivi le conclusioni: esito dei conti, soluzione proposta dal RUP e motivazione. Se differiscono, dillo. Non scegliere tu." if scelta != "no" else "",
                           testo=f"{conto}\n{fine}", da_verificare=dv), "indicatori", "confronto"),
    ]  # fmt: skip


async def raccogli(c: Contesto, soggetto: dict[str, Any], risposte: dict[str, Any]) -> Raccolta:
    codice = risposte.get("tipo_intervento") if risposte.get("tipo_intervento") in P.tipi() else "altro"
    risposte = {**risposte, "tipo_intervento": codice}
    r = Risposte(elenco_domande({**soggetto, "risposte": risposte}), risposte)
    t, sede_id = P.tipi()[codice], P.scelta_sede(soggetto)
    d = await leggi(c, sede_id) if sede_id else None
    tutte, complete, mancanti = alternative(r)
    p = parametri(r)
    lavori = r("importo_lavori") if r("importo_lavori") is not None else max((a.lavori for a in complete), default=None)
    specifiche = {q.testo: r.etichetta(q.codice) for q in P.domande_tipo(codice)}
    stato = stato_di_fatto(d, "2.1 Stato di fatto", specifiche)
    stato.da_verificare += r.senza_risposta(*(q.codice for q in P.domande_tipo(codice)))
    sezioni = [*_cap1(r, d, t, lavori), stato, inquadramento(r, d, "2.2 Inquadramento territoriale e vincoli"), *_cap3_4(r, t, tutte, complete, p, mancanti), *_cap5(r, complete, p)]
    if r("modalita") == "ppp":
        sezioni.append(_partenariato(r, complete, p))
    sezioni += _cap6(r, t, tutte, complete, p)
    cam = P.norma("cam_edilizia")
    righe, senza_documenti = P.documenti(P.configurazione()["documenti_comuni"] + t["documenti"], d, r("documenti"))
    sezioni += [
        Sezione("sostenibilita", "7. Gestione, ambiente e sicurezza",
                testo=f"La progettazione applica, per quanto pertinenti, i criteri ambientali minimi: {cam.valore}, {cam.riferimento}. La manutenzione prevista è compresa nei costi annui di ogni "
                f"alternativa. Controlli e monitoraggi: {t['monitoraggio']} I lavori in una sede in esercizio richiedono misure per la continuità delle attività e la separazione dei percorsi di cantiere."),
        Sezione("norme", "Norme di riferimento", tabelle=[Tabella("Norme da confermare con il progettista", ["Norma"], [[x] for x in P.configurazione()["norme_comuni"] + t["norme"]])],
                testo="Elenco proposto per il tipo d'intervento: il progettista lo conferma e lo completa."),
        Sezione("documenti", "Documenti necessari", tabelle=[Tabella("Documenti", ["Documento", "Necessario", "Situazione"], righe)], testo="Che cosa serve per completare il documento e che cosa c'è già."),
    ]  # fmt: skip
    sezioni.append(Sezione("contenuti", "Contenuti richiesti dalla norma", tabelle=[Tabella(f"{ALL_I7}, art. 2, comma 4", ["Lettera", "Contenuto", "Dove si trova"], COPERTURA.righe(sezioni))],
                           testo="Corrispondenza fra i contenuti obbligatori e le parti del documento."))  # fmt: skip
    sezioni.append(P.sezione_firma("Il Responsabile unico del progetto", f"Il committente approva il DOCFAP con propria determinazione ({ALL_I7}, art. 2, comma 9)."))
    out = Raccolta("Documento di fattibilità delle alternative progettuali", r("titolo") or t["nome"], sezioni, senza_documenti + (d.mancanti_permessi() if d else []),
                   soggetto.get("contratto_id"), sede_id, "31")  # fmt: skip
    for s in out.sezioni:  # importi al centesimo: gli indicatori nascono da divisioni
        for tab in s.tabelle:
            tab.righe = [[round(x, 2) if isinstance(x, Decimal) else x for x in riga] for riga in tab.righe]
    out.mancanti += verifica(out)
    return out


def verifica(r: Raccolta, testi: Mapping[str, str] | None = None) -> list[str]:
    """Controlli di qualità, anche sul testo già scritto dal modello o corretto a mano."""
    out = P.controlla(r, COPERTURA, testi)
    if "opzione_zero" not in {s.id for s in r.sezioni}:
        out.append("Manca l'opzione zero")
    return out


TIPO = Tipo("docfap", "DOCFAP", "Documento di fattibilità delle alternative progettuali: opzione zero, alternative, costi del ciclo di vita e confronto", "sede", domande, raccogli,
            ("patrimonio.sedi",))  # fmt: skip
