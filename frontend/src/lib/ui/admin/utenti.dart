import 'package:flutter/material.dart';

import '../comuni.dart';
import '../mcp/chiavi_mcp.dart';
import 'tre_colonne.dart';

/// AURA – utenti dell'ente in tre fasce: a sinistra gli utenti del gruppo Visitatori (chi ha
/// fatto l'accesso con Active Directory o Keycloak e non è ancora assegnato), al centro i
/// gruppi, a destra il gruppo selezionato con i suoi utenti. Le frecce sopra i gruppi
/// spostano l'utente da Visitatori al gruppo selezionato (→) e dal suo gruppo a Visitatori (←).
/// I ruoli interni derivano dal gruppo (Amministrazione → Organizzazione → Gruppi): qui non si scelgono.
class UtentiEntePage extends StatefulWidget {
  const UtentiEntePage({super.key});

  @override
  State<UtentiEntePage> createState() => _UtentiEntePageState();
}

class _UtentiEntePageState extends State<UtentiEntePage> {
  late Future<void> _caricamento;
  List<Map<String, dynamic>> _gruppi = const [];
  List<Map<String, dynamic>> _utenti = const [];
  String? _visitatore; // utente selezionato a sinistra
  String? _gruppo; // gruppo selezionato al centro
  String? _membro; // utente selezionato a destra
  bool _invio = false;
  // AURA S1: utenti con il secondo fattore attivato (id -> data di attivazione)
  Map<String, dynamic> _secondoFattore = const {};

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() => setState(() {
        final api = apiDi(context);
        _caricamento = Future.wait([
          api.get('/api/v1/amministrazione/gruppi'),
          api.get('/api/v1/amministrazione/utenti'),
        ]).then((v) {
          _gruppi = ((v[0] as Map<String, dynamic>)['gruppi'] as List).cast<Map<String, dynamic>>();
          _utenti = (v[1] as List).cast<Map<String, dynamic>>();
          final ids = {for (final u in _utenti) u['id']};
          if (!ids.contains(_visitatore)) _visitatore = null;
          if (!ids.contains(_membro)) _membro = null;
          if (!_gruppi.any((g) => g['id'] == _gruppo)) _gruppo = null;
        });
        _caricaSecondoFattore();
      });

  /// AURA S1: a parte, così la pagina funziona anche se la richiesta non riesce.
  Future<void> _caricaSecondoFattore() async {
    try {
      final r = await apiDi(context).get('/api/v1/amministrazione/secondo-fattore') as Map<String, dynamic>;
      if (mounted) setState(() => _secondoFattore = Map<String, dynamic>.from(r['utenti'] as Map? ?? const {}));
    } catch (_) {}
  }

  /// AURA S1: telefono perso o cambiato; al prossimo accesso l'utente lo attiva di nuovo.
  Future<void> _azzeraSecondoFattore(Map<String, dynamic> u) async {
    final ok = await conferma(
      context,
      'Azzera il secondo fattore',
      'Il secondo fattore di ${u['username']} (attivo dal ${formatData(_secondoFattore[u['id']])}) e i suoi codici '
          'di recupero non varranno più e le sue sessioni aperte si chiuderanno. Se è amministratore, al prossimo '
          'accesso dovrà attivarlo di nuovo con l\'app di autenticazione. Continuare?',
    );
    if (!ok || !mounted) return;
    try {
      await apiDi(context).delete('/api/v1/amministrazione/secondo-fattore/${u['id']}');
      if (!mounted) return;
      mostraMessaggio(context, 'Secondo fattore di ${u['username']} azzerato');
      _caricaSecondoFattore();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Map<String, dynamic>? get _gruppoVisitatori {
    for (final g in _gruppi) {
      if (g['codice'] == 'VISITATORI') return g;
    }
    return null;
  }

  Map<String, dynamic>? get _gruppoScelto {
    for (final g in _gruppi) {
      if (g['id'] == _gruppo) return g;
    }
    return null;
  }

  List<Map<String, dynamic>> _utentiDi(Object? gruppoId) => [
        for (final u in _utenti)
          if (u['gruppo_id'] == gruppoId) u,
      ];

  Future<void> _sposta(String utenteId, String? gruppoId) async {
    setState(() => _invio = true);
    try {
      await apiDi(context).put('/api/v1/amministrazione/utenti/$utenteId/gruppo', {'gruppo_id': gruppoId});
      if (!mounted) return;
      setState(() {
        if (gruppoId == null) {
          _membro = null;
          _visitatore = utenteId;
        } else {
          _visitatore = null;
          _membro = utenteId;
        }
      });
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _invio = false);
    }
  }

  Future<void> _modifica([Map<String, dynamic>? u]) async {
    final nuovo = u == null;
    final locale = nuovo || u['origine'] == 'LOCALE';
    final username = TextEditingController(text: u?['username'] as String? ?? '');
    final nome = TextEditingController(text: u?['nome_completo'] as String? ?? '');
    final email = TextEditingController(text: u?['email'] as String? ?? '');
    final password = TextEditingController();
    var attivo = u?['attivo'] != false;
    final api = apiDi(context);
    // un nuovo utente va nel gruppo selezionato (se c'è), altrimenti in Visitatori
    final gruppo = _gruppoScelto ?? _gruppoVisitatori;
    final amministratore = gruppo?['codice'] == 'ADMIN';

    Future<void> salva() async {
      final nomeCompleto = nome.text.trim().isEmpty ? null : nome.text.trim();
      final mail = email.text.trim().isEmpty ? null : email.text.trim();
      if (nuovo) {
        await api.post('/api/v1/ente/utenti', {
          'username': username.text.trim(),
          'nome_completo': nomeCompleto,
          'email': mail,
          'password': password.text,
          'gruppo_id': gruppo?['id'],
        });
      } else {
        await api.put('/api/v1/ente/utenti/${u['id']}', {
          'nome_completo': locale ? nomeCompleto : u['nome_completo'],
          'email': locale ? mail : u['email'],
          'attivo': attivo,
        });
      }
    }

    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => _FinestraSalvataggio(
        titolo: nuovo ? 'Nuovo utente dell\'app' : 'Utente ${u['username']}',
        azione: 'Salva',
        campi: [username, nome, email, password],
        controlla: () => nuovo
            ? (username.text.trim().isEmpty
                ? 'Inserire il nome utente.'
                : erroreNuovaPassword(password.text, amministratore: amministratore))
            : null,
        salva: salva,
        contenuto: (aggiorna) => [
          if (nuovo) ...[
            Text('Gruppo: ${gruppo?['nome'] ?? 'Visitatori'}'),
            TextField(controller: username, decoration: const InputDecoration(labelText: 'Nome utente')),
          ],
          if (!locale)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(u['origine'] == 'OIDC'
                  ? 'Utente di Keycloak: nome ed email vengono da Keycloak a ogni accesso.'
                  : 'Utente di Active Directory: nome ed email vengono dal dominio a ogni accesso.'),
            ),
          if (locale) ...[
            TextField(controller: nome, decoration: const InputDecoration(labelText: 'Nome e cognome')),
            TextField(controller: email, decoration: const InputDecoration(labelText: 'Email')),
            if (nuovo)
              _CampoPassword(
                controller: password,
                etichetta: 'Password iniziale',
                aggiorna: aggiorna,
                amministratore: amministratore,
                aiuto: '${aiutoPassword(amministratore: amministratore)}. L\'utente la cambierà al primo accesso.',
              ),
          ],
          if (!nuovo)
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Attivo'),
              subtitle: const Text('Un utente disattivato non accede e le sue sessioni si chiudono'),
              value: attivo,
              onChanged: (v) => aggiorna(() => attivo = v),
            ),
        ],
      ),
    );
    if (ok == true && mounted) _carica();
  }

  Future<void> _reimpostaPassword(Map<String, dynamic> u) async {
    final password = TextEditingController();
    final amministratore = (u['gruppo_id'] != null && _gruppi.any((g) => g['id'] == u['gruppo_id'] && g['codice'] == 'ADMIN'));
    final api = apiDi(context);
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => _FinestraSalvataggio(
        titolo: 'Nuova password per ${u['username']}',
        azione: 'Imposta',
        campi: [password],
        controlla: () => erroreNuovaPassword(password.text, amministratore: amministratore),
        salva: () => api.put('/api/v1/ente/utenti/${u['id']}/password', {'password': password.text}),
        contenuto: (aggiorna) => [
          _CampoPassword(
            controller: password,
            etichetta: 'Nuova password',
            aggiorna: aggiorna,
            amministratore: amministratore,
            aiuto: '${aiutoPassword(amministratore: amministratore)}. Le sessioni aperte '
                'dell\'utente si chiudono e al prossimo accesso dovrà sceglierne una propria.',
          ),
        ],
      ),
    );
    if (ok == true && mounted) mostraMessaggio(context, 'Password reimpostata');
  }

  List<Widget> _azioniUtente(Map<String, dynamic> u) => [
        IconButton(
          tooltip: 'Modifica',
          icon: const Icon(Icons.edit_outlined, size: 18),
          onPressed: () => _modifica(u),
        ),
        if (u['origine'] == 'LOCALE')
          IconButton(
            tooltip: 'Reimposta la password',
            icon: const Icon(Icons.key, size: 18),
            onPressed: () => _reimpostaPassword(u),
          ),
        // AURA, server MCP: chiavi personali dell'utente per gli strumenti MCP (create dall'amministratore)
        IconButton(
          tooltip: 'Chiavi per strumenti MCP',
          icon: const Icon(Icons.vpn_key_outlined, size: 18),
          onPressed: () => mostraChiaviMcp(context, utente: u),
        ),
        if (_secondoFattore.containsKey(u['id']))
          IconButton(
            tooltip: 'Azzera secondo fattore',
            icon: const Icon(Icons.phonelink_erase, size: 18),
            onPressed: () => _azzeraSecondoFattore(u),
          ),
      ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      floatingActionButton: FloatingActionButton.extended(
        heroTag: 'utenti',
        onPressed: () => _modifica(),
        icon: const Icon(Icons.person_add),
        label: const Text('Nuovo utente dell\'app'),
      ),
      body: FutureBuilder<void>(
        future: _caricamento,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) {
            return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
          }
          if (snap.hasError) {
            return Center(
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                Semantics(liveRegion: true, child: Text('${snap.error}')),
                TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
              ]),
            );
          }
          final visitatori = _gruppoVisitatori;
          final scelto = _gruppoScelto;
          final daAssegnare = _utentiDi(visitatori?['id']);
          final membri = scelto == null ? const <Map<String, dynamic>>[] : _utentiDi(scelto['id']);
          final gruppi = [
            for (final g in _gruppi)
              if (g['codice'] != 'VISITATORI') g,
          ];
          return Padding(
            padding: const EdgeInsets.fromLTRB(8, 8, 8, 80),
            child: TreColonne(
              sinistra: ElencoSelezionabile(
                titolo: 'Visitatori',
                scarica: scaricaUtenti('Visitatori', daAssegnare),
                voci: [for (final u in daAssegnare) voceUtente(u, azioni: _azioniUtente(u))],
                selezionato: _visitatore,
                onSeleziona: (id) => setState(() => _visitatore = id),
                vuoto: 'Nessun utente da assegnare. Chi accede la prima volta con Active Directory o '
                    'Keycloak compare qui.',
              ),
              centro: ElencoSelezionabile(
                titolo: 'Gruppi',
                intestazione: FrecceSpostamento(
                  aggiungi: (_invio || _visitatore == null || scelto == null)
                      ? null
                      : () => _sposta(_visitatore!, scelto['id'] as String),
                  togli: (_invio || _membro == null) ? null : () => _sposta(_membro!, null),
                  aiutoAggiungi: 'Sposta il visitatore selezionato nel gruppo selezionato',
                  aiutoTogli: 'Riporta l\'utente selezionato del gruppo in Visitatori',
                ),
                voci: [
                  for (final g in gruppi)
                    VoceElenco(
                      id: g['id'] as String,
                      titolo: g['nome'] as String,
                      sottotitolo: '${g['utenti']} utenti',
                      icona: g['codice'] == 'ADMIN' ? Icons.admin_panel_settings_outlined : Icons.group_outlined,
                    ),
                ],
                selezionato: _gruppo,
                onSeleziona: (id) => setState(() {
                  _gruppo = id;
                  _membro = null;
                }),
              ),
              destra: ElencoSelezionabile(
                titolo: scelto == null ? 'Gruppo' : 'Utenti di ${scelto['nome']}',
                scarica: scaricaUtenti('Utenti di ${scelto?['nome'] ?? 'nessun gruppo'}', membri),
                intestazione: scelto == null
                    ? null
                    : _IntestazioneGruppo(gruppo: scelto),
                voci: [for (final u in membri) voceUtente(u, azioni: _azioniUtente(u))],
                selezionato: _membro,
                onSeleziona: (id) => setState(() => _membro = id),
                vuoto: scelto == null ? 'Seleziona un gruppo al centro.' : 'Nessun utente nel gruppo.',
              ),
            ),
          );
        },
      ),
    );
  }
}

/// Dati del gruppo selezionato, in alto nella colonna di destra.
class _IntestazioneGruppo extends StatelessWidget {
  const _IntestazioneGruppo({required this.gruppo});

  final Map<String, dynamic> gruppo;

  @override
  Widget build(BuildContext context) {
    final voci = Map<String, dynamic>.from(gruppo['voci'] as Map);
    final usa = voci.values.where((p) => p == 'usa').length;
    final mostra = voci.values.where((p) => p == 'mostra').length;
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(gruppo['nome'] as String, style: Theme.of(context).textTheme.titleMedium),
        Text('Voci del menu: $usa da usare, $mostra in consultazione. '
            'Ruoli interni: ${(gruppo['ruoli'] as List).isEmpty ? 'nessuno' : (gruppo['ruoli'] as List).length}.'),
        const Divider(),
      ]),
    );
  }
}

/// Campo password che segnala il problema mentre si scrive (dopo il primo carattere).
class _CampoPassword extends StatelessWidget {
  const _CampoPassword({
    required this.controller,
    required this.etichetta,
    required this.aiuto,
    required this.aggiorna,
    this.amministratore = false,
  });

  final TextEditingController controller;
  final String etichetta;
  final String aiuto;
  final void Function(VoidCallback) aggiorna;
  final bool amministratore;

  @override
  Widget build(BuildContext context) {
    final errore =
        controller.text.isEmpty ? null : erroreNuovaPassword(controller.text, amministratore: amministratore);
    return TextField(
      controller: controller,
      obscureText: true,
      onChanged: (_) => aggiorna(() {}),
      decoration: InputDecoration(
        labelText: etichetta,
        helperText: aiuto,
        helperMaxLines: 3,
        errorText: errore,
        errorMaxLines: 2,
      ),
    );
  }
}

/// Finestra che salva prima di chiudersi: durante l'invio i pulsanti sono disattivati; se il
/// controllo locale o il server danno errore, la finestra resta aperta con i dati e il messaggio
/// (annunciato ai lettori di schermo). Si chiude con `true` solo a salvataggio riuscito.
class _FinestraSalvataggio extends StatefulWidget {
  const _FinestraSalvataggio({
    required this.titolo,
    required this.azione,
    required this.contenuto,
    required this.salva,
    required this.campi,
    this.controlla,
  });

  final String titolo;
  final String azione;
  final List<Widget> Function(void Function(VoidCallback) aggiorna) contenuto;
  final Future<void> Function() salva;
  final String? Function()? controlla;

  /// Controller dei campi, chiusi con la finestra (dopo l'animazione di chiusura).
  final List<TextEditingController> campi;

  @override
  State<_FinestraSalvataggio> createState() => _FinestraSalvataggioState();
}

class _FinestraSalvataggioState extends State<_FinestraSalvataggio> {
  bool _invio = false;
  String? _errore;

  @override
  void dispose() {
    for (final c in widget.campi) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _conferma() async {
    final locale = widget.controlla?.call();
    if (locale != null) {
      setState(() => _errore = locale);
      return;
    }
    setState(() {
      _invio = true;
      _errore = null;
    });
    try {
      await widget.salva();
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() {
          _invio = false;
          _errore = e.toString();
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final colori = Theme.of(context).colorScheme;
    return AlertDialog(
      title: Text(widget.titolo),
      content: SizedBox(
        width: 440,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              ...widget.contenuto(setState),
              if (_errore != null)
                Padding(
                  padding: const EdgeInsets.only(top: 12),
                  child: Semantics(
                    liveRegion: true,
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        ExcludeSemantics(child: Icon(Icons.error_outline, color: colori.error)),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(_errore!, style: TextStyle(color: colori.error)),
                        ),
                      ],
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(onPressed: _invio ? null : () => Navigator.pop(context, false), child: const Text('Annulla')),
        FilledButton(
          onPressed: _invio ? null : _conferma,
          child: _invio
              ? const SizedBox(
                  width: 18,
                  height: 18,
                  child: CircularProgressIndicator(strokeWidth: 2, semanticsLabel: 'Salvataggio in corso'),
                )
              : Text(widget.azione),
        ),
      ],
    );
  }
}
