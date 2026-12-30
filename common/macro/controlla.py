"""Controllo di un file `.aura`, per chi scrive le procedure:

    python3 -m common.macro.controlla                       tutte le procedure predefinite e il numero di procedure per pagina
    python3 -m common.macro.controlla file.aura …           solo quei file
    python3 -m common.macro.controlla --operazione patrimonio.crea    campi, valori e classe di un'operazione
    python3 -m common.macro.controlla --cerca contatori     operazioni e tabelle che contengono la parola

Controlla: sintassi, operazioni e classi, segnaposto, campi noti e obbligatori, variabili usate prima di avere un valore, procedure chiamate,
pagine esistenti (e sottoschede presenti nel file Dart), da 3 a 10 procedure per pagina. Esce con 1 se c'è un errore; gli avvisi non bloccano."""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from common.gruppi import PREDEFINITI
from common.macro import procedure as P
from common.macro import sicurezza as S
from common.macro.catalogo import Campo, Catalogo, Operazione, dal_file
from common.macro.errori import ErroreSintassi, forse
from common.macro.espressioni import variabili
from common.macro.sintassi import Istruzione, Procedura, analizza

RADICE = Path(__file__).resolve().parents[2]
DART = RADICE / "frontend" / "src" / "lib" / "ui"
MINIMO, MASSIMO = 3, 10
GRUPPI = {"parametri": "parametri", "corpo": "corpo", "modulo": "modulo", "file": "file"}


@dataclass
class Problema:
    riga: int
    colonna: int
    messaggio: str
    avviso: bool = False
    procedura: str = ""

    def a_dati(self) -> dict[str, Any]:
        return {"riga": self.riga, "colonna": self.colonna, "messaggio": self.messaggio}


class Controllo:
    def __init__(self, p: Procedura, catalogo: Catalogo, note: dict[str, Procedura], pagine: set[str]):
        self.p, self.catalogo, self.note, self.pagine = p, catalogo, note, pagine
        self.problemi: list[Problema] = []

    def di(self, i: Any, messaggio: str, avviso: bool = False, pos: tuple[int, int] | None = None) -> None:
        riga, colonna = pos or (i.riga, getattr(i, "colonna", 1))
        self.problemi.append(Problema(riga, colonna, messaggio, avviso, self.p.codice))

    def tutto(self) -> list[Problema]:
        if not self.p.pagine:
            self.di(self.p, "Senza «pagine» la procedura è interna: si può usare solo con «chiama»", avviso=True)
        if sconosciuti := [g.lower() for g in self.p.gruppi if g not in PREDEFINITI]:
            self.di(self.p, f"Gruppi che non sono fra quelli predefiniti: {', '.join(sconosciuti)}. Se non esistono la vede solo Admin", avviso=True,
                    pos=(self.p.righe["gruppi"], 1))  # fmt: skip
        for pagina in self.p.pagine:
            if pagina not in self.pagine:
                self.di(self.p, f"La pagina «{pagina}» non esiste.{forse(pagina, self.pagine)}", pos=(self.p.righe["pagine"], 1))
        self.blocco(self.p.corpo, set(self.p.parametri))
        return self.problemi

    def blocco(self, elenco: list[Istruzione], definite: set[str]) -> None:
        """[definite] si arricchisce: una variabile data in un ramo vale anche dopo (se il ramo non è passato lo dirà l'esecuzione)."""
        finita = None
        for i in elenco:
            if finita is not None:
                self.di(i, f"Questa istruzione non si esegue mai: viene dopo «{finita}»", avviso=True)
                finita = None
            self.istruzione(i, definite)
            if i.tipo in ("termina", "fallisci", "restituisci"):
                finita = i.tipo

    def usa(self, i: Istruzione, e: Any, definite: set[str]) -> None:
        for nome, pos in variabili(e):
            if nome not in definite:
                self.di(i, f"La variabile «{nome}» non ha ancora un valore.{forse(nome, definite)}", pos=pos)

    def istruzione(self, i: Istruzione, d: set[str]) -> None:
        a = i.a
        con_voce = d | {"voce"}
        for nome, e in a.items():
            if nome in ("rami", "blocco", "altrimenti", "errore", "simbolo", "colonne") or not isinstance(e, tuple):
                continue
            if nome == "finche":
                self.usa(i, e, d | {a["come"]})
            else:
                self.usa(i, e, con_voce if i.tipo == "scegli" and nome == "etichetta" else d)
        if i.tipo == "tabella":
            for _, campo in a["colonne"]:
                self.usa(i, campo, con_voce)
        elif i.tipo == "apri" and a["pagina"] not in self.pagine:
            self.di(i, f"La pagina «{a['pagina']}» non esiste.{forse(a['pagina'], self.pagine)}")
        elif i.tipo in ("esegui", "attendi"):
            self.operazione(i)
        elif i.tipo == "chiama":
            self.chiamata(i)
        elif i.tipo == "scegli" and a.get("valore") and "{{" in a["valore"]:
            self.di(i, "In «scegli», valore è il nome di un campo, senza {{ }}")
        if i.tipo == "se":
            dopo = set(d)
            for condizione, b in a["rami"]:
                self.usa(i, condizione, d)
                ramo = set(d)
                self.blocco(b, ramo)
                dopo |= ramo
            ramo = set(d)
            self.blocco(a["altrimenti"], ramo)
            d |= dopo | ramo
        elif i.tipo == "per":
            d.add(a["nome"])
            self.blocco(a["blocco"], d)
        elif i.tipo == "mentre":
            self.blocco(a["blocco"], d)
        elif i.tipo == "prova":
            self.blocco(a["blocco"], d)
            d.add("errore")
            self.blocco(a["errore"], d)
        elif i.tipo in ("chiedi", "scegli", "carica", "imposta"):
            d.add(a["nome"])
        if a.get("come"):
            d.add(a["come"])

    def chiamata(self, i: Istruzione) -> None:
        altra = self.note.get(i.a["procedura"])
        if altra is None:
            self.di(i, f"La procedura «{i.a['procedura']}» non esiste.{forse(i.a['procedura'], self.note)}")
            return
        for k in _chiavi(i.a["con"]) or ():
            if k not in altra.parametri:
                self.di(i, f"«{altra.codice}» non ha il parametro «{k}».{forse(k, altra.parametri)}")

    # ----------------------------------------------------------------------- operazioni

    def operazione(self, i: Istruzione) -> None:
        a = i.a
        s = a["simbolo"]
        pos = (s.riga, s.colonna)
        op = self.catalogo.get(a["operazione"])
        if op is None:
            motivo = " Le rotte di accesso, Chat AI, assistente e macro non si chiamano da una macro." if S.classe(a["operazione"], "GET") == S.VIETATA else ""
            self.di(i, f"L'operazione «{a['operazione']}» non esiste.{motivo or forse(a['operazione'], self.catalogo.operazioni)}", pos=pos)
            return
        if op.classe == S.A_MANO:
            self.di(i, f"«{op.nome}» si fa solo a mano: porta l'utente alla pagina con «apri» e fermati con «istruzione»", pos=pos)
            return
        if i.tipo == "attendi" and op.metodo != "GET":
            self.di(i, f"«attendi» ripete solo una lettura: «{op.nome}» è {op.metodo}", pos=pos)
        self.percorso(i, op, pos)
        for gruppo in GRUPPI:
            self.campi(i, op, gruppo, pos)

    def percorso(self, i: Istruzione, op: Operazione, pos: tuple[int, int]) -> None:
        date = _chiavi(i.a.get("percorso")) if "percorso" in i.a else []
        if date is None:
            return
        percorso = op.percorso_per(set(date))
        if percorso is None:
            serve = op.segnaposto()
            for k in serve:
                if k not in date:
                    self.di(i, f"«{op.nome}»: in «percorso» manca «{k}» ({_corto(op.percorso)})", pos=pos)
            for k in date:
                if k not in serve:
                    self.di(i, f"«{op.nome}»: il percorso non ha «{k}».{forse(k, serve)}", pos=pos)
            return
        for nome, (_, valori) in op.segnaposto(percorso).items():
            v = _valore_fisso(i.a.get("percorso"), nome)
            if valori and isinstance(v, str) and v not in valori:
                self.di(i, f"«{op.nome}»: «{v}» non è fra i valori di «{nome}».{forse(v, valori)}", pos=pos)

    def campi(self, i: Istruzione, op: Operazione, gruppo: str, pos: tuple[int, int]) -> None:
        dati = i.a.get(gruppo)
        previsti: list[Campo] = getattr(op, gruppo)
        aperto = gruppo in op.aperti
        if tabella := self.colonne(i, op, gruppo):
            previsti, aperto = tabella, False
        nomi = {c.nome for c in previsti}
        if dati is None:
            if gruppo in ("corpo", "modulo") and (op.corpo and op.modulo or "file" in i.a) and ("modulo" in i.a or "corpo" in i.a):
                return  # la rotta accetta gli stessi campi in JSON o con i file: basta un modo
            if gruppo == "file" and op.corpo and "corpo" in i.a:
                return  # al posto del file la rotta accetta un JSON
            mancano = [c.nome for c in previsti if c.obbligatorio]
            if mancano:
                self.di(i, f"«{op.nome}»: manca «{gruppo} {{…}}» con {', '.join(mancano)}", pos=pos)
            return
        if not previsti and not aperto:
            altri = [g for g in GRUPPI if getattr(op, g) or g in op.aperti]
            self.di(i, f"«{op.nome}» non riceve «{gruppo}»" + (f": usa {', '.join(altri)}" if altri else ""), pos=pos)
            return
        date = _chiavi(dati)
        if date is None:
            return
        for k in date:
            if S.e_credenziale(k):
                self.di(i, f"«{k}»: le credenziali non passano mai da una macro", pos=pos)
            elif S.e_dichiarazione(k):
                self.di(i, f"«{k}» è una dichiarazione della persona: usa «apri» e «istruzione»", pos=pos)
            elif k not in nomi and not (gruppo == "parametri" and k.startswith("f.") and op.nome.startswith("patrimonio.")):
                self.di(i, f"«{op.nome}»: il campo «{k}» di «{gruppo}» non è fra quelli noti.{forse(k, nomi)}"
                        + ("" if aperto else f" Ci sono: {', '.join(sorted(nomi))[:400]}"), avviso=aperto, pos=pos)  # fmt: skip
        for c in previsti:
            if c.obbligatorio and c.nome not in date:
                self.di(i, f"«{op.nome}»: in «{gruppo}» manca «{c.nome}» (obbligatorio)", pos=pos)
            v = _valore_fisso(dati, c.nome)
            if c.valori and v is not None and not isinstance(v, list | dict) and v not in c.valori:
                self.di(i, f"«{op.nome}»: «{v}» non è un valore di «{c.nome}» ({', '.join(map(str, c.valori))[:300]})", pos=pos)

    def colonne(self, i: Istruzione, op: Operazione, gruppo: str) -> list[Campo] | None:
        """I campi di patrimonio.crea e patrimonio.modifica dipendono dalla tabella scritta nel percorso."""
        if gruppo != "corpo" or op.nome not in ("patrimonio.crea", "patrimonio.modifica"):
            return None
        tabella = _valore_fisso(i.a.get("percorso"), "tabella")
        colonne = self.catalogo.tabelle.get(tabella) if isinstance(tabella, str) else None
        if colonne is None:
            return None
        nuova = op.nome == "patrimonio.crea"
        return [Campo(c["campo"], nuova and bool(c.get("obbligatoria")), c["tipo"], _valori(c.get("opzioni")))
                for c in colonne if not c.get("sola_lettura") or (nuova and c.get("fisso"))]  # fmt: skip


def _corto(percorso: str) -> str:
    return re.sub(r"<any[(][^)]*[)]:", "<", percorso).removeprefix("/api/v1")


def _valori(opzioni: Any) -> list[Any] | None:
    if not opzioni:
        return None
    return [o.get("valore") if isinstance(o, dict) else o for o in opzioni]


def _chiavi(e: Any) -> list[str] | None:
    """Le chiavi scritte in un oggetto; None se si conoscono solo durante l'esecuzione."""
    if e is None:
        return []
    if isinstance(e, tuple) and e[0] == "ogg" and all(k[0] == "lit" for k, _ in e[1]):
        return [k[1] for k, _ in e[1]]
    return None


def _valore_fisso(e: Any, chiave: str) -> Any:
    if isinstance(e, tuple) and e[0] == "ogg":
        for k, v in e[1]:
            if k == ("lit", chiave) and v[0] == "lit":
                return v[1]
    return None


def controlla_testo(sorgente: str, catalogo: Catalogo, note: dict[str, Procedura], pagine: set[str]) -> tuple[list[Procedura], list[Problema]]:
    """(procedure, problemi) di un testo. [note]: le procedure che si possono chiamare."""
    try:
        procedure = analizza(sorgente)
    except ErroreSintassi as e:
        return [], [Problema(e.riga, e.colonna, e.messaggio)]
    tutte = {**note, **{p.codice: p for p in procedure}}
    problemi: list[Problema] = []
    for p in procedure:
        problemi += Controllo(p, catalogo, tutte, pagine).tutto()
    return procedure, problemi


# --------------------------------------------------------------------------- pagine


def controlla_pagine(procedure: list[Procedura]) -> list[str]:
    """Pagine con meno di 3 o più di 10 procedure, o senza una procedura che parli proprio di loro; sottoschede non trovate nel codice."""
    errori = []
    for pagina, file in P.sottopagine().items():
        etichetta = pagina.rsplit("#", 1)[-1]
        if P.voce_di(pagina) not in P.VOCI:
            errori.append(f"{pagina}: la voce «{P.voce_di(pagina)}» non esiste")
        elif DART.is_dir():
            f = DART / file
            testo = f.read_text(encoding="utf-8") if file and f.is_file() else None
            if testo is None:
                errori.append(f"{pagina}: file Dart «{file}» non trovato in frontend/src/lib/ui")
            elif not any(x in testo for x in (etichetta, etichetta.replace("'", "\\'"))):
                errori.append(f"{pagina}: l'etichetta «{etichetta}» non c'è in {file}")
    for pagina in P.pagine():
        n = sum(pagina in p.pagine for p in procedure)
        if not MINIMO <= n <= MASSIMO:
            errori.append(f"{pagina}: {n} procedure (da {MINIMO} a {MASSIMO})")
        elif not any(p.pagine[:1] == [pagina] for p in procedure):
            errori.append(f"{pagina}: nessuna procedura specifica (con la pagina scritta per prima)")
    return errori


def _descrivi_operazione(op: Operazione, catalogo: Catalogo) -> str:
    percorso = re.sub(r"<any[(][^)]*[)]:", "<", op.percorso)
    righe = [f"{op.nome}  {op.metodo} {percorso}", f"  classe: {op.classe}" + (f"; permesso: {', '.join(op.voci)}" if op.voci else "")]
    if op.descrizione:
        righe.append("  " + op.descrizione)
    for gruppo in GRUPPI:
        for c in getattr(op, gruppo):
            righe.append(f"  {gruppo}.{c.nome}{' *' if c.obbligatorio else ''}: {c.tipo or '?'}" + (f" ({', '.join(map(str, c.valori))})" if c.valori else ""))
        if gruppo in op.aperti:
            righe.append(f"  {gruppo}: anche altri campi (vedi il codice della rotta)")
    if "tabella" in op.segnaposto() and op.nome.startswith("patrimonio."):
        righe.append("  tabelle: " + ", ".join(catalogo.tabelle) + "\n  colonne: --tabella nome")
    return "\n".join(righe)


def _descrivi_tabella(nome: str, colonne: list[dict[str, Any]]) -> str:
    righe = [f"tabella {nome}"]
    for c in colonne:
        note = [c["tipo"] + (f" → {c['rif']}" if c.get("rif") else ""), c["etichetta"]]
        note += ["obbligatoria"] if c.get("obbligatoria") else []
        note += ["sola lettura"] if c.get("sola_lettura") else []
        note += [f"valori: {', '.join(map(str, _valori(c['opzioni'])))}"] if c.get("opzioni") else []
        righe.append(f"  {c['campo']}: " + "; ".join(note))
    return "\n".join(righe)


def main(argomenti: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(prog="python3 -m common.macro.controlla", description="Controlla le procedure di AURA")
    a.add_argument("file", nargs="*")
    a.add_argument("--operazione", help="descrive un'operazione")
    a.add_argument("--tabella", help="descrive le colonne di una tabella di /patrimonio/<tabella>")
    a.add_argument("--cerca", help="cerca fra operazioni e tabelle")
    a.add_argument("--senza-pagine", action="store_true", help="non contare le procedure per pagina")
    o = a.parse_args(argomenti)
    catalogo = dal_file()
    if o.operazione:
        op = catalogo.get(o.operazione)
        print(_descrivi_operazione(op, catalogo) if op else f"L'operazione «{o.operazione}» non esiste.{forse(o.operazione, catalogo.operazioni)}")
        return 0 if op else 1
    if o.tabella:
        t = catalogo.tabelle.get(o.tabella)
        print(_descrivi_tabella(o.tabella, t) if t else f"La tabella «{o.tabella}» non esiste.{forse(o.tabella, catalogo.tabelle)}")
        return 0 if t else 1
    if o.cerca:
        parole = o.cerca.lower().split()
        for op in catalogo.operazioni.values():
            if all(x in f"{op.nome} {op.percorso} {op.descrizione}".lower() for x in parole):
                print(f"{op.nome}  {op.metodo} {re.sub(r'<any[(][^)]*[)]:', '<', op.percorso)}  [{op.classe}]  {op.descrizione[:110]}")
        for nome, colonne in catalogo.tabelle.items():
            if all(x in f"{nome} {' '.join(c['campo'] + ' ' + c['etichetta'] for c in colonne)}".lower() for x in parole):
                print(f"tabella {nome}")
        return 0

    file = [Path(f) for f in o.file] or sorted(P.PREDEFINITE.glob("*.aura"))
    note = {c: x.procedura for c, x in P.predefinite().items()}
    testi = {f: f.read_text(encoding="utf-8") for f in file}
    for t in testi.values():  # le procedure degli altri file indicati si possono chiamare
        try:
            note |= {p.codice: p for p in analizza(t)}
        except ErroreSintassi:
            pass
    pagine = set(P.pagine())
    errori = avvisi = 0
    lette: list[Procedura] = []
    codici: dict[str, Path] = {}
    for f in file:
        procedure, problemi = controlla_testo(testi[f], catalogo, note, pagine)
        lette += procedure
        for p in procedure:
            if p.codice in codici:
                problemi.append(Problema(p.riga, 1, f"Il codice «{p.codice}» c'è già in {codici[p.codice].name}", procedura=p.codice))
            codici[p.codice] = f
        for x in problemi:
            errori += not x.avviso
            avvisi += x.avviso
            print(f"{f}:{x.riga}:{x.colonna}: {'avviso' if x.avviso else 'errore'}: {x.messaggio}" + (f" [{x.procedura}]" if x.procedura else ""))
    if not o.file and not o.senza_pagine:
        for e in controlla_pagine(lette):
            errori += 1
            print(f"pagina {e}")
    print(f"{len(lette)} procedure in {len(file)} file: {errori} errori, {avvisi} avvisi")
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main())
