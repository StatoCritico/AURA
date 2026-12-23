import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:intl/intl.dart' show DateFormat, NumberFormat;

/// Un punto del grafico: inizio dell'intervallo (ora locale, com'è scritta dal server) e valore, null se manca.
class PuntoCurva {
  const PuntoCurva(this.inizio, this.valore, {this.solare = false});

  /// Dalla risposta di `/curve/serie`: `["2026-10-25T02:00+01:00", 1.5]` (o solo la data, un punto al giorno).
  factory PuntoCurva.da(List<dynamic> v) {
    final t = v[0] as String;
    return PuntoCurva(DateTime.parse(t.length > 16 ? t.substring(0, 16) : t), (v[1] as num?)?.toDouble(),
        solare: t.endsWith('+01:00'));
  }

  final DateTime inizio;
  final double? valore;

  /// Ora solare: distingue le due ore 02 del cambio dell'ora di ottobre.
  final bool solare;
}

final _numero = NumberFormat('#,##0.##', 'it');
String numeroIt(num? v) => v == null ? '–' : _numero.format(v);

/// Passo «tondo» (1, 2, 5 × 10ⁿ) per circa [tacche] tacche fino a [massimo].
double passoTondo(double massimo, [int tacche = 5]) {
  if (massimo <= 0) return 1;
  final grezzo = massimo / tacche;
  final base = math.pow(10, (math.log(grezzo) / math.ln10).floor()).toDouble();
  final m = grezzo / base;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * base;
}

/// Curva di carico: linea (quarti d'ora e ore) o barre (giorni), un solo asse da zero. Le misure mancanti sono buchi
/// segnati in grigio, mai zeri. Al passaggio del mouse, mirino e valore dell'intervallo.
class GraficoCurva extends StatefulWidget {
  const GraficoCurva({super.key, required this.punti, required this.passo, required this.unita});

  final List<PuntoCurva> punti;
  final String passo; // quarto | ora | giorno
  final String unita;

  @override
  State<GraficoCurva> createState() => _GraficoCurvaState();
}

class _GraficoCurvaState extends State<GraficoCurva> {
  static const _sinistra = 56.0, _destra = 12.0, _alto = 26.0, _basso = 28.0;
  int? _indice;

  void _sopra(Offset p, double larghezza) {
    final n = widget.punti.length;
    final x = (p.dx - _sinistra) / (larghezza - _sinistra - _destra);
    final i = x < 0 || x > 1 || n == 0 ? null : (x * n).floor().clamp(0, n - 1);
    if (i != _indice) setState(() => _indice = i);
  }

  String _descrivi(PuntoCurva p) {
    final giorno = DateFormat('EEE d MMM yyyy', 'it').format(p.inizio);
    if (widget.passo == 'giorno') return '$giorno\n${p.valore == null ? 'dati mancanti' : '${numeroIt(p.valore)} ${widget.unita}'}';
    final minuti = widget.passo == 'ora' ? 60 : 15;
    final ora = DateFormat('HH:mm');
    final fine = p.inizio.add(Duration(minutes: minuti));
    final doppia = p.inizio.month == 10 && p.inizio.hour == 2 && p.solare && p.inizio.day > 24 && p.inizio.weekday == 7;
    final kw = widget.unita == 'kWh' ? 'kW' : 'kvar';
    return '$giorno, ${ora.format(p.inizio)}–${ora.format(fine)}${doppia ? ' (seconda, ora solare)' : ''}\n'
        '${p.valore == null ? 'dati mancanti' : '${numeroIt(p.valore)} ${widget.unita} · ${numeroIt(p.valore! * 60 / minuti)} $kw medi'}';
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final validi = [for (final p in widget.punti) if (p.valore != null) p.valore!];
    final massimo = validi.isEmpty ? 0.0 : validi.reduce(math.max);
    return Semantics(
      label: 'Grafico: ${widget.punti.length} intervalli, ${widget.punti.length - validi.length} mancanti, '
          'massimo ${numeroIt(massimo)} ${widget.unita}',
      child: LayoutBuilder(builder: (context, v) {
        final i = _indice;
        final x = i == null
            ? 0.0
            : _sinistra + (i + 0.5) / widget.punti.length * (v.maxWidth - _sinistra - _destra);
        return MouseRegion(
          onHover: (e) => _sopra(e.localPosition, v.maxWidth),
          onExit: (_) => setState(() => _indice = null),
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTapDown: (d) => _sopra(d.localPosition, v.maxWidth),
            child: Stack(children: [
              Positioned.fill(
                child: CustomPaint(
                  key: const ValueKey('grafico-curva'),
                  painter: _Pittore(widget.punti, widget.passo, widget.unita, massimo, tema, i),
                ),
              ),
              if (i != null && i < widget.punti.length)
                Positioned(
                  top: 4,
                  left: x < v.maxWidth / 2 ? x + 10 : null,
                  right: x < v.maxWidth / 2 ? null : v.maxWidth - x + 10,
                  child: IgnorePointer(
                    child: Material(
                      elevation: 2,
                      borderRadius: BorderRadius.circular(6),
                      color: tema.colorScheme.surface,
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                        child: Text(_descrivi(widget.punti[i]), style: tema.textTheme.bodySmall),
                      ),
                    ),
                  ),
                ),
            ]),
          ),
        );
      }),
    );
  }
}

class _Pittore extends CustomPainter {
  _Pittore(this.punti, this.passo, this.unita, this.massimo, this.tema, this.indice);

  final List<PuntoCurva> punti;
  final String passo, unita;
  final double massimo;
  final ThemeData tema;
  final int? indice;

  void _testo(Canvas c, String t, Offset p, {bool destra = false, bool centro = false, bool sotto = false}) {
    final d = TextPainter(
      text: TextSpan(text: t, style: tema.textTheme.labelSmall?.copyWith(color: tema.colorScheme.onSurfaceVariant)),
      textDirection: TextDirection.ltr,
    )..layout();
    d.paint(c, Offset(p.dx - (destra ? d.width : centro ? d.width / 2 : 0), p.dy - (sotto ? 0 : d.height / 2)));
  }

  @override
  void paint(Canvas c, Size s) {
    final area = Rect.fromLTRB(_GraficoCurvaState._sinistra, _GraficoCurvaState._alto, s.width - _GraficoCurvaState._destra,
        s.height - _GraficoCurvaState._basso);
    if (punti.isEmpty || area.width <= 0 || area.height <= 0) return;
    final p = passoTondo(massimo);
    final cima = massimo <= 0 ? p : (massimo / p).ceil() * p;
    final griglia = Paint()
      ..color = tema.colorScheme.outlineVariant
      ..strokeWidth = 1;
    double y(double v) => area.bottom - v / cima * area.height;
    double x(num i) => area.left + i / punti.length * area.width;
    for (var v = 0.0; v <= cima + p / 1000; v += p) {
      c.drawLine(Offset(area.left, y(v)), Offset(area.right, y(v)), griglia);
      _testo(c, numeroIt(v), Offset(area.left - 6, y(v)), destra: true);
    }
    _testo(c, unita, Offset(area.left - 6, 7), destra: true);

    // buchi: fascia grigia su tutta l'altezza
    final buco = Paint()..color = tema.colorScheme.onSurface.withValues(alpha: 0.08);
    for (var i = 0; i < punti.length; i++) {
      if (punti[i].valore != null) continue;
      final da = i;
      while (i + 1 < punti.length && punti[i + 1].valore == null) {
        i++;
      }
      c.drawRect(Rect.fromLTRB(x(da), area.top, x(i + 1), area.bottom), buco);
    }

    // etichette del tempo: ogni 3 ore in un giorno, altrimenti i giorni (o i mesi) che ci stanno
    final unGiorno = punti.first.inizio.day == punti.last.inizio.day && punti.length <= 100 && passo != 'giorno';
    var ultimaX = -1e9;
    for (var i = 0; i < punti.length; i++) {
      final t = punti[i].inizio;
      final String? e;
      if (unGiorno) {
        e = t.minute == 0 && t.hour % 3 == 0 ? DateFormat('HH:mm').format(t) : null;
      } else if (passo == 'giorno' && punti.length > 62) {
        e = t.day == 1 ? DateFormat('MMM', 'it').format(t) : null;
      } else {
        e = t.hour == 0 && t.minute == 0 ? DateFormat('d/M').format(t) : null;
      }
      if (e == null || x(i) - ultimaX < 40) continue;
      ultimaX = x(i);
      c.drawLine(Offset(x(i), area.bottom), Offset(x(i), area.bottom + 4), griglia);
      _testo(c, e, Offset(x(i), area.bottom + 8), centro: i > 0, sotto: true);
    }

    final colore = tema.colorScheme.primary;
    if (passo == 'giorno') {
      final largo = area.width / punti.length;
      final barra = Paint()..color = colore;
      for (var i = 0; i < punti.length; i++) {
        final v = punti[i].valore;
        if (v == null || v <= 0) continue;
        final spazio = largo > 6 ? 1.0 : 0.0;
        c.drawRRect(
          RRect.fromRectAndCorners(Rect.fromLTRB(x(i) + spazio, y(v), x(i + 1) - spazio, area.bottom),
              topLeft: Radius.circular(math.min(4, largo / 4)), topRight: Radius.circular(math.min(4, largo / 4))),
          barra,
        );
      }
    } else {
      final linea = Path();
      var staccata = true;
      for (var i = 0; i < punti.length; i++) {
        final v = punti[i].valore;
        if (v == null) {
          staccata = true;
          continue;
        }
        // a gradini: il valore vale per tutto l'intervallo
        staccata ? linea.moveTo(x(i), y(v)) : linea.lineTo(x(i), y(v));
        linea.lineTo(x(i + 1), y(v));
        staccata = false;
      }
      c.drawPath(
        linea,
        Paint()
          ..color = colore
          ..style = PaintingStyle.stroke
          ..strokeJoin = StrokeJoin.round
          ..strokeWidth = 2,
      );
    }
    final i = indice;
    if (i != null && i < punti.length) {
      final cx = x(i + 0.5);
      c.drawLine(Offset(cx, area.top), Offset(cx, area.bottom), Paint()..color = tema.colorScheme.onSurfaceVariant);
      final v = punti[i].valore;
      if (v != null) {
        c.drawCircle(Offset(cx, y(v)), 6, Paint()..color = tema.colorScheme.surface);
        c.drawCircle(Offset(cx, y(v)), 4, Paint()..color = colore);
      }
    }
  }

  @override
  bool shouldRepaint(_Pittore v) => v.punti != punti || v.indice != indice || v.tema != tema || v.passo != passo;
}
