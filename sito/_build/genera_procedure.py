# SPDX-License-Identifier: AGPL-3.0-or-later
"""Macro e procedure guidate nel sito (solo libreria standard): lo usa genera.py.

Fonti, nel codice di AURA accanto a sito/:
    common/macro/guida.md             guida del linguaggio, segnaposto <!-- macro: guida -->
    common/macro/procedure/*.aura     le procedure predefinite, segnaposto <!-- macro: elenco -->
    common/macro/pagine/*.yaml        ordine delle sotto-schede
    common/gruppi.py (VOCI_MENU)      ordine e nomi delle voci e delle schede

Nessun elenco scritto a mano: aggiungendo una procedura basta rigenerare il sito. Altri segnaposti: @@PROCEDURE@@ (quante sono),
@@PROCEDURE_PAGINE@@ (in quante pagine).
"""
import ast
import html
import re
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent.parent  # il repository di AURA
MACRO = RADICE / "common" / "macro"
PAGINA_GUIDA, PAGINA_ELENCO = "macro.html", "procedure.html"


def esc(t):
    return html.escape(str(t), quote=True)


# --- Lettura -------------------------------------------------------------------------------
def voci_menu():
    """[(chiave, etichetta, voce principale o None)] da common/gruppi.py, letto senza importarlo (dipende da SQLAlchemy)."""
    for n in ast.parse((RADICE / "common" / "gruppi.py").read_text(encoding="utf-8")).body:
        if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "VOCI_MENU":
            return ast.literal_eval(n.value)
    raise ValueError("VOCI_MENU non trovato in common/gruppi.py")


class Procedure:
    def __init__(self, errore):
        sys.path.insert(0, str(RADICE))
        try:
            from common.macro.sintassi import separa  # il parser vero: solo libreria standard
        finally:
            sys.path.pop(0)
        self.voci = voci_menu()
        self.nomi = {k: e for k, e, _ in self.voci}
        sotto = []
        for f in sorted((MACRO / "pagine").glob("*.yaml")):
            sotto += re.findall(r'^\s*-\s*\{?\s*pagina:\s*"([^"\n]+)"', f.read_text(encoding="utf-8"), re.M)
        self.ordine = []  # pagine nell'ordine del menu: la voce o la scheda, poi le sue sotto-schede
        for k, _, _ in self.voci:
            self.ordine += [k, *(x for x in sotto if x.split("#")[0] == k)]
        self.tutte, self.per_pagina = [], {}
        for f in sorted((MACRO / "procedure").glob("*.aura")):
            for p, _ in separa(f.read_text(encoding="utf-8")):
                if not p.pagine:  # interna: si usa solo da un'altra procedura
                    continue
                self.tutte.append(p)
                for pag in p.pagine:
                    self.per_pagina.setdefault(pag, []).append(p)
        for pag in self.per_pagina:
            if pag not in self.ordine:
                errore(f"procedure: la pagina «{pag}» non è nel menu né in common/macro/pagine")

    def di_voce(self, voce):
        """Le procedure di una voce principale, ciascuna una volta, nell'ordine delle pagine."""
        viste = {}
        for pag in self.ordine:
            if pag.split("#")[0].split(".")[0] == voce:
                for p in self.per_pagina.get(pag, []):
                    viste.setdefault(p.codice, p)
        return list(viste.values())


def segni(p):
    tipi = [i.tipo for i in p.tutte()]
    s = [f"{p.durata} min"] if p.durata else []
    if "carica" in tipi:
        s.append("chiede un file")
    if "istruzione" in tipi:
        s.append("passi a mano")
    if p.permesso == "mostra":
        s.append("sola lettura")
    return " · ".join(s)


def elenco(d, menu):
    """Una sezione per voce, un riquadro apribile per scheda. La descrizione si scrive una volta sola: dove la procedura torna in un'altra
    pagina c'è il titolo con il collegamento."""
    guida = {}
    for v in menu["voci"]:
        for s in v.get("schede", []):
            if s.get("permesso"):
                guida[s["permesso"]] = f"@/guida/{v['chiave']}.html#{s['ancora']}"
    descritte = set()

    def lista(procedure):
        righe = []
        for p in procedure:
            if p.codice in descritte:
                righe.append(f'<li><a href="#{p.codice}">{esc(p.titolo)}</a></li>')
                continue
            descritte.add(p.codice)
            s = segni(p)
            righe.append(f'<li id="{p.codice}"><strong>{esc(p.titolo)}</strong>. {esc(p.descrizione)}'
                         + (f' <span class="proc-segni">{esc(s)}</span>' if s else "") + "</li>")
        return f'<ul class="proc-lista">{"".join(righe)}</ul>'

    out = []
    for voce, nome, padre in d.voci:
        if padre is not None or not d.di_voce(voce):
            continue
        out.append(f'<h2 id="voce-{voce}">{esc(nome)}</h2>')
        out.append(f'<p>{len(d.di_voce(voce))} procedure. Guida: <a href="@/guida/{voce}.html">{esc(nome)}</a>.</p>')
        for k, etichetta, pr in d.voci:
            if k != voce and pr != voce:
                continue
            pagine = [x for x in d.ordine if x.split("#")[0] == k and d.per_pagina.get(x)]
            if not pagine:
                continue
            quante = len({p.codice for x in pagine for p in d.per_pagina[x]})
            titolo = "Dalla voce principale" if k == voce and any(q == voce for _, _, q in d.voci) else etichetta
            out.append(f'<details class="proc-scheda" id="scheda-{k.replace(".", "-")}"><summary>{esc(titolo)} '
                       f'<span class="proc-segni">{quante} procedur{"a" if quante == 1 else "e"}</span></summary>')
            if k in guida:
                out.append(f'<p><a href="{guida[k]}">La scheda nella Guida</a></p>')
            for x in pagine:
                if "#" in x:
                    out.append(f'<h4>{esc(" → ".join(x.split("#")[1:]))}</h4>')
                out.append(lista(d.per_pagina[x]))
            out.append("</details>")
    return "\n".join(out)


def riquadro_guida(d, voce):
    """In fondo a ogni pagina della Guida: quante procedure ha la voce, con qualche esempio."""
    tutte = d.di_voce(voce)
    if not tutte:
        return ""
    esempi = d.per_pagina.get(voce, tutte)[:5]
    return (f'<h2 id="procedure-guidate">Procedure guidate</h2>\n<p>Il pulsante <span class="tasto">Procedure</span>, accanto alla Chat AI, '
            f'propone i lavori della pagina aperta e li esegue passo per passo. Per questa voce sono {len(tutte)}: '
            f'<a href="@/{PAGINA_ELENCO}#voce-{voce}">elenco completo</a>. Per esempio:</p>\n<ul>'
            + "".join(f'<li><strong>{esc(p.titolo)}</strong>: {esc(p.descrizione)}</li>' for p in esempi)
            + f'</ul>\n<p>Come funzionano e come se ne scrivono di nuove: <a href="@/{PAGINA_GUIDA}">Macro e procedure guidate</a>.</p>')


def in_breve(d):
    """Per AURA_PER_AGENTI.md: quante per voce e i titoli di quelle proposte sulla voce principale."""
    righe = []
    for voce, nome, padre in d.voci:
        if padre is None and (tutte := d.di_voce(voce)):
            esempi = "; ".join(p.titolo for p in d.per_pagina.get(voce, tutte)[:6])
            righe.append(f"- **{nome}** ({len(tutte)}): {esempi} → @/{PAGINA_ELENCO}#voce-{voce}")
    return "\n".join(righe)


# --- Markdown della guida → HTML (solo ciò che la guida usa) -------------------------------
def _linea(t):
    pezzi = re.split(r"(`[^`]+`)", t)
    out = []
    for p in pezzi:
        if p.startswith("`") and p.endswith("`") and len(p) > 1:
            out.append(f"<code>{esc(p[1:-1])}</code>")
        else:
            out.append(re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc(p)))
    return "".join(out)


def _celle(riga):
    """Celle di una riga di tabella: il | dentro il codice non separa."""
    parti = re.split(r"(`[^`]*`)", riga.strip().strip("|"))
    testo = "".join(p.replace("|", "\0") if p.startswith("`") else p for p in parti)
    return [c.strip().replace("\0", "|") for c in testo.split("|")]


def guida_html():
    """common/macro/guida.md senza il titolo; gli h2 restano h2 (indice della pagina)."""
    righe = (MACRO / "guida.md").read_text(encoding="utf-8").splitlines()
    out, i = [], 0
    while i < len(righe):
        r = righe[i]
        if r.startswith("```"):
            j = i + 1
            while not righe[j].startswith("```"):
                j += 1
            out.append(f'<pre class="cmd"><code>{esc(chr(10).join(righe[i + 1:j]))}</code></pre>')
            i = j + 1
        elif m := re.match(r"(#{1,3}) (.+)", r):
            if len(m.group(1)) > 1:
                liv = len(m.group(1))
                out.append(f"<h{liv}>{_linea(m.group(2))}</h{liv}>")
            i += 1
        elif r.startswith("|"):
            j = i
            while j < len(righe) and righe[j].startswith("|"):
                j += 1
            testa, corpo = _celle(righe[i]), [_celle(x) for x in righe[i + 2:j]]
            out.append('<table class="tabella"><thead><tr>' + "".join(f"<th>{_linea(c)}</th>" for c in testa) + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{_linea(c)}</td>" for c in x) + "</tr>" for x in corpo) + "</tbody></table>")
            i = j
        elif r.startswith("- "):
            voci = []
            while i < len(righe) and righe[i].startswith("- "):
                voci.append(f"<li>{_linea(righe[i][2:])}</li>")
                i += 1
            out.append(f"<ul>{''.join(voci)}</ul>")
        elif r.strip():
            j = i
            while j < len(righe) and righe[j].strip() and not re.match(r"(```|#|\||- )", righe[j]):
                j += 1
            out.append(f"<p>{_linea(' '.join(righe[i:j]))}</p>")
            i = j
        else:
            i += 1
    return "\n".join(out)
