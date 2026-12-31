"""Bozze delle lettere sulle garanzie: testo semplice da correggere e scaricare in Word o LibreOffice. I numeri vengono da calcolo.py, mai dal modello.
Ciò che AURA non sa resta fra parentesi quadre."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from common.garanzie import modelli as M
from common.garanzie import norme as N
from common.garanzie.calcolo import Dovuto, Posizione, Svincolo, euro

FORMATI = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "odt": "application/vnd.oasis.opendocument.text"}


def _riferimenti(p: Posizione, tipo: str, garante: str | None, numero: str | None) -> list[str]:
    return [f"Contratto: {p.nome}", f"CIG: {', '.join(p.cig) or '[CIG]'}", f"Impresa: {p.operatore or '[impresa]'}", f"Garanzia: {(tipo or 'garanzia').lower()} n. {numero or '[numero]'}, rilasciata da {garante or '[garante]'}"]


def _lettera(destinatari: list[str], oggetto: str, corpo: list[str]) -> str:
    return "\n".join([f"[Luogo], {date.today():%d/%m/%Y}", "", *destinatari, "", f"Oggetto: {oggetto}", "", *corpo, "", "Distinti saluti", "", "Il Responsabile unico del progetto", "[nome e firma]"])


def svincolo(p: Posizione, g: Any, s: Svincolo) -> str:
    gia = Decimal(str(g.svincolato or 0))
    perche = ("è stato emesso il certificato di collaudo o di regolare esecuzione" if g.tipo == M.DEFINITIVA else "l'anticipazione è stata interamente recuperata") if s.totale else \
        (f"è stato emesso lo stato di avanzamento per un importo progressivo di {euro(p.sal)}" + (f" del {p.sal_data:%d/%m/%Y}" if p.sal_data else "")
         if g.tipo == M.DEFINITIVA else f"dell'anticipazione erogata sono stati recuperati {euro(p.recuperato)}")  # fmt: skip
    return _lettera(
        [f"A {g.garante or '[garante]'}", "[PEC del garante]", f"e p.c. {p.operatore or '[impresa]'}", "[PEC dell'impresa]"], f"comunicazione di svincolo {'' if s.totale else 'progressivo '}della garanzia",
        [*_riferimenti(p, g.tipo, g.garante, g.numero), "", f"Si comunica che {perche}.", f"Calcolo: {s.formula}.", "",
         f"Importo garantito iniziale: {euro(g.importo_prestato)}", f"Già svincolato: {euro(gia)}", f"Svincolato con la presente: {euro(s.da_registrare)}", f"Importo ancora garantito: {euro(s.resta)}", "",
         "La garanzia si intende quindi svincolata per intero." if s.totale else "La garanzia resta valida per l'importo ancora garantito, alle stesse condizioni.",
         f"Riferimento: {s.norma}."])  # fmt: skip


def integrazione(p: Posizione, tipo: str, prestato: Decimal, d: Dovuto, righe: list[Any]) -> str:
    g = righe[0] if righe else None
    aumento = p.importo_iniziale is not None and p.aggiornato is not None and p.aggiornato > p.importo_iniziale
    return _lettera(
        [f"A {p.operatore or '[impresa]'}", "[PEC dell'impresa]"], f"richiesta di integrazione della garanzia ({tipo.lower()})" if righe else f"richiesta di garanzia ({tipo.lower()})",
        [*(_riferimenti(p, tipo, g.garante, g.numero) if g else _riferimenti(p, tipo, None, None)[:3]), "",
         *([f"L'importo del contratto è passato da {euro(p.importo_iniziale)} a {euro(p.aggiornato)}."] if aumento else []),
         f"Importo dovuto: {euro(d.importo)}" + (f" ({d.formula})" if d.formula else ""), f"Importo prestato: {euro(prestato)}", f"Importo da integrare: {euro(d.importo - prestato)}", "",
         "Si chiede di trasmettere entro [giorni] giorni dal ricevimento della presente l'appendice di integrazione o una nuova garanzia, firmata digitalmente dal garante, conforme allo schema tipo del "
         + N.SCHEMI[0][0] + ".",
         *([f"Riferimento: {d.norma}."] if d.norma else [])])  # fmt: skip


def modifiche(p: Posizione, tipo: str | None, esito: Mapping[str, Any]) -> str:
    dati = {k: v.get("valore") for k, v in (esito.get("dati") or {}).items()}
    richieste = [f"{i}. {x[:1].upper()}{x[1:]};" for i, x in enumerate(esito.get("modifiche") or [], 1)]
    dubbi = [f"- {x['titolo']}: {x['esito']}." for x in esito.get("punti") or [] if x["colore"] == "da_controllare" and x["codice"] not in ("firma", "limiti")]
    return _lettera(
        [f"A {p.operatore or '[impresa]'}", "[PEC dell'impresa]", f"e p.c. {dati.get('garante') or '[garante]'}"], f"garanzia presentata per il contratto {p.codice}: richiesta di modifiche",
        [*_riferimenti(p, tipo or esito.get("tipo") or "garanzia", dati.get("garante"), dati.get("numero")), "",
         *(["Dall'esame della garanzia risulta necessario:", "", *richieste, ""] if richieste else ["Dall'esame della garanzia non risultano modifiche da chiedere.", ""]),
         *(["[Punti che l'ufficio deve ancora controllare: toglili o completali prima di inviare]", *dubbi, ""] if dubbi else []),
         *(["Si chiede di trasmettere entro [giorni] giorni dal ricevimento della presente la garanzia corretta, o un'appendice, firmata digitalmente dal garante."] if richieste else [])])  # fmt: skip


def html(testo: str) -> str:
    from html import escape

    righe = "".join(f"<p>{escape(r)}</p>" if r.strip() else "<p>&nbsp;</p>" for r in testo.split("\n"))
    return f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>body{{font-family:Arial;font-size:11pt}} p{{margin:0 0 4pt 0}}</style></head><body>{righe}</body></html>'
