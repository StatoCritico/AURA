import 'dart:typed_data';

import 'scelta_file.dart';

/// Per le prove: una cartella finta al posto di quella del browser.
CartellaLocale? cartellaDiProva;

bool get cartellaLocaleDisponibile => cartellaDiProva != null;

Future<CartellaLocale?> scegliCartellaLocale() async => cartellaDiProva;

class CartellaLocale {
  CartellaLocale(this.nome);

  final String nome;
  final Map<String, Uint8List> file = {};

  Future<void> scrivi(String nome, Uint8List contenuto) async => file[nome] = contenuto;

  Future<List<FileScelto>> leggi({int massimo = 50 * 1024 * 1024}) async =>
      [for (final e in file.entries) FileScelto(e.key, e.value)];
}
