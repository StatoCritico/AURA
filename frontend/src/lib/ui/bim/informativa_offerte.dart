import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'informativa_stato.dart';

/// BIM → Gestione informativa → Offerte: le risposte dei concorrenti alle sezioni del capitolato, una accanto all'altra, con le note dei
/// commissari. AURA non dà punteggi.
class OfferteInformativa extends StatefulWidget {
  const OfferteInformativa({super.key, required this.stato});

  final StatoInformativa stato;

  @override
  State<OfferteInformativa> createState() => _OfferteInformativaState();
}

class _OfferteInformativaState extends State<OfferteInformativa> with AutomaticKeepAliveClientMixin {
  Riga? _d;
  Object? _errore;

  @override
  bool get wantKeepAlive => true;

  StatoInformativa get _stato => widget.stato;
  String get _indirizzo => '$percorsoInformativa/${_stato.id}/offerte';

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      final d = oggettoDi(await _stato.api.get(_indirizzo));
      if (mounted) {
        setState(() {
          _d = d;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _nuovi(Object? d) {
    if (mounted) setState(() => _d = oggettoDi(d));
    _stato.offerteCambiate();
  }

  List<Riga> get _chieste => [for (final r in elencoDi(_d?['confronto'])) if (r['chiesta'] == true) r];

  Future<void> _offerta([Riga? o]) async {
    final nome = TextEditingController(text: testoDi(o?['concorrente']));
    final risposte = {for (final r in _chieste) '${r['sezione']}': TextEditingController(text: testoDi(oggettoDi(o?['risposte'])[r['sezione']]))};
    final ok = await apriModulo(
      context,
      titolo: o == null ? 'Nuova offerta' : 'Offerta di ${o['concorrente']}',
      larghezza: 760,
      contenuto: (context, _) => LiberaAllaFine([nome, ...risposte.values],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(key: const ValueKey('offerta-concorrente'), controller: nome, decoration: const InputDecoration(labelText: 'Concorrente', isDense: true)),
            const SizedBox(height: 8),
            const Text('Riporta che cosa risponde a ogni sezione. Vuoto vuol dire «non risponde».'),
            for (final r in _chieste)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: TextField(
                  key: ValueKey('risposta-${r['sezione']}'),
                  controller: risposte[r['sezione']],
                  minLines: 1,
                  maxLines: 10,
                  decoration: InputDecoration(labelText: testoDi(r['titolo']), alignLabelWithHint: true),
                ),
              ),
          ])),
      salva: () async {
        if (nome.text.trim().isEmpty) throw 'Scrivi il nome del concorrente.';
        final testi = {for (final r in risposte.entries) r.key: r.value.text.trim()};
        _nuovi(o == null
            ? await _stato.api.post(_indirizzo, {'concorrente': nome.text.trim(), 'risposte': [for (final t in testi.entries) {'sezione': t.key, 'testo': t.value}]})
            : await _stato.api.patch('$percorsoInformativa/offerte/${o['id']}', {
                'revisione': o['revisione'],
                'concorrente': nome.text.trim(),
                // le risposte a sezioni che il capitolato non ha più restano
                'risposte': {...oggettoDi(o['risposte']), ...testi},
              }));
      },
    );
    if (ok && o == null) await _stato.carica();
  }

  Future<void> _affidatario(Riga o) => tenta(context,
      () async => _nuovi(await _stato.api.patch('$percorsoInformativa/offerte/${o['id']}', {'revisione': o['revisione'], 'affidatario': o['affidatario'] != true})));

  Future<void> _elimina(Riga o) async {
    if (!await conferma(context, 'Eliminare l\'offerta di ${o['concorrente']}?', 'Spariscono anche le note dei commissari su questa offerta.') || !mounted) return;
    await tenta(context, () async {
      await _stato.api.delete('$percorsoInformativa/offerte/${o['id']}');
      await _leggi();
      _stato.offerteCambiate();
      await _stato.carica();
    });
  }

  Future<void> _documento(Riga o) async {
    final r = await caricaDocumento(context, '$percorsoInformativa/offerte/${o['id']}/documento');
    if (r != null) _nuovi(r);
  }

  Future<void> _nota(Riga offerta, Riga sezione, [Riga? n]) async {
    final chi = TextEditingController(text: testoDi(n?['commissario'] ?? utenteDi(context)?.nomeCompleto));
    final testo = TextEditingController(text: testoDi(n?['testo']));
    await apriModulo(
      context,
      titolo: 'Nota su ${offerta['concorrente']}',
      contenuto: (context, _) => LiberaAllaFine([chi, testo],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(testoDi(sezione['titolo'])),
            const SizedBox(height: 12),
            TextField(key: const ValueKey('nota-commissario'), controller: chi, decoration: const InputDecoration(labelText: 'Commissario', isDense: true)),
            const SizedBox(height: 12),
            TextField(
                key: const ValueKey('nota-testo'), controller: testo, minLines: 3, maxLines: 12, decoration: const InputDecoration(labelText: 'Nota', alignLabelWithHint: true)),
          ])),
      azioni: n == null
          ? null
          : (c) => [
                TextButton(
                  onPressed: () async {
                    Navigator.pop(c, false);
                    await tenta(context, () async {
                      await _stato.api.delete('$percorsoInformativa/note/${n['id']}');
                      await _leggi();
                    });
                  },
                  child: const Text('Elimina la nota'),
                ),
              ],
      salva: () async {
        if (chi.text.trim().isEmpty || testo.text.trim().isEmpty) throw 'Scrivi il commissario e la nota.';
        final dati = {'commissario': chi.text.trim(), 'testo': testo.text.trim()};
        _nuovi(n == null
            ? await _stato.api.post('$percorsoInformativa/offerte/${offerta['id']}/note', {...dati, 'sezione': sezione['sezione']})
            : await _stato.api.patch('$percorsoInformativa/note/${n['id']}', dati));
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final tema = Theme.of(context);
    final d = _d;
    if (d == null) {
      return Center(
        child: _errore == null
            ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')
            : Column(mainAxisSize: MainAxisSize.min, children: [Text('$_errore', textAlign: TextAlign.center), TextButton(onPressed: _leggi, child: const Text('Riprova'))]),
      );
    }
    final offerte = elencoDi(d['offerte']), note = elencoDi(d['note']);
    final capitolato = d['capitolato'] is Map ? oggettoDi(d['capitolato']) : null;
    return ListView(padding: const EdgeInsets.fromLTRB(12, 10, 12, 24), children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SoloSeModificabile(_stato,
            child: FilledButton.icon(
                key: const ValueKey('offerta-nuova'),
                onPressed: capitolato == null ? null : _offerta,
                icon: const Icon(Icons.add),
                label: const Text('Aggiungi un\'offerta'))),
        ScaricaTabella.server(titolo: 'Confronto delle offerte', percorso: '$_indirizzo/esporta', attivo: offerte.isNotEmpty),
        IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _leggi),
      ]),
      const SizedBox(height: 6),
      Text(capitolato == null
          ? 'Prima serve il capitolato: i concorrenti rispondono alle sue sezioni.'
          : 'Sezioni del capitolato v${capitolato['numero']} (${capitolato['stato']}). AURA affianca le risposte e non dà punteggi: valuta la commissione. '
              'Le offerte sono riservate fino alla loro apertura.'),
      const SizedBox(height: 8),
      if (offerte.isEmpty && capitolato != null) const Text('Ancora nessuna offerta.'),
      for (final o in offerte)
        Card(
          child: ListTile(
            key: ValueKey('offerta-${o['id']}'),
            title: Text(testoDi(o['concorrente'])),
            subtitle: Wrap(spacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              if (o['affidatario'] == true) const EtichettaStato('Affidatario', icona: Icons.star_outline),
              if (o['documento'] != null) DocumentoInformativa(oggettoDi(o['documento'])),
            ]),
            trailing: SoloSeModificabile(_stato,
                child: PopupMenuButton<VoidCallback>(
                  tooltip: 'Azioni su ${o['concorrente']}',
                  onSelected: (f) => f(),
                  itemBuilder: (_) => [
                    voceMenu<VoidCallback>(() => _offerta(o), 'Modifica le risposte'),
                    voceMenu<VoidCallback>(() => _documento(o), o['documento'] == null ? 'Carica il file' : 'Cambia il file'),
                    voceMenu<VoidCallback>(() => _affidatario(o), o['affidatario'] == true ? 'Non è l\'affidatario' : 'È l\'affidatario'),
                    voceMenu<VoidCallback>(() => _elimina(o), 'Elimina'),
                  ],
                )),
          ),
        ),
      if (offerte.isNotEmpty) ...[
        const Divider(height: 28),
        Text('Confronto', style: tema.textTheme.titleMedium),
        for (final r in elencoDi(d['confronto'])) _riga(tema, r, offerte, note),
      ],
    ]);
  }

  /// Una sezione: che cosa chiede il capitolato e le risposte, affiancate se c'è posto.
  Widget _riga(ThemeData tema, Riga r, List<Riga> offerte, List<Riga> note) => Card(
        key: ValueKey('confronto-${r['sezione']}'),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(testoDi(r['titolo']), style: tema.textTheme.titleSmall),
            if (r['chiesta'] != true) Text('Il capitolato di adesso non ha più questa sezione', style: tema.textTheme.bodySmall),
            if (testoDi(r['richiesta']).isNotEmpty)
              ExpansionTile(
                tilePadding: EdgeInsets.zero,
                dense: true,
                title: const Text('Che cosa chiede il capitolato'),
                expandedCrossAxisAlignment: CrossAxisAlignment.start,
                children: [Text(testoDi(r['richiesta']))],
              ),
            LayoutBuilder(builder: (context, spazio) {
              final colonne = (spazio.maxWidth / 280).floor().clamp(1, offerte.length);
              final larghezza = (spazio.maxWidth - 12 * (colonne - 1)) / colonne;
              return Wrap(spacing: 12, runSpacing: 12, children: [
                for (final o in offerte) SizedBox(width: larghezza, child: _risposta(tema, r, o, [for (final n in note) if (n['offerta_id'] == o['id'] && n['sezione'] == r['sezione']) n])),
              ]);
            }),
          ]),
        ),
      );

  Widget _risposta(ThemeData tema, Riga r, Riga o, List<Riga> note) {
    final testo = oggettoDi(r['risposte'])[o['id']];
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(testoDi(o['concorrente']), style: const TextStyle(fontWeight: FontWeight.w600)),
      testo == null
          ? Text('Non risponde', style: TextStyle(color: tema.colorScheme.error, fontStyle: FontStyle.italic))
          : SelectableText(testoDi(testo)),
      for (final n in note)
        Container(
          margin: const EdgeInsets.only(top: 6),
          padding: const EdgeInsets.all(8),
          width: double.infinity,
          color: tema.colorScheme.surfaceContainerHigh,
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: Text('${testoDi(n['commissario'])}: ${testoDi(n['testo'])}')),
            if (n['mia'] == true)
              SoloSeModificabile(_stato,
                  child: IconButton(visualDensity: VisualDensity.compact, tooltip: 'Modifica la nota', icon: const Icon(Icons.edit_outlined, size: 18), onPressed: () => _nota(o, r, n))),
          ]),
        ),
      SoloSeModificabile(_stato,
          child: TextButton.icon(
              key: ValueKey('nota-${o['id']}-${r['sezione']}'), onPressed: () => _nota(o, r), icon: const Icon(Icons.add_comment_outlined, size: 18), label: const Text('Aggiungi una nota'))),
    ]);
  }
}
