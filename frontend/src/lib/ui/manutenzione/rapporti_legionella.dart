import 'dart:math';

import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../patrimonio/api_patrimonio.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune_manutenzione.dart';
import 'con_schede.dart' show ConSchede;

const _base = '$percorsoManutenzione/legionella/rapporti';
const _acque = ['calda', 'fredda', 'altro'];
const _motivi = ['periodica', 'ricampionamento', 'dopo disinfezione', 'caso di legionellosi', 'riapertura di un reparto', 'altro'];

/// «<50» → (0, 50); «2.100» → (2100, null); vuoto → (null, null); null se non è un risultato.
(int?, int?)? leggiUfc(String testo) {
  var t = testo.trim();
  if (t.isEmpty) return (null, null);
  final minore = t.startsWith('<');
  if (minore) t = t.substring(1).trim();
  if (RegExp(r'^\d{1,3}(\.\d{3})+$').hasMatch(t)) t = t.replaceAll('.', '');
  final n = int.tryParse(t);
  return n == null || n < 0 ? null : (minore ? 0 : n, minore ? n : null);
}

/// Un campione letto da un PDF, da correggere.
class _Riga {
  _Riga(this.dati, this.impianto)
      : scelta = dati['importato'] != true && dati['estraneo'] != true,
        acqua = dati['acqua'] as String?,
        data = TextEditingController(text: dati['data'] == null ? '' : formatData(dati['data'])),
        punto = TextEditingController(text: '${dati['punto'] ?? ''}'),
        rapporto = TextEditingController(text: '${dati['rapporto'] ?? ''}'),
        temperatura = TextEditingController(text: '${dati['temperatura'] ?? ''}'.replaceAll('.', ',')),
        ufc = TextEditingController(
            text: dati['ufc_l'] == null ? '' : dati['ufc_l'] == 0 && dati['limite'] != null ? '<${dati['limite']}' : '${dati['ufc_l']}');

  final Map<String, dynamic> dati;
  final TextEditingController data, punto, rapporto, temperatura, ufc;
  bool scelta;
  bool elevato = false;
  String? acqua;
  int? impianto;

  void dispose() {
    for (final c in [data, punto, rapporto, temperatura, ufc]) {
      c.dispose();
    }
  }

  /// Che cosa impedisce di importarla.
  String? get errore {
    if (CampoData.iso(data.text) == null) return 'data del prelievo (gg/mm/aaaa)';
    if (punto.text.trim().isEmpty) return 'punto di prelievo';
    if (acqua == null) return 'acqua calda o fredda';
    if (leggiUfc(ufc.text) == null) return 'Legionella: un numero intero, o «<50»';
    if (impianto == null) return 'impianto idrico';
    return null;
  }

  Map<String, dynamic> get json {
    final (u, limite) = leggiUfc(ufc.text)!;
    return {
      'percorso': dati['percorso'], 'impianto_id': impianto, 'data': CampoData.iso(data.text), 'punto': punto.text.trim(), 'acqua': acqua,
      'rapporto': rapporto.text.trim(), 'temperatura': temperatura.text.trim(), 'ufc_l': u, 'limite': limite,
      'punto_tipo': dati['punto_tipo'], 'filtro': dati['filtro'], 'biocida_mg_l': dati['biocida_mg_l'],
      'specie': (u ?? 0) > 0 ? dati['specie'] : null, 'rischio_molto_elevato': elevato,
    };
  }
}

/// Acque a uso umano → Importa rapporti (25/12/2026): i PDF del laboratorio che stanno nella cartella. AURA legge i valori, l'utente li
/// controlla e li corregge, poi conferma: solo allora nascono campagne e campioni.
class RapportiLegionella extends StatefulWidget {
  const RapportiLegionella({super.key, required this.schede, required this.controller});

  final List<Scheda> schede;
  final TabController controller;

  @override
  State<RapportiLegionella> createState() => _RapportiLegionellaState();
}

class _RapportiLegionellaState extends State<RapportiLegionella> {
  late final _api = apiDi(context);
  List<Voce> _ambiti = const [], _impianti = const [];
  List<(int, String)> _sedi = const [];
  int? _ambito, _sede, _impianto;
  String _cartella = '';
  Map<String, dynamic>? _contenuto;
  List<_Riga> _righe = [];
  bool _lavoro = false, _casi = false, _evento = true;
  String _motivo = 'periodica';
  int _letti = 0, _daLeggere = 0;
  final _laboratorio = TextEditingController();

  @override
  void initState() {
    super.initState();
    _fai(() async {
      _ambiti = await ApiPatrimonio(_api).voci('ambiti');
      _sedi = [for (final s in await ApiPatrimonio(_api).voci('sedi')) (s.id, s.etichetta)];
      if (_ambiti.length == 1) await _apri(_ambiti.single.id, '');
    });
  }

  @override
  void dispose() {
    _svuota();
    _laboratorio.dispose();
    super.dispose();
  }

  void _svuota() {
    for (final r in _righe) {
      r.dispose();
    }
    _righe = [];
  }

  Future<void> _fai(Future<void> Function() azione) async {
    if (mounted) setState(() => _lavoro = true);
    try {
      await azione();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (mounted) setState(() => _lavoro = false);
  }

  Future<void> _apri(int ambito, String cartella) async {
    _ambito = ambito;
    _contenuto = null;
    final r = await _api.get(_base, query: {'ambito_id': '$ambito', 'cartella': cartella}) as Map<String, dynamic>;
    _contenuto = r;
    _cartella = cartella;
  }

  List<Map<String, dynamic>> get _nuovi =>
      [for (final f in ((_contenuto?['file'] as List?) ?? const []).cast<Map<String, dynamic>>()) if (f['importato'] != true) f];

  Future<void> _leggi() => _fai(() async {
        final file = [for (final f in _nuovi) '${f['percorso']}'], n = (_contenuto!['per_volta'] as num).toInt();
        _svuota();
        _letti = 0;
        _daLeggere = file.length;
        final righe = <_Riga>[];
        for (var i = 0; i < file.length; i += n) {
          final r = await _api.post('$_base/leggi', {'ambito_id': _ambito, 'file': file.sublist(i, min(i + n, file.length))}) as Map<String, dynamic>;
          if (!mounted) return;
          righe.addAll([for (final x in (r['righe'] as List).cast<Map<String, dynamic>>()) _Riga(x, _impianto)]);
          setState(() => _letti = righe.length);
        }
        _righe = righe;
      });

  Future<void> _scegliSede(int? id) => _fai(() async {
        _sede = id;
        _impianti = id == null ? const [] : await ApiPatrimonio(_api).voci('mt_acqua_impianti', filtri: {'sede_id': '$id'});
        _impianto = _impianti.length == 1 ? _impianti.single.id : null;
        for (final r in _righe) {
          r.impianto = _impianto;
        }
      });

  Future<void> _importa() async {
    final scelte = [for (final r in _righe) if (r.scelta) r];
    final manca = scelte.where((r) => r.errore != null).firstOrNull;
    if (manca != null) return mostraErrore(context, '${manca.dati['nome']}: manca o non è valido – ${manca.errore}');
    await _fai(() async {
      final r = await _api.post('$_base/importa', {
        'ambito_id': _ambito, 'motivo': _motivo, 'casi': _casi, 'evento': _evento, 'laboratorio': _laboratorio.text.trim(),
        'righe': [for (final x in scelte) x.json],
      }) as Map<String, dynamic>;
      _svuota();
      await _apri(_ambito!, _cartella);
      final eventi = (r['eventi'] as List).length;
      if (mounted) {
        mostraMessaggio(context, 'Importati ${r['campioni']} campioni in ${(r['campagne'] as List).length} campagne'
            '${eventi == 0 ? '' : '; $eventi ${eventi == 1 ? 'evento aperto' : 'eventi aperti'} nel registro'}');
      }
    });
  }

  InputDecoration _deco(String t) => InputDecoration(labelText: t, border: const OutlineInputBorder(), isDense: true);

  Widget _campo(TextEditingController c, String etichetta, double larghezza, {String? chiave}) => SizedBox(
        width: larghezza,
        child: TextField(key: chiave == null ? null : ValueKey(chiave), controller: c, onChanged: (_) => setState(() {}), decoration: _deco(etichetta)),
      );

  Widget _tendina<T>(String etichetta, T? valore, Map<T, String> voci, ValueChanged<T?> cambia, double larghezza, {Object? chiave}) => SizedBox(
        width: larghezza,
        child: DropdownButtonFormField<T>(
          key: ValueKey('$etichetta-$chiave-$valore-${voci.length}'),
          initialValue: voci.containsKey(valore) ? valore : null,
          isExpanded: true,
          decoration: _deco(etichetta),
          items: [for (final e in voci.entries) DropdownMenuItem(value: e.key, child: Text(e.value, overflow: TextOverflow.ellipsis))],
          onChanged: _lavoro ? null : cambia,
        ),
      );

  Widget _scheda(_Riga r, Map<int, String> impianti) {
    final tema = Theme.of(context);
    final dubbi = (r.dati['dubbi'] as List).cast<String>();
    final (u, _) = leggiUfc(r.ufc.text) ?? (null, null);
    return Card(
      key: ValueKey('rapporto-${r.dati['nome']}'),
      margin: const EdgeInsets.fromLTRB(12, 4, 12, 4),
      child: Padding(
        padding: const EdgeInsets.all(10),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Checkbox(value: r.scelta, onChanged: (v) => setState(() => r.scelta = v ?? false)),
            Expanded(child: Text('${r.dati['nome']}', style: tema.textTheme.titleSmall)),
            if ((u ?? 0) > 100) Text('oltre 100 UFC/L', style: TextStyle(color: tema.colorScheme.error, fontWeight: FontWeight.w600)),
            IconButton(
              tooltip: 'Apri il PDF',
              icon: const Icon(Icons.open_in_new, size: 20),
              onPressed: () => salvaFile(_api, '$percorsoManutenzione/archivio/acqua/file', '${r.dati['nome']}',
                  query: {'ambito_id': '$_ambito', 'percorso': '${r.dati['percorso']}', 'in_linea': '1'}),
            ),
          ]),
          if (r.scelta) ...[
            const SizedBox(height: 6),
            Wrap(spacing: 8, runSpacing: 10, children: [
              _campo(r.data, 'Data del prelievo', 130),
              _campo(r.punto, 'Punto di prelievo', 340),
              _tendina('Acqua', r.acqua, {for (final a in _acque) a: a}, (v) => setState(() => r.acqua = v), 110, chiave: r.dati['nome']),
              _campo(r.ufc, 'Legionella (UFC/L)', 140, chiave: 'ufc-${r.dati['nome']}'),
              _campo(r.temperatura, 'Temperatura (°C)', 130),
              _campo(r.rapporto, 'Rapporto', 140),
              _tendina('Impianto idrico', r.impianto, impianti, (v) => setState(() => r.impianto = v), 260, chiave: r.dati['nome']),
              FilterChip(label: const Text('Rischio molto elevato'), selected: r.elevato, onSelected: (v) => setState(() => r.elevato = v)),
            ]),
          ],
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text.rich(TextSpan(style: tema.textTheme.bodySmall, children: [
              TextSpan(text: r.dati['letto'] == null ? 'Risultato non trovato nel PDF' : 'Letto: «${r.dati['letto']}»'),
              if (dubbi.isNotEmpty) TextSpan(text: '\nDa controllare: ${dubbi.join('; ')}', style: TextStyle(color: tema.colorScheme.error)),
            ])),
          ),
        ]),
      ),
    );
  }

  Widget _cartelle() {
    final d = _contenuto;
    if (d == null) return Center(child: Text(_lavoro ? 'Lettura della cartella…' : 'Scegli l\'ambito per vedere le cartelle dei rapporti'));
    final file = (d['file'] as List).cast<Map<String, dynamic>>();
    return ListView(children: [
      if (_cartella.isNotEmpty)
        ListTile(
          dense: true,
          leading: const Icon(Icons.arrow_upward),
          title: Text(_cartella.replaceAll('/', ' › ')),
          onTap: () => _fai(() => _apri(_ambito!, _cartella.contains('/') ? _cartella.substring(0, _cartella.lastIndexOf('/')) : '')),
        ),
      for (final c in (d['cartelle'] as List).cast<Map<String, dynamic>>())
        ListTile(
          dense: true,
          leading: const Icon(Icons.folder_outlined),
          title: Text('${c['nome']}'),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => _fai(() => _apri(_ambito!, '${c['percorso']}')),
        ),
      for (final f in file)
        ListTile(
          dense: true,
          leading: const Icon(Icons.picture_as_pdf_outlined),
          title: Text('${f['nome']}'),
          trailing: f['importato'] == true ? const Text('già importato') : null,
        ),
      if ((d['altri'] as num) > 0) ListTile(dense: true, title: Text('Altre ${d['altri']} voci non mostrate')),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final scelte = _righe.where((r) => r.scelta).length;
    final impianti = {for (final i in _impianti) i.id: i.etichetta};
    return ConSchede(
      schede: widget.schede,
      controller: widget.controller,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 6),
          child: Wrap(spacing: 8, runSpacing: 10, crossAxisAlignment: WrapCrossAlignment.center, children: [
            if (_righe.isEmpty) ...[
              _tendina('Ambito', _ambito, {for (final a in _ambiti) a.id: a.etichetta}, (v) => _fai(() => _apri(v!, '')), 240),
              AzioneModifica(
                child: FilledButton.icon(
                  key: const ValueKey('leggi-rapporti'),
                  onPressed: _lavoro || _nuovi.isEmpty ? null : _leggi,
                  icon: const Icon(Icons.document_scanner_outlined),
                  label: Text(_lavoro && _daLeggere > 0 && _letti < _daLeggere ? 'Letti $_letti di $_daLeggere…' : 'Leggi ${_nuovi.length} rapporti'),
                ),
              ),
              const Text('Apri la cartella di un campionamento. La lettura non salva niente: prima controlli i valori.'),
            ] else ...[
              SceltaSede(sedi: _sedi, scelta: _sede, onScelta: _scegliSede, larghezza: 330, attiva: !_lavoro),
              _tendina('Impianto idrico di tutti', _impianto, impianti, (v) {
                setState(() {
                  _impianto = v;
                  for (final r in _righe) {
                    r.impianto = v;
                  }
                });
              }, 240),
              _tendina('Motivo', _motivo, {for (final m in _motivi) m: m}, (v) => setState(() => _motivo = v!), 190),
              _campo(_laboratorio, 'Laboratorio', 170),
              FilterChip(label: const Text('Con casi di legionellosi'), selected: _casi, onSelected: (v) => setState(() => _casi = v)),
              FilterChip(label: const Text('Apri l\'evento per i positivi'), selected: _evento, onSelected: (v) => setState(() => _evento = v)),
              AzioneModifica(
                child: FilledButton.icon(
                  key: const ValueKey('importa-rapporti'),
                  onPressed: _lavoro || scelte == 0 ? null : _importa,
                  icon: const Icon(Icons.save_outlined),
                  label: Text('Importa $scelte campioni'),
                ),
              ),
              TextButton(onPressed: _lavoro ? null : () => setState(_svuota), child: const Text('Annulla')),
              ScaricaTabella(
                titolo: 'Rapporti letti',
                intestazioni: const ['File', 'Rapporto', 'Data', 'Punto', 'Acqua', 'Legionella UFC/L', 'Temperatura', 'Letto', 'Da controllare'],
                righe: () => [
                  for (final r in _righe)
                    [r.dati['nome'], r.rapporto.text, CampoData.iso(r.data.text), r.punto.text, r.acqua, r.ufc.text, r.temperatura.text, r.dati['letto'], r.dati['dubbi']],
                ],
              ),
            ],
          ]),
        ),
        if (_lavoro) const LinearProgressIndicator(),
        Expanded(
          child: _righe.isEmpty ? _cartelle() : ListView.builder(itemCount: _righe.length, itemBuilder: (_, i) => _scheda(_righe[i], impianti)),
        ),
      ]),
    );
  }
}
