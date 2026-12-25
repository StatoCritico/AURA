import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';

/// Sigla dell'operatore interno per i contratti (2-4 lettere maiuscole): va nel codice e nella cartella dei contratti
/// assegnati all'attivatore. Chiede la sigla dell'utente [u] e la salva; restituisce true se è cambiata, con il
/// valore nuovo in [salvata] (null: tolta).
Future<bool> chiediSigla(BuildContext context, Map<String, dynamic> u, {String? attuale,
    required ValueChanged<String?> salvata}) async { // fmt: skip
  final nuova = await showDialog<String>(
    context: context,
    builder: (_) => _SiglaDialog(nome: '${u['nome_completo'] ?? u['username']}', attuale: attuale ?? ''),
  );
  if (nuova == null || !context.mounted) return false;
  final sigla = nuova.isEmpty ? null : nuova;
  try {
    await apiDi(context).put('/api/v1/contratti/proposte/sigle/${u['id']}', {'sigla': sigla});
    salvata(sigla);
    return true;
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return false;
  }
}

class _SiglaDialog extends StatefulWidget {
  const _SiglaDialog({required this.nome, required this.attuale});

  final String nome, attuale;

  @override
  State<_SiglaDialog> createState() => _SiglaDialogState();
}

class _SiglaDialogState extends State<_SiglaDialog> {
  late final _testo = TextEditingController(text: widget.attuale);

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text('Sigla per i contratti di ${widget.nome}'),
        content: TextField(key: const Key('sigla'), controller: _testo, maxLength: 4, autofocus: true,
            decoration: const InputDecoration(helperText: '2-4 lettere maiuscole, unica; vuota: AURA rimette le iniziali, se sono libere')), // fmt: skip
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(key: const Key('salva-sigla'),
              onPressed: () => Navigator.pop(context, _testo.text.trim().toUpperCase()), child: const Text('Salva')), // fmt: skip
        ],
      );
}

/// Dopo l'accesso di un amministratore (23/12/2026): se degli Amministrativi non hanno la sigla per i contratti lo
/// dice e permette di assegnarla subito. Un errore non disturba: l'avviso torna all'accesso successivo.
Future<void> avvisaSigleMancanti(BuildContext context, ApiClient api) async {
  final List<Map<String, dynamic>> utenti;
  try {
    final r = await api.get('/api/v1/contratti/proposte/sigle/mancanti');
    utenti = ((r as Map)['utenti'] as List).cast<Map<String, dynamic>>();
  } catch (_) {
    return;
  }
  if (utenti.isEmpty || !context.mounted) return;
  await showDialog<void>(context: context, builder: (_) => SigleMancantiDialog(utenti: utenti));
}

class SigleMancantiDialog extends StatefulWidget {
  const SigleMancantiDialog({super.key, required this.utenti});

  final List<Map<String, dynamic>> utenti;

  @override
  State<SigleMancantiDialog> createState() => _SigleMancantiDialogState();
}

class _SigleMancantiDialogState extends State<SigleMancantiDialog> {
  final Map<String, String> _assegnate = {};

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Amministrativi senza sigla'),
        content: SizedBox(
          width: 560,
          child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Senza la sigla di due lettere non possono creare i contratti né riceverli da un collega. AURA mette da sola '
                'le iniziali di nome e cognome: qui restano quelli con iniziali uguali ad altri o senza un nome completo.'),
            const SizedBox(height: 8),
            for (final u in widget.utenti)
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: Text('${u['nome_completo'] ?? u['username']}'),
                subtitle: Text('${u['email'] ?? u['username']}'),
                trailing: _assegnate['${u['id']}'] != null
                    ? Text('Sigla: ${_assegnate['${u['id']}']}')
                    : OutlinedButton(
                        key: Key('assegna-sigla-${u['id']}'),
                        onPressed: () => chiediSigla(context, u, salvata: (s) {
                          if (mounted && s != null) setState(() => _assegnate['${u['id']}'] = s);
                        }),
                        child: const Text('Assegna la sigla'),
                      ),
              ),
            const SizedBox(height: 8),
            Text('Si cambia anche in Amministrazione → Organizzazione → Destinatari delle e-mail.', style: Theme.of(context).textTheme.bodySmall),
          ])),
        ),
        actions: [
          ScaricaTabella.mappe(titolo: 'Amministrativi senza sigla', voce: 'amministrazione.gruppi', elenco: widget.utenti, colonne: {
            'Nome': (u) => u['nome_completo'] ?? u['username'], 'E-mail': 'email', 'Sigla assegnata': (u) => _assegnate['${u['id']}'],
          }),
          TextButton(key: const Key('chiudi-sigle'), onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
        ],
      );
}
