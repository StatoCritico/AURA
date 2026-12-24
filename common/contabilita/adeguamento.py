"""Adeguamento straordinario dei prezzi dei lavori, regole valide per le lavorazioni dal 1/1/2026 (23/12/2026).

L. 199/2025 (bilancio 2026), art. 1, commi 490-494, e circolare MIT 22107 del 4/11/2026:

- appalti di lavori e accordi quadro aggiudicati con la disciplina precedente al D.Lgs. 36/2023, termine delle offerte entro il
  30/6/2023, lavorazioni eseguite, contabilizzate o annotate nel libretto delle misure dal 1/1/2026 fino alla fine dei lavori;
- D = importo delle stesse lavorazioni al prezzario regionale vigente − importo ai prezzi di contratto, tutti e due al netto del ribasso;
- D > 0: si riconosce il 90% (offerte entro il 31/12/2021) o l'80% (dal 1/1/2022 al 30/6/2023), al netto di quanto già riconosciuto;
- D ≤ 0: adeguamento zero. Le voci in diminuzione entrano nel saldo ma non riducono il corrispettivo di contratto;
- risorse (c. 492): imprevisti fino al 70%, altre somme a disposizione, ribassi d'asta; reintegro quando è impegnato l'80% (c. 493).

Contratti RFI e ANAS (c. 491) e lavorazioni prima del 2026 hanno regole diverse e qui non si calcolano.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita import prezzari_lettura as L
from common.contabilita.numeri import ZERO, cent, d, euro, somma, testo

INIZIO = date(2026, 1, 1)
OFFERTE_90, OFFERTE_80 = date(2021, 12, 31), date(2023, 6, 30)
IMPREVISTI, REINTEGRO = Decimal(70), Decimal(80)  # per cento: commi 492 e 493
ABBINATA, DA_ABBINARE, ESCLUSA, UM_DIVERSA, INCOMPLETA = "abbinata", "da_abbinare", "esclusa", "um_diversa", "incompleta"
STATI = {ABBINATA: "Abbinata", DA_ABBINARE: "Da abbinare", ESCLUSA: "Esclusa dal confronto", UM_DIVERSA: "Unità di misura diversa",
         INCOMPLETA: "Senza quantità o prezzo"}  # fmt: skip


class DatiNonValidi(ValueError):
    """Messaggio per l'utente."""


def quota(offerte: date | None) -> Decimal:
    """Percentuale riconosciuta dalla data finale di presentazione delle offerte."""
    if offerte is None:
        raise DatiNonValidi("Indica il termine di presentazione delle offerte: decide se l'adeguamento si applica e con quale quota")
    if offerte <= OFFERTE_90:
        return Decimal(90)
    if offerte <= OFFERTE_80:
        return Decimal(80)
    raise DatiNonValidi("Offerte dopo il 30/6/2023: l'adeguamento straordinario non si applica. Vale la revisione dei prezzi "
                        "dell'art. 60 del D.Lgs. 36/2023 (scheda «Revisione»)")  # fmt: skip


def regola_revisione(avvio: date | None, lavori: bool = True) -> dict[str, str] | None:
    """Regola dell'art. 60 proposta dalla data di avvio della procedura; la clausola del contratto prevale. `codice` è una chiave di
    revisione.REGOLE."""
    if avvio is None:
        return None
    if avvio < date(2023, 7, 1):
        return {"codice": "", "testo": "Procedura avviata prima del D.Lgs. 36/2023: vale la clausola del contratto. Per i lavori con offerte entro il "
                "30/6/2023 guarda l'adeguamento straordinario"}  # fmt: skip
    if avvio < date(2024, 12, 31):
        return {"codice": "originario", "testo": "Art. 60 nel testo originario: oltre il 5%, 80% dell'intera variazione. Dal 27/4/2026 gli indici TOL si "
                "possono usare solo per accordo fra le parti, nei limiti del quadro economico" if lavori else
                "Art. 60 nel testo originario: oltre il 5%, 80% dell'intera variazione"}  # fmt: skip
    if not lavori:
        return {"codice": "servizi_forniture", "testo": "Art. 60 dopo il D.Lgs. 209/2024: oltre il 5%, 80% della parte eccedente. Solo contratti di durata; "
                "indici ISTAT della tabella D dell'allegato II.2-bis secondo il CPV"}  # fmt: skip
    if avvio < date(2026, 4, 27):
        return {"codice": "lavori", "testo": "Oltre il 3%, 90% della parte eccedente secondo il parere MIT 3312/2025. Attenzione: l'art. 16 dell'allegato II.2-bis "
                "lascia al testo originario (5%, 80%) le procedure avviate prima del 27/4/2026: conta la clausola del contratto. Indici TOL solo per accordo"}  # fmt: skip
    return {"codice": "lavori", "testo": "Art. 60 e allegato II.2-bis: oltre il 3%, 90% della parte eccedente, con gli indici TOL (D.D. MIT 743/2026)"}


def _numero(v: Any, nome: str, massimo: Decimal | None = None) -> Decimal:
    try:
        n = d(v)
    except ValueError as e:
        raise DatiNonValidi(f"{nome}: {e}") from e
    n = ZERO if n is None else n
    if n < 0 or (massimo is not None and n >= massimo):
        raise DatiNonValidi(f"{nome}: valore fuori misura")
    return n


def _data(v: Any, nome: str) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError as e:
        raise DatiNonValidi(f"{nome}: data non valida") from e


def scegli(righe: list[Mapping[str, Any]], dati: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Le righe del periodo: dalla voce `da_voce` alla voce `a_voce` (numeri compresi, vuoti = dall'inizio e fino alla fine)."""
    try:
        da, a = (int(dati[k]) if dati.get(k) not in (None, "") else None for k in ("da_voce", "a_voce"))
    except (TypeError, ValueError) as e:
        raise DatiNonValidi("Voci del periodo: scrivi due numeri interi") from e
    scelte = [r for r in righe if (da is None or r["n"] >= da) and (a is None or r["n"] <= a)]
    if not scelte:
        raise DatiNonValidi("Nessuna voce nel periodo: controlla i numeri della prima e dell'ultima voce")
    return scelte


def _importo(q: Decimal, p: Decimal, um: str) -> Decimal:
    return cent(q * p / 100 if um.strip() == "%" else q * p)


def netto(lavori: Decimal, sicurezza: Decimal, ribasso: Decimal) -> Decimal:
    """Il ribasso si applica al totale dei lavori, non alla sicurezza."""
    return lavori - cent(lavori * ribasso / 100) + sicurezza


def importo_periodo(righe: list[Mapping[str, Any]], dati: Mapping[str, Any]) -> dict[str, Any]:
    """Importo del periodo ai prezzi di contratto, con la sicurezza: è la base della revisione (allegato II.2-bis, tabella B)."""
    ribasso = ZERO if dati.get("prezzi_ribassati") else _numero(dati.get("ribasso"), "Ribasso", Decimal(100))
    somme, senza = {True: ZERO, False: ZERO}, []
    scelte = scegli(righe, dati)
    for r in scelte:
        q, p = d(r.get("quantita")), d(r.get("prezzo"))
        if q is None or p is None:
            senza.append(r["n"])
            continue
        somme[bool(r.get("sicurezza"))] += _importo(q, p, str(r.get("um") or ""))
    return {"voci": len(scelte), "lavori": testo(somme[False]), "sicurezza": testo(somme[True]), "importo": testo(netto(somme[False], somme[True], ribasso)),
            "avvisi": [f"Voci senza quantità o prezzo, non contate: {', '.join(map(str, senza[:10]))}"] if senza else []}  # fmt: skip


def _copertura(c: Mapping[str, Any] | None, da_coprire: Decimal) -> dict[str, Any] | None:
    if not c or not any(c.get(k) for k in ("imprevisti", "altre_somme", "ribassi")):
        return None
    imprevisti, impegnati = _numero(c.get("imprevisti"), "Imprevisti"), _numero(c.get("imprevisti_impegnati"), "Imprevisti già impegnati")
    altre, ribassi = _numero(c.get("altre_somme"), "Altre somme"), _numero(c.get("ribassi"), "Ribassi d'asta")
    usabili = max(ZERO, min(cent(imprevisti * IMPREVISTI / 100), imprevisti - impegnati))
    totale = usabili + altre + ribassi
    uso = (da_coprire * 100 / totale).quantize(Decimal("0.01")) if totale else None
    return {"imprevisti_usabili": testo(usabili), "disponibile": testo(totale), "residuo": testo(totale - da_coprire), "basta": totale >= da_coprire,
            "uso": testo(uso), "reintegro": uso is None or uso >= REINTEGRO}  # fmt: skip


def calcola(dati: Mapping[str, Any], trova) -> dict[str, Any]:
    """`dati`: righe (foglio_lavori), offerte_entro, periodo_dal, periodo_al, da_voce, a_voce, ribasso, prezzi_ribassati, gia_riconosciuto,
    scelte = {n: {"voce_id"} | {"prezzo"} | {"escludi": true}}, copertura. `trova(codice, voce_id)` dà la voce del prezzario
    (id, codice, um, prezzo, descrizione) o None."""
    percento = quota(_data(dati.get("offerte_entro"), "Termine delle offerte"))
    dal, al = _data(dati.get("periodo_dal"), "Inizio del periodo"), _data(dati.get("periodo_al"), "Fine del periodo")
    if dal is None or al is None:
        raise DatiNonValidi("Indica l'inizio e la fine del periodo delle lavorazioni")
    if dal > al:
        raise DatiNonValidi("La fine del periodo viene prima dell'inizio")
    if dal < INIZIO:
        raise DatiNonValidi("Questa scheda vale per le lavorazioni dal 1/1/2026: quelle precedenti seguono le regole del loro anno (art. 26 del D.L. 50/2022). "
                            "Separa le voci dei due periodi")  # fmt: skip
    ribasso = _numero(dati.get("ribasso"), "Ribasso", Decimal(100))
    ribasso_contratto = ZERO if dati.get("prezzi_ribassati") else ribasso
    gia = _numero(dati.get("gia_riconosciuto"), "Importo già riconosciuto")
    scelte = dati.get("scelte") or {}
    somme = {"contratto": {True: ZERO, False: ZERO}, "aggiornato": {True: ZERO, False: ZERO}}
    righe, conta, fuori, scoperto = [], dict.fromkeys(STATI, 0), 0, ZERO
    for r in scegli(dati.get("righe") or [], dati):
        q, p, um, codice = d(r.get("quantita")), d(r.get("prezzo")), str(r.get("um") or ""), str(r.get("codice") or "")
        sicurezza, scelta = bool(r.get("sicurezza")), scelte.get(str(r["n"])) or {}
        fuori += bool(r.get("data")) and not dal.isoformat() <= str(r["data"])[:10] <= al.isoformat()
        out = {"n": r["n"], "codice": codice, "descrizione": str(r.get("descrizione") or "")[:300], "um": um, "quantita": testo(q), "prezzo": testo(p),
               "sicurezza": sicurezza, "nuovo_prezzo": None, "voce_id": None, "nuovo_codice": None, "descrizione_diversa": False, "a_mano": bool(scelta)}  # fmt: skip
        nuovo, imp = None, None
        if q is None or p is None:
            stato = INCOMPLETA
        else:
            imp = _importo(q, p, um)
            if scelta.get("escludi"):
                stato = ESCLUSA
            elif scelta.get("prezzo") not in (None, ""):
                stato, nuovo = ABBINATA, _numero(scelta["prezzo"], f"Prezzo aggiornato della voce {r['n']}")
            else:
                v = trova(codice, scelta.get("voce_id"))
                stato = DA_ABBINARE
                if v is not None and v.prezzo is not None:
                    out |= {"voce_id": v.id, "nuovo_codice": v.codice}
                    if L.um_confronto(v.um) != L.um_confronto(um) and um:
                        stato = UM_DIVERSA
                    else:
                        stato, nuovo = ABBINATA, v.prezzo
                        a, b = L.testo_confronto(r.get("descrizione")), L.testo_confronto(v.descrizione)
                        out["descrizione_diversa"] = bool(a and b) and a[:60] not in b and b[:60] not in a
            somme["contratto"][sicurezza] += imp
            agg = _importo(q, nuovo, um) if nuovo is not None else imp  # senza un prezzo nuovo la voce resta com'è: differenza zero
            somme["aggiornato"][sicurezza] += agg
            if stato in (DA_ABBINARE, UM_DIVERSA):
                scoperto += imp
            out |= {"nuovo_prezzo": testo(nuovo), "importo": testo(imp), "nuovo_importo": testo(agg)}
        conta[stato] += 1
        righe.append({"importo": None, "nuovo_importo": None, **out, "stato": stato})
    c, a = (netto(s[False], s[True], x) for s, x in ((somme["contratto"], ribasso_contratto), (somme["aggiornato"], ribasso)))
    if dati.get("prezzi_ribassati"):  # le voci senza prezzo nuovo sono già nette nel file: il ribasso non va tolto due volte
        fermi = somma(d(r["importo"]) for r in righe if r["nuovo_prezzo"] is None and not r["sicurezza"])
        a = netto(somme["aggiornato"][False] - fermi, somme["aggiornato"][True] + fermi, ribasso)
    differenza = a - c
    lordo = cent(differenza * percento / 100) if differenza > 0 else ZERO
    riconosciuto = max(ZERO, lordo - gia)
    totale = somma(d(r["importo"]) for r in righe)
    avvisi = []
    if conta[DA_ABBINARE] or conta[UM_DIVERSA]:
        avvisi.append(f"{conta[DA_ABBINARE] + conta[UM_DIVERSA]} voci senza un prezzo aggiornato ({euro(scoperto * 100 / totale if totale else ZERO, 1)}% dell'importo): "
                      "per ora contano con differenza zero. Abbinale o escludile")  # fmt: skip
    if n := sum(r["descrizione_diversa"] for r in righe):
        avvisi.append(f"{n} voci hanno lo stesso codice ma una descrizione diversa dal prezzario: controlla che siano la stessa lavorazione")
    if conta[INCOMPLETA]:
        avvisi.append(f"{conta[INCOMPLETA]} voci senza quantità o prezzo non sono nel conto")
    if fuori:
        avvisi.append(f"{fuori} voci hanno nel file una data fuori dal periodo: controlla la prima e l'ultima voce")
    if differenza <= 0:
        messaggio = "Saldo nullo o in diminuzione: nessun adeguamento, e il corrispettivo di contratto non si riduce (circolare MIT 22107/2026)"
    elif not riconosciuto:
        messaggio = "L'importo già riconosciuto copre tutto l'adeguamento"
    else:
        messaggio = "Maggior importo da riconoscere all'impresa, IVA esclusa"
    return {"righe": righe, "conteggi": conta, "quota": testo(percento), "contratto": testo(c), "aggiornato": testo(a), "differenza": testo(differenza),
            "lordo": testo(lordo), "gia_riconosciuto": testo(gia), "riconosciuto": testo(riconosciuto), "messaggio": messaggio, "avvisi": avvisi,
            "completo": not (conta[DA_ABBINARE] or conta[UM_DIVERSA] or conta[INCOMPLETA]), "copertura": _copertura(dati.get("copertura"), riconosciuto)}  # fmt: skip
