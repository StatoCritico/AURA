#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""File per gli assistenti e gli agenti AI: sito/AURA_PER_AGENTI.md e sito/llms.txt (solo libreria standard).

Lo chiama genera.py dopo aver scritto le pagine (così ancore e titoli sono quelli pubblicati); da solo:
    python3 sito/_build/genera_agenti.py     (equivale a genera.py: rigenera tutto il sito)

Fonti:
    _build/pagine/agenti/NN_*.md      testi fissi, in ordine di nome; ogni «## Titolo» è una sezione numerata
    _build/pagine/agenti/llms.txt     modello di llms.txt
    _build/dati/menu.json             voci, schede, sotto-schede (sezione «Il menu di AURA»)
    pagine generate                   titoli, descrizioni e ancore (mappa del sito, indice di llms.txt)
    codice di AURA (se c'è, accanto a sito/): api/src/strumenti_mcp.py (strumenti MCP: nomi, titoli, descrizioni,
    parametri, permessi; le descrizioni del codice sono già generiche), common/fasi_contratti.py
    (fasi 00-99), common/config.py (limiti MCP), CHANGELOG.md (versione)

Segnaposti nei testi fissi: {{MENU}}, {{MENU_UTENTE}}, {{FASI}}, {{STRUMENTI_MCP}}, {{MCP_LIMITE}},
{{MCP_FINESTRA}}, {{IN_ARRIVO}}, {{PROCEDURE}}, {{PROCEDURE_TOTALE}}, {{MAPPA_SITO}}, {{FONTI}}, {{INDICE}}, {{DATA}}, {{VERSIONE}}, {{BASE_URL}},
{{REPO}}, {{EUGENIO}}, {{PSEUDOMANIA}}. Collegamenti interni con @/percorso#ancora: diventano URL assoluti e
vengono controllati (file e ancora devono esistere tra le pagine generate).
"""
import ast
import datetime
import re
import sys
from pathlib import Path

QUI = Path(__file__).resolve().parent
TESTI = QUI / "pagine" / "agenti"
CODICE = QUI.parent.parent                       # radice del repository di AURA (sito/ è dentro)
FILE_MD = "AURA_PER_AGENTI.md"
FILE_LLMS = "llms.txt"
VIETATI = re.compile(r"ausl della romagna|ausl romagna|datitec", re.I)

g = None  # modulo genera (costanti e funzioni comuni), impostato da genera()


def _testo(h):
    return g.testo_puro(h)


def _data(ts):
    return datetime.date.fromtimestamp(ts).strftime("%d/%m/%Y")


# --- Fonti dal codice di AURA ----------------------------------------------------------------
def _ast(rel):
    f = CODICE / rel
    if not f.exists():
        g.avviso(f"{FILE_MD}: {rel} non trovato (sito fuori dal repository di AURA?): parte omessa")
        return None, None
    return ast.parse(f.read_text(encoding="utf-8")), f


def _assegnazioni(albero):
    out = {}
    for n in albero.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            out[n.targets[0].id] = n.value
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
            out[n.target.id] = n.value
    return out


def _valore_modulo(albero, modulo, nome):
    """Valore letterale di NOME nel modulo importato con «from PACCHETTO import MODULO» (per le f-string
    delle descrizioni, es. eurlex.TIPI); None se non si ricava."""
    for n in albero.body:
        if isinstance(n, ast.ImportFrom) and n.module and any((a.asname or a.name) == modulo for a in n.names):
            vero = next(a.name for a in n.names if (a.asname or a.name) == modulo)
            f = CODICE / (n.module.replace(".", "/") + "/" + vero + ".py")
            if not f.exists():
                return None
            nomi = _assegnazioni(ast.parse(f.read_text(encoding="utf-8")))
            try:
                return ast.literal_eval(nomi[nome]) if nome in nomi else None
            except ValueError:
                return None
    return None


def _descrizione(nodo, albero, nome):
    """Descrizione dello strumento: stringa letterale o f-string con «', '.join(modulo.NOME)»."""
    try:
        return ast.literal_eval(nodo)
    except ValueError:
        pass
    if isinstance(nodo, ast.JoinedStr):
        parti = []
        for v in nodo.values:
            if isinstance(v, ast.Constant):
                parti.append(str(v.value))
                continue
            e = getattr(v, "value", None)
            valore = None
            if (isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and e.func.attr == "join"
                    and isinstance(e.func.value, ast.Constant) and len(e.args) == 1
                    and isinstance(e.args[0], ast.Attribute) and isinstance(e.args[0].value, ast.Name)):
                x = _valore_modulo(albero, e.args[0].value.id, e.args[0].attr)
                if x is not None:
                    valore = e.func.value.value.join(str(k) for k in x)
            if valore is None:
                g.avviso(f"{FILE_MD}: parte non letterale nella descrizione dello strumento MCP {nome}: omessa")
                valore = "…"
            parti.append(valore)
        return "".join(parti)
    g.errore(f"{FILE_MD}: descrizione dello strumento MCP {nome} non letterale")
    return ""


def strumenti_mcp(fonti):
    """Strumenti del server MCP di AURA dal codice (api/src/strumenti_mcp.py, elenco STRUMENTI)."""
    albero, f = _ast("api/src/strumenti_mcp.py")
    if albero is None:
        return None
    fonti.add(f)
    nomi = _assegnazioni(albero)
    out = []
    for c in getattr(nomi.get("STRUMENTI"), "elts", []):
        if not (isinstance(c, ast.Call) and getattr(c.func, "id", "") == "Strumento"):
            continue
        try:
            nome, titolo = ast.literal_eval(c.args[0]), ast.literal_eval(c.args[1])
        except ValueError:
            g.errore(f"{FILE_MD}: strumento MCP con nome o titolo non letterale in {f.name}")
            continue
        descr = _descrizione(c.args[2], albero, nome) if len(c.args) > 2 else ""
        props, obbl = [], []
        sch = c.args[3] if len(c.args) > 3 else None
        if isinstance(sch, ast.Call) and sch.args and isinstance(sch.args[0], ast.Dict):
            props = [ast.literal_eval(k) for k in sch.args[0].keys]
            if len(sch.args) > 1 and isinstance(sch.args[1], ast.Tuple):
                obbl = [ast.literal_eval(e) for e in sch.args[1].elts]
        kw = {k.arg: k.value for k in c.keywords}
        voci = kw.get("voci")
        if isinstance(voci, ast.Name):
            voci = nomi.get(voci.id)
        voci = [ast.literal_eval(e) for e in getattr(voci, "elts", [])]
        ruoli = [e.attr.lower() for e in getattr(kw.get("ruoli"), "elts", []) if isinstance(e, ast.Attribute)]
        esterno = isinstance(kw.get("esterno"), ast.Constant) and kw["esterno"].value is True
        out.append({"nome": nome, "titolo": titolo, "descrizione": " ".join(descr.split()), "param": props, "obbl": obbl, "voci": voci,
                    "ruoli": ruoli, "esterno": esterno})
    if not out:
        g.errore(f"{FILE_MD}: nessuno strumento MCP letto da {f.name} (è cambiato il formato di STRUMENTI?)")
    return out


def fasi(fonti):
    albero, f = _ast("common/fasi_contratti.py")
    if albero is None:
        return None, None
    fonti.add(f)
    nomi = _assegnazioni(albero)
    gestioni = {k: ast.literal_eval(nomi[k]) for k in ("AMM", "RUP", "MISTA") if k in nomi}
    elenco = []
    for c in getattr(nomi.get("FASI_V06"), "elts", []):
        if isinstance(c, ast.Call) and len(c.args) >= 8:
            ges = c.args[7]
            elenco.append((ast.literal_eval(c.args[0]), ast.literal_eval(c.args[1]), ast.literal_eval(c.args[2]),
                           gestioni.get(getattr(ges, "id", ""), "?")))
    gruppi = ast.literal_eval(nomi["GRUPPI"]) if "GRUPPI" in nomi else []
    if not elenco or not gruppi:
        g.errore(f"{FILE_MD}: fasi non lette da {f.name} (FASI_V06 o GRUPPI cambiati?)")
    return elenco, gruppi


def limiti_mcp(fonti):
    f = CODICE / "common" / "config.py"
    if not f.exists():
        return "300", "15"
    fonti.add(f)
    t = f.read_text(encoding="utf-8")
    lim = re.search(r"mcp_limite_chiamate:\s*int\s*=\s*(\d+)", t)
    fin = re.search(r"mcp_finestra_minuti:\s*int\s*=\s*(\d+)", t)
    if not (lim and fin):
        g.avviso(f"{FILE_MD}: limiti MCP non trovati in common/config.py: uso 300 ogni 15 minuti")
    return (lim.group(1) if lim else "300"), (fin.group(1) if fin else "15")


def versione(fonti):
    f = CODICE / "CHANGELOG.md"
    if f.exists():
        fonti.add(f)
        m = re.search(r"^## (\d{1,2}/\d{1,2}/\d{4})", f.read_text(encoding="utf-8"), re.M)
        if m:
            return f"ramo `v1`, novità fino al {m.group(1)} ({g.BASE_URL}novita.html)"
    return f"ramo `v1` (novità: {g.BASE_URL}novita.html)"


# --- Parti generate --------------------------------------------------------------------------
def url(percorso, ancora=""):
    return f"{g.BASE_URL}{'' if percorso == 'index.html' else percorso}{'#' + ancora if ancora else ''}"


CHI_STANDARD = "Gruppi con «Usa» (modifica) o «Mostra» (sola consultazione) sulla scheda; Admin sempre «Usa»."


def mappa_permessi(menu):
    m = {}
    for v in menu["voci"]:
        m[v["chiave"]] = v["etichetta"]
        for s in v.get("schede", []):
            if s.get("permesso"):
                m[s["permesso"]] = f"{v['etichetta']} → {s['etichetta']}"
    return m


def sez_menu(menu):
    righe = []
    for i, v in enumerate(menu["voci"], 1):
        file = f"guida/{v['chiave']}.html"
        righe.append(f"### {v['etichetta']}\n")
        righe.append(f"{v.get('descrizione', '')}\n")
        righe.append(f"- Guida: {url(file)}")
        if not v.get("schede"):
            righe.append(f"- Permesso: sulla voce «{v['etichetta']}» (non ha schede).")
        if v.get("chi"):
            righe.append(f"- Chi la vede: {v['chi']}")
        if v.get("comandi"):
            righe.append(f"- Comandi: {' · '.join(v['comandi'])}")
        if v.get("schede"):
            righe.append(f"- Schede ({len(v['schede'])}): " + ", ".join(s["etichetta"] for s in v["schede"]))
        righe.append("")
        for s in v.get("schede", []):
            arr = " **[In arrivo]**" if s.get("in_arrivo") else ""
            righe.append(f"#### {v['etichetta']} → {s['etichetta']}{arr}\n")
            righe.append(f"- A cosa serve: {s.get('descrizione', '')}")
            if s.get("permesso"):
                righe.append(f"- Permesso: `{s['permesso']}`")
            chi = (s.get("chi") or "").strip()
            if chi.startswith(CHI_STANDARD):
                chi = chi[len(CHI_STANDARD):].strip()
            if chi:
                righe.append(f"- Chi la vede: {chi}")
            if s.get("comandi"):
                righe.append(f"- Comandi: {' · '.join(s['comandi'])}")
            righe.append(f"- Guida: {url(file, s['ancora'])}")

            def sotto(lista, rientro):
                for t in lista:
                    a = " **[In arrivo]**" if t.get("in_arrivo") else ""
                    righe.append(f"{rientro}- **{t['etichetta']}**{a}: {t.get('descrizione', '')} "
                                 f"→ {url(file, t['ancora'])}")
                    sotto(t.get("sottoschede", []), rientro + "  ")
            if s.get("sottoschede"):
                righe.append("- Sotto-schede:")
                sotto(s["sottoschede"], "  ")
            righe.append("")
    return "\n".join(righe).rstrip()


def sez_menu_utente(menu, scritte):
    ids = set(re.findall(r'\sid="([^"]+)"', scritte.get((g.SITO / "guida/home.html").resolve(), "")))
    righe = []
    for u in menu.get("menu_utente", []):
        ancora = next((a for a in (u.get("ancora"), u["chiave"], g.slug(u["etichetta"])) if a and a in ids), "")
        rif = f" → {url('guida/home.html', ancora)}" if ancora else ""
        righe.append(f"- **{u['etichetta']}**: {u.get('descrizione', '')}{rif}")
    return "\n".join(righe)


def sez_fasi(elenco, gruppi):
    if not elenco:
        return "Elenco delle fasi: @/guida/atti.html#fasi"
    righe = ["| Gruppo | Codice | Cartella | Gestione | Contenuto |", "|---|---|---|---|---|"]
    for cod, cart, cont, ges in elenco:
        n = int(cod)
        gr = next((f"{nome} {da:02d}" + (f"-{a:02d}" if a != da else "") for da, a, _k, nome, _d in gruppi if da <= n <= a), "")
        righe.append(f"| {gr} | {cod} | `{cart}` | {ges} | {cont[:1].upper() + cont[1:]} |")
    liberi = [f"{nome} {da:02d}-{a:02d} ({d[:1].lower() + d[1:]})" for da, a, _k, nome, d in gruppi
              if not any(da <= int(c) <= a for c, *_ in elenco)]
    if liberi:
        righe.append("")
        righe.append("Gruppi senza fasi predefinite: " + "; ".join(liberi) + ". I codici non elencati sono liberi "
                     "per fasi aggiunte dall'amministratore (gestione: Amministrativi in 00-29, RUP altrove).")
    return "\n".join(righe)


def sez_strumenti(strumenti, menu):
    perm = mappa_permessi(menu)
    if strumenti is None:  # codice non disponibile
        return "Elenco non disponibile: il file è stato generato fuori dal repository di AURA."
    righe = [f"{len(strumenti)} strumenti, tutti di sola lettura:", "",
             "| Strumento | Titolo | Cosa fa | Parametri (obbligatori in grassetto) | Visibile con il permesso su | "
             "Fonte esterna |", "|---|---|---|---|---|---|"]
    for s in strumenti:
        par = ", ".join(f"**`{p}`**" if p in s["obbl"] else f"`{p}`" for p in s["param"]) or "–"
        voci = []
        for v in s["voci"]:
            if v not in perm:
                g.avviso(f"{FILE_MD}: voce «{v}» dello strumento {s['nome']} non trovata in menu.json")
            voci.append(perm.get(v, v))
        chi = " oppure ".join(voci) or "–"
        if s["ruoli"]:
            chi += f" (ruolo {', '.join(s['ruoli'])})"
        righe.append(f"| `{s['nome']}` | {s['titolo']} | {s['descrizione'].replace('|', '/')} | {par} | {chi} | "
                     f"{'sì' if s['esterno'] else 'no'} |")
    return "\n".join(righe)


def sez_in_arrivo(menu):
    righe = []

    def giro(lista, file, base):
        for s in lista:
            if s.get("in_arrivo"):
                righe.append(f"- {base} → {s['etichetta']}: {s.get('descrizione', '')} → {url(file, s['ancora'])}")
            giro(s.get("sottoschede", []), file, f"{base} → {s['etichetta']}")
    for v in menu["voci"]:
        if v.get("in_arrivo"):
            righe.append(f"- {v['etichetta']}: {v.get('descrizione', '')} → {url('guida/' + v['chiave'] + '.html')}")
        giro(v.get("schede", []), f"guida/{v['chiave']}.html", v["etichetta"])
    return "\n".join(righe) or "- Nessuna."


def _gruppi_pagine(pagine):
    per = {p.percorso: p for p in pagine}
    nav = [per[h] for _k, _e, h, _i in g.NAV if h in per and not per[h].sezione]
    gruppi = [("Pagine principali", nav)]
    for nome, s in g.SEZIONI.items():
        gruppi.append((s["titolo"], [p for p in pagine if p.sezione == nome]))
    usate = {id(p) for _t, el in gruppi for p in el}
    altre = [p for p in pagine if id(p) not in usate and p.percorso != "404.html"]
    gruppi.append(("Altre pagine (piè di pagina)", altre))
    return gruppi


def sez_mappa(pagine, menu):
    schede = {}
    for v in menu["voci"]:
        schede[f"guida/{v['chiave']}.html"] = {a for a, *_ in g.ancore_attese(v)}
    righe = []
    for titolo, el in _gruppi_pagine(pagine):
        righe.append(f"### {titolo}\n")
        for p in el:
            righe.append(f"- **{p.titolo}** — {url(p.percorso)}  ")
            righe.append(f"  {p.meta.get('descrizione', '')}")
            h2 = [(a, t) for a, t in g.titoli_h2(p.corpo_finale) if a not in schede.get(p.percorso, ())]
            pre = "  Sezioni: "
            if p.percorso in schede:
                pre = "  Sezioni: una per scheda (vedi «Il menu di AURA, voce per voce»), più "
            if h2:
                righe.append(pre + " · ".join(f"{t} `#{a}`" for a, t in h2))
        righe.append("")
    return "\n".join(righe).rstrip()


def sez_fonti(fonti, menu, n_strumenti, pagine):
    n_schede = n_sotto = 0

    def conta(lista):
        nonlocal n_sotto
        for s in lista:
            n_sotto += 1
            conta(s.get("sottoschede", []))
    for v in menu["voci"]:
        n_schede += len(v.get("schede", []))
        for s in v.get("schede", []):
            conta(s.get("sottoschede", []))
    righe = [
        f"- `sito/_build/dati/menu.json`: {len(menu['voci'])} voci, {n_schede} schede, {n_sotto} sotto-schede, "
        f"{len(menu.get('menu_utente', []))} voci del menu utente (ricavate da `frontend/src/lib/stato/voci_menu.dart` e "
        "dalle pagine dell'interfaccia);",
        f"- le {len([p for p in pagine if p.percorso != '404.html'])} pagine del sito generate da "
        "`sito/_build/pagine/**` (titoli, descrizioni, ancore);",
        "- i testi fissi in `sito/_build/pagine/agenti/*.md` (identità, regole di dominio, assistente, installazione, "
        "limiti, glossario, regole per rispondere), scritti dalle schede tecniche delle funzioni "
        "(`sito/_build/dati/funzioni.md`) e dalle pagine del sito;",
    ]
    for f in sorted(fonti):
        rel = f.relative_to(CODICE).as_posix()
        cosa = {"api/src/strumenti_mcp.py": f"strumenti del server MCP ({n_strumenti})",
                "common/fasi_contratti.py": "fasi 00-99 e gestione",
                "common/config.py": "limiti del server MCP",
                "CHANGELOG.md": "data delle ultime novità"}.get(rel, "")
        righe.append(f"- `{rel}` (codice di AURA): {cosa};")
    righe[-1] = righe[-1].rstrip(";") + "."
    return "\n".join(righe)


def sez_llms(pagine):
    out = []
    for titolo, el in _gruppi_pagine(pagine):
        if titolo.startswith("Altre"):
            titolo = "Optional"
        if titolo.startswith("Pagine principali"):
            titolo = "Documentazione"
        out.append(f"## {titolo}\n")
        out += [f"- [{p.titolo}]({url(p.percorso)}): {p.meta.get('descrizione', '')}" for p in el
                if p.percorso != "per-gli-llm.html"]  # già in «File per gli agenti»
        out.append("")
    return "\n".join(out).rstrip()


# --- Collegamenti e controlli ---------------------------------------------------------------
def risolvi_link(testo, scritte, contesto):
    ids = {}

    def sost(m):
        rif = m.group(1).rstrip(".,;:")
        coda = m.group(1)[len(rif):]
        percorso, _, ancora = rif.partition("#")
        dest = (g.SITO / percorso).resolve()
        if dest not in scritte and not dest.exists():
            g.errore(f"{contesto}: collegamento a pagina inesistente @/{rif}")
        elif ancora:
            if dest not in ids:
                ids[dest] = set(re.findall(r'\sid="([^"]+)"', scritte.get(dest) or dest.read_text(encoding="utf-8")))
            if ancora not in ids[dest]:
                g.errore(f"{contesto}: ancora mancante @/{rif}")
        return url(percorso, ancora) + coda
    return re.sub(r"@/([A-Za-z0-9_./-]+(?:#[A-Za-z0-9_-]+)?[.,;:]*)", sost, testo)


def controlla_url(testo, scritte, contesto):
    """Gli URL assoluti del sito scritti nelle parti generate devono puntare a pagine e ancore esistenti."""
    for u in set(re.findall(re.escape(g.BASE_URL) + r"([A-Za-z0-9_./-]*(?:#[A-Za-z0-9_-]+)?)", testo)):
        u = u.rstrip(".")
        percorso, _, ancora = u.partition("#")
        dest = (g.SITO / (percorso or "index.html")).resolve()
        if percorso in (FILE_MD, FILE_LLMS):
            continue
        if dest not in scritte and not dest.exists():
            g.errore(f"{contesto}: URL verso pagina inesistente {g.BASE_URL}{u}")
        elif ancora and ancora not in set(re.findall(r'\sid="([^"]+)"', scritte.get(dest, ""))):
            g.errore(f"{contesto}: URL con ancora mancante {g.BASE_URL}{u}")


def sostituisci(t, valori, contesto):
    for k, v in valori.items():
        t = t.replace("{{" + k + "}}", v)
    for resto in sorted(set(re.findall(r"\{\{([A-Z_]+)\}\}", t))):
        g.errore(f"{contesto}: segnaposto sconosciuto {{{{{resto}}}}}")
    return t


# --- Principale ------------------------------------------------------------------------------
def genera(modulo, pagine, menu, scritte):
    """Scrive sito/AURA_PER_AGENTI.md e sito/llms.txt; errori e avvisi nelle liste di genera.py."""
    global g
    g = modulo
    if not TESTI.is_dir():
        g.errore("_build/pagine/agenti/ mancante: niente file per gli agenti")
        return
    fonti = set()
    sezioni_f = sorted(f for f in TESTI.glob("[0-9][0-9]_*.md") if f.name != "00_testa.md")
    testa_f = TESTI / "00_testa.md"
    strumenti = strumenti_mcp(fonti)
    elenco_fasi, gruppi_fasi = fasi(fonti)
    lim, fin = limiti_mcp(fonti)
    ver = versione(fonti)
    # data: ultima modifica delle fonti (stabile tra due rigenerazioni senza cambiamenti)
    tempi = [f.stat().st_mtime for f in [*TESTI.iterdir(), g.DATI / "menu.json", *fonti]]
    tempi += [f.stat().st_mtime for f in g.PAGINE.rglob("*.html")]
    data = _data(max(tempi))

    valori = {
        "BASE_URL": g.BASE_URL, "REPO": g.REPO, "EUGENIO": g.EUGENIO, "PSEUDOMANIA": g.PSEUDOMANIA,
        "DATA": data, "VERSIONE": ver, "MCP_LIMITE": lim, "MCP_FINESTRA": fin,
    }
    generate = {
        "MENU": sez_menu(menu), "MENU_UTENTE": sez_menu_utente(menu, scritte),
        "FASI": sez_fasi(elenco_fasi, gruppi_fasi),
        "STRUMENTI_MCP": sez_strumenti(strumenti, menu),
        "PROCEDURE": g.genera_procedure.in_breve(g.PROCEDURE), "PROCEDURE_TOTALE": str(len(g.PROCEDURE.tutte)),
        "IN_ARRIVO": sez_in_arrivo(menu), "MAPPA_SITO": sez_mappa(pagine, menu),
        "FONTI": sez_fonti(fonti, menu, len(strumenti or []), pagine),
    }

    corpi, titoli = [], []
    for n, f in enumerate(sezioni_f, 1):
        t = f.read_text(encoding="utf-8").strip()
        m = re.match(r"## (.+)", t)
        if not m:
            g.errore(f"_build/pagine/agenti/{f.name}: deve cominciare con «## Titolo»")
            continue
        titoli.append(m.group(1).strip())
        t = f"## {n}. {m.group(1).strip()}" + t[m.end():]
        for k, v in generate.items():
            t = t.replace("{{" + k + "}}", v)
        corpi.append(sostituisci(t, valori, f"agenti/{f.name}"))
    valori["INDICE"] = " · ".join(f"{i}. {t}" for i, t in enumerate(titoli, 1))
    testa = sostituisci(testa_f.read_text(encoding="utf-8").strip(), valori, "agenti/00_testa.md")
    md = testa + "\n\n---\n\n" + "\n\n---\n\n".join(corpi) + "\n"
    md = risolvi_link(md, scritte, FILE_MD)
    controlla_url(md, scritte, FILE_MD)

    llms_t = (TESTI / "llms.txt").read_text(encoding="utf-8").strip()
    llms_t = llms_t.replace("{{PAGINE}}", sez_llms(pagine))
    llms = risolvi_link(sostituisci(llms_t, valori, "agenti/llms.txt"), scritte, FILE_LLMS) + "\n"
    controlla_url(llms, scritte, FILE_LLMS)

    for nome, testo in ((FILE_MD, md), (FILE_LLMS, llms)):
        for m in VIETATI.finditer(testo):
            g.errore(f"{nome}: riferimento non ammesso nella versione generale: «{m.group(0)}»")
        if re.search(r"</?(a|p|span|strong|em|br|li|ul|div)\b", re.sub(r"`[^`]*`", "", testo)):
            g.avviso(f"{nome}: contiene tag HTML (controlla i testi fissi e menu.json)")
        (g.SITO / nome).write_text(testo, encoding="utf-8")
    return {"md_righe": md.count("\n"), "md_kb": len(md.encode()) // 1024, "strumenti": len(strumenti or [])}


if __name__ == "__main__":
    sys.path.insert(0, str(QUI))
    import genera as _genera
    sys.exit(_genera.main())
