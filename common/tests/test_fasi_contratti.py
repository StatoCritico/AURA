"""AURA – fasi dei contratti v06 (common/fasi_contratti.py):
- il file di lavoro progettazione/fasi/fasi_contratti_v06.xlsx, l'elenco FASI_V06 e la migrazione
  deploy/k8s/sql/0108_fasi_v06.sql coincidono (se si cambia il file senza una nuova migrazione, il test
  lo segnala); senza openpyxl il confronto con il file si salta;
- corrispondenza v04 -> v06, gruppi (Affidamento 00-29, Progettazione 30-39, Esecuzione 40-60...),
  riconoscimento delle cartelle con i nomi v04, v05, v06 e con le parole chiave;
- facoltativo: la migrazione su un MySQL vero, se AURA_TEST_MYSQL indica il comando del client
  (es. "mysql -h 127.0.0.1 -uroot -proot"): crea un database di prova, lo riempie con le fasi v04,
  esegue 0108 due volte e controlla atti, modelli e conteggi.

    python -m unittest common.tests.test_fasi_contratti
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from common import atti_aura as aa
from common import fasi_contratti as F

FILE = RADICE / "progettazione" / "fasi" / "fasi_contratti_v06.xlsx"
SQL = RADICE / "deploy" / "k8s" / "sql" / "0108_fasi_v06.sql"
SQL_V04 = RADICE / "deploy" / "k8s" / "sql" / "0063_fasi_v04.sql"

try:
    import openpyxl
except ImportError:  # la CI può non averlo: il confronto con il file si salta
    openpyxl = None


def _sql_stringa(testo: str | None) -> str:
    if testo is None:
        return "NULL"
    return "'" + testo.replace("\\", "\\\\").replace("'", "\\'") + "'"


@unittest.skipIf(openpyxl is None, "openpyxl non installato")
class FileExcel(unittest.TestCase):
    """Il foglio Fasi_v06 e il foglio Corrispondenza del file coincidono con FASI_V06 e CORRISPONDENZA."""

    @classmethod
    def setUpClass(cls):
        libro = openpyxl.load_workbook(FILE, read_only=True)
        cls.righe = [r for r in libro["Fasi_v06"].iter_rows(min_row=2, values_only=True) if r[0] is not None]
        cls.corrispondenza = [r for r in libro["Corrispondenza"].iter_rows(min_row=2, values_only=True) if r[0]]
        cls.intestazione = next(libro["Fasi_v06"].iter_rows(max_row=1, values_only=True))

    def test_colonne(self):
        self.assertEqual(list(self.intestazione[:9]), [
            "Codice", "Nome cartella", "Blocco", "Contenuto", "Codice v04", "Fase Bitrix (Lavori)",
            "Fase Bitrix (Servizi)", "Parole chiave riconosciute nei nomi attuali", "Codice v05"])  # fmt: skip

    def test_fasi_come_nel_file(self):
        dal_file = []
        for codice, cartella, blocco, contenuto, v04, lavori, servizi, parole, v05, *_ in self.righe:
            if not str(codice).isdigit() or cartella == "(libero)":
                continue  # note in fondo, _Lavoro (LV) e codici liberi: non sono fasi
            codice = str(codice).zfill(2)
            dal_file.append(F.FaseV06(codice, cartella, contenuto, parole, lavori, servizi,
                                      None if v04 in (None, "—") else v04, None if v05 in (None, "—") else v05))
            # il blocco del file è il gruppo del codice
            self.assertEqual(blocco.split()[0].lower(), F.gruppo(codice), codice)
            self.assertTrue(cartella.startswith(codice + "_"), cartella)
        self.assertEqual(dal_file, F.FASI_V06)

    def test_codici_liberi_e_lavoro(self):
        liberi = {str(r[0]).zfill(2) for r in self.righe if r[1] == "(libero)"}
        self.assertFalse(liberi & set(F.PER_CODICE))
        self.assertIn("LV", [r[0] for r in self.righe])
        self.assertEqual(F.CARTELLA_LAVORO, next(r[1] for r in self.righe if r[0] == "LV"))

    def test_corrispondenza_come_nel_file(self):
        self.assertEqual([tuple(r[:3]) for r in self.corrispondenza], F.CORRISPONDENZA)


class Elenco(unittest.TestCase):
    def test_numeri(self):
        self.assertEqual(len(F.FASI_V06), 52)
        self.assertEqual(len(F.CORRISPONDENZA), 39)  # tutte le fasi v04
        self.assertEqual(len({f.codice for f in F.FASI_V06}), 52)
        conteggi = {}
        for f in F.FASI_V06:
            conteggi[F.gruppo(f.codice)] = conteggi.get(F.gruppo(f.codice), 0) + 1
        self.assertEqual(conteggi, {"affidamento": 21, "progettazione": 7, "esecuzione": 18, "chiusura": 5, "archivio": 1})

    def test_progettazione(self):
        self.assertEqual([f.cartella for f in F.FASI_V06 if F.gruppo(f.codice) == "progettazione"],
                         ["31_DOCFAP", "32_DIP", "33_PFTE", "34_Esecutivo", "35_Verifica", "36_Validazione", "37_Pareri"])

    def test_corrispondenza_v04_completa_e_univoca(self):
        v04 = {f"{c}_{n}" for c, n, _d in aa.FASI_V04}
        self.assertEqual({a for a, _b, _c in F.CORRISPONDENZA}, v04)
        destinazioni = [c for _a, _b, c in F.CORRISPONDENZA]
        self.assertEqual(len(set(destinazioni)), 39)  # nessuna fase v06 riceve due fasi v04
        self.assertTrue(set(destinazioni) <= {f.cartella for f in F.FASI_V06})
        self.assertEqual(F.codice_da_v04("09"), "23")
        self.assertEqual(F.codice_da_v04("21"), "33")
        self.assertEqual(F.codice_da_v04("45"), "49")
        self.assertIsNone(F.codice_da_v04("08"))

    def test_v05_nel_file(self):
        for _v04, v05, v06 in F.CORRISPONDENZA:
            self.assertEqual(F.PER_CODICE[v06[:2]].codice_v05, v05[:2], v06)

    def test_nomi(self):
        busta = F.PER_CODICE["12"]
        self.assertEqual((busta.nome, busta.descrizione[:5], busta.ordine), ("Busta Amm", "Busta", 120))
        for f in F.FASI_V06:
            self.assertEqual(aa.sottocartella_fase(f.codice, f.nome), f.cartella)


class Gruppi(unittest.TestCase):
    def test_intervalli_00_99(self):
        numeri = [n for da, a, *_ in F.GRUPPI for n in range(da, a + 1)]
        self.assertEqual(numeri, list(range(100)))
        self.assertEqual([(da, a, k) for da, a, k, *_ in F.GRUPPI], [
            (0, 29, "affidamento"), (30, 39, "progettazione"), (40, 60, "esecuzione"),
            (61, 90, "altre"), (91, 98, "chiusura"), (99, 99, "archivio")])  # fmt: skip

    def test_regole_di_eliminazione(self):
        amm = aa.AmbitoAtti(aa.AMBITO_TUTTI, "AMMINISTRATIVI")
        rup = aa.AmbitoAtti(aa.AMBITO_RUP, "RUP", rup_email="r@x.it")
        for codice, affidamento in (("00", True), ("23", True), ("29", True), ("31", False), ("33", False),
                                    ("40", False), ("48", False), ("91", False), ("99", False)):  # fmt: skip
            g = aa.gruppo_fase(codice)
            self.assertEqual(aa.puo_eliminare(amm, autore=False, del_rup=False, gruppo=g), affidamento, codice)
            self.assertEqual(aa.puo_eliminare(rup, autore=False, del_rup=True, gruppo=g), not affidamento, codice)


class Riconoscimento(unittest.TestCase):
    def test_nomi_v04(self):
        for v04, _v05, v06 in F.CORRISPONDENZA:
            self.assertEqual(F.fase_da_cartella(v04), v06[:2], v04)
        self.assertEqual(F.riconosci_cartella("09_Atto"), F.Riconoscimento("23", "v04"))
        self.assertEqual(F.fase_da_cartella("10_AccessoAtti"), "26")
        self.assertEqual(F.fase_da_cartella("45_contab"), "49")  # maiuscole indifferenti

    def test_nomi_v05_e_v06(self):
        for f in F.FASI_V06:
            self.assertEqual(F.riconosci_cartella(f.cartella), F.Riconoscimento(f.codice, "v06"))
        self.assertEqual(F.riconosci_cartella("39_PFTE"), F.Riconoscimento("33", "v05"))
        self.assertEqual(F.fase_da_cartella("31_Professionisti"), "40")  # v05; 31 v06 è DOCFAP
        self.assertEqual(F.fase_da_cartella("47_Contab"), "49")  # v05; 47 v06 è Consegna

    def test_nessun_nome_ambiguo(self):
        """Un nome di cartella di una versione non è anche il nome di un'altra fase in un'altra versione."""
        visti: dict[str, str] = {}
        for tabella in (F._V06, F._V05, F._V04):
            for nome, codice in tabella.items():
                self.assertEqual(visti.setdefault(nome, codice), codice, nome)

    def test_parole_chiave(self):
        casi = {
            "Contabilità": "49", "SAL 3": "49", "Offerta tecnica": "13", "Offerte": "14", "DURC": "20",
            "Determina a contrarre": "05", "Determina di affidamento": "23", "Verbali di gara": "18",
            "Busta amm.": "12", "Z_ARCHIVIO": "99", "Consegna finale": "97", "Consegna lavori": "47",
            "DOCFAP": "31", "DIP": "32", "Pratica VVF": "57", "CIG e CUP": "09",
        }  # fmt: skip
        for nome, codice in casi.items():
            r = F.riconosci_cartella(nome)
            self.assertIsNotNone(r, nome)
            self.assertEqual((r.codice, r.modo), (codice, "parole"), nome)

    def test_parole_corte_solo_intere(self):
        self.assertNotEqual(F.fase_da_cartella("SALDO"), "49")  # SAL solo come parola intera
        self.assertIsNone(F.fase_da_cartella("Varie"))

    def test_non_fasi(self):
        for nome in ("_Lavoro", "_Lavoro2", "Z_LAVORO", "lavoro", "AQ03CA08_Blocco4Aule", "25L07_DV_Caldaia",
                     ".nascosta", ""):  # fmt: skip
            self.assertIsNone(F.riconosci_cartella(nome), nome)


class Migrazione(unittest.TestCase):
    """Il testo di 0108 contiene le fasi e la corrispondenza dell'elenco."""

    @classmethod
    def setUpClass(cls):
        cls.sql = SQL.read_text(encoding="utf-8")

    def test_fasi_v06(self):
        righe = re.findall(r"SELECT ('\d\d')(?: AS codice)?, ('(?:[^'\\]|\\.)*')(?: AS nome)?, "
                           r"('(?:[^'\\]|\\.)*')(?: AS cartella)?, (\d+)(?: AS ordine)?,\s*"
                           r"('(?:[^'\\]|\\.)*')(?: AS descrizione)?,\s*"
                           r"(NULL|'(?:[^'\\]|\\.)*')(?: AS parole_chiave)?, (NULL|'(?:[^'\\]|\\.)*')(?: AS bitrix_lavori)?, "
                           r"(NULL|'(?:[^'\\]|\\.)*')", self.sql)  # fmt: skip
        attese = [(_sql_stringa(f.codice), _sql_stringa(f.nome), _sql_stringa(f.cartella), str(f.ordine),
                   _sql_stringa(f.descrizione), _sql_stringa(f.parole), _sql_stringa(f.bitrix_lavori),
                   _sql_stringa(f.bitrix_servizi)) for f in F.FASI_V06]  # fmt: skip
        self.assertEqual(righe, attese)

    def test_corrispondenza(self):
        coppie = re.findall(r"SELECT '(\d\d_\w+)'(?: AS cartella_v04)?, '(\d\d_\w+)'", self.sql)
        self.assertEqual(coppie, [(a, c) for a, _b, c in F.CORRISPONDENZA])

    def test_rieseguibile(self):
        self.assertIn("DROP TABLE IF EXISTS tmp_fasi_v06;", self.sql)
        self.assertIn("ON DUPLICATE KEY UPDATE", self.sql)
        self.assertNotIn("DELETE FROM fasi", self.sql)  # le fasi non si cancellano (tranne i doppioni 2b)


MYSQL = os.environ.get("AURA_TEST_MYSQL", "").strip()


@unittest.skipUnless(MYSQL, "AURA_TEST_MYSQL non indicato (comando del client MySQL 8)")
class MigrazioneMySql(unittest.TestCase):
    """0108 su MySQL 8: fasi v04 di 0063 con atti e modelli, poi 0108 due volte."""

    @classmethod
    def setUpClass(cls):
        cls.db = "aura_prova_fasi_" + uuid.uuid4().hex[:8]
        cls._sql(f"CREATE DATABASE {cls.db} CHARACTER SET utf8mb4", db=None)
        cls._sql("""
            CREATE TABLE enti (id CHAR(36) PRIMARY KEY);
            CREATE TABLE bozze (id CHAR(36) PRIMARY KEY, fase_id CHAR(36) NULL);
            CREATE TABLE modelli_atto (id CHAR(36) PRIMARY KEY, ente_id CHAR(36) NOT NULL,
                                       definizione_json JSON NOT NULL, sorgente LONGTEXT NOT NULL);
            CREATE TABLE fasi (
                id CHAR(36) PRIMARY KEY, ente_id CHAR(36) NOT NULL, codice CHAR(2) NOT NULL,
                nome VARCHAR(150) NOT NULL, nome_sottocartella VARCHAR(200) NOT NULL, descrizione TEXT,
                ordine INT NOT NULL DEFAULT 0, attiva TINYINT(1) NOT NULL DEFAULT 1,
                provvisoria TINYINT(1) NOT NULL DEFAULT 0, UNIQUE KEY uq_fasi_codice (ente_id, codice));
            INSERT INTO enti VALUES ('e1'), ('e2');
        """)
        cls._sql(SQL_V04.read_text(encoding="utf-8"))
        cls._sql(r"""
            INSERT INTO fasi (id, ente_id, codice, nome, nome_sottocartella, ordine, attiva, provvisoria) VALUES
              ('vecchia', 'e1', '12', 'Vecchia', '12 Vecchia', 120, 0, 1),
              ('mia', 'e1', '35', 'Mia', '35_Mia', 350, 1, 0),
              ('libera', 'e1', '70', 'Altra', '70_Altra', 700, 1, 0);
            INSERT INTO bozze (id, fase_id) SELECT CONCAT('b', f.nome_sottocartella), f.id FROM fasi f WHERE f.ente_id = 'e1';
            INSERT INTO modelli_atto VALUES
              ('m1', 'e1', '{"classificazione": {"fasi": ["09", "45", "01"]}}',
               'codice: M1\nclassificazione:\n  fasi: ["09", "45", "01"]   # 09_Atto\nfasi:\n  - numero: 1\n'),
              ('m2', 'e1', '{"codice": "M2"}', 'codice: M2\n');
        """)
        cls._sql(SQL.read_text(encoding="utf-8"))
        cls.dopo_uno = cls._righe("SELECT b.id, f.codice, f.nome_sottocartella, f.attiva FROM bozze b "
                                  "JOIN fasi f ON f.id = b.fase_id ORDER BY b.id")  # fmt: skip
        cls._sql(SQL.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls._sql(f"DROP DATABASE IF EXISTS {cls.db}", db=None)

    @classmethod
    def _sql(cls, testo: str, db: str | None = "") -> str:
        comando = shlex.split(MYSQL) + ["--default-character-set=utf8mb4", "-N", "-B"]
        if db is not None:
            comando.append(db or cls.db)
        r = subprocess.run(comando, input=testo, capture_output=True, text=True, timeout=300)
        if r.returncode:
            raise AssertionError(r.stderr)
        return r.stdout

    @classmethod
    def _righe(cls, query: str) -> list[list[str]]:
        return [riga.split("\t") for riga in cls._sql(query).splitlines()]

    def test_atti_seguono_la_fase(self):
        dopo = {r[0]: r[1:] for r in self.dopo_uno}
        for v04, _v05, v06 in F.CORRISPONDENZA:
            self.assertEqual(dopo["b" + v04], [v06[:2], v06, "1"], v04)
        self.assertEqual(dopo["b12 Vecchia"], ["L2", "12 Vecchia", "0"])  # su un codice v06: spostata e disattivata
        self.assertEqual(dopo["b35_Mia"], ["N5", "35_Mia", "0"])
        self.assertEqual(dopo["b70_Altra"], ["70", "70_Altra", "1"])  # codice libero: resta com'è

    def test_rieseguibile(self):
        ora = self._righe("SELECT b.id, f.codice, f.nome_sottocartella, f.attiva FROM bozze b "
                          "JOIN fasi f ON f.id = b.fase_id ORDER BY b.id")  # fmt: skip
        self.assertEqual(ora, self.dopo_uno)
        self.assertEqual(self._righe("SHOW TABLES LIKE 'tmp%'"), [])

    def test_conteggi(self):
        for ente, attive in (("e1", 53), ("e2", 52)):
            self.assertEqual(self._righe(f"SELECT COUNT(*) FROM fasi WHERE ente_id = '{ente}' AND attiva = 1"), [[str(attive)]])
        codici = [r[0] for r in self._righe("SELECT codice FROM fasi WHERE ente_id = 'e2' ORDER BY codice")]
        self.assertEqual(codici, [f.codice for f in F.FASI_V06])
        riga = self._righe("SELECT nome, parole_chiave, bitrix_lavori FROM fasi WHERE ente_id = 'e2' AND codice = '47'")
        self.assertEqual(riga, [["Consegna", "CONSEGNA, AVVIO", "Consegna lavori"]])

    def test_modelli(self):
        definizione, sorgente = self._righe("SELECT definizione_json, sorgente FROM modelli_atto WHERE id = 'm1'")[0]
        self.assertEqual(definizione, '{"classificazione": {"fasi": ["23", "49", "01"]}}')
        self.assertIn('fasi: ["23", "49", "01"]  # fasi v06', sorgente.replace("\\n", "\n"))
        self.assertEqual(self._righe("SELECT definizione_json FROM modelli_atto WHERE id = 'm2'"), [['{"codice": "M2"}']])


if __name__ == "__main__":
    unittest.main()
