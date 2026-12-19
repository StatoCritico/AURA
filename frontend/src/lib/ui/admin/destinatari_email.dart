import 'package:flutter/material.dart';

import '../comuni.dart';

/// AURA – Amministrazione → Gruppi → «Destinatari delle e-mail» (20/12/2026): per ogni tipo di e-mail
/// che AURA manda (common/destinatari_email.py; il primo è «Attivatori»: chi riceve l'avviso che un
/// affidamento del modulo RUP è pronto) gli utenti che la ricevono. Senza nessuno scelto vale il gruppo
/// di ripiego del tipo (per gli Attivatori il gruppo Amministrativi). Un tipo può limitare la scelta a un gruppo
/// (`candidati` dell'API): gli Attivatori si scelgono solo fra gli Amministrativi.
Future<void> apriDestinatariEmail(BuildContext context) => showDialog<void>(
      context: context,
      builder: (_) => const DestinatariEmailDialog(),
    );

class DestinatariEmailDialog extends StatefulWidget {
  const DestinatariEmailDialog({super.key});

  @override
  State<DestinatariEmailDialog> createState() => _DestinatariEmailDialogState();
}

class _DestinatariEmailDialogState extends State<DestinatariEmailDialog> {
  static const _base = '/api/v1/amministrazione';
  List<Map<String, dynamic>>? _tipi;
  List<Map<String, dynamic>> _utenti = const [];
  final Map<String, Set<String>> _scelti = {};
  Map<String, dynamic> _sigle = {};
  Object? _errore;
  bool _salvataggio = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final api = apiDi(context);
      final risposta = await api.get('$_base/email-destinatari') as Map;
      final tipi = (risposta['tipi'] as List).cast<Map<String, dynamic>>();
      final utenti = (await api.get('$_base/utenti') as List).cast<Map<String, dynamic>>();
      if (!mounted) return;
      setState(() {
        _tipi = tipi;
        _sigle = (risposta['sigle'] as Map? ?? const {}).cast<String, dynamic>();
        _utenti = [for (final u in utenti) if (u['attivo'] != false) u];
        for (final t in tipi) {
          // scelti di prima fuori dal gruppo del tipo (es. Attivatori non più Amministrativi): non si ripropongono
          final ammessi = t['candidati'] is List ? {for (final c in t['candidati'] as List) '${c['id']}'} : null;
          _scelti['${t['codice']}'] = {
            for (final x in t['utenti'] as List)
              if (ammessi == null || ammessi.contains('$x')) '$x',
          };
        }
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _salva(String tipo) async {
    setState(() => _salvataggio = true);
    try {
      final r = await apiDi(context).put('$_base/email-destinatari/$tipo', {'utenti': _scelti[tipo]!.toList()});
      if (!mounted) return;
      setState(() => _tipi = ((r as Map)['tipi'] as List).cast<Map<String, dynamic>>());
      mostraMessaggio(context, 'Destinatari salvati');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvataggio = false);
    }
  }

  /// Sigla dell'operatore interno per i contratti (2-4 lettere maiuscole): va nel codice e nella cartella dei
  /// contratti assegnati all'attivatore.
  Future<void> _sigla(Map<String, dynamic> u) async {
    final testo = TextEditingController(text: '${_sigle['${u['id']}'] ?? ''}');
    final nuova = await showDialog<String>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text('Sigla per i contratti di ${u['nome_completo'] ?? u['username']}'),
        content: TextField(key: const Key('sigla'), controller: testo, maxLength: 4,
            decoration: const InputDecoration(helperText: '2-4 lettere maiuscole, unica; vuota per toglierla')), // fmt: skip
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, testo.text.trim().toUpperCase()), child: const Text('Salva')),
        ],
      ),
    );
    testo.dispose();
    if (nuova == null || !mounted) return;
    try {
      await apiDi(context).put('/api/v1/contratti/proposte/sigle/${u['id']}', {'sigla': nuova.isEmpty ? null : nuova});
      if (mounted) setState(() => _sigle['${u['id']}'] = nuova.isEmpty ? null : nuova);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// Gli utenti fra cui si scelgono i destinatari del tipo [t]: quelli del suo gruppo (`candidati`, per gli
  /// Attivatori gli Amministrativi) o, se il tipo non limita la scelta, tutti gli utenti attivi.
  List<Map<String, dynamic>> _sceglibili(Map<String, dynamic> t) => t['candidati'] is List
      ? (t['candidati'] as List).cast<Map<String, dynamic>>()
      : _utenti;

  @override
  Widget build(BuildContext context) {
    final tipi = _tipi;
    return AlertDialog(
      title: const Text('Destinatari delle e-mail di AURA'),
      content: SizedBox(
        width: 640,
        height: 520,
        child: _errore != null
            ? Text('$_errore')
            : tipi == null
                ? const Center(child: CircularProgressIndicator())
                : ListView(children: [
                    for (final t in tipi) ...[
                      Text('${t['nome']}', style: Theme.of(context).textTheme.titleMedium),
                      Text('${t['descrizione']}'),
                      Padding(
                        padding: const EdgeInsets.symmetric(vertical: 4),
                        child: Text(
                          (_scelti['${t['codice']}'] ?? const {}).isEmpty
                              ? 'Nessuno scelto: ricevono gli utenti del gruppo ${t['ripiego'] ?? '—'} '
                                  '(${(t['effettivi'] as List).length})'
                              : 'Ricevono ${(_scelti['${t['codice']}'] ?? const {}).length} utenti scelti'
                                  '${t['solo_gruppo'] != null ? ' (solo del gruppo ${t['solo_gruppo']})' : ''}',
                          style: const TextStyle(fontStyle: FontStyle.italic),
                        ),
                      ),
                      if (t['candidati'] is List && (t['candidati'] as List).isEmpty)
                        Text('Nessun utente attivo nel gruppo ${t['solo_gruppo'] ?? ''}',
                            style: TextStyle(color: Theme.of(context).colorScheme.error)),
                      for (final u in _sceglibili(t))
                        CheckboxListTile(
                          key: Key('destinatario-${t['codice']}-${u['id']}'),
                          dense: true,
                          value: _scelti['${t['codice']}']!.contains('${u['id']}'),
                          title: Text('${u['nome_completo'] ?? u['username']}'),
                          subtitle: Text('${u['email'] ?? 'senza e-mail'}'),
                          secondary: t['codice'] == 'attivatori'
                              ? TextButton(
                                  key: Key('sigla-${u['id']}'),
                                  onPressed: () => _sigla(u),
                                  child: Text('Sigla: ${_sigle['${u['id']}'] ?? '—'}'),
                                )
                              : null,
                          onChanged: (v) => setState(() => v == true
                              ? _scelti['${t['codice']}']!.add('${u['id']}')
                              : _scelti['${t['codice']}']!.remove('${u['id']}')),
                        ),
                      Align(
                        alignment: Alignment.centerRight,
                        child: FilledButton(
                          key: Key('salva-destinatari-${t['codice']}'),
                          onPressed: _salvataggio ? null : () => _salva('${t['codice']}'),
                          child: const Text('Salva'),
                        ),
                      ),
                      const Divider(),
                    ],
                  ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
    );
  }
}
