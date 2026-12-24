import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../visualizzatore_pdf.dart';
import 'comune.dart';
import 'liquidazione_comuni.dart';
import 'liquidazione_firma.dart';

/// Una fattura nel giro della liquidazione: documento, controlli, contratti, firma, registro.
class SchedaLiquidazione extends StatefulWidget {
  const SchedaLiquidazione({super.key, required this.api, required this.id, this.scegli});

  final ApiClient api;
  final String id;
  final Future<FileScelto?> Function()? scegli; // per i test

  @override
  State<SchedaLiquidazione> createState() => _SchedaLiquidazioneState();
}

class _SchedaLiquidazioneState extends State<SchedaLiquidazione> {
  Riga? _f;
  Object? _errore;
  bool _fornitore = false;

  String get _base => '$baseLiquidazione/fatture/${widget.id}';

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final f = await widget.api.get(_base) as Riga;
      if (mounted) setState(() => _f = f);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _contratti() async {
    final r = await showDialog<Riga>(context: context, builder: (_) => FinestraContratti(api: widget.api, fattura: _f!));
    if (r == null || !mounted) return;
    if (r['passata'] == true) {
      mostraMessaggio(context, 'Fattura passata al RUP del contratto scelto');
      Navigator.pop(context);
    } else {
      setState(() => _f = r);
    }
  }

  Future<void> _conferma() async {
    await prova(context, () => widget.api.post('$baseLiquidazione/fatture/conferma-contratti', {'fatture': [widget.id]}));
    await _carica();
  }

  Future<void> _senzaCig(Riga f) async {
    final motivo = await chiediTesto(context,
        titolo: 'Fattura senza CIG',
        etichetta: 'Motivo',
        minimo: 10,
        iniziale: f['senza_cig_motivo'] as String?,
        aiuto: 'Con il motivo la fattura si trasmette anche senza un contratto. Il testo arriva agli amministrativi.');
    if (motivo == null || !mounted) return;
    final r = await prova(context, () async => await widget.api.put('$_base/senza-cig', {'motivo': motivo}) as Riga);
    if (r != null && mounted) setState(() => _f = r);
  }

  /// Il file firmato fuori da AURA, anche senza un lotto. Se ha firmato un'altra persona AURA chiede il motivo.
  Future<void> _caricaFirmato([FileScelto? scelto, String? motivo]) async {
    final file = scelto ?? await (widget.scegli?.call() ?? scegliFile(const ['p7m', 'pdf']));
    if (file == null || !mounted) return;
    try {
      final f = await widget.api.postMultipart('$_base/firmato', campi: {'motivo': ?motivo}, campoFile: 'file', bytes: file.bytes, nomeFile: file.name) as Riga;
      if (mounted) setState(() => _f = f);
    } on ApiException catch (e) {
      if (!mounted) return;
      final dettaglio = e.corpo is Map ? (e.corpo as Map)['detail'] : null;
      if (dettaglio is! Map || dettaglio['codice'] != 'altra_persona') return mostraErrore(context, e);
      final perche = await chiediTesto(context, titolo: 'Firmato da un\'altra persona', etichetta: 'Motivo', minimo: 10, aiuto: e.messaggio, bottone: 'Carica lo stesso');
      if (perche != null) await _caricaFirmato(file, perche);
    }
  }

  Widget _titolo(String t) => Padding(padding: const EdgeInsets.only(top: 14, bottom: 4), child: Text(t, style: Theme.of(context).textTheme.titleMedium));

  Widget _dati(Riga f) {
    final tema = Theme.of(context), chiusa = f['stato'] == 'trasmessa' || f['stato'] == 'liquidata', contratti = righe(f['contratti']);
    final firma = f['firma'] as Map?, piccolo = tema.textTheme.bodySmall;
    Widget dato(String n, Object? v) => v == null || '$v'.isEmpty
        ? const SizedBox.shrink()
        : Padding(
            padding: const EdgeInsets.symmetric(vertical: 2),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [SizedBox(width: 120, child: Text(n, style: piccolo)), Expanded(child: SelectableText('$v'))]));
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [StatoGiro(f), if (f['codice'] != null) Text('Codice ${f['codice']}')]),
      if (f['motivo'] != null) Padding(padding: const EdgeInsets.only(top: 8), child: Nota('Motivo: ${f['motivo']}')),
      if (f['da_confermare'] == true)
        const Padding(padding: EdgeInsets.only(top: 8), child: Nota('I dati vengono da un PDF: confermali in Contabilità → Fatture prima di firmarla.', errore: true)),
      const SizedBox(height: 8),
      dato('CIG', (f['cig'] as List).join(', ')),
      dato('CUP', (f['cup'] as List).join(', ')),
      dato('Causale', f['causale']),
      dato('SAL', (f['sal'] as List?)?.join(', ')),
      dato('Imponibile', '${euro(f['imponibile'])} €'),
      dato('IVA', '${euro(f['iva'])} €'),
      dato('Totale', '${euro(f['totale'])} €'),
      dato('Netto da pagare', '${euro(f['netto_a_pagare'])} €'),
      dato('Scadenza', scadenza(f)),
      if (f['stato'] == 'liquidata') ...[
        dato('Liquidata il', f['data_liquidazione'] == null ? null : giorno(f['data_liquidazione'])),
        dato('Atto', f['atto']),
        dato('Importo liquidato', f['importo_liquidato'] == null ? null : '${euro(f['importo_liquidato'])} €'),
      ],
      _titolo('Controlli'),
      if ((f['avvisi'] as List).isEmpty) const Text('Nessun avviso.'),
      for (final a in righe(f['avvisi']))
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          leading: Icon(a['livello'] == 'info' ? Icons.info_outline : a['livello'] == 'errore' ? Icons.error_outline : Icons.warning_amber_outlined,
              color: a['livello'] == 'info' ? null : tema.colorScheme.error),
          title: Text('${a['messaggio']}'),
        ),
      _titolo('Contratti'),
      if (contratti.isEmpty)
        Text(f['senza_cig_motivo'] != null
            ? 'Fattura senza CIG: ${f['senza_cig_motivo']}'
            : (f['contratti_possibili'] as List).isNotEmpty
                ? 'I CIG della fattura sono di più contratti e le righe non dicono come si divide: indica le quote.'
                : 'Nessun contratto riconosciuto dal CIG.'),
      for (final c in contratti)
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          title: Text('${c['codice'] ?? c['contratto_id']}${c['ordine'] == null ? '' : ' OdL ${c['ordine']}'} – ${c['titolo'] ?? ''}'),
          subtitle: Text('Imponibile ${euro(c['imponibile'])} €${c['proposta'] == true ? c['mio'] == true ? ' · proposto da AURA, da confermare' : ' · da confermare dal suo RUP' : ''}'),
        ),
      if (!chiusa)
        Wrap(spacing: 8, runSpacing: 6, children: [
          if (contratti.any((c) => c['proposta'] == true && c['mio'] == true))
            AzioneModifica(child: FilledButton(onPressed: _conferma, child: const Text('Conferma il contratto'))),
          AzioneModifica(
              child: OutlinedButton(
                  key: const ValueKey('cambia-contratti'),
                  onPressed: f['da_confermare'] == true ? null : _contratti,
                  child: Text(contratti.isEmpty ? 'Assegna al contratto' : 'Cambia o dividi'))),
          if (f['confermata'] != true) AzioneModifica(child: OutlinedButton(onPressed: () => _senzaCig(f), child: const Text('Fattura senza CIG'))),
        ]),
      if (firma != null) ...[
        _titolo('Documento firmato'),
        Text(firma['firmato'] == null ? 'In firma: ${firma['nome']}' : '${firma['firmato']}\n${firmatari(firma['verifica'])}'),
        for (final a in ((firma['verifica'] as Map?)?['avvisi'] as List? ?? const [])) Text('$a', style: piccolo),
        if ((firma['verifica'] as Map?)?['motivo_altra_persona'] != null) Text('Accettato perché: ${firma['verifica']['motivo_altra_persona']}', style: piccolo),
        if (firma['verifica'] != null) Text('${firma['verifica']['avvertenza']}', style: piccolo),
      ],
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 6, children: [
        if (!chiusa && f['puo_firmare'] == true && const ['da_esaminare', 'in_firma', 'firmata'].contains(f['stato']))
          AzioneModifica(
              child: FilledButton.tonalIcon(
                  key: const ValueKey('carica-firmato'),
                  onPressed: f['da_confermare'] == true ? null : _caricaFirmato,
                  icon: const Icon(Icons.upload_file_outlined),
                  label: Text(firma?['firmato'] == null ? 'Carica il firmato' : 'Sostituisci il firmato'))),
        if (firma?['firmato'] != null)
          AzioneModifica(
              child: OutlinedButton.icon(
                  onPressed: () => salvaFile(widget.api, '$_base/firmato', '${firma!['firmato']}'), icon: const Icon(Icons.download_outlined), label: const Text('Scarica il firmato'))),
        if (f['ha_originale'] == true)
          AzioneModifica(
              child: OutlinedButton.icon(
                  onPressed: () => salvaFile(widget.api, '$_base/originale', '${f['nome_file']}'), icon: const Icon(Icons.code), label: const Text('Scarica l\'originale'))),
      ]),
      _titolo('Registro'),
      if ((f['storia'] as List).isEmpty) const Text('Nessuna operazione.'),
      for (final e in righe(f['storia']))
        ListTile(dense: true, contentPadding: EdgeInsets.zero, title: Text('${e['descrizione']}'), subtitle: Text('${quandoOra(e['quando'])}, ${e['utente'] ?? 'AURA'}')),
    ]);
  }

  Widget _documento(Riga f) => Column(children: [
        if (f['ha_pdf_fornitore'] == true && f['origine'] != 'pdf')
          Padding(
            padding: const EdgeInsets.all(8),
            child: SegmentedButton<bool>(
                segments: const [ButtonSegment(value: false, label: Text('Copia leggibile')), ButtonSegment(value: true, label: Text('PDF del fornitore'))],
                selected: {_fornitore},
                onSelectionChanged: (v) => setState(() => _fornitore = v.first)),
          ),
        Expanded(
            child: VisualizzatorePdf(
                key: ValueKey(_fornitore), url: widget.api.uri('$_base/leggibile', _fornitore ? const {'fornitore': '1'} : null))),
      ]);

  @override
  Widget build(BuildContext context) {
    final f = _f;
    return Scaffold(
      appBar: AppBar(title: Text(f == null ? 'Fattura' : '${f['fornitore'] ?? ''} n. ${f['numero']} del ${giorno(f['data'])}')),
      body: f == null
          ? Center(child: _errore == null ? const CircularProgressIndicator() : Text('$_errore'))
          : LayoutBuilder(
              builder: (_, s) => s.maxWidth > 1000
                  ? Row(children: [SizedBox(width: 460, child: _dati(f)), const VerticalDivider(width: 1), Expanded(child: _documento(f))])
                  : DefaultTabController(
                      length: 2,
                      child: Column(children: [
                        const TabBar(tabs: [Tab(text: 'Dati'), Tab(text: 'Documento')]),
                        Expanded(child: TabBarView(children: [_dati(f), _documento(f)])),
                      ]),
                    ),
            ),
    );
  }
}

class _Quota {
  _Quota({this.contratto, this.ordine, String importo = ''}) : importo = TextEditingController(text: importo);

  Riga? contratto; // id, codice, titolo
  String? ordine;
  List<Riga> ordini = const [];
  final TextEditingController importo;
}

/// Assegnazione della fattura a uno o più contratti (e OdL), con l'imponibile di ciascuno.
class FinestraContratti extends StatefulWidget {
  const FinestraContratti({super.key, required this.api, required this.fattura});

  final ApiClient api;
  final Riga fattura;

  @override
  State<FinestraContratti> createState() => _FinestraContrattiState();
}

class _FinestraContrattiState extends State<FinestraContratti> {
  late final List<_Quota> _quote = [
    for (final c in righe(widget.fattura['contratti']))
      _Quota(
          contratto: {'id': c['contratto_id'], 'codice': c['codice'], 'titolo': c['titolo']}, ordine: c['ordine_id'] as String?, importo: euro(c['imponibile'])),
  ];
  bool _lavoro = false;
  Object? _errore;

  @override
  void initState() {
    super.initState();
    if (_quote.isEmpty) _aggiungi();
    for (final q in _quote) {
      if (q.contratto != null) _leggiOrdini(q);
    }
  }

  @override
  void dispose() {
    for (final q in _quote) {
      q.importo.dispose();
    }
    super.dispose();
  }

  int get _resto => centesimi(widget.fattura['imponibile']) - _quote.fold<int>(0, (s, q) => s + centesimi(numeroApi(q.importo.text)));

  void _aggiungi() {
    final r = _resto;
    _quote.add(_Quota(importo: r > 0 ? euroCent(r) : ''));
  }

  Future<void> _leggiOrdini(_Quota q) async {
    try {
      final r = await widget.api.get('$baseContabilita/contratti/${q.contratto!['id']}') as Riga;
      if (mounted) setState(() => q.ordini = righe(r['ordini']));
    } on ApiException {
      // senza ordini si assegna al contratto intero
    }
  }

  Future<Iterable<Riga>> _cerca(String q) async {
    try {
      final r = await widget.api.get('$baseContabilita/contratti', query: {'q': q}) as Riga;
      return righe(r['contratti']);
    } on ApiException {
      return const [];
    }
  }

  static String _nome(Riga c) => [c['codice'], c['titolo']].where((x) => x != null).join(' – ');

  Future<void> _salva() async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.put('$baseLiquidazione/fatture/${widget.fattura['id']}/contratti', {
        'quote': [
          for (final q in _quote)
            if (q.contratto != null) {'contratto_id': q.contratto!['id'], 'ordine_id': q.ordine, 'imponibile': numeroApi(q.importo.text)},
        ],
      }) as Riga;
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = e;
          _lavoro = false;
        });
      }
    }
  }

  Widget _riga(_Quota q) => Card(
        key: ObjectKey(q),
        child: Padding(
          padding: const EdgeInsets.all(8),
          child: Column(children: [
            Row(children: [
              Expanded(
                child: Autocomplete<Riga>(
                  initialValue: TextEditingValue(text: q.contratto == null ? '' : _nome(q.contratto!)),
                  displayStringForOption: _nome,
                  optionsBuilder: (v) => _cerca(q.contratto != null && v.text == _nome(q.contratto!) ? '' : v.text),
                  onSelected: (c) {
                    setState(() {
                      q.contratto = c;
                      q.ordine = null;
                      q.ordini = const [];
                    });
                    _leggiOrdini(q);
                  },
                  fieldViewBuilder: (_, testo, fuoco, _) => TextField(
                      controller: testo, focusNode: fuoco, decoration: const InputDecoration(labelText: 'Contratto', hintText: 'Codice, titolo, CIG o operatore', isDense: true)),
                ),
              ),
              IconButton(
                  tooltip: 'Togli',
                  icon: const Icon(Icons.close),
                  onPressed: () => setState(() {
                        _quote.remove(q);
                        WidgetsBinding.instance.addPostFrameCallback((_) => q.importo.dispose());
                      })),
            ]),
            const SizedBox(height: 8),
            Row(children: [
              if (q.ordini.isNotEmpty) ...[
                Expanded(
                  child: DropdownButtonFormField<String>(
                      initialValue: q.ordine,
                      isExpanded: true,
                      decoration: const InputDecoration(labelText: 'OdL', isDense: true),
                      items: [
                        const DropdownMenuItem(value: null, child: Text('Tutto il contratto')),
                        for (final o in q.ordini) DropdownMenuItem(value: '${o['id']}', child: Text('OdL ${o['numero']} ${o['oggetto'] ?? ''}', overflow: TextOverflow.ellipsis)),
                      ],
                      onChanged: (v) => q.ordine = v),
                ),
                const SizedBox(width: 8),
              ],
              SizedBox(
                width: 150,
                child: TextField(
                    controller: q.importo,
                    textAlign: TextAlign.end,
                    inputFormatters: [FilteringTextInputFormatter.allow(RegExp(r'[\d.,]'))],
                    onChanged: (_) => setState(() {}),
                    decoration: const InputDecoration(labelText: 'Imponibile', isDense: true, suffixText: '€')),
              ),
            ]),
          ]),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final resto = _resto;
    return AlertDialog(
      title: const Text('Contratti della fattura'),
      content: SizedBox(
        width: 560,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, spacing: 8, children: [
            Text('Imponibile della fattura: ${euro(widget.fattura['imponibile'])} €. Se il contratto è di un altro RUP, la conferma spetta a lui.'),
            for (final q in _quote) _riga(q),
            Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 12, children: [
              TextButton.icon(onPressed: () => setState(_aggiungi), icon: const Icon(Icons.add), label: const Text('Altro contratto')),
              if (resto != 0)
                Text(resto > 0 ? 'Restano ${euroCent(resto)} € non assegnati' : 'Le quote superano l\'imponibile di ${euroCent(-resto)} €',
                    style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ]),
            if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: _lavoro ? null : () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(
            key: const ValueKey('salva-contratti'),
            onPressed: _lavoro || resto < 0 || !_quote.every((q) => q.contratto != null) ? null : _salva,
            child: const Text('Salva e conferma')),
      ],
    );
  }
}
