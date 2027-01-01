import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'avvisi_preferenze.dart';
import 'bacheca.dart';
import 'commento_email.dart';
import 'comuni_bim.dart';
import 'immagine_dati.dart';
import 'sedi.dart';
import 'giornale_segnala.dart';
import 'ricontrolla.dart';
import 'segnalazione_corredo.dart';
import 'segnalazione_nuova.dart';
import 'stato_bim.dart';

const _origini = {'clash': 'da interferenza', 'ids': 'da IDS', 'bcf': 'importata', 'giornale': 'dal giornale dei lavori'};

/// Le segnalazioni BCF della sede: elenco con filtri e, a destra o al suo posto sul telefono, il dettaglio.
class SegnalazioniBim extends StatefulWidget {
  const SegnalazioniBim({super.key});

  @override
  State<SegnalazioniBim> createState() => _SegnalazioniBimState();
}

class _SegnalazioniBimState extends State<SegnalazioniBim> {
  String? _sede;
  Future<List<Riga>>? _elenco;
  final _q = TextEditingController();
  String? _stato, _tipo, _priorita;
  bool _soloScadute = false;
  bool _bacheca = false; // per stato, al posto dell'elenco
  bool _filtri = false; // sul telefono i filtri si aprono a richiesta
  String? _aperta;
  int _giro = 0; // ricrea il dettaglio dopo una modifica

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final stato = context.watch<StatoBim>();
    if (stato.sedeId != _sede) {
      _sede = stato.sedeId;
      _aperta = null;
      _carica();
    }
    if (stato.prendiDaAprire('segnalazione') case final id?) _aperta = id; // da un'e-mail
  }

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  void _carica() {
    final sede = _sede;
    if (sede == null) return;
    setState(() {
      _elenco = apiDi(context)
          .get('$percorsoBim/segnalazioni', query: {'sede_id': sede})
          .then((r) => elencoDi(r, 'segnalazioni'));
      _giro++;
    });
  }

  List<Riga> _filtrate(List<Riga> tutte) {
    final parole = _q.text.toLowerCase().split(RegExp(r'\s+')).where((p) => p.isNotEmpty);
    return [
      for (final s in tutte)
        if ((_stato == null || s['stato'] == _stato) &&
            (_tipo == null || s['tipo'] == _tipo) &&
            (_priorita == null || s['priorita'] == _priorita) &&
            (!_soloScadute || segnalazioneScaduta(s)) &&
            parole.every('${s['numero']} ${s['titolo']} ${s['descrizione'] ?? ''} ${s['assegnato_a'] ?? ''} '
                    '${vociDi(s['etichette']).join(' ')}'
                .toLowerCase()
                .contains))
          s,
    ];
  }

  /// Dalla bacheca: si trascina o si sceglie «Sposta in».
  Future<void> _sposta(Riga s, String stato) async {
    try {
      await apiDi(context).patch('$percorsoBim/segnalazioni/${s['id']}', {'stato': stato});
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (mounted) _carica();
  }

  Future<void> _nuova() async {
    if (await apriModuloSegnalazione(context) && mounted) _carica();
  }

  Future<void> _importa() async {
    final file = await scegliFile(const ['bcfzip', 'bcf']);
    if (file == null || !mounted) return;
    try {
      final r = oggettoDi(await apiDi(context).postMultipart('$percorsoBim/segnalazioni/importa',
          campi: {'sede_id': _sede!}, campoFile: 'file', bytes: file.bytes, nomeFile: file.name));
      if (!mounted) return;
      final avvisi = vociDi(r['avvisi']);
      mostraMessaggio(context, 'File importato: ${r['create'] ?? 0} segnalazioni nuove, ${r['aggiornate'] ?? 0} aggiornate, '
          '${r['invariate'] ?? 0} già uguali.${avvisi.isEmpty ? '' : ' ${avvisi.take(3).join(' ')}'}');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// I valori presenti (un file importato può averne altri) insieme a quelli dell'app.
  Map<String, String> _voci(List<Riga> tutte, String campo, Map<String, String> base) => {
        ...base,
        for (final s in tutte) if (testoDi(s[campo]).isNotEmpty) testoDi(s[campo]): testoDi(s[campo]),
      };

  @override
  Widget build(BuildContext context) {
    if (_sede == null) return const ServeLaSede(perche: 'Le segnalazioni sono divise per sede.');
    return Caricamento<List<Riga>>(
      future: _elenco!,
      riprova: _carica,
      builder: (context, tutte) => LayoutBuilder(builder: (context, spazio) {
        final affiancati = spazio.maxWidth >= 900;
        final dettaglio = _aperta == null
            ? null
            : DettaglioSegnalazione(
                key: ValueKey('$_aperta-$_giro'),
                id: _aperta!,
                indietro: affiancati && !_bacheca ? null : () => setState(() => _aperta = null),
                cambiata: ({bool eliminata = false}) {
                  if (eliminata) _aperta = null;
                  _carica();
                },
              );
        if (_bacheca) {
          return dettaglio ??
              _lista(tutte, stretto: !affiancati, contenuto: (visibili) => BachecaSegnalazioni(
                  segnalazioni: visibili, apri: (id) => setState(() => _aperta = id), sposta: _sposta));
        }
        if (!affiancati) return dettaglio ?? _lista(tutte, stretto: true);
        return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SizedBox(width: 440, child: _lista(tutte, stretto: false)),
          const VerticalDivider(width: 1),
          Expanded(child: dettaglio ?? const Center(child: Text('Scegli una segnalazione per vederla.'))),
        ]);
      }),
    );
  }

  /// Quante aperte, da verificare e scadute, su tutte quelle della sede. Un tocco su «Scadute» le filtra.
  Widget _conteggi(List<Riga> tutte) {
    final aperte = tutte.where((s) => !segnalazioneChiusa(s)).length;
    final verificare = tutte.where((s) => s['stato'] == 'Da verificare').length;
    final scadute = tutte.where(segnalazioneScaduta).length;
    return Wrap(spacing: 6, runSpacing: 4, children: [
      EtichettaStato(aperte == 1 ? '1 aperta' : '$aperte aperte'),
      EtichettaStato('$verificare da verificare', colore: verificare == 0 ? null : coloreStatoSegnalazione(context, 'Da verificare')),
      EtichettaStato(scadute == 1 ? '1 scaduta' : '$scadute scadute', colore: scadute == 0 ? null : Theme.of(context).colorScheme.error),
    ]);
  }

  Widget _lista(List<Riga> tutte, {required bool stretto, Widget Function(List<Riga> visibili)? contenuto}) {
    final tema = Theme.of(context);
    final visibili = _filtrate(tutte);
    final attivi = [_stato, _tipo, _priorita].nonNulls.length + (_soloScadute ? 1 : 0);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('segnalazione-nuova'),
              onPressed: _nuova,
              icon: const Icon(Icons.add),
              label: const Text('Nuova'),
            ),
          ),
          AzioneModifica(
            child: OutlinedButton.icon(
              key: const ValueKey('bcf-importa'),
              onPressed: _importa,
              icon: const Icon(Icons.upload_file),
              label: const Text('Importa BCF'),
            ),
          ),
          PulsanteScarica(
            key: const ValueKey('bcf-esporta'),
            testo: 'Esporta BCF',
            voci: const {'2.1': 'BCF 2.1 (più compatibile)', '3.0': 'BCF 3.0'},
            onScelta: (v) => salvaFile(apiDi(context), '$percorsoBim/segnalazioni/esporta', 'segnalazioni.bcfzip',
                query: {'sede_id': _sede!, 'versione': v}),
          ),
          ScaricaTabella.mappe(titolo: 'Segnalazioni BCF', elenco: visibili, colonne: const {
            'Numero': 'numero', 'Titolo': 'titolo', 'Stato': 'stato', 'Tipo': 'tipo', 'Priorità': 'priorita', //
            'Assegnata a': 'assegnato_a', 'Scadenza': 'scadenza', 'Commenti': 'commenti',
          }),
          SegmentedButton<bool>(
            key: const ValueKey('segnalazioni-vista'),
            showSelectedIcon: false,
            segments: const [
              ButtonSegment(value: false, icon: Icon(Icons.view_list_outlined, semanticLabel: 'Elenco'), tooltip: 'Elenco'),
              ButtonSegment(value: true, icon: Icon(Icons.view_kanban_outlined, semanticLabel: 'Bacheca per stato'), tooltip: 'Bacheca per stato'),
            ],
            selected: {_bacheca},
            onSelectionChanged: (v) => setState(() {
              _bacheca = v.first;
              _aperta = null;
            }),
          ),
          const PulsanteAvvisi(),
        ]),
      ),
      Padding(padding: const EdgeInsets.fromLTRB(12, 4, 12, 4), child: _conteggi(tutte)),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 4, 12, 4),
        child: Row(children: [
          Expanded(
            child: TextField(
              key: const ValueKey('segnalazioni-cerca'),
              controller: _q,
              onChanged: (_) => setState(() {}),
              decoration: const InputDecoration(labelText: 'Cerca', isDense: true, prefixIcon: Icon(Icons.search)),
            ),
          ),
          const SizedBox(width: 8),
          TextButton.icon(
            key: const ValueKey('segnalazioni-filtri'),
            onPressed: () => setState(() => _filtri = !_filtri),
            icon: Icon(_filtri ? Icons.expand_less : Icons.filter_list),
            label: Text(attivi == 0 ? 'Filtri' : 'Filtri ($attivi)'),
          ),
        ]),
      ),
      if (_filtri)
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 4, 12, 4),
          child: Wrap(spacing: 8, runSpacing: 8, children: [
            SceltaBim(
              etichetta: 'Stato', larghezza: 150, tutti: 'Tutti', valore: _stato,
              voci: _voci(tutte, 'stato', statiSegnalazione), onCambia: (v) => setState(() => _stato = v),
            ),
            SceltaBim(
              etichetta: 'Tipo', larghezza: 160, tutti: 'Tutti', valore: _tipo,
              voci: _voci(tutte, 'tipo', tipiSegnalazione), onCambia: (v) => setState(() => _tipo = v),
            ),
            SceltaBim(
              etichetta: 'Priorità', larghezza: 140, tutti: 'Tutte', valore: _priorita,
              voci: _voci(tutte, 'priorita', prioritaSegnalazione), onCambia: (v) => setState(() => _priorita = v),
            ),
            FilterChip(
              label: const Text('Scadute'),
              selected: _soloScadute,
              onSelected: (v) => setState(() => _soloScadute = v),
            ),
          ]),
        ),
      Expanded(
        child: visibili.isEmpty
            ? Center(
                child: Text(tutte.isEmpty ? 'Nessuna segnalazione per questa sede.' : 'Nessuna segnalazione con questi filtri.',
                    textAlign: TextAlign.center),
              )
            : contenuto != null
            ? contenuto(visibili)
            : ListView.builder(
                itemCount: visibili.length,
                itemBuilder: (context, i) {
                  final s = visibili[i];
                  final id = '${s['id']}';
                  return ListTile(
                    key: ValueKey('segnalazione-$id'),
                    selected: !stretto && id == _aperta,
                    selectedTileColor: tema.colorScheme.primaryContainer,
                    title: Text('${s['numero'] == null ? '' : '${s['numero']}. '}${s['titolo']}'),
                    subtitle: Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                        EtichettaStato(testoDi(s['stato']), colore: coloreStatoSegnalazione(context, s['stato'])),
                        if (testoDi(s['priorita']).isNotEmpty) EtichettaStato('Priorità ${testoDi(s['priorita']).toLowerCase()}'),
                        if (testoDi(s['assegnato_a']).isNotEmpty) Text(testoDi(s['assegnato_a'])),
                        if (s['commenti'] is num && s['commenti'] != 0)
                          Text(s['commenti'] == 1 ? '1 commento' : '${s['commenti']} commenti'),
                        if (s['scadenza'] != null)
                          Text('scade il ${formatData(s['scadenza'])}',
                              style: segnalazioneScaduta(s) ? TextStyle(color: tema.colorScheme.error, fontWeight: FontWeight.w600) : null),
                      ]),
                    ),
                    onTap: () => setState(() => _aperta = id),
                  );
                },
              ),
      ),
    ]);
  }
}

/// Le azioni che dipendono da dove è nata la segnalazione, accanto a «Modifica». **Qui il lavoro sul coordinamento monta
/// «Ricontrolla»** per quelle nate da un'interferenza (`s['origine'] == 'clash'`); [cambiata] rilegge il dettaglio.
List<Widget> azioniOrigine(BuildContext context, Riga s, VoidCallback cambiata) => const [];

/// Il dettaglio di una segnalazione: viste, dati, commenti, «Apri nel modello».
class DettaglioSegnalazione extends StatefulWidget {
  const DettaglioSegnalazione({super.key, required this.id, required this.cambiata, this.indietro});

  final String id;
  final VoidCallback? indietro;
  final void Function({bool eliminata}) cambiata;

  @override
  State<DettaglioSegnalazione> createState() => _DettaglioSegnalazioneState();
}

class _DettaglioSegnalazioneState extends State<DettaglioSegnalazione> {
  late Future<Riga> _dati = _leggi();
  final _commento = TextEditingController();
  bool _invio = false;

  Future<Riga> _leggi() async => oggettoDi(await apiDi(context).get('$percorsoBim/segnalazioni/${widget.id}'));

  void _carica() => setState(() {
        _dati = _leggi();
      });

  @override
  void dispose() {
    _commento.dispose();
    super.dispose();
  }

  /// L'immagine di una vista: `snapshot.snapshot_data` (BCF API) o un indirizzo dati.
  static String? _immagine(Riga vista) {
    final s = vista['snapshot'];
    if (s is Map && s['snapshot_data'] != null) return '${s['snapshot_data']}';
    final i = vista['immagine'] ?? (s is String ? s : null);
    return i is String && i.isNotEmpty ? i : null;
  }

  Future<void> _apriNelModello(Riga s, Riga? vista) async {
    final stato = context.read<StatoBim>();
    try {
      final modelli = await ApiBim(apiDi(context)).modelli(stato.sedeId!);
      if (!mounted) return;
      final volute = {for (final v in vociDi(s['versioni'])) '$v'};
      final daAprire = [
        for (final m in modelli)
          for (final v in versioniDi(m))
            if (v['stato'] == 'pronto' && volute.contains('${v['id']}')) aperto(m, v),
      ];
      if (daAprire.isEmpty && stato.aperti.isEmpty) {
        // una segnalazione importata non dice da quale file viene: si aprono i modelli della sede
        daAprire.addAll([
          for (final m in modelli)
            if (versioniDi(m).where((v) => v['stato'] == 'pronto').firstOrNull case final v?) aperto(m, v),
        ]);
      }
      if (daAprire.isEmpty && stato.aperti.isEmpty) {
        mostraMessaggio(context, 'Nessun modello pronto per questa sede: caricane uno dalla scheda Modelli.');
        return;
      }
      // l'immagine non serve al visualizzatore e pesa
      final dati = vista == null ? null : ({...vista}..remove('snapshot')..remove('immagine'));
      stato.mostraNelModello([
        // un'interferenza sta quasi sempre dietro un muro o un tetto: il resto del modello si vede in trasparenza
        if (dati != null) {'tipo': 'vista', 'dati': dati, if (s['origine'] == 'clash') 'fuoco': true},
      ], modelli: daAprire);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _aggiungiCommento() async {
    final testo = _commento.text.trim();
    if (testo.isEmpty) return;
    setState(() => _invio = true);
    try {
      await apiDi(context).post('$percorsoBim/segnalazioni/${widget.id}/commenti', {'testo': testo});
      if (!mounted) return;
      _commento.clear();
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _invio = false);
    }
  }

  Future<void> _cambiaStato(String stato) async {
    try {
      await apiDi(context).patch('$percorsoBim/segnalazioni/${widget.id}', {'stato': stato});
      widget.cambiata();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Riga s) async {
    if (!await conferma(context, 'Eliminare la segnalazione?', '«${s['titolo']}» non comparirà più nell\'elenco.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete('$percorsoBim/segnalazioni/${widget.id}');
      widget.cambiata(eliminata: true);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Riga>(
        future: _dati,
        riprova: _carica,
        builder: (context, s) {
          final tema = Theme.of(context);
          final viste = elencoDi(s['viste']);
          final commenti = elencoDi(s['commenti']);
          return ListView(padding: const EdgeInsets.all(12), children: [
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              if (widget.indietro != null)
                IconButton(tooltip: 'Torna all\'elenco', icon: const Icon(Icons.arrow_back), onPressed: widget.indietro),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text('${s['numero'] == null ? '' : '${s['numero']}. '}${testoDi(s['titolo'])}',
                      key: const ValueKey('segnalazione-dettaglio'), style: tema.textTheme.titleMedium),
                ),
              ),
            ]),
            const SizedBox(height: 8),
            Wrap(spacing: 6, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
              AzioneModifica(
                child: PopupMenuButton<String>(
                  key: const ValueKey('segnalazione-stato'),
                  tooltip: 'Cambia lo stato',
                  onSelected: _cambiaStato,
                  itemBuilder: (_) => [
                    for (final v in statiSegnalazione.values)
                      if (v != s['stato']) voceMenu(v, v),
                  ],
                  child: EtichettaStato('${testoDi(s['stato'])} ▾', colore: coloreStatoSegnalazione(context, s['stato'])),
                ),
              ),
              if (testoDi(s['tipo']).isNotEmpty) EtichettaStato(testoDi(s['tipo'])),
              if (testoDi(s['priorita']).isNotEmpty) EtichettaStato('Priorità ${testoDi(s['priorita']).toLowerCase()}'),
              for (final e in vociDi(s['etichette'])) EtichettaStato('$e', icona: Icons.label_outline),
              if (_origini[s['origine']] case final o?) EtichettaStato(o),
              if (s['tavola'] is Map) const EtichettaStato('su una tavola', icona: Icons.architecture),
            ]),
            if (testoDi(s['descrizione']).isNotEmpty)
              Padding(padding: const EdgeInsets.only(top: 12), child: SelectableText(testoDi(s['descrizione']))),
            if (s['giornale'] is Map) GiornoDiOrigine(oggettoDi(s['giornale'])),
            if (s['origine'] == 'clash') RicontrollaSegnalazione(id: widget.id, stato: s['stato'], cambiata: widget.cambiata),
            const SizedBox(height: 12),
            for (final v in viste) ...[
              if (_immagine(v) case final i?) ImmagineDati(i, altezza: 260),
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton.icon(
                  onPressed: () => _apriNelModello(s, v),
                  icon: const Icon(Icons.threed_rotation, size: 18),
                  label: Text(viste.length == 1 ? 'Apri nel modello' : 'Apri questa vista nel modello'),
                ),
              ),
            ],
            if (viste.isEmpty)
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton.icon(
                  onPressed: () => _apriNelModello(s, null),
                  icon: const Icon(Icons.threed_rotation, size: 18),
                  label: const Text('Apri nel modello'),
                ),
              ),
            for (final (e, v) in [
              ('Assegnata a', testoDi(s['assegnato_a'])),
              ('Scadenza', s['scadenza'] == null ? '' : formatData(s['scadenza'])),
              ('Contratto', testoDi(s['contratto'] is Map ? s['contratto']['codice'] : s['contratto'])),
              ('Creata', [testoDi(s['creato_da']), dataOra(s['creato_il'])].where((x) => x.isNotEmpty).join(', ')),
            ])
              if (v.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 2),
                  child: Text.rich(TextSpan(children: [
                    TextSpan(text: '$e: ', style: const TextStyle(fontWeight: FontWeight.w600)),
                    TextSpan(text: v),
                  ])),
                ),
            const SizedBox(height: 8),
            DocumentiSegnalazione(key: ValueKey('documenti-${widget.id}'), segnalazione: widget.id, documenti: elencoDi(s['documenti']), cambiati: _carica),
            const SizedBox(height: 8),
            Wrap(spacing: 8, runSpacing: 8, children: [
              ...azioniOrigine(context, s, _carica),
              AzioneModifica(
                child: OutlinedButton.icon(
                  onPressed: () async {
                    if (await apriModuloSegnalazione(context, dati: s, id: widget.id)) widget.cambiata();
                  },
                  icon: const Icon(Icons.edit_outlined),
                  label: const Text('Modifica'),
                ),
              ),
              AzioneModifica(
                child: TextButton.icon(onPressed: () => _elimina(s), icon: const IconaElimina(), label: const Text('Elimina')),
              ),
            ]),
            const Divider(height: 24),
            Text('Commenti (${commenti.length})', style: tema.textTheme.titleSmall),
            for (final c in commenti)
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(testoDi(c['testo'])),
                subtitle: Text([testoDi(c['autore']), dataOra(c['data'])].where((x) => x.isNotEmpty).join(' · ')),
                trailing: c['mio'] != true
                    ? null
                    : AzioneModifica(
                        child: IconButton(
                          key: ValueKey('commento-email-${c['id']}'),
                          tooltip: 'Invia come e-mail',
                          icon: const Icon(Icons.forward_to_inbox_outlined),
                          onPressed: () async {
                            if (await inviaCommento(context, s, c) && mounted) _carica();
                          },
                        ),
                      ),
              ),
            const SizedBox(height: 8),
            AzioneModifica(
              child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                Expanded(
                  child: TextField(
                    key: const ValueKey('commento'),
                    controller: _commento,
                    minLines: 1,
                    maxLines: 4,
                    decoration: const InputDecoration(labelText: 'Scrivi un commento', isDense: true),
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  key: const ValueKey('commento-invia'),
                  tooltip: 'Aggiungi il commento',
                  onPressed: _invio ? null : _aggiungiCommento,
                  icon: const Icon(Icons.send),
                ),
              ]),
            ),
            StoricoSegnalazione(elencoDi(s['storico'])),
          ]);
        },
      );
}
