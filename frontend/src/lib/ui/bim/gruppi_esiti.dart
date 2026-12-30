import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'verifiche_riquadro.dart' show leggiEsito, statiEsito;

/// Con che criterio si raggruppano le interferenze (common/bim/raggruppa.py).
const criteriGruppi = <String, String>{'elemento': 'Per elemento in comune', 'vicinanza': 'Per vicinanza', 'piano': 'Per piano'};

/// Le interferenze raggruppate: si aprono, si evidenziano, si segnalano (una segnalazione per gruppo) e si segnano insieme.
class GruppiEsiti extends StatefulWidget {
  const GruppiEsiti({
    super.key,
    required this.verifica,
    required this.criterio,
    required this.stato,
    required this.esiti,
    required this.versioni,
    required this.riga,
    required this.suMostra,
    required this.suSegna,
    required this.suRicontrolla,
    required this.cambiati,
  });

  final String verifica;
  final String criterio;

  /// Solo gli esiti con questo stato (null: tutti).
  final String? stato;
  final List<Riga> esiti;
  final List<Object?> versioni;
  final Widget Function(Riga esito) riga;

  /// Evidenzia: tutti gli elementi e, a parte, i due insiemi da colorare diversi.
  final void Function(List<Map<String, Object?>> elementi, List<List<Map<String, Object?>>> insiemi) suMostra;
  final Future<void> Function(List<Riga> esiti, String stato) suSegna;
  final Future<void> Function(List<Riga> esiti) suRicontrolla;

  /// Create segnalazioni: rileggere gli esiti.
  final Future<void> Function() cambiati;

  @override
  State<GruppiEsiti> createState() => _GruppiEsitiState();
}

class _GruppiEsitiState extends State<GruppiEsiti> {
  final _distanza = TextEditingController(text: '1');
  List<Riga>? _gruppi;
  Object? _errore;
  final Set<String> _scelti = {};
  final Set<String> _aperti = {};
  String? _inVista;
  bool _inCorso = false;
  int _richiesta = 0;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  @override
  void didUpdateWidget(GruppiEsiti vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.criterio != widget.criterio || vecchio.stato != widget.stato || !identical(vecchio.esiti, widget.esiti)) {
      if (vecchio.criterio != widget.criterio) _gruppi = null;
      _scelti.clear();
      _leggi();
    }
  }

  @override
  void dispose() {
    _distanza.dispose();
    super.dispose();
  }

  Future<void> _leggi() async {
    final n = ++_richiesta;
    try {
      final r = elencoDi(
          await apiDi(context).get('$percorsoBim/verifiche/${widget.verifica}/gruppi', query: {
            'criterio': widget.criterio,
            if (widget.criterio == 'vicinanza') 'distanza_m': _distanza.text.trim().replaceAll(',', '.'),
            'stato': ?widget.stato,
          }),
          'gruppi');
      if (!mounted || n != _richiesta) return;
      setState(() {
        _gruppi = r;
        _errore = null;
      });
    } catch (e) {
      if (mounted && n == _richiesta) setState(() => _errore = e);
    }
  }

  late Map<String, Riga> _perChiave;

  List<Riga> _esitiDi(Riga g) => [for (final c in vociDi(g['chiavi'])) ?_perChiave['$c']];

  void _mostra(Riga g) {
    setState(() => _inVista = '${g['id']}');
    final comune = testoDi(oggettoDi(g['elemento'])['guid']);
    final uno = <Map<String, Object?>>[], altri = <Map<String, Object?>>[];
    final visti = <String>{};
    for (final e in _esitiDi(g)) {
      for (final (i, x) in leggiEsito(e, widget.versioni).elementi.indexed) {
        if (!visti.add('${x['versione']}/${x['guid']}')) continue;
        (comune.isEmpty ? i == 0 : x['guid'] == comune) ? uno.add(x) : altri.add(x);
      }
    }
    widget.suMostra([...uno, ...altri], [uno, altri]);
  }

  Future<void> _segnala(List<Riga> gruppi) async {
    setState(() => _inCorso = true);
    try {
      final r = oggettoDi(await apiDi(context).post('$percorsoBim/verifiche/${widget.verifica}/segnalazioni', {
        'gruppi': [for (final g in gruppi) {'titolo': g['titolo'], 'chiavi': g['chiavi']}],
      }));
      if (!mounted) return;
      final create = vociDi(r['create']).length;
      mostraMessaggio(
          context,
          switch (create) {
            0 => 'Queste interferenze hanno già la loro segnalazione',
            1 => 'Una segnalazione per tutto il gruppo: è in Cantiere e BCF',
            _ => '$create segnalazioni, una per gruppo: sono in Cantiere e BCF',
          });
      await widget.cambiati();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  static String _dettaglio(Riga g) {
    final n = g['conteggio'], peggiore = g['peggiore_mm'];
    final stati = oggettoDi(g['stati']);
    return [
      n == 1 ? '1 interferenza' : '$n interferenze',
      if (peggiore is num && peggiore < 0) 'fino a ${(-peggiore).toStringAsFixed(1).replaceAll('.', ',').replaceFirst(RegExp(r',0$'), '')} mm',
      for (final s in stati.entries)
        if (s.key != 'nuovo') '${s.value} ${(statiEsito[s.key] ?? s.key).toLowerCase()}',
      if (vociDi(g['segnalazioni']).isNotEmpty) 'segnalazione creata',
    ].join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    _perChiave = {for (final e in widget.esiti) '${e['chiave']}': e};
    final gruppi = _gruppi;
    final scelti = [for (final g in gruppi ?? const <Riga>[]) if (_scelti.contains('${g['id']}')) g];
    final esitiScelti = [for (final g in scelti) ..._esitiDi(g)];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          if (widget.criterio == 'vicinanza')
            SizedBox(
              width: 150,
              child: TextField(
                key: const ValueKey('gruppi-distanza'),
                controller: _distanza,
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                onSubmitted: (_) => _leggi(),
                decoration: InputDecoration(
                  labelText: 'Distanza (m)',
                  isDense: true,
                  suffixIcon: IconButton(tooltip: 'Raggruppa', icon: const Icon(Icons.check, size: 18), onPressed: _leggi),
                ),
              ),
            ),
          if (gruppi != null) Text(gruppi.length == 1 ? '1 gruppo' : '${gruppi.length} gruppi', style: tema.textTheme.bodySmall),
          ScaricaTabella.mappe(titolo: 'Gruppi di interferenze', compatto: true, elenco: gruppi ?? const [], colonne: {
            'Gruppo': 'titolo',
            'Interferenze': 'conteggio',
            'Misura peggiore (mm)': 'peggiore_mm',
            for (final s in statiEsito.entries) s.value: (g) => oggettoDi(g['stati'])[s.key] ?? 0,
            'Segnalazioni': (g) => vociDi(g['segnalazioni']).length,
          }),
        ]),
      ),
      Expanded(
        child: _errore != null
            ? Center(child: Padding(padding: const EdgeInsets.all(16), child: Text('$_errore', textAlign: TextAlign.center)))
            : gruppi == null
                ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'))
                : gruppi.isEmpty
                    ? const Center(child: Text('Nessuna interferenza con questi filtri.'))
                    : ListView.builder(itemCount: gruppi.length, itemBuilder: (context, i) => _gruppo(tema, gruppi[i])),
      ),
      if (scelti.isNotEmpty)
        Material(
          color: tema.colorScheme.primaryContainer,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text(scelti.length == 1 ? '1 gruppo scelto' : '${scelti.length} gruppi scelti'),
              for (final (s, t) in const [('accettato', 'Accetta'), ('ignorato', 'Ignora'), ('risolto', 'Risolto')])
                AzioneModifica(child: TextButton(onPressed: _inCorso ? null : () => widget.suSegna(esitiScelti, s), child: Text(t))),
              AzioneModifica(
                child: TextButton.icon(
                  key: const ValueKey('gruppi-segnala'),
                  onPressed: _inCorso ? null : () => _segnala(scelti),
                  icon: const Icon(Icons.add_comment_outlined, size: 18),
                  label: const Text('Una segnalazione per gruppo'),
                ),
              ),
            ]),
          ),
        ),
    ]);
  }

  Widget _gruppo(ThemeData tema, Riga g) {
    final id = '${g['id']}';
    final aperto = _aperti.contains(id);
    final esiti = aperto ? _esitiDi(g) : const <Riga>[];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      ListTile(
        key: ValueKey('gruppo-$id'),
        dense: true,
        selected: _inVista == id,
        selectedTileColor: tema.colorScheme.primaryContainer.withValues(alpha: 0.5),
        leading: Checkbox(
          semanticLabel: 'Scegli ${g['titolo']}',
          value: _scelti.contains(id),
          onChanged: (v) => setState(() => v == true ? _scelti.add(id) : _scelti.remove(id)),
        ),
        title: Text(testoDi(g['titolo'])),
        subtitle: Text(_dettaglio(g)),
        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
          IconButton(
            key: ValueKey('gruppo-apri-$id'),
            tooltip: aperto ? 'Chiudi il gruppo' : 'Mostra le interferenze del gruppo',
            icon: Icon(aperto ? Icons.expand_less : Icons.expand_more),
            onPressed: () => setState(() => aperto ? _aperti.remove(id) : _aperti.add(id)),
          ),
          AzioneModifica(
            child: PopupMenuButton<String>(
              key: ValueKey('gruppo-azioni-$id'),
              tooltip: 'Azioni sul gruppo',
              onSelected: (v) => switch (v) {
                'bcf' => _segnala([g]),
                'ricontrolla' => widget.suRicontrolla(_esitiDi(g)),
                _ => widget.suSegna(_esitiDi(g), v),
              },
              itemBuilder: (_) => [
                for (final (valore, testo) in const [
                  ('bcf', 'Crea una segnalazione per il gruppo'),
                  ('ricontrolla', 'Ricontrolla sulle ultime versioni'),
                  ('accettato', 'Accetta tutte'),
                  ('ignorato', 'Ignora tutte'),
                  ('risolto', 'Tutte risolte'),
                  ('nuovo', 'Riporta tutte a nuovo'),
                ])
                  voceMenu(valore, testo),
              ],
            ),
          ),
        ]),
        onTap: () => _mostra(g),
      ),
      if (aperto)
        Padding(
          padding: const EdgeInsets.only(left: 16),
          child: Column(children: [
            for (final e in esiti.take(100)) widget.riga(e),
            if (esiti.length > 100)
              Padding(padding: const EdgeInsets.all(8), child: Text('Le prime 100 di ${esiti.length}: senza gruppi si vedono tutte.')),
          ]),
        ),
    ]);
  }
}
