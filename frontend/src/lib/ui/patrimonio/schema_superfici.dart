import 'dart:math' as math;

import 'package:flutter/material.dart';

/// Lo schema delle superfici di una sede (28/12/2026): un edificio in sezione nel suo lotto, con un numero per ogni voce di
/// common/patrimonio/superfici.py. Le voci che non si sovrappongono sono sempre colorate; le altre (catastale, usi…) si
/// accendono scegliendole, qui o nell'elenco accanto.
///
/// Le misure sono in uno spazio di 660 × 400, che si adatta alla larghezza.

/// Una voce sul disegno: colore, zone, punto del numero. [sempre]: colorata anche quando non è scelta.
class ZonaSchema {
  const ZonaSchema(this.colore, this.zone, this.numero, {this.sempre = false, this.contorno = false});

  final Color colore;
  final List<Rect> zone;
  final Offset numero;
  final bool sempre;

  /// Solo un contorno tratteggiato: la zona ne contiene altre.
  final bool contorno;
}

const _muro = 7.0;
// piani dell'edificio principale: terra e primo larghi, secondo arretrato (accanto c'è la terrazza), seminterrato
const _terra = Rect.fromLTRB(210, 240, 430, 300);
const _primo = Rect.fromLTRB(210, 180, 430, 240);
const _secondo = Rect.fromLTRB(210, 120, 350, 180);
const _sotto = Rect.fromLTRB(210, 300, 350, 345);
const _padiglione = Rect.fromLTRB(505, 235, 585, 300);

Rect _dentro(Rect r) => r.deflate(_muro / 2 + 1);

const zoneSchema = <String, ZonaSchema>{
  'interna': ZonaSchema(Color(0xFF3F83C8), [_terra, _primo, _secondo, _sotto], Offset(262, 210), sempre: true),
  'lorda': ZonaSchema(Color(0xFF1B365D), [_terra, _primo, _secondo, _sotto], Offset(210, 160), sempre: true),
  'padiglioni_interna': ZonaSchema(Color(0xFF148A88), [_padiglione], Offset(545, 268), sempre: true),
  'padiglioni_lorda': ZonaSchema(Color(0xFF0B5553), [_padiglione], Offset(505, 247), sempre: true),
  'scoperta': ZonaSchema(Color(0xFFE08A1E), [Rect.fromLTRB(350, 170, 430, 180), Rect.fromLTRB(182, 232, 210, 240)], Offset(392, 152), sempre: true),
  'pavimentata': ZonaSchema(Color(0xFF7B818B), [Rect.fromLTRB(430, 300, 505, 309), Rect.fromLTRB(585, 300, 640, 309)], Offset(468, 322), sempre: true),
  'verde': ZonaSchema(Color(0xFF4F9A4A), [Rect.fromLTRB(20, 300, 210, 309)], Offset(112, 322), sempre: true),
  'terreno': ZonaSchema(Color(0xFF8A5A33), [Rect.fromLTRB(20, 360, 640, 368)], Offset(330, 382), sempre: true),
  'catastale': ZonaSchema(Color(0xFF7A3FA0), [Rect.fromLTRB(178, 112, 436, 351)], Offset(436, 128), contorno: true),
  'utile_energia': ZonaSchema(Color(0xFFC2410C), [_primo, _secondo], Offset(320, 150)),
  'antincendio': ZonaSchema(Color(0xFFB3261E), [_terra, _primo, _secondo, _sotto], Offset(245, 325)),
  'compartimento': ZonaSchema(Color(0xFFD6336C), [_primo], Offset(375, 210)),
  'locata_attiva': ZonaSchema(Color(0xFF9A7B00), [Rect.fromLTRB(325, 240, 430, 300)], Offset(395, 270)),
  'locata_passiva': ZonaSchema(Color(0xFF5B5BD6), [_padiglione], Offset(585, 285)),
};

class SchemaSuperfici extends StatelessWidget {
  const SchemaSuperfici({super.key, required this.voci, required this.scelta, required this.onScelta});

  /// Le chiavi presenti, nell'ordine dei numeri (il primo è 1).
  final List<String> voci;
  final String? scelta;
  final ValueChanged<String?> onScelta;

  static const misura = Size(660, 400);

  /// La voce sotto il punto: prima i numeri, poi le zone sempre colorate.
  String? _sotto(Offset p) {
    for (final v in voci) {
      if ((zoneSchema[v]!.numero - p).distance < 15) return v;
    }
    for (final v in const ['scoperta', 'pavimentata', 'verde', 'terreno', 'padiglioni_interna', 'interna']) {
      if (voci.contains(v) && zoneSchema[v]!.zone.any((z) => z.inflate(3).contains(p))) return v;
    }
    return null;
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(builder: (context, spazio) {
        final scala = math.min(1.35, spazio.maxWidth / misura.width);
        return Semantics(
          label: 'Schema di un edificio in sezione nel suo lotto, con un numero per ogni superficie dell\'elenco',
          image: true,
          child: MouseRegion(
            cursor: SystemMouseCursors.click,
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTapUp: (d) {
                final v = _sotto(d.localPosition / scala);
                onScelta(v == scelta ? null : v);
              },
              child: CustomPaint(
                size: misura * scala,
                painter: _Disegno(voci, scelta, scala, Theme.of(context)),
              ),
            ),
          ),
        );
      });
}

class _Disegno extends CustomPainter {
  const _Disegno(this.voci, this.scelta, this.scala, this.tema);

  final List<String> voci;
  final String? scelta;
  final double scala;
  final ThemeData tema;

  bool get _scuro => tema.brightness == Brightness.dark;

  /// Con una voce scelta le altre si schiariscono.
  Color _tono(String v) {
    final c = zoneSchema[v]!.colore;
    if (!voci.contains(v)) return tema.colorScheme.outlineVariant;
    return scelta == null || scelta == v ? c : Color.lerp(c, tema.colorScheme.surface, 0.78)!;
  }

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(scala);
    final riga = Paint()
      ..color = tema.colorScheme.outline
      ..strokeWidth = 1.2
      ..style = PaintingStyle.stroke;
    Paint pieno(Color c) => Paint()..color = c;

    // terreno sotto il lotto
    canvas.drawRect(const Rect.fromLTRB(20, 309, 640, 356), pieno(tema.colorScheme.surfaceContainerHighest));

    // suolo: verde e pavimentata, con alberi e automobili
    for (final v in const ['verde', 'pavimentata']) {
      for (final z in zoneSchema[v]!.zone) {
        canvas.drawRect(z, pieno(_tono(v)));
      }
    }
    for (final (x, r) in const [(55.0, 22.0), (105.0, 17.0), (150.0, 24.0)]) {
      canvas.drawRect(Rect.fromLTWH(x - 2.5, 300 - r * 1.1, 5, r * 1.1), pieno(Color.lerp(const Color(0xFF8A5A33), _tono('verde'), scelta == null ? 0 : 0.5)!));
      canvas.drawCircle(Offset(x, 300 - r * 1.8), r, pieno(_tono('verde').withValues(alpha: 0.75)));
    }
    for (final x in const [440.0, 594.0]) {
      final c = pieno(_tono('pavimentata').withValues(alpha: 0.8));
      canvas.drawRRect(RRect.fromRectAndRadius(Rect.fromLTWH(x, 284, 40, 11), const Radius.circular(3)), c);
      canvas.drawRRect(RRect.fromRectAndRadius(Rect.fromLTWH(x + 8, 275, 22, 11), const Radius.circular(3)), c);
      canvas.drawCircle(Offset(x + 9, 296), 4, c);
      canvas.drawCircle(Offset(x + 31, 296), 4, c);
    }

    // edifici: i muri (lorda) e dentro i locali (interna)
    void edificio(List<Rect> piani, String lorda, String interna) {
      for (final p in piani) {
        canvas.drawRect(p.inflate(_muro / 2), pieno(_tono(lorda)));
      }
      for (final p in piani) {
        canvas.drawRect(_dentro(p), pieno(tema.colorScheme.surface));
        canvas.drawRect(_dentro(p), pieno(_tono(interna).withValues(alpha: scelta == interna || scelta == null ? 0.85 : 1)));
      }
    }

    edificio(const [_terra, _primo, _secondo, _sotto], 'lorda', 'interna');
    edificio(const [_padiglione], 'padiglioni_lorda', 'padiglioni_interna');
    // tetto a falde: non si calpesta, non è una superficie dell'elenco
    canvas.drawPath(
        Path()
          ..moveTo(200, 116)
          ..lineTo(280, 82)
          ..lineTo(360, 116),
        riga);

    // terrazza e balcone, con le ringhiere
    for (final z in zoneSchema['scoperta']!.zone) {
      canvas.drawRect(z, pieno(_tono('scoperta')));
      final ringhiera = Paint()
        ..color = _tono('scoperta')
        ..strokeWidth = 1.6;
      canvas.drawLine(z.topLeft.translate(0, -14), z.topRight.translate(0, -14), ringhiera);
      for (var x = z.left; x <= z.right + 0.1; x += 7) {
        canvas.drawLine(Offset(x, z.top - 14), Offset(x, z.top), ringhiera);
      }
    }

    // il lotto al catasto: una quota lunga quanto tutto il suolo
    final quota = Paint()
      ..color = _tono('terreno')
      ..strokeWidth = scelta == 'terreno' ? 5 : 3;
    canvas.drawLine(const Offset(20, 364), const Offset(640, 364), quota);
    for (final x in const [20.0, 640.0]) {
      canvas.drawLine(Offset(x, 356), Offset(x, 372), quota);
    }

    // la voce scelta, se non è tra quelle sempre colorate
    final s = scelta;
    if (s != null && voci.contains(s)) {
      final z = zoneSchema[s]!;
      for (final r in z.zone) {
        if (z.contorno) {
          canvas.drawRect(r, pieno(z.colore.withValues(alpha: 0.16)));
          _tratteggio(canvas, r, z.colore);
        } else if (!z.sempre) {
          canvas.drawRect(_dentro(r), pieno(z.colore.withValues(alpha: 0.85)));
        }
      }
    }

    for (final (i, v) in voci.indexed) {
      _numero(canvas, i + 1, zoneSchema[v]!, acceso: s == null || s == v, grande: s == v);
    }
  }

  static void _tratteggio(Canvas canvas, Rect r, Color c) {
    final p = Paint()
      ..color = c
      ..strokeWidth = 2.4;
    void linea(Offset a, Offset b) {
      final n = ((b - a).distance / 11).floor();
      for (var i = 0; i < n; i++) {
        canvas.drawLine(Offset.lerp(a, b, i / n)!, Offset.lerp(a, b, (i + 0.6) / n)!, p);
      }
    }

    linea(r.topLeft, r.topRight);
    linea(r.topRight, r.bottomRight);
    linea(r.bottomRight, r.bottomLeft);
    linea(r.bottomLeft, r.topLeft);
  }

  void _numero(Canvas canvas, int n, ZonaSchema z, {required bool acceso, required bool grande}) {
    final r = grande ? 13.0 : 11.0;
    final fondo = acceso ? z.colore : Color.lerp(z.colore, tema.colorScheme.surface, 0.6)!;
    canvas.drawCircle(z.numero, r + 1.8, Paint()..color = _scuro ? Colors.black : Colors.white);
    canvas.drawCircle(z.numero, r, Paint()..color = fondo);
    final t = TextPainter(
      text: TextSpan(text: '$n', style: TextStyle(color: Colors.white, fontSize: grande ? 14 : 12, fontWeight: FontWeight.w700, fontFamily: 'Roboto')),
      textDirection: TextDirection.ltr,
    )..layout();
    t.paint(canvas, z.numero - Offset(t.width / 2, t.height / 2));
  }

  @override
  bool shouldRepaint(_Disegno v) => v.scelta != scelta || v.scala != scala || v.tema != tema || '${v.voci}' != '$voci';
}
