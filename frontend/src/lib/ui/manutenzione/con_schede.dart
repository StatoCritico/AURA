import 'package:flutter/material.dart';

import '../comuni.dart';

/// Riga del menu secondario sopra una pagina che non è una tabella (le tabelle la disegnano da sole).
class ConSchede extends StatelessWidget {
  const ConSchede({super.key, required this.schede, required this.controller, required this.child});

  final List<Scheda> schede;
  final TabController controller;
  final Widget child;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      BarraSecondaria(controller: controller, schede: schede),
      Expanded(child: child),
    ],
  );
}
