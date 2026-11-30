import 'package:flutter/material.dart';

/// Pagina di una voce non ancora disponibile (es. Manutenzione, Energia): il segnale "lavori
/// in corso" (una transenna da cantiere) e un messaggio. Riutilizzabile da tutte le voci e
/// schede in preparazione.
class LavoriInCorsoPage extends StatelessWidget {
  const LavoriInCorsoPage({
    super.key,
    required this.titolo,
    this.messaggio,
    this.dettaglio,
  });

  /// Nome della funzione (es. "Manutenzione").
  final String titolo;

  /// Testo principale; se manca: "[titolo] sarà disponibile successivamente."
  final String? messaggio;

  /// Testo facoltativo sotto il messaggio (cosa conterrà la funzione).
  final String? dettaglio;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(32),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Semantics(label: 'Lavori in corso', child: const SegnaleLavoriInCorso(dimensione: 120)),
            const SizedBox(height: 24),
            Text(titolo, style: tema.textTheme.headlineSmall, textAlign: TextAlign.center),
            const SizedBox(height: 12),
            Text(
              messaggio ?? '$titolo sarà disponibile successivamente.',
              style: tema.textTheme.titleMedium,
              textAlign: TextAlign.center,
            ),
            if (dettaglio != null) ...[
              const SizedBox(height: 12),
              Text(
                dettaglio!,
                style: tema.textTheme.bodyMedium?.copyWith(color: tema.colorScheme.onSurfaceVariant),
                textAlign: TextAlign.center,
              ),
            ],
          ]),
        ),
      ),
    );
  }
}

/// Il simbolo "lavori in corso": una transenna da cantiere a strisce oblique bianche e
/// arancioni su due sostegni (disegnata, senza immagini).
class SegnaleLavoriInCorso extends StatelessWidget {
  const SegnaleLavoriInCorso({super.key, this.dimensione = 48});

  final double dimensione;

  @override
  Widget build(BuildContext context) => SizedBox(
        width: dimensione,
        height: dimensione * 0.8,
        child: CustomPaint(painter: _Transenna(Theme.of(context).colorScheme.onSurfaceVariant)),
      );
}

class _Transenna extends CustomPainter {
  _Transenna(this.sostegni);

  final Color sostegni;

  static const _arancio = Color(0xFFF57C00);

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    // sostegni
    final gambe = Paint()
      ..color = sostegni
      ..strokeWidth = w * 0.05
      ..strokeCap = StrokeCap.round;
    canvas.drawLine(Offset(w * 0.2, h * 0.2), Offset(w * 0.12, h * 0.98), gambe);
    canvas.drawLine(Offset(w * 0.2, h * 0.2), Offset(w * 0.28, h * 0.98), gambe);
    canvas.drawLine(Offset(w * 0.8, h * 0.2), Offset(w * 0.72, h * 0.98), gambe);
    canvas.drawLine(Offset(w * 0.8, h * 0.2), Offset(w * 0.88, h * 0.98), gambe);
    // pannello a strisce
    final pannello = RRect.fromRectAndRadius(
      Rect.fromLTWH(w * 0.02, h * 0.18, w * 0.96, h * 0.3),
      Radius.circular(w * 0.03),
    );
    canvas.save();
    canvas.clipRRect(pannello);
    canvas.drawRRect(pannello, Paint()..color = Colors.white);
    final striscia = Paint()..color = _arancio;
    final passo = w * 0.16;
    for (var x = -h; x < w + h; x += passo) {
      final p = Path()
        ..moveTo(x, h * 0.48)
        ..lineTo(x + passo / 2, h * 0.48)
        ..lineTo(x + passo / 2 + h * 0.3, h * 0.18)
        ..lineTo(x + h * 0.3, h * 0.18)
        ..close();
      canvas.drawPath(p, striscia);
    }
    canvas.restore();
    canvas.drawRRect(
      pannello,
      Paint()
        ..color = _arancio
        ..style = PaintingStyle.stroke
        ..strokeWidth = w * 0.02,
    );
    // lampeggiante
    canvas.drawCircle(Offset(w * 0.5, h * 0.1), w * 0.06, Paint()..color = _arancio);
    canvas.drawLine(
      Offset(w * 0.5, h * 0.16),
      Offset(w * 0.5, h * 0.18),
      Paint()
        ..color = sostegni
        ..strokeWidth = w * 0.03,
    );
  }

  @override
  bool shouldRepaint(_Transenna vecchio) => vecchio.sostegni != sostegni;
}

/// Motivo delle schede disattivate in attesa di verifica (Performance, Ricerche e feedback).
const motivoInAttesaDiVerifica = 'Voce disattivata in attesa di verificare se serve (attiva solo per gli amministratori)';

/// Contenuto di una scheda visibile ma non utilizzabile (es. Performance, Ricerche e feedback
/// in attesa di verifica): al posto della pagina, il motivo.
class SchedaDisattivata extends StatelessWidget {
  const SchedaDisattivata({super.key, required this.titolo, required this.motivo});

  final String titolo;
  final String motivo;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Icon(Icons.lock_outline, size: 48, color: tema.colorScheme.onSurfaceVariant),
            const SizedBox(height: 16),
            Text(titolo, style: tema.textTheme.titleMedium, textAlign: TextAlign.center),
            const SizedBox(height: 8),
            Text(
              motivo,
              style: tema.textTheme.bodyMedium?.copyWith(color: tema.colorScheme.onSurfaceVariant),
              textAlign: TextAlign.center,
            ),
          ]),
        ),
      ),
    );
  }
}
