import 'package:flutter/material.dart';

import '../../util/scelta_file.dart';
import '../comune/tabella_lettura.dart' show TabellaLettura;
import '../comuni.dart';
import '../contabilita/fatture_comuni.dart' show CampoData;
import '../scarica_tabella.dart';
import 'approvazioni.dart';
import 'comuni_bim.dart';
import 'informativa_stato.dart';

/// BIM → Gestione informativa → Piano e consegne: versioni del piano dell'affidatario, differenze rispetto a capitolato e offerta,
/// approvazione, e le scadenze di consegna confrontate con le versioni caricate in BIM → Modelli.
class PianoInformativa extends StatefulWidget {
  const PianoInformativa({super.key, required this.stato});

  final StatoInformativa stato;

  @override
  State<PianoInformativa> createState() => _PianoInformativaState();
}

class _PianoInformativaState extends State<PianoInformativa> with AutomaticKeepAliveClientMixin {
  Riga? _d;
  List<Riga>? _consegne;
  Object? _errore;
  String? _scelto;

  @override
  bool get wantKeepAlive => true;

  StatoInformativa get _stato => widget.stato;
  String get _indirizzo => '$percorsoInformativa/${_stato.id}';

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      final d = oggettoDi(await _stato.api.get('$_indirizzo/piani'));
      final c = elencoDi(await _stato.api.get('$_indirizzo/consegne'));
      if (mounted) {
        setState(() {
          _d = d;
          _consegne = c;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _nuovi(Object? d) {
    if (mounted) setState(() => _d = oggettoDi(d));
  }

  Future<void> _carica() async {
    final f = await scegliFile(formatiDocumento);
    if (f == null || !mounted) return;
    final nota = TextEditingController();
    String? data = isoData(DateTime.now());
    final ok = await apriModulo(
      context,
      titolo: 'Nuova versione del piano',
      etichettaSalva: 'Carica',
      contenuto: (context, aggiorna) => LiberaAllaFine([nota],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('File: ${f.name} (${dimensioneFile(f.bytes.length)})'),
            const SizedBox(height: 12),
            CampoData(etichetta: 'Presentato il', valore: data, larghezza: double.infinity, suCambio: (v) => aggiorna(() => data = v)),
            const SizedBox(height: 12),
            TextField(controller: nota, minLines: 2, maxLines: 6, decoration: const InputDecoration(labelText: 'Nota (facoltativa)', alignLabelWithHint: true)),
          ])),
      salva: () async {
        _nuovi(await _stato.api.postMultipart('$_indirizzo/piani',
            campi: {'data': data ?? '', 'nota': nota.text.trim()}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name));
        _scelto = null;
      },
    );
    if (ok) await _stato.carica();
  }

  Future<void> _elimina(Riga p) async {
    if (!await conferma(context, 'Eliminare la versione ${p['numero']} del piano?', 'Spariscono anche le differenze segnate. Il file resta nell\'archivio.') || !mounted) return;
    await tenta(context, () async {
      await _stato.api.delete('$percorsoInformativa/piani/${p['id']}');
      _scelto = null;
      await _leggi();
      await _stato.carica();
    });
  }

  Future<void> _differenza(Riga p, Riga s, bool conOfferta) async {
    final x = oggettoDi(oggettoDi(p['differenze'])[s['codice']]);
    final nota = TextEditingController(text: testoDi(x['nota']));
    String? capitolato = x['capitolato'] as String? ?? 'da_vedere', offerta = x['offerta'] as String? ?? 'da_vedere';
    final voci = _stato.vocabolario('differenze');
    Widget testo(String titolo, String valore) => ExpansionTile(
        tilePadding: EdgeInsets.zero, initiallyExpanded: true, title: Text(titolo), expandedCrossAxisAlignment: CrossAxisAlignment.start, children: [SelectableText(valore)]);
    await apriModulo(
      context,
      titolo: testoDi(s['titolo']),
      larghezza: 720,
      contenuto: (context, aggiorna) => LiberaAllaFine([nota],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            testo('Il capitolato chiede', testoDi(s['capitolato']).isEmpty ? 'Sezione vuota' : testoDi(s['capitolato'])),
            if (conOfferta) testo('L\'affidatario ha offerto', testoDi(s['offerta']).isEmpty ? 'Nessuna risposta' : testoDi(s['offerta'])),
            const SizedBox(height: 12),
            SceltaBim(etichetta: 'Il piano rispetto al capitolato', valore: capitolato, voci: voci, onCambia: (v) => aggiorna(() => capitolato = v)),
            if (conOfferta) ...[
              const SizedBox(height: 12),
              SceltaBim(etichetta: 'Il piano rispetto all\'offerta', valore: offerta, voci: voci, onCambia: (v) => aggiorna(() => offerta = v)),
            ],
            const SizedBox(height: 12),
            TextField(
                key: const ValueKey('differenza-nota'), controller: nota, minLines: 2, maxLines: 8,
                decoration: const InputDecoration(labelText: 'Che cosa cambia', helperText: 'Obbligatoria se c\'è una differenza', alignLabelWithHint: true)),
          ])),
      salva: () async => _nuovi(await _stato.api.patch('$percorsoInformativa/piani/${p['id']}', {
        'revisione': p['revisione'],
        'differenze': {
          // le sezioni tolte dal capitolato non si salvano più
          for (final altra in elencoDi(_d!['sezioni']))
            if (oggettoDi(p['differenze'])[altra['codice']] case final Object v) '${altra['codice']}': v,
          '${s['codice']}': {'capitolato': capitolato, 'offerta': offerta, 'nota': nota.text.trim()},
        },
      })),
    );
  }

  Future<void> _consegna([Riga? c]) async {
    final titolo = TextEditingController(text: testoDi(c?['titolo']));
    final nota = TextEditingController(text: testoDi(c?['nota']));
    String? scadenza = c?['scadenza'] as String?, versione = c?['versione_id'] as String?;
    Riga? modello = c?['modello_id'] == null ? null : {'id': c!['modello_id'], 'titolo': c['modello']};
    if (modello != null) {
      // le versioni da scegliere a mano
      await tenta(context, () async {
        final trovati = elencoDi(await _stato.api.get('$percorsoInformativa/modelli', query: {'q': testoDi(c!['modello'])}));
        modello = trovati.where((m) => m['id'] == c['modello_id']).firstOrNull ?? modello;
      });
      if (!mounted) return;
    }
    await apriModulo(
      context,
      titolo: c == null ? 'Nuova consegna' : 'Consegna',
      contenuto: (context, aggiorna) => LiberaAllaFine([titolo, nota],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(
                key: const ValueKey('consegna-titolo'), controller: titolo,
                decoration: const InputDecoration(labelText: 'Che cosa si consegna', hintText: 'Modello architettonico, progetto esecutivo', isDense: true)),
            const SizedBox(height: 12),
            CampoData(etichetta: 'Entro il', valore: scadenza, larghezza: double.infinity, obbligatoria: true, suCambio: (v) => aggiorna(() => scadenza = v)),
            const SizedBox(height: 12),
            Row(children: [
              Expanded(child: Text(modello == null ? 'Nessun modello: la consegna non si può controllare' : 'Modello: ${testoDi(modello!['titolo'])}')),
              TextButton(
                onPressed: () async {
                  final m = await cercaVoce(context,
                      titolo: 'Modello', suggerimento: 'Titolo del modello',
                      cerca: (q) async => elencoDi(await _stato.api.get('$percorsoInformativa/modelli', query: {'q': q})),
                      testo: (m) => (testoDi(m['titolo']), [disciplineBim[m['disciplina']] ?? '', conta(elencoDi(m['versioni']).length, 'versione', 'versioni')].join(' · ')));
                  if (m != null) aggiorna(() => (modello, versione) = (m, null));
                },
                child: Text(modello == null ? 'Scegli' : 'Cambia'),
              ),
            ]),
            if (elencoDi(modello?['versioni']).isNotEmpty) ...[
              const SizedBox(height: 8),
              SceltaBim(
                etichetta: 'Versione consegnata',
                tutti: 'La trova AURA dalla data',
                valore: versione,
                voci: {for (final v in elencoDi(modello!['versioni'])) '${v['id']}': 'v${v['numero']} del ${formatData(v['data'])}'},
                onCambia: (v) => aggiorna(() => versione = v),
              ),
            ],
            const SizedBox(height: 12),
            TextField(controller: nota, minLines: 1, maxLines: 5, decoration: const InputDecoration(labelText: 'Nota', alignLabelWithHint: true)),
          ])),
      salva: () async {
        if (titolo.text.trim().isEmpty || scadenza == null) throw 'Servono che cosa si consegna e la scadenza.';
        final dati = {'titolo': titolo.text.trim(), 'scadenza': scadenza, 'modello_id': modello?['id'], 'versione_id': versione, 'nota': nota.text.trim()};
        final r = elencoDi(c == null
            ? await _stato.api.post('$_indirizzo/consegne', dati)
            : await _stato.api.patch('$percorsoInformativa/consegne/${c['id']}', {...dati, 'revisione': c['revisione']}));
        if (mounted) setState(() => _consegne = r);
      },
    );
  }

  Future<void> _togliConsegna(Riga c) async {
    if (!await conferma(context, 'Eliminare la consegna «${c['titolo']}»?', 'I modelli e le loro versioni restano.') || !mounted) return;
    await tenta(context, () async {
      await _stato.api.delete('$percorsoInformativa/consegne/${c['id']}');
      await _leggi();
    });
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final d = _d, consegne = _consegne;
    if (d == null || consegne == null) {
      return Center(
        child: _errore == null
            ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')
            : Column(mainAxisSize: MainAxisSize.min, children: [Text('$_errore', textAlign: TextAlign.center), TextButton(onPressed: _leggi, child: const Text('Riprova'))]),
      );
    }
    final tema = Theme.of(context);
    final piani = elencoDi(d['piani']);
    final p = piani.where((x) => x['id'] == _scelto).firstOrNull ?? piani.firstOrNull;
    return ListView(padding: const EdgeInsets.fromLTRB(12, 10, 12, 24), children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Piano di gestione informativa', style: tema.textTheme.titleMedium),
        SoloSeModificabile(_stato,
            child: FilledButton.icon(key: const ValueKey('piano-carica'), onPressed: _carica, icon: const Icon(Icons.upload_file), label: Text(piani.isEmpty ? 'Carica il piano' : 'Carica una versione'))),
      ]),
      if (p == null)
        const Padding(
          padding: EdgeInsets.symmetric(vertical: 12),
          child: Text('L\'affidatario presenta il piano dopo la firma del contratto e prima di iniziare. Caricalo qui: potrai segnare che cosa cambia rispetto al capitolato e alla sua offerta, e approvarlo.'),
        )
      else
        ..._piano(tema, d, piani, p),
      const Divider(height: 32),
      ..._elencoConsegne(tema, consegne),
    ]);
  }

  List<Widget> _piano(ThemeData tema, Riga d, List<Riga> piani, Riga p) {
    final sezioni = elencoDi(d['sezioni']);
    final conOfferta = d['affidatario'] != null;
    final voci = _stato.vocabolario('differenze');
    final conti = oggettoDi(p['conti']);
    final chiuso = const {'approvata', 'superata'}.contains(p['stato']);
    final segnate = oggettoDi(p['differenze']);
    String valore(Riga s, String lato) => voci[oggettoDi(segnate[s['codice']])[lato] ?? 'da_vedere'] ?? '';
    return [
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SceltaBim(
          etichetta: 'Versione', larghezza: 200, valore: '${p['id']}',
          voci: {for (final x in piani) '${x['id']}': 'v${x['numero']} – ${testoDi(x['nome_stato'])}'}, //
          onCambia: (v) => setState(() => _scelto = v),
        ),
        EtichettaApprovazione(p['stato']),
        OutlinedButton.icon(
          key: const ValueKey('piano-approvazione'),
          onPressed: () async {
            await apriApprovazione(context, 'piano', '${p['id']}');
            if (mounted) await _leggi();
            await _stato.carica();
          },
          icon: const Icon(Icons.verified_outlined),
          label: const Text('Revisione e approvazione'),
        ),
        if (p['documento'] != null) DocumentoInformativa(oggettoDi(p['documento'])),
        if (!chiuso) SoloSeModificabile(_stato, child: IconButton(tooltip: 'Elimina questa versione', icon: const IconaElimina(), onPressed: () => _elimina(p))),
      ]),
      if (p['data'] != null) Text('Presentato il ${formatData(p['data'])}'),
      if (testoDi(p['nota']).isNotEmpty) Text(testoDi(p['nota'])),
      const SizedBox(height: 12),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Differenze', style: tema.textTheme.titleSmall),
        ScaricaTabella.mappe(titolo: 'Differenze del piano', elenco: sezioni, colonne: {
          'Sezione': 'titolo',
          'Rispetto al capitolato': (s) => valore(oggettoDi(s), 'capitolato'),
          if (conOfferta) 'Rispetto all\'offerta': (s) => s['chiesta'] == true ? valore(oggettoDi(s), 'offerta') : '',
          'Che cosa cambia': (s) => oggettoDi(segnate[s['codice']])['nota'],
        }),
      ]),
      Text(sezioni.isEmpty
          ? 'L\'intervento non ha un capitolato in AURA: non c\'è con che cosa confrontare il piano.'
          : '${conta(conti['da_vedere'], 'sezione', 'sezioni')} da esaminare, ${conti['diverse'] ?? 0} con differenze.'
              '${conOfferta ? '' : ' Per confrontarlo anche con l\'offerta, indica l\'affidatario in «Offerte».'}'),
      for (final s in sezioni)
        ListTile(
          key: ValueKey('differenza-${s['codice']}'),
          contentPadding: EdgeInsets.zero,
          dense: true,
          title: Text(testoDi(s['titolo'])),
          subtitle: Text([
            'Capitolato: ${valore(s, 'capitolato')}',
            if (conOfferta && s['chiesta'] == true) 'Offerta: ${valore(s, 'offerta')}',
            testoDi(oggettoDi(segnate[s['codice']])['nota']),
          ].where((x) => x.isNotEmpty).join(' · ')),
          trailing: chiuso
              ? null
              : SoloSeModificabile(_stato,
                  child: IconButton(tooltip: 'Segna le differenze', icon: const Icon(Icons.edit_outlined), onPressed: () => _differenza(p, s, conOfferta && s['chiesta'] == true))),
        ),
    ];
  }

  List<Widget> _elencoConsegne(ThemeData tema, List<Riga> consegne) => [
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('Consegne dei modelli', style: tema.textTheme.titleMedium),
          SoloSeModificabile(_stato,
              child: OutlinedButton.icon(key: const ValueKey('consegna-nuova'), onPressed: _consegna, icon: const Icon(Icons.add), label: const Text('Aggiungi una consegna'))),
          ScaricaTabella.mappe(titolo: 'Consegne dei modelli', elenco: consegne, colonne: {
            'Consegna': 'titolo',
            'Scadenza': 'scadenza',
            'Stato': 'nome_stato',
            'Giorni': 'giorni',
            'Modello': 'modello',
            'Versione': (r) => oggettoDi(r['versione'])['numero'],
            'Caricata il': (r) => oggettoDi(r['versione'])['data'],
            'Nota': 'nota',
          }),
        ]),
        const SizedBox(height: 4),
        const Text('AURA guarda le versioni caricate in BIM → Modelli: ogni consegna prende l\'ultima caricata entro la scadenza che non è già di una consegna precedente. '
            'Se ha scelto male, indica tu la versione.'),
        if (consegne.isEmpty)
          const Padding(padding: EdgeInsets.symmetric(vertical: 12), child: Text('Nessuna scadenza. Aggiungi quelle scritte nel piano.'))
        else
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: TabellaLettura(DataTable(
              dataRowMaxHeight: 64,
              columns: [for (final t in const ['Consegna', 'Entro il', 'Stato', 'Modello', 'Versione', 'Azioni']) DataColumn(label: Text(t))],
              rows: [
                for (final c in consegne)
                  DataRow(key: ValueKey('consegna-${c['id']}'), cells: [
                    DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 260), child: Text(testoDi(c['titolo'])))),
                    DataCell(Text(formatData(c['scadenza']))),
                    DataCell(Text(_situazione(c), style: TextStyle(color: const {'mancante', 'in_ritardo'}.contains(c['stato']) ? tema.colorScheme.error : null))),
                    DataCell(Text(testoDi(c['modello']))),
                    DataCell(Text(c['versione'] == null ? '' : 'v${oggettoDi(c['versione'])['numero']} del ${formatData(oggettoDi(c['versione'])['data'])}')),
                    DataCell(SoloSeModificabile(_stato,
                        child: Row(children: [
                          IconButton(tooltip: 'Modifica la consegna', icon: const Icon(Icons.edit_outlined), onPressed: () => _consegna(c)),
                          IconButton(tooltip: 'Elimina la consegna', icon: const IconaElimina(), onPressed: () => _togliConsegna(c)),
                        ]))),
                  ]),
              ],
            )),
          ),
      ];

  String _situazione(Riga c) => switch (c['stato']) {
        'in_ritardo' => 'Consegnata con ${conta(c['giorni'], 'giorno', 'giorni')} di ritardo',
        'mancante' => 'Scaduta da ${conta(c['giorni'], 'giorno', 'giorni')}',
        'in_attesa' => c['giorni'] == 0 ? 'Scade oggi' : 'Fra ${conta(c['giorni'], 'giorno', 'giorni')}',
        'non_verificabile' => 'Non verificabile: ${testoDi(c['motivo']).toLowerCase()}',
        _ => testoDi(c['nome_stato']),
      };
}
