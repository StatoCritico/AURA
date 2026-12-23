"""Dati già noti ad AURA da mettere nelle domande e nei campi di un atto nuovo (23/12/2026).

Quando si crea un atto per un contratto, prima di aprirlo si raccolgono i dati che AURA ha già: il contratto e il suo
accordo quadro, l'operatore economico, il modulo del RUP da cui il contratto è nato, l'anagrafica del RUP, l'unità
operativa. Poi si compilano le domande e i campi del modello che chiedono quei dati, riconosciuti dal **nome** (gli
stessi nomi in tutti i modelli dell'ufficio: `importo_contratto`, `operatore_pec`, `aq_oggetto`…). Quello che manca
si cerca negli altri atti dello stesso contratto che l'utente può vedere ([DA_ALTRI_ATTI]).

Regole:
- si scrive solo ciò che è registrato: nessuna deduzione su valutazioni (requisiti, DURC, conflitti di interessi,
  motivazioni), che restano da compilare;
- una risposta «no» si dà solo se il dato la dimostra (es. non è un contratto applicativo), mai perché manca un dato;
- non si sovrascrive mai un valore già presente; tutto resta modificabile nell'atto.

Funzioni pure: la lettura del database è in api/src/precompilazione.py.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from common.contratti import proposte as P
from common.modelli import formato_importo, importo_da_testo

# Dati che valgono per tutto il contratto: si riprendono da un altro atto dello stesso contratto. Mai quelli del
# singolo atto (date, protocolli, importi dei pagamenti, numeri di SAL) né i dati personali dei dichiaranti.
DA_ALTRI_ATTI = frozenset((
    "legale_rappresentante", "legale_rappresentante_nascita", "operatore_rea", "operatore_composizione", "operatore_indirizzo",
    "operatore_localita", "operatore_pec", "operatore_piva", "esecutrice_denominazione", "esecutrice_pec", "rappresentante",
    "repertorio", "protocollo_contratto", "data_contratto", "contratto_estremi", "determina_numero", "determina_data",
    "registro_sistema", "preventivo_protocollo", "preventivo_data", "nome_piattaforma", "numero_procedura",
    "aq_oggetto", "aq_cig", "aq_importo", "aq_determina_numero", "aq_determina_data", "aq_data_contratto", "aq_data_stipula",
    "aq_protocollo", "collaudatore_nome", "collaudatore_qualifica", "collaudatore_nomina", "data_consegna_lavori", "presidio",
    "sede_lavori", "titolo_contratto", "conto_economico", "piano_investimenti", "direttore_uo", "dl_nome", "dl_pec", "dl_qualifica",
    "cse_nome", "cse_pec", "rup_qualifica", "ccnl", "ccnl_operatore", "ccnl_codice", "nomina_rup", "atto_nomina_rup",
    "attestazione_soa", "categorie_soa", "indice_revisione", "articoli_pagamento",
))  # fmt: skip
# domande a scelta o sì/no che descrivono il contratto, non il singolo atto
DOMANDE_DA_ALTRI_ATTI = frozenset(("unita_operativa", "categoria", "codice_applicabile", "contratto_applicativo", "rti", "pnrr",
                                   "servizi_ingegneria", "professionista", "tipo_intervento", "corrispettivo"))  # fmt: skip

# opzioni del modello Word del modulo RUP (M47B) -> codici della sicurezza in AURA
_SICUREZZA_NEI_MODELLI = {"psc_schema_tipo": "psc_tipo", "informativa_5_giorni": "informativa_5ug",
                          "informativa_intellettuali": "informativa_intellettuale"}  # fmt: skip
_CATEGORIA_NEI_MODELLI = {P.LAVORI: "lavori", P.SERVIZI: "servizi", P.INTELLETTUALI: "servizi_professionali",
                          P.FORNITURA: "forniture", P.FORNITURA_POSA: "forniture"}  # fmt: skip


@dataclass
class Dati:
    """Quello che AURA sa del contratto. I dizionari hanno le sole colonne presenti nel database."""

    contratto: Mapping[str, Any]
    famiglia: str | None = None
    codice_appalti: str | None = None  # es. «D.Lgs. 36/2023 …»
    operatore: Mapping[str, Any] = field(default_factory=dict)
    esecutrice: Mapping[str, Any] = field(default_factory=dict)
    accordo_quadro: Mapping[str, Any] = field(default_factory=dict)
    modulo_rup: Mapping[str, Any] = field(default_factory=dict)  # proposte_contratto
    rup_nome: str | None = None  # titolo, nome e cognome
    rup_qualifica: str | None = None
    rup_servizio: str | None = None  # «l’U.O. …»
    rup_femminile: bool | None = None
    unita_nome: str | None = None
    unita_direttore: str | None = None
    referente_nome: str | None = None
    dl_pec: str | None = None
    cse_pec: str | None = None
    # voce Procedimento: consegna, ultimazione, importo finale, pagato, collaudatore (common/procedimento)
    procedimento: Mapping[str, Any] = field(default_factory=dict)


def natura(d: Dati) -> str | None:
    """Natura della prestazione; senza, dalla categoria del codice quando ne ammette una sola."""
    n = d.contratto.get("natura") or d.modulo_rup.get("natura")
    if n:
        return n
    ammesse = P.NATURE_DA_CATEGORIA.get((d.contratto.get("categoria") or "").upper(), ())
    return ammesse[0] if len(ammesse) == 1 else None


def _somma(*valori: Any) -> Decimal | None:
    """Somma con il primo valore obbligatorio."""
    if valori[0] is None:
        return None
    return sum((Decimal(str(v)) for v in valori if v is not None), Decimal(0))


def _lista(v: Any) -> str | None:
    return ", ".join(str(x) for x in v if x) or None if isinstance(v, (list, tuple)) else v or None


def valori(d: Dati) -> dict[str, Any]:
    """Nome del campo -> valore (Decimal, date o testo); i dati che mancano non ci sono."""
    c, o, aq, m = d.contratto, d.operatore, d.accordo_quadro, d.modulo_rup
    oggetto = c.get("oggetto_esteso") or c.get("titolo")
    cup = _lista(m.get("cup")) or c.get("cup")
    piva = o.get("partita_iva") or o.get("codice_fiscale")
    importo = c.get("importo")
    base = m.get("importo_base") if m.get("importo_base") is not None else c.get("importo_base")
    oneri = c.get("importo_sicurezza")
    ribassabile = None
    if base is not None and m:  # solo il modulo dice se la base comprende gli oneri
        ribassabile = Decimal(str(base)) - Decimal(str(oneri or 0)) if m.get("oneri_inclusi") else base
    codice = c.get("codice") or ""
    applicativo = re.fullmatch(r"AQ\d{2}CA(\d{2})", codice)
    servizio = d.rup_servizio
    v: dict[str, Any] = {
        "oggetto_contratto": oggetto, "descrizione_lavori": oggetto, "descrizione_intervento": oggetto,
        "oggetto_procedura": oggetto, "titolo_contratto": c.get("titolo"), "codice_contratto": codice or None,
        "cig": c.get("cig"), "cup": cup, "cpv": c.get("cpv"), "cui": c.get("cui"), "ccnl": c.get("ccnl"),
        "numero_ca": str(int(applicativo[1])) if applicativo else None,
        # operatore economico
        "operatore_denominazione": o.get("denominazione"), "operatore_economico": o.get("denominazione"),
        "impresa": o.get("denominazione"), "operatore_indirizzo": o.get("indirizzo"), "operatore_localita": o.get("localita"),
        "operatore_pec": o.get("pec"), "operatore_piva": piva, "operatore_cf_piva": piva, "impresa_cf_piva": piva,
        "esecutrice_denominazione": d.esecutrice.get("denominazione"), "esecutrice_pec": d.esecutrice.get("pec"),
        # importi
        "importo_contratto": importo, "importo_offerta": importo,
        "importo_affidamento": _somma(importo, c.get("importo_opzioni")), "importo_soglia": _somma(importo, c.get("importo_opzioni")),
        "importo_massimo": _somma(importo, c.get("importo_opzioni")), "opzione_importo": c.get("importo_opzioni"),
        "importo_sicurezza": oneri, "oneri_sicurezza": oneri, "costo_manodopera": c.get("importo_manodopera"),
        "manodopera_importo": c.get("importo_manodopera"), "manodopera_percentuale": m.get("manodopera_percentuale"),
        "importo_lavori_ribasso": ribassabile, "importo_lavori": ribassabile, "ribasso": m.get("sconto_percentuale"),
        "aliquota_iva": c.get("iva_percentuale"), "importo_preventivo": m.get("importo_preventivo"),
        # atti e date
        "determina_numero": c.get("determina_numero"), "determina_data": c.get("determina_data"),
        "data_contratto": c.get("data_stipula"), "data_fine_contratto": c.get("data_fine"),
        "durata_giorni": c.get("durata_giorni"), "procedura": P.PROCEDURE.get(c.get("procedura") or "", "").lower() or None,
        # accordo quadro
        "aq_oggetto": aq.get("oggetto_esteso") or aq.get("titolo"), "aq_cig": aq.get("cig"), "aq_importo": aq.get("importo"),
        "aq_determina_numero": aq.get("determina_numero"), "aq_determina_data": aq.get("determina_data"),
        "aq_data_contratto": aq.get("data_stipula"), "aq_data_stipula": aq.get("data_stipula"), "aq_data": aq.get("data_stipula"),
        # persone
        "rup": d.rup_nome, "rup_nome_completo": d.rup_nome,
        "rup_qualifica": f"{d.rup_qualifica} in servizio presso {servizio}" if d.rup_qualifica and servizio else d.rup_qualifica,
        "dl_nome": c.get("dec_nome"), "direttore_lavori": c.get("dec_nome"), "dl_pec": d.dl_pec,
        "cse_nome": c.get("cse_nome"), "coordinatore_esecuzione": c.get("cse_nome"), "cse_pec": d.cse_pec,
        "direttore_uo": d.unita_direttore, "referente_nome": d.referente_nome,
        # modulo del RUP
        "categorie_soa": _lista(m.get("soa_categorie")), "categoria_lavori": _lista(m.get("soa_categorie")),
        "finanziamento": _finanziamento(c, m),
        # certificato di regolare esecuzione e collaudo
        **{k: d.procedimento.get(k) for k in ("data_consegna_lavori", "data_ultimazione", "importo_finale", "importo_pagato", "importo_saldo",
                                              "collaudatore_nome")},
    }  # fmt: skip
    return {k: x for k, x in v.items() if x not in (None, "")}


def _finanziamento(c: Mapping[str, Any], m: Mapping[str, Any]) -> str | None:
    fonti = str(m.get("finanziamento") or c.get("finanziamento") or "")
    nomi = [P.FINANZIAMENTI[x.strip()] for x in fonti.split(",") if x.strip() in P.FINANZIAMENTI]
    dettaglio = m.get("finanziamento_dettaglio") or c.get("finanziamento_dettaglio")
    return ", ".join(nomi) + (f" ({dettaglio})" if nomi and dettaglio else dettaglio or "") or None


def _vero(condizione: Any) -> bool | None:
    """Sì oppure nessuna risposta: la mancanza del dato non è un «no»."""
    return True if condizione else None


def risposte(d: Dati) -> dict[str, Any]:
    """Domanda (a scelta o sì/no) -> risposta che i dati dimostrano. Le domande con importi e testi usano [valori]."""
    c, m, n = d.contratto, d.modulo_rup, natura(d)
    ca = d.famiglia == "contratto_applicativo"
    codice = d.codice_appalti or ""
    dettaglio = str(m.get("finanziamento_dettaglio") or c.get("finanziamento_dettaglio") or "")
    professionale = d.famiglia == "servizio_professionale"
    fonti = [x.strip() for x in str(m.get("finanziamento") or c.get("finanziamento") or "").split(",") if x.strip()]
    sicurezza = m.get("sicurezza") or c.get("sicurezza")
    r: dict[str, Any] = {
        "categoria": _CATEGORIA_NEI_MODELLI.get(n or ""),
        "contratto_applicativo": ca if d.famiglia else None,
        "codice_applicabile": "dlgs_36" if "36/2023" in codice else "dlgs_50" if "50/2016" in codice else None,
        "tipo_contratto": ("applicativo" if ca else "disciplinare" if professionale else "contratto") if d.famiglia else None,
        "riguarda_contratto": _vero(c.get("cig")),
        "cup": _vero(c.get("cup")), "ha_cup": _vero(c.get("cup")), "cup_dovuto": _vero(c.get("cup")),
        "pnrr": _vero(re.search(r"\bP\.?N\.?R\.?R\b", dettaglio, re.I)),
        "professionista": d.operatore.get("tipo") == "professionista" if d.operatore.get("tipo") else None,
        "ha_coordinatore": _vero(c.get("cse_nome")),
        "servizio_intellettuale": n == P.INTELLETTUALI if n else None,
        "fornitura_con_posa": {P.FORNITURA_POSA: True, P.FORNITURA: False}.get(n or ""),
        "fornitura_senza_posa": {P.FORNITURA_POSA: False, P.FORNITURA: True}.get(n or ""),
        "rup_femminile": d.rup_femminile, "tipo_intervento": m.get("tipo_intervento"),
        "sicurezza": _SICUREZZA_NEI_MODELLI.get(sicurezza, sicurezza),
        "finanziamento_fonti": [f"finanziamento_{x}" for x in fonti] or None,
        # certificati finali
        "oggetto_certificato": None if n is None else "lavori" if n == P.LAVORI else "servizi",
        "importo_oltre_milione": Decimal(str(c["importo"])) > 1_000_000 if c.get("importo") is not None else None,
        "ha_atti_aggiuntivi": _vero(d.procedimento.get("atti_aggiuntivi")),
        "ha_sospensioni": _vero(d.procedimento.get("sospensioni")),
        "importo": c.get("importo"),  # nei modelli è l'importo del contratto solo quando è una domanda
    }  # fmt: skip
    return {k: x for k, x in r.items() if x is not None}


def testo_del_tipo(tipo: str, valore: Any) -> str | None:
    """Il valore come lo si scriverebbe nella casella: importi «95.000,00», date ISO nei campi data e 23/12/2026 nei
    testi. None se il valore non è adatto al tipo."""
    if isinstance(valore, bool) or valore in (None, "", []) or tipo == "elenco":
        return None
    giorno = valore.date() if isinstance(valore, datetime) else valore if isinstance(valore, date) else None
    if tipo == "data":
        if giorno is None:
            try:
                giorno = date.fromisoformat(str(valore)[:10])
            except ValueError:
                return None
        return giorno.isoformat()
    if giorno is not None:
        return giorno.strftime("%d/%m/%Y") if tipo in ("testo", "testo_lungo") else None
    if tipo == "importo":
        n = valore if isinstance(valore, Decimal) else importo_da_testo(str(valore))
        return formato_importo(n) if n is not None else None
    if isinstance(valore, (Decimal, float)):
        numero = Decimal(str(valore))
        # nei testi gli importi si leggono con i decimali, le percentuali (sotto 100) senza zeri inutili
        return formato_importo(numero) if tipo in ("testo", "testo_lungo") and numero >= 100 else f"{numero.normalize():f}".replace(".", ",")
    testo = str(valore).strip()
    if tipo == "cup" and "," in testo:  # il campo CUP ne ammette uno: il principale
        testo = testo.split(",")[0].strip()
    return testo or None


def _opzione(domanda: Mapping[str, Any], valore: Any) -> Any:
    """La risposta se la domanda la ammette, altrimenti None."""
    tipo, opzioni = domanda.get("tipo"), domanda.get("opzioni") or {}
    if tipo == "si_no":
        return valore if isinstance(valore, bool) else None
    if tipo == "scelta":
        return valore if isinstance(valore, str) and valore in opzioni else None
    if tipo == "scelta_multipla":
        return [x for x in valore if x in opzioni] or None if isinstance(valore, (list, tuple)) else None
    if isinstance(valore, bool):
        return None
    return testo_del_tipo(tipo or "testo", valore)


def _unita(domanda: Mapping[str, Any], nome: str | None) -> str | None:
    """L'opzione della domanda sull'unità operativa che ha il nome della struttura."""
    from common.contratti.unita import _chiave

    k = _chiave(nome)
    trovate = [o for o, testo in (domanda.get("opzioni") or {}).items() if k and _chiave(str(testo)) == k]
    return trovate[0] if len(trovate) == 1 else None


def compila(definizione: Mapping[str, Any], d: Dati, risposte_atto: Mapping[str, Any], valori_atto: Mapping[str, Any],
            altri_atti: Iterable[tuple[Mapping[str, Any], Mapping[str, Any]]] = ()) -> tuple[dict[str, Any], dict[str, Any]]:  # fmt: skip
    """(risposte, valori) dell'atto con i dati noti aggiunti dove mancano. [altri_atti]: (risposte, valori) degli
    altri atti dello stesso contratto, dal più recente."""
    fuori_risposte, fuori_valori = dict(risposte_atto), dict(valori_atto)
    noti, note = valori(d), risposte(d)
    campi = definizione.get("campi") or {}
    if "subappaltatore" in campi:
        # negli atti sul subappalto gli oneri sono la quota del subappalto, non quelli del contratto
        for k in ("oneri_sicurezza", "importo_sicurezza", "categorie_soa"):
            noti.pop(k, None)
    altri = [{**r, **v} for r, v in altri_atti]

    def da_altri(nome: str) -> Any:
        return next((a[nome] for a in altri if a.get(nome) not in (None, "", [])), None)

    for nome, campo in campi.items():
        if nome in fuori_valori:
            continue
        tipo = campo.get("tipo") or "testo"
        testo = testo_del_tipo(tipo, noti.get(nome))
        if testo is None and nome in DA_ALTRI_ATTI and not isinstance(x := da_altri(nome), (list, dict)):
            testo = testo_del_tipo(tipo, x)
        if testo is not None:
            fuori_valori[nome] = testo
    for domanda in definizione.get("domande") or []:
        nome = domanda["id"]
        if nome in fuori_risposte:
            continue
        a_scelta = domanda.get("tipo") in ("si_no", "scelta", "scelta_multipla")
        x = _unita(domanda, d.unita_nome) if nome == "unita_operativa" else _opzione(domanda, note.get(nome))
        if x is None and not a_scelta and nome != "importo_lavori":  # da domanda è l'importo del progetto, non la base d'asta
            x = _opzione(domanda, noti.get(nome))
        if x is None and nome in (DOMANDE_DA_ALTRI_ATTI if a_scelta else DA_ALTRI_ATTI):
            x = _opzione(domanda, da_altri(nome))
        if x is not None:
            fuori_risposte[nome] = x
    return fuori_risposte, fuori_valori
