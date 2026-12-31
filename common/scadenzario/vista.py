"""Che cosa vede un utente: le scadenze raccolte, con responsabile e rinvio, solo dove ha «Mostra» sulla scheda. Funzioni pure tranne [carica]."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select

from common import collegamenti
from common import gruppi as G
from common.models import Ruolo, Struttura, User
from common.scadenzario.base import Scadenza
from common.scadenzario.modelli import LIBERE, Libera, Seguito

VISTE = ("scadute", "7", "30", "90", "180")
_ETICHETTE = {k: e for k, e, _ in G.VOCI_MENU}


@dataclass(frozen=True)
class Chi:
    """L'utente che guarda: i suoi permessi e la sua e-mail."""

    id: str
    email: str
    voci: Mapping[str, str]
    admin: bool = False

    def permesso(self, voce: str | None) -> str:
        return G.USA if self.admin else self.voci.get(voce or "", G.INATTIVO)

    def vede(self, voce: str | None) -> bool:
        return G.basta(self.permesso(voce), G.MOSTRA)

    def usa(self, voce: str | None) -> bool:
        return G.basta(self.permesso(voce), G.USA)

    @property
    def scrive(self) -> bool:
        """Chi ha «Usa» su almeno una scheda può scrivere scadenze sue (non i Visitatori)."""
        return self.admin or G.USA in self.voci.values()


def norm(email: str | None) -> str:
    return (email or "").strip().lower()


async def chi(sessione, u: User) -> Chi:
    _, voci = await G.voci_utente(sessione, u)
    return Chi(u.id, norm(u.email), voci, Ruolo.ADMIN in (u.ruoli or []))


@dataclass
class Contorno:
    """Ciò che si legge dal database a ogni richiesta (poche righe): seguiti, scadenze libere, persone."""

    seguiti: dict[tuple[str, str], Seguito]
    libere: list[Libera]
    persone: dict[str, User]


async def carica(sessione, ente_id: str, *, chiuse: bool = False) -> Contorno:
    seguiti = (await sessione.scalars(select(Seguito).where(Seguito.ente_id == ente_id))).all()
    q = select(Libera).where(Libera.ente_id == ente_id, Libera.chiusa_il.is_not(None) if chiuse else Libera.chiusa_il.is_(None))
    libere = list((await sessione.scalars(q.order_by(Libera.data))).all())
    persone = (await sessione.scalars(select(User).where(User.ente_id == ente_id))).all()
    return Contorno({(x.fonte, x.chiave): x for x in seguiti}, libere, {u.id: u for u in persone})


def nome(u: User | None) -> str | None:
    return (u.nome_completo or u.username) if u is not None else None


def _percorso(r: Scadenza) -> tuple[str | None, str]:
    """(indirizzo, «Voce → Scheda»)."""
    voce = r.voce.split(".")[0]
    schede = r.percorso or ((_ETICHETTE[r.voce],) if "." in r.voce and r.voce in _ETICHETTE else ())
    dove = " → ".join([_ETICHETTE.get(voce, voce), *schede])
    try:
        return collegamenti.percorso(voce, *schede, id=r.id), dove
    except ValueError:  # una scheda rinominata: si apre la voce
        return (collegamenti.percorso(voce) if voce in G.PRINCIPALI else None), dove


def _libera(x: Libera) -> Scadenza:
    return Scadenza(LIBERE, x.id, x.data, x.titolo, x.voce or "home", x.oggetto or "", x.dettaglio or "", peso=x.peso)


def componi(righe: Iterable[Scadenza], c: Contorno, chi_: Chi, oggi: date | None = None) -> list[dict[str, Any]]:
    """Le righe che [chi_] può vedere, dalla più vecchia. `giorni` e `data` sono sempre quelli veri: un rinvio si aggiunge, non li cambia."""
    oggi = oggi or date.today()
    per_email = {norm(u.email): u for u in c.persone.values() if u.email and u.attivo}
    out = []
    for r, x in (*((r, None) for r in righe), *((_libera(x), x) for x in c.libere)):
        s = c.seguiti.get((r.fonte, r.chiave))
        assegnato = c.persone.get(s.responsabile_id) if s and s.responsabile_id else None
        sostituto = c.persone.get(s.sostituto_id) if s and s.sostituto_id else None
        del_modulo = per_email.get(norm(r.responsabile))
        responsabile = assegnato or del_modulo or (c.persone.get(x.creata_da_id) if x is not None else None)  # di una scritta a mano: chi l'ha scritta
        persone = {u.id for u in (responsabile, sostituto) if u is not None}
        autore = x is not None and x.creata_da_id == chi_.id
        if x is not None:
            visibile = chi_.admin or autore or chi_.id in persone or (bool(x.voce) and chi_.vede(x.voce))
            modifica = chi_.admin or autore or chi_.id in persone or (bool(x.voce) and chi_.usa(x.voce))
        else:
            visibile, modifica = chi_.vede(r.voce), chi_.usa(r.voce)
        if not visibile:
            continue
        percorso, dove = (None, "Scritta a mano") if x is not None and not x.voce else _percorso(r)
        voce = r.voce.split(".")[0]
        rinvio = None
        if s and s.rinviata_al and s.rinvio_data == r.data:
            rinvio = {"al": s.rinviata_al, "motivo": s.rinvio_motivo, "da": s.rinvio_da, "attivo": s.rinviata_al > oggi}
        out.append({
            "fonte": r.fonte, "chiave": r.chiave, "data": r.data, "giorni": (r.data - oggi).days, "titolo": r.titolo, "oggetto": r.oggetto, "dettaglio": r.dettaglio,
            "voce": x.voce if x is not None else r.voce, "area": "Scritte a mano" if x is not None and not x.voce else _ETICHETTE.get(voce, voce), "dove": dove, "percorso": percorso,
            "peso": r.peso, "contratto_id": r.contratto_id, "sede_id": r.sede_id, "libera": x is not None, "modificabile": modifica,
            "responsabile_id": responsabile.id if responsabile else None, "responsabile": nome(responsabile) or r.responsabile, "dal_modulo": assegnato is None and bool(r.responsabile),
            "sostituto_id": sostituto.id if sostituto else None, "sostituto": nome(sostituto), "mia": chi_.id in persone, "rinvio": rinvio,
            "chiusa_il": x.chiusa_il if x is not None else None, "chiusa_da": x.chiusa_da if x is not None else None, "chiusura_nota": x.chiusura_nota if x is not None else None,
        })  # fmt: skip
    return sorted(out, key=lambda r: (r["data"], r["area"], r["titolo"], r["oggetto"]))


def nella_vista(r: Mapping[str, Any], vista: str) -> bool:
    """«Scadute» a parte; le altre sono «entro N giorni» da oggi compreso."""
    return r["giorni"] < 0 if vista == "scadute" else 0 <= r["giorni"] <= int(vista)


def conti(righe: list[dict[str, Any]]) -> dict[str, int]:
    return {v: sum(nella_vista(r, v) for r in righe) for v in VISTE}


def filtra(righe: list[dict[str, Any]], *, mie: bool = False, area: str = "", q: str = "", senza_rinviate: bool = False) -> list[dict[str, Any]]:
    parole = q.lower().split()[:6]

    def tiene(r: dict[str, Any]) -> bool:
        if mie and not r["mia"] or area and r["area"] != area or senza_rinviate and r["rinvio"] and r["rinvio"]["attivo"]:
            return False
        testo = " ".join(str(r[k] or "") for k in ("titolo", "oggetto", "dettaglio", "responsabile", "sostituto", "dove")).lower() if parole else ""
        return all(p in testo for p in parole)

    return [r for r in righe if tiene(r)]


# --------------------------------------------------------------------------- responsabile della struttura (solleciti)

_TITOLI = {"dott", "dottssa", "ing", "arch", "geom", "avv", "sig", "sigra", "per", "ind", "dr", "prof", "ssa", "ra"}


def _parole(t: str | None) -> frozenset[str]:
    return frozenset(p for p in "".join(x if x.isalpha() or x == "'" else " " for x in (t or "").lower()).split() if p not in _TITOLI)


def capo(u: User | None, strutture: Mapping[str, Struttura], persone: Iterable[User]) -> User | None:
    """L'utente di AURA che è responsabile della struttura di [u], cercato per nome e cognome, risalendo se la struttura non ne ha uno
    riconosciuto. None se non si trova, è ambiguo o è [u] stesso."""
    s, visti = strutture.get(u.struttura_id or "") if u is not None else None, set()
    persone = [p for p in persone if p.attivo and p.email]
    while s is not None and s.id not in visti:
        visti.add(s.id)
        cercate = _parole(s.responsabile)
        trovati = [p for p in persone if len(cercate) > 1 and _parole(p.nome_completo) == cercate]
        if len(trovati) == 1 and trovati[0].id != u.id:
            return trovati[0]
        s = strutture.get(s.padre_id or "")
    return None
