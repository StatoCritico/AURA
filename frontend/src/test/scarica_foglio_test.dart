// AURA: formati del menu «Scarica» di un atto di testo e di un modello Excel.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:atti_pa/ui/bozze/bozza_editor_page.dart';

List<(String, bool)> _valori(List<PopupMenuEntry<(String, bool)>> voci) =>
    [for (final v in voci) if (v is PopupMenuItem<(String, bool)> && v.value != null) v.value!];

void main() {
  test('atto di testo: ODT, DOCX, PDF e omissis', () {
    final v = _valori(vociScarica(foglio: false, conCartella: true));
    expect(v.take(5), [('odt', false), ('docx', false), ('pdf', false), ('pdfa', false), ('pdfa', true)]);
    expect(v.skip(5), [('archivia-odt', false), ('archivia-docx', false), ('archivia-pdfa', false)]);
  });

  test('modello Excel: xlsx, ods e PDF, senza omissis', () {
    final v = _valori(vociScarica(foglio: true, conCartella: true));
    expect(v.take(4), [('xlsx', false), ('ods', false), ('pdf', false), ('pdfa', false)]);
    expect(v.skip(4), [('archivia-xlsx', false), ('archivia-ods', false), ('archivia-pdfa', false)]);
  });

  test('senza cartella non si salva', () {
    expect(_valori(vociScarica(foglio: true, conCartella: false)).length, 4);
  });
}
