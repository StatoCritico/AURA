"""Dati e servizi finti per i test dell'assistente specialistico (nessuna chiamata di rete)."""

from __future__ import annotations

from datetime import date

import yaml

from common.normattiva import AttoNonTrovato, TestoArticolo, Urn, parse_articolo

URN_192 = "urn:nir:stato:decreto.legislativo:2005-08-19;192"
URN_ABROGATO = "urn:nir:stato:legge:1991-01-09;10"

ARGOMENTI = {
    "versione": "2026.12.1",
    "argomenti": [
        {"codice": "ambiente", "nome": "Ambiente", "ordine": 10, "descrizione": "Acque, rifiuti, emissioni"},
        {"codice": "edilizia", "nome": "Edilizia", "ordine": 20},
        {"codice": "lavori_pubblici", "nome": "Lavori pubblici", "ordine": 30},
        {"codice": "antincendio", "nome": "Prevenzione incendi", "ordine": 40},
        {"codice": "energia", "nome": "Energia", "ordine": 50, "descrizione": "Prestazione energetica degli edifici"},
        {"codice": "sicurezza", "nome": "Sicurezza", "ordine": 60},
        {"codice": "impianti", "nome": "Impianti", "ordine": 70},
    ],
}


def elenco_energia(**modifiche) -> dict:
    """Elenco d'esempio dell'argomento energia (atti reali, usati solo nei test)."""
    e = {
        "argomento": "energia",
        "versione": "2026.12.1",
        "norme": [
            {"chiave": "dlgs-2005-192", "tipo": "decreto_legislativo", "estremi": "D.Lgs. 19 agosto 2005, n. 192",
             "titolo": "Attuazione della direttiva 2002/91/CE relativa al rendimento energetico nell'edilizia",
             "breve": "Prestazione energetica degli edifici", "urn": URN_192, "fonte": "normattiva",
             "stato": "vigente", "etichette": ["edifici", "prestazione_energetica"]},
            {"chiave": "legge-1991-10", "tipo": "legge", "estremi": "Legge 9 gennaio 1991, n. 10",
             "titolo": "Norme per l'attuazione del Piano energetico nazionale", "urn": URN_ABROGATO,
             "fonte": "normattiva", "stato": "abrogato", "sostituito_da": "dlgs-2005-192", "etichette": ["edifici"]},
            {"chiave": "uni-ts-11300-1", "tipo": "norma_tecnica", "estremi": "UNI/TS 11300-1:2014",
             "titolo": "Prestazioni energetiche degli edifici - Parte 1", "fonte": "uni", "stato": "vigente"},
        ],
        "documenti": [
            {"chiave": "gse-regole-ct3", "tipo": "regola_tecnica_gse", "estremi": "GSE – Regole applicative Conto Termico 3.0",
             "titolo": "Regole applicative del Conto Termico", "data": "2025-12", "url": "https://www.gse.it/regole-ct3.pdf",
             "stato": "vigente", "etichette": ["conto_termico"]},
        ],
        "fonti_aggiornamento": [{"raccoglitore": "gse_regole_tecniche", "parole_chiave": ["conto termico"]}],
    }  # fmt: skip
    e.update(modifiche)
    return e


def file_pacchetto(elenchi: dict[str, dict] | None = None, argomenti: dict | None = None,
                   tipo: str = "specialistica", versione: str = "2026.12.1") -> dict[str, str]:  # fmt: skip
    file = {
        "pacchetto.yaml": yaml.safe_dump({"nome": "Elenchi dell'assistente specialistico", "versione": versione,
                                          "tipo": tipo}, allow_unicode=True),
        "specialistica/argomenti.yaml": yaml.safe_dump(argomenti or ARGOMENTI, allow_unicode=True),
    }  # fmt: skip
    for codice, elenco in (elenchi if elenchi is not None else {"energia": elenco_energia()}).items():
        file[f"specialistica/{codice}.yaml"] = yaml.safe_dump(elenco, allow_unicode=True, sort_keys=False)
    return file


def html_articolo(numero: str, rubrica: str, commi: list[str]) -> str:
    corpo = "".join(f'<div class="art-comma-div-akn"><span class="comma-num-akn">{i}.</span> {t}</div>'
                    for i, t in enumerate(commi, 1))  # fmt: skip
    return (f'<div class="article-num-akn">Art. {numero}</div><div class="article-heading-akn">({rubrica})</div>'
            f'<div class="art-commi-div-akn">{corpo}</div>')  # fmt: skip


class NormattivaFinta:
    """Articoli di due atti: il D.Lgs. 192/2005 (art. 1, 2, 2-bis, 3 vigenti) e la legge 10/1991
    (art. 1 e 2 non più vigenti)."""

    def __init__(self):
        self.chiamate: list[str] = []
        self.testi = {
            (URN_192, "1"): ("Finalità", ["Il presente decreto stabilisce i criteri per migliorare la prestazione energetica degli edifici.",
                                          "Il decreto promuove la diffusione delle fonti rinnovabili negli edifici."]),
            (URN_192, "2"): ("Definizioni", ["Ai fini del presente decreto si intende per attestato di prestazione energetica il documento che attesta la prestazione energetica."]),
            (URN_192, "2-bis"): ("Edifici a energia quasi zero", ["Dal 1 gennaio 2021 gli edifici di nuova costruzione sono edifici a energia quasi zero."]),
            (URN_192, "3"): ("Ambito di intervento", ["Il decreto si applica alla progettazione degli impianti termici e alla diagnosi energetica."]),
            (URN_ABROGATO, "1"): ("Finalità", ["Norme sul risparmio energetico."]),
            (URN_ABROGATO, "2"): ("Definizioni", ["Fonti rinnovabili di energia."]),
        }  # fmt: skip

    async def articolo(self, urn, vigenza: date | None = None) -> TestoArticolo:
        u = Urn.parse(urn) if isinstance(urn, str) else urn
        self.chiamate.append(f"{u.atto}~{u.articolo}")
        chiave = (u.atto, u.articolo)
        if chiave not in self.testi:
            raise AttoNonTrovato(str(u))
        rubrica, commi = self.testi[chiave]
        html = html_articolo(u.articolo, rubrica, commi)
        abrogato = u.atto == URN_ABROGATO
        return TestoArticolo(urn=str(u), titolo_atto="Atto", sottotitolo=None, denominazione=u.denominazione.upper(),
                             data_provvedimento=date.fromisoformat(u.data), numero=u.numero, data_gu=None,
                             vigenza_inizio=date(2006, 1, 1), vigenza_fine=date(2014, 1, 1) if abrogato else None,
                             html=html, articolo=parse_articolo(html))  # fmt: skip

    async def close(self) -> None:
        pass


# --- normativa regionale (dati finti: estremi, chiavi e indirizzi inventati, solo per i test) -------

REGIONI = {
    "versione": "2026.12.1",
    "regioni": [
        {"codice": "emilia_romagna", "nome": "Emilia-Romagna", "ordine": 10, "elenchi": True,
         "fonti": [{"nome": "Bollettino finto", "url": "https://bur.regione-finta.example.it/", "raccoglitore": "burert"}]},
        {"codice": "lombardia", "nome": "Lombardia", "ordine": 20, "elenchi": False,
         "fonti": [{"nome": "Portale finto", "url": "https://www.lombardia-finta.example.it/"}]},
    ],
}  # fmt: skip

URL_LR_FINTA = "https://demetra.example.it/al/articolo?urn=er:assemblealegislativa:legge:2099;1"


def elenco_regionale_energia(**modifiche) -> dict:
    """Elenco regionale finto dell'argomento energia per l'Emilia-Romagna. La chiave «dlgs-2005-192»
    è la stessa di una norma dell'elenco nazionale: serve a provare l'unicità per regione."""
    e = {
        "argomento": "energia",
        "regione": "emilia_romagna",
        "versione": "2026.12.1",
        "norme": [
            {"chiave": "lr-finta-2099-1", "tipo": "legge_regionale", "estremi": "L.R. finta 1 gennaio 2099, n. 1",
             "titolo": "Norme finte sul teleriscaldamento regionale dei presidi ospedalieri", "url": URL_LR_FINTA,
             "fonte": "demetra", "stato": "vigente", "etichette": ["teleriscaldamento"]},
            {"chiave": "dlgs-2005-192", "tipo": "dgr", "estremi": "D.G.R. finta 2 gennaio 2099, n. 2",
             "titolo": "Atto finto di indirizzo sul teleriscaldamento", "url": "https://bur.example.it/dgr-finta-2",
             "fonte": "burert", "stato": "vigente"},
        ],
        "documenti": [
            {"chiave": "bando-aperto", "tipo": "bando", "estremi": "Bando finto aperto sul teleriscaldamento",
             "url": "https://fesr.example.it/bando-aperto", "scadenza": "2099-12-31", "apertura": "2026-01-01",
             "destinatari": ["enti_pubblici", "imprese"], "stato_bando": "aperto", "programma": "PR FESR finto",
             "dotazione": "1 milione (finto)", "titolo": "Contributi finti per il teleriscaldamento"},
            {"chiave": "bando-scaduto", "tipo": "bando", "estremi": "Bando finto scaduto sul teleriscaldamento",
             "url": "https://fesr.example.it/bando-scaduto", "scadenza": "2020-01-31",
             "destinatari": ["enti_pubblici"], "stato_bando": "aperto",
             "titolo": "Contributi finti scaduti per il teleriscaldamento"},
            {"chiave": "bando-imprese", "tipo": "bando", "estremi": "Bando finto per le imprese sul teleriscaldamento",
             "url": "https://fesr.example.it/bando-imprese", "scadenza": "2099-12-31", "destinatari": ["imprese"],
             "stato_bando": "aperto", "titolo": "Contributi finti alle imprese per il teleriscaldamento"},
        ],
        "fonti_aggiornamento": [{"raccoglitore": "fesr_er_bandi", "parole_chiave": ["teleriscaldamento"],
                                 "pagine": ["https://fesr.example.it/bandi"]}],
    }  # fmt: skip
    e.update(modifiche)
    return e


def file_pacchetto_regioni(regionali: dict[tuple[str, str], dict] | None = None, regioni: dict | None = None,
                           **opzioni) -> dict[str, str]:  # fmt: skip
    """Pacchetto finto con regioni.yaml e gli elenchi regionali."""
    file = file_pacchetto(**opzioni)
    file["specialistica/regioni.yaml"] = yaml.safe_dump(regioni or REGIONI, allow_unicode=True, sort_keys=False)
    elenchi = regionali if regionali is not None else {("emilia_romagna", "energia"): elenco_regionale_energia()}
    for (regione, codice), elenco in elenchi.items():
        file[f"specialistica/regioni/{regione}/{codice}.yaml"] = yaml.safe_dump(elenco, allow_unicode=True,
                                                                               sort_keys=False)  # fmt: skip
    return file
