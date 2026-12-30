"""BIM → Verifica progetto → Codici: i codici di locali e asset scritti nei modelli, letti con i formati dell'ente.

L'anagrafica di locali e asset è nel gestionale tecnico, non in AURA. Qui si controlla che il codice scritto nell'IFC
ci sia, sia ben formato, unico e coerente con sede, piano e classe, e lo si confronta con l'elenco esportato dal gestionale.

Un FORMATO è un elenco di segmenti; ogni segmento ha una regola (REGOLE), una lunghezza da `minimo` a `massimo`, un
significato (SIGNIFICATI: serve ai controlli) e i separatori ammessi dopo di sé (nessuno = attaccato al successivo).
Un formato può valere solo per alcune categorie di asset: così ogni categoria ha la sua numerazione. Una REGOLA dice, per
una classe IFC e le sue sottoclassi, dove sta il codice e con quali formati si legge; vale la più vicina alla classe.

Un confronto che non si può fare (piano dal nome sconosciuto, categoria senza classe IFC) non è un errore: si conta e si dice."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from common.bim import classi as K
from common.bim import esplora as X
from common.bim import ontologia as O

TIPI = ("locali", "asset")
REGOLE = {"cifre": "cifre", "lettere": "lettere maiuscole", "alfanumerico": "lettere maiuscole o cifre", "elenco": "un valore fra quelli elencati",
          "categoria": "una categoria dell'ontologia", "piano": "lettera del piano e cifre"}  # fmt: skip
SIGNIFICATI = ("ambito", "sede", "blocco", "piano", "vano", "categoria", "numero")
TIPI_PIANO = ("fuori_terra", "interrato", "copertura")
UNICO = ("modello", "sede", "no")  # dove non si può ripetere lo stesso codice
CAMPI = {"nome": "Nome", "codice": "Tag", "nome_lungo": "LongName", "tipo": "Tipo"}
PARTI = ("tutto", "prima_parola")
CONTROLLI = {"mancante": "codice mancante", "formato": "formato errato", "doppio": "codice doppio", "sede": "sede diversa", "piano": "piano diverso",
             "categoria": "categoria diversa dalla classe"}  # fmt: skip
SEPARATORI = "-_./ "
MAX_FORMATI, MAX_SEGMENTI, MAX_LUNGHEZZA, MAX_REGOLE, MAX_CODICE = 40, 15, 40, 60, 200
MAX_ESITI = 20_000

VUOTA: dict[str, Any] = {"formati": [], "regole": [], "piani": []}

# Solo un esempio, inventato: ogni ente scrive il suo.
ESEMPIO: dict[str, Any] = {
    "formati": [
        {"nome": "Locale", "segmenti": [
            {"nome": "Ambito", "regola": "cifre", "minimo": 1, "massimo": 2, "significato": "ambito", "separatori": "-"},
            {"nome": "Sede", "regola": "lettere", "minimo": 3, "massimo": 3, "significato": "sede", "separatori": "-"},
            {"nome": "Blocco", "regola": "alfanumerico", "minimo": 3, "massimo": 3, "significato": "blocco", "separatori": "-"},
            {"nome": "Piano", "regola": "piano", "minimo": 3, "massimo": 3, "significato": "piano", "finali": "05",
             "lettere": {"P": "fuori_terra", "I": "interrato", "T": "copertura"}, "separatori": "-"},
            {"nome": "Vano", "regola": "cifre", "minimo": 3, "massimo": 3, "ultimo": "CSEAXY", "significato": "vano"}]},
        {"nome": "Asset, progressivo della sede", "segmenti": [
            {"nome": "Ambito", "regola": "cifre", "minimo": 1, "massimo": 2, "significato": "ambito"},
            {"nome": "Sede", "regola": "lettere", "minimo": 3, "massimo": 3, "significato": "sede", "separatori": "-_"},
            {"nome": "Categoria", "regola": "categoria", "minimo": 3, "massimo": 3, "significato": "categoria", "separatori": "-_"},
            {"nome": "Progressivo", "regola": "cifre", "minimo": 3, "massimo": 4, "significato": "numero"}]},
        {"nome": "Asset, edificio, piano e numero", "categorie": ["QEL"], "segmenti": [
            {"nome": "Ambito", "regola": "cifre", "minimo": 1, "massimo": 2, "significato": "ambito"},
            {"nome": "Sede", "regola": "lettere", "minimo": 3, "massimo": 3, "significato": "sede", "separatori": "-_"},
            {"nome": "Categoria", "regola": "categoria", "minimo": 3, "massimo": 3, "significato": "categoria", "separatori": "-_"},
            {"nome": "Edificio", "regola": "lettere", "minimo": 1, "massimo": 1, "significato": "blocco"},
            {"nome": "Piano", "regola": "piano", "minimo": 3, "massimo": 3, "significato": "piano", "finali": "05",
             "lettere": {"P": "fuori_terra", "I": "interrato", "T": "copertura"}},
            {"nome": "Numero", "regola": "cifre", "minimo": 2, "massimo": 2, "significato": "numero"}]},
    ],
    "regole": [
        {"tipo": "locali", "classi": ["IfcSpace"], "campo": "nome", "formati": ["Locale"], "obbligatorio": True, "unico": "modello"},
        {"tipo": "asset", "classi": ["IfcDistributionElement"], "campo": "codice", "obbligatorio": False, "unico": "sede",
         "formati": ["Asset, progressivo della sede", "Asset, edificio, piano e numero"]},
    ],
    "piani": [{"codice": "P00", "nomi": ["Piano terra"]}],
}  # fmt: skip


class ConfigurazioneNonValida(ValueError):
    pass


# --------------------------------------------------------------------------- configurazione


def _intero(v: Any, dove: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= MAX_LUNGHEZZA:
        raise ConfigurazioneNonValida(f"{dove}: le lunghezze sono numeri da 1 a {MAX_LUNGHEZZA}")
    return v


def _testo(v: Any, massimo: int = 100) -> str:
    return str(v if v is not None else "").strip()[:massimo]


def _elenco(v: Any) -> list[Any]:
    return v if isinstance(v, list) else []


def _norma_segmento(s: Any, dove: str) -> dict[str, Any]:
    if not isinstance(s, dict) or not (nome := _testo(s.get("nome"), 60)):
        raise ConfigurazioneNonValida(f"{dove}: ogni segmento ha bisogno di un nome")
    dove = f"{dove}, segmento «{nome}»"
    regola = s.get("regola")
    if regola not in REGOLE:
        raise ConfigurazioneNonValida(f"{dove}: la regola è una fra {', '.join(REGOLE)}")
    significato = s.get("significato") or None
    if significato is not None and significato not in SIGNIFICATI:
        raise ConfigurazioneNonValida(f"{dove}: il significato è uno fra {', '.join(SIGNIFICATI)}")
    separatori = "".join(dict.fromkeys(str(s.get("separatori") or "")))
    if any(c not in SEPARATORI for c in separatori):
        raise ConfigurazioneNonValida(f"{dove}: i separatori ammessi sono - _ . / e lo spazio")
    r: dict[str, Any] = {"nome": nome, "regola": regola, "significato": significato, "separatori": separatori, "facoltativo": bool(s.get("facoltativo"))}
    if regola == "elenco":
        r["valori"] = list(dict.fromkeys(x for v in _elenco(s.get("valori"))[:500] if (x := _testo(v, MAX_LUNGHEZZA))))
        if not r["valori"]:
            raise ConfigurazioneNonValida(f"{dove}: elencare almeno un valore")
        return r
    r["minimo"], r["massimo"] = _intero(s.get("minimo"), dove), _intero(s.get("massimo") or s.get("minimo"), dove)
    if r["minimo"] > r["massimo"]:
        raise ConfigurazioneNonValida(f"{dove}: la lunghezza minima supera la massima")
    if regola == "piano":
        lettere = {_testo(k, 5): v for k, v in (s.get("lettere") or {}).items()} if isinstance(s.get("lettere"), dict) else {}
        if not lettere or any(not re.fullmatch(r"[A-Z]", k) or v not in TIPI_PIANO for k, v in lettere.items()):
            raise ConfigurazioneNonValida(f"{dove}: indicare le lettere del piano (una maiuscola) e che cosa vogliono dire: {', '.join(TIPI_PIANO)}")
        if r["minimo"] < 2:
            raise ConfigurazioneNonValida(f"{dove}: un piano ha almeno una lettera e una cifra")
        finali = "".join(sorted(set(_testo(s.get("finali"), 10))))
        if finali and not finali.isdigit():
            raise ConfigurazioneNonValida(f"{dove}: le cifre finali ammesse sono cifre")
        r |= {"lettere": lettere, "finali": finali}
        r["significato"] = "piano"
    elif regola == "cifre" and s.get("ultimo"):
        r["ultimo"] = "".join(dict.fromkeys(_testo(s["ultimo"], 40).replace(" ", "").replace(",", "")))
        if not re.fullmatch(r"[A-Z]+", r["ultimo"]):
            raise ConfigurazioneNonValida(f"{dove}: i caratteri speciali dell'ultima posizione sono lettere maiuscole")
    if regola == "categoria":
        r["significato"] = "categoria"
    return r


def norma(dati: Any) -> dict[str, Any]:
    """La configurazione controllata e completata; [ConfigurazioneNonValida] dice formato e segmento da correggere."""
    if not isinstance(dati, dict):
        raise ConfigurazioneNonValida("La configurazione dei codici non è leggibile")
    formati, nomi = [], set()
    for f in _elenco(dati.get("formati")):
        nome = _testo(f.get("nome") if isinstance(f, dict) else None)
        if not nome:
            raise ConfigurazioneNonValida("Ogni formato ha bisogno di un nome")
        if nome.casefold() in nomi:
            raise ConfigurazioneNonValida(f"Ci sono due formati «{nome}»")
        nomi.add(nome.casefold())
        segmenti = [_norma_segmento(s, f"Formato «{nome}»") for s in _elenco(f.get("segmenti"))]
        if not segmenti or len(segmenti) > MAX_SEGMENTI:
            raise ConfigurazioneNonValida(f"Formato «{nome}»: servono da 1 a {MAX_SEGMENTI} segmenti")
        if len({s["nome"].casefold() for s in segmenti}) < len(segmenti):
            raise ConfigurazioneNonValida(f"Formato «{nome}»: due segmenti hanno lo stesso nome")
        presi = [s["significato"] for s in segmenti if s["significato"] not in (None, "numero")]
        if len(set(presi)) < len(presi):
            raise ConfigurazioneNonValida(f"Formato «{nome}»: due segmenti hanno lo stesso significato")
        categorie = list(dict.fromkeys(x.upper() for v in _elenco(f.get("categorie"))[:500] if (x := _testo(v, 20))))
        if categorie and "categoria" not in presi:
            raise ConfigurazioneNonValida(f"Formato «{nome}»: vale solo per alcune categorie, ma nessun segmento è la categoria")
        formati.append({"nome": nome, "categorie": categorie, "ignora_maiuscole": bool(f.get("ignora_maiuscole")), "segmenti": segmenti})
    regole, viste = [], {}
    for n, r in enumerate(_elenco(dati.get("regole")), 1):
        dove = f"Regola {n}"
        if not isinstance(r, dict) or r.get("tipo") not in TIPI:
            raise ConfigurazioneNonValida(f"{dove}: il tipo è locali o asset")
        classi = []
        for c in _elenco(r.get("classi")):
            if (ifc := K.nome_ifc(_testo(c))) is None:
                raise ConfigurazioneNonValida(f"{dove}: «{_testo(c)}» non è una classe IFC")
            if ifc in viste:
                raise ConfigurazioneNonValida(f"{dove}: {ifc} è già nella regola {viste[ifc]}")
            viste[ifc] = n
            classi.append(ifc)
        if not classi:
            raise ConfigurazioneNonValida(f"{dove}: indicare almeno una classe IFC")
        campo = _testo(r.get("campo") or "nome", 300)
        if campo not in CAMPI and not (campo.startswith("pset.") and "." in campo[5:].strip(".")):
            raise ConfigurazioneNonValida(f"{dove}: il codice sta in Nome, Tag, LongName, Tipo o in pset.<Pset>.<proprietà>")
        per_nome = {f["nome"].casefold(): f["nome"] for f in formati}
        scelti = [per_nome.get(_testo(x).casefold()) for x in _elenco(r.get("formati"))]
        if not scelti or None in scelti:
            raise ConfigurazioneNonValida(f"{dove}: scegliere uno o più formati fra quelli definiti")
        if (unico := r.get("unico") or "sede") not in UNICO:
            raise ConfigurazioneNonValida(f"{dove}: il codice è unico nel modello, nella sede o non si controlla (no)")
        if (parte := r.get("parte") or "tutto") not in PARTI:
            raise ConfigurazioneNonValida(f"{dove}: del testo si legge tutto o la prima parola")
        regole.append({"tipo": r["tipo"], "classi": classi, "campo": campo, "parte": parte, "formati": list(dict.fromkeys(scelti)),
                       "obbligatorio": bool(r.get("obbligatorio", True)), "unico": unico})  # fmt: skip
    if len(formati) > MAX_FORMATI or len(regole) > MAX_REGOLE:
        raise ConfigurazioneNonValida(f"Al massimo {MAX_FORMATI} formati e {MAX_REGOLE} regole")
    piani = [{"codice": c, "nomi": list(dict.fromkeys(x for v in _elenco(p.get("nomi"))[:100] if (x := _testo(v, 255))))}
             for p in _elenco(dati.get("piani"))[:300] if isinstance(p, dict) and (c := _testo(p.get("codice"), 20))]  # fmt: skip
    return {"formati": formati, "regole": regole, "piani": [p for p in piani if p["nomi"]]}


def avvisi(config: dict[str, Any], categorie: Iterable[str]) -> list[str]:
    """Che cosa non è sbagliato ma rende il controllo incerto o incompleto."""
    r, note = [], set(categorie)
    for f in config["formati"]:
        for a, b in zip(f["segmenti"], f["segmenti"][1:], strict=False):
            if not a["separatori"] and a["regola"] != "elenco" and a["minimo"] != a["massimo"] and a["regola"] != "piano" and (
                    a["regola"] == b["regola"] or "alfanumerico" in (a["regola"], b["regola"])):  # fmt: skip
                r.append(f"Formato «{f['nome']}»: fra «{a['nome']}» e «{b['nome']}» non c'è un separatore e il primo ha lunghezza variabile: "
                         "un codice si potrebbe leggere in più modi")
        if any(s["regola"] == "categoria" for s in f["segmenti"]) and not note:
            r.append(f"Formato «{f['nome']}»: nell'ontologia dell'ente nessuna classe ha il codice categoria, quindi si controlla solo la lunghezza")
        elif mancano := [c for c in f["categorie"] if c not in note]:
            r.append(f"Formato «{f['nome']}»: categorie che l'ontologia non ha: {', '.join(mancano[:10])}")
    usati = {n for x in config["regole"] for n in x["formati"]}
    r += [f"Il formato «{f['nome']}» non è usato da nessuna regola" for f in config["formati"] if f["nome"] not in usati]
    return list(dict.fromkeys(r))


# --------------------------------------------------------------------------- lettura di un codice


def descrivi(s: dict[str, Any]) -> str:
    """La regola del segmento in parole: «3 cifre, l'ultima anche una fra C S»."""
    if s["regola"] == "elenco":
        return ("uno fra " + ", ".join(s["valori"][:12]) + ("…" if len(s["valori"]) > 12 else "")) if len(s["valori"]) > 1 else f"«{s['valori'][0]}»"
    da, a = s["minimo"], s["massimo"]
    quanti = str(a) if da == a else f"da {da} a {a}"
    if s["regola"] == "categoria":
        return f"una categoria di {quanti} lettere dell'ontologia"
    if s["regola"] == "piano":
        cifre = str(a - 1) if da == a else f"da {da - 1} a {a - 1}"
        fine = f", l'ultima {' o '.join(s['finali'])}" if s["finali"] else ""
        return f"una lettera fra {', '.join(s['lettere'])} e {cifre} cifr{'a' if a == 2 else 'e'}{fine}"
    uno = a == 1
    nome = {"cifre": "cifra" if uno else "cifre", "lettere": "lettera maiuscola" if uno else "lettere maiuscole",
            "alfanumerico": "lettera maiuscola o cifra" if uno else "lettere maiuscole o cifre"}[s["regola"]]  # fmt: skip
    return f"{quanti} {nome}" + (f", l'ultima anche una lettera fra {' '.join(s['ultimo'])}" if s.get("ultimo") else "")


_ALFABETO = {"cifre": r"[0-9]", "lettere": r"[A-Z]", "alfanumerico": r"[A-Z0-9]", "categoria": r"[A-Z0-9]"}


def _va_bene(s: dict[str, Any], pezzo: str, ammesse: set[str] | None) -> bool:
    if s["regola"] == "elenco":
        return pezzo in s["valori"]
    if s["regola"] == "piano":
        return pezzo[:1] in s["lettere"] and re.fullmatch(r"[0-9]+", pezzo[1:]) is not None and (not s["finali"] or pezzo[-1] in s["finali"])
    if s["regola"] == "categoria" and ammesse is not None:
        return pezzo in ammesse
    if s.get("ultimo") and pezzo[-1:] in s["ultimo"]:
        return re.fullmatch(r"[0-9]*", pezzo[:-1]) is not None
    return re.fullmatch(_ALFABETO[s["regola"]] + "+", pezzo) is not None


def _lunghezze(s: dict[str, Any], ammesse: set[str] | None) -> list[int]:
    if s["regola"] == "elenco":
        return sorted({len(v) for v in s["valori"]}, reverse=True)
    return list(range(s["massimo"], s["minimo"] - 1, -1))


def leggi(formato: dict[str, Any], codice: str, categorie: set[str]) -> dict[str, Any]:
    """Il codice segmento per segmento. Se non è valido: `segmento` e `motivo` del punto più avanti a cui si arriva."""
    testo = codice.upper() if formato["ignora_maiuscole"] else codice
    segmenti = formato["segmenti"]
    ammesse = set(formato["categorie"]) or (categorie or None)
    if formato["categorie"] and categorie:
        ammesse = {c for c in formato["categorie"] if c in categorie} or set(formato["categorie"])
    lontano: tuple[float, int, str, str, list[str | None]] = (-1.0, 0, "", "", [])
    falliti: set[tuple[int, int]] = set()

    def segna(posto: float, i: int, nome: str, motivo: str, fatti: list[str | None]) -> None:
        nonlocal lontano
        if (posto, i) > lontano[:2]:
            lontano = (posto, i, nome, motivo, fatti)

    def prova(k: int, i: int, fatti: list[str | None]) -> list[str | None] | None:
        if i == len(testo) and all(s["facoltativo"] for s in segmenti[k:]) and k > 0:
            return fatti + [None] * (len(segmenti) - k)
        if k == len(segmenti):
            segna(k, i, segmenti[-1]["nome"], f"alla fine c'è del testo in più: «{testo[i:][:30]}»", fatti)
            return None
        if (k, i) in falliti:
            return None
        s = segmenti[k]
        pezzo_intero = re.match(r"[^-_./ ]*", testo[i:]).group()  # quello che chi scrive intende per questo segmento
        visibile = pezzo_intero if s["separatori"] or k == len(segmenti) - 1 else pezzo_intero[: max(_lunghezze(s, ammesse))]
        limite = f" di quelle di questo formato ({', '.join(sorted(formato['categorie'])[:8])})" if s["regola"] == "categoria" and formato["categorie"] else ""
        sbagliato = f"«{visibile[:30]}» non va bene: serve {descrivi(s)}{limite}" if visibile else f"manca: serve {descrivi(s)}"
        trovato = False
        for n in _lunghezze(s, ammesse):
            pezzo = testo[i : i + n]
            if len(pezzo) < n or not _va_bene(s, pezzo, ammesse if s["regola"] == "categoria" else None):
                continue
            j, trovato = i + n, True
            ora = [*fatti, pezzo]
            if k == len(segmenti) - 1 and j < len(testo) and testo[j] not in SEPARATORI:  # troppo lungo
                segna(k, i, s["nome"], sbagliato, fatti)
                continue
            if s["separatori"] and not (j == len(testo) and all(x["facoltativo"] for x in segmenti[k + 1 :])) and k < len(segmenti) - 1:
                if j < len(testo) and testo[j] in s["separatori"]:
                    j += 1
                elif j < len(testo) and testo[j] not in SEPARATORI:  # il pezzo è più lungo del dovuto
                    segna(k, i, s["nome"], sbagliato, fatti)
                    continue
                else:
                    segna(k + 0.5, j, s["nome"], "dopo serve " + " o ".join("uno spazio" if c == " " else f"«{c}»" for c in s["separatori"])
                          + (f", non «{testo[j]}»" if j < len(testo) else ", ma il codice finisce qui"), ora)  # fmt: skip
                    continue
            if (esito := prova(k + 1, j, ora)) is not None:
                return esito
        if s["facoltativo"] and (esito := prova(k + 1, i, [*fatti, None])) is not None:
            return esito
        if not trovato:
            segna(k, i, s["nome"], sbagliato, fatti)
        falliti.add((k, i))
        return None

    fatti = prova(0, 0, []) if codice else None
    if not codice:
        lontano = (0.0, 0, segmenti[0]["nome"], "il codice è vuoto", [])
    valido = fatti is not None
    pezzi = fatti if valido else lontano[4]
    letti = [{"nome": s["nome"], "testo": p} for s, p in zip(segmenti, pezzi, strict=False)]
    return {"formato": formato["nome"], "valido": valido, "segmenti": letti, "avanti": len(segmenti) + 1 if valido else lontano[0],
            "letto": {s["significato"]: p for s, p in zip(segmenti, pezzi, strict=False) if s["significato"] and p},
            "segmento": None if valido else lontano[2], "motivo": None if valido else lontano[3]}  # fmt: skip


def riconosci(config: dict[str, Any], nomi: Iterable[str], codice: str, categorie: set[str]) -> dict[str, Any]:
    """Il codice con il primo formato che va bene o, se nessuno, con quello che arriva più avanti."""
    scelti = set(nomi)
    prove = [leggi(f, codice, categorie) for f in config["formati"] if f["nome"] in scelti]
    if not prove:
        raise ConfigurazioneNonValida("Nessun formato da provare")
    return max(prove, key=lambda p: (p["valido"], p["avanti"]))  # a parità il primo dell'elenco


def normale(codice: Any) -> str:
    """Per confrontare due codici: maiuscole, separatori uguali, senza spazi intorno."""
    return re.sub(r"[-_./\s]+", "-", str(codice if codice is not None else "").strip().upper()).strip("-")


# --------------------------------------------------------------------------- piani

_ORDINALI = {n: i for i, n in enumerate(("primo", "secondo", "terzo", "quarto", "quinto", "sesto", "settimo", "ottavo", "nono", "decimo"), 1)}


def _piatto(t: str) -> str:
    senza = "".join(c for c in unicodedata.normalize("NFD", t.casefold()) if not unicodedata.combining(c))
    return " ".join(senza.split())


def livello_nome(nome: str) -> float | str | None:
    """Il livello che il nome di un piano IFC dice senza dubbi (0 terra, 1 primo, -1 interrato, «copertura»), altrimenti None:
    «Livello 1», «rialzato», «ammezzato» possono voler dire più cose e si associano nella configurazione."""
    t = _piatto(nome)
    if re.search(r"ammezzat|mezzanin|intermedi|rialzat|sottotetto|soppalc", t):
        return None
    if re.search(r"\b(copertura|coperture|tetto|roof)\b", t):
        return "copertura"
    n = next((i for o, i in _ORDINALI.items() if re.search(rf"\b{o}\b", t)), None)
    if n is None and (m := re.search(r"\bpiano (\d{1,2})\b(?![.,]\d)|\b(\d{1,2}) ?[°º^] ?(?:piano|interrato)\b", t)):
        n = int(m.group(1) or m.group(2))
    if re.search(r"interrat|sotterrane", t):
        return -float(n or 1)
    if m := re.fullmatch(r"(?:piano )?-(\d)", t):
        return -float(m.group(1))
    if n is not None:
        return float(n)
    return 0.0 if re.search(r"\bpiano terra\b|\bpianterreno\b|\bground floor\b", t) or t in ("terra", "pt", "p.t.") else None


def livello_codice(lettere: dict[str, str], piano: str) -> float | str | None:
    """P10 → 1, P15 → 1,5 (ammezzato), I10 → -1, T30 → «copertura». Con due o più cifre l'ultima è la frazione."""
    tipo = lettere.get(piano[:1])
    if tipo is None or not piano[1:].isdigit():
        return None
    if tipo == "copertura":
        return tipo
    n = int(piano[1:]) / (10 if len(piano) > 2 else 1)
    if tipo == "interrato":
        return -n if n.is_integer() else None  # fra quali due piani? non si sa
    return n


def _lettere(config: dict[str, Any], formato: str) -> dict[str, str]:
    return next((s["lettere"] for f in config["formati"] if f["nome"] == formato for s in f["segmenti"] if s["regola"] == "piano"), {})


def stesso_piano(config: dict[str, Any], formato: str, piano: str, nome_ifc: str) -> bool | None:
    """Il piano del codice è quello dell'elemento? None: non si può dire."""
    nome = _piatto(nome_ifc)
    if associati := {normale(p["codice"]) for p in config["piani"] if any(_piatto(n) == nome for n in p["nomi"])}:
        return normale(piano) in associati
    lettere = _lettere(config, formato)
    if lettere and (scritti := re.findall(rf"(?<![A-Z0-9])[{''.join(lettere)}][0-9]{{{len(piano) - 1}}}(?![A-Z0-9])", nome_ifc.upper())):
        return piano in scritti
    a, b = livello_codice(lettere, piano), livello_nome(nome_ifc)
    if a is None or b is None:
        return None
    if a == "copertura" and b != "copertura":  # il terrazzo di un piano può stare nel piano stesso
        return None
    return a == b


# --------------------------------------------------------------------------- elementi con il loro codice


class Categorie:
    """Categorie degli asset scritte nell'ontologia dell'ente e classi IFC a cui corrispondono."""

    def __init__(self, o: O.Ontologia | None = None):
        self.per_categoria: dict[str, list[tuple[str | None, str | None]]] = {}
        for c in (o.classi.values() if o else ()):
            if c.codice_categoria:
                self.per_categoria.setdefault(c.codice_categoria.strip().upper(), []).append(o.ifc(c.codice))
        self.nomi = set(self.per_categoria)
        self._memoria: dict[tuple, bool | None] = {}

    def adatta(self, categoria: str, classe: str, tipo: str | None, versione: str) -> bool | None:
        """La classe IFC dell'elemento è fra quelle della categoria? None se l'ontologia non lo dice."""
        chiave = (categoria, classe, tipo, versione)
        if chiave not in self._memoria:
            attese = [(i, p) for i, p in self.per_categoria.get(categoria, []) if i]
            antenate = K.antenate(classe, versione)
            self._memoria[chiave] = None if not attese or not antenate else any(
                i in antenate and (not p or not tipo or p.upper() == tipo.upper()) for i, p in attese)  # fmt: skip
        return self._memoria[chiave]

    def classi(self, categoria: str) -> str:
        return ", ".join(sorted({f"{i} ({p})" if p else i for i, p in self.per_categoria.get(categoria, []) if i}))


@dataclass
class Modello:
    """Una versione da leggere: `elementi` sono le coppie (testata, elemento) dell'indice."""

    versione: str
    modello: str
    titolo: str
    elementi: Iterable[tuple[dict, dict]]


@dataclass
class Letto:
    """Un elemento a cui si applica una regola."""

    modello: Modello
    e: dict[str, Any]
    piano: str | None
    regola: dict[str, Any]
    classe: str
    ifc: str  # versione dello schema per la gerarchia delle classi
    codice: str
    chiave: str

    @property
    def nome(self) -> str:
        return " ".join(str(x) for x in (self.classe, f"«{self.e['nome']}»" if self.e.get("nome") else f"[{self.e.get('guid')}]"))

    def riferimento(self) -> dict[str, Any]:
        return {"versione": self.modello.versione, "guid": self.e.get("guid"), "id": self.e.get("id"), "classe": self.classe, "nome": self.e.get("nome")}


class _Regole:
    def __init__(self, config: dict[str, Any], tipo: str | None):
        self.per_classe = {c: r for r in config["regole"] if tipo in (None, r["tipo"]) for c in r["classi"]}
        # le classi delle altre regole valgono lo stesso: una regola più vicina toglie l'elemento da quella generale
        self.altre = {c for r in config["regole"] for c in r["classi"]} - self.per_classe.keys()
        self.memoria: dict[tuple[str, str], tuple[str, dict | None]] = {}

    def di(self, classe: Any, versione: str) -> tuple[str, dict[str, Any] | None]:
        if (chiave := (str(classe), versione)) not in self.memoria:
            nome = K.nome_ifc(str(classe)) or str(classe or "")
            vicina = next((c for c in K.antenate(nome, versione) or [nome] if c in self.per_classe or c in self.altre), None)
            self.memoria[chiave] = nome, self.per_classe.get(vicina) if vicina else None
        return self.memoria[chiave]


def _valore(e: dict[str, Any], campo: str, piani: dict) -> str:
    v = X.valori(e, campo, piani)
    return " ".join(str(v[0]).split()) if v and not isinstance(v[0], dict | list) else ""


def scorri(config: dict[str, Any], modelli: Iterable[Modello], tipo: str | None = None) -> Iterable[Letto]:
    regole = _Regole(config, tipo)
    for m in modelli:
        piani, di = {}, None
        for testata, e in m.elementi:
            if di is not testata or not piani:
                piani, di = X._piani(testata), testata
            versione = "IFC4X3" if str(testata.get("schema") or "").upper().startswith("IFC4X") else "IFC4"
            classe, regola = regole.di(e.get("classe"), versione)
            if regola is None:
                continue
            codice = _valore(e, regola["campo"], piani)[:MAX_CODICE]
            if regola["parte"] == "prima_parola":
                codice = codice.split(" ")[0]
            yield Letto(m, e, next(iter(X.valori(e, "piano", piani)), None), regola, classe, versione, codice, normale(codice))


# --------------------------------------------------------------------------- controllo di un modello


def controlla(config: dict[str, Any], categorie: Categorie, modelli: list[Modello], altri: list[Modello],
              sede: str | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:  # fmt: skip
    """(riepilogo, esiti) dei [modelli]. [altri]: gli altri modelli della sede, solo per i codici doppi. [sede]: il codice della
    sede in AURA (None: non si confronta). Lo stesso elemento (GUID) presente in due modelli non è un doppio."""
    esiti: list[dict[str, Any]] = []
    conti: Counter[str] = Counter()
    piani_ignoti: Counter[str] = Counter()
    con_codice = elementi = categorie_ignote = sedi_ignote = senza_guid = da_correggere = 0
    letti: list[Letto] = []
    memoria: dict[tuple, dict[str, Any]] = {}

    def aggiungi(x: Letto, tipo: str, motivo: str) -> None:
        conti[tipo] += 1
        if len(esiti) < MAX_ESITI:
            esiti.append({"chiave": f"{tipo}.{x.modello.modello[:8]}.{x.e.get('guid') or x.e.get('id')}", "tipo": CONTROLLI[tipo], **x.riferimento(),
                          "codice": x.codice or None, "piano": x.piano, "motivo": motivo, "box": x.e.get("box")})  # fmt: skip

    for x in scorri(config, modelli):
        elementi += 1
        senza_guid += not x.e.get("guid")
        if not x.codice:
            if x.regola["obbligatorio"]:
                da_correggere += 1
                aggiungi(x, "mancante", f"{nome_campo(x.regola['campo'])} è vuoto")
            continue
        con_codice += 1
        letti.append(x)
        chiave = (x.codice, tuple(x.regola["formati"]))
        if (r := memoria.get(chiave)) is None:
            r = memoria[chiave] = riconosci(config, x.regola["formati"], x.codice, categorie.nomi)
        prima = sum(conti.values())
        if not r["valido"]:
            aggiungi(x, "formato", f"«{x.codice}» nel segmento «{r['segmento']}»: {r['motivo']} (formato «{r['formato']}»)")
        else:
            letto = r["letto"]
            if letto.get("sede") or letto.get("ambito"):
                if sede is None:
                    sedi_ignote += 1
                elif not sede_uguale(letto, sede):
                    aggiungi(x, "sede", f"«{x.codice}» è della sede {letto.get('ambito', '')}{letto.get('sede', '')}, il modello è della sede {sede}")
            if letto.get("piano") and x.piano:
                uguale = stesso_piano(config, r["formato"], letto["piano"], str(x.piano))
                if uguale is None:
                    piani_ignoti[str(x.piano)] += 1
                elif not uguale:
                    aggiungi(x, "piano", f"«{x.codice}» dice {letto['piano']}, nel modello l'elemento è in «{x.piano}»")
            if letto.get("categoria"):
                tipo_ifc = x.e.get("tipo_predefinito")
                adatta = categorie.adatta(letto["categoria"].upper(), x.classe, tipo_ifc, x.ifc)
                if adatta is None:
                    categorie_ignote += 1
                elif not adatta:
                    aggiungi(x, "categoria", f"«{x.codice}» è della categoria {letto['categoria']} ({categorie.classi(letto['categoria'].upper())}), "
                                             f"l'elemento è {x.classe}{f' ({tipo_ifc})' if tipo_ifc else ''}")  # fmt: skip
        x.e = {k: x.e.get(k) for k in ("guid", "id", "nome", "box")}  # il resto dell'elemento non serve più
        da_correggere += sum(conti.values()) > prima

    dove: dict[str, list[Letto]] = {}
    cercati = {x.chiave for x in letti if x.regola["unico"] == "sede"}
    for x in letti:
        dove.setdefault(x.chiave, []).append(x)
    fuori: dict[str, list[Letto]] = {}
    for x in scorri(config, altri) if cercati else ():
        if x.codice and x.chiave in cercati:
            x.e = {k: x.e.get(k) for k in ("guid", "id", "nome")}
            fuori.setdefault(x.chiave, []).append(x)
    gia = {(e["versione"], e["guid"], e["id"]) for e in esiti}
    for x in letti:
        if x.regola["unico"] == "no":
            continue
        uguali = [y for y in dove[x.chiave] if (y.modello is x.modello or x.regola["unico"] == "sede")]
        if x.regola["unico"] == "sede":
            uguali += fuori.get(x.chiave, [])
        uguali = [y for y in uguali if y is not x and not (y.modello is not x.modello and y.e.get("guid") == x.e.get("guid"))]
        if uguali:
            y = uguali[0]
            in_quale = "" if y.modello is x.modello else f" del modello «{y.modello.titolo}»"
            altri_n = f" e altri {len(uguali) - 1}" if len(uguali) > 1 else ""
            aggiungi(x, "doppio", f"«{x.codice}» è anche in {y.nome}{in_quale}{altri_n}")
            da_correggere += (x.modello.versione, x.e.get("guid"), x.e.get("id")) not in gia
    return {
        "controllo": "codici", "elementi": elementi, "con_codice": con_codice, "da_correggere": da_correggere,
        "per_tipo": {CONTROLLI[k]: conti[k] for k in CONTROLLI if conti[k]}, "esiti": sum(conti.values()), "troncato": sum(conti.values()) > len(esiti),
        "non_confrontati": {"piani": [{"nome": n, "elementi": c} for n, c in piani_ignoti.most_common(50)], "categorie": categorie_ignote,
                            "sede": sedi_ignote}, "senza_guid": senza_guid,
    }, esiti  # fmt: skip


def nome_campo(campo: str) -> str:
    return CAMPI.get(campo) or campo.removeprefix("pset.")


def sede_uguale(letto: dict[str, str], sede: str) -> bool:
    """Il codice della sede in AURA può comprendere l'ambito («1ABC») o no («ABC»)."""
    s, a, b = normale(sede), letto.get("ambito", "").upper(), letto.get("sede", "").upper()
    if not b:
        return s[:-3] == a if a.isdigit() else s.startswith(a)
    return s == a + b or (not a and s[-3:] == b and s[:-3].isdigit()) or (bool(a) and s == b)


# --------------------------------------------------------------------------- confronto con l'elenco del gestionale

COLONNE = ("codice", "descrizione", "sede", "piano")
PROPOSTE = {"codice": ("codice locale", "codice asset", "codice impianto", "codice", "cod", "id"), "descrizione": ("descrizione", "denominazione", "nome"),
            "sede": ("codice sede", "sede", "edificio"), "piano": ("piano", "codice piano", "livello")}  # fmt: skip


def norma_associazione(a: Any, titoli: list[str]) -> dict[str, Any]:
    """{codice, descrizione, sede, piano: titolo della colonna, dati: [{colonna, campo}], scarto: percentuale}."""
    if not isinstance(a, dict):
        raise ConfigurazioneNonValida("Mancano le colonne associate")
    r: dict[str, Any] = {}
    for k in COLONNE:
        if titolo := a.get(k):
            if titolo not in titoli:
                raise ConfigurazioneNonValida(f"Nel file non c'è la colonna «{titolo}»")
            r[k] = titolo
    if "codice" not in r:
        raise ConfigurazioneNonValida("Indicare la colonna con il codice")
    dati = []
    for d in _elenco(a.get("dati"))[:20]:
        colonna, campo = (d.get("colonna"), _testo(d.get("campo"), 300)) if isinstance(d, dict) else (None, "")
        if colonna not in titoli:
            raise ConfigurazioneNonValida(f"Nel file non c'è la colonna «{colonna}»")
        if campo != "nome_lungo":
            try:
                X.controlla_campo(campo)
            except X.RicercaNonValida as e:
                raise ConfigurazioneNonValida(f"Colonna «{colonna}»: {e}") from e
        dati.append({"colonna": colonna, "campo": campo})
    try:
        scarto = float(a.get("scarto") if a.get("scarto") is not None else 1)
    except (TypeError, ValueError):
        scarto = -1
    if not 0 <= scarto <= 50:
        raise ConfigurazioneNonValida("Lo scarto ammesso fra i numeri va da 0 a 50 per cento")
    return r | {"dati": dati, "scarto": scarto}


def proponi(titoli: list[str], ricordata: dict[str, Any] | None) -> dict[str, Any]:
    """L'associazione dell'ultima volta per le colonne che ci sono ancora, poi quelle che si riconoscono dal titolo."""
    piatti = {_piatto(t): t for t in reversed(titoli)}
    r: dict[str, Any] = {}
    for k in COLONNE:
        if ricordata:  # le colonne lasciate vuote restano vuote
            r[k] = ricordata.get(k) if ricordata.get(k) in titoli else None
        if not r.get(k) and (not ricordata or ricordata.get(k)):
            r[k] = next((piatti[p] for p in PROPOSTE[k] if p in piatti), None)
    dati = [d for d in (ricordata or {}).get("dati") or [] if d.get("colonna") in titoli]
    return r | {"dati": dati, "scarto": (ricordata or {}).get("scarto", 1)}


def estrai(titoli: list[str], righe: list[list[Any]], associazione: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """Solo le colonne associate (le altre non entrano in AURA) e quante righe sono senza codice."""
    posto = {t: i for i, t in reversed(list(enumerate(titoli)))}

    def cella(r: list[Any], titolo: str | None) -> Any:
        v = r[posto[titolo]] if titolo else None
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return v if v is None or isinstance(v, int | float | bool) else (v.isoformat() if hasattr(v, "isoformat") else str(v).strip()[:1000])

    fuori, vuote = [], 0
    for r in righe:
        codice = _testo(cella(r, associazione["codice"]), MAX_CODICE)
        if not codice:
            vuote += 1
            continue
        riga = {"codice": codice, **{k: cella(r, associazione.get(k)) for k in COLONNE[1:] if associazione.get(k)}}
        riga["dati"] = {d["colonna"]: cella(r, d["colonna"]) for d in associazione["dati"]}
        fuori.append({k: v for k, v in riga.items() if v not in (None, "", {})})
    return fuori, vuote


def _uguali(a: Any, b: Any, scarto: float) -> bool:
    x, y = X._numero(a), X._numero(b)
    if x is not None and y is not None:
        return abs(x - y) <= max(1e-9, abs(y) * scarto / 100)
    if isinstance(a, bool) or isinstance(b, bool):
        return X._BOOLEANI.get(X._normale(a), X._normale(a)) == X._BOOLEANI.get(X._normale(b), X._normale(b))
    return _piatto(str(a)) == _piatto(str(b))


def confronta(config: dict[str, Any], categorie: Categorie, tipo: str, modelli: list[Modello], elenco: list[dict[str, Any]],
              associazione: dict[str, Any], sede: str | None) -> dict[str, Any]:  # fmt: skip
    """Codici solo nel modello, solo nel gestionale, in entrambi con dati diversi o uguali. Dell'elenco si guardano le righe della
    [sede], riconosciute dalla colonna associata o, se non c'è, dal codice."""
    formati = list(dict.fromkeys(f for r in config["regole"] if r["tipo"] == tipo for f in r["formati"]))
    if not formati:
        raise ConfigurazioneNonValida(f"Nessuna regola dice dove sta il codice {'dei locali' if tipo == 'locali' else 'degli asset'} nel modello")
    gestionale: dict[str, dict[str, Any]] = {}
    doppi, altre_sedi, sede_ignota = 0, 0, 0
    for r in elenco:
        if sede:
            if scritta := r.get("sede"):
                sua = normale(str(scritta).split(" – ")[0].split(" - ")[0])
                uguale: bool | None = sua == normale(sede) or normale(scritta) == normale(sede)
            else:
                # l'elenco può usare un separatore diverso da quello del formato
                letto = next((x["letto"] for c in (r["codice"], normale(r["codice"])) if (x := riconosci(config, formati, c, categorie.nomi))["letto"].get("sede")), {})
                uguale = sede_uguale(letto, sede) if letto.get("sede") else None
            if uguale is None:
                sede_ignota += 1
            if not uguale:
                altre_sedi += uguale is False
                continue
        chiave = normale(r["codice"])
        doppi += chiave in gestionale
        gestionale.setdefault(chiave, r)
    nel_modello: dict[str, list[tuple[Letto, dict[str, Any]]]] = {}
    senza_codice = 0
    campi = [d["campo"] for d in associazione["dati"]]
    for x in scorri(config, modelli, tipo):
        if not x.codice:
            senza_codice += 1
            continue
        nel_modello.setdefault(x.chiave, []).append((x, {c: X.valori(x.e, c, {}) if c != "piano" else [x.piano] if x.piano else [] for c in campi}))
        x.e = {k: x.e.get(k) for k in ("guid", "id", "nome")}
    righe, piani_ignoti = [], Counter()
    for chiave in sorted(nel_modello.keys() | gestionale.keys()):
        g, m = gestionale.get(chiave), nel_modello.get(chiave, [])
        differenze = []
        if g and m:
            for d in associazione["dati"]:
                atteso = (g.get("dati") or {}).get(d["colonna"])
                valori = [v for _, x in m for v in x[d["campo"]]]
                if atteso is None and not valori:
                    continue
                if atteso is None or not any(_uguali(v, atteso, associazione["scarto"]) for v in valori):
                    differenze.append({"dato": d["colonna"], "modello": X._cella(list(dict.fromkeys(valori))), "gestionale": atteso})
            if g.get("piano") and m[0][0].piano:
                piano, nome = str(g["piano"]), str(m[0][0].piano)
                r = riconosci(config, formati, m[0][0].codice, categorie.nomi)
                esito = True if _piatto(piano) == _piatto(nome) else stesso_piano(config, r["formato"], piano.upper(), nome)
                if esito is None and (a := livello_nome(piano)) is not None and (b := livello_nome(nome)) is not None:
                    esito = a == b
                if esito is None:
                    piani_ignoti[nome] += 1
                elif not esito:
                    differenze.append({"dato": "Piano", "modello": nome, "gestionale": piano})
        righe.append({"esito": "solo_modello" if g is None else "solo_gestionale" if not m else "diversi" if differenze else "uguali",
                      "codice": m[0][0].codice if m else g["codice"], "descrizione": g.get("descrizione") if g else None,
                      "piano": m[0][0].piano if m else g.get("piano"), "differenze": differenze, "elementi": [x.riferimento() for x, _ in m]})  # fmt: skip
    conti = Counter(r["esito"] for r in righe)
    note = []
    if sede_ignota:
        note.append(f"{sede_ignota} righe dell'elenco non dicono di quale sede sono: non sono comprese. Associare la colonna della sede o correggere il codice.")
    if doppi:
        note.append(f"{doppi} righe dell'elenco ripetono un codice già presente: vale la prima.")
    if piani_ignoti:
        note.append("Piani non confrontati, perché il nome non dice il livello: " + ", ".join(n for n, _ in piani_ignoti.most_common(10))
                    + ". Si associano nei formati.")  # fmt: skip
    if senza_codice:
        note.append(f"{senza_codice} elementi del modello sono senza codice: li elenca il controllo dei codici.")
    return {"riepilogo": {k: conti[k] for k in ("solo_modello", "solo_gestionale", "diversi", "uguali")} | {"altre_sedi": altre_sedi}, "righe": righe, "note": note}
