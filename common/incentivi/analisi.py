"""Incentivi tecnici – letture e rapporti (progettazione/aura_incentivi.md): fondi, gruppo di lavoro, attività da attestare, quote da liquidare,
totale per persona. I conti stanno in calcoli.py, senza IA."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select

from common.contabilita.contratti_dati import blocchi
from common.contabilita.numeri import ZERO, euro, somma
from common.contabilita.quadro_dati import quadri_di
from common.dati_ente import scrittura
from common.dati_ente.db import ha_colonna
from common.dati_ente.modelli import CodiceAppalti, Contratto, Ruolo, Rup
from common.finanziamenti import modelli as FM
from common.incentivi import calcoli as C
from common.incentivi import modelli as M
from common.incentivi import norme as N
from common.procedimento.regole import C36, C50, LAVORI, codice_da, natura_da

VECCHIO = "regole non calcolate: procedura con il D.Lgs. 50/2016 (art. 113)"
_VOCE_INCENTIVI = re.compile(r"^\s*(?:fondo\s+(?:per\s+)?(?:gli\s+)?)?incentiv", re.I)
_RUOLI = ((r"direttor\w* (?:dei )?lavori|direzione (?:dei )?lavori|^dl$", N.DL), (r"direttor\w* dell.esecuzione|direzione dell.esecuzione|^dec$", N.DEC),
          (r"coordinat\w*.*esecuzione|^cse$", N.CSE), (r"coordinat\w*.*progettazione|^csp$", "Coordinamento della sicurezza in progettazione"),
          (r"ispettor|direttor\w* operativ", "Ufficio di direzione dei lavori"), (r"collaud\w* static", "Collaudo statico"), (r"collaud", "Collaudo tecnico-amministrativo"),
          (r"support\w*.*rup|assistente al rup|collabora\w*.*rup", "Collaborazione all'attività del RUP"))  # fmt: skip


@dataclass
class Dati:
    oggi: date
    regolamenti: dict[int, Any] = field(default_factory=dict)
    aliquote: list = field(default_factory=list)
    funzioni: list = field(default_factory=list)
    riduzioni: list = field(default_factory=list)
    fondi: dict[int, Any] = field(default_factory=dict)
    persone: dict[int, Any] = field(default_factory=dict)
    limiti: dict[tuple[int, int], Any] = field(default_factory=dict)
    incarichi: list = field(default_factory=list)
    liquidazioni: list = field(default_factory=list)
    contratti: dict[int, Any] = field(default_factory=dict)
    codici: dict[int, str | None] = field(default_factory=dict)
    vincolati: set[int] = field(default_factory=set)  # contratti con un finanziamento vincolato
    quadri: dict[int, list] = field(default_factory=dict)
    conti: dict[int, C.Fondo] = field(default_factory=dict)

    def persona(self, id_: int | None) -> str:
        p = self.persone.get(id_)
        return p.nome if p is not None else "persona eliminata"

    def nome_contratto(self, id_: int | None) -> str:
        c = self.contratti.get(id_)
        return f"{c.codice or 'senza codice'} – {c.titolo}" if c is not None else "" if id_ is None else f"contratto {id_}"

    def regolamento(self, giorno: date) -> Any | None:
        return next((r for r in self.regolamenti.values() if r.dal <= giorno and (r.al is None or giorno <= r.al)), None)

    def quota_funzione(self, regolamento: Any, settore: str, funzione: str) -> Decimal | None:
        return next((q.quota for q in self.funzioni if q.regolamento_id == regolamento.id and q.settore == settore and q.funzione == funzione), None)

    @property
    def di_prova(self) -> bool:
        return any(r.provvisorio for r in self.regolamenti.values())


async def leggi(s, dbd, ente_id: str, oggi: date | None = None) -> Dati:
    async def tutte(modello):
        return list((await dbd.scalars(select(modello).where(modello.valido_al.is_(None)).order_by(modello.id))).all())

    d = Dati(oggi or date.today())
    d.regolamenti = {r.id: r for r in await tutte(M.Regolamento)}
    d.aliquote, d.funzioni, d.riduzioni = await tutte(M.Aliquota), await tutte(M.QuotaFunzione), await tutte(M.Riduzione)
    d.fondi = {f.id: f for f in await tutte(M.Fondo)}
    d.persone = {p.id: p for p in await tutte(M.Persona)}
    d.limiti = {(x.persona_id, x.anno): x for x in await tutte(M.Limite)}
    d.incarichi = [i for i in await tutte(M.Incarico) if i.fondo_id in d.fondi]
    d.liquidazioni = await tutte(M.Liquidazione)
    ids = {f.contratto_id for f in d.fondi.values()} | {x.contratto_id for x in d.liquidazioni if x.contratto_id}
    for b in blocchi(ids):
        d.contratti.update({c.id: c for c in (await dbd.scalars((await scrittura.seleziona(dbd, Contratto, anche_chiusi=True)).where(Contratto.id.in_(b)))).all()})
    d.codici = await codici(dbd)
    q = select(FM.Riparto.contratto_id).join(FM.Finanziamento, FM.Finanziamento.id == FM.Riparto.finanziamento_id).where(
        FM.Riparto.valido_al.is_(None), FM.Finanziamento.valido_al.is_(None), FM.Finanziamento.vincolato.is_(True))  # fmt: skip
    d.vincolati = set((await dbd.scalars(q)).all())
    d.quadri = await quadri_di(s, ente_id, {f.contratto_id for f in d.fondi.values()})
    d.conti = {f.id: conto(d, f) for f in d.fondi.values()}
    return d


async def codici(dbd) -> dict[int, str | None]:
    """{codici_appalti.id: 36/2023 o 50/2016}."""
    return {i: codice_da(c) or codice_da(n) for i, c, n in (await dbd.execute(select(CodiceAppalti.id, CodiceAppalti.codice, CodiceAppalti.denominazione))).all()}


def valore(c: Any, campo: str) -> Any:
    """Una colonna del contratto, None se il database non l'ha."""
    return c.__dict__.get(campo)


def avvio(c: Any, dichiarato: date | None, sigle: dict[int, str | None]) -> tuple[date | None, str]:
    """(giorno che decide le regole, motivo se non si calcola). Senza la data di avvio vale il codice degli appalti assegnato al contratto."""
    giorno = dichiarato or valore(c, "data_avvio_procedura")
    codice = sigle.get(valore(c, "codice_appalti_id"))
    if giorno is not None:
        return (None, VECCHIO) if giorno < N.DAL_CODICE else (giorno, "")
    if codice == C50 or c.anno and c.anno < 2023:
        return None, VECCHIO
    if codice == C36:
        return max(c.determina_data or c.data_inizio or N.DAL_CODICE, N.DAL_CODICE), ""
    return None, "indica la data di avvio della procedura: decide fra D.Lgs. 36/2023 e 50/2016"


def settore_di(c: Any) -> str:
    return N.LAVORI if natura_da(valore(c, "natura"), c.categoria) == LAVORI else N.SERVIZI


def base_di(c: Any) -> Decimal | None:
    base = valore(c, "importo_base")
    return None if base is None else base + (valore(c, "importo_sicurezza") or ZERO)


def conto(d: Dati, f: Any) -> C.Fondo:
    c = d.contratti.get(f.contratto_id)
    if c is None:
        return C.Fondo(motivo="contratto non trovato")
    if valore(c, "incentivi") == "non_dovuto":
        return C.Fondo(motivo="nella scheda del contratto l'incentivo è «non dovuto»")
    giorno, motivo = avvio(c, f.data_avvio, d.codici)
    if giorno is None:
        return C.Fondo(motivo=motivo)
    r = d.regolamento(giorno)
    if r is None:
        return C.Fondo(motivo=f"nessun regolamento per le procedure avviate il {giorno:%d/%m/%Y}")
    if f.settore == N.SERVIZI and not f.dec_nominato:
        return C.Fondo(motivo="servizi e forniture: l'incentivo spetta solo se è nominato il direttore dell'esecuzione")
    vincolato = f.vincolato if f.vincolato is not None else f.contratto_id in d.vincolati
    esito = C.calcola(f.base if f.base is not None else base_di(c), r, [a for a in d.aliquote if a.regolamento_id == r.id and a.settore == f.settore],
                      [x for x in d.riduzioni if x.regolamento_id == r.id], avvio=giorno, vincolato=vincolato, ritardo=f.ritardo, aumento=f.aumento)  # fmt: skip
    if r.provvisorio:
        esito.note.append(N.DA_SOSTITUIRE.lower())
    return esito


def regolamento_del(d: Dati, f: Any) -> Any | None:
    giorno, _ = avvio(d.contratti[f.contratto_id], f.data_avvio, d.codici)
    return d.regolamento(giorno) if giorno else None


def prevista(d: Dati, i: Any, svolta: Decimal | None = None) -> tuple[Decimal | None, str]:
    """(quota con contributi e IRAP, motivo se non si calcola) di un incarico: quella fissata se è attestato."""
    if i.attestata_il is not None:
        return i.maturato, ""
    f = d.fondi[i.fondo_id]
    k = d.conti[f.id]
    if k.ripartibile is None:
        return None, k.motivo
    q = d.quota_funzione(regolamento_del(d, f), f.settore, i.funzione)
    if q is None:
        return None, f"il regolamento non ha una quota per «{i.funzione}» ({f.settore.lower()})"
    return C.quota(k.ripartibile, q, i.parte, C.CENTO if svolta is None else svolta), ""


def stanziato(d: Dati, contratto_id: int) -> tuple[Decimal | None, str]:
    """L'importo per incentivi già previsto: la voce del quadro economico vigente, altrimenti la scheda del contratto. Solo lettura."""
    vigente = next((q for q in reversed(d.quadri.get(contratto_id, [])) if q["vigente"]), None)
    if vigente and (voci := [v["importo"] for v in vigente["voci"] if v["importo"] is not None and _VOCE_INCENTIVI.search(v["descrizione"] or "")]):
        return somma(voci), f"quadro «{vigente['nome']}»"
    x = valore(d.contratti[contratto_id], "importo_incentivi") if contratto_id in d.contratti else None
    return x, "scheda del contratto" if x is not None else ""


def fondi(d: Dati) -> list[dict[str, Any]]:
    """Una riga per fondo, senza nomi di persone."""
    per: dict[int, list] = defaultdict(list)
    for i in d.incarichi:
        per[i.fondo_id].append(i)
    liquidati = {x.incarico_id for x in d.liquidazioni if x.incarico_id and x.data_liquidazione}
    righe = []
    for f in d.fondi.values():
        k, sue = d.conti[f.id], per[f.id]
        assegnato = somma(prevista(d, i)[0] for i in sue)
        previsto, dove = stanziato(d, f.contratto_id)
        note = [k.motivo] if k.motivo else list(k.note)
        if k.fondo is not None:
            if previsto is None:
                note.append("nel quadro economico non c'è un importo per gli incentivi")
            elif k.fondo > previsto:
                note.append(f"il fondo supera di {euro(k.fondo - previsto)} € quanto previsto ({dove})")
            if not sue:
                note.append("manca il gruppo di lavoro")
        righe.append({"id": f.id, "tabella": "incentivi_fondi", "contratto_id": f.contratto_id, "contratto": d.nome_contratto(f.contratto_id), "settore": f.settore, "base": k.base,
                      "aliquota": k.aliquota, "fondo": k.fondo, "personale": k.personale, "riduzione": k.riduzione or None, "innovazione": k.innovazione, "assegnato": assegnato,
                      "non_assegnato": None if k.ripartibile is None else k.ripartibile - assegnato, "maturato": somma(i.maturato for i in sue if i.attestata_il),
                      "liquidato": somma(i.maturato for i in sue if i.id in liquidati), "stanziato": previsto, "calcolato": k.fondo is not None,
                      "note": "; ".join(note)})  # fmt: skip
    return sorted(righe, key=lambda r: r["contratto"])


async def senza_fondo(dbd, d: Dati, tutti: bool = False) -> list[dict[str, Any]]:
    """Contratti senza un fondo: quelli segnati «incentivi: sì» o con un importo, o tutti quelli non esclusi."""
    q = (await scrittura.seleziona(dbd, Contratto)).where(Contratto.categoria != "U", Contratto.anno >= N.DAL_CODICE.year, Contratto.stato != "revoca")
    ci_sono = {x: await ha_colonna(dbd, Contratto, x) for x in ("incentivi", "importo_incentivi")}
    if ci_sono["incentivi"]:
        q = q.where(or_(Contratto.incentivi.is_(None), Contratto.incentivi == "si"))
    if not tutti:
        segni = [x for x, c_e in ((Contratto.incentivi == "si", ci_sono["incentivi"]), (Contratto.importo_incentivi > 0, ci_sono["importo_incentivi"])) if c_e]
        if not segni:
            return []
        q = q.where(or_(*segni))
    gia = {f.contratto_id for f in d.fondi.values()}
    righe = []
    for c in (await dbd.scalars(q.order_by(Contratto.anno.desc(), Contratto.codice.desc()))).all():
        if c.id in gia:
            continue
        giorno, motivo = avvio(c, None, d.codici)
        righe.append({"id": c.id, "contratto": f"{c.codice or 'senza codice'} – {c.titolo}", "settore": settore_di(c), "base": base_di(c), "avvio": giorno,
                      "previsto": valore(c, "importo_incentivi"), "nota": motivo})  # fmt: skip
    return righe


# --------------------------------------------------------------------------- gruppo di lavoro


def _funzione_da(ruolo: str | None) -> str | None:
    return next((f for modello, f in _RUOLI if ruolo and re.search(modello, ruolo.strip(), re.I)), None)


async def proposte(dbd, d: Dati) -> list[dict[str, Any]]:
    """Chi svolge le funzioni secondo il contratto (RUP, DL o DEC, CSE) e i ruoli interni, se la funzione non ha ancora nessuno. Gli incarichi
    affidati a un professionista esterno non si propongono."""
    nomi = {e.lower(): n for n, e in (await dbd.execute(select(Rup.nome, Rup.email).where(Rup.email.is_not(None)))).all()}
    ids = {f.contratto_id for f in d.fondi.values() if f.chiuso_il is None}
    interni: dict[int, list[tuple[str, str]]] = defaultdict(list)
    esterni: set[tuple[int, str]] = set()
    if await ha_colonna(dbd, Ruolo, "contratto_servito_id") and ids:
        for r in (await dbd.scalars((await scrittura.seleziona(dbd, Ruolo)).where(Ruolo.contratto_servito_id.in_(ids)))).all():
            funzione = _funzione_da(r.tipo_ruolo or r.titolo)
            if funzione and r.collega_nome:
                interni[r.contratto_servito_id].append((funzione, r.collega_nome))
            elif funzione and r.contratto_id:
                esterni.add((r.contratto_servito_id, funzione))
    occupate = {(i.fondo_id, i.funzione) for i in d.incarichi}
    righe = []
    for f in d.fondi.values():
        c = d.contratti.get(f.contratto_id)
        if c is None or f.chiuso_il is not None:
            continue
        dirige = N.DL if f.settore == N.LAVORI else N.DEC
        trovate: list[tuple[str, str | None, str | None, str]] = []
        if c.rup_email:
            trovate.append((N.RUP, nomi.get(c.rup_email.lower()), c.rup_email, "RUP del contratto"))
        trovate += [(funzione, nome, None, "ruoli del contratto") for funzione, nome in interni[c.id]]
        trovate += [(dirige, valore(c, "dec_nome"), valore(c, "dec_email"), "DEC o DL del contratto"), (N.CSE, valore(c, "cse_nome"), valore(c, "cse_email"), "CSE del contratto")]
        viste: set[str] = set()
        for funzione, nome, email, origine in trovate:
            if not (nome or email) or (f.id, funzione) in occupate or (c.id, funzione) in esterni or funzione in viste:
                continue
            viste.add(funzione)
            p = trova_persona(d, nome, email)
            righe.append({"id": f"{f.id}:{funzione}", "fondo_id": f.id, "contratto": d.nome_contratto(c.id), "funzione": funzione, "nome": nome or email, "email": email,
                          "origine": origine, "persona_id": p.id if p else None, "stato": "già nell'elenco" if p else "da aggiungere all'elenco delle persone"})  # fmt: skip
    return righe


def trova_persona(d: Dati, nome: str | None, email: str | None) -> Any | None:
    if email and (p := next((p for p in d.persone.values() if (p.email or "").lower() == email.lower()), None)):
        return p
    uguali = [p for p in d.persone.values() if nome and p.nome.casefold().split() == nome.casefold().split()]
    return uguali[0] if len(uguali) == 1 else None


# --------------------------------------------------------------------------- attività, quote, persone


def controllo_dirigente(p: Any, dal: date | None, al: date | None) -> str | None:
    """Ai dirigenti solo le funzioni svolte dal 31/12/2024 (D.L. 73/2025, art. 2, comma 1-bis)."""
    if p.dirigente and (al is None or al < N.DIRIGENTI_DAL or dal is None or dal < N.DIRIGENTI_DAL):
        return f"dirigente: serve un'attività svolta dal {N.DIRIGENTI_DAL:%d/%m/%Y} in poi, scrivi anche l'inizio"
    return None


def attivita(d: Dati, anno: int | None = None) -> list[dict[str, Any]]:
    """Gli incarichi con la quota e lo stato: da attestare, attestata, nel prospetto, liquidata."""
    nel_prospetto = {x.incarico_id: x for x in d.liquidazioni if x.incarico_id}
    righe = []
    for i in d.incarichi:
        costo, motivo = prevista(d, i)
        x = nel_prospetto.get(i.id)
        stato = "da attestare" if i.attestata_il is None else "attestata" if x is None else "nel prospetto" if x.data_liquidazione is None else "liquidata"
        if anno is not None and i.svolta_al is not None and i.svolta_al.year != anno:
            continue
        p = d.persone.get(i.persona_id)
        note = [motivo] if motivo else []
        if p is not None and stato == "da attestare" and i.svolta_al and (n := controllo_dirigente(p, i.svolta_dal, i.svolta_al)):
            note.append(n)
        righe.append({"id": i.id, "tabella": "incentivi_incarichi", "persona_id": i.persona_id, "persona": d.persona(i.persona_id), "contratto": d.nome_contratto(d.fondi[i.fondo_id].contratto_id),
                      "contratto_id": d.fondi[i.fondo_id].contratto_id, "funzione": i.funzione, "parte": i.parte, "quota": costo, "lordo": i.lordo, "svolta": i.svolta, "svolta_dal": i.svolta_dal,
                      "svolta_al": i.svolta_al, "attestata_il": i.attestata_il, "attestata_da": i.attestata_da, "stato": stato, "prospetto": x.prospetto if x else None,
                      "note": "; ".join(note)})  # fmt: skip
    ordine = {"da attestare": 0, "attestata": 1, "nel prospetto": 2, "liquidata": 3}
    return sorted(righe, key=lambda r: (ordine[r["stato"]], r["contratto"], N.FUNZIONI.index(r["funzione"]) if r["funzione"] in N.FUNZIONI else 99, r["persona"]))


def maturato_anno(d: Dati, persona_id: int, anno: int) -> Decimal:
    """Lordo maturato nell'anno di competenza: attività attestate concluse in quell'anno e righe storiche senza incarico."""
    return somma([i.lordo for i in d.incarichi if i.persona_id == persona_id and i.attestata_il and i.svolta_al and i.svolta_al.year == anno]
                 + [x.lordo for x in d.liquidazioni if x.persona_id == persona_id and x.anno == anno and x.incarico_id is None])  # fmt: skip


def _bim(d: Dati, anno: int) -> bool:
    r = d.regolamento(date(anno, 12, 31))
    return bool(r and r.bim)


def persone(d: Dati, anno: int) -> list[dict[str, Any]]:
    righe = []
    for p in d.persone.values():
        maturato = maturato_anno(d, p.id, anno)
        sue = [x for x in d.liquidazioni if x.persona_id == p.id and x.anno == anno]
        riga = d.limiti.get((p.id, anno))
        if not maturato and not sue and riga is None:
            continue
        esito, tetto = C.limite(maturato, riga, bim=_bim(d, anno), anno=anno)
        liquidato = somma(x.lordo for x in sue if x.data_liquidazione)
        righe.append({"id": p.id, "tabella": "incentivi_persone", "persona": p.nome, "matricola": p.matricola, "dirigente": bool(p.dirigente), "maturato": maturato, "liquidato": liquidato,
                      "nel_prospetto": somma(x.lordo for x in sue if not x.data_liquidazione), "da_liquidare": maturato - liquidato,
                      "altri": riga.altri_incentivi if riga else None, "limite": tetto, "esito": esito,
                      "gravita": "alta" if esito == C.OLTRE else ""})  # fmt: skip
    return sorted(righe, key=lambda r: r["persona"].casefold())


def liquidabili(d: Dati) -> list[dict[str, Any]]:
    """Le quote attestate non ancora in un prospetto. `pronta` falso: con le quote già nei prospetti dell'anno supererebbe il limite della persona."""
    righe, usato = [], defaultdict(lambda: ZERO)
    for x in d.liquidazioni:
        usato[x.persona_id, x.anno] += x.lordo
    for r in sorted((r for r in attivita(d) if r["stato"] == "attestata"), key=lambda r: (r["persona"].casefold(), r["svolta_al"], r["id"])):
        anno, k = r["svolta_al"].year, (r["persona_id"], r["svolta_al"].year)
        esito, _ = C.limite(usato[k] + r["lordo"], d.limiti.get(k), bim=_bim(d, anno), anno=anno)
        if pronta := esito != C.OLTRE:
            usato[k] += r["lordo"]
        righe.append({**r, "anno": anno, "limite": esito, "pronta": pronta, "gravita": "" if pronta else "alta"})
    return righe


def prospetti(d: Dati) -> list[dict[str, Any]]:
    per: dict[str, list] = defaultdict(list)
    for x in d.liquidazioni:
        if x.prospetto:
            per[x.prospetto].append(x)
    righe = [{"id": k, "prospetto": k, "data": v[0].data_prospetto, "righe": len(v), "persone": len({x.persona_id for x in v}), "lordo": somma(x.lordo for x in v),
              "costo": somma((x.lordo or ZERO) + (x.oneri or ZERO) + (x.irap or ZERO) for x in v), "liquidate": sum(1 for x in v if x.data_liquidazione)}
             for k, v in per.items()]  # fmt: skip
    return sorted(righe, key=lambda r: (r["data"] or date.min, r["prospetto"]), reverse=True)


def righe_prospetto(d: Dati, numero: str) -> list[dict[str, Any]]:
    righe = [{"persona_id": x.persona_id, "persona": d.persona(x.persona_id), "matricola": d.persone[x.persona_id].matricola if x.persona_id in d.persone else None,
              "contratto": d.nome_contratto(x.contratto_id), "funzione": x.funzione, "anno": x.anno, "lordo": x.lordo, "oneri": x.oneri or ZERO, "irap": x.irap or ZERO,
              "costo": x.lordo + (x.oneri or ZERO) + (x.irap or ZERO), "data": x.data_prospetto,
              "limite": C.limite(maturato_anno(d, x.persona_id, x.anno), d.limiti.get((x.persona_id, x.anno)), bim=_bim(d, x.anno), anno=x.anno)[0]}
             for x in d.liquidazioni if x.prospetto == numero]  # fmt: skip
    return sorted(righe, key=lambda r: (r["persona"].casefold(), r["contratto"], r["funzione"] or ""))


def prossimo_numero(d: Dati, giorno: date) -> str:
    usati = [int(m[1]) for x in d.liquidazioni if x.prospetto and (m := re.fullmatch(rf"{giorno.year}/(\d+)", x.prospetto))]
    return f"{giorno.year}/{max(usati, default=0) + 1}"
