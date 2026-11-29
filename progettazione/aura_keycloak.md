# AURA – accesso con Keycloak

AURA eredita da atti-pa l'accesso con l'**Active Directory** dell'ente (LDAPS, bind con le
credenziali dell'utente, password mai salvata) e gli **utenti locali**. A questi si aggiunge
l'accesso con **Keycloak** (OpenID Connect). In tutti e tre i casi il gruppo dell'utente (e
quindi le pagine che vede) si decide **dentro AURA** (Amministrazione → Utenti): chi entra la
prima volta e non è assegnato finisce in **Visitatori**.

## Come funziona

Flusso *authorization code* con **PKCE (S256)**, interamente lato API (client
*confidential*: il segreto non arriva mai al browser):

1. il pulsante **Accedi con Keycloak** della pagina di login apre `/api/v1/auth/oidc/inizia`;
   l'API genera `state`, `nonce` e `code_verifier`, li mette in un cookie firmato (10 minuti,
   `HttpOnly`, `SameSite=Lax`, percorso `/api/v1/auth/oidc`) e rimanda alla pagina di login
   del realm;
2. Keycloak torna su `https://<dominio di AURA>/api/v1/auth/oidc/callback`; l'API controlla
   lo `state`, scambia il codice all'endpoint dei token (con `code_verifier` e segreto),
   verifica la firma dell'`id_token` con le chiavi del realm (JWKS), `iss`, `aud`, `exp` e
   `nonce`, e legge `preferred_username`, `email`, `name` (integrati dall'endpoint userinfo);
3. l'utente viene creato o aggiornato (nome utente, email, nome), messo in Visitatori se è
   nuovo, e riceve il normale cookie di sessione di AURA; il browser torna all'app.

Gli endpoint si leggono dal documento di discovery
`<issuer>/.well-known/openid-configuration`. Lo stesso nome utente con AD e con Keycloak è lo
stesso utente (se Keycloak è federato con l'AD aziendale, `preferred_username` è il
sAMAccountName): niente doppioni. Un utente **locale** con lo stesso nome blocca l'accesso
esterno (conflitto segnalato).

Configurazione, in ordine di precedenza:

- **Amministrazione → Accesso → Keycloak** (per ente): issuer, client ID, client secret
  (salvato cifrato con `CHIAVE_CIFRATURA`, come la chiave del RAG), scope, testo del pulsante;
  il pulsante **Prova il collegamento** legge la discovery e mostra l'indirizzo di ritorno da
  registrare;
- variabili d'ambiente dell'installazione: `KEYCLOAK_ISSUER`, `KEYCLOAK_CLIENT_ID`,
  `KEYCLOAK_CLIENT_SECRET`, `KEYCLOAK_SCOPE` (predefinito `openid profile email`),
  `KEYCLOAK_CA_FILE` (CA aziendale se il certificato di Keycloak non è tra quelle di sistema),
  `KEYCLOAK_TIMEOUT`.

## Keycloak aziendale o istanza dedicata?

| | Keycloak aziendale esistente (un client nel realm) | Istanza Keycloak dedicata ad AURA |
|---|---|---|
| Cosa serve | Chiedere agli amministratori del realm un client OIDC | Installare, aggiornare e mettere in sicurezza un nuovo servizio (container + database) |
| Utenti | Già presenti (di solito federati con l'AD aziendale), con MFA e politiche aziendali | Da federare di nuovo con l'AD (bind account, LDAPS, mapper) o da creare a mano |
| Single sign-on | Sì, con gli altri applicativi aziendali | Solo per AURA |
| Disattivazione degli account | Automatica (cessati in AD/realm → non entrano più) | Da replicare |
| Autonomia dell'ufficio tecnico | Dipende dagli amministratori per creare/modificare il client | Totale |
| Manutenzione | Nessuna per l'ufficio tecnico | Aggiornamenti di sicurezza, backup, certificati |
| Rischi | Tempi di risposta della richiesta | Un secondo sistema di identità da presidiare (più superficie d'attacco) |

**Raccomandazione: usare il Keycloak aziendale** con un client dedicato ad AURA. Il gruppo e
i permessi stanno comunque in AURA, quindi al realm si chiede solo l'autenticazione: è una
richiesta piccola e standard, non serve nessun ruolo o gruppo da gestire lato Keycloak. Si
ottengono SSO, MFA e la disattivazione automatica dei cessati senza nuovo software da
mantenere. Un'istanza dedicata ha senso solo se gli amministratori del realm non possono
concedere il client in tempi utili o se servisse dare accesso a utenti esterni all'azienda
(ditte, professionisti) che non devono stare nel realm aziendale; in attesa, AURA funziona già
con l'AD (LDAPS) e con gli utenti locali.

## Richiesta agli amministratori del realm (configurazione del client)

Da Keycloak (Admin Console → realm aziendale → *Clients* → *Create client*):

- **Client type**: OpenID Connect; **Client ID**: `aura` (o secondo la convenzione aziendale).
- **Capability config**: *Client authentication* **ON** (client confidential);
  *Standard flow* **ON**; *Direct access grants* OFF; *Implicit flow* OFF;
  *Service accounts* OFF.
- **Advanced → Proof Key for Code Exchange Code Challenge Method**: `S256`.
- **Valid redirect URIs**: `https://<dominio di AURA>/api/v1/auth/oidc/callback`
  (es. `https://aura.dati-tec.auslromagna.it/api/v1/auth/oidc/callback`; uno per ogni
  dominio con cui si raggiunge AURA). Il valore esatto lo mostra *Prova il collegamento*.
- **Valid post logout redirect URIs**: `https://<dominio di AURA>/` (per un futuro logout
  federato).
- **Web origins**: `https://<dominio di AURA>` (oppure `+`).
- **Client scopes** (default): `openid`, `profile`, `email`. Il token deve contenere:
  - `preferred_username` (mapper *username*, già nello scope `profile`): diventa il nome
    utente di AURA; se il realm è federato con l'AD, mappare `sAMAccountName` sullo username
    (impostazione *Username LDAP attribute* della federazione) così coincide con il login AD;
  - `email` (scope `email`, mapper *email*) e `name` / `given_name` / `family_name` (scope
    `profile`);
  - facoltativo `groups` (mapper *Group Membership*, *Full group path* OFF, aggiunto a ID
    token e userinfo): oggi AURA lo legge ma **non** lo usa per assegnare i gruppi (vedi
    domande aperte).
- **Credentials**: copiare il *Client secret* e consegnarlo all'amministratore di AURA (da
  inserire in Amministrazione → Accesso o nel Secret `KEYCLOAK_CLIENT_SECRET`).
- Comunicare l'**issuer**: `https://<host keycloak>/realms/<realm>` (senza `/` finale).

Lato AURA: inserire issuer, client ID e secret, premere *Prova il collegamento*, salvare.
Il server di AURA deve raggiungere Keycloak in HTTPS (discovery, token, JWKS): se Keycloak usa
una CA aziendale, montare il certificato e indicarlo in `KEYCLOAK_CA_FILE`.

## Limiti attuali

- Il logout di AURA chiude la sessione di AURA, non quella di Keycloak (al clic successivo su
  *Accedi con Keycloak* si rientra senza password finché la sessione SSO è aperta).
- Nessuna assegnazione automatica dei gruppi da Keycloak/AD: è una scelta (gruppi governati
  dentro AURA), estendibile con una mappatura `groups` → gruppo AURA solo per i Visitatori.
