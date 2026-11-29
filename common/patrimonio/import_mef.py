"""Censimento MEF «Patrimonio della PA» → sedi e unità catastali di AURA.

Riprende la lettura del censimento di EuGEnio (StatoCritico/eugenio, fase7-territorio/territorio/
immobili_pa.py: nomi brevi delle colonne, formato dell'identificativo catastale) senza pandas,
perché all'API servono solo le righe di un ente (per l'AUSL della Romagna 898 righe su 43.217
del file degli enti del Servizio sanitario nazionale).

Fonte: MEF – Dipartimento dell'Economia, progetto «Patrimonio della PA» (art. 2, c. 222,
L. 191/2009), beni immobili al 31/12/2023, licenza CC BY 4.0. Pagina dell'anno:
https://www.de.mef.gov.it/it/attivita_istituzionali/patrimonio_pubblico/censimento_immobili_pubblici/open_data_immobili/dati_immobili_2023.html
Uno ZIP per tipologia di amministrazione (le aziende sanitarie in
`Imm_Enti_Locali_del_Servizio_Sanitario_Nazionale_2023.zip`, ~1,8 MB) con un CSV: `;`, virgolette,
Windows-1252, virgola decimale, codice fiscale dell'ente tra parentesi quadre (`[02483810392]`).

Identificativo catastale (più identificativi separati da `;` per le unità graffate):
- terreni:    `comune:sezione:foglio:particella:denominatore:tipo:subalterno`  (es. `H199:A:101:35:::`)
- fabbricati: `comune:sezione:sez.urbana:foglio:particella:denominatore:subalterno` (es. `H294:::74:1049::6`)

Tre passi, separati perché le tabelle `sedi` e `catasto_unita` sono dell'agente patrimonio
(migrazioni 0030–0039) e possono cambiare:
1. `leggi_file` + `filtra_ente` → righe MEF dell'ente con i nomi brevi (tabella di appoggio
   `mef_immobili`, migrazione 0041, sempre disponibile);
2. `sedi_da_mef` / `unita_da_mef` → dizionari con i **nomi canonici** (vedi COLONNE_SEDI e
   COLONNE_UNITA);
3. `scrivi_adattando` → scrive nelle tabelle reali solo le colonne che esistono, riconoscendo i
   sinonimi più comuni; segnala le colonne attese che mancano. Inserisce solo le righe nuove
   (chiave `codice_mef`, o in mancanza `codice`): ciò che l'ufficio ha già corretto non si tocca.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

ANNO_PREDEFINITO = 2023
MEF_BASE = "https://www.de.mef.gov.it"
MEF_PAGINA = (MEF_BASE + "/it/attivita_istituzionali/patrimonio_pubblico/censimento_immobili_pubblici/"
              "open_data_immobili/dati_immobili_{anno}.html")
# file degli enti del Servizio sanitario nazionale (ASL, AO, IRCCS pubblici)
FILE_SANITA = "Imm_Enti_Locali_del_Servizio_Sanitario_Nazionale_{anno}.zip"
CF_AUSL_ROMAGNA = "02483810392"
ATTRIBUZIONE = ("Fonte: MEF – Dipartimento dell'Economia, «Patrimonio della PA», dati beni immobili al 31/12/{anno} "
                "(CC BY 4.0). Lettura del censimento ripresa da EuGEnio – eugenio.statocritico.it")
MAX_BYTE = 200 * 1024 * 1024  # un CSV MEF nazionale dei Comuni di una regione resta sotto i 150 MB

# nomi brevi delle colonne MEF (dizionario 2023, come EuGEnio)
COLONNE = {
    "Settore Istituzionale": "settore", "Macrocategoria Amministrazione": "macrocategoria",
    "Tipologia Amministrazione": "tipologia_amm", "Amministrazione Denominazione": "amministrazione",
    "Amministrazione Codice Fiscale": "amm_cf", "Regione (Amministrazione)": "amm_regione",
    "Provincia (Amministrazione)": "amm_provincia", "Comune (Amministrazione)": "amm_comune",
    "Cod. Comune (Amministrazione)": "amm_comune_cod", "Titolo proprietà": "titolo_proprieta",
    "Quota proprietà": "quota_proprieta", "Titolo detenzione": "titolo_detenzione",
    "Detenzione Intera UI": "detenzione_intera", "Superficie in detenzione": "sup_detenzione",
    "Canone annuale": "canone_annuo", "Sogg. cedente (denominazione)": "cedente", "Soggetto cedente (CF)": "cedente_cf",
    "ID bene": "id_bene", "Natura del bene": "natura", "Stato Accatastamento": "accatastamento",
    "Sistema Catastale": "sistema_catastale", "Regione del bene": "regione", "Provincia del bene": "provincia",
    "Comune del bene": "comune", "Codice Comune del bene": "comune_cod", "Indirizzo": "indirizzo",
    "Numero Civico": "civico", "Fonte Georeferenziazione": "geo_fonte", "Precisione Georeferenziazione": "geo_precisione",
    "Immobile Geo-Ref.": "georeferenziato", "Latitudine": "lat", "Longitudine": "lon",
    "Identificativo catastale": "id_catastale", "Codice Bene non accatastato": "cod_non_accatastato",
    "Tipologia Bene Immobile": "tipologia", "Superficie (mq)": "superficie_mq", "Cubatura (mc)": "cubatura_mc",
    "Sup. aree pertinenziali (mq)": "sup_pertinenze_mq", "Superficie di Riferimento (mq)": "sup_riferimento_mq",
    "Epoca Costruzione": "epoca", "Vinc. culturale/paesaggistico": "vincolo", "Natura Giuridica del Bene": "natura_giuridica",
    "Diritto gravante sul terreno": "diritto_terreno", "ID Compendio": "id_compendio",
    "Descrizione Compendio": "compendio", "Tipologia Compendio": "tipologia_compendio", "Utilizzo del bene": "utilizzo",
    "Finalità": "finalita", "Altra finalità": "altra_finalita", "ui data interamente a terzi": "a_terzi_intera",
    "ui data parzialmente a terzi": "a_terzi_parziale",
}
NUMERICHE = ("quota_proprieta", "sup_detenzione", "canone_annuo", "lat", "lon", "superficie_mq", "cubatura_mc",
             "sup_pertinenze_mq", "sup_riferimento_mq")
# mai conservate: il soggetto cedente di un immobile in affitto può essere una persona fisica
ESCLUSE = ("cedente", "cedente_cf")
FONTI_PUNTO_AFFIDABILI = ("IDENTIFICATIVI_CATASTALI", "UTENTE")


class FileMefNonValido(ValueError):
    """Il file non è un CSV (o uno ZIP di CSV) del censimento MEF."""


# --------------------------------------------------------------------------------------------- lettura
def _numero(valore: str, campo: str) -> float | None:
    v = (valore or "").strip()
    if not v:
        return None
    if campo not in ("lat", "lon"):
        v = v.replace(".", "")  # separatore delle migliaia
    try:
        return float(v.replace(",", "."))
    except ValueError:
        return None


def pulisci_cf(cf: str | None) -> str:
    return re.sub(r"[^0-9A-Z]", "", (cf or "").upper())


def leggi_csv(dati: bytes) -> list[dict[str, Any]]:
    """Un CSV MEF → righe con i nomi brevi, numeri convertiti, a capo nei campi tolti."""
    if len(dati) > MAX_BYTE:
        raise FileMefNonValido("File troppo grande per un CSV del censimento MEF")
    try:
        testo = dati.decode("utf-8-sig")
    except UnicodeDecodeError:
        testo = dati.decode("cp1252", errors="replace")
    lettore = csv.reader(io.StringIO(testo, newline=""), delimiter=";", quotechar='"')
    try:
        intestazione = [c.strip() for c in next(lettore)]
    except StopIteration as e:
        raise FileMefNonValido("File vuoto") from e
    nomi = [COLONNE.get(c, c) for c in intestazione]
    if not {"id_bene", "natura", "id_catastale", "amministrazione"} <= set(nomi):
        raise FileMefNonValido("Non è un CSV del censimento MEF: mancano le colonne ID bene, Natura del bene, "
                               "Identificativo catastale o Amministrazione Denominazione")
    righe = []
    for valori in lettore:
        if not any(v.strip() for v in valori):
            continue
        r: dict[str, Any] = {}
        for nome, v in zip(nomi, valori):
            if nome in ESCLUSE:
                continue
            v = re.sub(r"[\r\n]+", " ", v).strip()
            r[nome] = _numero(v, nome) if nome in NUMERICHE else v
        r["amm_cf"] = pulisci_cf(r.get("amm_cf"))
        righe.append(r)
    return righe


def leggi_file(nome: str, dati: bytes) -> list[dict[str, Any]]:
    """CSV o ZIP del MEF (tutti i CSV dello ZIP)."""
    if dati[:4] == b"PK\x03\x04":
        righe = []
        try:
            with zipfile.ZipFile(io.BytesIO(dati)) as z:
                csv_interni = [i for i in z.infolist() if i.filename.lower().endswith(".csv")]
                if not csv_interni:
                    raise FileMefNonValido("Lo ZIP non contiene CSV")
                for i in csv_interni:
                    if i.file_size > MAX_BYTE:
                        raise FileMefNonValido(f"{i.filename}: troppo grande")
                    righe += leggi_csv(z.read(i))
        except zipfile.BadZipFile as e:
            raise FileMefNonValido("ZIP non valido") from e
        return righe
    if not nome.lower().endswith((".csv", ".txt")) and b";" not in dati[:2000]:
        raise FileMefNonValido("Formato non riconosciuto: caricare il CSV o lo ZIP scaricato dal MEF")
    return leggi_csv(dati)


def filtra_ente(righe: Iterable[dict[str, Any]], cf: str | None = None, nome: str | None = None) -> list[dict]:
    """Righe dell'ente: per codice fiscale (preferito) o per parte del nome."""
    cf = pulisci_cf(cf)
    nome = (nome or "").strip().upper()
    if not cf and not nome:
        raise ValueError("Indicare il codice fiscale o il nome dell'ente")
    return [r for r in righe
            if (cf and r.get("amm_cf") == cf) or (not cf and nome in str(r.get("amministrazione", "")).upper())]


# --------------------------------------------------------------------------------------------- catasto
def norm_foglio(f: str) -> str:
    f = (f or "").strip().upper()
    return (f.lstrip("0") or "0") if f.isdigit() else f


def norm_particella(p: str) -> str:
    p = (p or "").strip().upper()
    return (p.lstrip("0") or "0") if p.isdigit() else p


def identificativi(ident: str, natura: str, comune_cod: str | None = None) -> list[dict[str, str]]:
    """Identificativi catastali di una riga MEF (anche graffati), con i campi separati."""
    out: list[dict[str, str]] = []
    terreno = (natura or "").upper() == "TERRENO"
    for pezzo in (ident or "").split(";"):
        c = [x.strip() for x in pezzo.split(":")]
        if len(c) < 4 or not c[0]:
            continue
        c += [""] * (7 - len(c))
        if terreno:
            com, sez, fog, par, den, _tipo, sub = c[:7]
            sez_urb = ""
        else:
            if len(c) < 5:
                continue
            com, sez, sez_urb, fog, par, den, sub = c[:7]
        com = com.upper()
        if len(com) != 4 and comune_cod and str(comune_cod).upper().endswith(com):
            com = str(comune_cod).upper()  # codice troncato («205» per F205)
        if not (fog and par):
            continue
        k = {"comune_catastale": com, "sezione": sez.upper(), "sezione_urbana": sez_urb.upper(),
             "foglio": norm_foglio(fog), "particella": norm_particella(par), "denominatore": den,
             "subalterno": sub, "catasto": "T" if terreno else "F"}
        if k not in out:
            out.append(k)
    return out


# --------------------------------------------------------------------------------------------- sedi e unità
COLONNE_SEDI = {
    # nome canonico: (descrizione, sinonimi riconosciuti nella tabella reale)
    "codice_mef": ("chiave stabile della sede nel censimento (C<ID compendio> o A<impronta indirizzo>)",
                   ("codice_mef", "mef_codice", "codice_esterno", "codice")),
    "nome": ("descrizione del compendio o tipologia e indirizzo", ("nome", "denominazione", "descrizione")),
    "comune": ("comune", ("comune", "comune_nome", "citta")),
    "comune_catastale": ("codice catastale (Belfiore) del comune", ("comune_catastale", "codice_comune", "belfiore",
                                                                     "comune_cod", "codice_catastale")),
    "provincia": ("provincia", ("provincia",)),
    "indirizzo": ("via e civico", ("indirizzo", "via")),
    "civico": ("numero civico", ("civico", "numero_civico")),
    "lat": ("latitudine (punto del MEF affidabile, media)", ("lat", "latitudine")),
    "lon": ("longitudine", ("lon", "lng", "longitudine")),
    # testo del MEF: nella tabella AURA va in «utilizzo»; «tipologia» AURA è immobile/terreno (sotto)
    "tipologia": ("tipologia del compendio o del bene (MEF)", ("tipologia_mef", "utilizzo", "tipo", "categoria")),
    "tipologia_sede": ("immobile o terreno (tipologia della sede AURA)", ("tipologia",)),
    "superficie_mq": ("superficie dei fabbricati dichiarata (m²)", ("superficie_mq", "superficie_lorda", "superficie")),
    "cubatura_mc": ("cubatura dichiarata (m³)", ("cubatura_mc", "volume_mc", "volume", "cubatura")),
    "n_beni": ("righe del censimento nella sede", ("n_beni", "numero_beni")),
    "fonte": ("«MEF <anno>»", ("fonte", "origine")),
}
COLONNE_UNITA = {
    "codice_mef": ("chiave stabile: <ID bene>-<n> (n = identificativo graffato)", ("codice_mef", "mef_codice",
                                                                                   "codice_esterno", "codice")),
    "sede_codice_mef": ("codice_mef della sede (per collegare sede_id)", ("sede_codice_mef",)),
    "id_bene_mef": ("ID bene del MEF", ("id_bene_mef", "id_bene")),
    "catasto": ("T terreni, F fabbricati", ("catasto", "tipo_catasto")),
    "natura": ("FABBRICATO o TERRENO", ("natura",)),
    "comune_catastale": ("codice Belfiore", ("comune_catastale", "codice_comune", "belfiore", "comune_cod",
                                             "codice_catastale")),
    "comune": ("comune", ("comune", "comune_nome")),
    "sezione": ("sezione censuaria", ("sezione",)),
    "sezione_urbana": ("sezione urbana (fabbricati)", ("sezione_urbana",)),
    "foglio": ("foglio", ("foglio",)),
    "particella": ("particella (mappale)", ("particella", "mappale", "numero")),
    "subalterno": ("subalterno", ("subalterno", "sub")),
    "identificativo": ("identificativo catastale MEF completo", ("identificativo", "id_catastale",
                                                                  "identificativo_catastale")),
    # NB: non «categoria», che in AURA è la categoria catastale (A/10, B/2...)
    "tipologia": ("tipologia del bene (MEF)", ("tipologia", "tipo")),
    "superficie_mq": ("superficie dichiarata (solo sul primo identificativo)", ("superficie_mq", "superficie")),
    "titolo": ("Proprietà o titolo di detenzione", ("titolo", "titolo_possesso", "titolarita", "diritto")),
    "quota": ("quota di proprietà (%)", ("quota", "quota_proprieta")),
    "indirizzo": ("indirizzo del bene", ("indirizzo",)),
    "lat": ("latitudine del punto MEF", ("lat", "latitudine")),
    "lon": ("longitudine", ("lon", "lng", "longitudine")),
    "fonte": ("«MEF <anno>»", ("fonte", "origine")),
}


def _impronta(*parti: Any) -> str:
    return hashlib.sha256("|".join(str(p or "").strip().upper() for p in parti).encode()).hexdigest()[:12]


def _chiave_sede(r: dict[str, Any]) -> str:
    if str(r.get("id_compendio") or "").strip():
        return f"C{str(r['id_compendio']).strip()}"
    indirizzo = re.sub(r"\s+", " ", str(r.get("indirizzo") or "")).strip()
    return f"A{_impronta(r.get('comune_cod'), indirizzo, r.get('civico'))}"


def _punto_affidabile(r: dict[str, Any]) -> tuple[float, float] | None:
    la, lo = r.get("lat"), r.get("lon")
    if r.get("geo_fonte") in FONTI_PUNTO_AFFIDABILI and isinstance(la, float) and isinstance(lo, float):
        return la, lo
    return None


def _indirizzo(r: dict[str, Any]) -> str:
    civ = str(r.get("civico") or "").strip()
    civ = "" if civ.upper() in ("SN", "S.N.", "SNC", "0") else civ
    return " ".join(x for x in (str(r.get("indirizzo") or "").strip(), civ) if x)


def sedi_da_mef(righe: list[dict[str, Any]], anno: int = ANNO_PREDEFINITO) -> list[dict[str, Any]]:
    """Una sede per compendio MEF (es. «Ospedale "Maurizio Bufalini" di Cesena»); i beni senza
    compendio si raggruppano per comune, indirizzo e civico."""
    gruppi: dict[str, list[dict]] = defaultdict(list)
    for r in righe:
        gruppi[_chiave_sede(r)].append(r)
    sedi = []
    for codice, beni in gruppi.items():
        primo = beni[0]
        punti = [p for b in beni if (p := _punto_affidabile(b))]
        fabbricati = [b for b in beni if str(b.get("natura")).upper() == "FABBRICATO"]
        nome = (str(primo.get("compendio") or "").strip()
                or f"{primo.get('tipologia') or 'Immobile'} – {_indirizzo(primo) or primo.get('comune')}")
        sedi.append({
            "codice_mef": codice,
            "nome": nome[:255],
            "comune": primo.get("comune"),
            "comune_catastale": str(primo.get("comune_cod") or "").upper(),
            "provincia": primo.get("provincia"),
            "indirizzo": _indirizzo(primo),
            "civico": primo.get("civico"),
            "lat": round(sum(p[0] for p in punti) / len(punti), 7) if punti else None,
            "lon": round(sum(p[1] for p in punti) / len(punti), 7) if punti else None,
            "tipologia": primo.get("tipologia_compendio") or primo.get("tipologia"),
            "tipologia_sede": "immobile" if fabbricati else "terreno",
            "superficie_mq": sum(b.get("superficie_mq") or 0 for b in fabbricati) or None,
            "cubatura_mc": sum(b.get("cubatura_mc") or 0 for b in fabbricati) or None,
            "n_beni": len(beni),
            "fonte": f"MEF {anno}",
        })
    return sorted(sedi, key=lambda s: (str(s["comune"] or ""), s["nome"]))


def unita_da_mef(righe: list[dict[str, Any]], anno: int = ANNO_PREDEFINITO) -> list[dict[str, Any]]:
    """Un'unità per identificativo catastale (le graffate danno più unità dello stesso bene: la
    superficie va solo sulla prima)."""
    unita = []
    for r in righe:
        idents = identificativi(str(r.get("id_catastale") or ""), str(r.get("natura") or ""), r.get("comune_cod"))
        titolo = r.get("titolo_proprieta") or r.get("titolo_detenzione") or None
        for n, k in enumerate(idents, 1):
            unita.append({
                "codice_mef": f"{r.get('id_bene')}-{n}",
                "sede_codice_mef": _chiave_sede(r),
                "id_bene_mef": str(r.get("id_bene") or ""),
                "catasto": k["catasto"],
                "natura": r.get("natura"),
                "comune_catastale": k["comune_catastale"],
                "comune": r.get("comune"),
                "sezione": k["sezione"] or None,
                "sezione_urbana": k["sezione_urbana"] or None,
                "foglio": k["foglio"],
                "particella": k["particella"],
                "subalterno": k["subalterno"] or None,
                "identificativo": r.get("id_catastale"),
                "tipologia": r.get("tipologia"),
                "superficie_mq": r.get("superficie_mq") if n == 1 else None,
                "titolo": titolo,
                "quota": r.get("quota_proprieta"),
                "indirizzo": _indirizzo(r),
                "lat": r.get("lat"),
                "lon": r.get("lon"),
                "fonte": f"MEF {anno}",
            })
    return unita


# --------------------------------------------------------------------------------------------- scrittura adattiva
@dataclass
class EsitoScrittura:
    tabella: str
    esiste: bool = True
    inserite: int = 0
    gia_presenti: int = 0
    colonne_usate: dict[str, str] = field(default_factory=dict)  # canonico -> colonna reale
    colonne_mancanti: list[str] = field(default_factory=list)  # canonici senza colonna
    chiave: str | None = None
    avvisi: list[str] = field(default_factory=list)

    def come_dict(self) -> dict[str, Any]:
        return {"tabella": self.tabella, "esiste": self.esiste, "inserite": self.inserite,
                "gia_presenti": self.gia_presenti, "colonne_usate": self.colonne_usate,
                "colonne_mancanti": self.colonne_mancanti, "chiave": self.chiave, "avvisi": self.avvisi}


def mappa_colonne(colonne_reali: Iterable[str], attese: dict[str, tuple[str, tuple[str, ...]]]) -> dict[str, str]:
    """canonico -> colonna reale, primo sinonimo presente (confronto senza maiuscole); ogni colonna
    reale si usa una volta sola."""
    reali = {c.lower(): c for c in colonne_reali}
    usate: set[str] = set()
    mappa = {}
    for canonico, (_descr, sinonimi) in attese.items():
        for s in sinonimi:
            if s.lower() in reali and reali[s.lower()] not in usate:
                mappa[canonico] = reali[s.lower()]
                usate.add(reali[s.lower()])
                break
    return mappa


def descrizione_colonne(attese: dict[str, tuple[str, tuple[str, ...]]]) -> list[dict[str, Any]]:
    return [{"nome": k, "descrizione": d, "sinonimi": list(s)} for k, (d, s) in attese.items()]


def _colonne_tabella(sync_conn, tabella: str) -> list[dict[str, Any]] | None:
    from sqlalchemy import inspect

    ispettore = inspect(sync_conn)
    if not ispettore.has_table(tabella):
        return None
    return ispettore.get_columns(tabella)


async def colonne_tabella(conn, tabella: str) -> list[dict[str, Any]] | None:
    """Colonne della tabella (SQLAlchemy inspect) o None se non esiste. `conn`: AsyncConnection."""
    return await conn.run_sync(_colonne_tabella, tabella)


async def scrivi_adattando(conn, tabella: str, righe: list[dict[str, Any]],
                           attese: dict[str, tuple[str, tuple[str, ...]]], ente_id: str | None = None,
                           collegamenti: dict[str, dict[str, Any]] | None = None) -> EsitoScrittura:
    """Inserisce le righe nuove nella tabella reale, con le sole colonne che esistono.

    - chiave: la colonna mappata su `codice_mef` (righe già presenti con la stessa chiave saltate);
      se ente_id esiste, la chiave vale dentro l'ente;
    - `id` testuale senza default: si genera un UUID; `ente_id`: valorizzato se c'è la colonna;
    - `collegamenti`: {colonna_reale: {valore_canonico: id}} per le chiavi esterne (es. sede_id
      dalla sede con quel codice_mef: {"sede_id": {"C2412": "..."}} con la riga che porta
      `sede_codice_mef`).
    """
    from sqlalchemy import bindparam, text

    esito = EsitoScrittura(tabella)
    colonne = await colonne_tabella(conn, tabella)
    if colonne is None:
        esito.esiste = False
        esito.avvisi.append(f"Tabella «{tabella}» non ancora presente (migrazioni del patrimonio 0030–0039)")
        return esito
    nomi = [c["name"] for c in colonne]
    per_nome = {c["name"].lower(): c for c in colonne}
    mappa = mappa_colonne(nomi, attese)
    esito.colonne_usate = mappa
    esito.colonne_mancanti = [k for k in attese if k not in mappa]
    chiave = mappa.get("codice_mef")
    esito.chiave = chiave
    if chiave is None:
        esito.avvisi.append("Nessuna colonna per la chiave (codice_mef o codice): righe inserite senza controllo "
                            "dei doppioni")
    col_ente = per_nome.get("ente_id")
    col_id = per_nome.get("id")
    id_testuale = bool(col_id and col_id.get("autoincrement") is not True
                       and "CHAR" in str(col_id["type"]).upper())
    q = lambda nome: conn.dialect.identifier_preparer.quote(nome)  # noqa: E731

    presenti: set[str] = set()
    if chiave:
        sql = f"SELECT {q(chiave)} FROM {q(tabella)}"
        parametri: dict[str, Any] = {}
        if col_ente is not None and ente_id:
            sql += " WHERE ente_id = :ente"
            parametri["ente"] = ente_id
        presenti = {str(v) for (v,) in (await conn.execute(text(sql), parametri)).all() if v is not None}

    collegamenti = collegamenti or {}
    for colonna in collegamenti:
        if colonna.lower() not in per_nome:
            esito.avvisi.append(f"Colonna «{colonna}» assente: collegamento non scritto")
    da_inserire = []
    for r in righe:
        if chiave and str(r.get("codice_mef")) in presenti:
            esito.gia_presenti += 1
            continue
        valori = {reale: r.get(canonico) for canonico, reale in mappa.items()}
        if col_ente is not None and ente_id:
            valori[col_ente["name"]] = ente_id
        if id_testuale and col_id["name"] not in valori:
            valori[col_id["name"]] = str(uuid.uuid4())
        for colonna, tabella_id in collegamenti.items():
            # {codice: id} usa `sede_codice_mef`; (campo, {valore: id}) usa il campo indicato
            campo, ids = tabella_id if isinstance(tabella_id, tuple) else ("sede_codice_mef", tabella_id)
            if colonna.lower() in per_nome:
                valori[per_nome[colonna.lower()]["name"]] = ids.get(_norma(r.get(campo)) if campo != "sede_codice_mef"
                                                                    else str(r.get(campo)))
        da_inserire.append(valori)
    if da_inserire:
        campi = sorted({k for v in da_inserire for k in v})
        sql = text(f"INSERT INTO {q(tabella)} ({', '.join(q(c) for c in campi)}) "
                   f"VALUES ({', '.join(':' + _segnaposto(c) for c in campi)})").bindparams(
            *[bindparam(_segnaposto(c)) for c in campi])
        await conn.execute(sql, [{_segnaposto(c): v.get(c) for c in campi} for v in da_inserire])
    esito.inserite = len(da_inserire)
    return esito


def _norma(valore: Any) -> str:
    return re.sub(r"\s+", " ", str(valore or "")).strip().upper()


def _segnaposto(colonna: str) -> str:
    return "p_" + re.sub(r"\W", "_", colonna)


async def mappa_codici(conn, tabella: str, colonna_codice: str, ente_id: str | None = None) -> dict[str, Any]:
    """{codice_mef: id} di una tabella (per collegare le unità alle sedi)."""
    from sqlalchemy import text

    colonne = await colonne_tabella(conn, tabella)
    if colonne is None or not any(c["name"] == "id" for c in colonne):
        return {}
    q = conn.dialect.identifier_preparer.quote
    sql = f"SELECT id, {q(colonna_codice)} FROM {q(tabella)}"
    parametri = {}
    if ente_id and any(c["name"] == "ente_id" for c in colonne):
        sql += " WHERE ente_id = :ente"
        parametri["ente"] = ente_id
    return {str(c): i for i, c in (await conn.execute(text(sql), parametri)).all() if c is not None}


# --------------------------------------------------------------------------------------------- scaricamento
def link_mef(html: str, anno: int) -> list[str]:
    """Indirizzi degli ZIP e dei CSV nella pagina dell'anno (come EuGEnio)."""
    trovati = re.findall(rf'href="(/[^"]*immobili_{anno}/[^"]+\.(?:zip|csv))"', html)
    return sorted({MEF_BASE + u for u in trovati})


def scegli_link(link: list[str], anno: int, file: str | None = None) -> str:
    """Il link del file voluto (predefinito quello della sanità)."""
    voluto = (file or FILE_SANITA).format(anno=anno)
    for u in link:
        if u.rsplit("/", 1)[-1].lower() == voluto.lower():
            return u
    raise FileMefNonValido(f"File {voluto} non trovato nella pagina MEF dell'anno {anno}")


async def scarica(http, anno: int = ANNO_PREDEFINITO, file: str | None = None) -> tuple[str, bytes]:
    """Scarica dal sito del MEF lo ZIP dell'anno (predefinito: enti del Servizio sanitario).
    `http`: httpx.AsyncClient con follow_redirects=True."""
    pagina = await http.get(MEF_PAGINA.format(anno=anno))
    pagina.raise_for_status()
    url = scegli_link(link_mef(pagina.text, anno), anno, file)
    r = await http.get(url)
    r.raise_for_status()
    if len(r.content) > MAX_BYTE:
        raise FileMefNonValido("File MEF troppo grande")
    return url.rsplit("/", 1)[-1], r.content
