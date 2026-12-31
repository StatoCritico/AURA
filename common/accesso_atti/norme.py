"""Accesso agli atti – tipi di richiesta e termini di legge, in un punto solo (progettazione/aura_accesso_atti.md). Testi letti il 31/12/2026.

Un termine che cambia si corregge qui. Per gli atti di gara delle procedure avviate prima dell'1/7/2023 (D.Lgs. 50/2016, art. 53) AURA non calcola."""

from __future__ import annotations

DOCUMENTALE, CIVICO, GENERALIZZATO, GARA = "documentale", "civico_semplice", "civico_generalizzato", "gara"
TIPI = {
    DOCUMENTALE: "Documentale (L. 241/1990)",
    CIVICO: "Civico semplice (D.Lgs. 33/2013, art. 5 c. 1)",
    GENERALIZZATO: "Civico generalizzato (D.Lgs. 33/2013, art. 5 c. 2)",
    GARA: "Atti di gara (D.Lgs. 36/2023, artt. 35 e 36)",
}

GIORNI = 30  # L. 241/1990 art. 25 c. 4 e D.P.R. 184/2006 art. 6 c. 4; D.Lgs. 33/2013 art. 5 c. 6
GIORNI_CORREZIONE = 10  # D.P.R. 184/2006 art. 6 c. 5: per dire che la richiesta è irregolare; poi il termine ricomincia
GIORNI_OPPOSIZIONE = 10  # D.P.R. 184/2006 art. 3 c. 2; D.Lgs. 33/2013 art. 5 c. 5: dalla ricezione della comunicazione
GIORNI_CONSEGNA = 15  # D.Lgs. 33/2013 art. 5 c. 6: accolta nonostante l'opposizione, dalla ricezione dell'avviso da parte del controinteressato
GIORNI_OSCURAMENTO = 10  # D.Lgs. 36/2023 art. 36 c. 4 e 5: dalla comunicazione digitale dell'aggiudicazione
CON_CONTROINTERESSATI = (DOCUMENTALE, GENERALIZZATO, GARA)

RICEVUTA, ISTRUTTORIA, DA_CORREGGERE, CONCLUSA, RITIRATA = "Ricevuta", "In istruttoria", "Da correggere", "Conclusa", "Ritirata"
STATI = (RICEVUTA, ISTRUTTORIA, DA_CORREGGERE, CONCLUSA, RITIRATA)
APERTI = (RICEVUTA, ISTRUTTORIA, DA_CORREGGERE)
ACCOLTA, PARZIALE, DIFFERITA, NEGATA = "Accoglimento", "Accoglimento parziale", "Differimento", "Diniego"
ESITI = (ACCOLTA, PARZIALE, DIFFERITA, NEGATA)

# articoli da citare nelle bozze, per tipo
NORMA = {
    DOCUMENTALE: "della L. 241/1990 (artt. 22 e seguenti) e del D.P.R. 184/2006",
    CIVICO: "dell'art. 5, comma 1, del D.Lgs. 33/2013",
    GENERALIZZATO: "degli artt. 5, comma 2, e 5-bis del D.Lgs. 33/2013",
    GARA: "degli artt. 35 e 36 del D.Lgs. 36/2023 e della L. 241/1990",
}
RIMEDI = {
    DOCUMENTALE: "ricorso al TAR entro 30 giorni (art. 116 c.p.a.) o richiesta di riesame ai sensi dell'art. 25, comma 4, della L. 241/1990",
    CIVICO: "ricorso al TAR entro 30 giorni (art. 116 c.p.a.)",
    GENERALIZZATO: "richiesta di riesame al Responsabile della prevenzione della corruzione e della trasparenza, che decide entro 20 giorni, o ricorso al TAR "
                   "entro 30 giorni (art. 5, comma 7, del D.Lgs. 33/2013 e art. 116 c.p.a.)",
    GARA: "ricorso al TAR ai sensi dell'art. 116 c.p.a.; contro le decisioni sull'oscuramento delle offerte il termine è di 10 giorni (art. 36, comma 4, del D.Lgs. 36/2023)",
}  # fmt: skip
