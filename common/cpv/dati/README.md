# Seme del vocabolario CPV

`cpv_2008_it.tsv.gz`: vocabolario principale del CPV 2008 (regolamento (CE) n. 213/2008 della
Commissione), 9454 codici con la cifra di controllo e la descrizione italiana, in testo separato da
tabulazioni e compresso (`codice-controllo`, `descrizione`).

Fonte: elenco pubblico dell'Unione europea, lo stesso pubblicato da TED
(https://ted.europa.eu/it/simap/cpv) e dall'Ufficio delle pubblicazioni dell'Unione europea
(EU Vocabularies, https://op.europa.eu/, schema `http://data.europa.eu/cpv/cpv`, riutilizzo
consentito con citazione della fonte, decisione 2011/833/UE). Ricavato dal file Excel italiano usato
dall'ufficio; due descrizioni sfasate nel file (03116200 e 03117140) sono state corrette con quelle
ufficiali dell'Ufficio delle pubblicazioni (release del 20/05/2026).

Serve al primo caricamento (`python -m common.cpv.aggiornamento --seme`, o il worker da solo se
la tabella `cpv_codici` è vuota), come riserva finché la tabella non c'è e come **fonte degli
aggiornamenti**: ogni mese (`CPV_AGGIORNA_GIORNI`) le installazioni di AURA leggono `versione.json` da
questa cartella del repository pubblico (`CPV_REPOSITORY_URL`, predefinito il ramo `v1` su
raw.githubusercontent.com) e, se il seme pubblicato è più nuovo di quello caricato, lo scaricano e lo
importano dopo aver controllato sha256 e numero di codici. Le altre lingue arrivano con il file di TED
caricato dall'amministratore.

`versione.json`: `versione`, `data` (della fonte), `file`, `sha256` del file compresso, `codici`
(numero di righe), `fonte`. Va aggiornato **insieme** al seme (lo controlla `common/tests/test_cpv.py`).

Per chi mantiene il repository, quando l'Unione europea pubblica una revisione del vocabolario:

    python -m common.cpv.aggiornamento --sparql      # rigenera seme e versione.json, non tocca database

(legge l'Ufficio delle pubblicazioni UE con SPARQL, tiene le cifre di controllo del seme attuale e
calcola quelle dei codici nuovi), poi si controlla la differenza e si pubblica sul ramo `v1`.
