import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart';

import '../../stato/percorso.dart';
import '../bim/codici_cerca.dart' show apriSedeNelBim;
import '../comune/excel.dart';
import '../comune/filtro_excel.dart';
import '../comuni.dart';
import '../crediti.dart';
import '../manutenzione/comune_manutenzione.dart';
import '../manutenzione/stato_sedi.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_patrimonio.dart';
import 'mappa_page.dart' show MappaPatrimonioLivelli;
import 'modo_mappa.dart';
import 'vista_mappa.dart';

/// Manutenzione ed Energia (11/12/2026): elenco degli edifici a sinistra (codice, comune,
/// indirizzo, denominazione; ricerca su questi campi, filtri per ambito, comune e categoria, ordinamento) e a destra
/// la mappa del Patrimonio (web/mappa3d, la stessa di Patrimonio → Mappa) che vola sull'edificio
/// scelto: vista 3D ruotabile e zoomabile, ortofoto, confini, contorni delle sedi, e le viste 2D,
/// Modello (tetti e finestre, 18/12/2026).
///
/// (28/12/2026) All'apertura si vedono ospedali e distretto (Territorio spento), dalla superficie interna più grande. I
/// comandi delle tabelle (copia, filtro nelle intestazioni, tasto destro) sono quelli di excel.dart; la scheda della sede
/// si apre con «Vai a scheda», in Manutenzione il fascicolo con «Vai al fascicolo».
///
/// Dati: `GET /patrimonio/mappa/sedi?anche_senza_posizione=1` (si apre anche con le sole voci
/// Manutenzione o Energia); un clic su un edificio della mappa lo sceglie nell'elenco. Gli edifici
/// senza coordinate restano nell'elenco, segnati, ma non hanno un posto sulla mappa.
class EdificiMappaPage extends StatefulWidget {
  const EdificiMappaPage({super.key, required this.titolo, this.controllo, this.pannello});

  /// Nome della voce (Manutenzione, Energia).
  final String titolo;

  /// Per le prove: collegamento con la mappa (messaggi mandati e ricevuti).
  final ControlloVistaMappa? controllo;

  /// Scheda dell'edificio scelto, sotto la mappa (Energia, 23/12/2026); si chiude con la X. null: solo la mappa.
  final Widget Function(int sedeId)? pannello;

  /// Larghezza dell'elenco a sinistra.
  static const larghezzaElenco = 720.0;

  /// Altezza di una riga dell'elenco (per portare in vista la riga scelta dalla mappa).
  static const altezzaRiga = 40.0;

  /// Livelli della mappa all'apertura: ortofoto, confini, nomi dei comuni, edifici e contorni.
  static const livelli = {
    'mappa': false,
    'ortofoto': true,
    'confini': true,
    'comuni': true,
    'edificio': true,
    'terreno': false,
    'altro': false,
    'dismesse': false,
    'contorni': true,
    'catasto': false,
    'fabbricati': false,
    'solo_bim': false,
  };

  @override
  State<EdificiMappaPage> createState() => _EdificiMappaPageState();
}

/// Colonne dell'elenco: chiave, titolo, larghezza fissa (null = si allarga, con il peso).
typedef _Colonna = (String, String, double?, int);
const _colonne = <_Colonna>[
  ('codice', 'Codice', 72, 0),
  ('comune', 'Comune', 130, 0),
  ('indirizzo', 'Indirizzo', null, 3),
  ('denominazione', 'Denominazione', null, 4),
  ('superficie_interna_mq', 'Sup. interna m²', 150, 0),
];

const _superficie = 'superficie_interna_mq';
TipoFiltro _tipo(String campo) => campo == _superficie ? TipoFiltro.numero : TipoFiltro.testo;

/// Categorie dell'elenco (25/12/2026), come sulla mappa: Territorio comprende anche supporto e senza categoria.
const _categorie = {1: 'Ospedali', 2: 'Distretto', 3: 'Territorio'};

class _EdificiMappaPageState extends State<EdificiMappaPage> with VistaMappaModo<EdificiMappaPage> {
  late final ControlloVistaMappa _vista = widget.controllo ?? ControlloVistaMappa();
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  final _ricerca = TextEditingController();
  final _scorrimento = ScrollController();

  @override
  ControlloVistaMappa get vistaMappa => _vista;

  Map<String, dynamic>? _config;
  List<Map<String, dynamic>> _sedi = const [];
  String _ambito = '';
  String _comune = '';
  final _livelli = {1, 2}; // categorie accese: in partenza ospedali e distretto (richiesta dell'utente, 28/12/2026)
  bool _dismessi = false;
  bool _soloBim = false;
  String _costruzione = ''; // '' tutte, 'no' in uso, 'si' in costruzione
  String _ordine = _superficie;
  bool _crescente = false;
  int? _scelta;
  bool _pannelloChiuso = false;
  bool _vistaPronta = false;
  List<String> _avvisi = const [];
  String? _errore;

  /// Manutenzione (23/12/2026): stato delle scadenze dei registri per sede; null: non disponibile, niente colonna.
  StatoSedi? _stato;
  String _filtroStato = '';

  // celle scelte, per copiare: riga dell'elenco a video e colonna
  (int, int)? _attiva, _estremo;
  bool _premuta = false;
  final _filtri = FiltriExcel();
  final _fuoco = FocusNode(debugLabel: 'elenco degli edifici');
  late final _foglio = _FoglioEdifici(this);
  bool get _conStato => widget.titolo == 'Manutenzione';

  @override
  void initState() {
    super.initState();
    modoMappa = ModiMappa.tre;
    _vista.suMessaggio = _messaggio;
    _ricerca.addListener(() => setState(_senzaCelle));
    _filtri.addListener(() => setState(_senzaCelle));
    _carica();
  }

  @override
  void dispose() {
    if (_vista.suMessaggio == _messaggio) _vista.suMessaggio = null;
    _ricerca.dispose();
    _scorrimento.dispose();
    _filtri.dispose();
    _fuoco.dispose();
    super.dispose();
  }

  Future<void> _carica() async {
    try {
      final api = _ap.api;
      _config ??= await api.get('$percorsoPatrimonio/mappa/config') as Map<String, dynamic>;
      final r = await api.get('$percorsoPatrimonio/mappa/sedi', query: const {'anche_senza_posizione': '1'})
          as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _sedi = [
          for (final s in (r['sedi'] as List).cast<Map<String, dynamic>>())
            if ('${s['tipo']}' == 'edificio') s,
        ];
        _errore = null;
      });
      if (_vistaPronta) _inviaTutto();
      if (_conStato) await _caricaStato();
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  /// Lo stato arriva dopo l'elenco e non lo blocca: se manca (permesso, migrazione) la pagina resta com'era.
  Future<void> _caricaStato() async {
    final s = await StatoSedi.leggi(_ap.api);
    if (!mounted || s == null) return;
    setState(() => _stato = s);
    if (_vistaPronta) _inviaSedi();
  }

  Future<void> _apriStato(Map<String, dynamic> s) async {
    await mostraStatoSede(context, s['id'] as int, '${_testo(s, 'codice')} – ${_testo(s, 'denominazione')}');
    if (mounted) await _caricaStato(); // una data corretta nella finestra cambia il colore
  }

  static double? _numero(Object? v) => v is num ? v.toDouble() : double.tryParse('${v ?? ''}'.replaceAll(',', '.'));

  static bool _conPosizione(Map<String, dynamic> s) => _numero(s['lat']) != null && _numero(s['lon']) != null;

  static bool _dismesso(Map<String, dynamic> s) => s['dismessa'] == true || s['dismesso'] == true;

  static bool _inCostruzione(Map<String, dynamic> s) => s['in_costruzione'] == true;

  static String _testo(Map<String, dynamic> s, String campo) {
    final v = s[campo];
    if (campo == _superficie) return _numero(v) == null ? '' : NumberFormat('#,##0.##', 'it_IT').format(_numero(v));
    return '${v ?? ''}'.trim();
  }

  void _senzaCelle() => _attiva = _estremo = null;

  /// Senza accenti e maiuscole, per la ricerca.
  static String _piano(String t) {
    const da = 'àáâäèéêëìíîïòóôöùúûüç';
    const a = 'aaaaeeeeiiiioooouuuuc';
    final b = StringBuffer();
    for (final c in t.toLowerCase().split('')) {
      final i = da.indexOf(c);
      b.write(i < 0 ? c : a[i]);
    }
    return b.toString();
  }

  List<String> get _ambiti {
    final a = {for (final s in _sedi) if (_testo(s, 'ambito').isNotEmpty) _testo(s, 'ambito')}.toList()..sort();
    return a;
  }

  /// I comuni dell'ambito scelto.
  List<String> get _comuni => {
        for (final s in _sedi)
          if ((_ambito.isEmpty || _testo(s, 'ambito') == _ambito) && _testo(s, 'comune').isNotEmpty) _testo(s, 'comune'),
      }.toList()
        ..sort((x, y) => _piano(x).compareTo(_piano(y)));

  List<Map<String, dynamic>> get _filtrati => _elencati();

  /// [senza]: la colonna di cui si sta aprendo il filtro.
  List<Map<String, dynamic>> _elencati({String? senza}) {
    final parole = _piano(_ricerca.text).split(RegExp(r'\s+')).where((p) => p.isNotEmpty).toList();
    final elenco = [
      for (final s in _sedi)
        if ((_dismessi || !_dismesso(s)) &&
            (_costruzione.isEmpty || _inCostruzione(s) == (_costruzione == 'si')) &&
            (_ambito.isEmpty || _testo(s, 'ambito') == _ambito) &&
            (_comune.isEmpty || _testo(s, 'comune') == _comune) &&
            _livelli.contains(MappaPatrimonioLivelli.categoria(s)) &&
            (!_soloBim || modelliBimDi(s) > 0) &&
            (_filtroStato.isEmpty || _stato == null || (!_dismesso(s) && _stato!.di(s['id'] as int).colore == _filtroStato)) &&
            _filtri.passa((c) => _testo(s, c), tranne: senza) &&
            parole.every((p) => _piano([for (final c in _colonne) _testo(s, c.$1)].join(' ')).contains(p)))
          s,
    ];
    elenco.sort((x, y) {
      final a = _testo(x, _ordine), b = _testo(y, _ordine);
      // chi non ha il dato resta in fondo in tutti e due i versi
      if (a.isEmpty != b.isEmpty) return a.isEmpty ? 1 : -1;
      final c = confrontaCelle(_tipo(_ordine), a, b);
      return c == 0 ? _testo(x, 'codice').compareTo(_testo(y, 'codice')) : (_crescente ? c : -c);
    });
    return elenco;
  }

  // ------------------------------------------------------------------ messaggi con la mappa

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
          messaggioVistaMappa(m);
          _avvisi = [for (final a in (m['avvisi'] as List?) ?? const []) '$a'];
        });
      case 'sede':
        final id = (m['id'] as num?)?.toInt();
        if (id != null) _scegli(id, dallaMappa: true);
    }
  }

  void _inviaTutto() {
    _vista.invia({
      'tipo': 'configura',
      'config': _config,
      'tessere': '$_baseApi$percorsoPatrimonio/mappa/tessere',
      'prova': '$_baseApi$percorsoPatrimonio/mappa/prova-tessere',
      'contorni': '$_baseApi$percorsoPatrimonio/mappa/contorni',
      'livelli': _livelliMappa,
      'etichette': {'nomi': 0, 'codici': 3},
      'tema': Theme.of(context).brightness == Brightness.dark ? 'scuro' : 'chiaro',
    });
    _inviaSedi();
    if (modoMappa != ModiMappa.due) _vista.invia({'tipo': 'modo', 'modo': modoMappa});
    if (_scelta != null) _vista.invia({'tipo': 'vai', 'id': _scelta});
  }

  void _inviaSedi() => _vista.invia({
        'tipo': 'sedi',
        'sedi': [
          for (final s in _sedi)
            if (_conPosizione(s))
              // alone del colore dello stato sotto il segnaposto e, in parole, nel riquadro al passaggio del mouse
              _stato == null || _dismesso(s)
                  ? s
                  : {...s, 'stato': _stato!.di(s['id'] as int).colore, 'stato_testo': 'scadenze: ${_stato!.di(s['id'] as int).testo}'},
        ],
        'inquadra': false,
      });

  void _scegli(int id, {bool dallaMappa = false}) {
    final s = _sedi.where((x) => x['id'] == id).firstOrNull;
    if (s == null) return;
    setState(() {
      _scelta = id;
      _pannelloChiuso = false;
    });
    if (dallaMappa) {
      // la riga scelta sulla mappa torna in vista nell'elenco (se i filtri la mostrano)
      final i = _filtrati.indexWhere((x) => x['id'] == id);
      if (i >= 0 && _scorrimento.hasClients) {
        _scorrimento.animateTo(
          (i * EdificiMappaPage.altezzaRiga).clamp(0, _scorrimento.position.maxScrollExtent),
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeOut,
        );
      }
      return;
    }
    if (_conPosizione(s)) {
      _vista.invia({'tipo': 'vai', 'id': id});
    } else {
      ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(
          content: Text('${_testo(s, 'codice')}: senza coordinate, non è sulla mappa (Patrimonio → Sedi o Popola → Posizioni).')));
    }
  }

  void _cambiaDismessi(bool v) {
    setState(() => _dismessi = v);
    _vista.invia({'tipo': 'livelli', 'livelli': _livelliMappa});
  }

  Map<String, bool> get _livelliMappa => {...EdificiMappaPage.livelli, 'dismesse': _dismessi, 'solo_bim': _soloBim};

  /// L'API dice i modelli solo a chi vede il BIM.
  bool get _conBim => _sedi.any((s) => s.containsKey('modelli_bim'));

  void _cambiaSoloBim(bool v) {
    setState(() {
      _soloBim = v;
      _senzaCelle();
    });
    _vista.invia({'tipo': 'livelli', 'livelli': _livelliMappa});
  }

  // ------------------------------------------------------------------ elenco

  Widget _sceltaAmbito() => _tendina('Ambito', 'edifici-ambito', _ambito, _ambiti, (v) {
        _ambito = v;
        if (!_comuni.contains(_comune)) _comune = ''; // il comune di un altro ambito darebbe un elenco vuoto
      });

  Widget _sceltaComune() => _tendina('Comune', 'edifici-comune', _comune, _comuni, (v) => _comune = v);

  Widget _tendina(String titolo, String chiave, String scelto, List<String> voci, ValueChanged<String> cambia) => SizedBox(
        width: 200,
        child: PopupMenuButton<String>(
          key: ValueKey(chiave),
          tooltip: 'Filtra per ${titolo.toLowerCase()}',
          position: PopupMenuPosition.under,
          initialValue: scelto,
          onSelected: (v) => setState(() => cambia(v)),
          itemBuilder: (_) => [
            for (final (valore, testo) in [('', 'Tutti'), for (final v in voci) (v, v)])
              PopupMenuItem(
                value: valore,
                padding: EdgeInsets.zero,
                child: VoceSopraIframe(child: ListTile(dense: true, title: Text(testo), selected: valore == scelto)),
              ),
          ],
          child: InputDecorator(
            decoration: InputDecoration(
              labelText: titolo,
              isDense: true,
              border: const OutlineInputBorder(),
              contentPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
            ),
            child: Row(children: [
              Expanded(child: Text(scelto.isEmpty ? 'Tutti' : scelto, overflow: TextOverflow.ellipsis)),
              const Icon(Icons.arrow_drop_down),
            ]),
          ),
        ),
      );

  Widget _cella(_Colonna c, Widget figlio) =>
      c.$3 != null ? SizedBox(width: c.$3, child: figlio) : Expanded(flex: c.$4, child: figlio);

  Widget _intestazione() {
    final stile = Theme.of(context).textTheme.labelLarge;
    return Container(
      color: Theme.of(context).colorScheme.surfaceContainerHighest,
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
      child: Row(children: [
        const SizedBox(width: 22),
        if (_conBim)
          const SizedBox(width: 24, child: Tooltip(message: 'Modelli BIM della sede', child: Icon(Icons.view_in_ar, size: 16, semanticLabel: 'Modelli BIM'))),
        if (_stato != null)
          SizedBox(
            width: 34,
            child: Tooltip(message: StatoSedi.spiegazione(_stato!.preavviso), child: const Icon(Icons.event_available_outlined, size: 18, semanticLabel: 'Scadenze')),
          ),
        for (final c in _colonne)
          _cella(
            c,
            InkWell(
              key: ValueKey('ordina-${c.$1}'),
              onTap: () => _ordina(c.$1, _ordine == c.$1 ? !_crescente : c.$1 != _superficie),
              child: Row(children: [
                Flexible(child: Text(c.$2, style: stile, overflow: TextOverflow.ellipsis)),
                if (_ordine == c.$1) Icon(_crescente ? Icons.arrow_upward : Icons.arrow_downward, size: 14),
                if (_filtri.visibili) PulsanteFiltro(titolo: c.$2, filtrata: _filtri.filtrata(c.$1), onApri: (r) => _apriFiltro(c, r)),
              ]),
            ),
          ),
      ]),
    );
  }

  void _ordina(String campo, bool crescente) => setState(() {
        _senzaCelle();
        _ordine = campo;
        _crescente = crescente;
      });

  Future<void> _apriFiltro(_Colonna c, Rect sotto) async {
    final scelta = await apriFiltro(context,
        sotto: sotto,
        titolo: c.$2,
        tipo: _tipo(c.$1),
        attuale: _filtri.di(c.$1),
        celle: [for (final s in _elencati(senza: c.$1)) _testo(s, c.$1)]);
    if (!mounted) return;
    switch (scelta) {
      case NuovoFiltro(:final filtro):
        _filtri.metti(c.$1, _tipo(c.$1), filtro);
      case NuovoOrdine(:final crescente):
        _ordina(c.$1, crescente);
      case null:
    }
  }

  void _celle((int, int) a, [(int, int)? b]) => setState(() {
        _attiva = a;
        _estremo = b ?? a;
      });

  Future<void> _giu(PointerDownEvent e, (int, int) cella) async {
    if (e.kind != PointerDeviceKind.mouse) return;
    _fuoco.requestFocus();
    if (e.buttons == kSecondaryButton) {
      if (!(_foglio.zona?.contiene(cella.$1, cella.$2) ?? false)) _celle(cella);
      final id = _filtrati[cella.$1]['id'] as int;
      if (id != _scelta) _scegli(id);
      await menuExcel(context, e.position, _foglio);
      return;
    }
    if (e.buttons != kPrimaryButton) return;
    _premuta = true;
    HardwareKeyboard.instance.isShiftPressed && _attiva != null ? _celle(_attiva!, cella) : _celle(cella);
  }

  KeyEventResult _tasto(FocusNode _, KeyEvent e) {
    final ctrl = HardwareKeyboard.instance.isControlPressed || HardwareKeyboard.instance.isMetaPressed;
    if (!ctrl || ![LogicalKeyboardKey.keyC, LogicalKeyboardKey.keyA].contains(e.logicalKey)) return KeyEventResult.ignored;
    return tastoExcel(e, ComandiExcel(context, _foglio)) ? KeyEventResult.handled : KeyEventResult.ignored;
  }

  /// In Manutenzione la «scheda» della sede è il suo fascicolo; altrove è quella di Patrimonio, se il gruppo la vede.
  VoidCallback? _apriScheda(int id) {
    if (ApriFascicolo.di(context) case final apri?) return () => apri(id);
    if (!vedeScheda(context, 'patrimonio', 'Sedi') || PercorsoAura.istanza.suArrivo == null) return null;
    return () => PercorsoAura.istanza.vai(Arrivo('patrimonio', const ['sedi'], id));
  }

  String get _nomeScheda => ApriFascicolo.di(context) != null ? 'Vai al fascicolo' : 'Vai a scheda';

  Widget _riga(Map<String, dynamic> s, int riga, Zona? zona, bool conBim) {
    final tema = Theme.of(context);
    final id = s['id'] as int;
    final scelta = id == _scelta;
    final posizione = _conPosizione(s);
    final stile = tema.textTheme.bodyMedium?.copyWith(
      color: _dismesso(s) ? tema.colorScheme.outline : null,
      fontWeight: scelta ? FontWeight.w600 : null,
    );
    return Material(
      color: scelta ? tema.colorScheme.primaryContainer : Colors.transparent,
      child: InkWell(
        key: ValueKey('edificio-$id'),
        canRequestFocus: false,
        onTap: () => _scegli(id),
        child: SizedBox(
          height: EdificiMappaPage.altezzaRiga,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Row(children: [
              SizedBox(
                width: 22,
                child: posizione
                    ? (_inCostruzione(s)
                        ? Tooltip(
                            message: 'In costruzione: fuori dalle rendicontazioni',
                            child: Icon(Icons.construction_outlined, size: 16, color: Colors.orange.shade800),
                          )
                        : null)
                    : Tooltip(
                        message: 'Senza coordinate: non è sulla mappa',
                        child: Icon(Icons.location_off_outlined, size: 16, color: tema.colorScheme.outline),
                      ),
              ),
              if (conBim)
                SizedBox(
                  width: 24,
                  child: modelliBimDi(s) == 0
                      ? null
                      : Tooltip(
                          message: '${modelliBimDi(s)} modell${modelliBimDi(s) == 1 ? 'o' : 'i'} BIM',
                          child: Icon(Icons.view_in_ar, key: ValueKey('bim-$id'), size: 16, color: coloreBim),
                        ),
                ),
              if (_stato != null)
                SizedBox(
                  width: 34,
                  child: _dismesso(s)
                      ? null
                      : InkWell(
                          key: ValueKey('stato-$id'),
                          onTap: () {
                            _scegli(id);
                            _apriStato(s);
                          },
                          child: IconaStato(_stato!.di(id)),
                        ),
                ),
              for (final (j, c) in _colonne.indexed)
                _cella(
                  c,
                  MouseRegion(
                    onEnter: (_) {
                      if (_premuta && _attiva != null) _celle(_attiva!, (riga, j));
                    },
                    child: Listener(
                      behavior: HitTestBehavior.opaque,
                      onPointerDown: (e) => _giu(e, (riga, j)),
                      child: Container(
                        height: EdificiMappaPage.altezzaRiga,
                        padding: const EdgeInsets.only(right: 8),
                        alignment: c.$1 == _superficie ? Alignment.centerRight : Alignment.centerLeft,
                        color: zona != null && zona.celle > 1 && zona.contiene(riga, j) ? tema.colorScheme.primary.withValues(alpha: 0.15) : null,
                        child: Text(_testo(s, c.$1), style: stile, maxLines: 2, overflow: TextOverflow.ellipsis),
                      ),
                    ),
                  ),
                ),
            ]),
          ),
        ),
      ),
    );
  }

  Widget _elenco() {
    final tema = Theme.of(context);
    final righe = _filtrati;
    final zona = _foglio.zona;
    final conBim = _conBim;
    final senza = righe.where((s) => !_conPosizione(s)).length;
    final scelta = _sedi.where((x) => x['id'] == _scelta).firstOrNull;
    return SizedBox(
      width: EdificiMappaPage.larghezzaElenco,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 6),
          child: TextField(
            key: const ValueKey('edifici-ricerca'),
            controller: _ricerca,
            decoration: InputDecoration(
              labelText: 'Cerca per codice, comune, indirizzo o denominazione',
              isDense: true,
              border: const OutlineInputBorder(),
              prefixIcon: const Icon(Icons.search),
              suffixIcon: _ricerca.text.isEmpty
                  ? null
                  : IconButton(tooltip: 'Svuota', icon: const Icon(Icons.clear), onPressed: _ricerca.clear),
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 6),
          child: Wrap(spacing: 12, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
            _sceltaAmbito(),
            _sceltaComune(),
            if (_stato != null) FiltroStato(valore: _filtroStato, onCambia: (v) => setState(() => _filtroStato = v)),
            for (final MapEntry(key: livello, value: nome) in _categorie.entries)
              FilterChip(
                key: ValueKey('edifici-categoria-$livello'),
                label: Text(nome),
                tooltip: livello == 3 ? 'Territorio, supporto e sedi senza categoria' : null,
                selected: _livelli.contains(livello),
                onSelected: (v) => setState(() => v ? _livelli.add(livello) : _livelli.remove(livello)),
              ),
            SegmentedButton<String>(
              key: const ValueKey('edifici-costruzione'),
              showSelectedIcon: false,
              style: const ButtonStyle(visualDensity: VisualDensity.compact),
              segments: const [
                ButtonSegment(value: '', label: Text('Tutte')),
                ButtonSegment(value: 'no', label: Text('In uso')),
                ButtonSegment(value: 'si', label: Text('In costruzione')),
              ],
              selected: {_costruzione},
              onSelectionChanged: (v) => setState(() => _costruzione = v.first),
            ),
            FilterChip(
              key: const ValueKey('edifici-dismessi'),
              label: const Text('Anche dismessi'),
              selected: _dismessi,
              onSelected: _cambiaDismessi,
            ),
            if (_conBim)
              FilterChip(
                key: const ValueKey('edifici-bim'),
                label: const Text('Con modello BIM'),
                tooltip: 'Solo le sedi con almeno un modello, nell\'elenco e sulla mappa',
                selected: _soloBim,
                onSelected: _cambiaSoloBim,
              ),
            TextButton.icon(
              key: const ValueKey('edifici-scheda'),
              onPressed: _scelta == null ? null : _apriScheda(_scelta!),
              icon: const Icon(Icons.open_in_new, size: 18),
              label: Text(_nomeScheda),
            ),
            if (_conBim)
              TextButton.icon(
                key: const ValueKey('edifici-apri-bim'),
                onPressed: scelta == null || modelliBimDi(scelta) == 0 ? null : () => apriSedeNelBim(context, scelta),
                icon: const Icon(Icons.view_in_ar, size: 18),
                label: const Text('Apri nel BIM'),
              ),
            if (_filtri.attivi)
              TextButton.icon(
                key: const ValueKey('edifici-togli-filtri'),
                onPressed: _filtri.togli,
                icon: const Icon(Icons.filter_alt_off_outlined, size: 18),
                label: const Text('Cancella i filtri'),
              ),
            Text(
              '${righe.length} edific${righe.length == 1 ? 'io' : 'i'}${senza > 0 ? ' ($senza senza coordinate)' : ''}',
              key: const ValueKey('edifici-conteggio'),
              style: tema.textTheme.bodySmall,
            ),
            ScaricaTabella(
              titolo: 'Elenco degli edifici',
              compatto: true,
              attivo: righe.isNotEmpty,
              intestazioni: [
                for (final c in _colonne) c.$2,
                if (_stato != null) 'Scadenze',
                'Latitudine', 'Longitudine', 'Dismesso', 'In costruzione',
                if (conBim) 'Modelli BIM',
              ],
              righe: () => [
                for (final s in righe)
                  [
                    for (final c in _colonne) c.$1 == _superficie ? _numero(s[c.$1]) : _testo(s, c.$1),
                    if (_stato != null) _dismesso(s) ? null : _stato!.di(s['id'] as int).testo,
                    s['lat'], s['lon'], _dismesso(s), _inCostruzione(s),
                    if (conBim) modelliBimDi(s),
                  ],
              ],
            ),
          ]),
        ),
        _intestazione(),
        Expanded(
          child: righe.isEmpty
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Text(
                      _sedi.isEmpty
                          ? 'Nessun edificio nell\'archivio.'
                          : 'Nessun edificio con questi filtri.${_livelli.length < _categorie.length ? ' Non si cercano: ${[for (final e in _categorie.entries) if (!_livelli.contains(e.key)) e.value].join(', ')}.' : ''}',
                      textAlign: TextAlign.center,
                    ),
                  ),
                )
              : SenzaMenuBrowser(
                  child: Focus(
                    focusNode: _fuoco,
                    skipTraversal: true,
                    onKeyEvent: _tasto,
                    child: Listener(
                      onPointerUp: (_) => _premuta = false,
                      onPointerCancel: (_) => _premuta = false,
                      child: ListView.builder(
                        controller: _scorrimento,
                        itemExtent: EdificiMappaPage.altezzaRiga,
                        itemCount: righe.length,
                        itemBuilder: (_, i) => _riga(righe[i], i, zona, conBim),
                      ),
                    ),
                  ),
                ),
        ),
      ]),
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
    final scelta = _sedi.where((x) => x['id'] == _scelta).firstOrNull;
    final comandi = Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
      SceltaModoMappa(modo: modoMappa, onCambia: scegliModoMappa),
      OutlinedButton.icon(
        key: const ValueKey('torna-edificio'),
        onPressed: scelta == null || !_conPosizione(scelta) ? null : () => _vista.invia({'tipo': 'vai', 'id': _scelta}),
        icon: const Icon(Icons.center_focus_strong),
        label: const Text('Torna all\'edificio'),
      ),
      if (scelta != null)
        Text('${_testo(scelta, 'codice')} · ${_testo(scelta, 'denominazione')}',
            key: const ValueKey('edificio-scelto'), style: tema.textTheme.bodyMedium),
      if (scelta != null && _stato != null && !_dismesso(scelta))
        OutlinedButton.icon(
          key: const ValueKey('stato-sede'),
          onPressed: () => _apriStato(scelta),
          icon: IconaStato(_stato!.di(_scelta!), conSuggerimento: false),
          label: Text('Scadenze: ${_stato!.di(_scelta!).testo}'),
        ),
    ]);
    return SchedaNelPercorso(
      pronta: _sedi.isNotEmpty,
      aperta: _scelta,
      apri: (id) {
        if (!_sedi.any((s) => s['id'] == id)) return false;
        _scegli(id);
        return true;
      },
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Expanded(
        child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _elenco(),
          const VerticalDivider(width: 1),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Padding(padding: const EdgeInsets.fromLTRB(12, 12, 12, 6), child: comandi),
                      for (final a in _avvisi)
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
                  child: Row(children: [
                    Icon(Icons.cloud_off, size: 16, color: tema.colorScheme.error),
                    const SizedBox(width: 6),
                    Expanded(child: Text(a, style: tema.textTheme.bodySmall)),
                  ]),
                ),
              Expanded(flex: 2, child: VistaMappa(controllo: _vista)),
              if (widget.pannello != null && _scelta != null && !_pannelloChiuso) ...[
                const Divider(height: 1),
                Expanded(
                  flex: 3,
                  child: Stack(children: [
                    Positioned.fill(child: KeyedSubtree(key: ValueKey('pannello-$_scelta'), child: widget.pannello!(_scelta!))),
                    Positioned(
                      top: 4,
                      right: 12,
                      child: IconButton(
                        key: const ValueKey('chiudi-pannello'),
                        tooltip: 'Chiudi la scheda',
                        icon: const Icon(Icons.close),
                        onPressed: () => setState(() => _pannelloChiuso = true),
                      ),
                    ),
                  ]),
                ),
              ],
            ]),
          ),
        ]),
      ),
      const CreditiPagina.mappa(['eugenio', 'ortofoto-agea', 'catasto-ade', 'dbtr-er', 'confini-istat', 'maplibre', 'pmtiles',
          'noto-sans']),
    ]));
  }
}

/// L'elenco visto dai comandi di Excel: di sola lettura, i dati delle sedi si cambiano in Patrimonio.
class _FoglioEdifici extends FoglioExcel {
  _FoglioEdifici(this.s);

  final _EdificiMappaPageState s;

  @override
  int get righe => s._filtrati.length;
  @override
  int get colonne => _colonne.length;
  @override
  Zona? get zona => s._attiva == null || s._attiva!.$1 >= righe || s._estremo!.$1 >= righe ? null : Zona(s._attiva!, s._estremo!);
  @override
  void seleziona(Zona zona, {(int, int)? attiva}) => s._celle((zona.r0, zona.c0), (zona.r1, zona.c1));
  @override
  String titolo(int c) => _colonne[c].$2;
  @override
  String campo(int c) => _colonne[c].$1;
  @override
  TipoFiltro tipo(int c) => _tipo(_colonne[c].$1);
  @override
  String testo(int r, int c) => _EdificiMappaPageState._testo(s._filtrati[r], _colonne[c].$1);
  @override
  bool get modificabile => false;
  @override
  bool scrivibile(int r, int c) => false;
  @override
  Future<void> scrivi(Map<(int, int), String> celle) async {}
  @override
  VoidCallback? get annulla => null;
  @override
  VoidCallback? get ripristina => null;
  int? get _id => s._attiva == null ? null : s._filtrati[s._attiva!.$1]['id'] as int;
  @override
  bool get conSchede => true;
  @override
  String get nomeVaiAScheda => s._nomeScheda;
  @override
  VoidCallback? get vaiAScheda => _id == null ? null : s._apriScheda(_id!);
  @override
  void ordina(int c, {required bool crescente}) => s._ordina(_colonne[c].$1, crescente);
  @override
  FiltriExcel get filtri => s._filtri;
  @override
  bool get soloUnaCella => copiaRidotta(s.context);
}
