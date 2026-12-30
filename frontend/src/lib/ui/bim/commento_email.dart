import 'package:flutter/material.dart';

import '../comuni.dart';
import 'comuni_bim.dart';
import 'persona.dart';

/// «Invia come e-mail» su un proprio commento: destinatari fra gli utenti di AURA (all'inizio l'assegnatario), anteprima di oggetto e
/// testo preparata dall'API, invio. Vero se l'e-mail è partita.
Future<bool> inviaCommento(BuildContext context, Riga segnalazione, Riga commento) async =>
    await showDialog<bool>(context: context, builder: (_) => _EmailCommento(segnalazione: '${segnalazione['id']}', commento: '${commento['id']}')) ?? false;

class _EmailCommento extends StatefulWidget {
  const _EmailCommento({required this.segnalazione, required this.commento});

  final String segnalazione, commento;

  @override
  State<_EmailCommento> createState() => _EmailCommentoState();
}

class _EmailCommentoState extends State<_EmailCommento> {
  Riga? _d;
  Object? _errore;
  bool _occupato = true;
  int _giro = 0; // un campo nuovo dopo ogni persona aggiunta

  String get _indirizzo => '$percorsoBim/segnalazioni/${widget.segnalazione}/commenti/${widget.commento}/email';

  List<Riga> get _persone => elencoDi(_d?['destinatari']);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _anteprima());
  }

  Future<void> _anteprima([List<String>? ids]) async {
    setState(() => _occupato = true);
    try {
      final d = await apiDi(context).post(_indirizzo, {'destinatari': ?ids});
      if (mounted) {
        setState(() {
          _d = Map<String, dynamic>.from(d as Map);
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _invia() async {
    setState(() => _occupato = true);
    try {
      await apiDi(context).post(_indirizzo, {'destinatari': [for (final p in _persone) '${p['id']}'], 'conferma': true});
      if (!mounted) return;
      mostraMessaggio(context, 'E-mail in partenza: la traccia è nello storico della segnalazione.');
      Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _occupato = false);
        mostraErrore(context, e);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _d, tema = Theme.of(context);
    final ids = [for (final p in _persone) '${p['id']}'];
    final pronta = d != null && d['posta'] == true && ids.isNotEmpty && _persone.every((p) => p['problema'] == null);
    return AlertDialog(
      title: const Text('Invia il commento come e-mail'),
      insetPadding: const EdgeInsets.all(16),
      content: SizedBox(
        width: 560,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (_occupato) const LinearProgressIndicator(),
            if (_errore != null) Text('$_errore', style: TextStyle(color: tema.colorScheme.error)),
            if (d != null) ...[
              if (d['posta'] != true) const Text('La posta in uscita dell\'ente non è configurata: l\'e-mail non può partire.'),
              if (ids.isEmpty) const Text('La segnalazione non è assegnata a un utente di AURA: scegli a chi scrivere.'),
              Wrap(spacing: 8, runSpacing: 4, children: [
                for (final p in _persone)
                  InputChip(
                    key: ValueKey('email-a-${p['id']}'),
                    avatar: p['problema'] == null ? null : Icon(Icons.warning_amber_outlined, size: 18, color: tema.colorScheme.error),
                    label: Text([testoDi(p['nome']), testoDi(p['problema'] ?? p['email']), if (p['accesso'] == false) 'non vede la scheda'].join(' · ')),
                    deleteButtonTooltipMessage: 'Togli',
                    onDeleted: _occupato ? null : () => _anteprima([...ids]..remove('${p['id']}')),
                  ),
              ]),
              const SizedBox(height: 8),
              CampoPersona(
                key: ValueKey('email-persona-$_giro'),
                etichetta: 'Aggiungi un destinatario',
                valore: const PersonaScelta(),
                onCambia: (p) {
                  if (p.id == null || ids.contains(p.id)) return;
                  _giro++;
                  _anteprima([...ids, p.id!]);
                },
              ),
              const SizedBox(height: 16),
              Text('Oggetto: ${testoDi(d['oggetto'])}', style: tema.textTheme.titleSmall),
              const SizedBox(height: 8),
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(border: Border.all(color: tema.colorScheme.outlineVariant), borderRadius: BorderRadius.circular(8)),
                child: SelectableText(testoDi(d['testo'])),
              ),
            ],
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Annulla')),
        FilledButton.icon(
          key: const ValueKey('email-invia'),
          onPressed: _occupato || !pronta ? null : _invia,
          icon: const Icon(Icons.send),
          label: const Text('Invia'),
        ),
      ],
    );
  }
}
