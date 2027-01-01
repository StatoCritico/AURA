"""BIM → Consegna as built: dal modello ai dati di gestione (31/12/2026, progettazione/aura_bim_consegna.md).

L'anagrafica di locali, impianti e asset resta nel gestionale tecnico: AURA legge i valori scritti nei modelli as built, dice che cosa manca e
prepara elenchi e pacchetto. Nessun valore si calcola, si completa o si indovina: una cella senza dato resta vuota e si conta.

- [norma]: la configurazione dell'ente. Ogni COLONNA ha un campo, un titolo e le FONTI in ordine: vale la prima che nel modello ha un valore.
  Una fonte è un campo di Esplora (`nome`, `tipo`, `piano`, `pset.<Pset>.<proprietà>`, `quantita.<nome>`…) o una di [SPECIALI].
- [estrai]: locali (IfcSpace) e asset (classi scelte) dei modelli di una consegna.
- [mancanti_documenti]: i documenti attesi per tipo di asset che nessun file copre.
- [foglio_gestionale], [cobie], [scrivi_pacchetto]: le uscite. Le colonne COBie sono quelle dell'allegato A della sezione 4.2 di NBIMS-US V3
  (COBie 2.4; foglio per foglio, lette il 31/12/2026).
- [impianti_nuovi]: gli asset che in Manutenzione → Nuovi impianti aprono adempimenti, riconosciuti dalla sola classe IFC."""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from common.bim import classi as K
from common.bim import codici as C
from common.bim import esplora as X
from common.bim import ids as I
from common.patrimonio import fogli

TIPI = ("locali", "asset")
# fonti che non sono un campo dell'elemento
SPECIALI = {"@codice": "Il codice come dicono i formati (BIM → Verifica progetto → Codici)", "@classe": "La classe IFC in italiano",
            "@locale": "Il locale del modello che contiene l'elemento"}  # fmt: skip
SEMPLICI = {"nome": "Nome", "nome_lungo": "Nome lungo (LongName)", "codice": "Tag", "tipo": "Tipo (nome del tipo IFC)", "tipo_predefinito": "Tipo predefinito",
            "descrizione": "Descrizione", "piano": "Piano", "guid": "GUID", "materiale": "Materiali"}  # fmt: skip
CAMPI: dict[str, dict[str, str]] = {
    "locali": {"codice": "Codice", "nome": "Nome", "piano": "Piano", "superficie": "Superficie (m²)", "altezza": "Altezza (m)", "volume": "Volume (m³)"},
    "asset": {"codice": "Codice", "descrizione": "Descrizione", "categoria": "Categoria", "tipo": "Tipo", "marca": "Marca", "modello": "Modello",
              "matricola": "Matricola", "locale": "Locale", "piano": "Piano", "sistema": "Sistema"},
}  # fmt: skip
NUMERICI = ("superficie", "altezza", "volume")
MAX_COLONNE, MAX_FONTI, MAX_RIGHE, MAX_DOCUMENTI = 60, 10, 50_000, 30
RE_CAMPO = re.compile(r"[a-z][a-z0-9_]{0,39}")

PREDEFINITA: dict[str, Any] = {
    "locali": [
        {"campo": "codice", "titolo": "Codice", "fonti": ["@codice", "nome"], "obbligatorio": True},
        {"campo": "nome", "titolo": "Nome", "fonti": ["nome_lungo"]},
        {"campo": "piano", "titolo": "Piano", "fonti": ["piano"], "obbligatorio": True},
        {"campo": "superficie", "titolo": "Superficie netta (m²)", "fonti": ["quantita.NetFloorArea"], "obbligatorio": True},
        {"campo": "altezza", "titolo": "Altezza (m)", "fonti": ["quantita.Height"]},
        {"campo": "volume", "titolo": "Volume netto (m³)", "fonti": ["quantita.NetVolume"]},
    ],
    "asset": [
        {"campo": "codice", "titolo": "Codice", "fonti": ["@codice", "codice"], "obbligatorio": True},
        {"campo": "descrizione", "titolo": "Descrizione", "fonti": ["nome"]},
        {"campo": "categoria", "titolo": "Categoria", "fonti": ["@classe"]},
        {"campo": "tipo", "titolo": "Tipo", "fonti": ["tipo"]},
        {"campo": "marca", "titolo": "Marca", "fonti": ["pset.Pset_ManufacturerTypeInformation.Manufacturer"], "obbligatorio": True},
        {"campo": "modello", "titolo": "Modello", "fonti": ["pset.Pset_ManufacturerTypeInformation.ModelReference",
                                                               "pset.Pset_ManufacturerTypeInformation.ModelLabel"], "obbligatorio": True},
        {"campo": "matricola", "titolo": "Matricola", "fonti": ["pset.Pset_ManufacturerOccurrence.SerialNumber"], "obbligatorio": True},
        {"campo": "locale", "titolo": "Locale", "fonti": ["@locale"]},
        {"campo": "piano", "titolo": "Piano", "fonti": ["piano"], "obbligatorio": True},
        {"campo": "sistema", "titolo": "Sistema", "fonti": []},
    ],
    # le macchine e i terminali; tubi, canali, cavi e raccordi restano fuori
    "classi_asset": ["IfcEnergyConversionDevice", "IfcFlowMovingDevice", "IfcFlowStorageDevice", "IfcFlowTreatmentDevice", "IfcFlowController", "IfcFlowTerminal",
                     "IfcDistributionControlElement", "IfcTransportElement"],
    "documenti": [
        {"chiave": "manuale", "nome": "Manuale d'uso e manutenzione", "classi": [], "obbligatorio": True},
        {"chiave": "conformita", "nome": "Dichiarazione di conformità", "classi": [], "obbligatorio": True},
        {"chiave": "certificato", "nome": "Certificato o dichiarazione del prodotto", "classi": [], "obbligatorio": False},
    ],
}  # fmt: skip
ALTRO = "altro"
MODI_COPERTURA = ("tutto", "tipi", "asset")


class ConsegnaNonValida(ValueError):
    """Messaggio per l'utente."""


# --------------------------------------------------------------------------- configurazione


def _testo(v: Any, massimo: int) -> str:
    return " ".join(str(v if v is not None else "").split())[:massimo]


def _elenco(v: Any) -> list[Any]:
    return v if isinstance(v, list) else []


def controlla_fonte(fonte: str) -> str:
    if fonte in SPECIALI or fonte in SEMPLICI:
        return fonte
    try:
        return X.controlla_campo(fonte)
    except X.RicercaNonValida as e:
        raise ConsegnaNonValida(f"«{fonte}» non è una proprietà: scrivere pset.<insieme>.<proprietà> o quantita.<nome>") from e


def _classi(v: Any, dove: str) -> list[str]:
    fuori = []
    for x in _elenco(v)[:300]:
        if (ifc := K.nome_ifc(_testo(x, 100))) is None:
            raise ConsegnaNonValida(f"{dove}: «{_testo(x, 100)}» non è una classe IFC")
        fuori.append(ifc)
    return list(dict.fromkeys(fuori))


def norma(dati: Any) -> dict[str, Any]:
    """La configurazione controllata; quello che manca viene da [PREDEFINITA]."""
    if not isinstance(dati, dict):
        raise ConsegnaNonValida("La configurazione della consegna non è leggibile")
    r: dict[str, Any] = {}
    for tipo in TIPI:
        colonne, campi, titoli = [], set(), set()
        for c in _elenco(dati.get(tipo) if tipo in dati else PREDEFINITA[tipo]):
            if not isinstance(c, dict) or not (titolo := _testo(c.get("titolo"), 100)):
                raise ConsegnaNonValida(f"{tipo.capitalize()}: ogni colonna ha bisogno di un titolo")
            campo = _testo(c.get("campo"), 40)
            if not RE_CAMPO.fullmatch(campo):
                raise ConsegnaNonValida(f"Colonna «{titolo}»: il campo si scrive in minuscolo, senza spazi")
            if campo in campi or titolo.casefold() in titoli:
                raise ConsegnaNonValida(f"{tipo.capitalize()}: la colonna «{titolo}» c'è due volte")
            campi.add(campo)
            titoli.add(titolo.casefold())
            fonti = list(dict.fromkeys(controlla_fonte(f) for x in _elenco(c.get("fonti")) if (f := _testo(x, 300))))
            if len(fonti) > MAX_FONTI:
                raise ConsegnaNonValida(f"Colonna «{titolo}»: al massimo {MAX_FONTI} proprietà")
            if tipo == "locali" and "@locale" in fonti:
                raise ConsegnaNonValida(f"Colonna «{titolo}»: un locale non sta dentro un altro locale")
            colonne.append({"campo": campo, "titolo": titolo, "fonti": fonti, "obbligatorio": bool(c.get("obbligatorio")), "esporta": c.get("esporta", True) is not False})
        if not colonne or len(colonne) > MAX_COLONNE:
            raise ConsegnaNonValida(f"{tipo.capitalize()}: servono da 1 a {MAX_COLONNE} colonne")
        if "codice" not in campi:
            raise ConsegnaNonValida(f"{tipo.capitalize()}: la colonna «codice» serve a riconoscere le righe e non si toglie")
        if not any(c["esporta"] for c in colonne):
            raise ConsegnaNonValida(f"{tipo.capitalize()}: nessuna colonna va nel foglio")
        r[tipo] = colonne
    r["classi_asset"] = _classi(dati.get("classi_asset") if "classi_asset" in dati else PREDEFINITA["classi_asset"], "Classi degli asset")
    if not r["classi_asset"]:
        raise ConsegnaNonValida("Indicare almeno una classe degli asset")
    documenti, chiavi = [], {ALTRO}
    for d in _elenco(dati.get("documenti") if "documenti" in dati else PREDEFINITA["documenti"]):
        nome = _testo(d.get("nome") if isinstance(d, dict) else None, 150)
        chiave = _testo(d.get("chiave") if isinstance(d, dict) else None, 40)
        if not nome or not RE_CAMPO.fullmatch(chiave):
            raise ConsegnaNonValida("Ogni documento atteso ha bisogno di un nome e di una sigla in minuscolo, senza spazi")
        if chiave in chiavi:
            raise ConsegnaNonValida(f"Documenti attesi: la sigla «{chiave}» c'è due volte o è riservata")
        chiavi.add(chiave)
        documenti.append({"chiave": chiave, "nome": nome, "classi": _classi(d.get("classi"), f"Documento «{nome}»"), "obbligatorio": bool(d.get("obbligatorio"))})
    if len(documenti) > MAX_DOCUMENTI:
        raise ConsegnaNonValida(f"Al massimo {MAX_DOCUMENTI} documenti attesi")
    return r | {"documenti": documenti}


# --------------------------------------------------------------------------- estrazione


def _versione(testata: dict[str, Any]) -> str:
    return "IFC4X3" if str(testata.get("schema") or "").upper().startswith("IFC4X") else "IFC4"


def numero(v: Any) -> float | None:
    n = X._numero(v)
    return None if n is None or n != n or n in (float("inf"), float("-inf")) else round(n, 3)


def _numero_ifc(e: dict[str, Any], *campi: str) -> float | None:
    return next((n for c in campi for v in X.valori(e, c, {}) if (n := numero(v)) is not None), None)


class _Lettore:
    """I valori di una lista (locali o asset) con le fonti della configurazione, contando da dove vengono."""

    def __init__(self, tipo: str, config: dict[str, Any], codici: dict[str, Any]):
        self.tipo, self.colonne = tipo, config[tipo]
        self.regole = C._Regole(codici, tipo)
        self.presenti: Counter[str] = Counter()
        self.non_numerici: Counter[str] = Counter()
        self.fonti: dict[str, Counter[str]] = {c["campo"]: Counter() for c in self.colonne}

    def _codice(self, e: dict[str, Any], versione: str, piani: dict) -> tuple[bool, str]:
        """(c'è una regola dell'ente per questa classe, il codice)."""
        _, regola = self.regole.di(e.get("classe"), versione)
        if regola is None:
            return False, ""
        v = C._valore(e, regola["campo"], piani)[: C.MAX_CODICE]
        return True, v.split(" ")[0] if regola["parte"] == "prima_parola" else v

    def leggi(self, e: dict[str, Any], versione: str, piani: dict) -> tuple[dict[str, Any], dict[str, str]]:
        """(valori, da quale fonte per le colonne che guardano anche il locale)."""
        r: dict[str, Any] = {}
        da: dict[str, str] = {}
        for c in self.colonne:
            campo = c["campo"]
            for f in c["fonti"]:
                if f == "@codice":
                    regolato, v = self._codice(e, versione, piani)
                    if regolato and not v:
                        break  # l'ente ha detto dove sta il codice: se lì non c'è, un altro testo non lo sostituisce
                elif f == "@classe":
                    ifc = K.nome_ifc(str(e.get("classe") or "")) or e.get("classe")
                    v = K.nomi_italiani().get(ifc) or ifc
                elif f == "@locale":
                    continue  # si sa solo alla fine del modello: [collega]
                else:
                    v = X._cella(X.valori(e, f, piani))
                if isinstance(v, str):
                    v = " ".join(v.split())
                if v in (None, ""):
                    continue
                if campo in NUMERICI:
                    if (n := numero(v)) is None:
                        self.non_numerici[campo] += 1
                        continue
                    v = n
                elif isinstance(v, bool):
                    v = "sì" if v else "no"
                self.metti(r, campo, f, v)
                if "@locale" in c["fonti"]:
                    da[campo] = f
                break
        return r, da

    def metti(self, valori: dict[str, Any], campo: str, fonte: str, v: Any) -> None:
        valori[campo] = v
        self.presenti[campo] += 1
        self.fonti[campo][fonte] += 1

    def collega(self, righe: list[dict[str, Any]]) -> None:
        """«@locale»: il locale si conosce alla fine del modello. Vale al suo posto nell'ordine delle fonti: toglie il valore di una scritta dopo."""
        for c in self.colonne:
            if "@locale" not in c["fonti"]:
                continue
            campo, dopo = c["campo"], set(c["fonti"][c["fonti"].index("@locale") + 1 :])
            for r in righe:
                if not r.get("in_locale"):
                    continue
                if campo in r["valori"]:
                    if (usata := r["da"].get(campo)) not in dopo:
                        continue
                    self.presenti[campo] -= 1
                    self.fonti[campo][usata] -= 1
                self.metti(r["valori"], campo, "@locale", r["in_locale"])

    def riepilogo(self, righe: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(righe)
        doppi = {k: q for k, q in Counter(C.normale(r["valori"].get("codice")) for r in righe if r["valori"].get("codice")).items() if q > 1}
        return {"totale": n, "codici_doppi": sorted(doppi)[:200], "numero_doppi": len(doppi), "colonne": [
            {"campo": c["campo"], "titolo": c["titolo"], "obbligatorio": c["obbligatorio"], "presenti": self.presenti[c["campo"]],
             "mancanti": n - self.presenti[c["campo"]], "fonti": {f: q for f, q in self.fonti[c["campo"]].most_common() if q},
             **({"non_numerici": q} if (q := self.non_numerici[c["campo"]]) else {})} for c in self.colonne]}  # fmt: skip


def _contenuti(nodo: Any, spazi: set[Any]) -> Iterator[tuple[Any, Any]]:
    """(id dell'elemento, id del locale che lo contiene) dall'albero spaziale dell'indice."""
    coda: list[tuple[Any, Any]] = [(n, None) for n in (nodo if isinstance(nodo, list) else [nodo])]
    while coda:
        n, dentro = coda.pop()
        if not isinstance(n, dict):
            continue
        qui = n.get("id") if n.get("id") in spazi else dentro
        if dentro is not None and qui == dentro:
            yield n.get("id"), dentro
        if qui is not None:
            yield from ((x, qui) for x in n.get("elementi") or [])
        coda += [(f, qui) for f in n.get("figli") or []]


def chiave_tipo(riga: dict[str, Any]) -> str:
    """Gli asset uguali: classe, tipo, marca e modello. Un manuale di solito li copre tutti."""
    v = riga["valori"]
    return "|".join(_testo(x, 200) for x in (riga["classe"], v.get("tipo"), v.get("marca"), v.get("modello")))


def nome_tipo(riga: dict[str, Any]) -> str:
    v = riga["valori"]
    classe = K.nomi_italiani().get(riga["classe"]) or riga["classe"]
    prodotto = " ".join(str(x) for x in (v.get("marca"), v.get("modello")) if x)
    return " – ".join(x for x in (classe, str(v.get("tipo") or ""), prodotto) if x)


def estrai(config: dict[str, Any], codici: dict[str, Any], modelli: Iterable[C.Modello]) -> dict[str, Any]:
    """{locali, asset, piani, progetti, riepilogo}. Una riga è {guid, id, versione, classe, valori, cobie}. Lo stesso GUID in due modelli vale una
    volta sola, con i dati del primo."""
    lettori = {t: _Lettore(t, config, codici) for t in TIPI}
    classi_asset, memoria = set(config["classi_asset"]), {}
    righe: dict[str, list[dict[str, Any]]] = {t: [] for t in TIPI}
    visti: dict[str, dict[str, Any]] = {}
    ripetuti = senza_guid = 0
    piani_visti: dict[str, dict[str, Any]] = {}
    progetti = []

    def tipo_di(classe: Any, versione: str) -> tuple[str, str | None]:
        if (chiave := (classe, versione)) not in memoria:
            nome = K.nome_ifc(str(classe or "")) or str(classe or "")
            antenate = set(K.antenate(nome, versione) or [nome])
            memoria[chiave] = nome, "locali" if "IfcSpace" in antenate else "asset" if antenate & classi_asset else None
        return memoria[chiave]

    for m in modelli:
        testata: dict[str, Any] = {}
        piani: dict[Any, str] = {}
        qui: dict[Any, dict[str, Any]] = {}  # id nel modello → riga
        for testata, e in m.elementi:
            piani = piani or X._piani(testata)
            versione = _versione(testata)
            classe, tipo = tipo_di(e.get("classe"), versione)
            if tipo is None:
                continue
            guid = e.get("guid")
            if guid and guid in visti:
                ripetuti += 1
                if tipo == "locali":  # gli impianti di questo modello stanno in un locale già letto da un altro: il legame serve lo stesso
                    qui[e.get("id")] = visti[guid]
                continue
            senza_guid += not guid
            if len(righe[tipo]) >= MAX_RIGHE:
                raise ConsegnaNonValida(f"Più di {MAX_RIGHE} {'locali' if tipo == 'locali' else 'asset'}: restringere le classi degli asset o dividere la consegna")
            valori, da = lettori[tipo].leggi(e, versione, piani)
            if tipo == "locali":
                cobie = {"lordo": _numero_ifc(e, "quantita.GrossFloorArea"), "netto": _numero_ifc(e, "quantita.NetFloorArea"),
                         "utile": _numero_ifc(e, "quantita.FinishCeilingHeight")}  # fmt: skip
            else:
                cobie = {"tag": e.get("codice"), "barre": X._cella(X.valori(e, "pset.Pset_ManufacturerOccurrence.BarCode", piani)),
                         "riferimento": X._cella(X.valori(e, "pset.Pset_ManufacturerTypeInformation.ModelReference", piani))}  # fmt: skip
            riga = {"guid": guid, "id": e.get("id"), "versione": m.versione, "classe": classe, "predefinito": e.get("tipo_predefinito"),
                    "piano": next(iter(X.valori(e, "piano", piani)), None), "valori": valori, "cobie": {k: v for k, v in cobie.items() if v not in (None, "")},
                    "da": da}  # fmt: skip
            righe[tipo].append(riga)
            if guid:
                visti[guid] = riga
            qui[e.get("id")] = riga
        # la testata si completa durante lo scorrimento: l'albero c'è solo adesso
        spazi = {i for i, r in qui.items() if r["classe"] == "IfcSpace"}
        dove = dict(_contenuti(testata.get("spaziale"), spazi))
        for i, r in qui.items():
            if i not in spazi and i in dove:
                s = qui[dove[i]]["valori"]
                if nome := s.get("codice") or s.get("nome"):
                    r["in_locale"] = nome
        for p in testata.get("piani") or []:
            if p.get("nome"):
                piani_visti.setdefault(p["nome"], {k: p.get(k) for k in ("nome", "guid", "quota")})
        progetti.append({"versione": m.versione, **{k: (testata.get("progetto") or {}).get(k) for k in ("guid", "nome", "descrizione")}})
    lettori["asset"].collega(righe["asset"])
    for t in TIPI:
        for r in righe[t]:
            r.pop("da"), r.pop("in_locale", None)
        righe[t].sort(key=lambda r: (not r["valori"].get("codice"), str(r["valori"].get("codice") or ""), str(r["valori"].get("descrizione") or r["valori"].get("nome") or ""),
                                     str(r["guid"])))  # fmt: skip
    return {**righe, "piani": list(piani_visti.values()), "progetti": progetti,
            "riepilogo": {**{t: lettori[t].riepilogo(righe[t]) for t in TIPI}, "ripetuti": ripetuti, "senza_guid": senza_guid}}  # fmt: skip


# --------------------------------------------------------------------------- documenti


def _serve(d: dict[str, Any], classe: str) -> bool:
    return not d["classi"] or bool(set(d["classi"]) & set(K.antenate(classe, "IFC4X3") or K.antenate(classe, "IFC4") or [classe]))


def norma_copertura(v: Any, estratto: dict[str, Any] | None) -> dict[str, Any]:
    """{modo, valori}: tutta la consegna, alcuni tipi di asset ([chiave_tipo]) o singoli asset (GUID)."""
    modo = v.get("modo") if isinstance(v, dict) else None
    if modo not in MODI_COPERTURA:
        raise ConsegnaNonValida("Il documento vale per tutta la consegna, per alcuni tipi o per singoli asset")
    if modo == "tutto":
        return {"modo": modo, "valori": []}
    asset = (estratto or {}).get("asset") or []
    ammessi = {chiave_tipo(r) for r in asset} if modo == "tipi" else {r["guid"] for r in asset if r["guid"]}
    valori = [x for x in dict.fromkeys(map(str, _elenco(v.get("valori"))[:5000]))]
    if not valori:
        raise ConsegnaNonValida("Scegliere a quali asset si riferisce il documento")
    if any(x not in ammessi for x in valori):
        raise ConsegnaNonValida("Un asset scelto non è più nella consegna: rifare la scelta")
    return {"modo": modo, "valori": valori}


def _coperti(documenti: Iterable[Any]) -> dict[str, list[dict[str, set[str] | bool]]]:
    per: dict[str, list] = {}
    for d in documenti:
        c = d.copre or {}
        per.setdefault(d.tipo, []).append((c.get("modo"), set(c.get("valori") or [])))
    return per


def tipi_asset(config: dict[str, Any], estratto: dict[str, Any], documenti: Iterable[Any]) -> list[dict[str, Any]]:
    """Gli asset raggruppati per tipo, con quanti ne copre ogni documento atteso: {chiave, nome, classe, asset, attesi: [{chiave, coperti}]}."""
    coperti = _coperti(documenti)
    gruppi: dict[str, list[dict[str, Any]]] = {}
    for r in estratto.get("asset") or []:
        gruppi.setdefault(chiave_tipo(r), []).append(r)
    fuori = []
    for chiave, righe in sorted(gruppi.items(), key=lambda x: nome_tipo(x[1][0]).casefold()):
        attesi = []
        for d in config["documenti"]:
            if _serve(d, righe[0]["classe"]):
                quanti = sum(any(modo == "tutto" or (modo == "tipi" and chiave in valori) or (modo == "asset" and r["guid"] in valori)
                                 for modo, valori in coperti.get(d["chiave"], [])) for r in righe)  # fmt: skip
                attesi.append({"chiave": d["chiave"], "nome": d["nome"], "obbligatorio": d["obbligatorio"], "coperti": quanti})
        fuori.append({"chiave": chiave, "nome": nome_tipo(righe[0]), "classe": righe[0]["classe"], "asset": len(righe), "attesi": attesi})
    return fuori


def mancanti_documenti(tipi: list[dict[str, Any]], solo_obbligatori: bool = True) -> list[dict[str, Any]]:
    return [{"documento": a["nome"], "tipo": t["nome"], "chiave_tipo": t["chiave"], "mancanti": t["asset"] - a["coperti"], "asset": t["asset"], "obbligatorio": a["obbligatorio"]}
            for t in tipi for a in t["attesi"] if a["coperti"] < t["asset"] and (a["obbligatorio"] or not solo_obbligatori)]  # fmt: skip


# --------------------------------------------------------------------------- controllo preliminare

OK, PROBLEMI, NON_ESEGUITO = "ok", "problemi", "non_eseguito"
PUNTI = {"codici": "Codici di locali e asset", "ontologia": "Proprietà obbligatorie dell'ontologia", "ids": "Requisiti IDS",
         "segnalazioni": "Segnalazioni aperte", "approvazione": "Versioni approvate", "dati": "Dati per il gestionale", "documenti": "Documenti attesi"}  # fmt: skip
MAX_DETTAGLI = 200


def punto(chiave: str, esito: str, sintesi: str, dettagli: Iterable[str] = ()) -> dict[str, Any]:
    tutti = list(dettagli)
    return {"chiave": chiave, "nome": PUNTI[chiave], "esito": esito, "sintesi": sintesi, "dettagli": tutti[:MAX_DETTAGLI], "numero_dettagli": len(tutti)}


def _n(n: int, uno: str, molti: str) -> str:
    return f"{n} {uno if n == 1 else molti}"


def punto_codici(riepilogo: dict[str, Any], esiti: list[dict[str, Any]], sede: str | None) -> dict[str, Any]:
    n = riepilogo["da_correggere"]
    nota = "" if sede else "; la sede scritta nei codici non è stata confrontata"
    if not riepilogo["elementi"]:
        return punto("codici", NON_ESEGUITO, "Nei modelli non c'è nessun elemento delle classi che hanno un codice")
    if n:
        per = ", ".join(f"{k}: {v}" for k, v in riepilogo["per_tipo"].items())
        return punto("codici", PROBLEMI, f"{_n(n, 'elemento', 'elementi')} da correggere su {riepilogo['elementi']} ({per}){nota}", (e["motivo"] for e in esiti))
    return punto("codici", OK, f"{_n(riepilogo['elementi'], 'elemento controllato', 'elementi controllati')}, nessun codice da correggere{nota}")


def punto_ontologia(risultati: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """[risultati]: (titolo del modello, esito di ontologia.controlla)."""
    mancanze = sum(r["riepilogo"]["mancanze"] for _, r in risultati)
    coperti = sum(r["riepilogo"]["coperti"] for _, r in risultati)
    fuori = sum(r["riepilogo"]["non_coperti"] for _, r in risultati)
    altri = f"; {_n(fuori, 'elemento', 'elementi')} di classi che l'ontologia non descrive" if fuori else ""
    if not coperti:
        return punto("ontologia", NON_ESEGUITO, "Nessun elemento dei modelli è di una classe descritta nell'ontologia")
    if mancanze:
        dettagli = (f"{t}: {c['nome']}, {x.get('pset') or ''}{'.' if x.get('pset') else ''}{x.get('proprieta') or 'classe IFC'} – "
                    f"{'manca' if x['problema'] == 'manca' else 'valore non ammesso' if x['problema'] == 'fuori_valori' else 'classe diversa'} in {x['elementi']}"
                    for t, r in risultati for c in r["classi"] for x in c["problemi"])  # fmt: skip
        return punto("ontologia", PROBLEMI, f"{_n(mancanze, 'proprietà', 'proprietà')} da correggere su {_n(coperti, 'elemento', 'elementi')}{altri}", dettagli)
    return punto("ontologia", OK, f"{_n(coperti, 'elemento', 'elementi')} con tutte le proprietà obbligatorie{altri}")


def punto_ids(per_versione: list[tuple[str, dict[str, Any] | None, str | None]]) -> dict[str, Any]:
    """[per_versione]: (titolo, riepilogo dell'ultima verifica IDS finita o None, quando)."""
    senza = [t for t, r, _ in per_versione if r is None]
    fatte = [(t, r, q) for t, r, q in per_versione if r is not None]
    if not fatte:
        return punto("ids", NON_ESEGUITO, "Nessuna verifica IDS di queste versioni: si avvia in BIM → Verifica progetto → IDS")
    falliti = [(t, r, q) for t, r, q in fatte if r.get("non_superate")]
    ferme = sum(len(I.saltate(r)) for _, r, _ in fatte)
    dettagli = [f"{t} (verifica del {q}): {s['nome']} – non superata" for t, r, q in falliti for s in r.get("specifiche") or [] if s.get("esito") == "non_superata"]
    dettagli += [f"{t}: {s} – non eseguita" for t, r, _ in fatte for s in I.saltate(r)]
    dettagli += [f"{t}: verifica IDS non eseguita" for t in senza]
    if falliti:
        return punto("ids", PROBLEMI, f"{_n(sum(r['non_superate'] for _, r, _ in falliti), 'specifica non superata', 'specifiche non superate')}"
                     + (f"; {len(senza)} modelli senza verifica" if senza else ""), dettagli)  # fmt: skip
    if senza or ferme:
        return punto("ids", NON_ESEGUITO, "Verifica incompleta: " + " e ".join(x for x in (
            f"{_n(len(senza), 'modello', 'modelli')} senza verifica" if senza else "", f"{_n(ferme, 'specifica non eseguita', 'specifiche non eseguite')}" if ferme else "") if x), dettagli)  # fmt: skip
    return punto("ids", OK, f"{_n(sum(r.get('superate') or 0 for _, r, _ in fatte), 'specifica superata', 'specifiche superate')}")


def punto_dati(riepilogo: dict[str, Any]) -> dict[str, Any]:
    dettagli = []
    for t in TIPI:
        r = riepilogo[t]
        dettagli += [f"{t.capitalize()}, «{c['titolo']}»: manca in {c['mancanti']} su {r['totale']}" for c in r["colonne"] if c["obbligatorio"] and c["mancanti"]]
        dettagli += [f"{t.capitalize()}, «{c['titolo']}»: {c['non_numerici']} valori non sono numeri" for c in r["colonne"] if c.get("non_numerici")]
        if r["numero_doppi"]:
            dettagli.append(f"{t.capitalize()}: {_n(r['numero_doppi'], 'codice ripetuto', 'codici ripetuti')} ({', '.join(r['codici_doppi'][:5])}{'…' if r['numero_doppi'] > 5 else ''})")
    vuoti = [t for t in TIPI if not riepilogo[t]["totale"]]
    if len(vuoti) == 2:
        return punto("dati", PROBLEMI, "Nei modelli non ci sono né locali (IfcSpace) né asset delle classi scelte")
    trovati = f"{_n(riepilogo['locali']['totale'], 'locale', 'locali')} e {riepilogo['asset']['totale']} asset"
    dettagli += [f"Nei modelli non ci sono {'locali (IfcSpace)' if t == 'locali' else 'asset delle classi scelte'}" for t in vuoti]
    return punto("dati", PROBLEMI if dettagli else OK, f"{trovati}: " + ("ci sono dati da completare" if dettagli else "tutti i dati obbligatori ci sono"), dettagli)


def punto_documenti(tipi: list[dict[str, Any]]) -> dict[str, Any]:
    if not any(a["obbligatorio"] for t in tipi for a in t["attesi"]):
        return punto("documenti", NON_ESEGUITO, "Nessun documento obbligatorio è previsto per questi asset")
    mancano = mancanti_documenti(tipi)
    if mancano:
        return punto("documenti", PROBLEMI, f"Documenti da collegare per {_n(len({m['chiave_tipo'] for m in mancano}), 'tipo', 'tipi')} di asset",
                     (f"{m['documento']}: {m['tipo']} ({m['mancanti']} su {m['asset']})" for m in mancano))  # fmt: skip
    return punto("documenti", OK, "Ogni tipo di asset ha i documenti obbligatori")


# --------------------------------------------------------------------------- confronto con il gestionale

ESITI = {"solo_modello": "nuovo", "uguali": "già presente", "diversi": "diverso", "solo_gestionale": "solo nel gestionale"}


def stati_gestionale(confronto: dict[str, Any]) -> dict[str, str]:
    """Codice normalizzato → nuovo, già presente, diverso: dal confronto di common/bim/codici.py."""
    return {C.normale(r["codice"]): ESITI[r["esito"]] for r in confronto["righe"] if r["esito"] != "solo_gestionale"}


# --------------------------------------------------------------------------- fogli


def tabella(config: dict[str, Any], tipo: str, righe: Iterable[dict[str, Any]]) -> tuple[list[str], list[list[Any]]]:
    """Titoli e righe delle colonne che vanno nel foglio; ciò che manca è None."""
    colonne = [c for c in config[tipo] if c["esporta"]]
    return [c["titolo"] for c in colonne], [[r["valori"].get(c["campo"]) for c in colonne] for r in righe]


def libro(pagine: list[tuple[str, list[str], Iterable[list[Any]]]]) -> bytes:
    """Un .xlsx con più fogli; i testi che sembrano formule restano testi (common/patrimonio/fogli.py)."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font

    wb = Workbook(write_only=True)
    for nome, titoli, righe in pagine:
        ws = wb.create_sheet(fogli._nome_foglio(nome))
        ws.freeze_panes = "A2"
        for i, t in enumerate(titoli, 1):
            ws.column_dimensions[fogli_lettera(i)].width = max(12, min(45, len(str(t)) + 4))

        def cella(v: Any, grassetto: bool = False, ws=ws):
            c = WriteOnlyCell(ws, value=fogli._per_excel(v))
            fogli.cella_testo(c)
            if grassetto:
                c.font = Font(bold=True)
            return c

        ws.append([cella(t, True) for t in titoli])
        for r in righe:
            ws.append([cella(v) for v in r])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def fogli_lettera(i: int) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(i)


def foglio_gestionale(config: dict[str, Any], estratto: dict[str, Any], tiene: Callable[[str, dict[str, Any]], bool] = lambda _t, _r: True) -> bytes:
    """Due fogli, locali e asset, con le colonne dell'ente. [tiene]: quali righe (es. solo i nuovi)."""
    return libro([(nome, *tabella(config, t, [r for r in estratto[t] if tiene(t, r)])) for t, nome in (("locali", "Locali"), ("asset", "Asset"))])


# ---- COBie 2.4: colonne nell'ordine dell'allegato A

_EST = ["ExternalSystem", "ExternalObject", "ExternalIdentifier"]
COBIE: dict[str, list[str]] = {
    "Facility": ["Name", "CreatedBy", "CreatedOn", "Category", "ProjectName", "SiteName", "LinearUnits", "AreaUnits", "VolumeUnits", "CurrencyUnit", "AreaMeasurement",
                 "ExternalSystem", "ExternalProjectObject", "ExternalProjectIdentifier", "ExternalSiteObject", "ExternalSiteIdentifier", "ExternalFacilityObject",
                 "ExternalFacilityIdentifier", "Description", "ProjectDescription", "SiteDescription", "Phase"],
    "Floor": ["Name", "CreatedBy", "CreatedOn", "Category", *_EST, "Description", "Elevation", "Height"],
    "Space": ["Name", "CreatedBy", "CreatedOn", "Category", "FloorName", "Description", *_EST, "RoomTag", "UsableHeight", "GrossArea", "NetArea"],
    "Type": ["Name", "CreatedBy", "CreatedOn", "Category", "Description", "AssetType", "Manufacturer", "ModelNumber", "WarrantyGuarantorParts", "WarrantyDurationParts",
             "WarrantyGuarantorLabor", "WarrantyDurationLabor", "WarrantyDurationUnit", *_EST, "ReplacementCost", "ExpectedLife", "DurationUnit", "WarrantyDescription",
             "NominalLength", "NominalWidth", "NominalHeight", "ModelReference", "Shape", "Size", "Color", "Finish", "Grade", "Material", "Constituents", "Features",
             "AccessibilityPerformance", "CodePerformance", "SustainabilityPerformance"],
    "Component": ["Name", "CreatedBy", "CreatedOn", "TypeName", "Space", "Description", *_EST, "SerialNumber", "InstallationDate", "WarrantyStartDate", "TagNumber", "BarCode",
                  "AssetIdentifier"],
    "System": ["Name", "CreatedBy", "CreatedOn", "Category", "ComponentNames", *_EST, "Description"],
    "Document": ["Name", "CreatedBy", "CreatedOn", "Category", "ApprovalBy", "Stage", "SheetName", "RowName", "Directory", "File", *_EST, "Description", "Reference"],
}  # fmt: skip
COBIE_NOTE = {
    "System": "I sistemi dell'IFC non sono fra i dati che AURA legge dal modello: il foglio si riempie solo se nella configurazione la colonna «sistema» ha una proprietà.",
    "Type": "Garanzie, dimensioni nominali e costi non sono fra i dati della consegna.",
}

_FUORI_CONSEGNA = ("Warranty", "Nominal", "ReplacementCost", "ExpectedLife", "DurationUnit")


def _unici(nomi: Iterable[tuple[Any, str]], file: bool = False) -> dict[Any, str]:
    """Nomi unici (in un foglio COBie Name è la chiave): un doppione prende il numero, in un file prima dell'estensione."""
    usati: set[str] = set()
    fuori = {}
    for chiave, nome in nomi:
        n, i = nome, 2
        while n.casefold() in usati:
            fine = Path(nome).suffix if file else ""
            n, i = f"{nome[: len(nome) - len(fine)]} ({i}){fine}", i + 1
        usati.add(n.casefold())
        fuori[chiave] = n
    return fuori


def cobie(estratto: dict[str, Any], documenti: list[dict[str, Any]], chi: str, quando: datetime, sede: dict[str, Any], contratto: str) -> bytes:
    """[documenti]: {nome (del file nel pacchetto), tipo_nome, copre, cartella}. In testa il foglio «Leggimi» dice quali colonne sono vuote e perché."""
    comune = {"CreatedBy": chi, "CreatedOn": quando.isoformat(timespec="seconds")}
    ifc = lambda classe, guid: {"ExternalSystem": "IFC", "ExternalObject": classe, "ExternalIdentifier": guid}  # noqa: E731
    asset, locali = estratto["asset"], estratto["locali"]
    chiave = lambda r: (r["versione"], r["guid"] or r["id"])  # noqa: E731
    nomi_locali = _unici((chiave(r), str(r["valori"].get("codice") or r["valori"].get("nome") or f"Locale {r['guid'] or r['id']}")) for r in locali)
    nomi_asset = _unici((chiave(r), str(r["valori"].get("codice") or f"{r['valori'].get('descrizione') or r['classe']} [{r['guid'] or r['id']}]")) for r in asset)
    tipi: dict[str, dict[str, Any]] = {}
    for r in asset:
        tipi.setdefault(chiave_tipo(r), r)
    nomi_tipi = _unici((k, nome_tipo(r)) for k, r in tipi.items())
    per_codice = {str(r["valori"].get("codice") or r["valori"].get("nome") or ""): nomi_locali[chiave(r)] for r in reversed(locali)}
    progetti = [p for p in estratto.get("progetti") or [] if p.get("guid")]
    uno = progetti[0] if len({p["guid"] for p in progetti}) == 1 else {}
    righe: dict[str, list[dict[str, Any]]] = {
        "Facility": [{**comune, "Name": sede.get("nome") or sede.get("codice"), "ProjectName": contratto, "LinearUnits": "meters", "AreaUnits": "square meters",
                      "VolumeUnits": "cubic meters", "CurrencyUnit": "Euros", "ExternalSystem": "IFC" if uno else None, "ExternalProjectObject": "IfcProject" if uno else None,
                      "ExternalProjectIdentifier": uno.get("guid"), "Description": sede.get("codice"), "ProjectDescription": uno.get("descrizione"),
                      "SiteDescription": sede.get("indirizzo"), "Phase": "As Built"}],
        "Floor": [{**comune, "Name": p["nome"], **ifc("IfcBuildingStorey", p.get("guid")), "Elevation": p.get("quota")} for p in estratto.get("piani") or []],
        "Space": [{**comune, "Name": nomi_locali[chiave(r)], "FloorName": r["piano"], "Description": r["valori"].get("nome"), **ifc("IfcSpace", r["guid"]),
                   "UsableHeight": r["cobie"].get("utile"), "GrossArea": r["cobie"].get("lordo"), "NetArea": r["cobie"].get("netto")} for r in locali],
        "Type": [{**comune, "Name": nomi_tipi[k], "Description": r["valori"].get("tipo") or K.nomi_italiani().get(r["classe"]), "Manufacturer": r["valori"].get("marca"),
                  "ModelNumber": r["valori"].get("modello"), "ModelReference": r["cobie"].get("riferimento"), "ExternalSystem": "IFC", "ExternalObject": r["classe"]}
                 for k, r in tipi.items()],
        "Component": [{**comune, "Name": nomi_asset[chiave(r)], "TypeName": nomi_tipi[chiave_tipo(r)],
                       "Space": per_codice.get(str(r["valori"].get("locale") or ""), r["valori"].get("locale")), "Description": r["valori"].get("descrizione"),
                       **ifc(r["classe"], r["guid"]), "SerialNumber": r["valori"].get("matricola"), "TagNumber": r["cobie"].get("tag"), "BarCode": r["cobie"].get("barre"),
                       "AssetIdentifier": r["valori"].get("codice")} for r in asset],
        "System": [], "Document": [],
    }  # fmt: skip
    sistemi: dict[str, list[str]] = {}
    for r in asset:
        if s := r["valori"].get("sistema"):
            sistemi.setdefault(str(s), []).append(nomi_asset[chiave(r)])
    righe["System"] = [{**comune, "Name": s, "ComponentNames": ", ".join(n)} for s, n in sorted(sistemi.items())]
    per_guid = {r["guid"]: nomi_asset[chiave(r)] for r in asset if r["guid"]}
    for d in documenti:
        modo, valori = d["copre"].get("modo"), d["copre"].get("valori") or []
        dove = ([("Facility", righe["Facility"][0]["Name"])] if modo == "tutto" else [("Type", nomi_tipi[v]) for v in valori if v in nomi_tipi] if modo == "tipi"
                else [("Component", per_guid[v]) for v in valori if v in per_guid])  # fmt: skip
        righe["Document"] += [{**comune, "Name": d["nome"], "Category": d["tipo_nome"], "Stage": "As Built", "SheetName": f, "RowName": r, "Directory": d["cartella"],
                               "File": d["nome"]} for f, r in dove]  # fmt: skip
    leggimi: list[list[Any]] = []
    for f, colonne in COBIE.items():
        n = len(righe[f])
        if not n:
            leggimi.append([f, "(tutte)", 0, 0, COBIE_NOTE.get(f, "Nessuna riga: nella consegna non ce ne sono")])
            continue
        for c in colonne:
            pieni = sum(r.get(c) not in (None, "") for r in righe[f])
            if pieni < n:
                leggimi.append([f, c, pieni, n, (COBIE_NOTE["Type"] if f == "Type" and not pieni and c.startswith(_FUORI_CONSEGNA) else None) or ("non disponibile" if not pieni else f"vuota in {n - pieni}")])
    pagine = [("Leggimi", ["Foglio", "Colonna", "Righe con il dato", "Righe", "Che cosa manca"], leggimi or [["", "", None, None, "Tutte le colonne sono compilate"]])]
    return libro(pagine + [(f, colonne, [[r.get(c) for c in colonne] for r in righe[f]]) for f, colonne in COBIE.items()])


# --------------------------------------------------------------------------- pacchetto

_VIETATI = re.compile(r'[\x00-\x1f<>:"/\\|?*]+')


def nome_file(nome: str, massimo: int = 120) -> str:
    n = _VIETATI.sub("_", nome).strip(" .") or "file"
    p = Path(n)
    return n if len(n) <= massimo else p.stem[: max(1, massimo - len(p.suffix))] + p.suffix


def cartella_documento(tipo_nome: str) -> str:
    return f"Documenti/{nome_file(tipo_nome, 60)}"


def posti_documenti(documenti: Iterable[Any], nome_tipo_: Callable[[str], str]) -> dict[str, tuple[str, str]]:
    """Id del documento → (cartella, nome del file) nel pacchetto: gli stessi scritti nel foglio Document di COBie."""
    posti = _unici(((d.id, f"{cartella_documento(nome_tipo_(d.tipo))}/{nome_file(d.nome)}") for d in documenti), file=True)
    return {k: (v.rsplit("/", 1)[0], v.rsplit("/", 1)[1]) for k, v in posti.items()}


class _Uscita(io.RawIOBase):
    """Dove scrive zipfile quando il pacchetto si manda mentre si compone: non si torna indietro e non si tiene niente."""

    def __init__(self):
        self.pezzi: list[bytes] = []

    def writable(self) -> bool:
        return True

    def write(self, b) -> int:
        self.pezzi.append(bytes(b))
        return len(b)

    def prendi(self) -> bytes:
        r = b"".join(self.pezzi)
        self.pezzi.clear()
        return r


def scrivi_pacchetto(file: list[dict[str, Any]], pronti: list[tuple[str, str, bytes]], controllo: list[dict[str, Any]], mancanti: list[dict[str, Any]],
                     blocco: int = 1024 * 1024) -> Iterator[bytes]:  # fmt: skip
    """Lo zip a pezzi, senza file provvisori: gli IFC possono pesare gigabyte. [file]: {nome (nello zip), che_cosa, origine: Path}; [pronti]: (nome,
    che cosa, byte). L'indice va per ultimo, con l'impronta SHA-256 di ciò che è entrato davvero; un file che non si legge resta scritto come mancante."""
    uscita = _Uscita()
    indice: list[list[Any]] = []
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=1) as z:  # type: ignore[arg-type]
        nomi = _unici(((i, f["nome"]) for i, f in enumerate(file)), file=True)
        for i, f in enumerate(file):
            nome = nomi[i]
            try:
                da = open(f["origine"], "rb")  # noqa: SIM115 - si chiude qui sotto
            except OSError as e:
                indice.append([nome, f["che_cosa"], None, None, f"MANCA: il file non si legge ({e.strerror or e})"])
                continue
            h, n = hashlib.sha256(), 0
            info = zipfile.ZipInfo(nome, datetime.now().timetuple()[:6])
            info.compress_type, info._compresslevel = zipfile.ZIP_DEFLATED, 1  # type: ignore[attr-defined]  # un IFC è testo: basta il livello più veloce
            with da, z.open(info, "w", force_zip64=True) as a:
                while b := da.read(blocco):
                    h.update(b)
                    n += len(b)
                    a.write(b)
                    if fuori := uscita.prendi():
                        yield fuori
            indice.append([nome, f["che_cosa"], n, h.hexdigest(), "nel pacchetto"])
            if fuori := uscita.prendi():
                yield fuori
        for nome, che_cosa, contenuto in pronti:
            z.writestr(nome, contenuto)
            indice.append([nome, che_cosa, len(contenuto), hashlib.sha256(contenuto).hexdigest(), "nel pacchetto"])
        z.writestr("Indice.xlsx", libro([
            ("File", ["File", "Che cosa è", "Byte", "SHA-256", "Esito"], indice),
            ("Controlli", ["Controllo", "Esito", "Sintesi", "Dettaglio"], [
                [p["nome"], {OK: "a posto", PROBLEMI: "da vedere", NON_ESEGUITO: "NON ESEGUITO"}[p["esito"]], p["sintesi"], d]
                for p in controllo for d in (p["dettagli"] or [None])]),
            ("Documenti mancanti", ["Documento", "Tipo di asset", "Asset senza", "Asset", "Obbligatorio"], [
                [m["documento"], m["tipo"], m["mancanti"], m["asset"], "sì" if m["obbligatorio"] else "no"] for m in mancanti]),
        ]))  # fmt: skip
    yield uscita.prendi()


# --------------------------------------------------------------------------- impianti che aprono adempimenti

# (classe IFC, tipi predefiniti o None per tutti, tipo di common/manutenzione/nuovi_impianti.py, un solo intervento per tutta la consegna)
IMPIANTI: tuple[tuple[str, tuple[str, ...] | None, str, bool], ...] = (
    ("IfcBoiler", None, "caldaia", False),
    ("IfcChiller", None, "frigorifera", False),
    ("IfcUnitaryEquipment", ("SPLITSYSTEM", "ROOFTOPUNIT", "AIRCONDITIONINGUNIT"), "frigorifera", False),
    ("IfcElectricGenerator", None, "gruppo_elettrogeno", False),
    ("IfcTransportElement", ("ELEVATOR",), "ascensore", False),
    ("IfcTransportElement", ("LIFTINGGEAR", "CRANEWAY"), "sollevamento", False),
    ("IfcTransformer", None, "cabina", True),
    ("IfcSolarDevice", ("SOLARPANEL",), "fotovoltaico", True),
    ("IfcTank", ("PRESSUREVESSEL",), "pressione", False),
    ("IfcTank", None, "serbatoio", False),
    ("IfcFireSuppressionTerminal", None, "antincendio", True),
    ("IfcSensor", ("FIRESENSOR", "SMOKESENSOR", "HEATSENSOR"), "antincendio", True),
)
IMPIANTI_NOTA = ("AURA li riconosce solo dalla classe IFC. Impianti di terra, scarichi, pozzi, locali medici e tutto ciò che nel modello ha una classe generica "
                 "si aggiungono a mano in Manutenzione → Nuovi impianti.")  # fmt: skip


def impianti_nuovi(estratto: dict[str, Any]) -> list[dict[str, Any]]:
    """Gli interventi da proporre: {chiave, tipo, descrizione, ubicazione, codice_impianto, asset}. Non aprono niente finché l'utente non conferma."""
    fuori: dict[str, dict[str, Any]] = {}
    for r in estratto.get("asset") or []:
        antenate = K.antenate(r["classe"], "IFC4X3") or K.antenate(r["classe"], "IFC4") or [r["classe"]]
        predefinito = str(r.get("predefinito") or "").upper()
        regola = next((x for x in IMPIANTI if x[0] in antenate and (x[1] is None or predefinito in x[1])), None)
        if regola is None:
            continue
        _, _, tipo, insieme = regola
        v = r["valori"]
        prodotto = " ".join(str(x) for x in (v.get("marca"), v.get("modello")) if x)
        if insieme:
            i = fuori.setdefault(f"tutti:{tipo}", {"chiave": f"tutti:{tipo}", "tipo": tipo, "descrizione": "", "ubicazione": None, "codice_impianto": None, "asset": []})
            i["asset"].append(r["guid"])
            i.setdefault("_nomi", Counter())[prodotto or str(v.get("tipo") or v.get("descrizione") or r["classe"])] += 1
            continue
        descrizione = ", ".join(x for x in (prodotto or str(v.get("tipo") or v.get("descrizione") or ""), f"matricola {v['matricola']}" if v.get("matricola") else "") if x)
        codice = str(v.get("codice") or "")
        fuori[f"asset:{r['guid'] or r['id']}"] = {
            "chiave": f"asset:{r['guid'] or r['id']}", "tipo": tipo, "descrizione": descrizione[:255] or None,
            "ubicazione": ", ".join(str(x) for x in (v.get("piano"), v.get("locale")) if x)[:150] or None,
            "codice_impianto": codice if 0 < len(codice) <= 30 else None, "asset": [r["guid"]]}  # fmt: skip
    for i in fuori.values():
        if nomi := i.pop("_nomi", None):
            i["descrizione"] = "; ".join(f"{n} × {nome}" for nome, n in nomi.most_common())[:255]
    return list(fuori.values())

