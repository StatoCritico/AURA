import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'approvazioni.dart';
import 'archivio.dart';
import 'caricamento.dart';
import 'comuni_bim.dart';
import 'correzioni.dart';
import 'file_grande.dart';
import 'modulo_modello.dart';
import 'nota_versione.dart';
import 'sedi.dart';
import 'stato_bim.dart';

/// BIM → Modelli: i modelli della sede con le versioni e lo stato della conversione. Si caricano dal computer (a pezzi)
/// o si prendono dall'archivio; quelli spuntati si aprono insieme nel visualizzatore.
class ModelliBim extends StatefulWidget {
  const ModelliBim({super.key});

  @override
  State<ModelliBim> createState() => _ModelliBimState();
}

class _ModelliBimState extends State<ModelliBim> {
  String? _sede; // sede dei modelli in pagina
  List<Riga> _modelli = const [];
  bool _carico = false;
  Object? _errore;
  Timer? _timer;
  bool _attesa = false; // qualcosa era in lavorazione al giro prima
  String? _disciplina;
  String? _fase;

  /// Ogni quanto si rilegge finché una conversione è in coda o in corso.
  static const _ogni = Duration(seconds: 5);

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (sede != _sede) {
      _sede = sede;
      _modelli = const [];
      _disciplina = _fase = null;
      _carica(attesa: true);
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _carica({bool attesa = false}) async {
    _timer?.cancel();
    final sede = _sede;
    if (sede == null) return;
    if (attesa) {
      _carico = true;
      _errore = null;
    }
    try {
      final modelli = await ApiBim(apiDi(context)).modelli(sede);
      if (!mounted || sede != _sede) return;
      setState(() {
        _modelli = modelli;
        _carico = false;
        _errore = null;
      });
      if (modelli.any((m) => versioniDi(m).any(inLavorazione))) {
        _timer = Timer(_ogni, _carica);
        _attesa = true;
      } else if (_attesa) {
        _attesa = false;
        CaricamentoBim.tuttoPronto();
      }
    } catch (e) {
      if (!mounted || sede != _sede) return;
      setState(() {
        _carico = false;
        // durante l'aggiornamento automatico l'elenco resta: si riprova al giro dopo
        if (_modelli.isEmpty) _errore = e;
      });
      if (_modelli.isNotEmpty) _timer = Timer(_ogni * 2, _carica);
    }
  }

  Future<void> _esegui(Future<void> Function() azione, [String? fatto]) async {
    try {
      await azione();
      if (mounted && fatto != null) mostraMessaggio(context, fatto);
      await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// Carica una versione dal computer nel modello [id]; il caricamento continua cambiando scheda.
  void _caricaFile(String id, FileGrande file, String nota) {
    final api = apiDi(context);
    CaricamentoBim.avvia(api, file, (caricamento) async {
      await api.post('$percorsoBim/modelli/$id/versioni', {'caricamento_id': caricamento, if (nota.isNotEmpty) 'nota': nota});
      if (mounted) _carica();
    });
  }

  Future<void> _nuovo() async {
    if (!caricamentoLibero(context)) return;
    final stato = context.read<StatoBim>();
    final api = apiDi(context);
    final r = await apriNuovoModello(context, sede: stato.sede!);
    if (r == null || !mounted) return;
    if (r.file != null) {
      _caricaFile(r.modelloId, r.file!, r.nota);
      _carica();
    } else {
      await _esegui(() => api.post('$percorsoBim/modelli/${r.modelloId}/versioni', {'percorso': r.percorso, if (r.nota.isNotEmpty) 'nota': r.nota}),
          'Modello preso dall\'archivio: la conversione parte da sola');
    }
  }

  Future<void> _nuovaVersione(Riga m, {required bool dallArchivio}) async {
    if (dallArchivio) {
      final percorso = await scegliDallArchivio(context);
      if (percorso == null || !mounted) return;
      final nota = await chiediNotaVersione(context, file: percorso);
      if (nota == null || !mounted) return;
      final api = apiDi(context);
      await _esegui(() => api.post('$percorsoBim/modelli/${m['id']}/versioni', {'percorso': percorso, if (nota.isNotEmpty) 'nota': nota}), 'Versione aggiunta');
      return;
    }
    if (!caricamentoLibero(context)) return;
    final file = await scegliFileGrande(estensioniIfc);
    if (file == null || !mounted) return;
    final nota = await chiediNotaVersione(context, file: '${file.nome} (${dimensioneFile(file.dimensione)})');
    if (nota != null && mounted) _caricaFile('${m['id']}', file, nota);
  }

  Future<void> _elimina(Riga m) async {
    if (!await conferma(context, 'Eliminare «${m['titolo']}»?',
        'Il modello e le sue versioni non compaiono più; i file restano nell\'archivio.')) {
      return;
    }
    if (!mounted) return;
    final stato = context.read<StatoBim>();
    final api = apiDi(context);
    await _esegui(() async {
      await api.delete('$percorsoBim/modelli/${m['id']}');
      stato.apri([for (final a in stato.aperti) if (a.modello != '${m['id']}') a]);
    }, 'Modello eliminato');
  }

  @override
  Widget build(BuildContext context) {
    final stato = context.watch<StatoBim>();
    if (stato.sede == null) return const ServeLaSede(perche: 'I modelli si guardano e si caricano sede per sede.');
    final visibili = [
      for (final m in _modelli)
        if ((_disciplina == null || m['disciplina'] == _disciplina) && (_fase == null || m['fase'] == _fase)) m,
    ];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const BarraCaricamento(),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('bim-nuovo-modello'),
              onPressed: _nuovo,
              icon: const Icon(Icons.add),
              label: const Text('Nuovo modello'),
            ),
          ),
          IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _carica),
          SceltaBim(
            etichetta: 'Disciplina',
            larghezza: 170,
            tutti: 'Tutte',
            valore: _disciplina,
            voci: disciplineBim,
            onCambia: (v) => setState(() => _disciplina = v),
          ),
          SceltaBim(
            etichetta: 'Fase',
            larghezza: 150,
            tutti: 'Tutte',
            valore: _fase,
            voci: fasiBim,
            onCambia: (v) => setState(() => _fase = v),
          ),
          ScaricaTabella.mappe(titolo: 'Modelli BIM', elenco: [
            for (final m in visibili)
              for (final v in versioniDi(m).isEmpty ? const <Riga>[{}] : versioniDi(m)) {'m': m, 'v': v},
          ], colonne: {
            'Modello': (r) => r['m']['titolo'],
            'Disciplina': (r) => disciplineBim[r['m']['disciplina']] ?? r['m']['disciplina'],
            'Fase': (r) => fasiBim[r['m']['fase']] ?? r['m']['fase'],
            'Padiglione': (r) => r['m']['padiglione'] ?? r['m']['padiglione_nome'],
            'Contratto': (r) => r['m']['contratto'] ?? r['m']['contratto_codice'],
            'Versione': (r) => r['v']['numero'],
            'Stato': (r) => testoDi(r['v']['stato']).replaceAll('_', ' '),
            'File': (r) => r['v']['nome_file'],
            'Dimensione': (r) => dimensioneFile(r['v']['dimensione']),
            'Schema IFC': (r) => r['v']['schema_ifc'],
            'Elementi': (r) => oggettoDi(r['v']['statistiche'])['elementi'],
            'Caricata il': (r) => dataOra(r['v']['creato_il']),
            'Nota della versione': (r) => r['v']['nota'],
            'Approvazione': (r) => r['v'].isEmpty ? null : statiApprovazione[r['v']['approvazione']],
            'Note': (r) => r['m']['note'],
          }),
        ]),
      ),
      Expanded(child: _corpo(visibili)),
      if (stato.aperti.isNotEmpty) _barraAperti(stato),
    ]);
  }

  Widget _corpo(List<Riga> visibili) {
    if (_carico) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    if (_errore != null) {
      return RiquadroAvviso(
        icona: Icons.error_outline,
        errore: true,
        titolo: 'Elenco dei modelli non disponibile',
        righe: ['$_errore'],
        azioni: [TextButton.icon(onPressed: () => _carica(), icon: const Icon(Icons.refresh), label: const Text('Riprova'))],
      );
    }
    if (visibili.isEmpty) {
      return RiquadroAvviso(
        icona: Icons.view_in_ar_outlined,
        titolo: _modelli.isEmpty ? 'Nessun modello per questa sede' : 'Nessun modello con questi filtri',
        righe: [if (_modelli.isEmpty) 'Con «Nuovo modello» si carica un file IFC dal computer o lo si prende dall\'archivio.'],
      );
    }
    return ListView(padding: const EdgeInsets.fromLTRB(12, 4, 12, 12), children: [for (final m in visibili) _scheda(m)]);
  }

  Widget _barraAperti(StatoBim stato) {
    final tema = Theme.of(context);
    final n = stato.aperti.length;
    return Material(
      color: tema.colorScheme.primaryContainer,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        child: Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 8,
          children: [
            Text(n == 1 ? '1 modello scelto' : '$n modelli scelti'),
            Row(mainAxisSize: MainAxisSize.min, children: [
              TextButton(onPressed: () => stato.apri(const []), child: const Text('Nessuno')),
              FilledButton.icon(
                key: const ValueKey('bim-apri-insieme'),
                onPressed: () => stato.vaiA?.call('Visualizzatore'),
                icon: const Icon(Icons.threed_rotation),
                label: const Text('Apri insieme'),
              ),
            ]),
          ],
        ),
      ),
    );
  }

  Widget _scheda(Riga m) {
    final tema = Theme.of(context);
    final stato = context.read<StatoBim>();
    final versioni = versioniDi(m);
    final pronta = versioni.where((v) => v['stato'] == 'pronto').firstOrNull;
    final scelto = stato.aperti.any((a) => a.modello == '${m['id']}');
    final contratto = testoDi(m['contratto'] ?? m['contratto_codice']);
    final padiglione = testoDi(m['padiglione'] ?? m['padiglione_nome']);
    return Card(
      key: ValueKey('bim-modello-${m['id']}'),
      margin: const EdgeInsets.only(bottom: 10),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(4, 8, 4, 0),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Tooltip(
              message: pronta == null ? 'Si apre quando la conversione è finita' : 'Da aprire insieme agli altri',
              child: Checkbox(
                key: ValueKey('bim-scegli-${m['id']}'),
                semanticLabel: 'Scegli ${m['titolo']}',
                value: scelto,
                onChanged: pronta == null
                    ? null
                    : (v) => v == true
                        ? stato.cambia(aperto(m, pronta))
                        : stato.apri([for (final a in stato.aperti) if (a.modello != '${m['id']}') a]),
              ),
            ),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.only(top: 10),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(testoDi(m['titolo']), style: tema.textTheme.titleMedium),
                  const SizedBox(height: 6),
                  Wrap(spacing: 6, runSpacing: 4, children: [
                    EtichettaStato(disciplineBim[m['disciplina']] ?? testoDi(m['disciplina']),
                        icona: iconaDisciplina(m['disciplina'])),
                    EtichettaStato(fasiBim[m['fase']] ?? testoDi(m['fase'])),
                    if (padiglione.isNotEmpty) EtichettaStato(padiglione, icona: Icons.domain_outlined),
                    if (contratto.isNotEmpty) EtichettaStato(contratto, icona: Icons.handshake_outlined),
                  ]),
                  if (testoDi(m['note']).isNotEmpty)
                    Padding(padding: const EdgeInsets.only(top: 6), child: Text(testoDi(m['note']))),
                ]),
              ),
            ),
            AzioneModifica(
              child: PopupMenuButton<String>(
                key: ValueKey('bim-azioni-${m['id']}'),
                tooltip: 'Azioni sul modello',
                onSelected: (v) async {
                  switch (v) {
                    case 'file':
                      _nuovaVersione(m, dallArchivio: false);
                    case 'archivio':
                      _nuovaVersione(m, dallArchivio: true);
                    case 'modifica':
                      if (await apriModificaModello(context, m) && mounted) _carica();
                    case 'elimina':
                      _elimina(m);
                  }
                },
                itemBuilder: (_) => [
                  voceMenu('file', 'Nuova versione dal computer'),
                  voceMenu('archivio', 'Nuova versione dall\'archivio'),
                  voceMenu('modifica', 'Modifica i dati'),
                  voceMenu('elimina', 'Elimina'),
                ],
              ),
            ),
          ]),
        ),
        if (versioni.isEmpty)
          const Padding(
            padding: EdgeInsets.fromLTRB(16, 8, 16, 12),
            child: Text('Ancora nessuna versione: aggiungi il file IFC dal menu del modello.'),
          )
        else ...[
          _versione(m, versioni.first),
          if (versioni.length > 1)
            ExpansionTile(
              shape: const Border(),
              title: Text('Versioni precedenti (${versioni.length - 1})', style: tema.textTheme.bodyMedium),
              children: [for (final v in versioni.skip(1)) _versione(m, v)],
            ),
        ],
      ]),
    );
  }

  Widget _versione(Riga m, Riga v) {
    final tema = Theme.of(context);
    final stato = context.read<StatoBim>();
    final api = apiDi(context);
    final (testo, colore, icona) = switch (v['stato']) {
      'pronto' => ('Pronto', Colors.green.shade800, Icons.check),
      'in_corso' => ('Conversione in corso', tema.colorScheme.primary, Icons.sync),
      'in_coda' => ('In coda', tema.colorScheme.primary, Icons.schedule),
      'errore' => ('Conversione non riuscita', tema.colorScheme.error, Icons.error_outline),
      final altro => (testoDi(altro), tema.colorScheme.onSurfaceVariant, Icons.help_outline),
    };
    final elementi = oggettoDi(v['statistiche'])['elementi'];
    final id = '${v['id']}';
    return Padding(
      key: ValueKey('bim-versione-$id'),
      padding: const EdgeInsets.fromLTRB(16, 8, 4, 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('Versione ${v['numero'] ?? ''}', style: tema.textTheme.titleSmall),
          EtichettaStato(testo, colore: colore, icona: icona),
          if (v['stato'] == 'pronto') EtichettaApprovazione(v['approvazione']),
          Text([
            testoDi(v['nome_file']),
            dimensioneFile(v['dimensione']),
            testoDi(v['schema_ifc']),
            if (elementi is num) '$elementi elementi',
            dataOra(v['creato_il']),
          ].where((x) => x.isNotEmpty).join(' · '), style: tema.textTheme.bodySmall),
        ]),
        if (testoDi(v['nota']).isNotEmpty)
          Padding(padding: const EdgeInsets.only(top: 4), child: Text(testoDi(v['nota']), key: ValueKey('bim-nota-$id'))),
        // in coda con un motivo: il servizio è spento o occupato e il worker riprova da solo
        if (v['stato'] != 'pronto' && testoDi(v['errore']).isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(testoDi(v['errore']), style: v['stato'] == 'errore' ? TextStyle(color: tema.colorScheme.error) : null),
          ),
        for (final a in vociDi(oggettoDi(v['statistiche'])['avvisi']))
          Padding(padding: const EdgeInsets.only(top: 4), child: Text('$a', style: tema.textTheme.bodySmall)),
        Wrap(spacing: 4, children: [
          if (v['stato'] == 'pronto')
            TextButton.icon(
              key: ValueKey('bim-apri-$id'),
              onPressed: () {
                stato.apri([aperto(m, v)]);
                stato.vaiA?.call('Visualizzatore');
              },
              icon: const Icon(Icons.threed_rotation, size: 18),
              label: const Text('Apri'),
            ),
          AzioneModifica(
            child: TextButton.icon(
              onPressed: () => salvaFile(api, '$percorsoBim/versioni/$id/ifc', testoDi(v['nome_file'])),
              icon: const Icon(Icons.download_outlined, size: 18),
              label: const Text('IFC'),
            ),
          ),
          if (v['stato'] == 'pronto')
            AzioneModifica(
              child: Tooltip(
                message: 'Il modello già convertito per il visualizzatore (formato Fragments)',
                child: TextButton.icon(
                  onPressed: () => salvaFile(api, '$percorsoBim/versioni/$id/frag', 'modello.frag'),
                  icon: const Icon(Icons.download_outlined, size: 18),
                  label: const Text('FRAG'),
                ),
              ),
            ),
          // solo l'ultima versione: da una vecchia si perderebbero le modifiche venute dopo
          if (v['stato'] == 'pronto' && '${versioniDi(m).firstWhere((x) => x['stato'] != 'errore', orElse: () => v)['id']}' == id)
            AzioneModifica(
              child: TextButton.icon(
                key: ValueKey('bim-correggi-$id'),
                onPressed: () async {
                  await correggiModello(context, [aperto(m, v)]);
                  if (mounted) _carica();
                },
                icon: const Icon(Icons.edit_note, size: 18),
                label: const Text('Correggi in Excel'),
              ),
            ),
          if (v['stato'] == 'errore' || v['stato'] == 'pronto')
            AzioneModifica(
              child: TextButton.icon(
                key: ValueKey('bim-riconverti-$id'),
                onPressed: () => _esegui(() => api.post('$percorsoBim/versioni/$id/riconverti'), 'Conversione rimessa in coda'),
                icon: const Icon(Icons.sync, size: 18),
                label: const Text('Riconverti'),
              ),
            ),
        ]),
      ]),
    );
  }
}
