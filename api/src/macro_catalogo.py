"""Catalogo delle operazioni per le macro (progettazione/aura_macro.md): si ricava dalle rotte, senza scrivere altro.

Per ogni rotta: nome (endpoint), metodo, percorso, descrizione (docstring), classe (common/macro/sicurezza.py), permessi controllati (dai
decoratori) e campi. I campi si trovano leggendo con `ast` il codice della vista e delle funzioni che chiama: i modelli pydantic passati a
corpo(), parametri(), modulo(), i campi di file_caricato() e le letture dirette di request.args, form, files e get_json(). Dove i nomi si
decidono durante l'esecuzione il gruppo è «aperto»: il controllo delle procedure avvisa invece di segnalare un errore.

    python3 api/src/macro_catalogo.py            confronta con common/macro/dati (esce con 1 se non è aggiornato)
    python3 api/src/macro_catalogo.py --scrivi   riscrive common/macro/dati/operazioni.json e operazioni.md
"""

from __future__ import annotations

import ast
import importlib
import inspect
import json
import sys
import textwrap
import threading
from pathlib import Path
from typing import Any

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]

from pydantic import BaseModel

from common.macro import sicurezza as S
from common.macro.catalogo import FILE, Campo, Catalogo, Operazione, dal_file

_LETTORI = {"corpo": "corpo", "parametri": "parametri", "modulo": "modulo"}
_ATTRIBUTI = {"args": "parametri", "form": "modulo", "files": "file"}
_PROFONDITA = 5
_TIPI = {"string": "testo", "integer": "intero", "number": "numero", "boolean": "si_no", "array": "elenco", "object": "oggetto"}


def _tipo(s: dict[str, Any], definizioni: dict[str, Any]) -> tuple[str, list[Any] | None]:
    """(tipo, valori) di un campo dello schema JSON di pydantic."""
    if "$ref" in s:
        return _tipo(definizioni.get(s["$ref"].rsplit("/", 1)[-1], {}), definizioni)
    if "allOf" in s:
        return _tipo(s["allOf"][0], definizioni)
    if "anyOf" in s:
        rami = [x for x in s["anyOf"] if x.get("type") != "null"]
        tipi = [_tipo(x, definizioni) for x in rami]
        if len(tipi) == 1:
            return tipi[0]
        return " o ".join(dict.fromkeys(t for t, _ in tipi if t)), None
    if "enum" in s:
        return "scelta", list(s["enum"])
    if "const" in s:
        return "scelta", [s["const"]]
    if s.get("format") in ("date", "date-time"):
        return {"date": "data", "date-time": "data e ora"}[s["format"]], None
    if s.get("type") == "array":
        dentro = s.get("items") or {}
        t, _ = _tipo(dentro, definizioni)
        if t == "oggetto" and (campi := _proprieta(dentro, definizioni)):
            t = "{" + ", ".join(campi) + "}"
        return f"elenco di {t}" if t else "elenco", None
    if s.get("type") == "object" and (campi := _proprieta(s, definizioni)):
        return "oggetto {" + ", ".join(campi) + "}", None
    return _TIPI.get(s.get("type", ""), ""), None


def _proprieta(s: dict[str, Any], definizioni: dict[str, Any]) -> list[str]:
    if "$ref" in s:
        s = definizioni.get(s["$ref"].rsplit("/", 1)[-1], {})
    obbligatori = s.get("required", [])
    return [n + ("*" if n in obbligatori else "") for n in s.get("properties", {})]


def _campi_modello(m: type[BaseModel]) -> tuple[list[Campo], bool]:
    """I campi di un modello pydantic e se ne accetta altri."""
    try:
        schema = m.model_json_schema()
    except Exception:  # noqa: BLE001 - un tipo senza schema JSON: bastano nomi e obbligatorietà
        return [Campo(f.alias or n, f.is_required()) for n, f in m.model_fields.items()], False
    definizioni = schema.get("$defs", {})
    uscita = []
    for nome, s in schema.get("properties", {}).items():
        tipo, valori = _tipo(s, definizioni)
        uscita.append(Campo(nome, nome in schema.get("required", []), tipo, valori))
    return uscita, m.model_config.get("extra") == "allow"


class _Vista:
    """Raccoglie i campi letti da una vista e dalle funzioni che chiama."""

    def __init__(self) -> None:
        self.campi: dict[str, dict[str, Campo]] = {g: {} for g in ("parametri", "corpo", "modulo", "file")}
        self.aperti: set[str] = set()
        self.voci: list[str] = []
        self.viste: set[tuple[int, frozenset]] = set()

    def aggiungi(self, gruppo: str, c: Campo) -> None:
        vecchio = self.campi[gruppo].get(c.nome)
        if vecchio is None or (c.tipo and not vecchio.tipo) or (c.obbligatorio and not vecchio.obbligatorio):
            self.campi[gruppo][c.nome] = c

    def modello(self, gruppo: str, m: Any) -> None:
        if isinstance(m, type) and issubclass(m, BaseModel):
            campi, altri = _campi_modello(m)
            for c in campi:
                self.aggiungi(gruppo, c)
            if altri:
                self.aperti.add(gruppo)
        else:
            self.aperti.add(gruppo)

    def funzione(self, f: Any, sorgenti: dict[str, str], livello: int = 0, costanti: dict[str, str] | None = None) -> None:
        """[sorgenti]: parametri di [f] che contengono un gruppo intero (nome → corpo, modulo…); [costanti]: quelli con un testo fisso, di solito
        il nome del campo da leggere (`_intero("entro")`)."""
        f = inspect.unwrap(f)
        chiave = (id(f), frozenset([*sorgenti.items(), *(costanti or {}).items()]))
        if livello > _PROFONDITA or chiave in self.viste or not hasattr(f, "__code__"):
            return
        self.viste.add(chiave)
        try:
            albero = ast.parse(textwrap.dedent(inspect.getsource(f)))
        except (OSError, SyntaxError, TypeError):
            return
        nodo = next((n for n in ast.walk(albero) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda)), None)
        if nodo is not None:
            _Lettura(self, f, dict(sorgenti), livello, costanti or {}).leggi(nodo)


class _Lettura(ast.NodeVisitor):
    def __init__(self, vista: _Vista, f: Any, sorgenti: dict[str, str], livello: int, costanti: dict[str, str]):
        self.v, self.f, self.sorgenti, self.livello = vista, f, sorgenti, livello
        self.nomi = dict(getattr(f, "__globals__", {}))
        if f.__closure__:
            for n, c in zip(f.__code__.co_freevars, f.__closure__, strict=True):
                try:
                    self.nomi[n] = c.cell_contents
                except ValueError:
                    pass
        self.nomi |= costanti

    def visit_ImportFrom(self, n: ast.ImportFrom) -> None:  # import dentro la vista
        if n.level == 0 and n.module and n.module.split(".")[0] in _MODULI_AURA:
            modulo = importlib.import_module(n.module)
            self.nomi |= {a.asname or a.name: getattr(modulo, a.name, None) for a in n.names}

    def leggi(self, nodo: ast.AST) -> None:
        corpo = nodo.body if isinstance(nodo.body, list) else [nodo.body]
        for x in corpo:
            self.visit(x)

    def risolvi(self, n: ast.AST) -> Any:
        """L'oggetto Python di un nome o di modulo.nome; None se non si sa."""
        if isinstance(n, ast.Name):
            return self.nomi.get(n.id)
        if isinstance(n, ast.Attribute):
            base = self.risolvi(n.value)
            return getattr(base, n.attr, None) if inspect.ismodule(base) or isinstance(base, type) else None
        return None

    def costante(self, n: ast.AST) -> Any:
        if isinstance(n, ast.Constant):
            return n.value
        v = self.risolvi(n)
        return v if isinstance(v, str) else None

    def gruppo(self, n: ast.AST) -> str | None:
        """Il gruppo di dati della richiesta contenuto intero nell'espressione [n]."""
        if isinstance(n, ast.Name):
            return self.sorgenti.get(n.id)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "request":
            return _ATTRIBUTI.get(n.attr) or ("corpo" if n.attr == "json" else None)
        if isinstance(n, ast.Call):
            if isinstance(n.func, ast.Attribute):
                if n.func.attr == "get_json":
                    return "corpo"
                if n.func.attr in ("to_dict", "copy"):
                    return self.gruppo(n.func.value)
            if isinstance(n.func, ast.Name) and n.func.id == "dict" and n.args:
                return self.gruppo(n.args[0])
            f = self.risolvi(n.func)  # una funzione breve che restituisce il corpo JSON
            if inspect.isfunction(f) and (g := _restituisce(f)):
                return g
        if isinstance(n, ast.BoolOp):
            return next((g for x in n.values if (g := self.gruppo(x))), None)
        if isinstance(n, ast.IfExp):
            return self.gruppo(n.body) or self.gruppo(n.orelse)
        if isinstance(n, ast.Await | ast.NamedExpr):
            return self.gruppo(n.value)
        return None

    def visit_Assign(self, n: ast.Assign) -> None:
        for t in n.targets:
            coppie = [(t, n.value)]
            if isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) and len(t.elts) == len(n.value.elts):
                coppie = list(zip(t.elts, n.value.elts, strict=True))
            for nome, valore in coppie:
                if isinstance(nome, ast.Name):
                    if g := self.gruppo(valore):
                        self.sorgenti[nome.id] = g
                    else:
                        self.sorgenti.pop(nome.id, None)
        self.generic_visit(n)

    def visit_NamedExpr(self, n: ast.NamedExpr) -> None:
        if g := self.gruppo(n.value):
            self.sorgenti[n.target.id] = g
        self.generic_visit(n)

    def _nome(self, gruppo: str, n: ast.AST, obbligatorio: bool = False) -> None:
        c = self.costante(n)
        if isinstance(c, str):
            self.v.aggiungi(gruppo, Campo(c, obbligatorio, "file" if gruppo == "file" else ""))
        elif isinstance(n, ast.Name) and n.id in getattr(self, "elenchi", {}):
            for x in self.elenchi[n.id]:
                self.v.aggiungi(gruppo, Campo(x, False, "file" if gruppo == "file" else ""))
        else:
            self.v.aperti.add(gruppo)

    def _elenco(self, bersaglio: ast.AST, iterabile: ast.AST) -> None:
        """for k in ("a", "b"): … → k vale a, b."""
        valori = None
        if isinstance(iterabile, ast.Tuple | ast.List | ast.Set) and all(isinstance(self.costante(x), str) for x in iterabile.elts):
            valori = [self.costante(x) for x in iterabile.elts]
        else:
            v = self.risolvi(iterabile)
            if isinstance(v, tuple | list | set | frozenset | dict) and all(isinstance(x, str) for x in v):
                valori = sorted(v) if isinstance(v, set | frozenset) else list(v)
        if isinstance(bersaglio, ast.Name) and valori is not None:
            self.elenchi = {**getattr(self, "elenchi", {}), bersaglio.id: valori}
        if (g := self.gruppo(iterabile)) or (isinstance(iterabile, ast.Call) and isinstance(iterabile.func, ast.Attribute)
                                             and iterabile.func.attr in ("items", "keys", "values", "lists") and (g := self.gruppo(iterabile.func.value))):
            self.v.aperti.add(g)

    def visit_For(self, n: ast.For) -> None:
        self._elenco(n.target, n.iter)
        self.generic_visit(n)

    visit_AsyncFor = visit_For

    def visit_comprehension(self, n: ast.comprehension) -> None:
        self._elenco(n.target, n.iter)
        self.generic_visit(n)

    def _comprensione(self, n: Any) -> None:  # prima i cicli, poi il valore
        for g in n.generators:
            self.visit(g)
        for x in ([n.key, n.value] if isinstance(n, ast.DictComp) else [n.elt]):
            self.visit(x)

    visit_ListComp = visit_SetComp = visit_DictComp = visit_GeneratorExp = _comprensione

    def visit_Subscript(self, n: ast.Subscript) -> None:
        if (g := self.gruppo(n.value)) and isinstance(n.ctx, ast.Load):
            self._nome(g, n.slice, obbligatorio=g == "file")
        self.generic_visit(n)

    def visit_Compare(self, n: ast.Compare) -> None:
        for op, destra in zip(n.ops, n.comparators, strict=True):
            if isinstance(op, ast.In | ast.NotIn) and (g := self.gruppo(destra)):
                self._nome(g, n.left)
        self.generic_visit(n)

    def visit_Call(self, n: ast.Call) -> None:
        f = n.func
        if isinstance(f, ast.Attribute) and f.attr in ("get", "getlist", "pop") and n.args and (g := self.gruppo(f.value)):
            self._nome(g, n.args[0])
            for x in n.args[1:]:
                self.visit(x)
            return
        nome = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
        oggetto = self.risolvi(f)
        if nome in _LETTORI and getattr(oggetto, "__module__", "") == "web" and n.args:
            self.v.modello(_LETTORI[nome], self.risolvi(n.args[0]))
            return
        if nome == "file_caricato" and getattr(oggetto, "__module__", "") == "web":
            c = self.costante(n.args[0]) if n.args else "file"
            if isinstance(c, str):
                self.v.aggiungi("file", Campo(c, True, "file"))
            else:
                self.v.aperti.add("file")
            return
        if nome in ("allegato_foglio", "formato_foglio") and getattr(oggetto, "__module__", "") == "web":
            if nome == "formato_foglio" or not (len(n.args) > 3 or any(k.arg == "formato" for k in n.keywords)):
                self.v.aggiungi("parametri", Campo("formato", False, "scelta", ["xlsx", "ods", "csv"]))
        if nome == "limite_righe" and getattr(oggetto, "__module__", "") == "web":
            self.v.aggiungi("parametri", Campo("righe", False, "scelta", ["tutte"]))
        if nome in ("model_validate", "_valida") and any(self.gruppo(x) for x in n.args):
            modello = self.risolvi(f.value) if nome == "model_validate" and isinstance(f, ast.Attribute) else self.risolvi(n.args[0])
            gruppo = next(g for x in n.args if (g := self.gruppo(x)))
            if isinstance(modello, type) and issubclass(modello, BaseModel):
                self.v.modello(gruppo, modello)
                return
        if nome == "verifica_voce" and n.args:
            v = self.costante(n.args[0])
            livello = self.costante(n.args[1]) if len(n.args) > 1 else None
            if isinstance(v, str) and isinstance(livello, str):
                self.v.voci.append(f"{v}:{livello}")
        # una funzione di AURA: si entra, seguendo i dati della richiesta passati come argomenti
        f_vera = oggetto
        if inspect.isfunction(inspect.unwrap(f_vera)) if callable(f_vera) and not isinstance(f_vera, type) else False:
            dentro = inspect.unwrap(f_vera)
            if getattr(dentro, "__module__", "").split(".")[0] in _MODULI_AURA:
                nomi = list(inspect.signature(dentro).parameters)
                passati = {nomi[i]: g for i, x in enumerate(n.args) if i < len(nomi) and (g := self.gruppo(x))}
                passati |= {k.arg: g for k in n.keywords if k.arg and (g := self.gruppo(k.value))}
                modelli = [self.risolvi(x) for x in n.args]
                for m in modelli:  # aiuti dei router: leggi(ModelloIn)
                    if isinstance(m, type) and issubclass(m, BaseModel):
                        for g in _legge(dentro):
                            self.v.modello(g, m)
                if passati or getattr(dentro, "__module__", "") not in ("web", "deps"):
                    costanti = {nomi[i]: c for i, x in enumerate(n.args) if i < len(nomi) and isinstance(c := self.costante(x), str)}
                    costanti |= {k.arg: c for k in n.keywords if k.arg and isinstance(c := self.costante(k.value), str)}
                    self.v.funzione(dentro, passati, self.livello + 1, costanti)
            else:  # tutto il gruppo a una funzione di common: i suoi campi non si conoscono
                self.v.aperti.update(g for x in n.args if (g := self.gruppo(x)))
        elif nome in ("dict", "update", "validate_python"):
            self.v.aperti.update(g for x in n.args if (g := self.gruppo(x)))
        for k in n.keywords:
            if k.arg is None and (g := self.gruppo(k.value)):  # f(**dati)
                self.v.aperti.add(g)
        self.generic_visit(n)


_MODULI_AURA = {"routers", "deps", "web", "auth", "composizione", "precompilazione", "contabilita_lavori", "verbale", "ambito_bozze", "ricerca"}
_RESTITUISCE: dict[Any, str | None] = {}


def _restituisce(f: Any) -> str | None:
    """Il gruppo che una funzione breve restituisce intero (es. `return request.get_json(silent=True) or {}`)."""
    f = inspect.unwrap(f)
    if f in _RESTITUISCE:
        return _RESTITUISCE[f]
    _RESTITUISCE[f] = None
    if getattr(f, "__module__", "").split(".")[0] not in _MODULI_AURA:
        return None
    try:
        nodo = ast.parse(textwrap.dedent(inspect.getsource(f))).body[0]
    except (OSError, SyntaxError, TypeError):
        return None
    if not isinstance(nodo, ast.FunctionDef | ast.AsyncFunctionDef) or len(nodo.body) > 12:
        return None
    lettura = _Lettura(_Vista(), f, {}, 99, {})
    lettura.leggi(nodo)
    ritorni = [n for n in ast.walk(nodo) if isinstance(n, ast.Return) and n.value is not None]
    _RESTITUISCE[f] = next((g for r in ritorni if (g := lettura.gruppo(r.value))), None)
    return _RESTITUISCE[f]


def _legge(f: Any) -> list[str]:
    """I gruppi letti da un aiuto che riceve un modello come argomento (`_richiesta(FonteIn)`: JSON o modulo con i file)."""
    try:
        testo = inspect.getsource(f)
    except (OSError, TypeError):
        return []
    trovati = [g for n, g in _LETTORI.items() if f"{n}(" in testo.split(":", 1)[-1]]
    trovati += [g for pezzo, g in (("get_json", "corpo"), ("request.form", "modulo"), ("request.args", "parametri")) if pezzo in testo and g not in trovati]
    return trovati


def _permessi(f: Any) -> list[str]:
    """Le voci controllate dai decoratori della vista (`voce:livello`), dalle loro chiusure."""
    uscita: list[str] = []
    viste: set[int] = set()

    def guarda(g: Any, livello: int = 0) -> None:
        if id(g) in viste or livello > 12 or not hasattr(g, "__code__"):
            return
        viste.add(id(g))
        celle = {}
        for n, c in zip(g.__code__.co_freevars, g.__closure__ or (), strict=True):
            try:
                celle[n] = c.cell_contents
            except ValueError:
                pass
        if "voce" in celle and "livello" in celle:
            voci = celle["voce"] if isinstance(celle["voce"], tuple) else (celle["voce"],)
            livelli = celle["livello"] or "usa se scrive"
            if celle.get("scheda"):
                uscita.append(f"secondo i dati:{livelli}")
            uscita.extend(f"{v}:{livelli}" for v in voci if isinstance(v, str))
        elif celle.get("ruoli") and isinstance(celle["ruoli"], tuple):
            uscita.extend(f"ruolo {r}" for r in celle["ruoli"])
        for v in (*celle.values(), getattr(g, "__wrapped__", None)):
            if inspect.isfunction(v):
                guarda(v, livello + 1)

    guarda(f)
    return list(dict.fromkeys(uscita))


_ORDINE = {"GET": 0, "PUT": 1, "PATCH": 2, "POST": 3, "DELETE": 4}


def costruisci(app: Any) -> Catalogo:
    """Il catalogo delle rotte di [app]: qualche secondo, si fa una volta per processo (`catalogo`)."""
    gruppi: dict[str, list[tuple[str, str]]] = {}
    for r in app.url_map.iter_rules():
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}, key=_ORDINE.get):
            gruppi.setdefault(r.endpoint, []).append((m, r.rule))
    operazioni = []
    for nome in sorted(gruppi):
        rotte = sorted(gruppi[nome], key=lambda x: _ORDINE[x[0]])
        metodo = rotte[0][0]  # PUT e PATCH fanno la stessa cosa: basta uno
        classe = max((S.classe(nome, m) for m, _ in rotte), key=[S.LIBERA, S.CONFERMA, S.A_MANO, S.VIETATA].index)
        if classe == S.VIETATA:
            continue
        percorsi = list(dict.fromkeys(p for m, p in rotte if m == metodo))
        f = app.view_functions[nome]
        v = _Vista()
        v.funzione(f, {})
        campi = {g: list(c.values()) for g, c in v.campi.items()}
        # i campi letti dal form o dal JSON indifferentemente valgono per tutti e due; una lettura (GET) non ha corpo
        if metodo == "GET":
            campi["corpo"] = campi["modulo"] = campi["file"] = []
            v.aperti &= {"parametri"}
        # dentro la vista un file si legge con files.get e poi si controlla: per l'API è obbligatorio se è l'unico
        if len(campi["file"]) == 1 and nome not in _FILE_FACOLTATIVO:
            campi["file"][0].obbligatorio = True
        descrizione = " ".join((inspect.unwrap(f).__doc__ or "").split())
        operazioni.append(Operazione(
            nome=nome, metodo=metodo, percorso=percorsi[0], altri=percorsi[1:], descrizione=descrizione, classe=classe,
            voci=list(dict.fromkeys([*_permessi(f), *v.voci])), aperti=sorted(v.aperti), **campi))  # fmt: skip
    from common.patrimonio import tabelle as T
    from common.patrimonio.modelli import MODELLI

    tabelle = {}
    for t in MODELLI:
        fissi = T.campi_modificabili(t, nuova=True)
        tabelle[t] = [{k: x for k, x in {**c, "fisso": c["sola_lettura"] and c["campo"] in fissi}.items() if x not in (None, False, "")}
                      for c in T.descrivi(t) if not c["sistema"]]  # fmt: skip
    return Catalogo(operazioni, json.loads(json.dumps(tabelle, default=str)))


# rotte con un file che si può anche non mandare: c'è già in archivio (file_id) o si dà l'indirizzo della pagina
_FILE_FACOLTATIVO = frozenset({
    "anticorruzione.importa_procedimenti", "trasparenza.importa_procedimenti", "trasparenza.nuova_analisi", "trasparenza.nuova_estrazione",
    "performance.importa_obiettivi", "contabilita_collegamento.wsdl", "contabilita_prezzari.aggiorna_xpwe", "contabilita_prezzari.esame",
    "contabilita_prezzari.rapporto", "contabilita_prezzari.salva_nuovi",
    "esecuzione_materiali.carica_documento", "esecuzione_materiali.carica_prova", "esecuzione_sicurezza.carica_documento_cantiere",
    "esecuzione_sicurezza.carica_documento_impresa",
})  # fmt: skip
_serratura = threading.Lock()


def _del_file(app: Any) -> Catalogo | None:
    """La copia scritta da `--scrivi`, se ha le stesse rotte e le stesse classi dell'applicazione: leggerla costa un attimo, rifare l'analisi del
    codice secondi. Con una rotta in più o in meno si torna all'analisi."""
    try:
        c = dal_file()
    except (OSError, ValueError):
        return None
    classi: dict[str, list[str]] = {}
    for r in app.url_map.iter_rules():
        for m in r.methods - {"HEAD", "OPTIONS"}:
            classi.setdefault(r.endpoint, []).append(S.classe(r.endpoint, m))
    ordine = [S.LIBERA, S.CONFERMA, S.A_MANO, S.VIETATA].index
    attese = {n: k for n, cc in classi.items() if (k := max(cc, key=ordine)) != S.VIETATA}
    return c if attese == {n: o.classe for n, o in c.operazioni.items()} else None


def catalogo(app: Any) -> Catalogo:
    """Il catalogo dell'applicazione, preparato alla prima richiesta."""
    if (c := app.extensions.get("macro_catalogo")) is None:
        with _serratura:
            if (c := app.extensions.get("macro_catalogo")) is None:
                c = app.extensions["macro_catalogo"] = _del_file(app) or costruisci(app)
    return c


# --------------------------------------------------------------------------- copia per chi scrive le procedure


def testo_json(c: Catalogo) -> str:
    """Una operazione per riga: le differenze in git si leggono."""
    dati = c.a_dati()
    righe = ",\n".join("  " + json.dumps(o, ensure_ascii=False) for o in dati["operazioni"])
    tabelle = ",\n".join(f"  {json.dumps(t)}: [\n" + ",\n".join("    " + json.dumps(x, ensure_ascii=False) for x in cc) + "\n  ]"
                         for t, cc in dati["tabelle"].items())  # fmt: skip
    return f'{{"operazioni": [\n{righe}\n],\n"tabelle": {{\n{tabelle}\n}}}}\n'


def testo_md(c: Catalogo) -> str:
    import re

    righe = ["# Operazioni per le macro", "", "Scritto da `python3 api/src/macro_catalogo.py --scrivi`: non modificarlo a mano.",
             f"{len(c.operazioni)} operazioni. `*` = campo obbligatorio; «altri» = la rotta accetta campi che l'analisi non conosce.", "",
             "Classi: **libera**; **conferma** (il motore chiede sempre); **a_mano** (la macro non la esegue: `apri` e `istruzione`). Un'operazione libera con",
             "`conferma`, `forza`, `sostituisci`, `elimina` o `modalita: \"applica\"` chiede conferma.", "",
             "Le colonne delle tabelle di `patrimonio.*`: `python3 -m common.macro.controlla --tabella sedi`.", ""]  # fmt: skip
    area = None
    for o in c.operazioni.values():
        if (a := o.nome.split(".")[0]) != area:
            area = a
            righe += [f"## {a}", ""]
        percorso = re.sub(r"<any\([^)]*\):", "<", o.percorso)
        righe.append(f"- **{o.nome}** `{o.metodo} {percorso}` [{o.classe}]" + (f" {o.descrizione[:400]}" if o.descrizione else ""))
        for gruppo in ("parametri", "corpo", "modulo", "file"):
            campi = [f"{x.nome}{'*' if x.obbligatorio else ''}" + (f" ({'|'.join(map(str, x.valori))[:200]})" if x.valori else f" ({x.tipo[:120]})" if x.tipo and gruppo != "file" else "")
                     for x in getattr(o, gruppo)] + (["altri"] if gruppo in o.aperti else [])  # fmt: skip
            if campi:
                righe.append(f"  - {gruppo}: {', '.join(campi)}")
        if o.voci:
            righe.append(f"  - permesso: {', '.join(o.voci)}")
    return "\n".join(righe) + "\n"


def app_per_catalogo() -> Any:
    """L'applicazione senza database né servizi, solo per leggerne le rotte."""
    from common.config import Settings
    from main import create_app

    return create_app(Settings(database_url="sqlite+aiosqlite:///:memory:", jwt_secret="x" * 40))


def main() -> int:
    c = costruisci(app_per_catalogo())
    attesi = {FILE: testo_json(c), FILE.with_suffix(".md"): testo_md(c)}
    if "--scrivi" in sys.argv:
        FILE.parent.mkdir(exist_ok=True)
        for f, t in attesi.items():
            f.write_text(t, encoding="utf-8")
        print(f"{len(c.operazioni)} operazioni, {len(c.tabelle)} tabelle")
        return 0
    vecchi = [f.name for f, t in attesi.items() if not f.is_file() or f.read_text(encoding="utf-8") != t]
    print(f"Da aggiornare con --scrivi: {', '.join(vecchi)}" if vecchi else "Catalogo aggiornato")
    return 1 if vecchi else 0


if __name__ == "__main__":
    raise SystemExit(main())
