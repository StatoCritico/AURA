import 'package:flutter/material.dart';

import 'vista_mappa_comune.dart';

/// Fuori dal browser (prove) la mappa non c'è: un riquadro al suo posto, che risponde «pronto»
/// come la pagina web appena caricata.
class VistaMappa extends StatefulWidget {
  const VistaMappa({super.key, required this.controllo});

  final ControlloVistaMappa controllo;

  @override
  State<VistaMappa> createState() => _VistaMappaState();
}

class _VistaMappaState extends State<VistaMappa> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) widget.controllo.ricevi(const {'tipo': 'pronto'});
    });
  }

  @override
  Widget build(BuildContext context) => const ColoredBox(
        key: ValueKey('vista-mappa'),
        color: Color(0xFFD9D6D0),
        child: Center(child: Text('Mappa del Patrimonio (nel browser)')),
      );
}
