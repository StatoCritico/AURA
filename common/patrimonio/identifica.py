"""Patrimonio → Identifica (18/12/2026, progettazione/aura_patrimonio.md): correzione delle particelle
catastali di una sede scegliendole sulla mappa.

La pagina (frontend: identifica_page.dart; mappa: modalità «identifica» di web/mappa3d/aura_mappa.js)
carica in una sola richiesta tutte le particelle del WFS dell'AdE attorno alla sede
(`particelle_attorno`, fino a ±600 m, poi da sola quando la mappa si sposta) e le mostra come livello
selezionabile; un clic aggiunge o toglie una particella, Maiusc + trascinamento ne sceglie un
rettangolo, un clic su un edificio (corpi del DBTR di EuGEnio, con foglio e numero) sceglie la sua
particella. L'anteprima elenca le operazioni (con le caselle) e la conferma:

- **aggiungi**: una riga nella tabella `catasto` per ogni particella (subalterno vuoto, o una riga per
  ciascun subalterno scritto nel pannello, es. «1-5, 8»), con il comune catastale ricavato dal codice
  Belfiore della particella (belfiore.py) e `origine` = "aura"; una riga in `catasto_mappa` (stato
  `inclusa`, geometria, uuid delle righe create);
- **togli** una particella della sede: chiude (valido_al) le righe della tabella catasto della sede con
  quel comune, foglio e numero (si può non chiuderle togliendo la casella) e la segna `esclusa` in
  `catasto_mappa`, così non torna sulla mappa neanche come particella del punto;
- **sposta il punto** della sede (latitudine e longitudine della tabella sedi);
- facoltativo: **visure** delle particelle aggiunte (visura-api), allineate poi con Visure → Allinea
  dati, che propone i subalterni (la sede si riconosce da foglio e particella, ora presenti).

Dopo la conferma il contorno della sede si ricalcola subito (contorni.py) senza aspettare la notte.
Una particella può essere di più sedi (es. ospedale e distretto nello stesso lotto): la pagina lo dice
ma non lo impedisce.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import String, select, type_coerce
from sqlalchemy.ext.asyncio import AsyncSession

from common.dati_ente import scrittura
from common.dati_ente.modelli import Catasto, Comune, Sede
from common.patrimonio import belfiore, contorni, mappa
from common.patrimonio.modelli import CatastoMappa

RAGGIO_PREDEFINITO = 350  # metri attorno al punto caricati all'apertura
RAGGIO_MASSIMO = 600  # metri: oltre, il WFS risponde lento e le particelle sono troppe
MAX_SUBALTERNI = 200


# --------------------------------------------------------------------------- dati delle sedi

@dataclass
class Ingresso:
    """Quello che serve al contorno di una sede."""

    sede_id: int
    lat: float | None
    lon: float | None
    rif: list[tuple] = field(default_factory=list)  # (foglio, numero, belfiore) della tabella catasto
    identificate: list[dict] = field(default_factory=list)  # righe di catasto_mappa

    @property
    def chiave(self) -> str:
        return contorni.chiave_cache(self.lat, self.lon, self.rif, self.identificate)


def riga_mappa(r: CatastoMappa) -> dict:
    return {"id": r.id, "rif": r.rif, "belfiore": r.belfiore, "sezione": r.sezione or "", "foglio": r.foglio,
            "numero": r.numero, "stato": r.stato, "geometria": r.geometria,
            "geometria_il": r.geometria_il.isoformat(timespec="seconds") if r.geometria_il else None,
            "catasto_uuid": r.catasto_uuid or [], "utente": r.utente,
            "quando": (r.updated_at or r.created_at).isoformat(timespec="seconds") if (r.updated_at or r.created_at) else None}  # fmt: skip


async def comuni_istat(sessione_nb: AsyncSession) -> dict[int, Comune]:
    q = await scrittura.seleziona(sessione_nb, Comune, anche_chiusi=True)
    return {c.id: c for c in (await sessione_nb.scalars(q)).all()}


async def ingressi(sessione_nb: AsyncSession, sessione_aura: AsyncSession | None, sede_ids: list[int] | set[int],
                   archivio_dir: str | Path | None, ente_id: str | None = None,
                   sedi: list[Sede] | None = None) -> dict[int, Ingresso]:
    """Punto, particelle della tabella catasto (con il Belfiore) e particelle di Identifica delle sedi."""
    ids = list(dict.fromkeys(int(x) for x in sede_ids))
    if not ids:
        return {}
    if sedi is None:
        q = await scrittura.seleziona(sessione_nb, Sede)
        sedi = list((await sessione_nb.scalars(q.where(Sede.id.in_(ids)))).all())
    grezze = {r[0]: (r[1], r[2]) for r in await sessione_nb.execute(select(
        Sede.id, type_coerce(Sede.latitudine, String), type_coerce(Sede.longitudine, String),
    ).where(Sede.id.in_(ids)))}  # fmt: skip
    qc = (await scrittura.seleziona(sessione_nb, Catasto)).where(Catasto.sede_id.in_(ids))
    unita = list((await sessione_nb.scalars(qc)).all())
    comuni = await comuni_istat(sessione_nb)
    tab = belfiore.tabella(archivio_dir)
    mappate: dict[int, list[dict]] = {}
    if sessione_aura is not None:
        qm = select(CatastoMappa).where(CatastoMappa.sede_id.in_(ids))
        if ente_id:
            qm = qm.where(CatastoMappa.ente_id == ente_id)
        for r in (await sessione_aura.scalars(qm.order_by(CatastoMappa.id))).all():
            mappate.setdefault(r.sede_id, []).append(riga_mappa(r))
    uscita: dict[int, Ingresso] = {}
    for s in sedi:
        lat, lon, _ = mappa.coordinate(*grezze.get(s.id, (None, None)))

        def bel(u: Catasto, s=s) -> str:
            c = comuni.get(u.comune_catastale_id or s.comune_id or 0)
            return tab.belfiore(c.codice_istat) or "" if c is not None else ""

        rif = contorni.riferimenti((u.foglio, u.particella, bel(u)) for u in unita if u.sede_id == s.id)
        uscita[s.id] = Ingresso(s.id, lat, lon, rif, mappate.get(s.id, []))
    return uscita


# --------------------------------------------------------------------------- particelle attorno a un punto

def feature(p: contorni.Particella, tab: belfiore.Tabella) -> dict:
    """Particella del WFS come Feature GeoJSON per la pagina (anelli come poligoni separati: il
    primo è l'esterno, gli altri i buchi)."""
    return {"type": "Feature", "id": p.rif,
            "geometry": {"type": "Polygon", "coordinates": p.anelli},
            "properties": {"rif": p.rif, "belfiore": p.comune, "sezione": p.sezione, "foglio": p.foglio, "numero": p.numero,
                           "comune": tab.nome(p.comune) or p.comune}}  # fmt: skip


async def particelle_attorno(client: httpx.AsyncClient, lat: float, lon: float, raggio: float) -> list[contorni.Particella]:
    raggio = max(20.0, min(float(raggio), RAGGIO_MASSIMO))
    return await contorni.scarica(client, contorni.riquadro(lat, lon, raggio))


# --------------------------------------------------------------------------- subalterni scritti a mano

def subalterni(testo: str | None) -> list[str]:
    """«1-5, 8, 12a» → ["1", "2", "3", "4", "5", "8", "12A"]; vuoto → []. ValueError se illeggibile."""
    uscita: list[str] = []
    for parte in re.split(r"[,;\s]+", (testo or "").strip()):
        if not parte:
            continue
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", parte)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if b < a or b - a > MAX_SUBALTERNI:
                raise ValueError(f"intervallo di subalterni non valido: {parte}")
            uscita += [str(i) for i in range(a, b + 1)]
        elif re.fullmatch(r"[0-9A-Za-z]{1,10}", parte):
            uscita.append(parte.lstrip("0").upper() or "0")
        else:
            raise ValueError(f"subalterno non valido: {parte}")
        if len(uscita) > MAX_SUBALTERNI:
            raise ValueError(f"al più {MAX_SUBALTERNI} subalterni per particella")
    return list(dict.fromkeys(uscita))


# --------------------------------------------------------------------------- operazioni

def comune_da_belfiore(bel: str, comuni: dict[int, Comune], tab: belfiore.Tabella) -> Comune | None:
    istat = tab.istat(bel)
    if not istat:
        return None
    return next((c for c in comuni.values() if (c.codice_istat or "").zfill(6) == istat and c.valido_al is None), None) or \
        next((c for c in comuni.values() if (c.codice_istat or "").zfill(6) == istat), None)


def chiave_particella(bel: str | None, foglio, numero) -> tuple:
    return (str(bel or "").upper(), contorni.normalizza_foglio(foglio), contorni.normalizza_numero(numero))


def righe_della_particella(unita: list[Catasto], sede: Sede, comuni: dict[int, Comune], tab: belfiore.Tabella,
                           bel: str, foglio, numero) -> list[Catasto]:
    """Righe valide della tabella catasto della sede con quel comune (Belfiore), foglio e numero; con il
    comune catastale non indicato vale il comune della sede."""
    k = chiave_particella(bel, foglio, numero)
    uscita = []
    for u in unita:
        if u.sede_id != sede.id:
            continue
        c = comuni.get(u.comune_catastale_id or sede.comune_id or 0)
        b = (tab.belfiore(c.codice_istat) or "") if c is not None else ""
        if (contorni.normalizza_foglio(u.foglio), contorni.normalizza_numero(u.particella)) == k[1:] and (not b or b == k[0]):
            uscita.append(u)
    return uscita


def valida_rif(rif: str) -> tuple[str, str, int, str]:
    """(belfiore, sezione, foglio, numero) dal riferimento nazionale AdE; ValueError se non è valido."""
    m = contorni._RIF.match(str(rif or "").strip())
    if not m:
        raise ValueError(f"riferimento catastale non valido: {rif}")
    return m.group(1), m.group(2).strip("_"), int(m.group(3)), contorni.normalizza_numero(m.group(6))


def geometria_valida(g: Any) -> dict | None:
    """Geometria GeoJSON (Polygon/MultiPolygon) dalla pagina, controllata e arrotondata; None se assente."""
    if not isinstance(g, dict) or g.get("type") not in ("Polygon", "MultiPolygon"):
        return None
    poligoni = [g.get("coordinates")] if g["type"] == "Polygon" else g.get("coordinates")
    uscita = []
    vertici = 0
    for poli in poligoni or []:
        anelli = []
        for anello in poli or []:
            pt = []
            for v in anello or []:
                x, y = float(v[0]), float(v[1])
                if not (6 <= x <= 19 and 35 <= y <= 48):
                    raise ValueError("geometria fuori dall'Italia")
                pt.append([round(x, 7), round(y, 7)])
            vertici += len(pt)
            if len(pt) >= 4:
                anelli.append(pt)
        if anelli:
            uscita.append(anelli)
    if vertici > 50_000:
        raise ValueError("geometria troppo grande")
    return {"type": "MultiPolygon", "coordinates": uscita} if uscita else None
