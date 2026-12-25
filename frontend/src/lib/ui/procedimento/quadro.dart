import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../contabilita/comune.dart';
import '../contabilita/fatture_comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'quadro_versione.dart';

/// Procedimento → Quadro economico, la prima scheda: si crea prima dell'appalto, anche senza un contratto, con tutte le voci
/// dell'allegato I.7 del codice dei contratti (art. 5), nella tabella o nel modello Excel. Collegato al contratto continua per versioni.
class QuadroEconomicoPagina extends StatefulWidget {
  const QuadroEconomicoPagina({super.key, this.scegli});

  /// Per le prove: file al posto della finestra di scelta.
  final Future<FileScelto?> Function()? scegli;

  @override
  State<QuadroEconomicoPagina> createState() => _QuadroEconomicoPaginaState();
}

class _QuadroEconomicoPaginaState extends State<QuadroEconomicoPagina> {
  int? _contratto;
  bool _letto = false;
  Map<String, dynamic>? _d;
  Object? _errore;
  String? _scelto;

  String get _url => _contratto == null ? '$baseContabilita/quadri' : '$baseContabilita/contratti/$_contratto/quadri';

  Future<void> _carica() async {
    final id = _contratto;
    try {
      final r = await context.read<ApiClient>().get(id == null ? '$baseContabilita/quadri/liberi' : '$baseContabilita/contratti/$id/quadro') as Map<String, dynamic>;
      if (!mounted || id != _contratto) return;
      setState(() {
        _d = r;
        _errore = null;
        if (!_quadri.any((q) => q['id'] == _scelto)) _scelto = null;
      });
    } catch (e) {
      if (mounted && id == _contratto) setState(() => _errore = e);
    }
  }

  List<Map<String, dynamic>> get _quadri => ((_d?['quadri'] as List?) ?? const []).cast<Map<String, dynamic>>();

  Future<void> _creato(Object? r) async {
    if (r is! Map || !mounted) return;
    setState(() => _scelto = '${r['id']}');
    await _carica();
  }

  Future<void> _nuovo([Map<String, dynamic>? da]) async {
    final api = context.read<ApiClient>();
    await _creato(await showDialog<Object>(
        context: context,
        builder: (_) => _contratto == null ? FinestraQuadroIniziale(api: api, tipi: (_d!['tipi'] as Map).cast()) : FinestraNuovaVersione(api: api, url: _url, dati: _d!, da: da)));
  }

  Future<void> _daFoglio() async {
    final api = context.read<ApiClient>();
    final f = await (widget.scegli?.call() ?? scegliFile(const ['xlsx']));
    if (f == null || !mounted) return;
    try {
      final letto = await api.postMultipart('$baseContabilita/quadri/leggi-foglio', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name) as Map<String, dynamic>;
      if (!mounted) return;
      await _creato(await showDialog<Object>(
          context: context,
          builder: (_) => FinestraQuadroIniziale(
              api: api, tipi: (_d!['tipi'] as Map).cast(), letto: letto, nomeFile: f.name, url: _contratto == null ? null : _url, tipo: _d!['tipo_predefinito'] as String?)));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _collega(Map<String, dynamic> q) async {
    final fatto = await showDialog<Object>(context: context, builder: (_) => _CollegaQuadro(api: context.read<ApiClient>(), quadro: q));
    if (fatto is! Map || !mounted) return;
    mostraMessaggio(context, 'Il quadro è ora del contratto scelto');
    setState(() => _scelto = '${fatto['id']}');
    context.read<ContrattoScelto>().scegli(fatto['contratto'] as Map<String, dynamic>);
  }

  @override
  Widget build(BuildContext context) {
    final id = context.watch<ContrattoScelto>().id;
    if (id != _contratto || !_letto) {
      _contratto = id;
      _letto = true;
      _d = null;
      _errore = null;
      WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _carica() : null);
    }
    final d = _d, quadri = _quadri;
    final scelto = quadri.where((q) => q['id'] == _scelto).firstOrNull ??
        (id == null ? null : quadri.where((q) => q['vigente'] == true).firstOrNull ?? quadri.lastOrNull);
    final testi = Theme.of(context).textTheme;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        const SceltaContratto(),
        AzioneModifica(
          child: FilledButton.icon(
              key: const ValueKey('nuovo-quadro'),
              onPressed: d == null ? null : () => _nuovo(id == null ? null : scelto),
              icon: const Icon(Icons.add),
              label: Text(id == null || quadri.isEmpty ? 'Nuovo quadro' : 'Nuova versione')),
        ),
        AzioneModifica(
          child: OutlinedButton.icon(
              key: const ValueKey('quadro-da-foglio'), onPressed: d == null ? null : _daFoglio, icon: const Icon(Icons.upload_file_outlined), label: const Text('Da foglio Excel')),
        ),
        PopupMenuButton<String>(
          key: const ValueKey('modello-quadro'),
          tooltip: 'Il modello vuoto, da compilare in Excel',
          onSelected: (t) => salvaFile(context.read<ApiClient>(), '$baseContabilita/quadri/modello', 'quadro_economico_$t.xlsx', query: {'tipo': t}),
          itemBuilder: (_) => const [
            PopupMenuItem(value: 'lavori', child: Text('Lavori: tutte le voci dell\'allegato I.7')),
            PopupMenuItem(value: 'servizi_forniture', child: Text('Servizi e forniture')),
          ],
          child: const Padding(
              padding: EdgeInsets.all(8),
              child: Row(mainAxisSize: MainAxisSize.min, children: [Icon(Icons.table_view_outlined, size: 20), SizedBox(width: 6), Text('Modello Excel')])),
        ),
      ]),
      const SizedBox(height: 12),
      Text(
          id == null
              ? 'Il quadro si scrive prima dell\'appalto, anche quando il contratto non c\'è ancora: poi lo colleghi. Se il contratto c\'è già, sceglilo qui sopra.'
              : 'Ogni passaggio (affidamento, variante, assestamento) è una versione: le precedenti restano. Fatture e limiti si vedono in Riepilogo.',
          style: testi.bodySmall),
      const SizedBox(height: 12),
      if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)) else if (d == null) const LinearProgressIndicator(),
      if (d != null && id == null) ..._liberi(quadri, scelto, d),
      if (d != null && id != null && quadri.isEmpty)
        const Text('Il contratto non ha ancora un quadro economico. «Nuovo quadro» lo prepara con tutte le voci e con gli importi che AURA conosce dal contratto e dal modulo del RUP.'),
      if (d != null && id != null && scelto != null) ...[
        Wrap(spacing: 8, runSpacing: 4, children: [
          for (final q in quadri)
            ChoiceChip(
              label: Text('${q['versione']}. ${q['nome']}${q['vigente'] == true ? ' (vigente)' : ''}'),
              selected: q['id'] == scelto['id'],
              onSelected: (_) => setState(() => _scelto = '${q['id']}'),
            ),
        ]),
        const SizedBox(height: 12),
        VersioneQuadro(key: ValueKey('versione-${scelto['id']}-${scelto['updated_at']}'), quadro: scelto, dati: d, cambiato: _carica),
        if ((d['confronto'] as List?)?.any((x) => _numero(x['differenza']) != 0) ?? false)
          Sezione(
            titolo: 'Il quadro vigente rispetto a «${d['confronto_con']}»',
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              for (final x in d['confronto'] as List)
                if (_numero(x['differenza']) != 0)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 4),
                    child: Text('${x['codice']} ${x['descrizione']}: ${euro(x['prima'])} → ${euro(x['dopo'])} (${_numero(x['differenza']) > 0 ? '+' : ''}${euro(x['differenza'])} €)'),
                  ),
            ]),
          ),
      ],
    ]);
  }

  static num _numero(Object? v) => num.tryParse('$v') ?? 0;

  List<Widget> _liberi(List<Map<String, dynamic>> quadri, Map<String, dynamic>? scelto, Map<String, dynamic> d) {
    if (scelto != null) {
      return [
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          TextButton.icon(onPressed: () => setState(() => _scelto = null), icon: const Icon(Icons.arrow_back), label: const Text('Tutti i quadri')),
          Text('${scelto['oggetto']}', style: Theme.of(context).textTheme.titleMedium),
          AzioneModifica(
            child: FilledButton.tonalIcon(
                key: const ValueKey('collega-quadro'), onPressed: () => _collega(scelto), icon: const Icon(Icons.link), label: const Text('Collega al contratto')),
          ),
        ]),
        const SizedBox(height: 8),
        VersioneQuadro(key: ValueKey('versione-${scelto['id']}-${scelto['updated_at']}'), quadro: scelto, dati: d, cambiato: _carica),
      ];
    }
    return [
      Text('Quadri da collegare', style: Theme.of(context).textTheme.titleMedium),
      const SizedBox(height: 4),
      if (quadri.isEmpty) const Text('Nessuno.'),
      if (quadri.isNotEmpty)
        Align(
          alignment: Alignment.centerLeft,
          child: ScaricaTabella.mappe(titolo: 'Quadri da collegare', elenco: quadri, colonne: {
            'Oggetto': 'oggetto', 'Tipo': (q) => (d['tipi'] as Map)[q['tipo']], 'CUP': 'cup', 'Totale con IVA €': (q) => num.tryParse('${(q['totali'] as Map)['totale']}'),
          }),
        ),
      for (final q in quadri)
        Card(
          child: ListTile(
            title: Text('${q['oggetto']}'),
            subtitle: Text(['${(d['tipi'] as Map)[q['tipo']]}', if (q['cup'] != null) 'CUP ${q['cup']}', 'totale con IVA ${euro(q['totali']['totale'])} €'].join(' · ')),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => setState(() => _scelto = '${q['id']}'),
          ),
        ),
    ];
  }
}

/// Il quadro prima dell'appalto: oggetto, CUP e tipo; con [letto], le voci vengono dal foglio Excel. Con [url] il quadro è di un contratto.
class FinestraQuadroIniziale extends StatefulWidget {
  const FinestraQuadroIniziale({super.key, required this.api, required this.tipi, this.letto, this.nomeFile, this.url, this.tipo});

  final ApiClient api;
  final Map<String, dynamic> tipi;
  final Map<String, dynamic>? letto;
  final String? nomeFile, url, tipo;

  @override
  State<FinestraQuadroIniziale> createState() => _FinestraQuadroInizialeState();
}

class _FinestraQuadroInizialeState extends State<FinestraQuadroIniziale> {
  final _oggetto = TextEditingController(), _cup = TextEditingController();
  late String _tipo = widget.tipo ?? 'lavori';

  @override
  void dispose() {
    _oggetto.dispose();
    _cup.dispose();
    super.dispose();
  }

  Map<String, dynamic> get _voci => {
        if (widget.letto != null)
          'voci': [
            for (final v in widget.letto!['voci'] as List)
              {for (final k in const ['codice', 'sezione', 'descrizione', 'importo', 'aliquota_iva', 'contrattuale', 'fonte']) k: v[k]},
          ],
      };

  @override
  Widget build(BuildContext context) => FinestraModulo(
        titolo: widget.letto == null ? 'Nuovo quadro economico' : 'Quadro da ${widget.nomeFile}',
        etichetta: 'Crea',
        salva: () async {
          if (widget.url != null) return await widget.api.post(widget.url!, {'fase': 'iniziale', 'tipo': _tipo, ..._voci});
          return await widget.api.post('$baseContabilita/quadri', {'oggetto': _oggetto.text.trim(), 'cup': _cup.text.trim(), 'tipo': _tipo, ..._voci});
        },
        contenuto: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (widget.letto != null) ...[
            Text('${(widget.letto!['voci'] as List).length} voci, totale con IVA ${euro(widget.letto!['totali']['totale'])} €'),
            for (final a in widget.letto!['avvisi'] as List) Text('$a'),
            const SizedBox(height: 12),
          ],
          if (widget.url == null) ...[
            TextField(
                key: const ValueKey('oggetto-quadro'),
                controller: _oggetto,
                maxLength: 255,
                decoration: const InputDecoration(labelText: 'Oggetto del lavoro, servizio o fornitura', isDense: true)),
            const SizedBox(height: 8),
            TextField(controller: _cup, maxLength: 15, decoration: const InputDecoration(labelText: 'CUP, se c\'è già', isDense: true)),
            const SizedBox(height: 8),
          ],
          SegmentedButton<String>(
            segments: [for (final t in widget.tipi.entries) ButtonSegment(value: t.key, label: Text('${t.value}'))],
            selected: {_tipo},
            onSelectionChanged: (v) => setState(() => _tipo = v.first),
          ),
        ]),
      );
}

class _CollegaQuadro extends StatefulWidget {
  const _CollegaQuadro({required this.api, required this.quadro});

  final ApiClient api;
  final Map<String, dynamic> quadro;

  @override
  State<_CollegaQuadro> createState() => _CollegaQuadroState();
}

class _CollegaQuadroState extends State<_CollegaQuadro> {
  final _scelto = ContrattoScelto(soloLavori: true);

  @override
  void dispose() {
    _scelto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FinestraModulo(
        titolo: 'Collega al contratto',
        etichetta: 'Collega',
        salva: () async {
          if (_scelto.id == null) throw ApiException(422, 'Scegli il contratto');
          final r = await widget.api.post('$baseContabilita/quadri/${widget.quadro['id']}/collega', {'contratto_id': _scelto.id}) as Map<String, dynamic>;
          return {...r, 'contratto': _scelto.contratto};
        },
        contenuto: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('«${widget.quadro['oggetto']}» diventa una versione del quadro del contratto. Se il contratto non ne ha altre è quella vigente.'),
          const SizedBox(height: 12),
          MultiProvider(providers: [
            Provider<ApiClient>.value(value: widget.api),
            ChangeNotifierProvider<ContrattoScelto>.value(value: _scelto),
          ], child: const SceltaContratto()),
        ]),
      );
}
