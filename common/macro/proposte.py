"""Quello che l'assistente sa e può proporre di una procedura guidata (progettazione/aura_chat_ai.md): elenco breve per il prompt, passi e
domande, controllo dei valori riconosciuti nella richiesta dell'utente. Il modello non esegue niente: sceglie un codice che esiste, AURA
controlla, l'utente avvia e conferma ogni valore."""

from __future__ import annotations

from typing import Any

from common.macro import procedure as P
from common.macro.catalogo import Catalogo
from common.macro.errori import ErroreRisposta
from common.macro.espressioni import in_testo
from common.macro.interprete import _valore
from common.macro.limiti import regex
from common.macro.sicurezza import e_credenziale
from common.macro.sintassi import Istruzione, Procedura

MAX_PASSI = 60
MAX_SCELTE = 30
MAX_VALORE = 1_000  # caratteri di un valore proposto
_SI, _NO = {"si", "sì", "vero", "true", "1", "yes"}, {"no", "falso", "false", "0"}


def in_riga(testo: Any, massimo: int = 200) -> str:
    """Una riga sola: i testi delle macro degli utenti finiscono nel prompt."""
    t = " ".join(str(testo or "").split())
    return t if len(t) <= massimo else t[: massimo - 1] + "…"


def _scelte(i: Istruzione) -> list[tuple[Any, str]] | None:
    """(valore, etichetta) di una scelta scritta nella procedura; None se l'elenco si legge dai dati durante l'esecuzione."""
    da = i.a["da"]
    if da[0] != "lista":
        return None
    uscita = []
    for e in da[1]:
        if e[0] == "lit":
            uscita.append((e[1], in_testo(e[1])))
            continue
        campi = {k[1]: v[1] for k, v in e[1] if k[0] == "lit" and v[0] == "lit"} if e[0] == "ogg" else {}
        valore = campi.get(i.a.get("valore"))
        if valore is None:
            return None
        uscita.append((valore, in_testo(campi.get("etichetta") or campi.get("nome") or valore)))
    return uscita


def domande(p: Procedura) -> dict[str, Istruzione]:
    """nome -> la prima `chiedi`, `scegli` o `carica` con quel nome."""
    uscita: dict[str, Istruzione] = {}
    for i in p.tutte():
        if i.tipo in ("chiedi", "scegli", "carica"):
            uscita.setdefault(i.a["nome"], i)
    return uscita


def descrivi_domande(p: Procedura) -> list[dict[str, Any]]:
    uscita = []
    for nome, i in domande(p).items():
        tipo = {"chiedi": i.a.get("tipo"), "scegli": "scelta", "carica": "file"}[i.tipo]
        d: dict[str, Any] = {"nome": nome, "domanda": in_riga(P._t(i.a["titolo" if i.tipo == "scegli" else "etichetta"])), "tipo": tipo}
        if i.a.get("obbligatorio"):
            d["obbligatoria"] = True
        if i.a.get("aiuto"):
            d["aiuto"] = in_riga(P._t(i.a["aiuto"]))
        if i.tipo == "scegli":
            scelte = _scelte(i)
            d["scelte"] = [e for _, e in scelte[:MAX_SCELTE]] if scelte else "si leggono dai dati di AURA: indica il codice o il nome"
        uscita.append(d)
    return uscita


def descrivi(p: Procedura, catalogo: Catalogo) -> dict[str, Any]:
    """Passi e domande di una procedura, per il modello."""
    passi = P.passi(p, catalogo)
    d = P.descrivi(p, catalogo)
    return {"codice": p.codice, "titolo": in_riga(p.titolo), "descrizione": in_riga(p.descrizione, 400),
            "pagine": [P.nome_pagina(x) for x in p.pagine], "durata_minuti": p.durata, "conferme": d["conferme"], "passi_a_mano": d["a_mano"],
            "passi": ["  " * x["livello"] + in_riga(x["testo"]) for x in passi[:MAX_PASSI]], "altri_passi": max(0, len(passi) - MAX_PASSI),
            "domande": descrivi_domande(p)}  # fmt: skip


def riga(p: Procedura) -> str:
    """Una procedura nell'elenco del prompt."""
    chieste = ", ".join(n for n, i in domande(p).items() if i.tipo != "carica")
    return f"- {p.codice}: {in_riga(p.titolo, 120)}. {in_riga(p.descrizione, 160)}" + (f" Domande: {in_riga(chieste, 160)}" if chieste else "")


def controlla_valori(p: Procedura, valori: Any) -> tuple[dict[str, Any], list[str]]:
    """(valori accettati, perché gli altri no). Si accettano solo i nomi delle domande e solo valori del tipo giusto: restano proposte, la
    procedura fa comunque la domanda."""
    if not isinstance(valori, dict):
        return {}, ["I valori vanno in un oggetto {nome della domanda: valore}"] if valori else []
    note = domande(p)
    buoni: dict[str, Any] = {}
    scartati: list[str] = []
    for nome, v in list(valori.items())[:50]:
        if v is None or v == "":
            continue
        nome = str(nome)[:60]
        i = note.get(nome)
        if i is None:
            scartati.append(f"«{in_riga(nome)}» non è una domanda di questa procedura ({', '.join(note) or 'non ne ha'})")
        elif i.tipo == "carica":
            scartati.append(f"«{nome}» è un file: lo carica l'utente")
        elif e_credenziale(nome) or isinstance(v, str) and len(v) > MAX_VALORE:
            scartati.append(f"«{nome}»: valore non ammesso")
        else:
            try:
                buoni[nome] = _scelto(i, v) if i.tipo == "scegli" else _scritto(i, v)
            except ErroreRisposta as e:
                scartati.append(f"«{nome}»: {in_riga(e.messaggio)}")
    return buoni, scartati


def _scritto(i: Istruzione, v: Any) -> Any:
    tipo = i.a["tipo"]
    if tipo == "si_no" and not isinstance(v, bool):
        t = str(v).strip().lower()
        if t not in _SI | _NO:
            raise ErroreRisposta("serve sì o no")
        return t in _SI
    if tipo in ("numero", "data", "testo") and isinstance(v, str):
        v = in_riga(v, MAX_VALORE)
    if i.a.get("formato") and isinstance(v, str) and (espressione := regex(i.a["formato"])[0]) and not espressione.search(v) and espressione.search(v.upper()):
        v = v.upper()  # i codici si scrivono spesso in minuscolo
    return _valore(tipo, v, {}, i.a.get("formato"))


def _scelto(i: Istruzione, v: Any) -> Any:
    if isinstance(v, list):
        if not i.a.get("multiplo"):
            raise ErroreRisposta("si può scegliere una voce sola")
        return [_scelto(i, x) for x in v[:MAX_SCELTE]]
    if not isinstance(v, str | int | float) or isinstance(v, bool):
        raise ErroreRisposta("serve il codice o il nome della voce")
    v = in_riga(v) if isinstance(v, str) else v
    if (scelte := _scelte(i)) is None:
        return v  # si confronta con i dati veri durante l'esecuzione
    cercato = in_testo(v).lower()
    for valore, etichetta in scelte:
        if cercato in (in_testo(valore).lower(), etichetta.lower()):
            return valore
    raise ErroreRisposta(f"«{in_riga(v, 60)}» non è fra le scelte ({', '.join(e for _, e in scelte[:MAX_SCELTE])})")
