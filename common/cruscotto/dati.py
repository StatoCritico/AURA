"""I contratti con importi e semafori, letti a blocchi: una interrogazione per tabella, mai una per contratto. Gli importi sono quelli già calcolati
da Contabilità (quadro_dati.situazioni e quadro.avanzamento), le stesse cifre di Contabilità → Riepilogo."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from importlib import import_module
from typing import Any

from sqlalchemy import or_, select

from common.contabilita import quadro as Q
from common.contabilita import quadro_dati as QD
from common.contabilita.contratti_dati import blocchi, dati_contratti
from common.contabilita.numeri import somma
from common.contratti.proposte import FINANZIAMENTI
from common.cruscotto import regole as R
from common.cruscotto.base import DOCUMENTI, FONTI, ROSSO, Segnale
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti
from common.dati_ente.modelli import CATEGORIE_CONTRATTO, Ambito, Contratto, Sede
from common.procedimento.modelli import ProcedimentoDati
from common.procedimento.regole import LAVORI, natura_da

log = logging.getLogger("aura.cruscotto")
DURATA = 60.0  # secondi in memoria, per processo
NOMI = {"garanzie": "Garanzie", "subappalti": "Subappalti"}
_COLONNE = ("data_fine", "data_inizio", "durata_giorni", "finanziamento", "finanziamento_dettaglio", "determina_numero", "determina_data", "rup_email", "natura")
GRANDEZZE = ("affidato", "varianti", "aggiornato", "contabilizzato", "certificato", "fatturato", "pagato", "revisione_prezzi")


@dataclass(frozen=True)
class Lettura:
    contratti: list[dict[str, Any]]  # senza i semafori di tempi e costi, che dipendono dalle soglie
    mancanti: list[str] = field(default_factory=list)  # moduli che non hanno risposto
    letta_il: datetime = field(default_factory=lambda: datetime.now().replace(microsecond=0))
    secondi: float = 0.0


async def _sedi(s, dbd, ente_id: str) -> tuple[dict[int, set[int]], dict[int, dict[str, Any]]]:
    """({contratto: sedi}, {sede: codice, nome, ambito}): i collegamenti sono quelli dei cantieri (OdL, BIM, prev. incendi, nuovi impianti)."""
    from common.patrimonio.cantieri import legami

    ambiti = dict((await dbd.execute(select(Ambito.id, Ambito.nome))).all())
    righe = (await dbd.execute(select(Sede.id, Sede.codice, Sede.denominazione, Sede.ambito_id).where(Sede.valido_al.is_(None)))).all()
    sedi = {i: {"id": i, "nome": f"{c} – {n}", "ambito_id": a, "ambito": ambiti.get(a)} for i, c, n, a in righe}
    di: dict[int, set[int]] = {}
    for x in await legami(s, dbd, ente_id, set(sedi)) if sedi else []:
        if x.sede_id in sedi:
            di.setdefault(x.contratto_id, set()).add(x.sede_id)
    return di, sedi


async def _segnali(s, dbd, ente_id: str, ids: list[int]) -> tuple[dict[int, list[Segnale]], list[str]]:
    out: dict[int, list[Segnale]] = {}
    mancanti = []
    for fonte, modulo in FONTI.items():
        try:
            for i, lista in (await import_module(modulo).segnali(s, dbd, ente_id, ids)).items():
                out.setdefault(i, []).extend(lista)
        except Exception:
            log.exception("Cruscotto: segnali di %s non letti", fonte)
            await s.rollback()
            if dbd is not s:
                await dbd.rollback()
            mancanti.append(NOMI.get(fonte, fonte))
    return out, mancanti


async def leggi(sessioni, ente_id: str, *, chiusi: bool = False) -> Lettura:
    """Tutti i contratti validi; [chiusi] comprende quelli chiusi o revocati."""
    from common import atti_aura as aa

    inizio = time.monotonic()
    async with sessioni() as s:
        filtro = [] if chiusi else [or_(Contratto.stato.is_(None), Contratto.stato.not_in(R.CHIUSI))]
        contratti = await dati_contratti(s, filtro=filtro)
        ids = list(contratti)
        presenti = [c for c in _COLONNE if c in await colonne_presenti(s, Contratto)]
        altre: dict[int, dict[str, Any]] = {}
        for b in blocchi(ids):
            q = (await scrittura.seleziona(s, Contratto)).with_only_columns(Contratto.id, *(getattr(Contratto, c) for c in presenti)).where(Contratto.id.in_(b))
            altre.update({r[0]: dict(zip(presenti, r[1:], strict=True)) for r in (await s.execute(q)).all()})
        situazioni = await QD.situazioni(s, s, ente_id, contratti)
        procedimento = {d.contratto_id: d for d in await s.scalars(select(ProcedimentoDati).where(ProcedimentoDati.ente_id == ente_id))}
        rup = {r["email"].strip().lower(): r["nome"] for r in await aa.elenco_rup(s)}
        di_sede, sedi = await _sedi(s, s, ente_id)
        righe = []
        for i, x in situazioni.items():
            c = {**contratti[i], **altre.get(i, {})}
            a, d = Q.avanzamento(x), procedimento.get(str(i))
            fine = R.fine_contratto(c.get("data_fine"), inizio=(d.data_consegna if d else None) or c.get("data_inizio"), durata=c.get("durata_giorni"),
                                    sospensione=d.giorni_sospensione if d else None, proroga=d.giorni_proroga if d else None)  # fmt: skip
            mie = sorted(di_sede.get(i, ()), key=lambda k: sedi[k]["nome"])
            email = (c.get("rup_email") or "").strip().lower()
            righe.append({
                "id": i, "codice": c["codice"], "titolo": c["titolo"], "operatore": c["operatore"], "stato": c["stato"], "categoria": c["categoria"],
                "categoria_nome": CATEGORIE_CONTRATTO.get(c["categoria"], c["categoria"]), "famiglia": c["famiglia"], "accordo_quadro": c["accordo_quadro"],
                "lavori": natura_da(altre.get(i, {}).get("natura"), c["categoria"]) == LAVORI, "rup_email": email or None, "rup": rup.get(email) or c.get("rup_email"),
                "sedi": [sedi[k] for k in mie], "finanziamenti": [p.strip() for p in (c.get("finanziamento") or "").split(",") if p.strip()],
                "finanziamento_dettaglio": c.get("finanziamento_dettaglio"), "fine": fine, "ultimazione": d.data_ultimazione if d else None,
                "avanzamento": {k: a[k] for k in GRANDEZZE}, "tolleranza": x.tolleranza,
                "di_base": {"stato": c["stato"], "cig": c["cig"], "rup_email": email, "determina": c.get("determina_numero") or c.get("determina_data")},
            })  # fmt: skip
        segnali, mancanti = await _segnali(s, s, ente_id, ids)
    for r in righe:
        r["segnali"] = segnali.get(r["id"], [])
    righe.sort(key=lambda r: r["codice"] or "", reverse=True)
    return Lettura(righe, mancanti, secondi=round(time.monotonic() - inizio, 3))


_memoria: dict[tuple[str, str, date, bool], tuple[float, Lettura]] = {}


def azzera() -> None:
    _memoria.clear()


async def in_memoria(sessioni, ente_id: str, *, chiusi: bool = False, aggiorna: bool = False) -> Lettura:
    async with sessioni() as s:
        chiave = (str(s.get_bind().url), ente_id, date.today(), chiusi)
    trovata = _memoria.get(chiave)
    if trovata and not aggiorna and time.monotonic() - trovata[0] < DURATA:
        return trovata[1]
    r = await leggi(sessioni, ente_id, chiusi=chiusi)
    for k in [k for k in _memoria if k[2] != chiave[2]]:
        del _memoria[k]
    _memoria[chiave] = (time.monotonic(), r)
    return r


def con_semafori(righe: Iterable[dict[str, Any]], limiti: dict[str, int], oggi: date | None = None) -> list[dict[str, Any]]:
    oggi = oggi or date.today()
    out = []
    for r in righe:
        base = R.documenti_di_base(r["di_base"])
        segnali = [R.tempi(r["stato"], r["fine"], r["ultimazione"], oggi, limiti["giorni_preavviso"]), R.costi(r["avanzamento"], limiti, r["tolleranza"]), *r["segnali"], *base]
        semafori = {a: R.unisci(segnali, a) for a in R.AREE}
        if semafori[DOCUMENTI]["livello"] == R.NON_VALUTABILE and not r["segnali"]:
            semafori[DOCUMENTI]["motivo"] = "Non ancora affidato" if r["stato"] in R.PRIMA_DELL_ESECUZIONE else "Nessuna garanzia registrata"
        out.append({**r, "semafori": semafori, "peggiore": R.peggiore(s["livello"] for s in semafori.values())})
    return out


def filtra(righe: list[dict[str, Any]], a: dict[str, str]) -> list[dict[str, Any]]:
    """ambito, sede (id; 0 = senza sede collegata), rup, finanziamento, categoria, stato, semaforo (livello, o `tempi:rosso` per un'area), q."""
    area, _, livello = (a.get("semaforo") or "").rpartition(":")
    parole = (a.get("q") or "").lower().split()[:6]

    def tiene(r: dict[str, Any]) -> bool:
        if (v := a.get("ambito")) and not (any(str(s["ambito_id"]) == v for s in r["sedi"]) if v != "0" else not r["sedi"]):
            return False
        if (v := a.get("sede")) and not (any(str(s["id"]) == v for s in r["sedi"]) if v != "0" else not r["sedi"]):
            return False
        if (v := a.get("finanziamento")) and v not in (r["finanziamenti"] or ["-"]):
            return False
        if any((v := a.get(k)) and v != (r[campo] or "-") for k, campo in (("rup", "rup_email"), ("categoria", "categoria"), ("stato", "stato"))):
            return False
        if livello and (r["semafori"][area]["livello"] if area in R.AREE else r["peggiore"]) != livello:
            return False
        testo = " ".join(str(r[k] or "") for k in ("codice", "titolo", "operatore", "rup")).lower() if parole else ""
        return all(p in testo for p in parole)

    return [r for r in righe if tiene(r)]


def indicatori(righe: list[dict[str, Any]]) -> dict[str, Any]:
    """L'importo di un accordo quadro è già nei suoi applicativi: nel totale non si conta due volte."""

    def totale(k: str) -> Decimal:
        return somma(v for r in righe if (v := r["avanzamento"][k]) is not None and not (k == "aggiornato" and r["accordo_quadro"]))

    importo, contabilizzato, pagato = totale("aggiornato"), totale("contabilizzato"), totale("pagato")
    return {
        "contratti": len(righe), "importo": importo, "contabilizzato": contabilizzato, "pagato": pagato,
        "senza_importo": sum(r["avanzamento"]["aggiornato"] is None for r in righe), "in_ritardo": sum(r["semafori"]["tempi"]["livello"] == ROSSO for r in righe),
        "rossi": sum(r["peggiore"] == ROSSO for r in righe),
        "semafori": {a: {x: sum(r["semafori"][a]["livello"] == x for r in righe) for x in R.LIVELLI} for a in R.AREE},
    }  # fmt: skip


def scelte(righe: list[dict[str, Any]]) -> dict[str, list[dict[str, str]]]:
    """Le voci dei filtri, solo quelle che hanno contratti; «-» e «0» = dato mancante."""

    def voci(coppie: Iterable[tuple[Any, str]], vuoto: tuple[str, str] | None = None) -> list[dict[str, str]]:
        d = {str(k): n for k, n in coppie if k}
        out = [{"valore": k, "nome": n} for k, n in sorted(d.items(), key=lambda x: x[1].lower())]
        return out + ([{"valore": vuoto[0], "nome": vuoto[1]}] if vuoto else [])

    sedi = [s for r in righe for s in r["sedi"]]
    senza_sede = ("0", "Senza sede collegata") if any(not r["sedi"] for r in righe) else None
    return {
        "ambito": voci(((s["ambito_id"], s["ambito"] or f"Ambito {s['ambito_id']}") for s in sedi), senza_sede), "sede": voci(((s["id"], s["nome"]) for s in sedi), senza_sede),
        "rup": voci(((r["rup_email"], r["rup"]) for r in righe), ("-", "Senza RUP") if any(not r["rup_email"] for r in righe) else None),
        "finanziamento": voci(((f, FINANZIAMENTI.get(f, f)) for r in righe for f in r["finanziamenti"]), ("-", "Non indicato") if any(not r["finanziamenti"] for r in righe) else None),
        "categoria": voci((r["categoria"], r["categoria_nome"]) for r in righe), "stato": voci((r["stato"], r["stato"].capitalize()) for r in righe if r["stato"]),
    }  # fmt: skip
