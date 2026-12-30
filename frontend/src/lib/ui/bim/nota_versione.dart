import 'package:flutter/material.dart';

import '../comuni.dart';
import 'comuni_bim.dart';

Widget campoNotaVersione(TextEditingController nota) => TextField(
      key: const ValueKey('versione-nota'),
      controller: nota,
      minLines: 2,
      maxLines: 6,
      maxLength: 5000,
      decoration: const InputDecoration(labelText: 'Che cosa cambia in questa versione (facoltativo)', alignLabelWithHint: true, counterText: ''),
    );

/// Prima di caricare una versione: la nota, facoltativa. null se si annulla.
Future<String?> chiediNotaVersione(BuildContext context, {required String file}) async {
  final nota = TextEditingController();
  var testo = '';
  final ok = await apriModulo(
    context,
    titolo: 'Nuova versione',
    etichettaSalva: 'Carica',
    larghezza: 460,
    contenuto: (context, _) => LiberaAllaFine([nota],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [Text(file), const SizedBox(height: 12), campoNotaVersione(nota)])),
    salva: () async => testo = nota.text.trim(),
  );
  return ok ? testo : null;
}

/// Cambia la nota di una versione già caricata; true se salvata.
Future<bool> modificaNotaVersione(BuildContext context, Riga versione) {
  final api = apiDi(context);
  final nota = TextEditingController(text: testoDi(versione['nota']));
  return apriModulo(
    context,
    titolo: 'Nota della versione ${versione['numero']}',
    larghezza: 460,
    contenuto: (context, _) => LiberaAllaFine([nota], child: campoNotaVersione(nota)),
    salva: () => api.patch('$percorsoBim/versioni/${versione['id']}/nota', {'nota': nota.text.trim()}),
  );
}
