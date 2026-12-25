import 'dart:typed_data';

/// Un file scelto dal computer che si legge a fette: un modello IFC può superare il gigabyte e in memoria ne sta solo
/// un pezzo per volta.
class FileGrande {
  const FileGrande({required this.nome, required this.dimensione, required this.leggi});

  final String nome;
  final int dimensione;

  /// I byte da [da] (compreso) ad [a] (escluso).
  final Future<Uint8List> Function(int da, int a) leggi;
}
