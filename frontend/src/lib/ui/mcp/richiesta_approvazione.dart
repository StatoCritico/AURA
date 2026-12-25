import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';

/// Richieste di scrittura dei server MCP da approvare (A5, progettazione/mikeoss_strumenti.md).
///
/// Quando l'assistente (fase 3) chiede a un server MCP un'azione che modifica dati (strumento
/// classificato «scrittura» in Archivi → Server MCP → Strumenti), AURA non la esegue: crea una
/// richiesta in attesa. [RichiestaApprovazione] la mostra con server, strumento e argomenti ESATTI
/// in chiaro; «Approva» esegue quegli argomenti (salvati sul server, non quelli dell'app) una volta
/// sola, «Rifiuta» non esegue nulla. Solo l'utente che ha generato la richiesta la vede e la decide.
/// API: /api/v1/strumenti-mcp/richieste.
///
/// Uso nell'assistente: `RichiestaApprovazione(richiesta: r, decisa: (nuova) => ...)` con la
/// richiesta restituita da `chiama_strumento`; dal menu utente: `mostraRichiesteMcp(context)`.
class RichiestaApprovazione extends StatefulWidget {
  const RichiestaApprovazione({super.key, required this.richiesta, this.decisa});

  /// Vista della richiesta (id, server, strumento, argomenti, motivo, avviso, stato, scade_il, esito).
  final Map<String, dynamic> richiesta;

  /// Chiamata con la richiesta aggiornata dopo Approva o Rifiuta (stato eseguita, fallita, rifiutata...).
  final void Function(Map<String, dynamic> nuova)? decisa;

  @override
  State<RichiestaApprovazione> createState() => _RichiestaApprovazioneState();
}

class _RichiestaApprovazioneState extends State<RichiestaApprovazione> {
  late Map<String, dynamic> _r = widget.richiesta;
  bool _occupato = false;

  static const _stati = {
    'in_attesa': 'In attesa della tua approvazione',
    'approvata': 'Approvata: in esecuzione',
    'rifiutata': 'Rifiutata: non eseguita',
    'eseguita': 'Eseguita',
    'fallita': 'Non riuscita',
    'scaduta': 'Scaduta: non eseguita',
  };

  @override
  void didUpdateWidget(RichiestaApprovazione vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.richiesta != widget.richiesta) _r = widget.richiesta;
  }

  Future<void> _decidi(String azione) async {
    final api = apiDi(context);
    setState(() => _occupato = true);
    try {
      final nuova = await api.post('/api/v1/strumenti-mcp/richieste/${_r['id']}/$azione') as Map<String, dynamic>;
      if (!mounted) return;
      setState(() => _r = nuova);
      widget.decisa?.call(nuova);
      mostraMessaggio(context, _stati[nuova['stato']] ?? '${nuova['stato']}');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  static String _argomenti(Object? argomenti) => const JsonEncoder.withIndent('  ').convert(argomenti ?? const {});

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final stato = _r['stato'] as String? ?? 'in_attesa';
    final inAttesa = stato == 'in_attesa';
    final avviso = _r['avviso'] as Map<String, dynamic>?;
    final esito = _r['esito'] as Map<String, dynamic>?;
    final coloreStato = switch (stato) {
      'eseguita' => Colors.green.shade700,
      'in_attesa' || 'approvata' => tema.colorScheme.primary,
      _ => tema.colorScheme.error,
    };
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 6),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: avviso != null ? tema.colorScheme.error : tema.colorScheme.outlineVariant,
            width: avviso != null ? 2 : 1),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(children: [
              Icon(Icons.edit_note, color: coloreStato),
              const SizedBox(width: 8),
              Expanded(
                child: Semantics(
                  header: true,
                  child: Text('Richiesta di modifica: ${_r['strumento']}', style: tema.textTheme.titleMedium),
                ),
              ),
            ]),
            const SizedBox(height: 4),
            Semantics(
              liveRegion: true,
              child: Text(_stati[stato] ?? stato, style: TextStyle(color: coloreStato, fontWeight: FontWeight.w600)),
            ),
            if (avviso != null) ...[
              const SizedBox(height: 8),
              // avviso evidenziato (A7): nella stessa risposta l'assistente ha letto testo che sembra
              // un'istruzione per l'IA
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: tema.colorScheme.errorContainer,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(children: [
                      Icon(Icons.warning_amber, color: tema.colorScheme.onErrorContainer),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text('${avviso['testo'] ?? ''}',
                            style: TextStyle(color: tema.colorScheme.onErrorContainer, fontWeight: FontWeight.w600)),
                      ),
                    ]),
                    for (final d in (avviso['dettagli'] as List? ?? const []).cast<Map<String, dynamic>>())
                      Padding(
                        padding: const EdgeInsets.only(top: 6),
                        child: Text('${d['testo'] ?? d['fonte'] ?? ''}',
                            style: TextStyle(color: tema.colorScheme.onErrorContainer)),
                      ),
                  ],
                ),
              ),
            ],
            const SizedBox(height: 8),
            _riga('Server', '${_r['server'] ?? '—'}'),
            _riga('Strumento', '${_r['strumento'] ?? '—'}', monospazio: true),
            if ((_r['motivo'] as String? ?? '').isNotEmpty) _riga('Motivo', _r['motivo'] as String),
            if (inAttesa && _r['scade_il'] != null)
              _riga('Scade', '${formatData(_r['scade_il'])} alle ${(_r['scade_il'] as String).substring(11, 16)}'),
            const SizedBox(height: 6),
            Text('Argomenti esatti che verranno inviati:', style: tema.textTheme.labelLarge),
            const SizedBox(height: 4),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: tema.colorScheme.surfaceContainerHighest,
                borderRadius: BorderRadius.circular(8),
              ),
              child: SelectableText(_argomenti(_r['argomenti']),
                  style: const TextStyle(fontFamily: 'monospace', fontSize: 13)),
            ),
            if (esito != null && (esito['motivo'] ?? esito['testo']) != null) ...[
              const SizedBox(height: 8),
              Text('Esito: ${esito['motivo'] ?? esito['testo']}',
                  maxLines: 6, overflow: TextOverflow.ellipsis, style: tema.textTheme.bodySmall),
              if (esito['avviso'] != null)
                Text('${esito['avviso']}', style: TextStyle(color: tema.colorScheme.error)),
            ],
            if (inAttesa) ...[
              const SizedBox(height: 12),
              Wrap(spacing: 8, runSpacing: 8, children: [
                FilledButton.icon(
                  onPressed: _occupato ? null : () => _decidi('approva'),
                  icon: _occupato
                      ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.check),
                  label: const Text('Approva'),
                ),
                OutlinedButton.icon(
                  onPressed: _occupato ? null : () => _decidi('rifiuta'),
                  icon: const Icon(Icons.close),
                  label: const Text('Rifiuta'),
                ),
              ]),
              const SizedBox(height: 4),
              Text('L\'azione si esegue una sola volta, con questi argomenti, solo se approvi.',
                  style: tema.textTheme.bodySmall),
            ],
          ],
        ),
      ),
    );
  }

  Widget _riga(String etichetta, String valore, {bool monospazio = false}) => Padding(
    padding: const EdgeInsets.only(bottom: 2),
    child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      SizedBox(width: 90, child: Text('$etichetta:', style: const TextStyle(fontWeight: FontWeight.w600))),
      Expanded(child: SelectableText(valore, style: monospazio ? const TextStyle(fontFamily: 'monospace') : null)),
    ]),
  );
}

/// Finestra «Richieste da approvare» (menu utente): le richieste in attesa dell'utente collegato.
Future<void> mostraRichiesteMcp(BuildContext context) => showDialog<void>(
  context: context,
  builder: (c) => PointerInterceptor(child: const RichiesteMcpDialog()),
);

class RichiesteMcpDialog extends StatefulWidget {
  const RichiesteMcpDialog({super.key});

  @override
  State<RichiesteMcpDialog> createState() => _RichiesteMcpDialogState();
}

class _RichiesteMcpDialogState extends State<RichiesteMcpDialog> {
  late Future<List<Map<String, dynamic>>> _richieste;
  bool _tutte = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() => setState(() {
    _richieste = _leggi();
  });

  Future<List<Map<String, dynamic>>> _leggi() async {
    final r = await apiDi(context).get('/api/v1/strumenti-mcp/richieste', query: {if (_tutte) 'tutte': '1'})
        as Map<String, dynamic>;
    return (r['richieste'] as List).cast<Map<String, dynamic>>();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Richieste da approvare'),
    content: SizedBox(
      width: 640,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('Azioni che l\'assistente ha chiesto a un server MCP e che modificano dati: '
              'nessuna viene eseguita senza la tua approvazione. Le richieste scadono dopo 30 minuti.'),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Mostra anche quelle già decise'),
            value: _tutte,
            onChanged: (v) {
              _tutte = v;
              _carica();
            },
          ),
          Flexible(
            child: Caricamento<List<Map<String, dynamic>>>(
              future: _richieste,
              riprova: _carica,
              builder: (context, richieste) => richieste.isEmpty
                  ? const Padding(padding: EdgeInsets.all(16), child: Text('Nessuna richiesta.'))
                  : ListView(
                      shrinkWrap: true,
                      children: [
                        Align(
                          alignment: Alignment.centerRight,
                          child: ScaricaTabella.mappe(titolo: 'Richieste da approvare', voce: 'home', elenco: richieste, colonne: {
                            'Server': 'server', 'Strumento': 'strumento', 'Motivo': 'motivo',
                            'Stato': (r) => _RichiestaApprovazioneState._stati[r['stato']] ?? r['stato'],
                            'Scade il': 'scade_il',
                          }),
                        ),
                        for (final r in richieste) RichiestaApprovazione(key: ValueKey(r['id']), richiesta: r),
                      ],
                    ),
            ),
          ),
        ],
      ),
    ),
    actions: [
      TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Aggiorna')),
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
    ],
  );
}
