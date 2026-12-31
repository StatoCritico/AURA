import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'documentali.dart';

const percorsoControlloFirma = '/api/v1/controllo-firma';

/// Apre il controllo prima della firma di un atto di «I miei atti» (31/12/2026). [suCambiato]: l'atto è stato corretto.
Future<void> mostraControlloFirma(BuildContext context, String bozzaId, {VoidCallback? suCambiato}) {
  final consultazione = soloConsultazione(context);
  return Navigator.of(context).push(MaterialPageRoute<void>(
    builder: (_) => PermessoScheda(
      soloConsultazione: consultazione,
      voce: 'atti.miei_atti',
      child: Scaffold(
        appBar: AppBar(title: const Text('Controllo prima della firma')),
        body: ControlloFirmaVista(bozzaId: bozzaId, suCambiato: suCambiato),
      ),
    ),
  ));
}

class ControlloFirmaVista extends StatefulWidget {
  const ControlloFirmaVista({super.key, required this.bozzaId, this.suCambiato});

  final String bozzaId;
  final VoidCallback? suCambiato;

  @override
  State<ControlloFirmaVista> createState() => _ControlloFirmaVistaState();
}

class _ControlloFirmaVistaState extends State<ControlloFirmaVista> with RileggeMentreLavora {
  Mappa? _r;
  bool _letto = false;
  Object? _errore;
  final _allegati = TextEditingController();

  String get _base => '$percorsoControlloFirma/${_r!['id']}';

  @override
  void initState() {
    super.initState();
    _ultimo();
  }

  @override
  void dispose() {
    _allegati.dispose();
    super.dispose();
  }

  /// L'ultimo controllo dell'atto, se c'è.
  Future<void> _ultimo() async {
    try {
      final api = apiDi(context);
      final elenco = elencoDi((await api.get(percorsoControlloFirma, query: {'bozza_id': widget.bozzaId}) as Map)['controlli']);
      final r = elenco.isEmpty ? null : await api.get('$percorsoControlloFirma/${elenco.first['id']}');
      if (mounted) setState(() => _letto = true);
      if (r != null) _mostra(r);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _leggi() async {
    try {
      _mostra(await apiDi(context).get(_base));
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _mostra(Object? r) {
    if (!mounted) return;
    setState(() => _r = (r as Map).cast<String, dynamic>());
    rileggiSe(_r!['stato'] == 'in_coda', _leggi);
  }

  Future<void> _fai(Future<Object?> Function() azione) async {
    try {
      _mostra(await azione());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _avvia() => _fai(() => apiDi(context).post(percorsoControlloFirma, {
        'bozza_id': widget.bozzaId,
        'allegati': [for (final a in _allegati.text.split('\n')) if (a.trim().isNotEmpty) a.trim()],
      }));

  Future<void> _decidi(Mappa x, String decisione) async {
    final corpo = <String, dynamic>{'decisione': decisione};
    if (decisione != 'aperto') {
      final testo = TextEditingController(text: decisione == 'accettato' ? '${x['a'] ?? ''}' : '');
      final motivo = TextEditingController();
      final correggibile = decisione == 'accettato' && x['da'] != null;
      final ok = await showDialog<bool>(
        context: context,
        builder: (c) => LiberaAllaFine([testo, motivo], child: FinestraAtti(
          titolo: decisione == 'accettato' ? 'Accetta il rilievo' : 'Ignora il rilievo',
          larghezza: 460,
          azioni: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('OK')),
          ],
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('${x['titolo']}'),
            if (correggibile) TextField(controller: testo, decoration: InputDecoration(labelText: 'Al posto di «${x['da']}»')),
            TextField(controller: motivo, decoration: InputDecoration(labelText: decisione == 'accettato' ? 'Nota (facoltativa)' : 'Perché si può ignorare')),
          ]),
        )),
      );
      if (ok != true) return;
      corpo['motivo'] = motivo.text;
      if (correggibile) corpo['a'] = testo.text;
    }
    if (mounted) await _fai(() => apiDi(context).put('$_base/rilievi/${x['id']}', corpo));
  }

  Future<void> _punto(Mappa x) async {
    try {
      final e = await apiDi(context).get('$_base/rilievi/${x['id']}/estratto') as Map;
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (c) => FinestraAtti(
          titolo: '${x['titolo']}',
          azioni: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
          child: EstrattoDocumento(e, pagina: e['pagina']),
        ),
      );
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _applica() async {
    try {
      final api = apiDi(context);
      final prova = await api.post('$_base/applica', {}) as Map;
      if (!mounted) return;
      final cambi = elencoDi(prova['cambi']), aMano = elencoDi(prova['a_mano']);
      final ok = await showDialog<bool>(
        context: context,
        builder: (c) => FinestraAtti(
          titolo: 'Correzioni nell\'atto',
          azioni: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(onPressed: cambi.isEmpty ? null : () => Navigator.pop(c, true), child: const Text('Applica')),
          ],
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final x in cambi) Text('${x['dove']}: «${x['prima']}» diventa «${x['dopo']}»'),
            if (aMano.isNotEmpty) ...[
              const SizedBox(height: 8),
              const Text('Da correggere a mano, perché il punto non si può cambiare da qui:'),
              for (final x in aMano) Text('«${x['prima']}» → «${x['dopo']}»'),
            ],
            const SizedBox(height: 8),
            const Text('La versione di adesso resta in «Versioni». Dopo va ripetuto il controllo.'),
          ]),
        ),
      );
      if (ok != true) return;
      await api.post('$_base/applica', {'conferma': true});
      widget.suCambiato?.call();
      await _leggi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _rilievo(Mappa x, Map gravita) {
    final tema = Theme.of(context);
    final deciso = x['decisione'] != 'aperto';
    final colore = switch (x['gravita']) { 'bloccante' => tema.colorScheme.error, 'da_correggere' => tema.colorScheme.tertiary, _ => tema.colorScheme.outline };
    return Card(
      shape: RoundedRectangleBorder(side: BorderSide(color: colore), borderRadius: BorderRadius.circular(8)),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${gravita[x['gravita']]}', style: tema.textTheme.labelMedium?.copyWith(color: colore)),
          Text('${x['titolo']}', style: tema.textTheme.titleSmall),
          Text('${x['dettaglio']}'),
          if (x['a'] != null) Text('Correzione proposta: «${x['da']}» → «${x['a']}»'),
          if (deciso)
            Text(
              x['applicato'] == true ? 'Corretto nell\'atto' : '${x['decisione'] == 'accettato' ? 'Accettato' : 'Ignorato'}${x['motivo'] == null ? '' : ': ${x['motivo']}'}',
              style: const TextStyle(fontWeight: FontWeight.bold),
            ),
          Wrap(spacing: 4, children: [
            if (x['inizio'] != null) TextButton.icon(onPressed: () => _punto(x), icon: const Icon(Icons.find_in_page_outlined, size: 18), label: const Text('Vedi il punto')),
            if (x['applicato'] != true)
              if (deciso)
                AzioneModifica(child: TextButton(onPressed: () => _decidi(x, 'aperto'), child: const Text('Riapri')))
              else ...[
                AzioneModifica(child: TextButton(onPressed: () => _decidi(x, 'accettato'), child: const Text('Accetta'))),
                AzioneModifica(child: TextButton(onPressed: () => _decidi(x, 'ignorato'), child: const Text('Ignora'))),
              ],
          ]),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final r = _r;
    if (_errore != null && r == null) return Center(child: Text('$_errore'));
    if (!_letto) return const Center(child: CircularProgressIndicator());
    final tema = Theme.of(context);
    final inCoda = r?['stato'] == 'in_coda';
    final completato = r?['stato'] == 'completato';
    final (colore, icona) = switch (r?['esito']) {
      'superati' => (tema.colorScheme.primary, Icons.check_circle_outline),
      'non_firmare' => (tema.colorScheme.error, Icons.block),
      _ => (tema.colorScheme.tertiary, Icons.error_outline),
    };
    return ListView(padding: const EdgeInsets.all(12), children: [
      if (completato) ...[
        Row(children: [
          Icon(icona, color: colore, size: 32),
          const SizedBox(width: 8),
          Expanded(child: Text('${r!['esito_testo']}', style: tema.textTheme.titleLarge?.copyWith(color: colore))),
        ]),
        Text('${r['nota']}'),
        if (r['atto_cambiato'] == true)
          const Padding(padding: EdgeInsets.only(top: 4), child: Text('L\'atto è stato corretto: ripeti il controllo.', style: TextStyle(fontWeight: FontWeight.bold))),
        if ((r['non_fatti'] as List).isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text('Controlli non fatti: ${(r['non_fatti'] as List).join(', ')}', style: TextStyle(color: tema.colorScheme.error)),
          ),
      ],
      if (r?['stato'] == 'errore') Text('${r!['errore']}', style: TextStyle(color: tema.colorScheme.error)),
      if (inCoda) ...[
        LinearProgressIndicator(value: (r!['passo'] as num) / (r['passi'] as num)),
        const Padding(padding: EdgeInsets.all(8), child: Text('Controllo in corso. Puoi chiudere la pagina e tornare più tardi.')),
      ] else ...[
        const SizedBox(height: 8),
        if (r == null) const Text('AURA confronta l\'atto con il contratto, rifà i conti, cerca parti vuote e allegati mancanti, verifica norme e checklist.'),
        AzioneModifica(
          child: TextField(
            controller: _allegati,
            maxLines: null,
            decoration: const InputDecoration(labelText: 'Allegati che accompagnano l\'atto', helperText: 'Uno per riga; quelli nella cartella del contratto AURA li vede già'),
          ),
        ),
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 8, children: [
          AzioneModifica(
            child: FilledButton.icon(onPressed: _avvia, icon: const Icon(Icons.fact_check_outlined), label: Text(r == null ? 'Controlla' : 'Ripeti il controllo')),
          ),
          if (completato && (r!['da_applicare'] as int) > 0 && r['atto_cambiato'] != true)
            AzioneModifica(
              child: FilledButton.tonalIcon(onPressed: _applica, icon: const Icon(Icons.auto_fix_high), label: Text('Correggi l\'atto (${r['da_applicare']})')),
            ),
          if (completato) ScaricaTabella.server(titolo: 'Controllo prima della firma', percorso: '$_base/esporta'),
        ]),
      ],
      const SizedBox(height: 8),
      if (completato) ...[
        for (final x in elencoDi(r!['rilievi'])) _rilievo(x, r['gravita'] as Map),
        const SizedBox(height: 8),
        Text('Controlli eseguiti', style: tema.textTheme.titleSmall),
        for (final c in elencoDi(r['controlli']))
          ListTile(
            dense: true,
            leading: Icon(switch (c['stato']) {
              'superato' => Icons.check,
              'con_rilievi' => Icons.warning_amber,
              'non_applicabile' => Icons.remove,
              _ => Icons.help_outline,
            }),
            title: Text('${c['titolo']}: ${const {'superato': 'a posto', 'con_rilievi': 'con rilievi', 'non_applicabile': 'non serve', 'non_fatto': 'non fatto'}[c['stato']]}'),
            subtitle: '${c['nota']}'.isEmpty ? null : Text('${c['nota']}'),
          ),
      ],
    ]);
  }
}
