import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

import '../../contabilita/comune.dart' show giorno;
import '../../comuni.dart';

/// Quanti punti prende un giorno.
enum ZoomGantt {
  giorno('Giorno', 26),
  settimana('Settimana', 8),
  mese('Mese', 2.4);

  const ZoomGantt(this.nome, this.passo);

  final String nome;
  final double passo;

  /// Quello in cui il cronoprogramma si legge senza scorrere troppo.
  static ZoomGantt perDurata(int giorni) => giorni <= 45 ? giorno : (giorni <= 300 ? settimana : mese);
}

const _mesi = ['gen', 'feb', 'mar', 'apr', 'mag', 'giu', 'lug', 'ago', 'set', 'ott', 'nov', 'dic'];

/// Le date si contano in UTC: con l'ora legale un giorno può durare 23 ore.
DateTime? _data(Object? v) => v == null ? null : DateTime.tryParse('${'$v'.substring(0, 10)}T00:00:00Z');

/// Giorni e pixel del diagramma.
class ScalaGantt {
  ScalaGantt(this.dal, this.al, this.zoom);

  /// Comprende le attività, la scadenza e un margine; null se non ci sono date.
  static ScalaGantt? di(List<Map<String, dynamic>> attivita, {DateTime? scadenza, required ZoomGantt zoom}) {
    final date = [for (final a in attivita) ...[_data(a['inizio']), _data(a['fine'])]].nonNulls.toList();
    if (date.isEmpty) return null;
    if (scadenza != null) date.add(scadenza);
    final dal = date.reduce((a, b) => a.isBefore(b) ? a : b), al = date.reduce((a, b) => a.isAfter(b) ? a : b);
    final margine = zoom == ZoomGantt.giorno ? 2 : (zoom == ZoomGantt.settimana ? 7 : 20);
    return ScalaGantt(dal.subtract(Duration(days: margine)), al.add(Duration(days: margine)), zoom);
  }

  final DateTime dal, al;
  final ZoomGantt zoom;

  int get giorni => al.difference(dal).inDays + 1;
  double get larghezza => giorni * zoom.passo;

  /// Dove comincia il giorno.
  double x(DateTime d) => d.difference(dal).inDays * zoom.passo;
}

/// Diagramma di Gantt: nomi a sinistra, barre a destra, titoli fermi in alto. Disegnato da AURA, senza librerie.
class DiagrammaGantt extends StatefulWidget {
  const DiagrammaGantt({super.key, required this.attivita, this.scadenza, this.oggi});

  /// Le righe dell'API, già in ordine.
  final List<Map<String, dynamic>> attivita;
  final Object? scadenza;

  /// Per le prove; null: la data di oggi.
  final DateTime? oggi;

  @override
  State<DiagrammaGantt> createState() => _DiagrammaGanttState();
}

class _DiagrammaGanttState extends State<DiagrammaGantt> {
  static const _riga = 28.0, _testata = 40.0;
  final _x = ScrollController(), _y = ScrollController();
  ZoomGantt? _zoom;
  int? _scelta;

  @override
  void dispose() {
    _x.dispose();
    _y.dispose();
    super.dispose();
  }

  @override
  void didUpdateWidget(DiagrammaGantt vecchio) {
    super.didUpdateWidget(vecchio);
    if ((_scelta ?? 0) >= widget.attivita.length) _scelta = null;
  }

  void _vaiA(double x, double largo) {
    if (_x.hasClients) _x.animateTo((x - largo / 2).clamp(0, _x.position.maxScrollExtent), duration: const Duration(milliseconds: 250), curve: Curves.easeOut);
  }

  String _descrivi(Map<String, dynamic> a) {
    final parti = [
      '${a['codice']} ${a['nome']}',
      a['fine'] == null ? 'dal ${giorno(a['inizio'])}, durata da indicare' : (a['cardine'] == true ? giorno(a['inizio']) : 'dal ${giorno(a['inizio'])} al ${giorno(a['fine'])}, ${a['durata']} giorni'),
      '${(num.tryParse('${a['avanzamento']}') ?? 0).round()}% fatto',
      if (a['critica'] == true) 'critica: nessun margine' else if (a['margine'] != null) 'margine ${a['margine']} giorni',
    ];
    return parti.join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final giornate = [for (final a in widget.attivita) ...[_data(a['inizio']), _data(a['fine'])]].nonNulls;
    if (giornate.isEmpty) return const Center(child: Padding(padding: EdgeInsets.all(16), child: Text('Il diagramma compare quando c\'è almeno un\'attività.')));
    final scadenza = _data(widget.scadenza);
    final prima = giornate.reduce((a, b) => a.isBefore(b) ? a : b), ultima = giornate.reduce((a, b) => a.isAfter(b) ? a : b);
    final zoom = _zoom ?? ZoomGantt.perDurata(ultima.difference(prima).inDays + 1);
    final scala = ScalaGantt.di(widget.attivita, scadenza: scadenza, zoom: zoom)!;
    final adesso = widget.oggi ?? DateTime.now();
    final oggi = DateTime.utc(adesso.year, adesso.month, adesso.day);
    final oggiVisibile = !oggi.isBefore(scala.dal) && !oggi.isAfter(scala.al);
    final tema = Theme.of(context);
    final colori = _Colori(tema.colorScheme);
    final testo = tema.textTheme.bodySmall ?? const TextStyle(fontSize: 12);
    final scelta = _scelta == null ? null : widget.attivita[_scelta!];
    return LayoutBuilder(builder: (context, spazio) {
      final nomi = spazio.maxWidth < 500 ? 110.0 : 180.0;
      final barre = math.max(0.0, spazio.maxWidth - nomi);
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.all(6),
          child: Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
            SegmentedButton<ZoomGantt>(
              showSelectedIcon: false,
              style: const ButtonStyle(visualDensity: VisualDensity.compact),
              segments: [for (final z in ZoomGantt.values) ButtonSegment(value: z, label: Text(z.nome))],
              selected: {zoom},
              onSelectionChanged: (s) => setState(() => _zoom = s.first),
            ),
            if (oggiVisibile) TextButton(onPressed: () => _vaiA(scala.x(oggi), barre), child: const Text('Vai a oggi')),
            _Legenda(colori: colori, scadenza: scadenza != null, oggi: oggiVisibile),
          ]),
        ),
        SizedBox(
          height: _testata,
          child: Row(children: [
            SizedBox(width: nomi, child: Padding(padding: const EdgeInsets.only(left: 6), child: Text('Attività', style: tema.textTheme.labelLarge))),
            Expanded(
              child: ClipRect(
                child: CustomPaint(size: Size.infinite, painter: _Testata(scala, _x, testo, colori)),
              ),
            ),
          ]),
        ),
        Expanded(
          child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            SizedBox(
              width: nomi,
              child: Listener(
                // con la rotella sopra i nomi scorrono anche le barre
                onPointerSignal: (e) {
                  if (e is PointerScrollEvent && _y.hasClients) _y.jumpTo((_y.offset + e.scrollDelta.dy).clamp(0, _y.position.maxScrollExtent));
                },
                child: ClipRect(child: CustomPaint(size: Size.infinite, painter: _Nomi(widget.attivita, _y, testo, colori, _riga, _scelta))),
              ),
            ),
            Expanded(
              child: Scrollbar(
                controller: _x,
                thumbVisibility: true,
                child: ScrollConfiguration(
                  behavior: ScrollConfiguration.of(context).copyWith(scrollbars: false),
                  child: SingleChildScrollView(
                  controller: _x,
                  scrollDirection: Axis.horizontal,
                  child: SizedBox(
                    width: math.max(scala.larghezza, barre),
                    child: SingleChildScrollView(
                      controller: _y,
                      padding: const EdgeInsets.only(bottom: 14),
                      child: Semantics(
                        label: 'Diagramma di Gantt di ${widget.attivita.length} attività, dal ${giorno(isoData(prima))} al ${giorno(isoData(ultima))}. Gli stessi dati sono nella tabella.',
                        child: GestureDetector(
                          key: const ValueKey('gantt-barre'),
                          onTapUp: (d) => setState(() => _scelta = (d.localPosition.dy ~/ _riga).clamp(0, widget.attivita.length - 1)),
                          child: CustomPaint(
                            size: Size(math.max(scala.larghezza, barre), widget.attivita.length * _riga),
                            painter: _Barre(widget.attivita, scala, colori, _riga, oggi: oggiVisibile ? oggi : null, scadenza: scadenza, scelta: _scelta),
                          ),
                        ),
                      ),
                    ),
                  ),
                )),
              ),
            ),
          ]),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(6, 4, 6, 6),
          child: Text(scelta == null ? 'Tocca una barra per leggere date e margine.' : _descrivi(scelta), style: tema.textTheme.bodySmall, maxLines: 3, overflow: TextOverflow.ellipsis),
        ),
      ]);
    });
  }
}

class _Colori {
  _Colori(ColorScheme c)
      : barra = c.primaryContainer,
        fatto = c.primary,
        critica = c.errorContainer,
        criticaFatto = c.error,
        gruppo = c.onSurface,
        griglia = c.outlineVariant,
        testo = c.onSurface,
        scelta = c.surfaceContainerHighest,
        oggi = c.tertiary;

  final Color barra, fatto, critica, criticaFatto, gruppo, griglia, testo, scelta, oggi;
}

class _Legenda extends StatelessWidget {
  const _Legenda({required this.colori, required this.scadenza, required this.oggi});

  final _Colori colori;
  final bool scadenza, oggi;

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall;
    Widget voce(String testo, BoxDecoration segno, {double largo = 14, double alto = 10}) => Row(mainAxisSize: MainAxisSize.min, children: [
          Container(width: largo, height: alto, decoration: segno),
          const SizedBox(width: 4),
          Text(testo, style: stile),
        ]);
    return Wrap(spacing: 10, runSpacing: 2, children: [
      voce('Attività', BoxDecoration(color: colori.barra, border: Border.all(color: colori.fatto))),
      voce('Critica', BoxDecoration(color: colori.critica, border: Border.all(color: colori.criticaFatto, width: 2))),
      voce('Parte fatta', BoxDecoration(color: colori.fatto)),
      if (oggi) voce('Oggi', BoxDecoration(color: colori.oggi), largo: 2, alto: 14),
      if (scadenza) voce('Termine contrattuale', BoxDecoration(color: colori.criticaFatto), largo: 3, alto: 14),
    ]);
  }
}

void _scrivi(Canvas c, String testo, Offset dove, TextStyle stile, double largo) {
  if (largo < 8) return;
  final p = TextPainter(text: TextSpan(text: testo, style: stile), textDirection: TextDirection.ltr, maxLines: 1, ellipsis: '…')..layout(maxWidth: largo);
  p.paint(c, dove);
  p.dispose();
}

/// Mesi in alto, giorni o settimane sotto; con lo zoom «Mese» gli anni in alto e i mesi sotto.
class _Testata extends CustomPainter {
  _Testata(this.scala, this.x, this.stile, this.colori) : super(repaint: x);

  final ScalaGantt scala;
  final ScrollController x;
  final TextStyle stile;
  final _Colori colori;

  @override
  void paint(Canvas canvas, Size size) {
    final scorso = x.hasClients ? x.offset : 0.0;
    final linea = Paint()..color = colori.griglia;
    final s = stile.copyWith(color: colori.testo);
    canvas.translate(-scorso, 0);
    final fino = scorso + size.width;
    final perAnni = scala.zoom == ZoomGantt.mese;
    var d = perAnni ? DateTime.utc(scala.dal.year) : DateTime.utc(scala.dal.year, scala.dal.month);
    while (!d.isAfter(scala.al)) {
      final dopo = perAnni ? DateTime.utc(d.year + 1) : DateTime.utc(d.year, d.month + 1);
      final da = math.max(scala.x(d), 0.0), a = math.min(scala.x(dopo), scala.larghezza);
      if (a > scorso && da < fino) {
        canvas.drawLine(Offset(da, 0), Offset(da, size.height), linea);
        final inizio = math.max(da, scorso) + 4; // il nome resta in vista scorrendo
        _scrivi(canvas, perAnni ? '${d.year}' : '${_mesi[d.month - 1]} ${d.year}', Offset(inizio, 2), s.copyWith(fontWeight: FontWeight.w600), a - inizio);
      }
      d = dopo;
    }
    for (final (da, a, testo) in _tacche(scala)) {
      if (a < scorso || da > fino) continue;
      canvas.drawLine(Offset(da, 20), Offset(da, size.height), linea);
      _scrivi(canvas, testo, Offset(da + 3, 21), s, a - da - 3);
    }
    canvas.drawLine(Offset(scorso, size.height - 0.5), Offset(fino, size.height - 0.5), linea);
  }

  @override
  bool shouldRepaint(_Testata v) => v.scala.zoom != scala.zoom || v.scala.dal != scala.dal || v.scala.al != scala.al || v.stile != stile || v.colori.testo != colori.testo;
}

/// Le divisioni sotto i mesi: (da, a, testo).
Iterable<(double, double, String)> _tacche(ScalaGantt scala) sync* {
  final passo = scala.zoom.passo;
  switch (scala.zoom) {
    case ZoomGantt.giorno:
      for (var i = 0; i < scala.giorni; i++) {
        yield (i * passo, (i + 1) * passo, '${scala.dal.add(Duration(days: i)).day}');
      }
    case ZoomGantt.settimana:
      for (var d = scala.dal.add(Duration(days: (8 - scala.dal.weekday) % 7)); !d.isAfter(scala.al); d = d.add(const Duration(days: 7))) {
        yield (scala.x(d), scala.x(d) + 7 * passo, '${d.day}/${d.month}');
      }
    case ZoomGantt.mese:
      for (var d = DateTime.utc(scala.dal.year, scala.dal.month); !d.isAfter(scala.al); d = DateTime.utc(d.year, d.month + 1)) {
        yield (math.max(0, scala.x(d)), scala.x(DateTime.utc(d.year, d.month + 1)), _mesi[d.month - 1]);
      }
  }
}

class _Nomi extends CustomPainter {
  _Nomi(this.attivita, this.y, this.stile, this.colori, this.riga, this.scelta) : super(repaint: y);

  final List<Map<String, dynamic>> attivita;
  final ScrollController y;
  final TextStyle stile;
  final _Colori colori;
  final double riga;
  final int? scelta;

  @override
  void paint(Canvas canvas, Size size) {
    final scorso = y.hasClients ? y.offset : 0.0;
    final linea = Paint()..color = colori.griglia;
    final prima = math.max(0, scorso ~/ riga), ultima = math.min(attivita.length - 1, (scorso + size.height) ~/ riga);
    for (var i = prima; i <= ultima; i++) {
      final a = attivita[i], alto = i * riga - scorso;
      if (i == scelta) canvas.drawRect(Rect.fromLTWH(0, alto, size.width, riga), Paint()..color = colori.scelta);
      final rientro = 6.0 + 10 * math.min(a['livello'] as int? ?? 0, 5);
      _scrivi(canvas, '${a['nome']}', Offset(rientro, alto + (riga - 17) / 2),
          stile.copyWith(color: colori.testo, fontWeight: a['gruppo'] == true ? FontWeight.w700 : null), size.width - rientro - 4);
      canvas.drawLine(Offset(0, alto + riga), Offset(size.width, alto + riga), linea);
    }
    canvas.drawLine(Offset(size.width - 0.5, 0), Offset(size.width - 0.5, size.height), linea);
  }

  @override
  bool shouldRepaint(_Nomi v) => !identical(v.attivita, attivita) || v.scelta != scelta || v.stile != stile || v.colori.testo != colori.testo;
}

class _Barre extends CustomPainter {
  _Barre(this.attivita, this.scala, this.colori, this.riga, {this.oggi, this.scadenza, this.scelta});

  final List<Map<String, dynamic>> attivita;
  final ScalaGantt scala;
  final _Colori colori;
  final double riga;
  final DateTime? oggi, scadenza;
  final int? scelta;

  @override
  void paint(Canvas canvas, Size size) {
    final linea = Paint()..color = colori.griglia;
    if (scelta != null) canvas.drawRect(Rect.fromLTWH(0, scelta! * riga, size.width, riga), Paint()..color = colori.scelta);
    for (final (da, _, _) in _tacche(scala)) {
      canvas.drawLine(Offset(da, 0), Offset(da, size.height), linea..color = colori.griglia.withValues(alpha: 0.5));
    }
    for (final (i, a) in attivita.indexed) {
      final alto = i * riga;
      canvas.drawLine(Offset(0, alto + riga), Offset(size.width, alto + riga), linea..color = colori.griglia);
      final inizio = _data(a['inizio']);
      if (inizio == null) continue;
      final critica = a['critica'] == true, da = scala.x(inizio), centro = alto + riga / 2;
      final forte = critica ? colori.criticaFatto : colori.fatto, chiaro = critica ? colori.critica : colori.barra;
      if (a['cardine'] == true) {
        final x = da + scala.zoom.passo / 2;
        canvas.drawPath(
            Path()
              ..moveTo(x - 7, centro)
              ..lineTo(x, centro - 7)
              ..lineTo(x + 7, centro)
              ..lineTo(x, centro + 7)
              ..close(),
            Paint()..color = critica ? forte : colori.gruppo);
        continue;
      }
      final fine = _data(a['fine']);
      if (fine == null) {
        // senza durata: un segno vuoto dove comincia
        canvas.drawCircle(Offset(da + 6, centro), 5, Paint()
          ..color = colori.gruppo
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.5);
        continue;
      }
      final largo = math.max(2.0, scala.x(fine) - da + scala.zoom.passo);
      if (a['gruppo'] == true) {
        canvas.drawRect(Rect.fromLTWH(da, centro - 3, largo, 5), Paint()..color = colori.gruppo);
        for (final x in [da, da + largo - 3]) {
          canvas.drawRect(Rect.fromLTWH(x, centro - 3, 3, 10), Paint()..color = colori.gruppo);
        }
        continue;
      }
      final r = Rect.fromLTWH(da, alto + 6, largo, riga - 12);
      canvas.drawRect(r, Paint()..color = chiaro);
      final fatto = (num.tryParse('${a['avanzamento']}') ?? 0).clamp(0, 100) / 100;
      if (fatto > 0) canvas.drawRect(Rect.fromLTWH(r.left, r.top, r.width * fatto, r.height), Paint()..color = forte);
      canvas.drawRect(r, Paint()
        ..color = forte
        ..style = PaintingStyle.stroke
        ..strokeWidth = critica ? 2 : 1);
    }
    if (scadenza case final s?) {
      final x = scala.x(s) + scala.zoom.passo; // il termine è la fine di quel giorno
      canvas.drawLine(Offset(x, 0), Offset(x, size.height), Paint()
        ..color = colori.criticaFatto
        ..strokeWidth = 2.5);
    }
    if (oggi case final o?) {
      final x = scala.x(o) + scala.zoom.passo / 2, p = Paint()
        ..color = colori.oggi
        ..strokeWidth = 2;
      for (var y = 0.0; y < size.height; y += 9) {
        canvas.drawLine(Offset(x, y), Offset(x, math.min(y + 5, size.height)), p);
      }
    }
  }

  @override
  bool shouldRepaint(_Barre v) =>
      !identical(v.attivita, attivita) || v.scala.zoom != scala.zoom || v.scala.dal != scala.dal || v.scala.al != scala.al || v.scelta != scelta || v.oggi != oggi || v.scadenza != scadenza || v.colori.barra != colori.barra;
}
