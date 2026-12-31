"""M4 – Parere motivato su un quesito (progettazione/aura_redazione.md). Argomenti a favore e contrari in due passaggi distinti del modello, il
secondo contro il primo; poi la conclusione, che legge entrambi. L'idea viene dal comando «contraddittorio» di BetterCallClaude Italia
(AGPL-3.0). Fonti: assistente specialistico, libreria normativa e Normattiva, OpenGA. Una norma o sentenza che non è fra queste si toglie."""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.estrazione import estrai_riferimenti
from common.llm import LlmError, testo_prompt
from common.normattiva import NormattivaError
from common.normattiva.citazioni import citazione_riferimento
from common.redazione import contratto as C
from common.redazione.base import Contesto, Domanda, Fonte, Raccolta, Sezione, Tipo
from common.relazioni import Tabella
from common.verifica import abrogazione

log = logging.getLogger("common.redazione")

MASSIMO_FATTI, MASSIMO_PASSAGGIO, MASSIMO_PASSAGGI, MASSIMO_NORME = 4, 1_300, 8, 6
INSUFFICIENTI = "Le fonti disponibili in AURA non bastano per rispondere al quesito."
GRADI = {"alto": "alto", "medio": "medio", "basso": "basso", "nullo": "non determinabile"}


class Quesito(BaseModel):
    quesito: str = Field(min_length=5, max_length=2_000)
    fatti: list[str] = Field(default_factory=list)


async def domande(ctx: Contesto, soggetto: dict[str, Any]) -> list[Domanda]:
    risposte, fatte = soggetto.get("risposte") or {}, {d["codice"]: d for d in soggetto.get("domande") or []}
    argomenti: list[tuple[str, str]] = []
    if await ctx.permesso("atti.assistente"):
        from common.specialistica.modelli import SpecArgomento as A

        argomenti = [(a.codice, a.nome) for a in await ctx.sessione.scalars(select(A).where(A.ente_id == ctx.ente_id, A.attivo.is_(True)).order_by(A.ordine, A.nome))]
    out = [Domanda("quesito", "Qual è il quesito?", "testo_lungo", obbligatoria=True)]
    if argomenti:
        out.append(Domanda("argomento", "In quale materia cerco le fonti?", "scelta", tuple(argomenti), aiuto="Le fonti ufficiali dell'assistente specialistico"))
    out += [
        Domanda("norme", "Quali articoli contano di sicuro?", "testo_lungo", aiuto="Per esempio: art. 120 del D.Lgs. 36/2023. AURA ne legge il testo su Normattiva"),
        Domanda("sentenze", "Parole da cercare fra le sentenze amministrative (OpenGA)", aiuto="Escono dall'ente: niente nomi. Vuoto: non si cerca"),
        Domanda("data_riferimento", "A quale data si applicano le norme?", "data", ipotesi=date.today().isoformat()),
    ]  # fmt: skip
    if not risposte.get("quesito"):
        return out
    if vecchia := fatte.get("quesito_riscritto"):  # il modello si chiama una volta sola: le domande restano quelle
        seconda = [Domanda(d["codice"], d["testo"], d["tipo"], aiuto=d["aiuto"], ipotesi=d["ipotesi"]) for c, d in fatte.items() if re.fullmatch(r"fatto_\d", c)]
        proposta = vecchia["ipotesi"]
    else:
        q = await _riscrivi(ctx, risposte["quesito"], soggetto)
        proposta = q.quesito
        seconda = [Domanda(f"fatto_{i}", t, "testo", aiuto="Se non lo sai lascia vuoto: resta fra i punti da approfondire") for i, t in enumerate(q.fatti, 1)]
    return [*out, Domanda("quesito_riscritto", "Il quesito è questo? Correggilo se serve", "testo_lungo", ipotesi=proposta), *seconda]


async def _riscrivi(ctx: Contesto, quesito: str, soggetto: dict[str, Any]) -> Quesito:
    semplice = Quesito(quesito=" ".join(quesito.split())[:2_000], fatti=["Che cosa prevedono gli atti di gara o il contratto su questo punto?"])
    if ctx.llm is None:
        return semplice
    noti = "(nessuno)"
    if soggetto.get("contratto_id"):
        d = await C.leggi(ctx, soggetto["contratto_id"])
        noti = "\n".join(f"{k}: {v}" for k, v in _contratto(d).items())
    await ctx.sessione.commit()
    try:
        x = await ctx.llm.dati_json(testo_prompt("guidata_sistema"), testo_prompt("guidata_quesito", quesito=quesito, fatti=noti), Quesito.model_json_schema(), interattiva=True)
        q = Quesito.model_validate(x)
    except (LlmError, ValueError) as e:
        log.warning("Quesito non riscritto: %s", e)
        return semplice
    return Quesito(quesito=q.quesito.strip(), fatti=[" ".join(f.split())[:300] for f in q.fatti if f.strip()][:MASSIMO_FATTI])


def _contratto(d: C.DatiContratto) -> dict[str, Any]:
    from common.redazione.motore import italiano

    dati = {"contratto": f"{d.nome}, {d.c.titolo}", "codice applicabile": d.codice_testo(), "procedura": C.PROCEDURE.get(d.procedura or ""), "appaltatore": d.operatore, "importo": d["importo"],
            "inizio": d.c.data_inizio, "fine": d.c.data_fine, "stato": d.c.stato, "varianti e modifiche registrate": C.importo_varianti(d) if d.economico else None}  # fmt: skip
    return italiano({k: v for k, v in dati.items() if v is not None})


# --------------------------------------------------------------------------- fonti

async def _norme(ctx: Contesto, testo: str, giorno: date, mancanti: list[str]) -> list[dict[str, Any]]:
    """Il testo in vigore degli articoli citati nel quesito o indicati, dalla libreria o da Normattiva."""
    from common.libreria import articolo_alla_data, trova_partizione
    from common.verifica import _risolvi_urn

    out, visti = [], set()
    for r in estrai_riferimenti(testo):
        if not r.articolo or (chiave := (r.urn_atto, r.articolo, r.comma)) in visti or len(out) >= MASSIMO_NORME:
            continue
        visti.add(chiave)
        nome = r.testo.strip()
        if ctx.normattiva is None:
            mancanti.append(f"{nome}: Normattiva non disponibile, testo non letto")
            continue
        try:
            urn = await _risolvi_urn(ctx.sessione, ctx.normattiva, r, giorno)
            v = await articolo_alla_data(ctx.sessione, ctx.normattiva, urn, r.articolo, giorno)
        except NormattivaError as e:
            mancanti.append(f"{nome}: testo in vigore al {giorno:%d/%m/%Y} non trovato ({type(e).__name__}); la norma non è nel parere")
            continue
        c_e, contenuto = trova_partizione(v.struttura_json, r.comma, r.lettera)
        if not c_e:
            mancanti.append(f"{nome}: il comma o la lettera non esiste nel testo in vigore al {giorno:%d/%m/%Y}")
            continue
        if abrogazione(contenuto):
            mancanti.append(f"{nome}: abrogata al {giorno:%d/%m/%Y}")
            continue
        out.append({"estremi": citazione_riferimento(urn, r.articolo, r.comma, r.lettera), "testo": (contenuto or "")[:3_000], "url": f"https://www.normattiva.it/uri-res/N2Ls?{urn}~art{r.articolo}",
                    "categoria": "norma", "in vigore dal": v.vigenza_inizio})  # fmt: skip
    return out


async def _specialistica(ctx: Contesto, argomento: str | None, quesito: str, giorno: date, mancanti: list[str]) -> list[dict[str, Any]]:
    if not argomento or not await ctx.permesso("atti.assistente"):
        return []
    from common.specialistica import modelli as SM
    from common.specialistica import sorgente

    imp = await SM.impostazioni(ctx.sessione, ctx.ente_id)
    r = await sorgente.recupera(ctx.sessione, ente_id=ctx.ente_id, argomento=argomento, domanda=quesito, regione=imp.regione if imp else None, quanti=MASSIMO_PASSAGGI,
                                settings=ctx.impostazioni, embedding=ctx.embedding, oggi=giorno)  # fmt: skip
    return [{"estremi": ", ".join(x for x in (p.get("estremi"), p.get("riferimento")) if x and x != "scheda"), "testo": str(p.get("testo") or "")[:MASSIMO_PASSAGGIO], "url": p.get("url"),
             "categoria": "norma" if p.get("categoria") == SM.NORMA else "documento", "titolo": p.get("titolo")} for p in r.passaggi[:MASSIMO_PASSAGGI] if p.get("stato") != SM.ABROGATO]  # fmt: skip


async def _sentenze(ctx: Contesto, parole: str | None, mancanti: list[str]) -> list[dict[str, Any]]:
    """Provvedimenti su OpenGA: solo gli estremi e l'oggetto, il testo non è pubblicato lì."""
    if not parole:
        return []
    from common import riservatezza
    from common.fonti_esterne import openga
    from common.fonti_esterne.rete import FonteNonRaggiunta

    dove = riservatezza.Destinazione(nome="OpenGA", tipo=riservatezza.HTTP, url=openga.BASE, interna=False)
    decisione = await riservatezza.consenti_uscita(dove, parole, ente=ctx.ente_id, sessione=ctx.sessione)
    await ctx.sessione.commit()
    if not decisione.consentita:
        mancanti.append(f"Sentenze non cercate: {decisione.motivo}")
        return []
    try:
        async with httpx.AsyncClient() as http:
            r = await openga.cerca(http, parole, limite=5)
    except (FonteNonRaggiunta, ValueError) as e:
        mancanti.append(f"Sentenze non cercate su OpenGA: {e}")
        return []
    return [{"estremi": f"{p['tipo'] or 'Provvedimento'} {p['sede'] or ''}{', sezione ' + p['sezione'] if p['sezione'] else ''}, n. {p['numero']}".replace("  ", " "), "testo": f"Oggetto del ricorso: {p['oggetto_ricorso'] or '—'}. Esito: {p['esito'] or '—'}",
             "url": p["dataset"], "categoria": "sentenza"} for p in r["provvedimenti"] if p["numero"]]  # fmt: skip


def certezza(fonti: list[dict[str, Any]], fatti_mancanti: int) -> tuple[str, list[str]]:
    """Il grado più alto che le fonti permettono, a parole: dipende da che cosa si è trovato, non dal merito. Chi firma può abbassarlo."""
    norme, altre = [f for f in fonti if f["categoria"] == "norma"], [f for f in fonti if f["categoria"] == "documento"]
    if not fonti:
        return "nullo", ["nessuna fonte trovata"]
    if not norme:
        return "basso", ["nessuna norma fra le fonti trovate"]
    motivi = [f"norme lette: {len(norme)}", f"sentenze, pareri e documenti ufficiali letti: {len(altre)}"]
    if fatti_mancanti:
        motivi.append(f"fatti che cambierebbero la risposta e non si conoscono: {fatti_mancanti}")
    if fatti_mancanti:
        return "basso", motivi
    return ("alto" if altre else "medio"), motivi


# --------------------------------------------------------------------------- raccolta

async def raccogli(ctx: Contesto, soggetto: dict[str, Any], risposte: dict[str, Any]) -> Raccolta:
    mancanti: list[str] = []
    quesito = risposte.get("quesito_riscritto") or risposte["quesito"]
    giorno = risposte.get("data_riferimento") or date.today()
    fatti: dict[str, Any] = {}
    fonti_fatti = [Fonte("Risposte di chi chiede il parere")]
    d = None
    if soggetto.get("contratto_id"):
        d = await C.leggi(ctx, soggetto["contratto_id"])
        fatti["contratto"] = _contratto(d)
        fonti_fatti.append(d.fonte())
        if d.codice == "50/2016" and "50/2016" not in (risposte.get("norme") or "") + quesito:
            mancanti.append("Il contratto segue il D.Lgs. 50/2016: controllare che le norme trovate siano quelle applicabili")
    detti = {x["testo"]: risposte.get(x["codice"]) for x in soggetto.get("domande") or [] if re.fullmatch(r"fatto_\d", x["codice"])}
    fatti["fatti riferiti"] = [{"domanda": k, "risposta": v} for k, v in detti.items() if v]
    ignoti = [k for k, v in detti.items() if not v]

    fonti = await _norme(ctx, f"{risposte.get('norme') or ''}\n{risposte['quesito']}\n{quesito}", giorno, mancanti)
    for f in await _specialistica(ctx, risposte.get("argomento"), quesito, giorno, mancanti) + await _sentenze(ctx, risposte.get("sentenze"), mancanti):
        if f["estremi"] and not any(x["estremi"] == f["estremi"] and x["testo"] == f["testo"] for x in fonti):
            fonti.append(f)
    solo_estremi = [f for f in fonti if f["categoria"] == "sentenza"]
    leggibili = [f for f in fonti if f["categoria"] != "sentenza"]
    grado, motivi = certezza(leggibili, len(ignoti))
    citate = [Fonte(f["estremi"], documento=f.get("url")) for f in fonti]
    per_il_modello = {"quesito": quesito, "fatti": fatti, "fatti non conosciuti": ignoti, "data a cui si applicano le norme": giorno,
                      "fonti": [{"estremi": f["estremi"], "testo": f["testo"]} for f in leggibili]}  # fmt: skip
    if solo_estremi:
        per_il_modello["provvedimenti di cui si conosce solo l'oggetto"] = [{"estremi": f["estremi"], "testo": f["testo"]} for f in solo_estremi]

    x = Raccolta("Parere motivato", quesito[:300], contratto_id=d.id if d else None, fase="01" if d else None)
    x.sezioni += [
        Sezione("quesito", "Quesito", testo=quesito, fonti=[Fonte("Risposte di chi chiede il parere")]),
        Sezione("fatti", "Fatti", testo=_testo_fatti(fatti, ignoti), fonti=fonti_fatti, da_verificare=[f"{q} (non conosciuto)" for q in ignoti]),
        Sezione("norme", "Norme e documenti", {"quesito": quesito, "data a cui si applicano le norme": giorno, "fonti": per_il_modello["fonti"]} if leggibili else {},
                [Tabella("Fonti trovate", ["Tipo", "Estremi"], [[f["categoria"], f["estremi"]] for f in fonti])] if fonti else [], citate,
                "Riassumi che cosa dicono le fonti sul quesito, una per volta, con gli estremi. Solo quello che c'è scritto, senza ancora rispondere." if leggibili else "",
                "Le fonti trovate sono nella tabella." if leggibili else INSUFFICIENTI),
    ]  # fmt: skip
    if leggibili:
        x.sezioni += [
            Sezione("favore", "Argomenti a favore", per_il_modello, fonti=citate, testo="Da verificare: argomenti a favore, da scrivere sulle fonti elencate.",
                    istruzioni="Sostieni la risposta affermativa al quesito. Da due a quattro argomenti, ognuno in un capoverso, dal più forte al più debole, con la fonte che lo regge. Solo gli argomenti a favore. "
                               "Se le fonti non ne danno nessuno, scrivilo."),
            Sezione("contrari", "Argomenti contrari", per_il_modello, fonti=citate, testo="Da verificare: argomenti contrari, da scrivere sulle fonti elencate.", dopo=("favore",),
                    istruzioni="Sei la controparte: contesta gli argomenti a favore già scritti e sostieni la risposta negativa al quesito. Da due a quattro argomenti, ognuno in un capoverso, con la fonte che lo regge. "
                               "Indica i fatti non conosciuti che indeboliscono la tesi a favore. Se le fonti non danno argomenti contrari, scrivilo."),
            Sezione("conclusione", "Conclusione", {"quesito": quesito, "fatti": fatti, "fatti non conosciuti": ignoti, "grado di certezza": GRADI[grado], "motivi del grado": motivi}, fonti=citate,
                    dopo=("norme", "favore", "contrari"), testo="Da verificare: la conclusione, da scrivere dopo gli argomenti.",
                    istruzioni="Pesa gli argomenti a favore e contrari e rispondi al quesito in uno o due capoversi: sì, no, o solo a certe condizioni, dicendo quali argomenti prevalgono e perché. "
                               f"Poi scrivi che il grado di certezza è {GRADI[grado]} e perché. Mai percentuali. Se le fonti non bastano a rispondere, scrivi che non bastano e non concludere."),
        ]  # fmt: skip
    else:
        x.sezioni.append(Sezione("conclusione", "Conclusione", testo=f"{INSUFFICIENTI} Il grado di certezza è {GRADI['nullo']}. Indicare gli articoli da leggere o scegliere un'altra materia, poi raccogliere di nuovo i dati."))
    punti = [*(f"Accertare: {q}" for q in ignoti), *([f"Leggere il testo dei {len(solo_estremi)} provvedimenti di cui AURA conosce solo l'oggetto"] if solo_estremi else []),
             *([] if any(f["categoria"] == "documento" for f in leggibili) else ["Cercare sentenze e pareri: fra le fonti lette non ce ne sono"]), "Controllare che non ci siano norme più recenti delle fonti lette"]  # fmt: skip
    x.sezioni.append(Sezione("approfondire", "Grado di certezza e punti da approfondire", testo=f"Grado di certezza: {GRADI[grado]} ({'; '.join(motivi)}). Lo ricava AURA dalle fonti trovate e dai fatti conosciuti, non dal merito: chi firma lo rivede.\n"
                             + "\n".join(f"- {p}." for p in punti) + "\nÈ un supporto istruttorio, non un parere legale."))  # fmt: skip
    x.mancanti = mancanti
    return x


def _testo_fatti(fatti: dict[str, Any], ignoti: list[str]) -> str:
    righe = [f"- {k[0].upper() + k[1:]}: {v}" for k, v in (fatti.get("contratto") or {}).items()]
    righe += [f"- {x['domanda']} {x['risposta']}" for x in fatti["fatti riferiti"]]
    if not righe:
        return "Il parere si basa solo sul quesito: non sono stati riferiti altri fatti." if not ignoti else "I fatti che cambierebbero la risposta non si conoscono ancora."
    return "Fatti riferiti da chi chiede il parere e dati di AURA:\n" + "\n".join(righe)


TIPO = Tipo("parere", "Parere motivato", "Quesito, norme in vigore, argomenti a favore e contrari, conclusione con il grado di certezza", "libero", domande, raccogli, togli_non_trovate=True)
