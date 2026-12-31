"""M2 – Istruttoria per modifica o variante (progettazione/aura_redazione.md). I conti sono in limiti_modifiche.py; il caso giuridico lo sceglie il
RUP. Ai contratti del D.Lgs. 50/2016 i limiti del codice nuovo non si applicano: la relazione lo dice e non li calcola."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from common.procedimento import regole as R
from common.redazione import contratto as C
from common.redazione import limiti_modifiche as L
from common.redazione.base import Contesto, Domanda, Fonte, Raccolta, Sezione, Tipo
from common.relazioni import Tabella

SI_NO = (("si", "Sì"), ("no", "No"), ("non_so", "Non so"))
DECIDE = "da_decidere"


def _terna(codice: str, testo: str, aiuto: str = "") -> Domanda:
    return Domanda(codice, testo, "scelta", SI_NO, aiuto=aiuto, ipotesi="non_so")


def _b(v: Any) -> bool | None:
    return {"si": True, "no": False}.get(v)


def fatti(r: dict[str, Any]) -> L.Fatti:
    circostanza = r.get("circostanza")
    return L.Fatti(prevista_in_gara=_b(r.get("prevista_in_gara")), supplementari=_b(r.get("supplementari")), contraente_sostituibile=_b(r.get("contraente_sostituibile")),
                   circostanza=None if circostanza in (None, "non_so") else circostanza, prevedibile=_b(r.get("prevedibile")), errore_progetto=_b(r.get("errore_progetto")),
                   struttura_inalterata=_b(r.get("struttura_inalterata")), quinto_in_gara=_b(r.get("quinto_in_gara")), non_sostanziale=_b(r.get("non_sostanziale")),
                   squilibrio=_b(r.get("squilibrio")))  # fmt: skip


async def domande(ctx: Contesto, soggetto: dict[str, Any]) -> list[Domanda]:
    d = await C.leggi(ctx, soggetto["contratto_id"])
    risposte = soggetto.get("risposte") or {}
    out = [
        Domanda("causa", "Che cosa è successo e che cosa serve cambiare?", "testo_lungo", obbligatoria=True),
        Domanda("conosciuta_il", "Quando si è saputo?", "data"),
        Domanda("documento", "Da quale documento risulta?", aiuto="Verbale, ordine di servizio, lettera con protocollo"),
        Domanda("importo", "Importo in più, IVA esclusa", "numero", obbligatoria=True, aiuto="Con il meno davanti se è una diminuzione, 0 se non cambia"),
        Domanda("giorni", "Giorni in più", "numero", ipotesi="0"),
        Domanda("perizia", "C'è la perizia o la relazione del direttore dei lavori o dell'esecuzione?", "scelta", (("si", "Sì"), ("no", "Non ancora")), ipotesi="no"),
    ]
    if d.codice != R.C36:
        return out
    out += [
        _terna("prevista_in_gara", "Una clausola dei documenti di gara prevede questa modifica?", "Chiara, precisa e inequivocabile, anche come opzione"),
        _terna("supplementari", "Sono prestazioni nuove, che il contratto non comprendeva?"),
        _terna("contraente_sostituibile", "Si potrebbero affidare a un'altra impresa senza problemi tecnici o maggiori costi?"),
        Domanda("circostanza", "La causa è una di queste?", "scelta", (*((k, v[0].upper() + v[1:]) for k, v in L.CIRCOSTANZE.items()), ("nessuna", "Nessuna di queste"), ("non_so", "Non so")), ipotesi="non_so"),
        _terna("prevedibile", "Era già nota o prevedibile al momento del progetto o della consegna?"),
        _terna("errore_progetto", "Dipende da un errore o da un'omissione del progetto?"),
        _terna("non_sostanziale", "È una soluzione migliorativa, una compensazione o la soluzione di un problema tecnico coperta dal quadro economico?"),
        _terna("struttura_inalterata", "Il contratto resta lo stesso nella struttura e nello scopo?"),
        _terna("quinto_in_gara", "I documenti di gara prevedono il quinto d'obbligo?"),
        _terna("squilibrio", "L'impresa chiede un riequilibrio per eventi straordinari, a parità di prestazioni?"),
        Domanda("gia_minori", "Di varianti e modifiche già registrate, quanto è stato fatto come «minore importo» (comma 3)?", "numero",
                aiuto=f"Registrate in AURA: {C.euro(C.importo_varianti(d))}. Vuoto: si contano tutte"),
        Domanda("indicizzazione", "Il contratto ha una clausola di adeguamento dei prezzi già applicata?", "si_no", ipotesi="no"),
        Domanda("approvata_il", "Data di approvazione, se è già decisa", "data"),
    ]  # fmt: skip
    if risposte.get("causa") and risposte.get("importo") is not None:  # seconda serie: le ipotesi che le risposte non escludono
        possibili = [x for x in L.casi(fatti(risposte)) if x["esito"] != L.ESCLUSO]
        out.append(Domanda("caso", "Quale caso dell'art. 120 proponi?", "scelta", (*((x["codice"], f"{x['nome']}" + ("" if x["esito"] == L.POSSIBILE else " (da chiarire)")) for x in possibili),
                                                                                     (DECIDE, "Decido dopo, leggendo l'istruttoria")), ipotesi=DECIDE))  # fmt: skip
        if risposte.get("prevedibile") != "si" and (p := _prima_del_progetto(d, risposte)):
            out.append(Domanda("spiega_data", p + " Come si spiega?", "testo_lungo"))
    return out


def _prima_del_progetto(d: C.DatiContratto, r: dict[str, Any]) -> str | None:
    """La causa era già nota quando il contratto non c'era ancora o i lavori non erano consegnati?"""
    quando = r.get("conosciuta_il")
    limiti = [(d.dati.data_consegna if d.dati else None, "la consegna"), (d.c.determina_data, "la determina di affidamento"), (d["data_avvio_procedura"], "l'avvio della procedura")]
    for giorno, nome in reversed(limiti):
        if quando and giorno and quando <= giorno:
            return f"La causa era nota il {quando:%d/%m/%Y}, prima che ci fosse {nome} ({giorno:%d/%m/%Y})."
    return None


async def raccogli(ctx: Contesto, soggetto: dict[str, Any], risposte: dict[str, Any]) -> Raccolta:
    d = await C.leggi(ctx, soggetto["contratto_id"])
    nuovo, importo, giorni = d.codice == R.C36, risposte["importo"], int(risposte.get("giorni") or 0)
    iniziale = d["importo"] if d["importo"] else None
    f, mancanti, fonte = fatti(risposte), [], d.fonte()
    if d.economico is None:
        mancanti.append("Riepilogo economico: non visibile con i tuoi permessi. Le modifiche già registrate non sono contate")
    if iniziale is None:
        mancanti.append("Nel contratto manca l'importo iniziale: i limiti non si calcolano")
    gia = C.importo_varianti(d)
    calcolo = None
    if nuovo and iniziale:
        revisione = Decimal(str(d.economico["revisione_prezzi"] or 0)) if d.economico and risposte.get("indicizzazione") else L.ZERO
        calcolo = L.calcola(L.Importi(iniziale, importo, gia, risposte.get("gia_minori"), revisione), d.natura)
    casi = L.casi(f) if nuovo else []
    scelto = risposte.get("caso") if risposte.get("caso") not in (None, DECIDE) else None
    x = Raccolta(f"Istruttoria per la modifica del contratto {d.nome}", d.c.titolo, contratto_id=d.id, fase="43")
    verso = "aumento" if importo > 0 else "diminuzione" if importo < 0 else "nessuna variazione di importo"

    # 1. situazione di fatto
    dati = {"contratto": f"{d.nome}, {d.c.titolo}", "appaltatore": d.operatore, "importo del contratto": iniziale, "che cosa è successo, riferito dal RUP": risposte["causa"],
            "conosciuta il": risposte.get("conosciuta_il"), "documento": risposte.get("documento"), "variazione di importo (IVA esclusa)": importo, "tipo di variazione": verso,
            "giorni in più": giorni, "perizia o relazione del direttore": "presente" if risposte.get("perizia") == "si" else "non ancora presente"}  # fmt: skip
    verificare = [t for v, t in ((risposte.get("documento"), "documento da cui risulta la causa"), (risposte.get("conosciuta_il"), "data in cui si è saputo"),
                                 (risposte.get("perizia") == "si", "perizia o relazione motivata del direttore dei lavori o dell'esecuzione")) if not v]  # fmt: skip
    if prima := _prima_del_progetto(d, risposte):
        dati["controllo delle date"] = prima
        dati["spiegazione del RUP"] = risposte.get("spiega_data")
        if not risposte.get("spiega_data"):
            verificare.append(prima + " Una causa già nota non è imprevedibile")
    x.sezioni.append(Sezione("fatto", "Situazione di fatto", {k: v for k, v in dati.items() if v is not None}, fonti=[fonte, *([Fonte(risposte["documento"], C.SCHEDA, d.id)] if risposte.get("documento") else [])],
                             istruzioni="Descrivi che cosa è successo, quando si è saputo, da quale documento risulta e che cosa si chiede. Non qualificare la modifica e non citare norme.",
                             testo=risposte["causa"], da_verificare=verificare))  # fmt: skip

    if not nuovo:
        motivo = (f"Il contratto segue il {d.codice_testo()}, che regola le modifiche all'art. 106." if d.codice == R.C50
                  else "AURA non sa quale codice dei contratti segue questo contratto.")  # fmt: skip
        x.sezioni.append(Sezione("caso", "Caso previsto dal codice", testo=f"{motivo} AURA calcola solo i limiti dell'art. 120 del D.Lgs. 36/2023, che qui non applica: regole non calcolate. "
                                 "Il RUP indica il caso, i limiti e gli adempimenti del codice che vale per il contratto.", da_verificare=["caso, limiti e adempimenti del codice applicabile al contratto"], fonti=[fonte]))  # fmt: skip
        mancanti.append("Regole non calcolate: il contratto non risulta sotto il D.Lgs. 36/2023")
        x.sezioni += [await _copertura(ctx, d, importo, mancanti), _tempi(d, giorni, mancanti)]
        x.mancanti = mancanti
        return x

    # 2. caso proposto e alternative
    righe = [[c["nome"], c["norma"], _esito(c, calcolo), "; ".join(c["motivi"]) or "Le risposte non lo escludono"] for c in casi]
    aperti = [c for c in casi if c["esito"] != L.ESCLUSO]
    dati = {"caso proposto dal RUP": L.CASI[scelto].nome if scelto else "non ancora scelto", "norma": L.CASI[scelto].norma if scelto else None,
            "presupposti da dimostrare": list(L.CASI[scelto].presupposti) if scelto else None,
            "ipotesi che le risposte non escludono": [{"caso": c["nome"], "norma": c["norma"], "presupposti": c["presupposti"], "da chiarire": c["motivi"]} for c in aperti if c["codice"] != scelto],
            "circostanza indicata": L.CIRCOSTANZE.get(risposte.get("circostanza") or "")}  # fmt: skip
    if f.errore_progetto:
        dati["errore di progetto"] = ("Il RUP indica un errore o un'omissione del progetto. Non è una circostanza imprevedibile. L'ente lo verifica con il progettista e l'appaltatore e cerca la soluzione progettuale "
                                      "(art. 120, comma 15-bis, del D.Lgs. 36/2023); al progettista esterno si chiedono le prestazioni per rimediare (art. 41, comma 8-bis, del D.Lgs. 36/2023)")  # fmt: skip
    dafare = [] if scelto else ["caso dell'art. 120: lo sceglie il RUP fra le ipotesi indicate"]
    if scelto and next((c["esito"] for c in casi if c["codice"] == scelto), None) == L.DA_CHIARIRE:
        dafare += [m for c in casi if c["codice"] == scelto for m in c["motivi"]]
    x.sezioni.append(Sezione("caso", "Caso dell'art. 120 e alternative", {k: v for k, v in dati.items() if v}, [Tabella("Ipotesi dell'art. 120 del D.Lgs. 36/2023", ["Caso", "Norma", "Esito", "Perché"], righe)],
                             [Fonte("art. 120 del D.Lgs. 36/2023")], ("Spiega il caso proposto e come i fatti riferiti ne soddisfano i presupposti, uno per uno; poi le alternative. " if scelto else
                             "Esponi le ipotesi non escluse con i loro presupposti, senza sceglierne una: la scelta è del RUP. ") + "Non dire che un presupposto è dimostrato se nei dati è da chiarire.",
                             testo=_testo_caso(scelto, aperti), da_verificare=dafare))  # fmt: skip

    # 3. limiti
    x.sezioni.append(_limiti(calcolo, scelto, gia, d))
    # 4 e 5
    x.sezioni += [await _copertura(ctx, d, importo, mancanti), _tempi(d, giorni, mancanti)]
    # 6. obiezioni
    obiezioni = _obiezioni(f, calcolo, scelto, giorni, prima is not None)
    x.sezioni.append(Sezione("obiezioni", "Obiezioni prevedibili e risposte", {"obiezioni": [{"obiezione": o, "elementi per la risposta": e} for o, e in obiezioni], "causa riferita dal RUP": risposte["causa"]},
                             istruzioni="Per ogni obiezione scrivi un capoverso con l'obiezione e la risposta, usando solo gli elementi indicati. Se la risposta richiede un documento che manca, dillo.",
                             testo="\n".join(f"- {o} {e}" for o, e in obiezioni), fonti=[Fonte("art. 120 del D.Lgs. 36/2023")]))  # fmt: skip
    # 7. adempimenti
    passi = L.adempimenti(scelto, calcolo, iniziale or L.ZERO, d.natura, risposte.get("approvata_il"), bool(f.errore_progetto))
    x.sezioni.append(Sezione("adempimenti", "Adempimenti successivi", {}, [Tabella("Che cosa fare dopo l'approvazione", ["Che cosa", "Chi", "Quando", "Norma"], [[p["che_cosa"], p["chi"], p["termine"], p["norma"]] for p in passi])],
                             [Fonte("D.Lgs. 36/2023, allegato II.14, art. 5")], testo="La tabella elenca gli adempimenti che seguono la modifica." + ("" if scelto else " Il caso non è ancora scelto: sono indicati quelli delle ipotesi aperte.")))  # fmt: skip
    if scelto in (L.PREVISTE, L.MINORI, L.NON_SOSTANZIALI):
        x.fase = "41"
    x.mancanti = mancanti
    return x


def _esito(c: dict[str, Any], calcolo: L.Calcolo | None) -> str:
    if c["esito"] == L.ESCLUSO or calcolo is None:
        return c["esito"]
    return "fuori dai limiti di importo" if calcolo.ammesso(c["codice"]) is False else c["esito"]


def _testo_caso(scelto: str | None, aperti: list[dict[str, Any]]) -> str:
    if scelto:
        c = L.CASI[scelto]
        return f"Il RUP propone il caso «{c.nome}» ({c.norma}). Presupposti da dimostrare:\n" + "\n".join(f"- {p}" for p in c.presupposti)
    if not aperti:
        return "Le risposte escludono tutte le ipotesi dell'art. 120 del D.Lgs. 36/2023: la modifica richiede una nuova procedura o fatti diversi da quelli indicati."
    return "La causa può rientrare in più casi. Sceglie il RUP:\n" + "\n".join(f"- {c['nome']} ({c['norma']})" for c in aperti)


def _limiti(k: L.Calcolo | None, scelto: str | None, gia: Decimal, d: C.DatiContratto) -> Sezione:
    if k is None:
        return Sezione("limiti", "Limiti e margine residuo", testo="Da verificare: senza l'importo iniziale del contratto i limiti non si calcolano.")
    righe = [[x.nome, x.norma, x.massimo, x.usato, x.residuo, x.richiesto, x.dopo, "sì" if x.rispettato else "NO"] for x in k.limiti]
    suoi = k.del_caso(scelto) if scelto else []
    if suoi:
        testo = ("La modifica rispetta i limiti di importo del caso proposto." if k.ammesso(scelto) else "La modifica supera i limiti di importo del caso proposto: con questo importo non si può fare senza una nuova procedura.")
    elif scelto:
        testo = "Per il caso proposto la norma non fissa un limite di importo."
    else:
        testo = "Il caso non è ancora scelto: la tabella mostra il margine per ogni limite."
    note = list(dict.fromkeys(f"{x.nome.split(':')[0]}: {x.nota[0].lower() + x.nota[1:]}" for x in k.limiti if x.nota))
    testo += f"\nImporto iniziale {C.euro(k.importi.iniziale)}; varianti e modifiche già registrate {C.euro(gia)}; modifica in esame {C.euro(k.importi.modifica)}; importo dopo la modifica {C.euro(k.nuovo_importo)}."
    testo += "\n" + "\n".join(f"- {n}." for n in note)
    return Sezione("limiti", "Limiti e margine residuo", {}, [Tabella("Limiti di importo", ["Limite", "Norma", "Massimo €", "Già usato €", "Margine €", "Questa modifica €", "Margine dopo €", "Rispettato"], righe)],
                   [d.fonte(), Fonte("Riepilogo economico", C.ECONOMICO[0], d.id), Fonte("art. 120 del D.Lgs. 36/2023")], testo=testo)  # fmt: skip


async def _copertura(ctx: Contesto, d: C.DatiContratto, importo: Decimal, mancanti: list[str]) -> Sezione:
    """Somme del quadro economico che possono coprire l'aumento: imprevisti ed economie, IVA esclusa."""
    from common.contabilita import quadro as Q

    titolo, fonti = "Copertura nel quadro economico", [Fonte("Quadro economico", C.QUADRO[0], d.id)]
    if not await C.puo(ctx, *C.QUADRO):
        mancanti.append("Quadro economico: non visibile con i tuoi permessi")
        return Sezione("copertura", titolo, testo="Da verificare: la copertura della spesa. Il quadro economico non è visibile con i permessi di chi ha preparato l'istruttoria.")
    s = await C.situazione(ctx, d)
    if s is None or s.vigente is None:
        mancanti.append("Il contratto non ha un quadro economico in AURA: la copertura è da dimostrare")
        return Sezione("copertura", titolo, testo="Da verificare: la copertura della spesa. In AURA non c'è un quadro economico del contratto.", fonti=fonti)
    v = s.vigente
    utili = [x for x in v["voci"] if x["importo"] is not None and not x["contrattuale"] and ("imprevist" in x["descrizione"].lower() or "economi" in x["descrizione"].lower() or x["codice"].upper() == Q.ECONOMIE)]
    disponibile = sum((x["importo"] for x in utili), L.ZERO)
    iva = d["iva_percentuale"]
    dati = {"quadro vigente": f"{v['nome']}, versione {v['versione']}", "imprevisti ed economie disponibili (IVA esclusa)": disponibile, "aumento richiesto (IVA esclusa)": max(importo, L.ZERO),
            "margine dopo la modifica (IVA esclusa)": disponibile - max(importo, L.ZERO)}  # fmt: skip
    if iva is not None and importo > 0:
        dati["aumento con IVA"] = L.cent(importo * (100 + iva) / 100)
    if importo <= 0:
        testo, verificare = "La modifica non aumenta la spesa: non serve altra copertura.", []
    elif disponibile >= importo:
        testo = f"L'aumento di {C.euro(importo)} sta negli imprevisti e nelle economie del quadro vigente, che sono {C.euro(disponibile)}. Dopo la modifica restano {C.euro(disponibile - importo)}."
        verificare = ["che imprevisti ed economie non siano già impegnati per altre spese"]
    else:
        testo = f"L'aumento di {C.euro(importo)} supera imprevisti ed economie del quadro vigente ({C.euro(disponibile)}): mancano {C.euro(importo - disponibile)}."
        verificare = ["la fonte che copre la parte mancante"]
    tabella = [Tabella("Voci che possono coprire l'aumento", ["Voce", "Descrizione", "Importo € (IVA esclusa)"], [[x["codice"], x["descrizione"], x["importo"]] for x in utili])] if utili else []
    return Sezione("copertura", titolo, dati, tabella, fonti, testo=testo + " Gli eventuali costi di progettazione della modifica devono stare nel quadro economico.", da_verificare=verificare)


def _tempi(d: C.DatiContratto, giorni: int, mancanti: list[str]) -> Sezione:
    fine = d.fine_aggiornata()
    if not giorni:
        return Sezione("tempi", "Effetti sui tempi", testo="Il RUP non chiede giorni in più: la fine del contratto non cambia.", fonti=[d.fonte()])
    if fine is None:
        mancanti.append("Nel contratto manca la data di fine")
        return Sezione("tempi", "Effetti sui tempi", testo=f"Sono richiesti {giorni} giorni in più. Da verificare: la nuova data di fine, perché nel contratto manca quella attuale.", fonti=[d.fonte()])
    return Sezione("tempi", "Effetti sui tempi", {"fine attuale": fine, "giorni in più": giorni, "nuova fine": fine + timedelta(days=giorni)}, fonti=[d.fonte()],
                   testo=f"La fine del contratto, con proroghe e sospensioni registrate, è il {fine:%d/%m/%Y}. Con {giorni} giorni in più diventa il {fine + timedelta(days=giorni):%d/%m/%Y}.")  # fmt: skip


def _obiezioni(f: L.Fatti, k: L.Calcolo | None, scelto: str | None, giorni: int, nota_prima: bool) -> list[tuple[str, str]]:
    out = []
    if scelto in (None, L.IMPREVISTE):
        risposta = ("Il RUP indica che la causa non era prevedibile: portare la relazione del direttore con le indagini fatte per il progetto." if f.prevedibile is False
                    else "Il RUP non ha escluso che lo fosse: servono le indagini fatte per il progetto e la relazione del direttore.")  # fmt: skip
        out.append(("La causa era prevedibile con la normale diligenza?", risposta + (" Le date registrate dicono che la causa era nota prima: va spiegato." if nota_prima else "")))
    if f.errore_progetto:
        out.append(("È un errore di progetto e non un imprevisto?", "Il RUP lo conferma: il caso delle circostanze imprevedibili non si usa, si apre la verifica con progettista e appaltatore."))
    if scelto in (None, L.SUPPLEMENTARI):
        out.append(("Perché non fare una nuova gara per le prestazioni in più?", "Servono i motivi tecnici o economici che rendono impraticabile cambiare contraente e il confronto dei costi."
                    + ("" if f.contraente_sostituibile is not True else " Il RUP ha indicato che si possono affidare ad altri: il caso non regge.")))  # fmt: skip
    if scelto in (None, L.MINORI) and k:
        usato = k.del_caso(L.MINORI)[0]
        out.append(("Le modifiche sono state divise per restare sotto i limiti?", f"Le modifiche registrate valgono {C.euro(k.importi.precedenti)}; con questa il margine di minore importo diventa {C.euro(usato.dopo)}. Mostrare che le cause sono distinte."))
    if scelto in (None, L.NON_SOSTANZIALI):
        out.append(("La modifica avrebbe attirato altri concorrenti o cambiato l'esito della gara?", "Confrontare requisiti, importo e oggetto prima e dopo la modifica."))
    if scelto == L.QUINTO:
        out.append(("L'appaltatore può rifiutare?", "No, se i documenti di gara prevedono la facoltà e la variazione resta entro il quinto: firma l'atto di sottomissione, anche con motivato dissenso."))
    if giorni:
        out.append(("I giorni in più servono davvero alla modifica o coprono un ritardo?", f"Sono chiesti {giorni} giorni: serve il programma dei lavori aggiornato con le sole attività aggiunte."))
    out.append(("I prezzi sono congrui?", "I prezzi sono quelli del contratto; i nuovi vengono dal prezzario o da un'analisi, in contraddittorio con l'esecutore."))
    return out


TIPO = Tipo("variante", "Istruttoria per modifica o variante", "Casi dell'art. 120, limiti e margini, copertura, tempi, obiezioni e adempimenti", "contratto", domande, raccogli, (C.SCHEDA,))
