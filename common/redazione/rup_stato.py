"""M1 – Relazione del RUP sul contratto (progettazione/aura_redazione.md). Le criticità nascono solo da regole scritte qui sotto; la causa di un
ritardo si scrive solo se la indica il RUP, con il suo documento."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from common.redazione import contratto as C
from common.redazione.base import Contesto, Domanda, Fonte, Raccolta, Sezione, Tipo
from common.relazioni import Tabella

DESTINATARI = {"direzione": "Direzione dell'ente", "corte_conti": "Corte dei conti", "finanziatore": "Ente finanziatore"}
_ACCENTO = {
    "direzione": "Chi legge è la direzione: metti in evidenza lo stato attuale, i rischi e le decisioni da prendere.",
    "corte_conti": "Chi legge è la Corte dei conti: riporta gli atti con numero e data, senza valutazioni.",
    "finanziatore": "Chi legge è l'ente finanziatore: metti in evidenza l'avanzamento della spesa e il rispetto dei tempi.",
}
GIORNI_LACUNA = 180  # senza un evento registrato in esecuzione: oltre è una criticità


def ritardo(d: C.DatiContratto, oggi: date) -> dict[str, Any] | None:
    """Giorni oltre la fine del contratto, contando proroghe e sospensioni registrate; None se non c'è o non si può dire."""
    fine = d.fine_aggiornata()
    ultimazione = d.dati.data_ultimazione if d.dati else None
    if fine is None or (ultimazione is None and d.c.stato not in ("esecuzione", "sospensione")):
        return None
    giorni = ((ultimazione or oggi) - fine).days
    return {"giorni": giorni, "fine": fine, "ultimazione": ultimazione} if giorni > 0 else None


async def domande(ctx: Contesto, soggetto: dict[str, Any]) -> list[Domanda]:
    d = await C.leggi(ctx, soggetto["contratto_id"])
    out = [
        Domanda("destinatario", "A chi è destinata?", "scelta", tuple(DESTINATARI.items()), ipotesi="direzione"),
        Domanda("dal", "Periodo: dal", "data", aiuto="Vuoto: dall'inizio"),
        Domanda("al", "Periodo: al", "data", aiuto="Vuoto: fino a oggi"),
        Domanda("forma", "Breve o estesa?", "scelta", (("breve", "Breve"), ("estesa", "Estesa")), ipotesi="breve"),
        Domanda("cronologia", "Alleghi la cronologia?", "si_no", ipotesi="no"),
    ]
    if r := ritardo(d, date.today()):
        out += [
            Domanda("causa_ritardo", f"Risultano {r['giorni']} giorni oltre la fine del contratto. Qual è la causa?", "testo_lungo",
                    aiuto="Vuoto: la relazione dice che la causa non risulta"),
            Domanda("documento_ritardo", "In quale documento risulta la causa?", aiuto="Verbale, lettera con protocollo, ordine di servizio"),
        ]  # fmt: skip
    return out


def _nel_periodo(giorno: Any, dal: date | None, al: date | None) -> bool:
    g = date.fromisoformat(str(giorno)[:10]) if giorno else None
    return g is None or ((not dal or g >= dal) and (not al or g <= al))


async def raccogli(ctx: Contesto, soggetto: dict[str, Any], risposte: dict[str, Any]) -> Raccolta:
    oggi = date.today()
    d = await C.leggi(ctx, soggetto["contratto_id"])
    c, dal, al = d.c, risposte.get("dal"), risposte.get("al")
    breve, a_chi = risposte.get("forma") != "estesa", risposte.get("destinatario") or "direzione"
    lunghezza = "Al massimo due paragrafi. " if breve else "Da due a cinque paragrafi. "
    mancanti: list[str] = []
    fonte = d.fonte()
    periodo = f"dal {dal:%d/%m/%Y} " if dal else ""
    x = Raccolta(f"Relazione del RUP sul contratto {d.nome}", f"{c.titolo} – {periodo}{'al' if periodo else 'Situazione al'} {(al or oggi):%d/%m/%Y}", contratto_id=c.id, fase="01")

    # 1. oggetto e soggetti
    soggetti = {"contratto": d.nome, "oggetto": d["oggetto_esteso"] or c.titolo, "natura": (d.natura or "").replace("_", " ") or None, "CIG": c.cig, "CUP": c.cup,
                "appaltatore": d.operatore, "RUP": d.rup, "altri ruoli": d.ruoli, "destinatario della relazione": DESTINATARI[a_chi]}  # fmt: skip
    mancanti += [f"Nel contratto manca: {k}" for k in ("CIG", "appaltatore", "RUP") if not soggetti[k]]
    x.sezioni.append(Sezione("oggetto", "Oggetto e soggetti", {k: v for k, v in soggetti.items() if v}, fonti=[fonte], istruzioni=lunghezza + "Presenta il contratto, chi lo esegue e chi lo segue. "
                             + _ACCENTO[a_chi]))  # fmt: skip

    # 2. iter dell'affidamento
    crono, documenti = await C.cronologia(ctx, d)
    iter_ = {"codice applicabile": d.codice_testo(), "procedura": C.PROCEDURE.get(d.procedura or ""), "avvio della procedura": d["data_avvio_procedura"],
             "determina": f"n. {c.determina_numero or '—'} del {c.determina_data:%d/%m/%Y}" if c.determina_data else None, "importo a base di affidamento": d["importo_base"],
             "importo del contratto": c.importo}  # fmt: skip
    if not c.determina_data:
        mancanti.append("Nel contratto manca la data della determina di affidamento")
    tabelle = []
    if await ctx.permesso(C.FASI):
        fasi = [f for f in await C.fasi(ctx, d, documenti) if f.stato in ("FATTA", "SALTATA", "DA_FARE")]
        nomi = {"FATTA": "con documenti", "SALTATA": "senza documenti, ma le fasi seguenti ne hanno", "DA_FARE": "da fare"}
        saltate = [f.nome for f in fasi if f.stato == "SALTATA"]
        if saltate:
            iter_["fasi necessarie senza documenti"] = saltate
        if not breve and fasi:
            tabelle.append(Tabella("Fasi del procedimento", ["Fase", "Stato", "Documenti"], [[f"{f.codice} {f.nome}", nomi[f.stato], f.documenti] for f in fasi]))
    else:
        mancanti.append("Fasi del procedimento: non visibili con i tuoi permessi")
    x.sezioni.append(Sezione("iter", "Iter dell'affidamento", {k: v for k, v in iter_.items() if v}, tabelle, [fonte], lunghezza + "Racconta come si è arrivati al contratto, in ordine di data."))

    # 3. andamento e tempi
    p = d.dati
    r = ritardo(d, oggi)
    fine = d.fine_aggiornata()
    tempi = {"stato": c.stato, "inizio": c.data_inizio, "fine del contratto": c.data_fine, "consegna": p.data_consegna if p else None, "ultimazione": p.data_ultimazione if p else None,
             "giorni di proroga registrati": p.giorni_proroga if p else None, "giorni di sospensione registrati": p.giorni_sospensione if p else None,
             "fine con proroghe e sospensioni": fine if fine != c.data_fine else None}  # fmt: skip
    if fine and not r and c.stato in ("esecuzione", "sospensione"):
        tempi["giorni alla fine del contratto"] = (fine - oggi).days
    if r:
        tempi["giorni oltre la fine del contratto"] = r["giorni"]
        if causa := risposte.get("causa_ritardo"):
            tempi["causa del ritardo riferita dal RUP"] = causa
            tempi["documento che la riporta"] = risposte.get("documento_ritardo") or "non indicato"
        else:
            tempi["causa del ritardo"] = "non risulta dai documenti di AURA"
    verificare = [f"Causa dei {r['giorni']} giorni di ritardo: indicare il documento da cui risulta"] if r and not risposte.get("documento_ritardo") else []
    eventi = [e for e in crono["eventi"] if not e["indicativa"] and e["tipo"] not in ("documento", "ruolo", "ordine") and _nel_periodo(e["dal"], dal, al)]
    principali = [[e["data_testo"], e["tipo_etichetta"], e["descrizione"]] for e in eventi][-(12 if breve else 60):]
    fonti = [fonte] + [Fonte(f["etichetta"], C.SCHEDA, c.id, f["percorso"]) for e in eventi for f in e["fonti"] if f.get("percorso")][-20:]
    x.sezioni.append(Sezione("tempi", "Andamento e tempi", {k: v for k, v in tempi.items() if v is not None}, [Tabella("Eventi del periodo", ["Data", "Tipo", "Evento"], principali)] if principali else [],
                             fonti, lunghezza + "Descrivi l'andamento e i tempi. Le cause di un ritardo solo se sono nei dati, dicendo che le riferisce il RUP e da quale documento risultano.",
                             da_verificare=verificare))  # fmt: skip

    # 4. quadro economico
    criticita: list[list[str]] = []
    x.sezioni.append(await _economico(ctx, d, dal, al, breve, lunghezza, mancanti, criticita))

    # 5. modifiche
    if d.economico is None:
        x.sezioni.append(Sezione("modifiche", "Modifiche del contratto", testo="Da verificare: varianti e modifiche non sono visibili con i permessi di chi ha preparato la relazione."))
    else:
        voci = [v for v in d.voci if v["tipo"] in ("variante", "modifica", "opzione", "revisione_prezzi") and _nel_periodo(v["data"], dal, al)]
        nomi = {"variante": "Variante", "modifica": "Modifica", "opzione": "Opzione", "revisione_prezzi": "Revisione prezzi"}
        righe = [[v["data"], nomi[v["tipo"]], v["descrizione"] or "", v["importo"]] for v in voci]
        dati = {"numero di modifiche registrate": len(voci), "importo di varianti e modifiche": C.importo_varianti(d), "in percentuale del contratto": _p(d.economico["varianti_percentuale"]),
                "revisione prezzi riconosciuta": _d(d.economico["revisione_prezzi"])}  # fmt: skip
        x.sezioni.append(Sezione("modifiche", "Modifiche del contratto", {k: v for k, v in dati.items() if v is not None},
                                 [Tabella("Modifiche registrate", ["Data", "Tipo", "Descrizione", "Importo €"], righe)] if righe else [], [Fonte("Riepilogo economico", C.ECONOMICO[0], c.id)],
                                 lunghezza + "Riassumi le modifiche e il loro peso sul contratto." if voci else "",
                                 "" if voci else "Nel periodo non risultano registrate varianti, modifiche, opzioni o revisioni dei prezzi."))  # fmt: skip

    # 6. criticità: solo dalle regole
    if r:
        criticita.append(["Tempi", f"{r['giorni']} giorni oltre la fine del contratto ({r['fine']:%d/%m/%Y})", "Proroga, contestazione o certificato di ultimazione"])
    for e in crono["eventi"]:
        if e["indicativa"] and e["al"] < oggi.isoformat():
            criticita.append(["Certificato finale", f"{e['descrizione']}: {e['data_testo']}, già passato", "Emettere il certificato o motivare"])
        if e["conflitto"]:
            criticita.append(["Dati", f"Date diverse per «{e['descrizione']}»: " + ", ".join(v["data_testo"] for v in e["conflitto"]), "Correggere la data sbagliata"])
    for l in crono["lacune"]:
        if l["fino_a_oggi"] and l["giorni"] >= GIORNI_LACUNA and c.stato == "esecuzione":
            criticita.append(["Dati", f"Nessun evento registrato da {l['giorni']} giorni", "Aggiornare documenti e contabilità"])
    for voce, s in await C.segnali(ctx, d):
        criticita.append([{"contratti.garanzie": "Garanzie", "contratti.subappalti": "Subappalti"}.get(voce, voce), s.motivo, "Da risolvere nella scheda"])
    for voce, nome in (("contratti.garanzie", "Garanzie e polizze"), ("contratti.subappalti", "Subappalti")):
        if not await ctx.permesso(voce):
            mancanti.append(f"{nome}: non visibili con i tuoi permessi")
    x.sezioni.append(Sezione("criticita", "Criticità e azioni", {"numero di criticità": len(criticita)}, [Tabella("Criticità rilevate", ["Ambito", "Che cosa risulta", "Che cosa fare"], criticita)] if criticita else [],
                             [fonte], lunghezza + "Commenta le criticità della tabella dalla più importante, ognuna con l'azione indicata. Nessun'altra criticità e nessuna causa." if criticita else "",
                             "" if criticita else "I controlli automatici di AURA (tempi, importi, fatture, garanzie, subappalti, certificato finale) non segnalano criticità. Il RUP aggiunga quelle che conosce."))  # fmt: skip

    # corrispondenza
    lettere = await C.lettere(ctx, d, dal, al) if await ctx.permesso(C.CORRISPONDENZA) else None
    if lettere is None:
        mancanti.append("Corrispondenza: non visibile con i tuoi permessi")
    elif lettere and not breve:
        verso = {"E": "Ricevuta", "U": "Inviata", "I": "Interna"}
        x.sezioni.append(Sezione("corrispondenza", "Corrispondenza del periodo", {}, [Tabella("Lettere", ["Data", "Verso", "Protocollo", "Corrispondente", "Oggetto"], [
            [z["data_testo"], verso.get(z["verso"], ""), f"{z['numero']}/{z['anno']}" if z["numero"] else "", z.get("corrispondente") or "", z["oggetto"] or ""] for z in lettere[-60:]])],
            [Fonte("Corrispondenza", C.CORRISPONDENZA, c.id)], testo=f"Nel periodo risultano {len(lettere)} lettere. La tabella ne riporta {min(60, len(lettere))}."))  # fmt: skip
    if risposte.get("cronologia"):
        righe = [[e["data_testo"], e["tipo_etichetta"], e["descrizione"], "; ".join(f["etichetta"] for f in e["fonti"])] for e in crono["eventi"] if not e["indicativa"] and _nel_periodo(e["dal"], dal, al)]
        x.sezioni.append(Sezione("cronologia", "Allegato: cronologia", {}, [Tabella("Cronologia", ["Data", "Tipo", "Evento", "Fonte"], righe[-300:])], [fonte],
                                 testo="Cronologia ricostruita da AURA da dati e documenti: è uno strumento di lavoro, da controllare sugli atti."))  # fmt: skip
    if d.cartella is None:
        mancanti.append("La cartella del contratto non c'è nell'archivio: i documenti non sono stati letti")
    x.mancanti = mancanti
    return x


def _d(v: Any) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def _p(v: Any) -> str | None:
    return None if v is None else f"{Decimal(str(v)):.2f}%".replace(".", ",")


async def _economico(ctx: Contesto, d: C.DatiContratto, dal: date | None, al: date | None, breve: bool, lunghezza: str, mancanti: list[str], criticita: list[list[str]]) -> Sezione:
    if d.economico is None:
        mancanti.append("Riepilogo economico: non visibile con i tuoi permessi")
        return Sezione("economico", "Quadro economico", testo="Da verificare: gli importi non sono visibili con i permessi di chi ha preparato la relazione.")
    from common.contabilita import quadro as Q

    e, oggi = d.economico, date.today()
    dati = {"importo del contratto": _d(e["importo_contratto"]), "ribasso": _p(e["ribasso"]), "oneri della sicurezza": _d(e["oneri_sicurezza"]), "varianti e modifiche": _d(e["varianti"]),
            "opzioni attivate": _d(e["opzioni_attivate"]), "revisione prezzi": _d(e["revisione_prezzi"]), "importo aggiornato": _d(e["importo_aggiornato"]), "contabilizzato": _d(e["contabilizzato"]),
            "contabilizzato in percentuale": _p(e["contabilizzato_percentuale"]), "pagato": _d(e["pagato"]), "da pagare": _d(e["da_pagare"]), "penali": _d(e["penali"])}  # fmt: skip
    tabelle, fonti = [], [Fonte("Riepilogo economico", C.ECONOMICO[0], d.id)]
    criticita += [["Importi", a, "Controllare le voci del riepilogo"] for a in e["avvisi"]]
    vede = {k: await ctx.permesso(k) for k in (C.FATTURE, C.SAL)}
    quadro = await C.puo(ctx, *C.QUADRO)
    s = await C.situazione(ctx, d) if any(vede.values()) or quadro else None
    if s is not None and quadro and s.vigente:
        t = Q.totali(s.vigente["voci"])
        dati["quadro economico vigente"] = f"{s.vigente['nome']}, versione {s.vigente['versione']}"
        dati["totale del quadro con IVA"] = t["totale"]
        fonti.append(Fonte(f"Quadro economico «{s.vigente['nome']}»", C.QUADRO[0], d.id))
        if t["senza_importo"]:
            mancanti.append(f"Nel quadro economico vigente {t['senza_importo']} voci sono senza importo")
        if not breve:
            tabelle.append(Tabella("Quadro economico vigente", ["Voce", "Descrizione", "Importo € (IVA esclusa)"], [[v["codice"], v["descrizione"], v["importo"]] for v in s.vigente["voci"] if v["importo"] is not None]))
    elif quadro:
        mancanti.append("Il contratto non ha un quadro economico in AURA")
    if s is not None and vede[C.SAL] and s.sal:
        righe = [[f"SAL n. {z['numero']}", z["data"], z["totale"]] for z in s.sal if _nel_periodo(z["data"], dal, al)]
        tabelle.append(Tabella("Stati di avanzamento (importi progressivi)", ["SAL", "Data", "Importo €"], righe))
        fonti += [Fonte(f"SAL n. {z['numero']}" + (f" del {z['data']:%d/%m/%Y}" if z["data"] else ""), C.SAL, d.id) for z in s.sal[-10:]]
    if s is not None and vede[C.FATTURE] and s.quote:
        righe = [[q["numero"], q["data"], (q["segno"] or 1) * q["imponibile"], q["stato"], q["data_scadenza"]] for q in s.quote if _nel_periodo(q["data"], dal, al)]
        tabelle.append(Tabella("Fatture", ["Numero", "Data", "Imponibile €", "Stato", "Scadenza"], righe[-(10 if breve else 100):]))
        fonti += [Fonte(f"Fattura n. {q['numero']}" + (f" del {q['data']:%d/%m/%Y}" if q["data"] else ""), C.FATTURE, q["fattura_id"]) for q in s.quote[-10:]]
        scadute = [q for q in s.quote if q["stato"] not in ("pagata", "rifiutata") and q["segno"] > 0 and q["data_scadenza"] and q["data_scadenza"] < oggi]
        if scadute:
            criticita.append(["Fatture", f"{len(scadute)} fatture scadute e non pagate: " + ", ".join(f"n. {q['numero']} (scaduta il {q['data_scadenza']:%d/%m/%Y})" for q in scadute[:5]), "Liquidare o contestare"])
        dati["fatture registrate"] = len({q["fattura_id"] for q in s.quote})
    mancanti += [f"{n}: non visibili con i tuoi permessi" for k, n in ((C.FATTURE, "Fatture"), (C.SAL, "SAL")) if not vede[k]]
    if e["importo_contratto"] is None:
        mancanti.append("Nel contratto manca l'importo")
    return Sezione("economico", "Quadro economico", {k: v for k, v in dati.items() if v is not None}, tabelle, fonti,
                   lunghezza + "Descrivi importi, avanzamento contabile e pagamenti. Importi al netto dell'IVA salvo dove è scritto «con IVA».")  # fmt: skip


TIPO = Tipo("rup_stato", "Relazione del RUP", "Stato di un contratto: iter, tempi, importi, modifiche e criticità, dai dati di AURA", "contratto", domande, raccogli, (C.SCHEDA,))
