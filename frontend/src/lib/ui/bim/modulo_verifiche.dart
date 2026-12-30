import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'api_bim.dart';
import 'classi_it.dart';
import 'comuni_bim.dart';
import 'esito_ontologia.dart';
import 'gruppi_elementi.dart' show descriviFiltri;
import 'stato_bim.dart';

const tipiClash = <String, String>{
  'rigido': 'Elementi che si compenetrano',
  'distanza': 'Elementi troppo vicini',
  'duplicati': 'Elementi doppi, uno sull\'altro',
};

/// I modelli della sede con almeno una versione pronta: (modello, versioni pronte dalla più recente).
Future<List<(Riga, List<Riga>)>> _pronti(BuildContext context) async {
  final stato = context.read<StatoBim>();
  final modelli = await ApiBim(apiDi(context)).modelli(stato.sedeId!);
  return [
    for (final m in modelli)
      if ([for (final v in versioniDi(m)) if (v['stato'] == 'pronto') v] case final pronte when pronte.isNotEmpty) (m, pronte),
  ];
}

/// Legge i modelli pronti e avvisa se non ce ne sono.
Future<List<(Riga, List<Riga>)>?> _leggiPronti(BuildContext context) async {
  try {
    final p = await _pronti(context);
    if (!context.mounted) return null;
    if (p.isNotEmpty) return p;
    mostraMessaggio(context, 'Nessun modello pronto per questa sede: caricane uno dalla scheda Modelli.');
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
  }
  return null;
}

/// Le classi IFC contate nella versione (statistiche della conversione), dalla più numerosa.
List<String> classiDi(Riga versione) {
  final c = oggettoDi(versione['statistiche'])['classi'];
  if (c is Map) {
    final voci = c.entries.toList()..sort((a, b) => ((b.value as num?) ?? 0).compareTo((a.value as num?) ?? 0));
    return [for (final e in voci) '${e.key}'];
  }
  return [for (final x in vociDi(c)) x is Map ? '${x['classe'] ?? x['nome']}' : '$x'];
}

/// Un gruppo di elementi per le interferenze: modelli e classi (nessuna classe = tutti gli elementi).
class _Gruppo {
  _Gruppo(this.modelli);

  final Set<int> modelli; // indici nell'elenco dei modelli pronti
  final Set<String> classi = {};

  /// Un gruppo di elementi salvato (Gruppi e matrici) al posto di modelli e classi.
  Riga? salvato;
}

/// Nuova ricerca di interferenze: due gruppi (modelli e classi), tipo, tolleranza e distanza. La esegue il worker.
Future<bool> apriNuovoClash(BuildContext context) async {
  final pronti = await _leggiPronti(context);
  if (pronti == null || !context.mounted) return false;
  final api = apiDi(context);
  final stato = context.read<StatoBim>();
  var salvati = const <Riga>[];
  try {
    salvati = elencoDi(await api.get('$percorsoBim/gruppi', query: {'sede_id': stato.sedeId!}), 'gruppi');
  } catch (_) {
    // senza i gruppi salvati si scelgono modelli e classi
  }
  if (!context.mounted) return false;
  final titolo = TextEditingController();
  final tolleranza = TextEditingController(text: '10');
  final distanza = TextEditingController(text: '50');
  final a = _Gruppo({0}), b = _Gruppo({pronti.length > 1 ? 1 : 0});
  var tipo = 'rigido';
  var soloCambiati = false;
  // modello → da quale versione guardare i cambiamenti (predefinita: quella prima dell'ultima)
  final prima = {
    for (final (i, p) in pronti.indexed)
      if (p.$2.length > 1) i: '${p.$2[1]['id']}',
  };
  double? numero(TextEditingController c) => double.tryParse(c.text.trim().replaceAll(',', '.'));
  const spazio = SizedBox(height: 12);

  // i modelli di un gruppo salvato, fra quelli pronti
  Set<int> modelliDi(Riga s) => {
        for (final (i, p) in pronti.indexed)
          if (vociDi(s['modelli']).contains(p.$1['id'])) i,
      };

  Widget gruppo(BuildContext context, StateSetter aggiorna, String nome, _Gruppo g) {
    final salvato = g.salvato;
    final scelta = salvati.isEmpty
        ? null
        : Padding(
            padding: const EdgeInsets.only(top: 4, bottom: 8),
            child: SceltaBim(
              key: ValueKey('clash-salvato-$nome'),
              etichetta: 'Elementi del gruppo $nome',
              tutti: 'Scegli modelli e classi qui',
              valore: salvato == null ? null : '${salvato['id']}',
              voci: {for (final s in salvati) '${s['id']}': testoDi(s['titolo'])},
              onCambia: (v) => aggiorna(() {
                g.salvato = salvati.where((s) => '${s['id']}' == v).firstOrNull;
                if (g.salvato case final s?) {
                  g.classi.clear();
                  g.modelli
                    ..clear()
                    ..addAll(modelliDi(s));
                }
              }),
            ),
          );
    if (salvato != null) {
      final mancano = vociDi(salvato['modelli']).length - g.modelli.length;
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Gruppo $nome', style: Theme.of(context).textTheme.titleSmall),
        ?scelta,
        Text('${[for (final i in g.modelli) testoDi(pronti[i].$1['titolo'])].join(', ')}: ${descriviFiltri(salvato)}'),
        if (mancano > 0)
          Text(
            mancano == 1 ? 'Un modello del gruppo non ha una versione pronta: non si controlla.' : '$mancano modelli del gruppo non hanno una versione pronta: non si controllano.',
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
      ]);
    }
    final classi = {for (final i in g.modelli) ...classiDi(pronti[i].$2.first)}.toList();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Gruppo $nome', style: Theme.of(context).textTheme.titleSmall),
      scelta ?? const SizedBox(height: 4),
      Wrap(spacing: 6, runSpacing: 4, children: [
        for (final (i, p) in pronti.indexed)
          FilterChip(
            key: ValueKey('clash-$nome-$i'),
            avatar: Icon(iconaDisciplina(p.$1['disciplina']), size: 16),
            label: Text(testoDi(p.$1['titolo'])),
            selected: g.modelli.contains(i),
            onSelected: (v) => aggiorna(() {
              v ? g.modelli.add(i) : g.modelli.remove(i);
              // le classi che nei modelli rimasti non ci sono più non si vedrebbero ma peserebbero sulla ricerca
              final presenti = {for (final i in g.modelli) ...classiDi(pronti[i].$2.first)};
              if (presenti.isNotEmpty) g.classi.retainAll(presenti);
            }),
          ),
      ]),
      const SizedBox(height: 4),
      SceltaClassi(etichetta: 'Classi del gruppo $nome', disponibili: classi, scelte: g.classi, onCambia: () => aggiorna(() {})),
    ]);
  }

  return apriModulo(
    context,
    titolo: 'Interferenze fra elementi',
    etichettaSalva: 'Avvia',
    contenuto: (context, aggiorna) => LiberaAllaFine([titolo, tolleranza, distanza],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          TextField(
            key: const ValueKey('clash-titolo'),
            controller: titolo,
            decoration: const InputDecoration(labelText: 'Titolo (facoltativo)', isDense: true),
          ),
          spazio,
          gruppo(context, aggiorna, 'A', a),
          spazio,
          gruppo(context, aggiorna, 'B', b),
          spazio,
          SceltaBim(
            etichetta: 'Che cosa cercare',
            valore: tipo,
            voci: tipiClash,
            onCambia: (v) => aggiorna(() => tipo = v ?? tipo),
          ),
          spazio,
          TextField(
            key: const ValueKey('clash-tolleranza'),
            controller: tolleranza,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: const InputDecoration(
              labelText: 'Tolleranza (mm)',
              isDense: true,
              helperText: 'Le compenetrazioni più piccole non si segnalano',
              helperMaxLines: 2,
            ),
          ),
          if (tipo == 'distanza') ...[
            spazio,
            TextField(
              key: const ValueKey('clash-distanza'),
              controller: distanza,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: const InputDecoration(labelText: 'Distanza minima richiesta (mm)', isDense: true),
            ),
          ],
          if ({...a.modelli, ...b.modelli}.where(prima.containsKey).toList() case final conPrima when conPrima.isNotEmpty) ...[
            SwitchListTile(
              key: const ValueKey('clash-cambiati'),
              contentPadding: EdgeInsets.zero,
              title: const Text('Solo ciò che è cambiato'),
              subtitle: const Text('Si provano gli elementi aggiunti, spostati o modificati rispetto a una versione precedente'),
              value: soloCambiati,
              onChanged: (v) => aggiorna(() => soloCambiati = v),
            ),
            if (soloCambiati)
              for (final i in conPrima..sort())
                Padding(
                  padding: const EdgeInsets.only(bottom: 12),
                  child: SceltaBim(
                    etichetta: '${testoDi(pronti[i].$1['titolo'])}: confronta la v${pronti[i].$2.first['numero']} con',
                    valore: prima[i],
                    voci: {for (final v in pronti[i].$2.skip(1)) '${v['id']}': 'Versione ${v['numero']} · ${formatData(v['creato_il'])}'},
                    onCambia: (v) => aggiorna(() => prima[i] = v ?? prima[i]!),
                  ),
                ),
          ],
        ])),
    salva: () async {
      if (a.modelli.isEmpty || b.modelli.isEmpty) throw 'Scegli almeno un modello con una versione pronta per ogni gruppo.';
      final t = numero(tolleranza), d = numero(distanza);
      if (t == null || t < 0) throw 'La tolleranza è un numero di millimetri.';
      if (tipo == 'distanza' && (d == null || d <= 0)) throw 'La distanza è un numero di millimetri maggiore di zero.';
      final usati = {...a.modelli, ...b.modelli}.toList()..sort();
      Map<String, Object?> json(_Gruppo g) => {
            'modelli': [for (final i in usati) if (g.modelli.contains(i)) usati.indexOf(i)],
            'filtro': {'classi': g.classi.toList()},
            if (g.salvato case final s?) ...{'gruppo_id': s['id'], 'titolo': s['titolo'], 'filtri': s['filtri'], 'modo': s['modo']},
          };
      String nomi(_Gruppo g) => g.salvato != null ? testoDi(g.salvato!['titolo']) : [for (final i in g.modelli) testoDi(pronti[i].$1['titolo'])].join(', ');
      await api.post('$percorsoBim/verifiche', {
        'tipo': 'clash',
        'titolo': titolo.text.trim().isEmpty ? '${nomi(a)} / ${nomi(b)}' : titolo.text.trim(),
        'sede_id': stato.sede?['id'],
        'versioni': [for (final i in usati) pronti[i].$2.first['id']],
        'parametri': {
          'gruppi': {'a': json(a), 'b': json(b)},
          'tipo': tipo,
          'tolleranza_mm': t,
          if (tipo == 'distanza') 'distanza_mm': d,
          'escludi_stesso_elemento': true,
          if (soloCambiati && usati.any(prima.containsKey))
            'cambiate_da': {for (final i in usati) '${pronti[i].$2.first['id']}': ?prima[i]},
        },
      });
    },
  );
}

/// Le classi IFC di un gruppo: quelle dei modelli (con la ricerca) o scritte a mano se il conteggio non c'è.
class SceltaClassi extends StatelessWidget {
  const SceltaClassi({
    super.key,
    required this.etichetta,
    required this.disponibili,
    required this.scelte,
    required this.onCambia,
  });

  final String etichetta;
  final List<String> disponibili;
  final Set<String> scelte;
  final VoidCallback onCambia;

  Future<void> _apri(BuildContext context) async {
    final q = TextEditingController();
    final bozza = {...scelte};
    final ok = await apriModulo(
      context,
      titolo: etichetta,
      etichettaSalva: 'Fatto',
      larghezza: 460,
      contenuto: (context, aggiorna) {
        final cerca = q.text.trim().toLowerCase();
        final scritta = q.text.trim();
        final voci = [for (final c in {...disponibili, ...bozza}) if (cerca.isEmpty || classeEstesa(c).toLowerCase().contains(cerca)) c];
        return LiberaAllaFine([q],
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              TextField(
                controller: q,
                onChanged: (_) => aggiorna(() {}),
                decoration: const InputDecoration(labelText: 'Cerca (es. muro) o scrivi una classe IFC', isDense: true),
              ),
              if (scritta.startsWith('Ifc') && !voci.contains(scritta))
                ListTile(
                  dense: true,
                  leading: const Icon(Icons.add),
                  title: Text('Aggiungi $scritta'),
                  onTap: () => aggiorna(() {
                    bozza.add(scritta);
                    q.clear();
                  }),
                ),
              for (final c in voci)
                CheckboxListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: Text(classeEstesa(c)),
                  value: bozza.contains(c),
                  onChanged: (v) => aggiorna(() => v == true ? bozza.add(c) : bozza.remove(c)),
                ),
            ]));
      },
      salva: () async {},
    );
    if (!ok) return;
    scelte
      ..clear()
      ..addAll(bozza);
    onCambia();
  }

  @override
  Widget build(BuildContext context) => Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
        if (scelte.isEmpty) const Text('Tutte le classi'),
        for (final c in scelte)
          InputChip(
            label: Text(nomeClasse(c)),
            visualDensity: VisualDensity.compact,
            onDeleted: () {
              scelte.remove(c);
              onCambia();
            },
          ),
        TextButton(onPressed: () => _apri(context), child: const Text('Scegli le classi')),
      ]);
}

/// Confronto fra due versioni dello stesso modello.
Future<bool> apriNuovoConfronto(BuildContext context) async {
  final tutti = await _leggiPronti(context);
  if (tutti == null || !context.mounted) return false;
  final pronti = [for (final p in tutti) if (p.$2.length > 1) p];
  if (pronti.isEmpty) {
    mostraMessaggio(context, 'Serve un modello con almeno due versioni pronte.');
    return false;
  }
  final api = apiDi(context);
  final stato = context.read<StatoBim>();
  var modello = 0;
  late String prima, dopo;
  void predefinite() {
    dopo = '${pronti[modello].$2[0]['id']}';
    prima = '${pronti[modello].$2[1]['id']}';
  }

  predefinite();
  return apriModulo(
    context,
    titolo: 'Confronto fra versioni',
    etichettaSalva: 'Avvia',
    contenuto: (context, aggiorna) {
      final versioni = {
        for (final v in pronti[modello].$2) '${v['id']}': 'Versione ${v['numero']} · ${formatData(v['creato_il'])}',
      };
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SceltaBim(
          etichetta: 'Modello',
          valore: '$modello',
          voci: {for (final (i, p) in pronti.indexed) '$i': testoDi(p.$1['titolo'])},
          onCambia: (v) => aggiorna(() {
            modello = int.parse(v ?? '0');
            predefinite();
          }),
        ),
        const SizedBox(height: 12),
        SceltaBim(etichetta: 'Prima', valore: prima, voci: versioni, onCambia: (v) => aggiorna(() => prima = v ?? prima)),
        const SizedBox(height: 12),
        SceltaBim(etichetta: 'Dopo', valore: dopo, voci: versioni, onCambia: (v) => aggiorna(() => dopo = v ?? dopo)),
      ]);
    },
    salva: () async {
      if (prima == dopo) throw 'Scegli due versioni diverse.';
      final p = pronti[modello];
      Object? numero(String id) => p.$2.firstWhere((v) => '${v['id']}' == id)['numero'];
      await api.post('$percorsoBim/verifiche', {
        'tipo': 'confronto',
        'titolo': '${testoDi(p.$1['titolo'])}: versione ${numero(prima)} → ${numero(dopo)}',
        'sede_id': stato.sede?['id'],
        'versioni': [prima, dopo],
      });
    },
  );
}

/// Controllo di un modello con l'ontologia dell'ente: elementi non coperti e proprietà mancanti.
Future<bool> apriControlloDati(BuildContext context) async {
  final pronti = await _leggiPronti(context);
  if (pronti == null || !context.mounted) return false;
  final api = apiDi(context);
  var modello = 0;
  Riga? esito;
  final ok = await apriModulo(
    context,
    titolo: 'Controllo dell\'ontologia',
    etichettaSalva: 'Controlla',
    contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Text('Confronta gli elementi del modello con le classi e le proprietà attese '
          '(BIM → Configurazione → Ontologia).'),
      const SizedBox(height: 12),
      SceltaBim(
        etichetta: 'Modello',
        valore: '$modello',
        voci: {for (final (i, p) in pronti.indexed) '$i': '${testoDi(p.$1['titolo'])} (v${p.$2.first['numero']})'},
        onCambia: (v) => aggiorna(() => modello = int.parse(v ?? '0')),
      ),
    ]),
    salva: () async {
      esito = oggettoDi(await api.post('$percorsoBim/ontologia/controlla', {'versione_id': pronti[modello].$2.first['id']}));
    },
  );
  if (!ok || esito == null || !context.mounted) return false;
  final m = pronti[modello];
  final stato = context.read<StatoBim>();
  return apriModulo(
    context,
    titolo: 'Ontologia: ${testoDi(m.$1['titolo'])}',
    larghezza: 720,
    etichettaSalva: 'Salva fra le verifiche',
    contenuto: (context, _) => EsitoOntologia(esito!),
    salva: soloConsultazione(context)
        ? null
        : () async {
            await api.post('$percorsoBim/verifiche', {
              'tipo': 'dati',
              'titolo': 'Ontologia: ${testoDi(m.$1['titolo'])} (v${m.$2.first['numero']})',
              'sede_id': stato.sede?['id'],
              'versioni': [m.$2.first['id']],
              'riepilogo': esito!['riepilogo'],
              'esiti': esito!['mancanze'] ?? const [],
            });
          },
  );
}

/// Ripete le interferenze sulle ultime versioni pronte degli stessi modelli: gli esiti già accettati o ignorati lo
/// restano (`riprende`).
/// [soloCambiati]: si riprovano solo gli elementi aggiunti o modificati dalle versioni di [v].
Future<bool> ripetiVerifica(BuildContext context, Riga v, {bool soloCambiati = false}) async {
  final api = apiDi(context);
  final sede = context.read<StatoBim>().sedeId!;
  final ultima = <String, Object?>{};
  for (final m in await ApiBim(api).modelli(sede)) {
    final versioni = versioniDi(m);
    final pronta = versioni.where((x) => x['stato'] == 'pronto').firstOrNull;
    for (final x in versioni) {
      if (pronta != null) ultima['${x['id']}'] = pronta['id'];
    }
  }
  final versioni = [for (final id in vociDi(v['versioni'])) ultima['$id']];
  if (versioni.any((x) => x == null) || versioni.toSet().length != versioni.length) {
    throw 'Un modello di questa verifica non c\'è più: avviane una nuova.';
  }
  final cambiate = {
    for (final (i, prima) in vociDi(v['versioni']).indexed)
      if (soloCambiati && versioni[i] != prima) '${versioni[i]}': '$prima',
  };
  if (soloCambiati && cambiate.isEmpty) throw 'I modelli non hanno versioni più nuove di questa verifica: non c\'è niente di cambiato.';
  const passati = {'riprende', 'riprende_anche', 'cambiate_da'};
  await api.post('$percorsoBim/verifiche', {
    'tipo': v['tipo'],
    'titolo': v['titolo'],
    'sede_id': v['sede_id'],
    'versioni': versioni,
    'parametri': {
      for (final p in oggettoDi(v['parametri']).entries) if (!passati.contains(p.key)) p.key: p.value,
      if (cambiate.isNotEmpty) 'cambiate_da': cambiate,
    },
    'riprende': v['id'],
  });
  return true;
}
