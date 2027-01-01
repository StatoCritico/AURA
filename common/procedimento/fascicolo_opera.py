"""Fascicolo dell'opera: i documenti attesi di un contratto, fase per fase, quelli che ci sono e un pacchetto zip con l'indice.

I documenti attesi vengono da fascicolo_opera.yaml, con le modifiche dell'ente; se servono lo dice la regola della fase
(common/procedimento/stato.Fase.esito, che comprende la scelta dell'utente). Un file si riconosce dalle parole del nome: è un indizio,
l'utente lo conferma abbinandolo. Stati: presente, mancante, non necessario, da verificare."""

from __future__ import annotations

import hashlib
import re
import unicodedata
import zipfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import IO, Any

import yaml

from common.contabilita import documenti as D
from common.contabilita import firma as FI
from common.manutenzione.archivio import pulisci
from common.manutenzione.fascicolo import max_byte
from common.procedimento import regole as R
from common.procedimento import stato as S

SEME = Path(__file__).with_name("fascicolo_opera.yaml")
PRESENTE, MANCANTE, NON_NECESSARIO, DA_VERIFICARE = "presente", "mancante", "non_necessario", "da_verificare"
STATI = {PRESENTE: "Presente", MANCANTE: "Mancante", NON_NECESSARIO: "Non necessario", DA_VERIFICARE: "Da verificare"}
NATURE = {"tutti": "Tutti i contratti", "lavori": "Solo lavori", "altri": "Servizi, forniture e incarichi"}
OBBLIGHI = {"regola": "Quando serve la fase", "sempre": "Sempre", "casi": "In alcuni casi"}
MAX_FIRMA = 50 * 1024 * 1024  # oltre, la firma non si controlla
PEZZO = 1024 * 1024


@dataclass(frozen=True)
class Atteso:
    codice: str
    fase: str
    nome: str
    parole: str = ""
    natura: str = "tutti"
    obbligo: str = "regola"
    attivo: bool = True
    origine: str = "aura"  # aura, modificato, ente

    def riguarda(self, natura: str | None) -> bool:
        """Con la natura non indicata valgono tutti: meglio una riga da verificare che un documento taciuto."""
        return self.natura == "tutti" or natura is None or (self.natura == "lavori") == (natura == R.LAVORI)


@lru_cache(maxsize=1)
def _seme() -> dict[str, Any]:
    return yaml.safe_load(SEME.read_text(encoding="utf-8"))


def di_partenza() -> dict[str, Atteso]:
    return {x["codice"]: Atteso(**x) for x in _seme()["attesi"]}


def destinatari() -> dict[str, dict[str, Any]]:
    return _seme()["pacchetti"]


def attesi(righe: Iterable[Any] = ()) -> list[Atteso]:
    """Quelli di partenza con le [righe] dell'ente (DocumentoAtteso), per fase; anche i non attivi."""
    out = di_partenza()
    for r in righe:
        out[r.codice] = Atteso(r.codice, r.fase, r.nome, r.parole or "", r.natura, r.obbligo, bool(r.attivo), "modificato" if r.codice in di_partenza() else "ente")
    posto = {c: i for i, c in enumerate(di_partenza())}
    return sorted(out.values(), key=lambda a: (a.fase, posto.get(a.codice, 9999), a.nome))


# --------------------------------------------------------------------------- riconoscimento


def _parole(testo: str) -> list[str]:
    t = unicodedata.normalize("NFKD", testo.lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z]+|\d+", t)


def riconosce(parole: str, nome: str) -> bool:
    """Tutte le parole di un gruppo cominciano una parola del nome. Le sigle fino a tre lettere devono essere intere («sal» non è «sala»)."""
    del_nome = _parole(nome)
    return any(g and all(any(p == w if len(p) <= 3 else w.startswith(p) for w in del_nome) for p in g) for g in (_parole(x) for x in parole.split(";")))


@dataclass(frozen=True)
class File:
    fase: str
    percorso: str  # dalla cartella del contratto
    modificato: int
    byte: int

    @property
    def nome(self) -> str:
        return self.percorso.rsplit("/", 1)[-1]


@dataclass
class Riga:
    """Un documento atteso con il suo stato."""

    atteso: Atteso
    stato: str
    perche: str
    file: list[File] = field(default_factory=list)
    a_mano: bool = False
    mancano: list[str] = field(default_factory=list)  # abbinati a mano e non più in cartella
    atti: list[dict[str, Any]] = field(default_factory=list)
    scelta: Any = None
    regola: R.Regola | None = None


def valuta(a: Atteso, fase: S.Fase, file: list[File], tutti: Mapping[str, File], atti: list[dict[str, Any]], scelta: Any = None) -> Riga:
    """[file]: quelli della fase; [tutti]: percorso -> file del contratto (un abbinamento può stare in un'altra fase)."""
    r = Riga(a, DA_VERIFICARE, "", scelta=scelta, regola=fase.regola)
    r.atti = [x for x in atti if riconosce(a.parole, x["nome"])]
    if scelta is not None and scelta.non_necessario:
        r.stato, r.perche = NON_NECESSARIO, scelta.motivo or ""
        return r
    if scelta is not None and scelta.abbinati:
        r.a_mano = True
        r.file, r.mancano = [tutti[p] for p in scelta.abbinati if p in tutti], [p for p in scelta.abbinati if p not in tutti]
        if r.mancano:
            r.perche = "Un file abbinato non è più nella cartella: " + ", ".join(p.rsplit("/", 1)[-1] for p in r.mancano)
        else:
            r.stato, r.perche = PRESENTE, "Abbinato a mano"
        return r
    r.file = [f for f in file if riconosce(a.parole, f.nome)]
    if r.file:
        r.stato, r.perche = PRESENTE, "Riconosciuto dal nome del file"
        return r
    necessita = R.NECESSARIA if a.obbligo == "sempre" and fase.necessaria is not False else fase.esito
    if a.obbligo == "casi" and necessita == R.NECESSARIA:
        necessita = R.SECONDO_CASI
    if necessita == R.NON_NECESSARIA:
        r.stato, r.perche = NON_NECESSARIO, fase.motivo if fase.necessaria is False and fase.motivo else fase.regola.motivo
    elif r.atti:
        r.perche = "C'è un atto scritto in AURA: il documento firmato non è in cartella"
    elif file:
        r.perche = f"Nella fase {"c'è un file" if len(file) == 1 else f'ci sono {len(file)} file'}, nessuno con un nome che lo fa riconoscere: abbina quello giusto"
    elif necessita == R.NECESSARIA:
        r.stato, r.perche = MANCANTE, fase.regola.motivo if fase.necessaria is None else fase.motivo or fase.regola.motivo
    else:
        r.perche = fase.regola.motivo if a.obbligo == "regola" and fase.regola.motivo else "Serve solo in alcuni casi"
    return r


def dalla_contabilita(righe: Iterable[Riga], presenti: Mapping[str, list[tuple[str, bool]]]) -> None:
    """SAL e certificati che stanno solo nell'archivio di Contabilità: non sono documenti mancanti. [presenti]: codice del documento atteso ->
    [(«SAL n. 1», c'è la copia firmata)]. Le scelte a mano e i file già riconosciuti in cartella non cambiano."""
    for r in righe:
        c = presenti.get(r.atteso.codice)
        if not c or r.stato in (PRESENTE, NON_NECESSARIO) or r.a_mano:
            continue
        firmati, senza = [n for n, f in c if f], [n for n, f in c if not f]
        if senza:
            r.stato, r.perche = DA_VERIFICARE, f"In Contabilità, senza copia firmata: {', '.join(senza)}" + (f"; firmati: {', '.join(firmati)}" if firmati else "")
        else:
            r.stato, r.perche = PRESENTE, f"In Contabilità, con la copia firmata: {', '.join(firmati)}. Il file non è nella cartella e non entra nel pacchetto"


@dataclass
class Sezione:
    """Il fascicolo di un contratto (l'opera, o un incarico collegato)."""

    contratto_id: str
    titolo: str
    cartella: Path | None
    fasi: list[S.Fase]
    file: list[File]
    righe: list[Riga]
    atti: dict[str | None, list[dict[str, Any]]]
    ruolo: str | None = None
    avvisi: list[str] = field(default_factory=list)

    def conti(self, fasi: set[str] | None = None) -> dict[str, int]:
        righe = [r for r in self.righe if fasi is None or r.atteso.fase in fasi]
        return {s: sum(r.stato == s for r in righe) for s in STATI}


def sezione(contratto_id: str, titolo: str, cartella: Path | None, fasi: list[S.Fase], file: list[File], attesi_: Iterable[Atteso], scelte: Mapping[str, Any],
            atti: dict[str | None, list[dict[str, Any]]], natura: str | None, **altro: Any) -> Sezione:  # fmt: skip
    tutti, per_fase = {f.percorso: f for f in file}, {}
    for f in file:
        per_fase.setdefault(f.fase, []).append(f)
    note = {f.codice: f for f in fasi}
    righe = [valuta(a, note[a.fase], per_fase.get(a.fase, []), tutti, atti.get(a.fase, []), scelte.get(a.codice))
             for a in attesi_ if a.attivo and a.riguarda(natura) and a.fase in note]  # fmt: skip
    return Sezione(contratto_id, titolo, cartella, fasi, file, righe, atti, **altro)


def elenca(cartella: Path, righe: Iterable[tuple[str, str, int]]) -> list[File]:
    """Le [righe] di procedimento._elenca con la dimensione. Legge il disco."""
    out = []
    for fase, percorso, quando in righe:
        try:
            out.append(File(fase, percorso, quando, (cartella / percorso).stat().st_size))
        except OSError:
            continue
    return out


# --------------------------------------------------------------------------- firme


def firmabile(nome: str) -> bool:
    return nome.lower().endswith((".p7m", ".pdf"))


def firma(contenuto: bytes) -> dict[str, Any]:
    """Se c'è una firma e di chi. Non dice mai che è valida: AURA non controlla la catena di fiducia né la revoca."""
    try:
        firme = FI.analizza(contenuto).firme
    except FI.FirmaNonLeggibile as e:
        return {"firme": None, "firmatari": [], "integra": None, "testo": f"Firma non leggibile: {e}"}
    if not firme:
        return {"firme": 0, "firmatari": [], "integra": None, "testo": "Nessuna firma digitale"}
    chi = list(dict.fromkeys(f.firmatario for f in firme if f.firmatario))
    integra = all(f.integra for f in firme)
    testo = f"{'Una firma' if len(firme) == 1 else f'{len(firme)} firme'} nel file" + (f": {', '.join(chi)}" if chi else "")
    return {"firme": len(firme), "firmatari": chi, "integra": integra, "testo": testo + ("" if integra else ". Attenzione: il controllo di integrità non torna")}


def firma_di(cartella: Path, percorso: str) -> dict[str, Any]:
    """La firma di un file del contratto. Il percorso è già stato controllato."""
    p = cartella / percorso
    if not firmabile(p.name):
        return {"firme": None, "firmatari": [], "integra": None, "testo": "Si controllano solo i file .p7m e PDF"}
    if p.stat().st_size > MAX_FIRMA:
        return {"firme": None, "firmatari": [], "integra": None, "testo": "Non controllata: file troppo grande"}
    return firma(p.read_bytes())


# --------------------------------------------------------------------------- pacchetto


class PacchettoTroppoGrande(ValueError):
    pass


@dataclass
class Voce:
    """Un file del pacchetto."""

    sezione: Sezione
    file: File
    nome: str = ""  # nello zip
    sha256: str | None = None
    firma: str = ""
    errore: str | None = None


def scegli(sezioni: Iterable[Sezione], fasi: set[str] | None, esclusi: set[tuple[str, str]]) -> list[Voce]:
    """I file delle [fasi] (None: tutte) senza gli [esclusi] (contratto, percorso), con il loro nome nello zip, sicuro e senza doppioni."""
    voci, usati = [], set()
    for s in sezioni:
        radice = pulisci(s.titolo, 80) or s.contratto_id
        for f in s.file:
            if (fasi is not None and f.fase not in fasi) or (s.contratto_id, f.percorso) in esclusi:
                continue
            *cartelle, nome = [pulisci(x, 120) or "_" for x in f.percorso.split("/")]
            stelo, punto, est = nome.rpartition(".") if "." in nome[1:] else (nome, "", "")
            base, n = "/".join([radice, *cartelle]), 1
            candidato = f"{base}/{nome}"
            while candidato.lower() in usati:
                n += 1
                candidato = f"{base}/{stelo}_{n}{punto}{est}"
            usati.add(candidato.lower())
            voci.append(Voce(s, f, candidato))
    return voci


def scrivi_zip(uscita: IO[bytes], titolo: str, sezioni: list[Sezione], voci: list[Voce], fasi: set[str] | None, info: list[tuple[str, Any]]) -> dict[str, Any]:
    """Scrive lo zip a pezzi (sincrono: va in un thread) e dà impronta e dimensione. Un file sparito finisce nell'indice come mancante;
    PacchettoTroppoGrande se i file sono cresciuti oltre il limite."""
    limite, scritti = max_byte(), 0
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for v in voci:
            p = _sicuro(v)
            try:
                if p is None:
                    raise OSError("non è più nella cartella")
                origine = p.open("rb")
            except OSError as e:
                v.errore = f"Non copiato: {e.strerror or e}"
                continue
            with origine:
                h, analizza, pezzi = hashlib.sha256(), firmabile(p.name) and p.stat().st_size <= MAX_FIRMA, []
                voce = zipfile.ZipInfo(v.nome, datetime.fromtimestamp(max(v.file.modificato, 315705600)).timetuple()[:6])  # lo zip non ha date prima del 1980
                voce.compress_type = zipfile.ZIP_DEFLATED
                with z.open(voce, "w", force_zip64=True) as dentro:
                    while pezzo := origine.read(PEZZO):
                        scritti += len(pezzo)
                        if scritti > limite:
                            raise PacchettoTroppoGrande(f"I file superano {limite // PEZZO} MB: scegli meno fasi o documenti")
                        h.update(pezzo)
                        dentro.write(pezzo)
                        if analizza:
                            pezzi.append(pezzo)
                v.sha256 = h.hexdigest()
                if analizza:
                    v.firma = firma(b"".join(pezzi))["testo"]
                elif firmabile(p.name):
                    v.firma = "Non controllata: file troppo grande"
        doc = indice(titolo, sezioni, voci, fasi, info)
        z.writestr("Indice.xlsx", D.xlsx(*doc))
        z.writestr("Indice.html", html(titolo, doc))
    uscita.seek(0)
    h, byte = hashlib.sha256(), 0
    while pezzo := uscita.read(PEZZO):
        h.update(pezzo)
        byte += len(pezzo)
    return {"sha256": h.hexdigest(), "byte": byte}


def _sicuro(v: Voce) -> Path | None:
    """Il file, se è ancora un file vero dentro la cartella del contratto (niente collegamenti che portano fuori)."""
    if v.sezione.cartella is None:
        return None
    p, base = v.sezione.cartella / v.file.percorso, v.sezione.cartella.resolve()
    return p if p.is_file() and not p.is_symlink() and base in p.resolve().parents else None


def indice(titolo: str, sezioni: list[Sezione], voci: list[Voce], fasi: set[str] | None, info: list[tuple[str, Any]]) -> list[D.Documento]:
    """Due fogli: i file del pacchetto e i documenti attesi con il loro stato."""
    nomi = {(s.contratto_id, f.codice): f.cartella for s in sezioni for f in s.fasi}
    per_file: dict[tuple[str, str], list[str]] = {}
    for s in sezioni:
        for r in s.righe:
            for f in r.file:
                per_file.setdefault((s.contratto_id, f.percorso), []).append(r.atteso.nome)
    righe_file = [[v.sezione.titolo, nomi.get((v.sezione.contratto_id, v.file.fase), v.file.fase), "; ".join(per_file.get((v.sezione.contratto_id, v.file.percorso), [])),
                   v.nome if v.errore is None else f"{v.file.percorso} – {v.errore}", date.fromtimestamp(v.file.modificato), v.file.byte, v.firma, v.sha256] for v in voci]  # fmt: skip
    dentro = {(v.sezione.contratto_id, v.file.percorso) for v in voci if v.errore is None}
    righe_attesi = []
    for s in sezioni:
        for r in s.righe:
            if fasi is None or r.atteso.fase in fasi:
                file = "; ".join(f.nome + ("" if (s.contratto_id, f.percorso) in dentro else " (non nel pacchetto)") for f in r.file)
                righe_attesi.append([s.titolo, nomi.get((s.contratto_id, r.atteso.fase), r.atteso.fase), r.atteso.nome, STATI[r.stato], r.perche, file])
    note = [FI.AVVERTENZA, "«Riconosciuto dal nome del file» è un indizio: il contenuto non è stato controllato."]
    return [
        D.Documento(titolo, info, [D.Tabella([("Contratto", "testo"), ("Fase", "testo"), ("Documento", "testo"), ("File nel pacchetto", "testo"), ("Data del file", "data"), ("Byte", "intero"),
                                               ("Firma digitale", "testo"), ("SHA-256", "testo")], righe_file, larghezze=[30, 20, 34, 60, 12, 12, 34, 40])], note=note, orizzontale=True, foglio="File"),
        D.Documento("Documenti attesi", info, [D.Tabella([("Contratto", "testo"), ("Fase", "testo"), ("Documento atteso", "testo"), ("Stato", "testo"), ("Perché", "testo"), ("File", "testo")],
                                                         righe_attesi, larghezze=[30, 20, 40, 16, 50, 50])], orizzontale=True, foglio="Documenti attesi")]  # fmt: skip


def html(titolo: str, doc: list[D.Documento]) -> str:
    from common.relazioni import html_relazione

    def cella(x: Any) -> Any:
        return f"{x:%d/%m/%Y}" if isinstance(x, date) else x

    sezioni = [{"titolo": d.titolo if i else "File del pacchetto", "testo": "" if i else "\n".join(f"{k}: {cella(v)}" for k, v in d.dati),
                "tabelle": [{"intestazioni": [c for c, _ in t.colonne], "righe": [[cella(x) for x in r] for r in t.righe]} for t in d.tabelle]} for i, d in enumerate(doc)]  # fmt: skip
    sezioni.append({"titolo": "Avvertenze", "testo": "\n".join(doc[0].note)})
    return html_relazione(titolo, "", sezioni).replace("<style>", "<style>@page{size:A4 landscape;margin:12mm}td{word-break:break-word}", 1)
