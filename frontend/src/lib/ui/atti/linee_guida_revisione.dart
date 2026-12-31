import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'documentali.dart';
import 'linee_guida.dart' show percorsoLinee;

const etichetteEsitoRegola = {
  'conforme': 'Conforme', 'accettabile': 'Accettabile', 'non_conforme': 'Non conforme', 'assente': 'Assente', 'da_controllare': 'Da controllare',
}; // fmt: skip

/// Un documento controllato: un esito per regola, il testo proposto, la copia Word con le revisioni.
class RevisioneAperta extends StatefulWidget {
  const RevisioneAperta({super.key, required this.id, required this.suChiudi});

  final String id;
  final VoidCallback suChiudi;

  @override
  State<RevisioneAperta> createState() => _RevisioneApertaState();
}

class _RevisioneApertaState extends State<RevisioneAperta> with RileggeMentreLavora {
  Mappa? _r;
  Object? _errore;

  String get _base => '$percorsoLinee/revisioni/${widget.id}';

  @override
  void initState() {
    super.initState();
    _leggi();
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

  String _esito(Mappa e) => '$_base/esiti/${(e['regola'] as Map)['id']}';

  Future<void> _elimina() async {
    if (!await conferma(context, 'Eliminare il controllo?', 'Si elimina anche il file caricato.') || !mounted) return;
    try {
      await apiDi(context).delete(_base);
      widget.suChiudi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _punto(Mappa e) async {
    try {
      final x = await apiDi(context).get('${_esito(e)}/estratto') as Map;
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (c) => FinestraAtti(
          titolo: '${(e['regola'] as Map)['tema']}',
          azioni: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
          child: EstrattoDocumento(x, pagina: x['pagina']),
        ),
      );
    } catch (x) {
      if (mounted) mostraErrore(context, x);
    }
  }

  Future<void> _testo(Mappa e) async {
    final testo = TextEditingController(text: '${e['testo_proposto'] ?? ''}');
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => LiberaAllaFine([testo], child: FinestraAtti(
        titolo: 'Testo proposto',
        azioni: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Salva')),
        ],
        child: TextField(controller: testo, maxLines: null, autofocus: true),
      )),
    );
    if (ok == true && mounted) await _fai(() => apiDi(context).put(_esito(e), {'testo_proposto': testo.text}));
  }

  Widget _riga(Mappa e, bool pronta) {
    final tema = Theme.of(context);
    final regola = e['regola'] as Map;
    final esito = e['esito'] as String?;
    final (sfondo, testo) = switch (esito) {
      'conforme' => (tema.colorScheme.primaryContainer, tema.colorScheme.onPrimaryContainer),
      'non_conforme' => (tema.colorScheme.errorContainer, tema.colorScheme.onErrorContainer),
      'assente' || 'da_controllare' => (tema.colorScheme.tertiaryContainer, tema.colorScheme.onTertiaryContainer),
      _ => (tema.colorScheme.surfaceContainerHighest, tema.colorScheme.onSurface),
    };
    final nelWord = const {'revisione': 'Nel Word: revisione nel punto', 'commento': 'Nel Word: commento sul capoverso', 'elenco': 'Nel Word: in fondo al documento'}[e['nel_word']];
    final scartata = e['scartata'] == true;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Chip(
              backgroundColor: sfondo,
              label: Text(e['stato'] == 'errore' ? 'Non riuscita' : etichetteEsitoRegola[esito] ?? 'Da fare', style: TextStyle(color: testo)),
            ),
            Text('${regola['tema']}', style: tema.textTheme.titleSmall),
          ]),
          Text('Si vuole: ${regola['posizione']}'),
          if (e['motivo'] != null && '${e['motivo']}'.isNotEmpty) Text('${e['motivo']}'),
          if (e['frase'] != null)
            TextButton.icon(
              onPressed: () => _punto(e),
              icon: const Icon(Icons.find_in_page_outlined, size: 18),
              label: Text('${e['pagina'] == null ? '' : 'Pag. ${e['pagina']}: '}«${e['frase']}»', maxLines: 3, overflow: TextOverflow.ellipsis),
            ),
          if (e['testo_proposto'] != null) ...[
            const SizedBox(height: 4),
            Text('Testo proposto: «${e['testo_proposto']}»',
                style: TextStyle(fontStyle: FontStyle.italic, decoration: scartata ? TextDecoration.lineThrough : null)),
            if (nelWord != null && !scartata) Text(nelWord, style: tema.textTheme.bodySmall),
            if (pronta)
              Wrap(spacing: 8, children: [
                AzioneModifica(child: TextButton(onPressed: () => _testo(e), child: const Text('Modifica il testo'))),
                AzioneModifica(
                  child: TextButton(
                      onPressed: () => _fai(() => apiDi(context).put(_esito(e), {'scartata': !scartata})), child: Text(scartata ? 'Rimetti la proposta' : 'Scarta la proposta')),
                ),
              ]),
          ],
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final r = _r;
    if (r == null) return Center(child: _errore == null ? const CircularProgressIndicator() : TextButton(onPressed: widget.suChiudi, child: Text('$_errore')));
    final inCoda = r['stato'] == 'in_coda';
    final esiti = elencoDi(r['esiti']);
    final conteggi = r['conteggi'] as Map;
    final daRiprendere = r['stato'] != 'completata' || esiti.any((e) => e['stato'] == 'errore');
    return ListView(padding: const EdgeInsets.all(12), children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        IconButton(tooltip: 'Torna alle linee guida', onPressed: widget.suChiudi, icon: const Icon(Icons.arrow_back)),
        Text('${r['documento']}', style: Theme.of(context).textTheme.titleMedium),
        Text('${r['linea_guida']}, versione ${r['versione']}'),
        if (inCoda)
          AzioneModifica(child: FilledButton.tonalIcon(onPressed: () => _fai(() => apiDi(context).post('$_base/annulla')), icon: const Icon(Icons.stop), label: const Text('Ferma')))
        else ...[
          if (daRiprendere)
            AzioneModifica(child: FilledButton.icon(onPressed: () => _fai(() => apiDi(context).post('$_base/riprendi')), icon: const Icon(Icons.play_arrow), label: const Text('Riprendi'))),
          if (r['word'] == true)
            AzioneModifica(
              child: FilledButton.icon(
                onPressed: () => scaricaFile(context, '$_base/word', '${'${r['documento']}'.replaceAll(RegExp(r'\.docx$', caseSensitive: false), '')}_proposte.docx'),
                icon: const Icon(Icons.rate_review_outlined),
                label: const Text('Word con le revisioni'),
              ),
            ),
          ScaricaTabella.server(titolo: 'Revisione ${r['documento']}', percorso: '$_base/esporta'),
        ],
        AzioneModifica(child: IconButton(tooltip: 'Elimina il controllo', onPressed: _elimina, icon: const Icon(Icons.delete_outline))),
      ]),
      if (inCoda) LinearProgressIndicator(value: esiti.isEmpty ? null : (r['fatte'] as num) / esiti.length),
      if (r['errore'] != null) Padding(padding: const EdgeInsets.all(8), child: Text('${r['errore']}', style: TextStyle(color: Theme.of(context).colorScheme.error))),
      Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Text([for (final MapEntry(:key, :value) in etichetteEsitoRegola.entries) if ((conteggi[key] as int) > 0) '$value: ${conteggi[key]}'].join(' · ')),
      ),
      for (final e in esiti) _riga(e, !inCoda),
      const Padding(padding: EdgeInsets.all(8), child: Text('Gli esiti sono proposte del modello: rileggi sempre il punto del documento.')),
    ]);
  }
}
