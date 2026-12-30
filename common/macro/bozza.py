"""Bozze di macro scritte dal modello interno (POST /api/v1/macro/bozza, progettazione/aura_chat_ai.md).

Il modello ha poco contesto: riceve una guida ridotta, due o tre procedure simili e le sole operazioni e tabelle pertinenti, cercate senza
modello. Il parser e il controllo del catalogo giudicano ogni versione e gli restituiscono gli errori, per al più [MAX_CORREZIONI] volte;
poi si dà la versione migliore con gli errori rimasti. La bozza non si salva e non si esegue."""

from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from common.gruppi import RIGHE_MACRO, VOCI
from common.llm import LlmError, testo_prompt
from common.macro import procedure as P
from common.macro import ricerca as R
from common.macro import sicurezza as S
from common.macro.catalogo import Campo, Catalogo, Operazione
from common.macro.controlla import controlla_testo
from common.macro.errori import ErroreSintassi
from common.macro.espressioni import FUNZIONI
from common.macro.proposte import in_riga
from common.macro.sintassi import Procedura

MAX_CORREZIONI = 3
SECONDI_MASSIMI = 100  # poi niente altre correzioni
SECONDI_TOTALI = 150  # nginx chiude la richiesta a 180 secondi
MAX_OPERAZIONI, MAX_TABELLE, MAX_PAGINE, MAX_ESEMPI = 14, 4, 45, 3
MAX_CARATTERI_ESEMPI = 9_000
MAX_CAMPI = 25  # di un'operazione
MAX_BOZZA = 40_000
MAX_ERRORI = 12  # mandati al modello
MAX_SPIEGAZIONE = 1_500
GENERICHE = ("patrimonio.elenco", "patrimonio.voci", "patrimonio.scheda", "patrimonio.crea", "patrimonio.modifica")

Scrivi = Callable[[str, list[dict[str, str]], float], Awaitable[str]]  # (sistema, messaggi, secondi) -> risposta del modello


@dataclass
class Esito:
    sorgente: str = ""
    spiegazione: str = ""
    errori: list[dict[str, Any]] = field(default_factory=list)
    giri: int = 0

    @property
    def valida(self) -> bool:
        return bool(self.sorgente) and not self.errori


# --------------------------------------------------------------------------- che cosa mostrare al modello


def _testo_operazione(o: Operazione) -> R.Testo:
    campi = " ".join(c.nome for g in ("parametri", "corpo", "modulo") for c in getattr(o, g))
    return R.prepara([(re.sub(r"[._]", " ", o.nome), 3.0), (o.descrizione, 2.0), (re.sub(r"<[^>]*>|[/_-]", " ", o.percorso), 1.0),
                      (campi.replace("_", " "), 0.5)])  # fmt: skip


def _migliori(domanda: str, testi: dict[str, R.Testo], premi: Callable[[str], float], massimo: int,
              altri: dict[str, R.Testo] | None = None) -> list[str]:  # fmt: skip
    """[altri]: testi meno importanti delle stesse voci (le colonne di una tabella)."""
    punti = R.punteggi(domanda, list(testi.values()))
    if altri:
        punti = [a + 0.2 * b for a, b in zip(punti, R.punteggi(domanda, [altri[n] for n in testi]))]
    voti = zip(punti, testi)
    trovati = sorted(((v * premi(n), n) for v, n in voti if v > 0), key=lambda x: -x[0])
    return [n for v, n in trovati if v >= trovati[0][0] * 0.3][:massimo]


class Materiale:
    """Le operazioni e le tabelle del catalogo che l'utente può usare, pronte per la ricerca."""

    def __init__(self, catalogo: Catalogo, usabile: Callable[[Operazione], bool] = lambda _: True):
        self.catalogo = catalogo
        self.operazioni = {o.nome: _testo_operazione(o) for o in catalogo.operazioni.values() if usabile(o)}
        # nome e colonne separati: «sede» c'è in quasi tutte le tabelle, ma una sola si chiama «sedi»
        self.tabelle = {n: R.prepara([(n.replace("_", " "), 1.0)]) for n in catalogo.tabelle}
        self.colonne = {n: R.prepara([(" ".join(c["etichetta"] for c in colonne), 1.0)]) for n, colonne in catalogo.tabelle.items()}

    def cerca_operazioni(self, domanda: str, pagina: str | None = None, massimo: int = MAX_OPERAZIONI) -> list[str]:
        voce = (pagina or "").split(".")[0].split("#")[0]
        classi = {n: self.catalogo.operazioni[n].classe for n in self.operazioni}
        return _migliori(domanda, {n: t for n, t in self.operazioni.items() if classi[n] != S.A_MANO},
                         lambda n: 2.0 if voce and n.startswith(voce) else 1.0, massimo)  # fmt: skip

    def cerca_tabelle(self, domanda: str, pagina: str | None = None, massimo: int = MAX_TABELLE) -> list[str]:
        prefissi = {"manutenzione": "mt_", "prevenzione_incendi": "pi_"}
        voce = (pagina or "").split(".")[0].split("#")[0]
        prefisso = prefissi.get(voce, voce + "_")
        scheda = P.voce_di(pagina or "").rsplit(".", 1)[-1]
        return _migliori(domanda, self.tabelle, lambda n: 1.4 if voce and (n.startswith(prefisso) or n == scheda) else 1.0, massimo, self.colonne)


def _campi(campi: list[Campo]) -> str:
    pezzi = []
    for c in campi[:MAX_CAMPI]:
        valori = f" ({'|'.join(map(str, c.valori[:12]))})" if c.valori else f": {in_riga(c.tipo, 60)}" if c.tipo and c.tipo != "testo" else ""
        pezzi.append(c.nome + ("*" if c.obbligatorio else "") + valori)
    return ", ".join(pezzi) + (" …" if len(campi) > MAX_CAMPI else "")


def descrivi_operazione(o: Operazione) -> str:
    """Un'operazione in una riga: nome, che cosa fa, gruppi di campi."""
    nota = " [chiede conferma]" if o.classe == S.CONFERMA else " [solo a mano: usa apri e istruzione]" if o.classe == S.A_MANO else ""
    pezzi = [f"- {o.nome}{nota}: {in_riga(o.descrizione, 160) or o.leggibile()}"]
    if segnaposto := o.segnaposto():
        pezzi.append("percorso {" + ", ".join(n + "*" for n in segnaposto) + "}")
    for gruppo in ("parametri", "corpo", "modulo", "file"):
        if campi := getattr(o, gruppo):
            pezzi.append(f"{gruppo} {{{_campi(campi)}}}")
    return "; ".join(pezzi)


def descrivi_tabella(nome: str, colonne: list[dict[str, Any]]) -> str:
    pezzi = []
    for c in colonne[:40]:
        opzioni = [str(o.get("valore") if isinstance(o, dict) else o) for o in c.get("opzioni") or []]
        nota = f"→{c['rif']}" if c.get("rif") else "|".join(opzioni[:12]) if opzioni else c["tipo"] if c["tipo"] != "testo" else ""
        pezzi.append(c["campo"] + ("*" if c.get("obbligatoria") else "") + (f" ({nota})" if nota else "") + (" [sola lettura]" if c.get("sola_lettura") else ""))
    return f"- {nome}: " + ", ".join(pezzi)


def _pagine(pagina: str | None, esempi: list[Procedura], richiesta: str) -> list[str]:
    voce = (pagina or "").split(".")[0].split("#")[0]
    note = P.pagine()
    scelte = [pagina] if pagina else []
    scelte += [x for x in note if voce and (x == voce or x.startswith((voce + ".", voce + "#"))) and "#" not in x]
    scelte += [x for p in esempi for x in p.pagine]
    testi = {k: R.prepara([(P.nome_pagina(k).replace("→", " "), 1.0)]) for k in VOCI if k not in RIGHE_MACRO}
    scelte += _migliori(richiesta, testi, lambda _: 1.0, 8)
    return list(dict.fromkeys(scelte))[:MAX_PAGINE]


def _scrive(richiesta: str) -> bool:
    """La richiesta parla di cambiare qualcosa (registrare, importare, modificare, eliminare, collegare, inviare), non solo di leggere."""
    chieste = R.termini(richiesta, ())
    return any(x in chieste for x in R.radici("registrare importare modificare eliminare collegare inviare configurare"))


def _esempi(richiesta: str, procedure: list[tuple[Procedura, str]], pagina: str | None, tabelle: list[str]) -> list[tuple[Procedura, str]]:
    """Le procedure da imitare: che parlano di ciò che si chiede, che lavorano sulle stesse [tabelle], della pagina aperta. Quelle che
    chiamano altre procedure non insegnano niente a chi vede solo il loro testo: si usano se non c'è altro."""
    sorgenti = {p.codice: s for p, s in procedure}
    alberi = [p for p, _ in procedure]
    voti: dict[str, float] = {p.codice: 1.0 - n / 12 for n, p in enumerate(R.cerca(richiesta, alberi, pagina, 12))}
    legge = not _scrive(richiesta)
    for p, s in procedure:
        usate = set(re.findall(r'tabella: "([a-z0-9_]+)"', s))
        voto = voti.get(p.codice, 0.0) + sum(peso for t, peso in zip(tabelle, (0.8, 0.3)) if t in usate) + (0.5 if pagina in p.pagine else 0.0) - (0.5 if legge and p.permesso == "usa" else 0.0)
        voti[p.codice] = voto - (0.8 if any(i.tipo == "chiama" for i in p.tutte()) else 0.0) - len(s) / 20_000  # a parità, la più breve
    uscita, caratteri = [], 0
    for p in sorted(alberi, key=lambda p: -voti[p.codice]):
        n = len(sorgenti[p.codice])
        if caratteri + n <= MAX_CARATTERI_ESEMPI:
            uscita.append((p, sorgenti[p.codice]))
            caratteri += n
        if len(uscita) == MAX_ESEMPI or voti[p.codice] <= 0 and uscita:
            break
    return uscita


def prompt(richiesta: str, sorgente: str, pagina: str | None, materiale: Materiale, procedure: list[tuple[Procedura, str]]) -> tuple[str, str, set[str]]:
    """(sistema, messaggio, operazioni mostrate)."""
    tabelle = materiale.cerca_tabelle(richiesta, pagina)
    esempi = _esempi(richiesta, procedure, pagina, tabelle)
    usate = [i.a["operazione"] for p, _ in esempi for i in p.tutte() if i.tipo in ("esegui", "attendi")]
    usate += re.findall(r"(?im)^\s*(?:esegui|attendi)\s+([a-z_]+\.[a-z0-9_]+)", sorgente)
    nomi = [n for n in dict.fromkeys([*materiale.cerca_operazioni(richiesta, pagina), *usate, *GENERICHE]) if n in materiale.operazioni]
    tabelle += [t for t in re.findall(r'tabella:\s*"([a-z0-9_]+)"', sorgente) if t in materiale.tabelle and t not in tabelle]
    catalogo = materiale.catalogo
    messaggio = testo_prompt(
        "macro_utente", richiesta=richiesta, sorgente=sorgente, pagina=f"{P.nome_pagina(pagina)} ({pagina})" if pagina else "non indicata",
        operazioni="\n".join(descrivi_operazione(catalogo.operazioni[n]) for n in nomi),
        tabelle="\n".join(descrivi_tabella(t, catalogo.tabelle[t]) for t in tabelle[:8]) or "(nessuna)",
        pagine="\n".join(f"- {k}: {P.nome_pagina(k)}" for k in _pagine(pagina, [p for p, _ in esempi], richiesta)),
        esempi="\n\n".join(s for _, s in esempi) or "(nessuna)")  # fmt: skip
    return testo_prompt("macro_sistema", funzioni=", ".join(FUNZIONI)), messaggio, set(nomi)


# --------------------------------------------------------------------------- risposta del modello


def leggi_risposta(testo: str) -> tuple[str, str]:
    """(macro, spiegazione). Il blocco ``` che contiene `procedura`; senza blocchi, dalla riga `procedura` in poi."""
    testo = (testo or "").replace("\r\n", "\n").replace("\r", "\n")
    testo = re.sub(r"(?s)<think>.*?</think>", "", testo)
    blocchi = list(re.finditer(r"(?ms)^[ \t]*```[^\n]*\n(.*?)(?:^[ \t]*```[ \t]*$|\Z)", testo))
    con_procedura = [b for b in blocchi if re.search(r"(?im)^\s*procedura\s", b[1])]
    if con_procedura:
        b = max(con_procedura, key=lambda b: len(b[1]))
        fuori = re.sub(r"(?s)```.*?(```|\Z)", "", testo[: b.start()] + "\n" + testo[b.end() :])
        return _pulisci(b[1]), _spiega(fuori)
    if m := re.search(r"(?im)^\s*procedura\s+[a-z_]", testo):
        return _pulisci(testo[m.start() :]), _spiega(testo[: m.start()])
    return "", _spiega(testo)


def _pulisci(s: str) -> str:
    return s.strip("\n").rstrip()[:MAX_BOZZA] + "\n"


def _spiega(s: str) -> str:
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s if len(s) <= MAX_SPIEGAZIONE else s[: MAX_SPIEGAZIONE - 1] + "…"


def _codice_libero(sorgente: str, usati: set[str], di_partenza: str) -> str:
    """Il codice di una procedura che c'è già diventa libero; quello del testo di partenza resta."""
    m = re.search(r"(?im)^(\s*procedura\s+)([a-z0-9_.]+)", sorgente)
    if not m or m[2] not in usati or re.search(rf"(?im)^\s*procedura\s+{re.escape(m[2])}\s*$", di_partenza):
        return sorgente
    base = "mia." + m[2].rsplit(".", 1)[-1]
    nuovo, n = base, 2
    while nuovo in usati:
        nuovo, n = f"{base}_{n}", n + 1
    return sorgente[: m.start(2)] + nuovo + sorgente[m.end(2) :]


def controlla(sorgente: str, catalogo: Catalogo, note: dict[str, Procedura], pagine: set[str]) -> tuple[list[Procedura], list[dict[str, Any]]]:
    procedure, problemi = controlla_testo(sorgente, catalogo, note, pagine)
    errori = [p.a_dati() for p in problemi if not p.avviso]
    if len(procedure) > 1:
        errori.append({"riga": procedure[1].riga, "colonna": 1, "messaggio": "Scrivi una procedura sola"})
    return procedure, errori


def _errori_per_modello(sorgente: str, errori: list[dict[str, Any]]) -> str:
    righe = sorgente.split("\n")
    uscita = []
    for e in errori[:MAX_ERRORI]:
        testo = righe[e["riga"] - 1].strip() if 0 < e["riga"] <= len(righe) else ""
        uscita.append(f"- riga {e['riga']} «{in_riga(testo, 160)}»: {in_riga(e['messaggio'], 500)}")
    if len(errori) > MAX_ERRORI:
        uscita.append(f"- e altri {len(errori) - MAX_ERRORI}")
    return "\n".join(uscita)


def _aiuti(errori: list[dict[str, Any]], materiale: Materiale, mostrate: set[str], pagina: str | None) -> str:
    """Le operazioni nominate negli errori che il modello non ha ancora visto, e quelle vicine a un nome inventato."""
    nomi: list[str] = []
    for e in errori[:MAX_ERRORI]:
        for n in re.findall(r"«([a-z_]+\.[a-z0-9_]+)»", e["messaggio"]):
            nomi += [n] if n in materiale.operazioni else materiale.cerca_operazioni(re.sub(r"[._]", " ", n), pagina, 4)
    nuove = [n for n in dict.fromkeys(nomi) if n not in mostrate][:8]
    mostrate |= set(nuove)
    return "Operazioni che possono servire:\n" + "\n".join(descrivi_operazione(materiale.catalogo.operazioni[n]) for n in nuove) if nuove else ""


async def scrivi_bozza(richiesta: str, scrivi: Scrivi, materiale: Materiale, procedure: list[tuple[Procedura, str]], *, sorgente: str = "",
                       pagina: str | None = None, orologio: Callable[[], float] = time.monotonic) -> Esito:  # fmt: skip
    """[procedure]: quelle visibili all'utente, con il testo. LlmError se il modello non dà nemmeno una bozza."""
    inizio = orologio()
    sistema, messaggio, mostrate = prompt(richiesta, sorgente, pagina, materiale, procedure)
    note = {c: x.procedura for c, x in P.predefinite().items()} | {p.codice: p for p, _ in procedure}  # anche le interne si possono chiamare
    usati, pagine = set(note), set(P.pagine())
    messaggi = [{"role": "user", "content": messaggio}]
    migliore: Esito | None = None
    giri = 0
    while True:
        try:
            risposta = await scrivi(sistema, messaggi, SECONDI_TOTALI - (orologio() - inizio))
        except LlmError:
            if migliore is None:
                raise
            break  # si dà quello che c'è
        giri += 1
        testo, spiegazione = leggi_risposta(risposta)
        if testo:
            testo = _codice_libero(testo, usati, sorgente)
            _, errori = controlla(testo, materiale.catalogo, note, pagine)
            nuova = Esito(testo, spiegazione, errori)
            if migliore is None or _peggio(nuova) <= _peggio(migliore):
                migliore = nuova
        else:
            errori = [{"riga": 1, "colonna": 1, "messaggio": "Nella risposta non c'è una macro: serve un blocco ```aura che comincia con «procedura»"}]
        if not errori or giri > MAX_CORREZIONI or orologio() - inizio > SECONDI_MASSIMI:
            break
        # solo l'ultima versione: le precedenti occuperebbero il contesto
        messaggi = [messaggi[0], {"role": "assistant", "content": f"```aura\n{testo}```" if testo else (risposta or "(vuota)")[:2_000]},
                    {"role": "user", "content": testo_prompt("macro_correzione", errori=_errori_per_modello(testo, errori),
                                                             aiuti=_aiuti(errori, materiale, mostrate, pagina))}]  # fmt: skip
    if migliore is None:
        raise LlmError("Il modello non ha scritto una macro: descrivi la richiesta con altre parole")
    migliore.giri = giri
    if not migliore.spiegazione and (p := controlla(migliore.sorgente, materiale.catalogo, note, pagine)[0]):
        migliore.spiegazione = "\n".join("- " + x["testo"] for x in P.passi(p[0], materiale.catalogo) if not x["livello"])[:MAX_SPIEGAZIONE]
    return migliore


def _peggio(e: Esito) -> tuple[bool, int]:
    """Un testo che il parser non legge dà un errore solo, ma è peggio di uno letto con tre errori."""
    try:
        P.separa(e.sorgente)
        letto = True
    except ErroreSintassi:
        letto = False
    return (not letto, len(e.errori))
