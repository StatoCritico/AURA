import 'dart:convert';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'immagine_dati.dart';
import 'tavole_comuni.dart';

/// Tavole → Cartigli: quello di AURA (da duplicare) e quelli dell'ente, con un editor semplice.
class CartigliBim extends StatefulWidget {
  const CartigliBim({super.key});

  @override
  State<CartigliBim> createState() => _CartigliBimState();
}

class _CartigliBimState extends State<CartigliBim> {
  late Future<List<Riga>> _cartigli = _leggi();
  Riga? _aperto;

  Future<List<Riga>> _leggi() async => elencoDi(await apiDi(context).get('$percorsoTavole/cartigli'));

  void _carica() => setState(() {
        _aperto = null;
        _cartigli = _leggi();
      });

  Future<void> _fai(Future<void> Function() f) async {
    try {
      await f();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (mounted) _carica();
  }

  @override
  Widget build(BuildContext context) {
    if (_aperto != null) return EditorCartiglio(key: ValueKey('cartiglio-${_aperto!['id']}'), cartiglio: _aperto!, chiudi: _carica);
    final api = apiDi(context);
    return Caricamento<List<Riga>>(
      future: _cartigli,
      riprova: _carica,
      builder: (context, cartigli) => ListView(padding: const EdgeInsets.all(12), children: [
        Align(
          alignment: Alignment.centerLeft,
          child: ScaricaTabella.mappe(titolo: 'Cartigli', elenco: cartigli, colonne: {
            'Nome': 'nome',
            'Larghezza (mm)': (c) => oggettoDi(c['dati'])['larga'],
            'Altezza (mm)': (c) => oggettoDi(c['dati'])['alta'],
            'Predefinito': (c) => c['predefinito'] == true ? 'sì' : 'no',
          }),
        ),
        for (final c in cartigli)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Row(children: [
                  Expanded(child: Text(testoDi(c['nome']), style: Theme.of(context).textTheme.titleSmall)),
                  if (c['predefinito'] == true) const EtichettaStato('Predefinito'),
                ]),
                const SizedBox(height: 8),
                SizedBox(height: 130, child: AnteprimaCartiglio(oggettoDi(c['dati']))),
                const SizedBox(height: 4),
                AzioneModifica(
                  child: Wrap(spacing: 4, children: [
                    if (c['di_aura'] != true)
                      TextButton(key: ValueKey('modifica-${c['id']}'), onPressed: () => setState(() => _aperto = c), child: const Text('Modifica')),
                    TextButton(
                      key: ValueKey('duplica-${c['id']}'),
                      onPressed: () => _fai(() => api.post('$percorsoTavole/cartigli', {'nome': '${c['nome']} (copia)', 'dati': c['dati']})),
                      child: const Text('Duplica'),
                    ),
                    if (c['di_aura'] != true && c['predefinito'] != true)
                      TextButton(
                          onPressed: () => _fai(() => api.patch('$percorsoTavole/cartigli/${c['id']}', {'predefinito': true})),
                          child: const Text('Rendi predefinito')),
                    if (c['di_aura'] != true)
                      TextButton(
                        onPressed: () async {
                          if (await conferma(context, 'Eliminare il cartiglio?', 'Le tavole che lo usano continueranno a mostrarlo.')) {
                            await _fai(() => api.delete('$percorsoTavole/cartigli/${c['id']}'));
                          }
                        },
                        child: const Text('Elimina'),
                      ),
                  ]),
                ),
                if (c['di_aura'] == true) const Text('Quello di AURA non si modifica: duplicarlo per farne uno dell\'ente.'),
              ]),
            ),
          ),
      ]),
    );
  }
}

double _n(Object? v) => (v as num?)?.toDouble() ?? 0;

/// Valori di esempio per l'anteprima.
const _esempi = {
  'ente': 'Nome dell\'ente', 'sede': 'Codice e nome della sede', 'oggetto': 'Oggetto del contratto collegato alla serie', 'titolo': 'Pianta piano terra',
  'numero': 'A-101', 'revisione': '01', 'scala': '1:100', 'formato': 'A3', 'data': '25/12/2026', 'stato': 'Approvata', 'cig': 'Z000000000',
  'cup': 'A00A00000000000', 'contratto': '26L001XX', 'progettista': 'Progettista', 'foglio_di': '1 di 12',
};

/// Disegna il cartiglio come lo disegnano lo schermo e il PDF (bim/src/web/dati/foglio_disegno.ts): x cresce verso sinistra e y verso
/// l'alto, dall'angolo in basso a destra.
class _Pittore extends CustomPainter {
  _Pittore(this.c, {this.scelto, this.logo});

  final Riga c;
  final (String, int)? scelto;
  final ui.Image? logo;

  @override
  void paint(Canvas canvas, Size size) {
    final g = Misure(c, size);
    canvas.drawRect(Offset.zero & size, Paint()..color = Colors.white);
    final nero = Paint()..color = Colors.black;
    void testo(String t, double x, double y, double alto, {bool grassetto = false, double? larga}) {
      final p = TextPainter(
        text: TextSpan(text: t, style: TextStyle(fontFamily: 'Roboto', color: Colors.black, fontSize: alto * g.k * 1.4066, height: 1,
            fontWeight: grassetto ? FontWeight.w700 : FontWeight.w400)),
        textDirection: TextDirection.ltr,
        maxLines: 1,
        ellipsis: '…',
      )..layout(maxWidth: larga == null ? double.infinity : larga * g.k);
      p.paint(canvas, g.punto(x, y) - Offset(0, p.computeDistanceToActualBaseline(TextBaseline.alphabetic)));
      p.dispose();
    }

    for (final l in elencoDi(c['linee'])) {
      final [a, b] = [vociDi(l['da']), vociDi(l['a'])];
      canvas.drawLine(g.punto(_n(a[0]), _n(a[1])), g.punto(_n(b[0]), _n(b[1])), nero..strokeWidth = (_n(l['spessore']) * g.k).clamp(0.6, 20));
    }
    for (final t in elencoDi(c['testi'])) {
      testo(testoDi(t['testo']), _n(t['x']), _n(t['y']), _n(t['alto']), grassetto: t['grassetto'] == true);
    }
    for (final f in elencoDi(c['campi'])) {
      final alto = _n(f['alto']);
      if (testoDi(f['etichetta']).isNotEmpty) testo(testoDi(f['etichetta']), _n(f['x']), _n(f['y']) + alto + 1.3, 1.5, larga: _n(f['larga']));
      testo(_esempi[f['chiave']] ?? '${f['chiave']}', _n(f['x']), _n(f['y']), alto, grassetto: f['grassetto'] == true, larga: _n(f['larga']));
    }
    if (c['logo'] is Map) {
      final r = g.riquadro('logo', 0)!;
      logo == null
          ? canvas.drawRect(r, Paint()..color = Colors.black12)
          : canvas.drawImageRect(logo!, Offset.zero & Size(logo!.width.toDouble(), logo!.height.toDouble()), r, Paint());
    }
    if (c['revisioni'] is Map) {
      final t = oggettoDi(c['revisioni']);
      final riga = _n(t['riga']);
      final sottile = Paint()..color = Colors.black..style = PaintingStyle.stroke..strokeWidth = 0.6;
      for (final (i, r) in const [('Rev.', 'Descrizione', 'Data', 'Autore'), ('00', 'Prima emissione', '01/12/2026', 'Autore')].indexed) {
        final a = g.punto(_n(t['x']), _n(t['y']) + riga * (i + 1));
        canvas.drawRect(a & Size(_n(t['larga']) * g.k, riga * g.k), sottile);
        var x = _n(t['x']);
        for (final (v, q) in [(r.$1, 0.07), (r.$2, 0.53), (r.$3, 0.13), (r.$4, 0.27)]) {
          testo(v, x - 1, _n(t['y']) + riga * i + riga * 0.3, (riga * 0.4).clamp(1, 2.2), grassetto: i == 0, larga: _n(t['larga']) * q - 2);
          x -= _n(t['larga']) * q;
        }
      }
    }
    final s = scelto == null ? null : g.riquadro(scelto!.$1, scelto!.$2);
    if (s != null) canvas.drawRect(s.inflate(3), Paint()..color = const Color(0xFFD03238)..style = PaintingStyle.stroke..strokeWidth = 1.5);
  }

  @override
  bool shouldRepaint(_Pittore vecchio) => true;
}

/// Dal cartiglio ai pixel e ritorno.
class Misure {
  Misure(this.c, Size s) {
    final t = oggettoDi(c['revisioni']);
    larga = [_n(c['larga']), _n(t['x'])].reduce((a, b) => a > b ? a : b);
    alta = [_n(c['alta']), t.isEmpty ? 0.0 : _n(t['y']) + _n(t['riga']) * 2].reduce((a, b) => a > b ? a : b);
    const bordo = 8.0;
    final kx = (s.width - 2 * bordo) / larga, ky = (s.height - 2 * bordo) / alta;
    k = (kx < ky ? kx : ky).clamp(0.05, 50);
    _x = (s.width + larga * k) / 2;
    _y = (s.height + alta * k) / 2;
  }

  final Riga c;
  late final double larga, alta, k, _x, _y;

  Offset punto(double x, double y) => Offset(_x - x * k, _y - y * k);
  (double, double) mm(Offset p) => ((_x - p.dx) / k, (_y - p.dy) / k);

  /// L'ingombro di un elemento, in pixel.
  Rect? riquadro(String tipo, int i) {
    Rect da(double x, double y, double l, double a) => punto(x, y + a) & Size(l * k, a * k);
    if (tipo == 'logo' || tipo == 'revisioni') {
      if (c[tipo] is! Map) return null;
      final e = oggettoDi(c[tipo]);
      return da(_n(e['x']), _n(e['y']), _n(e['larga']), tipo == 'logo' ? _n(e['alta']) : _n(e['riga']) * 2);
    }
    final tutti = elencoDi(c[tipo]);
    if (i >= tutti.length) return null;
    final e = tutti[i];
    return switch (tipo) {
      'linee' => Rect.fromPoints(punto(_n(vociDi(e['da'])[0]), _n(vociDi(e['da'])[1])), punto(_n(vociDi(e['a'])[0]), _n(vociDi(e['a'])[1]))),
      'testi' => da(_n(e['x']), _n(e['y']), testoDi(e['testo']).length * _n(e['alto']) * 0.75 + 1, _n(e['alto'])),
      _ => da(_n(e['x']), _n(e['y']), _n(e['larga']), _n(e['alto'])),
    };
  }

  /// L'elemento toccato: prima campi e testi, poi logo, tabella e linee.
  (String, int)? trova(Offset p) {
    for (final tipo in ['campi', 'testi', 'logo', 'revisioni', 'linee']) {
      final n = tipo == 'logo' || tipo == 'revisioni' ? 1 : vociDi(c[tipo]).length;
      for (var i = n - 1; i >= 0; i--) {
        if (riquadro(tipo, i)?.inflate(tipo == 'linee' ? 6 : 4).contains(p) ?? false) return (tipo, i);
      }
    }
    return null;
  }
}

class AnteprimaCartiglio extends StatefulWidget {
  const AnteprimaCartiglio(this.dati, {super.key, this.scelto});

  final Riga dati;
  final (String, int)? scelto;

  @override
  State<AnteprimaCartiglio> createState() => _AnteprimaCartiglioState();
}

class _AnteprimaCartiglioState extends State<AnteprimaCartiglio> {
  ui.Image? _logo;
  String _letto = '';

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  @override
  void didUpdateWidget(AnteprimaCartiglio vecchia) {
    super.didUpdateWidget(vecchia);
    _leggi();
  }

  @override
  void dispose() {
    _logo?.dispose();
    super.dispose();
  }

  Future<void> _leggi() async {
    final dati = testoDi(oggettoDi(widget.dati['logo'])['dati']);
    if (dati == _letto) return;
    _letto = dati;
    final Uint8List? b = dati.isEmpty ? null : ImmagineDati.leggi(dati);
    ui.Image? nuovo;
    if (b != null) {
      try {
        nuovo = (await (await ui.instantiateImageCodec(b)).getNextFrame()).image;
      } catch (_) {
        nuovo = null; // resta il riquadro grigio
      }
    }
    if (!mounted || dati != _letto) return nuovo?.dispose();
    setState(() {
      _logo?.dispose();
      _logo = nuovo;
    });
  }

  @override
  Widget build(BuildContext context) => Semantics(
        image: true,
        label: 'Anteprima del cartiglio',
        child: CustomPaint(size: Size.infinite, painter: _Pittore(widget.dati, scelto: widget.scelto, logo: _logo)),
      );
}

const _nomiTipi = {'campi': 'Campo', 'testi': 'Testo', 'linee': 'Linea', 'logo': 'Logo', 'revisioni': 'Tabella delle revisioni'};

/// Editor semplice: si tocca un elemento nell'anteprima (o nell'elenco), si trascina o se ne scrivono le misure in millimetri.
class EditorCartiglio extends StatefulWidget {
  const EditorCartiglio({super.key, required this.cartiglio, required this.chiudi});

  final Riga cartiglio;
  final VoidCallback chiudi;

  @override
  State<EditorCartiglio> createState() => _EditorCartiglioState();
}

class _EditorCartiglioState extends State<EditorCartiglio> {
  late final Riga _c = Map<String, dynamic>.from(jsonDecode(jsonEncode(widget.cartiglio['dati'])) as Map);
  late String _nome = testoDi(widget.cartiglio['nome']);
  late bool _predefinito = widget.cartiglio['predefinito'] == true;
  Map<String, String> _chiavi = {for (final k in _esempi.keys) k: k};
  (String, int)? _scelto;
  bool _cambiato = false;
  bool _salva_ = false;
  int _giro = 0; // rifà i campi numerici dopo un trascinamento

  @override
  void initState() {
    super.initState();
    apiDi(context).get('$percorsoTavole/cartigli/campi').then((r) {
      if (mounted) setState(() => _chiavi = {for (final e in oggettoDi(r).entries) e.key: '${e.value}'});
    }, onError: (Object _) {});
  }

  void _cambia(VoidCallback f) => setState(() {
        f();
        _cambiato = true;
      });

  Map<String, dynamic>? get _elemento {
    final s = _scelto;
    if (s == null) return null;
    final v = _c[s.$1];
    return v is List ? (s.$2 < v.length ? v[s.$2] as Map<String, dynamic> : null) : v as Map<String, dynamic>?;
  }

  void _aggiungi(String tipo) {
    final meta = _n(_c['larga']) / 2, alta = _n(_c['alta']) / 2;
    final Map<String, dynamic> e = switch (tipo) {
      'linee' => {'da': [_n(_c['larga']), alta], 'a': [0.0, alta], 'spessore': 0.25},
      'testi' => {'x': meta, 'y': alta, 'testo': 'Testo', 'alto': 2.5, 'grassetto': false},
      _ => {'chiave': 'progettista', 'etichetta': 'Progettista', 'x': meta, 'y': alta, 'larga': 40.0, 'alto': 2.5, 'grassetto': false},
    };
    _cambia(() {
      final l = _c[tipo] = [...vociDi(_c[tipo]), e];
      _scelto = (tipo, l.length - 1);
    });
  }

  Future<void> _logo() async {
    final file = await scegliFile(['png', 'jpg', 'jpeg']);
    if (file == null || !mounted) return;
    final b = file.bytes;
    final png = b.length > 4 && b[0] == 0x89 && b[1] == 0x50, jpg = b.length > 4 && b[0] == 0xFF && b[1] == 0xD8;
    if (!png && !jpg) return mostraMessaggio(context, 'Servono immagini PNG o JPEG.');
    if (b.length > 2 * 1024 * 1024) return mostraMessaggio(context, 'Il logo può pesare al massimo 2 MB.');
    double q = 1;
    try {
      final i = (await (await ui.instantiateImageCodec(b)).getNextFrame()).image;
      q = i.width / i.height;
      i.dispose();
    } catch (_) {
      if (mounted) mostraMessaggio(context, 'L\'immagine non si legge.');
      return;
    }
    if (!mounted) return;
    final prima = oggettoDi(_c['logo']);
    _cambia(() {
      final alta = prima.isEmpty ? 12.0 : _n(prima['alta']);
      _c['logo'] = <String, dynamic>{
        'x': prima.isEmpty ? _n(_c['larga']) - 2 : prima['x'], 'y': prima.isEmpty ? 2.0 : prima['y'], 'larga': (alta * q * 10).round() / 10, 'alta': alta,
        'dati': 'data:image/${png ? 'png' : 'jpeg'};base64,${base64Encode(b)}',
      };
      _scelto = ('logo', 0);
      _giro++;
    });
  }

  void _trascina(double dx, double dy) {
    final e = _elemento;
    if (e == null) return;
    _cambia(() {
      if (_scelto!.$1 == 'linee') {
        for (final k in ['da', 'a']) {
          e[k] = [_n(vociDi(e[k])[0]) - dx, _n(vociDi(e[k])[1]) - dy];
        }
      } else {
        e['x'] = _n(e['x']) - dx;
        e['y'] = _n(e['y']) - dy;
      }
    });
  }

  /// Alla fine del trascinamento le misure si arrotondano al mezzo millimetro.
  void _arrotonda() {
    final e = _elemento;
    if (e == null) return;
    double m(Object? v) => (_n(v) * 2).round() / 2;
    _cambia(() {
      if (_scelto!.$1 == 'linee') {
        for (final k in ['da', 'a']) {
          e[k] = [for (final v in vociDi(e[k])) m(v)];
        }
      } else {
        e['x'] = m(e['x']);
        e['y'] = m(e['y']);
      }
      _giro++;
    });
  }

  Future<void> _salva() async {
    if (_nome.trim().isEmpty) return mostraMessaggio(context, 'Il nome è obbligatorio.');
    setState(() => _salva_ = true);
    try {
      await apiDi(context).patch('$percorsoTavole/cartigli/${widget.cartiglio['id']}',
          {'nome': _nome.trim(), 'dati': _c, 'predefinito': _predefinito, 'aggiornato_il': widget.cartiglio['aggiornato_il']});
      if (mounted) widget.chiudi();
    } catch (e) {
      if (mounted) {
        mostraErrore(context, e);
        setState(() => _salva_ = false);
      }
    }
  }

  Widget _numero(String etichetta, Object? valore, ValueChanged<double> su, {double minimo = -2000}) => SizedBox(
        width: 96,
        child: TextFormField(
          key: ValueKey('$etichetta-$_scelto-$_giro'),
          initialValue: _n(valore).toStringAsFixed(2).replaceAll(RegExp(r'\.?0+$'), '').replaceAll('.', ','),
          keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
          decoration: InputDecoration(labelText: etichetta, isDense: true),
          onChanged: (v) {
            final n = double.tryParse(v.replaceAll(',', '.'));
            if (n != null && n.isFinite && n >= minimo && n <= 2000) _cambia(() => su(n));
          },
        ),
      );

  Widget _testo(String etichetta, String chiave, Map<String, dynamic> e, {double larga = 220}) => SizedBox(
        width: larga,
        child: TextFormField(
          key: ValueKey('$chiave-$_scelto'),
          initialValue: testoDi(e[chiave]),
          maxLength: 100,
          decoration: InputDecoration(labelText: etichetta, isDense: true, counterText: ''),
          onChanged: (v) => _cambia(() => e[chiave] = v),
        ),
      );

  List<Widget> _modulo() {
    final e = _elemento;
    final s = _scelto;
    if (e == null || s == null) return const [Text('Toccare un elemento nell\'anteprima per modificarlo o trascinarlo.')];
    Widget xy(String nome, String chiave) => _numero(nome, e[chiave], (v) => e[chiave] = v);
    Widget misura(String nome, String chiave) => _numero(nome, e[chiave], (v) => e[chiave] = v, minimo: 0.5);
    Widget grassetto() => FilterChip(label: const Text('Grassetto'), selected: e['grassetto'] == true, onSelected: (v) => _cambia(() => e['grassetto'] = v));
    Widget capo(String nome, String chiave, int i) => _numero(nome, vociDi(e[chiave])[i], (v) {
          final p = [...vociDi(e[chiave])];
          p[i] = v;
          e[chiave] = p;
        });
    return [
      Text(_nomiTipi[s.$1]!, style: Theme.of(context).textTheme.titleSmall),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        if (s.$1 == 'linee') ...[
          capo('Da x', 'da', 0), capo('Da y', 'da', 1), capo('A x', 'a', 0), capo('A y', 'a', 1),
          _numero('Spessore', e['spessore'], (v) => e['spessore'] = v, minimo: 0),
        ] else ...[
          if (s.$1 == 'testi') _testo('Testo', 'testo', e),
          if (s.$1 == 'campi') ...[
            SceltaBim(etichetta: 'Che cosa si scrive', valore: testoDi(e['chiave']), voci: _chiavi, larghezza: 230, onCambia: (v) => _cambia(() {
              if (v != null) e['chiave'] = v;
            })),
            _testo('Etichetta', 'etichetta', e, larga: 160),
          ],
          xy('x', 'x'),
          xy('y', 'y'),
          if (s.$1 != 'testi') misura('Larghezza', 'larga'),
          if (s.$1 == 'logo') misura('Altezza', 'alta'),
          if (s.$1 == 'testi' || s.$1 == 'campi') misura('Alto', 'alto'),
          if (s.$1 == 'campi') _numero('Righe', e['righe'] ?? 1, (v) => e['righe'] = v.round().clamp(1, 10), minimo: 1),
          if (s.$1 == 'testi' || s.$1 == 'campi') grassetto(),
          if (s.$1 == 'revisioni') ...[
            _numero('Alto riga', e['riga'], (v) => e['riga'] = v, minimo: 2),
            _numero('Righe', e['righe'], (v) => e['righe'] = v.round().clamp(1, 30), minimo: 1),
          ],
        ],
        TextButton.icon(
          key: const ValueKey('cartiglio-togli'),
          onPressed: () => _cambia(() {
            final v = _c[s.$1];
            _c[s.$1] = v is List ? [for (final (i, x) in v.indexed) if (i != s.$2) x] : null;
            _scelto = null;
          }),
          icon: const Icon(Icons.delete_outline, size: 18),
          label: const Text('Togli'),
        ),
      ]),
    ];
  }

  @override
  Widget build(BuildContext context) {
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Row(children: [
        IconButton(
          tooltip: 'Torna ai cartigli',
          icon: const Icon(Icons.arrow_back),
          onPressed: () async {
            if (!_cambiato || await conferma(context, 'Uscire senza salvare?', 'Il cartiglio ha modifiche non salvate.')) widget.chiudi();
          },
        ),
        Expanded(child: Text(_nome, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleMedium)),
        FilledButton(key: const ValueKey('cartiglio-salva'), onPressed: _salva_ ? null : _salva, child: const Text('Salva')),
        const SizedBox(width: 12),
      ]),
      SizedBox(
        // fuori dall'elenco che scorre: qui il dito sposta gli elementi
        height: MediaQuery.sizeOf(context).height < 700 ? 180 : 260,
        child: LayoutBuilder(builder: (context, v) {
          final m = Misure(_c, v.biggest);
          return Semantics(
            label: 'Anteprima: toccare un elemento per sceglierlo, trascinarlo per spostarlo',
            child: GestureDetector(
              key: const ValueKey('cartiglio-anteprima'),
              behavior: HitTestBehavior.opaque,
              dragStartBehavior: DragStartBehavior.down,
              onTapUp: (d) => setState(() => _scelto = m.trova(d.localPosition)),
              onPanStart: (d) => setState(() => _scelto = m.trova(d.localPosition) ?? _scelto),
              onPanUpdate: (d) => _trascina(d.delta.dx / m.k, d.delta.dy / m.k),
              onPanEnd: (_) => _arrotonda(),
              child: AnteprimaCartiglio(_c, scelto: _scelto),
            ),
          );
        }),
      ),
      Expanded(
        child: ListView(padding: const EdgeInsets.all(12), children: [
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final t in ['campi', 'testi', 'linee'])
              OutlinedButton.icon(key: ValueKey('aggiungi-$t'), onPressed: () => _aggiungi(t), icon: const Icon(Icons.add, size: 18), label: Text(_nomiTipi[t]!)),
            OutlinedButton.icon(onPressed: _logo, icon: const Icon(Icons.image_outlined, size: 18), label: Text(_c['logo'] == null ? 'Logo' : 'Cambia logo')),
            if (_c['revisioni'] == null)
              OutlinedButton.icon(
                onPressed: () => _cambia(() {
                  _c['revisioni'] = <String, dynamic>{'x': _c['larga'], 'y': _c['alta'], 'larga': _c['larga'], 'riga': 5.0, 'righe': 3};
                  _scelto = ('revisioni', 0);
                }),
                icon: const Icon(Icons.add, size: 18),
                label: const Text('Tabella delle revisioni'),
              ),
          ]),
          const SizedBox(height: 12),
          ..._modulo(),
          const Divider(height: 32),
          Wrap(spacing: 8, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            SizedBox(
              width: 260,
              child: TextFormField(
                initialValue: _nome,
                maxLength: 255,
                decoration: const InputDecoration(labelText: 'Nome del cartiglio', isDense: true, counterText: ''),
                onChanged: (v) => _cambia(() => _nome = v),
              ),
            ),
            _numero('Largo (mm)', _c['larga'], (v) => _c['larga'] = v, minimo: 10),
            _numero('Alto (mm)', _c['alta'], (v) => _c['alta'] = v, minimo: 5),
            FilterChip(label: const Text('Predefinito per le serie nuove'), selected: _predefinito, onSelected: (v) => _cambia(() => _predefinito = v)),
          ]),
          const SizedBox(height: 8),
          const Text('Misure in millimetri dall\'angolo in basso a destra: x verso sinistra, y verso l\'alto. L\'anteprima usa valori di esempio.'),
        ]),
      ),
    ]);
  }
}
