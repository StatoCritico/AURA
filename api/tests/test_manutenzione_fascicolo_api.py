"""Manutenzione via HTTP (23/12/2026): documenti delle righe dei registri, stato per sede, fascicolo e nuovi impianti,
con le tabelle vere (mt_autorizzazioni, mt_nuovi_impianti) e due simulate (un impianto con le sue verifiche), registrate
prima di creare l'applicazione come farebbe un modulo di common/manutenzione.

    cd api/tests && python test_manutenzione_fascicolo_api.py
"""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from sqlalchemy import Date, String  # noqa: E402
from sqlalchemy.orm import Mapped, mapped_column  # noqa: E402

from common.manutenzione import nuovi_impianti as N  # noqa: E402
from common.manutenzione.base import Impianto, Tabella  # noqa: E402
from common.manutenzione.registri import REGISTRI  # noqa: E402
from common.nocobase.modelli import BaseNocobase, _fk, _i, _id, _Sistema  # noqa: E402


class ProvaImpianto(_Sistema, Impianto, BaseNocobase):
    __tablename__ = "mt_prova_impianti"
    id: Mapped[int] = _id()
    matricola: Mapped[str] = mapped_column(String(30), info=_i("Matricola"))
    prossima: Mapped[date | None] = mapped_column(Date, info=_i("Prossima verifica"))


class ProvaVerifica(_Sistema, BaseNocobase):
    __tablename__ = "mt_prova_verifiche"
    id: Mapped[int] = _id()
    impianto_id: Mapped[int] = _fk("mt_prova_impianti", "Impianto", nullable=False)
    data: Mapped[date] = mapped_column(Date, info=_i("Data"))
    esito: Mapped[str | None] = mapped_column(String(50), info=_i("Esito"))


for _t in (Tabella("mt_prova_impianti", ProvaImpianto, "manutenzione.ascensori", "ascensori", "Impianti di prova", lambda o: o.matricola, scadenza="prossima"),
           Tabella("mt_prova_verifiche", ProvaVerifica, "manutenzione.ascensori", "ascensori", "Verifiche di prova", lambda o: f"Verifica {o.esito or ''}", ordine="data")):  # fmt: skip
    REGISTRI.setdefault(_t.nome, _t)
_REGOLE = N.REGOLE
N.REGOLE = tuple(N.Regola(**{**r.__dict__, "registri": ("mt_prova_impianti",)}) if r.codice == "ascensore_comune" else r for r in _REGOLE)
N.PER_CODICE.update({r.codice: r for r in N.REGOLE})

from test_manutenzione_api import ENTE, BaseManutenzione, P  # noqa: E402

M = "/api/v1/manutenzione"
PDF = b"%PDF-1.4 prova"
OGGI = date.today()


def fra(giorni: int) -> str:
    return (OGGI + timedelta(days=giorni)).isoformat()


class Base(BaseManutenzione):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.archivio = Path(cls.cartella.name) / "archivio"
        cls.archivio.mkdir(exist_ok=True)

    def ambito(self, percorso, id_: int = 1):
        import asyncio

        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        async def scrivi():
            m = create_async_engine(self.url)
            async with m.begin() as c:
                await c.execute(text("UPDATE ambiti SET percorso_manutenzione = :p WHERE id = :i"), {"p": percorso, "i": id_})
            await m.dispose()

        asyncio.run(scrivi())

    def get(self, c, via, stato=200, **q):
        return self.ok(c.get(f"{M}{via}", base_url=ENTE, query_string=q), stato)

    def carica(self, c, tabella, riga, *file, stato=201, **campi):
        return self.ok(c.post(f"{M}/documenti", base_url=ENTE, data={
            "tabella": tabella, "riga_id": str(riga), **campi, "file": [(io.BytesIO(b), n) for n, b in file]}), stato)  # fmt: skip

    def autorizzazione(self, c, **campi):
        return self.crea(c, "mt_autorizzazioni", **{"sede_id": 9, "materia": "aua", "tipo": "AUA", "stato": "rilasciata", **campi})["id"]


class Documenti(Base):
    def test_giro_completo(self):
        c = self.entra()
        a = self.autorizzazione(c)
        self.ambito(None)
        r = self.get(c, "/documenti", tabella="mt_autorizzazioni", riga_id=a)
        self.assertEqual(r["documenti"], [])
        self.assertIn("Patrimonio → Ambiti", r["avviso"])
        # senza cartella dell'ambito, o con una che il server non vede, non si scrive da nessuna parte
        for percorso, testo in ((None, "Nessun file"), (r"\\server\condivisione\Nord", "percorso di rete")):
            self.ambito(percorso)
            e = self.carica(c, "mt_autorizzazioni", a, ("a.pdf", PDF), stato=409)
            self.assertIn(testo, e["detail"])
        self.assertEqual([p for p in self.archivio.rglob("*") if p.is_file()], [])
        self.ambito(r"MANUTENZIONE\Nord")
        r = self.carica(c, "mt_autorizzazioni", a, ("../../Atto n. 1.pdf", PDF), ("Atto n. 1.pdf", PDF + b"2"), tipo="autorizzazione",
                        data="15/03/2024", scadenza="2024-12-31")  # fmt: skip
        self.assertEqual(len(r["documenti"]), 2)
        d = {x["nome"]: x for x in r["documenti"]}
        self.assertEqual(set(d), {"20240315_autorizzazione_Atto n. 1.pdf", "20240315_autorizzazione_Atto n. 1_2.pdf"})
        x = d["20240315_autorizzazione_Atto n. 1.pdf"]
        self.assertRegex(x["percorso"], r"^MANUTENZIONE/Nord/AUA/1RAV ravenna/20240315_")
        self.assertTrue(x["presente"] and x["scaduto"])
        self.assertEqual((self.archivio / x["percorso"]).read_bytes(), PDF)
        # la regola delle cartelle e la cartella dell'ambito cambiano: i file già archiviati si trovano ancora
        self.ambito("ALTRA")
        with mock.patch("common.manutenzione.archivio.SUDDIVISIONE", "{tipo}/{sede}"):
            f = c.get(f"{M}/documenti/{x['id']}/file", base_url=ENTE, query_string={"in_linea": "1"})
            self.assertEqual((f.status_code, f.data, f.mimetype), (200, PDF, "application/pdf"))
            self.assertTrue(f.headers["Content-Disposition"].startswith("inline"))
            r = self.carica(c, "mt_autorizzazioni", a, ("c.pdf", PDF), tipo="ricevuta")
        self.assertTrue(any(y["percorso"].startswith("ALTRA/ricevuta/1RAV ravenna/") for y in r["documenti"]))
        # tipo e date si correggono; togliere non cancella il file
        r = self.ok(c.put(f"{M}/documenti/{x['id']}", base_url=ENTE, json={"tipo": "ricevuta", "scadenza": None}))
        self.assertEqual({y["id"]: (y["tipo"], y["scadenza"]) for y in r["documenti"]}[x["id"]], ("ricevuta", None))
        self.ok(c.put(f"{M}/documenti/{x['id']}", base_url=ENTE, json={"scadenza": "2020-01-01"}), 422)
        self.assertEqual(c.delete(f"{M}/documenti/{x['id']}", base_url=ENTE).status_code, 204)
        self.assertTrue((self.archivio / x["percorso"]).is_file())
        self.get(c, f"/documenti/{x['id']}/file", 404)
        self.assertEqual(len(self.get(c, "/documenti", tabella="mt_autorizzazioni", riga_id=a)["documenti"]), 2)
        # file sparito dal disco: si dice, non si inventa
        y = self.get(c, "/documenti", tabella="mt_autorizzazioni", riga_id=a)["documenti"][0]
        (self.archivio / y["percorso"]).unlink()
        self.assertFalse(next(z for z in self.get(c, "/documenti", tabella="mt_autorizzazioni", riga_id=a)["documenti"] if z["id"] == y["id"])["presente"])
        self.get(c, f"/documenti/{y['id']}/file", 404)

    def test_rifiuti(self):
        c = self.entra()
        a = self.autorizzazione(c)
        self.ambito("M")
        prima = sorted(self.archivio.rglob("*"))
        self.carica(c, "mt_autorizzazioni", a, ("a.pdf", PDF), ("b.exe", b"MZ"), stato=415)  # tutti o nessuno
        self.carica(c, "mt_autorizzazioni", a, ("a.pdf", b"<script>"), stato=415)
        self.carica(c, "mt_autorizzazioni", a, ("a.pdf", b"%PDF" + b"0" * (5 * 1024 * 1024)), stato=413)
        self.carica(c, "mt_autorizzazioni", a, ("a.pdf", PDF), tipo="boh", stato=422)
        self.carica(c, "mt_autorizzazioni", 99999, ("a.pdf", PDF), stato=404)
        self.carica(c, "sedi", 9, ("a.pdf", PDF), stato=422)
        self.assertEqual(sorted(self.archivio.rglob("*")), prima)
        self.ok(c.delete(f"{P}/mt_autorizzazioni/{a}", base_url=ENTE), 204)
        self.carica(c, "mt_autorizzazioni", a, ("a.pdf", PDF), stato=404)  # riga chiusa

    def test_riga_figlia_e_collegamento(self):
        c = self.entra()
        self.ambito("COLLEGA")
        i = self.crea(c, "mt_prova_impianti", sede_id=9, matricola="M1")["id"]
        v = self.crea(c, "mt_prova_verifiche", impianto_id=i, data="2025-02-28", esito="positivo")["id"]
        self.assertIn("/Ascensori/1RAV ravenna/2025", self.carica(c, "mt_prova_verifiche", v, ("v.pdf", PDF), data="2025-02-28")["documenti"][0]["percorso"])
        (self.archivio / "COLLEGA" / "Vecchi").mkdir(parents=True, exist_ok=True)
        (self.archivio / "COLLEGA" / "Vecchi" / "disegno.dwg").write_bytes(b"AC1032")
        s = self.get(c, "/documenti/sfoglia", tabella="mt_prova_verifiche", riga_id=v)
        self.assertIn("Vecchi", [x["nome"] for x in s["cartelle"]])
        s = self.get(c, "/documenti/sfoglia", tabella="mt_prova_verifiche", riga_id=v, cartella="Vecchi")
        corpo = {"tabella": "mt_prova_verifiche", "riga_id": v, "percorso": s["file"][0]["percorso"], "tipo": "progetto o disegno"}
        n = len([p for p in self.archivio.rglob("*") if p.is_file()])
        r = self.ok(c.post(f"{M}/documenti/collega", base_url=ENTE, json=corpo), 201)
        self.assertEqual(next(x for x in r["documenti"] if x["collegato"])["percorso"], "COLLEGA/Vecchi/disegno.dwg")
        self.assertEqual(len([p for p in self.archivio.rglob("*") if p.is_file()]), n)  # non copiato
        self.ok(c.post(f"{M}/documenti/collega", base_url=ENTE, json=corpo), 409)
        for p in ("../prova.db", "../../prova.db", "/etc/passwd", ""):
            self.ok(c.post(f"{M}/documenti/collega", base_url=ENTE, json={**corpo, "percorso": p}), 422)
        self.get(c, "/documenti/sfoglia", 422, tabella="mt_prova_verifiche", riga_id=v, cartella="../..")


class Stato(Base):
    def test_colori(self):
        c = self.entra()
        self.assertNotIn("50", self.get(c, "/stato")["sedi"])  # nessun dato: grigio
        self.assertEqual(self.get(c, "/stato/50")["stato"], "grigio")
        i = self.crea(c, "mt_prova_impianti", sede_id=50, matricola="S1")["id"]
        s = self.get(c, "/stato")["sedi"]["50"]
        self.assertEqual((s["stato"], s["senza_data"]), ("grigio", 1))  # solo righe senza data: mai verde
        a = self.autorizzazione(c, sede_id=50, scadenza=fra(181))
        s = self.get(c, "/stato")["sedi"]["50"]
        self.assertEqual((s["stato"], s["ok"], s["senza_data"]), ("grigio", 1, 1))  # una riga senza data: non è verde
        self.ok(c.patch(f"{P}/mt_autorizzazioni/{a}", base_url=ENTE, json={"scadenza": fra(180)}))
        self.assertEqual(self.get(c, "/stato")["sedi"]["50"]["stato"], "giallo")
        self.ok(c.patch(f"{P}/mt_prova_impianti/{i}", base_url=ENTE, json={"prossima": fra(0)}))
        self.assertEqual(self.get(c, "/stato")["sedi"]["50"]["stato"], "giallo")  # scade oggi: non è scaduta
        self.ok(c.patch(f"{P}/mt_prova_impianti/{i}", base_url=ENTE, json={"prossima": fra(-1)}))
        s = self.get(c, "/stato")["sedi"]["50"]
        self.assertEqual((s["stato"], s["scadute"], s["prossima"]), ("rosso", 1, fra(-1)))
        d = self.get(c, "/stato/50")
        self.assertEqual([(m["materia"], m["stato"]) for m in d["materie"]], [("aua", "giallo"), ("ascensori", "rosso")])  # materia della riga
        self.assertEqual(d["materie"][1]["righe"][0], {
            "tabella": "mt_prova_impianti", "registro": "Impianti di prova", "scheda": "manutenzione.ascensori", "id": i, "etichetta": "S1",
            "esito": "scaduta", "manca": None, "scadenza": fra(-1), "giorni": -1})  # fmt: skip
        # dismesso, cessata ed eliminata non contano
        self.ok(c.patch(f"{P}/mt_prova_impianti/{i}", base_url=ENTE, json={"stato": "dismesso"}))
        self.assertEqual(self.get(c, "/stato")["sedi"]["50"]["stato"], "giallo")
        self.ok(c.delete(f"{P}/mt_autorizzazioni/{a}", base_url=ENTE), 204)
        self.assertNotIn("50", self.get(c, "/stato")["sedi"])

    def test_una_lettura_per_tabella(self):
        from sqlalchemy import event
        from sqlalchemy.engine import Engine

        c = self.entra()
        for s in (9, 50, 100):
            self.autorizzazione(c, sede_id=s, scadenza=fra(10))
        letture = []
        conta = lambda *a: letture.append(a[2])  # noqa: E731
        event.listen(Engine, "before_cursor_execute", conta)
        try:
            self.get(c, "/stato")
        finally:
            event.remove(Engine, "before_cursor_execute", conta)
        self.assertEqual(sum("FROM mt_autorizzazioni" in q for q in letture), 1)


class Permessi(Base):
    voci = ("manutenzione.autorizzazioni", "manutenzione.fascicolo")

    def test_solo_cio_che_si_vede(self):
        import asyncio

        from sqlalchemy import update
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

        from common.models import GruppoVoce

        async def scrivi():
            m = create_async_engine(self.url)
            async with AsyncSession(m) as s:
                await s.execute(update(GruppoVoce).where(GruppoVoce.voce.in_(("manutenzione.ascensori", "manutenzione.nuovi_impianti")))
                                .values(permesso="inattivo"))  # fmt: skip
                i = ProvaImpianto(sede_id=9, matricola="NASCOSTA", stato="in esercizio", prossima=OGGI - timedelta(days=5))
                s.add(i)
                await s.flush()
                n = i.id
                await s.commit()
            await m.dispose()
            return n

        i = asyncio.run(scrivi())
        c = self.entra()
        a = self.autorizzazione(c, scadenza=fra(400))
        self.ambito("M")
        s = self.get(c, "/stato")
        self.assertEqual((s["sedi"]["9"]["stato"], s["tutte"]), ("verde", False))
        self.assertNotIn("NASCOSTA", json.dumps(self.get(c, "/stato/9")))
        f = self.get(c, "/fascicolo", sede_id=9)
        self.assertNotIn("NASCOSTA", json.dumps(f))
        self.assertIn("Impianti di prova", f["nascosti"])
        self.get(c, "/documenti", 403, tabella="mt_prova_impianti", riga_id=i)
        self.carica(c, "mt_prova_impianti", i, ("a.pdf", PDF), stato=403)
        self.get(c, "/nuovi-impianti", 403)
        self.carica(c, "mt_autorizzazioni", a, ("a.pdf", PDF))


class FascicoloSede(Base):
    def test_riepilogo_e_zip(self):
        from openpyxl import load_workbook

        c = self.entra()
        self.ambito("FASCICOLO")
        a = self.autorizzazione(c, scadenza=fra(-3), oggetto="=1+1", atto="n. 7")
        i = self.crea(c, "mt_prova_impianti", sede_id=9, matricola="F1", prossima=fra(900))["id"]
        for g, e in (("2020-02-29", "vecchia"), ("2024-02-29", "nuova")):
            v = self.crea(c, "mt_prova_verifiche", impianto_id=i, data=g, esito=e)["id"]
        self.carica(c, "mt_prova_verifiche", v, ("verbale.pdf", PDF), tipo="verbale di verifica", data="2024-02-29")
        self.carica(c, "mt_autorizzazioni", a, ("titolo.pdf", PDF + b"x"), tipo="autorizzazione")
        r = self.carica(c, "mt_autorizzazioni", a, ("sparito.pdf", PDF + b"y"), tipo="ricevuta")
        sparito = next(d for d in r["documenti"] if "sparito" in d["nome"])
        (self.archivio / sparito["percorso"]).unlink()
        self.crea(c, "mt_prova_impianti", sede_id=50, matricola="ALTRASEDE")
        f = self.get(c, "/fascicolo", sede_id=9)
        voci = {v["etichetta"]: v for m in f["materie"] for v in m["voci"]}
        self.assertEqual(voci["F1"]["ultima"], {"data": "2024-02-29", "etichetta": "Verifica nuova"})
        self.assertTrue(voci["F1"]["senza_documento"] and voci["Verifica vecchia"]["senza_documento"])
        self.assertFalse(voci["Verifica nuova"]["senza_documento"])
        self.assertEqual(voci["Verifica nuova"]["di"], "F1")
        self.assertNotIn("ALTRASEDE", json.dumps(f))
        self.assertEqual((f["scadute"], f["mancanti"], f["documenti"]), (1, 1, 3))
        solo = self.get(c, "/fascicolo", sede_id=9, materie="ascensori")
        self.assertEqual([m["materia"] for m in solo["materie"]], ["ascensori"])
        self.get(c, "/fascicolo", 422, sede_id=9, materie="boh")
        self.get(c, "/fascicolo", 404, sede_id=987654)

        from common.documenti import DocumentiClient, DocumentiError

        with mock.patch.object(DocumentiClient, "converti", mock.AsyncMock(side_effect=DocumentiError("spento"))):
            z = c.get(f"{M}/fascicolo/zip", base_url=ENTE, query_string={"sede_id": 9})
        self.addCleanup(z.close)
        self.assertEqual(z.status_code, 200, z.data[:300])
        with zipfile.ZipFile(io.BytesIO(z.data)) as arch:
            nomi = arch.namelist()
            self.assertIn("Riepilogo.html", nomi)
            self.assertNotIn("Riepilogo.pdf", nomi)  # convertitore spento: resta l'HTML
            self.assertEqual(sum(n.startswith("Ascensori/Verifiche di prova/") for n in nomi), 1)
            self.assertFalse(any("sparito" in n for n in nomi))
            pagina = arch.read("Riepilogo.html").decode()
            self.assertIn("FILE MANCANTE", pagina)
            self.assertIn("SENZA DOCUMENTO", pagina)
            wb = load_workbook(io.BytesIO(arch.read("Indice.xlsx")))
        righe = [[x.value for x in r] for r in wb["Indice"].iter_rows(min_row=4)]
        self.assertTrue(any("FILE MANCANTE" in str(r[13]) for r in righe))
        self.assertTrue(any(r[13] in nomi for r in righe))
        self.assertTrue(any(r[9] == "SENZA DOCUMENTO" for r in righe))
        self.assertTrue({"Autorizzazioni e pratiche"[:28], "Impianti di prova", "Verifiche di prova"} <= set(wb.sheetnames))
        self.assertFalse([1 for f_ in wb for r in f_.iter_rows() for x in r if x.data_type == "f"])  # nessuna formula dai testi
        with mock.patch.object(DocumentiClient, "converti", mock.AsyncMock(return_value=b"%PDF")):
            z = c.get(f"{M}/fascicolo/zip", base_url=ENTE, query_string={"sede_id": 9, "materie": "ascensori"})
        with zipfile.ZipFile(io.BytesIO(z.data)) as arch:
            self.assertIn("Riepilogo.pdf", arch.namelist())
            self.assertFalse(any(n.startswith("AUA") for n in arch.namelist()))
        with mock.patch("common.manutenzione.fascicolo.max_byte", return_value=10):
            self.assertTrue(self.get(c, "/fascicolo", sede_id=9)["troppo_grande"])
            self.get(c, "/fascicolo/zip", 413, sede_id=9)


class NuoviImpianti(Base):
    def nuovo(self, c, stato=201, **dati):
        return self.ok(c.post(f"{M}/nuovi-impianti", base_url=ENTE, json={"sede_id": 9, "tipo": "ascensore", **dati}), stato)

    def test_dal_contratto_alla_riga(self):
        c = self.entra()
        contratto = self.get(c, "/nuovi-impianti/contratti")["contratti"][0]["id"]
        p = self.ok(c.post(f"{M}/nuovi-impianti/proposta", base_url=ENTE, json={"tipo": "ascensore"}))["adempimenti"]
        self.assertTrue(all(x["termine"] is None for x in p))
        r = self.nuovo(c, contratto_id=contratto, descrizione="ZX 9", data_conformita="2026-01-01", data_fine_lavori="2025-12-01", data_esercizio="2026-02-01",
                       adempimenti=[{"regola": "dico", "stato": "fatto", "fatto_il": "2025-12-02"},
                                    {"regola": "dico_sportello", "stato": "non dovuto", "motivo": "edificio nuovo"}])  # fmt: skip
        ade = {a["regola"]: a for a in r["adempimenti"]}
        self.assertEqual((ade["dico"]["stato"], ade["dico_sportello"]["motivo"]), ("fatto", "edificio nuovo"))
        self.assertEqual((ade["ascensore_comune"]["stato"], ade["ascensore_comune"]["termine"]), ("da fare", "2026-03-02"))
        self.assertEqual(r["contratto"]["id"], contratto)
        self.assertEqual(r["aperti"], len(ade) - 2)
        self.assertEqual(self.get(c, "/nuovi-impianti", contratto_id=contratto)["aperti"], r["aperti"])
        self.assertEqual(self.get(c, "/nuovi-impianti", contratto_id=contratto + 1)["impianti"], [])
        # «non dovuto» senza motivo: niente a metà
        n = self.get(c, "/nuovi-impianti")["totale"]
        self.nuovo(c, stato=409, adempimenti=[{"regola": "dico", "stato": "non dovuto"}])
        self.assertEqual(self.get(c, "/nuovi-impianti")["totale"], n)
        self.nuovo(c, stato=422, tipo="astronave")
        self.nuovo(c, stato=404, contratto_id=987654)
        # la data corretta sposta i termini calcolati, non quelli scritti a mano né quelli chiusi
        self.ok(c.patch(f"{P}/mt_adempimenti/{ade['ascensore_verifica']['id']}", base_url=ENTE, json={"termine": "2026-06-30"}))
        self.ok(c.patch(f"{P}/mt_nuovi_impianti/{r['id']}", base_url=ENTE, json={"data_conformita": "2026-01-11", "data_esercizio": "2026-03-01", "sede_id": 50}))
        dopo = {a["regola"]: a for a in self.get(c, "/nuovi-impianti", contratto_id=contratto)["impianti"][0]["adempimenti"]}
        self.assertEqual((dopo["ascensore_comune"]["termine"], dopo["ascensore_verifica"]["termine"]), ("2026-03-12", "2026-06-30"))
        self.assertEqual({a["sede_id"] for a in dopo.values()}, {50})
        # riga del registro precompilata; quella obbligatoria che manca si chiede
        via = f"/nuovi-impianti/adempimenti/{ade['ascensore_comune']['id']}/riga"
        pre = self.get(c, via)
        self.assertEqual((pre["tabella"], pre["valori"]["sede_id"], pre["valori"]["descrizione"]), ("mt_prova_impianti", 50, "ZX 9"))
        self.assertEqual(pre["mancano"], ["matricola"])
        self.ok(c.post(M + via, base_url=ENTE, json={}), 422)
        creato = self.ok(c.post(M + via, base_url=ENTE, json={"campi": {"matricola": "ABC"}}), 201)
        a = next(x for x in creato["adempimenti"] if x["regola"] == "ascensore_comune")
        self.assertEqual((a["registro"], a["stato"]), ("mt_prova_impianti", "da fare"))
        self.assertEqual(self.ok(c.get(f"{P}/mt_prova_impianti/{a['riga_id']}", base_url=ENTE))["riga"]["matricola"], "ABC")
        self.get(c, via, 409)  # la riga c'è già
        self.ok(c.delete(f"{P}/mt_prova_impianti/{a['riga_id']}", base_url=ENTE), 204)
        self.assertEqual(self.get(c, via)["tabella"], "mt_prova_impianti")  # eliminata: si può rifare
        altra = self.crea(c, "mt_prova_impianti", sede_id=9, matricola="ALTROVE")["id"]
        self.ok(c.post(M + via, base_url=ENTE, json={"riga_id": altra}), 409)
        self.get(c, f"/nuovi-impianti/adempimenti/{ade['dico']['id']}/riga", 409)  # senza registro

    def test_stato_e_chiusura(self):
        c = self.entra()
        r = self.nuovo(c, sede_id=100, tipo="pozzo", data_fine_lavori=fra(-60), profondita_m=12)
        self.assertEqual({a["regola"] for a in r["adempimenti"]}, {"pozzo_concessione", "pozzo_relazione"})
        self.assertEqual(self.get(c, "/stato")["sedi"]["100"]["stato"], "rosso")
        self.assertEqual(self.get(c, "/stato/100")["materie"][0]["materia"], "scarichi")
        for a in r["adempimenti"]:
            x = self.ok(c.patch(f"{P}/mt_adempimenti/{a['id']}", base_url=ENTE, json={"stato": "fatto"}))
            self.assertEqual(x["fatto_il"], OGGI.isoformat())
        self.assertNotIn("100", self.get(c, "/stato")["sedi"])
        x = self.ok(c.patch(f"{P}/mt_adempimenti/{a['id']}", base_url=ENTE, json={"stato": "da fare"}))  # riaperto
        self.assertIsNone(x["fatto_il"])
        self.assertEqual(self.get(c, "/stato")["sedi"]["100"]["scadute"], 1)
        self.ok(c.delete(f"{P}/mt_nuovi_impianti/{r['id']}", base_url=ENTE), 204)  # con l'intervento si chiudono gli adempimenti
        self.assertNotIn("100", self.get(c, "/stato")["sedi"])
        self.ok(c.patch(f"{P}/mt_adempimenti/{a['id']}", base_url=ENTE, json={"stato": "fatto"}), 409)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONWARNINGS", "ignore")
    unittest.main()
