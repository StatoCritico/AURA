import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune.dart';

const _percorso = '$baseContabilita/collegamento';

/// Confronto con il gestionale o con la cartella: anteprima, scelta delle righe, registrazione.
class SincronizzaSezione extends StatefulWidget {
  const SincronizzaSezione({super.key, required this.attivo, required this.cartella, required this.suFatto});

  final bool attivo;
  final bool cartella;
  final VoidCallback suFatto;

  @override
  State<SincronizzaSezione> createState() => _SincronizzaSezioneState();
}

class _SincronizzaSezioneState extends State<SincronizzaSezione> {
  DateTime? _dal;
  DateTime? _al;
  bool _soloContratto = false;
  bool _occupato = false;
  Map<String, dynamic>? _anteprima;
  Map<String, dynamic> _filtri = const {}; // quelli dell'anteprima mostrata: la conferma usa gli stessi
  final Set<String> _scelte = {};

  static const _nomi = {
    'nuova': 'nuova',
    'aggiorna': 'da aggiornare',
    'senza_contratto': 'senza contratto',
    'tolta': 'tolta in AURA',
    'errore': 'errore',
    'invariata': 'già a posto',
  };

  @override
  void initState() {
    super.initState();
    final oggi = DateTime.now();
    _al = DateTime(oggi.year, oggi.month, oggi.day);
    _dal = DateTime(oggi.year, oggi.month - 3, oggi.day);
  }

  Future<void> _chiama(bool registra) async {
    final contratto = context.read<ContrattoScelto>().id;
    if (!registra && _soloContratto && contratto == null) {
      mostraErrore(context, 'Scegli il contratto o togli il filtro');
      return;
    }
    setState(() => _occupato = true);
    try {
      if (!registra) {
        _filtri = {
          if (_dal != null) 'dal': isoData(_dal!),
          if (_al != null) 'al': isoData(_al!),
          if (_soloContratto) 'contratto_id': contratto,
        };
      }
      final r = await context.read<ApiClient>().post('$_percorso/sincronizza', {
        ..._filtri,
        'conferma': registra,
        if (registra)
          'righe': {
            for (final x in _righe)
              if (_scelte.contains(x['chiave'])) x['chiave']: x['impronta'],
          },
      }) as Map<String, dynamic>;
      if (!mounted) return;
      if (registra) {
        final fermate = (r['non_salvate'] as List).cast<Map<String, dynamic>>();
        setState(() {
          _anteprima = null;
          _scelte.clear();
        });
        mostraMessaggio(context, '${r['registrate']} fatture registrate, ${r['aggiornate']} aggiornate'
            '${fermate.isEmpty ? '' : '; ${fermate.length} non riuscite: vedi il registro'}');
        widget.suFatto();
      } else {
        setState(() {
          _anteprima = r;
          _scelte
            ..clear()
            ..addAll([for (final x in _righe) if (x['consigliata'] == true) '${x['chiave']}']);
        });
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  List<Map<String, dynamic>> get _righe => ((_anteprima?['righe'] ?? const []) as List).cast<Map<String, dynamic>>();

  Widget _data(String nome, DateTime? v, ValueChanged<DateTime?> cambia) => Row(mainAxisSize: MainAxisSize.min, children: [
        Flexible(
          child: OutlinedButton.icon(
            icon: const Icon(Icons.event_outlined),
            label: Text('$nome: ${v == null ? 'tutto' : giorno(isoData(v))}'),
            onPressed: () async {
              final d = await scegliData(context, v);
              if (d != null && mounted) setState(() => cambia(d));
            },
          ),
        ),
        if (v != null) IconButton(tooltip: 'Togli', icon: const Icon(Icons.clear), onPressed: () => setState(() => cambia(null))),
      ]);

  Widget _riga(Map<String, dynamic> x) {
    final applicabile = x['applicabile'] == true, chiave = '${x['chiave']}';
    final titolo = x['numero'] == null ? chiave : 'n. ${x['numero']} del ${giorno(x['data'])} – ${x['fornitore'] ?? 'fornitore non indicato'}';
    final dettagli = [
      if (x['totale'] != null) '${euro(x['totale'])} €',
      if ((x['cig'] as List).isNotEmpty) 'CIG ${(x['cig'] as List).join(', ')}',
      if ((x['contratti'] as List).isNotEmpty) 'contratto ${(x['contratti'] as List).join(', ')}',
      if (x['messaggio'] != null) '${x['messaggio']}',
    ];
    return CheckboxListTile(
      key: ValueKey('riga-$chiave'),
      dense: true,
      contentPadding: EdgeInsets.zero,
      controlAffinity: ListTileControlAffinity.leading,
      value: _scelte.contains(chiave),
      onChanged: applicabile && !_occupato && !soloConsultazione(context)
          ? (v) => setState(() => v == true ? _scelte.add(chiave) : _scelte.remove(chiave))
          : null,
      title: Text('$titolo · ${_nomi[x['esito']] ?? x['esito']}'),
      subtitle: Text(dettagli.join(' · ')),
    );
  }

  @override
  Widget build(BuildContext context) {
    final a = _anteprima, tema = Theme.of(context);
    final conteggi = (a?['conteggi'] ?? const {}) as Map;
    return Sezione(
      titolo: 'Sincronizza',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(widget.attivo
            ? 'Prima vedi che cosa cambierebbe, poi registri le righe che scegli.'
            : 'Attiva il collegamento per cercare le fatture nuove.'),
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          _data('Dal', _dal, (v) => _dal = v),
          _data('Al', _al, (v) => _al = v),
          FilterChip(
            label: const Text('Un solo contratto'),
            selected: _soloContratto,
            onSelected: (v) => setState(() => _soloContratto = v),
          ),
        ]),
        if (_soloContratto) const Padding(padding: EdgeInsets.only(top: 8), child: SceltaContratto()),
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 8, children: [
          AzioneModifica(
            child: OutlinedButton.icon(
              key: const ValueKey('anteprima'),
              onPressed: widget.attivo && !_occupato ? () => _chiama(false) : null,
              icon: _occupato
                  ? const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.compare_arrows),
              label: const Text('Anteprima'),
            ),
          ),
          if (a != null)
            AzioneModifica(
              child: FilledButton.icon(
                key: const ValueKey('registra'),
                onPressed: _occupato || _scelte.isEmpty ? null : () => _chiama(true),
                icon: const Icon(Icons.playlist_add_check),
                label: Text('Registra le ${_scelte.length} scelte'),
              ),
            ),
        ]),
        if (a != null) ...[
          const SizedBox(height: 8),
          Text(conteggi.isEmpty
              ? 'Nessuna fattura trovata con questi filtri.'
              : conteggi.entries.map((e) => '${_nomi[e.key] ?? e.key}: ${e.value}').join(' · ')),
          for (final x in [...a['errori'] as List, ...a['avvisi'] as List]) Text('• $x', style: TextStyle(color: tema.colorScheme.error)),
          for (final x in _righe.take(300)) _riga(x),
          if (_righe.length > 300) Text('Altre ${_righe.length - 300} righe non mostrate: restringi il periodo.'),
        ],
      ]),
    );
  }
}

/// Registro dei giri e liquidazioni mandate al gestionale (con quelle dall'esito incerto da chiudere).
class RegistroSezione extends StatefulWidget {
  const RegistroSezione({super.key});

  @override
  State<RegistroSezione> createState() => _RegistroSezioneState();
}

class _RegistroSezioneState extends State<RegistroSezione> {
  late Future<List<Map<String, dynamic>>> _dati;

  @override
  void initState() {
    super.initState();
    _dati = _carica();
  }

  Future<List<Map<String, dynamic>>> _carica({bool tutte = false}) async {
    final api = context.read<ApiClient>();
    final giri = await api.get('$_percorso/sincronizzazioni', query: {if (tutte) 'righe': 'tutte'}) as Map<String, dynamic>;
    return (giri['giri'] as List).cast<Map<String, dynamic>>();
  }

  String _riassunto(Map<String, dynamic> g) {
    final c = (g['conteggi'] ?? const {}) as Map, trovate = (c['trovate'] ?? const {}) as Map;
    return [
      if (c['registrate'] != null) '${c['registrate']} registrate, ${c['aggiornate']} aggiornate',
      if (c['registrate'] == null && trovate['nuova'] != null) '${trovate['nuova']} nuove da confermare',
      if (c['registrate'] == null && trovate['aggiorna'] != null) '${trovate['aggiorna']} aggiornamenti da confermare',
      g['origine'] == 'periodica' ? 'giro periodico' : 'da ${g['utente'] ?? 'un utente'}',
    ].join(' · ');
  }

  @override
  Widget build(BuildContext context) => Sezione(
        titolo: 'Registro',
        child: Caricamento<List<Map<String, dynamic>>>(
          future: _dati,
          riprova: () => setState(() => _dati = _carica()),
          builder: (context, giri) {
            final errore = Theme.of(context).colorScheme.error;
            return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              if (giri.isEmpty) const Text('Nessuna sincronizzazione.'),
              if (giri.isNotEmpty)
                ScaricaTabella.mappe(titolo: 'Sincronizzazioni', elenco: giri, limite: 50, tutte: () => _carica(tutte: true), colonne: {
                  'Avviata il': 'avviata_il', 'Esito': 'esito', 'Riassunto': (g) => _riassunto(g as Map<String, dynamic>), 'Dal': 'dal', 'Al': 'al',
                  'Errori': (g) => (g['errori'] as List).join('; '),
                }),
              for (final g in giri)
                ExpansionTile(
                  key: ValueKey('giro-${g['id']}'),
                  tilePadding: EdgeInsets.zero,
                  dense: true,
                  leading: Icon(
                    g['esito'] == 'OK' ? Icons.check_circle_outline : Icons.error_outline,
                    color: g['esito'] == 'OK' ? Colors.green.shade800 : errore,
                  ),
                  title: Text('${formatData(g['avviata_il'])} · ${_riassunto(g)}'),
                  childrenPadding: const EdgeInsets.only(left: 16, bottom: 8),
                  expandedCrossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    if (g['dal'] != null || g['al'] != null) Text('Periodo: ${giorno(g['dal'])} – ${giorno(g['al'])}'),
                    if ((g['errori'] as List).isEmpty) const Text('Nessun errore.'),
                    for (final e in g['errori'] as List) SelectableText('• $e'),
                    for (final e in (((g['conteggi'] ?? const {}) as Map)['avvisi'] ?? const []) as List) SelectableText('• $e'),
                  ],
                ),
            ]);
          },
        ),
      );
}
