import 'package:flutter/material.dart';

import 'vista_bim_comune.dart';

/// Fuori dal browser (prove) il visualizzatore non c'è: un riquadro al suo posto, che risponde «pronto» come la pagina
/// web appena caricata.
class VistaBim extends StatefulWidget {
  const VistaBim({super.key, required this.controllo});

  final ControlloVistaBim controllo;

  @override
  State<VistaBim> createState() => _VistaBimState();
}

class _VistaBimState extends State<VistaBim> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) widget.controllo.ricevi(const {'tipo': 'pronto'});
    });
  }

  @override
  Widget build(BuildContext context) => const ColoredBox(
        key: ValueKey('vista-bim'),
        color: Color(0xFFD9D6D0),
        child: Center(child: Text('Visualizzatore BIM (nel browser)')),
      );
}
