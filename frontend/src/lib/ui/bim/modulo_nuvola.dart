import 'package:flutter/material.dart';

import '../comuni.dart';
import 'api_bim.dart';
import 'archivio.dart';
import 'comuni_bim.dart';
import 'file_grande.dart';

/// Finestre dei rilievi (nuvole di punti): nuovo, dati, posizione, preparazione, limiti (api/src/routers/bim_nuvole.py).

const estensioniNuvola = ['las', 'laz', 'ply', 'e57'];

/// Formati che si vedono spesso ma non si leggono: che cosa farne. Gli altri li spiega il server.
const _conversioni = <String, String>{
  'rcp': 'aprilo in Autodesk ReCap ed esportalo in E57',
  'rcs': 'aprilo in Autodesk ReCap ed esportalo in E57',
  'xyz': 'aprilo con CloudCompare (gratuito) e salvalo come LAS, LAZ o E57',
  'pts': 'aprilo con CloudCompare (gratuito) e salvalo come LAS, LAZ o E57',
  'ptx': 'aprilo con CloudCompare (gratuito) e salvalo come LAS, LAZ o E57',
  'pcd': 'aprilo con CloudCompare (gratuito) e salvalo come LAS, LAZ, PLY o E57',
  'fls': 'esportalo in E57 da FARO SCENE',
  'zip': 'estrai il file della nuvola e carica quello',
};

const unitaNuvola = <String, String>{'m': 'Metri', 'cm': 'Centimetri', 'mm': 'Millimetri', 'ft': 'Piedi'};
const assiNuvola = <String, String>{'z': 'Z (laser scanner, topografia)', 'y': 'Y (alcune app per telefono)'};

/// Perché il file non si può caricare; null se il formato va bene.
String? rifiutoNuvola(String nome) {
  final punto = nome.lastIndexOf('.');
  final est = punto < 0 ? '' : nome.substring(punto + 1).toLowerCase();
  if (estensioniNuvola.contains(est)) return null;
  final come = _conversioni[est];
  return come == null
      ? 'Il file «$nome» non è una nuvola di punti riconosciuta: servono LAS, LAZ, PLY o E57.'
      : 'Un file .$est non si può leggere: $come.';
}

/// «2026-03-04» come data → «04/03/2026».
String giornoNuvola(DateTime d) => isoData(d).split('-').reversed.join('/');

typedef NuvolaNuova = ({Riga dati, FileGrande? file});

class _Dati {
  _Dati(Riga n)
      : titolo = TextEditingController(text: testoDi(n['titolo'])),
        eseguito = TextEditingController(text: testoDi(n['eseguito_da'])),
        note = TextEditingController(text: testoDi(n['note'])),
        data = daIso(n['data_rilievo'] as String?),
        padiglione = n['padiglione_id'];

  final TextEditingController titolo;
  final TextEditingController eseguito;
  final TextEditingController note;
  DateTime? data;
  Object? padiglione;
  List<Riga> padiglioni = const [];

  Riga get json {
    if (titolo.text.trim().isEmpty) throw 'Scrivi il titolo del rilievo.';
    String? pieno(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();
    return {
      'titolo': titolo.text.trim(),
      'padiglione_id': padiglione,
      'data_rilievo': data == null ? null : isoData(data!),
      'eseguito_da': pieno(eseguito),
      'note': pieno(note),
    };
  }

  Future<void> leggiPadiglioni(BuildContext context, Object? sede) async {
    try {
      padiglioni = await ApiBim(apiDi(context)).padiglioni('$sede');
    } catch (_) {
      padiglioni = const []; // senza il permesso su Patrimonio resta quello che è
    }
  }
}

const _spazio = SizedBox(height: 12);

List<Widget> _campi(BuildContext context, StateSetter aggiorna, _Dati d) => [
      TextField(
        key: const ValueKey('nuvola-titolo'),
        controller: d.titolo,
        decoration: const InputDecoration(labelText: 'Titolo', isDense: true),
      ),
      _spazio,
      InkWell(
        key: const ValueKey('nuvola-data'),
        onTap: () async {
          final x = await scegliData(context, d.data);
          if (x != null) aggiorna(() => d.data = x);
        },
        child: InputDecorator(
          decoration: const InputDecoration(labelText: 'Data del rilievo', isDense: true, suffixIcon: Icon(Icons.event_outlined)),
          child: Text(d.data == null ? 'Scegli' : giornoNuvola(d.data!)),
        ),
      ),
      _spazio,
      TextField(
        controller: d.eseguito,
        decoration: const InputDecoration(labelText: 'Eseguito da (impresa o tecnico)', isDense: true),
      ),
      if (d.padiglioni.isNotEmpty) ...[
        _spazio,
        SceltaBim(
          etichetta: 'Padiglione',
          tutti: 'Tutta la sede',
          valore: d.padiglione == null ? null : '${d.padiglione}',
          voci: {for (final p in d.padiglioni) '${p['id']}': testoDi(p['etichetta'])},
          onCambia: (v) => aggiorna(() => d.padiglione = v == null ? null : int.tryParse(v) ?? v),
        ),
      ],
      _spazio,
      TextField(controller: d.note, minLines: 1, maxLines: 4, decoration: const InputDecoration(labelText: 'Note', isDense: true)),
    ];

num? _numero(String testo) => num.tryParse(testo.trim().replaceAll(',', '.'));

/// «Nuovo rilievo»: il file (computer o archivio), i dati e come leggerlo. Il file si carica dopo, con l'avanzamento in pagina.
Future<NuvolaNuova?> apriNuovaNuvola(BuildContext context, {required Riga sede, required Riga limiti}) async {
  final d = _Dati(const {});
  await d.leggiPadiglioni(context, sede['id']);
  if (!context.mounted) return null;
  final valori = oggettoDi(limiti['limiti']);
  final passo = TextEditingController(text: '${valori['passo_mm'] ?? 5}');
  FileGrande? file;
  String? percorso;
  String? rifiuto;
  var unita = 'm', asse = 'z', conserva = true;
  Riga dati = const {};
  void titoloDa(String nome) {
    if (d.titolo.text.trim().isEmpty) d.titolo.text = nome.split('/').last.replaceFirst(RegExp(r'\.[^.]+$'), '');
  }

  final ok = await apriModulo(
    context,
    titolo: 'Nuovo rilievo',
    etichettaSalva: 'Crea e carica',
    contenuto: (context, aggiorna) {
      final tema = Theme.of(context);
      return LiberaAllaFine([d.titolo, d.eseguito, d.note, passo],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('Nuvola di punti (.las, .laz, .ply, .e57)', style: tema.textTheme.titleSmall),
            const SizedBox(height: 8),
            Wrap(spacing: 8, runSpacing: 8, children: [
              OutlinedButton.icon(
                key: const ValueKey('nuvola-file'),
                onPressed: () async {
                  // anche gli altri formati: chi ha un .rcp deve leggere come convertirlo, non non trovarlo nell'elenco
                  final f = await scegliFileGrande([...estensioniNuvola, ..._conversioni.keys]);
                  if (f == null) return;
                  aggiorna(() {
                    rifiuto = rifiutoNuvola(f.nome);
                    if (rifiuto != null) return;
                    file = f;
                    percorso = null;
                    titoloDa(f.nome);
                  });
                },
                icon: const Icon(Icons.upload_file),
                label: const Text('Dal computer'),
              ),
              OutlinedButton.icon(
                key: const ValueKey('nuvola-archivio'),
                onPressed: () async {
                  final p = await scegliDallArchivio(context, elenco: '$percorsoBim/nuvole/archivio', tipi: 'nuvole di punti');
                  if (p == null) return;
                  aggiorna(() {
                    rifiuto = null;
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
            if (rifiuto != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Semantics(liveRegion: true, child: Text(rifiuto!, style: TextStyle(color: tema.colorScheme.error))),
              ),
            ..._campi(context, aggiorna, d),
            _spazio,
            TextField(
              key: const ValueKey('nuvola-passo'),
              controller: passo,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: const InputDecoration(
                labelText: 'Un punto ogni (mm)',
                helperText: 'I punti più fitti di così si tolgono: meno spazio e disegno più veloce. 0 = tutti.',
                helperMaxLines: 3,
                isDense: true,
              ),
            ),
            if (file != null) ...[
              const SizedBox(height: 4),
              SwitchListTile(
                key: const ValueKey('nuvola-conserva'),
                contentPadding: EdgeInsets.zero,
                title: Text('Conserva il file originale (${dimensioneFile(file!.dimensione)})'),
                subtitle: Text(conserva
                    ? 'Si potrà scaricare e preparare di nuovo con un altro dettaglio.'
                    : 'Si toglie appena il rilievo è pronto: resta solo ciò che si vede.'),
                value: conserva,
                onChanged: (v) => aggiorna(() => conserva = v),
              ),
            ],
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              shape: const Border(),
              title: const Text('Unità e orientamento'),
              subtitle: Text('${unitaNuvola[unita]}, asse verticale ${asse.toUpperCase()}'),
              childrenPadding: const EdgeInsets.only(top: 8, bottom: 8),
              children: [
                SceltaBim(etichetta: 'Unità delle coordinate', valore: unita, voci: unitaNuvola, onCambia: (v) => aggiorna(() => unita = v ?? 'm')),
                _spazio,
                SceltaBim(etichetta: 'Asse verticale', valore: asse, voci: assiNuvola, onCambia: (v) => aggiorna(() => asse = v ?? 'z')),
              ],
            ),
          ]));
    },
    salva: () async {
      if (file == null && percorso == null) throw rifiuto ?? 'Scegli il file della nuvola di punti.';
      final mm = _numero(passo.text);
      if (mm == null || mm < 0 || mm > 1000) throw 'Un punto ogni quanti millimetri? Scrivi un numero fra 0 e 1000.';
      final massimo = valori['dimensione_massima_mb'];
      if (file != null && massimo is num && file!.dimensione > massimo * 1048576) {
        throw 'Il file è di ${dimensioneFile(file!.dimensione)}: il massimo per un rilievo è $massimo MB (pulsante «Limiti»).';
      }
      dati = {
        ...d.json, 'sede_id': sede['id'], 'passo_mm': mm, 'unita': unita, 'asse_su': asse, 'conserva_originale': conserva,
        'percorso': ?percorso,
      }; // fmt: skip
    },
  );
  return ok ? (dati: dati, file: file) : null;
}

Future<bool> apriModificaNuvola(BuildContext context, Riga n) async {
  final api = apiDi(context);
  final d = _Dati(n);
  await d.leggiPadiglioni(context, n['sede_id']);
  if (!context.mounted) return false;
  return apriModulo(
    context,
    titolo: 'Dati del rilievo',
    contenuto: (context, aggiorna) => LiberaAllaFine([d.titolo, d.eseguito, d.note],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: _campi(context, aggiorna, d))),
    salva: () async => api.patch('$percorsoBim/nuvole/${n['id']}', d.json),
  );
}

/// «Scrivi la posizione»: spostamento e rotazione a mano, per chi li ha già dal topografo.
Future<bool> apriPosizioneNuvola(BuildContext context, Riga n) {
  final api = apiDi(context);
  final a = oggettoDi(n['allineamento']);
  final t = vociDi(a['traslazione']);
  final r = vociDi(oggettoDi(n['statistiche'])['riquadro']);
  // la rotazione gira attorno al centro della nuvola: attorno all'origine, con coordinate geografiche, la porterebbe a chilometri
  final perno = vociDi(a['perno']).length == 3
      ? vociDi(a['perno'])
      : r.length == 6
          ? [((r[0] as num) + (r[3] as num)) ~/ 2, ((r[1] as num) + (r[4] as num)) ~/ 2, 0]
          : [0, 0, 0];
  final campi = [for (var i = 0; i < 3; i++) TextEditingController(text: t.length == 3 ? '${t[i]}' : '0'), TextEditingController(text: '${a['rotazione'] ?? 0}')];
  const nomi = ['Sposta in X (m)', 'Sposta in Y (m)', 'Sposta in Z (m)', 'Ruota (gradi, in senso antiorario)'];
  final url = '$percorsoBim/nuvole/${n['id']}/allineamento';
  return apriModulo(
    context,
    titolo: 'Posizione del rilievo',
    contenuto: (context, aggiorna) => LiberaAllaFine(campi,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Text('Se il rilievo è già nelle coordinate del modello lascia tutto a zero. Per allinearlo toccando gli stessi punti sulla nuvola e sul '
              'modello, aprilo nel visualizzatore: Rilievi → Allinea al modello.'),
          for (final (i, c) in campi.indexed) ...[
            _spazio,
            TextField(
              key: ValueKey('nuvola-posizione-$i'),
              controller: c,
              keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
              decoration: InputDecoration(labelText: nomi[i], isDense: true),
            ),
          ],
          _spazio,
          Text('La rotazione gira attorno al punto X ${perno[0]}, Y ${perno[1]} del file.', style: Theme.of(context).textTheme.bodySmall),
        ])),
    salva: () async {
      final v = [for (final c in campi) _numero(c.text)];
      if (v.contains(null)) throw 'Servono quattro numeri.';
      await api.put(url, v.every((x) => x == 0) ? {'modo': 'file'} : {'modo': 'mano', 'traslazione': v.sublist(0, 3), 'rotazione': v[3], 'perno': perno});
    },
  );
}

Future<bool> apriRipreparaNuvola(BuildContext context, Riga n) {
  final api = apiDi(context);
  final passo = TextEditingController(text: testoDi(n['passo_mm']).replaceFirst(RegExp(r'\.0+$'), ''));
  var unita = testoDi(n['unita']).isEmpty ? 'm' : testoDi(n['unita']);
  var asse = testoDi(n['asse_su']).isEmpty ? 'z' : testoDi(n['asse_su']);
  return apriModulo(
    context,
    titolo: 'Prepara di nuovo',
    etichettaSalva: 'Prepara',
    contenuto: (context, aggiorna) => LiberaAllaFine([passo],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Text('Si rilegge il file originale con un altro dettaglio. Finché non è pronto si vede il rilievo com\'è adesso.'),
          _spazio,
          TextField(
            key: const ValueKey('nuvola-passo'),
            controller: passo,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: const InputDecoration(labelText: 'Un punto ogni (mm)', helperText: '0 = tutti i punti', isDense: true),
          ),
          _spazio,
          SceltaBim(etichetta: 'Unità delle coordinate', valore: unita, voci: unitaNuvola, onCambia: (v) => aggiorna(() => unita = v ?? 'm')),
          _spazio,
          SceltaBim(etichetta: 'Asse verticale', valore: asse, voci: assiNuvola, onCambia: (v) => aggiorna(() => asse = v ?? 'z')),
        ])),
    salva: () async {
      final mm = _numero(passo.text);
      if (mm == null || mm < 0 || mm > 1000) throw 'Scrivi un numero fra 0 e 1000.';
      await api.post('$percorsoBim/nuvole/${n['id']}/riprepara', {'passo_mm': mm, 'unita': unita, 'asse_su': asse});
    },
  );
}

const _limitiTesti = <String, (String, String)>{
  'dimensione_massima_mb': ('Dimensione massima di un file (MB)', ''),
  'spazio_totale_mb': ('Spazio per tutti i rilievi (MB)', '0 = nessun limite. Contano anche gli eliminati, finché non se ne libera lo spazio'),
  'punti_massimi': ('Punti conservati per rilievo', 'Oltre, lo sfoltimento si allarga da solo. Ogni milione occupa circa 12 MB'),
  'punti_letti_massimi': ('Punti nel file, al massimo', 'I file più grandi si rifiutano: la preparazione durerebbe ore'),
  'passo_mm': ('Sfoltimento proposto (mm)', 'Un punto ogni tanti millimetri; si cambia per ogni rilievo'),
  'memoria_mb': ('Memoria della preparazione (MB)', 'Del processo sul server che prepara i punti'),
};

/// «Limiti»: valgono per tutti i rilievi dell'ente (permesso «Usa» su Configurazione).
Future<bool> apriLimitiNuvole(BuildContext context, Riga dati) {
  final api = apiDi(context);
  final valori = oggettoDi(dati['limiti']);
  final campi = {for (final k in _limitiTesti.keys) k: TextEditingController(text: '${valori[k] ?? ''}')};
  return apriModulo(
    context,
    titolo: 'Limiti dei rilievi',
    contenuto: (context, aggiorna) => LiberaAllaFine([...campi.values],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('Adesso i rilievi occupano ${dimensioneFile(dati['occupato'])}'
              '${dati['libero'] is num ? '; nell\'archivio sono liberi ${dimensioneFile(dati['libero'])}' : ''}.'),
          for (final v in _limitiTesti.entries) ...[
            _spazio,
            TextField(
              key: ValueKey('limite-${v.key}'),
              controller: campi[v.key],
              keyboardType: TextInputType.number,
              decoration: InputDecoration(labelText: v.value.$1, helperText: v.value.$2.isEmpty ? null : v.value.$2, helperMaxLines: 3, isDense: true),
            ),
          ],
        ])),
    salva: () async {
      final nuovi = <String, Object?>{};
      for (final v in campi.entries) {
        final n = int.tryParse(v.value.text.trim().replaceAll('.', ''));
        if (n == null) throw '«${_limitiTesti[v.key]!.$1}»: serve un numero intero.';
        nuovi[v.key] = n;
      }
      await api.put('$percorsoBim/nuvole/limiti', nuovi);
    },
  );
}
