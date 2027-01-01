import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'codici_cerca.dart';
import 'codici_confronto.dart';
import 'codici_formati.dart';
import 'comuni_bim.dart';
import 'correzioni.dart';
import 'sedi.dart';
import 'stato_bim.dart';
import 'verifiche_riquadro.dart';
import 'vista_bim.dart';

/// BIM → Verifica progetto → Codici di locali e asset (common/bim/codici.py). L'anagrafica resta nel gestionale tecnico
/// dell'ente: qui si controllano i codici scritti nei modelli e si confrontano con un elenco esportato da lì.
class CodiciBim extends StatefulWidget {
  const CodiciBim({super.key});

  static const parti = <String>['Controllo', 'Confronto con il gestionale', 'Cerca un codice', 'Formati'];

  @override
  State<CodiciBim> createState() => _CodiciBimState();
}

class _CodiciBimState extends State<CodiciBim> {
  int _parte = 0;

  /// Configurazione, categorie, elenchi importati: la usano tutte le parti.
  Riga? _dati;
  Object? _errore;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = oggettoDi(await apiDi(context).get('$percorsoBim/codici'));
      if (mounted) {
        setState(() {
          // senza formati non c'è niente da controllare: si comincia da lì
          if (_dati == null && configurazioneVuota(r)) _parte = 3;
          _dati = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final dati = _dati;
    final senzaSede = context.watch<StatoBim>().sede == null && _parte != 3;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
        child: Row(children: [
          for (final (i, p) in CodiciBim.parti.indexed)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(key: ValueKey('codici-parte-$i'), label: Text(p), selected: _parte == i, onSelected: (_) => setState(() => _parte = i)),
            ),
        ]),
      ),
      Expanded(
        child: dati == null
            ? Center(
                child: _errore == null
                    ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')
                    : Column(mainAxisSize: MainAxisSize.min, children: [
                        Padding(padding: const EdgeInsets.all(12), child: Text('$_errore', textAlign: TextAlign.center)),
                        TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
                      ]),
              )
            : senzaSede
                ? const ServeLaSede(perche: 'I codici si controllano sui modelli di una sede.')
                : configurazioneVuota(dati) && _parte < 2
                    ? RiquadroAvviso(
                        icona: Icons.pin_outlined,
                        titolo: 'I formati dei codici non sono ancora configurati',
                        righe: const ['Serve sapere come sono fatti i codici dell\'ente e dove stanno negli elementi del modello.'],
                        azioni: [FilledButton(onPressed: () => setState(() => _parte = 3), child: const Text('Vai ai formati'))],
                      )
                    : switch (_parte) {
                        0 => const ControlloCodici(),
                        1 => ConfrontoCodici(dati: dati, suCambio: _carica),
                        2 => const CercaCodice(),
                        _ => FormatiCodici(dati: dati, suCambio: (d) => setState(() => _dati = d)),
                      },
      ),
    ]);
  }
}

bool configurazioneVuota(Riga dati) => vociDi(oggettoDi(dati['config'])['regole']).isEmpty;

/// I modelli con le versioni [versioni], da aprire nel visualizzatore; gli altri già aperti restano.
Future<List<ModelloAperto>> modelliDaAprire(BuildContext context, Set<String> versioni) async {
  final stato = context.read<StatoBim>();
  final gia = {for (final m in stato.aperti) m.versione};
  if (gia.containsAll(versioni)) return stato.aperti;
  final nuovi = <ModelloAperto>[
    for (final m in await ApiBim(apiDi(context)).modelli(stato.sedeId!))
      for (final v in versioniDi(m)) if (versioni.contains('${v['id']}')) aperto(m, v),
  ];
  final modelli = {for (final m in nuovi) m.modello};
  return [for (final a in stato.aperti) if (!modelli.contains(a.modello)) a, ...nuovi];
}

/// Apre il visualizzatore con gli [elementi] ({versione, guid}) evidenziati.
Future<void> mostraElementi(BuildContext context, List<Riga> elementi) async {
  final stato = context.read<StatoBim>();
  final scelti = [for (final e in elementi) if (testoDi(e['guid']).isNotEmpty) {'versione': '${e['versione']}', 'guid': '${e['guid']}'}];
  if (scelti.isEmpty) return;
  try {
    final modelli = await modelliDaAprire(context, {for (final e in scelti) e['versione']!});
    stato.mostraNelModello([{'tipo': 'evidenzia', 'elementi': scelti, 'zoom': true}], modelli: modelli);
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
  }
}

/// I controlli già fatti sui codici della sede (verifiche di tipo «dati») e uno nuovo. Gli esiti si guardano come quelli
/// delle altre verifiche: stato, nota, segnalazione BCF.
class ControlloCodici extends StatefulWidget {
  const ControlloCodici({super.key});

  @override
  State<ControlloCodici> createState() => _ControlloCodiciState();
}

class _ControlloCodiciState extends State<ControlloCodici> {
  String? _sede;
  List<Riga>? _controlli;
  Object? _errore;
  bool _inCorso = false;
  String? _aperto;

  /// Qui non c'è il modello accanto: «evidenzia» apre il visualizzatore.
  final _controllo = ControlloVistaBim();

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final stato = context.watch<StatoBim>();
    _controllo.mittente = (m) {
      if (m['tipo'] == 'evidenzia') stato.mostraNelModello([m]);
    };
    if (stato.sedeId != _sede) {
      _sede = stato.sedeId;
      _controlli = null;
      _aperto = null;
      _carica();
    }
  }

  Future<void> _carica() async {
    final sede = _sede;
    if (sede == null) return;
    try {
      final r = elencoDi(await apiDi(context).get('$percorsoBim/verifiche', query: {'sede_id': sede, 'tipo': 'dati'}), 'verifiche');
      if (!mounted || sede != _sede) return;
      setState(() {
        _controlli = [for (final v in r) if (oggettoDi(v['parametri'])['controllo'] == 'codici') v];
        _errore = null;
      });
    } catch (e) {
      if (mounted && sede == _sede) setState(() => _errore = e);
    }
  }

  Future<void> _nuovo() async {
    final stato = context.read<StatoBim>();
    final api = apiDi(context);
    setState(() => _inCorso = true);
    try {
      final pronti = [
        for (final m in await ApiBim(api).modelli(stato.sedeId!))
          if (versioniDi(m).where((v) => v['stato'] == 'pronto').firstOrNull case final v?) (m, v),
      ];
      if (!mounted) return;
      if (pronti.isEmpty) return mostraMessaggio(context, 'Nessun modello pronto per questa sede: caricane uno dalla scheda Modelli.');
      final scelti = {for (final p in pronti) '${p.$2['id']}'};
      Riga? fatto;
      final ok = await apriModulo(
        context,
        titolo: 'Controlla i codici',
        etichettaSalva: 'Controlla',
        contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Text('Codici mancanti, scritti male, ripetuti, o diversi da sede, piano e classe dell\'elemento. '
              'I codici ripetuti si cercano anche negli altri modelli della sede.'),
          const SizedBox(height: 8),
          for (final (m, v) in pronti)
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              value: scelti.contains('${v['id']}'),
              title: Text(testoDi(m['titolo'])),
              subtitle: Text('versione ${v['numero']} · ${disciplineBim[m['disciplina']] ?? ''}'),
              onChanged: (si) => aggiorna(() => si == true ? scelti.add('${v['id']}') : scelti.remove('${v['id']}')),
            ),
        ]),
        salva: () async {
          if (scelti.isEmpty) throw 'Scegli almeno un modello.';
          fatto = oggettoDi(await api.post('$percorsoBim/codici/controllo', {'sede_id': stato.sede?['id'], 'versioni': scelti.toList()}));
        },
      );
      if (ok && mounted) {
        await _carica();
        if (mounted && fatto != null) await _apri(fatto!);
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  Future<void> _apri(Riga v) async {
    final stato = context.read<StatoBim>();
    try {
      stato.apri(await modelliDaAprire(context, {for (final x in vociDi(v['versioni'])) '$x'}));
    } catch (_) {
      // gli esiti si leggono lo stesso; per vederli nel modello si aprono i modelli a mano
    }
    if (mounted) setState(() => _aperto = '${v['id']}');
  }

  Future<void> _elimina(Riga v) async {
    if (!await conferma(context, 'Eliminare «${v['titolo']}»?', 'Si perdono gli esiti; le segnalazioni già create restano.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete('$percorsoBim/verifiche/${v['id']}');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_aperto != null) {
      final v = _controlli?.where((x) => '${x['id']}' == _aperto).firstOrNull;
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (v != null) NonConfrontati(oggettoDi(v['riepilogo'])),
        if (v != null && oggettoDi(v['riepilogo'])['da_correggere'] != 0) CorreggiCodici(versioni: [for (final x in vociDi(v['versioni'])) '$x']),
        Expanded(
          child: EsitiVerifica(key: ValueKey('esiti-$_aperto'), id: _aperto!, controllo: _controllo, indietro: () => setState(() => _aperto = null)),
        ),
      ]);
    }
    final v = _controlli;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
        child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('codici-controlla'),
              onPressed: _inCorso ? null : _nuovo,
              icon: const Icon(Icons.fact_check_outlined),
              label: Text(_inCorso ? 'Attendi…' : 'Controlla i codici'),
            ),
          ),
          IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh, size: 20), onPressed: _carica),
          ScaricaTabella.mappe(titolo: 'Controlli dei codici', compatto: true, elenco: v ?? const [], colonne: {
            'Controllo': 'titolo',
            'Esito': (x) => riepilogoVerifica(oggettoDi(x)),
            'Data': (x) => dataOra(x['creato_il']),
          }),
        ]),
      ),
      Expanded(
        child: v == null
            ? Center(child: _errore == null ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso') : Text('$_errore', textAlign: TextAlign.center))
            : ListView(children: [
                if (v.isEmpty)
                  const Padding(
                    padding: EdgeInsets.all(16),
                    child: Text('Nessun controllo dei codici su questa sede.', textAlign: TextAlign.center),
                  ),
                for (final x in v)
                  ListTile(
                    key: ValueKey('controllo-${x['id']}'),
                    leading: const Icon(Icons.pin_outlined),
                    title: Text(testoDi(x['titolo'])),
                    subtitle: Text('${riepilogoVerifica(x)} · ${dataOra(x['creato_il'])}'),
                    trailing: AzioneModifica(
                      child: IconButton(tooltip: 'Elimina il controllo', icon: const IconaElimina(size: 20), onPressed: () => _elimina(x)),
                    ),
                    onTap: () => _apri(x),
                  ),
              ]),
      ),
    ]);
  }
}

/// «Correggi in Excel»: gli elementi con il codice mancante o errato di una delle [versioni] controllate. Nasce una versione del modello:
/// conta il permesso su Modelli.
class CorreggiCodici extends StatelessWidget {
  const CorreggiCodici({super.key, required this.versioni});

  final List<String> versioni;

  Future<void> _apri(BuildContext context) async {
    try {
      final modelli = await ApiBim(apiDi(context)).conVersioni(context.read<StatoBim>().sedeId!, versioni);
      if (!context.mounted) return;
      if (modelli.isEmpty) return mostraMessaggio(context, 'I modelli di questo controllo non ci sono più.');
      final scelto = modelli.length == 1
          ? modelli.single
          : await showDialog<ModelloAperto>(
              context: context,
              builder: (c) => SimpleDialog(title: const Text('Di quale modello?'), children: [
                for (final m in modelli) SimpleDialogOption(onPressed: () => Navigator.pop(c, m), child: Text(m.etichetta)),
              ]),
            );
      if (scelto != null && context.mounted) await correggiCodici(context, scelto.versione);
    } catch (e) {
      if (context.mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
        child: Align(
          alignment: Alignment.centerLeft,
          child: AzioneModifica(
            consultazione: !vedeScheda(context, 'bim', 'Modelli') || solaLetturaScheda(context, 'bim', 'Modelli'),
            child: OutlinedButton.icon(
              key: const ValueKey('codici-correggi'),
              onPressed: () => _apri(context),
              icon: const Icon(Icons.edit_note, size: 18),
              label: const Text('Correggi in Excel'),
            ),
          ),
        ),
      );
}

/// Che cosa il controllo non ha potuto confrontare: non sono errori, ma si dice.
class NonConfrontati extends StatelessWidget {
  const NonConfrontati(this.riepilogo, {super.key});

  final Riga riepilogo;

  @override
  Widget build(BuildContext context) {
    final n = oggettoDi(riepilogo['non_confrontati']);
    final piani = elencoDi(n['piani']);
    final righe = [
      if (piani.isNotEmpty)
        'Piani non confrontati, perché il nome non dice il livello: ${[for (final p in piani.take(8)) '«${p['nome']}» (${p['elementi']})'].join(', ')}. '
            'Si associano in Formati → Nomi dei piani.',
      if (n['categorie'] case final num c when c > 0) '$c codici con una categoria che nell\'ontologia non ha una classe IFC: la classe non è stata confrontata.',
      if (n['sede'] case final num s when s > 0) '$s codici con la sede non confrontata.',
      if (riepilogo['troncato'] == true) 'Gli esiti sono troppi: ne è salvata solo una parte.',
    ];
    if (righe.isEmpty) return const SizedBox.shrink();
    return Material(
      key: const ValueKey('codici-non-confrontati'),
      color: Theme.of(context).colorScheme.surfaceContainerHigh,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          for (final r in righe) Text(r, style: Theme.of(context).textTheme.bodySmall),
        ]),
      ),
    );
  }
}
