"""Elenco degli immobili dell'ente dalla Consultazione personale dell'Agenzia delle Entrate (21/12/2026).

Chi entra nell'area riservata come incaricato dell'ente («Stai operando per conto di …») vede nella Consultazione
personale gli immobili intestati all'ente. Il servizio visure-sister li elenca (lavoro «solo elenco»: chiave catastale
e colonne visibili della riga); qui l'elenco si confronta con la tabella `catasto` di AURA:

- **abbinati**: stessa unità (codice Belfiore del comune, foglio, particella, subalterno; sezione solo se c'è da
  entrambe le parti; i terreni sono le righe senza subalterno) → unità e sede di AURA;
- **da abbinare**: unità dell'Agenzia che il Catasto di AURA non ha, con una **proposta di sede**: la sede che ha già
  la stessa particella (altro subalterno), altrimenti la sede o il padiglione dello stesso comune con l'indirizzo più
  simile a quello della riga (all'inizio il Catasto di AURA è vuoto e le sedi sono solo indirizzi geolocalizzati);
- **solo in AURA**: unità valide del Catasto di AURA che l'elenco non ha (non intestate all'ente, soppresse, o con i
  subalterni cambiati: da verificare).

Primo passo del percorso deciso dall'utente: l'elenco popola e collega il Catasto alle sedi; poi gli scarichi
periodici dei documenti e le differenze da verificare; poi le rendicontazioni (es. IMU).
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

# parole che non distinguono un indirizzo (tipi di via, articoli, preposizioni, «snc»)
_GENERICHE = {
    "via", "viale", "v", "vle", "piazza", "p", "pza", "piazzale", "p.le", "corso", "c", "so", "largo", "vicolo",
    "strada", "str", "localita", "loc", "frazione", "fraz", "contrada", "borgo", "galleria", "lungomare", "circonvallazione",
    "della", "delle", "dello", "dei", "degli", "del", "di", "da", "dal", "la", "le", "il", "lo", "gli", "i", "e", "ed",
    "snc", "sn", "n", "nc", "civ", "civico", "piano", "int", "interno", "scala", "sc", "pt", "t", "s",
}  # fmt: skip
SOGLIA_INDIRIZZO = 0.5


def _norma(v: Any) -> str:
    s = unicodedata.normalize("NFKD", str(v or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()


def num(v: Any) -> str:
    """Foglio, particella, subalterno: senza spazi e zeri iniziali, maiuscolo («0012» → «12», «a» → «A»)."""
    s = re.sub(r"\s+", "", str(v or "")).upper()
    return s.lstrip("0") or ("0" if s else "")


def parole(indirizzo: Any) -> tuple[set[str], set[str]]:
    """Parole significative e numeri civici di un indirizzo."""
    pezzi = _norma(indirizzo).split()
    numeri = {p for p in pezzi if p.isdigit()}
    return {p for p in pezzi if not p.isdigit() and p not in _GENERICHE and len(p) > 1}, numeri


def somiglianza(a: Any, b: Any) -> float:
    """0-1: parole in comune sul totale (Jaccard), con un piccolo premio se il civico coincide."""
    pa, na = parole(a)
    pb, nb = parole(b)
    if not pa or not pb:
        return 0.0
    s = len(pa & pb) / len(pa | pb)
    if na and nb and na & nb:
        s = min(1.0, s + 0.15)
    return round(s, 3)


def indirizzo_riga(dati: dict | None) -> str:
    """L'indirizzo fra le colonne della riga dell'elenco (colonna «Indirizzo», «Ubicazione»…), se c'è."""
    for k, v in (dati or {}).items():
        if re.search(r"indirizz|ubicazion|via", str(k), re.I) and str(v).strip():
            return str(v).strip()
    return ""


@dataclass
class UnitaAura:
    id: int
    sede_id: int
    belfiore: str | None
    sezione: str | None
    foglio: str
    particella: str
    subalterno: str | None
    categoria: str | None = None  # 21/12/2026: per le differenze con la visura per soggetto
    superficie: float | None = None
    associata: bool = True  # 22/12/2026: False = sulla sede di ambito NXXX, da associare (catasto_agenzia.py)


@dataclass
class Luogo:
    """Sede o padiglione con indirizzo, per la proposta dall'indirizzo."""

    sede_id: int
    belfiore: str | None
    indirizzo: str
    descrizione: str  # es. «1ABC – Ospedale» o «1ABC – Ospedale, padiglione 1ABC001»


@dataclass
class Confronto:
    abbinati: list[dict] = field(default_factory=list)
    da_abbinare: list[dict] = field(default_factory=list)
    solo_aura: list[dict] = field(default_factory=list)
    differenze: list[dict] = field(default_factory=list)  # unità abbinate con dati diversi (da validare)

    def riepilogo(self) -> dict:
        return {"abbinati": len(self.abbinati), "da_abbinare": len(self.da_abbinare),
                "con_proposta": sum(1 for x in self.da_abbinare if x.get("proposta")), "solo_aura": len(self.solo_aura),
                "differenze": len(self.differenze)}  # fmt: skip


def _categoria(v: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(v or "").upper())


def differenze_unita(u: UnitaAura, dati: dict) -> list[dict]:
    """Categoria e superficie catastale della visura (dati dell'elemento) diverse da quelle del Catasto di AURA. Si
    confronta solo dove la visura ha il dato; un dato che AURA non ha ancora è una differenza («da compilare»)."""
    out = []
    cat = dati.get("categoria")
    if cat and _categoria(cat) != _categoria(u.categoria):
        out.append({"campo": "categoria", "aura": u.categoria, "agenzia": cat})
    sup = dati.get("superficie_catastale")
    if isinstance(sup, (int, float)) and (u.superficie is None or abs(float(u.superficie) - float(sup)) > 0.5):
        out.append({"campo": "superficie_catastale", "aura": u.superficie, "agenzia": sup})
    return out


def _immobile(el: dict) -> dict:
    return {k: el.get(k) for k in ("catasto", "provincia", "comune", "belfiore", "sezione", "foglio", "particella",
                                   "subalterno", "chiave")} | {"indirizzo": indirizzo_riga(el.get("dati")), "dati": el.get("dati") or {},
                                   **({"graffati": el["graffati"]} if el.get("graffati") else {})}  # fmt: skip


def confronta(elenco: list[dict], unita: list[UnitaAura], luoghi: list[Luogo], sedi: dict[int, str]) -> Confronto:
    """Confronto dell'elenco dell'Agenzia con le unità del Catasto di AURA. `sedi`: sede_id → «codice – nome»."""
    per_chiave: dict[tuple, list[UnitaAura]] = {}
    per_particella: dict[tuple, list[UnitaAura]] = {}
    for u in unita:
        bel = (u.belfiore or "").upper()
        per_chiave.setdefault((bel, num(u.foglio), num(u.particella), num(u.subalterno)), []).append(u)
        if u.associata:  # le unità ancora sulla sede di ambito non fanno da proposta
            per_particella.setdefault((bel, num(u.foglio), num(u.particella)), []).append(u)
    usate: set[int] = set()
    esito = Confronto()
    for el in elenco:
        bel = (el.get("belfiore") or "").upper()
        sub = num(el.get("subalterno")) if el.get("catasto") == "F" else ""
        chiave = (bel, num(el.get("foglio")), num(el.get("particella")), sub)
        candidati = [u for u in per_chiave.get(chiave, [])
                     if not (u.sezione and el.get("sezione") and num(u.sezione) != num(el.get("sezione")))]  # fmt: skip
        imm = _immobile(el)
        da_associare = [u for u in candidati if not u.associata]
        if candidati and len(da_associare) == len(candidati):
            # già nel catasto (popolato dall'Agenzia) ma ancora sulla sede di ambito: resta «da abbinare»
            usate.update(c.id for c in candidati)
            imm = {**imm, "catasto_id": da_associare[0].id}
            candidati = []
        if candidati:
            u = candidati[0]
            usate.update(c.id for c in candidati)
            esito.abbinati.append({**imm, "catasto_id": u.id, "sede_id": u.sede_id, "sede": sedi.get(u.sede_id, ""),
                                   **({"altre_unita": [c.id for c in candidati[1:]]} if len(candidati) > 1 else {})})  # fmt: skip
            for d in differenze_unita(u, el.get("dati") or {}):
                esito.differenze.append({**d, "catasto_id": u.id, "sede_id": u.sede_id, "sede": sedi.get(u.sede_id, ""),
                                         **{k: imm[k] for k in ("catasto", "comune", "belfiore", "sezione", "foglio",
                                                                "particella", "subalterno")}})  # fmt: skip
            continue
        proposta = None
        stessa = per_particella.get(chiave[:3]) or []
        sedi_part = list(dict.fromkeys(u.sede_id for u in stessa))
        if sedi_part:
            proposta = {"sede_id": sedi_part[0], "sede": sedi.get(sedi_part[0], ""),
                        "motivo": "stessa particella (altro subalterno) già nella sede", "punteggio": 1.0}  # fmt: skip
        elif imm["indirizzo"]:
            migliore, punti = None, 0.0
            for luogo in luoghi:
                if bel and luogo.belfiore and luogo.belfiore.upper() != bel:
                    continue
                s = somiglianza(imm["indirizzo"], luogo.indirizzo)
                if s > punti:
                    migliore, punti = luogo, s
            if migliore is not None and punti >= SOGLIA_INDIRIZZO:
                proposta = {"sede_id": migliore.sede_id, "sede": sedi.get(migliore.sede_id, migliore.descrizione),
                            "motivo": f"indirizzo simile: {migliore.indirizzo} ({migliore.descrizione})", "punteggio": punti}  # fmt: skip
        esito.da_abbinare.append({**imm, "proposta": proposta})
    for u in unita:
        if u.id not in usate:
            esito.solo_aura.append({"catasto_id": u.id, "sede_id": u.sede_id, "sede": sedi.get(u.sede_id, ""),
                                    "belfiore": u.belfiore, "sezione": u.sezione, "foglio": u.foglio,
                                    "particella": u.particella, "subalterno": u.subalterno})  # fmt: skip
    return esito


INTESTAZIONE_CSV = ("esito", "catasto", "provincia", "comune", "belfiore", "sezione", "foglio", "particella", "subalterno",
                    "indirizzo", "sede", "motivo", "catasto_id", "altre_colonne")  # fmt: skip


def csv_confronto(c: Confronto) -> str:
    """Il confronto in CSV (separatore «;», per Excel e LibreOffice in italiano)."""
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\n")
    w.writerow(INTESTAZIONE_CSV)

    def altre(x: dict) -> str:
        return " | ".join(f"{k}: {v}" for k, v in (x.get("dati") or {}).items())

    for x in c.abbinati:
        w.writerow(("abbinato", x["catasto"], x["provincia"], x["comune"], x["belfiore"], x["sezione"], x["foglio"],
                    x["particella"], x["subalterno"], x["indirizzo"], x["sede"], "", x["catasto_id"], altre(x)))  # fmt: skip
    for x in c.da_abbinare:
        p = x.get("proposta") or {}
        w.writerow(("da abbinare", x["catasto"], x["provincia"], x["comune"], x["belfiore"], x["sezione"], x["foglio"],
                    x["particella"], x["subalterno"], x["indirizzo"], p.get("sede", ""),
                    ("proposta: " + p["motivo"]) if p else "nessuna proposta", "", altre(x)))  # fmt: skip
    for x in c.differenze:
        w.writerow(("differenza", x["catasto"], "", x["comune"], x["belfiore"], x["sezione"], x["foglio"], x["particella"],
                    x["subalterno"], "", x["sede"], f"{x['campo']}: AURA {x['aura'] if x['aura'] is not None else '—'}, "
                    f"Agenzia {x['agenzia']}", x["catasto_id"], ""))  # fmt: skip
    for x in c.solo_aura:
        w.writerow(("solo in AURA", "", "", "", x["belfiore"], x["sezione"], x["foglio"], x["particella"], x["subalterno"],
                    "", x["sede"], "non nell'elenco dell'Agenzia: da verificare", x["catasto_id"], ""))  # fmt: skip
    return out.getvalue()


CAMPI_CHIAVE = ("catasto", "belfiore", "sezione", "foglio", "particella", "subalterno")


def _id(catasto, belfiore, sezione, foglio, particella, subalterno, con_sezione: bool = True) -> str:
    """Identificativo normalizzato: maiuscole, zeri iniziali tolti, sezione solo se è di lettere."""
    def n(x):
        s = str(x or "").strip().upper()
        return s.lstrip("0") or s

    sez = n(sezione) if con_sezione and n(sezione).isalpha() else ""
    return "-".join((n(catasto), n(belfiore), sez, n(foglio), n(particella), n(subalterno) if n(catasto) == "F" else ""))


def _campi(e: dict) -> list:
    """I campi dell'identificativo, dalla chiave se l'elemento non li ha."""
    if any(e.get(k) for k in CAMPI_CHIAVE[1:]) or not e.get("chiave"):
        return [e.get(k) for k in CAMPI_CHIAVE]
    parti = str(e["chiave"]).split("-")
    return (parti + [""] * 6)[:6]


def chiave_unita(e: dict) -> str:
    return "-".join(str(e.get(k) or "") for k in CAMPI_CHIAVE)


def unisci_elenchi(dal_portale: list[dict], dalle_visure: list[dict]) -> list[dict]:
    """L'elenco del portale (tutte le denominazioni × province) arricchito con le visure per soggetto: per la stessa
    unità i dati della visura (classamento, superficie, indirizzo, piani) vanno in `dati`, le denominazioni si uniscono;
    le unità che ci sono solo in una delle due fonti restano (21/12/2026).
    La stessa unità si riconosce (21/12/2026 sera, dall'elenco vero) per gradi: identificativo uguale (zeri iniziali a
    parte); uguale senza la sezione (il portale non la dà per i terreni, la visura sì: «A», «B»), se unico; uno degli
    identificativi graffati della visura (il portale mostra a volte un'altra particella della stessa unità). Unite, la
    sezione è quella della visura (lettere) e la chiave si ricalcola."""
    uscita = [dict(e) for e in dal_portale if e.get("chiave")]
    completo: dict[str, list[dict]] = {}
    senza_sez: dict[str, list[dict]] = {}
    for e in uscita:
        a = _campi(e)
        completo.setdefault(_id(*a), []).append(e)
        senza_sez.setdefault(_id(*a, con_sezione=False), []).append(e)
    usati: set[int] = set()

    def trova(v: dict) -> dict | None:
        a = _campi(v)
        ids = [(_id(*a), completo), (_id(*a, con_sezione=False), senza_sez)]
        for g in v.get("graffati") or []:
            b = [v.get("catasto"), v.get("belfiore"), g.get("sezione"), g.get("foglio"), g.get("particella"),
                 g.get("subalterno")]  # fmt: skip
            ids += [(_id(*b), completo), (_id(*b, con_sezione=False), senza_sez)]
        for i, indice in ids:
            liberi = [e for e in indice.get(i, []) if id(e) not in usati]
            if len(liberi) == 1:
                return liberi[0]
        return None

    for v in dalle_visure:
        e = trova(v)
        if e is None:
            nuovo = dict(v)
            nuovo["fonte"] = "visura per soggetto"
            uscita.append(nuovo)
            continue
        usati.add(id(e))
        e["dati"] = {**(e.get("dati") or {}), **(v.get("dati") or {})}
        soggetti = list(e.get("soggetti") or [])
        soggetti += [s for s in v.get("soggetti") or [] if s not in soggetti]
        if soggetti:
            e["soggetti"] = soggetti
        if v.get("graffati"):
            e["graffati"] = v["graffati"]
        sez = str(v.get("sezione") or "").strip()
        if sez.isalpha() and not str(e.get("sezione") or "").strip():
            e["sezione"] = sez
            e["chiave"] = chiave_unita(e)
    return uscita
