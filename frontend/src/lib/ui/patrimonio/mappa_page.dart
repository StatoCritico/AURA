import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../bim/codici_cerca.dart' show apriSedeNelBim;
import '../comuni.dart';
import '../crediti.dart';
import '../scarica_tabella.dart';
import 'api_patrimonio.dart';
import 'scheda_sintetica.dart';
import 'modo_mappa.dart';
import 'vista_mappa.dart';

/// Voce "Mappa": le sedi sulla mappa, con la pagina web della mappa di EuGEnio (pagina «Modelli
/// 3D», stesso autore, AGPL-3.0) portata in `web/mappa3d` (MapLibre GL) e mostrata in un iframe
/// ([VistaMappa]); questa pagina tiene i comandi e parla con la mappa con postMessage
/// ([ControlloVistaMappa], protocollo in web/mappa3d/aura_mappa.js).
///
/// - Sfondi: ortofoto AGEA 2022-2024 (tutta Italia, accesa) e mappa OpenStreetMap, chiesti dal
///   browser alle fonti; se non arrivano la mappa passa al proxy dell'API e lo dice (avvisi).
/// - Sedi con le convenzioni grafiche di EuGEnio: edifici cerchi azzurri (ad anello dallo zoom
///   [zoomDettaglio]), terreni rombi verdi, dismesse in grigio
///   (i raggruppamenti territoriali nTTT sono entità di area: il server non li manda)
///   (spente); particelle e contorni dei fabbricati del catasto (AdE) dallo zoom [zoomDettaglio],
///   spenti; confini di regioni, province e comuni (ISTAT, come in EuGEnio), accesi.
///   Predefiniti in [livelliPredefiniti].
/// - Rotella = zoom, trascinamento = spostamento (in 3D tasto destro o Ctrl + trascinamento ruota e
///   inclina): li gestisce MapLibre dentro l'iframe; nessun widget Flutter sta sopra la mappa (il
///   pannello dei livelli è a fianco), così gli eventi arrivano all'iframe.
/// - Apertura sul territorio dell'ente (`riquadro` di /mappa/config, profilo dell'ente; [riquadroItalia] se
///   manca); filtro per ambito; 2D / 3D come in
///   EuGEnio (edifici estrusi dagli archivi di EuGEnio dove ci sono); clic su una sede → scheda
///   sintetica con la freccia verso la sede.
/// - Sotto i comandi il riepilogo dell'API (`diagnosi`): quante sedi e perché alcune non hanno
///   coordinate.
/// - (01/12/2026) Categoria della sede: ospedali più grandi del 25% e più chiari, distretto come
///   sono, territorio più piccoli del 25% e più scuri; due scelte prima di 2D/3D per scrivere sulla
///   mappa i nomi interi e i codici delle sedi fino a un livello ([livelliEtichette], predefiniti
///   [nomiPredefiniti] e [codiciPredefiniti]); nomi dei comuni (da lontano sopra i 10.000 abitanti,
///   da vicino tutti); da [zoomContorni] il contorno delle sedi con un retino (particelle catastali
///   dell'AdE, `GET /mappa/contorni`; per gli edifici i corpi di fabbrica degli archivi di EuGEnio).
/// - (31/12/2026) Sedi con modelli BIM: segno viola, livello «Solo con modello BIM» e «Apri nel BIM» nella scheda sintetica. Il
///   dato (`modelli_bim`) arriva dall'API solo a chi vede il BIM; senza, niente segno e niente filtro.
/// - (11/12/2026) Viste 2D, 3D e Modello ([SceltaModoMappa], [VistaMappaModo]); Modello dal 18/12/2026 (tetti e finestre).
class MappaPatrimonio extends StatefulWidget {
  const MappaPatrimonio({super.key, this.controllo});

  /// Per le prove: collegamento con la mappa (messaggi mandati e ricevuti).
  final ControlloVistaMappa? controllo;

  /// Vista d'apertura predefinita ([[sud, ovest], [nord, est]]): l'Italia; quella dell'ente arriva da
  /// /mappa/config (Amministrazione → Organizzazione → Profilo dell'ente).
  static const riquadroItalia = [
    [36.6, 6.6],
    [47.1, 18.6],
  ];

  /// Etichetta del pulsante che torna alla vista d'apertura, se il profilo dell'ente non ha il territorio.
  static const territorioPredefinito = 'Territorio';

  /// Da questo zoom particelle e contorni dei fabbricati (e gli edifici ad anello).
  static const zoomDettaglio = 16;

  /// Da questo zoom i contorni delle sedi con il retino (ZOOM_CONTORNI in aura_mappa.js).
  static const zoomContorni = 15;

  /// Livelli delle etichette delle sedi: fino a quale categoria scrivere nomi e codici (0 = nessuno;
  /// distretto comprende gli ospedali, territorio tutte le sedi).
  static const livelliEtichette = ['Nessuno', 'Ospedali', 'Distretto', 'Territorio (tutti)'];
  static const nomiPredefiniti = 1;

  /// Larghezze fisse delle caselle filtro sulla riga dei comandi.
  static const larghezzaAmbito = 200.0;
  static const larghezzaEtichette = 170.0;
  static const codiciPredefiniti = 2;

  /// Livelli accesi all'apertura.
  static const livelliPredefiniti = {
    'mappa': false,
    'ortofoto': true,
    'confini': true,
    'comuni': true,
    'edificio': true,
    'terreno': true,
    'altro': true,
    'dismesse': false,
    'costruzione': true,
    'contorni': true,
    'catasto': false,
    'fabbricati': false,
    'solo_bim': false,
  };

  @override
  State<MappaPatrimonio> createState() => _MappaPatrimonioState();
}

/// Categorie delle sedi sulla mappa.
abstract final class MappaPatrimonioLivelli {
  /// Livello della categoria (come livelloCategoria di aura_mappa.js): 1 ospedale, 2 distretto, 3
  /// territorio (anche supporto, terreni e senza categoria).
  static int categoria(Map<String, dynamic> s) {
    final c = '${s['categoria'] ?? ''}'.trim().toLowerCase();
    return c.startsWith('ospedal') ? 1 : (c.startsWith('distrett') ? 2 : 3);
  }
}

/// Forme dei segnaposto (EuGEnio: edifici cerchi/anelli, terreni rombi).
enum _Forma { cerchio, rombo, quadrato, triangolo }

class _Stile {
  const _Stile(this.forma, this.colore);
  final _Forma forma;
  final Color colore;
}

class _MappaPatrimonioState extends State<MappaPatrimonio> with VistaMappaModo<MappaPatrimonio> {
  late final ControlloVistaMappa _vista = widget.controllo ?? ControlloVistaMappa();
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));

  @override
  ControlloVistaMappa get vistaMappa => _vista;
  Map<String, dynamic>? _config;
  List<Map<String, dynamic>> _sedi = const [];
  Map<String, dynamic>? _diagnosi;
  List<Voce> _ambiti = const [];
  String _ambito = '';
  final Map<String, bool> _livelli = Map.of(MappaPatrimonio.livelliPredefiniti);
  int _nomi = MappaPatrimonio.nomiPredefiniti;
  int _codici = MappaPatrimonio.codiciPredefiniti;
  double _zoom = 9;
  List<String> _avvisi = const [];
  bool _pannello = true;
  bool _vistaPronta = false;
  bool _configurata = false;
  String? _errore;

  // colori di EuGEnio (fase5-sito/sito/fv_cer.js: COLORE_EDIFICI, COLORI_TERRENI); gli stessi in
  // web/mappa3d/aura_mappa.js (STILI)
  static const _bordo = Color(0xFF1A1A1A);
  static const _grigio = Color(0xFF9A9A9A);
  static const _stili = {
    'edificio': _Stile(_Forma.cerchio, Color(0xFF1E88E5)),
    'terreno': _Stile(_Forma.rombo, Color(0xFF2E9D4F)),
    'altro': _Stile(_Forma.triangolo, Color(0xFFF08A00)),
  };
  static const _etichette = {
    'edificio': 'Edifici',
    'terreno': 'Terreni',
    'altro': 'Tipo non indicato',
  };

  @override
  void initState() {
    super.initState();
    _vista.suMessaggio = _messaggio;
    _carica();
  }

  @override
  void dispose() {
    if (_vista.suMessaggio == _messaggio) _vista.suMessaggio = null;
    super.dispose();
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
      // con un ambito scelto si inquadrano le sue sedi; senza, resta il territorio dell'ente
      if (_vistaPronta && _configurata) {
        _inviaSedi(inquadra: _ambito.isNotEmpty);
      } else if (_vistaPronta) {
        _inviaTutto();
      }
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  static double? _numero(Object? v) => v is num ? v.toDouble() : double.tryParse('${v ?? ''}'.replaceAll(',', '.'));

  String _tipo(Map<String, dynamic> s) {
    final t = '${s['tipo'] ?? ''}'.toLowerCase();
    return _stili.containsKey(t) ? t : 'altro';
  }

  bool _dismessa(Map<String, dynamic> s) => s['dismessa'] == true || s['dismesso'] == true;

  bool _inCostruzione(Map<String, dynamic> s) => s['in_costruzione'] == true;

  /// L'API dice i modelli solo a chi vede il BIM.
  bool get _conBim => _sedi.any((s) => s.containsKey('modelli_bim'));

  static int livelloCategoria(Map<String, dynamic> s) => MappaPatrimonioLivelli.categoria(s);

  List<Map<String, dynamic>> get _visibili => [
        for (final s in _sedi)
          if (_livelli[_tipo(s)] == true && (!_dismessa(s) || _livelli['dismesse'] == true) &&
              (!_inCostruzione(s) || _livelli['costruzione'] != false) && (_livelli['solo_bim'] != true || modelliBimDi(s) > 0))
            s,
      ];

  int _conta(bool Function(Map<String, dynamic>) prova) => _sedi.where(prova).length;

  /// Nome breve del territorio dell'ente (profilo dell'ente), etichetta del pulsante della vista d'apertura.
  String get _territorio {
    final t = '${_config?['territorio'] ?? ''}'.trim();
    return t.isEmpty ? MappaPatrimonio.territorioPredefinito : t;
  }

  int get _zoomDettaglio => (_config?['zoom_dettaglio'] as num?)?.toInt() ?? MappaPatrimonio.zoomDettaglio;

  Map<String, dynamic>? _fonte(String id) =>
      (_config?['fonti'] as List?)?.cast<Map<String, dynamic>>().where((f) => f['id'] == id).firstOrNull;

  // ------------------------------------------------------------------ messaggi con la mappa

  /// Base delle rotte dell'API: con API_URL vuoto la stessa origine della pagina.
  String get _baseApi {
    final pagina = Uri.base;
    return _ap.api.baseUrl.isNotEmpty
        ? _ap.api.baseUrl
        : (pagina.isScheme('http') || pagina.isScheme('https') ? pagina.origin : '');
  }

  void _messaggio(Map<String, Object?> m) {
    if (!mounted) return;
    switch (m['tipo']) {
      case 'pronto':
        _vistaPronta = true;
        if (_config != null) _inviaTutto();
      case 'stato':
        setState(() {
          _zoom = (m['zoom'] as num?)?.toDouble() ?? _zoom;
          messaggioVistaMappa(m);
          _avvisi = [for (final a in (m['avvisi'] as List?) ?? const []) '$a'];
        });
      case 'sede':
        final id = (m['id'] as num?)?.toInt();
        final s = _sedi.where((x) => x['id'] == id).firstOrNull;
        if (id != null) {
          mostraSchedaSintetica(context, id, modelliBim: s == null ? 0 : modelliBimDi(s), apriBim: s == null ? null : () => apriSedeNelBim(context, s));
        }
    }
  }

  void _inviaTutto() {
    _configurata = true;
    _vista.invia({
      'tipo': 'configura',
      'config': _config,
      'tessere': '$_baseApi$percorsoPatrimonio/mappa/tessere',
      'prova': '$_baseApi$percorsoPatrimonio/mappa/prova-tessere',
      'contorni': '$_baseApi$percorsoPatrimonio/mappa/contorni',
      'livelli': Map.of(_livelli),
      'etichette': {'nomi': _nomi, 'codici': _codici},
      'tema': Theme.of(context).brightness == Brightness.dark ? 'scuro' : 'chiaro',
    });
    _inviaSedi(inquadra: _ambito.isNotEmpty);
  }

  void _inviaSedi({bool inquadra = false}) => _vista.invia({'tipo': 'sedi', 'sedi': _sedi, 'inquadra': inquadra});

  void _cambiaLivello(String id, bool acceso) {
    setState(() => _livelli[id] = acceso);
    _vista.invia({'tipo': 'livelli', 'livelli': Map.of(_livelli)});
  }

  void _cambiaEtichette({int? nomi, int? codici}) {
    setState(() {
      _nomi = nomi ?? _nomi;
      _codici = codici ?? _codici;
    });
    _vista.invia({'tipo': 'etichette', 'nomi': _nomi, 'codici': _codici});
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
      onChanged: (v) => _cambiaLivello(id, v ?? false),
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
    final intestazione = Row(children: [
      if (_pannello) ...[
        const SizedBox(width: 12),
        const Icon(Icons.layers_outlined, size: 18),
        const SizedBox(width: 6),
        Expanded(child: Text('Livelli', style: Theme.of(context).textTheme.titleSmall)),
      ],
      IconButton(
        tooltip: _pannello ? 'Chiudi il pannello dei livelli' : 'Apri il pannello dei livelli',
        icon: Icon(_pannello ? Icons.chevron_right : Icons.layers_outlined),
        onPressed: () => setState(() => _pannello = !_pannello),
      ),
    ]);
    if (!_pannello) return intestazione;
    return SizedBox(
      width: 280,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        intestazione,
        Expanded(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              _titoletto('Sfondo'),
              if (_fonte('ortofoto') != null)
                _casella('ortofoto', 'Ortofoto AGEA', nota: 'tutta Italia, voli 2022-2024 (20 cm)'),
              if (_fonte('mappa') != null) _casella('mappa', 'Mappa (OpenStreetMap)', nota: 'sotto l\'ortofoto'),
              _casella('confini', 'Confini amministrativi',
                  nota: 'regioni; province da zoom 7; comuni da zoom 9 (ISTAT)'),
              _casella('comuni', 'Nomi dei comuni', nota: 'sopra i 10.000 abitanti da zoom 7; tutti da zoom 11'),
              _titoletto('Sedi'),
              for (final t in tipi)
                _casella(t, '${_etichette[t]} (${_conta((s) => _tipo(s) == t && !_dismessa(s))})',
                    simbolo: _icona(_stili[t]!.forma, _stili[t]!.colore),
                    nota: t == 'edificio' ? 'ad anello da zoom $z' : null),
              _casella('dismesse', 'Sedi dismesse (${_conta(_dismessa)})', simbolo: _icona(_Forma.cerchio, _grigio)),
              _casella('costruzione', 'Sedi in costruzione (${_conta(_inCostruzione)})',
                  simbolo: CustomPaint(size: const Size.square(14), painter: _Simbolo(_Forma.cerchio, _stili['edificio']!.colore, cantiere: true)),
                  nota: 'bordo arancione tratteggiato'),
              if (_conBim)
                _casella('solo_bim', 'Solo con modello BIM (${_conta((s) => modelliBimDi(s) > 0)})',
                    simbolo: const Icon(Icons.view_in_ar, size: 16, color: coloreBim), nota: 'le sedi con modelli hanno un segno viola'),
              _casella('contorni', 'Contorni delle sedi',
                  simbolo: CustomPaint(size: const Size.square(14), painter: _Retino(_stili['edificio']!.colore)),
                  nota: 'retino sulle particelle catastali (AdE) e sui corpi degli edifici (DBTR)',
                  zoomMin: MappaPatrimonio.zoomContorni),
              _legendaCategorie(),
              if (_fonte('catasto') != null || _fonte('fabbricati') != null) _titoletto('Catasto'),
              if (_fonte('catasto') != null)
                _casella('catasto', 'Particelle catastali', zoomMin: (_fonte('catasto')!['zoom_min'] as num?)?.toInt() ?? z),
              if (_fonte('fabbricati') != null)
                _casella('fabbricati', 'Contorni degli edifici',
                    zoomMin: (_fonte('fabbricati')!['zoom_min'] as num?)?.toInt() ?? z),
              _titoletto('Vista 3D'),
              Text(
                (_config?['edifici3d'] as String? ?? '').isEmpty
                    ? 'Archivio degli edifici 3D non configurato: la vista 3D inclina solo l\'ortofoto.'
                    : 'Con «3D» gli edifici si alzano dallo zoom 15 dove EuGEnio ha gli archivi (DB topografici '
                        'regionali, per esempio il DBTR dell\'Emilia-Romagna). Ctrl + trascinamento ruota e inclina. '
                        '«Modello»: da vicino gli edifici con i tetti (disegnati dagli utenti con la tegola del riquadro '
                        '«Coperture», salvati in AURA, o stimati da EuGEnio) e le finestre indicative (1/8 della '
                        'superficie in pianta per piano), come i «Modelli 3D» di EuGEnio.',
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ]),
          ),
        ),
      ]),
    );
  }

  /// Grandezza e tono dei simboli per categoria (come CATEGORIE di aura_mappa.js).
  Widget _legendaCategorie() {
    final tema = Theme.of(context);
    final colore = _stili['edificio']!.colore;
    Widget riga(int livello, String testo, double scala, double luce) {
      final n = _conta((s) => livelloCategoria(s) == livello && !_dismessa(s));
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 2),
        child: Row(children: [
          SizedBox(
            width: 24,
            child: Center(
              child: CustomPaint(size: Size.square(14 * scala), painter: _Simbolo(_Forma.cerchio, _tono(colore, luce))),
            ),
          ),
          const SizedBox(width: 6),
          Expanded(child: Text('$testo ($n)', style: tema.textTheme.bodySmall)),
        ]),
      );
    }

    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _titoletto('Categorie'),
      riga(1, 'Ospedali: più grandi e più chiari', 1.25, 0.38),
      riga(2, 'Distretto', 1, 0),
      riga(3, 'Territorio (anche supporto, terreni): più piccoli e più scuri', 0.75, -0.32),
    ]);
  }

  /// Schiarisce (f > 0) o scurisce (f < 0) un colore, come tono() di aura_mappa.js.
  static Color _tono(Color c, double f) {
    int canale(double v) {
      final x = v * 255;
      return (f >= 0 ? x + (255 - x) * f : x * (1 + f)).round().clamp(0, 255);
    }

    return Color.fromARGB(255, canale(c.r), canale(c.g), canale(c.b));
  }

  /// Scelta del livello di nomi o codici delle sedi sulla mappa (Nessuno, Ospedali, Distretto,
  /// Territorio). PointerInterceptor: l'elenco si apre sopra l'iframe della mappa.
  Widget _sceltaEtichette(String chiave, String titolo, String aiuto, int valore, ValueChanged<int> cambia) {
    final voci = MappaPatrimonio.livelliEtichette;
    return _filtro(MappaPatrimonio.larghezzaEtichette, PopupMenuButton<int>(
      key: ValueKey(chiave),
      tooltip: aiuto,
      position: PopupMenuPosition.under,
      initialValue: valore,
      onSelected: cambia,
      itemBuilder: (_) => [
        for (var i = 0; i < voci.length; i++)
          PopupMenuItem(
            value: i,
            padding: EdgeInsets.zero,
            child: VoceSopraIframe(child: ListTile(dense: true, title: Text(voci[i]), selected: i == valore)),
          ),
      ],
      child: InputDecorator(
        decoration: _decorazione(titolo),
        child: Row(children: [
          Expanded(child: Text(voci[valore], overflow: TextOverflow.ellipsis)),
          const Icon(Icons.arrow_drop_down),
        ]),
      ),
    ));
  }

  /// Casella filtro a larghezza fissa sulla riga dei comandi (senza: in alcuni temi si allarga a
  /// tutta la riga e la mappa perde spazio, 1/12/2026).
  static Widget _filtro(double larghezza, Widget figlio) => SizedBox(width: larghezza, child: figlio);

  static InputDecoration _decorazione(String titolo) => InputDecoration(
        labelText: titolo,
        isDense: true,
        border: const OutlineInputBorder(),
        contentPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      );

  Widget _sceltaAmbito() {
    final scelto = _ambiti.where((a) => '${a.id}' == _ambito).firstOrNull;
    // PointerInterceptor: l'elenco si apre sopra l'iframe della mappa, che altrimenti riceverebbe i clic
    return _filtro(MappaPatrimonio.larghezzaAmbito, PopupMenuButton<String>(
      key: const ValueKey('scelta-ambito'),
      tooltip: 'Filtra per ambito',
      position: PopupMenuPosition.under,
      initialValue: _ambito,
      onSelected: (v) {
        setState(() => _ambito = v);
        _carica();
      },
      itemBuilder: (_) => [
        for (final (valore, testo) in [('', 'Tutti'), for (final a in _ambiti) ('${a.id}', a.etichetta)])
          PopupMenuItem(
            value: valore,
            padding: EdgeInsets.zero,
            child: VoceSopraIframe(child: ListTile(dense: true, title: Text(testo), selected: valore == _ambito)),
          ),
      ],
      child: InputDecorator(
        decoration: _decorazione('Ambito'),
        child: Row(children: [
          Expanded(child: Text(scelto?.etichetta ?? 'Tutti', overflow: TextOverflow.ellipsis)),
          const Icon(Icons.arrow_drop_down),
        ]),
      ),
    ));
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
    final visibili = _visibili;
    final conCoordinate = (_diagnosi?['con_coordinate'] as num?)?.toInt() ?? _sedi.length;
    final messaggio = _diagnosi?['messaggio'] as String?;
    // una sola riga (va a capo solo su schermi stretti): pulsanti, 2D/3D, conteggio, poi le tre
    // caselle filtro a larghezza fissa (1/12/2026: più spazio per la mappa)
    final strumenti = Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
      OutlinedButton.icon(
        onPressed: () => _vista.invia({'tipo': 'territorio'}),
        icon: const Icon(Icons.map_outlined),
        label: Text(_territorio),
      ),
      OutlinedButton.icon(
        onPressed: visibili.isEmpty ? null : () => _vista.invia({'tipo': 'inquadra'}),
        icon: const Icon(Icons.center_focus_strong),
        label: const Text('Inquadra le sedi'),
      ),
      SceltaModoMappa(modo: modoMappa, onCambia: scegliModoMappa),
      Text('${visibili.length} sedi sulla mappa', style: tema.textTheme.bodySmall),
      ScaricaTabella.mappe(titolo: 'Sedi sulla mappa', compatto: true, elenco: visibili, colonne: {
        'Codice': 'codice', 'Denominazione': 'denominazione', 'Tipo': (s) => _etichette[_tipo(s.cast())], 'Ambito': 'ambito', 'Comune': 'comune',
        'Indirizzo': 'indirizzo', 'Latitudine': 'lat', 'Longitudine': 'lon', 'Dismessa': (s) => _dismessa(s.cast()),
        'In costruzione': (s) => _inCostruzione(s.cast()),
        if (_conBim) 'Modelli BIM': 'modelli_bim',
      }),
      _sceltaAmbito(),
      _sceltaEtichette('scelta-nomi', 'Nomi delle sedi',
          'Nomi interi delle sedi sulla mappa fino a questa categoria', _nomi, (v) => _cambiaEtichette(nomi: v)),
      _sceltaEtichette('scelta-codici', 'Codici delle sedi',
          'Codici delle sedi sulla mappa fino a questa categoria', _codici, (v) => _cambiaEtichette(codici: v)),
    ]);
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
      for (final a in _avvisi)
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
          child: Row(children: [
            Icon(Icons.cloud_off, size: 16, color: tema.colorScheme.error),
            const SizedBox(width: 6),
            Expanded(child: Text(a, style: tema.textTheme.bodySmall)),
          ]),
        ),
      Expanded(
        child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Expanded(child: VistaMappa(controllo: _vista)),
          const VerticalDivider(width: 1),
          _pannelloLivelli(),
        ]),
      ),
      const CreditiPagina.mappa(['eugenio', 'ortofoto-agea', 'openstreetmap', 'catasto-ade', 'dbtr-er', 'confini-istat', 'comuni-json',
          'maplibre', 'pmtiles', 'noto-sans']),
    ]);
  }
}

/// Retino dei contorni nella legenda: velatura uniforme semitrasparente del colore della sede con
/// il bordo (come OPACITA_RETINO di aura_mappa.js).
class _Retino extends CustomPainter {
  _Retino(this.colore);
  final Color colore;

  @override
  void paint(Canvas canvas, Size size) {
    final r = Offset.zero & size;
    canvas.save();
    canvas.clipRect(r);
    final p = Paint()..color = colore.withValues(alpha: 0.35);
    canvas.drawRect(r, p);
    canvas.restore();
    canvas.drawRect(r.deflate(0.75), Paint()
      ..color = colore
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.5);
  }

  @override
  bool shouldRepaint(_Retino vecchio) => vecchio.colore != colore;
}

/// Simbolo di una sede nella legenda (cerchio con bordo scuro, rombo, quadrato, triangolo); sulla
/// mappa li disegna web/mappa3d/aura_mappa.js con le stesse forme e colori.
class _Simbolo extends CustomPainter {
  _Simbolo(this.forma, this.colore, {this.cantiere = false});
  final _Forma forma;
  final Color colore;
  final bool cantiere; // bordo arancione tratteggiato (solo per il cerchio della legenda)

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
        if (cantiere) {
          final tratto = Paint()
            ..color = const Color(0xFFFF6D00)
            ..style = PaintingStyle.stroke
            ..strokeWidth = 2.5;
          final arco = Rect.fromCircle(center: c, radius: l / 2 - 1.25);
          for (var i = 0; i < 6; i++) {
            canvas.drawArc(arco, i * math.pi / 3, math.pi / 5, false, tratto);
          }
        }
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
  bool shouldRepaint(_Simbolo vecchio) => vecchio.forma != forma || vecchio.colore != colore || vecchio.cantiere != cantiere;
}
