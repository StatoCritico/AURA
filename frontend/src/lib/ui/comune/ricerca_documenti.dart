import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';

/// A2 - ricerca testuale nei documenti accessibili (`/api/v1/documenti`, api/src/routers/ricerca_documenti.py).
/// Il server applica i permessi (le regole di «I miei atti») prima di contare e mostrare: qui si
/// vede solo ciò che l'utente può aprire. Ogni risposta ha la copertura: zero risultati non provano
/// che un testo manchi (documenti in attesa, scansioni senza OCR, formati non leggibili).
class RicercaDocumentiApi {
  RicercaDocumentiApi(this.api);

  final ApiClient api;

  static const base = '/api/v1/documenti';

  /// {risultati: [{id, nome, fase, pagina, estratto, evidenza, …}], prossimo, copertura}
  Future<Map<String, dynamic>> cerca(String testo,
          {String? contrattoId, String? fase, String? ambito, int offset = 0, int limite = 10}) async =>
      await api.get('$base/cerca', query: {
        'testo': testo,
        'contratto_id': contrattoId ?? '',
        'fase': fase ?? '',
        'ambito': ambito ?? '',
        'offset': '$offset',
        'limite': '$limite',
      }) as Map<String, dynamic>;

  Future<Map<String, dynamic>> copertura({String? contrattoId}) async =>
      await api.get('$base/copertura', query: {'contratto_id': contrattoId ?? ''}) as Map<String, dynamic>;

  /// Contratti con documenti visibili: [{id, etichetta, documenti}].
  Future<List<Map<String, dynamic>>> contratti() async =>
      ((await api.get('$base/contratti')) as List).cast<Map<String, dynamic>>();

  /// {nome, pagina, pagine, testo, …}
  Future<Map<String, dynamic>> testo(String id, {int? pagina}) async =>
      await api.get('$base/$id/testo', query: {'pagina': pagina == null ? '' : '$pagina'}) as Map<String, dynamic>;
}

int _n(Map<String, dynamic> c, String k) => (c[k] as num?)?.toInt() ?? 0;

/// Copertura in una riga: «12 documenti cercati su 15: 2 scansioni senza testo (OCR), 1 in attesa».
String descriviCopertura(Map<String, dynamic> c) {
  final parti = [
    for (final (chiave, nome) in const [
      ('in_attesa', 'in attesa di lettura'),
      ('falliti', 'non letti per errore'),
      ('ocr_incompleto', 'scansioni senza testo (OCR)'),
      ('troppo_grandi', 'troppo grandi'),
      ('esclusi', 'in formati non leggibili'),
      ('parziali', 'letti solo in parte'),
    ])
      if (_n(c, chiave) > 0) '${_n(c, chiave)} $nome',
  ];
  final base = '${_n(c, 'indicizzati')} documenti cercati su ${_n(c, 'totale')}';
  return parti.isEmpty ? base : '$base: ${parti.join(', ')}';
}

/// Indicatore della copertura: spunta se tutto è stato cercato, altrimenti avviso con i dettagli;
/// nel suggerimento l'avviso che zero risultati non provano l'assenza di un testo.
class IndicatoreCopertura extends StatelessWidget {
  const IndicatoreCopertura({super.key, required this.copertura});

  final Map<String, dynamic> copertura;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context).colorScheme;
    final completa = copertura['completa'] == true;
    return Tooltip(
      message: copertura['avviso'] as String? ?? '',
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        Icon(completa ? Icons.verified_outlined : Icons.info_outline,
            size: 16, color: completa ? tema.primary : tema.tertiary),
        const SizedBox(width: 4),
        Flexible(
          child: Text(descriviCopertura(copertura),
              style: Theme.of(context).textTheme.bodySmall?.copyWith(color: tema.onSurfaceVariant)),
        ),
      ]),
    );
  }
}

/// Estratto con il testo trovato evidenziato (`evidenza`: [inizio, fine] nell'estratto).
Widget estrattoEvidenziato(BuildContext context, Map<String, dynamic> r) {
  final estratto = r['estratto'] as String? ?? '';
  final ev = (r['evidenza'] as List?)?.cast<num>();
  final stile = Theme.of(context).textTheme.bodySmall;
  if (ev == null || ev.length != 2 || ev[0] < 0 || ev[1] > estratto.length || ev[0] >= ev[1]) {
    return Text(estratto, style: stile);
  }
  final a = ev[0].toInt(), b = ev[1].toInt();
  return Text.rich(
    TextSpan(style: stile, children: [
      TextSpan(text: estratto.substring(0, a)),
      TextSpan(
        text: estratto.substring(a, b),
        style: TextStyle(
            fontWeight: FontWeight.bold, backgroundColor: Theme.of(context).colorScheme.secondaryContainer),
      ),
      TextSpan(text: estratto.substring(b)),
    ]),
  );
}

/// Casella «Cerca nei documenti» con i risultati (documento, fase, pagina, estratto) e l'anteprima.
/// Con [contrattoId] cerca nei documenti del contratto (scheda del contratto).
class CercaNeiDocumenti extends StatefulWidget {
  const CercaNeiDocumenti({super.key, this.contrattoId});

  final Object? contrattoId;

  @override
  State<CercaNeiDocumenti> createState() => _CercaNeiDocumentiState();
}

class _CercaNeiDocumentiState extends State<CercaNeiDocumenti> {
  final _testo = TextEditingController();
  final _risultati = <Map<String, dynamic>>[];
  Map<String, dynamic>? _copertura;
  String? _cercato;
  int? _prossimo;
  bool _inCorso = false;
  String? _errore;

  RicercaDocumentiApi get _api => RicercaDocumentiApi(apiDi(context));

  String? get _contratto => widget.contrattoId?.toString();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      try {
        final c = await _api.copertura(contrattoId: _contratto);
        if (mounted) setState(() => _copertura = c);
      } catch (_) {
        // la copertura arriva comunque con la prima ricerca
      }
    });
  }

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  Future<void> _cerca({bool altri = false}) async {
    final testo = altri ? _cercato! : _testo.text;
    if (testo.trim().length < 2) {
      setState(() => _errore = 'Scrivi almeno 2 caratteri');
      return;
    }
    setState(() {
      _inCorso = true;
      _errore = null;
    });
    try {
      final r = await _api.cerca(testo, contrattoId: _contratto, offset: altri ? (_prossimo ?? 0) : 0);
      if (!mounted) return;
      setState(() {
        if (!altri) _risultati.clear();
        _risultati.addAll((r['risultati'] as List).cast<Map<String, dynamic>>());
        _prossimo = (r['prossimo'] as num?)?.toInt();
        _copertura = r['copertura'] as Map<String, dynamic>? ?? _copertura;
        _cercato = testo;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _errore = e.messaggio);
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  String _dove(Map<String, dynamic> r) => [
        if (widget.contrattoId == null && r['contratto_id'] != null) 'contratto ${r['contratto_id']}',
        if (r['fase'] != null) r['fase'] as String,
        if (r['origine'] == 'atto') 'atto di AURA',
        if (r['pagina'] != null) 'pag. ${r['pagina']}',
      ].join(' · ');

  @override
  Widget build(BuildContext context) {
    final testi = Theme.of(context).textTheme;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(children: [
        Expanded(
          child: TextField(
            controller: _testo,
            maxLength: 500,
            decoration: const InputDecoration(
              labelText: 'Cerca nei documenti',
              hintText: 'Testo letterale, es. penale giornaliera',
              prefixIcon: Icon(Icons.manage_search),
              border: OutlineInputBorder(),
              counterText: '',
            ),
            onSubmitted: (_) => _cerca(),
          ),
        ),
        const SizedBox(width: 8),
        FilledButton(onPressed: _inCorso ? null : _cerca, child: const Text('Cerca')),
      ]),
      const SizedBox(height: 8),
      if (_copertura != null) IndicatoreCopertura(copertura: _copertura!),
      if (_errore != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        ),
      if (_inCorso && _risultati.isEmpty)
        const Padding(padding: EdgeInsets.all(24), child: Center(child: CircularProgressIndicator())),
      if (_cercato != null && _risultati.isEmpty && !_inCorso)
        Padding(
          padding: const EdgeInsets.only(top: 12),
          child: Text('Nessun documento contiene «$_cercato». ${_copertura?['avviso'] ?? ''}', style: testi.bodyMedium),
        ),
      if (_risultati.isNotEmpty)
        Align(
          alignment: Alignment.centerRight,
          child: ScaricaTabella(
            titolo: 'Risultati della ricerca nei documenti',
            intestazioni: const ['Documento', 'Dove', 'Pagina', 'Estratto'],
            // anche i risultati non ancora caricati a video
            righe: () async {
              while (_prossimo != null && _errore == null && mounted) {
                await _cerca(altri: true);
              }
              if (_errore != null) throw ApiException(0, _errore!); // mai un elenco incompleto senza dirlo
              return [for (final r in _risultati) [r['nome'], _dove(r), r['pagina'], r['estratto']]];
            },
          ),
        ),
      for (final r in _risultati)
        Card(
          child: ListTile(
            leading: Icon(r['origine'] == 'atto' ? Icons.edit_document : Icons.description_outlined),
            title: Text(r['nome'] as String? ?? ''),
            subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              if (_dove(r).isNotEmpty) Text(_dove(r), style: testi.labelSmall),
              estrattoEvidenziato(context, r),
            ]),
            onTap: () => apriAnteprima(context, r),
          ),
        ),
      if (_prossimo != null)
        Align(
          child: TextButton(
              onPressed: _inCorso ? null : () => _cerca(altri: true), child: const Text('Altri documenti')),
        ),
    ]);
  }
}

/// Anteprima del testo di un documento, alla pagina del risultato, con le pagine scorribili.
Future<void> apriAnteprima(BuildContext context, Map<String, dynamic> risultato) =>
    showDialog<void>(context: context, builder: (_) => _Anteprima(risultato: risultato));

class _Anteprima extends StatefulWidget {
  const _Anteprima({required this.risultato});

  final Map<String, dynamic> risultato;

  @override
  State<_Anteprima> createState() => _AnteprimaState();
}

class _AnteprimaState extends State<_Anteprima> {
  late int? _pagina = (widget.risultato['pagina'] as num?)?.toInt();
  late Future<Map<String, dynamic>> _testo = _carica();

  Future<Map<String, dynamic>> _carica() =>
      RicercaDocumentiApi(apiDi(context)).testo(widget.risultato['id'] as String, pagina: _pagina);

  void _vai(int pagina) => setState(() {
        _pagina = pagina;
        _testo = _carica();
      });

  @override
  Widget build(BuildContext context) {
    final r = widget.risultato;
    return AlertDialog(
      title: Text(r['nome'] as String? ?? 'Documento'),
      content: SizedBox(
        width: 720,
        height: 520,
        child: Caricamento<Map<String, dynamic>>(
          future: _testo,
          builder: (context, d) {
            final pagine = (d['pagine'] as num?)?.toInt();
            final pagina = (d['pagina'] as num?)?.toInt();
            final inizio = (d['inizio'] as num?)?.toInt() ?? 0;
            final testo = d['testo'] as String? ?? '';
            // evidenza del risultato, se è in questa pagina
            final a = ((r['inizio'] as num?)?.toInt() ?? -1) - inizio;
            final b = ((r['fine'] as num?)?.toInt() ?? -1) - inizio;
            final evidenza = a >= 0 && b <= testo.length && a < b;
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              if (d['percorso'] != null)
                Text(d['percorso'] as String, style: Theme.of(context).textTheme.labelSmall),
              if (pagine != null && pagina != null)
                Row(children: [
                  IconButton(
                    tooltip: 'Pagina precedente',
                    onPressed: pagina > 1 ? () => _vai(pagina - 1) : null,
                    icon: const Icon(Icons.chevron_left),
                  ),
                  Text('Pagina $pagina di $pagine'),
                  IconButton(
                    tooltip: 'Pagina successiva',
                    onPressed: pagina < pagine ? () => _vai(pagina + 1) : null,
                    icon: const Icon(Icons.chevron_right),
                  ),
                ]),
              const Divider(),
              Expanded(
                child: SingleChildScrollView(
                  child: SelectableText.rich(TextSpan(children: [
                    if (evidenza) ...[
                      TextSpan(text: testo.substring(0, a)),
                      TextSpan(
                        text: testo.substring(a, b),
                        style: TextStyle(
                            fontWeight: FontWeight.bold,
                            backgroundColor: Theme.of(context).colorScheme.secondaryContainer),
                      ),
                      TextSpan(text: testo.substring(b)),
                    ] else
                      TextSpan(text: testo),
                    if (d['troncato'] == true) const TextSpan(text: '\n[…] (anteprima limitata)'),
                  ])),
                ),
              ),
            ]);
          },
        ),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
    );
  }
}

/// Selettore «Cerca anche in:» dell'assistente: nessuno, un contratto (scelto tra quelli con
/// documenti visibili), i miei atti. [valore]: null, {'contratto_id': …} o 'miei_atti'.
class SelettoreCercaAncheIn extends StatelessWidget {
  const SelettoreCercaAncheIn({super.key, required this.valore, required this.etichetta, required this.onCambia});

  final Object? valore;
  final String? etichetta;
  final void Function(Object? valore, String? etichetta) onCambia;

  Future<void> _scegliContratto(BuildContext context) async {
    final api = RicercaDocumentiApi(apiDi(context));
    final scelto = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (c) => SimpleDialog(
        title: const Text('Cerca nei documenti del contratto'),
        children: [
          SizedBox(
            width: 480,
            height: 400,
            child: Caricamento<List<Map<String, dynamic>>>(
              future: api.contratti(),
              builder: (c, elenco) => elenco.isEmpty
                  ? const Padding(padding: EdgeInsets.all(16), child: Text('Nessun contratto con documenti visibili'))
                  : ListView(children: [
                      for (final x in elenco)
                        ListTile(
                          title: Text(x['etichetta'] as String? ?? ''),
                          subtitle: Text('${x['documenti']} documenti'),
                          onTap: () => Navigator.pop(c, x),
                        ),
                    ]),
            ),
          ),
        ],
      ),
    );
    if (scelto != null) onCambia({'contratto_id': scelto['id']}, scelto['etichetta'] as String?);
  }

  @override
  Widget build(BuildContext context) {
    final scelta = valore == null ? 'nessuno' : valore == 'miei_atti' ? 'miei_atti' : 'contratto';
    // Wrap: sul telefono il menu va sotto l'etichetta invece di uscire dallo schermo
    return Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 8, children: [
      Text('Cerca anche in:', style: Theme.of(context).textTheme.bodySmall),
      DropdownButton<String>(
        value: scelta,
        isDense: true,
        items: [
          const DropdownMenuItem(value: 'nessuno', child: Text('nessuno')),
          DropdownMenuItem(
            value: 'contratto',
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 220),
              child: Text(scelta == 'contratto' && etichetta != null ? etichetta! : 'un contratto…',
                  overflow: TextOverflow.ellipsis),
            ),
          ),
          const DropdownMenuItem(value: 'miei_atti', child: Text('i miei atti')),
        ],
        onChanged: (v) {
          if (v == 'nessuno') onCambia(null, null);
          if (v == 'miei_atti') onCambia('miei_atti', 'i miei atti');
          if (v == 'contratto') _scegliContratto(context);
        },
      ),
    ]);
  }
}
