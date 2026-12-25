import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../contabilita/comune.dart';
import '../contabilita/fatture_comuni.dart';
import '../scarica_tabella.dart';

class _Voce {
  _Voce(Map<String, dynamic> v)
      : codice = TextEditingController(text: '${v['codice'] ?? ''}'),
        descrizione = TextEditingController(text: '${v['descrizione'] ?? ''}'),
        importo = TextEditingController(text: inCasella(v['importo'])),
        aliquota = TextEditingController(text: _senzaZeri(v['aliquota_iva'])),
        sezione = '${v['sezione'] ?? 'B'}',
        contrattuale = v['contrattuale'] == true,
        fonte = v['fonte'] as String?,
        importoIniziale = inCasella(v['importo']);

  final TextEditingController codice, descrizione, importo, aliquota;
  final String importoIniziale;
  String sezione;
  bool contrattuale;
  String? fonte;

  static String _senzaZeri(Object? v) => v == null ? '' : inCasella(v).replaceFirst(RegExp(r',?0+$'), '').replaceFirst(RegExp(r'^$'), '0');

  double? get valore => importo.text.trim().isEmpty ? null : double.tryParse(numeroApi(importo.text));

  double get iva => (valore ?? 0) * (double.tryParse(numeroApi(aliquota.text)) ?? 0) / 100;

  Map<String, dynamic> get dati => {
        'codice': codice.text.trim(),
        'sezione': sezione,
        'descrizione': descrizione.text.trim(),
        'importo': numeroApi(importo.text),
        'aliquota_iva': numeroApi(aliquota.text),
        'contrattuale': contrattuale,
        // un importo cambiato a mano non viene più dal contratto
        'fonte': importo.text == importoIniziale ? fonte : 'Scritto dall\'ufficio',
      };

  void libera() {
    for (final c in [codice, descrizione, importo, aliquota]) {
      c.dispose();
    }
  }
}

/// Una versione del quadro economico: voci in lettura o in modifica, totali, documento, foglio Excel.
class VersioneQuadro extends StatefulWidget {
  const VersioneQuadro({super.key, required this.quadro, required this.dati, required this.cambiato, this.scegli});

  final Map<String, dynamic> quadro, dati;
  final Future<void> Function() cambiato;

  /// Per le prove: file al posto della finestra di scelta.
  final Future<FileScelto?> Function()? scegli;

  @override
  State<VersioneQuadro> createState() => _VersioneQuadroState();
}

class _VersioneQuadroState extends State<VersioneQuadro> {
  List<_Voce>? _voci; // non null: in modifica
  late final TextEditingController _nome, _atto, _importoAtto;
  String? _data, _fase, _errore;
  bool _lavoro = false;

  Map<String, dynamic> get _q => widget.quadro;
  String get _url => '$baseContabilita/quadri/${_q['id']}';

  @override
  void initState() {
    super.initState();
    _nome = TextEditingController();
    _atto = TextEditingController();
    _importoAtto = TextEditingController();
  }

  @override
  void dispose() {
    for (final c in [_nome, _atto, _importoAtto]) {
      c.dispose();
    }
    _voci?.forEach((v) => v.libera());
    super.dispose();
  }

  void _modifica() => setState(() {
        _nome.text = '${_q['nome']}';
        _atto.text = '${_q['atto'] ?? ''}';
        _importoAtto.text = inCasella(_q['importo_atto']);
        _data = _q['data'] as String?;
        _fase = '${_q['fase']}';
        _voci = [for (final v in _q['voci'] as List) _Voce(v as Map<String, dynamic>)];
        _errore = null;
      });

  void _annulla() => setState(() {
        final voci = _voci;
        _voci = null;
        WidgetsBinding.instance.addPostFrameCallback((_) => voci?.forEach((v) => v.libera()));
      });

  Future<void> _salva() async {
    final voci = _voci!;
    if (voci.any((v) => v.codice.text.trim().isEmpty || v.descrizione.text.trim().isEmpty)) {
      setState(() => _errore = 'Ogni voce ha un codice e una descrizione');
      return;
    }
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await context.read<ApiClient>().put(_url, {
        'nome': _nome.text.trim(), 'tipo': _q['tipo'], 'fase': _fase, 'data': _data, 'atto': _atto.text.trim(), 'importo_atto': numeroApi(_importoAtto.text),
        'note': _q['note'], 'voci': [for (final v in voci) v.dati], //
      }) as Map<String, dynamic>;
      if (!mounted) return;
      for (final a in (r['avvisi'] as List?) ?? const []) {
        mostraMessaggio(context, '$a');
      }
      _annulla();
      await widget.cambiato();
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _azione(Future<void> Function(ApiClient api) f) async {
    try {
      await f(context.read<ApiClient>());
      if (mounted) await widget.cambiato();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _menu(String v) async {
    final api = context.read<ApiClient>();
    switch (v) {
      case 'vigente':
        await _azione((api) => api.post('$_url/vigente'));
      case 'elimina':
        if (await conferma(context, 'Eliminare la versione?', _q['contratto_id'] == null ? 'Si elimina il quadro «${_q['oggetto']}».' : 'Si elimina «${_q['nome']}». Se è quella vigente torna valida la precedente.')) {
          await _azione((api) => api.delete(_url));
        }
      case 'importa':
        final file = await (widget.scegli?.call() ?? scegliFile(const ['xlsx']));
        if (file == null || !mounted) return;
        final fatto = await showDialog<Object>(context: context, builder: (_) => FinestraImportaQuadro(api: api, url: '$_url/importa', file: file));
        if (fatto == true) await widget.cambiato();
      default:
        await salvaFile(api, '$_url/esporta', 'quadro_economico.${v.split('+').first}',
            query: {'formato': v.split('+').first, if (v.endsWith('+confronto')) 'confronto': '1'});
    }
  }

  @override
  Widget build(BuildContext context) => _voci == null ? _lettura(context) : _scrittura(context);

  Widget _lettura(BuildContext context) {
    final t = _q['totali'] as Map<String, dynamic>;
    final voci = (_q['voci'] as List).cast<Map<String, dynamic>>();
    final vuote = t['senza_importo'] as int, senzaAliquota = t['senza_aliquota'] as int;
    final sezioni = t['sezioni'] as Map<String, dynamic>;
    final tutte = _q['fase'] == 'iniziale'; // prima dell'appalto servono tutte le voci, anche quelle da compilare
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(
          child: FilledButton.tonalIcon(key: const ValueKey('modifica-quadro'), onPressed: _modifica, icon: const Icon(Icons.edit_outlined), label: const Text('Modifica')),
        ),
        AzioneModifica(
          child: PopupMenuButton<String>(
            tooltip: 'Documento, foglio Excel e altro',
            onSelected: _menu,
            itemBuilder: (_) => [
              const PopupMenuItem(value: 'pdf', child: Text('Documento PDF')),
              if ((_q['versione'] as int) > 1) const PopupMenuItem(value: 'pdf+confronto', child: Text('PDF con le differenze dalla versione precedente')),
              const PopupMenuItem(value: 'xlsx', child: Text('Foglio Excel, con le formule')),
              const PopupMenuItem(value: 'ods', child: Text('Foglio LibreOffice')),
              const PopupMenuItem(value: 'importa', child: Text('Leggi le voci da un foglio Excel')),
              const PopupMenuDivider(),
              if (_q['vigente'] != true) const PopupMenuItem(value: 'vigente', child: Text('Rendi vigente')),
              const PopupMenuItem(value: 'elimina', child: Text('Elimina la versione')),
            ],
          ),
        ),
      ]),
      const SizedBox(height: 8),
      Dati([
        ('Fase', '${_q['fase_nome']}'),
        ('Data', _q['data'] == null ? null : giorno(_q['data'])),
        ('Atto', _q['atto'] as String?),
        ('Totale scritto nell\'atto', _q['importo_atto'] == null ? null : '${euro(_q['importo_atto'])} €'),
      ]),
      Align(
        alignment: Alignment.centerLeft,
        child: ScaricaTabella.mappe(titolo: 'Quadro economico ${_q['nome']}', elenco: voci.cast<Map>(), colonne: {
          'Sezione': 'sezione', 'Codice': 'codice', 'Voce': 'descrizione', 'Importo €': (v) => num.tryParse('${v['importo']}'), 'IVA %': (v) => num.tryParse('${v['aliquota_iva']}'),
          'IVA €': (v) => num.tryParse('${v['iva']}'), 'Fonte': 'fonte',
        }),
      ),
      for (final s in sezioni.entries) ...[
        const SizedBox(height: 12),
        Text(s.key == 'A' ? (_q['tipo'] == 'lavori' ? 'A. Lavori' : 'A. Prestazioni o forniture') : s.key == 'B' ? 'B. Somme a disposizione' : 'Sezione ${s.key}', style: Theme.of(context).textTheme.titleSmall),
        _tabella(context, [for (final v in voci) if (v['sezione'] == s.key && (tutte || v['importo'] != null)) v]),
        _totale('Totale ${s.key}', s.value['imponibile'], s.value['iva']),
      ],
      const Divider(),
      _totale('Totale del quadro', t['imponibile'], t['iva'], grande: true),
      if (vuote > 0) Text('${vuote == 1 ? 'Una voce è senza importo e non è nel totale' : '$vuote voci sono senza importo e non sono nel totale'}${tutte ? '' : ': ${vuote == 1 ? 'si vede' : 'si vedono'} con «Modifica»'}.', style: Theme.of(context).textTheme.bodySmall),
      if (senzaAliquota > 0) Text('Voci senza aliquota: $senzaAliquota. La loro IVA non è compresa.', style: Theme.of(context).textTheme.bodySmall),
      Text('${(widget.dati['fonti'] as Map)[_q['tipo']] ?? ''}.', style: Theme.of(context).textTheme.bodySmall),
    ]);
  }

  /// Le voci in tabella; su uno schermo stretto, una sotto l'altra.
  Widget _tabella(BuildContext context, List<Map<String, dynamic>> voci) => LayoutBuilder(builder: (context, spazio) {
        if (spazio.maxWidth < 820) return Column(children: [for (final v in voci) _voceLetta(context, v)]);
        final tema = Theme.of(context);
        final grigio = tema.colorScheme.outlineVariant;
        Widget cella(String testo, {bool numero = false, String? sotto, bool testa = false}) => Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
              child: Column(crossAxisAlignment: numero ? CrossAxisAlignment.end : CrossAxisAlignment.start, children: [
                Text(testo, textAlign: numero ? TextAlign.end : TextAlign.start, style: testa ? tema.textTheme.labelLarge : null),
                if (sotto != null) Text(sotto, style: tema.textTheme.bodySmall),
              ]),
            );
        num n(Object? v) => num.tryParse('$v') ?? 0;
        return Table(
          border: TableBorder(horizontalInside: BorderSide(color: grigio), top: BorderSide(color: grigio), bottom: BorderSide(color: grigio)),
          columnWidths: const {0: FixedColumnWidth(72), 1: FlexColumnWidth(), 2: FixedColumnWidth(130), 3: FixedColumnWidth(72), 4: FixedColumnWidth(120), 5: FixedColumnWidth(130)},
          children: [
            TableRow(decoration: BoxDecoration(color: tema.colorScheme.surfaceContainerHigh), children: [
              cella('Codice', testa: true), cella('Voce', testa: true), cella('Importo €', numero: true, testa: true), cella('IVA %', numero: true, testa: true),
              cella('IVA €', numero: true, testa: true), cella('Totale €', numero: true, testa: true), //
            ]),
            for (final v in voci)
              TableRow(children: [
                cella('${v['codice']}'),
                cella('${v['descrizione']}', sotto: v['fonte'] as String?),
                cella(euro(v['importo']), numero: true),
                cella(v['aliquota_iva'] == null ? '–' : _Voce._senzaZeri(v['aliquota_iva']), numero: true),
                cella(euro(v['iva']), numero: true),
                cella(v['importo'] == null ? '–' : euro(n(v['importo']) + n(v['iva'])), numero: true),
              ]),
          ],
        );
      });

  Widget _voceLetta(BuildContext context, Map<String, dynamic> v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(width: 48, child: Text('${v['codice']}')),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${v['descrizione']}'),
              if (v['fonte'] != null) Text('${v['fonte']}', style: Theme.of(context).textTheme.bodySmall),
            ]),
          ),
          const SizedBox(width: 12),
          Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
            Text(v['importo'] == null ? 'da compilare' : '${euro(v['importo'])} €'),
            if (v['iva'] != null) Text('IVA ${_Voce._senzaZeri(v['aliquota_iva'])}%: ${euro(v['iva'])}', style: Theme.of(context).textTheme.bodySmall),
          ]),
        ]),
      );

  Widget _totale(String nome, Object? imponibile, Object? iva, {bool grande = false}) {
    final insieme = (num.tryParse('$imponibile') ?? 0) + (num.tryParse('$iva') ?? 0);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Wrap(alignment: WrapAlignment.spaceBetween, spacing: 16, children: [
        Text(nome, style: TextStyle(fontWeight: FontWeight.w600, fontSize: grande ? 16 : null)),
        Text('${euro(imponibile)} € + IVA ${euro(iva)} € = ${euro(insieme)} €', style: const TextStyle(fontWeight: FontWeight.w600)),
      ]),
    );
  }

  Widget _scrittura(BuildContext context) {
    final voci = _voci!;
    final imponibile = voci.fold(0.0, (a, v) => a + (v.valore ?? 0)), iva = voci.fold(0.0, (a, v) => a + v.iva);
    final fasi = (widget.dati['fasi'] as Map).cast<String, dynamic>();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 12, runSpacing: 12, children: [
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 260),
          child: TextField(controller: _nome, decoration: const InputDecoration(labelText: 'Nome della versione', isDense: true)),
        ),
        DropdownMenu<String>(
          label: const Text('Fase'),
          initialSelection: _fase,
          width: 260,
          requestFocusOnTap: false,
          dropdownMenuEntries: [for (final f in fasi.entries) DropdownMenuEntry(value: f.key, label: '${f.value}')],
          onSelected: (v) => setState(() => _fase = v),
        ),
        CampoData(etichetta: 'Data', valore: _data, suCambio: (v) => setState(() => _data = v)),
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 260),
          child: TextField(controller: _atto, decoration: const InputDecoration(labelText: 'Atto di approvazione', isDense: true)),
        ),
        SizedBox(
          width: 260,
          child: TextField(
              controller: _importoAtto,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: const InputDecoration(labelText: 'Totale scritto nell\'atto', suffixText: '€', helperText: 'IVA compresa, per la quadratura', isDense: true)),
        ),
      ]),
      const SizedBox(height: 12),
      for (final (i, v) in voci.indexed) _voceScritta(context, i, v),
      Wrap(spacing: 8, runSpacing: 8, children: [
        TextButton.icon(
          key: const ValueKey('aggiungi-voce'),
          onPressed: () => setState(() => voci.add(_Voce({'codice': 'B${_prossima(voci)}', 'sezione': 'B'}))),
          icon: const Icon(Icons.add),
          label: const Text('Aggiungi una voce'),
        ),
        if (voci.any((v) => v.importo.text.trim().isEmpty))
          TextButton.icon(
            key: const ValueKey('togli-vuote'),
            onPressed: () => setState(() {
              final vuote = voci.where((v) => v.importo.text.trim().isEmpty).toList();
              voci.removeWhere(vuote.contains);
              WidgetsBinding.instance.addPostFrameCallback((_) => vuote.forEach(_libera));
            }),
            icon: const Icon(Icons.cleaning_services_outlined),
            label: const Text('Togli le voci senza importo'),
          ),
      ]),
      const Divider(),
      _totale('Totale del quadro', imponibile, iva, grande: true),
      if (_errore != null)
        Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, children: [
        FilledButton.icon(key: const ValueKey('salva-quadro'), onPressed: _lavoro ? null : _salva, icon: const Icon(Icons.check), label: const Text('Salva')),
        TextButton(onPressed: _lavoro ? null : _annulla, child: const Text('Annulla')),
      ]),
    ]);
  }

  static void _libera(_Voce v) => v.libera();

  static int _prossima(List<_Voce> voci) => voci.fold(0, (n, v) {
        final x = int.tryParse(RegExp(r'^B(\d+)').firstMatch(v.codice.text.toUpperCase())?.group(1) ?? '') ?? 0;
        return x > n ? x : n;
      }) + 1;

  Widget _voceScritta(BuildContext context, int i, _Voce v) => Card(
        key: ObjectKey(v),
        margin: const EdgeInsets.symmetric(vertical: 4),
        child: Padding(
          padding: const EdgeInsets.all(10),
          child: Wrap(spacing: 10, runSpacing: 10, crossAxisAlignment: WrapCrossAlignment.center, children: [
            SizedBox(width: 80, child: TextField(controller: v.codice, decoration: const InputDecoration(labelText: 'Codice', isDense: true))),
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: TextField(controller: v.descrizione, maxLines: null, decoration: InputDecoration(labelText: 'Voce', isDense: true, helperText: v.fonte, helperMaxLines: 2)),
            ),
            SizedBox(
              width: 150,
              child: TextField(
                  key: ValueKey('importo-voce-$i'),
                  controller: v.importo,
                  onChanged: (_) => setState(() {}),
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: const InputDecoration(labelText: 'Importo', suffixText: '€', isDense: true)),
            ),
            SizedBox(
              width: 90,
              child: TextField(
                  controller: v.aliquota,
                  onChanged: (_) => setState(() {}),
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: const InputDecoration(labelText: 'IVA', suffixText: '%', isDense: true)),
            ),
            FilterChip(
              label: const Text('Affidata'),
              tooltip: 'Fa parte dell\'importo del contratto',
              selected: v.contrattuale,
              onSelected: (x) => setState(() {
                v.contrattuale = x;
                v.sezione = x || v.codice.text.toUpperCase().startsWith('A') ? 'A' : 'B';
              }),
            ),
            IconButton(
              icon: const Icon(Icons.delete_outline),
              tooltip: 'Togli la voce',
              onPressed: () => setState(() {
                _voci!.remove(v);
                WidgetsBinding.instance.addPostFrameCallback((_) => v.libera());
              }),
            ),
          ]),
        ),
      );
}

/// Nuova versione: dalle voci predefinite o copiando quella mostrata.
class FinestraNuovaVersione extends StatefulWidget {
  const FinestraNuovaVersione({super.key, required this.api, required this.url, required this.dati, this.da});

  final ApiClient api;
  final String url;
  final Map<String, dynamic> dati;
  final Map<String, dynamic>? da;

  @override
  State<FinestraNuovaVersione> createState() => _FinestraNuovaVersioneState();
}

class _FinestraNuovaVersioneState extends State<FinestraNuovaVersione> {
  late String _fase, _tipo;
  final _atto = TextEditingController();
  String? _data;

  @override
  void initState() {
    super.initState();
    _fase = widget.da == null ? 'iniziale' : (widget.da!['fase'] == 'iniziale' ? 'affidamento' : 'variante');
    _tipo = '${widget.da?['tipo'] ?? widget.dati['tipo_predefinito']}';
  }

  @override
  void dispose() {
    _atto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final fasi = (widget.dati['fasi'] as Map).cast<String, dynamic>(), tipi = (widget.dati['tipi'] as Map).cast<String, dynamic>();
    // dopo l'affidamento gli importi cambiano (ribasso): si riparte dal contratto, non dalla copia
    final copia = widget.da != null && !(widget.da!['fase'] == 'iniziale' && _fase == 'affidamento');
    return FinestraModulo(
      titolo: widget.da == null ? 'Nuovo quadro economico' : 'Nuova versione',
      etichetta: 'Prepara',
      salva: () async => await widget.api.post(widget.url, {
        'fase': _fase, 'tipo': _tipo, 'data': _data, 'atto': _atto.text.trim(), if (copia) 'da': widget.da!['id'], //
      }),
      contenuto: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(copia
            ? 'Parte da una copia di «${widget.da!['nome']}», che resta com\'è. La nuova versione diventa quella vigente.'
            : 'Le voci sono quelle previste per il tipo di contratto, con gli importi che AURA conosce.'),
        const SizedBox(height: 12),
        RadioGroup<String>(
          groupValue: _fase,
          onChanged: (v) => setState(() => _fase = v ?? _fase),
          child: Column(children: [
            for (final f in fasi.entries) RadioListTile<String>(value: f.key, title: Text('${f.value}'), contentPadding: EdgeInsets.zero, dense: true),
          ]),
        ),
        if (!copia) ...[
          const SizedBox(height: 8),
          SegmentedButton<String>(
            segments: [for (final t in tipi.entries) ButtonSegment(value: t.key, label: Text('${t.value}'))],
            selected: {_tipo},
            onSelectionChanged: (v) => setState(() => _tipo = v.first),
          ),
        ],
        const SizedBox(height: 16),
        Wrap(spacing: 12, runSpacing: 12, children: [
          CampoData(etichetta: 'Data', valore: _data, suCambio: (v) => setState(() => _data = v)),
          ConstrainedBox(constraints: const BoxConstraints(maxWidth: 300), child: TextField(controller: _atto, decoration: const InputDecoration(labelText: 'Atto (facoltativo)', isDense: true))),
        ]),
      ]),
    );
  }
}

/// Voci lette da un foglio Excel, con le differenze, prima di sostituirle.
class FinestraImportaQuadro extends StatefulWidget {
  const FinestraImportaQuadro({super.key, required this.api, required this.url, required this.file});

  final ApiClient api;
  final String url;
  final FileScelto file;

  @override
  State<FinestraImportaQuadro> createState() => _FinestraImportaQuadroState();
}

class _FinestraImportaQuadroState extends State<FinestraImportaQuadro> {
  Map<String, dynamic>? _r;
  String? _errore;

  @override
  void initState() {
    super.initState();
    _invia(false).then((r) {
      if (mounted) setState(() => _r = r);
    }, onError: (Object e) {
      if (mounted) setState(() => _errore = '$e');
    });
  }

  Future<Map<String, dynamic>> _invia(bool conferma) async => await widget.api.postMultipart(widget.url,
      campi: {'conferma': conferma ? '1' : '0'}, campoFile: 'file', bytes: widget.file.bytes, nomeFile: widget.file.name) as Map<String, dynamic>;

  @override
  Widget build(BuildContext context) {
    final r = _r;
    if (r == null) {
      return AlertDialog(
        title: Text('Voci da ${widget.file.name}'),
        content: _errore == null ? const LinearProgressIndicator() : Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
      );
    }
    final diverse = (r['confronto'] as List).where((x) => x['prima'] != x['dopo']).toList();
    return FinestraModulo(
      titolo: 'Voci da ${widget.file.name}',
      etichetta: 'Sostituisci le voci',
      salva: () async {
        await _invia(true);
        return true;
      },
      contenuto: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${(r['voci'] as List).length} voci, totale IVA compresa ${euro(r['totali']['totale'])} €'),
        for (final a in r['avvisi'] as List) Text('$a'),
        const SizedBox(height: 8),
        if (diverse.isEmpty) const Text('Gli importi sono gli stessi di adesso.'),
        for (final x in diverse) Text('${x['codice']} ${x['descrizione']}: ${euro(x['prima'])} → ${euro(x['dopo'])}'),
      ]),
    );
  }
}
