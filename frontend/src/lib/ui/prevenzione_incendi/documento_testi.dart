import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../patrimonio/api_patrimonio.dart';
import '../permessi.dart';
import 'documento_strategia.dart' show percorsoStrategia;

/// Capitoli dell'edizione a sinistra (sul telefono un menu in alto), titolo e testo a destra, con i valori e le tabelle
/// da inserire scelti da un elenco.
class TestiEdizione extends StatefulWidget {
  const TestiEdizione({super.key, required this.edizioneId, required this.firmata, this.aperto, this.suSalvato});

  final int edizioneId;
  final bool firmata;
  final int? aperto; // capitolo da aprire per primo
  final VoidCallback? suSalvato;

  @override
  State<TestiEdizione> createState() => TestiEdizioneState();
}

class TestiEdizioneState extends State<TestiEdizione> {
  final _titolo = TextEditingController();
  final _testo = TextEditingController();
  final _fuoco = FocusNode();
  List<Map<String, dynamic>>? _capitoli;
  Map<String, dynamic>? _vocabolario;
  Object? _errore;
  int? _aperto;
  bool _salvo = false;

  ApiClient get _api => context.read<ApiClient>();
  Map<String, dynamic>? get _capitolo => _capitoli?.where((c) => c['id'] == _aperto).firstOrNull;

  bool get modificato {
    final c = _capitolo;
    return c != null && (_titolo.text != '${c['titolo'] ?? ''}' || _testo.text != '${c['testo'] ?? ''}');
  }

  @override
  void initState() {
    super.initState();
    _aperto = widget.aperto;
    _titolo.addListener(_ridisegna);
    _testo.addListener(_ridisegna);
    carica();
  }

  @override
  void didUpdateWidget(TestiEdizione oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.edizioneId != widget.edizioneId) {
      _aperto = widget.aperto;
      _capitoli = null;
      carica();
    }
  }

  @override
  void dispose() {
    _titolo.dispose();
    _testo.dispose();
    _fuoco.dispose();
    super.dispose();
  }

  void _ridisegna() {
    if (mounted) setState(() {});
  }

  Future<void> carica() async {
    final edizione = widget.edizioneId;
    try {
      _vocabolario ??= await _api.get('$percorsoStrategia/vocabolario') as Map<String, dynamic>;
      if (!mounted) return;
      final r = await _api.get('$percorsoPatrimonio/pi_testi', query: {
        'f.edizione_id': '$edizione',
        'per_pagina': '1000',
      }) as Map<String, dynamic>;
      if (!mounted || edizione != widget.edizioneId) return;
      final righe = (r['righe'] as List).cast<Map<String, dynamic>>().toList();
      int chiave(Map<String, dynamic> c, String k) => (c[k] as int?) ?? 9999;
      righe.sort((a, b) {
        final o = chiave(a, 'ordine').compareTo(chiave(b, 'ordine'));
        return o != 0 ? o : chiave(a, 'id').compareTo(chiave(b, 'id'));
      });
      _capitoli = righe;
      _errore = null;
      if (_capitolo == null) _aperto = righe.firstOrNull?['id'] as int?;
      _riempi();
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _riempi() {
    _titolo.text = '${_capitolo?['titolo'] ?? ''}';
    _testo.text = '${_capitolo?['testo'] ?? ''}';
    _ridisegna();
  }

  /// Apre un capitolo senza chiedere: chi chiama ha già passato [lascia].
  void apri(int? id) {
    if (id == null || id == _aperto) return;
    _aperto = id;
    _riempi();
  }

  Future<void> _scegli(int? id) async {
    if (id != _aperto && await lascia()) apri(id);
  }

  /// Con modifiche non salvate chiede che cosa farne; false: restare qui.
  Future<bool> lascia() async {
    if (!modificato) return true;
    final scelta = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Salvare le modifiche?'),
        content: Text('Il testo di «${_capitolo?['titolo']}» è cambiato.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('Annulla')),
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Non salvare')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Salva')),
        ],
      ),
    );
    if (scelta == null || !mounted) return false;
    if (scelta) return salva();
    _riempi();
    return true;
  }

  Future<bool> salva() async {
    final c = _capitolo;
    if (c == null) return true;
    if (_titolo.text.trim().isEmpty) {
      mostraErrore(context, 'Il titolo non può essere vuoto');
      return false;
    }
    setState(() => _salvo = true);
    try {
      final titolo = _titolo.text.trim(), testo = _testo.text;
      await _api.put('$percorsoPatrimonio/pi_testi/${c['id']}', {'titolo': titolo, 'testo': testo});
      if (!mounted) return false;
      c['titolo'] = titolo;
      c['testo'] = testo;
      if (_titolo.text.trim() == titolo) _titolo.text = titolo;
      widget.suSalvato?.call();
      return true;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return false;
    } finally {
      if (mounted) setState(() => _salvo = false);
    }
  }

  /// Mette [cosa] al posto della selezione; [riga]: da sola su una riga (le tabelle).
  void _inserisci(String cosa, {bool riga = false}) {
    final v = _testo.value;
    final s = v.selection.isValid ? v.selection : TextSelection.collapsed(offset: v.text.length);
    final prima = v.text.substring(0, s.start), dopo = v.text.substring(s.end);
    final testo = riga
        ? '${prima.isEmpty || prima.endsWith('\n') ? '' : '\n'}$cosa${dopo.startsWith('\n') ? '' : '\n'}'
        : cosa;
    _testo.value = TextEditingValue(
      text: '$prima$testo$dopo',
      selection: TextSelection.collapsed(offset: prima.length + testo.length),
    );
    _fuoco.requestFocus();
  }

  void _grassetto() {
    final s = _testo.selection;
    _inserisci('**${s.isValid ? s.textInside(_testo.text) : ''}**');
  }

  Future<void> _daElenco(String chiave, String titolo) async {
    final voci = [
      for (final v in (_vocabolario?[chiave] as List? ?? const []).cast<Map<String, dynamic>>())
        // quelli del testo di una struttura si scrivono in Adeguamento
        if (v['gruppo'] != 'Solo nel testo di una struttura') v,
    ];
    final v = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => _ScegliVoce(titolo: titolo, voci: voci),
    );
    if (v == null || !mounted) return;
    chiave == 'tabelle' ? _inserisci('[[tabella:${v['nome']}]]', riga: true) : _inserisci('{{${v['nome']}}}');
  }

  String _nome(Map<String, dynamic> c) =>
      '${RegExp(r'^[A-Z](\d+(\.\d+)*)?$').hasMatch('${c['codice']}') ? '${c['codice']}) ' : ''}${c['titolo']}';

  @override
  Widget build(BuildContext context) {
    if (_errore != null) {
      return Center(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text('Testi non disponibili: $_errore', textAlign: TextAlign.center),
          TextButton.icon(onPressed: carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
        ]),
      );
    }
    final capitoli = _capitoli;
    if (capitoli == null) return const Center(child: CircularProgressIndicator());
    if (capitoli.isEmpty) return const Center(child: Text('Nessun capitolo.'));
    return LayoutBuilder(builder: (context, spazio) {
      if (spazio.maxWidth < 720) {
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12),
            child: DropdownButton<int>(
              isExpanded: true,
              value: _aperto,
              items: [
                for (final c in capitoli)
                  DropdownMenuItem(
                      value: c['id'] as int, child: Text(_nome(c), maxLines: 1, overflow: TextOverflow.ellipsis)),
              ],
              onChanged: _scegli,
            ),
          ),
          Expanded(child: _editor(context)),
        ]);
      }
      return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SizedBox(
          width: 300,
          child: ListView(children: [
            for (final c in capitoli)
              ListTile(
                dense: true,
                selected: c['id'] == _aperto,
                contentPadding: EdgeInsets.only(left: 12.0 + 12 * (((c['livello'] as int?) ?? 1) - 1), right: 8),
                title: Text(_nome(c)),
                trailing: '${c['testo'] ?? ''}'.contains('[da completare')
                    ? const Tooltip(message: 'Da completare', child: Icon(Icons.edit_outlined, size: 16))
                    : null,
                onTap: () => _scegli(c['id'] as int),
              ),
          ]),
        ),
        const VerticalDivider(width: 1),
        Expanded(child: _editor(context)),
      ]);
    });
  }

  Widget _editor(BuildContext context) {
    final scrive = !widget.firmata && !soloConsultazione(context);
    return Padding(
      padding: const EdgeInsets.all(12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        TextField(
          key: const Key('titolo-capitolo'),
          controller: _titolo,
          readOnly: !scrive,
          decoration: const InputDecoration(labelText: 'Titolo', isDense: true),
        ),
        const SizedBox(height: 8),
        if (widget.firmata)
          const Text('Edizione firmata: per modificare i testi riaprila in Edizioni.')
        else
          Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
            AzioneModifica(
              child: OutlinedButton.icon(
                onPressed: () => _daElenco('segnaposto', 'Inserisci un valore'),
                icon: const Icon(Icons.data_object, size: 18),
                label: const Text('Valore'),
              ),
            ),
            AzioneModifica(
              child: OutlinedButton.icon(
                onPressed: () => _daElenco('tabelle', 'Inserisci una tabella'),
                icon: const Icon(Icons.table_chart_outlined, size: 18),
                label: const Text('Tabella'),
              ),
            ),
            AzioneModifica(
              child: IconButton(tooltip: 'Grassetto', onPressed: _grassetto, icon: const Icon(Icons.format_bold)),
            ),
            AzioneModifica(
              child: FilledButton.icon(
                onPressed: modificato && !_salvo ? salva : null,
                icon: const Icon(Icons.save_outlined, size: 18),
                label: const Text('Salva'),
              ),
            ),
            if (modificato) const Text('Modifiche non salvate'),
          ]),
        const SizedBox(height: 8),
        Expanded(
          child: TextField(
            key: const Key('testo-capitolo'),
            controller: _testo,
            focusNode: _fuoco,
            readOnly: !scrive,
            expands: true,
            maxLines: null,
            textAlignVertical: TextAlignVertical.top,
            decoration: const InputDecoration(
              border: OutlineInputBorder(),
              hintText: 'Ogni riga è un paragrafo; con «- » all\'inizio è una voce di elenco',
            ),
          ),
        ),
      ]),
    );
  }
}

/// Elenco con ricerca dei valori o delle tabelle da inserire.
class _ScegliVoce extends StatefulWidget {
  const _ScegliVoce({required this.titolo, required this.voci});

  final String titolo;
  final List<Map<String, dynamic>> voci;

  @override
  State<_ScegliVoce> createState() => _ScegliVoceState();
}

class _ScegliVoceState extends State<_ScegliVoce> {
  String _cerca = '';

  @override
  Widget build(BuildContext context) {
    final trovate = [
      for (final v in widget.voci)
        if ('${v['descrizione']} ${v['nome']} ${v['gruppo'] ?? ''}'.toLowerCase().contains(_cerca)) v,
    ];
    return AlertDialog(
      title: Text(widget.titolo),
      content: SizedBox(
        width: 480,
        height: 460,
        child: Column(children: [
          TextField(
            autofocus: true,
            decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Cerca'),
            onChanged: (t) => setState(() => _cerca = t.trim().toLowerCase()),
          ),
          Expanded(
            child: ListView(children: [
              for (final (i, v) in trovate.indexed) ...[
                if (v['gruppo'] != null && (i == 0 || trovate[i - 1]['gruppo'] != v['gruppo']))
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: Text('${v['gruppo']}', style: Theme.of(context).textTheme.labelLarge),
                  ),
                ListTile(dense: true, title: Text('${v['descrizione']}'), onTap: () => Navigator.pop(context, v)),
              ],
            ]),
          ),
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
    );
  }
}
