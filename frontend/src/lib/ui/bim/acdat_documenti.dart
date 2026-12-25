import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'acdat.dart';
import 'acdat_invio.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';

const _stati = {
  'proposto': ('Versione nuova da decidere', Icons.new_releases_outlined),
  'in_coda': ('In coda', Icons.schedule),
  'in_corso': ('Scaricamento in corso', Icons.downloading),
  'importato': ('In AURA', Icons.check_circle_outline),
  'errore': ('Non preso', Icons.error_outline),
  'inviato': ('Inviato', Icons.north_east),
};

/// ACDat → Documenti: si scelgono nelle pagine dell'ACDat, si confermano qui, li scarica il worker.
class DocumentiAcdat extends StatefulWidget {
  const DocumentiAcdat({super.key});

  @override
  State<DocumentiAcdat> createState() => _DocumentiAcdatState();
}

class _DocumentiAcdatState extends State<DocumentiAcdat> {
  late Future<void> _dati = _leggi();
  var _collegamenti = <Riga>[], _progetti = <Riga>[], _documenti = <Riga>[], _invii = <Riga>[];
  String? _progetto;
  bool _attendo = false;
  Timer? _timer;

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _leggi() async {
    final api = apiDi(context);
    _collegamenti = await leggiCollegamenti(context);
    if (_collegamenti.isEmpty) return;
    _progetti = elencoDi(await api.get('$percorsoAcdat/progetti'));
    if (!_progetti.any((p) => '${p['id']}' == _progetto)) _progetto = _progetti.isEmpty ? null : '${_progetti.first['id']}';
    await _leggiStato();
  }

  Future<void> _leggiStato() async {
    final api = apiDi(context);
    _documenti = elencoDi(await api.get('$percorsoAcdat/documenti', query: {'progetto_id': ?_progetto}));
    _invii = elencoDi(await api.get('$percorsoAcdat/invii'));
    if (mounted) _programma();
  }

  /// Si rilegge da sola finché c'è qualcosa in lavorazione.
  void _programma() {
    _timer?.cancel();
    if (_documenti.any((d) => const {'in_coda', 'in_corso'}.contains(d['stato'])) || _aperti.isNotEmpty) {
      _timer = Timer(const Duration(seconds: 5), () async {
        try {
          await _leggiStato();
        } catch (_) {
          _programma(); // rete caduta per un momento
        }
        if (mounted) setState(() {});
      });
    }
  }

  Iterable<Riga> get _aperti => _invii.where((o) => o['tipo'] == 'invio_documenti' && const {'pronta', 'in_corso'}.contains(o['stato']));

  void _carica() => setState(() {
        _dati = _leggi();
      });

  Riga? get _sceltoProgetto => _progetti.where((p) => '${p['id']}' == _progetto).firstOrNull;
  Riga? get _collegamento => _collegamenti.where((c) => c['id'] == _sceltoProgetto?['collegamento_id']).firstOrNull;

  Future<void> _scegli() async {
    setState(() => _attendo = true);
    try {
      final api = apiDi(context);
      final r = oggettoDi(await api.post('$percorsoAcdat/selezioni', {'collegamento_id': _collegamento!['id'], 'progetto_id': _progetto}));
      if (!mounted) return;
      final o = await passaDallAcdat(context, r,
          titolo: 'Scegli i documenti',
          spiegazione: 'Lo standard fa scegliere i documenti nelle pagine dell\'ACDat: scegli lì, poi in AURA confermi quali prendere.');
      if (o == null || !mounted) return;
      if (await _confermaScelti(o) && mounted) _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _attendo = false);
    }
  }

  Future<bool> _confermaScelti(Riga o) async {
    final api = apiDi(context);
    final documenti = elencoDi(o['documenti']);
    bool prendibile(Riga d) => d['gia_preso'] != true && testoDi(d['rifiuto']).isEmpty;
    final scelti = {for (final d in documenti) if (prendibile(d)) d};
    return apriModulo(
      context,
      titolo: 'Documenti da prendere',
      etichettaSalva: 'Prendi',
      contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Text('I file IFC diventano versioni di un modello BIM, con la sede e il contratto del progetto; gli altri vanno in archivio.'),
        for (final d in documenti)
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: Text('${d['titolo']} (${d['versione']})'),
            subtitle: Text([
              [testoDi(d['nome_file']), dimensioneFile(d['dimensione'])].where((x) => x.isNotEmpty).join(', '),
              if (d['gia_preso'] == true) 'Già in AURA',
              if (testoDi(d['rifiuto']).isNotEmpty) testoDi(d['rifiuto']),
              if (d['ifc'] == true && d['modello_id'] != null && d['gia_preso'] != true) 'Nuova versione di un modello che c\'è già',
            ].join('\n')),
            value: scelti.contains(d),
            onChanged: prendibile(d) ? (v) => aggiorna(() => v == true ? scelti.add(d) : scelti.remove(d)) : null,
          ),
      ]),
      salva: () async {
        if (scelti.isEmpty) throw 'Scegli almeno un documento.';
        await api.post('$percorsoAcdat/operazioni/${o['id']}/importa', {
          'documenti': [for (final d in scelti) {'documento_id': d['documento_id'], 'versione': d['versione']}],
        });
      },
    );
  }

  Future<void> _azione(Riga d, String azione) async {
    try {
      await apiDi(context).post('$percorsoAcdat/documenti/${d['id']}', {'azione': azione});
      if (mounted) _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _salva(Riga d) => salvaFile(apiDi(context), '$percorsoAcdat/documenti/${d['id']}/file', testoDi(d['nome_file']));

  Future<void> _invia() async {
    final sede = _sceltoProgetto?['sede_id'] ?? context.read<StatoBim?>()?.sedeId;
    final api = apiDi(context);
    final scelte = <String>{};
    late final List<Riga> versioni;
    setState(() => _attendo = true);
    try {
      versioni = elencoDi(await api.get('$percorsoAcdat/invii/versioni', query: {if (sede != null) 'sede_id': '$sede'}));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    } finally {
      if (mounted) setState(() => _attendo = false);
    }
    if (!mounted) return;
    final ok = await apriModulo(
      context,
      titolo: 'Modelli da inviare',
      etichettaSalva: 'Anteprima',
      contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (versioni.isEmpty) const Text('Nessun modello convertito per la sede del progetto.'),
        for (final v in versioni)
          CheckboxListTile(
            key: ValueKey('acdat-versione-${v['id']}'),
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: Text('${v['titolo']} (v${v['numero']})'),
            subtitle: Text('${v['nome_file']}, ${dimensioneFile(v['dimensione'])}'),
            value: scelte.contains('${v['id']}'),
            onChanged: (x) => aggiorna(() => x == true ? scelte.add('${v['id']}') : scelte.remove('${v['id']}')),
          ),
      ]),
      salva: versioni.isEmpty
          ? null
          : () async {
              if (scelte.isEmpty) throw 'Scegli almeno un modello.';
            },
    );
    if (!ok || !mounted) return;
    final r = await anteprimaInvio(context, 'documenti', {'collegamento_id': _collegamento!['id'], 'progetto_id': _progetto, 'versioni': scelte.toList()});
    if (r == null || !mounted) return;
    final o = await passaDallAcdat(context, r,
        titolo: 'Indica dove metterli',
        spiegazione: 'Nelle pagine dell\'ACDat indica cartella, revisione e stato. I file partono solo quando hai finito lì.');
    if (o != null && mounted) mostraMessaggio(context, 'Invio avviato: l\'andamento è qui sotto');
    if (mounted) _carica();
  }

  @override
  Widget build(BuildContext context) => Caricamento<void>(
        future: _dati,
        riprova: _carica,
        builder: (context, _) {
          if (_collegamenti.isEmpty) return const NessunCollegamento();
          if (_progetti.isEmpty) {
            return const RiquadroAvviso(
              icona: Icons.folder_shared_outlined,
              titolo: 'Associa prima un progetto',
              righe: ['Nella scheda Progetti si dice ad AURA a quale sede e contratto vanno i documenti.'],
            );
          }
          final c = _collegamento;
          return ListView(padding: const EdgeInsets.all(16), children: [
            SceltaBim(
              etichetta: 'Progetto',
              valore: _progetto,
              voci: {for (final p in _progetti) '${p['id']}': '${p['nome']} (${p['collegamento']})'},
              onCambia: (v) {
                _progetto = v;
                _carica();
              },
            ),
            const SizedBox(height: 12),
            Wrap(spacing: 8, runSpacing: 8, children: [
              AzioneModifica(
                child: FilledButton.icon(
                  key: const ValueKey('acdat-scegli'),
                  onPressed: c == null || !puo(c, 'documenti.selezione') || _attendo ? null : _scegli,
                  icon: const Icon(Icons.south_west),
                  label: const Text('Scegli nell\'ACDat'),
                ),
              ),
              AzioneModifica(
                child: OutlinedButton.icon(
                  key: const ValueKey('acdat-invia-modelli'),
                  onPressed: c == null || !puo(c, 'documenti.invio') || _attendo ? null : _invia,
                  icon: const Icon(Icons.north_east),
                  label: const Text('Invia modelli'),
                ),
              ),
              IconButton(tooltip: 'Rileggi', icon: const Icon(Icons.refresh), onPressed: _carica),
              ScaricaTabella.mappe(titolo: 'Documenti ACDat', elenco: _documenti, colonne: {
                'Titolo': 'titolo',
                'Versione': 'versione_esterna',
                'File': 'nome_file',
                'Dimensione': (d) => dimensioneFile(d['dimensione']),
                'Stato': (d) => _stati[d['stato']]?.$1 ?? d['stato'],
                'Errore': 'errore',
                'Seguito': 'segue',
              }),
            ]),
            if (c != null)
              for (final (chiave, cosa) in const [('documenti.selezione', 'Prendere'), ('documenti.invio', 'Inviare')])
                if (!puo(c, chiave)) Text('$cosa documenti non è possibile: ${motivoMancante(c, chiave)}.'),
            for (final o in _invii.where((o) => o['tipo'] == 'invio_documenti' && o['progetto_id'] == _progetto).take(5)) _invio(o),
            const SizedBox(height: 12),
            if (_documenti.isEmpty) const Text('Nessun documento scambiato per questo progetto.'),
            for (final d in _documenti) _documento(d),
          ]);
        },
      );

  Widget _invio(Riga o) {
    final file = elencoDi(oggettoDi(o['esito'])['file']);
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('Invio del ${dataOra(o['creato_il'])}: ${switch (o['stato']) {
          'attesa' => 'da finire nelle pagine dell\'ACDat',
          'pronta' || 'in_corso' => 'in corso',
          'fatta' => 'riuscito',
          'annullata' => 'annullato',
          _ => 'non riuscito',
        }}'),
        if (testoDi(o['errore']).isNotEmpty) Text(testoDi(o['errore']), style: TextStyle(color: coloreEsito(context, 'errore'))),
        for (final f in file) Text('${f['nome_file']}: ${testoDi(f['errore']).isEmpty ? 'inviato, versione ${f['versione']}' : f['errore']}'),
      ]),
    );
  }

  Widget _documento(Riga d) {
    final (detto, icona) = _stati[d['stato']] ?? ('${d['stato']}', Icons.help_outline);
    final pagina = Uri.tryParse(testoDi(d['pagina']));
    final decidere = d['stato'] == 'proposto' || d['stato'] == 'errore';
    return Card(
      key: ValueKey('acdat-documento-${d['id']}'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${d['titolo']} (${d['versione_esterna']})', style: Theme.of(context).textTheme.titleSmall),
          Text([testoDi(d['nome_file']), dimensioneFile(d['dimensione'])].where((x) => x.isNotEmpty).join(', ')),
          const SizedBox(height: 4),
          EtichettaStato(detto, icona: icona, colore: coloreEsito(context, d['stato'])),
          if (testoDi(d['errore']).isNotEmpty) Text(testoDi(d['errore'])),
          Wrap(spacing: 4, runSpacing: 4, children: [
            if (decidere) ...[
              AzioneModifica(
                child: TextButton(
                  key: ValueKey('acdat-prendi-${d['id']}'),
                  onPressed: () => _azione(d, 'prendi'),
                  child: Text(d['stato'] == 'errore' ? 'Riprova' : 'Prendi'),
                ),
              ),
              AzioneModifica(child: TextButton(onPressed: () => _azione(d, 'ignora'), child: const Text('Ignora'))),
            ] else if (d['stato'] == 'importato' || d['stato'] == 'inviato')
              AzioneModifica(
                child: TextButton(
                  onPressed: () => _azione(d, d['segue'] == true ? 'non_seguire' : 'segui'),
                  child: Text(d['segue'] == true ? 'Non seguire più' : 'Segui le versioni nuove'),
                ),
              ),
            if (d['ifc'] == true && d['versione_id'] != null)
              TextButton(onPressed: () => context.read<StatoBim?>()?.vaiA?.call('Modelli'), child: const Text('Vai a Modelli')),
            if (d['scaricabile'] == true) AzioneModifica(child: TextButton(onPressed: () => _salva(d), child: const Text('Scarica'))),
            if (pagina != null && pagina.isScheme('https'))
              TextButton(onPressed: () => launchUrl(pagina, webOnlyWindowName: '_blank'), child: const Text('Apri nell\'ACDat')),
          ]),
        ]),
      ),
    );
  }
}
