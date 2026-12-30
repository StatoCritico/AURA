import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'approvazioni.dart';
import 'comuni_bim.dart';
import 'confronto_versioni.dart';
import 'nota_versione.dart';
import 'sedi.dart';
import 'segnalazione_nuova.dart';
import 'stato_bim.dart';
import 'storia_elemento.dart';

/// BIM → Modelli → Cronologia: tutte le versioni della sede dalla più recente, con chi le ha caricate, la nota, che cosa è
/// cambiato rispetto alla precedente (solo se il confronto è stato fatto) e lo stato di approvazione.
class CronologiaBim extends StatefulWidget {
  const CronologiaBim({super.key});

  @override
  State<CronologiaBim> createState() => _CronologiaBimState();
}

class _CronologiaBimState extends State<CronologiaBim> {
  String? _sede;
  Riga _dati = const {};
  bool _carico = false;
  Object? _errore;
  String? _modello, _persona;
  DateTime? _dal, _al;
  Timer? _timer;
  int _giro = 0;

  /// Ogni quanto si rilegge finché un confronto è in coda o in corso.
  static const _ogni = Duration(seconds: 5);

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (sede != _sede) {
      _sede = sede;
      _dati = const {};
      _modello = _persona = null;
      _dal = _al = null;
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
    final giro = ++_giro;
    if (attesa) _carico = true;
    try {
      final r = oggettoDi(await apiDi(context).get('$percorsoBim/cronologia', query: {
        'sede_id': sede,
        'modello_id': ?_modello,
        'persona': ?_persona,
        if (_dal != null) 'dal': isoData(_dal!),
        if (_al != null) 'al': isoData(_al!),
      }));
      if (!mounted || giro != _giro) return;
      setState(() {
        // le scelte dei filtri restano quelle della sede intera
        _dati = {...r, if (_modello != null) 'modelli': _dati['modelli'], if (_modello != null) 'persone': _dati['persone']};
        _carico = false;
        _errore = null;
      });
      if (elencoDi(r['righe']).any((x) => const {'in_coda', 'in_corso'}.contains(oggettoDi(x['confronto'])['stato']) || inCoda(x))) {
        _timer = Timer(_ogni, _carica);
      }
    } catch (e) {
      if (!mounted || giro != _giro) return;
      setState(() {
        _carico = false;
        if (_dati.isEmpty) _errore = e;
      });
      if (_dati.isNotEmpty) mostraErrore(context, e);
    }
  }

  static bool inCoda(Riga versione) => const {'in_coda', 'in_corso'}.contains(versione['stato']);

  void _filtra(VoidCallback cambia) {
    setState(cambia);
    _carica();
  }

  Future<void> _confronta(Riga r) async {
    try {
      await apiDi(context).post('$percorsoBim/cronologia/confronti', {'versione_id': r['id']});
      if (mounted) await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _apri(Riga r) {
    final stato = context.read<StatoBim>();
    stato.apri([
      ModelloAperto(
          versione: '${r['id']}',
          modello: '${r['modello_id']}',
          titolo: testoDi(r['modello']),
          disciplina: r['disciplina'] as String?,
          numero: (r['numero'] as num?)?.toInt()),
    ]);
    stato.vaiA?.call('Visualizzatore');
  }

  /// I conteggi in parole; vuoto se il confronto non è stato fatto (mai numeri supposti).
  static String conteggi(Riga r) {
    final c = oggettoDi(r['confronto']);
    return c['stato'] == 'pronto' ? '${c['aggiunti'] ?? '?'} aggiunti, ${c['modificati'] ?? '?'} modificati, ${c['tolti'] ?? '?'} tolti' : '';
  }

  @override
  Widget build(BuildContext context) {
    if (_sede == null) return const ServeLaSede(perche: 'La cronologia è delle versioni di una sede.');
    final righe = elencoDi(_dati['righe']);
    final modelli = elencoDi(_dati['modelli']);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SceltaBim(
            etichetta: 'Modello', larghezza: 200, tutti: 'Tutti', valore: _modello,
            voci: {for (final m in modelli) '${m['id']}': testoDi(m['titolo'])}, onCambia: (v) => _filtra(() => _modello = v),
          ),
          SceltaBim(
            etichetta: 'Caricata da', larghezza: 180, tutti: 'Tutti', valore: _persona,
            voci: {for (final p in elencoDi(_dati['persone'])) '${p['utente']}': testoDi(p['nome'])}, onCambia: (v) => _filtra(() => _persona = v),
          ),
          SizedBox(width: 150, child: CampoData(etichetta: 'Dal', valore: _dal, onCambia: (d) => _filtra(() => _dal = d))),
          SizedBox(width: 150, child: CampoData(etichetta: 'Al', valore: _al, onCambia: (d) => _filtra(() => _al = d))),
          IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _carica),
          TextButton.icon(
            key: const ValueKey('cronologia-elemento'),
            onPressed: modelli.isEmpty ? null : () => chiediStoriaElemento(context, modelli, modello: _modello),
            icon: const Icon(Icons.history, size: 18),
            label: const Text('Storia di un elemento'),
          ),
          ScaricaTabella.mappe(titolo: 'Cronologia delle versioni', elenco: righe, colonne: {
            'Modello': 'modello',
            'Versione': 'numero',
            'Caricata il': 'creato_il',
            'Caricata da': 'caricata_da',
            'Nota': 'nota',
            'File': 'nome_file',
            'Precedente': (r) => oggettoDi(r['precedente'])['numero'],
            for (final c in ['aggiunti', 'modificati', 'tolti']) '${c[0].toUpperCase()}${c.substring(1)}': (Map r) => oggettoDi(r['confronto'])[c],
            'Approvazione': (r) => statiApprovazione[r['approvazione']] ?? r['approvazione'],
          }),
        ]),
      ),
      if (_dati['totale'] is num && (_dati['totale'] as num) > righe.length)
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12),
          child: Text('Si vedono le ${righe.length} più recenti su ${_dati['totale']}: restringi con i filtri.'),
        ),
      Expanded(child: _corpo(righe)),
    ]);
  }

  Widget _corpo(List<Riga> righe) {
    if (_carico) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    if (_errore != null) {
      return RiquadroAvviso(
        icona: Icons.error_outline,
        errore: true,
        titolo: 'Cronologia non disponibile',
        righe: ['$_errore'],
        azioni: [TextButton(onPressed: () => _carica(), child: const Text('Riprova'))],
      );
    }
    if (righe.isEmpty) return const Center(child: Text('Nessuna versione con questi filtri.'));
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 12),
      itemCount: righe.length,
      itemBuilder: (context, i) => _riga(righe[i]),
    );
  }

  Widget _riga(Riga r) {
    final tema = Theme.of(context);
    final confronto = oggettoDi(r['confronto']);
    final precedente = oggettoDi(r['precedente']);
    final id = '${r['id']}';
    return Card(
      key: ValueKey('cronologia-$id'),
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 10, 6, 6),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Text('${testoDi(r['modello'])} – versione ${r['numero']}', style: tema.textTheme.titleSmall),
            EtichettaApprovazione(r['approvazione']),
            if (r['stato'] != 'pronto')
              EtichettaStato(inCoda(r) ? 'Conversione in attesa' : 'Conversione non riuscita', colore: inCoda(r) ? null : tema.colorScheme.error),
          ]),
          Text([dataOra(r['creato_il']), testoDi(r['caricata_da']), testoDi(r['nome_file'])].where((x) => x.isNotEmpty).join(' · '), style: tema.textTheme.bodySmall),
          if (testoDi(r['nota']).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4), child: Text(testoDi(r['nota']))),
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              precedente.isEmpty
                  ? 'Prima versione'
                  : switch (confronto['stato']) {
                      'pronto' => 'Rispetto alla versione ${precedente['numero']}: ${conteggi(r)}',
                      'in_coda' || 'in_corso' => 'Confronto con la versione ${precedente['numero']} in corso…',
                      'errore' => 'Confronto con la versione ${precedente['numero']} non riuscito: ${testoDi(confronto['errore'])}',
                      _ => 'Non ancora confrontata con la versione ${precedente['numero']}',
                    },
              style: confronto['stato'] == 'errore' ? TextStyle(color: tema.colorScheme.error) : null,
            ),
          ),
          Wrap(spacing: 4, children: [
            if (r['stato'] == 'pronto')
              TextButton.icon(onPressed: () => _apri(r), icon: const Icon(Icons.threed_rotation, size: 18), label: const Text('Apri')),
            if (confronto['stato'] == 'pronto')
              TextButton.icon(
                key: ValueKey('cronologia-confronto-$id'),
                onPressed: () => apriConfronto(context, stato: context.read<StatoBim>(), riga: r),
                icon: const Icon(Icons.difference_outlined, size: 18),
                label: const Text('Che cosa è cambiato'),
              )
            else if (r['confrontabile'] == true && !const {'in_coda', 'in_corso'}.contains(confronto['stato']))
              AzioneModifica(
                child: TextButton.icon(
                  key: ValueKey('cronologia-confronta-$id'),
                  onPressed: () => _confronta(r),
                  icon: const Icon(Icons.compare_arrows, size: 18),
                  label: Text('Confronta con la ${precedente['numero']}'),
                ),
              ),
            AzioneModifica(
              child: TextButton.icon(
                key: ValueKey('cronologia-nota-$id'),
                onPressed: () async {
                  if (await modificaNotaVersione(context, r) && mounted) await _carica();
                },
                icon: const Icon(Icons.edit_note, size: 18),
                label: Text(testoDi(r['nota']).isEmpty ? 'Aggiungi una nota' : 'Nota'),
              ),
            ),
            TextButton.icon(
              onPressed: () async {
                await apriApprovazione(context, 'versione', id);
                if (mounted) await _carica();
              },
              icon: const Icon(Icons.fact_check_outlined, size: 18),
              label: const Text('Approvazione'),
            ),
          ]),
        ]),
      ),
    );
  }
}
