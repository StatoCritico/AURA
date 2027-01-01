import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'consegna_colonne.dart';
import 'consegna_dettaglio.dart';
import 'modulo_modello.dart' show scegliContratto;
import 'sedi.dart';
import 'stato_bim.dart';

/// Indirizzo delle rotte della consegna (api/src/routers/bim_consegna.py).
const percorsoConsegna = '$percorsoBim/consegna';

/// Stati di una consegna (common/bim/modelli_consegna.py), con icona e colore.
const statiConsegna = <String, (String, IconData, Color)>{
  'in_preparazione': ('In preparazione', Icons.edit_note, Color(0xFFB26A00)),
  'consegnata': ('Consegnata al gestore', Icons.local_shipping_outlined, Color(0xFF1565C0)),
  'accettata': ('Accettata', Icons.check_circle_outline, Color(0xFF2E7D32)),
  'respinta': ('Respinta', Icons.undo, Color(0xFFC62828)),
};

Widget etichettaConsegna(Object? stato) {
  final (testo, icona, colore) = statiConsegna[stato] ?? ('$stato', Icons.help_outline, Colors.grey);
  return EtichettaStato(testo, icona: icona, colore: colore);
}

/// BIM → Consegna as built (31/12/2026, progettazione/aura_bim_consegna.md): dai modelli di fine lavori agli elenchi e ai documenti per il
/// gestionale tecnico. L'anagrafica resta là: qui si tiene la consegna.
class ConsegnaBim extends StatefulWidget {
  const ConsegnaBim({super.key});

  @override
  State<ConsegnaBim> createState() => _ConsegnaBimState();
}

class _ConsegnaBimState extends State<ConsegnaBim> with SingleTickerProviderStateMixin {
  late final TabController _sotto;

  @override
  void initState() {
    super.initState();
    _sotto = TabController(length: 2, vsync: this, animationDuration: Duration.zero);
  }

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _sotto, aiuto: false, schede: const [Scheda.testo('Consegne'), Scheda.testo('Colonne e documenti')]),
        Expanded(
          child: TabBarView(
            controller: _sotto,
            physics: const NeverScrollableScrollPhysics(),
            children: const [RegistroConsegne(), ColonneConsegna()],
          ),
        ),
      ]);
}

/// Il registro: tutte le consegne dell'ente o quelle della sede scelta; quella aperta prende il posto dell'elenco.
class RegistroConsegne extends StatefulWidget {
  const RegistroConsegne({super.key});

  @override
  State<RegistroConsegne> createState() => _RegistroConsegneState();
}

class _RegistroConsegneState extends State<RegistroConsegne> {
  Future<List<Riga>>? _elenco;
  String? _sede;
  bool _soloSede = true;
  String? _stato;
  String? _aperta;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (_elenco == null || sede != _sede) {
      _sede = sede;
      _carica();
    }
  }

  void _carica() => setState(() {
        _elenco = apiDi(context)
            .get(percorsoConsegna, query: {if (_soloSede && _sede != null) 'sede_id': _sede!, 'stato': ?_stato})
            .then((r) => elencoDi(r, 'consegne'));
      });

  Future<void> _nuova() async {
    final id = await apriNuovaConsegna(context);
    if (id != null && mounted) setState(() => _aperta = id);
  }

  @override
  Widget build(BuildContext context) {
    if (_aperta case final id?) {
      return DettaglioConsegna(
        key: ValueKey(id),
        id: id,
        chiudi: () {
          setState(() => _aperta = null);
          _carica();
        },
      );
    }
    return Caricamento<List<Riga>>(
      future: _elenco!,
      riprova: _carica,
      builder: (context, righe) => ListView(padding: const EdgeInsets.all(12), children: [
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('consegna-nuova'),
              onPressed: _nuova,
              icon: const Icon(Icons.add),
              label: const Text('Nuova consegna'),
            ),
          ),
          SceltaBim(
            etichetta: 'Stato',
            tutti: 'Tutti',
            larghezza: 200,
            valore: _stato,
            voci: {for (final e in statiConsegna.entries) e.key: e.value.$1},
            onCambia: (v) {
              _stato = v;
              _carica();
            },
          ),
          if (_sede != null)
            FilterChip(
              key: const ValueKey('consegne-solo-sede'),
              label: const Text('Solo la sede scelta'),
              selected: _soloSede,
              onSelected: (v) {
                _soloSede = v;
                _carica();
              },
            ),
          ScaricaTabella.mappe(titolo: 'Consegne as built', elenco: righe, colonne: {
            'Titolo': 'titolo',
            'Sede': (r) => (r['sede'] as Map?)?['codice'],
            'Contratto': (r) => (r['contratto'] as Map?)?['codice'],
            'Stato': 'stato_nome',
            'Consegnata il': 'consegnata_il',
            'A chi': 'destinatario',
            'Esito del': 'esito_il',
            'Motivo': 'motivo',
            'Locali': 'locali',
            'Asset': 'asset',
            'Punti da vedere': (r) => (r['punti'] as Map?)?['problemi'],
            'Punti non eseguiti': (r) => (r['punti'] as Map?)?['non_eseguito'],
          }),
        ]),
        const SizedBox(height: 8),
        if (righe.isEmpty)
          Padding(
            padding: const EdgeInsets.all(24),
            child: Text(
              _stato != null || (_sede != null && _soloSede)
                  ? 'Nessuna consegna con questi filtri.'
                  : 'Ancora nessuna consegna. A fine lavori: carica in Modelli gli IFC con la fase «As built», poi crea la consegna. AURA controlla i modelli, '
                      'ne legge locali e impianti e prepara i file per il gestionale tecnico.',
              textAlign: TextAlign.center,
            ),
          ),
        for (final r in righe)
          Card(
            child: ListTile(
              key: ValueKey('consegna-${r['id']}'),
              title: Text(testoDi(r['titolo'])),
              subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text([
                  testoDi((r['sede'] as Map?)?['codice']),
                  testoDi((r['contratto'] as Map?)?['codice']),
                  if (r['locali'] != null) '${conta(r['locali'], 'locale', 'locali')}, ${r['asset']} asset' else 'modelli non ancora letti',
                  if (r['consegnata_il'] != null) 'consegnata il ${formatData(r['consegnata_il'])}',
                ].where((x) => x.isNotEmpty).join(' · ')),
                const SizedBox(height: 4),
                etichettaConsegna(r['stato']),
              ]),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => setState(() => _aperta = '${r['id']}'),
            ),
          ),
      ]),
    );
  }
}

/// Le versioni as built da mettere in una consegna: una per modello. [scelte]: modello → versione.
class SceltaVersioni extends StatelessWidget {
  const SceltaVersioni({super.key, required this.modelli, required this.scelte, required this.onCambia, this.altreFasi = 0});

  final List<Riga> modelli;
  final Map<String, String> scelte;
  final VoidCallback onCambia;
  final int altreFasi;

  @override
  Widget build(BuildContext context) => modelli.isEmpty
      ? Text('La sede non ha modelli «As built» pronti.${altreFasi > 0 ? ' Ne ha $altreFasi in un\'altra fase: se sono quelli di fine lavori, cambia la fase in BIM → Modelli.' : ''}',
          key: const ValueKey('consegna-senza-modelli'))
      : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          for (final m in modelli) ...[
            CheckboxListTile(
              key: ValueKey('consegna-modello-${m['id']}'),
              dense: true,
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              value: scelte.containsKey('${m['id']}'),
              title: Text(testoDi(m['titolo'])),
              subtitle: Text(disciplineBim[m['disciplina']] ?? testoDi(m['disciplina'])),
              onChanged: (v) {
                v == true ? scelte['${m['id']}'] = '${elencoDi(m['versioni']).first['id']}' : scelte.remove('${m['id']}');
                onCambia();
              },
            ),
            if (scelte['${m['id']}'] case final scelta? when elencoDi(m['versioni']).length > 1)
              Padding(
                padding: const EdgeInsets.only(left: 40, bottom: 8),
                child: SceltaBim(
                  etichetta: 'Versione',
                  valore: scelta,
                  voci: {for (final v in elencoDi(m['versioni'])) '${v['id']}': 'v${v['numero']} del ${formatData(v['creato_il'])}'},
                  onCambia: (v) {
                    if (v != null) scelte['${m['id']}'] = v;
                    onCambia();
                  },
                ),
              ),
          ],
        ]);
}

/// Il modulo di una consegna nuova; l'id di quella creata.
Future<String?> apriNuovaConsegna(BuildContext context) async {
  final stato = context.read<StatoBim>();
  final api = apiDi(context);
  if (stato.sede == null) {
    final s = await sceglieSede(context);
    if (s == null || !context.mounted) return null;
    stato.scegliSede(s);
  }
  final sede = stato.sede!;
  final Riga letti;
  try {
    letti = oggettoDi(await api.get('$percorsoConsegna/modelli', query: {'sede_id': '${sede['id']}'}));
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return null;
  }
  if (!context.mounted) return null;
  final modelli = elencoDi(letti['modelli']);
  final scelte = {for (final m in modelli) '${m['id']}': '${elencoDi(m['versioni']).first['id']}'};
  final titolo = TextEditingController(text: 'Consegna as built ${testoDi(sede['codice'])}');
  final note = TextEditingController();
  var contratto = stato.contratto;
  String? nuova;
  await apriModulo(
    context,
    titolo: 'Nuova consegna',
    etichettaSalva: 'Crea',
    contenuto: (context, aggiorna) => LiberaAllaFine([titolo, note],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('Sede: ${testoDi(sede['codice'])} – ${testoDi(sede['nome'])}'),
          const SizedBox(height: 12),
          TextField(key: const ValueKey('consegna-titolo'), controller: titolo, decoration: const InputDecoration(labelText: 'Titolo', isDense: true)),
          const SizedBox(height: 12),
          Row(children: [
            Expanded(
              child: Text(contratto == null
                  ? 'Contratto: da scegliere'
                  : 'Contratto: ${[testoDi(contratto!['codice']), testoDi(contratto!['titolo'] ?? contratto!['oggetto_breve'])].where((x) => x.isNotEmpty).join(' – ')}'),
            ),
            TextButton(
              key: const ValueKey('consegna-contratto'),
              onPressed: () async {
                final c = await scegliContratto(context);
                if (c != null) aggiorna(() => contratto = c);
              },
              child: Text(contratto == null ? 'Scegli' : 'Cambia'),
            ),
          ]),
          const SizedBox(height: 8),
          Text('Modelli di fine lavori', style: Theme.of(context).textTheme.titleSmall),
          SceltaVersioni(modelli: modelli, scelte: scelte, altreFasi: (letti['altre_fasi'] as num?)?.toInt() ?? 0, onCambia: () => aggiorna(() {})),
          const SizedBox(height: 12),
          TextField(controller: note, minLines: 2, maxLines: 5, decoration: const InputDecoration(labelText: 'Note', isDense: true)),
        ])),
    salva: () async {
      if (titolo.text.trim().isEmpty) throw 'Scrivi il titolo.';
      if (contratto == null) throw 'Scegli il contratto dei lavori.';
      if (scelte.isEmpty) throw 'Serve almeno un modello «As built».';
      final r = oggettoDi(await api.post(percorsoConsegna, {
        'sede_id': sede['id'], 'contratto_id': int.tryParse('${contratto!['id']}'), 'titolo': titolo.text.trim(), //
        'versioni': scelte.values.toList(), 'note': note.text.trim().isEmpty ? null : note.text.trim(),
      }));
      nuova = '${r['id']}';
    },
  );
  return nuova;
}
