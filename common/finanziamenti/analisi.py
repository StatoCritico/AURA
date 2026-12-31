"""Finanziamenti – conti e controlli (progettazione/aura_finanziamenti.md): impegnato e liquidato dai contratti e dalle fatture di AURA,
avvisi, elenco per la rendicontazione, proposte dai finanziamenti antincendio. Tutto in Decimal, senza IA.

- impegnato: la quota ripartita, o il costo del contratto se è più basso; solo dai contratti già affidati ([IMPEGNATI]);
- liquidato e pagato: le quote delle fatture del contratto con la loro fonte. Con un solo finanziamento la fonte è quella; con più
  finanziamenti la sceglie l'ufficio, fattura per fattura: finché manca non si conta e c'è un avviso.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from common.contabilita import modelli as CM
from common.contabilita import quadro as Q
from common.contabilita.contratti_dati import blocchi, dati_contratti
from common.contabilita.numeri import ZERO, cent, d, euro, somma
from common.contabilita.quadro_dati import situazioni
from common.dati_ente import scrittura
from common.dati_ente.modelli import Contratto
from common.finanziamenti import modelli as M
from common.prevenzione_incendi.strategia import Finanziamento as FinanziamentoPI
from common.prevenzione_incendi.strategia import InterventoPI

IMPEGNATI = ("affidamento", "esecuzione", "sospensione", "collaudo", "verifica", "consegna", "chiusura")  # fasi in cui il contratto impegna i fondi
GIORNI_AVVISO = 90
TOLLERANZA = Decimal(1)
C_E, MANCA = "c'è", "manca"


@dataclass
class Dati:
    oggi: date
    finanziamenti: dict[int, Any] = field(default_factory=dict)
    riparti: list = field(default_factory=list)
    scadenze: list = field(default_factory=list)
    documenti: list = field(default_factory=list)
    scelte: dict[tuple[str, int], int] = field(default_factory=dict)  # (fattura, contratto) -> finanziamento
    contratti: dict[int, Any] = field(default_factory=dict)  # Contratto (per determina, stipula, cig)
    situazioni: dict[int, Q.Situazione] = field(default_factory=dict)
    pagamenti: dict[str, list] = field(default_factory=dict)  # solo se chiesti

    def fonti(self, contratto_id: int) -> list:
        return [r for r in self.riparti if r.contratto_id == contratto_id]

    def nome_contratto(self, id_: int) -> str:
        c = self.contratti.get(id_)
        return f"{c.codice or 'senza codice'} – {c.titolo}" if c is not None else f"contratto {id_}"

    def nome(self, id_: int | None) -> str:
        f = self.finanziamenti.get(id_)
        return M.TABELLE["finanziamenti"].etichetta(f) if f is not None else ""


async def leggi(s, dbd, ente_id: str, oggi: date | None = None, *, finanziamento_id: int | None = None, pagamenti: bool = False) -> Dati:
    async def tutte(modello):
        return list((await dbd.scalars(select(modello).where(modello.valido_al.is_(None)).order_by(modello.id))).all())

    dati = Dati(oggi or date.today())
    dati.finanziamenti = {f.id: f for f in await tutte(M.Finanziamento)}
    dati.riparti = [r for r in await tutte(M.Riparto) if r.finanziamento_id in dati.finanziamenti]
    dati.scadenze = [x for x in await tutte(M.Termine) if x.finanziamento_id in dati.finanziamenti]
    dati.documenti = await tutte(M.DocumentoRichiesto)
    dati.scelte = {(x.fattura_id, x.contratto_id): x.finanziamento_id for x in await tutte(M.FonteFattura)}
    ids = {r.contratto_id for r in dati.riparti if finanziamento_id is None or r.finanziamento_id == finanziamento_id}
    for b in blocchi(ids):
        q = (await scrittura.seleziona(dbd, Contratto, anche_chiusi=True)).where(Contratto.id.in_(b))
        dati.contratti.update({c.id: c for c in (await dbd.scalars(q)).all()})
    dati.situazioni = await situazioni(s, dbd, ente_id, await dati_contratti(dbd, ids)) if ids else {}
    if pagamenti:
        fatture = {q["fattura_id"] for x in dati.situazioni.values() for q in x.quote}
        for b in blocchi(fatture):
            for p in (await s.scalars(select(CM.PagamentoFattura).where(CM.PagamentoFattura.fattura_id.in_(b)).order_by(CM.PagamentoFattura.data))).all():
                dati.pagamenti.setdefault(p.fattura_id, []).append(p)
    return dati


# --------------------------------------------------------------------------- conti


def costo(x: Q.Situazione | None, iva: str) -> tuple[Decimal | None, str]:
    """(costo del contratto con le varianti, nota). Con l'IVA serve l'aliquota del contratto."""
    if x is None:
        return None, "contratto non trovato"
    _, aggiornato, _ = Q.varianti(x)
    if aggiornato is None:
        return None, "manca l'importo del contratto"
    if iva != M.IVA_COMPRESA:
        return cent(aggiornato), ""
    aliquota = d(x.contratto.get("iva_percentuale"))
    if aliquota is None:
        return cent(aggiornato), "manca l'aliquota IVA del contratto: costo contato senza IVA"
    return cent(aggiornato * (100 + aliquota) / 100), ""


def valore_quota(q: dict[str, Any], x: Q.Situazione, iva: str, base: Decimal | None = None) -> Decimal:
    """L'importo di una quota di fattura, con il segno; [base]: la parte di imponibile da contare (es. quella pagata)."""
    imponibile = q["imponibile"] if base is None else base
    if iva == M.IVA_COMPRESA:
        if q["iva"] is not None and q["imponibile"]:
            imponibile += q["iva"] * imponibile / q["imponibile"]
        elif q["iva"] is None and (aliquota := d(x.contratto.get("iva_percentuale"))) is not None:
            imponibile = imponibile * (100 + aliquota) / 100
    return cent(q["segno"] * imponibile)


def fonte(dati: Dati, q: dict[str, Any]) -> int | None:
    """Il finanziamento della quota di una fattura. None = da scegliere."""
    possibili = {r.finanziamento_id for r in dati.fonti(q["contratto_id"])}
    scelta = dati.scelte.get((q["fattura_id"], q["contratto_id"]))
    if scelta in possibili:
        return scelta
    return next(iter(possibili)) if len(possibili) == 1 else None


def _ripartiti(dati: Dati) -> list[dict[str, Any]]:
    """Una riga per quota ripartita: costo, impegnato, liquidato, pagato."""
    righe = []
    for r in dati.riparti:
        if r.contratto_id not in dati.contratti:
            continue
        f, x = dati.finanziamenti[r.finanziamento_id], dati.situazioni.get(r.contratto_id)
        fonti = dati.fonti(r.contratto_id)
        totale, nota = costo(x, f.iva)
        quote = [y.importo for y in fonti]
        assegnata = r.importo if r.importo is not None else totale if len(fonti) == 1 else None
        note = [nota] if nota else []
        if assegnata is None and len(fonti) > 1:
            note.append("quota non indicata: con più fonti serve")
        impegnato = ZERO
        c = dati.contratti[r.contratto_id]
        if c.stato in IMPEGNATI and assegnata is not None:
            tutte = somma(quote) if r.importo is not None else assegnata
            impegnato = assegnata if totale is None or tutte <= totale else cent(totale * assegnata / tutte)
        elif c.stato not in IMPEGNATI:
            note.append("contratto non ancora affidato: non conta fra gli impegni")
        liquidato = pagato = ZERO
        fatture = [q for q in (x.quote if x else []) if Q.conta(q) and fonte(dati, q) == f.id]
        for q in fatture:
            if q["stato"] in ("liquidata", "pagata"):
                liquidato += valore_quota(q, x, f.iva)
            if (p := Q.pagato_quota(q)) is not None and p:
                pagato += valore_quota(q, x, f.iva, p)
        righe.append({"id": r.id, "tabella": "finanziamenti_riparto", "finanziamento_id": f.id, "contratto_id": r.contratto_id, "finanziamento": dati.nome(f.id),
                      "contratto": dati.nome_contratto(r.contratto_id), "fase": c.stato, "quota": assegnata, "costo": totale, "impegnato": impegnato,
                      "liquidato": liquidato, "pagato": pagato, "fatture": len(fatture), "note": "; ".join(note)})  # fmt: skip
    return righe


def contratti(dati: Dati, finanziamento_id: int | None = None) -> list[dict[str, Any]]:
    return sorted((r for r in _ripartiti(dati) if finanziamento_id in (None, r["finanziamento_id"])), key=lambda r: (r["finanziamento"], r["contratto"]))


def quadro(dati: Dati) -> list[dict[str, Any]]:
    """Una riga per finanziamento, con residui, prossima scadenza e numero di avvisi."""
    per: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in _ripartiti(dati):
        per[r["finanziamento_id"]].append(r)
    quanti: dict[int, int] = defaultdict(int)
    for a in avvisi(dati):
        if a["finanziamento_id"]:
            quanti[a["finanziamento_id"]] += 1
    righe = []
    for f in dati.finanziamenti.values():
        sue = per[f.id]
        ripartito, impegnato, liquidato, pagato = (somma(r[k] for r in sue) for k in ("quota", "impegnato", "liquidato", "pagato"))
        prossima = min((s for s in dati.scadenze if s.finanziamento_id == f.id and not s.fatto_il), key=lambda s: s.data, default=None)
        righe.append({"id": f.id, "tabella": "finanziamenti", "finanziamento": dati.nome(f.id), "fonte": f.fonte, "stato": f.stato, "assegnato": f.importo,
                      "ripartito": ripartito, "impegnato": impegnato, "liquidato": liquidato, "pagato": pagato,
                      "da_ripartire": None if f.importo is None else f.importo - ripartito, "residuo": None if f.importo is None else f.importo - impegnato,
                      "scadenza": prossima.data if prossima else None, "termine": prossima.tipo if prossima else "",
                      "giorni_scadenza": (prossima.data - dati.oggi).days if prossima else None, "contratti": len(sue), "avvisi": quanti[f.id]})  # fmt: skip
    return sorted(righe, key=lambda r: (r["stato"] in M.CHIUSI, r["scadenza"] or date.max, r["finanziamento"]))


def _quota_riga(dati: Dati, q: dict[str, Any], x: Q.Situazione) -> dict[str, Any]:
    fid = fonte(dati, q)
    return {"id": q["id"], "fattura_id": q["fattura_id"], "contratto_id": q["contratto_id"], "contratto": dati.nome_contratto(q["contratto_id"]),
            "fornitore": q["fornitore"], "numero": q["numero"], "data": q["data"], "imponibile": q["segno"] * q["imponibile"], "stato": q["stato"],
            "finanziamento_id": fid, "fonte": dati.nome(fid) or "da scegliere", "possibili": [{"id": i, "nome": dati.nome(i)} for i in dict.fromkeys(
                r.finanziamento_id for r in dati.fonti(q["contratto_id"]))]}  # fmt: skip


def fatture(dati: Dati, *, senza_fonte: bool = False) -> list[dict[str, Any]]:
    """Le fatture dei contratti finanziati con la loro fonte: prima quelle senza."""
    righe = [_quota_riga(dati, q, x) for x in dati.situazioni.values() for q in x.quote if q["stato"] != "rifiutata"]
    righe = [r for r in righe if not senza_fonte or r["finanziamento_id"] is None]
    return sorted(righe, key=lambda r: (r["finanziamento_id"] is not None, r["contratto"], str(r["data"] or ""), r["numero"] or ""))


# --------------------------------------------------------------------------- avvisi


def avvisi(dati: Dati, senza_riparto: list[Any] = (), giorni: int = GIORNI_AVVISO) -> list[dict[str, Any]]:
    """Che cosa non torna. [senza_riparto]: contratti con un finanziamento esterno scritto nella scheda, ma su nessuna fonte."""
    out: list[dict[str, Any]] = []

    def metti(gravita: str, tipo: str, soggetto: str, dettaglio: str, tabella: str, id_: Any, fid: int | None) -> None:
        out.append({"gravita": gravita, "controllo": tipo, "soggetto": soggetto, "dettaglio": dettaglio, "tabella": tabella, "id": id_, "finanziamento_id": fid})

    righe = _ripartiti(dati)
    for f in dati.finanziamenti.values():
        if f.stato in M.CHIUSI:
            continue
        nome, sue = dati.nome(f.id), [r for r in righe if r["finanziamento_id"] == f.id]
        ripartito, impegnato = somma(r["quota"] for r in sue), somma(r["impegnato"] for r in sue)
        if f.importo is None:
            metti("media", "Importo mancante", nome, "Scrivi l'importo assegnato", "finanziamenti", f.id, f.id)
        elif ripartito - f.importo > TOLLERANZA:
            metti("alta", "Riparto oltre l'assegnato", nome, f"Ripartiti {euro(ripartito)} € su {euro(f.importo)}: {euro(ripartito - f.importo)} € di troppo", "finanziamenti", f.id, f.id)
        for s in (x for x in dati.scadenze if x.finanziamento_id == f.id and not x.fatto_il and (x.data - dati.oggi).days <= giorni):
            n = (s.data - dati.oggi).days
            quando = f"scaduto da {-n} giorni" if n < 0 else "scade oggi" if n == 0 else f"fra {n} giorni"
            fatto = {M.IMPEGNO: impegnato, M.SPESA: somma(r["pagato"] for r in sue)}.get(s.tipo)
            traguardo = s.importo if s.importo is not None else f.importo
            parte = f", {'impegnati' if s.tipo == M.IMPEGNO else 'pagati'} {euro(fatto)} € su {euro(traguardo)}" if fatto is not None and traguardo is not None else ""
            metti("alta" if n <= 30 else "media", f"Termine di {s.tipo.lower()}" if s.tipo != "Altro" else "Termine", nome,
                  f"{s.data:%d/%m/%Y}, {quando}{parte}" + (f". {s.descrizione}" if s.descrizione else ""), "finanziamenti_scadenze", s.id, f.id)  # fmt: skip
        for r in sue:
            if f.cup and (x := dati.situazioni.get(r["contratto_id"])) and x.contratto["cup"] and f.cup not in x.contratto["cup"]:
                metti("media", "CUP diverso", r["contratto"], f"Il contratto ha {', '.join(x.contratto['cup'])}, il finanziamento {f.cup}", "finanziamenti_riparto", r["id"], f.id)
            if r["quota"] is not None and r["liquidato"] - r["quota"] > TOLLERANZA:
                metti("alta", "Liquidato oltre la quota", r["contratto"], f"Liquidati {euro(r['liquidato'])} € su una quota di {euro(r['quota'])}", "finanziamenti_riparto", r["id"], f.id)
    for r in righe:
        if r["note"] and "non ancora affidato" not in r["note"]:
            metti("media", "Dati del contratto", r["contratto"], r["note"][:1].upper() + r["note"][1:], "finanziamenti_riparto", r["id"], r["finanziamento_id"])
    for cid in {r["contratto_id"] for r in righe}:
        sue = [r for r in righe if r["contratto_id"] == cid]
        quote = [r["quota"] for r in sue]
        if len(sue) > 1 and None not in quote and sue[0]["costo"] is not None and somma(quote) - sue[0]["costo"] > TOLLERANZA:
            metti("media", "Quote oltre il contratto", sue[0]["contratto"], f"Le fonti danno {euro(somma(quote))} €, il contratto costa {euro(sue[0]['costo'])}",
                  "finanziamenti_riparto", sue[0]["id"], None)  # fmt: skip
    for r in fatture(dati, senza_fonte=True):
        metti("alta", "Fattura senza fonte", r["contratto"], f"Fattura {r['numero']} di {r['fornitore'] or 'fornitore non indicato'}, {euro(r['imponibile'])} €: scegli il finanziamento",
              "", None, None)  # fmt: skip
    for c in senza_riparto:
        metti("media", "Contratto senza riparto", f"{c.codice or 'senza codice'} – {c.titolo}",
              f"Nella scheda del contratto: finanziamento {c.finanziamento}" + (f" ({c.finanziamento_dettaglio})" if c.finanziamento_dettaglio else ""), "", None, None)  # fmt: skip
    return sorted(out, key=lambda a: (a["gravita"] != "alta", a["controllo"], a["soggetto"]))


async def senza_riparto(dbd, dati: Dati) -> list[Any]:
    """Contratti con «stato» o «regione» nel campo Finanziamento e nessuna fonte qui: il campo resta quello del modulo RUP, non si riscrive."""
    from common.dati_ente.db import ha_colonna

    if not await ha_colonna(dbd, Contratto, "finanziamento") or not await ha_colonna(dbd, Contratto, "finanziamento_dettaglio"):
        return []
    q = (await scrittura.seleziona(dbd, Contratto)).where(
        Contratto.finanziamento.contains("stato") | Contratto.finanziamento.contains("regione"), Contratto.stato != "revoca")  # fmt: skip
    gia = {r.contratto_id for r in dati.riparti}
    return [c for c in (await dbd.scalars(q.order_by(Contratto.codice))).all() if c.id not in gia]


# --------------------------------------------------------------------------- rendicontazione


def rendicontazione(dati: Dati, finanziamento_id: int) -> list[dict[str, Any]]:
    """L'elenco di atti, SAL, certificati, fatture e pagamenti del finanziamento, con ciò che manca."""
    f = dati.finanziamenti[finanziamento_id]
    righe: list[dict[str, Any]] = []

    def metti(contratto: str, documento: str, estremi: str, data_: Any, importo: Decimal | None, c_e: bool, nota: str = "") -> None:
        righe.append({"contratto": contratto, "documento": documento, "estremi": estremi, "data": data_, "importo": importo, "esito": C_E if c_e else MANCA, "nota": nota})

    metti("", "Atto di assegnazione", f.atto or "", f.data_atto, f.importo, bool(f.atto))
    chiesti = [x for x in dati.documenti if x.finanziamento_id == f.id]
    for x in chiesti:
        if x.quando == M.UNO:
            metti(dati.nome_contratto(x.contratto_id) if x.contratto_id in dati.contratti else "", x.documento, x.percorso or "", x.disponibile_il, None, x.disponibile_il is not None)
    for r in contratti(dati, f.id):
        c, x, nome = dati.contratti[r["contratto_id"]], dati.situazioni.get(r["contratto_id"]), r["contratto"]
        if x is None:
            continue
        presente = c.__dict__.get
        metti(nome, "Determina", c.determina_numero or "", c.determina_data, None, bool(c.determina_numero))
        metti(nome, "Contratto", "", presente("data_stipula"), r["costo"], presente("data_stipula") is not None, "" if presente("data_stipula") else "manca la data di stipula")
        metti(nome, "CIG", ", ".join(x.contratto["cig"]), None, None, bool(x.contratto["cig"]))
        metti(nome, "CUP", ", ".join(x.contratto["cup"]), None, None, bool(x.contratto["cup"]))
        for documento in dict.fromkeys(y.documento for y in chiesti if y.quando == M.OGNI_CONTRATTO):
            suo = next((y for y in chiesti if y.documento == documento and y.contratto_id == c.id and y.disponibile_il), None)
            metti(nome, documento, (suo.percorso or "") if suo else "", suo.disponibile_il if suo else None, None, suo is not None)
        certificati = {k["sal_id"]: k for k in x.certificati if k["sal_id"]}
        for s in x.sal:
            metti(nome, f"SAL n. {s['numero']}", "progressivo", s["data"], s["totale"], True)
            if s["id"] not in certificati:
                metti(nome, "Certificato di pagamento", f"del SAL n. {s['numero']}", None, None, False)
        for k in x.certificati:
            metti(nome, "Certificato di pagamento", f"n. {k['numero']}" + (f" (SAL n. {k['sal_numero']})" if k["sal_numero"] else ""), k["data"], k["importo"], True)
        for q in x.quote:
            if q["stato"] == "rifiutata" or fonte(dati, q) not in (f.id, None):
                continue
            sua = fonte(dati, q) == f.id
            estremi = f"n. {q['numero']}" + (f" di {q['fornitore']}" if q["fornitore"] else "")
            metti(nome, "Fattura", estremi, q["data"], valore_quota(q, x, f.iva), sua and not q["da_confermare"], "" if sua else "fonte da scegliere: può essere di un altro finanziamento")
            if not sua or q["segno"] < 0:
                continue
            pagamenti = dati.pagamenti.get(q["fattura_id"], [])
            for p in pagamenti:
                metti(nome, "Pagamento", f"mandato {p.riferimento}" if p.riferimento else "mandato senza numero", p.data, p.importo, bool(p.riferimento), f"fattura n. {q['numero']}, importo di tutta la fattura")
            if not pagamenti:
                metti(nome, "Pagamento", f"della fattura n. {q['numero']}", None, None, False)
    return righe


# --------------------------------------------------------------------------- dall'antincendio


async def dall_antincendio(dbd) -> list[dict[str, Any]]:
    """I finanziamenti di Prev. incendi non ancora qui, con i contratti degli interventi che pagano."""
    gia = set((await dbd.scalars(select(M.Finanziamento.pi_finanziamento_id).where(M.Finanziamento.valido_al.is_(None), M.Finanziamento.pi_finanziamento_id.is_not(None)))).all())
    interventi: dict[int, dict[int, list]] = defaultdict(lambda: defaultdict(list))
    q = select(InterventoPI).where(InterventoPI.valido_al.is_(None), InterventoPI.finanziamento_id.is_not(None), InterventoPI.contratto_id.is_not(None))
    for i in (await dbd.scalars(q)).all():
        if not i.compreso_altrove:
            interventi[i.finanziamento_id][i.contratto_id].append(i.importo)
    righe = []
    for f in (await dbd.scalars(select(FinanziamentoPI).where(FinanziamentoPI.valido_al.is_(None)).order_by(FinanziamentoPI.nome))).all():
        if f.id not in gia:
            quote = {c: None if None in v else somma(v) for c, v in interventi[f.id].items()}
            righe.append({"id": f.id, "nome": f.nome, "codice": f.codice, "origine_fondi": f.fonte, "anno": f.anno, "importo": f.importo, "stato": f.stato,
                          "contratti": len(quote), "quote": quote})  # fmt: skip
    return righe


def fonte_da(testo: str | None) -> str:
    t = (testo or "").lower()
    for parole, nome in ((("pnrr", "europ", "fesr", "ue"), "Unione europea"), (("stato", "ministero", "art. 20"), "Stato"), (("region",), "Regione"),
                         (("azienda", "propri", "manutenzione"), "Azienda")):  # fmt: skip
        if any(p in t.split() if len(p) < 3 else p in t for p in parole):
            return nome
    return "Altro"


STATI_PI = {"Richiesto": "Richiesto", "Ammesso": "Richiesto", "Assegnato": M.ASSEGNATO, "Concluso": "Chiuso"}


async def importa_antincendio(dbd, ids: set[int], utente: str) -> dict[str, int]:
    fatti = {"finanziamenti": 0, "contratti": 0}
    for r in await dall_antincendio(dbd):
        if r["id"] not in ids:
            continue
        nuovo = await scrittura.inserisci(dbd, M.Finanziamento, utente, {
            "nome": r["nome"], "codice": r["codice"], "fonte": fonte_da(r["origine_fondi"]), "programma": r["origine_fondi"], "importo": r["importo"],
            "stato": STATI_PI.get(r["stato"], M.ASSEGNATO), "pi_finanziamento_id": r["id"], "note": f"Anno {r['anno']}" if r["anno"] else None})  # fmt: skip
        fatti["finanziamenti"] += 1
        for contratto_id, quota in r["quote"].items():
            await scrittura.inserisci(dbd, M.Riparto, utente, {"finanziamento_id": nuovo, "contratto_id": contratto_id, "importo": quota})
            fatti["contratti"] += 1
    return fatti


def in_scadenza(dati: Dati, entro: int) -> list:
    fino = dati.oggi + timedelta(days=entro)
    return [s for s in dati.scadenze if not s.fatto_il and s.data <= fino and dati.finanziamenti[s.finanziamento_id].stato not in M.CHIUSI]
