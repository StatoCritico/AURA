import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import '../crediti.dart';
import '../patrimonio/api_patrimonio.dart';
import '../patrimonio/modo_mappa.dart';
import '../patrimonio/vista_mappa.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'conferma_disegno.dart';
import 'fv_calcoli.dart';
import 'scheda_sede.dart' show percorsoEnergia;
import 'sottoschede.dart' show TabControllerGuardato;

/// Energia → Autoproduzione → Mappa (23/12/2026, progettazione/aura_energia_mappa.md): impianti di produzione
/// localizzati e disegnati sull'edificio 3D. A sinistra l'elenco (filtri per sede e stato) e il pannello
/// dell'impianto scelto, a destra la mappa del Patrimonio con la modalità di web/mappa3d/aura_impianti.js.
///
/// - Fotovoltaico e solare termico = superfici, ognuna con la sua posa (tetto piano, aderente alla falda, a terra,
///   pensilina); gli altri = un punto con il livello (interrato, a terra, in copertura).
/// - Si può disegnare l'impianto scelto («Disegna») o partire dal disegno («Nuovo disegno») e poi creare l'impianto o
///   associare il disegno a uno esistente.
/// - Disegna, Sposta, Cancella e Salva con «Usa» su Autoproduzione; con «Mostra» solo consultazione.
/// - Aree e potenza stimata mentre si disegna (fv_calcoli.dart; quelle salvate le calcola il server). La potenza va in
///   archivio solo dopo la conferma (conferma_disegno.dart).
class MappaImpiantiPagina extends StatefulWidget {
  const MappaImpiantiPagina({super.key, this.controllo});

  /// Per le prove: collegamento con la mappa (messaggi mandati e ricevuti).
  final ControlloVistaMappa? controllo;

  static const larghezzaPannello = 400.0;

  /// Stati nell'ordine della vita dell'impianto, con il colore delle superfici sulla mappa (GRUPPI di aura_impianti.js).
  static const stati = <String, Color>{
    'studio': Color(0xFF90CAF9),
    'progetto': Color(0xFF90CAF9),
    'lavori': Color(0xFF1E88E5),
    'allacciamento': Color(0xFF1E88E5),
    'esercizio': Color(0xFF0D3C8C),
    'dismesso': Color(0xFF8D8D8D),
  };

  /// Scelte per le superfici: etichetta e tipologia dell'impianto (la posa è della singola superficie).
  static const pose = <String, (String, String)>{
    'piano': ('Tetto piano', 'tetto'),
    'aderente': ('Aderente alla falda', 'tetto'),
    'terra': ('A terra', 'terra'),
    'pensilina': ('Pensilina', 'pensilina'),
  };

  /// Voci di «Nuovo disegno»: etichetta, tipo dell'impianto, tipologia del fotovoltaico.
  static const nuovi = <(String, String, String?)>[
    ('Fotovoltaico su tetto', 'Fotovoltaico', 'tetto'),
    ('Fotovoltaico a terra', 'Fotovoltaico', 'terra'),
    ('Fotovoltaico su pensilina', 'Fotovoltaico', 'pensilina'),
    ('Solare termico', 'Solare termico', null),
    ('Cogenerazione', 'Cogenerazione', null),
    ('Trigenerazione', 'Trigenerazione', null),
    ('Fuel cell', 'Fuel cell', null),
    ('Altro', 'Altro', null),
  ];

  /// Altezza predefinita e ammessa dei moduli sul piano d'appoggio (common/energia/geometria.py, ALTEZZA).
  static const altezze = {'tetto': (0.3, 0.05, 5.0), 'terra': (0.8, 0.1, 5.0), 'pensilina': (3.0, 2.5, 5.0)};

  @override
  State<MappaImpiantiPagina> createState() => _MappaImpiantiPaginaState();
}

typedef _Mappa = Map<String, dynamic>;

/// Numero in italiano: 1.234,5.
String _formato(num v, [int decimali = 0]) {
  final p = v.toStringAsFixed(decimali).split('.');
  final intero = p[0].replaceAllMapped(RegExp(r'(\d)(?=(\d{3})+$)'), (m) => '${m[1]}.');
  return p.length == 1 ? intero : '$intero,${p[1]}';
}

String _campo(Object? v) => v == null ? '' : '$v'.replaceAll(RegExp(r'\.0$'), '').replaceAll('.', ',');

_Mappa _copia(Object m) => {
      for (final e in (m as Map).entries)
        '${e.key}': switch (e.value) {
          final Map x => _copia(x),
          final List x => [for (final y in x) y is Map ? _copia(y) : (y is List ? [...y] : y)],
          final x => x,
        },
    };

class _MappaImpiantiPaginaState extends State<MappaImpiantiPagina> with VistaMappaModo<MappaImpiantiPagina> {
  late final ControlloVistaMappa _vista = widget.controllo ?? ControlloVistaMappa();
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));

  @override
  ControlloVistaMappa get vistaMappa => _vista;

  _Mappa? _config;
  List<_Mappa> _sedi = const [];
  List<_Mappa> _impianti = const [];
  bool _modificabile = false;
  bool _vistaPronta = false;
  bool _configurata = false;
  List<String> _avvisi = const [];
  String? _errore;

  // filtri
  int? _sede;
  final Set<String> _stati = {};
  bool _soloDaDisegnare = false;

  // impianto scelto e modifica in corso
  int? _scelto;
  _Mappa? _bozza;
  int? _indice;
  bool _inDisegno = false;
  bool _cambiata = false;
  bool _invio = false;
  (double, int)? _misura;
  final List<String> _note = [];

  /// Cambia quando i campi vanno riscritti con i valori arrivati dalla mappa.
  int _giro = 0;

  @override
  void initState() {
    super.initState();
    modoMappa = ModiMappa.tre;
    _vista.suMessaggio = _messaggio;
    TabControllerGuardato.guardia = _guardia;
    _carica();
  }

  /// Cambiando scheda con un disegno non salvato si chiede conferma.
  late final _guardia = (serve: () => _bozza != null && _cambiata, chiedi: _lascia);

  @override
  void dispose() {
    if (TabControllerGuardato.guardia == _guardia) TabControllerGuardato.guardia = null;
    if (_vista.suMessaggio == _messaggio) _vista.suMessaggio = null;
    super.dispose();
  }

  Future<void> _carica() async {
    try {
      final api = _ap.api;
      _config ??= await api.get('$percorsoPatrimonio/mappa/config') as _Mappa;
      if (_sedi.isEmpty) {
        _sedi = ((await api.get('$percorsoPatrimonio/mappa/sedi', query: const {'anche_senza_posizione': '1'}) as _Mappa)['sedi'] as List).cast<_Mappa>();
      }
      final r = await api.get('$percorsoEnergia/impianti/mappa') as _Mappa;
      if (!mounted) return;
      setState(() {
        _impianti = (r['impianti'] as List).cast<_Mappa>();
        _modificabile = r['modificabile'] == true;
        _errore = null;
      });
      if (_configurata) {
        _inviaImpianti();
      } else if (_vistaPronta) {
        _inviaTutto();
      }
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  // ------------------------------------------------------------------ elenco

  _Mappa? _impianto(int? id) => _impianti.where((i) => i['id'] == id).firstOrNull;

  static int? _sedeDi(_Mappa i) => (i['sede'] as Map?)?['id'] as int?;

  List<_Mappa> get _filtrati => [
        for (final i in _impianti)
          if ((_sede == null || _sedeDi(i) == _sede) &&
              (_stati.isEmpty || _stati.contains(i['stato'])) &&
              (!_soloDaDisegnare || i['geometria'] == null))
            i,
      ];

  /// Sedi che hanno impianti, per il filtro.
  List<(int, String)> get _sediImpianti {
    final m = <int, String>{
      for (final i in _impianti)
        if (_sedeDi(i) != null) _sedeDi(i)!: '${i['sede']['codice']} – ${i['sede']['denominazione']}',
    };
    return [for (final e in m.entries) (e.key, e.value)]..sort((a, b) => a.$2.compareTo(b.$2));
  }

  // ------------------------------------------------------------------ messaggi con la mappa

  String get _baseApi {
    final pagina = Uri.base;
    return _ap.api.baseUrl.isNotEmpty
        ? _ap.api.baseUrl
        : (pagina.isScheme('http') || pagina.isScheme('https') ? pagina.origin : '');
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
        'dismesse': false, 'contorni': true, 'catasto': false, 'fabbricati': false,
      },
      'etichette': {'nomi': 0, 'codici': 3},
      'tema': Theme.of(context).brightness == Brightness.dark ? 'scuro' : 'chiaro',
    });
    _vista.invia({'tipo': 'sedi', 'sedi': [for (final s in _sedi) if (numero(s['lat']) != null) s], 'inquadra': false});
    _vista.invia({'tipo': 'modo', 'modo': modoMappa});
    _inviaImpianti();
    if (_bozza != null) _inviaBozza();
  }

  void _inviaImpianti() => _vista.invia({'tipo': 'impianti', 'impianti': _filtrati, 'scelto': _scelto});

  void _inviaBozza() => _vista.invia({'tipo': 'imp_bozza', 'bozza': _bozza, 'indice': _indice});

  void _messaggio(Map<String, Object?> m) {
    if (!mounted) return;
    switch (m['tipo']) {
      case 'pronto':
        _vistaPronta = true;
        if (_config != null && _errore == null) _inviaTutto();
      case 'stato':
        setState(() {
          messaggioVistaMappa(m);
          _avvisi = [for (final a in (m['avvisi'] as List?) ?? const []) '$a'];
        });
      case 'sede':
        final id = numero(m['id'])?.toInt();
        if (_bozza != null || id == null) return;
        if (_impianti.any((i) => _sedeDi(i) == id)) {
          _filtraSede(id, vola: false);
        } else {
          mostraMessaggio(context, 'Nessun impianto di produzione registrato in questa sede.');
        }
      case 'imp_scelto':
        final id = numero(m['id'])?.toInt();
        if (_bozza == null && id != null) setState(() => _scelto = id);
      case 'imp_misura':
        setState(() => _misura = (numero(m['area_m2']) ?? 0, numero(m['vertici'])?.toInt() ?? 0));
      case 'imp_indice':
        setState(() {
          _indice = numero(m['indice'])?.toInt();
          _giro++;
        });
      case 'imp_fine':
        setState(() => _inDisegno = false);
      case 'imp_avviso':
        setState(() => _aggiungiNota('${m['testo'] ?? ''}'));
      case 'imp_bozza':
        if (_bozza == null) return;
        setState(() {
          _bozza!['superfici'] = [for (final s in (m['superfici'] as List?) ?? const []) _copia(s as Map)];
          _bozza!['punto'] = m['punto'] == null ? null : _copia(m['punto'] as Map);
          _indice = numero(m['indice'])?.toInt();
          _cambiata = true;
          _giro++;
        });
    }
  }

  void _aggiungiNota(String testo) {
    _note.remove(testo);
    _note.add(testo);
    if (_note.length > 3) _note.removeAt(0);
  }

  // ------------------------------------------------------------------ scelte

  /// Vero se si può lasciare l'impianto in modifica (niente di cambiato o scelta confermata).
  Future<bool> _lascia() async {
    if (_bozza == null) return true;
    if (_cambiata && !await conferma(context, 'Disegno non salvato', 'Le modifiche al disegno di «${_bozza!['nome']}» vanno perse. Continuo?')) {
      return false;
    }
    if (mounted) _chiudiModifica();
    return mounted;
  }

  void _chiudiModifica() {
    setState(() {
      _bozza = null;
      _indice = null;
      _inDisegno = false;
      _cambiata = false;
      _misura = null;
      _note.clear();
    });
    _inviaBozza();
  }

  Future<void> _scegli(int id) async {
    if (_bozza != null && _bozza!['id'] == id) return;
    if (!await _lascia()) return;
    setState(() => _scelto = id);
    _inviaImpianti();
    _vai(_impianto(id));
  }

  void _vai(_Mappa? i) {
    if (i == null) return;
    final s = i['sede'] as Map?;
    if (i['geometria'] == null && numero(s?['lat']) == null) {
      mostraMessaggio(context, 'La sede non ha coordinate: sposta tu la mappa, poi disegna (Patrimonio → Identifica per il punto).');
      return;
    }
    _vista.invia({'tipo': 'imp_vai', 'id': i['id'], 'lat': s?['lat'], 'lon': s?['lon'], 'zoom': 18.5});
  }

  Future<void> _filtraSede(int? id, {bool vola = true}) async {
    if (!await _lascia()) return;
    setState(() {
      _sede = id;
      if (id != null && _scelto != null && _sedeDi(_impianto(_scelto) ?? const {}) != id) _scelto = null;
    });
    _inviaImpianti();
    if (id != null && vola) {
      final suoi = _filtrati;
      _vai(suoi.where((i) => i['geometria'] != null).firstOrNull ?? suoi.firstOrNull);
    }
  }

  Future<void> _cambiaFiltro(VoidCallback cambia) async {
    if (!await _lascia()) return;
    setState(cambia);
    _inviaImpianti();
  }

  // ------------------------------------------------------------------ modifica

  void _apriModifica({required bool disegna}) {
    final i = _impianto(_scelto);
    if (i == null) return;
    final g = i['geometria'] as Map?;
    setState(() {
      _bozza = {
        'id': i['id'], 'forma': i['forma'], 'stato': i['stato'], 'tipo': i['tipo'], 'nome': i['nome'],
        'tipologia': i['forma'] == 'superfici' ? (i['fv_tipologia'] ?? 'tetto') : null,
        'superfici': [for (final s in (g?['superfici'] as List?) ?? const []) _copia(s as Map)],
        'punto': g != null && g['tipo'] == 'punto' ? _copia(g) : null,
      };
      _indice = (_bozza!['superfici'] as List).isEmpty ? null : 0;
      _cambiata = false;
      _misura = null;
      _note.clear();
      _giro++;
    });
    _inviaBozza();
    if (disegna) _disegna();
  }

  /// Bozza senza impianto: si disegna, poi al salvataggio si crea l'impianto o si associa il disegno a uno esistente.
  Future<void> _nuovoDisegno((String, String, String?) voce) async {
    if (!await _lascia()) return;
    final (nome, tipo, tipologia) = voce;
    final superfici = tipo == 'Fotovoltaico' || tipo == 'Solare termico';
    setState(() {
      _scelto = null;
      _bozza = {
        'id': null, 'nome': nome, 'tipo': tipo, 'forma': superfici ? 'superfici' : 'punto', 'stato': 'studio',
        'tipologia': superfici ? (tipologia ?? 'tetto') : null, 'superfici': <_Mappa>[], 'punto': null,
      };
      _indice = null;
      _cambiata = false;
      _giro++;
    });
    _inviaImpianti();
    _inviaBozza();
    _disegna();
  }

  void _disegna() {
    final b = _bozza!;
    setState(() {
      _inDisegno = true;
      _misura = null;
      _note.clear();
    });
    _vista.invia({
      'tipo': 'imp_disegna',
      'posa': b['posa'], // null: aderente se il tetto cliccato ha le falde, altrimenti piano
      'livello': (b['punto'] as Map?)?['livello'] ?? b['livello'] ?? 'terra',
    });
  }

  void _comando(String c) => _vista.invia({'tipo': 'imp_comando', 'comando': c});

  _Mappa? get _superficie {
    final s = (_bozza?['superfici'] as List?) ?? const [];
    return _indice != null && _indice! >= 0 && _indice! < s.length ? s[_indice!] as _Mappa : null;
  }

  /// Scrive un campo della superficie scelta o del punto e ridisegna.
  void _imposta(Map<String, dynamic> dove, String campo, Object? valore) {
    setState(() {
      dove[campo] = valore;
      _cambiata = true;
    });
    _inviaBozza();
  }

  /// Scelta mostrata: quella della superficie scelta o, prima del disegno, quella con cui si disegnerà.
  String? get _posaScelta {
    final t = _bozza!['tipologia'] as String;
    if (t != 'tetto') return t;
    final s = _superficie;
    if (s == null || _inDisegno) return _bozza!['posa'] as String?;
    return posaDi(s, t) == 'aderente' ? 'aderente' : 'piano';
  }

  /// La tipologia è dell'impianto (cambia per tutte le superfici), la posa sul tetto della sola superficie scelta.
  void _cambiaPosa(String scelta) {
    final t = MappaImpiantiPagina.pose[scelta]!.$2, stessa = _bozza!['tipologia'] == t;
    final superfici = _superfici;
    setState(() {
      _bozza!['tipologia'] = t;
      _bozza!['posa'] = t == 'tetto' ? scelta : null;
      for (final s in stessa ? [if (_superficie != null) _superficie!] : superfici) {
        s.addAll(switch (scelta) {
          'aderente' => {'posa': 'aderente', 'inclinazione': null, 'azimut': null, 'altezza_m': 0.15},
          'terra' => {'posa': 'file', 'inclinazione': fileInclinazione, 'azimut': fileAzimut},
          'pensilina' => {'posa': 'piano', 'inclinazione': 5.0, 'azimut': azimutLatoLungo(s['anello'] as List)},
          _ => {'posa': 'piano', 'inclinazione': 0.0, 'azimut': null},
        });
        if (scelta != 'aderente') s['altezza_m'] = MappaImpiantiPagina.altezze[t]!.$1;
        if (!stessa) s['quota_m'] = t == 'tetto' ? null : 0;
        _cambiata = true;
      }
      _giro++;
    });
    _inviaBozza();
    if (_inDisegno) {
      _disegna();
    } else if (scelta == 'aderente' && _superficie != null) {
      _comando('falda'); // la mappa risponde con inclinazione e azimut, o con un avviso
    }
  }

  /// Moduli inclinati su un tetto piano = file su supporti.
  void _inclina(double? v) {
    final s = _superficie!;
    if (_bozza!['tipologia'] == 'tetto' && posaDi(s, 'tetto') != 'aderente') {
      s['posa'] = (v ?? 0) > 0 ? 'file' : 'piano';
      s['azimut'] = (v ?? 0) > 0 ? s['azimut'] ?? fileAzimut : null;
    }
    _imposta(s, 'inclinazione', v);
  }

  void _cambiaLivello(String l) {
    final p = _bozza!['punto'] as _Mappa?;
    setState(() {
      _bozza!['livello'] = l;
      if (p != null) {
        p['livello'] = l;
        p['quota_m'] = l == 'terra' ? 0 : null;
        _cambiata = true;
      }
      _giro++;
    });
    _inviaBozza();
  }

  /// Perché non si può ancora salvare (null = si può).
  String? get _manca {
    final b = _bozza!;
    if (_inDisegno) return 'Chiudi o annulla il disegno';
    if (b['forma'] == 'punto') {
      final p = b['punto'] as Map?;
      if (p == null) return 'Metti l\'impianto sulla mappa';
      if (p['livello'] == 'copertura' && p['quota_m'] == null) return 'Scrivi la quota della copertura';
      return null;
    }
    final superfici = (b['superfici'] as List).cast<_Mappa>();
    if (superfici.isEmpty) return 'Disegna almeno una superficie';
    final senza = [for (final (k, s) in superfici.indexed) if (b['tipologia'] == 'tetto' && s['quota_m'] == null) k + 1];
    if (senza.isNotEmpty) return 'Scrivi la quota del tetto (superficie ${senza.join(', ')})';
    return null;
  }

  Future<void> _salva() async {
    final b = _bozza!;
    final punto = b['forma'] == 'punto';
    final esito = await _chiediPotenza(b);
    if (esito == null || !mounted) return;
    setState(() => _invio = true);
    try {
      final corpo = {
        'geometria': punto ? {...(b['punto'] as _Mappa), 'tipo': 'punto'} : {'tipo': 'superfici', 'superfici': b['superfici']},
        if (b['tipo'] == 'Fotovoltaico') 'fv_tipologia': b['tipologia'],
        if (esito.potenza != null) 'potenza_kw': esito.potenza,
      };
      final r = (esito.nuovo != null
          ? await _ap.api.post('$percorsoEnergia/impianti/disegna', {...corpo, ...esito.nuovo!, 'tipo': b['tipo']})
          : await _ap.api.put('$percorsoEnergia/impianti/${esito.impiantoId ?? b['id']}/geometria', corpo)) as _Mappa;
      if (!mounted) return;
      final nuovo = r['impianto'] as _Mappa;
      setState(() {
        _impianti = [
          for (final i in _impianti) i['id'] == nuovo['id'] ? nuovo : i,
          if (esito.nuovo != null) nuovo,
        ];
        _scelto = nuovo['id'] as int;
      });
      _chiudiModifica();
      _inviaImpianti();
      setState(() => _note.addAll([for (final a in (r['avvisi'] as List?) ?? const []) '$a']));
      mostraMessaggio(context, 'Disegno salvato');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _invio = false);
    }
  }

  /// Potenza (e impianto, per un disegno nuovo) confermati dall'utente; null = torna al disegno. Per un impianto già in
  /// archivio si chiede solo se la potenza è vuota o la stima è cambiata.
  Future<EsitoConferma?> _chiediPotenza(_Mappa b) async {
    final tipologia = b['tipologia'] as String?, tipo = b['tipo'] as String, fv = tipo == 'Fotovoltaico';
    final stima = fv ? stimaKw(_superfici, tipologia) : null;
    final i = _impianto(b['id'] as int?), archivio = numero(i?['potenza_kw']), prima = numero(i?['stima_kw']);
    if (i != null && archivio != null && (stima == null || (prima != null && (prima - stima).abs() < 0.1))) return const EsitoConferma();
    final punto = b['punto'] as Map?;
    final pianta = _superfici.fold(0.0, (t, s) => t + areaInPianta(s['anello'] as List));
    final moduli = _superfici.fold(0.0, (t, s) => t + areaModuli(s, tipologia));
    final riepilogo = [
      b['nome'],
      if (punto != null)
        _livelli['${punto['livello']}']
      else ...['${_formato(pianta)} m² in pianta', '${_formato(moduli)} m² di ${fv ? 'moduli' : 'collettori'}'],
    ].join(' · ');
    if (i != null) {
      return ConfermaDisegno.mostra(context, ConfermaDisegno(riepilogo: riepilogo, stima: stima, archivio: archivio, termica: tipo == 'Solare termico'));
    }
    final dove = (punto != null ? [punto['lon'], punto['lat']] : (_superfici.first['anello'] as List).first) as List;
    double lontano(_Mappa s) => numero(s['lat']) == null || numero(s['lon']) == null
        ? double.infinity
        : distanzaM(numero(dove[0])!, numero(dove[1])!, numero(s['lon'])!, numero(s['lat'])!);
    final sedi = [..._sedi]..sort((x, y) => lontano(x).compareTo(lontano(y)));
    // la più vicina fra quelle in uso; il server rifiuta comunque un disegno a più di 2 km dalla sede
    final vicina = sedi.where((s) => lontano(s) < 2000 && s['dismessa'] != true).firstOrNull;
    return ConfermaDisegno.mostra(
      context,
      ConfermaDisegno(
        riepilogo: riepilogo,
        stima: stima,
        termica: tipo == 'Solare termico',
        sedi: sedi,
        sedeProposta: vicina?['id'] as int?,
        nomeBase: '${b['nome']}',
        stati: MappaImpiantiPagina.stati.keys.toList(),
        impianti: [
          for (final x in _impianti)
            if (punto != null ? x['forma'] == 'punto' : x['tipo'] == tipo) x,
        ],
      ),
    );
  }

  Future<void> _togliDallaMappa() async {
    final i = _impianto(_scelto)!;
    if (!await conferma(context, 'Cancella il disegno', 'Tolgo «${i['nome']}» dalla mappa? I dati dell\'impianto restano.')) return;
    try {
      await _ap.api.delete('$percorsoEnergia/impianti/${i['id']}/geometria');
      await _carica();
      if (mounted) mostraMessaggio(context, 'Disegno cancellato');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  // ------------------------------------------------------------------ pannello a sinistra

  Widget _filtri() => Padding(
        padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, spacing: 8, children: [
          Align(
            alignment: Alignment.centerLeft,
            child: AzioneModifica(
              consultazione: !_puo,
              child: MenuAnchor(
                menuChildren: [
                  for (final v in MappaImpiantiPagina.nuovi)
                    MenuItemButton(
                      key: ValueKey('nuovo-${v.$1}'),
                      leadingIcon: Icon(_icona(v.$2), size: 18),
                      onPressed: () => _nuovoDisegno(v),
                      child: Text(v.$1),
                    ),
                ],
                builder: (c, menu, _) => FilledButton.tonalIcon(
                  key: const ValueKey('nuovo-disegno'),
                  onPressed: () => menu.isOpen ? menu.close() : menu.open(),
                  icon: const Icon(Icons.add_location_alt_outlined, size: 18),
                  label: const Text('Nuovo disegno'),
                ),
              ),
            ),
          ),
          DropdownMenu<int?>(
            key: ValueKey('impianti-sede-$_sede-${_impianti.length}'),
            initialSelection: _sede,
            expandedInsets: EdgeInsets.zero,
            enableFilter: true,
            requestFocusOnTap: true,
            menuHeight: 320,
            label: const Text('Sede'),
            leadingIcon: const Icon(Icons.search),
            inputDecorationTheme: const InputDecorationTheme(isDense: true, border: OutlineInputBorder()),
            dropdownMenuEntries: [
              const DropdownMenuEntry(value: null, label: 'Tutte le sedi'),
              for (final (id, nome) in _sediImpianti) DropdownMenuEntry(value: id, label: nome),
            ],
            onSelected: _filtraSede,
          ),
          Wrap(spacing: 6, runSpacing: 6, children: [
            for (final e in MappaImpiantiPagina.stati.entries)
              FilterChip(
                key: ValueKey('stato-${e.key}'),
                visualDensity: VisualDensity.compact,
                showCheckmark: false,
                avatar: _pallino(e.key),
                label: Text(e.key),
                selected: _stati.contains(e.key),
                onSelected: (v) => _cambiaFiltro(() => v ? _stati.add(e.key) : _stati.remove(e.key)),
              ),
            FilterChip(
              key: const ValueKey('da-disegnare'),
              visualDensity: VisualDensity.compact,
              label: Text('da disegnare (${_impianti.where((i) => i['geometria'] == null).length})'),
              selected: _soloDaDisegnare,
              onSelected: (v) => _cambiaFiltro(() => _soloDaDisegnare = v),
            ),
            ScaricaTabella.mappe(titolo: 'Impianti sulla mappa', compatto: true, elenco: _filtrati, colonne: {
              'Impianto': 'nome', 'Tipo': 'tipo', 'Sede': (i) => (i['sede'] as Map?)?['codice'], 'Stato': 'stato',
              'Descrizione': (i) => _descrizione(i.cast<String, dynamic>()), 'Disegnato': (i) => i['geometria'] != null,
            }),
          ]),
        ]),
      );

  /// Stato come sulla mappa: chiaro con il bordo blu (là tratteggiato), bordo arancione, pieno, grigio.
  Widget _pallino(String? stato, {bool punto = false}) {
    final colore = (punto ? _coloriPunto[stato] : null) ?? MappaImpiantiPagina.stati[stato] ?? const Color(0xFF90CAF9);
    return Container(
      width: 14,
      height: 14,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: colore,
        borderRadius: BorderRadius.circular(3),
        border: Border.all(
          width: 2,
          color: switch (stato) {
            'lavori' || 'allacciamento' => const Color(0xFFF57C00),
            'studio' || 'progetto' => const Color(0xFF0D47A1),
            'dismesso' => const Color(0xFF424242),
            _ => colore,
          },
        ),
      ),
    );
  }

  /// Colori dei punti (cogenerazione e simili) sulla mappa.
  static const _coloriPunto = {
    'studio': Color(0xFFFFAB91),
    'progetto': Color(0xFFFFAB91),
    'lavori': Color(0xFFE64A19),
    'allacciamento': Color(0xFFE64A19),
    'esercizio': Color(0xFFB71C1C),
  };

  static IconData _icona(Object? tipo) => switch (tipo) {
        'Fotovoltaico' => Icons.solar_power_outlined,
        'Solare termico' => Icons.wb_sunny_outlined,
        'Fuel cell' => Icons.battery_charging_full,
        _ => Icons.factory_outlined,
      };

  String _descrizione(_Mappa i) {
    final g = i['geometria'] as Map?;
    return [
      i['stato'],
      if (i['forma'] == 'superfici' && i['fv_tipologia'] != null) i['fv_tipologia'],
      if (numero(i['potenza_kw']) != null) '${_formato(numero(i['potenza_kw'])!, 1)} kW',
      if (g == null)
        'da disegnare'
      else if (g['area_m2'] != null)
        '${_formato(numero(g['area_m2'])!)} m²'
      else
        _livelli['${g['livello']}'] ?? '',
    ].join(' · ');
  }

  static const _livelli = {'interrato': 'Interrato', 'terra': 'A terra', 'copertura': 'In copertura'};

  Widget _elenco() {
    final tema = Theme.of(context);
    final righe = _filtrati;
    if (righe.isEmpty) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Text(_impianti.isEmpty ? 'Nessun impianto: aggiungili nella scheda Impianti.' : 'Nessun impianto con questi filtri.'),
        ),
      );
    }
    return ListView.builder(
      itemCount: righe.length,
      itemBuilder: (c, k) {
        final i = righe[k];
        return ListTile(
          key: ValueKey('impianto-${i['id']}'),
          dense: true,
          selected: i['id'] == _scelto,
          selectedTileColor: tema.colorScheme.primaryContainer,
          leading: Icon(_icona(i['tipo'])),
          title: Text('${i['nome']}', maxLines: 2, overflow: TextOverflow.ellipsis),
          subtitle: Text(['${(i['sede'] as Map?)?['codice'] ?? 'senza sede'}', _descrizione(i)].join(' · ')),
          trailing: i['geometria'] == null
              ? const Tooltip(message: 'Da disegnare', child: Icon(Icons.location_off_outlined, size: 18))
              : _pallino(i['stato'] as String?, punto: i['forma'] == 'punto'),
          onTap: () => _scegli(i['id'] as int),
        );
      },
    );
  }

  Widget _campoNumero(String chiave, String etichetta, Object? valore, void Function(double?) suCambia,
          {String? aiuto, double? minimo, double? massimo}) =>
      SizedBox(
        width: 172,
        child: TextFormField(
          key: ValueKey('$chiave-${_bozza?['id']}-$_indice-$_giro'),
          initialValue: _campo(valore),
          keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
          autovalidateMode: AutovalidateMode.always,
          decoration: InputDecoration(labelText: etichetta, helperText: aiuto, helperMaxLines: 2, isDense: true, border: const OutlineInputBorder()),
          validator: (t) {
            if ((t ?? '').trim().isEmpty) return null;
            final v = numero(t);
            if (v == null) return 'Non è un numero';
            if ((minimo != null && v < minimo) || (massimo != null && v > massimo)) return 'Da ${_campo(minimo)} a ${_campo(massimo)}';
            return null;
          },
          onChanged: (t) {
            final v = numero(t);
            if (v == null && t.trim().isNotEmpty) return;
            if (v != null && ((minimo != null && v < minimo) || (massimo != null && v > massimo))) return;
            suCambia(v);
          },
        ),
      );

  Widget _pulsante(String chiave, IconData icona, String testo, VoidCallback? fa, {bool pieno = false}) => AzioneModifica(
        consultazione: !_puo,
        child: pieno
            ? FilledButton.icon(key: ValueKey(chiave), onPressed: fa, icon: Icon(icona, size: 18), label: Text(testo))
            : OutlinedButton.icon(key: ValueKey(chiave), onPressed: fa, icon: Icon(icona, size: 18), label: Text(testo)),
      );

  bool get _puo => _modificabile && !soloConsultazione(context);

  List<_Mappa> get _superfici => ((_bozza?['superfici'] as List?) ?? const []).cast<_Mappa>();

  /// Etichette dei campi della superficie scelta, secondo la posa.
  Widget _campiSuperficie(String tipologia) {
    final s = _superficie!, posa = posaDi(s, tipologia), pensilina = tipologia == 'pensilina';
    return Wrap(spacing: 8, runSpacing: 10, children: [
      if (tipologia == 'tetto')
        _campoNumero('quota', 'Quota del tetto (m)', s['quota_m'], (v) => _imposta(s, 'quota_m', v), aiuto: 'Dal suolo', minimo: 0, massimo: 200),
      _campoNumero(
          'altezza',
          pensilina ? 'Altezza pensilina (m)' : (posa == 'aderente' ? 'Distacco (m)' : 'Altezza moduli (m)'),
          s['altezza_m'],
          (v) => _imposta(s, 'altezza_m', v),
          aiuto: switch (posa) {
            'aderente' => 'Dalla falda',
            'file' => 'Bordo basso, ${tipologia == 'terra' ? 'dal suolo' : 'sopra il tetto'}',
            _ => pensilina ? 'Bordo basso, dal suolo' : 'Sopra il tetto',
          },
          minimo: MappaImpiantiPagina.altezze[tipologia]!.$2,
          massimo: MappaImpiantiPagina.altezze[tipologia]!.$3),
      _campoNumero('inclinazione', 'Inclinazione (°)', s['inclinazione'], _inclina,
          aiuto: posa == 'piano' && !pensilina ? 'Oltre 0: file su supporti' : null,
          minimo: 0,
          massimo: pensilina ? 20 : (posa == 'aderente' ? 80 : 60)),
      if (posa != 'piano' || pensilina)
        _campoNumero('azimut', 'Azimut (°)', s['azimut'], (v) => _imposta(s, 'azimut', v),
            aiuto: 'Verso di discesa: 90 est, 180 sud', minimo: 0, massimo: 360),
      if (posa == 'aderente') _pulsante('leggi-falda', Icons.roofing_outlined, 'Leggi dalla falda', () => _comando('falda')),
    ]);
  }

  /// Aree e potenza stimata dal disegno: in archivio va solo quella confermata al salvataggio.
  Widget _potenza(String tipologia, _Mappa i) {
    final g = i['geometria'] as Map?;
    final superfici = _bozza == null ? [for (final s in (g?['superfici'] as List?) ?? const []) s as _Mappa] : _superfici;
    var pianta = 0.0, moduli = 0.0, kw = stimaKw(superfici, tipologia);
    for (final s in superfici) {
      pianta += areaInPianta(s['anello'] as List);
      moduli += areaModuli(s, tipologia);
    }
    final fv = i['tipo'] == 'Fotovoltaico', inCorso = _inDisegno ? _misura?.$1 ?? 0 : 0.0;
    pianta += inCorso;
    kw += inCorso * (tipologia == 'terra' ? densitaFile : densitaModuli);
    final archivio = numero(i['potenza_kw']);
    return Text.rich(
      key: const ValueKey('potenza-indicativa'),
      TextSpan(children: [
        TextSpan(text: 'Area in pianta ${_formato(pianta)} m²'),
        if (inCorso == 0 && (moduli - pianta).abs() >= 0.5) TextSpan(text: ' · moduli ${_formato(moduli)} m²'),
        if (fv) ...[
          const TextSpan(text: ' · potenza stimata '),
          TextSpan(text: '${_formato(kw, 1)} kWp', style: const TextStyle(fontWeight: FontWeight.w600)),
        ],
        if (archivio != null) TextSpan(text: ' (nell\'archivio ${_formato(archivio, 1)} kW)'),
      ]),
    );
  }

  Widget _pannello() {
    final tema = Theme.of(context);
    final nuovo = _bozza != null && _bozza!['id'] == null;
    final i = nuovo ? _bozza : _impianto(_scelto);
    if (i == null) {
      return Padding(
        padding: const EdgeInsets.all(12),
        child: Text('Scegli un impianto nell\'elenco o sulla mappa, oppure parti da «Nuovo disegno».', style: tema.textTheme.bodySmall),
      );
    }
    final b = _bozza;
    final punto = i['forma'] == 'punto';
    final g = i['geometria'] as Map?;
    final fv = i['tipo'] == 'Fotovoltaico';
    final contenuto = SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 10, children: [
        Text('${i['nome']}', style: tema.textTheme.titleSmall),
        Text(
          nuovo ? 'Disegna e salva: potenza e impianto (nuovo o già in archivio) si scelgono dopo.' : [i['tipo'], _descrizione(i)].join(' · '),
          style: tema.textTheme.bodySmall,
        ),
        if (b == null)
          Wrap(spacing: 8, runSpacing: 8, children: [
            _pulsante('disegna', Icons.draw_outlined, g == null || !punto ? 'Disegna' : 'Riposiziona', () => _apriModifica(disegna: true),
                pieno: g == null),
            _pulsante('sposta', Icons.open_with, 'Sposta', g == null ? null : () => _apriModifica(disegna: false)),
            _pulsante('cancella', Icons.delete_outline, 'Cancella', g == null ? null : _togliDallaMappa),
          ])
        else ...[
          if (!punto)
            Wrap(spacing: 6, runSpacing: 6, children: [
              for (final e in MappaImpiantiPagina.pose.entries)
                if (fv || e.value.$2 == 'tetto')
                  ChoiceChip(
                    key: ValueKey('posa-${e.key}'),
                    visualDensity: VisualDensity.compact,
                    label: Text(e.value.$1),
                    selected: _posaScelta == e.key,
                    // un disegno già cominciato non cambia piano di lavoro
                    onSelected: _inDisegno && (_misura?.$2 ?? 0) > 0 ? null : (v) => _cambiaPosa(e.key),
                  ),
            ]),
          if (!punto && _posaScelta == null)
            Text('Senza scelta: aderente se il tetto cliccato ha le falde (vista Modello), altrimenti tetto piano.', style: tema.textTheme.bodySmall),
          if (punto)
            SegmentedButton<String>(
              key: const ValueKey('livello'),
              showSelectedIcon: false,
              segments: [for (final e in _livelli.entries) ButtonSegment(value: e.key, label: Text(e.value))],
              selected: {'${(b['punto'] as Map?)?['livello'] ?? b['livello'] ?? 'terra'}'},
              onSelectionChanged: (s) {
                _cambiaLivello(s.first);
                if (_inDisegno) _disegna();
              },
            ),
          if (_inDisegno)
            Text(
              punto
                  ? 'Clicca sulla mappa dove sta l\'impianto.'
                  : 'Clic per ogni vertice; doppio clic, Invio o clic sul primo vertice per chiudere; Backspace toglie l\'ultimo, '
                      'Esc annulla. In 2D si disegna sulla foto, in 3D sul piano del tetto cliccato.',
              style: tema.textTheme.bodySmall,
            )
          else if (!punto && _superfici.isNotEmpty)
            Text(
              'Trascina i vertici (i pallini a metà lato ne aggiungono), Canc toglie quello scelto; clic su un\'altra superficie per sceglierla.',
              style: tema.textTheme.bodySmall,
            )
          else if (punto && b['punto'] != null)
            Text('Trascina il cerchio per spostare l\'impianto.', style: tema.textTheme.bodySmall),
          Wrap(spacing: 8, runSpacing: 8, children: [
            if (_inDisegno) ...[
              if (!punto) ...[
                _pulsante('chiudi-superficie', Icons.check, 'Chiudi', (_misura?.$2 ?? 0) < 3 ? null : () => _comando('chiudi'), pieno: true),
                _pulsante('indietro', Icons.undo, 'Togli vertice', (_misura?.$2 ?? 0) < 1 ? null : () => _comando('indietro')),
              ],
              _pulsante('annulla-disegno', Icons.close, 'Annulla disegno', () => _comando('annulla')),
            ] else ...[
              _pulsante('aggiungi', Icons.draw_outlined, punto ? 'Riposiziona' : 'Altra superficie', _disegna),
              _pulsante('cancella-superficie', Icons.delete_outline, punto ? 'Togli' : 'Cancella superficie',
                  (punto ? b['punto'] == null : _superficie == null) ? null : () {
                    // il vertice eventualmente scelto non conta: si cancella la superficie
                    _inviaBozza();
                    _comando('cancella');
                  }),
            ],
          ]),
          if (!punto && _superficie != null && !_inDisegno) ...[
            Text('Superficie ${_indice! + 1} di ${_superfici.length}: ${_formato(areaInPianta(_superficie!['anello'] as List))} m²', style: tema.textTheme.labelLarge),
            _campiSuperficie(b['tipologia'] as String),
          ],
          if (punto && b['punto'] != null && b['punto']['livello'] != 'terra')
            _campoNumero('quota-punto', 'Quota (m)', b['punto']['quota_m'], (v) => _imposta(b['punto'] as _Mappa, 'quota_m', v),
                aiuto: b['punto']['livello'] == 'copertura' ? 'Della copertura, dal suolo' : 'Facoltativa, negativa sotto il suolo',
                minimo: b['punto']['livello'] == 'copertura' ? 0 : -50, massimo: b['punto']['livello'] == 'copertura' ? 200 : 0),
        ],
        if (!punto && (b != null || g != null)) _potenza('${b?['tipologia'] ?? i['fv_tipologia'] ?? 'tetto'}', i),
      ]),
    );
    if (b == null && _note.isEmpty) return contenuto;
    // avvisi e salvataggio sempre in vista, sotto alla parte che scorre
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Expanded(child: contenuto),
      const Divider(height: 1),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 6, 12, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 4, children: [
          for (final n in _note) Text(n, style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.error)),
          if (b != null) ...[
            if (_manca != null) Text(_manca!, key: const ValueKey('manca'), style: tema.textTheme.bodySmall),
            Wrap(spacing: 8, runSpacing: 8, children: [
              _pulsante('salva', Icons.save_outlined, _invio ? 'Salvo…' : 'Salva', _manca != null || !_cambiata || _invio ? null : _salva, pieno: true),
              TextButton(key: const ValueKey('annulla'), onPressed: _invio ? null : _lascia, child: const Text('Annulla modifiche')),
            ]),
          ],
        ]),
      ),
    ]);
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
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Expanded(
        child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SizedBox(
            width: MappaImpiantiPagina.larghezzaPannello,
            child: PointerInterceptor(
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                // durante il disegno i filtri lasciano il posto ai campi della superficie
                if (_bozza == null) _filtri(),
                Expanded(flex: _bozza == null ? 3 : 1, child: _elenco()),
                const Divider(height: 1),
                Expanded(flex: _bozza == null ? 2 : 4, child: _pannello()),
              ]),
            ),
          ),
          const VerticalDivider(width: 1),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
                // avvisi su una riga: se la mappa cambiasse altezza si sposterebbe sotto il puntatore mentre si disegna
                child: Row(spacing: 12, children: [
                  SceltaModoMappa(modo: modoMappa, onCambia: scegliModoMappa),
                  OutlinedButton.icon(
                    onPressed: _scelto == null ? null : () => _vai(_impianto(_scelto)),
                    icon: const Icon(Icons.center_focus_strong),
                    label: const Text('Vai all\'impianto'),
                  ),
                  Expanded(
                    child: Tooltip(
                      message: _avvisi.join('\n'),
                      child: Text(_avvisi.join(' '), maxLines: 1, overflow: TextOverflow.ellipsis, style: tema.textTheme.bodySmall),
                    ),
                  ),
                ]),
              ),
              Expanded(child: VistaMappa(controllo: _vista)),
            ]),
          ),
        ]),
      ),
      const CreditiPagina.mappa(['eugenio', 'ortofoto-agea', 'catasto-ade', 'dbtr-er', 'confini-istat', 'maplibre', 'pmtiles', 'noto-sans']),
    ]);
  }
}
