import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune.dart';
import '../procedimento/file_lavori.dart' show FinestraImportoDaFile;
import '../procedimento/indici_tol.dart' show FinestraScegliTol;
import 'firmati.dart';

const _base = '$baseContabilita/revisioni';

/// Revisione prezzi → Revisione (in Contabilità e in Procedimento): SAL revisionali del contratto. L'importo viene da un file o
/// si scrive, gli indici dalle TOL o dalla fonte ufficiale;
/// il conto lo fa l'API (common/contabilita/revisione.py).
class RevisionePagina extends StatefulWidget {
  const RevisionePagina({super.key});

  @override
  State<RevisionePagina> createState() => _RevisionePaginaState();
}

class _RevisionePaginaState extends State<RevisionePagina> {
  int? _contratto;
  Map<String, dynamic>? _dati;
  Object? _errore;

  Future<void> _carica(int id) async {
    try {
      final r = await context.read<ApiClient>().get('$_base/contratto/$id') as Map<String, dynamic>;
      if (!mounted || id != _contratto) return;
      setState(() {
        _dati = r;
        _errore = null;
      });
    } catch (e) {
      if (mounted && id == _contratto) setState(() => _errore = e);
    }
  }

  Future<void> _apri([Map<String, dynamic>? r]) async {
    final fatto = await showDialog<bool>(
        context: context, builder: (_) => FinestraRevisione(api: context.read<ApiClient>(), contrattoId: _contratto!, revisione: r));
    if (fatto == true && mounted) await _carica(_contratto!);
  }

  Future<void> _elimina(Map<String, dynamic> r) async {
    if (!await conferma(context, 'Elimina la revisione', 'Togliere «${r['titolo']}»?') || !mounted) return;
    try {
      await context.read<ApiClient>().delete('$_base/${r['id']}');
      if (mounted) await _carica(_contratto!);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _scarica(Map<String, dynamic> r, String formato) async {
    try {
      await salvaFile(context.read<ApiClient>(), '$_base/${r['id']}/documento', 'revisione_prezzi.$formato', query: {'formato': formato});
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final id = context.watch<ContrattoScelto>().id;
    if (id != _contratto) {
      _contratto = id;
      _dati = null;
      _errore = null;
      if (id != null) WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _carica(id) : null);
    }
    final righe = ((_dati?['revisioni'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final testi = Theme.of(context).textTheme;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        const SceltaContratto(),
        if (id != null)
          AzioneModifica(
            child: FilledButton.icon(
                key: const ValueKey('nuova-revisione'), onPressed: _apri, icon: const Icon(Icons.add), label: const Text('Nuova revisione')),
          ),
        if (righe.isNotEmpty)
          ScaricaTabella.mappe(titolo: 'Revisioni dei prezzi', elenco: righe, colonne: {
            'Titolo': 'titolo', 'SAL n.': 'sal_numero', 'Data': 'data', 'Importo €': (r) => numero(r['importo']),
            'Variazione %': (r) => switch (numero((r['calcolo'] as Map)['variazione'])) { final v? => v * 100, _ => null },
          }),
      ]),
      const SizedBox(height: 12),
      Text(
          'Il SAL revisionale di un periodo: AURA confronta gli indici con quelli di base e applica soglia e quota del contratto. '
          'L\'importo si può prendere dal file di contabilità, gli indici dalle TOL; la clausola del contratto prevale sui valori proposti.',
          style: testi.bodySmall),
      const SizedBox(height: 12),
      if (id == null) const Text('Scegli un contratto per vedere le sue revisioni.'),
      if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (id != null && _dati == null && _errore == null) const LinearProgressIndicator(),
      if (_dati != null && righe.isEmpty) const Text('Nessuna revisione registrata per questo contratto.'),
      for (final r in righe)
        Card(
          child: ListTile(
            onTap: soloConsultazione(context) ? null : () => _apri(r),
            title: Text('${r['titolo']}'),
            subtitle: Text([
              if (r['sal_numero'] != null) 'SAL n. ${r['sal_numero']}',
              if (r['data'] != null) giorno(r['data']),
              'variazione ${euro((num.tryParse('${r['calcolo']['variazione']}') ?? 0) * 100)}%',
              '${euro(r['importo'])} €',
            ].join(' · ')),
            trailing: AzioneModifica(
              child: PopupMenuButton<String>(
                tooltip: 'Documento ed eliminazione',
                onSelected: (v) => switch (v) {
                  'elimina' => _elimina(r),
                  'firmati' => showDialog<void>(context: context, builder: (_) => FinestraFirmati(api: context.read<ApiClient>(), tipo: 'revisione', id: '${r['id']}')),
                  _ => _scarica(r, v),
                },
                itemBuilder: (_) => const [
                  PopupMenuItem(value: 'pdf', child: Text('Prospetto PDF')),
                  PopupMenuItem(value: 'xlsx', child: Text('Prospetto Excel')),
                  PopupMenuItem(value: 'ods', child: Text('Prospetto LibreOffice')),
                  PopupMenuItem(value: 'firmati', child: Text('Copie firmate…')),
                  PopupMenuItem(value: 'elimina', child: Text('Elimina')),
                ],
              ),
            ),
          ),
        ),
      if (righe.isNotEmpty)
        Padding(padding: const EdgeInsets.all(12), child: Text('Totale delle revisioni: ${euro(_dati!['totale'])} €', style: testi.titleMedium)),
    ]);
  }
}

class _Indice {
  _Indice([Map<String, dynamic> d = const {}])
      : nome = TextEditingController(text: '${d['nome'] ?? ''}'),
        peso = TextEditingController(text: _it(d['peso'])),
        pesoSal = TextEditingController(text: _it(d['peso_sal'])),
        base = TextEditingController(text: _it(d['base'])),
        periodo = TextEditingController(text: [for (final x in (d['periodo'] as List? ?? const [])) _it(x)].join('; '));

  final TextEditingController nome, peso, pesoSal, base, periodo;

  static String _it(Object? v) => '${v ?? ''}'.replaceAll('.', ',');

  Map<String, dynamic> get dati => {
        'nome': nome.text.trim(),
        'peso': numeroApi(peso.text),
        if (pesoSal.text.trim().isNotEmpty) 'peso_sal': numeroApi(pesoSal.text),
        'base': numeroApi(base.text),
        'periodo': [for (final x in periodo.text.split(RegExp(r'[;\n]'))) if (x.trim().isNotEmpty) numeroApi(x)],
      };

  void dispose() {
    for (final c in [nome, peso, pesoSal, base, periodo]) {
      c.dispose();
    }
  }
}

class FinestraRevisione extends StatefulWidget {
  const FinestraRevisione({super.key, required this.api, required this.contrattoId, this.revisione});

  final ApiClient api;
  final int contrattoId;
  final Map<String, dynamic>? revisione;

  @override
  State<FinestraRevisione> createState() => _FinestraRevisioneState();
}

class _FinestraRevisioneState extends State<FinestraRevisione> {
  late final Map<String, dynamic> _prima = (widget.revisione?['dati'] as Map?)?.cast<String, dynamic>() ?? const {};
  late final _titolo = TextEditingController(text: '${widget.revisione?['titolo'] ?? ''}');
  late final _sal = TextEditingController(text: '${widget.revisione?['sal_numero'] ?? ''}');
  late final _note = TextEditingController(text: '${widget.revisione?['note'] ?? ''}');
  late final _importo = TextEditingController(text: _Indice._it(_prima['importo_periodo']));
  late final _soglia = TextEditingController(text: _Indice._it(_prima['soglia']));
  late final _quota = TextEditingController(text: _Indice._it(_prima['quota']));
  late final List<_Indice> _indici = [
    for (final x in (_prima['indici'] as List? ?? const [{}])) _Indice((x as Map).cast<String, dynamic>()),
  ];
  late bool _tabellaC = _prima['metodo'] == 'C';
  late bool? _eccedenza = _prima['solo_eccedenza'] as bool?;
  late DateTime? _data = DateTime.tryParse('${widget.revisione?['data'] ?? ''}');
  List<Map<String, dynamic>> _regole = const [];
  Map<String, dynamic>? _calcolo;
  String? _errore;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    widget.api.get('$_base/regole').then((r) {
      if (mounted) setState(() => _regole = ((r as Map)['regole'] as List).cast<Map<String, dynamic>>());
    }, onError: (Object e) {
      if (mounted) setState(() => _errore = '$e');
    });
  }

  @override
  void dispose() {
    for (final c in [_titolo, _sal, _note, _importo, _soglia, _quota]) {
      c.dispose();
    }
    for (final i in _indici) {
      i.dispose();
    }
    super.dispose();
  }

  Map<String, dynamic> get _dati => {
        'importo_periodo': numeroApi(_importo.text),
        'soglia': numeroApi(_soglia.text),
        'quota': numeroApi(_quota.text),
        'solo_eccedenza': _eccedenza,
        if (_tabellaC) 'metodo': 'C',
        'indici': [for (final i in _indici) i.dati],
      };

  Future<void> _esegui(Future<void> Function() azione) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      await azione();
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = '$e';
          _calcolo = null;
        });
      }
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _importoDaFile() async {
    final v = await showDialog<String>(context: context, builder: (_) => FinestraImportoDaFile(api: widget.api));
    if (v != null && mounted) setState(() => _importo.text = euro(v));
  }

  Future<void> _daTol() async {
    final v = await showDialog<List<Map<String, dynamic>>>(context: context, builder: (_) => FinestraScegliTol(api: widget.api));
    if (v == null || !mounted) return;
    final vecchi = List.of(_indici);
    setState(() => _indici
      ..clear()
      ..addAll([for (final x in v) _Indice(x)]));
    WidgetsBinding.instance.addPostFrameCallback((_) {
      for (final i in vecchi) {
        i.dispose();
      }
    });
  }

  Future<void> _calcola() => _esegui(() async {
        final r = await widget.api.post('$_base/calcola', _dati) as Map<String, dynamic>;
        if (mounted) setState(() => _calcolo = r);
      });

  Future<void> _salva() => _esegui(() async {
        final d = _data;
        final corpo = {
          'titolo': _titolo.text,
          'sal_numero': _sal.text.trim(),
          'note': _note.text,
          'ordine_id': widget.revisione?['ordine_id'],
          'data': d == null ? null : '${d.year}-${'${d.month}'.padLeft(2, '0')}-${'${d.day}'.padLeft(2, '0')}',
          'dati': _dati,
        };
        final id = widget.revisione?['id'];
        id == null ? await widget.api.post('$_base/contratto/${widget.contrattoId}', corpo) : await widget.api.put('$_base/$id', corpo);
        if (mounted) Navigator.pop(context, true);
      });

  Widget _campo(TextEditingController c, String etichetta, double larghezza, {String? aiuto, String? chiave}) => SizedBox(
        width: larghezza,
        child: TextField(
            key: chiave == null ? null : ValueKey(chiave), controller: c, decoration: InputDecoration(labelText: etichetta, helperText: aiuto, isDense: true)),
      );

  @override
  Widget build(BuildContext context) {
    final k = _calcolo;
    final testi = Theme.of(context).textTheme;
    return AlertDialog(
      insetPadding: const EdgeInsets.all(12),
      title: Text(widget.revisione == null ? 'Nuova revisione dei prezzi' : 'Revisione dei prezzi'),
      content: SizedBox(
        width: 760,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
              _campo(_titolo, 'Titolo', 340, chiave: 'titolo'),
              _campo(_sal, 'SAL n.', 90),
              OutlinedButton.icon(
                icon: const Icon(Icons.event_outlined),
                label: Text(_data == null ? 'Data' : giorno(_data!.toIso8601String())),
                onPressed: () async {
                  final d = await scegliData(context, _data);
                  if (d != null && mounted) setState(() => _data = d);
                },
              ),
              _campo(_importo, 'Importo del periodo €', 220, chiave: 'importo', aiuto: 'Non il progressivo; con la sicurezza'),
              TextButton.icon(key: const ValueKey('importo-da-file'), onPressed: _importoDaFile, icon: const Icon(Icons.upload_file_outlined), label: const Text('Da un file')),
            ]),
            const SizedBox(height: 16),
            Text('Regola del contratto', style: testi.titleSmall),
            Wrap(spacing: 8, runSpacing: 8, children: [
              for (final r in _regole)
                ActionChip(
                  label: Text('${r['nome']}'),
                  onPressed: () => setState(() {
                    _soglia.text = _Indice._it(r['soglia']);
                    _quota.text = _Indice._it(r['quota']);
                    _eccedenza = r['solo_eccedenza'] as bool;
                  }),
                ),
            ]),
            const SizedBox(height: 8),
            Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
              _campo(_soglia, 'Soglia %', 90, chiave: 'soglia'),
              _campo(_quota, 'Quota %', 90, chiave: 'quota'),
              SizedBox(
                width: 260,
                child: DropdownButtonFormField<bool>(
                  key: ValueKey('eccedenza-$_eccedenza'),
                  isExpanded: true,
                  initialValue: _eccedenza,
                  decoration: const InputDecoration(labelText: 'La quota si applica a', isDense: true),
                  items: const [
                    DropdownMenuItem(value: true, child: Text('sola eccedenza')),
                    DropdownMenuItem(value: false, child: Text('intera variazione')),
                  ],
                  onChanged: (v) => setState(() => _eccedenza = v),
                ),
              ),
            ]),
            const SizedBox(height: 16),
            Text('Indici', style: testi.titleSmall),
            Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              OutlinedButton.icon(key: const ValueKey('da-tol'), onPressed: _daTol, icon: const Icon(Icons.table_chart_outlined), label: const Text('Dalle TOL del progetto')),
              FilterChip(
                  key: const ValueKey('tabella-c'), label: const Text('Tabella C: pesi del singolo SAL'), selected: _tabellaC, onSelected: (v) => setState(() => _tabellaC = v)),
            ]),
            Text('Per un periodo di più mesi scrivi gli indici separati da punto e virgola: AURA usa la media.', style: testi.bodySmall),
            for (final (n, i) in _indici.indexed)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  _campo(i.nome, 'Indice', 220),
                  _campo(i.peso, 'Peso %', 80),
                  if (_tabellaC) _campo(i.pesoSal, 'Nel SAL %', 90),
                  _campo(i.base, 'Base', 90, chiave: 'base-$n'),
                  _campo(i.periodo, 'Periodo', 180, chiave: 'periodo-$n'),
                  if (_indici.length > 1)
                    IconButton(
                        tooltip: 'Togli l\'indice',
                        icon: const Icon(Icons.close),
                        onPressed: () => setState(() => _indici.removeAt(n))),
                ]),
              ),
            TextButton.icon(
                onPressed: () => setState(() => _indici.add(_Indice())), icon: const Icon(Icons.add), label: const Text('Aggiungi un indice')),
            _campo(_note, 'Note', 700),
            if (_errore != null)
              Padding(padding: const EdgeInsets.only(top: 12), child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
            if (k != null)
              Card(
                margin: const EdgeInsets.only(top: 12),
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('Indice di base ${euro(k['indice_base'], decimali: 3)} · del periodo ${euro(k['indice_periodo'], decimali: 3)} · '
                        'variazione ${euro(num.parse('${k['variazione']}') * 100)}%'
                        '${k['variazione_sal'] == null ? '' : ' · nel SAL ${euro(num.parse('${k['variazione_sal']}') * 100)}%'}'),
                    Text('${euro(k['importo_periodo'])} € × ${euro(k['quota'])}% × ${euro(num.parse('${k['variazione_applicata']}') * 100)}%'),
                    Text('Revisione: ${euro(k['revisione'])} €', key: const ValueKey('esito'), style: testi.titleMedium),
                    Text('${k['messaggio']}'),
                  ]),
                ),
              ),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        OutlinedButton(key: const ValueKey('calcola'), onPressed: _lavoro ? null : _calcola, child: const Text('Calcola')),
        FilledButton(key: const ValueKey('salva'), onPressed: _lavoro ? null : _salva, child: const Text('Salva')),
      ],
    );
  }
}
