# AURA – area "generale" (menu, formati dei documenti, rebranding, installazione)

Branch `aura/generale`. Agente proprietario di `frontend/src/lib/ui/home_shell.dart`.

## Decisioni

1. **Menu principale sempre verticale a sinistra** (`MenuLaterale` in `home_shell.dart`, al posto
   della `NavigationRail` e della barra in basso). Logo in alto, menu utente in basso, sempre
   visibili; le macrovoci sono in un `ListView` e scorrono (rotella o trascinamento) se non ci
   stanno in altezza. Da 900 px di larghezza icone con nome, da 600 a 900 solo icone (nome nel
   tooltip), sotto i 600 px (telefono) pannello a scomparsa (hamburger) come ripiego.
2. **Frame centrale**: in alto la barra fissa `_BarraVoce` (icona e nome della macrovoce, nome
   dell'ente), sotto la barra delle schede della pagina (`BarraSchede`, già usata da tutte le
   pagine radice: Atti, Trasparenza, Anticorruzione, Performance, Strumenti, Amministrazione,
   Ricerche), poi il contenuto, l'unica parte che scorre.
3. **Ordine e chiavi** (chiavi canoniche in `_Voce.chiave`): `home`, `patrimonio`, `contratti`,
   `atti`, `assistente`, `manutenzione`, `energia`, `archivi`, `trasparenza`, `anticorruzione`,
   `performance`, `feedback`, `strumenti`, `amministrazione`. Le condizioni di visibilità delle
   voci di attiPA (moduli e ruoli) sono invariate; Patrimonio, Contratti, Manutenzione, Energia,
   Archivi sono per tutti finché non arrivano i permessi dei Gruppi (TODO in `_voci`).
4. **Performance e Ricerche e feedback** (`feedback`): visibili ma disattivate (grigie, cursore
   "vietato", tooltip con il motivo) per chi non è ADMIN; non compaiono tra i moduli della Home e
   `_seleziona` ignora le voci disattivate (anche dai link "da fare" della Home).
5. **Icone nuove** (Material, stile outlined come le esistenti): Patrimonio
   `location_city_outlined`, Contratti `handshake_outlined`, Manutenzione `engineering_outlined`,
   Energia `bolt_outlined`, Archivi `folder_copy_outlined`; Amministrazione passa a
   `admin_panel_settings_outlined`.
6. **Lavori in corso**: `LavoriInCorsoPage(titolo, messaggio?, dettaglio?)` in
   `ui/lavori_in_corso.dart`, con il simbolo `SegnaleLavoriInCorso` (transenna da cantiere a
   strisce, disegnata con CustomPainter: niente martelli). Usata da Manutenzione ed Energia
   ("<Voce> sarà disponibile successivamente.") e dai segnaposto.
7. **Segnaposto** (da sostituire con i nomi canonici dagli altri agenti):
   `ui/patrimonio/patrimonio_page.dart` (`PatrimonioPage`), `ui/contratti/contratti_page.dart`
   (`ContrattiPage`), `ui/archivi/archivi_page.dart` (`ArchiviPage`), tutti con costruttore
   `const XxxPage({super.key})`. `ArchiviPage` ha le schede "Archivi" (lavori in corso) e
   **"Aggiornamenti"** (`AggiornamentiNormattivaPage`, `ui/archivi/aggiornamenti_normattiva.dart`,
   spostata da Amministrazione), visibile agli ADMIN di enti con la redazione (l'API
   `/norme/aggiornamenti` è `solo_admin`). **Chi riscrive ArchiviPage deve mantenere la scheda.**
8. **Martelletto rimosso ovunque**: logo predefinito `SimboloAura` (una "A" bianca su riquadro
   arrotondato nel colore del tema) in `logo_ente.dart`; senza logo dell'ente il fondo è
   uniforme (niente motivo ripetuto); favicon SVG e icone PWA rigenerate con la "A";
   `Icons.gavel*` sostituite da `assignment_outlined` (procedimenti) e `balance` (norme).
9. **Formati d'ufficio** – costante comune:
   - Python `common/formati.py`: `TESTI` (odt, docx), `FOGLI` (ods, xlsx), `PRESENTAZIONI`
     (odp, pptx), `UFFICIO`, `OFFICE`, `OPENDOCUMENT`, `LEGACY`, `MIME`, `EQUIVALENTE`,
     `tipo_reale(contenuto)` (riconosce anche pptx/odp, che `pa_common.ingresso` non conosce),
     `elenco()`.
   - Dart `frontend/src/lib/util/formati.dart`: `formatiTesto`, `formatiFoglio`,
     `formatiPresentazione`, `formatiUfficio`, `formatiLegacy`, `formatiScaricaTesto`,
     `estensioneDi()`, `elencoFormati()`.
   - Converter `converter/src/ufficio.py` (non usa `common/`): `LibreOfficeUfficio` estende il
     LibreOffice di pa-common con Calc e Impress: xlsx/ods/xls e pptx/odp/ppt in PDF e PDF/A,
     xlsx<->ods, pptx<->odp; `/markdown` legge le presentazioni passando dal PDF. Il
     Dockerfile installa `libreoffice-calc-nogui` e `libreoffice-impress-nogui`.
10. **Dove si usano**:
    - redazione degli atti: scaricamento anche in **DOCX** (`/bozze/<id>/documento?formato=docx`);
    - verbale del controllo anche in DOCX (`/verifiche/<id>/verbale?formato=docx`);
    - carta intestata (Amministrazione → Dati per gli atti): si carica **ODT o DOCX**; il DOCX
      viene convertito in ODT al caricamento (i segnaposto si compilano nell'ODT);
    - controllo atti e norme manuali: PDF, ODT, DOCX, DOC, p7m (già così, ora dalla costante);
    - trasparenza, importazione obiettivi (performance) e procedimenti (anticorruzione): aggiunte
      PPTX e ODP (lette dal converter);
    - assistente: aggiunte PPTX e ODP, convertite in PDF dal converter prima del RAG (il RAG non
      le accetta).
11. **Rebranding**: titolo "AURA" (app, login, `index.html`, `manifest.json`), finestra
    Informazioni con "versione modificata di atti-pa – Francesco Bertozzi"; README con la
    sezione "AURA – fork di attiPA per AUSL Romagna"; NOTICE originale conservato con
    l'aggiunta della dichiarazione di versione modificata. Il nome del pacchetto Dart resta
    `atti_pa` (cambiarlo toccherebbe tutti gli import dei test).
12. **dati-tec**: `deploy/docker/compose.datitec.yml` sopra `docker-compose.yml`: profilo
    `mai` per `mysql`, `DATABASE_URL` dal `.env` per api/worker/normattiva-sync,
    `host.docker.internal` = host-gateway, `depends_on` senza mysql (`!override`/`!reset`,
    Compose ≥ 2.24), phpMyAdmin verso lo stesso MySQL. Variabili commentate in
    `deploy/docker/.env.example`. Verificato con `docker compose config`.
13. Migrazioni SQL: nessuna necessaria (0016–0019 restano libere).

## Verifiche fatte
- Flutter 3.50.1 installato in `/tmp/flutter`: `flutter analyze` senza errori né avvisi nuovi
  (solo l'info già presente di deprecazione di `material.dart`), `flutter test`: 100 test OK
  (aggiornati `home_shell_test.dart` e `telefono_test.dart`). Schermate di controllo generate
  con un test temporaneo (non committato).
- Python: test API (verbale, caricamento atti, editor, assistente, trasparenza, strumenti),
  `common/tests` (trasparenza, modelli, nuovo `test_formati.py`), converter (`test_converter.py`
  e nuovo `test_ufficio.py` con LibreOffice reale): tutti OK.

## Cosa resta / domande aperte
- **Modelli di atto**: la pagina "Modelli e checklist" non ha caricamenti di file (i modelli sono
  strutturati, YAML). Importare un modello da un DOCX/ODT è lavoro dell'agente atti; qui il
  documento-modello caricabile è la carta intestata. Spostarla anche nella pagina dei modelli?
- **Permessi dei Gruppi**: `_voci` ha un TODO; servirà un campo dell'utente (es. `voci`: chiave →
  `mostra|usa|inattivo`) dall'agente amministrazione.
- Non esiste un test API per la carta intestata DOCX e per `formato=docx` delle bozze (servono un
  converter finto); la conversione docx→odt è coperta dal converter.
- Licenza: il repository è solo AGPL-3.0 (nessuna EUPL): mantenuta quella.
- Su dati-tec: creare database/utente MySQL, aprire il MySQL alla rete Docker, eseguire lo
  schema `deploy/k8s/sql/` a mano.
