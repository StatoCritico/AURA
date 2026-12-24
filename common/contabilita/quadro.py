"""Quadro economico dei contratti, avanzamento e quadrature (23/12/2026). Funzioni pure in Decimal; le letture dal database
sono in quadro_dati.py.

Voci dei lavori: Allegato I.7, art. 5, del D.Lgs. 36/2023. Per servizi e forniture il Codice non fissa un elenco: lo schema è
una proposta di AURA. Ogni voce ha la sua aliquota IVA; l'IVA si calcola voce per voce e si espone a parte. Un importo che
manca resta vuoto: i totali dicono quante voci sono da compilare.

Tutte le grandezze dell'avanzamento sono IVA esclusa e le note di credito si sottraggono:
- affidato: importo del contratto (dell'OdL); varianti: differenza fra il quadro vigente e quello di affidamento;
- contabilizzato: ultimo SAL; se il contratto ha OdL con contabilità propria si sommano (come common/contabilita/avanzamento.py);
- certificato: certificati di pagamento emessi;
- fatturato: quote delle fatture, escluse quelle rifiutate e i PDF non ancora confermati;
- liquidato: quote delle fatture liquidate o pagate; pagato: quote per la parte coperta dai pagamenti;
- revisione dei prezzi: importi dei SAL revisionali, a parte: non è compresa nelle grandezze sopra.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from common.contabilita.controlli_fatture import confronta_certificato
from common.contabilita.numeri import CENT, ZERO, cent, d, euro, somma
from common.contratti import contabilita_odl

LAVORI, SERVIZI_FORNITURE = "lavori", "servizi_forniture"
TIPI = {LAVORI: "Lavori", SERVIZI_FORNITURE: "Servizi e forniture"}
FASI = {"iniziale": "Iniziale (progetto o richiesta)", "affidamento": "Dopo l'affidamento", "variante": "Variante", "assestato": "Assestato o finale"}
FONTE_LAVORI = "Voci dell'Allegato I.7, art. 5, del D.Lgs. 36/2023"
FONTE_SERVIZI = "Schema proposto da AURA: per servizi e forniture il Codice non fissa un elenco di voci"

# codice, sezione, descrizione, contrattuale, lettera dell'art. 5. I codici B seguono i numeri della lettera e): B5 = e.5
_VOCI_LAVORI = (
    ("A1", "A", "Lavori a corpo e a misura, al netto del ribasso", True, "a"),
    ("A2", "A", "Costi della sicurezza non soggetti a ribasso", True, "b"),
    ("A3", "A", "Misure di prevenzione e contrasto delle infiltrazioni criminali, non soggette a ribasso", True, "c"),
    ("A4", "A", "Opere di mitigazione e compensazione dell'impatto ambientale e sociale (massimo 2% del costo dell'opera) e monitoraggio ambientale", False, "d"),
    ("B1", "B", "Lavori in amministrazione diretta esclusi dall'appalto, anche con rimborso previa fattura", False, "e.1"),
    ("B2", "B", "Rilievi, accertamenti e indagini a cura della stazione appaltante", False, "e.2"),
    ("B3", "B", "Rilievi, accertamenti e indagini a cura del progettista", False, "e.3"),
    ("B4", "B", "Allacciamenti ai pubblici servizi e superamento di interferenze", False, "e.4"),
    ("B5", "B", "Imprevisti", False, "e.5"),
    ("B6", "B", "Accantonamenti per revisione prezzi e modifiche (artt. 60 e 120, comma 1, lettera a)", False, "e.6"),
    ("B7", "B", "Acquisizione di aree o immobili, indennizzi", False, "e.7"),
    ("B8", "B", "Spese tecniche: progettazione e attività preliminari, coordinamento della sicurezza, conferenze di servizi, direzione lavori, "
                "assistenza, contabilità, incentivi (art. 45)", False, "e.8"),
    ("B9", "B", "Supporto al RUP, assicurazione dei progettisti dipendenti, verifica preventiva della progettazione (art. 42)", False, "e.9"),
    ("B10", "B", "Spese dell'art. 45, commi 6 e 7", False, "e.10"),
    ("B11", "B", "Commissioni giudicatrici", False, "e.11"),
    ("B12", "B", "Pubblicità", False, "e.12"),
    ("B13", "B", "Prove di laboratorio, accertamenti e verifiche tecniche (art. 116, comma 11), eventuale monitoraggio successivo", False, "e.13"),
    ("B14", "B", "Collaudo tecnico-amministrativo, collaudo statico e altri collaudi specialistici", False, "e.14"),
    ("B15", "B", "Verifica preventiva dell'interesse archeologico (art. 41, comma 4)", False, "e.15"),
    ("B16", "B", "Rimedi alternativi alla tutela giurisdizionale", False, "e.16"),
    ("B17", "B", "Opere artistiche, se dovute (legge 717/1949)", False, "e.17"),
    ("B18", "B", "Altre imposte e contributi dovuti per legge (l'IVA è calcolata voce per voce)", False, "e.18"),
)  # fmt: skip
_VOCI_SERVIZI = (
    ("A1", "A", "Prestazioni o forniture affidate", True, None),
    ("A2", "A", "Oneri della sicurezza da interferenze, non soggetti a ribasso", True, None),
    ("B1", "B", "Opzioni e rinnovi", False, None),
    ("B2", "B", "Revisione dei prezzi (art. 60)", False, None),
    ("B3", "B", "Imprevisti e modifiche", False, None),
    ("B4", "B", "Incentivi alle funzioni tecniche (art. 45)", False, None),
    ("B5", "B", "Commissione, pubblicità e contributo ANAC", False, None),
    ("B6", "B", "Supporto al direttore dell'esecuzione e verifica di conformità", False, None),
    ("B7", "B", "Altre imposte e contributi dovuti per legge (l'IVA è calcolata voce per voce)", False, None),
)
DA_AFFIDARE = {LAVORI: "Lavori a corpo e a misura, soggetti a ribasso", SERVIZI_FORNITURE: "Prestazioni o forniture da affidare"}
ECONOMIE = "ECO"  # economie da ribasso, dopo l'affidamento


def voci_predefinite(tipo: str) -> list[dict[str, Any]]:
    elenco = _VOCI_LAVORI if tipo == LAVORI else _VOCI_SERVIZI
    return [{"codice": c, "sezione": s, "descrizione": d, "importo": None, "aliquota_iva": None, "contrattuale": k,
             "fonte": f"All. I.7, art. 5, lett. {lettera}" if lettera else None, "ordine": i}
            for i, (c, s, d, k, lettera) in enumerate(elenco)]  # fmt: skip


def tipo_predefinito(natura: str | None) -> str:
    return LAVORI if natura == "lavori" else SERVIZI_FORNITURE


def precompila(contratto: Mapping[str, Any], proposta: Mapping[str, Any] | None, tipo: str, fase: str) -> list[dict[str, Any]]:
    """Le voci predefinite con gli importi che AURA conosce (contratto, altrimenti modulo del RUP) e la loro provenienza. Gli
    altri restano vuoti. Nel quadro iniziale i lavori sono a base di affidamento, negli altri al netto del ribasso."""
    voci = voci_predefinite(tipo)
    per_codice = {v["codice"]: v for v in voci}
    proposta = proposta or {}

    def leggi(campo: str, nel_modulo: str | None = None) -> tuple[Decimal | None, str | None]:
        if contratto.get(campo) is not None:
            return contratto[campo], "Contratto"
        x = proposta.get(nel_modulo or campo)
        return (x, "Modulo del RUP") if x is not None else (None, None)

    def metti(codice: str, importo: Decimal | None, fonte: str | None, aliquota: Decimal | None = None) -> None:
        if importo is not None:
            per_codice[codice].update(importo=cent(importo), fonte=fonte)
        if aliquota is not None:
            per_codice[codice]["aliquota_iva"] = aliquota

    def aggiungi(codice: str, descrizione: str, importo: Decimal, aliquota: Decimal | None, fonte: str | None) -> None:
        voci.append({"codice": codice, "sezione": "B", "descrizione": descrizione, "importo": cent(importo), "aliquota_iva": aliquota,
                     "contrattuale": False, "fonte": fonte, "ordine": 0})  # fmt: skip

    sicurezza, fonte_sicurezza = leggi("importo_sicurezza", "oneri_sicurezza")
    base, fonte_base = leggi("importo_base")
    importo, fonte_importo = leggi("importo", "importo_contrattuale")
    aliquota, _ = leggi("iva_percentuale")
    affidato = None if importo is None else importo - (sicurezza or ZERO)
    if fase == "iniziale":
        metti("A1", base, f"{fonte_base}: importo a base di affidamento", aliquota)
        per_codice["A1"]["descrizione"] = DA_AFFIDARE[tipo]
    else:
        come = "importo contrattuale" + (" meno la sicurezza" if sicurezza else ", oneri della sicurezza non indicati" if sicurezza is None else "")
        metti("A1", affidato, f"{fonte_importo}: {come}", aliquota)
    metti("A2", sicurezza, fonte_sicurezza, aliquota)
    incentivi, fonte = leggi("importo_incentivi")
    if incentivi is not None:
        if tipo == LAVORI:  # la lettera e.8 li mette con le spese tecniche: qui a parte, perché l'importo è noto
            per_codice["B8"]["descrizione"] = "Spese tecniche: progettazione, sicurezza, direzione lavori, contabilità (incentivi a parte)"
            aggiungi("B8.1", "Incentivi alle funzioni tecniche (art. 45)", incentivi, ZERO, fonte)
        else:
            metti("B4", incentivi, fonte, ZERO)
    opzioni, fonte = leggi("importo_opzioni")
    if opzioni is not None:
        if tipo == LAVORI:
            aggiungi("B6.1", "Opzioni previste nell'affidamento", opzioni, aliquota, fonte)
        else:
            metti("B1", opzioni, fonte, aliquota)
    if fase != "iniziale" and base is not None and affidato is not None and base > affidato:
        aggiungi(ECONOMIE, "Economie da ribasso", base - affidato, aliquota, "Importo a base di affidamento meno importo affidato")
    return riordina(voci)


def _chiave_codice(codice: str) -> tuple:
    pezzi = [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.findall(r"[0-9]+|[^0-9.]+", codice.upper())]
    return codice.upper() == ECONOMIE, pezzi


def riordina(voci: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per sezione e codice (B2 prima di B10), le economie in fondo; `ordine` progressivo."""
    voci = sorted(voci, key=lambda v: (v["sezione"], _chiave_codice(v["codice"])))
    return [{**v, "ordine": i} for i, v in enumerate(voci)]


def iva_voce(v: Mapping[str, Any]) -> Decimal | None:
    if v["importo"] is None or v["aliquota_iva"] is None:
        return None
    return cent(v["importo"] * v["aliquota_iva"] / 100)


def totali(voci: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Totali per sezione e generali; `contrattuale` = voci affidate all'operatore; conteggi di ciò che manca."""
    voci = list(voci)
    sezioni = {}
    for s in sorted({v["sezione"] for v in voci}):
        della = [v for v in voci if v["sezione"] == s]
        sezioni[s] = {"imponibile": somma(v["importo"] for v in della), "iva": somma(iva_voce(v) for v in della)}
    imponibile, iva = somma(x["imponibile"] for x in sezioni.values()), somma(x["iva"] for x in sezioni.values())
    contrattuali = [v["importo"] for v in voci if v["contrattuale"] and v["importo"] is not None]
    return {"sezioni": sezioni, "imponibile": imponibile, "iva": iva, "totale": imponibile + iva,
            "contrattuale": somma(contrattuali) if contrattuali else None,
            "senza_importo": sum(v["importo"] is None for v in voci),
            "senza_aliquota": sum(bool(v["importo"]) and v["aliquota_iva"] is None for v in voci)}  # fmt: skip


def confronta(prima: Iterable[Mapping[str, Any]], dopo: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Le voci di due versioni affiancate, con la differenza."""
    a, b = ({v["codice"]: v for v in x} for x in (prima, dopo))
    out = []
    for codice in dict.fromkeys([*b, *a]):
        x, y = a.get(codice), b.get(codice)
        uno, due = (v["importo"] if v else None for v in (x, y))
        out.append({"codice": codice, "sezione": (y or x)["sezione"], "descrizione": (y or x)["descrizione"], "prima": uno, "dopo": due,
                    "differenza": None if uno is None and due is None else cent((due or ZERO) - (uno or ZERO))})  # fmt: skip
    return riordina(out)


# --------------------------------------------------------------------------- avanzamento


@dataclass
class Situazione:
    """Tutto ciò che AURA sa di un contratto, già letto. Le liste sono dizionari con i nomi delle colonne."""

    contratto: dict[str, Any]
    ordini: list[dict[str, Any]] = field(default_factory=list)  # id, numero, oggetto, importo, stato
    quadri: list[dict[str, Any]] = field(default_factory=list)  # con `voci`, per versione
    sal: list[dict[str, Any]] = field(default_factory=list)  # id, ordine_id, numero, data, totale
    certificati: list[dict[str, Any]] = field(default_factory=list)  # emessi, da fatture.certificati_di
    quote: list[dict[str, Any]] = field(default_factory=list)  # quota + dati della fattura + pagato (somma dei pagamenti)
    atti: dict[str | None, list[dict]] = field(default_factory=dict)  # atti contabili scritti in AURA, per OdL
    revisioni: list[dict[str, Any]] = field(default_factory=list)  # ordine_id, importo
    varianti_a_mano: Decimal | None = None  # varianti e opzioni scritte nel Riepilogo, per i contratti senza un quadro di variante
    collegati: list[dict[str, Any]] = field(default_factory=list)  # incarichi e applicativi nel quadro (riepilogo.py)
    applicativi: list[dict[str, Any]] = field(default_factory=list)  # di un accordo quadro: codice, importo
    accordo: dict[str, Any] | None = None  # di un contratto applicativo: codice, importo, totale degli applicativi
    tolleranza: Decimal = Decimal("1.00")

    @property
    def vigente(self) -> dict[str, Any] | None:
        return next((q for q in reversed(self.quadri) if q["vigente"]), None)

    @property
    def di_affidamento(self) -> dict[str, Any] | None:
        """L'ultimo quadro di affidamento: la base da cui si misurano le varianti."""
        return next((q for q in reversed(self.quadri) if q["fase"] == "affidamento"), None)


def conta(q: Mapping[str, Any]) -> bool:
    """La quota entra nei totali: non rifiutata, non un PDF da confermare."""
    return q["stato"] != "rifiutata" and not q["da_confermare"]


def pagato_quota(q: Mapping[str, Any]) -> Decimal | None:
    """La parte di imponibile della quota coperta dai pagamenti: i mandati possono comprendere l'IVA o essere al netto di una
    ritenuta, quindi conta la proporzione sul netto da pagare. None se non si può dire. Una nota di credito conta come pagata
    solo quando è segnata tale, cioè incassata a parte: se è compensata, il mandato è già più basso."""
    if q["segno"] < 0 or not q["pagato"]:
        return q["imponibile"] if q["stato"] == "pagata" else ZERO
    if not q["netto_a_pagare"]:
        return None
    if abs(q["pagato"] - q["netto_a_pagare"]) <= CENT:
        return q["imponibile"]
    return cent(q["imponibile"] * q["pagato"] / q["netto_a_pagare"])


def _contabilizzato(s: Situazione, ordine: str | None) -> tuple[Decimal, str] | None:
    """(importo, fonte) di un OdL o, con None, dei SAL del contratto senza OdL."""
    propri = [x for x in s.sal if x["ordine_id"] == ordine and x["totale"] is not None]
    if propri:
        ultimo = max(propri, key=lambda x: x["numero"])
        return ultimo["totale"], f"SAL n. {ultimo['numero']}"
    progressivi = [v for a in s.atti.get(ordine, []) if (v := contabilita_odl.importo(a.get(contabilita_odl.CAMPO_PROGRESSIVO))) is not None]
    return (max(progressivi), "atti contabili di AURA o importi a mano") if progressivi else None


def _liquidato_atti(s: Situazione, ordine: str | None) -> Decimal | None:
    pagati = [v for a in s.atti.get(ordine, []) if (v := contabilita_odl.importo(a.get(contabilita_odl.CAMPO_PAGAMENTO))) is not None]
    return somma(pagati) if pagati else None


def varianti(s: Situazione) -> tuple[Decimal | None, Decimal | None, Decimal]:
    """(affidato, aggiornato, varianti). Se nell'archivio l'importo del contratto comprende già la variante, l'affidato è quello
    del quadro di affidamento: la variante non si conta due volte."""
    importo = s.contratto["importo"]
    vigente, base = s.vigente, s.di_affidamento
    if not vigente or not base or vigente is base or vigente["fase"] == "iniziale":
        a_mano = s.varianti_a_mano or ZERO
        return importo, None if importo is None else importo + a_mano, a_mano
    nuovo, vecchio = totali(vigente["voci"])["contrattuale"], totali(base["voci"])["contrattuale"]
    if nuovo is None or vecchio is None:
        return importo, importo, ZERO
    delta = nuovo - vecchio
    if importo is None:
        return vecchio, nuovo, delta
    if abs(importo - nuovo) <= s.tolleranza < abs(importo - vecchio):
        return importo - delta, importo, delta
    return importo, importo + delta, delta


def _meno(a: Decimal | None, b: Decimal | None) -> Decimal | None:
    return None if a is None or b is None else a - b


def avanzamento(s: Situazione, ordine_id: str | None = None) -> dict[str, Any]:
    """Le grandezze del contratto o, con [ordine_id], di un suo OdL. None = AURA non ha il dato."""
    fonti: dict[str, str] = {}
    note: list[str] = []
    if ordine_id is None:
        affidato, aggiornato, delta = varianti(s)
        fonti["affidato"] = "importo del contratto"
        if delta and s.di_affidamento and s.vigente is not s.di_affidamento and s.vigente["fase"] != "iniziale":
            fonti["varianti"] = f"quadro «{s.vigente['nome']}» rispetto a «{s.di_affidamento['nome']}»"
        elif delta:
            fonti["varianti"] = "scritte a mano nel Riepilogo"
        chiavi: list[str | None] = list(dict.fromkeys([None, *(o["id"] for o in s.ordini), *(x["ordine_id"] for x in s.sal)]))
        certificati, quote, revisioni = s.certificati, s.quote, s.revisioni
    else:
        affidato = aggiornato = next((o["importo"] for o in s.ordini if o["id"] == ordine_id), None)
        delta, chiavi = ZERO, [ordine_id]
        fonti["affidato"] = "importo dell'OdL"
        certificati, quote, revisioni = ([x for x in elenco if x["ordine_id"] == ordine_id] for elenco in (s.certificati, s.quote, s.revisioni))
    da_confermare = [q for q in quote if q["da_confermare"] and q["stato"] != "rifiutata"]
    quote = [q for q in quote if conta(q)]
    contabili = [x for k in chiavi if (x := _contabilizzato(s, k)) is not None]
    atti = [x for k in chiavi if (x := _liquidato_atti(s, k)) is not None]
    contabilizzato = somma(x[0] for x in contabili) if contabili else None
    if contabili:
        fonti["contabilizzato"] = contabili[0][1] if len(contabili) == 1 else f"ultimi SAL di {len(contabili)} contabilità"
    certificato = somma(c["importo"] for c in certificati) if certificati else None
    if certificati:
        fonti["certificato"] = f"{len(certificati)} certificat{'o emesso' if len(certificati) == 1 else 'i emessi'}"
    elif atti:
        certificato, fonti["certificato"] = somma(atti), "atti di liquidazione di AURA o importi a mano"
    fatturato = liquidato = pagato = None
    if quote:
        fatturato = somma(q["segno"] * q["imponibile"] for q in quote)
        liquidato = somma(q["segno"] * q["imponibile"] for q in quote if q["stato"] in ("liquidata", "pagata"))
        pagate = [(q, pagato_quota(q)) for q in quote]
        pagato = somma(q["segno"] * v for q, v in pagate if v is not None)
        incerte = [q["numero"] for q, v in pagate if v is None]
        if incerte:
            note.append("Pagamenti non contati, manca il netto da pagare della fattura: " + ", ".join(incerte[:5]))
        n = len({q["fattura_id"] for q in quote})
        fonti["fatturato"] = f"{n} fattur{'a' if n == 1 else 'e'}"
        fonti["liquidato"], fonti["pagato"] = "stato delle fatture", "pagamenti delle fatture"
    elif atti:
        liquidato, fonti["liquidato"] = somma(atti), "atti di liquidazione di AURA o importi a mano"
    # le fatture al lordo comprendono la ritenuta dello 0,50% che il certificato toglie; l'anticipazione non ha un certificato di SAL
    ritenute = somma(c["ritenuta"] for c in certificati if c["ritenuta"] and _forma(s, c) == "lordo")
    anticipi = somma(q["segno"] * q["imponibile"] for q in quote if q["tipo_documento"] in ("TD02", "TD03") and not q["certificato_id"])
    if anticipi and certificato is not None:
        note.append(f"Anticipazione fatturata {euro(anticipi)}: è nel fatturato, non nel residuo da fatturare")
    if certificato is not None:
        base, su = certificato + ritenute, "certificato"
    elif contabilizzato is not None:
        base, su = contabilizzato, "contabilizzato"
    else:
        base, su = aggiornato, "affidato"
    gia = (fatturato or ZERO) - (anticipi if certificato is not None else ZERO)
    residui = {"da_contabilizzare": _meno(aggiornato, contabilizzato or ZERO), "da_fatturare": _meno(base, gia), "da_liquidare": _meno(fatturato, liquidato),
               "da_pagare": _meno(liquidato, pagato), "contrattuale": _meno(aggiornato, fatturato or ZERO)}  # fmt: skip
    grandezze = {"affidato": affidato, "varianti": delta, "aggiornato": aggiornato, "contabilizzato": contabilizzato, "certificato": certificato,
                 "fatturato": fatturato, "liquidato": liquidato, "pagato": pagato}  # fmt: skip
    percentuali = {k: cent(grandezze[k] * 100 / aggiornato) for k in ("contabilizzato", "certificato", "fatturato", "liquidato", "pagato")
                   if grandezze[k] is not None and aggiornato}  # fmt: skip
    if revisioni:
        fonti["revisione_prezzi"] = f"{len(revisioni)} SAL revisional{'e' if len(revisioni) == 1 else 'i'}"
    return {**grandezze, "revisione_prezzi": somma(r["importo"] for r in revisioni) if revisioni else None, "residui": residui,
            "residuo_da_fatturare_su": su, "ritenute_nelle_fatture": ritenute, "percentuali": percentuali, "fonti": fonti, "note": note,
            "da_confermare": somma(q["segno"] * q["imponibile"] for q in da_confermare if q["imponibile"] is not None) if da_confermare else None,
            "iva_fatturata": somma(q["segno"] * q["iva"] for q in quote if q["iva"] is not None) if quote else None}  # fmt: skip


def _del_certificato(s: Situazione, c: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [q for q in s.quote if q["certificato_id"] == c["id"] and conta(q)]


def _forma(s: Situazione, c: Mapping[str, Any]) -> str | None:
    quote = _del_certificato(s, c)
    if not quote or c["importo"] is None:
        return None
    return confronta_certificato(somma(q["segno"] * q["imponibile"] for q in quote), c["importo"], c["ritenuta"], s.tolleranza)[0]


def per_voce(s: Situazione) -> list[dict[str, Any]]:
    """Le voci del quadro vigente con impegnato (le voci affidate; per le altre quanto fatturato), speso (fatturato) e residuo.
    L'ultima riga raccoglie le quote senza una voce, o con una voce che il quadro non ha più."""
    if s.vigente is None:
        return []
    voci = s.vigente["voci"]
    codici = {v["codice"] for v in voci}
    speso: dict[str | None, Decimal] = {}
    for q in s.quote:
        if conta(q):
            k = q["voce_quadro"] if q["voce_quadro"] in codici else None
            speso[k] = speso.get(k, ZERO) + q["segno"] * q["imponibile"]
    out = []
    for v in voci:
        x = speso.get(v["codice"], ZERO)
        out.append({"codice": v["codice"], "sezione": v["sezione"], "descrizione": v["descrizione"], "contrattuale": v["contrattuale"],
                    "importo": v["importo"], "impegnato": v["importo"] if v["contrattuale"] else x, "speso": x,
                    "residuo": _meno(v["importo"], x)})  # fmt: skip
    if None in speso:
        out.append({"codice": None, "sezione": None, "descrizione": "Fatture senza una voce del quadro", "contrattuale": False, "importo": None,
                    "impegnato": None, "speso": speso[None], "residuo": None})  # fmt: skip
    return out


# --------------------------------------------------------------------------- quadratura

OK, ATTENZIONE, ERRORE, NON_VERIFICABILE = "ok", "attenzione", "errore", "non_verificabile"
_PESO = {NON_VERIFICABILE: 0, OK: 1, ATTENZIONE: 2, ERRORE: 3}


def semaforo(verifiche: Iterable[Mapping[str, Any]]) -> str:
    return max((v["esito"] for v in verifiche), key=_PESO.__getitem__, default=NON_VERIFICABILE)


class _Verifiche(list):
    def __init__(self, tolleranza: Decimal):
        super().__init__()
        self.tolleranza = tolleranza

    def metti(self, codice: str, titolo: str, esito: str, spiegazione: str, differenza: Decimal | None = None) -> None:
        self.append({"codice": codice, "titolo": titolo, "esito": esito, "differenza": cent(differenza), "spiegazione": spiegazione})

    def uguali(self, codice: str, titolo: str, x: Decimal, y: Decimal, nomi: tuple[str, str], aiuto: str = "") -> None:
        va_bene = abs(x - y) <= self.tolleranza
        self.metti(codice, titolo, OK if va_bene else ERRORE, f"{nomi[0]} {euro(x)}, {nomi[1]} {euro(y)}"
                   + (f". {aiuto}" if aiuto and not va_bene else ""), x - y)  # fmt: skip

    def non_oltre(self, codice: str, titolo: str, x: Decimal | None, y: Decimal | None, nomi: tuple[str, str], aiuto: str = "") -> None:
        if x is None or y is None:
            self.metti(codice, titolo, NON_VERIFICABILE, f"Dato mancante: {(nomi[0] if x is None else nomi[1]).lower()}")
            return
        oltre = x - y > self.tolleranza
        self.metti(codice, titolo, ERRORE if oltre else OK, f"{nomi[0]} {euro(x)}, {nomi[1]} {euro(y)}" + (f". {aiuto}" if oltre and aiuto else ""),
                   x - y if oltre else None)  # fmt: skip


def quadratura(s: Situazione) -> list[dict[str, Any]]:
    """Le verifiche sulle cifre del contratto. Uno scarto entro la tolleranza dell'ente va bene, ma si mostra."""
    v = _Verifiche(s.tolleranza)
    a = avanzamento(s)
    _quadro(s, a, v)
    if s.contratto.get("accordo_quadro") and s.applicativi:
        v.non_oltre("accordo", "Contratti applicativi entro l'accordo quadro", somma(x["importo"] for x in s.applicativi), a["aggiornato"],
                    ("Applicativi", "accordo quadro"), "I contratti applicativi superano l'importo massimo")  # fmt: skip
        if senza := [x["codice"] or "?" for x in s.applicativi if x["importo"] is None]:
            v.metti("accordo_importi", "Importo dei contratti applicativi", ATTENZIONE, "Senza importo: " + ", ".join(senza[:10]))
    if s.accordo:
        v.non_oltre("accordo", "Contratti applicativi entro l'accordo quadro", s.accordo["applicativi"], s.accordo["importo"],
                    (f"Tutti gli applicativi di {s.accordo['codice']}", "accordo quadro"), "I contratti applicativi superano l'importo massimo")  # fmt: skip
    if a["contabilizzato"] is None:
        v.metti("sal", "SAL entro contratto e varianti", NON_VERIFICABILE, "Nessuno stato di avanzamento in AURA")
    else:
        v.non_oltre("sal", "SAL entro contratto e varianti", a["contabilizzato"], a["aggiornato"], ("Contabilizzato", "importo del contratto"),
                    "Serve una variante o un atto aggiuntivo")  # fmt: skip
    _certificati(s, v)
    if a["fatturato"] is None:
        v.metti("fatturato", "Fatturato entro contratto e varianti", NON_VERIFICABILE, "Nessuna fattura contata per il contratto")
    else:
        revisione = max(a["revisione_prezzi"] or ZERO, ZERO)
        limite = None if a["aggiornato"] is None else a["aggiornato"] + revisione
        v.non_oltre("fatturato", "Fatturato entro contratto e varianti", a["fatturato"], limite,
                    ("Fatturato", "importo del contratto" + (" e revisione dei prezzi" if revisione else "")))  # fmt: skip
        v.non_oltre("liquidato", "Liquidato entro il fatturato", a["liquidato"], a["fatturato"], ("Liquidato", "fatturato"),
                    "Se c'è una nota di credito, segna anche quella come liquidata")  # fmt: skip
        v.non_oltre("pagato", "Pagato entro il liquidato", a["pagato"], a["liquidato"], ("Pagato", "liquidato"), "Ci sono pagamenti di fatture non liquidate")
    _fatture(s, v)
    return list(v)


def _quadro(s: Situazione, a: Mapping[str, Any], v: _Verifiche) -> None:
    q = s.vigente
    if q is None:
        v.metti("quadro", "Quadro economico", NON_VERIFICABILE, "Il contratto non ha un quadro economico in AURA")
        return
    tot = totali(q["voci"])
    titolo = "Totale del quadro = somma delle voci"
    if q["importo_atto"] is None:
        v.metti("quadro", titolo, NON_VERIFICABILE, f"Le voci fanno {euro(tot['totale'])} IVA compresa: scrivi il totale riportato nell'atto per confrontarlo")
    else:
        v.uguali("quadro", titolo, tot["totale"], q["importo_atto"], ("Voci con IVA", "totale dell'atto"),
                 f"Voci senza importo: {tot['senza_importo']}, senza aliquota IVA: {tot['senza_aliquota']}")  # fmt: skip
    titolo = "Voci affidate = importo del contratto"
    if q["fase"] == "iniziale":
        v.metti("affidato", titolo, NON_VERIFICABILE, "Il quadro vigente è quello iniziale: aggiungi la versione dopo l'affidamento")
        _imprevisti(q, tot, v)
    elif tot["contrattuale"] is None or s.contratto["importo"] is None:
        v.metti("affidato", titolo, NON_VERIFICABILE, "Manca l'importo del contratto" if s.contratto["importo"] is None else "Le voci affidate non hanno un importo")
    else:
        v.uguali("affidato", titolo, tot["contrattuale"], a["aggiornato"], ("Voci affidate", "contratto e varianti"))


def _imprevisti(q: Mapping[str, Any], tot: Mapping[str, Any], v: _Verifiche) -> None:
    """Lavori: imprevisti e lavori in amministrazione diretta dal 5 al 10% dell'importo a base di gara, sicurezza compresa
    (Allegato I.7, art. 5, comma 2); mitigazione e compensazione entro il 2% del costo dell'opera (comma 1, lettera d)."""
    if q["tipo"] != LAVORI:
        return
    per_codice = {x["codice"]: x["importo"] for x in q["voci"]}
    if tot["contrattuale"] and per_codice.get("B5") is not None:
        insieme = per_codice["B5"] + (per_codice.get("B1") or ZERO)
        percento = cent(insieme * 100 / tot["contrattuale"])
        v.metti("imprevisti", "Imprevisti e amministrazione diretta fra il 5 e il 10%", OK if 5 <= percento <= 10 else ATTENZIONE,
                f"Sono il {euro(percento)}% dell'importo a base di gara (Allegato I.7, art. 5, comma 2)")  # fmt: skip
    if per_codice.get("A4") and tot["imponibile"]:
        percento = cent(per_codice["A4"] * 100 / tot["imponibile"])
        v.metti("mitigazione", "Mitigazione e compensazione entro il 2%", OK if percento <= 2 else ATTENZIONE,
                f"Sono il {euro(percento)}% del quadro, IVA esclusa. Il limite non comprende il monitoraggio ambientale (Allegato I.7, art. 5, lettera d)")  # fmt: skip


def _certificati(s: Situazione, v: _Verifiche) -> None:
    """Somma dei certificati più le trattenute progressive dell'ultimo = importo progressivo del suo SAL."""
    if not s.certificati:
        if s.sal:
            v.metti("certificati", "Certificati e trattenute = SAL", NON_VERIFICABILE, "Ci sono stati di avanzamento ma nessun certificato emesso")
        return
    sal = {x["id"]: x for x in s.sal}
    nomi = {o["id"]: f", OdL {o['numero']:02d}" for o in s.ordini}
    for k in dict.fromkeys(c["ordine_id"] for c in s.certificati):
        propri = [c for c in s.certificati if c["ordine_id"] == k]
        con_sal = [c for c in propri if c["sal_id"] in sal]
        titolo = f"Certificati e trattenute = SAL{nomi.get(k, '')}"
        ultimo = max(con_sal, key=lambda c: (sal[c["sal_id"]]["numero"], c["numero"]), default=None)
        if ultimo is None or sal[ultimo["sal_id"]]["totale"] is None:
            v.metti("certificati", titolo, NON_VERIFICABILE, "I certificati non sono collegati a un SAL con l'importo")
            continue
        maturato = sal[ultimo["sal_id"]]["totale"]
        calcolo = ultimo["calcolo"]
        pezzi = [("certificati", somma(c["importo"] for c in propri)), ("ritenuta 0,50%", ultimo["ritenuta_progressiva"]),
                 ("ritenuta di garanzia", d(calcolo.get("garanzia"))),
                 ("recupero dell'anticipazione", ultimo["recupero_anticipazione"]),
                 ("detrazioni", d(calcolo.get("detrazioni")))]  # fmt: skip
        x = somma(importo for _, importo in pezzi)
        v.metti("certificati", titolo, OK if abs(x - maturato) <= s.tolleranza else ERRORE, " + ".join(f"{n} {euro(i)}" for n, i in pezzi if i)
                + f" = {euro(x)}; SAL n. {sal[ultimo['sal_id']]['numero']}: {euro(maturato)}", x - maturato)  # fmt: skip


def _fatture(s: Situazione, v: _Verifiche) -> None:
    contate = [q for q in s.quote if conta(q)]
    senza_fattura = []
    for c in s.certificati:
        quote = _del_certificato(s, c)
        if not quote or c["importo"] is None:
            senza_fattura.append(str(c["numero"]))
            continue
        fatturato = somma(q["segno"] * q["imponibile"] for q in quote)
        forma, scarto = confronta_certificato(fatturato, c["importo"], c["ritenuta"], s.tolleranza)
        come = {"netto": " (fatturato al netto della ritenuta)", "lordo": f" (fatturato al lordo della ritenuta di {euro(c['ritenuta'])})"}.get(forma or "", "")
        v.metti("certificato_fattura", f"Fatturato = certificato n. {c['numero']}", OK if forma else ERRORE,
                f"Fatturato {euro(fatturato)}, certificato {euro(c['importo'])}{come}", scarto)  # fmt: skip
    if s.certificati:
        v.metti("certificati_senza", "Certificati con la fattura", ATTENZIONE if senza_fattura else OK,
                "Senza una fattura collegata: n. " + ", ".join(senza_fattura) if senza_fattura else "Ogni certificato ha la sua fattura")  # fmt: skip
        sciolte = sorted({q["numero"] for q in contate if not q["certificato_id"] and q["segno"] > 0 and q["tipo_documento"] not in ("TD02", "TD03")})
        v.metti("fatture_senza", "Fatture con il certificato", ATTENZIONE if sciolte else OK,
                "Senza un certificato collegato: " + ", ".join(sciolte[:10]) if sciolte else "Ogni fattura ha il suo certificato")  # fmt: skip
    if contate:
        fuori = {q["fattura_id"]: (q["numero"], q["quote_fattura"] - q["fattura_imponibile"]) for q in contate
                 if q["fattura_imponibile"] is not None and abs(q["quote_fattura"] - q["fattura_imponibile"]) > CENT}  # fmt: skip
        v.metti("quote", "Quote = imponibile della fattura", ERRORE if fuori else OK,
                "Da ripartire: " + ", ".join(n for n, _ in list(fuori.values())[:10]) if fuori else "Le quote coprono l'imponibile di ogni fattura",
                somma(x for _, x in fuori.values()) if fuori else None)  # fmt: skip
        _iva(s, contate, v)
        if proposte := sorted({q["numero"] for q in contate if q["proposta"]}):
            v.metti("proposte", "Abbinamenti proposti da AURA", ATTENZIONE, "Contati nei totali, da confermare: " + ", ".join(proposte[:10]))
    if attesa := sorted({q["numero"] or "senza numero" for q in s.quote if q["da_confermare"]}):
        v.metti("da_confermare", "Fatture lette da PDF", ATTENZIONE, "Da confermare, fuori dai totali: " + ", ".join(attesa[:10]))


def _iva(s: Situazione, contate: list[dict[str, Any]], v: _Verifiche) -> None:
    """Le aliquote delle fatture sono fra quelle delle voci affidate (o quella del contratto); imposta = aliquota per imponibile."""
    q = s.vigente
    ammesse = {x["aliquota_iva"] for x in q["voci"] if x["contrattuale"] and x["aliquota_iva"] is not None} if q else set()
    if not ammesse and s.contratto.get("iva_percentuale") is not None:
        ammesse = {s.contratto["iva_percentuale"]}
    diverse, errate = {}, {}
    for x in contate:
        for r in x["riepiloghi"] or []:
            aliquota = Decimal(r.get("aliquota") or 0)
            if aliquota and ammesse and aliquota not in ammesse:
                diverse[f"{x['numero']} ({euro(aliquota)}%)"] = True
            scarto = Decimal(r.get("imposta") or 0) - cent(Decimal(r.get("imponibile") or 0) * aliquota / 100)
            if abs(scarto) > CENT:
                errate[x["numero"]] = scarto
    if errate:
        v.metti("iva_calcolo", "IVA delle fatture", ERRORE, "Imposta diversa da aliquota per imponibile: " + ", ".join(errate), somma(errate.values()))
    if not ammesse:
        v.metti("iva", "Aliquota IVA", NON_VERIFICABILE, "L'aliquota IVA non è indicata né nel quadro né nel contratto")
        return
    v.metti("iva", "Aliquota IVA", ATTENZIONE if diverse else OK, f"Prevista: {', '.join(euro(y) for y in sorted(ammesse))}%. "
            + ("Diversa in: " + ", ".join(diverse) if diverse else "Le fatture hanno un'aliquota prevista"))  # fmt: skip
