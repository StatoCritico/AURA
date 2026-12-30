"""Prova delle procedure guidate, per chi le scrive: AURA su SQLite con dati inventati, un amministratore, risposte automatiche.

    python3 api/tests/prova_procedure.py patrimonio.sedi.scheda           una procedura predefinita
    python3 api/tests/prova_procedure.py common/macro/procedure/x.aura    tutte quelle di un file
    python3 api/tests/prova_procedure.py --tutte
    … --risposta nome=valore      risposta a una domanda (per una scelta: l'etichetta o un suo pezzo); si può ripetere
    … --file nome=percorso        file per una richiesta di caricamento
    … --muto                      solo l'esito

Risponde da solo: il predefinito, la prima opzione, un valore plausibile, un file finto del tipo giusto, sempre «sì» alle conferme.
Le tabelle dei dati hanno un paio di righe inventate; i servizi esterni (modello linguistico, documenti, code) non ci sono.
Esiti: CONCLUSA · DATI (errore dovuto ai dati inventati: di solito va bene) · SERVIZIO (manca un servizio esterno) · SBAGLIATA (campi, percorso,
espressioni o errore interno: da correggere). Esce con 1 se c'è almeno una SBAGLIATA."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import logging
import re
import shutil
import sys
import os
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(Path(__file__).resolve().parent)]

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common.config import Settings  # noqa: E402
from common.macro import procedure as P  # noqa: E402
from common.macro.errori import ErroreEsecuzione, ErroreRisposta  # noqa: E402
from common.macro.interprete import CONCLUSA, ERRORE, IN_ATTESA, Interprete, nuova  # noqa: E402
from common.macro.limiti import _C, _P  # noqa: E402
from common.models import Base, Ente, EnteDominio, Modulo, Ruolo, User  # noqa: E402
from common.dati_ente import prova  # noqa: E402
import common.bim.aggiornamenti  # noqa: E402, F401 - le sue tabelle: l'API lo importa solo quando serve

PASSWORD = "Password-di-prova-1"
HOST = "macro.example.it"
ENTE = f"http://{HOST}"
VALORI = {"testo": "Prova", "testo_lungo": "Testo di prova", "intero": 1, "numero": 10, "data": date.today().isoformat(), "booleano": False}


# --------------------------------------------------------------------------- applicazione e dati


def impostazioni(cartella: Path) -> Settings:
    return Settings(
        secondo_fattore_amministratori=False, _env_file=None, database_url=f"sqlite+aiosqlite:///{cartella}/prova.db", nocobase_database_url="",
        jwt_secret="x" * 40, cookie_secure=False, ente_dati="ente", llm_provider="ollama", llm_model="prova", archivio_dir=str(cartella / "archivio"),
        upload_max_mb=5, rabbitmq_url="amqp://nessuno:nessuno@127.0.0.1:1/",
    )  # fmt: skip


async def _database(cartella: Path) -> None:
    motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/prova.db")
    async with motore.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    await prova.prepara(motore)
    async with AsyncSession(motore) as s:
        ente = Ente(codice="ente", nome="Ente di prova", dati_json={}, moduli_json=list(Modulo.TUTTI))
        s.add(ente)
        await s.flush()
        s.add(EnteDominio(dominio=HOST, ente_id=ente.id))
        s.add(User(ente_id=ente.id, username="admin", nome_completo="Utente di prova", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                   ruoli=[Ruolo.ADMIN]))  # fmt: skip
        await s.commit()
    await motore.dispose()


def entra(app: Any, utente: str = "admin") -> Any:
    c = app.test_client()
    r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": utente, "password": PASSWORD})
    assert r.status_code == 200, r.get_data(as_text=True)
    return c


def _righe_inventate(c: Any) -> int:
    """Due righe per ogni tabella vuota di /patrimonio/<tabella>, dove le regole lo permettono con valori qualsiasi."""
    from macro_catalogo import catalogo

    fatte = 0
    primi: dict[str, int | None] = {}

    def primo(tabella: str) -> int | None:
        if tabella not in primi:
            r = c.get(f"/api/v1/patrimonio/{tabella}/voci?limite=5", base_url=ENTE)
            voci = (r.get_json() or {}).get("voci") if r.status_code == 200 else None
            primi[tabella] = voci[-1]["id"] if voci else None
        return primi[tabella]

    tabelle = catalogo(c.application).tabelle
    for giro in (0, 1):  # al secondo giro ci sono anche le righe a cui le altre si riferiscono
        for t, colonne in tabelle.items():
            if giro and primi.get(t):
                continue
            for n in (1, 2):
                campi = {}
                for col in colonne:
                    if col.get("sola_lettura") and not col.get("fisso"):
                        continue
                    if col["tipo"] == "rif":
                        v: Any = primo(col["rif"])
                    elif col["tipo"] == "scelta":
                        o = (col.get("opzioni") or [None])[0]
                        v = o.get("valore") if isinstance(o, dict) else o
                    else:
                        v = VALORI.get(col["tipo"])
                        v = f"{v} {n}" if col["tipo"] == "testo" else v
                    if v is not None and (col.get("obbligatoria") or col["tipo"] in ("rif", "scelta", "data")):
                        campi[col["campo"]] = v
                r = c.post(f"/api/v1/patrimonio/{t}", base_url=ENTE, json=campi)
                fatte += r.status_code == 201
            primi.pop(t, None)
            primo(t)
    return fatte


def _impronta_modelli() -> str:
    h = hashlib.sha256(Path(__file__).read_bytes())
    for f in sorted((RADICE / "common").rglob("*.py")):
        if b"__tablename__" in (testo := f.read_bytes()) or f == Path(prova.__file__):  # le tabelle non stanno solo nei model*.py
            h.update(testo)
    return h.hexdigest()[:16]


def crea_app(cartella: Path) -> Any:
    """L'applicazione in [cartella], con il database pronto (si prepara una volta e poi si copia)."""
    from main import create_app

    pronto = Path(tempfile.gettempdir()) / f"aura_prova_procedure_{_impronta_modelli()}.db"
    if not pronto.exists():
        with tempfile.TemporaryDirectory() as d:
            asyncio.run(_database(Path(d)))
            app = create_app(impostazioni(Path(d)))
            _righe_inventate(entra(app))
            provvisorio = pronto.with_suffix(f".{id(app)}")
            shutil.copy(Path(d) / "prova.db", provvisorio)
            provvisorio.replace(pronto)
    shutil.copy(pronto, cartella / "prova.db")
    (cartella / "archivio").mkdir(exist_ok=True)
    return create_app(impostazioni(cartella))


# --------------------------------------------------------------------------- risposte


def esempio(formato: str, volta: int = 0) -> str:
    """Un testo che rispetta l'espressione regolare, diverso a ogni [volta]."""

    def scendi(nodi: Any) -> str:
        t = ""
        for op, arg in nodi:
            if op is _C.LITERAL:
                t += chr(arg)
            elif op is _C.NOT_LITERAL:
                t += "a" if arg != ord("a") else "b"
            elif op is _C.ANY:
                t += "a"
            elif op is _C.IN:
                t += _da_insieme(arg, volta)
            elif op is _C.SUBPATTERN:
                t += scendi(arg[3])
            elif op is _C.BRANCH:
                t += scendi(arg[1][0])
            elif op in (_C.MAX_REPEAT, _C.MIN_REPEAT):
                minimo, massimo, corpo = arg
                t += scendi(corpo) * max(int(minimo), 1 if massimo > 20 else 0)
        return t

    return scendi(_P.parse(formato))


def _da_insieme(insieme: Any, volta: int) -> str:
    if insieme[0][0] is _C.NEGATE:
        return next(c for c in "aA0-_ z9" if re.fullmatch(r".", c) and not _nell_insieme(c, insieme[1:]))
    op, arg = insieme[0]
    if op is _C.RANGE:
        return chr(arg[0] + volta % (arg[1] - arg[0] + 1))
    if op is _C.LITERAL:
        return chr(arg)
    return {"CATEGORY_DIGIT": str((7 + volta) % 10), "CATEGORY_SPACE": " "}.get(getattr(arg, "name", str(arg)), "a")


def _nell_insieme(c: str, insieme: Any) -> bool:
    for op, arg in insieme:
        if op is _C.LITERAL and chr(arg) == c or op is _C.RANGE and arg[0] <= ord(c) <= arg[1]:
            return True
        if op is _C.CATEGORY and re.match({"CATEGORY_DIGIT": r"\d", "CATEGORY_SPACE": r"\s", "CATEGORY_WORD": r"\w"}.get(arg.name, "$^"), c):
            return True
    return False


def file_finto(tipo: str) -> bytes:
    righe = [["id", "codice", "denominazione", "note"], ["", "1XYZ", "Riga di prova", "nota"]]
    if tipo in ("xlsx", "xlsm", "ods", "csv"):
        from common.patrimonio import fogli

        return fogli.scrivi("xlsx" if tipo == "xlsm" else tipo, righe[0], righe[1:], "Dati")
    if tipo == "odt":
        from common.testing import crea_odt

        return crea_odt(["Documento di prova"])
    if tipo in ("docx", "zip", "ifczip", "bcfzip", "bcf", "xpwe"):
        b = io.BytesIO()
        if tipo == "docx":
            from docx import Document

            d = Document()
            d.add_paragraph("Documento di prova")
            d.save(b)
        else:
            with zipfile.ZipFile(b, "w") as z:
                z.writestr("prova.txt", "prova")
        return b.getvalue()
    if tipo == "pdf":
        return (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
                b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")  # fmt: skip
    if tipo == "png":
        import base64

        return base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
    if tipo in ("jpg", "jpeg"):
        return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
    if tipo in ("json", "geojson"):
        return b"{}"
    if tipo in ("xml", "p7m", "wsdl", "xsd", "ids"):
        return b'<?xml version="1.0"?><prova/>'
    return b"prova"


def rispondi(richiesta: dict[str, Any], date_: dict[str, str], prova_ponte: PonteDiProva, file_dati: dict[str, str], volta: int = 0) -> Any:
    tipo, nome = richiesta["tipo"], richiesta["nome"]
    if tipo in ("conferma", "istruzione"):
        return date_.get(nome, "sì").lower() not in ("no", "falso") if tipo == "conferma" else True
    if tipo == "file":
        if nome in file_dati:
            f = Path(file_dati[nome])
            return [prova_ponte.salva_file(f.name, "application/octet-stream", f.read_bytes())["file"]]
        if fatto := next((k for k in reversed(list(prova_ponte.prodotti)) if prova_ponte.salvati[k][0].rsplit(".", 1)[-1] in richiesta["tipi"]), None):
            return [fatto]  # il file appena scaricato dalla procedura, come farebbe l'utente
        t = richiesta["tipi"][0]
        return [prova_ponte.salva_file(f"prova.{t}", "application/octet-stream", file_finto(t))["file"]]
    if tipo == "scelta":
        n = 0
        if nome in date_:
            n = next((o["valore"] for o in richiesta["opzioni"] if date_[nome].lower() in o["etichetta"].lower()), None)
            assert n is not None, f"nessuna opzione di «{nome}» contiene «{date_[nome]}»: {[o['etichetta'] for o in richiesta['opzioni']][:20]}"
        elif richiesta["predefinito"] not in (None, []):
            return richiesta["predefinito"]
        else:
            n = volta % len(richiesta["opzioni"])
        return [n] if richiesta["multiplo"] else n
    if nome in date_:
        v = date_[nome]
        return v.lower() in ("sì", "si", "vero", "true", "1") if tipo == "si_no" else v
    if richiesta["predefinito"] is not None:
        return richiesta["predefinito"]
    minimo, massimo = richiesta.get("minimo"), richiesta.get("massimo")
    if tipo == "si_no":
        return True
    if tipo == "data":
        return minimo or massimo or date.today().isoformat()
    if tipo == "numero":
        n = 1 if "anno" not in f"{nome} {richiesta['etichetta']}".lower().split() else date.today().year
        return max(n, minimo) if minimo is not None else min(n, massimo) if massimo is not None else n
    if richiesta.get("formato"):
        return esempio(richiesta["formato"], volta)
    if not richiesta["obbligatorio"] and re.search(r"cerca|filtr|ricerca", f"{nome} {richiesta['etichetta']}".lower()):
        return None
    v = "Prova di testo" + (f" {volta + 1}" if volta else "")
    if "mail" in f"{nome} {richiesta['etichetta']}".lower():
        v = "prova@example.it"
    if massimo is not None:
        v = v[:int(massimo)]
    return v + "x" * (int(minimo) - len(v)) if minimo is not None else v


# --------------------------------------------------------------------------- esecuzione


class PonteDiProva:
    """Come quello dell'API, ma con i file e lo stato in memoria."""

    def __init__(self, app: Any, cliente: Any):
        from macro_catalogo import catalogo
        from macro_esecuzione import Chiamante, Mittente

        self.catalogo = catalogo(app)
        self.salvati: dict[str, tuple[str, str, bytes]] = {}
        self.prodotti: list[str] = []
        cookie = "; ".join(f"{c.key}={c.value}" for c in cliente._cookies.values())
        self.chiamante = Chiamante(app, Mittente({"HTTP_HOST": HOST, "HTTP_COOKIE": cookie, "REMOTE_ADDR": "127.0.0.1"}),
                                   self.salvati.__getitem__, self.prodotto, 50_000_000)  # fmt: skip
        self.chiamate: list[tuple[str, dict[str, Any], int, Any]] = []

    def salva_file(self, nome: str, mime: str, contenuto: bytes) -> dict[str, Any]:
        chiave = f"file{len(self.salvati) + 1}"
        self.salvati[chiave] = (nome, mime, contenuto)
        return self.file(chiave)

    def prodotto(self, *a: Any) -> dict[str, Any]:
        f = self.salva_file(*a)
        self.prodotti.append(f["file"])
        return f

    def file(self, chiave: str) -> dict[str, Any] | None:
        if chiave not in self.salvati:
            return None
        nome, mime, contenuto = self.salvati[chiave]
        return {"file": chiave, "nome": nome, "dimensione": len(contenuto), "mime": mime}

    def esegui(self, op: Any, r: dict[str, Any]) -> Any:
        json.dumps(r)  # lo stato deve restare JSON
        esito = self.chiamante.esegui(op, r)
        self.chiamate.append((op.nome, r, esito.stato, esito.dati))
        return esito

    def salva(self) -> None:
        pass

    def procedura(self, codice: str) -> str:
        if (p := P.predefinite().get(codice)) is None:
            raise ErroreEsecuzione(f"La procedura «{codice}» non esiste")
        return p.sorgente

    def adesso(self) -> datetime:
        return datetime.now()


SBAGLIATA, DATI, SERVIZIO = "SBAGLIATA", "DATI", "SERVIZIO"


def giudica(ponte: PonteDiProva, errore: str) -> str:
    """Di chi è la colpa di un errore: della procedura, dei dati inventati o di un servizio che qui non c'è."""
    ultima = ponte.chiamate[-1] if ponte.chiamate else None
    if "non c'è niente fra cui scegliere" in errore or "tempo di attesa" in errore:
        return DATI
    if ultima is None or ultima[2] < 400:
        return SBAGLIATA  # espressione o istruzione
    stato, dati = ultima[2], ultima[3]
    dettaglio = dati.get("detail") if isinstance(dati, dict) else None
    if stato in (502, 503, 504) or re.search(r"non (è )?configurat|non raggiungibil|non risponde|servizio|archivio|cartella|montat|chiave_cifratura", str(dettaglio), re.IGNORECASE):
        return SERVIZIO
    if stato >= 500 or stato in (400, 405, 413, 415) or (stato == 404 and dettaglio in (None, "Risorsa non trovata")):
        return SBAGLIATA
    if stato == 422 and (isinstance(dettaglio, list) and any(isinstance(x, dict) and ("loc" in x) for x in dettaglio)
                         or re.search(r"mancant|corpo json|sconosciut|devono essere|deve essere un|obbligator", str(dettaglio), re.IGNORECASE)):  # fmt: skip
        return SBAGLIATA
    return DATI


def prova_procedura(app: Any, cliente: Any, sorgente: str, risposte: dict[str, str] | None = None, file: dict[str, str] | None = None,
                    scrivi: Any = lambda *_: None, massimo_pause: int = 300) -> tuple[str, str, PonteDiProva]:  # fmt: skip
    """(esito, errore, ponte): esegue una procedura rispondendo da solo."""
    ponte = PonteDiProva(app, cliente)
    vista, interno = nuova(sorgente)
    ora = [0.0]  # orologio finto: `attendi` non fa perdere tempo
    i = Interprete(vista, interno, ponte, orologio=lambda: ora[0], dormi=lambda s: None)
    visti = pause = 0
    chieste: dict[Any, int] = {}
    i.avanza()
    while True:
        for e in vista["eventi"][visti:]:
            scrivi(e)
        visti = len(vista["eventi"])
        json.dumps(interno)
        if vista["stato"] == IN_ATTESA:
            pause += 1
            if pause > massimo_pause:
                return DATI, "troppe domande: con risposte sempre uguali il giro non finisce", ponte
            r = vista["richiesta"]
            chi = (r["nome"], r["etichetta"], r["tipo"], interno["pila"][-1]["pc"])
            volta = chieste[chi] = chieste.get(chi, -1) + 1
            v = rispondi(r, risposte or {}, ponte, file or {}, volta)
            scrivi({"tipo": "domanda", "richiesta": r, "risposta": v})
            try:
                i.avanza(v, r["id"])
            except ErroreRisposta as e:
                return DATI, f"la risposta inventata a «{r['etichetta']}» non va bene ({e.messaggio}): usa --risposta {r['nome']}=…", ponte
        elif vista["stato"] == "in_corso":
            ora[0] += vista["attesa"] or 1
            i.avanza()
        else:
            break
    if vista["stato"] == ERRORE:
        q = interno["pila"][-1]
        passi = i.programma().passi
        if q["pc"] < len(passi) and passi[q["pc"]].op == "fallisci":
            return DATI, vista["errore"], ponte  # si ferma da sola, come previsto da chi l'ha scritta
        return giudica(ponte, vista["errore"]), vista["errore"], ponte
    return ("CONCLUSA" if vista["stato"] == CONCLUSA else vista["stato"].upper()), "", ponte


def _stampa(e: dict[str, Any]) -> None:
    t = e["tipo"]
    if t == "domanda":
        r = e["richiesta"]
        print(f"   ? [{r['tipo']}] {r.get('testo') or r['etichetta']}" + (f" ({len(r['opzioni'])} opzioni)" if "opzioni" in r else "")
              + ("".join(f"\n       - {x}" for x in r.get("dettagli") or []))
              + f"\n     → {r['opzioni'][e['risposta']]['etichetta'] if r['tipo'] == 'scelta' and isinstance(e['risposta'], int) else e['risposta']}")  # fmt: skip
    elif t == "tabella":
        print(f"   ▦ {e['titolo']}: {len(e['righe'])} righe  [{' | '.join(c['titolo'] for c in e['colonne'])}]")
        for riga in e["righe"][:3]:
            print("       " + " | ".join(str(riga[c["campo"]])[:40] for c in e["colonne"]))
        vuote = [c["titolo"] for c in e["colonne"] if e["righe"] and all(r[c["campo"]] in (None, "") for r in e["righe"])]
        if vuote:
            print(f"       ! colonne sempre vuote: {', '.join(vuote)} (campo sbagliato?)")
    elif t == "operazione":
        print(f"   {'✓' if e['esito'] == 'ok' else '✗'} {e['operazione']} ({e['metodo']}) {e['testo'][:300]}")
    elif t == "file":
        print(f"   ⇩ {e['nome']} ({e['dimensione']} byte)")
    elif t != "risposta":
        print(f"   {t}: {e.get('testo', e.get('pagina', ''))}")


def main() -> int:
    a = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    a.add_argument("procedure", nargs="*")
    a.add_argument("--tutte", action="store_true")
    a.add_argument("--risposta", action="append", default=[])
    a.add_argument("--file", action="append", default=[])
    a.add_argument("--muto", action="store_true")
    a.add_argument("--risposte-api", action="store_true", help="stampa l'inizio di ogni risposta dell'API (per scoprire i nomi dei campi)")
    o = a.parse_args()
    scelte: list[P.Predefinita] = list(P.predefinite().values()) if o.tutte else []
    for nome in o.procedure:
        if nome.endswith(".aura"):
            scelte += P.leggi_file(Path(nome))
        elif nome in P.predefinite():
            scelte.append(P.predefinite()[nome])
        else:
            print(f"Procedura «{nome}» non trovata")
            return 2
    if not scelte:
        a.print_help()
        return 2
    logging.disable(logging.CRITICAL if o.muto else logging.WARNING)
    risposte = dict(x.split("=", 1) for x in o.risposta)
    file = dict(x.split("=", 1) for x in o.file)
    conto: dict[str, int] = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(Path(d) / "CONTRATTI")  # mai l'archivio vero
        app = crea_app(Path(d))
        cliente = entra(app)
        for p in scelte:
            print(f"\n{p.procedura.codice} – {p.procedura.titolo}")
            esito, errore, ponte = prova_procedura(app, cliente, p.sorgente, risposte, file, (lambda *_: None) if o.muto else _stampa)
            if o.risposte_api:
                for nome, _, stato, dati in ponte.chiamate:
                    print(f"   · {nome} {stato}: {json.dumps(dati, ensure_ascii=False, default=str)[:1500]}")
            elif errore and ponte.chiamate and ponte.chiamate[-1][2] >= 400:
                print(f"   richiesta: {json.dumps(ponte.chiamate[-1][1], ensure_ascii=False, default=str)[:800]}")
            conto[esito] = conto.get(esito, 0) + 1
            print(f" = {esito}{': ' + errore if errore else ''}")
    print("\n" + ", ".join(f"{k} {v}" for k, v in sorted(conto.items())))
    return 1 if conto.get(SBAGLIATA) else 0


if __name__ == "__main__":
    sys.exit(main())
