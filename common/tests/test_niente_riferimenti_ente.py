"""Guardia della versione generale: nel codice distribuito non devono tornare riferimenti al primo
ente che ha usato AURA (nomi, territorio, dominio, server, codice fiscale come valore predefinito) né
dati personali o indirizzi interni della sua installazione.

Tre regole (triage del 19/12/2026):
- DATI_INTERNI: dominio e server interni, indirizzi IP, account: vietati ovunque, anche nei test e
  nella documentazione (salvo le eccezioni esplicite di ECCEZIONI_DATI_INTERNI).
- ENTE: nome dell'ente, codice fiscale come predefinito, prodotti e reti propri, «Romagna» fuori da
  «Emilia-Romagna»: vietati fuori dalle cartelle ammesse (documentazione storica dell'installazione,
  dati regionali, crediti) e fuori dai test (dove sono dati di esempio pubblici).
- CITTA: le città del primo ente nel codice dell'applicazione (non nei test e nei dati), salvo le
  eccezioni di ECCEZIONI_CITTA (elenchi di tutte le province, codice ripreso da EuGEnio, esempi di
  normalizzazione dei nomi).
Un nuovo valore proprio di un ente va reso configurabile (Profilo dell'ente, variabili d'ambiente):
vedi deploy/k8s/sql/0118_ente_territorio.sql.
"""

from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]

# file di testo controllati (estensioni); gli altri (immagini, PDF, archivi) si saltano
ESTENSIONI = {".py", ".dart", ".js", ".ts", ".html", ".css", ".json", ".yaml", ".yml", ".toml", ".sql", ".md",
              ".txt", ".sh", ".conf", ".cfg", ".ini", ".example", ".env", ".xml", ".arb", ".csv"}
NOMI = {"Dockerfile", "NOTICE", "LICENSE", ".env.example", ".gitleaks.toml", ".gitignore", "publiccode.yml"}

DATI_INTERNI = re.compile(r"auslromagna|auslrn\b|auslrn\.|docker-app1|\b10\.2\.5\.\d{1,3}\b|\bbiancop\b", re.IGNORECASE)
ENTE = re.compile(r"ausl\s+(della\s+)?romagna|azienda\s+usl\s+della\s+romagna|02483810392|(?<!censito_)infocad|\b1RAV\b|lepida"
                  r"|sei\s+ambiti|\bromagn", re.IGNORECASE)
CITTA = re.compile(r"\b(ravenna|rimini|forl[iì]|cesena|riccione|faenza|lugo)\b", re.IGNORECASE)
# «Romagna» ammessa solo come parte del nome della regione (o di un comune)
_REGIONE = re.compile(r"(emilia[\s._\\-]*|bagno\s+di\s+)$", re.IGNORECASE)

# cartelle e file in cui i riferimenti sono legittimi (classi B e C del triage)
AMMESSI_ENTE = (
    "deploy/datitec/",  # installazione del primo ente: documentazione storica
    "progettazione/",  # diario di progetto
    "CHANGELOG.md",
    # regole e controlli del sito di documentazione: nominano le parole vietate per vietarle
    "sito/_build/SPEC.md", "sito/_build/ISTRUZIONI_FASE2.md", "sito/_build/genera_agenti.py",
    "COORDINAMENTO_AGENTI.md", "DOMANDE_",  # note di progetto
    "pacchetto/specialistica/",  # normativa regionale (Emilia-Romagna è una delle regioni)
    "vendor/",  # codice di terzi
    "frontend/src/web/mappa3d/dati/", "frontend/src/web/mappa3d/lib/", "common/patrimonio/dati/",  # dati ISTAT
    "NOTICE",  # provenienza e crediti
    "visure-sister/",  # intestazioni di copyright e elenco delle province
    "common/tests/test_niente_riferimenti_ente.py", "common/tests/test_tabelle_dati_base.py",  # elenchi di parole vietate
    "sito/_build/genera_agenti.py",  # elenco delle parole vietate nel file per gli LLM
)
CARTELLE_TEST = ("/tests/", "frontend/src/test/", "common/dati_ente/prova.py")
ECCEZIONI_DATI_INTERNI = (
    "common/tests/test_niente_riferimenti_ente.py", "common/tests/test_tabelle_dati_base.py",
    "deploy/datitec/aggiornamenti/",  # istruzioni passo per passo dell'installazione del primo ente
)
ECCEZIONI_CITTA = (
    "common/patrimonio/province.py",  # tutte le province italiane
    "common/patrimonio/tabelle.py",  # esempio di normalizzazione dei nomi accentati (Forli' = FORLÌ)
    "common/contratti/rup_import.py", "frontend/src/lib/ui/contratti/rup_guida.dart",  # esempi inventati (Mario Rossi)
    "frontend/src/web/mappa3d/eugenio/", "frontend/src/web/mappa3d/aura_modello.js",  # codice ripreso da EuGEnio
    "common/patrimonio/modelli.py", "deploy/k8s/sql/0111_identifica.sql",  # chiavi degli archivi di EuGEnio
)


def _file() -> list[str]:
    try:
        uscita = subprocess.run(["git", "ls-files"], cwd=RADICE, capture_output=True, text=True, check=True).stdout
        nomi = [n for n in uscita.splitlines() if n]
    except (OSError, subprocess.CalledProcessError):
        nomi = [str(p.relative_to(RADICE)) for p in RADICE.rglob("*") if p.is_file() and ".git" not in p.parts]
    return [n for n in nomi if Path(n).suffix in ESTENSIONI or Path(n).name in NOMI]


def _dentro(nome: str, elenco: tuple[str, ...]) -> bool:
    return any(nome.startswith(x) or x in nome for x in elenco)


def _righe(nome: str):
    try:
        testo = (RADICE / nome).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    for n, riga in enumerate(testo.splitlines(), 1):
        yield n, riga


def _romagna_vera(riga: str, m: re.Match) -> bool:
    """«romagn…» che non sia la regione Emilia-Romagna (o un nome che la contiene)."""
    return not (m.group(0).lower() == "romagn" and _REGIONE.search(riga[: m.start()]))


class NienteRiferimentiEnteTest(unittest.TestCase):
    def test_nessun_riferimento_al_primo_ente(self):
        trovati = []
        for nome in _file():
            dati_interni = not _dentro(nome, ECCEZIONI_DATI_INTERNI)
            ente = not _dentro(nome, AMMESSI_ENTE) and not _dentro(nome, CARTELLE_TEST)
            citta = ente and not _dentro(nome, ECCEZIONI_CITTA)
            if not (dati_interni or ente):
                continue
            for n, riga in _righe(nome):
                if dati_interni and (m := DATI_INTERNI.search(riga)):
                    trovati.append(f"{nome}:{n}: dato interno «{m.group(0)}»")
                if ente:
                    for m in ENTE.finditer(riga):
                        if _romagna_vera(riga, m):
                            trovati.append(f"{nome}:{n}: riferimento all'ente «{m.group(0)}»")
                            break
                if citta and (m := CITTA.search(riga)):
                    trovati.append(f"{nome}:{n}: città del primo ente «{m.group(0)}»")
        self.assertEqual(trovati, [], "\n" + "\n".join(trovati))

    def test_la_guardia_riconosce_i_casi(self):
        self.assertTrue(DATI_INTERNI.search("ssh utente@docker-app1-rn.auslromagna.it"))
        riga = "pulsante «Romagna» della mappa"
        self.assertTrue(any(_romagna_vera(riga, m) for m in ENTE.finditer(riga)))
        for regione in ("Regione Emilia-Romagna", "emilia_romagna", "TAR EMILIA-ROMAGNA", "Bagno di Romagna"):
            self.assertFalse(any(_romagna_vera(regione, m) for m in ENTE.finditer(regione)), regione)
        self.assertTrue(CITTA.search("Ospedale di Forlì"))
        self.assertFalse(CITTA.search("Lugano, Cesenatico"))


if __name__ == "__main__":
    unittest.main()
