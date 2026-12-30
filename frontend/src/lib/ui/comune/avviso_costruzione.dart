import 'package:flutter/material.dart';

import '../comuni.dart';

/// Percorso delle sedi in costruzione (api/src/routers/patrimonio.py).
const percorsoInCostruzione = '/api/v1/patrimonio/in-costruzione';

/// Riga «N sedi e N padiglioni in costruzione esclusi: codici» sopra una rendicontazione (26/12/2026). [dati] è `in_costruzione` della risposta del
/// server; senza esclusi non occupa spazio. Nei file e nei documenti ufficiali non compare.
class AvvisoCostruzione extends StatelessWidget {
  const AvvisoCostruzione(this.dati, {super.key, this.margine = const EdgeInsets.symmetric(vertical: 4)});

  final Object? dati;
  final EdgeInsets margine;

  @override
  Widget build(BuildContext context) {
    final testo = dati is Map ? '${(dati as Map)['testo'] ?? ''}' : '';
    if (testo.isEmpty) return const SizedBox.shrink();
    final colore = Theme.of(context).colorScheme.tertiary;
    return Padding(
      padding: margine,
      child: Tooltip(
        message: 'Sedi e padiglioni segnati «in costruzione» si usano in tutte le pagine, ma non entrano nelle rendicontazioni. '
            'Il segno si toglie in Patrimonio → Sedi o Padiglioni',
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          Icon(Icons.construction_outlined, size: 18, color: colore),
          const SizedBox(width: 6),
          Flexible(child: Text(testo, style: TextStyle(color: colore))),
        ]),
      ),
    );
  }
}

/// Le sedi in costruzione lette dal server, per le pagine delle rendicontazioni che AURA non compone ancora. Se la lettura non
/// riesce non mostra niente: è un promemoria, la pagina serve lo stesso.
class SediFuoriDalleRendicontazioni extends StatefulWidget {
  const SediFuoriDalleRendicontazioni({super.key, this.mostra});

  /// Contenuto al posto del solo avviso, con tutta la risposta del server.
  final Widget Function(BuildContext context, Map<String, dynamic> dati)? mostra;

  @override
  State<SediFuoriDalleRendicontazioni> createState() => _SediFuoriDalleRendicontazioniState();
}

class _SediFuoriDalleRendicontazioniState extends State<SediFuoriDalleRendicontazioni> {
  Map<String, dynamic>? _dati;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      final r = await apiDi(context).get(percorsoInCostruzione);
      if (mounted && r is Map<String, dynamic>) setState(() => _dati = r);
    } catch (_) {
      // promemoria facoltativo
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _dati;
    if (d == null) return const SizedBox.shrink();
    return widget.mostra?.call(context, d) ?? AvvisoCostruzione(d);
  }
}
