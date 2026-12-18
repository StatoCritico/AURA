"""Converte i modelli di atto dell'ufficio (.docx/.odt con segnaposto) nel formato pacchetto.

Da una cartella di modelli Word o LibreOffice produce un YAML per modello in
<destinazione>/modelli/ (formato di common/modelli.py), il manifesto <destinazione>/pacchetto.yaml
se manca, e controlla il risultato come fa l'importazione dei pacchetti. Lo zip si crea poi con
`python deploy/pacchetto.py crea --cartella <destinazione>` e si carica da Amministrazione ->
Pacchetti. Guida per chi prepara i modelli: progettazione/aura_atti.md.

    python deploy/manutenzione/importa_modelli_aura.py MODELLI/ pacchetto/aura
    python deploy/manutenzione/importa_modelli_aura.py MODELLI/ /tmp/prova --sovrascrivi

SEGNAPOSTO nel documento (uno qualsiasi dei tre stili; il nome diventa un campo):
    {{nome_campo}}     «nome campo» (campi unione di Word)     [[nome campo]]
Nomi riconosciuti per il tipo: data*, importo*, *_euro (importo), cig, cup, *codice_fiscale*,
*piva* (codice fiscale/partita IVA), motivazione/esigenza/premesse/descrizione_estesa (testo
lungo). `codice_contratti` riceve il codice dei contratti scelto nell'atto; `fase_contratto`
la fase.

CAPOVERSI particolari (all'inizio del paragrafo, la marcatura si toglie dal testo):
    [facoltativo] ...        capoverso che l'istruttore può togliere
    [se nome_domanda] ...    capoverso presente solo se la domanda sì/no ha risposta sì
                             (la domanda si crea da sola; il testo si rifinisce nell'editor)

DIVISIONE IN FASI (le 4 fasi dell'atto), riconosciuta dal testo:
    1 intestazione e oggetto fino alla riga dell'organo (IL DIRETTORE, IL DIRIGENTE...);
      il paragrafo che inizia con "Oggetto:" è l'oggetto dell'atto
    2 preambolo fino alla formula (DETERMINA, DELIBERA, DISPONE, DECRETA, anche spaziata)
    3 dispositivo fino alla chiusura ("Data", "Il Direttore", "Il Responsabile", "Firmato")
    4 sottoscrizione

METADATI facoltativi in <cartella>/metadati.yaml, per nome del file:
    determina_lavori.docx:
      codice: AURA_DD_LAVORI_ART50          # predefinito: AURA_ + nome del file
      titolo: Determina di affidamento diretto di lavori
      descrizione: ...
      provvedimento: Determinazione del Direttore di U.O.
      organo: Direttore di U.O.
      formula: DETERMINA
      tipologia_atto: DETERMINA
      fasi: ["23"]                          # fasi del contratto (cartelle v06, 00-99: 23_Aggiudicazione)
      tipi_contratto: [affidamento]         # famiglie: affidamento, accordo_quadro, gara, global, diretto, ...
      codici: [D.Lgs. 36/2023]              # codici dei contratti a cui il testo è conforme
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

import yaml

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from common.modelli import ModelloNonValido, leggi_modello  # noqa: E402

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
T = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"

# --- lettura dei documenti ------------------------------------------------------------------


def paragrafi_docx(dati: bytes) -> list[str]:
    with zipfile.ZipFile(_bytes_io(dati)) as z:
        radice = ET.fromstring(z.read("word/document.xml"))
    risultato = []
    for p in radice.iter(f"{W}p"):
        parti = []
        for el in p.iter():
            if el.tag == f"{W}t" and el.text:
                parti.append(el.text)
            elif el.tag == f"{W}tab":
                parti.append("\t")
            elif el.tag in (f"{W}br", f"{W}cr"):
                parti.append("\n")
        risultato.append("".join(parti))
    return risultato


def _testo_odt(el: ET.Element) -> str:
    parti = [el.text or ""]
    for figlio in el:
        if figlio.tag == f"{T}s":
            parti.append(" " * int(figlio.get(f"{T}c", "1")))
        elif figlio.tag == f"{T}tab":
            parti.append("\t")
        elif figlio.tag == f"{T}line-break":
            parti.append("\n")
        elif figlio.tag not in (f"{T}note", f"{T}tracked-changes"):
            parti.append(_testo_odt(figlio))
        parti.append(figlio.tail or "")
    return "".join(parti)


def paragrafi_odt(dati: bytes) -> list[str]:
    with zipfile.ZipFile(_bytes_io(dati)) as z:
        radice = ET.fromstring(z.read("content.xml"))
    return [_testo_odt(el) for el in radice.iter() if el.tag in (f"{T}p", f"{T}h")]


def _bytes_io(dati: bytes):
    import io

    return io.BytesIO(dati)


def paragrafi(file: Path) -> list[str]:
    dati = file.read_bytes()
    lettore = {".docx": paragrafi_docx, ".odt": paragrafi_odt}.get(file.suffix.lower())
    if lettore is None:
        raise ValueError(f"{file.name}: formato non supportato (servono .docx o .odt; i .doc vanno salvati come .docx)")
    try:
        return [p.strip() for p in lettore(dati) if p.strip()]
    except (KeyError, zipfile.BadZipFile, ET.ParseError) as e:
        raise ValueError(f"{file.name}: documento non leggibile ({e})") from e


# --- segnaposto e campi -----------------------------------------------------------------------

SEGNAPOSTO = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}|«\s*([^«»]+?)\s*»|\[\[\s*([^\[\]]+?)\s*\]\]")
MARCATURA = re.compile(r"^\[(facoltativo|se\s+([A-Za-z_]\w*))\]\s*", re.IGNORECASE)
ORGANO = re.compile(r"^(IL|LA)\s+(DIRETTORE|DIRETTRICE|DIRIGENTE|RESPONSABILE|COMMISSARIO)(\s+[A-Z' .]+)?$")
FORMULA = re.compile(r"^(D\s*E\s*T\s*E\s*R\s*M\s*I\s*N\s*A|D\s*E\s*L\s*I\s*B\s*E\s*R\s*A|D\s*I\s*S\s*P\s*O\s*N\s*E|D\s*E\s*C\s*R\s*E\s*T\s*A)\s*:?$")
CHIUSURA = re.compile(r"^(Data\b|Il Direttore|La Direttrice|Il Dirigente|Il Responsabile|Firmato|Documento firmato)", re.IGNORECASE)
OGGETTO = re.compile(r"^oggetto\s*:\s*", re.IGNORECASE)


def nome_campo(testo: str) -> str:
    """«Importo lavori (euro)» -> importo_lavori_euro."""
    s = unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    if not s:
        return "campo"
    return f"campo_{s}" if s[0].isdigit() else s


def tipo_campo(nome: str) -> str:
    if nome.startswith("data") or nome.endswith("_data"):
        return "data"
    if nome.startswith("importo") or nome.endswith("_euro") or nome.startswith("totale"):
        return "importo"
    if nome == "cig" or nome.startswith("cig_"):
        return "cig"
    if nome == "cup" or nome.startswith("cup_"):
        return "cup"
    if "codice_fiscale" in nome or "piva" in nome or "partita_iva" in nome:
        return "codice_fiscale_piva"
    if any(x in nome for x in ("motivazione", "esigenza", "premess", "descrizione_estesa", "note")):
        return "testo_lungo"
    return "testo"


def etichetta(nome: str) -> str:
    return nome.replace("_", " ").capitalize()


def normalizza_segnaposto(testo: str, campi: dict[str, dict]) -> str:
    def sostituisci(m: re.Match) -> str:
        nome = nome_campo(next(g for g in m.groups() if g))
        campi.setdefault(nome, {"etichetta": etichetta(nome), "tipo": tipo_campo(nome)})
        return "{{" + nome + "}}"

    return SEGNAPOSTO.sub(sostituisci, testo)


# --- conversione ------------------------------------------------------------------------------


@dataclass
class Risultato:
    file: str
    codice: str
    percorso: Path | None = None
    avvisi: list[str] = field(default_factory=list)
    errori: list[str] = field(default_factory=list)


def _fase_di(paragrafi_: list[str]) -> list[int]:
    """Fase (1-4) di ogni paragrafo, dai marcatori riconosciuti nel testo."""
    fase, fasi = 1, []
    organo_visto = any(ORGANO.match(p) for p in paragrafi_)
    if not organo_visto:
        fase = 2 if not any(OGGETTO.match(p) for p in paragrafi_) else 1
    for i, p in enumerate(paragrafi_):
        if fase == 1 and not organo_visto and i > 0 and OGGETTO.match(paragrafi_[i - 1]):
            fase = 2
        if fase == 2 and FORMULA.match(p):
            fase = 3
            fasi.append(-3)  # la formula stessa: non è un capoverso
            continue
        if fase == 3 and CHIUSURA.match(p):
            fase = 4
        fasi.append(fase)
        if fase == 1 and ORGANO.match(p):
            fase = 2
    return fasi


def converti(paragrafi_: list[str], meta: dict, nome_file: str) -> tuple[dict, list[str]]:
    """Definizione del modello (dizionario) e avvisi."""
    avvisi: list[str] = []
    campi: dict[str, dict] = {}
    domande: list[dict] = []
    fasi_par = _fase_di(paragrafi_)
    if 3 not in fasi_par and -3 not in fasi_par:
        avvisi.append("formula del dispositivo (DETERMINA, DELIBERA...) non trovata: tutto il testo è nel preambolo")
    sezioni: dict[int, list[dict]] = {1: [], 2: [], 3: [], 4: []}
    formula = meta.get("formula")
    contatori = {1: 0, 2: 0, 3: 0, 4: 0}
    for testo, fase in zip(paragrafi_, fasi_par):
        if fase == -3:
            formula = formula or re.sub(r"\s+", "", testo).rstrip(":")
            continue
        capoverso: dict = {}
        m = MARCATURA.match(testo)
        if m:
            testo = testo[m.end():]
            if m.group(2):
                id_domanda = m.group(2)
                capoverso["se"] = id_domanda
                if id_domanda not in {d["id"] for d in domande}:
                    domande.append({"id": id_domanda, "testo": etichetta(id_domanda) + "?", "tipo": "si_no"})
            else:
                capoverso["facoltativo"] = True
        oggetto = fase == 1 and bool(OGGETTO.match(testo))
        if oggetto:
            testo = OGGETTO.sub("", testo)
        testo = normalizza_segnaposto(testo, campi)
        contatori[fase] += 1
        capoverso = {"id": f"f{fase}_{contatori[fase]:02d}", "testo": testo, **capoverso}
        titolo = "Oggetto" if oggetto else {1: "Intestazione", 2: "Preambolo", 3: "Dispositivo", 4: "Chiusura"}[fase]
        gruppo = sezioni[fase]
        if gruppo and gruppo[-1]["titolo"] == titolo and not oggetto:
            gruppo[-1]["capoversi"].append(capoverso)
        else:
            gruppo.append({"titolo": titolo, **({"oggetto": True} if oggetto else {}), "capoversi": [capoverso]})
    if not any(s.get("oggetto") for s in sezioni[1]):
        avvisi.append('paragrafo "Oggetto:" non trovato: l\'oggetto dell\'atto va indicato nell\'editor')
    titoli = {1: "Intestazione e identificazione dell'atto", 2: "Preambolo e motivazione", 3: "Dispositivo", 4: "Sottoscrizione"}
    fasi = []
    for n in (1, 2, 3, 4):
        if not sezioni[n]:
            continue
        fase: dict = {"numero": n, "titolo": titoli[n]}
        if n == 3:
            fase["formula"] = formula or "DETERMINA"
            fase["numerazione"] = "automatica"
        fase["sezioni"] = sezioni[n]
        fasi.append(fase)
    if not fasi:
        raise ValueError("il documento non contiene testo")
    for nome, tipo in (("data_adozione", "data"),):
        if nome not in campi:
            campi[nome] = {"etichetta": "Data di adozione", "tipo": tipo}
    for nome, dati in (meta.get("campi") or {}).items():  # rifiniture dei campi dai metadati
        if nome in campi and isinstance(dati, dict):
            campi[nome].update(dati)
    base = Path(nome_file).stem
    codice = meta.get("codice") or "AURA_" + nome_campo(base).upper()
    classificazione = {
        "fasi": [str(f).zfill(2) for f in meta.get("fasi", [])],
        "tipi_contratto": list(meta.get("tipi_contratto", [])),
        "codici": list(meta.get("codici", [])),
    }
    if "codice_contratti" in campi:
        classificazione["campo_codice"] = "codice_contratti"
    if "fase_contratto" in campi:
        classificazione["campo_fase"] = "fase_contratto"
    definizione = {
        "codice": codice,
        "versione": int(meta.get("versione", 1)),
        "titolo": meta.get("titolo") or base.replace("_", " ").capitalize(),
        "descrizione": meta.get("descrizione") or f"Importato da {nome_file}",
        "tipologia_atto": meta.get("tipologia_atto", "DETERMINA"),
        "provvedimento": meta.get("provvedimento", "Determinazione del Direttore di U.O."),
        "organo": meta.get("organo", "Direttore di U.O."),
        "formula_dispositivo": formula or "DETERMINA",
        "classificazione": classificazione,
        "domande": domande,
        "campi": campi,
        "fasi": fasi,
    }
    if not classificazione["fasi"]:
        avvisi.append("nessuna fase del contratto indicata in metadati.yaml: il modello sarà proposto in tutte le fasi")
    return definizione, avvisi


def _yaml(definizione: dict, nome_file: str) -> str:
    intestazione = (
        f"# Modello importato da {nome_file} con deploy/manutenzione/importa_modelli_aura.py.\n"
        "# Da rifinire nell'editor dei modelli (Atti -> Modelli e checklist): domande, condizioni,\n"
        "# aiuti dei campi, riferimenti normativi (norme) dei capoversi.\n\n"
    )
    return intestazione + yaml.safe_dump(definizione, allow_unicode=True, sort_keys=False, width=100)


MANIFESTO = """# Pacchetto di modelli AURA creato con deploy/manutenzione/importa_modelli_aura.py
nome: Modelli AURA Ufficio tecnico AUSL
versione: "{versione}"
descrizione: Modelli di atto dell'Ufficio tecnico importati dai documenti dell'ufficio.
tipologie:
  - {{codice: DETERMINA, descrizione: Determinazione dirigenziale, ordine: 10}}
"""


def importa_cartella(origine: Path, destinazione: Path, sovrascrivi: bool = False,
                     versione: str = "1") -> list[Risultato]:  # fmt: skip
    metadati_file = origine / "metadati.yaml"
    metadati = (yaml.safe_load(metadati_file.read_text(encoding="utf-8")) or {}) if metadati_file.is_file() else {}
    (destinazione / "modelli").mkdir(parents=True, exist_ok=True)
    if not (destinazione / "pacchetto.yaml").exists():
        (destinazione / "pacchetto.yaml").write_text(MANIFESTO.format(versione=versione), encoding="utf-8")
    risultati = []
    for file in sorted(origine.iterdir()):
        if file.suffix.lower() not in (".docx", ".odt") or file.name.startswith(("~$", ".")):
            continue
        meta = metadati.get(file.name) or {}
        r = Risultato(file.name, meta.get("codice") or "")
        try:
            definizione, r.avvisi = converti(paragrafi(file), meta, file.name)
            r.codice = definizione["codice"]
            leggi_modello(definizione)  # stesso controllo dell'importazione dei pacchetti
            r.percorso = destinazione / "modelli" / f"{r.codice.lower()}.yaml"
            if r.percorso.exists() and not sovrascrivi:
                r.errori.append(f"{r.percorso} esiste già (usa --sovrascrivi)")
                r.percorso = None
            else:
                r.percorso.write_text(_yaml(definizione, file.name), encoding="utf-8")
        except ModelloNonValido as e:
            r.errori.extend(e.errori)
        except ValueError as e:
            r.errori.append(str(e))
        risultati.append(r)
    return risultati


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("origine", type=Path, help="cartella con i modelli .docx/.odt (ed eventualmente metadati.yaml)")
    parser.add_argument("destinazione", type=Path, help="cartella del pacchetto (es. pacchetto/aura)")
    parser.add_argument("--sovrascrivi", action="store_true", help="sostituisce i YAML con lo stesso codice")
    parser.add_argument("--versione", default="1", help="versione del manifesto se lo crea")
    args = parser.parse_args()
    if not args.origine.is_dir():
        print(f"Cartella inesistente: {args.origine}", file=sys.stderr)
        return 1
    risultati = importa_cartella(args.origine, args.destinazione, args.sovrascrivi, args.versione)
    for r in risultati:
        stato = "ERRORE" if r.errori else "ok"
        print(f"{stato:6} {r.file} -> {r.codice} {r.percorso or ''}")
        for a in r.avvisi:
            print(f"       avviso: {a}")
        for e in r.errori:
            print(f"       errore: {e}")
    if not risultati:
        print("Nessun modello .docx/.odt trovato")
    try:
        from common.pacchetti import PacchettoNonValido, da_cartella, leggi_pacchetto

        p = leggi_pacchetto(da_cartella(args.destinazione))
        print(f"Pacchetto {p.manifesto.etichetta}: {len(p.di_tipo('modello'))} modelli validi")
    except PacchettoNonValido as e:
        print(e, file=sys.stderr)
        return 1
    return 1 if any(r.errori for r in risultati) else 0


if __name__ == "__main__":
    sys.exit(main())
