import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';

const idOntologia = 'ontologia';

/// BIM → Verifica progetto → IDS: i requisiti informativi dell'ente (IDS 1.0 di buildingSMART). Il primo è ricavato
/// dall'ontologia; gli altri si caricano, con le loro versioni. Si eseguono sui modelli della sede, dal server.
class IdsArchivioBim extends StatefulWidget {
  const IdsArchivioBim({super.key});

  @override
  State<IdsArchivioBim> createState() => _IdsArchivioBimState();
}

class _IdsArchivioBimState extends State<IdsArchivioBim> {
  late Future<List<Riga>> _elenco = _leggi();

  Future<List<Riga>> _leggi() async => elencoDi(await apiDi(context).get('$percorsoBim/ids'), 'ids');

  void _carica() => setState(() {
        _elenco = _leggi();
      });

  /// Sceglie il file e chiede titolo e note (una versione nuova: solo la nota).
  Future<void> _file([Riga? ids]) async {
    final f = await scegliFile(const ['ids', 'xml']);
    if (f == null || !mounted) return;
    final titolo = TextEditingController();
    final note = TextEditingController();
    final api = apiDi(context);
    final ok = await apriModulo(
      context,
      titolo: ids == null ? 'Nuovo IDS' : 'Nuova versione di «${ids['titolo']}»',
      etichettaSalva: 'Carica',
      contenuto: (context, _) => LiberaAllaFine([titolo, note],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('File: ${f.name} (${dimensioneFile(f.bytes.length)})'),
            const SizedBox(height: 12),
            if (ids == null) ...[
              TextField(
                key: const ValueKey('ids-titolo'),
                controller: titolo,
                decoration: const InputDecoration(labelText: 'Titolo', helperText: 'Vuoto: quello scritto nel file', isDense: true),
              ),
              const SizedBox(height: 12),
            ],
            TextField(
              key: const ValueKey('ids-note'),
              controller: note,
              minLines: 2,
              maxLines: 5,
              decoration: InputDecoration(labelText: ids == null ? 'Note (facoltative)' : 'Che cosa cambia (facoltativo)', isDense: true),
            ),
          ])),
      salva: () => api.postMultipart(
        ids == null ? '$percorsoBim/ids' : '$percorsoBim/ids/${ids['id']}/versioni',
        campi: ids == null ? {'titolo': titolo.text.trim(), 'note': note.text.trim()} : {'nota': note.text.trim()},
        campoFile: 'file',
        bytes: f.bytes,
        nomeFile: f.name,
      ),
    );
    if (ok && mounted) {
      mostraMessaggio(context, ids == null ? 'IDS nell\'archivio' : 'Versione nuova nell\'archivio');
      _carica();
    }
  }

  Future<void> _modifica(Riga ids) async {
    final titolo = TextEditingController(text: testoDi(ids['titolo']));
    final note = TextEditingController(text: testoDi(ids['note']));
    final api = apiDi(context);
    final ok = await apriModulo(
      context,
      titolo: 'Titolo e note',
      contenuto: (context, _) => LiberaAllaFine([titolo, note],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(controller: titolo, decoration: const InputDecoration(labelText: 'Titolo', isDense: true)),
            const SizedBox(height: 12),
            TextField(controller: note, minLines: 2, maxLines: 5, decoration: const InputDecoration(labelText: 'Note', isDense: true)),
          ])),
      salva: () async {
        if (titolo.text.trim().isEmpty) throw 'Serve un titolo.';
        await api.patch('$percorsoBim/ids/${ids['id']}', {'titolo': titolo.text.trim(), 'note': note.text.trim()});
      },
    );
    if (ok && mounted) _carica();
  }

  Future<void> _elimina(Riga ids) async {
    if (!await conferma(context, 'Eliminare «${ids['titolo']}»?',
            'Le verifiche già fatte restano. Le automazioni che lo usano salteranno questo controllo.') ||
        !mounted) {
      return;
    }
    try {
      await apiDi(context).delete('$percorsoBim/ids/${ids['id']}');
      if (mounted) _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _esegui(List<Riga> tutti, Riga ids) async {
    if (await eseguiIds(context, tutti, scelto: '${ids['id']}') && mounted) {
      mostraMessaggio(context, 'Controllo avviato: gli esiti compaiono in «Verifiche»');
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<List<Riga>>(
        future: _elenco,
        riprova: _carica,
        builder: (context, tutti) => ListView(padding: const EdgeInsets.fromLTRB(12, 8, 12, 24), children: [
          Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
            AzioneModifica(
              child: FilledButton.icon(
                key: const ValueKey('ids-carica'),
                onPressed: _file,
                icon: const Icon(Icons.upload_file),
                label: const Text('Carica un IDS'),
              ),
            ),
            IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _carica),
            ScaricaTabella.mappe(titolo: 'Archivio degli IDS', elenco: tutti, colonne: {
              'Titolo': 'titolo',
              'Versione': 'numero',
              'Specifiche': 'specifiche',
              'Specifiche non eseguibili': 'con_problemi',
              'Versioni IFC': (x) => vociDi(x['versioni_ifc']).join(', '),
              'File': 'nome_file',
              'Caricato il': 'caricato_il',
              'Caricato da': 'creato_da',
              'Note': 'note',
            }),
          ]),
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 8),
            child: Text('Un IDS dice quali informazioni devono avere gli elementi di un modello. Qui si conserva una volta sola: '
                'si esegue sui modelli della sede, si sceglie dal Visualizzatore e si usa nelle automazioni.'),
          ),
          if (tutti.isEmpty)
            const Padding(
              padding: EdgeInsets.all(16),
              child: Text('L\'archivio è vuoto. Carica un file .ids, oppure descrivi le proprietà attese in Configurazione → Ontologia: '
                  'l\'IDS corrispondente compare qui da solo.', textAlign: TextAlign.center),
            ),
          for (final x in tutti) _riga(context, tutti, x),
        ]),
      );

  Widget _riga(BuildContext context, List<Riga> tutti, Riga x) {
    final ontologia = x['id'] == idOntologia;
    final id = '${x['id']}';
    final problemi = (x['con_problemi'] as num?) ?? 0;
    return Card(
      key: ValueKey('ids-$id'),
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(4, 4, 8, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          ListTile(
            leading: Icon(ontologia ? Icons.account_tree_outlined : Icons.fact_check_outlined),
            title: Text(testoDi(x['titolo'])),
            subtitle: Text([
              if (ontologia) 'ricavato dall\'ontologia, sempre aggiornato' else 'versione ${x['numero']}',
              '${x['specifiche'] ?? 0} specifiche',
              if (vociDi(x['versioni_ifc']).isNotEmpty) vociDi(x['versioni_ifc']).join(', '),
              if (!ontologia) dataOra(x['caricato_il']),
              testoDi(x['note']),
            ].where((s) => s.isNotEmpty).join(' · ')),
            onTap: () => apriSpecifiche(context, id),
          ),
          if (problemi > 0)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: Text(
                problemi == 1 ? '1 specifica non si può eseguire: apri per sapere perché' : '$problemi specifiche non si possono eseguire: apri per sapere perché',
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
          Padding(
            padding: const EdgeInsets.only(left: 12),
            child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              AzioneModifica(
                child: FilledButton.tonalIcon(
                  key: ValueKey('ids-esegui-$id'),
                  onPressed: () => _esegui(tutti, x),
                  icon: const Icon(Icons.play_arrow),
                  label: const Text('Esegui'),
                ),
              ),
              TextButton(key: ValueKey('ids-specifiche-$id'), onPressed: () => apriSpecifiche(context, id), child: const Text('Specifiche')),
              AzioneModifica(
                child: IconButton(
                  tooltip: 'Scarica il file .ids',
                  icon: const Icon(Icons.download_outlined),
                  onPressed: () => salvaFile(apiDi(context), '$percorsoBim/ids/$id/file', '${testoDi(x['titolo'])}.ids'),
                ),
              ),
              if (!ontologia) ...[
                AzioneModifica(
                  child: IconButton(
                      key: ValueKey('ids-versione-$id'), tooltip: 'Carica una versione nuova', icon: const Icon(Icons.upload_file), onPressed: () => _file(x)),
                ),
                AzioneModifica(
                  child: IconButton(tooltip: 'Titolo e note', icon: const Icon(Icons.edit_outlined), onPressed: () => _modifica(x)),
                ),
                AzioneModifica(
                  child: IconButton(key: ValueKey('ids-elimina-$id'), tooltip: 'Elimina', icon: const IconaElimina(), onPressed: () => _elimina(x)),
                ),
              ],
            ]),
          ),
        ]),
      ),
    );
  }
}

/// Le specifiche di un IDS in italiano, con le versioni del file.
Future<void> apriSpecifiche(BuildContext context, String id) async {
  final api = apiDi(context);
  int? versione;
  Future<Riga> leggi() async =>
      oggettoDi(await api.get('$percorsoBim/ids/$id', query: {if (versione != null) 'versione': '$versione'}));
  var dati = leggi();
  await apriModulo(
    context,
    titolo: 'Specifiche',
    larghezza: 760,
    contenuto: (context, aggiorna) => Caricamento<Riga>(
      future: dati,
      riprova: () => aggiorna(() => dati = leggi()),
      builder: (context, x) {
        final tema = Theme.of(context);
        final info = oggettoDi(x['info']);
        final specifiche = elencoDi(x['elenco_specifiche']);
        final versioni = elencoDi(x['elenco_versioni']);
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(testoDi(x['titolo']), style: tema.textTheme.titleMedium),
          if (testoDi(info['descrizione']).isNotEmpty) Text(testoDi(info['descrizione'])),
          if ([info['autore'], info['data']].any((v) => testoDi(v).isNotEmpty))
            Text([testoDi(info['autore']), testoDi(info['data'])].where((v) => v.isNotEmpty).join(' · '), style: tema.textTheme.bodySmall),
          if (versioni.length > 1)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: SceltaBim(
                etichetta: 'Versione del file',
                valore: '${versione ?? versioni.first['numero']}',
                voci: {
                  for (final v in versioni)
                    '${v['numero']}': ['Versione ${v['numero']}', dataOra(v['creato_il']), testoDi(v['nota'])].where((s) => s.isNotEmpty).join(' · '),
                },
                onCambia: (v) => aggiorna(() {
                  versione = int.tryParse(v ?? '');
                  dati = leggi();
                }),
              ),
            ),
          Align(
            alignment: Alignment.centerLeft,
            child: ScaricaTabella.mappe(titolo: 'Specifiche ${testoDi(x['titolo'])}', compatto: true, elenco: specifiche, colonne: {
              'Specifica': 'nome',
              'Descrizione': 'descrizione',
              'Obbligo': 'obbligo_testo',
              'Si applica a': (s) => vociDi(s['si_applica_a']).join('; '),
              'Richiede': (s) => vociDi(s['richiede']).join('; '),
              'Versioni IFC': (s) => vociDi(s['versioni_ifc']).join(', '),
              'Non eseguibile perché': (s) => vociDi(s['problemi']).join('; '),
            }),
          ),
          for (final a in vociDi(x['avvisi']).take(20))
            Padding(padding: const EdgeInsets.only(bottom: 4), child: Text('Nota: $a', style: tema.textTheme.bodySmall)),
          for (final s in specifiche)
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              childrenPadding: const EdgeInsets.only(left: 12, bottom: 12),
              expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
              shape: const Border(),
              initiallyExpanded: specifiche.length <= 4,
              title: Text(testoDi(s['nome'])),
              subtitle: Text([testoDi(s['descrizione']), vociDi(s['versioni_ifc']).join(', ')].where((v) => v.isNotEmpty).join(' · ')),
              children: [
                for (final p in vociDi(s['problemi']))
                  Text('Non si può eseguire: $p', style: TextStyle(color: tema.colorScheme.error)),
                Text('${s['obbligo_testo']}. Si applica a:'),
                for (final f in vociDi(s['si_applica_a'])) Text('•  $f'),
                if (vociDi(s['richiede']).isNotEmpty) const Text('Richiede:'),
                for (final f in vociDi(s['richiede'])) Text('•  $f'),
                if (testoDi(s['requisiti']).isNotEmpty) Text(testoDi(s['requisiti'])),
                for (final i in vociDi(s['istruzioni'])) Text('$i', style: tema.textTheme.bodySmall),
              ],
            ),
        ]);
      },
    ),
  );
}

/// Sceglie IDS e modelli della sede (l'ultima versione pronta di ognuno) e mette in coda i controlli sul server.
Future<bool> eseguiIds(BuildContext context, List<Riga> tutti, {required String scelto}) async {
  final stato = context.read<StatoBim>();
  final api = apiDi(context);
  if (stato.sedeId == null) {
    mostraMessaggio(context, 'Scegli prima la sede: gli IDS si eseguono sui suoi modelli.');
    return false;
  }
  final List<(Riga, Riga)> pronti;
  try {
    pronti = [
      for (final m in await ApiBim(api).modelli(stato.sedeId!))
        if (versioniDi(m).where((v) => v['stato'] == 'pronto').firstOrNull case final v?) (m, v),
    ];
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return false;
  }
  if (!context.mounted) return false;
  if (pronti.isEmpty) {
    mostraMessaggio(context, 'Nessun modello pronto per questa sede: caricane uno dalla scheda Modelli.');
    return false;
  }
  final ids = {scelto};
  // quelli aperti nel Visualizzatore, altrimenti tutti
  final aperti = {for (final (_, v) in pronti) if (stato.eAperto('${v['id']}')) '${v['id']}'};
  final versioni = aperti.isNotEmpty ? aperti : {for (final (_, v) in pronti.take(20)) '${v['id']}'};
  return apriModulo(
    context,
    titolo: 'Esegui gli IDS',
    etichettaSalva: 'Avvia',
    contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Modelli', style: Theme.of(context).textTheme.titleSmall),
      const SizedBox(height: 4),
      Wrap(spacing: 6, runSpacing: 4, children: [
        for (final (m, v) in pronti)
          FilterChip(
            key: ValueKey('ids-modello-${m['id']}'),
            avatar: Icon(iconaDisciplina(m['disciplina']), size: 16),
            label: Text('${m['titolo']} (v${v['numero']})'),
            selected: versioni.contains('${v['id']}'),
            onSelected: (s) => aggiorna(() => s ? versioni.add('${v['id']}') : versioni.remove('${v['id']}')),
          ),
      ]),
      const SizedBox(height: 12),
      Text('IDS', style: Theme.of(context).textTheme.titleSmall),
      const SizedBox(height: 4),
      Wrap(spacing: 6, runSpacing: 4, children: [
        for (final x in tutti)
          FilterChip(
            key: ValueKey('ids-scelto-${x['id']}'),
            label: Text(testoDi(x['titolo'])),
            selected: ids.contains('${x['id']}'),
            onSelected: (s) => aggiorna(() => s ? ids.add('${x['id']}') : ids.remove('${x['id']}')),
          ),
      ]),
      const SizedBox(height: 12),
      Text('Una verifica per ogni IDS, su tutti i modelli scelti insieme: «ce ne vuole almeno uno» vale se è in uno qualsiasi.',
          style: Theme.of(context).textTheme.bodySmall),
    ]),
    salva: () async {
      if (versioni.isEmpty) throw 'Scegli almeno un modello.';
      if (versioni.length > 20) throw 'Al massimo 20 modelli insieme.';
      if (ids.isEmpty) throw 'Scegli almeno un IDS.';
      await api.post('$percorsoBim/ids/esegui', {'ids': [...ids], 'versioni': [...versioni], 'sede_id': stato.sede?['id']});
    },
  );
}
