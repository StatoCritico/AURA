"""Controlli sulle fatture (23/12/2026): deterministici, in Decimal, con la spiegazione per l'utente.

Due gruppi: `controlli_documento` guarda la sola fattura (somme, IVA, totale, scissione dei pagamenti, codici) con le
tolleranze delle specifiche dello SdI: 0,01 euro su riga e imposta (controlli 00423 e 00421), 1 euro sull'imponibile per
aliquota (00422). `controlli_contratto` la confronta con il contratto, il certificato e le altre fatture, con la
tolleranza scelta dall'ente. Livelli: ok, info, attenzione, errore.

Uno scarto dal certificato si contesta (nota di credito): non è una delle cause per cui un'amministrazione può rifiutare
una fattura elettronica (art. 2-bis del D.M. 55/2013, introdotto dal D.M. 132/2020), elencate in CAUSE_RIFIUTO.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita.fatturapa import NON_DEL_FORNITORE, TIPI_DOCUMENTO, FatturaLetta
from common.contabilita.numeri import CENT, ZERO, cent, euro, somma, testo
from common.contratti.cig import cup_valido, messaggio_cig

OK, INFO, ATTENZIONE, ERRORE = "ok", "info", "attenzione", "errore"
GRAVITA = {OK: 0, INFO: 1, ATTENZIONE: 2, ERRORE: 3}
UNO = Decimal("1.00")
RITENUTA = Decimal("0.005")  # 0,50%: art. 11, comma 6, D.Lgs. 36/2023
CAUSE_RIFIUTO = {
    "non_resa": "Operazione non resa al destinatario",
    "cig_cup": "CIG o CUP mancante o errato, quando dovuto",
    "dispositivi_medici": "Codice di repertorio dei dispositivi medici mancante o errato",
    "aic": "Codice AIC del farmaco mancante o errato, con quantità e numero di confezioni",
    "impegno": "Estremi dell'impegno di spesa mancanti o errati (solo regioni ed enti locali)",
}


def voce(codice: str, livello: str, messaggio: str, differenza: Decimal | None = None) -> dict[str, Any]:
    v = {"codice": codice, "livello": livello, "messaggio": messaggio}
    if differenza is not None:
        v["differenza"] = testo(cent(differenza))
    return v


def peggiore(voci: Iterable[Mapping[str, Any]]) -> str:
    return max((v["livello"] for v in voci), key=GRAVITA.__getitem__, default=OK)


def _d(v: Any) -> Decimal:
    return ZERO if v in (None, "") else Decimal(str(v))


def _prezzo_scontato(prezzo: Decimal, sconti: Iterable[tuple]) -> Decimal:
    for tipo, percento, importo in sconti or ():
        delta = importo if importo is not None else prezzo * percento / 100 if percento is not None else ZERO
        prezzo += delta if tipo == "MG" else -delta
    return prezzo


def controlli_documento(f: FatturaLetta) -> list[dict[str, Any]]:
    """La fattura da sola. Per i PDF, senza righe né riepiloghi, valgono solo i controlli possibili."""
    v: list[dict[str, Any]] = []
    if f.dati.get("divisa") not in (None, "EUR"):
        v.append(voce("divisa", ERRORE, f"La fattura è in {f.dati['divisa']}: AURA somma solo importi in euro"))
    if f.tipo_documento in NON_DEL_FORNITORE:
        v.append(voce("tipo", ATTENZIONE, f"{f.tipo_documento} – {TIPI_DOCUMENTO[f.tipo_documento]}: di norma non è una fattura del "
                      "fornitore e AURA non l'abbina da sola a un contratto"))  # fmt: skip
    if f.righe:
        sbagliate, massimo = [], ZERO
        for r in f.righe:
            if r["prezzo"] is None or r["totale"] is None:
                continue
            quantita = r["quantita"] if r["quantita"] is not None else Decimal(1)
            scarto = abs(_prezzo_scontato(r["prezzo"], r.get("sconti") or ()) * quantita - r["totale"])
            if scarto > CENT + Decimal("0.005"):  # 0,01 oltre l'arrotondamento
                sbagliate.append(r["numero"] or "?")
                massimo = max(massimo, scarto)
        v.append(voce("righe", ERRORE, "Prezzo per quantità diverso dal totale nelle righe " + ", ".join(map(str, sbagliate[:10])), massimo)
                 if sbagliate else voce("righe", OK, "In ogni riga prezzo per quantità dà il totale"))  # fmt: skip
        v += _riepiloghi_e_righe(f)
    if f.riepiloghi:
        errate = [(r, s) for r in f.riepiloghi if r["imposta"] is not None
                  and (s := abs(_d(r["imponibile"]) * _d(r["aliquota"]) / 100 - _d(r["imposta"]))) > CENT + Decimal("0.005")]  # fmt: skip
        v += [voce("iva", ERRORE, f"IVA al {euro(_d(r['aliquota']))}%: su {euro(_d(r['imponibile']))} l'imposta indicata è "
                   f"{euro(_d(r['imposta']))}", s) for r, s in errate]  # fmt: skip
        if not errate:
            v.append(voce("iva", OK, "L'imposta di ogni aliquota è giusta"))
        senza = [r for r in f.riepiloghi if _d(r["aliquota"]) == 0 and not r["natura"]]
        if senza:
            v.append(voce("natura", ATTENZIONE, "Aliquota zero senza il codice natura dell'operazione"))
    if f.totale is not None and f.imponibile is not None and f.iva is not None:
        if f.dati.get("totale_calcolato"):
            v.append(voce("totale", INFO, "Il totale non è scritto nella fattura: è la somma di imponibile e IVA"))
        else:
            scarto = f.totale - f.imponibile - f.iva - _d(f.dati.get("arrotondamento"))
            if abs(scarto) <= CENT:
                v.append(voce("totale", OK, "Imponibile più IVA dà il totale"))
            elif f.bollo and abs(scarto - f.bollo) <= CENT:
                v.append(voce("totale", INFO, f"Il totale comprende il bollo di {euro(f.bollo)} euro, che non è fra gli importi delle righe"))
            else:
                v.append(voce("totale", ATTENZIONE, f"Imponibile più IVA fa {euro(f.imponibile + f.iva)}, il totale scritto è {euro(f.totale)}", scarto))
    v += _scissione(f)
    previsti = [Decimal(p["importo"]) for p in f.dati.get("pagamenti_previsti", []) if p.get("importo")]
    if previsti and f.netto_a_pagare is not None:
        scarto = abs(somma(previsti)) - abs(f.netto_a_pagare)
        if abs(scarto) > CENT:
            v.append(voce("pagamento", ATTENZIONE, f"I pagamenti indicati fanno {euro(abs(somma(previsti)))}, il netto da pagare al fornitore è "
                          f"{euro(f.netto_a_pagare)}" + (": sembra compresa l'IVA in scissione" if f.split_payment and f.iva
                          and abs(scarto - f.iva) <= CENT else ""), scarto))  # fmt: skip
        else:
            v.append(voce("pagamento", OK, "I pagamenti indicati corrispondono al netto da pagare"))
    v += _codici(f)
    if f.segno < 0 and not any(r["tipo"] == "fattura_collegata" for r in f.dati.get("riferimenti", [])):
        v.append(voce("nota_credito", ATTENZIONE, "La nota di credito non dice quale fattura corregge"))
    if f.dati.get("importi_negativi"):
        v.append(voce("segno", INFO, "La nota di credito aveva importi negativi: AURA li tiene positivi e li sottrae una volta sola"))
    return v


def _riepiloghi_e_righe(f: FatturaLetta) -> list[dict[str, Any]]:
    per_aliquota: dict[Decimal, list[Decimal]] = {}
    for r in f.righe:
        if r["totale"] is not None and r["aliquota"] is not None:
            per_aliquota.setdefault(r["aliquota"].normalize(), [ZERO, ZERO, ZERO])[0] += r["totale"]
    for c in f.dati.get("casse", []):
        per_aliquota.setdefault(_d(c.get("aliquota_iva")).normalize(), [ZERO, ZERO, ZERO])[0] += _d(c.get("importo"))
    for r in f.riepiloghi:
        voci = per_aliquota.setdefault(_d(r["aliquota"]).normalize(), [ZERO, ZERO, ZERO])
        voci[1] += _d(r["imponibile"]) - _d(r["arrotondamento"])
        voci[2] += _d(r["spese_accessorie"])
    fuori = []
    for aliquota, (righe, imponibile, accessorie) in sorted(per_aliquota.items()):
        scarto = imponibile - righe
        if abs(scarto) > UNO and abs(scarto - accessorie) > UNO:
            fuori.append(voce("imponibile", ERRORE, f"Aliquota {euro(aliquota)}%: le righe fanno {euro(righe)}, l'imponibile di riepilogo è "
                              f"{euro(imponibile)}", scarto))  # fmt: skip
    return fuori or [voce("imponibile", OK, "La somma delle righe dà l'imponibile di ogni aliquota")]


def _scissione(f: FatturaLetta) -> list[dict[str, Any]]:
    """Verso una pubblica amministrazione l'IVA esposta va in scissione dei pagamenti (art. 17-ter D.P.R. 633/1972), salvo i
    compensi soggetti a ritenuta d'acconto (comma 1-sexies)."""
    if not f.iva or f.split_payment is None:
        return []
    if f.split_payment:
        if f.ritenuta:
            return [voce("scissione", ATTENZIONE, "Scissione dei pagamenti su un compenso con ritenuta d'acconto: di norma è escluso")]
        miste = [r for r in f.riepiloghi if _d(r["imposta"]) and r["esigibilita"] != "S"]
        if miste:
            return [voce("scissione", ATTENZIONE, "Solo una parte dell'IVA è in scissione dei pagamenti")]
        return [voce("scissione", OK, "IVA in scissione dei pagamenti")]
    if f.ritenuta:
        return [voce("scissione", OK, "Compenso con ritenuta d'acconto: niente scissione dei pagamenti")]
    return [voce("scissione", ATTENZIONE, "L'IVA non è in scissione dei pagamenti (esigibilità S), attesa verso un ente pubblico")]


def _codici(f: FatturaLetta) -> list[dict[str, Any]]:
    v = []
    if not f.cig:
        v.append(voce("cig", ATTENZIONE, "Nella fattura manca il CIG: quando è dovuto, senza non si può pagare"))
    else:
        errati = [f"{c}: {m}" for c in f.cig if (m := messaggio_cig(c))]
        v.append(voce("cig", ATTENZIONE, "; ".join(errati)) if errati else voce("cig", OK, "CIG con formato valido: " + ", ".join(f.cig)))
        if f.dati.get("cig_dal_testo"):
            v.append(voce("cig_testo", INFO, "Il CIG non è nel suo campo: è stato trovato nella causale o nelle descrizioni"))
    errati = [c for c in f.cup if not cup_valido(c)]
    if errati:
        v.append(voce("cup", ATTENZIONE, "CUP con formato errato: " + ", ".join(errati)))
    return v


# --------------------------------------------------------------------------- confronto con il contratto


def controlli_contratto(
    f: Mapping[str, Any],
    quote: list[Mapping[str, Any]],
    contratti: Mapping[int, Mapping[str, Any]],
    certificati: Mapping[str, Mapping[str, Any]],
    simili: list[Mapping[str, Any]],
    tolleranza: Decimal = UNO,
) -> list[dict[str, Any]]:
    """[f]: colonne della fattura. [contratti]: id → {codice, cig, cup, piva (operatore e consorziata esecutrice), natura,
    accordo_quadro}. [certificati]: id → {numero, importo, ritenuta (di questo certificato), iva}. [simili]: altre fatture dello
    stesso fornitore che somigliano a questa."""
    v: list[dict[str, Any]] = []
    stesse = [s for s in simili if s["numero"] == f["numero"]]
    if stesse:
        v.append(voce("duplicato", ATTENZIONE, f"Dello stesso fornitore c'è un'altra {'nota' if f['segno'] < 0 else 'fattura'} con lo stesso numero, del "
                      + ", ".join(sorted({f"{s['data']:%d/%m/%Y}" for s in stesse if s['data']}))))  # fmt: skip
    elif simili:
        v.append(voce("duplicato", INFO, "Stesso fornitore, data e totale della fattura n. " + ", ".join(s["numero"] for s in simili[:5])))
    if not quote:
        v.append(voce("contratto", ATTENZIONE, "La fattura non è collegata a nessun contratto"))
        return v
    imponibile = f["imponibile"]
    if imponibile is not None:
        scarto = somma(q["imponibile"] for q in quote) - imponibile
        v.append(voce("quote", ERRORE if scarto > CENT else ATTENZIONE, "Le quote dei contratti fanno "
                      f"{euro(imponibile + scarto)}, l'imponibile è {euro(imponibile)}", scarto) if abs(scarto) > CENT
                 else voce("quote", OK, "Le quote dei contratti coprono tutto l'imponibile"))  # fmt: skip
    collegati = [c for i in dict.fromkeys(q["contratto_id"] for q in quote) if (c := contratti.get(i))]
    ammessi = {x for c in collegati for x in c["cig"]}
    estranei = [c for c in f["cig"] or [] if c not in ammessi]
    if estranei:
        v.append(voce("cig_contratto", ATTENZIONE, f"CIG {', '.join(estranei)} non è fra quelli del contratto "
                      + ", ".join(c["codice"] or "" for c in collegati)))  # fmt: skip
    elif f["cig"]:
        v.append(voce("cig_contratto", OK, "Il CIG è quello del contratto"))
    cup_contratti = {x for c in collegati for x in c["cup"]}
    if cup_contratti and not f["cup"]:
        v.append(voce("cup_contratto", ATTENZIONE, "Il contratto ha un CUP ma la fattura non lo riporta"))
    elif cup_contratti and (estranei := [c for c in f["cup"] if c not in cup_contratti]):
        v.append(voce("cup_contratto", ATTENZIONE, f"CUP {', '.join(estranei)} diverso da quello del contratto"))
    for c in collegati:
        if c.get("accordo_quadro"):
            v.append(voce("accordo_quadro", ATTENZIONE, f"{c['codice']} è un accordo quadro: se la fattura riguarda un contratto applicativo, spostala lì"))
        if c["piva"] and f["fornitore_piva"]:
            if f["fornitore_piva"] in c["piva"][1:]:
                v.append(voce("fornitore", INFO, "Il fornitore è la consorziata esecutrice del contratto"))
            elif f["fornitore_piva"] not in c["piva"]:
                v.append(voce("fornitore", ATTENZIONE, f"Il fornitore non è l'operatore del contratto {c['codice']}: può essere un subappalto con "
                              "pagamento diretto, un raggruppamento o una cessione del credito"))  # fmt: skip
            else:
                v.append(voce("fornitore", OK, "Il fornitore è l'operatore del contratto"))
    v += _con_certificato(f, quote, contratti, certificati, tolleranza)
    return v


def _con_certificato(f, quote, contratti, certificati, tolleranza) -> list[dict[str, Any]]:
    v, visti = [], False
    for ident in dict.fromkeys(q["certificato_id"] for q in quote if q.get("certificato_id")):
        c = certificati.get(ident)
        if c is None or c["importo"] is None:
            continue
        visti = True
        esito, scarto = confronta_certificato(somma(q["imponibile"] for q in quote if q.get("certificato_id") == ident), c["importo"],
                                              c.get("ritenuta"), tolleranza)  # fmt: skip
        if esito is None:
            v.append(voce("certificato", ATTENZIONE, f"L'imponibile non corrisponde al certificato n. {c['numero']}, di {euro(c['importo'])} euro: "
                          "si contesta e si chiede una nota di credito (non è una causa di rifiuto)", scarto))  # fmt: skip
        else:
            v.append(voce("certificato", OK, f"L'imponibile corrisponde al certificato n. {c['numero']}, {ESITI_CERTIFICATO[esito]}", scarto))
    if not visti and f["segno"] > 0 and not (f["dati"] or {}).get("ritenuta_050_esposta") and any(
            (contratti.get(q["contratto_id"]) or {}).get("natura") in ("lavori", "servizi") for q in quote):  # fmt: skip
        v.append(voce("ritenuta_050", INFO, "La fattura non nomina la ritenuta dello 0,50% (art. 11, comma 6, D.Lgs. 36/2023) e non è collegata a un "
                      "certificato: controlla se l'importo è al netto o al lordo della ritenuta"))  # fmt: skip
    return v


ESITI_CERTIFICATO = {"netto": "al netto della ritenuta dello 0,50%", "lordo": "al lordo della ritenuta dello 0,50%", "uguale": "che non ha ritenute"}


def confronta_certificato(fatturato: Decimal, importo: Decimal, ritenuta: Decimal | None, tolleranza: Decimal) -> tuple[str | None, Decimal]:
    """(netto, lordo, uguale o None se non torna; scarto dal valore più vicino). Le due forme sono ammesse tutte e due."""
    if not ritenuta:
        scarto = fatturato - importo
        return ("uguale" if abs(scarto) <= tolleranza else None), scarto
    netto, lordo = fatturato - importo, fatturato - importo - ritenuta
    forma, scarto = min((("netto", netto), ("lordo", lordo)), key=lambda x: abs(x[1]))
    return (forma if abs(scarto) <= tolleranza else None), scarto


def controllo_scadenza(scadenza: date | None, stato: str, oggi: date, segno: int = 1) -> dict[str, Any] | None:
    """Cambia ogni giorno: si calcola quando si guarda, non si salva."""
    if segno < 0 or stato in ("pagata", "rifiutata"):
        return None
    if scadenza is None:
        return voce("scadenza", INFO, "La scadenza del pagamento non è indicata")
    giorni = (scadenza - oggi).days
    if giorni < 0:
        return voce("scadenza", ERRORE, f"Pagamento scaduto da {-giorni} giorn{'o' if giorni == -1 else 'i'}")
    if giorni <= 10:
        return voce("scadenza", ATTENZIONE, "Il pagamento scade oggi" if not giorni else f"Il pagamento scade fra {giorni} giorn{'o' if giorni == 1 else 'i'}")
    return voce("scadenza", OK, f"Il pagamento scade il {scadenza:%d/%m/%Y}")
