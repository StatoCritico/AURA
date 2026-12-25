import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import '../crediti.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_patrimonio.dart';
import 'modo_mappa.dart';
import 'navigazione.dart';
import 'vista_mappa.dart';

/// Patrimonio → Identifica (18/12/2026, progettazione/aura_patrimonio.md): correzione delle particelle catastali di
/// una sede scegliendole sulla mappa. A sinistra la mappa del Patrimonio (web/mappa3d, modalità «identifica» di
/// aura_identifica.js), a destra il pannello della sede.
///
/// - Si sceglie la sede (codice o nome; anche le sedi senza punto, che si mettono sulla mappa da qui).
/// - All'apertura si caricano dal WFS dell'Agenzia delle Entrate tutte le particelle attorno alla sede (±350 m) e
///   la mappa le colora: azzurro = della sede, verde = da aggiungere, rosso = da togliere, arancio = di un'altra sede.
///   Spostando la mappa lontano se ne caricano altre (o con «Carica le particelle qui»).
/// - Clic su una particella: la aggiunge o la toglie; clic su un edificio (corpi del DBTR): la sua particella;
///   Maiuscolo + trascinamento: rettangolo, aggiunge tutte le particelle toccate; il segnaposto si trascina per
///   spostare il punto della sede.
/// - Per le particelle da aggiungere si possono scrivere i subalterni (es. «1-5, 8»; vuoto = una riga senza
///   subalterno). «Anteprima e conferma» elenca le operazioni con le caselle (righe nuove o chiuse della tabella
///   catasto, particelle incluse o escluse dal contorno, punto) e, con «Usa», le esegue; facoltative le visure
///   delle particelle aggiunte. Il contorno della sede si ricalcola subito.
class IdentificaPatrimonio extends StatefulWidget {
  const IdentificaPatrimonio({super.key, this.controllo, this.sediVisibili, this.catasto, this.suCatasto, this.suSede});

  /// Collegamento con la mappa (messaggi mandati e ricevuti): dalla pagina con le schede (identifica_schede.dart) per
  /// volare su un punto, nelle prove per leggere i messaggi.
  final ControlloVistaMappa? controllo;

  /// (22/12/2026) Sedi da mostrare (filtri della pagina); null = tutte.
  final Set<int>? sediVisibili;

  /// (22/12/2026) Particelle del catasto dell'ente (FeatureCollection di GET /identifica/forme, già filtrate).
  final List<Map<String, dynamic>>? catasto;

  /// (22/12/2026) Clic su una particella del catasto: riferimento e unità.
  final void Function(String rif, List<int> unita)? suCatasto;

  /// (22/12/2026) Sede scelta (o null).
  final ValueChanged<int?>? suSede;

  /// Raggio (m) delle particelle caricate attorno a un punto.
  static const raggio = 350.0;

  /// Larghezza del pannello a destra.
  static const larghezzaPannello = 380.0;

  /// Colori della mappa (gli stessi di COLORI in aura_identifica.js).
  static const colori = {
    'sede': Color(0xFF1E88E5),
    'aggiungi': Color(0xFF2E9D4F),
    'togli': Color(0xFFE53935),
    'altra': Color(0xFFF08A00),
  };

  @override
  State<IdentificaPatrimonio> createState() => IdentificaPatrimonioState();
}

/// Una particella del WFS (Feature con le proprietà del server).
class _Particella {
  _Particella(this.rif, this.proprieta, this.geometria);

  factory _Particella.daMessaggio(Map<String, Object?> m) => _Particella(
        '${m['rif']}',
        Map<String, dynamic>.from((m['proprieta'] as Map?) ?? const {}),
        m['geometria'] == null ? null : Map<String, dynamic>.from(m['geometria'] as Map),
      );

  final String rif;
  final Map<String, dynamic> proprieta;
  final Map<String, dynamic>? geometria;
  final subalterni = TextEditingController();

  String get belfiore => '${proprieta['belfiore'] ?? ''}';
  String get foglio => '${proprieta['foglio'] ?? ''}';
  String get numero => '${proprieta['numero'] ?? ''}';
  String get testo => '${proprieta['comune'] ?? belfiore} fg $foglio part $numero';
  List<Map<String, dynamic>> get sedi => [for (final s in (proprieta['sedi'] as List?) ?? const []) Map<String, dynamic>.from(s as Map)];
}

/// Chiave di una particella senza il riferimento AdE: comune (Belfiore), foglio e numero normalizzati.
String chiaveParticella(Object? belfiore, Object? foglio, Object? numero) {
  String norma(Object? v) {
    final t = '${v ?? ''}'.trim().toUpperCase();
    final n = t.replaceFirst(RegExp(r'^0+(?=.)'), '');
    return n;
  }

  return '${'${belfiore ?? ''}'.toUpperCase()}|${norma(foglio)}|${norma(numero)}';
}

class IdentificaPatrimonioState extends State<IdentificaPatrimonio> with VistaMappaModo<IdentificaPatrimonio> {
  late final ControlloVistaMappa _vista = widget.controllo ?? ControlloVistaMappa();
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));

  @override
  ControlloVistaMappa get vistaMappa => _vista;

  Map<String, dynamic>? _config;
  List<Map<String, dynamic>> _sedi = const [];
  bool _vistaPronta = false;
  bool _configurata = false;
  String? _errore;

  int? _sedeId;
  Map<String, dynamic>? _stato;
  bool _caricaStato = false;
  final Map<String, _Particella> _caricate = {};
  final List<(double, double)> _centri = [];
  bool _caricaParticelle = false;
  String? _erroreParticelle;
  (double, double)? _centroVista;

  /// Scelte non ancora confermate.
  final Map<String, _Particella> _aggiungi = {};
  final Map<String, Map<String, dynamic>> _togli = {}; // chiave → {rif?, belfiore, foglio, numero, testo}
  (double, double)? _punto;
  final List<String> _avvisi = [];

  NavigatorePatrimonio? _nav;

  @override
  void initState() {
    super.initState();
    _vista.suMessaggio = _messaggio;
    _carica();
    try {
      _nav = navigatoreDi(context)..addListener(_richiesta);
    } catch (_) {
      _nav = null; // fuori dalla pagina Patrimonio (prove)
    }
    WidgetsBinding.instance.addPostFrameCallback((_) => _richiesta());
  }

  /// «Correggi sulla mappa» dalla scheda di una sede: Identifica con quella sede.
  void _richiesta() {
    final r = _nav?.perMe('identifica');
    if (r == null || !mounted) return;
    _nav!.consuma(r);
    if (r.id != null && r.id != _sedeId) _scegliSede(r.id!);
  }

  @override
  void didUpdateWidget(covariant IdentificaPatrimonio oldWidget) {
    super.didUpdateWidget(oldWidget);
    final vecchio = oldWidget;
    if (!_configurata) return;
    if (!identical(vecchio.sediVisibili, widget.sediVisibili)) _inviaSedi();
    if (!identical(vecchio.catasto, widget.catasto)) _inviaCatasto();
  }

  void _inviaSedi() => _vista.invia({'tipo': 'sedi', 'sedi': [
        for (final s in _sedi)
          if (s['lat'] != null && s['lon'] != null && (widget.sediVisibili?.contains(s['id']) ?? true)) s
      ], 'inquadra': false});

  void _inviaCatasto() {
    if (widget.catasto == null) return;
    _vista.invia({'tipo': 'id_catasto', 'features': widget.catasto});
  }

  /// Sceglie la sede da fuori (tabelle, controlli, scheda della particella).
  void scegli(int id) {
    if (id != _sedeId) _scegliSede(id);
  }

  @override
  void dispose() {
    _nav?.removeListener(_richiesta);
    if (_vista.suMessaggio == _messaggio) _vista.suMessaggio = null;
    for (final p in [..._aggiungi.values, ..._caricate.values]) {
      p.subalterni.dispose();
    }
    super.dispose();
  }

  Future<void> _carica() async {
    try {
      final api = _ap.api;
      _config ??= await api.get('$percorsoPatrimonio/mappa/config') as Map<String, dynamic>;
      final r = await api.get('$percorsoPatrimonio/mappa/sedi', query: {'anche_senza_posizione': '1'}) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _sedi = (r['sedi'] as List).cast<Map<String, dynamic>>();
        _errore = null;
      });
      if (_vistaPronta) _inviaTutto();
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  static double? _numero(Object? v) => v is num ? v.toDouble() : double.tryParse('${v ?? ''}'.replaceAll(',', '.'));

  String get _baseApi {
    final pagina = Uri.base;
    return _ap.api.baseUrl.isNotEmpty
        ? _ap.api.baseUrl
        : (pagina.isScheme('http') || pagina.isScheme('https') ? pagina.origin : '');
  }

  // ------------------------------------------------------------------ messaggi con la mappa

  void _messaggio(Map<String, Object?> m) {
    if (!mounted) return;
    switch (m['tipo']) {
      case 'pronto':
        _vistaPronta = true;
        if (_config != null) _inviaTutto();
      case 'stato':
        setState(() => messaggioVistaMappa(m));
      case 'id_particella':
        _clicParticella(_Particella.daMessaggio(m));
      case 'id_rettangolo':
        _rettangolo([for (final x in (m['particelle'] as List?) ?? const []) _Particella.daMessaggio(Map<String, Object?>.from(x as Map))]);
      case 'id_punto':
        final lat = _numero(m['lat']), lon = _numero(m['lon']);
        if (lat != null && lon != null) setState(() => _punto = (lat, lon));
      case 'id_vista':
        final lat = _numero(m['lat']), lon = _numero(m['lon']), zoom = _numero(m['zoom']) ?? 0;
        if (lat != null && lon != null) {
          _centroVista = (lat, lon);
          if (_sedeId != null && zoom >= 15 && !_vicinoAiCaricati(lat, lon)) _caricaAttorno(lat, lon);
        }
      case 'id_avviso':
        mostraMessaggio(context, '${m['testo'] ?? ''}');
      case 'id_catasto_clic':
        widget.suCatasto?.call('${m['rif'] ?? ''}', [for (final x in (m['unita'] as List?) ?? const []) (x as num).toInt()]);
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
      'livelli': {
        'mappa': false, 'ortofoto': true, 'confini': true, 'comuni': true, 'edificio': true, 'terreno': true, 'altro': true,
        'dismesse': true, 'contorni': true, 'catasto': false, 'fabbricati': false,
      },
      'etichette': {'nomi': 3, 'codici': 3},
      'tema': Theme.of(context).brightness == Brightness.dark ? 'scuro' : 'chiaro',
    });
    _inviaSedi();
    if (_stato != null) {
      _attivaMappa(vola: true);
    } else if (widget.catasto != null) {
      // 22/12/2026: modalità Identifica anche senza sede, per il clic sulle particelle del catasto
      _vista.invia({'tipo': 'identifica', 'attiva': true, 'vola': false, 'sede': null});
    }
    _inviaCatasto();
  }

  // ------------------------------------------------------------------ sede scelta

  Future<void> _scegliSede(int id) async {
    widget.suSede?.call(id);
    setState(() {
      _sedeId = id;
      _caricaStato = true;
      _stato = null;
      _aggiungi.clear();
      _togli.clear();
      _punto = null;
      _avvisi.clear();
      _caricate.clear();
      _centri.clear();
    });
    _vista.invia({'tipo': 'id_particelle', 'features': const [], 'sostituisci': true});
    await _ricaricaStato(vola: true);
  }

  Future<void> _ricaricaStato({bool vola = false}) async {
    final id = _sedeId;
    if (id == null) return;
    try {
      final s = await _ap.api.get('$percorsoPatrimonio/identifica/stato', query: {'sede_id': '$id'}) as Map<String, dynamic>;
      if (!mounted || _sedeId != id) return;
      setState(() {
        _stato = s;
        _caricaStato = false;
      });
      _attivaMappa(vola: vola);
      final sede = s['sede'] as Map<String, dynamic>;
      final lat = _numero(sede['lat']), lon = _numero(sede['lon']);
      if (lat != null && lon != null) {
        if (_caricate.isEmpty) _caricaAttorno(lat, lon);
      } else if (sede['comune'] != null) {
        _vista.invia({'tipo': 'id_vai_comune', 'nome': sede['comune']});
      }
      _inviaStati();
    } catch (e) {
      if (mounted) {
        setState(() => _caricaStato = false);
        mostraErrore(context, e);
      }
    }
  }

  void _attivaMappa({bool vola = false}) {
    final sede = _stato?['sede'] as Map<String, dynamic>?;
    if (!_vistaPronta || !_configurata) return;
    _vista.invia({
      'tipo': 'identifica',
      'attiva': true,
      'vola': vola,
      'sede': sede == null ? null : {'id': sede['id'], 'codice': sede['codice'], 'lat': sede['lat'], 'lon': sede['lon']},
    });
  }

  bool _vicinoAiCaricati(double lat, double lon) => _centri.any((c) => _metri(c.$1, c.$2, lat, lon) < IdentificaPatrimonio.raggio * 0.6);

  static double _metri(double lat1, double lon1, double lat2, double lon2) {
    const k = math.pi / 180;
    final x = (lon2 - lon1) * k * math.cos((lat1 + lat2) / 2 * k), y = (lat2 - lat1) * k;
    return math.sqrt(x * x + y * y) * 6371000;
  }

  Future<void> _caricaAttorno(double lat, double lon) async {
    if (_caricaParticelle) return;
    setState(() {
      _caricaParticelle = true;
      _erroreParticelle = null;
    });
    try {
      final fc = await _ap.api.get('$percorsoPatrimonio/identifica/particelle',
          query: {'lat': '$lat', 'lon': '$lon', 'raggio': '${IdentificaPatrimonio.raggio}'}) as Map<String, dynamic>;
      if (!mounted) return;
      final features = (fc['features'] as List).cast<Map<String, dynamic>>();
      setState(() {
        _centri.add((lat, lon));
        for (final f in features) {
          final p = Map<String, dynamic>.from(f['properties'] as Map);
          _caricate.putIfAbsent('${p['rif']}', () => _Particella('${p['rif']}', p, Map<String, dynamic>.from(f['geometry'] as Map)));
        }
      });
      _vista.invia({'tipo': 'id_particelle', 'features': features});
      _inviaStati();
      // contorno non ancora calcolato (sede mai vista sulla mappa): lo si chiede ora e si rileggono i dati della sede,
      // così le particelle del contorno risultano «della sede»
      if (_stato != null && _stato!['contorno'] == null && (_stato!['sede'] as Map)['lat'] != null) {
        final id = _sedeId;
        try {
          await _ap.api.get('$percorsoPatrimonio/mappa/contorni', query: {'ids': '$id'});
        } catch (_) {
          // il contorno resta da calcolare: la mappa lo chiederà da sé
        }
        if (mounted && _sedeId == id) await _ricaricaStato();
      }
    } catch (e) {
      if (mounted) setState(() => _erroreParticelle = '$e');
    } finally {
      if (mounted) setState(() => _caricaParticelle = false);
    }
  }

  // ------------------------------------------------------------------ stati delle particelle

  /// Chiavi (Belfiore|foglio|numero) delle particelle della sede: tabella catasto, Identifica (incluse) e contorno.
  Set<String> get _chiaviSede {
    final s = _stato;
    if (s == null) return const {};
    return {
      for (final p in (s['particelle'] as List).cast<Map<String, dynamic>>()) chiaveParticella(p['belfiore'], p['foglio'], p['numero']),
      for (final d in (s['identificate'] as List).cast<Map<String, dynamic>>())
        if (d['stato'] == 'inclusa') chiaveParticella(d['belfiore'], d['foglio'], d['numero']),
      for (final p in (((s['contorno'] as Map?)?['particelle'] as List?) ?? const []).cast<Map>())
        chiaveParticella(p['comune'], p['foglio'], p['numero']),
    };
  }

  /// Riferimenti AdE delle particelle escluse con Identifica (non sono della sede anche se il catasto le ha).
  Set<String> get _escluse => {
        for (final d in ((_stato?['identificate'] as List?) ?? const []).cast<Map<String, dynamic>>())
          if (d['stato'] == 'esclusa') '${d['rif']}',
      };

  String _statoDi(_Particella p) {
    if (_aggiungi.containsKey(p.rif)) return 'aggiungi';
    if (_togli.containsKey(chiaveParticella(p.belfiore, p.foglio, p.numero))) return 'togli';
    if (!_escluse.contains(p.rif) && _chiaviSede.contains(chiaveParticella(p.belfiore, p.foglio, p.numero))) return 'sede';
    if (p.sedi.any((s) => s['id'] != _sedeId)) return 'altra';
    return 'niente';
  }

  void _inviaStati() {
    _vista.invia({
      'tipo': 'id_stati',
      'stati': {
        for (final p in _caricate.values)
          if (_statoDi(p) != 'niente') p.rif: _statoDi(p),
      },
    });
  }

  void _clicParticella(_Particella p) {
    if (_stato == null) return;
    final k = chiaveParticella(p.belfiore, p.foglio, p.numero);
    setState(() {
      if (_aggiungi.containsKey(p.rif)) {
        _aggiungi.remove(p.rif)?.subalterni.dispose();
      } else if (_togli.containsKey(k)) {
        _togli.remove(k);
      } else if (_statoDi(p) == 'sede') {
        _togli[k] = {'rif': p.rif, 'belfiore': p.belfiore, 'foglio': p.foglio, 'numero': p.numero, 'testo': p.testo};
      } else {
        _aggiungi[p.rif] = p;
      }
    });
    _inviaStati();
  }

  void _rettangolo(List<_Particella> scelte) {
    if (_stato == null) return;
    var n = 0;
    setState(() {
      for (final p in scelte) {
        final st = _statoDi(p);
        if (st == 'niente' || st == 'altra') {
          _aggiungi[p.rif] = p;
          n++;
        }
      }
    });
    _inviaStati();
    mostraMessaggio(context, n == 0 ? 'Nessuna particella nuova nel rettangolo' : '$n particelle da aggiungere');
  }

  void _togliDalCatasto(Map<String, dynamic> p) {
    final k = chiaveParticella(p['belfiore'], p['foglio'], p['numero']);
    final caricata = _caricate.values.where((x) => chiaveParticella(x.belfiore, x.foglio, x.numero) == k).firstOrNull;
    setState(() {
      if (_togli.containsKey(k)) {
        _togli.remove(k);
      } else {
        _togli[k] = {
          'rif': caricata?.rif ?? (p['identifica'] as Map?)?['rif'],
          'belfiore': p['belfiore'], 'foglio': p['foglio'], 'numero': p['numero'], 'testo': p['testo'],
        };
      }
    });
    _inviaStati();
  }

  void _annullaScelte() {
    setState(() {
      for (final p in _aggiungi.values) {
        p.subalterni.clear();
      }
      _aggiungi.clear();
      _togli.clear();
      _punto = null;
    });
    final sede = _stato?['sede'] as Map<String, dynamic>?;
    _vista.invia({'tipo': 'id_punto', 'lat': sede?['lat'], 'lon': sede?['lon']});
    _inviaStati();
  }

  bool get _scelte => _aggiungi.isNotEmpty || _togli.isNotEmpty || _punto != null;

  Map<String, Object?> _corpo() => {
        'sede_id': _sedeId,
        'aggiungi': [
          for (final p in _aggiungi.values) {'rif': p.rif, 'geometria': p.geometria, 'subalterni': p.subalterni.text},
        ],
        'togli': [
          for (final t in _togli.values)
            if (t['rif'] != null) {'rif': t['rif']} else {'belfiore': t['belfiore'], 'foglio': t['foglio'], 'numero': t['numero']},
        ],
        'punto': _punto == null ? null : {'lat': _punto!.$1, 'lon': _punto!.$2},
      };

  Future<void> _anteprima() async {
    final consultazione = soloConsultazione(context);
    final corpo = _corpo();
    Map<String, dynamic> a;
    try {
      a = await _ap.api.post('$percorsoPatrimonio/identifica/anteprima', corpo) as Map<String, dynamic>;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    }
    if (!mounted) return;
    final esito = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (c) => PointerInterceptor(
        child: _Anteprima(anteprima: a, corpo: corpo, ap: _ap, consultazione: consultazione),
      ),
    );
    if (esito == null || !mounted) return;
    final fatto = esito['fatto'] as Map<String, dynamic>;
    final visure = esito['visure'] as Map<String, dynamic>;
    final righe = [
      if ((fatto['righe_create'] as num) > 0) '${fatto['righe_create']} righe nuove nel catasto',
      if ((fatto['righe_chiuse'] as num) > 0) '${fatto['righe_chiuse']} righe chiuse',
      if ((fatto['incluse'] as num) > 0) '${fatto['incluse']} particelle nel contorno',
      if ((fatto['escluse'] as num) > 0) '${fatto['escluse']} particelle fuori dal contorno',
      if (fatto['punto'] == true) 'punto spostato',
      if ((visure['richieste'] as num) > 0) '${visure['richieste']} visure richieste',
    ];
    mostraMessaggio(context, 'Fatto: ${righe.join(', ')}');
    setState(() {
      _avvisi
        ..clear()
        ..addAll([for (final x in (esito['avvisi'] as List?) ?? const []) '$x'])
        ..addAll([for (final x in (visure['errori'] as List?) ?? const []) '$x'])
        ..addAll([if (esito['errore_contorno'] != null) 'Contorno non ricalcolato ora: ${esito['errore_contorno']}']);
      for (final p in _aggiungi.values) {
        p.subalterni.clear();
      }
      _aggiungi.clear();
      _togli.clear();
      _punto = null;
    });
    if (esito['contorno'] != null) _vista.invia({'tipo': 'contorno', 'id': _sedeId, 'contorno': esito['contorno']});
    if (fatto['punto'] == true) await _carica();
    await _ricaricaStato();
  }

  // ------------------------------------------------------------------ pannello

  Widget _sceltaSede() {
    final tema = Theme.of(context);
    String etichetta(Map<String, dynamic> s) => '${s['codice'] ?? ''} – ${s['denominazione'] ?? ''}';
    return SizedBox(
      width: 420,
      child: Autocomplete<Map<String, dynamic>>(
        key: const ValueKey('identifica-sede'),
        displayStringForOption: etichetta,
        optionsBuilder: (v) {
          final q = v.text.trim().toLowerCase();
          if (q.isEmpty) return const [];
          return _sedi.where((s) => '${etichetta(s)} ${s['comune'] ?? ''}'.toLowerCase().contains(q)).take(30);
        },
        onSelected: (s) => _scegliSede((s['id'] as num).toInt()),
        optionsViewBuilder: (c, scegli, opzioni) => Align(
          alignment: Alignment.topLeft,
          child: PointerInterceptor(
            child: Material(
              elevation: 4,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxHeight: 320, maxWidth: 420),
                child: ListView(shrinkWrap: true, padding: EdgeInsets.zero, children: [
                  for (final s in opzioni)
                    ListTile(
                      dense: true,
                      title: Text(etichetta(s)),
                      subtitle: Text([s['comune'], if (s['lat'] == null) 'senza punto'].whereType<Object>().join(' · '),
                          style: tema.textTheme.bodySmall),
                      onTap: () => scegli(s),
                    ),
                ]),
              ),
            ),
          ),
        ),
        fieldViewBuilder: (c, testo, fuoco, invio) => TextField(
          controller: testo,
          focusNode: fuoco,
          decoration: const InputDecoration(
            labelText: 'Sede da correggere (codice o nome)',
            isDense: true,
            border: OutlineInputBorder(),
            prefixIcon: Icon(Icons.search),
          ),
        ),
      ),
    );
  }

  Widget _titoletto(String t, {Widget? coda}) => Padding(
        padding: const EdgeInsets.only(top: 12, bottom: 4),
        child: Row(children: [
          Expanded(child: Text(t, style: Theme.of(context).textTheme.titleSmall)),
          ?coda,
        ]),
      );

  Widget _pallino(String stato) => Container(
        width: 12,
        height: 12,
        decoration: BoxDecoration(
          color: IdentificaPatrimonio.colori[stato]?.withValues(alpha: 0.5),
          border: Border.all(color: IdentificaPatrimonio.colori[stato] ?? Colors.grey, width: 2),
        ),
      );

  Widget _pannello() {
    final tema = Theme.of(context);
    final s = _stato;
    if (_sedeId == null) {
      return Padding(
        padding: const EdgeInsets.all(16),
        child: Text('Scegli una sede in alto: la mappa va sulla sede e carica le particelle catastali attorno.\n\n'
            'Clic su una particella per aggiungerla o toglierla, clic su un edificio per la sua particella, '
            'Maiuscolo + trascinamento per sceglierne tante insieme, trascina il segnaposto per spostare il punto della sede.',
            style: tema.textTheme.bodyMedium),
      );
    }
    if (s == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final sede = s['sede'] as Map<String, dynamic>;
    final contorno = s['contorno'] as Map<String, dynamic>?;
    final mancanti = [for (final x in (contorno?['mancanti'] as List?) ?? const []) '$x'];
    final particelle = (s['particelle'] as List).cast<Map<String, dynamic>>();
    final senzaPunto = sede['lat'] == null;
    final codici = s['codici_comuni'] as Map<String, dynamic>?;
    return ListView(padding: const EdgeInsets.fromLTRB(12, 8, 12, 12), children: [
      Text('${sede['codice']} – ${sede['denominazione']}', style: tema.textTheme.titleMedium),
      Text([sede['indirizzo'], sede['comune'], if (sede['belfiore'] != null) 'codice catastale ${sede['belfiore']}']
          .whereType<Object>()
          .join(' · '), style: tema.textTheme.bodySmall),
      if (s['installata'] != true)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text('Identifica non è ancora installata sul server (manca la migrazione 0111): si può guardare, non confermare.',
              style: TextStyle(color: tema.colorScheme.error)),
        ),
      const SizedBox(height: 6),
      Text(
        contorno == null
            ? (senzaPunto ? 'Contorno: la sede non ha il punto sulla mappa.' : 'Contorno: non ancora calcolato.')
            : 'Contorno: ${_esito(contorno['esito'] as String?)}, ${(contorno['particelle'] as List).length} particelle.',
        style: tema.textTheme.bodySmall,
      ),
      if (mancanti.isNotEmpty)
        Text('Non trovate vicino al punto: ${mancanti.join(', ')}', style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.error)),
      if (senzaPunto || _punto != null)
        _riquadro(
          'Punto della sede',
          [
            Text(_punto == null
                ? 'La sede non ha il punto: porta la mappa sulla sede e usa «Punto al centro della mappa», poi trascina il segnaposto.'
                : 'Nuovo punto: ${_punto!.$1.toStringAsFixed(6)}, ${_punto!.$2.toStringAsFixed(6)}'),
            Wrap(spacing: 8, children: [
              OutlinedButton.icon(
                key: const ValueKey('punto-centro'),
                onPressed: _centroVista == null
                    ? null
                    : () {
                        setState(() => _punto = _centroVista);
                        _vista.invia({'tipo': 'id_punto', 'lat': _punto!.$1, 'lon': _punto!.$2});
                        if (!_vicinoAiCaricati(_punto!.$1, _punto!.$2)) _caricaAttorno(_punto!.$1, _punto!.$2);
                      },
                icon: const Icon(Icons.my_location, size: 18),
                label: const Text('Punto al centro della mappa'),
              ),
              if (_punto != null)
                TextButton(
                  onPressed: () {
                    setState(() => _punto = null);
                    _vista.invia({'tipo': 'id_punto', 'lat': sede['lat'], 'lon': sede['lon']});
                  },
                  child: const Text('Annulla'),
                ),
            ]),
          ],
        ),
      _titoletto(
        'Particelle della sede (${particelle.length})',
        coda: ScaricaTabella.mappe(titolo: 'Particelle di ${sede['codice']}', compatto: true, elenco: particelle, colonne: {
          'Codice catastale': 'belfiore', 'Foglio': 'foglio', 'Particella': 'numero', 'Subalterni': (p) => (p['subalterni'] as List).join(', '),
          'Fuori dal contorno': (p) => (p['identifica'] as Map?)?['stato'] == 'esclusa',
        }),
      ),
      if (particelle.isEmpty) Text('Nessuna particella nella tabella catasto.', style: tema.textTheme.bodySmall),
      for (final p in particelle)
        _rigaParticella(
          '${p['testo']}',
          [
            if ((p['subalterni'] as List).isNotEmpty) 'sub ${(p['subalterni'] as List).join(', ')}' else 'senza subalterno',
            if (p['belfiore'] == '') 'comune catastale non indicato',
            if ((p['identifica'] as Map?)?['stato'] == 'esclusa') 'fuori dal contorno',
          ].join(' · '),
          _togli.containsKey(chiaveParticella(p['belfiore'], p['foglio'], p['numero'])) ? 'togli' : 'sede',
          IconButton(
            tooltip: _togli.containsKey(chiaveParticella(p['belfiore'], p['foglio'], p['numero'])) ? 'Non togliere' : 'Togli dalla sede',
            icon: Icon(_togli.containsKey(chiaveParticella(p['belfiore'], p['foglio'], p['numero'])) ? Icons.undo : Icons.remove_circle_outline),
            onPressed: () => _togliDalCatasto(p),
          ),
        ),
      for (final t in _togli.values.where((t) => !particelle.any((p) => chiaveParticella(p['belfiore'], p['foglio'], p['numero']) ==
          chiaveParticella(t['belfiore'], t['foglio'], t['numero']))))
        _rigaParticella('${t['testo']}', 'solo nel contorno: esce dal contorno', 'togli',
            IconButton(tooltip: 'Non togliere', icon: const Icon(Icons.undo), onPressed: () {
              setState(() => _togli.remove(chiaveParticella(t['belfiore'], t['foglio'], t['numero'])));
              _inviaStati();
            })),
      _titoletto('Da aggiungere (${_aggiungi.length})'),
      if (_aggiungi.isEmpty) Text('Fai clic sulle particelle della mappa.', style: tema.textTheme.bodySmall),
      for (final p in _aggiungi.values)
        Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: Row(children: [
            _pallino('aggiungi'),
            const SizedBox(width: 8),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Text(p.testo),
                if (p.sedi.any((x) => x['id'] != _sedeId))
                  Text('anche di ${p.sedi.where((x) => x['id'] != _sedeId).map((x) => x['codice']).join(', ')}',
                      style: tema.textTheme.bodySmall?.copyWith(color: IdentificaPatrimonio.colori['altra'])),
                const SizedBox(height: 4),
                TextField(
                  key: ValueKey('subalterni-${p.rif}'),
                  controller: p.subalterni,
                  decoration: const InputDecoration(
                    isDense: true,
                    labelText: 'Subalterni (es. 1-5, 8)',
                    helperText: 'vuoto: una riga senza subalterno',
                    border: OutlineInputBorder(),
                  ),
                ),
              ]),
            ),
            IconButton(
              tooltip: 'Non aggiungere',
              icon: const Icon(Icons.close),
              onPressed: () {
                setState(() => _aggiungi.remove(p.rif));
                _inviaStati();
              },
            ),
          ]),
        ),
      const SizedBox(height: 12),
      Wrap(spacing: 8, runSpacing: 8, children: [
        FilledButton.icon(
          key: const ValueKey('identifica-anteprima'),
          onPressed: _scelte ? _anteprima : null,
          icon: const Icon(Icons.fact_check_outlined),
          label: const Text('Anteprima e conferma…'),
        ),
        TextButton(onPressed: _scelte ? _annullaScelte : null, child: const Text('Annulla le scelte')),
      ]),
      for (final a in _avvisi)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text(a, style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.error)),
        ),
      _titoletto('Legenda'),
      for (final (st, t) in [
        ('sede', 'della sede'),
        ('aggiungi', 'da aggiungere'),
        ('togli', 'da togliere'),
        ('altra', 'di un\'altra sede'),
      ])
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: Row(children: [_pallino(st), const SizedBox(width: 8), Text(t, style: tema.textTheme.bodySmall)]),
        ),
      const SizedBox(height: 8),
      Text(
        'Particelle: Agenzia delle Entrate, cartografia catastale (CC BY 4.0). Codici catastali dei comuni: ISTAT '
        '(${codici?['comuni'] ?? '?'} comuni, ${codici?['fonte'] == 'copia inclusa in AURA' ? 'copia inclusa in AURA' : 'aggiornati il ${formatData(codici?['aggiornato'])}'}).',
        style: tema.textTheme.bodySmall,
      ),
    ]);
  }

  static String _esito(String? e) => switch (e) {
        'catasto' => 'particelle della tabella catasto',
        'parziale' => 'parziale (alcune particelle del catasto non trovate)',
        'punto' => 'particella del punto (nessuna nel catasto)',
        'nessuna' => 'nessuna particella',
        _ => e ?? '—',
      };

  Widget _riquadro(String titolo, List<Widget> figli) => Container(
        margin: const EdgeInsets.only(top: 8),
        padding: const EdgeInsets.all(8),
        decoration: BoxDecoration(
          border: Border.all(color: Theme.of(context).colorScheme.outlineVariant),
          borderRadius: BorderRadius.circular(6),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, spacing: 6, children: [
          Text(titolo, style: Theme.of(context).textTheme.labelLarge),
          ...figli,
        ]),
      );

  Widget _rigaParticella(String titolo, String dettaglio, String stato, Widget azione) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 1),
        child: Row(children: [
          _pallino(stato),
          const SizedBox(width: 8),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(titolo, style: stato == 'togli' ? const TextStyle(decoration: TextDecoration.lineThrough) : null),
              if (dettaglio.isNotEmpty) Text(dettaglio, style: Theme.of(context).textTheme.bodySmall),
            ]),
          ),
          azione,
        ]),
      );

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
    final strumenti = Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
      _sceltaSede(),
      OutlinedButton.icon(
        key: const ValueKey('carica-qui'),
        onPressed: _sedeId == null || _caricaParticelle || _centroVista == null
            ? null
            : () => _caricaAttorno(_centroVista!.$1, _centroVista!.$2),
        icon: _caricaParticelle
            ? const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2))
            : const Icon(Icons.download_outlined),
        label: Text(_caricaParticelle ? 'Carico le particelle… (5-20 s)' : 'Carica le particelle qui'),
      ),
      OutlinedButton.icon(
        onPressed: _sedeId == null ? null : () => _attivaMappa(vola: true),
        icon: const Icon(Icons.center_focus_strong),
        label: const Text('Vai alla sede'),
      ),
      SceltaModoMappa(modo: modoMappa, onCambia: scegliModoMappa),
      Text('${_caricate.length} particelle caricate', style: tema.textTheme.bodySmall),
    ]);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(padding: const EdgeInsets.fromLTRB(12, 12, 12, 4), child: strumenti),
      if (_erroreParticelle != null)
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
          child: Text('Particelle non caricate: $_erroreParticelle', style: TextStyle(color: tema.colorScheme.error)),
        ),
      if (_caricaStato) const LinearProgressIndicator(),
      Expanded(
        child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Expanded(child: VistaMappa(controllo: _vista)),
          const VerticalDivider(width: 1),
          SizedBox(width: IdentificaPatrimonio.larghezzaPannello, child: _pannello()),
        ]),
      ),
      const CreditiPagina.mappa(['eugenio', 'ortofoto-agea', 'catasto-ade', 'dbtr-er', 'confini-istat', 'maplibre', 'pmtiles', 'noto-sans']),
    ]);
  }
}

/// Anteprima delle operazioni con le caselle e conferma (con «Usa» sulla voce Identifica).
class _Anteprima extends StatefulWidget {
  const _Anteprima({required this.anteprima, required this.corpo, required this.ap, required this.consultazione});

  final Map<String, dynamic> anteprima;
  final Map<String, Object?> corpo;
  final ApiPatrimonio ap;
  final bool consultazione;

  @override
  State<_Anteprima> createState() => _AnteprimaState();
}

class _AnteprimaState extends State<_Anteprima> {
  late final List<Map<String, dynamic>> _ops = (widget.anteprima['operazioni'] as List).cast<Map<String, dynamic>>();
  late final Set<String> _scelte = {for (final o in _ops) '${o['id']}'};
  bool _visure = false;
  bool _invio = false;
  String? _errore;

  Future<void> _conferma() async {
    setState(() {
      _invio = true;
      _errore = null;
    });
    try {
      final r = await widget.ap.api.post('$percorsoPatrimonio/identifica/conferma',
          {...widget.corpo, 'scelte': _scelte.toList(), 'visure': _visure}) as Map<String, dynamic>;
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (mounted) {
        setState(() {
          _invio = false;
          _errore = '$e';
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final sede = widget.anteprima['sede'] as Map<String, dynamic>;
    final avvisi = [for (final a in (widget.anteprima['avvisi'] as List?) ?? const []) '$a'];
    final aggiunte = _ops.any((o) => o['tipo'] == 'aggiungi_catasto' && _scelte.contains(o['id']));
    return AlertDialog(
      title: Text('Correzione di ${sede['codice']} – ${sede['denominazione']}'),
      content: SizedBox(
        width: 640,
        child: ListView(shrinkWrap: true, children: [
          if (_ops.isEmpty) const Text('Nessuna operazione da fare.'),
          for (final o in _ops)
            CheckboxListTile(
              key: ValueKey('op-${o['id']}'),
              dense: true,
              controlAffinity: ListTileControlAffinity.leading,
              value: _scelte.contains(o['id']),
              onChanged: (v) => setState(() => v == true ? _scelte.add('${o['id']}') : _scelte.remove('${o['id']}')),
              title: Text('${o['testo']}'),
            ),
          if (_ops.any((o) => o['tipo'] == 'aggiungi_catasto'))
            CheckboxListTile(
              key: const ValueKey('chiedi-visure'),
              dense: true,
              controlAffinity: ListTileControlAffinity.leading,
              value: _visure && aggiunte,
              onChanged: aggiunte ? (v) => setState(() => _visure = v ?? false) : null,
              title: const Text('Chiedi le visure delle particelle aggiunte'),
              subtitle: const Text('Con visura-api; poi Visure → Allinea dati propone i subalterni (serve «Usa» su Visure)'),
            ),
          for (final a in avvisi)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Icon(Icons.info_outline, size: 16, color: tema.colorScheme.tertiary),
                const SizedBox(width: 6),
                Expanded(child: Text(a, style: tema.textTheme.bodySmall)),
              ]),
            ),
          if (_errore != null)
            Padding(padding: const EdgeInsets.only(top: 8), child: Text(_errore!, style: TextStyle(color: tema.colorScheme.error))),
        ]),
      ),
      actions: [
        TextButton(onPressed: _invio ? null : () => Navigator.pop(context), child: const Text('Chiudi')),
        AzioneModifica(
          consultazione: widget.consultazione,
          child: FilledButton(
            key: const ValueKey('identifica-conferma'),
            onPressed: widget.consultazione || _invio || _scelte.isEmpty ? null : _conferma,
            child: Text(_invio ? 'Conferma in corso…' : 'Conferma'),
          ),
        ),
      ],
    );
  }
}
