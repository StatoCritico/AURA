import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart' hide Path;

import '../comuni.dart';
import '../crediti.dart';
import 'api_patrimonio.dart';
import 'scheda_sintetica.dart';

/// Voce "Mappa": le sedi sulla mappa con le particelle catastali, come la pagina Patrimonio di
/// EuGEnio (fase5-sito: patrimonio.html, fv_cer.js), ma con flutter_map e le sedi del database.
///
/// Pannello dei livelli (caselle), con le convenzioni grafiche di EuGEnio: sfondi Mappa
/// (OpenStreetMap) e Ortofoto (Regione Emilia-Romagna); edifici come cerchi azzurri, ad anello
/// dallo zoom [zoomDettaglio]; terreni come rombi verdi; raggruppamenti come quadrati viola;
/// sedi dismesse in grigio; particelle catastali e contorni dei fabbricati del catasto (AdE)
/// solo dallo zoom [zoomDettaglio], anche se accesi. Predefiniti in [livelliPredefiniti].
///
/// Tessere (30/11/2026, sfondo grigio su datitec): mappa e ortofoto si chiedono dal browser
/// (CORS aperto, domini nella CSP di nginx); se non arrivano si passa al proxy dell'API, che
/// risponde 502 con il motivo quando non raggiunge la fonte: la pagina lo dice
/// (`/mappa/prova-tessere`). Il catasto passa sempre dal server (né EPSG:3857 né CORS).
///
/// Apertura sulle tre province romagnole ([riquadroRomagna]); clic su una sede → scheda
/// sintetica con la freccia verso la sede. Sotto i comandi il riepilogo dell'API (`diagnosi`):
/// quante sedi ci sono e perché alcune non hanno coordinate.
class MappaPatrimonio extends StatefulWidget {
  const MappaPatrimonio({super.key, this.controllo, this.fornitoreTessere});

  /// Per le prove: controllo della mappa da leggere (vista iniziale).
  final MapController? controllo;

  /// Per le prove: fornitore delle tessere (uno nuovo per ogni strato).
  final TileProvider Function()? fornitoreTessere;

  /// Vista d'apertura: Ravenna, Forlì-Cesena e Rimini (sud-ovest, nord-est).
  static final riquadroRomagna = LatLngBounds(const LatLng(43.70, 11.40), const LatLng(44.80, 12.85));

  /// Da questo zoom particelle e contorni dei fabbricati (e gli edifici ad anello).
  static const zoomDettaglio = 16;

  /// Livelli accesi all'apertura.
  static const livelliPredefiniti = {
    'mappa': false,
    'ortofoto': true,
    'edificio': true,
    'terreno': true,
    'raggruppamento': true,
    'altro': true,
    'dismesse': false,
    'catasto': false,
    'fabbricati': false,
  };

  @override
  State<MappaPatrimonio> createState() => _MappaPatrimonioState();
}

/// Forme dei segnaposto (EuGEnio: edifici cerchi/anelli, terreni rombi).
enum _Forma { cerchio, anello, rombo, quadrato, triangolo }

class _Stile {
  const _Stile(this.forma, this.colore);
  final _Forma forma;
  final Color colore;
}

class _MappaPatrimonioState extends State<MappaPatrimonio> {
  late final MapController _controllo = widget.controllo ?? MapController();
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  Map<String, dynamic>? _config;
  List<Map<String, dynamic>> _sedi = const [];
  Map<String, dynamic>? _diagnosi;
  List<Voce> _ambiti = const [];
  String _ambito = '';
  final Map<String, bool> _livelli = Map.of(MappaPatrimonio.livelliPredefiniti);
  double _zoom = 9;
  bool _pannello = true;
  String? _errore;

  // tessere: fonti passate al proxy dell'API, errori contati, avvisi per l'utente
  final Set<String> _dalServer = {};
  final Map<String, int> _errori = {};
  final Map<String, String> _avvisi = {};
  bool _provaInCorso = false;

  // colori di EuGEnio (fase5-sito/sito/fv_cer.js: COLORE_EDIFICI, COLORI_TERRENI)
  static const _bordo = Color(0xFF1A1A1A);
  static const _grigio = Color(0xFF9A9A9A);
  static const _stili = {
    'edificio': _Stile(_Forma.cerchio, Color(0xFF1E88E5)),
    'terreno': _Stile(_Forma.rombo, Color(0xFF2E9D4F)),
    'raggruppamento': _Stile(_Forma.quadrato, Color(0xFF8E24AA)),
    'altro': _Stile(_Forma.triangolo, Color(0xFFF08A00)),
  };
  static const _etichette = {
    'edificio': 'Edifici',
    'terreno': 'Terreni',
    'raggruppamento': 'Raggruppamenti',
    'altro': 'Tipo non indicato',
  };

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
        _sedi = [
          for (final s in (r['sedi'] as List).cast<Map<String, dynamic>>())
            if (_numero(s['lat']) != null && _numero(s['lon']) != null) s,
        ];
        _diagnosi = r['diagnosi'] as Map<String, dynamic>?;
        // senza ortofoto (fonte spenta sul server) la mappa di base
        if (_fonte('ortofoto') == null && _fonte('mappa') != null) _livelli['mappa'] = true;
        _errore = null;
      });
      // con un ambito scelto si inquadrano le sue sedi; senza, resta la Romagna
      if (_ambito.isNotEmpty) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) _inquadra();
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  static double? _numero(Object? v) => v is num ? v.toDouble() : double.tryParse('${v ?? ''}'.replaceAll(',', '.'));

  static LatLng _punto(Map<String, dynamic> s) => LatLng(_numero(s['lat'])!, _numero(s['lon'])!);

  String _tipo(Map<String, dynamic> s) {
    final t = '${s['tipo'] ?? ''}'.toLowerCase();
    return _stili.containsKey(t) ? t : 'altro';
  }

  bool _dismessa(Map<String, dynamic> s) => s['dismessa'] == true || s['dismesso'] == true;

  List<Map<String, dynamic>> get _visibili => [
        for (final s in _sedi)
          if (_livelli[_tipo(s)] == true && (!_dismessa(s) || _livelli['dismesse'] == true)) s,
      ];

  int _conta(bool Function(Map<String, dynamic>) prova) => _sedi.where(prova).length;

  LatLngBounds get _riquadroIniziale {
    final r = _config?['riquadro'];
    if (r is List && r.length == 2) {
      final so = (r[0] as List).cast<num>(), ne = (r[1] as List).cast<num>();
      return LatLngBounds(LatLng(so[0].toDouble(), so[1].toDouble()), LatLng(ne[0].toDouble(), ne[1].toDouble()));
    }
    return MappaPatrimonio.riquadroRomagna;
  }

  int get _zoomDettaglio => (_config?['zoom_dettaglio'] as num?)?.toInt() ?? MappaPatrimonio.zoomDettaglio;

  void _vistaRomagna() =>
      _controllo.fitCamera(CameraFit.bounds(bounds: _riquadroIniziale, padding: const EdgeInsets.all(16)));

  void _inquadra() {
    final punti = [for (final s in _visibili) _punto(s)];
    if (punti.isEmpty) return;
    if (punti.length == 1) {
      _controllo.move(punti.first, 16);
      return;
    }
    _controllo.fitCamera(CameraFit.bounds(bounds: LatLngBounds.fromPoints(punti), padding: const EdgeInsets.all(48)));
  }

  /// Modello delle tessere dell'API: con API_URL vuoto la stessa origine della pagina.
  String _tessere(String fonte) {
    final pagina = Uri.base;
    final base = _ap.api.baseUrl.isNotEmpty
        ? _ap.api.baseUrl
        : (pagina.isScheme('http') || pagina.isScheme('https') ? pagina.origin : '');
    return '$base$percorsoPatrimonio/mappa/tessere/$fonte/{z}/{x}/{y}.png';
  }

  Map<String, dynamic>? _fonte(String id) =>
      (_config?['fonti'] as List?)?.cast<Map<String, dynamic>>().where((f) => f['id'] == id).firstOrNull;

  String _nomeFonte(String id) => '${_fonte(id)?['nome'] ?? id}';

  // ------------------------------------------------------------------ errori delle tessere

  void _erroreTessera(String id, bool diretta) {
    final n = _errori[id] = (_errori[id] ?? 0) + 1;
    if (n < 3) return;
    _errori[id] = 0;
    if (diretta) {
      // il browser non riceve le tessere (rete dell'Azienda, CSP, servizio fermo): proviamo dal server
      scheduleMicrotask(() {
        if (!mounted || _dalServer.contains(id)) return;
        setState(() {
          _dalServer.add(id);
          _avvisi[id] = '«${_nomeFonte(id)}»: le tessere non arrivano al browser, ora passano dal server di AURA.';
        });
      });
    } else if (!_provaInCorso) {
      _provaInCorso = true;
      unawaited(_provaServer(id));
    }
  }

  /// Il proxy dell'API non dà le tessere: chiede al server cosa vede e lo scrive.
  Future<void> _provaServer(String id) async {
    String testo;
    try {
      final r = await _ap.api.get('$percorsoPatrimonio/mappa/prova-tessere') as Map<String, dynamic>;
      final esito = ((r['fonti'] as Map?)?[id] as Map?)?.cast<String, dynamic>();
      testo = esito == null || esito['ok'] == true
          ? '«${_nomeFonte(id)}»: alcune tessere non sono arrivate (il server raggiunge la fonte: riprova più tardi).'
          : '«${_nomeFonte(id)}» non disponibile: il server di AURA non raggiunge ${esito['indirizzo'] ?? 'la fonte'} '
              '(${esito['motivo']}). Serve l\'uscita verso Internet del contenitore api (o un server di tessere interno).';
    } catch (e) {
      testo = '«${_nomeFonte(id)}» non disponibile: le tessere non arrivano né dal browser né dal server ($e).';
    }
    if (!mounted) return;
    setState(() {
      _avvisi[id] = testo;
      _provaInCorso = false;
    });
  }

  // ------------------------------------------------------------------ strati

  Widget? _strato(String id) {
    final f = _fonte(id);
    if (f == null || _livelli[id] != true) return null;
    final diretta = (f['diretta'] as Map?)?.cast<String, dynamic>();
    final dalBrowser = diretta != null && !_dalServer.contains(id);
    final wms = dalBrowser && f['tipo'] == 'wms';
    String? url;
    WMSTileLayerOptions? opzioniWms;
    if (wms) {
      final base = '${diretta['url']}';
      opzioniWms = WMSTileLayerOptions(
        baseUrl: '$base${base.contains('?') ? '&' : '?'}',
        layers: ['${diretta['livello']}'],
        format: '${diretta['formato'] ?? 'image/png'}',
        version: '${diretta['versione'] ?? '1.3.0'}',
        transparent: diretta['trasparente'] == true,
      );
    } else {
      url = dalBrowser ? '${diretta['url']}' : _tessere(id);
    }
    return TileLayer(
      key: ValueKey('$id-${dalBrowser ? 'browser' : 'server'}'),
      urlTemplate: url,
      wmsOptions: opzioniWms,
      minZoom: (f['zoom_min'] as num? ?? 0).toDouble(),
      maxNativeZoom: (f['zoom_max'] as num? ?? 19).toInt(),
      maxZoom: 20,
      tileProvider: widget.fornitoreTessere?.call(),
      errorTileCallback: (_, _, _) => _erroreTessera(id, dalBrowser),
      userAgentPackageName: 'it.auslromagna.aura',
    );
  }

  _Stile _stile(Map<String, dynamic> s) {
    final base = _stili[_tipo(s)]!;
    final anello = base.forma == _Forma.cerchio && _zoom >= _zoomDettaglio;
    return _Stile(anello ? _Forma.anello : base.forma, _dismessa(s) ? _grigio : base.colore);
  }

  /// Lato del simbolo: cresce con lo zoom (EuGEnio: icon-size 1 → 2 tra zoom 8 e 17).
  double get _lato => 14 + 14 * ((_zoom - 8) / 9).clamp(0.0, 1.0);

  Marker _segnaposto(Map<String, dynamic> s) {
    final stile = _stile(s);
    final lato = stile.forma == _Forma.anello ? 22.0 : _lato;
    final etichetta = [s['codice'], s['denominazione']].where((x) => x != null).join(' – ');
    return Marker(
      point: _punto(s),
      width: lato,
      height: lato,
      child: Tooltip(
        message: [etichetta, if (_dismessa(s)) 'dismessa', if (s['invertite'] == true) 'lat/lon scambiate nel database']
            .join(' · '),
        child: Semantics(
          button: true,
          label: etichetta,
          child: GestureDetector(
            onTap: () => mostraSchedaSintetica(context, s['id'] as int),
            child: CustomPaint(size: Size.square(lato), painter: _Simbolo(stile.forma, stile.colore)),
          ),
        ),
      ),
    );
  }

  void _cambiaZoom(MapCamera camera) {
    // si ricostruisce solo quando cambia qualcosa di visibile (soglie e dimensione dei simboli)
    final z = (camera.zoom * 2).round() / 2;
    if (z == _zoom) return;
    if (SchedulerBinding.instance.schedulerPhase == SchedulerPhase.persistentCallbacks) {
      // durante costruzione o impaginazione (inquadratura iniziale): al fotogramma dopo
      SchedulerBinding.instance.addPostFrameCallback((_) {
        if (mounted && z != _zoom) setState(() => _zoom = z);
      });
    } else {
      setState(() => _zoom = z);
    }
  }

  // ------------------------------------------------------------------ pannello dei livelli

  Widget _casella(String id, String testo, {Widget? simbolo, String? nota, int? zoomMin}) {
    final acceso = _livelli[id] == true;
    final sotto = zoomMin != null && _zoom < zoomMin;
    final dettaglio = [
      ?nota,
      if (zoomMin != null) 'visibile da zoom $zoomMin${acceso && sotto ? ' (ora ${_zoom.toStringAsFixed(0)}: ingrandisci)' : ''}',
    ].join(' · ');
    return CheckboxListTile(
      key: ValueKey('livello-$id'),
      dense: true,
      visualDensity: VisualDensity.compact,
      contentPadding: EdgeInsets.zero,
      controlAffinity: ListTileControlAffinity.leading,
      value: acceso,
      onChanged: (v) => setState(() => _livelli[id] = v ?? false),
      title: Row(children: [
        if (simbolo != null) ...[simbolo, const SizedBox(width: 6)],
        Flexible(child: Text(testo)),
      ]),
      subtitle: dettaglio.isEmpty ? null : Text(dettaglio, style: Theme.of(context).textTheme.bodySmall),
    );
  }

  Widget _icona(_Forma forma, Color colore) =>
      CustomPaint(size: const Size.square(14), painter: _Simbolo(forma, colore));

  Widget _titoletto(String t) => Padding(
        padding: const EdgeInsets.only(top: 8, bottom: 2),
        child: Text(t, style: Theme.of(context).textTheme.labelLarge),
      );

  Widget _pannelloLivelli() {
    final z = _zoomDettaglio;
    final tipi = [
      for (final t in _stili.keys)
        if (t != 'altro' || _conta((s) => _tipo(s) == 'altro') > 0) t,
    ];
    return Card(
      elevation: 3,
      child: SizedBox(
        width: 270,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            const SizedBox(width: 12),
            const Icon(Icons.layers_outlined, size: 18),
            const SizedBox(width: 6),
            Expanded(child: Text('Livelli', style: Theme.of(context).textTheme.titleSmall)),
            IconButton(
              tooltip: _pannello ? 'Chiudi il pannello dei livelli' : 'Apri il pannello dei livelli',
              icon: Icon(_pannello ? Icons.expand_less : Icons.expand_more),
              onPressed: () => setState(() => _pannello = !_pannello),
            ),
          ]),
          if (_pannello)
            Flexible(
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  _titoletto('Sfondo'),
                  if (_fonte('mappa') != null) _casella('mappa', 'Mappa (OpenStreetMap)'),
                  if (_fonte('ortofoto') != null)
                    _casella('ortofoto', 'Ortofoto', nota: 'Regione Emilia-Romagna 2023-24, sopra la mappa'),
                  _titoletto('Sedi'),
                  for (final t in tipi)
                    _casella(t, '${_etichette[t]} (${_conta((s) => _tipo(s) == t && !_dismessa(s))})',
                        simbolo: _icona(_stili[t]!.forma, _stili[t]!.colore),
                        nota: t == 'edificio' ? 'ad anello da zoom $z' : null),
                  _casella('dismesse', 'Sedi dismesse (${_conta(_dismessa)})', simbolo: _icona(_Forma.cerchio, _grigio)),
                  if (_fonte('catasto') != null || _fonte('fabbricati') != null) _titoletto('Catasto'),
                  if (_fonte('catasto') != null)
                    _casella('catasto', 'Particelle catastali', zoomMin: (_fonte('catasto')!['zoom_min'] as num?)?.toInt() ?? z),
                  if (_fonte('fabbricati') != null)
                    _casella('fabbricati', 'Contorni degli edifici',
                        zoomMin: (_fonte('fabbricati')!['zoom_min'] as num?)?.toInt() ?? z),
                ]),
              ),
            ),
        ]),
      ),
    );
  }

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
    final tema = Theme.of(context);
    final attribuzioni = <String>{
      for (final id in ['mappa', 'ortofoto', 'fabbricati', 'catasto'])
        if (_livelli[id] == true && _fonte(id) != null) '${_fonte(id)!['attribuzione']}',
    };
    final visibili = _visibili;
    final conCoordinate = (_diagnosi?['con_coordinate'] as num?)?.toInt() ?? _sedi.length;
    final messaggio = _diagnosi?['messaggio'] as String?;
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
      OutlinedButton.icon(onPressed: _vistaRomagna, icon: const Icon(Icons.map_outlined), label: const Text('Romagna')),
      OutlinedButton.icon(
        onPressed: visibili.isEmpty ? null : _inquadra,
        icon: const Icon(Icons.center_focus_strong),
        label: const Text('Inquadra le sedi'),
      ),
      Text('${visibili.length} sedi sulla mappa', style: tema.textTheme.bodySmall),
    ]);
    final strati = [
      for (final id in ['mappa', 'ortofoto', 'fabbricati', 'catasto']) ?_strato(id),
    ];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(padding: const EdgeInsets.fromLTRB(12, 12, 12, 4), child: strumenti),
      if (messaggio != null)
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
          child: Row(children: [
            Icon(conCoordinate == 0 ? Icons.warning_amber : Icons.info_outline,
                size: 16, color: conCoordinate == 0 ? tema.colorScheme.error : tema.colorScheme.outline),
            const SizedBox(width: 6),
            Expanded(
              child: Text(messaggio,
                  key: const ValueKey('diagnosi-mappa'),
                  style: tema.textTheme.bodySmall?.copyWith(color: conCoordinate == 0 ? tema.colorScheme.error : null)),
            ),
          ]),
        ),
      for (final e in _avvisi.entries)
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
          child: Row(children: [
            Icon(Icons.cloud_off, size: 16, color: tema.colorScheme.error),
            const SizedBox(width: 6),
            Expanded(child: Text(e.value, style: tema.textTheme.bodySmall)),
          ]),
        ),
      Expanded(
        child: Stack(children: [
          FlutterMap(
            mapController: _controllo,
            options: MapOptions(
              // centro e zoom per il primo fotogramma (prima dell'inquadratura), poi la Romagna intera
              initialCenter: _riquadroIniziale.center,
              initialZoom: 9,
              initialCameraFit: CameraFit.bounds(bounds: _riquadroIniziale, padding: const EdgeInsets.all(16)),
              maxZoom: 20,
              onMapReady: () => _cambiaZoom(_controllo.camera),
              onPositionChanged: (camera, _) => _cambiaZoom(camera),
            ),
            children: [
              ...strati,
              MarkerLayer(markers: [
                // prima i dismessi, sopra gli altri
                for (final s in visibili.where(_dismessa)) _segnaposto(s),
                for (final s in visibili.where((s) => !_dismessa(s))) _segnaposto(s),
              ]),
              RichAttributionWidget(attributions: [for (final a in attribuzioni) TextSourceAttribution(a)]),
            ],
          ),
          Positioned(
            top: 8,
            right: 8,
            bottom: 8,
            child: Align(alignment: Alignment.topRight, child: _pannelloLivelli()),
          ),
        ]),
      ),
      const CreditiPagina(['openstreetmap', 'ortofoto-rer', 'catasto-ade', 'flutter_map', 'latlong2']),
    ]);
  }
}

/// Simbolo di una sede (cerchio con bordo scuro, anello, rombo, quadrato, triangolo).
class _Simbolo extends CustomPainter {
  _Simbolo(this.forma, this.colore);
  final _Forma forma;
  final Color colore;

  @override
  void paint(Canvas canvas, Size size) {
    final l = math.min(size.width, size.height);
    final c = Offset(size.width / 2, size.height / 2);
    final pieno = Paint()..color = colore;
    final bordo = Paint()
      ..color = _MappaPatrimonioState._bordo
      ..style = PaintingStyle.stroke
      ..strokeWidth = math.max(1.5, l / 10);
    switch (forma) {
      case _Forma.cerchio:
        canvas.drawCircle(c, l / 2 - bordo.strokeWidth / 2, pieno);
        canvas.drawCircle(c, l / 2 - bordo.strokeWidth / 2, bordo);
      case _Forma.anello:
        // da vicino si vede l'edificio sotto: solo il contorno colorato (EuGEnio, zoom ≥ 16)
        canvas.drawCircle(
            c,
            l / 2 - 2,
            Paint()
              ..color = colore
              ..style = PaintingStyle.stroke
              ..strokeWidth = 3.5);
      case _Forma.rombo:
        final m = bordo.strokeWidth / 2;
        final p = Path()
          ..moveTo(c.dx, m)
          ..lineTo(size.width - m, c.dy)
          ..lineTo(c.dx, size.height - m)
          ..lineTo(m, c.dy)
          ..close();
        canvas.drawPath(p, pieno);
        canvas.drawPath(p, bordo);
      case _Forma.quadrato:
        final r = RRect.fromRectAndRadius(Rect.fromCenter(center: c, width: l * 0.8, height: l * 0.8), Radius.circular(l / 8));
        canvas.drawRRect(r, pieno);
        canvas.drawRRect(r, bordo);
      case _Forma.triangolo:
        final m = bordo.strokeWidth;
        final p = Path()
          ..moveTo(c.dx, m)
          ..lineTo(size.width - m, size.height - m)
          ..lineTo(m, size.height - m)
          ..close();
        canvas.drawPath(p, pieno);
        canvas.drawPath(p, bordo);
    }
  }

  @override
  bool shouldRepaint(_Simbolo vecchio) => vecchio.forma != forma || vecchio.colore != colore;
}
