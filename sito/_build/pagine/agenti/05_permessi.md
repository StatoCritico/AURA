## Utenti, gruppi e permessi

- **Menu**: a sinistra le **voci** (in quest'ordine: AURA-Home, Patrimonio, Contratti, Atti, Procedimento, Contabilità, BIM, Affitti, Manutenzione,
  Prev. incendi, Energia, Archivi, Trasparenza, Strumenti, Amministrazione); in alto la barra delle **schede** della voce;
  dentro alcune schede una seconda riga con sotto-voci, filtri ed «Elenco / Scheda singola». In basso a
  sinistra il **menu utente** (avatar).
- **Gruppi**: ogni utente appartiene a **un** gruppo. Gruppi predefiniti: **Admin**, **Amministrativi**,
  **RUP**, **Tecnici**, **Energia**, **Provveditore**, **Patrimonio**, **Visitatori**. L'ente può crearne altri. Admin ha
  sempre tutto e non si elimina. Chi entra la prima volta con Active Directory o Keycloak finisce in
  **Visitatori**; l'amministratore lo sposta nel gruppo giusto (Amministrazione → Organizzazione → Utenti). I gruppi di AURA
  oggi non vengono dai gruppi di Active Directory o Keycloak.
- **Permesso per scheda** (Amministrazione → Organizzazione → Gruppi, matrice gruppi × voci; @/guida/amministrazione.html#gruppi):
  - **Usa** (pulsante blu): uso completo, modifiche comprese;
  - **Mostra** (verde): sola consultazione, le modifiche sono disattivate;
  - **Inattivo** (grigio): la scheda non compare.
  Le voci senza schede (AURA-Home) hanno il permesso sulla voce. Una voce compare se
  almeno una sua scheda compare; nella matrice la cella della voce mostra «Misto» se le schede hanno permessi
  diversi. Un pulsante **arancio** («non configurata») indica una funzione a cui manca configurazione:
  l'amministratore vede che cosa manca e dove si configura.
- **Permessi iniziali** dei gruppi diversi da Admin: Strumenti «Usa» per tutti (Visitatori compresi; le righe «Macro» di ogni voce per loro sono «Inattivo», per gli altri «Usa» dove la voce si vede),
  Archivi e Amministrazione «Inattivo», Affitti «Usa» per Patrimonio e «Inattivo» per gli altri, tutto il resto «Mostra». Le schede di BIM partono dal permesso che il gruppo ha su
  Patrimonio → Sedi; BIM → ACDat e BIM → Configurazione solo Admin.
- **Ruoli interni** derivati dal gruppo (decidono alcune schede di Atti e Trasparenza):
  Amministrativi = redattore, trasparenza, referente anticorruzione, responsabile performance;
  RUP = redattore, controllore, referente anticorruzione; Tecnici, Energia e Patrimonio = redattore;
  Provveditore = redattore, controllore, gestore dei modelli.
- **Amministratori**: secondo fattore obbligatorio (codice TOTP e 10 codici di recupero), qualunque sia
  l'accesso. Password di almeno 16 caratteri (8 per gli altri utenti locali).
- **Accesso**: utenti locali (l'utente `admin` resta sempre come riserva), **Active Directory** (LDAPS, porta
  636, certificato della CA del dominio), **Keycloak** (OIDC, client confidential con PKCE S256). Si
  configurano in Amministrazione → Accesso: @/guida/amministrazione.html#accesso
- **Modalità guida** dell'app: il pulsante «Guida» a destra dell'ultima scheda; poi un clic su un controllo ne
  apre la spiegazione (@/guida/index.html#modalita-guida).
