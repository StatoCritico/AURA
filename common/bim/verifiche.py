"""BIM → Verifica progetto: parametri, esiti (compressi se grandi), stato di ogni esito e segnalazioni che ne derivano.

Il clash e il confronto li esegue il worker con il servizio `bim`; gli IDS li esegue il visualizzatore, che salva
riepilogo ed esiti. La `chiave` di un esito è stabile fra una verifica e l'altra: una verifica nuova può riprendere
gli stati (accettato, ignorato...) di una precedente."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import math
import re
import uuid
from typing import Any

from common.bim import esplora

SOGLIA_COMPRESSIONE = 64 * 1024
MAX_ESITI = 100_000
TIPI_CLASH = ("rigido", "distanza", "duplicati")
_CHIAVE = re.compile(r"^[A-Za-z0-9_$:.\-]{1,191}$")  # va anche nell'indirizzo PUT /esiti/<chiave>


class VerificaNonValida(ValueError):
    pass


def comprimi(esiti: list[Any]) -> str:
    testo = json.dumps(esiti, ensure_ascii=False, separators=(",", ":"))
    if len(testo) <= SOGLIA_COMPRESSIONE:
        return testo
    return "gz:" + base64.b64encode(gzip.compress(testo.encode(), 6, mtime=0)).decode()


def decomprimi(testo: str | None) -> list[Any]:
    if not testo:
        return []
    if testo.startswith("gz:"):
        testo = gzip.decompress(base64.b64decode(testo[3:])).decode()
    return json.loads(testo)


def chiave(esito: dict[str, Any]) -> str:
    """La chiave data da chi ha eseguito la verifica se è utilizzabile, altrimenti un'impronta."""
    c = esito.get("chiave")
    if isinstance(c, str) and _CHIAVE.match(c):
        return c
    base = c if c else {k: v for k, v in esito.items() if k not in ("chiave", "messaggio")}
    return hashlib.sha256(json.dumps(base, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:40]


def con_chiavi(esiti: list[Any]) -> list[dict[str, Any]]:
    """Esiti con una chiave unica ciascuno."""
    if len(esiti) > MAX_ESITI:
        raise VerificaNonValida(f"Troppi esiti ({len(esiti)}): massimo {MAX_ESITI}")
    viste: dict[str, int] = {}
    nuovi = []
    for e in esiti:
        if not isinstance(e, dict):
            raise VerificaNonValida("Ogni esito deve essere un oggetto")
        c = chiave(e)
        viste[c] = n = viste.get(c, 0) + 1
        nuovi.append({**e, "chiave": c if n == 1 else f"{c[:180]}.{n}"})
    return nuovi


def _numero(p: dict, nome: str, predefinito: float, massimo: float) -> float:
    try:
        n = float(p.get(nome, predefinito) if p.get(nome) is not None else predefinito)
    except (TypeError, ValueError) as e:
        raise VerificaNonValida(f"{nome}: serve un numero") from e
    if not 0 <= n <= massimo:
        raise VerificaNonValida(f"{nome}: da 0 a {massimo:g}")
    return n


def parametri_clash(p: dict[str, Any] | None, versioni: list[str]) -> dict[str, Any]:
    """Parametri nella forma del servizio. In `gruppi` i modelli si indicano con l'id della versione o con la sua
    posizione in `versioni`; senza gruppi si confrontano tutti con tutti."""
    p = p or {}
    tipo = p.get("tipo") or "rigido"
    if tipo not in TIPI_CLASH:
        raise VerificaNonValida(f"tipo: {', '.join(TIPI_CLASH)}")
    gruppi = {}
    for nome in ("a", "b"):
        g = (p.get("gruppi") or {}).get(nome) or {}
        indici = []
        for m in g.get("modelli") if g.get("modelli") is not None else range(len(versioni)):
            i = versioni.index(m) if m in versioni else m
            if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(versioni):
                raise VerificaNonValida(f"gruppi.{nome}: modello {m!r} non è tra le versioni della verifica")
            indici.append(i)
        if not indici:
            raise VerificaNonValida(f"gruppi.{nome}: scegliere almeno un modello")
        filtro = g.get("filtro") or {}
        classi = filtro.get("classi") or []
        if not isinstance(classi, list) or not all(isinstance(c, str) for c in classi):
            raise VerificaNonValida(f"gruppi.{nome}: classi non valide")
        gruppi[nome] = {"modelli": sorted(set(indici)), "filtro": {**filtro, "classi": classi} if classi else {}, **_filtri(nome, g)}
    altri = {}
    if da := p.get("cambiate_da"):  # {versione della verifica: versione precedente dello stesso modello}
        if not isinstance(da, dict) or not all(n in versioni and isinstance(v, str) and v != n for n, v in da.items()):
            raise VerificaNonValida("cambiate_da: per ogni versione della verifica, una versione precedente diversa")
        altri["cambiate_da"] = da
    return {**altri, "gruppi": gruppi, "tipo": tipo, "tolleranza_mm": _numero(p, "tolleranza_mm", 1, 10_000),
            "distanza_mm": _numero(p, "distanza_mm", 0, 100_000), "massimo": int(_numero(p, "massimo", 5000, 50_000)) or 5000,
            "escludi_stesso_elemento": bool(p.get("escludi_stesso_elemento", True))}  # fmt: skip


def _filtri(nome: str, g: dict[str, Any]) -> dict[str, Any]:
    """I filtri di Esplora di un gruppo (li risolve il worker, common/bim/coordinamento.py) e da quale gruppo salvato vengono."""
    fuori: dict[str, Any] = {k: str(g[k])[:255] for k in ("gruppo_id", "titolo") if g.get(k)}
    if filtri := g.get("filtri"):
        if not isinstance(filtri, list) or len(filtri) > 30 or not all(isinstance(f, dict) for f in filtri):
            raise VerificaNonValida(f"gruppi.{nome}: filtri non validi")
        filtri = [{k: f.get(k) for k in ("campo", "op", "valore")} for f in filtri]
        esplora.filtro(filtri)  # rifiuta subito campi e operatori sconosciuti
        fuori |= {"filtri": filtri, "modo": "uno" if g.get("modo") == "uno" else "tutti"}
    return fuori


def riprendi_stati(precedenti: dict[str, Any], chiavi: set[str]) -> tuple[dict[str, Any], dict[str, int]]:
    """Stati della verifica ripresa che valgono ancora, e il conto di esiti nuovi, confermati e spariti.
    [precedenti]: chiave -> stato (o None se era senza stato)."""
    ancora = {c: s for c, s in precedenti.items() if c in chiavi and s is not None}
    return ancora, {"nuovi": len(chiavi - precedenti.keys()), "confermati": len(chiavi & precedenti.keys()),
                    "spariti": len(precedenti.keys() - chiavi)}  # fmt: skip


def esiti_confronto(r: dict[str, Any], prima: str, dopo: str) -> list[dict[str, Any]]:
    """Gli elenchi del servizio (aggiunti, tolti, modificati) come esiti, ognuno con la versione in cui c'è l'elemento."""
    esiti = []
    for elenco, tipo, versione in (("aggiunti", "aggiunto", dopo), ("tolti", "tolto", prima), ("modificati", "modificato", dopo)):
        for e in r.get(elenco) or []:
            esito = {"chiave": f"{tipo}.{e.get('guid')}", "tipo": tipo, "versione": versione, **{k: e.get(k) for k in ("id", "guid", "classe", "nome", "piano")}}
            if e.get("modifiche"):
                esito["campi"] = e["modifiche"]
            esiti.append(esito)
    return esiti


# --- dagli esiti alle segnalazioni -------------------------------------------------------------------


def vista_su(box: list[float] | None, punto: list[float] | None, guid: list[str], colori: tuple[str, ...] = ("FF3B30", "34C759")) -> dict[str, Any] | None:
    """Viewpoint BCF (Z in alto, metri) che inquadra il punto da sud-ovest e dall'alto, con gli elementi evidenziati."""
    try:
        if box and len(box) == 6:
            centro = [(float(box[i]) + float(box[i + 3])) / 2 for i in range(3)]
            raggio = math.dist([float(x) for x in box[:3]], [float(x) for x in box[3:]]) / 2
        elif punto and len(punto) == 3:
            centro, raggio = [float(x) for x in punto], 0.0
        else:
            return None
        if not all(map(math.isfinite, [*centro, raggio])):
            return None
    except (TypeError, ValueError):
        return None
    d = [1 / math.sqrt(3), 1 / math.sqrt(3), -1 / math.sqrt(3)]  # direzione dello sguardo
    distanza = max(3.0, raggio * 3)
    componenti = [{"ifc_guid": g, "authoring_tool_id": None} for g in guid if g]
    return {
        "guid": str(uuid.uuid4()), "format_version": 2,
        "perspective_camera": {
            "camera_view_point": dict(zip("xyz", (c - x * distanza for c, x in zip(centro, d, strict=True)), strict=True)),
            "camera_direction": dict(zip("xyz", d, strict=True)),
            "camera_up_vector": {"x": 1 / math.sqrt(6), "y": 1 / math.sqrt(6), "z": 2 / math.sqrt(6)},
            "field_of_view": 60.0, "aspect_ratio": 1.5,
        },
        "components": {
            "selection": componenti,
            "coloring": [{"color": c, "components": [x]} for c, x in zip(colori, componenti, strict=False)],
            "visibility": {"default_visibility": True, "exceptions": [],
                           "view_setup_hints": {"spaces_visible": False, "space_boundaries_visible": False, "openings_visible": False}},
        },
    }  # fmt: skip


def _elemento(x: Any) -> str:
    if not isinstance(x, dict):
        return "elemento"
    return " ".join(str(v) for v in (x.get("classe"), f"«{x['nome']}»" if x.get("nome") else None, f"[{x['guid']}]" if x.get("guid") else None) if v) or "elemento"


def misura_clash(esito: dict[str, Any]) -> str:
    """La misura di un'interferenza in parole (le stesse di verifiche_riquadro.dart): negativa = quanto si compenetrano."""
    if esito.get("tipo") == "duplicati":
        return "sono uno sull'altro"
    d = esito.get("distanza_mm")
    if isinstance(d, bool) or not isinstance(d, int | float):
        return ""
    n = f"{'circa ' if esito.get('approssimata') else ''}{abs(d):.1f}".replace(".", ",").removesuffix(",0")
    if n in ("0", "circa 0"):
        return "si toccano"
    return f"si compenetrano di {n} mm" if d < 0 else f"a {n} mm"


def segnalazione(esito: dict[str, Any], tipo: str, titolo_verifica: str) -> dict[str, Any]:
    """Titolo, descrizione e viste della segnalazione che nasce da un esito."""
    a, b = esito.get("a"), esito.get("b")
    if tipo == "clash":
        nomi = {"duplicati": "Elementi duplicati", "distanza": "Distanza insufficiente"}
        titolo = f"{nomi.get(esito.get('tipo'), 'Interferenza')}: {_breve(a)} – {_breve(b)}"
        righe = [f"A: {_elemento(a)}", f"B: {_elemento(b)}"]
        if misura := misura_clash(esito):
            righe.append(misura[0].upper() + misura[1:] + ".")
        guid = [x.get("guid") for x in (a, b) if isinstance(x, dict)]
    else:
        elemento = esito.get("elemento") if isinstance(esito.get("elemento"), dict) else esito
        cosa = esito.get("specifica") or esito.get("requisito") or esito.get("titolo") or esito.get("tipo") or tipo.upper()
        titolo = f"{cosa}: {_breve(elemento)}"
        righe = [_elemento(elemento), *[str(esito[k]) for k in ("requisito", "messaggio", "motivo") if esito.get(k)]]
        guid = [elemento.get("guid")] if elemento.get("guid") else []
    vista = vista_su(esito.get("box"), esito.get("punto"), guid)
    return {"titolo": titolo[:500], "descrizione": "\n".join([*righe, f"Dalla verifica «{titolo_verifica}»."]),
            "tipo": "Interferenza" if tipo == "clash" else "Problema", "viste": [vista] if vista else []}  # fmt: skip


def _breve(x: Any) -> str:
    if not isinstance(x, dict):
        return "elemento"
    return str(x.get("nome") or x.get("classe") or x.get("guid") or "elemento")[:120]
