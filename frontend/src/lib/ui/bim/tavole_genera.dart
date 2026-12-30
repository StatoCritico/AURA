import 'package:flutter/material.dart';

import '../comuni.dart';
import 'api_bim.dart';
import 'comuni_bim.dart';
import 'tavole_comuni.dart';

/// Scale proposte (1:n).
const _scale = ['10', '20', '50', '100', '200', '500', '1000'];
const _prospetti = {'fronte': 'Prospetto fronte', 'retro': 'Prospetto retro', 'sinistra': 'Prospetto sinistro', 'destra': 'Prospetto destro'};

/// Una sezione verticale: nome e due punti in pianta (metri nelle coordinate dell'IFC); il primo resta a sinistra di chi guarda.
class _Sezione {
  _Sezione(this.nome, this.da, this.a, {this.scelta = false});

  String nome;
  List<double> da;
  List<double> a;
  bool scelta;
}

/// «Genera dai modelli»: quali modelli, piani, prospetti e sezioni, e come impaginarli. Restituisce la richiesta per il visualizzatore
/// (bim/src/web/dati/genera.ts), null se si annulla.
Future<Map<String, Object?>?> chiediGenerazione(BuildContext context, Riga serie) async {
  final stato = _Generazione(serie);
  final ok = await apriModulo(
    context,
    titolo: 'Genera le tavole dai modelli',
    etichettaSalva: 'Genera',
    larghezza: 640,
    contenuto: (_, _) => _ModuloGenera(stato),
    salva: () async => stato.controlla(),
  );
  return ok ? stato.richiesta : null;
}

class _Generazione {
  _Generazione(this.serie) : cartiglio = testoDi(serie['cartiglio_id']).isEmpty ? 'aura' : testoDi(serie['cartiglio_id']);

  final Riga serie;
  final Set<String> versioni = {};
  List<Riga> piani = const [];
  final Set<int> pianiScelti = {};
  final Set<String> prospetti = {};
  final List<_Sezione> sezioni = [];
  List<double>? riquadro;
  String? formato = 'A3';
  String? scala = '100';
  bool dividi = false;
  double sovrapposizione = 20;
  double taglio = 1.2;
  bool nascoste = false;
  bool cornice = false;
  String numero = '';
  String cartiglio;

  void controlla() {
    if (versioni.isEmpty) throw 'Scegliere almeno un modello.';
    if (pianiScelti.isEmpty && prospetti.isEmpty && !sezioni.any((s) => s.scelta)) throw 'Scegliere almeno un piano, un prospetto o una sezione.';
    if (formato == null && scala == null) throw 'Scegliere almeno il formato o la scala: l\'altro si adatta.';
    for (final s in sezioni.where((s) => s.scelta)) {
      if (s.da[0] == s.a[0] && s.da[1] == s.a[1]) throw 'La sezione ${s.nome} ha i due punti uguali.';
    }
  }

  Map<String, Object?> get richiesta {
    final z = riquadro?[2] ?? 0;
    final r = riquadro;
    // fin dove si vede dietro il taglio: tutto l'edificio
    final fondo = r == null ? 100.0 : (r[3] - r[0]) + (r[4] - r[1]) + 1;
    return {
      'serie': serie['id'],
      'versioni': versioni.toList(),
      'soggetti': [
        for (final (i, p) in piani.indexed)
          if (pianiScelti.contains(i))
            {
              'soggetto': {'tipo': 'pianta', 'piano': testoDi(p['nome']), 'quota': p['quota'], 'taglio': taglio, 'profondita': taglio + 0.05},
            },
        for (final l in _prospetti.keys)
          if (prospetti.contains(l)) {'soggetto': {'tipo': 'prospetto', 'lato': l}},
        for (final s in sezioni)
          if (s.scelta)
            {
              'soggetto': {'tipo': 'sezione', 'nome': s.nome, 'da': [...s.da, z], 'a': [...s.a, z], 'profondita': fondo, 'altezza': null},
            },
      ],
      'formato': formato,
      'scala': scala == null ? null : int.parse(scala!),
      'dividi': dividi,
      'sovrapposizione': sovrapposizione,
      'numero': numero.trim().isEmpty ? null : numero.trim(),
      'cartiglio': cartiglio == 'aura' ? null : cartiglio,
      'nascoste': nascoste,
      'cornice': cornice,
    };
  }
}

class _ModuloGenera extends StatefulWidget {
  const _ModuloGenera(this.g);

  final _Generazione g;

  @override
  State<_ModuloGenera> createState() => _ModuloGeneraState();
}

class _ModuloGeneraState extends State<_ModuloGenera> {
  late Future<List<Riga>> _modelli = _leggi();
  Map<String, String> _cartigli = const {'aura': 'Cartiglio di AURA'};
  String? _errorePiani;
  bool _legge = false;
  int _giro = 0;

  _Generazione get g => widget.g;

  Future<List<Riga>> _leggi() async {
    final api = apiDi(context);
    final m = await ApiBim(api).modelli('${g.serie['sede_id']}');
    final c = elencoDi(await api.get('$percorsoTavole/cartigli'));
    if (mounted) setState(() => _cartigli = {for (final x in c) '${x['id']}': testoDi(x['nome'])});
    return m;
  }

  /// I piani e l'ingombro dei modelli scelti, letti insieme.
  Future<void> _leggiPiani() async {
    final giro = ++_giro;
    setState(() {
      _errorePiani = null;
      _legge = g.versioni.isNotEmpty;
      g.piani = const [];
      g.pianiScelti.clear();
      g.sezioni.clear();
      g.riquadro = null;
    });
    if (g.versioni.isEmpty) return;
    try {
      final r = oggettoDi(await apiDi(context).get('$percorsoTavole/piani', query: {'versioni': g.versioni.join(',')}));
      if (!mounted || giro != _giro) return;
      setState(() {
        _legge = false;
        g.piani = elencoDi(r['piani']);
        g.pianiScelti.addAll([for (var i = 0; i < g.piani.length; i++) i]);
        final b = [for (final x in vociDi(r['riquadro'])) if (x is num) x.toDouble()];
        if (b.length != 6) return;
        g.riquadro = b;
        double due(double x) => (x * 100).roundToDouble() / 100;
        final cx = due((b[0] + b[3]) / 2), cy = due((b[1] + b[4]) / 2);
        final (sx, dx, giu, su) = (due(b[0] - 1), due(b[3] + 1), due(b[1] - 1), due(b[4] + 1));
        g.sezioni.addAll([_Sezione('A-A', [sx, cy], [dx, cy]), _Sezione('B-B', [cx, giu], [cx, su])]);
      });
    } catch (e) {
      if (mounted && giro == _giro) {
        setState(() {
          _legge = false;
          _errorePiani = '$e';
        });
      }
    }
  }

  Widget _numero(String etichetta, double valore, ValueChanged<double> su, {double larghezza = 110, Key? chiave}) => SizedBox(
        width: larghezza,
        child: TextFormField(
          key: chiave,
          initialValue: '$valore'.replaceAll('.', ',').replaceAll(RegExp(r',0$'), ''),
          keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
          decoration: InputDecoration(labelText: etichetta, isDense: true),
          onChanged: (v) {
            final n = double.tryParse(v.replaceAll(',', '.'));
            if (n != null && n.isFinite) su(n);
          },
        ),
      );

  Widget _casella(String chiave, String testo, bool v, ValueChanged<bool> su, [String? sotto]) => CheckboxListTile(
        key: ValueKey(chiave),
        contentPadding: EdgeInsets.zero,
        dense: true,
        controlAffinity: ListTileControlAffinity.leading,
        value: v,
        title: Text(testo),
        subtitle: sotto == null ? null : Text(sotto),
        onChanged: (x) => setState(() => su(x ?? false)),
      );

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    Widget titolo(String t) => Padding(padding: const EdgeInsets.only(top: 12, bottom: 4), child: Text(t, style: tema.textTheme.titleSmall));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Modelli da disegnare insieme', style: tema.textTheme.titleSmall),
      SizedBox(
        height: 150,
        child: Caricamento<List<Riga>>(
          future: _modelli,
          riprova: () => setState(() {
            _modelli = _leggi();
          }),
          builder: (context, modelli) {
            final pronti = [
              for (final m in modelli)
                if (versioniDi(m).where((v) => v['stato'] == 'pronto').firstOrNull case final v?) (m, v),
            ];
            if (pronti.isEmpty) return const Center(child: Text('La sede non ha modelli pronti: caricarli dalla scheda Modelli.'));
            return ListView(children: [
              for (final (m, v) in pronti)
                _casella('genera-modello-${m['id']}', testoDi(m['titolo']), g.versioni.contains('${v['id']}'), (x) {
                  x ? g.versioni.add('${v['id']}') : g.versioni.remove('${v['id']}');
                  _leggiPiani();
                }, '${disciplineBim[m['disciplina']] ?? ''} · versione ${v['numero']}'),
            ]);
          },
        ),
      ),
      if (_legge) const LinearProgressIndicator(semanticsLabel: 'Leggo i piani'),
      if (_errorePiani != null) Text('Piani non letti: $_errorePiani', style: TextStyle(color: tema.colorScheme.error)),
      if (g.versioni.isNotEmpty && !_legge) ...[
        titolo('Piante'),
        if (g.piani.isEmpty) const Text('Nei modelli scelti non ci sono piani con una quota.'),
        for (final (i, p) in g.piani.indexed)
          _casella('genera-piano-$i', '${testoDi(p['nome'])} (quota ${testoDi(p['quota']).replaceAll('.', ',')} m)', g.pianiScelti.contains(i),
              (x) => x ? g.pianiScelti.add(i) : g.pianiScelti.remove(i)),
        if (g.piani.isNotEmpty) const SizedBox(height: 8),
        if (g.piani.isNotEmpty) _numero('Taglio a (m dal piano)', g.taglio, (v) => g.taglio = v, larghezza: 180),
        titolo('Prospetti'),
        Wrap(spacing: 8, children: [
          for (final e in _prospetti.entries)
            FilterChip(
              key: ValueKey('genera-prospetto-${e.key}'),
              label: Text(e.value),
              selected: g.prospetti.contains(e.key),
              onSelected: (v) => setState(() => v ? g.prospetti.add(e.key) : g.prospetti.remove(e.key)),
            ),
        ]),
        titolo('Sezioni verticali'),
        for (final (i, s) in g.sezioni.indexed) ...[
          _casella('genera-sezione-$i', 'Sezione ${s.nome}', s.scelta, (x) => s.scelta = x,
              i < 2 ? (i == 0 ? 'A metà edificio, guardata come il prospetto fronte' : 'A metà edificio, guardata come il prospetto destro') : null),
          if (s.scelta)
            Padding(
              padding: const EdgeInsets.only(left: 40, bottom: 8),
              child: Wrap(spacing: 8, runSpacing: 8, children: [
                SizedBox(
                  width: 90,
                  child: TextFormField(
                    initialValue: s.nome,
                    maxLength: 20,
                    decoration: const InputDecoration(labelText: 'Nome', isDense: true, counterText: ''),
                    onChanged: (v) => s.nome = v,
                  ),
                ),
                _numero('Da x (m)', s.da[0], (v) => s.da[0] = v, larghezza: 90, chiave: ValueKey('sez-$i-dx-${s.da.hashCode}')),
                _numero('Da y (m)', s.da[1], (v) => s.da[1] = v, larghezza: 90, chiave: ValueKey('sez-$i-dy-${s.da.hashCode}')),
                _numero('A x (m)', s.a[0], (v) => s.a[0] = v, larghezza: 90, chiave: ValueKey('sez-$i-ax-${s.a.hashCode}')),
                _numero('A y (m)', s.a[1], (v) => s.a[1] = v, larghezza: 90, chiave: ValueKey('sez-$i-ay-${s.a.hashCode}')),
                TextButton(
                  onPressed: () => setState(() {
                    final da = s.da;
                    s.da = s.a;
                    s.a = da;
                  }),
                  child: const Text('Guarda dall\'altra parte'),
                ),
              ]),
            ),
        ],
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton.icon(
            onPressed: g.riquadro == null
                ? null
                : () => setState(() {
                      final b = g.riquadro!;
                      final n = String.fromCharCode(65 + g.sezioni.length % 26);
                      g.sezioni.add(_Sezione('$n-$n', [b[0] - 1, b[1]], [b[3] + 1, b[1]], scelta: true));
                    }),
            icon: const Icon(Icons.add, size: 18),
            label: const Text('Altra sezione'),
          ),
        ),
        titolo('Impaginazione'),
        Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SceltaBim(
            etichetta: 'Formato',
            valore: g.formato,
            tutti: 'Il più piccolo che basta',
            voci: formatiCarta,
            larghezza: 210,
            onCambia: (v) => setState(() => g.formato = v),
          ),
          SceltaBim(
            etichetta: 'Scala',
            valore: g.scala,
            tutti: 'La più grande che ci sta',
            voci: {for (final s in _scale) s: '1:$s'},
            larghezza: 210,
            onCambia: (v) => setState(() => g.scala = v),
          ),
          SceltaBim(etichetta: 'Cartiglio', valore: g.cartiglio, voci: _cartigli, larghezza: 220, onCambia: (v) => setState(() => g.cartiglio = v ?? 'aura')),
          SizedBox(
            width: 210,
            child: TextFormField(
              key: const ValueKey('genera-numero'),
              initialValue: g.numero,
              maxLength: 40,
              decoration: const InputDecoration(labelText: 'Primo numero', hintText: 'A-101', floatingLabelBehavior: FloatingLabelBehavior.always, isDense: true, counterText: ''),
              onChanged: (v) => g.numero = v,
            ),
          ),
        ]),
        if (g.scala != null)
          _casella('genera-dividi', 'Se un disegno non ci sta, dividilo in più fogli', g.dividi, (x) => g.dividi = x,
              'Con una striscia in comune e un quadro d\'unione. Altrimenti si dice che cosa non ci sta e la tavola non si crea.'),
        if (g.dividi && g.scala != null) _numero('Striscia in comune (mm)', g.sovrapposizione, (v) => g.sovrapposizione = v.clamp(0, 100).toDouble(), larghezza: 200),
        _casella('genera-nascoste', 'Con le linee nascoste', g.nascoste, (x) => g.nascoste = x),
        _casella('genera-cornice', 'Con la cornice intorno al disegno', g.cornice, (x) => g.cornice = x),
      ],
    ]);
  }
}
