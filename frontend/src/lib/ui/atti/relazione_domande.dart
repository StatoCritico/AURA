import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import 'relazioni_guidate.dart' show apiRedazione;

/// Il numero scritto all'italiana, come lo legge l'API (common/redazione/motore.leggi_numero): punti seguiti da gruppi di tre cifre = migliaia,
/// virgola = decimali; «12.5» vale 12,5. Null se non è un numero.
num? leggiNumero(String testo) {
  final t = testo.replaceAll(RegExp(r'[€%+\s]'), '');
  if (RegExp(r'^-?[1-9]\d{0,2}(\.\d{3})+(,\d+)?$').hasMatch(t)) return num.parse(t.replaceAll('.', '').replaceAll(',', '.'));
  return RegExp(r'^-?\d+([.,]\d+)?$').hasMatch(t) ? num.parse(t.replaceAll(',', '.')) : null;
}

/// 1500.5 → «1.500,50»
String scriviNumero(num n) {
  final p = n.abs().toStringAsFixed(2).split('.');
  final intero = p[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+$)'), (_) => '.');
  return '${n < 0 ? '-' : ''}$intero,${p[1]}';
}

/// «Nuova relazione»: tipo di documento e contratto o sede.
class NuovaRelazione extends StatefulWidget {
  const NuovaRelazione({super.key});

  @override
  State<NuovaRelazione> createState() => _NuovaRelazioneState();
}

class _NuovaRelazioneState extends State<NuovaRelazione> {
  late final Future<List<Map<String, dynamic>>> _tipi =
      apiDi(context).get('$apiRedazione/tipi').then((r) => ((r as Map)['tipi'] as List).cast<Map<String, dynamic>>());
  Map<String, dynamic>? _tipo;
  ({String id, String nome})? _contratto, _sede;
  bool _invio = false;

  String get _soggetto => '${_tipo?['soggetto'] ?? ''}';

  bool get _pronta => switch (_soggetto) { 'contratto' => _contratto != null, 'sede' => _sede != null || _contratto != null, 'libero' => true, _ => false };

  Future<void> _crea() async {
    setState(() => _invio = true);
    try {
      final r = await apiDi(context).post('$apiRedazione/relazioni', {
        'tipo': _tipo!['codice'],
        if (_contratto != null) 'contratto_id': int.parse(_contratto!.id),
        if (_sede != null) 'sede_id': int.parse(_sede!.id),
      });
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (mounted) {
        mostraErrore(context, e);
        setState(() => _invio = false);
      }
    }
  }

  Future<void> _scegli(bool contratto) async {
    final v = await showDialog<({String id, String nome})>(context: context, builder: (_) => _Cerca(contratto: contratto));
    if (v != null && mounted) setState(() => contratto ? _contratto = v : _sede = v);
  }

  Widget _scelta(bool contratto, {bool facoltativo = false}) {
    final v = contratto ? _contratto : _sede;
    final nome = contratto ? 'contratto' : 'sede';
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: Icon(contratto ? Icons.description_outlined : Icons.apartment_outlined),
      title: Text(v?.nome ?? (contratto ? 'Contratto${facoltativo ? ' (facoltativo)' : ''}' : 'Sede')),
      trailing: Wrap(children: [
        if (v != null) IconButton(tooltip: 'Togli', icon: const Icon(Icons.close), onPressed: () => setState(() => contratto ? _contratto = null : _sede = null)),
        TextButton(onPressed: () => _scegli(contratto), child: Text(v == null ? 'Scegli $nome' : 'Cambia')),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Nuova relazione'),
        content: SizedBox(
          width: 620,
          child: Caricamento<List<Map<String, dynamic>>>(
            future: _tipi,
            builder: (context, tipi) => SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                RadioGroup<String>(
                  groupValue: _tipo?['codice'] as String?,
                  onChanged: (v) => setState(() => _tipo = tipi.firstWhere((t) => t['codice'] == v)),
                  child: Column(children: [
                    for (final t in tipi)
                      RadioListTile<String>(
                        value: t['codice'] as String,
                        enabled: t['disponibile'] == true,
                        title: Text('${t['titolo']}'),
                        subtitle: Text(t['disponibile'] == true ? '${t['descrizione']}' : 'Ti mancano i permessi sulle schede da cui prende i dati'),
                      ),
                  ]),
                ),
                if (_tipo != null) const Divider(),
                if (_soggetto == 'sede') _scelta(false),
                if (_tipo != null) _scelta(true, facoltativo: _soggetto != 'contratto'),
              ]),
            ),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _pronta && !_invio ? _crea : null, child: const Text('Comincia')),
        ],
      );
}

/// Ricerca di un contratto o di una sede sul server.
class _Cerca extends StatefulWidget {
  const _Cerca({required this.contratto});

  final bool contratto;

  @override
  State<_Cerca> createState() => _CercaState();
}

class _CercaState extends State<_Cerca> {
  List<({String id, String nome})>? _trovati;
  int _giro = 0;

  Future<void> _cerca(String q) async {
    final giro = ++_giro;
    if (q.trim().length < 2) return;
    try {
      final r = widget.contratto
          ? await apiDi(context).get('/api/v1/contratti/contratti', query: {'q': q.trim(), 'limit': '50'})
          : await apiDi(context).get('/api/v1/patrimonio/sedi', query: {'q': q.trim(), 'per_pagina': '50'});
      if (!mounted || giro != _giro) return;
      setState(() => _trovati = [
            for (final x in ((r as Map)[widget.contratto ? 'contratti' : 'righe'] as List).cast<Map<String, dynamic>>())
              (id: '${x['id']}', nome: '${x['codice']} – ${x[widget.contratto ? 'titolo' : 'denominazione']}'),
          ]);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.contratto ? 'Scegli il contratto' : 'Scegli la sede'),
        content: SizedBox(
          width: 560,
          height: 420,
          child: Column(children: [
            TextField(
              autofocus: true,
              decoration: InputDecoration(labelText: widget.contratto ? 'Codice, CIG o parole dell\'oggetto' : 'Codice o nome', prefixIcon: const Icon(Icons.search)),
              onChanged: _cerca,
            ),
            const SizedBox(height: 8),
            Expanded(
              child: _trovati == null
                  ? const SizedBox()
                  : _trovati!.isEmpty
                      ? const Center(child: Text('Nessun risultato'))
                      : ListView(children: [
                          for (final v in _trovati!) ListTile(dense: true, title: Text(v.nome), onTap: () => Navigator.pop(context, v)),
                        ]),
            ),
          ]),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
      );
}

/// Le domande di una relazione. [salvata] riceve la relazione aggiornata.
class DomandeRelazione extends StatefulWidget {
  const DomandeRelazione({super.key, required this.relazione, required this.salvata});

  final Map<String, dynamic> relazione;
  final ValueChanged<Map<String, dynamic>> salvata;

  @override
  State<DomandeRelazione> createState() => _DomandeRelazioneState();
}

class _DomandeRelazioneState extends State<DomandeRelazione> {
  final _testi = <String, TextEditingController>{};
  final _altri = <String, Object?>{};
  bool _invio = false;

  List<Map<String, dynamic>> get _domande => (widget.relazione['domande'] as List).cast<Map<String, dynamic>>();
  Map<String, dynamic> get _risposte => (widget.relazione['risposte'] as Map).cast<String, dynamic>();
  Set<String> get _nuove => {for (final d in widget.relazione['domande_nuove'] as List) (d as Map)['codice'] as String};

  static bool _scritta(Map d) => const {'testo', 'testo_lungo', 'numero'}.contains(d['tipo']);

  TextEditingController _testo(Map<String, dynamic> d) => _testi.putIfAbsent(d['codice'] as String, () {
        final c = d['codice'] as String;
        // un testo proposto (il quesito riscritto) si corregge qui; le altre ipotesi restano sotto la casella
        final v = _risposte[c] ?? (d['tipo'] == 'testo_lungo' ? d['ipotesi'] : null);
        return TextEditingController(text: v == null ? '' : '$v');
      });

  Object? _valore(Map<String, dynamic> d) =>
      _altri.containsKey(d['codice']) ? _altri[d['codice']] : _risposte[d['codice']];

  @override
  void dispose() {
    for (final c in _testi.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _invia({bool confermati = false}) async {
    final risposte = {for (final d in _domande) d['codice'] as String: _scritta(d) ? _testo(d).text.trim() : _valore(d)};
    final manca = _domande.where((d) => d['obbligatoria'] == true && '${risposte[d['codice']] ?? ''}'.isEmpty && d['ipotesi'] == null).firstOrNull;
    if (manca != null) return mostraMessaggio(context, 'Manca la risposta a «${manca['testo']}»');
    setState(() => _invio = true);
    try {
      final r = await apiDi(context).post('$apiRedazione/relazioni/${widget.relazione['id']}/risposte', {'risposte': risposte, 'numeri_confermati': confermati});
      if (mounted) widget.salvata(r as Map<String, dynamic>);
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.status == 409 && e.messaggio.startsWith('Confermi i numeri?')) {
        if (await conferma(context, 'Confermi i numeri?', e.messaggio.replaceFirst('Confermi i numeri? ', '')) && mounted) return _invia(confermati: true);
      } else {
        mostraErrore(context, e);
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _invio = false);
    }
  }

  String? _ipotesi(Map<String, dynamic> d) {
    final v = d['ipotesi'];
    if (v == null) return null;
    final voce = (d['opzioni'] as List).cast<List>().where((o) => o[0] == v).firstOrNull;
    final testo = voce?[1] ?? switch (v) { 'si' => 'Sì', 'no' => 'No', _ => d['tipo'] == 'data' ? formatData(v) : '$v' };
    return 'Senza risposta: $testo';
  }

  Widget _campo(Map<String, dynamic> d) {
    final codice = d['codice'] as String;
    final aiuto = [if ('${d['aiuto'] ?? ''}'.isNotEmpty) '${d['aiuto']}', if (d['tipo'] != 'testo_lungo') ?_ipotesi(d)].join('. ');
    final etichetta = '${d['testo']}${d['obbligatoria'] == true ? ' *' : ''}';
    if (_scritta(d)) {
      final c = _testo(d);
      return ListenableBuilder(
        listenable: c,
        builder: (context, _) {
          var sotto = aiuto;
          if (d['tipo'] == 'numero' && c.text.trim().isNotEmpty) {
            final n = leggiNumero(c.text);
            sotto = n == null ? 'Numero non valido: scrivi per esempio 1.500,50' : 'Letto: ${scriviNumero(n)}';
          }
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(etichetta),
            TextField(
              key: ValueKey('domanda-$codice'),
              controller: c,
              minLines: d['tipo'] == 'testo_lungo' ? 2 : 1,
              maxLines: d['tipo'] == 'testo_lungo' ? 10 : 1,
              decoration: InputDecoration(helperText: sotto.isEmpty ? null : sotto, helperMaxLines: 3),
            ),
          ]);
        },
      );
    }
    final v = _valore(d);
    void metti(Object? x) => setState(() => _altri[codice] = x);
    final campo = switch (d['tipo']) {
      'data' => Row(children: [
          Text(v == null ? '—' : formatData(v)),
          IconButton(
            tooltip: 'Scegli la data',
            icon: const Icon(Icons.calendar_today_outlined),
            onPressed: () async {
              final x = await scegliData(context, daIso(v as String?));
              if (x != null) metti(isoData(x));
            },
          ),
          if (v != null) IconButton(tooltip: 'Togli', icon: const Icon(Icons.close), onPressed: () => metti(null)),
        ]),
      'si_no' => SegmentedButton<bool>(
          emptySelectionAllowed: true,
          showSelectedIcon: false,
          segments: const [ButtonSegment(value: true, label: Text('Sì')), ButtonSegment(value: false, label: Text('No'))],
          selected: {if (v is bool) v},
          onSelectionChanged: (x) => metti(x.firstOrNull),
        ),
      _ => DropdownButtonFormField<String?>(
          initialValue: v as String?,
          isExpanded: true,
          items: [
            const DropdownMenuItem(value: null, child: Text('—')),
            for (final o in (d['opzioni'] as List).cast<List>()) DropdownMenuItem(value: '${o[0]}', child: Text('${o[1]}', overflow: TextOverflow.ellipsis)),
          ],
          onChanged: metti,
        ),
    };
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(etichetta),
      const SizedBox(height: 4),
      campo,
      if (aiuto.isNotEmpty) Text(aiuto, style: Theme.of(context).textTheme.bodySmall),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final nuove = _nuove;
    final prima = nuove.length < _domande.length && nuove.isNotEmpty;
    // alla seconda serie quelle nuove stanno in testa, le altre restano sotto e si possono correggere
    final altre = [for (final d in _domande) if (!nuove.contains(d['codice'])) d];
    Widget elenco(Iterable<Map<String, dynamic>> domande) =>
        Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [for (final d in domande) Padding(padding: const EdgeInsets.only(bottom: 16), child: _campo(d))]);
    return Sezione(
      titolo: prima ? 'Ancora qualche domanda' : 'Domande',
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (prima) ...[
          elenco([for (final d in _domande) if (nuove.contains(d['codice'])) d]),
          ExpansionTile(title: const Text('Risposte già date'), tilePadding: EdgeInsets.zero, maintainState: true, children: [elenco(altre)]),
        ] else
          elenco(_domande),
        const SizedBox(height: 8),
        Align(
          alignment: Alignment.centerLeft,
          child: FilledButton.icon(
            icon: const Icon(Icons.arrow_forward),
            label: Text(_invio ? 'Salvataggio…' : 'Avanti'),
            onPressed: _invio ? null : _invia,
          ),
        ),
      ]),
    );
  }
}
