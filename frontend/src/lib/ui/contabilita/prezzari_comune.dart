import 'dart:collection';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../trasparenza/browser.dart' show scaricaBytes;
import 'comune.dart';

const basePrezzari = '$baseContabilita/prezzari';
const formatiPrezzario = ['xpwe', 'xlsx', 'xlsm', 'xls', 'ods', 'csv', 'xml', 'zip'];

typedef Dati = Map<String, dynamic>;
typedef ScegliFile = Future<FileScelto?> Function(List<String> estensioni);
typedef Scarica = void Function(Uint8List bytes, String nome);

/// Prezzari dell'ente e voci scelte, condivisi dalle sezioni della scheda Prezzari.
class StatoPrezzari extends ChangeNotifier {
  StatoPrezzari(this.api, {this.scegli = scegliFile, this.scarica = scaricaBytes});

  final ApiClient api;

  /// Sostituibili nelle prove.
  final ScegliFile scegli;
  final Scarica scarica;

  List<Dati>? prezzari;
  Map<String, String> tipi = const {}, campi = const {};
  Object? errore;
  final LinkedHashMap<int, Dati> scelte = LinkedHashMap();

  /// Prezzario e capitolo da mostrare in Cerca voci.
  String? cercaIn;
  bool _chiuso = false;

  Future<void> carica() async {
    try {
      final r = await api.get(basePrezzari) as Dati;
      prezzari = (r['prezzari'] as List).cast<Dati>();
      tipi = (r['tipi'] as Map).cast<String, String>();
      campi = (r['campi'] as Map).cast<String, String>();
      errore = null;
    } catch (e) {
      errore = e;
    }
    avvisa();
  }

  void avvisa() {
    if (!_chiuso) notifyListeners();
  }

  void scambia(Dati voce) {
    final id = voce['id'] as int;
    if (scelte.remove(id) == null) scelte[id] = voce;
    avvisa();
  }

  Dati? conId(String? id) => prezzari?.where((p) => p['id'] == id).firstOrNull;

  @override
  void dispose() {
    _chiuso = true;
    super.dispose();
  }
}

/// Prezzo senza decimali inutili, almeno due: «5,47», «1,23456».
String prezzo(Object? v) {
  final t = '${v ?? ''}';
  final n = num.tryParse(t);
  if (n == null) return '–';
  final d = t.contains('.') ? t.split('.')[1].replaceAll(RegExp(r'0+$'), '').length : 0;
  return euro(v, decimali: d < 2 ? 2 : d);
}

/// Quantità o percentuale senza zeri finali; vuoto se manca.
String numero(Object? v) {
  final n = num.tryParse('${v ?? ''}');
  if (n == null) return '';
  final t = euro(v, decimali: 5);
  return t.contains(',') ? t.replaceAll(RegExp(r',?0+$'), '') : t;
}

String variazione(Object? v) {
  final n = num.tryParse('${v ?? ''}');
  return n == null ? '–' : '${n > 0 ? '+' : ''}${euro(v)}%';
}

/// Numero dell'utente per l'API; null se la casella è vuota.
String? numeroApiONull(String t) => vuoto(numeroApi(t));

String? vuoto(String t) => t.trim().isEmpty ? null : t.trim();

/// Scelta di un prezzario.
class SceltaPrezzario extends StatelessWidget {
  const SceltaPrezzario({super.key, required this.stato, required this.valore, required this.cambia, this.etichetta = 'Prezzario', this.tutti, this.filtro});

  final StatoPrezzari stato;
  final String? valore;
  final ValueChanged<String?> cambia;
  final String etichetta;

  /// Testo della scelta «nessun filtro»; null se il prezzario è obbligatorio.
  final String? tutti;
  final bool Function(Dati p)? filtro;

  @override
  Widget build(BuildContext context) {
    final elenco = [for (final p in stato.prezzari ?? const <Dati>[]) if (filtro == null || filtro!(p)) p];
    final presente = elenco.any((p) => p['id'] == valore);
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 420),
      child: DropdownButtonFormField<String?>(
        key: ValueKey('$etichetta-${presente ? valore : null}-${elenco.length}'),
        initialValue: presente ? valore : null,
        isExpanded: true,
        decoration: InputDecoration(labelText: etichetta, isDense: true, border: const OutlineInputBorder()),
        items: [
          if (tutti != null) DropdownMenuItem(child: Text(tutti!, overflow: TextOverflow.ellipsis)),
          for (final p in elenco) DropdownMenuItem(value: '${p['id']}', child: Text(nomePrezzario(p), overflow: TextOverflow.ellipsis)),
        ],
        onChanged: cambia,
      ),
    );
  }
}

String nomePrezzario(Dati p) =>
    ['${p['nome']}', if (p['anno'] != null && !'${p['nome']}'.contains('${p['anno']}')) '${p['anno']}', if (p['contratto'] != null) '${p['contratto']}'].join(' · ');

/// Il prezzario applicabile al contratto (contratti.prezzario_id, o quello del suo accordo quadro): {id, nome, anno, territorio, ereditato}.
/// Null se non è indicato o non si può leggere: chi lo usa lascia scegliere.
Future<Dati?> prezzarioDelContratto(ApiClient api, int? contratto) async {
  if (contratto == null) return null;
  try {
    return (await api.get('$baseContabilita/contratti/$contratto') as Dati)['prezzario'] as Dati?;
  } catch (_) {
    return null;
  }
}

/// «superato · 3 contratti»: un'edizione superata resta, perché serve ai contratti che la usano. Null se non c'è niente da dire.
String? statoEdizione(Dati p) {
  final n = p['contratti'] as int? ?? 0;
  final t = [if (p['superato'] == true) 'superato da un\'edizione più recente', if (n > 0) n == 1 ? 'prezzario di un contratto' : 'prezzario di $n contratti'];
  return t.isEmpty ? null : t.join(' · ');
}

/// Validità dell'edizione: evidente solo se non è quella in vigore.
class AvvisoValidita extends StatelessWidget {
  const AvvisoValidita(this.prezzario, {super.key});

  final Dati? prezzario;

  @override
  Widget build(BuildContext context) {
    final v = prezzario?['validita'] as Dati?;
    if (v?['messaggio'] == null) return const SizedBox.shrink();
    final grave = v!['stato'] == 'scaduto' || v['stato'] == 'transitorio' || v['stato'] == 'futuro';
    final colore = grave ? Theme.of(context).colorScheme.error : Theme.of(context).colorScheme.onSurfaceVariant;
    return Row(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
      Icon(grave ? Icons.event_busy_outlined : Icons.event_available_outlined, size: 16, color: colore),
      const SizedBox(width: 6),
      Flexible(child: Text('${v['messaggio']}', style: Theme.of(context).textTheme.bodySmall?.copyWith(color: colore))),
    ]);
  }
}

/// Esporta le voci scelte (POST) e consegna il file al browser.
Future<void> esportaVoci(BuildContext context, StatoPrezzari stato, List<int> ids, String formato, {String titolo = 'Voci scelte'}) async {
  try {
    final b = await stato.api.postBytes('$basePrezzari/voci/esporta', {'ids': ids, 'titolo': titolo}, query: {'formato': formato});
    stato.scarica(b, '${titolo.replaceAll(RegExp(r'[^\w-]+'), '_')}.$formato');
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
  }
}

/// Scarica il prezzario, tutto o un capitolo.
Future<void> esportaPrezzario(BuildContext context, StatoPrezzari stato, Dati p, String formato, {String? capitolo}) async {
  try {
    final b = await stato.api.getBytes('$basePrezzari/${p['id']}/esporta', query: {'formato': formato, 'capitolo': ?capitolo});
    stato.scarica(b, '${'${p['nome']}'.replaceAll(RegExp(r'[^\w-]+'), '_')}.$formato');
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
  }
}

/// Colonne delle voci di un prezzario in «Scarica».
final colonneVoci = <String, Object>{
  'Codice': 'codice', 'Descrizione': 'descrizione', 'U.M.': 'um', 'Prezzo €': (Map v) => num.tryParse('${v['prezzo']}'),
  'Manodopera %': (Map v) => num.tryParse('${v['manodopera']}'), 'Capitolo': 'capitolo', 'Prezzario': 'prezzario', //
};

const formatiUscita = {'xpwe': 'XPWE per PriMus', 'xlsx': 'Excel', 'csv': 'CSV', 'pdf': 'Elenco prezzi PDF'};

String opzioniJson(Map<String, Object?> o) => jsonEncode(o);

/// Casella di testo con bordo e larghezza massima, per i moduli che vanno a capo.
class Casella extends StatelessWidget {
  const Casella(this.controllore, this.etichetta, {super.key, this.larghezza = 200, this.righe = 1, this.suggerimento, this.cambia, this.aiuto, this.attiva = true});

  final TextEditingController controllore;
  final String etichetta;
  final double larghezza;
  final int righe;
  final String? suggerimento, aiuto;
  final ValueChanged<String>? cambia;
  final bool attiva;

  @override
  Widget build(BuildContext context) => ConstrainedBox(
        constraints: BoxConstraints(maxWidth: larghezza),
        child: TextField(
          controller: controllore,
          maxLines: righe,
          minLines: 1,
          enabled: attiva,
          onChanged: cambia,
          decoration: InputDecoration(labelText: etichetta, hintText: suggerimento, helperText: aiuto, helperMaxLines: 3, isDense: true, border: const OutlineInputBorder()),
        ),
      );
}

/// Finestra che su un telefono occupa tutto lo schermo.
class FinestraLarga extends StatelessWidget {
  const FinestraLarga({super.key, required this.titolo, required this.child, required this.azioni, this.larghezza = 1000});

  final String titolo;
  final Widget child;
  final List<Widget> azioni;
  final double larghezza;

  @override
  Widget build(BuildContext context) {
    final piccolo = MediaQuery.sizeOf(context).width < 700;
    return Dialog(
      insetPadding: piccolo ? EdgeInsets.zero : const EdgeInsets.all(24),
      shape: piccolo ? const RoundedRectangleBorder() : null,
      child: ConstrainedBox(
        constraints: BoxConstraints(maxWidth: larghezza),
        child: Padding(
          padding: EdgeInsets.all(piccolo ? 12 : 20),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(titolo, style: Theme.of(context).textTheme.titleLarge),
            const SizedBox(height: 12),
            Flexible(child: SingleChildScrollView(child: child)),
            const SizedBox(height: 12),
            Wrap(alignment: WrapAlignment.end, spacing: 8, runSpacing: 8, children: azioni),
          ]),
        ),
      ),
    );
  }
}
