import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../api/api_client.dart' show ApiException;
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import '../trasparenza/browser.dart' show apriFinestra;
import 'api_patrimonio.dart';
import 'identifica_page.dart';
import 'vista_mappa.dart';

/// Patrimonio → Identifica in tre schede (22/12/2026, api: routers/patrimonio_catasto.py):
///
/// - **Mappa**: la mappa di Identifica (identifica_page.dart) con le sedi (segnaposti) e le particelle del catasto
///   dell'ente colorate per stato (associate, proposte, da associare); clic su una particella del catasto → scheda con
///   le sue unità: associa alla sede, nuova sede, planimetria o mappa in una finestra separata.
/// - **Tabelle**: a sinistra le sedi, a destra le unità della sede scelta, quelle proposte per lei e quelle da
///   associare nello stesso comune.
/// - **Controlli**: incongruenze fra sedi e catasto, con «Apri sulla mappa».
///
/// Filtri comuni alle tre schede: tipo (immobili, da reddito, terreni), possesso, regione, provincia, ambito, comune.
class IdentificaSchede extends StatefulWidget {
  const IdentificaSchede({super.key, this.controllo});

  /// Per le prove: collegamento con la mappa.
  final ControlloVistaMappa? controllo;

  static const tipi = {'immobili': 'Immobili', 'da_reddito': 'Da reddito', 'terreni': 'Terreni'};
  static const statiCatasto = {
    'associata': ('Associate', Color(0xFF00897B)),
    'proposta': ('Con proposta', Color(0xFFF9A825)),
    'da_associare': ('Da associare', Color(0xFF8E24AA)),
    'mista': ('Miste', Color(0xFF6D4C41)),
  };

  @override
  State<IdentificaSchede> createState() => _IdentificaSchedeState();
}

class Filtri {
  final Set<String> tipi = {};
  final Set<String> possessi = {};
  String? regione, provincia, comune;
  int? ambito;

  bool get vuoti => tipi.isEmpty && possessi.isEmpty && regione == null && provincia == null && comune == null && ambito == null;

  bool area(Map<String, dynamic> x) =>
      (regione == null || x['regione'] == regione) &&
      (provincia == null || x['provincia'] == provincia) &&
      (ambito == null || x['ambito'] == ambito) &&
      (comune == null || x['comune'] == comune);

  bool sede(Map<String, dynamic> s) {
    if (!area(s)) return false;
    if (possessi.isNotEmpty && !possessi.contains(s['possesso'])) return false;
    if (tipi.isEmpty) return true;
    final reddito = s['da_reddito'] == true;
    return (tipi.contains('terreni') && s['tipo'] == 'terreno') ||
        (tipi.contains('da_reddito') && reddito) ||
        (tipi.contains('immobili') && s['tipo'] == 'edificio' && !reddito);
  }

  bool unita(Map<String, dynamic> u, Map<String, dynamic>? sede) {
    if (!area(u)) return false;
    final associata = u['associata'] == true && sede != null && sede['sede_ambito'] != true;
    if (possessi.isNotEmpty && !(associata && possessi.contains(sede['possesso']))) return false;
    if (tipi.isEmpty) return true;
    if (associata) return this.sede({...sede, 'regione': regione, 'provincia': provincia, 'ambito': ambito, 'comune': comune});
    return (tipi.contains('terreni') && u['tipo'] == 'T') ||
        ((tipi.contains('immobili') || tipi.contains('da_reddito')) && u['tipo'] != 'T');
  }
}

class _IdentificaSchedeState extends State<IdentificaSchede> with SingleTickerProviderStateMixin {
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  // creato in initState: un `late` pigro letto per la prima volta in dispose (pagina chiusa prima dei dati) creava il
  // controllo con un elemento già disattivato (telefono_test, 22/12/2026)
  late final TabController _schede;
  late final ControlloVistaMappa _vista = widget.controllo ?? ControlloVistaMappa();
  final GlobalKey<IdentificaPatrimonioState> _mappa = GlobalKey();
  final Filtri _f = Filtri();
  final Map<String, bool> _livelli = {'associata': true, 'proposta': true, 'da_associare': true, 'mista': true};

  Map<String, dynamic>? _dati;
  List<Map<String, dynamic>> _forme = const [];
  Map<String, dynamic>? _controlli;
  String? _errore;
  int? _sedeScelta;
  bool _carica = false;

  // calcolati a ogni caricamento o cambio di filtro
  Map<int, Map<String, dynamic>> _sedi = {};
  Map<int, Map<String, dynamic>> _unita = {};
  Set<int>? _sediVisibili;
  List<Map<String, dynamic>> _formeVisibili = const [];

  @override
  void initState() {
    super.initState();
    _schede = TabController(length: 3, vsync: this)..addListener(_cambioScheda);
    WidgetsBinding.instance.addPostFrameCallback((_) => _ricarica());
  }

  @override
  void dispose() {
    _schede.dispose();
    super.dispose();
  }

  void _cambioScheda() {
    if (_schede.index == 2 && _controlli == null && !_schede.indexIsChanging) _caricaControlli();
    setState(() {});
  }

  Future<void> _ricarica() async {
    setState(() => _carica = true);
    try {
      final d = await _ap.identificaDati();
      List<Map<String, dynamic>> forme = const [];
      try {
        forme = await _ap.identificaForme();
      } catch (_) {}
      if (!mounted) return;
      setState(() {
        _dati = d;
        _forme = forme;
        _errore = null;
        _controlli = null;
        _applica();
      });
      if (_schede.index == 2) _caricaControlli();
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _carica = false);
    }
  }

  Future<void> _caricaControlli() async {
    try {
      final c = await _ap.identificaControlli();
      if (mounted) setState(() => _controlli = c);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _applica() {
    final d = _dati;
    if (d == null) return;
    _sedi = {for (final s in (d['sedi'] as List).cast<Map<String, dynamic>>()) s['id'] as int: s};
    _unita = {for (final u in (d['unita'] as List).cast<Map<String, dynamic>>()) u['id'] as int: u};
    _sediVisibili = _f.vuoti ? null : {for (final s in _sedi.values) if (_f.sede(s)) s['id'] as int};
    _formeVisibili = [
      for (final f in _forme)
        if (_livelli[(f['properties'] as Map)['stato']] != false &&
            ((f['properties'] as Map)['unita'] as List).any((id) {
              final u = _unita[id];
              return u != null && _f.unita(u, _sedi[u['sede_id']]);
            }))
          f
    ];
  }

  void _filtra(void Function() cambia) => setState(() {
        cambia();
        _applica();
      });

  // ------------------------------------------------------------------ filtri

  List<String> _valori(String campo, {bool Function(Map<String, dynamic>)? dove}) {
    final v = <String>{
      for (final x in [..._sedi.values, ..._unita.values])
        if (x[campo] != null && (dove == null || dove(x))) '${x[campo]}'
    }.toList()
      ..sort();
    return v;
  }

  Widget _tendina<T>(String etichetta, T? valore, List<T> voci, String Function(T) testo, ValueChanged<T?> cambia,
          {double larghezza = 170}) =>
      SizedBox(
        width: larghezza,
        child: DropdownButtonFormField<T?>(
          key: ValueKey('filtro-$etichetta'),
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, isDense: true, border: const OutlineInputBorder()),
          initialValue: valore,
          items: [
            DropdownMenuItem<T?>(value: null, child: const Text('Tutti')),
            for (final v in voci) DropdownMenuItem<T?>(value: v, child: Text(testo(v), overflow: TextOverflow.ellipsis)),
          ],
          onChanged: cambia,
        ),
      );

  Widget _barraFiltri() {
    final possessi = [for (final p in (_dati?['possessi'] as List?) ?? const []) '$p'];
    final ambiti = [for (final a in (_dati?['ambiti'] as List?) ?? const []) a as Map<String, dynamic>];
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
      child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        for (final t in IdentificaSchede.tipi.entries)
          FilterChip(
            key: ValueKey('tipo-${t.key}'),
            label: Text(t.value),
            selected: _f.tipi.contains(t.key),
            onSelected: (v) => _filtra(() => v ? _f.tipi.add(t.key) : _f.tipi.remove(t.key)),
          ),
        PopupMenuButton<String>(
          key: const ValueKey('filtro-possesso'),
          tooltip: 'Titolo di possesso',
          itemBuilder: (_) => [
            for (final p in possessi)
              CheckedPopupMenuItem(value: p, checked: _f.possessi.contains(p), child: Text(_etichettaPossesso(p))),
          ],
          onSelected: (p) => _filtra(() => _f.possessi.contains(p) ? _f.possessi.remove(p) : _f.possessi.add(p)),
          child: Chip(
            avatar: const Icon(Icons.key_outlined, size: 18),
            label: Text(_f.possessi.isEmpty ? 'Possesso: tutti' : 'Possesso: ${_f.possessi.map(_etichettaPossesso).join(', ')}'),
          ),
        ),
        _tendina<String>('Regione', _f.regione, _valori('regione'), (v) => v, (v) => _filtra(() => _f.regione = v)),
        _tendina<String>('Provincia', _f.provincia, _valori('provincia', dove: (x) => _f.regione == null || x['regione'] == _f.regione),
            (v) => v, (v) => _filtra(() => _f.provincia = v), larghezza: 120),
        _tendina<int>('Ambito', _f.ambito, [for (final a in ambiti) a['numero'] as int],
            (n) => '$n ${ambiti.firstWhere((a) => a['numero'] == n)['nome']}', (v) => _filtra(() => _f.ambito = v)),
        _tendina<String>(
            'Comune',
            _f.comune,
            _valori('comune', dove: (x) => (_f.provincia == null || x['provincia'] == _f.provincia) && (_f.ambito == null || x['ambito'] == _f.ambito)),
            (v) => v,
            (v) => _filtra(() => _f.comune = v),
            larghezza: 200),
        if (!_f.vuoti)
          TextButton.icon(
            key: const ValueKey('azzera-filtri'),
            onPressed: () => _filtra(() {
              _f.tipi.clear();
              _f.possessi.clear();
              _f.regione = _f.provincia = _f.comune = null;
              _f.ambito = null;
            }),
            icon: const Icon(Icons.filter_alt_off_outlined),
            label: const Text('Togli i filtri'),
          ),
        IconButton(tooltip: 'Ricarica', onPressed: _carica ? null : _ricarica, icon: const Icon(Icons.refresh)),
        // tutte le unità catastali con i filtri, associate e no
        if (_dati != null)
          ScaricaTabella.mappe(
            titolo: 'Unità catastali',
            elenco: [for (final u in _unita.values) if (_f.unita(u, _sedi[u['sede_id']])) u],
            colonne: _colonneUnita(),
          ),
      ]),
    );
  }

  static String _etichettaPossesso(String p) => const {
        'proprieta': 'Proprietà',
        'indisponibile': 'Patrimonio indisponibile',
        'locazione': 'Locazione',
        'comodato': 'Comodato',
        'concessione': 'Concessione',
      }[p] ??
      p;

  // ------------------------------------------------------------------ testi

  String _identificativo(Map<String, dynamic> u) => [
        u['tipo'] == 'T' ? 'Terreno' : 'Fabbricato',
        if (u['comune'] != null) '${u['comune']}',
        if ((u['sezione'] ?? '') != '') 'sez. ${u['sezione']}',
        'fg ${u['foglio']}',
        'part ${u['particella']}',
        if ((u['subalterno'] ?? '') != '') 'sub ${u['subalterno']}',
      ].join(' ');

  Map<String, Object> _colonneUnita() => {
        'Tipo': (u) => u['tipo'] == 'T' ? 'Terreno' : 'Fabbricato',
        'Comune': 'comune', 'Codice catastale': 'belfiore', 'Sezione': 'sezione', 'Foglio': 'foglio', 'Particella': 'particella',
        'Subalterno': 'subalterno', 'Categoria': 'categoria', 'Classe': 'classe', 'Qualità': 'qualita', 'Consistenza': 'consistenza',
        'Superficie (m²)': (u) => numero(u['superficie']) ?? numero(u['superficie_terreno']), 'Rendita (€)': (u) => numero(u['rendita']),
        'Indirizzo': 'indirizzo', 'Piano': 'piano', 'Associata': (u) => u['associata'] == true,
        'Sede': (u) => u['sede_id'] == null ? null : _sedeTesto(u['sede_id'] as int?),
        'Sede proposta': (u) => u['associata'] == true || u['sede_proposta_id'] == null ? null : _sedeTesto(u['sede_proposta_id'] as int?),
        'Motivo della proposta': 'proposta_motivo',
      };

  String _dettagli(Map<String, dynamic> u) => [
        if (u['categoria'] != null) '${u['categoria']}${u['classe'] != null ? ' cl. ${u['classe']}' : ''}',
        if (u['qualita'] != null) '${u['qualita']}',
        if (u['consistenza'] != null) '${u['consistenza']}',
        if (u['superficie'] != null) '${_numero(u['superficie'])} m²',
        if (u['superficie_terreno'] != null) '${_numero(u['superficie_terreno'])} m²',
        if (u['rendita'] != null) 'rendita € ${_numero(u['rendita'], decimali: 2)}',
        if (u['indirizzo'] != null) '${u['indirizzo']}',
        if (u['piano'] != null) 'piano ${u['piano']}',
      ].join(' · ');

  static String _numero(Object? v, {int decimali = 0}) {
    final n = v is num ? v : num.tryParse('$v');
    return n == null ? '$v' : n.toStringAsFixed(decimali).replaceAll('.', ',');
  }

  String _sedeTesto(int? id) {
    final s = id == null ? null : _sedi[id];
    return s == null ? 'nessuna sede' : '${s['codice']} – ${s['denominazione']}';
  }

  // ------------------------------------------------------------------ azioni

  Future<void> _azione(Future<Object?> Function() fare, String fatto) async {
    try {
      await fare();
      if (!mounted) return;
      mostraMessaggio(context, fatto);
      await _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _associa(List<int> ids, int sedeId) => _azione(() async {
        final r = await _ap.associa(ids, sedeId);
        return r;
      }, '${ids.length == 1 ? 'Unità associata' : '${ids.length} unità associate'} a ${_sedeTesto(sedeId)}');

  Future<void> _dissocia(List<int> ids) => _azione(() => _ap.dissocia(ids), 'Unità di nuovo da associare (sede di ambito)');

  Future<void> _nuovaSede(List<int> ids) async {
    Map<String, dynamic> p;
    try {
      p = await _ap.propostaNuovaSede(ids);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    }
    if (!mounted) return;
    final campi = await showDialog<Map<String, dynamic>>(context: context, builder: (_) => _NuovaSede(proposta: p));
    if (campi == null) return;
    await _azione(() => _ap.nuovaSede(campi), 'Sede ${campi['codice']} creata e unità associate');
  }

  Future<void> _documento(Map<String, dynamic> u) async {
    final tipo = u['tipo'] == 'T' ? 'mappa' : 'planimetria';
    final nome = '${tipo}_${u['belfiore'] ?? ''}_${u['foglio']}_${u['particella']}${(u['subalterno'] ?? '') != '' ? '_${u['subalterno']}' : ''}.pdf';
    try {
      final byte = await _ap.documentoCatasto(u['id'] as int, tipo);
      apriFinestra(byte, nome, finestra: 'aura_$tipo');
      return;
    } on ApiException catch (e) {
      if (e.status != 404) {
        if (mounted) mostraErrore(context, e);
        return;
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    }
    if (!mounted) return;
    final chiedi = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(tipo == 'mappa' ? 'Mappa non in archivio' : 'Planimetria non in archivio'),
        content: Text('La chiedo al portale dell\'Agenzia? Serve la sessione di Visure aperta con la «Consultazione '
            'personale» per conto dell\'ente. ${tipo == 'mappa' ? 'La mappa arriva in circa un minuto.' : 'La planimetria arriva in pochi secondi.'}'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Annulla')),
          FilledButton(key: const ValueKey('chiedi-documento'), onPressed: () => Navigator.pop(ctx, true), child: const Text('Chiedi')),
        ],
      ),
    );
    if (chiedi != true || !mounted) return;
    try {
      final l = await _ap.chiediDocumentoCatasto(u['id'] as int, tipo);
      if (!mounted) return;
      final byte = await showDialog<Uint8List>(
          context: context, barrierDismissible: false, builder: (_) => _AttesaDocumento(ap: _ap, lavoro: l, catastoId: u['id'] as int, tipo: tipo));
      if (byte != null) apriFinestra(byte, nome, finestra: 'aura_$tipo');
      unawaited(_ricarica());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _sullaMappa(double? lat, double? lon, {int? sede}) {
    _schede.animateTo(0);
    if (sede != null) _mappa.currentState?.scegli(sede);
    if (lat != null && lon != null) {
      Future.delayed(const Duration(milliseconds: 300), () => _vista.invia({'tipo': 'id_vola', 'lat': lat, 'lon': lon, 'zoom': 18}));
    }
  }

  Future<void> _schedaParticella(String rif, List<int> ids) async {
    final unita = [for (final id in ids) if (_unita[id] != null) _unita[id]!];
    if (unita.isEmpty) return;
    await showDialog<void>(
      context: context,
      builder: (ctx) => _SchedaParticella(
        rif: rif,
        unita: unita,
        sedi: _sedi,
        sedeScelta: _sedeScelta,
        identificativo: _identificativo,
        dettagli: _dettagli,
        sedeTesto: _sedeTesto,
        associa: (ids, sede) {
          Navigator.pop(ctx);
          _associa(ids, sede);
        },
        dissocia: (ids) {
          Navigator.pop(ctx);
          _dissocia(ids);
        },
        nuovaSede: (ids) {
          Navigator.pop(ctx);
          _nuovaSede(ids);
        },
        documento: _documento,
      ),
    );
  }

  // ------------------------------------------------------------------ ricerca delle forme

  Future<void> _cercaComune(String belfiore, String comune) async {
    try {
      await _ap.avviaRicercaCatasto(belfiore);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    }
    if (!mounted) return;
    mostraMessaggio(context, 'Ricerca delle particelle di $comune avviata: qualche minuto');
    for (var i = 0; i < 120 && mounted; i++) {
      await Future<void>.delayed(const Duration(seconds: 5));
      try {
        final r = await _ap.ricercheCatasto();
        if (!((r['in_corso'] as List?) ?? const []).contains(belfiore)) break;
      } catch (_) {
        break;
      }
    }
    if (mounted) await _ricarica();
  }

  // ------------------------------------------------------------------ schede

  Widget _schedaMappa() {
    final tema = Theme.of(context);
    final senzaForma = _unita.values.where((u) => u['forma'] != true && _f.unita(u, _sedi[u['sede_id']])).length;
    final comune = _f.comune;
    final belComune = comune == null
        ? null
        : _unita.values.firstWhere((u) => u['comune'] == comune && u['belfiore'] != null, orElse: () => const {})['belfiore'] as String?;
    final ricerca = belComune == null ? null : (_dati?['ricerche'] as Map?)?[belComune] as Map?;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 4, 12, 0),
        child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('Particelle del catasto:', style: tema.textTheme.bodySmall),
          for (final s in IdentificaSchede.statiCatasto.entries)
            FilterChip(
              key: ValueKey('livello-${s.key}'),
              avatar: CircleAvatar(backgroundColor: s.value.$2, radius: 6),
              label: Text(s.value.$1),
              selected: _livelli[s.key] != false,
              onSelected: (v) => _filtra(() => _livelli[s.key] = v),
            ),
          Text('${_formeVisibili.length} sulla mappa · $senzaForma unità senza forma',
              style: tema.textTheme.bodySmall),
          if (belComune != null)
            AzioneModifica(
              child: OutlinedButton.icon(
                key: const ValueKey('cerca-comune'),
                onPressed: () => _cercaComune(belComune, comune!),
                icon: const Icon(Icons.travel_explore),
                label: Text('Cerca adesso le particelle di $comune'),
              ),
            ),
          if (ricerca != null)
            Text('ultima ricerca: ${ricerca['stato']}, ${ricerca['trovate']} trovate, ${ricerca['mancanti']} mancanti'
                '${ricerca['errore'] != null ? ' (${ricerca['errore']})' : ''}', style: tema.textTheme.bodySmall),
          if (belComune == null && senzaForma > 0)
            Text('(scegli un comune nei filtri per cercarne subito le particelle; di notte le cerca AURA)',
                style: tema.textTheme.bodySmall),
        ]),
      ),
      Expanded(
        child: IdentificaPatrimonio(
          key: _mappa,
          controllo: _vista,
          sediVisibili: _sediVisibili,
          catasto: _formeVisibili,
          suCatasto: _schedaParticella,
          suSede: (id) => setState(() => _sedeScelta = id),
        ),
      ),
    ]);
  }

  Widget _schedaTabelle() => _Tabelle(
        sedi: [for (final s in _sedi.values) if (s['sede_ambito'] != true && _f.sede(s)) s],
        unita: [for (final u in _unita.values) if (_f.unita(u, _sedi[u['sede_id']])) u],
        tutteLeSedi: _sedi,
        sedeScelta: _sedeScelta,
        scegli: (id) => setState(() => _sedeScelta = id),
        identificativo: _identificativo,
        dettagli: _dettagli,
        associa: _associa,
        dissocia: _dissocia,
        nuovaSede: _nuovaSede,
        documento: _documento,
        sullaMappa: _sullaMappa,
      );

  Widget _schedaControlli() {
    final c = _controlli;
    if (c == null) {
      // nell'IndexedStack la scheda c'è anche quando non si vede: niente rotellina che gira per niente
      return _schede.index == 2 ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')) : const SizedBox.shrink();
    }
    final voci = [
      for (final x in (c['controlli'] as List).cast<Map<String, dynamic>>())
        if (_f.area(x) && (_f.possessi.isEmpty || _f.possessi.contains(x['possesso'])) && _tipoOk(x)) x
    ];
    return _Controlli(
      voci: voci,
      conteggi: Map<String, dynamic>.from(c['conteggi'] as Map),
      unita: _unita,
      sedi: _sedi,
      sullaMappa: _sullaMappa,
      associa: _associa,
      nuovaSede: _nuovaSede,
      documento: _documento,
    );
  }

  bool _tipoOk(Map<String, dynamic> x) {
    if (_f.tipi.isEmpty) return true;
    if (x['tipo_sede'] != null) {
      final reddito = x['da_reddito'] == true;
      return (_f.tipi.contains('terreni') && x['tipo_sede'] == 'terreno') ||
          (_f.tipi.contains('da_reddito') && reddito) ||
          (_f.tipi.contains('immobili') && x['tipo_sede'] == 'edificio' && !reddito);
    }
    return (_f.tipi.contains('terreni') && x['tipo_catasto'] == 'T') ||
        ((_f.tipi.contains('immobili') || _f.tipi.contains('da_reddito')) && x['tipo_catasto'] != 'T');
  }

  @override
  Widget build(BuildContext context) {
    if (_errore != null && _dati == null) {
      return Center(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(_errore!),
          TextButton.icon(onPressed: _ricarica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
        ]),
      );
    }
    if (_dati == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final tema = Theme.of(context);
    final daAssociare = _unita.values.where((u) => u['associata'] != true).length;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _barraFiltri(),
      if (_dati!['installata'] != true)
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12),
          child: Text('Manca la migrazione 0133 sul server: si vedono le sedi, ma non il catasto dell\'ente.',
              style: TextStyle(color: tema.colorScheme.error)),
        )
      else if (!_unita.values.any((u) => u['origine'] == 'agenzia'))
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12),
          child: Text('Il catasto non ha ancora le unità dell\'Agenzia: in Visure → Scarica leggi l\'elenco degli immobili '
              'dell\'ente con «Popola il Catasto».', style: tema.textTheme.bodySmall),
        ),
      if (_carica) const LinearProgressIndicator(),
      SegnaSchede(etichette: const ['Mappa', 'Tabelle', 'Controlli'], controller: _schede, child: TabBar(controller: _schede, tabs: [
        const Tab(key: ValueKey('scheda-mappa'), icon: Icon(Icons.map_outlined), text: 'Mappa'),
        Tab(key: const ValueKey('scheda-tabelle'), icon: const Icon(Icons.table_rows_outlined), text: 'Tabelle ($daAssociare da associare)'),
        Tab(
            key: const ValueKey('scheda-controlli'),
            icon: const Icon(Icons.rule),
            text: _controlli == null ? 'Controlli' : 'Controlli (${(_controlli!['controlli'] as List).length})'),
      ])),
      Expanded(
        child: IndexedStack(index: _schede.index, children: [
          _schedaMappa(),
          _schedaTabelle(),
          _schedaControlli(),
        ]),
      ),
    ]);
  }
}

// ---------------------------------------------------------------------------- tabelle

class _Tabelle extends StatefulWidget {
  const _Tabelle({
    required this.sedi,
    required this.unita,
    required this.tutteLeSedi,
    required this.sedeScelta,
    required this.scegli,
    required this.identificativo,
    required this.dettagli,
    required this.associa,
    required this.dissocia,
    required this.nuovaSede,
    required this.documento,
    required this.sullaMappa,
  });

  final List<Map<String, dynamic>> sedi;
  final List<Map<String, dynamic>> unita;
  final Map<int, Map<String, dynamic>> tutteLeSedi;
  final int? sedeScelta;
  final ValueChanged<int> scegli;
  final String Function(Map<String, dynamic>) identificativo;
  final String Function(Map<String, dynamic>) dettagli;
  final Future<void> Function(List<int>, int) associa;
  final Future<void> Function(List<int>) dissocia;
  final Future<void> Function(List<int>) nuovaSede;
  final Future<void> Function(Map<String, dynamic>) documento;
  final void Function(double?, double?, {int? sede}) sullaMappa;

  @override
  State<_Tabelle> createState() => _TabelleState();
}

class _TabelleState extends State<_Tabelle> {
  final _cerca = TextEditingController();
  final Set<int> _scelte = {};

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  @override
  void didUpdateWidget(covariant _Tabelle vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.sedeScelta != widget.sedeScelta) _scelte.clear();
  }

  Widget _riga(Map<String, dynamic> u, {bool associata = false}) {
    final tema = Theme.of(context);
    final proposta = u['sede_proposta_id'] != null ? widget.tutteLeSedi[u['sede_proposta_id']] : null;
    return ListTile(
      key: ValueKey('unita-${u['id']}'),
      dense: true,
      leading: Checkbox(
        value: _scelte.contains(u['id']),
        onChanged: (v) => setState(() => v == true ? _scelte.add(u['id'] as int) : _scelte.remove(u['id'])),
      ),
      title: Text(widget.identificativo(u)),
      subtitle: Text([
        widget.dettagli(u),
        if (!associata && proposta != null) 'proposta: ${proposta['codice']} (${u['proposta_motivo'] ?? ''})',
        if (!associata && u['sede_id'] != null && widget.tutteLeSedi[u['sede_id']] != null) 'ora su ${widget.tutteLeSedi[u['sede_id']]!['codice']}',
      ].where((x) => x.isNotEmpty).join('\n'), style: tema.textTheme.bodySmall),
      trailing: Wrap(spacing: 0, children: [
        IconButton(
          tooltip: u['tipo'] == 'T' ? 'Mappa (PDF)' : 'Planimetria (PDF)',
          onPressed: () => widget.documento(u),
          icon: const Icon(Icons.picture_as_pdf_outlined),
        ),
        IconButton(
          tooltip: u['forma'] == true ? 'Sulla mappa' : 'Forma non ancora trovata',
          onPressed: u['lat'] == null ? null : () => widget.sullaMappa((u['lat'] as num).toDouble(), (u['lon'] as num).toDouble()),
          icon: const Icon(Icons.place_outlined),
        ),
        if (!associata)
          AzioneModifica(
            child: IconButton(
              key: ValueKey('nuova-sede-${u['id']}'),
              tooltip: 'Crea una sede da questa particella',
              onPressed: () => widget.nuovaSede([u['id'] as int]),
              icon: const Icon(Icons.add_business_outlined),
            ),
          ),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final q = _cerca.text.trim().toLowerCase();
    final sedi = [
      for (final s in widget.sedi)
        if (q.isEmpty || '${s['codice']} ${s['denominazione']} ${s['comune'] ?? ''}'.toLowerCase().contains(q)) s
    ]..sort((a, b) => '${a['codice']}'.compareTo('${b['codice']}'));
    final contaAssociate = <int, int>{};
    for (final u in widget.unita) {
      if (u['associata'] == true && u['sede_id'] != null) contaAssociate[u['sede_id'] as int] = (contaAssociate[u['sede_id']] ?? 0) + 1;
    }
    final scelta = widget.sedeScelta == null ? null : widget.tutteLeSedi[widget.sedeScelta];
    final sinistra = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.all(8),
        child: TextField(
          key: const ValueKey('cerca-sede'),
          controller: _cerca,
          decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Cerca una sede', isDense: true),
          onChanged: (_) => setState(() {}),
        ),
      ),
      Align(
        alignment: Alignment.centerRight,
        child: ScaricaTabella.mappe(titolo: 'Sedi e unità catastali', compatto: true, elenco: sedi, colonne: {
          'Codice': 'codice', 'Denominazione': 'denominazione', 'Comune': 'comune', 'Indirizzo': 'indirizzo', 'Possesso': 'possesso',
          'Da reddito': (s) => s['da_reddito'] == true, 'Unità associate': (s) => contaAssociate[s['id']] ?? 0,
        }),
      ),
      Expanded(
        child: ListView(children: [
          for (final s in sedi)
            ListTile(
              key: ValueKey('sede-${s['id']}'),
              dense: true,
              selected: s['id'] == widget.sedeScelta,
              title: Text('${s['codice']} – ${s['denominazione']}'),
              subtitle: Text([
                s['comune'],
                '${contaAssociate[s['id']] ?? 0} unità',
                if (s['possesso'] != null) s['possesso'],
                if (s['da_reddito'] == true) 'da reddito',
              ].whereType<Object>().join(' · ')),
              trailing: (contaAssociate[s['id']] ?? 0) == 0 ? Icon(Icons.warning_amber, color: tema.colorScheme.error, size: 18) : null,
              onTap: () => widget.scegli(s['id'] as int),
            ),
        ]),
      ),
    ]);
    Widget destra;
    if (scelta == null) {
      destra = const Center(child: Text('Scegli una sede a sinistra: qui le sue unità catastali e quelle da associare dello stesso comune.'));
    } else {
      final sid = scelta['id'] as int;
      final sue = [for (final u in widget.unita) if (u['sede_id'] == sid && u['associata'] == true) u];
      final proposte = [for (final u in widget.unita) if (u['associata'] != true && u['sede_proposta_id'] == sid) u];
      final stessoComune = [
        for (final u in widget.unita)
          if (u['associata'] != true && u['sede_proposta_id'] != sid && scelta['comune'] != null && u['comune'] == scelta['comune']) u
      ];
      final scelteLibere = _scelte.where((id) => !sue.any((u) => u['id'] == id)).toList();
      final scelteSue = _scelte.where((id) => sue.any((u) => u['id'] == id)).toList();
      destra = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
          child: Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Text('${scelta['codice']} – ${scelta['denominazione']}', style: tema.textTheme.titleMedium),
            Text([scelta['indirizzo'], scelta['comune']].whereType<Object>().join(', '), style: tema.textTheme.bodySmall),
            IconButton(
              tooltip: 'Sulla mappa',
              onPressed: () => widget.sullaMappa((scelta['lat'] as num?)?.toDouble(), (scelta['lon'] as num?)?.toDouble(), sede: sid),
              icon: const Icon(Icons.map_outlined),
            ),
            AzioneModifica(
              child: FilledButton.icon(
                key: const ValueKey('associa-scelte'),
                onPressed: scelteLibere.isEmpty ? null : () => widget.associa(scelteLibere, sid),
                icon: const Icon(Icons.link),
                label: Text('Associa alla sede (${scelteLibere.length})'),
              ),
            ),
            AzioneModifica(
              child: OutlinedButton.icon(
                key: const ValueKey('dissocia-scelte'),
                onPressed: scelteSue.isEmpty ? null : () => widget.dissocia(scelteSue),
                icon: const Icon(Icons.link_off),
                label: Text('Togli dalla sede (${scelteSue.length})'),
              ),
            ),
          ]),
        ),
        Expanded(
          child: ListView(children: [
            _titolo('Associate alla sede (${sue.length})'),
            for (final u in sue) _riga(u, associata: true),
            _titolo('Proposte per questa sede (${proposte.length})'),
            for (final u in proposte) _riga(u),
            _titolo('Da associare nello stesso comune (${stessoComune.length})'),
            for (final u in stessoComune) _riga(u),
          ]),
        ),
      ]);
    }
    return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SizedBox(width: 380, child: sinistra),
      const VerticalDivider(width: 1),
      Expanded(child: destra),
    ]);
  }

  Widget _titolo(String testo) => Padding(
        padding: const EdgeInsets.fromLTRB(12, 12, 12, 2),
        child: Text(testo, style: Theme.of(context).textTheme.titleSmall),
      );
}

// ---------------------------------------------------------------------------- controlli

class _Controlli extends StatefulWidget {
  const _Controlli({
    required this.voci,
    required this.conteggi,
    required this.unita,
    required this.sedi,
    required this.sullaMappa,
    required this.associa,
    required this.nuovaSede,
    required this.documento,
  });

  final List<Map<String, dynamic>> voci;
  final Map<String, dynamic> conteggi;
  final Map<int, Map<String, dynamic>> unita;
  final Map<int, Map<String, dynamic>> sedi;
  final void Function(double?, double?, {int? sede}) sullaMappa;
  final Future<void> Function(List<int>, int) associa;
  final Future<void> Function(List<int>) nuovaSede;
  final Future<void> Function(Map<String, dynamic>) documento;

  static const nomi = {
    'sede_senza_catasto': 'Sedi senza unità catastali',
    'area_senza_catasto': 'Aree associate che non sono nel catasto',
    'non_piu_intestata': 'Unità non più nell\'elenco dell\'Agenzia',
    'non_in_agenzia': 'Unità di AURA che l\'Agenzia non ha',
    'unita_lontana': 'Unità lontane dalla sede',
    'sede_senza_punto': 'Sedi senza punto',
    'da_associare': 'Unità da associare',
    'proposta': 'Proposte da confermare',
    'fuori_ente': 'Unità fuori dall\'area dell\'ente',
  };

  @override
  State<_Controlli> createState() => _ControlliState();
}

class _ControlliState extends State<_Controlli> {
  final Set<String> _spenti = {};

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final colori = {'alta': tema.colorScheme.error, 'media': Colors.orange.shade800, 'bassa': tema.colorScheme.primary};
    final voci = [for (final x in widget.voci) if (!_spenti.contains(x['tipo'])) x];
    final presenti = <String, int>{};
    for (final x in widget.voci) {
      presenti['${x['tipo']}'] = (presenti['${x['tipo']}'] ?? 0) + 1;
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.all(8),
        child: Wrap(spacing: 6, runSpacing: 6, children: [
          for (final t in _Controlli.nomi.entries)
            if ((presenti[t.key] ?? 0) > 0)
              FilterChip(
                key: ValueKey('controllo-${t.key}'),
                label: Text('${t.value} (${presenti[t.key]})'),
                selected: !_spenti.contains(t.key),
                onSelected: (v) => setState(() => v ? _spenti.remove(t.key) : _spenti.add(t.key)),
              ),
          ScaricaTabella.mappe(titolo: 'Controlli del catasto', compatto: true, elenco: voci, colonne: {
            'Tipo': (x) => _Controlli.nomi[x['tipo']] ?? x['tipo'], 'Gravità': 'gravita', 'Comune': 'comune', 'Che cosa': 'testo',
            'Sede': (x) => widget.sedi[x['sede_id']]?['codice'], 'Latitudine': 'lat', 'Longitudine': 'lon',
          }),
        ]),
      ),
      Expanded(
        child: voci.isEmpty
            ? const Center(child: Text('Nessuna incongruenza con questi filtri.'))
            : ListView.builder(
                itemCount: voci.length,
                itemBuilder: (_, i) {
                  final x = voci[i];
                  final ids = [for (final id in (x['catasto_ids'] as List?) ?? const []) id as int];
                  final u = ids.isEmpty ? null : widget.unita[ids.first];
                  final proposta = u?['sede_proposta_id'] as int?;
                  return ListTile(
                    key: ValueKey('voce-$i'),
                    dense: true,
                    leading: Icon(Icons.circle, size: 12, color: colori[x['gravita']]),
                    title: Text('${x['testo']}'),
                    subtitle: Text([_Controlli.nomi[x['tipo']] ?? x['tipo'], x['comune']].whereType<Object>().join(' · ')),
                    trailing: Wrap(children: [
                      if (x['lat'] != null)
                        IconButton(
                          key: ValueKey('apri-mappa-$i'),
                          tooltip: 'Apri sulla mappa',
                          onPressed: () => widget.sullaMappa((x['lat'] as num).toDouble(), (x['lon'] as num).toDouble(),
                              sede: x['sede_id'] as int?),
                          icon: const Icon(Icons.map_outlined),
                        ),
                      if (x['tipo'] == 'proposta' && proposta != null)
                        AzioneModifica(
                          child: IconButton(
                            key: ValueKey('conferma-$i'),
                            tooltip: 'Conferma la proposta: associa a ${widget.sedi[proposta]?['codice'] ?? ''}',
                            onPressed: () => widget.associa(ids, proposta),
                            icon: const Icon(Icons.check_circle_outline),
                          ),
                        ),
                      if (u != null && u['associata'] != true)
                        AzioneModifica(
                          child: IconButton(
                            tooltip: 'Crea una sede da questa particella',
                            onPressed: () => widget.nuovaSede(ids),
                            icon: const Icon(Icons.add_business_outlined),
                          ),
                        ),
                      if (u != null)
                        IconButton(
                          tooltip: u['tipo'] == 'T' ? 'Mappa (PDF)' : 'Planimetria (PDF)',
                          onPressed: () => widget.documento(u),
                          icon: const Icon(Icons.picture_as_pdf_outlined),
                        ),
                    ]),
                  );
                },
              ),
      ),
    ]);
  }
}

// ---------------------------------------------------------------------------- scheda di una particella

class _SchedaParticella extends StatefulWidget {
  const _SchedaParticella({
    required this.rif,
    required this.unita,
    required this.sedi,
    required this.sedeScelta,
    required this.identificativo,
    required this.dettagli,
    required this.sedeTesto,
    required this.associa,
    required this.dissocia,
    required this.nuovaSede,
    required this.documento,
  });

  final String rif;
  final List<Map<String, dynamic>> unita;
  final Map<int, Map<String, dynamic>> sedi;
  final int? sedeScelta;
  final String Function(Map<String, dynamic>) identificativo;
  final String Function(Map<String, dynamic>) dettagli;
  final String Function(int?) sedeTesto;
  final void Function(List<int>, int) associa;
  final void Function(List<int>) dissocia;
  final void Function(List<int>) nuovaSede;
  final Future<void> Function(Map<String, dynamic>) documento;

  @override
  State<_SchedaParticella> createState() => _SchedaParticellaState();
}

class _SchedaParticellaState extends State<_SchedaParticella> {
  late final Set<int> _scelte = {for (final u in widget.unita) u['id'] as int};
  int? _sede;

  @override
  void initState() {
    super.initState();
    final proposta = widget.unita.map((u) => u['sede_proposta_id']).whereType<int>().firstOrNull;
    _sede = widget.sedeScelta != null && widget.sedi[widget.sedeScelta]?['sede_ambito'] != true ? widget.sedeScelta : proposta;
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final scelte = _scelte.toList();
    final sedi = [for (final s in widget.sedi.values) if (s['sede_ambito'] != true) s]
      ..sort((a, b) => '${a['codice']}'.compareTo('${b['codice']}'));
    final associate = widget.unita.where((u) => u['associata'] == true && _scelte.contains(u['id'])).map((u) => u['id'] as int).toList();
    return AlertDialog(
      title: Text('Particella ${widget.rif}'),
      content: SizedBox(
        width: 640,
        child: ListView(shrinkWrap: true, children: [
          for (final u in widget.unita)
            CheckboxListTile(
              key: ValueKey('scheda-unita-${u['id']}'),
              dense: true,
              controlAffinity: ListTileControlAffinity.leading,
              value: _scelte.contains(u['id']),
              onChanged: (v) => setState(() => v == true ? _scelte.add(u['id'] as int) : _scelte.remove(u['id'])),
              title: Text(widget.identificativo(u)),
              subtitle: Text([
                widget.dettagli(u),
                u['associata'] == true ? 'associata a ${widget.sedeTesto(u['sede_id'] as int?)}' : 'da associare',
                if (u['associata'] != true && u['sede_proposta_id'] != null)
                  'proposta: ${widget.sedeTesto(u['sede_proposta_id'] as int)} (${u['proposta_motivo'] ?? ''})',
              ].where((x) => x.isNotEmpty).join('\n'), style: tema.textTheme.bodySmall),
              secondary: IconButton(
                tooltip: u['tipo'] == 'T' ? 'Mappa (PDF)' : 'Planimetria (PDF)',
                onPressed: () => widget.documento(u),
                icon: const Icon(Icons.picture_as_pdf_outlined),
              ),
            ),
          const SizedBox(height: 8),
          DropdownButtonFormField<int>(
            key: const ValueKey('scheda-sede'),
            isExpanded: true,
            initialValue: _sede,
            decoration: const InputDecoration(labelText: 'Sede a cui associare', border: OutlineInputBorder(), isDense: true),
            items: [for (final s in sedi) DropdownMenuItem(value: s['id'] as int, child: Text('${s['codice']} – ${s['denominazione']}', overflow: TextOverflow.ellipsis))],
            onChanged: (v) => setState(() => _sede = v),
          ),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
        if (associate.isNotEmpty)
          AzioneModifica(child: TextButton(onPressed: () => widget.dissocia(associate), child: const Text('Togli dalla sede'))),
        AzioneModifica(
          child: OutlinedButton.icon(
            key: const ValueKey('scheda-nuova-sede'),
            onPressed: scelte.isEmpty ? null : () => widget.nuovaSede(scelte),
            icon: const Icon(Icons.add_business_outlined),
            label: const Text('Nuova sede'),
          ),
        ),
        AzioneModifica(
          child: FilledButton.icon(
            key: const ValueKey('scheda-associa'),
            onPressed: scelte.isEmpty || _sede == null ? null : () => widget.associa(scelte, _sede!),
            icon: const Icon(Icons.link),
            label: const Text('Associa'),
          ),
        ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------- nuova sede

class _NuovaSede extends StatefulWidget {
  const _NuovaSede({required this.proposta});

  final Map<String, dynamic> proposta;

  @override
  State<_NuovaSede> createState() => _NuovaSedeState();
}

class _NuovaSedeState extends State<_NuovaSede> {
  late final _codice = TextEditingController(text: '${widget.proposta['codice'] ?? ''}');
  late final _nome = TextEditingController(text: '${widget.proposta['denominazione'] ?? ''}');
  late final _indirizzo = TextEditingController(text: '${widget.proposta['indirizzo'] ?? ''}');
  late String _tipo = '${widget.proposta['tipo'] ?? 'edificio'}';
  late String? _possesso = widget.proposta['possesso'] as String?;
  String? _categoria;

  @override
  void dispose() {
    _codice.dispose();
    _nome.dispose();
    _indirizzo.dispose();
    super.dispose();
  }

  bool get _valida => RegExp(r'^[1-9][0-9]?[A-Z0-9]{3}$').hasMatch(_codice.text.trim().toUpperCase()) && _nome.text.trim().isNotEmpty;

  @override
  Widget build(BuildContext context) {
    final p = widget.proposta;
    return AlertDialog(
      title: const Text('Nuova sede da questa particella'),
      content: SizedBox(
        width: 520,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('Comune: ${p['comune'] ?? '?'} · ambito ${p['ambito'] ?? '?'}'
              '${p['lat'] != null ? ' · punto al centro della particella' : ' · senza punto (forma non ancora trovata)'}'),
          const SizedBox(height: 12),
          TextField(
            key: const ValueKey('nuova-codice'),
            controller: _codice,
            textCapitalization: TextCapitalization.characters,
            decoration: const InputDecoration(labelText: 'Codice (1ABC, 12ABC)', border: OutlineInputBorder()),
            onChanged: (_) => setState(() {}),
          ),
          const SizedBox(height: 8),
          TextField(
            key: const ValueKey('nuova-nome'),
            controller: _nome,
            decoration: const InputDecoration(labelText: 'Denominazione', border: OutlineInputBorder()),
            onChanged: (_) => setState(() {}),
          ),
          const SizedBox(height: 8),
          TextField(
            controller: _indirizzo,
            decoration: const InputDecoration(labelText: 'Indirizzo', border: OutlineInputBorder()),
          ),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 8, children: [
            SizedBox(
              width: 200,
              child: DropdownButtonFormField<String>(
                isExpanded: true,
                initialValue: _tipo,
                decoration: const InputDecoration(labelText: 'Tipo', border: OutlineInputBorder(), isDense: true),
                items: const [
                  DropdownMenuItem(value: 'edificio', child: Text('Edificio')),
                  DropdownMenuItem(value: 'terreno', child: Text('Terreno')),
                ],
                onChanged: (v) => setState(() => _tipo = v ?? 'edificio'),
              ),
            ),
            SizedBox(
              width: 280,
              child: DropdownButtonFormField<String?>(
                isExpanded: true,
                initialValue: _possesso,
                decoration: const InputDecoration(labelText: 'Possesso', border: OutlineInputBorder(), isDense: true),
                items: const [
                  DropdownMenuItem(value: 'proprieta', child: Text('Proprietà')),
                  DropdownMenuItem(value: 'indisponibile', child: Text('Patrimonio indisponibile')),
                  DropdownMenuItem(value: 'locazione', child: Text('Locazione')),
                  DropdownMenuItem(value: 'comodato', child: Text('Comodato')),
                  DropdownMenuItem(value: 'concessione', child: Text('Concessione')),
                ],
                onChanged: (v) => setState(() => _possesso = v),
              ),
            ),
            SizedBox(
              width: 200,
              child: DropdownButtonFormField<String?>(
                isExpanded: true,
                initialValue: _categoria,
                decoration: const InputDecoration(labelText: 'Categoria', border: OutlineInputBorder(), isDense: true),
                items: const [
                  DropdownMenuItem(value: null, child: Text('—')),
                  DropdownMenuItem(value: 'ospedale', child: Text('Ospedale')),
                  DropdownMenuItem(value: 'distretto', child: Text('Distretto')),
                  DropdownMenuItem(value: 'supporto', child: Text('Supporto')),
                  DropdownMenuItem(value: 'territorio', child: Text('Territorio')),
                  DropdownMenuItem(value: 'terreno', child: Text('Terreno')),
                ],
                onChanged: (v) => setState(() => _categoria = v),
              ),
            ),
          ]),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(
          key: const ValueKey('nuova-crea'),
          onPressed: !_valida
              ? null
              : () => Navigator.pop(context, {
                    'catasto_ids': p['catasto_ids'],
                    'codice': _codice.text.trim().toUpperCase(),
                    'denominazione': _nome.text.trim(),
                    'indirizzo': _indirizzo.text.trim(),
                    'tipo': _tipo,
                    'possesso': _possesso,
                    'categoria': _categoria ?? (_tipo == 'terreno' ? 'terreno' : null),
                    'comune_id': p['comune_id'],
                    'lat': p['lat'],
                    'lon': p['lon'],
                  }),
          child: const Text('Crea la sede'),
        ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------- attesa di un documento dal portale

class _AttesaDocumento extends StatefulWidget {
  const _AttesaDocumento({required this.ap, required this.lavoro, required this.catastoId, required this.tipo});

  final ApiPatrimonio ap;
  final Map<String, dynamic> lavoro;
  final int catastoId;
  final String tipo;

  @override
  State<_AttesaDocumento> createState() => _AttesaDocumentoState();
}

class _AttesaDocumentoState extends State<_AttesaDocumento> {
  String _testo = 'Richiesta al portale in corso…';
  bool _finito = false;

  @override
  void initState() {
    super.initState();
    _segui();
  }

  Future<void> _segui() async {
    for (var i = 0; i < 90 && mounted; i++) {
      await Future<void>.delayed(const Duration(seconds: 2));
      Map<String, dynamic> l;
      try {
        l = await widget.ap.lavoroVisure(widget.lavoro['id']);
      } catch (e) {
        if (mounted) setState(() => _testo = 'Errore: $e');
        break;
      }
      if (!mounted) return;
      setState(() => _testo = '${l['messaggio'] ?? l['stato']}');
      if (l['concluso'] == true) {
        if (l['ok'] != 1 && (l['ok'] ?? 0) == 0) {
          setState(() {
            _finito = true;
            _testo = 'Il portale non ha dato il documento: ${l['messaggio'] ?? l['stato']}';
          });
          return;
        }
        try {
          final byte = await widget.ap.documentoCatasto(widget.catastoId, widget.tipo);
          if (mounted) Navigator.pop(context, byte);
        } catch (e) {
          if (mounted) {
            setState(() {
              _finito = true;
              _testo = 'Documento arrivato ma non leggibile: $e';
            });
          }
        }
        return;
      }
    }
    if (mounted) setState(() => _finito = true);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.tipo == 'mappa' ? 'Mappa dal portale' : 'Planimetria dal portale'),
        content: Row(children: [
          if (!_finito) const SizedBox.square(dimension: 20, child: CircularProgressIndicator(strokeWidth: 2)),
          const SizedBox(width: 12),
          Expanded(child: Text(_testo)),
        ]),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: Text(_finito ? 'Chiudi' : 'Continua in background'))],
      );
}
