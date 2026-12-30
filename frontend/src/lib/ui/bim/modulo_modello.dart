import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import 'api_bim.dart';
import 'archivio.dart';
import 'caricamento.dart';
import 'comuni_bim.dart';
import 'file_grande.dart';
import 'nota_versione.dart';
import 'sedi.dart';

/// Il modello creato e da dove arriva la sua prima versione: un file del computer o un percorso dell'archivio.
typedef ModelloNuovo = ({String modelloId, FileGrande? file, String? percorso, String nota});

/// I dati di un modello nel modulo.
class _Dati {
  _Dati({required this.sede, Riga m = const {}})
      : titolo = TextEditingController(text: testoDi(m['titolo'])),
        note = TextEditingController(text: testoDi(m['note'])),
        disciplina = m['disciplina'] as String? ?? 'architettonico',
        fase = m['fase'] as String? ?? 'stato_di_fatto',
        padiglione = m['padiglione_id'],
        contratto = m['contratto_id'],
        nomeContratto = testoDi(m['contratto'] ?? m['contratto_codice'] ?? m['contratto_id']),
        nomePadiglione = testoDi(m['padiglione'] ?? m['padiglione_nome'] ?? m['padiglione_id']);

  Riga sede;
  final TextEditingController titolo;
  final TextEditingController note;
  String disciplina;
  String fase;
  Object? padiglione;
  Object? contratto;
  String nomeContratto;
  String nomePadiglione;
  List<Riga>? padiglioni; // null: non letti (o non visibili al gruppo)

  Riga get json => {
        'sede_id': sede['id'],
        'titolo': titolo.text.trim(),
        'disciplina': disciplina,
        'fase': fase,
        'padiglione_id': padiglione,
        'contratto_id': contratto,
        'note': note.text.trim().isEmpty ? null : note.text.trim(),
      };

  Future<void> leggiPadiglioni(ApiClient api) async {
    try {
      padiglioni = await ApiBim(api).padiglioni('${sede['id']}');
    } catch (_) {
      padiglioni = null; // senza il permesso su Patrimonio il padiglione resta quello che è
    }
  }

  void controlla() {
    if (titolo.text.trim().isEmpty) throw 'Scrivi il titolo del modello.';
  }
}

/// I campi comuni a «Nuovo modello» e «Modifica i dati».
Widget _campi(BuildContext context, StateSetter aggiorna, _Dati d, {bool cambiaSede = false}) {
  final api = apiDi(context);
  const spazio = SizedBox(height: 12);
  return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    TextField(
      key: const ValueKey('modello-titolo'),
      controller: d.titolo,
      decoration: const InputDecoration(labelText: 'Titolo', isDense: true),
    ),
    spazio,
    SceltaBim(
      etichetta: 'Disciplina',
      valore: d.disciplina,
      voci: disciplineBim,
      onCambia: (v) => aggiorna(() => d.disciplina = v ?? 'altro'),
    ),
    spazio,
    SceltaBim(
      etichetta: 'Fase',
      valore: d.fase,
      voci: fasiBim,
      onCambia: (v) => aggiorna(() => d.fase = v ?? 'stato_di_fatto'),
    ),
    spazio,
    CampoCollegato(
      etichetta: 'Sede',
      valore: nomeSede(d.sede),
      onScegli: !cambiaSede
          ? null
          : () async {
              final s = await sceglieSede(context);
              if (s == null) return;
              d.sede = s;
              d.padiglione = null;
              d.nomePadiglione = '';
              await d.leggiPadiglioni(api);
              aggiorna(() {});
            },
    ),
    spazio,
    if (d.padiglioni?.isNotEmpty ?? false)
      SceltaBim(
        etichetta: 'Padiglione',
        tutti: 'Tutta la sede',
        valore: d.padiglione == null ? null : '${d.padiglione}',
        voci: {for (final p in d.padiglioni!) '${p['id']}': testoDi(p['etichetta'])},
        onCambia: (v) => aggiorna(() => d.padiglione = v == null ? null : int.tryParse(v) ?? v),
      )
    else
      CampoCollegato(
        etichetta: 'Padiglione',
        valore: d.nomePadiglione.isEmpty ? 'Tutta la sede' : d.nomePadiglione,
      ),
    spazio,
    CampoCollegato(
      etichetta: 'Contratto (facoltativo)',
      valore: d.nomeContratto,
      onScegli: () async {
        final c = await scegliContratto(context);
        if (c != null) {
          aggiorna(() {
            d.contratto = c['id'];
            d.nomeContratto = testoContratto(c).$1;
          });
        }
      },
      onTogli: d.contratto == null
          ? null
          : () => aggiorna(() {
                d.contratto = null;
                d.nomeContratto = '';
              }),
    ),
    spazio,
    TextField(
      controller: d.note,
      minLines: 1,
      maxLines: 4,
      decoration: const InputDecoration(labelText: 'Note', isDense: true),
    ),
  ]);
}

Future<Riga?> scegliContratto(BuildContext context) => cercaVoce(
      context,
      titolo: 'Scegli il contratto',
      suggerimento: 'Codice, oggetto o CIG',
      cerca: ApiBim(apiDi(context)).contratti,
      testo: testoContratto,
    );

/// Un campo che rimanda a un'altra voce (sede, contratto): valore e pulsanti «Scegli» e «Togli».
class CampoCollegato extends StatelessWidget {
  const CampoCollegato({super.key, required this.etichetta, required this.valore, this.onScegli, this.onTogli});

  final String etichetta;
  final String valore;
  final VoidCallback? onScegli;
  final VoidCallback? onTogli;

  @override
  Widget build(BuildContext context) => InputDecorator(
        isEmpty: false,
        decoration: InputDecoration(
          labelText: etichetta,
          isDense: true,
          floatingLabelBehavior: FloatingLabelBehavior.always,
          suffixIcon: onScegli == null && onTogli == null
              ? null
              : Row(mainAxisSize: MainAxisSize.min, children: [
                  if (onTogli != null)
                    IconButton(tooltip: 'Togli: $etichetta', icon: const Icon(Icons.clear, size: 18), onPressed: onTogli),
                  if (onScegli != null)
                    IconButton(tooltip: 'Scegli: $etichetta', icon: const Icon(Icons.search, size: 18), onPressed: onScegli),
                ]),
        ),
        child: Text(valore.isEmpty ? '–' : valore, maxLines: 2, overflow: TextOverflow.ellipsis),
      );
}

/// «Nuovo modello»: i dati e il file (computer o archivio). Il modello nasce al salvataggio; il file si carica dopo,
/// con l'avanzamento in pagina.
Future<ModelloNuovo?> apriNuovoModello(BuildContext context, {required Riga sede}) async {
  final api = apiDi(context);
  final d = _Dati(sede: sede);
  await d.leggiPadiglioni(api);
  if (!context.mounted) return null;
  FileGrande? file;
  String? percorso;
  final nota = TextEditingController();
  var testoNota = '';
  String? creato;
  void titoloDa(String nome) {
    if (d.titolo.text.trim().isEmpty) {
      d.titolo.text = nome.split('/').last.replaceFirst(RegExp(r'\.ifc(zip)?$', caseSensitive: false), '');
    }
  }

  final ok = await apriModulo(
    context,
    titolo: 'Nuovo modello',
    etichettaSalva: 'Crea e carica',
    contenuto: (context, aggiorna) => LiberaAllaFine([d.titolo, d.note, nota],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('File IFC (.ifc o .ifczip)', style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 8, children: [
            OutlinedButton.icon(
              key: const ValueKey('modello-file'),
              onPressed: () async {
                final f = await scegliFileGrande(estensioniIfc);
                if (f == null) return;
                aggiorna(() {
                  file = f;
                  percorso = null;
                  titoloDa(f.nome);
                });
              },
              icon: const Icon(Icons.upload_file),
              label: const Text('Dal computer'),
            ),
            OutlinedButton.icon(
              key: const ValueKey('modello-archivio'),
              onPressed: () async {
                final p = await scegliDallArchivio(context);
                if (p == null) return;
                aggiorna(() {
                  percorso = p;
                  file = null;
                  titoloDa(p);
                });
              },
              icon: const Icon(Icons.folder_open_outlined),
              label: const Text('Prendi dall\'archivio'),
            ),
          ]),
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Text(file != null
                ? '${file!.nome} (${dimensioneFile(file!.dimensione)})'
                : (percorso ?? 'Nessun file scelto')),
          ),
          _campi(context, aggiorna, d),
          const SizedBox(height: 12),
          campoNotaVersione(nota),
        ])),
    salva: () async {
      if (file == null && percorso == null) throw 'Scegli il file IFC.';
      d.controlla();
      testoNota = nota.text.trim();
      // se il primo tentativo ha creato il modello ma poi si riprova, non se ne crea un altro
      creato ??= '${oggettoDi(await api.post('$percorsoBim/modelli', d.json))['id']}';
    },
  );
  return ok && creato != null ? (modelloId: creato!, file: file, percorso: percorso, nota: testoNota) : null;
}

/// «Modifica i dati»: anche la sede, se il modello è finito in quella sbagliata.
Future<bool> apriModificaModello(BuildContext context, Riga modello) async {
  final api = apiDi(context);
  final sede = modello['sede'] is Map
      ? oggettoDi(modello['sede'])
      : <String, dynamic>{'id': modello['sede_id'], 'nome': testoDi(modello['sede'] ?? modello['sede_nome'] ?? modello['sede_id'])};
  final d = _Dati(sede: sede, m: modello);
  await d.leggiPadiglioni(api);
  if (!context.mounted) return false;
  return apriModulo(
    context,
    titolo: 'Dati del modello',
    contenuto: (context, aggiorna) =>
        LiberaAllaFine([d.titolo, d.note], child: _campi(context, aggiorna, d, cambiaSede: true)),
    salva: () async {
      d.controlla();
      await api.patch('$percorsoBim/modelli/${modello['id']}', d.json);
    },
  );
}
