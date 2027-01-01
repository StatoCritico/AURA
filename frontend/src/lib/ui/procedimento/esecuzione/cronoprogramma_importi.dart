import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../api/api_client.dart';
import '../../comune/tabella_lettura.dart';
import '../../comuni.dart';
import '../../contabilita/comune.dart' show euro, giorno;
import '../../contabilita/lavori_comune.dart' show CasellaNumero, numeroONull, perCasella;
import '../../scarica_tabella.dart' show ScaricaTabella;
import '../procedimento_api.dart' show Avvisi;
import 'cronoprogramma.dart' show Mappa, baseCronoprogramma;

num _n(Object? v) => num.tryParse('${v ?? ''}') ?? 0;

/// Curva degli importi previsti contro i SAL e piano dei pagamenti di una versione.
class ImportiCronoprogramma extends StatefulWidget {
  const ImportiCronoprogramma({super.key, required this.versione, required this.contratto});

  final String versione, contratto;

  @override
  State<ImportiCronoprogramma> createState() => _ImportiCronoprogrammaState();
}

class _ImportiCronoprogrammaState extends State<ImportiCronoprogramma> {
  final _giorni = TextEditingController(), _iva = TextEditingController(), _anticipazione = TextEditingController();
  Mappa? _d;
  Object? _errore;
  bool _anni = true;

  @override
  void initState() {
    super.initState();
    _leggi(prima: true);
  }

  @override
  void dispose() {
    _giorni.dispose();
    _iva.dispose();
    _anticipazione.dispose();
    super.dispose();
  }

  Future<void> _leggi({bool prima = false}) async {
    try {
      final r = await context.read<ApiClient>().get('$baseCronoprogramma/versioni/${widget.versione}/economia',
          query: prima ? null : {'giorni': numeroONull(_giorni) ?? '', 'iva': numeroONull(_iva) ?? '', 'anticipazione': numeroONull(_anticipazione) ?? ''}) as Mappa;
      if (!mounted) return;
      final p = r['parametri'] as Map;
      setState(() {
        _d = r;
        _errore = null;
        _giorni.text = '${p['giorni']}';
        _iva.text = perCasella(p['iva']);
        _anticipazione.text = perCasella(p['anticipazione']);
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _d, testi = Theme.of(context).textTheme;
    if (d == null) {
      return Padding(
        padding: const EdgeInsets.all(24),
        child: Center(
          child: _errore == null
              ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')
              : Column(children: [Text('$_errore'), TextButton(onPressed: () => _leggi(prima: true), child: const Text('Riprova'))]),
        ),
      );
    }
    final curva = (d['curva'] as List).cast<Mappa>(), sal = (d['sal'] as List).cast<Mappa>(), s = d['scostamento'] as Mappa?;
    final righe = (d[_anni ? 'anni' : 'mesi'] as List).cast<Mappa>();
    final conIva = (d['parametri'] as Map)['iva'] != null;
    String periodo(Mappa r) => _anni ? '${r['anno']}' : '${'${r['mese']}'.substring(5)}/${'${r['mese']}'.substring(0, 4)}';
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Avvisi(d['avvisi'] as List),
      Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (s != null) ...[
            Text('${s['messaggio']}', style: testi.titleMedium),
            Text('Al ${giorno(s['data'])}: previsti ${euro(s['previsto'])} €, eseguiti ${euro(s['eseguito'])} € secondo l\'ultimo SAL, differenza ${euro(s['euro'])} €.'),
          ] else if (sal.isEmpty)
            const Text('Il contratto non ha ancora SAL con data e importo: quando ci sono, qui si vede se i lavori sono in anticipo o in ritardo. Si registrano in Contabilità → Computi e SAL.'),
          if (curva.isNotEmpty) ...[
            const SizedBox(height: 12),
            Wrap(spacing: 16, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text('Importi previsti ed eseguiti', style: testi.titleSmall),
              const _Voce(eseguito: false, testo: 'Previsti'),
              if (sal.isNotEmpty) const _Voce(eseguito: true, testo: 'SAL registrati'),
              ScaricaTabella(
                titolo: 'Curva degli importi ${widget.contratto}',
                intestazioni: const ['Data', 'Previsto cumulato', 'SAL', 'Eseguito cumulato'],
                righe: () => [
                  for (final p in curva) [p['data'], _n(p['importo']), null, null],
                  for (final p in sal) [p['data'], null, p['numero'], _n(p['importo'])],
                ],
              ),
            ]),
            SizedBox(
              height: 260,
              child: Semantics(
                label: 'Curva degli importi: si arriva a ${euro(curva.last['importo'])} euro il ${giorno(curva.last['data'])}. I valori si scaricano in tabella.',
                child: CustomPaint(size: Size.infinite, painter: _Curva(curva, sal, Theme.of(context).colorScheme, testi.bodySmall ?? const TextStyle(fontSize: 12))),
              ),
            ),
          ],
          const SizedBox(height: 16),
          Text('Pagamenti previsti', style: testi.titleSmall),
          Text('I lavori di un mese si pagano dopo la fine del mese, passati i giorni indicati; l\'anticipazione entro 15 giorni dall\'inizio, e si recupera in proporzione ai lavori '
              '(${d['riferimento']}). Senza ritenute, penali e revisione dei prezzi. Importi in euro, ${conIva ? 'IVA a parte' : 'IVA esclusa'}.', style: testi.bodySmall),
          const SizedBox(height: 10),
          Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            CasellaNumero(_giorni, 'Pagamento dopo', suffisso: 'giorni', larghezza: 160),
            CasellaNumero(_iva, 'IVA', suffisso: '%', larghezza: 100),
            CasellaNumero(_anticipazione, 'Anticipazione', suffisso: '%', larghezza: 130),
            OutlinedButton(onPressed: _leggi, child: const Text('Ricalcola')),
            SegmentedButton<bool>(
              showSelectedIcon: false,
              segments: const [ButtonSegment(value: true, label: Text('Per anno')), ButtonSegment(value: false, label: Text('Per mese'))],
              selected: {_anni},
              onSelectionChanged: (v) => setState(() => _anni = v.first),
            ),
            ScaricaTabella.mappe(titolo: 'Pagamenti previsti ${widget.contratto} per ${_anni ? 'anno' : 'mese'}', elenco: righe, colonne: {
              if (_anni) 'Anno': 'anno' else 'Mese': 'mese',
              'Lavori previsti': (r) => _n(r['lavori']),
              'Pagamenti previsti': (r) => _n(r['pagamento']),
              if (conIva) 'IVA': (r) => _n(r['iva']),
              if (conIva) 'Totale con IVA': (r) => _n(r['totale']),
              'Certificati emessi': (r) => r['certificato'] == null ? null : _n(r['certificato']),
            }),
          ]),
          if (_errore != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
          const SizedBox(height: 8),
          if (righe.isEmpty)
            const Text('Per vedere i pagamenti servono attività con giorni e importo.')
          else
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: TabellaLettura(DataTable(
                columnSpacing: 24,
                dataRowMinHeight: 32,
                dataRowMaxHeight: 38,
                columns: [
                  DataColumn(label: Text(_anni ? 'Anno' : 'Mese')),
                  const DataColumn(numeric: true, label: Text('Lavori previsti')),
                  const DataColumn(numeric: true, label: Text('Pagamenti previsti')),
                  if (conIva) const DataColumn(numeric: true, label: Text('IVA')),
                  if (conIva) const DataColumn(numeric: true, label: Text('Totale con IVA')),
                  const DataColumn(numeric: true, label: Text('Certificati emessi')),
                ],
                rows: [
                  for (final r in righe)
                    DataRow(cells: [
                      DataCell(Text(periodo(r))),
                      for (final k in ['lavori', 'pagamento', if (conIva) ...['iva', 'totale'], 'certificato']) DataCell(Text(euro(r[k]))),
                    ]),
                ],
              )),
            ),
        ]),
      ),
    ]);
  }
}

class _Voce extends StatelessWidget {
  const _Voce({required this.eseguito, required this.testo});

  final bool eseguito;
  final String testo;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Container(width: eseguito ? 9 : 16, height: eseguito ? 9 : 3, decoration: BoxDecoration(color: eseguito ? c.tertiary : c.primary, shape: eseguito ? BoxShape.circle : BoxShape.rectangle)),
      const SizedBox(width: 5),
      Text(testo, style: Theme.of(context).textTheme.bodySmall),
    ]);
  }
}

/// Cumulata prevista (linea) e SAL (punti uniti da una linea), sullo stesso asse degli importi.
class _Curva extends CustomPainter {
  _Curva(this.curva, this.sal, this.colori, this.stile);

  final List<Mappa> curva, sal;
  final ColorScheme colori;
  final TextStyle stile;

  static int _g(Object? d) => DateTime.parse('${d}T00:00:00Z').millisecondsSinceEpoch ~/ 86400000;

  /// Un passo «tondo» per quattro o cinque righe.
  static double _passo(double massimo) {
    final base = math.pow(10, (math.log(massimo / 4) / math.ln10).floor()).toDouble();
    for (final k in [1, 2, 2.5, 5, 10]) {
      if (massimo / (base * k) <= 5) return base * k;
    }
    return base * 10;
  }

  void _testo(Canvas c, String t, Offset dove, {bool destra = false, bool centro = false, Color? colore}) {
    final p = TextPainter(text: TextSpan(text: t, style: stile.copyWith(color: colore ?? colori.onSurfaceVariant)), textDirection: TextDirection.ltr)..layout();
    p.paint(c, dove.translate(destra ? -p.width : (centro ? -p.width / 2 : 0), 0));
    p.dispose();
  }

  @override
  void paint(Canvas canvas, Size size) {
    final massimo = [...curva, ...sal].map((p) => _n(p['importo']).toDouble()).fold(1.0, math.max);
    final dal = [...curva, ...sal].map((p) => _g(p['data'])).reduce(math.min), al = [...curva, ...sal].map((p) => _g(p['data'])).reduce(math.max);
    const sotto = 24.0, sopra = 10.0, destra = 12.0;
    final sinistra = size.width < 450 ? 52.0 : 70.0;
    final passo = _passo(massimo), tetto = math.max(massimo, passo) * 1.04;
    Offset punto(Mappa p) => Offset(sinistra + (size.width - sinistra - destra) * (_g(p['data']) - dal) / math.max(1, al - dal),
        size.height - sotto - (size.height - sotto - sopra) * _n(p['importo']) / tetto);
    final griglia = Paint()..color = colori.outlineVariant;
    for (var v = 0.0; v <= tetto; v += passo) {
      final y = size.height - sotto - (size.height - sotto - sopra) * v / tetto;
      canvas.drawLine(Offset(sinistra, y), Offset(size.width - destra, y), griglia);
      final etichetta = passo >= 1000000 ? '${(v / 1000000).toStringAsFixed(passo % 1000000 == 0 ? 0 : 1).replaceAll('.', ',')} M€' : (passo >= 1000 ? '${euro(v / 1000, decimali: passo % 1000 == 0 ? 0 : 1)} k€' : '${euro(v, decimali: 0)} €');
      _testo(canvas, etichetta, Offset(sinistra - 5, y - 8), destra: true);
    }
    final quante = size.width < 450 ? 2 : 5;
    for (var i = 0; i <= quante; i++) {
      final g = dal + (al - dal) * i ~/ quante;
      final d = DateTime.fromMillisecondsSinceEpoch(g * 86400000, isUtc: true);
      final x = sinistra + (size.width - sinistra - destra) * (g - dal) / math.max(1, al - dal);
      _testo(canvas, giorno(isoData(d)), Offset(i == 0 ? x : (i == quante ? size.width : x), size.height - sotto + 5), centro: i > 0 && i < quante, destra: i == quante);
    }
    void linea(List<Mappa> punti, Color colore, double spessore) {
      final p = Path();
      for (final (i, x) in punti.indexed) {
        i == 0 ? p.moveTo(punto(x).dx, punto(x).dy) : p.lineTo(punto(x).dx, punto(x).dy);
      }
      canvas.drawPath(p, Paint()
        ..color = colore
        ..style = PaintingStyle.stroke
        ..strokeWidth = spessore
        ..strokeJoin = StrokeJoin.round);
    }

    linea(curva, colori.primary, 2.5);
    if (sal.isEmpty) return;
    linea(sal, colori.tertiary, 1.5);
    for (final p in sal) {
      canvas.drawCircle(punto(p), 6, Paint()..color = colori.surface);
      canvas.drawCircle(punto(p), 4.5, Paint()..color = colori.tertiary);
    }
    final u = punto(sal.last);
    _testo(canvas, 'SAL ${sal.last['numero']}', u.translate(u.dx > size.width - 70 ? -10 : 10, 4), destra: u.dx > size.width - 70, colore: colori.tertiary);
  }

  @override
  bool shouldRepaint(_Curva v) => !identical(v.curva, curva) || !identical(v.sal, sal) || v.colori != colori || v.stile != stile;
}
