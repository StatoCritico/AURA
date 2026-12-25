import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'acdat.dart';
import 'api_bim.dart';
import 'comuni_bim.dart';
import 'modulo_modello.dart';
import 'sedi.dart';
import 'stato_bim.dart';

const _ogni = {'0': 'Solo a mano', '15': 'Ogni 15 minuti', '60': 'Ogni ora', '360': 'Ogni 6 ore', '1440': 'Ogni giorno'};

/// ACDat → Progetti: progetto dell'ACDat ↔ sede e contratto.
class ProgettiAcdat extends StatefulWidget {
  const ProgettiAcdat({super.key});

  @override
  State<ProgettiAcdat> createState() => _ProgettiAcdatState();
}

class _ProgettiAcdatState extends State<ProgettiAcdat> {
  late Future<(List<Riga>, List<Riga>)> _dati = _leggi();
  String? _inCorso;

  Future<(List<Riga>, List<Riga>)> _leggi() async {
    final api = apiDi(context);
    final c = await leggiCollegamenti(context);
    return (c, c.isEmpty ? const <Riga>[] : elencoDi(await api.get('$percorsoAcdat/progetti')));
  }

  void _carica() => setState(() {
        _dati = _leggi();
      });

  Future<void> _aggiorna(Riga p) async {
    setState(() => _inCorso = '${p['id']}');
    try {
      final r = oggettoDi(await apiDi(context).post('$percorsoAcdat/progetti/${p['id']}/allinea'));
      if (!mounted) return;
      mostraMessaggio(context, riassunto(r));
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _inCorso = null);
    }
  }

  static String riassunto(Riga r) {
    final s = r['segnalazioni'] is Map ? oggettoDi(r['segnalazioni']) : null;
    final d = r['documenti'] is Map ? oggettoDi(r['documenti']) : null;
    return [
      if (s != null) 'Segnalazioni: ${s['create']} nuove, ${s['aggiornate']} aggiornate, ${s['conflitti']} in conflitto.',
      if (d != null) 'Documenti: ${d['nuovi']} versioni nuove su ${d['controllati']} seguiti.',
      ...vociDi(r['errori']).map((e) => '$e'),
      ...vociDi(s?['avvisi']).take(3).map((e) => '$e'),
      if (s == null && d == null && vociDi(r['errori']).isEmpty) 'Niente da aggiornare con le funzioni che questo ACDat offre.',
    ].join(' ');
  }

  Future<void> _togli(Riga p) async {
    if (!await conferma(context, 'Togli il progetto', 'AURA smette di aggiornarsi da «${p['nome']}». I dati già arrivati restano.') || !mounted) return;
    try {
      await apiDi(context).delete('$percorsoAcdat/progetti/${p['id']}');
      if (mounted) _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<(List<Riga>, List<Riga>)>(
        future: _dati,
        riprova: _carica,
        builder: (context, dati) {
          final (collegamenti, progetti) = dati;
          if (collegamenti.isEmpty) return const NessunCollegamento();
          return ListView(padding: const EdgeInsets.all(16), children: [
            Wrap(children: [
              AzioneModifica(
                child: FilledButton.icon(
                  key: const ValueKey('acdat-associa'),
                  onPressed: () async {
                    if (await _apriProgetto(context, collegamenti) && mounted) _carica();
                  },
                  icon: const Icon(Icons.add),
                  label: const Text('Associa un progetto'),
                ),
              ),
              ScaricaTabella.mappe(titolo: 'Progetti ACDat', elenco: progetti, colonne: {
                'Progetto': 'nome',
                'ACDat': 'collegamento',
                'Sede': 'sede',
                'Contratto': 'contratto',
                'Aggiornamento': (p) => _ogni['${p['ogni_minuti']}'] ?? 'ogni ${p['ogni_minuti']} minuti',
                'Ultimo riuscito': (p) => dataOra(p['allineato_il']),
                'Conflitti': (p) => oggettoDi(p['segnalazioni'])['conflitto'],
                'Esito': 'esito',
              }),
            ]),
            const SizedBox(height: 12),
            if (progetti.isEmpty)
              const Text('Nessun progetto associato: l\'associazione dice ad AURA a quale sede e contratto vanno i documenti e le segnalazioni.'),
            for (final p in progetti) _scheda(p, collegamenti),
          ]);
        },
      );

  Widget _scheda(Riga p, List<Riga> collegamenti) {
    final conti = oggettoDi(p['segnalazioni']);
    final conflitti = (conti['conflitto'] as num?)?.toInt() ?? 0;
    final minuti = '${p['ogni_minuti']}';
    return Sezione(
      key: ValueKey('acdat-progetto-${p['id']}'),
      titolo: testoDi(p['nome']),
      azioni: [
        AzioneModifica(
          child: TextButton.icon(
            key: ValueKey('acdat-aggiorna-${p['id']}'),
            onPressed: _inCorso == null ? () => _aggiorna(p) : null,
            icon: const Icon(Icons.south_west),
            label: Text(_inCorso == p['id'] ? 'Attendi…' : 'Aggiorna dall\'ACDat'),
          ),
        ),
        AzioneModifica(
          child: IconButton(
            tooltip: 'Modifica l\'associazione',
            icon: const Icon(Icons.edit_outlined),
            onPressed: () async {
              if (await _apriProgetto(context, collegamenti, p) && mounted) _carica();
            },
          ),
        ),
        AzioneModifica(child: IconButton(tooltip: 'Togli il progetto', icon: const Icon(Icons.delete_outline), onPressed: () => _togli(p))),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('ACDat: ${testoDi(p['collegamento'])}'),
        Text('Sede: ${testoDi(p['sede']).isEmpty ? 'non indicata' : p['sede']}'),
        Text('Contratto: ${testoDi(p['contratto']).isEmpty ? 'non indicato' : p['contratto']}'),
        Text('Aggiornamento: ${(_ogni[minuti] ?? 'ogni $minuti minuti').toLowerCase()}; ultimo riuscito '
            '${p['allineato_il'] == null ? 'mai' : dataOra(p['allineato_il'])}'),
        if (testoDi(p['esterno_id']).isEmpty) const Text('Solo documenti: nessun progetto BCF associato.'),
        if (conflitti > 0)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: EtichettaStato(conflitti == 1 ? '1 conflitto da risolvere' : '$conflitti conflitti da risolvere',
                icona: Icons.warning_amber_outlined, colore: coloreEsito(context, 'conflitto')),
          ),
        if (testoDi(p['esito']).isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(testoDi(p['esito']), style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ),
      ]),
    );
  }
}

Future<bool> _apriProgetto(BuildContext context, List<Riga> collegamenti, [Riga? p]) {
  final api = apiDi(context);
  final sedeDiLavoro = context.read<StatoBim?>()?.sede;
  final attivi = [for (final c in collegamenti) if (c['attivo'] == true || c['id'] == p?['collegamento_id']) c];
  var collegamento = p?['collegamento_id'] as String?;
  if (collegamento == null && attivi.length == 1) collegamento = '${attivi.first['id']}';
  Object? esterno = p?['esterno_id'];
  final nome = TextEditingController(text: testoDi(p?['nome']));
  Object? sede = p == null ? (sedeDiLavoro ?? const {})['id'] : p['sede_id'];
  var nomeSedeScelta = p == null ? (sedeDiLavoro == null ? '' : nomeSede(sedeDiLavoro)) : testoDi(p['sede']);
  Object? contratto = p?['contratto_id'];
  var nomeContratto = testoDi(p?['contratto']);
  var disciplina = testoDi(p?['disciplina']).isEmpty ? 'altro' : '${p!['disciplina']}';
  var fase = testoDi(p?['fase']).isEmpty ? 'progetto' : '${p!['fase']}';
  var ogni = '${p?['ogni_minuti'] ?? 60}';
  var importa = p?['importa_nuovi'] == true, segnalazioni = p?['allinea_segnalazioni'] != false;
  const spazio = SizedBox(height: 12);
  Riga? scelto() => attivi.where((c) => '${c['id']}' == collegamento).firstOrNull;

  return apriModulo(
    context,
    titolo: p == null ? 'Associa un progetto' : 'Modifica l\'associazione',
    contenuto: (context, aggiorna) => LiberaAllaFine([nome],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (p == null) ...[
            SceltaBim(
              etichetta: 'ACDat',
              valore: collegamento,
              voci: {for (final c in attivi) '${c['id']}': testoDi(c['nome'])},
              onCambia: (v) => aggiorna(() {
                collegamento = v;
                esterno = null;
              }),
            ),
            spazio,
            if (scelto() != null && puo(scelto()!, 'bcf.progetti'))
              CampoCollegato(
                etichetta: 'Progetto nell\'ACDat',
                valore: esterno == null ? 'Nessuno: solo documenti' : nome.text,
                onScegli: () async {
                  final r = await cercaVoce(
                    context,
                    titolo: 'Progetti che il tuo account vede',
                    suggerimento: 'Nome',
                    cerca: (q) async => [
                      for (final x in elencoDi(await api.get('$percorsoAcdat/collegamenti/$collegamento/progetti-esterni')))
                        if (x['associato'] != true && testoDi(x['nome']).toLowerCase().contains(q.toLowerCase())) x,
                    ],
                    testo: (x) => (testoDi(x['nome']), testoDi(x['id'])),
                  );
                  if (r != null) {
                    aggiorna(() {
                      esterno = r['id'];
                      nome.text = testoDi(r['nome']);
                    });
                  }
                },
                onTogli: esterno == null ? null : () => aggiorna(() => esterno = null),
              )
            else if (scelto() != null)
              Text('Questo ACDat non elenca i progetti (${motivoMancante(scelto()!, 'bcf.progetti')}): si associa per i soli documenti.'),
            spazio,
          ],
          TextField(key: const ValueKey('acdat-progetto-nome'), controller: nome, decoration: const InputDecoration(labelText: 'Nome', isDense: true)),
          spazio,
          CampoCollegato(
            etichetta: 'Sede',
            valore: nomeSedeScelta,
            onScegli: () async {
              final s = await sceglieSede(context);
              if (s != null) {
                aggiorna(() {
                  sede = s['id'];
                  nomeSedeScelta = nomeSede(s);
                });
              }
            },
            onTogli: sede == null
                ? null
                : () => aggiorna(() {
                      sede = null;
                      nomeSedeScelta = '';
                    }),
          ),
          spazio,
          CampoCollegato(
            etichetta: 'Contratto (facoltativo)',
            valore: nomeContratto,
            onScegli: () async {
              final k = await scegliContratto(context);
              if (k != null) {
                aggiorna(() {
                  contratto = k['id'];
                  nomeContratto = testoContratto(k).$1;
                });
              }
            },
            onTogli: contratto == null
                ? null
                : () => aggiorna(() {
                      contratto = null;
                      nomeContratto = '';
                    }),
          ),
          spazio,
          SceltaBim(etichetta: 'Disciplina dei modelli nuovi', valore: disciplina, voci: disciplineBim, onCambia: (v) => aggiorna(() => disciplina = v ?? 'altro')),
          spazio,
          SceltaBim(etichetta: 'Fase dei modelli nuovi', valore: fase, voci: fasiBim, onCambia: (v) => aggiorna(() => fase = v ?? 'progetto')),
          spazio,
          SceltaBim(etichetta: 'Aggiornamento dall\'ACDat', valore: ogni, voci: _ogni, onCambia: (v) => aggiorna(() => ogni = v ?? '60')),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Prendi le segnalazioni'),
            value: segnalazioni,
            onChanged: (v) => aggiorna(() => segnalazioni = v),
          ),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Prendi da solo le versioni nuove dei documenti seguiti'),
            subtitle: const Text('Altrimenti AURA le propone e decidi tu'),
            value: importa,
            onChanged: (v) => aggiorna(() => importa = v),
          ),
        ])),
    salva: () async {
      if (collegamento == null) throw 'Scegli l\'ACDat.';
      if (nome.text.trim().isEmpty) throw 'Scrivi il nome.';
      final corpo = {
        'nome': nome.text.trim(),
        'sede_id': sede,
        'contratto_id': contratto,
        'disciplina': disciplina,
        'fase': fase,
        'ogni_minuti': int.parse(ogni),
        'importa_nuovi': importa,
        'allinea_segnalazioni': segnalazioni,
      };
      p == null
          ? await api.post('$percorsoAcdat/progetti', {...corpo, 'collegamento_id': collegamento, 'esterno_id': esterno})
          : await api.patch('$percorsoAcdat/progetti/${p['id']}', corpo);
    },
  );
}
