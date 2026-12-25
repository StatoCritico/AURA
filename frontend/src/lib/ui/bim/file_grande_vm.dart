import 'file_grande_comune.dart';

/// Fuori dal browser (prove): il file lo dà la prova.
Future<FileGrande?> Function() fileGrandeDiProva = () async => null;

Future<FileGrande?> scegliFileGrande(List<String> estensioni) => fileGrandeDiProva();
