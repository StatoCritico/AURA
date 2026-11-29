import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';

import '../comuni.dart';
import 'api_patrimonio.dart';
import 'scheda_sintetica.dart';

/// Voce "Mappa": le sedi sulla mappa con le particelle catastali, come la pagina Patrimonio di
/// EuGEnio (fase5-sito: patrimonio.html, strati_gl.js), ma con flutter_map e le sedi del
/// database. Sfondo mappa od ortofoto, strato delle particelle dell'Agenzia delle Entrate dallo
/// zoom 16 (tessere servite dall'API: la CSP dell'app ammette solo la stessa origine);
/// segnaposto colorati per tipo (edificio, terreno, raggruppamento; grigi i dismessi), clic →
/// scheda sintetica con la freccia verso la sede.
class MappaPatrimonio extends StatefulWidget {
  const MappaPatrimonio({super.key});

  @override
  State<MappaPatrimonio> createState() => _MappaPatrimonioState();
}

class _MappaPatrimonioState extends State<MappaPatrimonio> {
  final _controllo = MapController();
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  Map<String, dynamic>? _config;
  List<Map<String, dynamic>> _sedi = const [];
  List<Voce> _ambiti = const [];
  String _ambito = '';
  String _sfondo = 'mappa';
  bool _catasto = true;
  bool _dismessi = true;
  final Set<String> _tipologie = {'edificio', 'terreno', 'raggruppamento'};
  String? _errore;

  static const _colori = {'edificio': Color(0xFF1F4E79), 'terreno': Color(0xFF2E7D32), 'raggruppamento': Color(0xFF8E24AA)};
  static const _etichette = {'edificio': 'edifici', 'terreno': 'terreni', 'raggruppamento': 'raggruppamenti'};

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final api = _ap.api;
      _config ??= await api.get('$percorsoPatrimonio/mappa/config') as Map<String, dynamic>;
      if (_ambiti.isEmpty) _ambiti = await _ap.voci('ambiti');
      final r = await api.get('$percorsoPatrimonio/mappa/sedi', query: ApiPatrimonio.query({'ambito_id': _ambito}))
          as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _sedi = (r['sedi'] as List).cast<Map<String, dynamic>>();
        final fonti = (_config!['fonti'] as List).cast<Map<String, dynamic>>();
        if (!fonti.any((f) => f['id'] == _sfondo) && fonti.isNotEmpty) _sfondo = fonti.first['id'] as String;
        _errore = null;
      });
      // la mappa si costruisce in questo frame: si inquadra dopo
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _inquadra();
      });
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  List<Map<String, dynamic>> get _visibili => [
        for (final s in _sedi)
          if (_tipologie.contains(s['tipo']) && (_dismessi || s['dismessa'] != true)) s,
      ];

  void _inquadra() {
    final punti = [for (final s in _visibili) LatLng((s['lat'] as num).toDouble(), (s['lon'] as num).toDouble())];
    if (punti.isEmpty) return;
    if (punti.length == 1) {
      _controllo.move(punti.first, 16);
      return;
    }
    _controllo.fitCamera(CameraFit.bounds(bounds: LatLngBounds.fromPoints(punti), padding: const EdgeInsets.all(48)));
  }

  /// Modello delle tessere dell'API: con API_URL vuoto la stessa origine della pagina.
  String _tessere(String fonte) {
    final base = _ap.api.baseUrl.isEmpty ? Uri.base.origin : _ap.api.baseUrl;
    return '$base$percorsoPatrimonio/mappa/tessere/$fonte/{z}/{x}/{y}.png';
  }

  Map<String, dynamic>? _fonte(String id) =>
      (_config?['fonti'] as List?)?.cast<Map<String, dynamic>>().where((f) => f['id'] == id).firstOrNull;

  @override
  Widget build(BuildContext context) {
    if (_errore != null) {
      return Center(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(_errore!),
          TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
        ]),
      );
    }
    if (_config == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final centro = (_config!['centro'] as List).cast<num>();
    final sfondi = (_config!['fonti'] as List).cast<Map<String, dynamic>>().where((f) => f['sovrapposta'] != true).toList();
    final sfondo = _fonte(_sfondo);
    final catasto = _fonte('catasto');
    final attribuzioni = [
      if (sfondo != null) sfondo['attribuzione'].toString(),
      if (_catasto && catasto != null) catasto['attribuzione'].toString(),
    ];
    final strumenti = Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
      DropdownMenu<String>(
        width: 240,
        initialSelection: _ambito,
        label: const Text('Ambito'),
        dropdownMenuEntries: [
          const DropdownMenuEntry(value: '', label: 'Tutti'),
          for (final a in _ambiti) DropdownMenuEntry(value: '${a.id}', label: a.etichetta),
        ],
        onSelected: (v) {
          _ambito = v ?? '';
          _carica();
        },
      ),
      if (sfondi.length > 1)
        SegmentedButton<String>(
          segments: [for (final f in sfondi) ButtonSegment(value: f['id'] as String, label: Text(f['nome'].toString()))],
          selected: {_sfondo},
          onSelectionChanged: (s) => setState(() => _sfondo = s.first),
        ),
      if (catasto != null)
        FilterChip(
          label: const Text('Particelle (zoom ≥ 16)'),
          selected: _catasto,
          onSelected: (v) => setState(() => _catasto = v),
        ),
      for (final t in _colori.keys)
        FilterChip(
          avatar: CircleAvatar(backgroundColor: _colori[t], radius: 6),
          label: Text(_etichette[t] ?? t),
          selected: _tipologie.contains(t),
          onSelected: (v) => setState(() => v ? _tipologie.add(t) : _tipologie.remove(t)),
        ),
      FilterChip(label: const Text('dismesse'), selected: _dismessi, onSelected: (v) => setState(() => _dismessi = v)),
      IconButton(tooltip: 'Inquadra le sedi', onPressed: _inquadra, icon: const Icon(Icons.center_focus_strong)),
      Text('${_visibili.length} sedi con coordinate', style: Theme.of(context).textTheme.bodySmall),
    ]);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(padding: const EdgeInsets.all(12), child: strumenti),
      Expanded(
        child: FlutterMap(
          mapController: _controllo,
          options: MapOptions(
            initialCenter: LatLng(centro[0].toDouble(), centro[1].toDouble()),
            initialZoom: (_config!['zoom'] as num).toDouble(),
            maxZoom: 20,
          ),
          children: [
            if (sfondo != null)
              TileLayer(
                key: ValueKey(_sfondo),
                urlTemplate: _tessere(_sfondo),
                maxNativeZoom: (sfondo['zoom_max'] as num).toInt(),
                maxZoom: 20,
                userAgentPackageName: 'it.auslromagna.aura',
              ),
            if (_catasto && catasto != null)
              TileLayer(
                urlTemplate: _tessere('catasto'),
                minZoom: (catasto['zoom_min'] as num).toDouble(),
                maxNativeZoom: (catasto['zoom_max'] as num).toInt(),
                maxZoom: 20,
                userAgentPackageName: 'it.auslromagna.aura',
              ),
            MarkerLayer(markers: [
              for (final s in _visibili)
                Marker(
                  point: LatLng((s['lat'] as num).toDouble(), (s['lon'] as num).toDouble()),
                  width: 34,
                  height: 34,
                  alignment: Alignment.topCenter,
                  child: Tooltip(
                    message: [s['codice'], s['denominazione']].where((x) => x != null).join(' – '),
                    child: GestureDetector(
                      onTap: () => mostraSchedaSintetica(context, s['id'] as int),
                      child: Icon(
                        s['dismessa'] == true ? Icons.location_off : Icons.location_on,
                        size: 34,
                        color: s['dismessa'] == true ? Colors.grey : _colori[s['tipo']] ?? Colors.red,
                      ),
                    ),
                  ),
                ),
            ]),
            RichAttributionWidget(attributions: [for (final a in attribuzioni) TextSourceAttribution(a)]),
          ],
        ),
      ),
    ]);
  }
}
