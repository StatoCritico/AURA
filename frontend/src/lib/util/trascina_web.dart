import 'dart:js_interop';

import 'package:web/web.dart' as web;

import 'scelta_file.dart';

/// Ascolta i file trascinati: [dentro] dice se il punto (nelle coordinate della finestra) è nella zona che li accetta, [sopra] se
/// un file ci sta passando sopra, [rilascio] riceve i file già letti. Restituisce la funzione che smette di ascoltare.
///
/// Finché si ascolta, un file lasciato fuori dalla zona non fa niente: senza, il browser lo aprirebbe al posto di AURA.
void Function() ascoltaTrascinamento({
  required bool Function(double x, double y) dentro,
  required void Function(bool si) sopra,
  required void Function(List<FileScelto> file) rilascio,
}) {
  bool conFile(web.DragEvent e) {
    final tipi = e.dataTransfer?.types.toDart ?? const <JSString>[];
    return tipi.any((t) => t.toDart == 'Files');
  }

  var passa = false;
  void segna(bool si) {
    if (si == passa) return;
    passa = si;
    sopra(si);
  }

  final muove = ((web.DragEvent e) {
    if (!conFile(e)) return;
    e.preventDefault();
    final si = dentro(e.clientX.toDouble(), e.clientY.toDouble());
    e.dataTransfer?.dropEffect = si ? 'copy' : 'none';
    segna(si);
  }).toJS;
  final esce = ((web.DragEvent e) {
    if (e.relatedTarget == null) segna(false);
  }).toJS;
  final lascia = ((web.DragEvent e) {
    if (!conFile(e)) return;
    e.preventDefault();
    segna(false);
    if (!dentro(e.clientX.toDouble(), e.clientY.toDouble())) return;
    final elenco = e.dataTransfer?.files;
    if (elenco == null) return;
    // l'elenco si svuota alla fine dell'evento: i file si prendono subito, il contenuto si legge dopo
    final file = [for (var i = 0; i < elenco.length; i++) elenco.item(i)!];
    Future.wait([
      for (final f in file) f.arrayBuffer().toDart.then((b) => FileScelto(f.name, b.toDart.asUint8List())),
    ]).then(rilascio, onError: (_) => rilascio(const [])); // una cartella non si legge
  }).toJS;
  web.window.addEventListener('dragover', muove);
  web.window.addEventListener('dragleave', esce);
  web.window.addEventListener('drop', lascia);
  return () {
    web.window.removeEventListener('dragover', muove);
    web.window.removeEventListener('dragleave', esce);
    web.window.removeEventListener('drop', lascia);
  };
}
