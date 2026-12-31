"""Subappalti – termini, somme e controlli sulle righe del registro. Le funzioni che ricevono [Dati] sono pure: nessuna IA, nessuna rete."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select

from common.calcoli.termini import calcola_termine
from common.dati_ente import scrittura
from common.dati_ente.modelli import Contratto
from common.subappalti import norme as N
from common.subappalti.modelli import DocumentoRicevuto, Subappalto, TipoDocumento

NON_CALCOLATE = "Procedura avviata prima dell'1/7/2023 (D.Lgs. 50/2016): regole non calcolate"
ZERO = Decimal(0)


@dataclass
class Dati:
    oggi: date
    righe: list[Any] = field(default_factory=list)
    contratti: dict[int, Any] = field(default_factory=dict)
    tipi: list[Any] = field(default_factory=list)
    documenti: dict[int, dict[int, Any]] = field(default_factory=dict)  # subappalto -> tipo -> documento

    def contratto(self, s: Any) -> Any | None:
        return self.contratti.get(s.contratto_id)

    def nome(self, s: Any) -> str:
        c = self.contratto(s)
        return f"{c.codice} – {c.oggetto_breve or c.titolo}" if c is not None else f"{s.contratto or 'senza contratto'} (da abbinare)"


async def leggi(dbd, oggi: date | None = None, contratti: Iterable[int] | None = None) -> Dati:
    q = select(Subappalto).where(Subappalto.valido_al.is_(None)).order_by(Subappalto.data_istanza, Subappalto.id)
    if contratti is not None:
        q = q.where(Subappalto.contratto_id.in_(list(contratti)))
    d = Dati(oggi or date.today(), righe=list((await dbd.scalars(q)).all()))
    if ids := {s.contratto_id for s in d.righe if s.contratto_id}:
        d.contratti = {c.id: c for c in (await dbd.scalars((await scrittura.seleziona(dbd, Contratto, anche_chiusi=True)).where(Contratto.id.in_(ids)))).all()}
    d.tipi = list((await dbd.scalars(select(TipoDocumento).where(TipoDocumento.valido_al.is_(None)).order_by(TipoDocumento.id))).all())
    if d.righe:
        q = select(DocumentoRicevuto).where(DocumentoRicevuto.valido_al.is_(None), DocumentoRicevuto.subappalto_id.in_([s.id for s in d.righe]))
        for x in (await dbd.scalars(q)).all():
            d.documenti.setdefault(x.subappalto_id, {})[x.tipo_id] = x
    return d


def dato(o: Any, campo: str) -> Any:
    """Il valore di una colonna che nel database può mancare (load_only con raiseload)."""
    from sqlalchemy.exc import InvalidRequestError

    try:
        return getattr(o, campo, None)
    except InvalidRequestError:
        return None


def vecchio_codice(c: Any | None) -> bool | None:
    """Vero se la procedura è di prima dell'1/7/2023; None se i dati del contratto non lo dicono."""
    if c is None:
        return None
    if avvio := dato(c, "data_avvio_procedura"):
        return avvio < N.CODICE_2023
    anno = dato(c, "anno")
    return None if not anno or anno == N.CODICE_2023.year else anno < N.CODICE_2023.year


def percentuale(parte: Decimal | None, tutto: Decimal | None) -> Decimal | None:
    if parte is None or not tutto:
        return None
    return (Decimal(parte) * 100 / Decimal(tutto)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _sotto(importo: Decimal, contratto: Decimal | None, r: N.Regole) -> bool:
    """Sotto il 2% del contratto o sotto 100.000 euro (basta una delle due)."""
    return importo < r.soglia_importo or bool(contratto) and importo * 100 < contratto * r.soglia_percentuale


def termine(s: Any, c: Any | None, oggi: date) -> dict[str, Any]:
    """Termine per rispondere all'istanza. `scadenza` None: `nota` dice perché. Il termine che cade in un giorno festivo non si sposta in avanti:
    per il silenzio-assenso è la data prudente."""
    vuoto = {"scadenza": None, "giorni": None, "rimasti": None, "sospeso": False, "nota": ""}
    if s.tipo == N.SUBAFFIDAMENTO:
        return {**vuoto, "nota": "Solo comunicazione, prima dell'inizio: nessun termine"}
    if vecchio_codice(c):
        return {**vuoto, "nota": NON_CALCOLATE}
    r = N.regole(s.data_istanza)
    if s.data_istanza is None or r is None:
        return {**vuoto, "nota": "Manca la data dell'istanza" if s.data_istanza is None else NON_CALCOLATE}
    affidato = c.importo if c is not None else None
    note = []
    if s.importo is None:
        giorni = r.giorni_ridotti
        note.append(f"manca l'importo: vale il termine più breve, {giorni} giorni")
    else:
        giorni = r.giorni_ridotti if _sotto(s.importo, affidato, r) else r.giorni
        note.append(f"{giorni} giorni (c. 16)")
        if giorni == r.giorni and not affidato:
            note.append("manca l'importo del contratto: la soglia del 2% non è verificata")
    if vecchio_codice(c) is None:
        note.append("data di avvio della procedura non indicata: ipotizzato il D.Lgs. 36/2023")
    if s.proroga_giorni:
        note.append(f"proroga di {s.proroga_giorni} giorni")
    if s.sospeso_dal and not s.sospeso_al:
        return {**vuoto, "giorni": giorni, "sospeso": True, "nota": "; ".join([*note, f"sospeso dal {s.sospeso_dal:%d/%m/%Y}"])}
    sospesi = (s.sospeso_al - s.sospeso_dal).days if s.sospeso_dal else 0
    if sospesi:
        note.append(f"sospeso per {sospesi} giorni")
    if sospesi > r.sospensione_massima:
        note.append(f"la sospensione supera {r.sospensione_massima} giorni (L. 241/1990, art. 2 c. 7): da verificare")
    if s.proroga_giorni and s.proroga_giorni > giorni:
        note.append("la proroga supera il termine iniziale: da verificare")
    fine = date.fromisoformat(calcola_termine(s.data_istanza, giorni + (s.proroga_giorni or 0) + sospesi, regola_scadenza_festiva=False)["valore"])
    return {**vuoto, "scadenza": fine, "giorni": giorni, "rimasti": (fine - oggi).days, "nota": "; ".join(note)}


def vale(t: Any, s: Any) -> bool:
    """Il tipo di documento [t] serve per questa riga."""
    return t.per_tipo == N.TUTTI or (t.per_tipo == N.SOLO_SUBAFFIDAMENTI) == (s.tipo == N.SUBAFFIDAMENTO)


def mancanti(d: Dati, s: Any, momenti: Iterable[str] = N.MOMENTI) -> tuple[list[str], list[str]]:
    """(documenti obbligatori che mancano, documenti scaduti) fra quelli dei [momenti]."""
    momenti, ricevuti = set(momenti), d.documenti.get(s.id, {})
    miei = [t for t in d.tipi if t.obbligatorio and t.momento in momenti and vale(t, s)]
    return ([t.nome for t in miei if t.id not in ricevuti],
            [f"{t.nome} (scaduto il {ricevuti[t.id].scadenza:%d/%m/%Y})" for t in miei
             if t.id in ricevuti and ricevuti[t.id].scadenza and ricevuti[t.id].scadenza < d.oggi])  # fmt: skip


def verifica_tipo(s: Any, c: Any | None) -> str | None:
    """Perché il tipo scelto non torna con la natura e le soglie dell'art. 119 c. 2, o None."""
    if vecchio_codice(c):
        return None
    r = N.regole(s.data_istanza) or N.REGOLE[-1]
    if s.natura == N.PRESTAZIONI:
        return "Lavorazioni o prestazioni del contratto affidate a terzi: è un subappalto e va autorizzato (c. 2)" if s.tipo == N.SUBAFFIDAMENTO else None
    if s.natura != N.POSA_NOLO or s.importo is None:
        return None
    affidato = c.importo if c is not None else None
    sopra = s.importo > r.soglia_importo or bool(affidato) and s.importo * 100 > affidato * r.soglia_percentuale
    if sopra and s.manodopera is None:
        return f"Fornitura con posa o nolo a caldo sopra soglia: scrivi la manodopera, sopra il {r.soglia_manodopera}% vale come subappalto (c. 2)"
    assimilato = sopra and s.manodopera * 100 > s.importo * r.soglia_manodopera
    if assimilato and s.tipo == N.SUBAFFIDAMENTO:
        return "Sopra le soglie di importo e di manodopera: vale come subappalto e va autorizzato (c. 2)"
    if not assimilato and s.tipo != N.SUBAFFIDAMENTO:
        return "Sotto le soglie di importo o di manodopera: basta la comunicazione (c. 2)"
    return None


def istanze(d: Dati, entro: int | None = None) -> list[dict[str, Any]]:
    """Istanze senza risposta, dalla più urgente; le sospese e quelle senza termine in fondo."""
    righe = []
    for s in d.righe:
        if s.stato != N.DA_ISTRUIRE:
            continue
        t, (mancano, scaduti) = termine(s, d.contratto(s), d.oggi), mancanti(d, s, (N.AUTORIZZAZIONE,))
        righe.append({"id": s.id, "contratto": d.nome(s), "impresa": s.impresa, "tipo": s.tipo, "importo": s.importo, "data_istanza": s.data_istanza,
                      "scadenza": t["scadenza"], "giorni": t["rimasti"], "esito": _esito(t), "manca": "; ".join(mancano + scaduti), "nota": t["nota"]})  # fmt: skip
    if entro is not None:
        righe = [r for r in righe if r["giorni"] is None or r["giorni"] <= entro]
    return sorted(righe, key=lambda r: (r["scadenza"] is None, r["scadenza"] or d.oggi, r["id"]))


def _esito(t: dict[str, Any]) -> str:
    if t["sospeso"]:
        return "Sospeso"
    if t["scadenza"] is None:
        return "Senza termine"
    return "Termine passato: silenzio-assenso da verificare" if t["rimasti"] < 0 else "Scade oggi" if t["rimasti"] == 0 else "In corso"


def somme(d: Dati) -> list[dict[str, Any]]:
    """Per ogni contratto il totale dei subappalti autorizzati e, sotto, una riga per categoria. I subaffidamenti comunicati non sono subappalti: hanno la loro
    riga; quelli a cascata sono già dentro il subappalto da cui nascono e non si sommano al totale."""
    per: dict[Any, list[Any]] = defaultdict(list)
    for s in d.righe:
        if s.stato in N.VALIDI:
            per[s.contratto_id or f"?{s.contratto or ''}"].append(s)
    uscita = []
    for k, righe in per.items():
        c = d.contratti.get(k)
        affidato = c.importo if c is not None else None

        def riga(voce: str, quali: list[Any], nota: str = "") -> dict[str, Any]:
            tot = sum((x.importo or ZERO for x in quali), ZERO)
            pmi = sum((x.importo or ZERO for x in quali if x.dimensione in (N.MICRO, N.MEDIA)), ZERO)
            senza = sum(1 for x in quali if x.importo is None)
            nota = "; ".join(x for x in (nota, f"{senza} senza importo" if senza else "") if x)
            return {"id": quali[0].id, "contratto": d.nome(righe[0]), "voce": voce, "numero": len(quali), "importo": tot, "quota": percentuale(tot, affidato),
                    "contratto_importo": affidato, "pmi": pmi, "pmi_quota": percentuale(pmi, tot), "nota": nota}  # fmt: skip

        sub = [s for s in righe if s.tipo == N.SUBAPPALTO]
        if sub:
            tot = percentuale(sum((x.importo or ZERO for x in sub), ZERO), affidato)
            uscita.append(riga("Subappalti, totale", sub, "Oltre metà del contratto: verifica i limiti dell'art. 119 c. 1" if tot is not None and tot > 50 else ""))
            cat: dict[str, list[Any]] = defaultdict(list)
            for s in sub:
                cat[(s.categoria or "").strip() or "senza categoria"].append(s)
            uscita += [riga(f"Categoria {n}" if n != "senza categoria" else "Senza categoria", x) for n, x in sorted(cat.items())]
        for tipo, voce in ((N.CASCATA, "A cascata, già compresi nei subappalti"), (N.SUBAFFIDAMENTO, "Subaffidamenti comunicati")):
            if quali := [s for s in righe if s.tipo == tipo]:
                uscita.append(riga(voce, quali))
    return sorted(uscita, key=lambda r: r["contratto"])  # l'ordinamento conserva l'ordine delle voci


def controlli(d: Dati) -> list[dict[str, Any]]:
    """Che cosa manca o non torna, riga per riga. `gravita` alta: blocca un pagamento o un termine di legge."""
    uscita: list[dict[str, Any]] = []

    def segnala(s: Any, gravita: str, controllo: str, dettaglio: str) -> None:
        uscita.append({"id": s.id, "gravita": gravita, "controllo": controllo, "contratto": d.nome(s), "impresa": s.impresa, "dettaglio": dettaglio})

    for s in d.righe:
        if s.stato in (N.NEGATO, N.RITIRATO):
            continue
        c = d.contratto(s)
        if s.contratto_id is None:
            segnala(s, "media", "Contratto non abbinato", f"«{s.contratto}» non è un codice né un CIG di AURA" if s.contratto else "Manca il contratto")
        if testo := verifica_tipo(s, c):
            segnala(s, "media", "Tipo da verificare", testo)
        t = termine(s, c, d.oggi)
        if s.stato == N.DA_ISTRUIRE:
            if t["rimasti"] is not None and t["rimasti"] < 0:
                segnala(s, "alta", "Termine passato", f"Scaduto il {t['scadenza']:%d/%m/%Y}: verifica il silenzio-assenso e registra lo stato")
            continue
        if s.stato == N.CONCLUSO:
            continue
        mancano, scaduti = mancanti(d, s)
        if mancano or scaduti:
            segnala(s, "alta", "Documenti prima del pagamento", "; ".join(mancano + scaduti))
        if s.stato == N.AUTORIZZATO and not s.data_atto:
            segnala(s, "media", "Atto senza data", "Scrivi numero e data dell'autorizzazione")
        if vecchio_codice(c):
            continue
        r = N.regole(s.data_istanza) or N.REGOLE[-1]
        if s.tipo != N.SUBAFFIDAMENTO and s.data_istanza and s.data_inizio and (s.data_inizio - s.data_istanza).days < r.giorni_deposito:
            segnala(s, "media", "Inizio troppo vicino", f"Il contratto si trasmette almeno {r.giorni_deposito} giorni prima dell'inizio (c. 5)")
        if s.dimensione == N.MICRO and not s.pagamento_diretto:
            segnala(s, "media", "Pagamento diretto", "Micro o piccola impresa: la stazione appaltante paga direttamente (c. 11, lett. a)")
        if not s.dimensione:
            segnala(s, "bassa", "Dimensione dell'impresa", "Serve per il pagamento diretto e la quota delle PMI")
        if not s.ccnl and s.tipo != N.SUBAFFIDAMENTO:
            segnala(s, "bassa", "CCNL", "Contratto collettivo del subappaltatore non indicato (c. 12)")
        if not s.revisione_prezzi and (s.data_istanza or d.oggi) >= date(2024, 12, 31):
            segnala(s, "bassa", "Revisione dei prezzi", "Clausola obbligatoria nei subappalti e nei subcontratti da comunicare (c. 2-bis)")
    ordine = {"alta": 0, "media": 1, "bassa": 2}
    return sorted(uscita, key=lambda r: (ordine[r["gravita"]], r["contratto"], r["id"]))


def pagamenti(d: Dati, contratto_id: int) -> list[dict[str, Any]]:
    """Imprese da proporre in un certificato di pagamento, con ciò che manca prima di pagarle. L'importo resta da scrivere."""
    uscita = []
    for s in d.righe:
        if s.contratto_id == contratto_id and s.stato in N.VALIDI and (s.pagamento_diretto or s.pagamento_diretto is None and s.dimensione == N.MICRO):
            mancano, scaduti = mancanti(d, s)
            uscita.append({"id": s.id, "nome": s.impresa, "importo_autorizzato": s.importo, "manca": mancano + scaduti})
    return uscita


def fra(oggi: date, giorni: int) -> date:
    return oggi + timedelta(days=giorni)
