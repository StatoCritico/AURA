import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Chiamate di Contratti → Assistenti (api/src/routers/assistenti_rup.py): le associazioni
/// contratto-assistente al RUP (decisione dell'utente del 19/12/2026).
class AssistentiApi {
  AssistentiApi(this.api);

  final ApiClient api;

  static const base = '/api/v1/contratti/assistenti';

  /// {disponibile, admin, io, messaggio, associazioni, come_assistente, contratti, rup}
  Future<Map<String, dynamic>> elenco() async => await api.get(base) as Map<String, dynamic>;

  /// Crea, cambia o conferma (stesso assistente) l'assistente del contratto: la riga aggiornata.
  Future<Map<String, dynamic>> associa(Object contrattoId, String email) async =>
      await api.put('$base/$contrattoId', {'assistente_email': email}) as Map<String, dynamic>;

  Future<void> togli(Object contrattoId) => api.delete('$base/$contrattoId');
}

/// Scheda «Assistenti» di Contratti: ogni RUP associa a ciascuno dei suoi contratti un assistente al
/// RUP (dall'elenco dei RUP), che ha sul contratto gli stessi poteri del RUP; l'amministratore lo fa
/// su tutti i contratti (19/12/2026). Il server ammette solo il RUP del contratto o l'amministratore.
/// In fondo, in sola lettura, i contratti di cui l'utente stesso è assistente.
class AssistentiPage extends StatefulWidget {
  const AssistentiPage({super.key, this.solaLettura = false, this.api});

  final bool solaLettura;

  /// Per i test; altrimenti quella del contesto.
  final AssistentiApi? api;

  @override
  State<AssistentiPage> createState() => _AssistentiPageState();
}

class _AssistentiPageState extends State<AssistentiPage> {
  late final AssistentiApi _api = widget.api ?? AssistentiApi(apiDi(context));
  late Future<Map<String, dynamic>> _dati = _api.elenco()..ignore();

  Object? _contratto;
  String? _assistente;
  bool _salvataggio = false;

  void _ricarica() => setState(() => _dati = _api.elenco()..ignore());

  Future<void> _associa() async {
    final contratto = _contratto;
    final assistente = _assistente;
    if (contratto == null || assistente == null) return;
    setState(() => _salvataggio = true);
    try {
      await _api.associa(contratto, assistente);
      if (!mounted) return;
      mostraMessaggio(context, 'Assistente al RUP associato');
      setState(() {
        _contratto = null;
        _assistente = null;
      });
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvataggio = false);
    }
  }

  Future<void> _conferma(Map<String, dynamic> riga) async {
    try {
      await _api.associa(riga['contratto_id'] as Object, riga['assistente_email'] as String);
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _togli(Map<String, dynamic> riga) async {
    final ok = await conferma(context, 'Togli l\'assistente',
        'Togliere ${riga['assistente']} come assistente al RUP del contratto ${riga['codice']}? '
        'Non avrà più i poteri del RUP su questo contratto.');
    if (!ok) return;
    try {
      await _api.togli(riga['contratto_id'] as Object);
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _modifica(Map<String, dynamic> riga) => setState(() {
        _contratto = riga['contratto_id'];
        _assistente = riga['assistente_email'] as String?;
      });

  @override
  Widget build(BuildContext context) {
    return Caricamento<Map<String, dynamic>>(
      future: _dati,
      riprova: _ricarica,
      builder: (context, dati) {
        if (dati['disponibile'] != true) {
          return Center(child: Padding(
            padding: const EdgeInsets.all(24),
            child: Text('${dati['messaggio'] ?? 'Funzione non disponibile'}', textAlign: TextAlign.center),
          ));
        }
        final associazioni = (dati['associazioni'] as List? ?? const []).cast<Map<String, dynamic>>();
        final come = (dati['come_assistente'] as List? ?? const []).cast<Map<String, dynamic>>();
        final contratti = (dati['contratti'] as List? ?? const []).cast<Map<String, dynamic>>();
        final rup = (dati['rup'] as List? ?? const []).cast<Map<String, dynamic>>();
        final admin = dati['admin'] == true;
        return ListView(padding: const EdgeInsets.all(16), children: [
          Text(
            admin
                ? 'Come amministratore associ un assistente al RUP a qualunque contratto. L\'assistente ha sul '
                    'contratto gli stessi poteri del RUP (atti, eliminazione nelle fasi del RUP); un solo assistente '
                    'per contratto, scelto tra i RUP attivi.'
                : 'Associa a ciascuno dei tuoi contratti un assistente al RUP: ha sul contratto i tuoi stessi poteri '
                    '(atti, eliminazione nelle fasi del RUP). Un solo assistente per contratto, scelto tra i RUP attivi.',
          ),
          if (dati['messaggio'] != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text('${dati['messaggio']}', style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ),
          const SizedBox(height: 16),
          if (contratti.isNotEmpty) _nuova(contratti, rup),
          const SizedBox(height: 16),
          _titolo(admin ? 'Associazioni di tutti i contratti' : 'Associazioni dei tuoi contratti', associazioni),
          const SizedBox(height: 8),
          if (associazioni.isEmpty)
            const Text('Nessun assistente associato.')
          else
            _tabella(associazioni, modificabile: true),
          const SizedBox(height: 24),
          _titolo('Contratti di cui sei assistente al RUP', come),
          const SizedBox(height: 8),
          if (come.isEmpty) const Text('Nessuno.') else _tabella(come, modificabile: false),
        ]);
      },
    );
  }

  Widget _titolo(String titolo, List<Map<String, dynamic>> righe) => Row(children: [
        Flexible(child: Text(titolo, style: Theme.of(context).textTheme.titleMedium)),
        if (righe.isNotEmpty)
          ScaricaTabella(
            titolo: titolo,
            consultazione: widget.solaLettura ? true : null,
            intestazioni: const ['Codice', 'Titolo', 'RUP', 'Assistente al RUP', 'Segnalazioni'],
            righe: () => [
              for (final r in righe) [r['codice'], r['titolo'], r['rup'], r['assistente'], (r['avvisi'] as List? ?? const []).join('; ')],
            ],
          ),
      ]);

  Widget _nuova(List<Map<String, dynamic>> contratti, List<Map<String, dynamic>> rup) {
    String etichettaContratto(Map<String, dynamic> c) =>
        '${c['codice'] ?? ''} – ${c['titolo'] ?? ''}${c['assistente_email'] != null ? ' (ha già un assistente)' : ''}';
    return Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.end, children: [
      SizedBox(
        width: 460,
        child: DropdownMenu<Object?>(
          key: ValueKey('contratto-$_contratto'),
          label: const Text('Contratto'),
          initialSelection: _contratto,
          expandedInsets: EdgeInsets.zero,
          enableFilter: true,
          requestFocusOnTap: true,
          menuHeight: 360,
          dropdownMenuEntries: [
            for (final c in contratti) DropdownMenuEntry<Object?>(value: c['id'], label: etichettaContratto(c)),
          ],
          onSelected: (v) => setState(() => _contratto = v),
        ),
      ),
      SizedBox(
        width: 320,
        child: DropdownMenu<String?>(
          key: ValueKey('assistente-$_assistente'),
          label: const Text('Assistente al RUP'),
          initialSelection: _assistente,
          expandedInsets: EdgeInsets.zero,
          enableFilter: true,
          requestFocusOnTap: true,
          menuHeight: 360,
          dropdownMenuEntries: [
            for (final r in rup)
              DropdownMenuEntry<String?>(value: r['email'] as String?, label: '${r['nome'] ?? r['email']}'),
          ],
          onSelected: (v) => setState(() => _assistente = v),
        ),
      ),
      AzioneModifica(
        consultazione: widget.solaLettura,
        child: FilledButton.icon(
          onPressed: _contratto == null || _assistente == null || _salvataggio ? null : _associa,
          icon: const Icon(Icons.person_add_alt),
          label: const Text('Associa'),
        ),
      ),
    ]);
  }

  Widget _tabella(List<Map<String, dynamic>> righe, {required bool modificabile}) {
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: TabellaLettura(DataTable(
        columns: [
          const DataColumn(label: Text('Codice')),
          const DataColumn(label: Text('Titolo')),
          const DataColumn(label: Text('RUP')),
          const DataColumn(label: Text('Assistente al RUP')),
          const DataColumn(label: Text('Segnalazioni')),
          if (modificabile) const DataColumn(label: Text('Azioni')),
        ],
        rows: [
          for (final r in righe)
            DataRow(cells: [
              DataCell(Text('${r['codice'] ?? ''}')),
              DataCell(ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 380),
                child: Text('${r['titolo'] ?? ''}', overflow: TextOverflow.ellipsis),
              )),
              DataCell(Text('${r['rup'] ?? ''}')),
              DataCell(Text('${r['assistente'] ?? ''}')),
              DataCell(_avvisi(r)),
              if (modificabile)
                DataCell(Row(mainAxisSize: MainAxisSize.min, children: [
                  if ((r['avvisi'] as List? ?? const []).isNotEmpty)
                    AzioneModifica(
                      consultazione: widget.solaLettura,
                      child: TextButton(onPressed: () => _conferma(r), child: const Text('Conferma')),
                    ),
                  AzioneModifica(
                    consultazione: widget.solaLettura,
                    child: IconButton(
                      tooltip: 'Cambia l\'assistente',
                      onPressed: () => _modifica(r),
                      icon: const Icon(Icons.edit_outlined),
                    ),
                  ),
                  AzioneModifica(
                    consultazione: widget.solaLettura,
                    child: IconButton(
                      tooltip: 'Togli l\'assistente',
                      onPressed: () => _togli(r),
                      icon: const Icon(Icons.person_remove_outlined),
                    ),
                  ),
                ])),
            ]),
        ],
      )),
    );
  }

  Widget _avvisi(Map<String, dynamic> r) {
    final avvisi = (r['avvisi'] as List? ?? const []).cast<String>();
    if (avvisi.isEmpty) return const Text('—');
    return Tooltip(
      message: avvisi.join('\n'),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        Icon(Icons.warning_amber, color: Theme.of(context).colorScheme.error, size: 18),
        const SizedBox(width: 4),
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 320),
          child: Text(avvisi.join('; '), overflow: TextOverflow.ellipsis),
        ),
      ]),
    );
  }
}
