"""BIM → Configurazione → Aggiornamenti: versioni della libreria aperta di That Open (24/12/2026, migrazione 0212).

La libreria (MIT) è un componente esterno del servizio `bim`, preso da npm con la versione esatta. Qui si confrontano le
versioni **installate**, dichiarate dal servizio (`GET {BIM_URL}/versione`), con le ultime **stabili** del registro npm e
si dice se la versione nuova va d'accordo con gli altri pacchetti (peerDependencies e dependencies). L'aggiornamento NON è
automatico: lo fa un amministratore del server con `bim/aggiorna.sh`, che prova prima di sostituire.

    stato(db)      ciò che si sa dall'ultimo controllo, senza rete (GET  /api/v1/bim/configurazione/aggiornamenti)
    controlla(db)  controlla adesso, salva (commit) e restituisce lo stato (POST …/aggiornamenti/controlla)

Se il servizio o il registro non rispondono i dati di prima restano, con l'errore in `errore`: nessuna versione si
inventa e il worker (worker/src/bim_aggiornamenti.py) non manda e-mail.

three fa eccezione: esce ogni mese e That Open la segue in ritardo, anche se i suoi vincoli dicono «>=0.182.0» (a dicembre
2026 components-front 3.6.2 non si costruisce con three 0.188.0). Per three la versione «disponibile» è quindi quella con
cui That Open prova la libreria (devDependencies di components-front); se ce n'è una più recente si dice, senza proporla.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy import JSON, Date, DateTime, SmallInteger, String, Text, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base

log = logging.getLogger("aura.bim.aggiornamenti")

REGISTRO = "https://registry.npmjs.org"
# three-mesh-bvh non c'è apposta: @thatopen/components ne fissa la versione esatta, non si aggiorna da solo
PACCHETTI = ("@thatopen/components", "@thatopen/components-front", "@thatopen/fragments", "web-ifc", "three")
GUIDA = "@thatopen/components-front"  # il pacchetto da cui si ricava la versione provata di three
TEMPO_SERVIZIO, TEMPO_REGISTRO = 8.0, 30.0
RIGA = 1  # bim_controllo_versioni ha una riga sola

# i test sostituiscono il trasporto HTTP (httpx.MockTransport)
_TRASPORTO: httpx.AsyncBaseTransport | None = None


class VersioneLibreria(Base):
    __tablename__ = "bim_versioni_libreria"

    pacchetto: Mapped[str] = mapped_column(String(100), primary_key=True)
    installata: Mapped[str | None] = mapped_column(String(40))
    disponibile: Mapped[str | None] = mapped_column(String(40))
    pubblicata_il: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str | None] = mapped_column(String(300))
    compatibilita: Mapped[dict | None] = mapped_column(JSON)
    controllata_il: Mapped[datetime | None] = mapped_column(DateTime)
    avvisata: Mapped[str | None] = mapped_column(String(40))
    avvisata_il: Mapped[datetime | None] = mapped_column(DateTime)


class ControlloVersioni(Base):
    __tablename__ = "bim_controllo_versioni"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    controllato_il: Mapped[datetime | None] = mapped_column(DateTime)
    riuscito_il: Mapped[datetime | None] = mapped_column(DateTime)
    errore: Mapped[str | None] = mapped_column(Text)
    settimana: Mapped[datetime | None] = mapped_column(Date)


# --- versioni (semver di npm, quanto basta alle dipendenze di questi pacchetti) ---------------------------

_VERSIONE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")
_PARZIALE = re.compile(r"^v?(\d+|[xX*])?(?:\.(\d+|[xX*]))?(?:\.(\d+|[xX*]))?(?:-([0-9A-Za-z.-]+))?(?:\+\S+)?$")
_OPERATORE = re.compile(r"(>=|<=|>|<|=|~>|~|\^)\s+")
_FINE = (1,)  # una versione definitiva viene dopo le sue anteprime


def chiave(versione: str | None) -> tuple | None:
    """Chiave di ordinamento di una versione, None se non è una versione semver."""
    m = _VERSIONE.match((versione or "").strip())
    if not m:
        return None
    pre = _FINE if m[4] is None else (0, tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in m[4].split(".")))
    return int(m[1]), int(m[2]), int(m[3]), pre


def anteprima(versione: str) -> bool:
    k = chiave(versione)
    return k is None or k[3] != _FINE


def piu_nuova(a: str | None, b: str | None) -> bool:
    """True se `a` è più nuova di `b`; False se una delle due manca o non si legge."""
    ka, kb = chiave(a), chiave(b)
    return ka is not None and kb is not None and ka > kb


def _limiti(pezzo: str) -> list[tuple[str, tuple]]:
    """Un comparatore (^3.6.0, ~3.6, >=1, 3.x) come limiti elementari >= e <."""
    m = re.match(r"^(>=|<=|>|<|=|~>|~|\^)?(.*)$", pezzo)
    op, resto = m[1] or "", m[2].strip()
    p = _PARZIALE.match(resto)
    if p is None:
        raise ValueError(f"intervallo non riconosciuto: {pezzo}")
    n = [int(x) if x is not None and x.isdigit() else None for x in (p[1], p[2], p[3])]
    if n[0] is None:
        return [] if op in ("", "=", ">=", "<=", "^", "~", "~>") else [("<", (0, 0, 0, (0, ())))]
    if n[1] is None:
        n[2] = None
    base = tuple(x or 0 for x in n)
    minimo = (chiave(f"{base[0]}.{base[1]}.{base[2]}-{p[4]}") if p[4] and n[2] is not None else (*base, _FINE))

    def sotto(*v: int) -> tuple:  # prima di v, anteprime di v comprese
        return (*v, (0, ()))

    dopo_parziale = (base[0] + 1, 0, 0) if n[1] is None else (base[0], base[1] + 1, 0)
    if op == "^":
        if base[0] or n[1] is None:
            alto = (base[0] + 1, 0, 0)
        elif base[1] or n[2] is None:
            alto = (0, base[1] + 1, 0)
        else:
            alto = (0, 0, base[2] + 1)
        return [(">=", minimo), ("<", sotto(*alto))]
    if op in ("~", "~>"):
        return [(">=", minimo), ("<", sotto(*dopo_parziale))]
    if n[2] is None:  # 3, 3.6, >=3, <3.7, >3.6, <=3
        return {"": [(">=", minimo), ("<", sotto(*dopo_parziale))], "=": [(">=", minimo), ("<", sotto(*dopo_parziale))],
                ">=": [(">=", minimo)], "<": [("<", sotto(*base))], ">": [(">=", (*dopo_parziale, _FINE))],
                "<=": [("<", sotto(*dopo_parziale))]}[op]  # fmt: skip
    return [(op or "=", minimo)]


def soddisfa(versione: str, intervallo: str) -> bool:
    """La versione rientra nell'intervallo di npm (^ ~ >= < || spazi, x, a - b). ValueError se non si legge."""
    k = chiave(versione)
    if k is None:
        raise ValueError(f"versione non riconosciuta: {versione}")
    confronti = {">=": lambda x: k >= x, "<=": lambda x: k <= x, ">": lambda x: k > x, "<": lambda x: k < x,
                 "=": lambda x: k == x}  # fmt: skip
    for alternativa in intervallo.split("||"):
        testo = re.sub(r"(\S+)\s+-\s+(\S+)", r">=\1 <=\2", alternativa.strip())
        pezzi = _OPERATORE.sub(r"\1", testo).split()
        if all(confronti[op](limite) for p in pezzi for op, limite in _limiti(p)):
            return True
    return False


# --- compatibilità --------------------------------------------------------------------------------------


def _vincoli(pacchetto: str, versione: str, metadati: dict[str, dict]) -> dict[str, str]:
    """Le dipendenze della versione verso gli altri pacchetti controllati (peer e dirette)."""
    v = (metadati.get(pacchetto) or {}).get(versione) or {}
    return {n: r for campo in ("dependencies", "peerDependencies") for n, r in (v.get(campo) or {}).items()
            if n in PACCHETTI}  # fmt: skip


def _conflitti(insieme: dict[str, str], metadati: dict[str, dict], di: str) -> list[tuple[str, str, str]]:
    """Coppie (chi, chiede cosa, intervallo) non soddisfatte nell'insieme di versioni e che riguardano `di`."""
    trovati = []
    for chi, versione in insieme.items():
        for cosa, intervallo in _vincoli(chi, versione, metadati).items():
            if cosa not in insieme or di not in (chi, cosa):
                continue
            try:
                buono = soddisfa(insieme[cosa], intervallo)
            except ValueError as e:
                log.warning("Vincolo di %s su %s non valutato: %s", chi, cosa, e)
                buono = False  # nel dubbio si segnala
            if not buono:
                trovati.append((chi, cosa, intervallo))
    return trovati


def compatibilita(installate: dict[str, str], disponibili: dict[str, str], metadati: dict[str, dict]) -> dict[str, dict]:
    """Per ogni pacchetto con una versione nuova: `incompatibile` = vincoli non rispettati anche aggiornando tutto;
    `insieme` = pacchetti da aggiornare con lui (da solo non va, con gli altri sì)."""
    tutte = {p: disponibili[p] if piu_nuova(disponibili.get(p), v) else v for p, v in installate.items()}
    esito = {}
    for p, nuova in tutte.items():
        if nuova == installate[p]:
            continue
        da_solo = _conflitti({**installate, p: nuova}, metadati, p)
        restano = _conflitti(tutte, metadati, p)
        altri = {x for c in da_solo if c not in restano for x in c[:2]} - {p}
        esito[p] = {
            "incompatibile": [f"{chi} {tutte[chi]} richiede {cosa} {intervallo} (disponibile {tutte[cosa]})"
                              for chi, cosa, intervallo in restano],
            "insieme": sorted(x for x in altri if tutte[x] != installate[x]),
        }  # fmt: skip
    return esito


# --- letture dalla rete ---------------------------------------------------------------------------------


def url_servizio() -> str:
    return (os.environ.get("BIM_URL") or "").strip().rstrip("/")


async def versioni_installate() -> dict[str, str]:
    """Le versioni dichiarate dal servizio `bim`. Il servizio è sulla rete interna: niente proxy aziendale."""
    async with httpx.AsyncClient(timeout=TEMPO_SERVIZIO, transport=_TRASPORTO, trust_env=False) as http:
        r = await http.get(f"{url_servizio()}/versione")
        r.raise_for_status()
        dati = r.json()
    componenti = dati.get("componenti") if isinstance(dati, dict) else None
    trovate = {p: str(v) for p, v in (componenti or {}).items() if p in PACCHETTI and chiave(str(v))}
    if not trovate:
        raise ValueError("la risposta non contiene le versioni dei componenti")
    return trovate


def _ultima_stabile(dati: dict) -> str | None:
    """dist-tags.latest se è una versione stabile, altrimenti la più alta stabile e non ritirata."""
    versioni = dati.get("versions") or {}
    ultima = (dati.get("dist-tags") or {}).get("latest")
    if ultima in versioni and not anteprima(ultima):
        return ultima
    stabili = [v for v, d in versioni.items() if not anteprima(v) and not (d or {}).get("deprecated")]
    return max(stabili, key=chiave, default=None)


def _note(pacchetto: str, versione: str, dati: dict) -> str:
    """Note di rilascio del repository dichiarato nel registro (That Open le scrive in CHANGELOG.md, tranne web-ifc);
    altrimenti la pagina del pacchetto su npm."""
    repo = (dati["versions"].get(versione) or {}).get("repository") or dati.get("repository") or {}
    indirizzo = repo.get("url", "") if isinstance(repo, dict) else str(repo)
    if m := re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[#/].*)?$", indirizzo):
        con_changelog = m[1].lower() == "thatopen" and m[2] != "engine_web-ifc"
        return f"https://github.com/{m[1]}/{m[2]}/{'blob/main/CHANGELOG.md' if con_changelog else 'releases'}"
    return f"https://www.npmjs.com/package/{pacchetto}/v/{versione}"


def _data(testo: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat((testo or "").replace("Z", "+00:00")).astimezone(timezone.utc).replace(
            tzinfo=None, microsecond=0)  # fmt: skip
    except ValueError:
        return None


def _scheda(pacchetto: str, versione: str, dati: dict) -> dict:
    return {"disponibile": versione, "pubblicata_il": _data((dati.get("time") or {}).get(versione)),
            "note": _note(pacchetto, versione, dati)[:300], "versioni": dati["versions"], "dati": dati}  # fmt: skip


def three_provata(registro: dict[str, dict]) -> str | None:
    """Mette come disponibile la three provata da That Open; restituisce l'avviso se ne esiste una più recente."""
    if GUIDA not in registro or "three" not in registro:
        return None
    guida, three = registro[GUIDA], registro["three"]
    provata = (guida["versioni"][guida["disponibile"]].get("devDependencies") or {}).get("three")
    if provata not in three["versioni"] or anteprima(provata) or not piu_nuova(three["disponibile"], provata):
        return None
    avviso = (f"three {three['disponibile']} è uscita, ma {GUIDA} {guida['disponibile']} è provata con three {provata}: "
              "conviene aspettare")  # fmt: skip
    registro["three"] = _scheda("three", provata, three["dati"])
    return avviso


async def dal_registro(pacchetti: tuple[str, ...] = PACCHETTI) -> tuple[dict[str, dict], list[str]]:
    """({pacchetto: {disponibile, pubblicata_il, note, versioni}}, errori)."""
    async with httpx.AsyncClient(timeout=TEMPO_REGISTRO, transport=_TRASPORTO, follow_redirects=True) as http:

        async def leggi(p: str) -> dict:
            r = await http.get(f"{REGISTRO}/{quote(p, safe='@')}", headers={"Accept": "application/json"})
            r.raise_for_status()
            dati = r.json()
            ultima = _ultima_stabile(dati)
            if ultima is None:
                raise ValueError("nessuna versione stabile nella risposta")
            return _scheda(p, ultima, dati)

        risposte = await asyncio.gather(*(leggi(p) for p in pacchetti), return_exceptions=True)
    trovati, errori = {}, []
    for p, r in zip(pacchetti, risposte):
        if isinstance(r, Exception):
            errori.append(f"{p}: {_motivo(r)}")
        elif isinstance(r, BaseException):
            raise r
        else:
            trovati[p] = r
    return trovati, errori


def _motivo(e: Exception) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}"
    if isinstance(e, httpx.TimeoutException):
        return "nessuna risposta in tempo"
    if isinstance(e, httpx.HTTPError):
        return f"non raggiungibile ({type(e).__name__})"
    return f"risposta non valida ({str(e)[:120] or type(e).__name__})"


# --- controllo e stato ----------------------------------------------------------------------------------


async def riga_controllo(db: AsyncSession) -> ControlloVersioni:
    riga = await db.get(ControlloVersioni, RIGA)
    if riga is None:
        riga = ControlloVersioni(id=RIGA)
        db.add(riga)
        await db.flush()
    return riga


async def controlla(db: AsyncSession, adesso: datetime | None = None) -> dict[str, Any]:
    """Controlla adesso, salva (con il commit) e restituisce lo [stato]. Non solleva errori di rete: stanno in `errore`."""
    if not url_servizio():
        return await stato(db)
    errori: list[str] = []

    async def installate_() -> dict[str, str]:
        try:
            return await versioni_installate()
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as e:
            errori.append(f"Servizio BIM: {_motivo(e)}")
            return {}

    installate, (registro, errori_registro) = await asyncio.gather(installate_(), dal_registro())
    if errori_registro:
        errori.append("Registro npm: " + "; ".join(errori_registro))
    avviso_three = three_provata(registro)
    adesso = (adesso or datetime.now()).replace(microsecond=0)
    righe = {r.pacchetto: r for r in await db.scalars(select(VersioneLibreria))}
    for p in PACCHETTI:
        if p not in righe and (p in installate or p in registro):
            righe[p] = VersioneLibreria(pacchetto=p)
            db.add(righe[p])
        if (r := righe.get(p)) is None:
            continue
        if installate:  # il servizio ha risposto: un pacchetto che non dichiara non è più installato
            r.installata = installate.get(p)
        if p in registro:
            r.disponibile, r.pubblicata_il = registro[p]["disponibile"], registro[p]["pubblicata_il"]
            r.note, r.controllata_il = registro[p]["note"], adesso
    if not errori:  # la compatibilità si valuta solo con tutti i dati
        esito = compatibilita(installate, {p: d["disponibile"] for p, d in registro.items()},
                              {p: d["versioni"] for p, d in registro.items()})  # fmt: skip
        if avviso_three:
            three = esito.setdefault("three", {"incompatibile": [], "insieme": []})
            three["incompatibile"].append(avviso_three)
        for p, r in righe.items():
            r.compatibilita = esito.get(p)
    c = await riga_controllo(db)
    c.controllato_il, c.errore = adesso, "\n".join(errori) or None
    if not errori:
        c.riuscito_il = adesso
    else:
        log.warning("Versioni della libreria BIM non controllate del tutto: %s", "; ".join(errori))
    await db.commit()
    return await stato(db)


def _tipo(nuova: str, vecchia: str) -> str:
    a, b = chiave(nuova), chiave(vecchia)
    return "maggiore" if a[0] != b[0] else "minore" if a[1] != b[1] else "correzione"


async def stato(db: AsyncSession) -> dict[str, Any]:
    """Ciò che risulta dall'ultimo controllo, senza rete.

    {configurato, controllato_il, riuscito_il, errore, da_aggiornare, componenti: [{pacchetto, installata, disponibile,
    pubblicata_il, note, nuova, tipo: maggiore|minore|correzione|None, incompatibile: [testo], insieme: [pacchetto],
    controllata_il, avvisata}]}"""
    c = await db.get(ControlloVersioni, RIGA)
    righe = {r.pacchetto: r for r in await db.scalars(select(VersioneLibreria))}
    componenti = []
    for p in PACCHETTI:
        if (r := righe.get(p)) is None:
            continue
        nuova = piu_nuova(r.disponibile, r.installata)
        comp = r.compatibilita or {}
        componenti.append({
            "pacchetto": p, "installata": r.installata, "disponibile": r.disponibile,
            "pubblicata_il": _iso(r.pubblicata_il), "note": r.note, "nuova": nuova,
            "tipo": _tipo(r.disponibile, r.installata) if nuova else None,
            "incompatibile": comp.get("incompatibile") or [], "insieme": comp.get("insieme") or [],
            "controllata_il": _iso(r.controllata_il), "avvisata": r.avvisata,
        })  # fmt: skip
    return {
        "configurato": bool(url_servizio()),
        "controllato_il": _iso(c.controllato_il) if c else None,
        "riuscito_il": _iso(c.riuscito_il) if c else None,
        "errore": c.errore if c else None,
        "da_aggiornare": sum(1 for x in componenti if x["nuova"]),
        "componenti": componenti,
    }


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None
