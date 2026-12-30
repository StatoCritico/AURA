import 'scelta_file.dart';

/// Ascolta i file trascinati: [dentro] dice se il punto (nelle coordinate della finestra) è nella zona che li accetta, [sopra] se
/// un file ci sta passando sopra, [rilascio] riceve i file già letti. Restituisce la funzione che smette di ascoltare.
void Function() ascoltaTrascinamento({
  required bool Function(double x, double y) dentro,
  required void Function(bool si) sopra,
  required void Function(List<FileScelto> file) rilascio,
}) =>
    () {};
