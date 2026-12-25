import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';

/// Un'immagine arrivata come testo: indirizzo `data:image/png;base64,…` o solo base64 (viste BCF).
class ImmagineDati extends StatefulWidget {
  const ImmagineDati(this.testo, {super.key, this.altezza = 240});

  final String testo;
  final double altezza;

  static Uint8List? leggi(String testo) {
    try {
      final t = testo.startsWith('data:') ? testo.substring(testo.indexOf(',') + 1) : testo;
      return base64Decode(base64.normalize(t.replaceAll(RegExp(r'\s'), '')));
    } on FormatException {
      return null;
    }
  }

  @override
  State<ImmagineDati> createState() => _ImmagineDatiState();
}

class _ImmagineDatiState extends State<ImmagineDati> {
  late Uint8List? _byte = ImmagineDati.leggi(widget.testo);

  @override
  void didUpdateWidget(ImmagineDati vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.testo != widget.testo) _byte = ImmagineDati.leggi(widget.testo);
  }

  @override
  Widget build(BuildContext context) => ImmagineByte(_byte, altezza: widget.altezza);
}

/// Un'immagine con il suo riquadro; un clic la apre intera. Se non si legge lo dice.
class ImmagineByte extends StatelessWidget {
  const ImmagineByte(this.byte, {super.key, this.altezza = 240, this.descrizione = 'Immagine della vista'});

  final Uint8List? byte;
  final double altezza;
  final String descrizione;

  @override
  Widget build(BuildContext context) {
    final b = byte;
    Widget rotta() => SizedBox(height: 60, child: Center(child: Text('$descrizione non leggibile')));
    if (b == null) return rotta();
    return Semantics(
      image: true,
      button: true,
      label: descrizione,
      child: InkWell(
        onTap: () => showDialog<void>(
          context: context,
          builder: (c) => Dialog(
            insetPadding: const EdgeInsets.all(8),
            child: Stack(children: [
              InteractiveViewer(child: Image.memory(b, errorBuilder: (_, _, _) => rotta())),
              Positioned(
                top: 4,
                right: 4,
                child: IconButton.filledTonal(tooltip: 'Chiudi', icon: const Icon(Icons.close), onPressed: () => Navigator.pop(c)),
              ),
            ]),
          ),
        ),
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: altezza),
          child: Image.memory(b, fit: BoxFit.contain, errorBuilder: (_, _, _) => rotta()),
        ),
      ),
    );
  }
}
