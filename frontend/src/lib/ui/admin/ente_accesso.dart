import 'package:flutter/material.dart';

import '../comuni.dart';

const _etichetteRuoli = {
  'REDATTORE': 'Redattore',
  'CONTROLLORE': 'Controllore',
  'GESTORE_MODELLI': 'Gestore dei modelli',
  'TRASPARENZA': 'Operatore della trasparenza',
  'ANTICORRUZIONE_REFERENTE': 'Referente / dirigente anticorruzione',
  'ANTICORRUZIONE_RPCT': 'RPCT e staff anticorruzione',
  'PERFORMANCE_RESPONSABILE': 'Referente / dirigente performance',
  'PERFORMANCE_APPROVATORE': 'Approvatore degli obiettivi (performance)',
  'PERFORMANCE_AMMINISTRATORE': 'Amministratore PIAO',
  'ANALISI_RICERCHE': 'Analisi delle ricerche e dei feedback',
  'ADMIN': 'Amministratore dell\'ente',
};

String etichettaRuolo(String r) => _etichetteRuoli[r] ?? r;

/// Modi di accesso dell'ente: utenti dell'app, Keycloak (AURA, OpenID Connect) e/o Active
/// Directory dell'ente (URL, dominio, certificato della CA), con la prova. AURA: i ruoli non
/// vengono più dai gruppi AD: chi accede la prima volta va in Visitatori e l'amministratore
/// lo assegna a un gruppo in Amministrazione → Organizzazione → Utenti.
class AccessoEntePage extends StatefulWidget {
  const AccessoEntePage({super.key});

  @override
  State<AccessoEntePage> createState() => _AccessoEntePageState();
}

class _AccessoEntePageState extends State<AccessoEntePage> {
  late Future<Map<String, dynamic>> _dati;
  bool _locale = true;
  bool _ldapAttivo = false;
  bool _verifica = true;
  final _url = TextEditingController();
  final _dominio = TextEditingController();
  final _baseDn = TextEditingController();
  final _ca = TextEditingController();
  final _timeout = TextEditingController(text: '10');
  // Keycloak
  bool _kcAttivo = false;
  bool _kcAmbiente = false; // configurazione dell'installazione (KEYCLOAK_*) disponibile
  bool _kcDaAmbiente = false; // usa quella dell'installazione invece di una propria
  bool _kcSegreto = false; // segreto già salvato
  final _kcIssuer = TextEditingController();
  final _kcClient = TextEditingController();
  final _kcSecret = TextEditingController();
  final _kcScope = TextEditingController(text: 'openid profile email');
  final _kcEtichetta = TextEditingController(text: 'Keycloak');
  bool _salvataggio = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    for (final c in [_url, _dominio, _baseDn, _ca, _timeout, _kcIssuer, _kcClient, _kcSecret, _kcScope, _kcEtichetta]) {
      c.dispose();
    }
    super.dispose();
  }

  void _carica() {
    setState(() {
      _dati = apiDi(context).get('/api/v1/ente/accesso').then((v) {
        final d = v as Map<String, dynamic>;
        final ldap = d['ldap'] as Map<String, dynamic>?;
        final kc = Map<String, dynamic>.from((d['keycloak'] as Map?) ?? const {});
        _kcAttivo = kc['attivo'] == true;
        _kcAmbiente = kc['ambiente_disponibile'] == true;
        _kcDaAmbiente = kc['da_ambiente'] == true;
        _kcSegreto = kc['segreto_impostato'] == true;
        _kcIssuer.text = kc['issuer'] as String? ?? '';
        _kcClient.text = kc['client_id'] as String? ?? '';
        _kcSecret.clear();
        _kcScope.text = kc['scope'] as String? ?? 'openid profile email';
        _kcEtichetta.text = kc['etichetta'] as String? ?? 'Keycloak';
        _locale = d['accesso_locale'] == true;
        _ldapAttivo = ldap != null;
        _url.text = ldap?['url'] as String? ?? 'ldaps://';
        _dominio.text = ldap?['dominio'] as String? ?? '';
        _baseDn.text = ldap?['base_dn'] as String? ?? '';
        _ca.text = ldap?['ca_pem'] as String? ?? '';
        _verifica = ldap?['verifica_certificato'] != false;
        _timeout.text = '${ldap?['timeout'] ?? 10}';
        return d;
      });
    });
  }

  Map<String, dynamic> _configLdap() => {
    'url': _url.text.trim(),
    'dominio': _dominio.text.trim(),
    'base_dn': _baseDn.text.trim(),
    'ca_pem': _ca.text.trim().isEmpty ? null : _ca.text.trim(),
    'verifica_certificato': _verifica,
    'timeout': int.tryParse(_timeout.text.trim()) ?? 10,
  };

  /// Configurazione propria di Keycloak (null: quella dell'installazione).
  Map<String, dynamic>? _configKeycloak() => _kcDaAmbiente
      ? null
      : {
          'issuer': _kcIssuer.text.trim(),
          'client_id': _kcClient.text.trim(),
          'client_secret': _kcSecret.text.trim().isEmpty ? null : _kcSecret.text.trim(),
          'scope': _kcScope.text.trim().isEmpty ? 'openid profile email' : _kcScope.text.trim(),
          'etichetta': _kcEtichetta.text.trim().isEmpty ? 'Keycloak' : _kcEtichetta.text.trim(),
        };

  Future<void> _provaKeycloak() async {
    try {
      final r = await apiDi(context).post('/api/v1/ente/accesso/keycloak/prova', {
        'keycloak': _configKeycloak(),
      }) as Map<String, dynamic>;
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (c) => AlertDialog(
          title: Text(r['esito'] == 'OK' ? 'Keycloak risponde' : 'Keycloak non risponde'),
          content: SizedBox(
            width: 520,
            child: r['esito'] != 'OK'
                ? Text('${r['messaggio']}')
                : Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                    SelectableText('Issuer: ${r['issuer']}'),
                    SelectableText('Login: ${r['authorization_endpoint']}'),
                    Text(r['pkce'] == true ? 'PKCE (S256) supportato' : 'Attenzione: il realm non dichiara PKCE S256'),
                    const SizedBox(height: 12),
                    const Text('Indirizzo di ritorno da registrare nel client (Valid redirect URIs):'),
                    SelectableText('${r['redirect_uri']}', style: const TextStyle(fontWeight: FontWeight.bold)),
                  ]),
          ),
          actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
        ),
      );
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _salva() async {
    setState(() => _salvataggio = true);
    try {
      await apiDi(
        context,
      ).put('/api/v1/ente/accesso', {
        'accesso_locale': _locale,
        'ldap': _ldapAttivo ? _configLdap() : null,
        'keycloak_attivo': _kcAttivo,
        'keycloak': _kcAttivo ? _configKeycloak() : null,
      });
      if (mounted) mostraMessaggio(context, 'Accesso dell\'ente salvato');
      if (mounted) _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvataggio = false);
    }
  }

  Future<void> _prova() async {
    final utente = TextEditingController();
    final password = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Prova Active Directory'),
        content: SizedBox(
          width: 380,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Text('Usa la configurazione scritta qui sopra, anche se non è ancora salvata.'),
              TextField(
                controller: utente,
                decoration: const InputDecoration(labelText: 'Utente di dominio'),
              ),
              TextField(
                controller: password,
                obscureText: true,
                decoration: const InputDecoration(labelText: 'Password'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Prova')),
        ],
      ),
    );
    final credenziali = (utente.text.trim(), password.text);
    utente.dispose();
    password.dispose();
    if (ok != true || !mounted) return;
    try {
      final r =
          await apiDi(context).post('/api/v1/ente/accesso/prova', {
                'ldap': _configLdap(),
                'username': credenziali.$1,
                'password': credenziali.$2,
              })
              as Map<String, dynamic>;
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (c) => AlertDialog(
          title: Text(r['esito'] == 'OK' ? 'Accesso riuscito' : 'Accesso non riuscito'),
          content: SizedBox(
            width: 520,
            child: SingleChildScrollView(
              child: r['esito'] != 'OK'
                  ? Text(r['messaggio'].toString())
                  : Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('${r['nome'] ?? r['utente']}'),
                        const SizedBox(height: 8),
                        if (r['email'] != null) Text('${r['email']}'),
                        const SizedBox(height: 8),
                        const Text(
                          'Al primo accesso l\'utente entra nel gruppo Visitatori; lo assegni a un gruppo '
                          'in Amministrazione → Organizzazione → Utenti.',
                          style: TextStyle(fontWeight: FontWeight.bold),
                        ),
                        const SizedBox(height: 8),
                        const Text('Gruppi letti da Active Directory (solo informativi):'),
                        for (final g in r['gruppi'] as List)
                          SelectableText(g.toString(), style: Theme.of(c).textTheme.bodySmall),
                      ],
                    ),
            ),
          ),
          actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
        ),
      );
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _campo(String etichetta, TextEditingController c, {String? aiuto, int righe = 1}) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: TextField(
      controller: c,
      minLines: righe,
      maxLines: righe == 1 ? 1 : null,
      decoration: InputDecoration(
        labelText: etichetta,
        helperText: aiuto,
        helperMaxLines: 3,
        border: const OutlineInputBorder(),
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    return Caricamento<Map<String, dynamic>>(
      future: _dati,
      riprova: _carica,
      builder: (context, _) => ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Sezione(
            titolo: 'Modi di accesso',
            child: Column(
              children: [
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Utenti dell\'applicazione'),
                  subtitle: const Text(
                    'Utente e password gestiti qui (scheda Utenti), per chi non è in Active Directory',
                  ),
                  value: _locale,
                  onChanged: (v) => setState(() => _locale = v),
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Keycloak'),
                  subtitle: const Text('Accesso unico (OpenID Connect) con il pulsante "Accedi con Keycloak"'),
                  value: _kcAttivo,
                  onChanged: (v) => setState(() => _kcAttivo = v),
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Active Directory dell\'ente'),
                  subtitle: const Text('Credenziali di rete; al primo accesso l\'utente entra in Visitatori'),
                  value: _ldapAttivo,
                  onChanged: (v) => setState(() => _ldapAttivo = v),
                ),
              ],
            ),
          ),
          if (_kcAttivo)
            Sezione(
              titolo: 'Keycloak',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (_kcAmbiente)
                    SwitchListTile(
                      contentPadding: EdgeInsets.zero,
                      title: const Text('Usa la configurazione dell\'installazione'),
                      subtitle: const Text('Variabili KEYCLOAK_ISSUER, KEYCLOAK_CLIENT_ID e KEYCLOAK_CLIENT_SECRET del server'),
                      value: _kcDaAmbiente,
                      onChanged: (v) => setState(() => _kcDaAmbiente = v),
                    ),
                  if (!_kcDaAmbiente) ...[
                    _campo('Issuer (indirizzo del realm)', _kcIssuer,
                        aiuto: 'Es. https://sso.ente.it/realms/ente'),
                    _campo('Client ID', _kcClient, aiuto: 'Client "confidential" creato nel realm per AURA'),
                    _campo('Client secret', _kcSecret,
                        aiuto: _kcSegreto
                            ? 'Già impostato: lascia vuoto per non cambiarlo. Si salva cifrato.'
                            : 'Scheda Credentials del client in Keycloak. Si salva cifrato.'),
                    _campo('Scope', _kcScope, aiuto: 'openid è sempre incluso'),
                    _campo('Testo del pulsante di accesso', _kcEtichetta),
                  ] else
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: Text('Realm: ${_kcIssuer.text} · client: ${_kcClient.text}'),
                    ),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: OutlinedButton.icon(
                      onPressed: _provaKeycloak,
                      icon: const Icon(Icons.science_outlined),
                      label: const Text('Prova il collegamento'),
                    ),
                  ),
                ],
              ),
            ),
          if (_ldapAttivo)
            Sezione(
              titolo: 'Active Directory',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _campo('Indirizzo del server', _url, aiuto: 'Es. ldaps://dc.ente.local (ldaps: connessione cifrata)'),
                  _campo('Dominio', _dominio, aiuto: 'Per l\'accesso come utente@dominio, es. ente.local'),
                  _campo('Base DN', _baseDn, aiuto: 'Dove cercare gli utenti, es. DC=ente,DC=local'),
                  _campo(
                    'Certificato della CA (PEM)',
                    _ca,
                    righe: 4,
                    aiuto:
                        'Certificato dell\'autorità che ha firmato quello del domain controller, da '
                        '-----BEGIN CERTIFICATE----- a -----END CERTIFICATE-----. Vuoto: CA di sistema.',
                  ),
                  _campo('Attesa massima (secondi)', _timeout),
                  SwitchListTile(
                    contentPadding: EdgeInsets.zero,
                    title: const Text('Verifica il certificato del server'),
                    subtitle: const Text(
                      'Disattivare solo per prove: senza verifica non è garantito di parlare con il vero domain controller',
                    ),
                    value: _verifica,
                    onChanged: (v) => setState(() => _verifica = v),
                  ),
                  const SizedBox(height: 8),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: OutlinedButton.icon(
                      onPressed: _prova,
                      icon: const Icon(Icons.science_outlined),
                      label: const Text('Prova con un account'),
                    ),
                  ),
                ],
              ),
            ),
          Align(
            alignment: Alignment.centerRight,
            child: FilledButton.icon(
              onPressed: _salvataggio ? null : _salva,
              icon: const Icon(Icons.save),
              label: const Text('Salva'),
            ),
          ),
        ],
      ),
    );
  }
}
