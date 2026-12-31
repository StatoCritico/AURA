"""DIP guidato (31/12/2026): documento di indirizzo alla progettazione, D.Lgs. 36/2023, allegato I.7, art. 3.

Una sezione per ogni lettera del comma 1 (dalla a alla v, nel testo vigente dopo il D.Lgs. 209/2024). Tipi d'intervento, norme e tempi
proposti in progetto.yaml. Il quadro economico è quello di AURA (common/contabilita/quadro.py): quello scritto in Procedimento, se c'è un
contratto, altrimenti calcolato dalle risposte. Le scelte progettuali che mancano restano «Da verificare».
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from common.affitti.calcoli import piu_mesi
from common.contabilita import quadro as Q
from common.contabilita.numeri import ZERO, cent
from common.redazione import progetto as P
from common.redazione import schede_sede as SC
from common.redazione.base import Contesto, Domanda, Fonte, Raccolta, Sezione, Tipo
from common.redazione.dati_sede import NON_VISIBILE, DatiSede, leggi
from common.redazione.docfap import inquadramento, stato_di_fatto
from common.redazione.progetto import ALL_I7, CODICE, Risposte, eur, gma, num
from common.relazioni import Tabella

COPERTURA = P.Copertura(f"{ALL_I7}, art. 3, comma 1", {
    "a": ("stato dei luoghi e dati catastali", ("stato_fatto", "inquadramento")),
    "b": ("obiettivi, funzioni, fabbisogni, prestazioni", ("obiettivi",)),
    "c": ("requisiti tecnici", ("requisiti",)),
    "d": ("livelli di progettazione e tempi", ("livelli",)),
    "e": ("elaborati da redigere", ("elaborati",)),
    "f": ("raccomandazioni per la progettazione", ("raccomandazioni",)),
    "g": ("limiti economici e coperture", ("quadro",)),
    "h": ("sistema di realizzazione", ("realizzazione",)),
    "i": ("procedura di scelta del contraente", ("procedura",)),
    "l": ("criterio di aggiudicazione", ("criterio",)),
    "m": ("tipologia di contratto, a corpo o a misura", ("contratto",)),
    "n": ("criteri ambientali minimi", ("cam",)),
    "o": ("lotti funzionali e prestazionali", ("lotti",)),
    "p": ("monitoraggio ambientale, geotecnico e strutturale", ("monitoraggio",)),
    "q": ("materiali, efficienza energetica e sicurezza degli impianti", ("materiali",)),
    "r": ("tempi delle fasi", ("tempi",)),
    "s": ("importo da porre a base di gara per la progettazione", ("incarico",)),
    "t": ("uso delle economie da ribasso", ("economie",)),
    "u": ("sicurezza quando non c'è il piano di sicurezza e coordinamento", ("sicurezza",)),
    "v": ("forniture: approvvigionamento e diritti dei lavoratori", ("forniture",)),
})  # fmt: skip

REALIZZAZIONE = (("appalto", "Appalto dei lavori sul progetto esecutivo"), ("integrato", "Appalto integrato sul PFTE"), ("accordo", "Contratto applicativo di un accordo quadro"),
                 ("ppp", "Partenariato pubblico-privato"), ("diretta", "Amministrazione diretta"))  # fmt: skip
CRITERI = (("oepv", "Offerta economicamente più vantaggiosa"), ("prezzo", "Minor prezzo"))
CORPO_MISURA = (("misura", "A misura"), ("corpo", "A corpo"), ("misto", "Parte a corpo e parte a misura"))
FASI = (("affidamento", "Affidamento della progettazione"), ("pfte", "Progetto di fattibilità tecnica ed economica"), ("verifica_pfte", "Verifica e approvazione del PFTE"),
        ("esecutivo", "Progetto esecutivo"), ("verifica_esecutivo", "Verifica e validazione del progetto esecutivo"), ("gara", "Affidamento dei lavori"),
        ("lavori", "Lavori"), ("collaudo", "Collaudo o certificato di regolare esecuzione"))  # fmt: skip
# D.Lgs. 36/2023, allegato I.7, art. 6, comma 7, e art. 22, comma 4: i principali
ELABORATI_PFTE = ("Relazione generale e relazione tecnica con rilievi e indagini", "Verifica preventiva dell'interesse archeologico, se dovuta", "Relazione di sostenibilità",
                  "Rilievi e stato di consistenza dell'esistente", "Elaborati grafici", "Computo estimativo e quadro economico", "Cronoprogramma",
                  "Piano di sicurezza e coordinamento con la stima dei costi", "Piano preliminare di manutenzione", "Piani di monitoraggio, se richiesti")  # fmt: skip
ELABORATI_ESECUTIVO = ("Relazione generale e relazioni specialistiche", "Elaborati grafici, anche di strutture e impianti", "Calcoli delle strutture e degli impianti", "Piano di manutenzione",
                       "Aggiornamento del piano di sicurezza e coordinamento", "Quadro di incidenza della manodopera", "Cronoprogramma", "Elenco dei prezzi e analisi",
                       "Computo metrico estimativo e quadro economico", "Schema di contratto e capitolato speciale")  # fmt: skip


def elenco_domande(soggetto: Mapping[str, Any]) -> list[Domanda]:
    codice, tempi = P.tipo_da(soggetto), P.configurazione()["tempi"]
    out = [
        P.domanda_tipo(),
        Domanda("titolo", "Oggetto dell'intervento, in una riga?", obbligatoria=True),
        Domanda("obiettivi", "Obiettivi, funzioni e fabbisogni da soddisfare?", "testo_lungo", obbligatoria=True),
        Domanda("docfap", "C'è già un DOCFAP? Indicare data e soluzione scelta"),
        Domanda("manutenzione", "È manutenzione ordinaria o straordinaria?", "si_no"),
        Domanda("vincolato", "L'edificio è un bene culturale (art. 10 del D.Lgs. 42/2004)?", "si_no"),
        Domanda("importo_lavori", "Importo previsto dei lavori, IVA e sicurezza escluse (€)?", "numero"),
    ]  # fmt: skip
    if codice is None:
        return out
    return [
        *out, *P.domande_tipo(codice),
        Domanda("requisiti", "Requisiti tecnici e prestazioni particolari richiesti?", "testo_lungo"),
        Domanda("urbanistica", "Classificazione urbanistica dell'area e compatibilità dell'intervento?", "testo_lungo"),
        Domanda("archeologia", "Potenziale o rischio archeologico secondo la carta, se esiste?"),
        Domanda("vincoli", "Altri vincoli: paesaggio, beni culturali, acque, fasce di rispetto, sottoservizi?", "testo_lungo"),
        Domanda("raccomandazioni", "Raccomandazioni per i progettisti?", "testo_lungo"),
        Domanda("limite_spesa", "Limite di spesa complessivo, IVA compresa (€)?", "numero"),
        Domanda("copertura", "Copertura finanziaria: fonte e importo?"),
        Domanda("sicurezza", "Costi della sicurezza (% dei lavori)?", "numero", ipotesi=P.ipotesi("sicurezza")),
        Domanda("tecniche", "Spese tecniche (% dei lavori)?", "numero", ipotesi=P.ipotesi("tecniche")),
        Domanda("imprevisti", "Imprevisti (% dei lavori)?", "numero", ipotesi=P.ipotesi("imprevisti"), aiuto="Fra 5 e 10 per cento"),
        Domanda("iva_lavori", "IVA sui lavori (%)?", "numero", ipotesi=P.ipotesi("iva_lavori")),
        Domanda("iva_servizi", "IVA sui servizi (%)?", "numero", ipotesi=P.ipotesi("iva_servizi")),
        Domanda("importo_incarico", "Importo stimato dell'incarico di progettazione, IVA esclusa (€)?", "numero",
                aiuto="Calcolato con il D.Lgs. 36/2023, allegato I.13. Vuoto se si progetta all'interno"),
        Domanda("interna", "La progettazione è interna all'ente?", "si_no"),
        Domanda("realizzazione", "Come si realizza l'intervento?", "scelta", REALIZZAZIONE, ipotesi="appalto"),
        Domanda("criterio", "Criterio di aggiudicazione dei lavori?", "scelta", CRITERI),
        Domanda("corpo_misura", "Contratto a corpo o a misura?", "scelta", CORPO_MISURA, ipotesi="misura"),
        Domanda("lotti", "Suddivisione in lotti, o perché non si suddivide?", "testo_lungo"),
        Domanda("bim_scelta", "Usare la gestione informativa digitale (BIM) anche se non è dovuta?", "si_no"),
        Domanda("economie", "Le economie da ribasso si potranno usare per varianti motivate?", "si_no"),
        Domanda("piu_imprese", "In cantiere ci saranno più imprese, anche non contemporanee?", "si_no", ipotesi="si"),
        Domanda("inizio", "Quando si avvia l'affidamento della progettazione?", "data"),
        *(Domanda(f"m_{k}", f"{nome}: quanti mesi?", "numero", ipotesi=str(tempi[k]) if k in tempi else None,
                  aiuto="0 se il PFTE si omette: solo per la manutenzione" if k == "pfte" else "") for k, nome in FASI),
        Domanda("documenti", "Quali documenti ci sono già, fuori da AURA? Uno per riga", "testo_lungo"),
    ]  # fmt: skip


async def domande(c: Contesto, soggetto: dict[str, Any]) -> list[Domanda]:
    return elenco_domande(soggetto)


# --------------------------------------------------------------------------- quadro economico


def quadro_da_risposte(r: Risposte) -> list[dict[str, Any]] | None:
    """Le voci del quadro (allegato I.7, art. 5) con gli importi che si ricavano dalle risposte; None senza l'importo dei lavori."""
    lavori = r("importo_lavori")
    if lavori is None:
        return None
    voci = Q.voci_predefinite(Q.LAVORI)
    per_codice = {v["codice"]: v for v in voci}
    per_codice["A1"]["descrizione"] = Q.DA_AFFIDARE[Q.LAVORI]
    sicurezza = lavori * (r("sicurezza") or ZERO) / 100
    for codice, importo, iva, fonte in (
        ("A1", lavori, "iva_lavori", "Importo indicato da chi compila"),
        ("A2", sicurezza, "iva_lavori", "Percentuale dei lavori"),
        ("B5", (lavori + sicurezza) * (r("imprevisti") or ZERO) / 100, "iva_lavori", "Percentuale di lavori e sicurezza"),
        ("B8", lavori * (r("tecniche") or ZERO) / 100, "iva_servizi", "Percentuale dei lavori"),
    ):
        per_codice[codice].update(importo=cent(importo), aliquota_iva=r(iva), fonte=fonte)
    return voci


async def _quadro_aura(c: Contesto, contratto_id: Any) -> tuple[dict[str, Any] | None, str | None]:
    """(quadro economico vigente del contratto, avviso)."""
    from common.contabilita.quadro_dati import quadri_di

    if not contratto_id:
        return None, None
    if not await c.permesso("procedimento.quadro"):
        return None, f"Quadro economico del contratto: {NON_VISIBILE}"
    versioni = (await quadri_di(c.sessione, c.ente_id, [int(contratto_id)])).get(int(contratto_id)) or []
    return next((q for q in reversed(versioni) if q["vigente"]), versioni[-1] if versioni else None), None


def sezione_quadro(r: Risposte, quadro: dict[str, Any] | None, giorno: date | None = None) -> tuple[Sezione, dict[str, Any] | None]:
    voci = quadro["voci"] if quadro else quadro_da_risposte(r)
    limite, dv = r("limite_spesa"), r.senza_risposta("copertura")
    if voci is None:
        return Sezione("quadro", "g) Limiti economici, quadro economico e coperture", testo="Da verificare: senza l'importo dei lavori il quadro economico non si calcola. "
                       f"Limite di spesa: {eur(limite)}. Copertura: {r('copertura') or 'da verificare'}.", da_verificare=r.senza_risposta("importo_lavori", "limite_spesa") + dv), None  # fmt: skip
    tot = Q.totali(voci)
    righe = [[v["codice"], v["descrizione"], v["importo"], "" if v["aliquota_iva"] is None else f"{num(v['aliquota_iva'])}%", Q.iva_voce(v)] for v in voci if v["importo"] is not None]
    righe += [["", "Totale senza IVA", tot["imponibile"], "", tot["iva"]], ["", "Totale complessivo", tot["totale"], "", ""]]
    testo = f"Il costo complessivo previsto è di {eur(tot['totale'])}, IVA compresa" + (f" (quadro economico «{quadro['nome']}», versione {quadro['versione']})." if quadro else ", calcolato dalle risposte.")
    testo += f" Copertura finanziaria: {r('copertura') or 'da verificare'}."
    if limite is not None:
        testo += f" Il limite di spesa è di {eur(limite)}: {'il quadro lo rispetta' if tot['totale'] <= limite else 'il quadro lo supera di ' + eur(tot['totale'] - limite)}."
        if tot["totale"] > limite:
            dv.append(f"Da verificare: il quadro economico supera il limite di spesa di {eur(tot['totale'] - limite)}.")
    if tot["senza_importo"]:
        dv.append(f"Da verificare: {tot['senza_importo']} voci del quadro senza importo (per esempio indagini, allacciamenti, collaudi, accantonamenti).")
    if tot["senza_aliquota"]:
        dv.append(f"Da verificare: {tot['senza_aliquota']} voci del quadro senza aliquota IVA.")
    dv += controlla_quadro(voci, giorno)
    if not quadro:
        dv += r.da_confermare("sicurezza", "tecniche", "imprevisti", "iva_lavori", "iva_servizi")
        if r("importo_incarico") is not None and (tecniche := next(v["importo"] for v in voci if v["codice"] == "B8")) < r("importo_incarico"):
            dv.append(f"Da verificare: le spese tecniche del quadro ({eur(tecniche)}) sono più basse dell'incarico di progettazione ({eur(r('importo_incarico'))}).")
    return Sezione("quadro", "g) Limiti economici, quadro economico e coperture", tabelle=[Tabella(f"Quadro economico ({ALL_I7}, art. 5)", ["Voce", "Descrizione", "Importo €", "IVA", "Importo IVA €"], righe)],
                   fonti=[Fonte(f"Quadro economico «{quadro['nome']}»", "procedimento.quadro", quadro["id"])] if quadro else [], testo=testo, da_verificare=dv), tot  # fmt: skip


def controlla_quadro(voci: list[dict[str, Any]], giorno: date | None = None) -> list[str]:
    """Imprevisti e lavori in amministrazione diretta, ciascuno fra il 5 e il 10% dei lavori con la sicurezza."""
    n = P.norma("imprevisti", giorno)
    basso, alto = n.valore
    importi = {v["codice"]: v["importo"] for v in voci}
    base = sum((importi.get(x) or ZERO for x in ("A1", "A2")), ZERO)
    out = []
    for codice, nome in (("B5", "imprevisti"), ("B1", "lavori in amministrazione diretta")):
        if base and importi.get(codice) and not basso <= (quota := importi[codice] * 100 / base) <= alto:
            out.append(f"Da verificare: {nome} pari al {num(quota)}% dei lavori, fuori dai limiti fra {num(basso)}% e {num(alto)}% ({n.riferimento}).")
    return out


# --------------------------------------------------------------------------- sezioni


def programma(r: Risposte, senza_pfte: bool) -> tuple[list[list[Any]], Decimal, list[str]]:
    """(righe fase, mesi, dal, al; mesi in tutto; fasi senza durata). Senza data d'inizio le date restano vuote."""
    righe, totale, mancano, quando = [], ZERO, [], r("inizio")  # ogni fine si conta dall'inizio: mese per mese si perderebbero giorni
    for k, nome in FASI:
        if senza_pfte and k in ("pfte", "verifica_pfte"):
            continue
        mesi = r(f"m_{k}")
        if mesi is None:
            mancano.append(nome)
            righe.append([nome, "Da verificare", None, None])
            quando = None  # dopo una durata ignota le date non si calcolano
            continue
        totale += mesi
        fine = piu_mesi(r("inizio"), int(totale)) if quando else None
        righe.append([nome, num(mesi), quando, fine])
        quando = fine
    return righe, totale, mancano


def _semplice(id_: str, titolo: str, testo: str | None, manca: str, **altro: Any) -> Sezione:
    """Una sezione che riporta la risposta; senza, dice che cosa serve."""
    return Sezione(id_, titolo, testo=testo or "Da verificare: non indicato.", da_verificare=altro.pop("da_verificare", []) + ([] if testo else [f"Da verificare: {manca}"]), **altro)


async def raccogli(c: Contesto, soggetto: dict[str, Any], risposte: dict[str, Any]) -> Raccolta:
    codice = risposte.get("tipo_intervento") if risposte.get("tipo_intervento") in P.tipi() else "altro"
    risposte = {**risposte, "tipo_intervento": codice}
    r = Risposte(elenco_domande({**soggetto, "risposte": risposte}), risposte)
    sede_id = P.scelta_sede(soggetto)
    d = await leggi(c, sede_id) if sede_id else None
    quadro, avviso = await _quadro_aura(c, soggetto.get("contratto_id"))
    out = componi(r, d, quadro, codice)
    out.sede_id, out.contratto_id, out.fase = sede_id, soggetto.get("contratto_id"), "32"
    out.mancanti = [*out.mancanti, *([avviso] if avviso else []), *(d.mancanti_permessi() if d else []), *verifica(out)]
    return out


def componi(r: Risposte, d: DatiSede | None, quadro: dict[str, Any] | None, codice: str, giorno: date | None = None) -> Raccolta:
    t = P.tipi()[codice]
    titolo, lavori, manutenzione = r("titolo") or t["nome"], r("importo_lavori"), r("manutenzione")
    sez_quadro, _ = sezione_quadro(r, quadro, giorno)
    if quadro:  # le soglie guardano i lavori del quadro vigente, che vince sulla risposta
        importi = {v["codice"]: v["importo"] for v in quadro["voci"]}
        lavori = importi.get("A1") if importi.get("A1") is not None else lavori
        appalto = None if lavori is None else sum((importi.get(x) or ZERO for x in ("A1", "A2", "A3")), ZERO)
    else:
        appalto = None if lavori is None else lavori * (1 + (r("sicurezza") or ZERO) / 100)
    bim, perche_bim = P.bim_dovuto(appalto, manutenzione=manutenzione, vincolato=r("vincolato"), giorno=giorno)
    usa_bim = bool(bim) or bool(r("bim_scelta"))
    specifiche = {q.testo: r.etichetta(q.codice) for q in P.domande_tipo(codice)}
    stato = stato_di_fatto(d, "a) Stato dei luoghi", specifiche)
    stato.da_verificare += r.senza_risposta(*(q.codice for q in P.domande_tipo(codice)))
    requisiti = [[x, "da precisare"] for x in t["requisiti"]]
    sistema, criterio, interna = r("realizzazione") or "appalto", r("criterio"), r("interna")
    livelli = f"La progettazione si articola in progetto di fattibilità tecnica ed economica (PFTE) e progetto esecutivo (art. 41, comma 1, {CODICE})."
    if manutenzione:
        livelli += (f" Per la manutenzione si può omettere il primo livello, se il progetto esecutivo ne contiene tutti gli elementi (art. 41, comma 5, {CODICE}); se non si rinnovano "
                    f"parti strutturali o impianti si può affidare sulla base del PFTE (art. 41, comma 5-bis, {CODICE}).")  # fmt: skip
    testo_bim = f"Metodi e strumenti di gestione informativa digitale (BIM): {perche_bim[0].lower()}{perche_bim[1:]}"
    if usa_bim:
        testo_bim += f" Il DIP comprende il capitolato informativo (art. 41, comma 3, {CODICE}; {ALL_I7}, art. 3, comma 2): è un allegato da redigere."
    # il PFTE si omette rispondendo 0 ai suoi mesi, e solo per la manutenzione
    senza_pfte = bool(manutenzione) and r("m_pfte") == ZERO
    righe_tempi, mesi, ignote = programma(r, senza_pfte)
    fine = righe_tempi[-1][3]
    testo_tempi = f"Durata prevista: {num(mesi)} mesi" + (f", dal {gma(r('inizio'))} al {gma(fine)}." if fine else ".") + (f" Da verificare: durata di {', '.join(ignote).lower()}." if ignote else "")
    cam = P.norma("cam_edilizia", giorno)
    dv_criterio = r.senza_risposta("criterio")
    if sistema == "integrato" and criterio == "prezzo":
        dv_criterio.append(f"Da verificare: l'appalto integrato si aggiudica solo con l'offerta economicamente più vantaggiosa (art. 108, comma 2, {CODICE}).")
    if sistema == "integrato" and manutenzione:
        dv_criterio.append(f"Da verificare: l'appalto integrato non si usa per la manutenzione ordinaria (art. 44, comma 1, {CODICE}).")
    contratto = f"Contratto {(r.etichetta('corpo_misura') or 'a misura').lower()}."
    dv_contratto = r.da_confermare("corpo_misura")
    if r("corpo_misura") in ("corpo", "misto"):
        dv_contratto.append(f"Da verificare: per le parti a corpo serve una motivazione espressa ({ALL_I7}, art. 5, comma 1).")
    if sistema == "ppp":
        fp = P.norma("finanza_progetto", giorno)
        procedura = f"Partenariato pubblico-privato: serve prima la valutazione preliminare (art. 175, comma 2, {CODICE}). {fp.valore} ({fp.riferimento})."
    elif sistema == "accordo":
        procedura = "Contratto applicativo di un accordo quadro già aggiudicato: verificare capienza, oggetto e scadenza dell'accordo."
    elif sistema == "diretta":
        procedura = "Lavori in amministrazione diretta: non c'è una procedura di scelta del contraente."
    else:
        procedura = P.procedura_lavori(appalto, giorno)
    psc = r("piu_imprese")
    if psc is False:
        sicurezza = (f"Con una sola impresa il piano di sicurezza e coordinamento non è previsto (art. 90, comma 3, del D.Lgs. 81/2008). Serve l'elaborato progettuale della sicurezza ({ALL_I7}, art. 3, comma 1): "
                     "contesto e interferenze, rischi dell'area di cantiere, stima dei costi della sicurezza per tutta la durata dei lavori.")  # fmt: skip
    else:
        sicurezza = ("Con più imprese esecutrici, anche non contemporanee, si nominano i coordinatori e si redige il piano di sicurezza e coordinamento (artt. 90, 91 e 100 del D.Lgs. 81/2008).")
    incarico = r("importo_incarico")
    if interna:
        testo_incarico = "Progettazione interna all'ente: il DIP si allega alla lettera d'incarico."
    elif incarico is not None:
        testo_incarico = f"Importo stimato dell'incarico: {eur(incarico)}, IVA esclusa, da calcolare secondo il D.Lgs. 36/2023, allegato I.13. {P.procedura_progettazione(incarico, giorno)}"
    else:
        testo_incarico = "Da verificare: importo dell'incarico di progettazione, da calcolare secondo il D.Lgs. 36/2023, allegato I.13. AURA non lo calcola."
    economie = r("economie")
    righe, senza_documenti = P.documenti(P.configurazione()["documenti_comuni"] + t["documenti"], d, r("documenti"))
    modelli = SC.bim(d) if d else None
    dove = f" presso la sede {d.nome}" if d else ""
    sezioni = [
        Sezione("premessa", "Premessa", testo=f"Il documento indirizza la progettazione dell'intervento «{titolo}»{dove}. È redatto secondo l'art. 3 dell'allegato I.7 al D.Lgs. 36/2023, prima "
                f"dell'affidamento del PFTE. {P.docfap_dovuto(lavori, giorno)} " + (f"DOCFAP di riferimento: {r('docfap')}." if r("docfap") else "Da verificare: esistenza di un DOCFAP e soluzione scelta."),
                fonti=[d.fonte()] if d else [], da_verificare=r.senza_risposta("docfap")),
        stato,
        inquadramento(r, d, "a) Dati catastali, urbanistica e vincoli"),
        Sezione("obiettivi", "b) Obiettivi, funzioni e fabbisogni", {"intervento": titolo, "tipo": t["nome"], "indicazioni": r("obiettivi")},
                [Tabella("Obiettivi e livelli di prestazione proposti", ["Obiettivo", "Indicatore", "Valore atteso"], [[a, b, "da definire"] for a, b in t["obiettivi"]])],
                istruzioni="Riordina obiettivi, funzioni e fabbisogni indicati, senza aggiungerne. Uno o due paragrafi.",
                testo=r("obiettivi") or "Da verificare: obiettivi non indicati.", da_verificare=["Da verificare: valori attesi degli indicatori, a cura del RUP."]),
        Sezione("requisiti", "c) Requisiti tecnici e norme", tabelle=[Tabella("Requisiti", ["Requisito", "Prestazione richiesta"], requisiti),
                Tabella("Norme da confermare con il progettista", ["Norma"], [[x] for x in P.configurazione()["norme_comuni"] + t["norme"]])],
                testo=(r("requisiti") or "Da verificare: requisiti particolari non indicati.") + "\nRequisiti e norme proposti per il tipo d'intervento sono nelle tabelle.",
                da_verificare=r.senza_risposta("requisiti")),
        Sezione("livelli", "d) Livelli di progettazione", tabelle=modelli.tabelle if modelli and usa_bim else [], testo=f"{livelli}\n{testo_bim}",
                da_verificare=(["Da verificare: capitolato informativo da allegare."] if usa_bim else []) + (r.senza_risposta("manutenzione", "vincolato"))),
        Sezione("elaborati", "e) Elaborati da redigere", tabelle=[Tabella("Elaborati principali", ["Livello", "Elaborati"], ([] if senza_pfte else [["PFTE", "; ".join(ELABORATI_PFTE)]])
                + [["Progetto esecutivo", "; ".join(ELABORATI_ESECUTIVO)]])], testo=f"Il RUP riduce o integra l'elenco secondo tipo e dimensione dell'intervento (art. 41, comma 5, {CODICE})."),
        _semplice("raccomandazioni", "f) Raccomandazioni per la progettazione", r("raccomandazioni"), "raccomandazioni per i progettisti (continuità delle attività, accessi, standard dell'ente)."),
        sez_quadro,
        Sezione("realizzazione", "h) Sistema di realizzazione", testo=f"{r.etichetta('realizzazione') or REALIZZAZIONE[0][1]}.", da_verificare=r.da_confermare("realizzazione")),
        Sezione("procedura", "i) Procedura di scelta del contraente", testo=procedura, da_verificare=r.senza_risposta("importo_lavori") if lavori is None else []),
        Sezione("criterio", "l) Criterio di aggiudicazione", testo=f"Criterio per i lavori: {(r.etichetta('criterio') or 'da verificare').lower()} (art. 108 {CODICE}).", da_verificare=dv_criterio),
        Sezione("contratto", "m) Tipologia di contratto", testo=contratto, da_verificare=dv_contratto),
        Sezione("cam", "n) Criteri ambientali minimi", testo=f"Il progetto applica, per quanto materialmente possibile, le specifiche tecniche e le clausole contrattuali dei {cam.valore}; {cam.riferimento}. "
                "Altri criteri si aggiungono se l'intervento comprende forniture o servizi con criteri propri."),
        _semplice("lotti", "o) Lotti funzionali o prestazionali", r("lotti"), f"suddivisione in lotti o motivo della mancata suddivisione (art. 58 {CODICE})."),
        Sezione("monitoraggio", "p) Monitoraggio delle opere", testo=t["monitoraggio"]),
        Sezione("materiali", "q) Materiali, efficienza energetica e impianti", testo="I materiali e i componenti garantiscono resistenza, durabilità, robustezza e facilità di manutenzione; gli impianti efficienza "
                "energetica, sicurezza e funzionalità. Le specifiche di dettaglio le definisce il progetto sulla base dei requisiti della lettera c.",
                da_verificare=["Da verificare: standard dell'ente per materiali e impianti."]),
        Sezione("tempi", "r) Tempi delle fasi", tabelle=[Tabella("Programma di massima", ["Fase", "Mesi", "Dal", "Al"], righe_tempi)], testo=testo_tempi,
                da_verificare=r.senza_risposta("inizio", *(f"m_{k}" for k, _ in FASI)) + r.da_confermare(*(f"m_{k}" for k, _ in FASI))),
        Sezione("incarico", "s) Importo dell'incarico di progettazione", testo=testo_incarico, da_verificare=[] if interna else r.senza_risposta("importo_incarico")),
        Sezione("economie", "t) Economie da ribasso", testo="Da verificare: uso delle economie da ribasso." if economie is None else "Le economie da ribasso d'asta si possono usare anche per motivate varianti in corso d'opera."
                if economie else "Le economie da ribasso d'asta non si usano per varianti in corso d'opera.", da_verificare=r.senza_risposta("economie")),
        Sezione("sicurezza", "u) Sicurezza", testo=sicurezza, da_verificare=r.da_confermare("piu_imprese")),
        Sezione("forniture", "v) Forniture", testo="Per le forniture comprese nell'intervento si promuovono materiali certificati da organismi accreditati e si chiede il rispetto dei criteri ambientali minimi e dei "
                f"diritti dei lavoratori ({ALL_I7}, art. 3, comma 1)."),
        Sezione("documenti", "Documenti da consegnare ai progettisti", tabelle=[Tabella("Documenti", ["Documento", "Necessario", "Situazione"], righe)], testo="Che cosa c'è già e che cosa va reperito prima di affidare la progettazione."),
    ]  # fmt: skip
    sezioni.append(Sezione("contenuti", "Contenuti richiesti dalla norma", tabelle=[Tabella(COPERTURA.norma, ["Lettera", "Contenuto", "Dove si trova"], COPERTURA.righe(sezioni))],
                           testo="Corrispondenza fra i contenuti obbligatori e le parti del documento."))  # fmt: skip
    sezioni.append(P.sezione_firma("Il Responsabile unico del progetto", f"Il DIP si approva prima di affidare il PFTE ({ALL_I7}, art. 3, comma 1)."))
    return Raccolta("Documento di indirizzo alla progettazione", titolo, sezioni, senza_documenti)


def verifica(r: Raccolta, testi: Mapping[str, str] | None = None) -> list[str]:
    """Controlli di qualità, anche sul testo già scritto dal modello o corretto a mano."""
    return P.controlla(r, COPERTURA, testi)


TIPO = Tipo("dip", "DIP", "Documento di indirizzo alla progettazione, con i contenuti dell'allegato I.7 e il quadro economico", "sede", domande, raccogli, ("patrimonio.sedi",))
