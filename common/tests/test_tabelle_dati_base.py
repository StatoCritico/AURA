"""AURA – migrazione 0029: tabelle dei dati dell'ufficio tecnico per le installazioni nuove
(deploy/k8s/sql/0029_tabelle_dati_base.sql).

- ogni tabella dei modelli (common/dati_ente/modelli.py, MODELLI) più `tipi_ruolo` è creata con
  CREATE TABLE IF NOT EXISTS, con tutte le colonne obbligatorie dei modelli e le facoltative di produzione
  (tranne `esecutrice_id` della v9, che aggiunge la 0107, e createdAt/updatedAt: qui created_at/updated_at);
- il file non altera, non cancella e non aggiorna nulla (niente ALTER, DROP TABLE/TRIGGER, UPDATE, DELETE),
  i trigger sono CREATE TRIGGER IF NOT EXISTS, i dati iniziali solo nelle tabelle nate dal file e vuote;
- nessun dato di un ente (ambiti, comuni, sedi, persone);
- viene prima di ogni migrazione che usa queste tabelle ed è in kustomization.yaml;
- facoltativo, con AURA_TEST_MYSQL (comando del client, es. "mysql -h 127.0.0.1 -uroot -proot"): tutte le
  migrazioni in ordine su un database vuoto, 0029 rieseguita senza cambiare nulla, e 0029 su un database
  che ha già le tabelle (come l'installazione di produzione) senza cambiare nulla.

    python -m unittest common.tests.test_tabelle_dati_base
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

from common.dati_ente.modelli import MODELLI, facoltativa  # noqa: E402

CARTELLA = RADICE / "deploy" / "k8s" / "sql"
SQL = CARTELLA / "0029_tabelle_dati_base.sql"
# cig, cup e contratti_cup le crea la 0120 (modulo RUP), come le colonne «v11» di contratti
TABELLE_DOPO = {"cig", "cup", "contratti_cup"}
TABELLE = tuple(t for t in (*MODELLI, "tipi_ruolo") if t not in TABELLE_DOPO)
# facoltative che la 0029 non crea: la v9 la aggiunge la 0107; i nomi camelCase sono
# sostituiti da created_at/updated_at
NON_CREATE = {("contratti", "esecutrice_id"), ("rup", "createdAt"), ("rup", "updatedAt"),
              ("contratti", "assistente_rup_email"), ("contratti", "assistente_rup_conferma"),  # 0116
              ("codici_appalti", "createdAt"), ("codici_appalti", "updatedAt")}  # fmt: skip


def _senza_commenti(testo: str) -> str:
    return "\n".join(r for r in testo.splitlines() if not r.lstrip().startswith("--"))


def _colonne(testo: str) -> dict[str, set[str]]:
    out = {}
    for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\) ENGINE", testo, re.S):
        out[m.group(1)] = {r.split()[0] for r in m.group(2).splitlines()
                           if r.strip() and not re.match(r"\s*(PRIMARY|UNIQUE|KEY|CONSTRAINT)\b", r)}  # fmt: skip
    return out


class FileSql(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = SQL.read_text(encoding="utf-8")
        cls.codice = _senza_commenti(cls.sql)
        cls.colonne = _colonne(cls.sql)

    def test_tabelle_e_colonne_dei_modelli(self):
        self.assertEqual(set(self.colonne), set(TABELLE))
        for tabella, modello in MODELLI.items():
            if tabella in TABELLE_DOPO:
                continue
            for c in modello.__table__.columns:
                if (tabella, c.name) in NON_CREATE or facoltativa(c) in ("v11", "pi_0132", "catasto_ente_0133", "0137_ambiti_percorso",
                                                                         "0152_padiglioni_energia", "0166_ambiti_struttura", "0178_quadro_e_prezzario",
                                                                         "0231_sedi_costruzione", "0232_padiglioni_costruzione"):
                    self.assertNotIn(c.name, self.colonne[tabella])
                    continue
                self.assertIn(c.name, self.colonne[tabella], f"{tabella}.{c.name} ({facoltativa(c) or 'obbligatoria'})")

    def test_niente_modifiche_a_tabelle_esistenti(self):
        for vietato in ("ALTER TABLE", "DROP TABLE", "DROP TRIGGER", "TRUNCATE", "DELETE", "UPDATE", "RENAME", "REPLACE"):
            self.assertIsNone(re.search(rf"(?mi)^\s*{vietato}\b", self.codice), vietato)
        self.assertEqual(self.codice.count("CREATE TRIGGER "), self.codice.count("CREATE TRIGGER IF NOT EXISTS "))
        self.assertEqual(self.codice.count("CREATE TRIGGER IF NOT EXISTS "), 29)  # come la v8
        self.assertEqual(self.codice.count("CREATE TABLE IF NOT EXISTS "), self.codice.count("CREATE TABLE "))
        # dati iniziali solo nella procedura, ciascuno dopo il controllo «tabella nata qui e vuota»
        self.assertEqual(len(re.findall(r"INSERT INTO (?!contratti_storico)", self.codice)), 4)  # lo storico: trigger
        self.assertEqual(self.codice.count("TABLE_COMMENT LIKE '%[AURA 0029]%'"), 4)
        self.assertIn("IF DATABASE() = 'nocobase' THEN", self.codice)
        # il trigger dello storico non legge la tabella users
        self.assertNotIn("FROM users", self.codice)

    def test_collazioni(self):
        for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+) .*?\) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=(\w+)",
                             self.sql, re.S):  # fmt: skip
            attesa = "utf8mb4_0900_ai_ci" if m.group(1) in ("rup", "codici_appalti", "tipi_ruolo") else "utf8mb4_unicode_ci"
            self.assertEqual(m.group(2), attesa, m.group(1))

    def test_nessun_dato_di_un_ente(self):
        for nome in ("Ravenna", "Faenza", "Lugo", "Cesena", "Forli", "Rimini", "Romagna", "auslromagna"):
            self.assertNotIn(nome, self.codice, nome)

    def test_dati_iniziali(self):
        for sigla in ("'AQ'", "'CA'", "'AD'", "'BG'", "'D163'", "'D50'", "'D50C'", "'D36'", "'D36C'", "'DLL'", "'CSE'"):
            self.assertIn(sigla, self.codice)

    def test_ordine_e_kustomization(self):
        file = sorted(p.name for p in CARTELLA.glob("0*.sql"))
        prima = file[: file.index(SQL.name)]
        for nome in prima:  # nessuna migrazione precedente usa queste tabelle
            testo = _senza_commenti((CARTELLA / nome).read_text(encoding="utf-8"))
            for t in TABELLE:
                self.assertIsNone(re.search(rf"\b(FROM|JOIN|INTO|UPDATE|TABLE|REFERENCES)\s+`?{t}\b", testo, re.I), f"{nome}: {t}")
        kust = (RADICE / "deploy" / "k8s" / "kustomization.yaml").read_text(encoding="utf-8")
        elenco = re.findall(r"- sql/(0\d+_\w+\.sql)", kust)
        self.assertEqual(elenco, file)


MYSQL = os.environ.get("AURA_TEST_MYSQL", "").strip()


@unittest.skipUnless(MYSQL, "AURA_TEST_MYSQL non indicato (comando del client MySQL 8)")
class MigrazioneMySql(unittest.TestCase):
    """Tutte le migrazioni su un database vuoto; 0029 rieseguita; 0029 su tabelle già presenti."""

    @classmethod
    def setUpClass(cls):
        cls.db = "aura_prova_0029_" + uuid.uuid4().hex[:8]
        cls.esistente = cls.db + "_es"
        cls._sql(f"CREATE DATABASE {cls.db} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci", db=None)
        cls._sql(f"CREATE DATABASE {cls.esistente} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci", db=None)
        for f in sorted(CARTELLA.glob("0*.sql")):
            cls._sql(f.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls._sql(f"DROP DATABASE IF EXISTS {cls.db}", db=None)
        cls._sql(f"DROP DATABASE IF EXISTS {cls.esistente}", db=None)

    @classmethod
    def _sql(cls, testo: str, db: str | None = "") -> str:
        comando = shlex.split(MYSQL) + ["--default-character-set=utf8mb4", "-N", "-B"]
        if db is not None:
            comando.append(db or cls.db)
        r = subprocess.run(comando, input=testo, capture_output=True, text=True, timeout=600)
        if r.returncode:
            raise AssertionError(r.stderr)
        return r.stdout

    @classmethod
    def _schema(cls, db: str, tabelle=TABELLE) -> dict[str, str]:
        out = {}
        for t in tabelle:
            ddl = cls._sql(f"SHOW CREATE TABLE `{t}`", db=db).split("\t", 1)[1]
            out[t] = re.sub(r" AUTO_INCREMENT=\d+", "", ddl) + cls._sql(f"SELECT COUNT(*) FROM `{t}`", db=db)
        out["trigger"] = cls._sql("SELECT TRIGGER_NAME, MD5(ACTION_STATEMENT) FROM information_schema.TRIGGERS "
                                  "WHERE TRIGGER_SCHEMA = DATABASE() ORDER BY 1", db=db)  # fmt: skip
        return out

    def test_installazione_nuova(self):
        n = self._sql("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ("
                      + ", ".join(f"'{t}'" for t in TABELLE) + ")")  # fmt: skip
        self.assertEqual(int(n), len(TABELLE))
        self.assertEqual(self._sql("SELECT sigla FROM tipi_contratto ORDER BY sigla").split(), ["AD", "AQ", "BG", "CA", "GS"])
        self.assertEqual(self._sql("SELECT CHARACTER_MAXIMUM_LENGTH FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = "
                                   "DATABASE() AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'codice'").strip(), "10")  # 0107
        self.assertEqual(int(self._sql("SELECT COUNT(*) FROM codici_appalti")), 5)
        self.assertEqual(int(self._sql("SELECT COUNT(*) FROM tipi_ruolo")), 11)
        # trigger: codice del contratto (0109) e RUP controllato
        self._sql("INSERT INTO rup (nome, email) VALUES ('Prova', 'rup@esempio.it');"
                  "INSERT INTO contratti (anno, categoria, oggetto_breve, titolo, rup_email, tipo_contratto_id) "
                  "SELECT 2026, 'L', 'Prova', 'Prova', 'RUP@esempio.it', id FROM tipi_contratto WHERE sigla = 'AQ'")  # fmt: skip
        self.assertEqual(self._sql("SELECT codice FROM contratti").strip(), "AQ01")
        with self.assertRaises(AssertionError):
            self._sql("INSERT INTO contratti (anno, categoria, oggetto_breve, titolo, rup_email) "
                      "VALUES (2026, 'L', 'X', 'X', 'nessuno@esempio.it')")  # fmt: skip
        self._sql("UPDATE contratti SET titolo = 'Prova 2', modificato_da = 'tecnico'")
        self.assertEqual(self._sql("SELECT campo, modificato_da_utente FROM contratti_storico").split(), ["titolo", "tecnico"])

    def test_rieseguibile(self):
        prima = self._schema(self.db)
        self._sql(SQL.read_text(encoding="utf-8"))
        self.assertEqual(self._schema(self.db), prima)

    def test_database_esistente(self):
        # come l'installazione di produzione: tabelle dei dati già presenti (qui tipi_contratto con una riga e tipi_ruolo vuota e
        # con altre colonne): la 0029 non le cambia e non vi inserisce nulla
        tipi = re.search(r"CREATE TABLE IF NOT EXISTS tipi_contratto .*?;", SQL.read_text(encoding="utf-8"), re.S).group(0)
        self._sql(tipi.replace(" [AURA 0029]", "") + "INSERT INTO tipi_contratto (sigla, denominazione) VALUES ('AQ', 'Accordo quadro');"
                  "CREATE TABLE tipi_ruolo (id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, createdAt DATETIME NOT NULL, "
                  "nome VARCHAR(255) NULL, colore VARCHAR(10) NOT NULL)", db=self.esistente)  # fmt: skip
        prima = self._schema(self.esistente, ("tipi_contratto", "tipi_ruolo"))
        self._sql(SQL.read_text(encoding="utf-8"), db=self.esistente)
        dopo = self._schema(self.esistente, ("tipi_contratto", "tipi_ruolo"))
        self.assertEqual({k: v for k, v in dopo.items() if k != "trigger"}, {k: v for k, v in prima.items() if k != "trigger"})
        self.assertEqual(int(self._sql("SELECT COUNT(*) FROM classificazioni", db=self.esistente)), 8)  # nata qui


if __name__ == "__main__":
    unittest.main()
