import 'dart:async';
import 'dart:math';

import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import 'comuni_bim.dart';
import 'file_grande.dart';

/// Caricamento a pezzi di un modello IFC (nginx ammette 25 MB per richiesta): `POST /caricamenti`, un `PUT` per pezzo,
/// poi [alTermine] crea la versione. Continua cambiando scheda; uno per volta ([corrente]). Un pezzo che non passa si
/// riprova tre volte (rete dell'ufficio o del cantiere che cade per un momento).
class CaricamentoBim extends ChangeNotifier {
  CaricamentoBim._(this.api, this.file, this.alTermine, this.tipo);

  static const pezzoPredefinito = 8 * 1024 * 1024;
  static const tentativi = 3;

  /// Quello in corso, o l'ultimo finito finché non lo si chiude.
  static final corrente = ValueNotifier<CaricamentoBim?>(null);

  static bool get occupato => corrente.value?.inCorso ?? false;

  final ApiClient api;
  final FileGrande file;
  final Future<void> Function(String caricamentoId) alTermine;

  /// `ifc` o `nuvola` (rilievi): il server ammette formati e dimensioni diversi.
  final String tipo;

  int inviati = 0;
  bool inCorso = true;
  bool annullato = false;
  String? errore;

  /// Attesa fra un tentativo e l'altro (le prove la azzerano).
  static Duration pausa = const Duration(seconds: 2);

  double get avanzamento => file.dimensione == 0 ? 1 : inviati / file.dimensione;

  static CaricamentoBim avvia(ApiClient api, FileGrande file, Future<void> Function(String caricamentoId) alTermine,
      {String tipo = 'ifc'}) {
    final c = CaricamentoBim._(api, file, alTermine, tipo);
    corrente.value = c;
    c._esegui();
    return c;
  }

  void annulla() {
    annullato = true;
    notifyListeners();
  }

  void chiudi() {
    if (identical(corrente.value, this) && !inCorso) corrente.value = null;
  }

  /// L'elenco non ha più niente in lavorazione: «la conversione parte da sola» non serve più. Un errore resta finché non si chiude.
  static void tuttoPronto() {
    final c = corrente.value;
    if (c != null && c.errore == null) c.chiudi();
  }

  Future<void> _esegui() async {
    String? id;
    try {
      if (file.dimensione == 0) throw ApiException(422, 'Il file «${file.nome}» è vuoto.');
      final r = oggettoDi(await api.post('$percorsoBim/caricamenti', {if (tipo != 'ifc') 'tipo': tipo, 'nome': file.nome, 'dimensione': file.dimensione}));
      id = '${r['id']}';
      final pezzo = max(1, (r['pezzo'] as num?)?.toInt() ?? pezzoPredefinito);
      for (var n = 0, da = 0; da < file.dimensione && !annullato; n++, da += pezzo) {
        final a = min(da + pezzo, file.dimensione);
        final byte = await file.leggi(da, a);
        for (var prova = 1; !annullato; prova++) {
          try {
            await api.putBytes('$percorsoBim/caricamenti/$id/$n', byte);
            break;
          } catch (e) {
            // un rifiuto dell'API (4xx) non cambia riprovando
            if (prova >= tentativi || (e is ApiException && e.status < 500)) rethrow;
            await Future<void>.delayed(pausa * prova);
          }
        }
        if (annullato) break;
        inviati = a;
        notifyListeners();
      }
      if (!annullato) await alTermine(id);
    } catch (e) {
      if (!annullato) errore = '$e';
    }
    if ((annullato || errore != null) && id != null) {
      // i pezzi già arrivati non servono più; se il server non li toglie subito lo fa la sua pulizia
      try {
        await api.delete('$percorsoBim/caricamenti/$id');
      } catch (_) {}
    }
    inCorso = false;
    notifyListeners();
    if (annullato) chiudi();
  }
}

/// Avanzamento del caricamento in corso, con «Annulla»; niente se non ce n'è uno.
class BarraCaricamento extends StatelessWidget {
  const BarraCaricamento({super.key});

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<CaricamentoBim?>(
        valueListenable: CaricamentoBim.corrente,
        builder: (context, c, _) => c == null
            ? const SizedBox.shrink()
            : ListenableBuilder(listenable: c, builder: (context, _) => _riga(context, c)),
      );

  Widget _riga(BuildContext context, CaricamentoBim c) {
    final tema = Theme.of(context);
    final completo = !c.inCorso && c.errore == null;
    final testo = c.errore != null
        ? '${c.file.nome}: ${c.errore}'
        : c.annullato
            ? 'Annullamento di ${c.file.nome}…'
            : completo
                ? '${c.file.nome} caricato: la ${c.tipo == 'nuvola' ? 'preparazione' : 'conversione'} parte da sola.'
                : '${c.file.nome}: ${dimensioneFile(c.inviati)} di ${dimensioneFile(c.file.dimensione)} '
                    '(${(c.avanzamento * 100).floor()}%)';
    return Material(
      key: const ValueKey('caricamento'),
      color: c.errore != null ? tema.colorScheme.errorContainer : tema.colorScheme.secondaryContainer,
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 8, 4),
          child: Row(children: [
            Expanded(child: Semantics(liveRegion: !c.inCorso, child: Text(testo))),
            if (c.inCorso)
              TextButton(onPressed: c.annullato ? null : c.annulla, child: const Text('Annulla'))
            else
              IconButton(tooltip: 'Chiudi', icon: const Icon(Icons.close), onPressed: c.chiudi),
          ]),
        ),
        if (c.inCorso) LinearProgressIndicator(value: c.avanzamento, semanticsLabel: 'Caricamento del modello'),
      ]),
    );
  }
}

/// Estensioni dei modelli che si caricano.
const estensioniIfc = ['ifc', 'ifczip'];

/// Avvisa se c'è già un caricamento; true se se ne può avviare un altro.
bool caricamentoLibero(BuildContext context) {
  if (!CaricamentoBim.occupato) return true;
  mostraMessaggio(context, 'C\'è già un caricamento in corso: attendi che finisca o annullalo.');
  return false;
}
