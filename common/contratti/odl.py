"""Nome e riconoscimento degli ordini di lavoro (OdL) – funzioni pure, senza database.

Decisioni dell'utente del 19/12/2026 (progettazione/aura_contratti.md, «Ordini di lavoro al posto
degli interventi»):

- l'OdL è l'unico oggetto per gli incarichi dentro un contratto (gli interventi di Bitrix24 sono
  superati e diventano OdL); ogni OdL ha importo, inizio e fine dei lavori;
- nome: `<codice del contratto> OdL NN`, es. «AQ03CA04 OdL 02» (OdL 02 del CA04 dell'AQ03: il numero
  del CA si ripete in ogni AQ, ogni AQ ha il suo CA01 con il suo OdL 01), «26L05 OdL 01»;
- AURA riconosce come lo stesso OdL le varianti con o senza zeri (AQ3CA4 OdL 2), con il trattino o
  senza spazio (AQ03CA04-OdL02, il formato usato fino al 18/12), «OdL 4.02», «04.02», «4.2» (CA04
  OdL 02 dentro un accordo quadro o un suo applicativo), «OdL 02» da solo dentro il contratto aperto;
  se il riferimento è ambiguo (lo stesso CA in più AQ) lo segnala invece di indovinare.

Uso tipico:

    r = riconosci_odl("OdL 4.2", contesto="AQ03")      # Risoluzione(codice="AQ03CA04", numero=2, ...)
    r.nome                                              # "AQ03CA04 OdL 02"
    trova_odl("vedi AQ3CA4-OdL2 e l'OdL 5")             # riferimenti nel testo libero
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

# --- codici dei contratti --------------------------------------------------------------------

# forme tolleranti dei codici (zeri facoltativi); l'ordine conta: prima il CA (che contiene l'AQ)
_CODICE = (
    r"(?:AQ0*(?P<aq>\d{1,2})[-_ ]?CA0*(?P<ca>\d{1,2})"
    r"|AQ0*(?P<aq_solo>\d{1,2})"
    r"|CA0*(?P<ca_solo>\d{1,2})"
    r"|GS0*(?P<gs>\d{1,2})"
    r"|(?P<anno>\d{2})(?P<lettera>[FLISEPORAG])0*(?P<prog>\d{1,3}))"
)
_CODICE_RE = re.compile(rf"^{_CODICE}$", re.I)


def _due(n: int | str) -> str:
    return f"{int(n):02d}"


def _codice_da_gruppi(g: dict) -> tuple[str | None, int | None]:
    """(codice canonico, numero del CA senza AQ) dai gruppi di _CODICE."""
    if g.get("aq") is not None:
        return f"AQ{_due(g['aq'])}CA{_due(g['ca'])}", None
    if g.get("aq_solo") is not None:
        return f"AQ{_due(g['aq_solo'])}", None
    if g.get("ca_solo") is not None:
        return None, int(g["ca_solo"])
    if g.get("gs") is not None:
        return f"GS{_due(g['gs'])}", None
    if g.get("anno") is not None:
        return f"{g['anno']}{g['lettera'].upper()}{_due(g['prog'])}", None
    return None, None


def normalizza_codice(codice: str | None) -> str | None:
    """Codice del contratto nella forma dell'archivio: «aq3ca4» → «AQ03CA04», «AQ3 CA4» →
    «AQ03CA04», «26l5» → «26L05», «gs4» → «GS04»; None se non è un codice di contratto (anche un
    «CA04» senza l'accordo quadro, che da solo non identifica il contratto)."""
    m = _CODICE_RE.match((codice or "").strip())
    if not m:
        return None
    return _codice_da_gruppi(m.groupdict())[0]


def e_accordo_quadro(codice: str | None) -> bool:
    return bool(re.fullmatch(r"AQ\d{2}", codice or ""))


def e_applicativo(codice: str | None) -> bool:
    return bool(re.fullmatch(r"AQ\d{2}CA\d{2}", codice or ""))


def accordo_quadro_di(codice: str | None) -> str | None:
    """«AQ03» per «AQ03» e per «AQ03CA04», None per gli altri codici."""
    return codice[:4] if codice and (e_accordo_quadro(codice) or e_applicativo(codice)) else None


# --- nome e cartella ---------------------------------------------------------------------------


def nome_odl(codice_contratto: str | None, numero: int) -> str:
    """«AQ03CA04 OdL 02», «26L05 OdL 01»; senza codice del contratto «OdL 02». Il codice si
    normalizza se è riconoscibile (AQ3CA4 → AQ03CA04), altrimenti resta com'è."""
    codice = normalizza_codice(codice_contratto) or (codice_contratto or "").strip()
    return f"{codice} OdL {_due(numero)}" if codice else f"OdL {_due(numero)}"


def cartella_odl(numero: int) -> str:
    """Sottocartella dell'OdL dentro la cartella di fase della contabilità (49_Contab): «OdL 02».
    Solo per gli OdL con contabilità propria (non nei contratti applicativi)."""
    return f"OdL {_due(numero)}"


_CARTELLA_RE = re.compile(r"^\s*O\.?d\.?L\.?[\s_-]*(?:n\.?\s*)?0*(\d{1,3})(?!\d)", re.I)


def numero_da_cartella(nome: str | None) -> int | None:
    """Numero dell'OdL dal nome di una sottocartella («OdL 02», «OdL2», «odl_02 caldaia» → 2), None
    se il nome non comincia con un OdL."""
    m = _CARTELLA_RE.match(nome or "")
    return int(m.group(1)) if m and int(m.group(1)) > 0 else None


# --- riconoscimento -----------------------------------------------------------------------------

# parola che introduce l'OdL: OdL, O.d.L., ordine di lavoro (anche «ordine lavoro»)
_PAROLA = r"(?:O\.?d\.?L\.?|ordine\s+(?:di\s+)?lavoro)"
_N = r"(?:\s*(?:n\.?|nr\.?|num\.?|numero|n°)\s*)?"
# numero: «4.02» (CA.OdL) oppure «02»
_NUMERO = r"(?:0*(?P<ca_punto>\d{1,2})\s*[.]\s*0*(?P<odl_punto>\d{1,3})|0*(?P<odl>\d{1,3}))(?![\d.]*\d)"

# nel testo libero serve la parola OdL (un «4.02» qualunque può essere una data o un importo)
_TESTO_RE = re.compile(rf"(?<![A-Za-z0-9])(?:{_CODICE}[\s_-]*)?{_PAROLA}{_N}[\s_-]*{_NUMERO}", re.I)
# riferimento da solo (campo di ricerca, risposta dell'utente): anche «4.02», «04.02», «02»
# (dopo il codice serve un separatore o la parola OdL: «26L05» da solo è un contratto, non l'OdL 5 del 26L0)
_INTERO_RE = re.compile(rf"^\s*(?:{_CODICE}(?:[\s_-]+|(?={_PAROLA})))?(?:{_PAROLA}{_N})?[\s_-]*{_NUMERO}\s*$", re.I)


@dataclass(frozen=True)
class RiferimentoOdl:
    """Un riferimento a un OdL così come è scritto: `contratto` è il codice canonico se scritto
    (anche solo l'accordo quadro, «AQ03»), `ca` il numero del contratto applicativo se scritto senza
    l'accordo quadro («4.02», «CA4 OdL 2»), `numero` il numero dell'OdL."""

    numero: int
    contratto: str | None = None
    ca: int | None = None
    testo: str = ""
    inizio: int = 0
    fine: int = 0


def _riferimento(m: re.Match) -> RiferimentoOdl | None:
    g = m.groupdict()
    contratto, ca = _codice_da_gruppi(g)
    if g.get("odl_punto") is not None:
        ca, numero = int(g["ca_punto"]), int(g["odl_punto"])
        if e_applicativo(contratto):  # «AQ03CA07 OdL 4.02»: vale il CA scritto nel numero
            contratto = accordo_quadro_di(contratto)
    else:
        numero = int(g["odl"])
    if numero < 1 or (ca is not None and ca < 1):
        return None
    if e_accordo_quadro(contratto) and ca is not None:
        contratto, ca = f"{contratto}CA{_due(ca)}", None
    return RiferimentoOdl(numero=numero, contratto=contratto, ca=ca, testo=m.group(0).strip(),
                          inizio=m.start(), fine=m.end())  # fmt: skip


def trova_odl(testo: str | None) -> list[RiferimentoOdl]:
    """Riferimenti agli OdL nel testo libero (nomi di file e cartelle, testi degli atti, domande):
    servono la parola «OdL» (o «ordine di lavoro») e il numero, con o senza il codice del contratto
    davanti: «AQ03CA04 OdL 02», «AQ3CA4-OdL2», «26L05_OdL01», «OdL 4.02», «ordine di lavoro n. 3»."""
    out = []
    for m in _TESTO_RE.finditer(testo or ""):
        r = _riferimento(m)
        if r is not None:
            out.append(r)
    return out


def interpreta_odl(testo: str | None) -> RiferimentoOdl | None:
    """Un riferimento scritto da solo (campo di ricerca, risposta dell'utente): oltre alle forme di
    `trova_odl` anche senza la parola OdL, «4.02», «04.02», «4.2», «02»; None se non è un OdL."""
    m = _INTERO_RE.match(testo or "")
    return _riferimento(m) if m else None


@dataclass
class Risoluzione:
    """Esito del riconoscimento: `codice` del contratto e `numero` dell'OdL se identificato; se no
    `motivo` (da mostrare all'utente) e, se ambiguo, i `candidati` (codici dei contratti possibili)."""

    codice: str | None
    numero: int | None
    motivo: str | None = None
    candidati: list[str] = field(default_factory=list)

    @property
    def identificato(self) -> bool:
        return self.codice is not None and self.numero is not None and not self.candidati

    @property
    def ambiguo(self) -> bool:
        return len(self.candidati) > 1

    @property
    def nome(self) -> str | None:
        return nome_odl(self.codice, self.numero) if self.identificato else None

    def come_dict(self) -> dict:
        return {"codice": self.codice, "numero": self.numero, "nome": self.nome, "identificato": self.identificato,
                "ambiguo": self.ambiguo, "candidati": self.candidati, "motivo": self.motivo}  # fmt: skip


def risolvi(rif: RiferimentoOdl, contesto: str | None = None, contratti: Iterable[str] = ()) -> Risoluzione:
    """Il contratto dell'OdL: quello scritto; altrimenti dal `contesto` (codice del contratto aperto:
    un accordo quadro o un suo applicativo per «4.02», qualunque contratto che non sia un AQ per «OdL 02»);
    per «4.02» senza contesto, tra i `contratti` conosciuti (codici) se il CA è uno solo. Non indovina:
    se più accordi quadro hanno quel CA, restituisce i candidati e il motivo."""
    ctx = normalizza_codice(contesto) if contesto else None
    numero = rif.numero
    if rif.contratto is not None and not e_accordo_quadro(rif.contratto):
        return Risoluzione(rif.contratto, numero)
    if rif.contratto is not None:  # solo l'accordo quadro, senza il CA
        return Risoluzione(None, numero, f"L'accordo quadro {rif.contratto} non ha ordini di lavoro: indicare "
                                         f"il contratto applicativo (es. {rif.contratto}CA01 OdL {_due(numero)} o OdL 1.{_due(numero)})")
    if rif.ca is not None:
        aq = accordo_quadro_di(ctx)
        if aq is not None:
            return Risoluzione(f"{aq}CA{_due(rif.ca)}", numero)
        finale = f"CA{_due(rif.ca)}"
        possibili = sorted({c for c in (normalizza_codice(x) for x in contratti) if e_applicativo(c) and c.endswith(finale)})
        if len(possibili) == 1:
            return Risoluzione(possibili[0], numero)
        if possibili:
            return Risoluzione(None, numero, f"Il {finale} c'è in più accordi quadro ({', '.join(possibili)}): "
                                             f"indicare l'accordo quadro (es. {possibili[0]} OdL {_due(numero)})", possibili)
        return Risoluzione(None, numero, f"Nessun contratto applicativo {finale} conosciuto: indicare l'accordo quadro")
    if ctx is not None and not e_accordo_quadro(ctx):
        return Risoluzione(ctx, numero)
    if ctx is not None:
        return Risoluzione(None, numero, f"Dentro l'accordo quadro {ctx} indicare anche il contratto applicativo "
                                         f"(es. OdL 1.{_due(numero)} per il {ctx}CA01)")
    return Risoluzione(None, numero, "Indicare il contratto dell'ordine di lavoro (es. 26L05 OdL 01)")


def riconosci_odl(testo: str | None, contesto: str | None = None, contratti: Iterable[str] = ()) -> Risoluzione | None:
    """Riferimento scritto da solo (vedi `interpreta_odl`) risolto con `risolvi`; None se non è un OdL."""
    rif = interpreta_odl(testo)
    return risolvi(rif, contesto, contratti) if rif is not None else None


def chiave_odl(testo: str | None, contesto: str | None = None, contratti: Iterable[str] = ()) -> tuple[str, int] | None:
    """(codice del contratto, numero) dell'OdL se identificato senza ambiguità: due scritture dello
    stesso OdL hanno la stessa chiave («AQ3CA4 OdL 2», «AQ03CA04-OdL02», «OdL 4.2» nell'AQ03)."""
    r = riconosci_odl(testo, contesto, contratti)
    return (r.codice, r.numero) if r is not None and r.identificato else None


def stesso_odl(a: str | None, b: str | None, contesto: str | None = None) -> bool:
    ka, kb = chiave_odl(a, contesto), chiave_odl(b, contesto)
    return ka is not None and ka == kb
