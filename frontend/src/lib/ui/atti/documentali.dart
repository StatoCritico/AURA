import 'dart:async';

import 'package:flutter/material.dart';

import '../comuni.dart';
import '../trasparenza/browser.dart' show scaricaBytes;

/// Pezzi comuni di Tabelle, Linee guida e Controllo prima della firma (31/12/2026).

typedef Mappa = Map<String, dynamic>;

List<Mappa> elencoDi(Object? v) => [for (final x in (v as List? ?? const [])) (x as Map).cast<String, dynamic>()];

/// Formati accettati (common/letture.py).
const formatiDocumento = ['pdf', 'docx', 'doc', 'odt', 'rtf', 'xlsx', 'xls', 'ods', 'txt', 'png', 'jpg', 'jpeg', 'tif', 'tiff', 'p7m'];

Future<void> scaricaFile(BuildContext context, String percorso, String nome) async {
  try {
    scaricaBytes(await apiDi(context).getBytes(percorso), nome);
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
  }
}

/// Rilegge ogni [ogni] secondi finché il lavoro del worker non è finito.
mixin RileggeMentreLavora<T extends StatefulWidget> on State<T> {
  Timer? _timer;

  int get ogni => 3;

  void rileggiSe(bool inLavoro, Future<void> Function() leggi) {
    _timer?.cancel();
    if (inLavoro && mounted) _timer = Timer(Duration(seconds: ogni), leggi);
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }
}

/// Il punto del documento: quello che c'è prima, la frase in evidenza, quello che c'è dopo.
class EstrattoDocumento extends StatelessWidget {
  const EstrattoDocumento(this.estratto, {super.key, this.pagina});

  final Map estratto;
  final Object? pagina;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final frase = '${estratto['frase'] ?? ''}';
    if (frase.isEmpty) return const Text('Nessuna frase del documento collegata.');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
      if (pagina != null) Text('Pagina $pagina', style: tema.textTheme.labelLarge),
      Container(
        margin: const EdgeInsets.only(top: 4),
        padding: const EdgeInsets.all(8),
        decoration: BoxDecoration(border: Border.all(color: tema.dividerColor), borderRadius: BorderRadius.circular(4)),
        constraints: const BoxConstraints(maxHeight: 260),
        child: SingleChildScrollView(
          child: SelectableText.rich(TextSpan(style: tema.textTheme.bodySmall, children: [
            TextSpan(text: '${estratto['prima'] ?? ''}'),
            TextSpan(
              text: frase,
              style: TextStyle(fontWeight: FontWeight.bold, backgroundColor: tema.colorScheme.secondaryContainer, color: tema.colorScheme.onSecondaryContainer),
            ),
            TextSpan(text: '${estratto['dopo'] ?? ''}'),
          ])),
        ),
      ),
    ]);
  }
}

/// Finestra larga quanto serve, a tutto schermo sul telefono.
class FinestraAtti extends StatelessWidget {
  const FinestraAtti({super.key, required this.titolo, required this.child, this.azioni = const [], this.larghezza = 640});

  final String titolo;
  final Widget child;
  final List<Widget> azioni;
  final double larghezza;

  @override
  Widget build(BuildContext context) => AlertDialog(
        insetPadding: const EdgeInsets.all(12),
        title: Text(titolo),
        content: SizedBox(width: larghezza, child: SingleChildScrollView(child: child)),
        actions: azioni,
      );
}
