import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'comuni_bim.dart';

const percorsoInformativa = '$percorsoBim/informativa';

/// Formati ammessi per atti, offerte e piani (gli stessi del giornale dei lavori).
const formatiDocumento = ['pdf', 'p7m', 'docx', 'odt', 'xlsx', 'ods', 'zip', 'jpg', 'png', 'txt'];

/// Lo stato della pagina BIM → Gestione informativa: gli interventi, quello aperto (vale per tutte le sottoschede) e i vocabolari.
class StatoInformativa extends ChangeNotifier {
  StatoInformativa(this.api);

  final ApiClient api;
  List<Riga>? elenco;
  Riga? riferimenti;
  Object? errore;

  /// L'intervento aperto, intero (con adempimenti e versioni del capitolato).
  Riga? aperto;

  /// Crescono quando cambiano il capitolato o le offerte: le sottoschede che li confrontano si rileggono.
  int cambiCapitolato = 0, cambiOfferte = 0;
  bool _chiuso = false;

  String? get id => aperto?['id'] as String?;

  /// Il contratto è fra quelli che l'utente può modificare.
  bool get modificabile => aperto?['modificabile'] == true;

  Map<String, String> vocabolario(String nome) =>
      {for (final e in oggettoDi(riferimenti?[nome]).entries) e.key: e.value is Map ? '${(e.value as Map)['nome']}' : '${e.value}'};

  void _avvisa() {
    if (!_chiuso) notifyListeners();
  }

  @override
  void dispose() {
    _chiuso = true;
    super.dispose();
  }

  Future<void> carica() async {
    try {
      riferimenti ??= oggettoDi(await api.get('$percorsoInformativa/riferimenti'));
      elenco = elencoDi(await api.get(percorsoInformativa));
      errore = null;
    } catch (e) {
      errore = e;
    }
    _avvisa();
  }

  Future<void> apri(String id) async {
    aperto = oggettoDi(await api.get('$percorsoInformativa/$id'));
    _avvisa();
  }

  /// Dopo un salvataggio: la testata nuova; l'elenco si rilegge.
  Future<void> salvato(Object? intero) async {
    aperto = oggettoDi(intero);
    _avvisa();
    await carica();
  }

  Future<void> rileggi() async {
    if (id case final String i) await apri(i);
    await carica();
  }

  void capitolatoCambiato() {
    cambiCapitolato++;
    _avvisa();
  }

  void offerteCambiate() {
    cambiOfferte++;
    _avvisa();
  }

  void chiudi() {
    aperto = null;
    _avvisa();
  }
}

/// Il lavoro di un pulsante: l'errore si mostra, non si perde.
Future<bool> tenta(BuildContext context, Future<void> Function() lavoro) async {
  try {
    await lavoro();
    return true;
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return false;
  }
}

/// Un pulsante di modifica: spento con il permesso «Mostra» e sui contratti che l'utente non può modificare.
class SoloSeModificabile extends StatelessWidget {
  const SoloSeModificabile(this.stato, {super.key, required this.child});

  final StatoInformativa stato;
  final Widget child;

  @override
  Widget build(BuildContext context) => AzioneModifica(consultazione: soloConsultazione(context) || !stato.modificabile, child: child);
}

/// Nome e scaricamento di un file caricato.
class DocumentoInformativa extends StatelessWidget {
  const DocumentoInformativa(this.documento, {super.key});

  final Riga documento;

  @override
  Widget build(BuildContext context) => AzioneModifica(
        child: TextButton.icon(
          onPressed: () => salvaFile(apiDi(context), '$percorsoInformativa/documenti/${documento['id']}', testoDi(documento['nome'])),
          icon: const Icon(Icons.attach_file, size: 18),
          label: Text('${testoDi(documento['nome'])} (${dimensioneFile(documento['dimensione'])})', overflow: TextOverflow.ellipsis),
        ),
      );
}

/// Sceglie un file e lo manda; null se non si sceglie niente.
Future<Object?> caricaDocumento(BuildContext context, String percorso, {Map<String, String> campi = const {}}) async {
  final f = await scegliFile(formatiDocumento);
  if (f == null || !context.mounted) return null;
  Object? r;
  final ok = await tenta(context, () async => r = await apiDi(context).postMultipart(percorso, campi: campi, campoFile: 'file', bytes: f.bytes, nomeFile: f.name));
  return ok ? r : null;
}

/// Che cosa fare quando nessun intervento è aperto.
class ServeIntervento extends StatelessWidget {
  const ServeIntervento({super.key, required this.perche, required this.scegli});

  final String perche;
  final VoidCallback scegli;

  @override
  Widget build(BuildContext context) => RiquadroAvviso(
        icona: Icons.fact_check_outlined,
        titolo: 'Apri un intervento',
        righe: [perche],
        azioni: [FilledButton.icon(key: const ValueKey('informativa-scegli'), onPressed: scegli, icon: const Icon(Icons.list), label: const Text('Vai agli interventi'))],
      );
}
