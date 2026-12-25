import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Archivi → Server MCP → sezione «Strumenti» (A5, progettazione/mikeoss_strumenti.md): gli strumenti
/// del server per l'ente con la classificazione Lettura / Scrittura. Automatica dalle annotazioni del
/// server (lettura solo se dichiara di non modificare nulla; senza annotazioni: scrittura, per
/// prudenza); l'amministratore la può correggere e può disattivare uno strumento. Gli strumenti di
/// scrittura non si eseguono mai senza l'approvazione dell'utente (Richieste da approvare).
/// API: `/api/v1/strumenti-mcp/server/<id>/strumenti`.
class StrumentiServerMcp extends StatefulWidget {
  const StrumentiServerMcp({super.key, required this.serverId, this.abilitato = true});

  final String serverId;

  /// Falso se il server non ha l'indirizzo (non si può leggere l'elenco).
  final bool abilitato;

  @override
  State<StrumentiServerMcp> createState() => _StrumentiServerMcpState();
}

class _StrumentiServerMcpState extends State<StrumentiServerMcp> {
  late Future<Map<String, dynamic>> _dati;
  Map<String, dynamic>? _ultimi;
  bool _occupato = false;

  String get _base => '/api/v1/strumenti-mcp/server/${widget.serverId}/strumenti';

  @override
  void initState() {
    super.initState();
    _dati = _leggi();
  }

  Future<Map<String, dynamic>> _leggi() async => await apiDi(context).get(_base) as Map<String, dynamic>;

  Future<void> _esegui(Future<Object?> Function() azione, [String? fatto]) async {
    setState(() => _occupato = true);
    try {
      await azione();
      final nuovi = await _leggi();
      if (!mounted) return;
      setState(() => _ultimi = nuovi);
      if (fatto != null) mostraMessaggio(context, fatto);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = apiDi(context);
    return Sezione(
      titolo: 'Strumenti',
      azioni: [
        AzioneModifica(child: OutlinedButton.icon(
          onPressed: _occupato || !widget.abilitato
              ? null
              : () => _esegui(() => api.post('$_base/aggiorna'), 'Elenco aggiornato'),
          icon: _occupato
              ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
              : const Icon(Icons.sync),
          label: const Text('Aggiorna elenco'),
        )),
      ],
      child: Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: () => setState(() => _dati = _leggi()),
        builder: (context, letti) => _elenco(_ultimi ?? letti),
      ),
    );
  }

  Widget _elenco(Map<String, dynamic> dati) {
    final tema = Theme.of(context);
    final api = apiDi(context);
    final strumenti = (dati['strumenti'] as List? ?? const []).cast<Map<String, dynamic>>();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Lettura: l\'assistente lo usa da solo. Scrittura: ogni chiamata diventa una richiesta che l\'utente '
          'approva o rifiuta (scade dopo ${dati['scadenza_minuti'] ?? 30} minuti). Senza annotazioni del server '
          'uno strumento è di scrittura. Controllo degli argomenti: ${dati['validazione'] ?? 'registra'}.',
          style: tema.textTheme.bodySmall,
        ),
        Align(
          alignment: Alignment.centerRight,
          child: ScaricaTabella.mappe(titolo: 'Strumenti MCP', elenco: strumenti, colonne: const {
            'Strumento': 'nome', 'Descrizione': 'descrizione', 'Attivo': 'attivo', 'Classificazione': 'classificazione',
            'Automatica': 'classificazione_auto', 'Corretta a mano': 'classificazione_manuale',
          }),
        ),
        if (strumenti.isEmpty)
          const Text('Nessuno strumento letto: usa «Aggiorna elenco».')
        else
          for (final s in strumenti) _strumento(s, api, tema),
      ],
    );
  }

  Widget _strumento(Map<String, dynamic> s, ApiClient api, ThemeData tema) {
    final attivo = s['attivo'] == true;
    final classificazione = s['classificazione'] as String? ?? 'scrittura';
    final manuale = s['classificazione_manuale'] != null;
    final percorso = '/api/v1/strumenti-mcp/strumenti/${s['id']}';
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: Icon(classificazione == 'lettura' ? Icons.visibility_outlined : Icons.edit_outlined,
          color: attivo ? (classificazione == 'lettura' ? tema.colorScheme.primary : tema.colorScheme.error) : null),
      title: Text('${s['nome']}',
          style: TextStyle(fontFamily: 'monospace', color: attivo ? null : tema.disabledColor)),
      subtitle: Text(
        [
          if ((s['descrizione'] as String? ?? '').isNotEmpty) s['descrizione'] as String,
          manuale ? 'Classificazione corretta a mano (automatica: ${s['classificazione_auto']})' : 'Classificazione automatica',
        ].join('\n'),
        maxLines: 3,
        overflow: TextOverflow.ellipsis,
      ),
      trailing: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(child: SegmentedButton<String>(
          segments: const [
            ButtonSegment(value: 'lettura', label: Text('Lettura')),
            ButtonSegment(value: 'scrittura', label: Text('Scrittura')),
          ],
          selected: {classificazione},
          showSelectedIcon: false,
          onSelectionChanged: _occupato
              ? null
              : (v) => _esegui(() => api.put(percorso, {
                    // tornare al valore automatico toglie la correzione manuale
                    'classificazione': v.first == s['classificazione_auto'] ? null : v.first,
                  })),
        )),
        if (manuale)
          AzioneModifica(child: IconButton(
            tooltip: 'Torna alla classificazione automatica',
            onPressed: _occupato ? null : () => _esegui(() => api.put(percorso, {'classificazione': null})),
            icon: const Icon(Icons.restart_alt),
          )),
        Tooltip(
          message: attivo ? 'Attivo: l\'assistente lo può usare' : 'Disattivato: non si chiama mai',
          child: AzioneModifica(child: Switch(
            value: attivo,
            onChanged: _occupato ? null : (v) => _esegui(() => api.put(percorso, {'attivo': v})),
          )),
        ),
      ]),
    );
  }
}
