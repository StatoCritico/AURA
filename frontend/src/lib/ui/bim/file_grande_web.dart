import 'dart:async';
import 'dart:js_interop';

import 'package:web/web.dart' as web;

import 'file_grande_comune.dart';

/// Il selettore di file del browser: del file si tiene solo il riferimento, i byte si leggono con `File.slice`.
Future<FileGrande?> scegliFileGrande(List<String> estensioni) {
  final esito = Completer<FileGrande?>();
  final campo = web.HTMLInputElement()
    ..type = 'file'
    ..accept = [for (final e in estensioni) '.$e'].join(',')
    ..style.display = 'none';
  void fine(FileGrande? f) {
    campo.remove();
    if (!esito.isCompleted) esito.complete(f);
  }

  campo.addEventListener(
    'change',
    ((web.Event _) {
      final file = campo.files?.item(0);
      fine(file == null
          ? null
          : FileGrande(
              nome: file.name,
              dimensione: file.size,
              leggi: (da, a) async => (await file.slice(da, a).arrayBuffer().toDart).toDart.asUint8List(),
            ));
    }).toJS,
  );
  campo.addEventListener('cancel', ((web.Event _) => fine(null)).toJS);
  // nel documento: alcuni browser del telefono non mandano «change» a un campo che non vi sta
  web.document.body?.append(campo);
  campo.click();
  return esito.future;
}
