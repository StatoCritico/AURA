import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';

const _radice = '$percorsoBim/ontologia';
const _tipiProprieta = {'testo': 'Testo', 'numero': 'Numero', 'intero': 'Numero intero', 'booleano': 'Vero o falso', 'data': 'Data'};

/// Configurazione → Ontologia: le classi con cui l'ente descrive edifici e impianti, collegate a IFC, con le proprietà
/// attese e le relazioni. Serve al controllo dei modelli (Verifica progetto).
class OntologiaBim extends StatefulWidget {
  const OntologiaBim({super.key});

  @override
  State<OntologiaBim> createState() => _OntologiaBimState();
}

class _OntologiaBimState extends State<OntologiaBim> {
  late Future<Riga> _dati = _leggi();
  final _q = TextEditingController();
  final Set<String> _chiuse = {};
  String? _scelta;

  Future<Riga> _leggi() async => oggettoDi(await apiDi(context).get('$_radice/classi-ente'));

  void _carica() => setState(() {
        _dati = _leggi();
      });

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _esegui(Future<Object?> Function() azione, [String? fatto]) async {
    try {
      final r = await azione();
      if (!mounted) return;
      final avvisi = vociDi(oggettoDi(r)['avvisi']);
      if (fatto != null || avvisi.isNotEmpty) mostraMessaggio(context, [?fatto, ...avvisi].join('. '));
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _importa() async {
    final f = await scegliFile(const ['json', 'ttl', 'csv', 'xlsx']);
    if (f == null || !mounted) return;
    final api = apiDi(context);
    Future<Riga> invia(String modo, {required bool prova}) async => oggettoDi(await api.postMultipart('$_radice/importa',
        campi: {'modo': modo, if (prova) 'prova': '1'}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name));
    var modo = 'aggiungi';
    Riga anteprima;
    try {
      anteprima = await invia(modo, prova: true);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    }
    if (!mounted) return;
    final ok = await apriModulo(
      context,
      titolo: 'Importa ${f.name}',
      etichettaSalva: 'Importa',
      contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SceltaBim(
          etichetta: 'Che cosa fare',
          valore: modo,
          voci: const {
            'aggiungi': 'Aggiungi e aggiorna le classi',
            'sostituisci': 'Sostituisci tutta l\'ontologia',
          },
          onCambia: (v) async {
            modo = v ?? modo;
            try {
              final r = await invia(modo, prova: true);
              if (context.mounted) aggiorna(() => anteprima = r);
            } catch (e) {
              if (context.mounted) mostraErrore(context, e);
            }
          },
        ),
        const SizedBox(height: 12),
        Text('${anteprima['lette'] ?? 0} classi nel file: ${anteprima['aggiunte'] ?? 0} nuove, ${anteprima['aggiornate'] ?? 0} da '
            'aggiornare, ${anteprima['tolte'] ?? 0} da togliere.'),
        if (vociDi(anteprima['classi_tolte']).isNotEmpty)
          Text('Si tolgono: ${vociDi(anteprima['classi_tolte']).join(', ')}',
              style: TextStyle(color: Theme.of(context).colorScheme.error)),
        for (final a in vociDi(anteprima['avvisi'])) Text('• $a'),
      ]),
      salva: () => invia(modo, prova: false),
    );
    if (ok && mounted) {
      mostraMessaggio(context, 'Ontologia importata');
      _carica();
    }
  }

  Future<void> _classe(List<Riga> classi, {Riga? c, String? padreId}) async {
    final campi = {
      for (final k in ['codice', 'nome', 'descrizione', 'classe_ifc', 'tipo_predefinito', 'codice_categoria', 'colore'])
        k: TextEditingController(text: testoDi(c?[k])),
    };
    var padre = c == null ? padreId : c['padre_id'] as String?;
    final api = apiDi(context);
    const spazio = SizedBox(height: 12);
    Object? esito;
    Widget campo(String k, String etichetta, {String? aiuto, int righe = 1}) => TextField(
          key: ValueKey('classe-ente-$k'),
          controller: campi[k],
          minLines: righe,
          maxLines: righe == 1 ? 1 : 5,
          decoration: InputDecoration(labelText: etichetta, isDense: true, helperText: aiuto, helperMaxLines: 2),
        );
    final ok = await apriModulo(
      context,
      titolo: c == null ? 'Nuova classe' : 'Modifica ${c['codice']}',
      contenuto: (context, aggiorna) => LiberaAllaFine([...campi.values],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            campo('codice', 'Codice', aiuto: 'Lettere senza accenti, cifre, punto, trattino (es. UTA)'),
            spazio,
            campo('nome', 'Nome'),
            spazio,
            SceltaBim(
              etichetta: 'Classe padre',
              tutti: 'Nessuna: è una radice',
              valore: padre,
              voci: {for (final x in classi) if (x['id'] != c?['id']) '${x['id']}': '${x['codice']} – ${x['nome']}'},
              onCambia: (v) => aggiorna(() => padre = v),
            ),
            spazio,
            campo('classe_ifc', 'Classe IFC', aiuto: 'Es. IfcPump; vuota = quella della classe padre'),
            spazio,
            campo('tipo_predefinito', 'Tipo predefinito IFC', aiuto: 'Es. CIRCULATOR'),
            spazio,
            campo('codice_categoria', 'Categoria degli asset'),
            spazio,
            campo('colore', 'Colore', aiuto: 'Es. #1F77B4'),
            spazio,
            campo('descrizione', 'Descrizione', righe: 2),
          ])),
      salva: () async {
        String? v(String k) => campi[k]!.text.trim().isEmpty ? null : campi[k]!.text.trim();
        if (v('codice') == null || v('nome') == null) throw 'Servono il codice e il nome.';
        final corpo = {for (final k in campi.keys) k: v(k), 'padre_id': padre};
        esito = c == null ? await api.post('$_radice/classi-ente', corpo) : await api.patch('$_radice/classi-ente/${c['id']}', corpo);
      },
    );
    if (!ok || !mounted) return;
    _scelta = testoDi(oggettoDi(esito)['id']).isEmpty ? _scelta : '${oggettoDi(esito)['id']}';
    final avvisi = vociDi(oggettoDi(esito)['avvisi']);
    if (avvisi.isNotEmpty) mostraMessaggio(context, avvisi.join('. '));
    _carica();
  }

  Future<void> _proprieta(Riga classe, {Riga? p}) async {
    final valori = oggettoDi(p?['valori']);
    final campi = {
      for (final k in ['pset', 'nome', 'unita', 'uri']) k: TextEditingController(text: testoDi(p?[k])),
      'ammessi': TextEditingController(text: vociDi(valori['ammessi']).join(' | ')),
      for (final k in ['minimo', 'massimo', 'modello']) k: TextEditingController(text: testoDi(valori[k])),
    };
    var tipo = p?['tipo'] as String? ?? 'testo';
    var obbligatoria = p?['obbligatoria'] == true;
    final api = apiDi(context);
    Widget campo(String k, String etichetta, {String? aiuto}) => Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: TextField(
            key: ValueKey('proprieta-$k'),
            controller: campi[k],
            decoration: InputDecoration(labelText: etichetta, isDense: true, helperText: aiuto, helperMaxLines: 2),
          ),
        );
    final ok = await apriModulo(
      context,
      titolo: p == null ? 'Nuova proprietà di ${classe['codice']}' : 'Modifica ${p['nome']}',
      contenuto: (context, aggiorna) => LiberaAllaFine([...campi.values],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            campo('pset', 'Insieme di proprietà (Pset)', aiuto: 'Es. Pset_PumpTypeCommon'),
            campo('nome', 'Proprietà'),
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: SceltaBim(etichetta: 'Tipo', valore: tipo, voci: _tipiProprieta, onCambia: (v) => aggiorna(() => tipo = v ?? tipo)),
            ),
            campo('unita', 'Unità di misura'),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Obbligatoria'),
              value: obbligatoria,
              onChanged: (v) => aggiorna(() => obbligatoria = v),
            ),
            campo('ammessi', 'Valori ammessi', aiuto: 'Separati da | ; vuoto = qualsiasi valore'),
            Row(children: [
              Expanded(child: campo('minimo', 'Minimo')),
              const SizedBox(width: 12),
              Expanded(child: campo('massimo', 'Massimo')),
            ]),
            campo('modello', 'Modello (espressione regolare)'),
            campo('uri', 'Indirizzo (URI) nel dizionario'),
          ])),
      salva: () async {
        String? v(String k) => campi[k]!.text.trim().isEmpty ? null : campi[k]!.text.trim();
        if (v('pset') == null || v('nome') == null) throw 'Servono il Pset e il nome della proprietà.';
        final ammessi = [for (final x in campi['ammessi']!.text.split('|')) if (x.trim().isNotEmpty) x.trim()];
        final regole = {if (ammessi.isNotEmpty) 'ammessi': ammessi, for (final k in ['minimo', 'massimo', 'modello']) k: ?v(k)};
        final corpo = {
          'pset': v('pset'), 'nome': v('nome'), 'tipo': tipo, 'unita': v('unita'), 'obbligatoria': obbligatoria,
          'valori': regole.isEmpty ? null : regole, 'uri': v('uri'),
        };
        p == null
            ? await api.post('$_radice/proprieta', {'classe_id': classe['id'], ...corpo})
            : await api.patch('$_radice/proprieta/${p['id']}', corpo);
      },
    );
    if (ok && mounted) _carica();
  }

  Future<void> _relazione(Riga classe, List<Riga> classi, List<Riga> tipi) async {
    var tipo = '${tipi.firstOrNull?['tipo'] ?? 'parte_di'}';
    final altro = TextEditingController();
    String? a;
    final api = apiDi(context);
    final ok = await apriModulo(
      context,
      titolo: 'Nuova relazione di ${classe['codice']}',
      larghezza: 460,
      contenuto: (context, aggiorna) => LiberaAllaFine([altro],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            SceltaBim(
              etichetta: '${classe['codice']} …',
              valore: tipo,
              voci: {for (final t in tipi) '${t['tipo']}': '${t['nome']}', '': 'Altra relazione…'},
              onCambia: (v) => aggiorna(() => tipo = v ?? ''),
            ),
            if (tipo.isEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: TextField(
                  controller: altro,
                  decoration: const InputDecoration(labelText: 'Nome (minuscole, cifre e _, es. protetta_da)', isDense: true),
                ),
              ),
            const SizedBox(height: 12),
            SceltaBim(
              etichetta: 'Classe',
              valore: a,
              voci: {for (final x in classi) '${x['id']}': '${x['codice']} – ${x['nome']}'},
              onCambia: (v) => aggiorna(() => a = v),
            ),
          ])),
      salva: () async {
        final t = tipo.isEmpty ? altro.text.trim() : tipo;
        if (t.isEmpty || a == null) throw 'Scegli la relazione e la classe.';
        await api.post('$_radice/relazioni', {'da_id': classe['id'], 'tipo': t, 'a_id': a});
      },
    );
    if (ok && mounted) _carica();
  }

  Future<void> _togli(String percorso, String cosa) async {
    if (!await conferma(context, 'Eliminare $cosa?', 'L\'operazione resta nel registro ma non si annulla.')) return;
    if (!mounted) return;
    final api = apiDi(context);
    await _esegui(() => api.delete('$_radice/$percorso'));
  }

  @override
  Widget build(BuildContext context) => Caricamento<Riga>(
        future: _dati,
        riprova: _carica,
        builder: (context, d) {
          final classi = elencoDi(d['classi']);
          final relazioni = elencoDi(d['relazioni']);
          final tipi = elencoDi(d['tipi_relazione']);
          final r = oggettoDi(d['riepilogo']);
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
              child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                AzioneModifica(
                  child: FilledButton.icon(
                    key: const ValueKey('ontologia-nuova'),
                    onPressed: () => _classe(classi),
                    icon: const Icon(Icons.add),
                    label: const Text('Nuova classe'),
                  ),
                ),
                AzioneModifica(
                  child: OutlinedButton.icon(
                    key: const ValueKey('ontologia-importa'),
                    onPressed: _importa,
                    icon: const Icon(Icons.upload_file),
                    label: const Text('Importa'),
                  ),
                ),
                PulsanteScarica(
                  key: const ValueKey('ontologia-esporta'),
                  voci: const {'json': 'JSON di AURA', 'ttl': 'Turtle (OWL)', 'ids': 'IDS (requisiti informativi)'},
                  onScelta: (f) => salvaFile(apiDi(context), '$_radice/esporta', 'ontologia_bim.$f', query: {'formato': f}),
                ),
                ScaricaTabella.mappe(titolo: 'Classi dell\'ente', elenco: _trovate(classi), colonne: const {
                  'Codice': 'codice', 'Nome': 'nome', 'Sotto': 'padre', 'Classe IFC': 'classe_ifc_effettiva', 'Categoria': 'codice_categoria', //
                }),
                SizedBox(
                  width: 220,
                  child: TextField(
                    controller: _q,
                    onChanged: (_) => setState(() {}),
                    decoration: const InputDecoration(labelText: 'Cerca', isDense: true, prefixIcon: Icon(Icons.search)),
                  ),
                ),
                Text('${r['classi'] ?? classi.length} classi, ${r['proprieta'] ?? 0} proprietà, ${r['relazioni'] ?? relazioni.length} relazioni',
                    style: Theme.of(context).textTheme.bodySmall),
              ]),
            ),
            Expanded(
              child: classi.isEmpty
                  ? const RiquadroAvviso(
                      icona: Icons.account_tree_outlined,
                      titolo: 'L\'ontologia è vuota',
                      righe: ['Aggiungi le classi una per una oppure importa un file: JSON o Turtle di AURA, o una tabella CSV o '
                          'XLSX con le categorie degli asset.'],
                    )
                  : LayoutBuilder(builder: (context, spazio) {
                      final scelta = classi.where((c) => '${c['id']}' == _scelta).firstOrNull;
                      final dettaglio = scelta == null ? null : _dettaglio(scelta, classi, relazioni, tipi);
                      final albero = ListView(padding: const EdgeInsets.only(bottom: 16), children: _albero(classi));
                      if (spazio.maxWidth < 900) {
                        return dettaglio == null
                            ? albero
                            : ListView(padding: const EdgeInsets.all(12), children: [
                                Align(
                                  alignment: Alignment.centerLeft,
                                  child: TextButton.icon(
                                    onPressed: () => setState(() => _scelta = null),
                                    icon: const Icon(Icons.arrow_back),
                                    label: const Text('Torna all\'albero'),
                                  ),
                                ),
                                ...dettaglio,
                              ]);
                      }
                      return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        SizedBox(width: 420, child: albero),
                        const VerticalDivider(width: 1),
                        Expanded(
                          child: dettaglio == null
                              ? const Center(child: Text('Scegli una classe per vederne proprietà e relazioni.'))
                              : ListView(padding: const EdgeInsets.all(16), children: dettaglio),
                        ),
                      ]);
                    }),
            ),
          ]);
        },
      );

  /// Le classi che corrispondono a «Cerca» (tutte, se è vuoto).
  List<Riga> _trovate(List<Riga> classi) {
    final cerca = _q.text.trim().toLowerCase();
    return [
      for (final c in classi)
        if ('${c['codice']} ${c['nome']} ${c['classe_ifc'] ?? ''} ${c['codice_categoria'] ?? ''}'.toLowerCase().contains(cerca)) c,
    ];
  }

  List<Widget> _albero(List<Riga> classi) {
    final cerca = _q.text.trim().toLowerCase();
    Widget voce(Riga c, int livello, bool conFiglie) {
      final codice = '${c['codice']}';
      final colore = int.tryParse(testoDi(c['colore']).replaceFirst('#', ''), radix: 16);
      final chiusa = _chiuse.contains(codice);
      return ListTile(
        key: ValueKey('ontologia-$codice'),
        dense: true,
        selected: '${c['id']}' == _scelta,
        selectedTileColor: Theme.of(context).colorScheme.primaryContainer,
        contentPadding: EdgeInsets.only(left: 8 + 16.0 * livello, right: 12),
        leading: Row(mainAxisSize: MainAxisSize.min, children: [
          if (conFiglie)
            IconButton(
              tooltip: chiusa ? 'Apri $codice' : 'Chiudi $codice',
              icon: Icon(chiusa ? Icons.chevron_right : Icons.expand_more, size: 20),
              onPressed: () => setState(() => chiusa ? _chiuse.remove(codice) : _chiuse.add(codice)),
            )
          else
            const SizedBox(width: 40),
          Icon(Icons.circle, size: 12, color: colore == null ? Theme.of(context).colorScheme.outlineVariant : Color(0xFF000000 | colore)),
        ]),
        title: Text('$codice – ${c['nome']}'),
        subtitle: testoDi(c['classe_ifc_effettiva']).isEmpty ? const Text('senza classe IFC') : Text(testoDi(c['classe_ifc_effettiva'])),
        onTap: () => setState(() => _scelta = '${c['id']}'),
      );
    }

    if (cerca.isNotEmpty) {
      return [
        for (final c in _trovate(classi)) voce(c, 0, false),
      ];
    }
    final figlie = <String?, List<Riga>>{};
    for (final c in classi) {
      figlie.putIfAbsent(c['padre'] as String?, () => []).add(c);
    }
    List<Widget> ramo(String? padre, int livello) => [
          for (final c in figlie[padre] ?? const <Riga>[]) ...[
            voce(c, livello, figlie.containsKey(c['codice'])),
            if (!_chiuse.contains(c['codice'])) ...ramo('${c['codice']}', livello + 1),
          ],
        ];
    return ramo(null, 0);
  }

  List<Widget> _dettaglio(Riga c, List<Riga> classi, List<Riga> relazioni, List<Riga> tipi) {
    final tema = Theme.of(context);
    String regole(Riga p) {
      final v = oggettoDi(p['valori']);
      return [
        [testoDi(p['tipo']), testoDi(p['unita'])].where((x) => x.isNotEmpty).join(' '),
        if (p['obbligatoria'] == true) 'obbligatoria',
        if (vociDi(v['ammessi']).isNotEmpty) 'fra ${vociDi(v['ammessi']).join(', ')}',
        if (v['minimo'] != null) 'minimo ${v['minimo']}',
        if (v['massimo'] != null) 'massimo ${v['massimo']}',
        if (v['modello'] != null) 'modello ${v['modello']}',
      ].join(' · ');
    }

    final mie = [for (final r in relazioni) if (r['da'] == c['codice'] || r['a'] == c['codice']) r];
    String leggi(Riga r) {
      if (r['da'] == c['codice']) return '${r['nome']} ${r['a']}';
      final inverso = tipi.where((t) => t['tipo'] == r['tipo']).firstOrNull?['inverso'];
      return inverso == null ? '${r['da']} ${r['nome']} ${r['a']}' : '$inverso ${r['da']}';
    }

    return [
      Text('${c['codice']} – ${c['nome']}', style: tema.textTheme.titleMedium),
      const SizedBox(height: 4),
      if (testoDi(c['descrizione']).isNotEmpty) Text(testoDi(c['descrizione'])),
      Text([
        testoDi(c['classe_ifc_effettiva']).isEmpty
            ? 'Senza classe IFC: il controllo dei modelli la riconosce solo dalla categoria'
            : '${c['classe_ifc_effettiva']}${testoDi(c['tipo_predefinito_effettivo']).isEmpty ? '' : ' / ${c['tipo_predefinito_effettivo']}'}'
                '${testoDi(c['classe_ifc']).isEmpty ? ' (dalla classe padre)' : ''}',
        if (testoDi(c['codice_categoria']).isNotEmpty) 'categoria ${c['codice_categoria']}',
      ].join(' · ')),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, children: [
        AzioneModifica(
          child: OutlinedButton.icon(
              onPressed: () => _classe(classi, c: c), icon: const Icon(Icons.edit_outlined), label: const Text('Modifica')),
        ),
        AzioneModifica(
          child: OutlinedButton.icon(
              onPressed: () => _classe(classi, padreId: '${c['id']}'), icon: const Icon(Icons.add), label: const Text('Classe figlia')),
        ),
        AzioneModifica(
          child: TextButton.icon(
              onPressed: () => _togli('classi-ente/${c['id']}', 'la classe ${c['codice']}'),
              icon: const IconaElimina(), label: const Text('Elimina')),
        ),
      ]),
      const Divider(height: 24),
      Text('Proprietà attese', style: tema.textTheme.titleSmall),
      for (final p in elencoDi(c['proprieta']))
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          title: Text('${p['pset']}.${p['nome']}'),
          subtitle: Text(regole(p)),
          trailing: AzioneModifica(
            child: Row(mainAxisSize: MainAxisSize.min, children: [
              IconButton(tooltip: 'Modifica ${p['nome']}', icon: const Icon(Icons.edit_outlined, size: 20),
                  onPressed: () => _proprieta(c, p: p)),
              IconButton(tooltip: 'Elimina ${p['nome']}', icon: const IconaElimina(size: 20),
                  onPressed: () => _togli('proprieta/${p['id']}', 'la proprietà ${p['nome']}')),
            ]),
          ),
        ),
      for (final p in elencoDi(c['ereditate']))
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          title: Text('${p['pset']}.${p['nome']}'),
          subtitle: Text('${regole(p)} · ereditata da ${p['da']}'),
        ),
      Align(
        alignment: Alignment.centerLeft,
        child: AzioneModifica(
          child: TextButton.icon(
            key: const ValueKey('proprieta-aggiungi'),
            onPressed: () => _proprieta(c), icon: const Icon(Icons.add), label: const Text('Aggiungi proprietà')),
        ),
      ),
      const Divider(height: 24),
      Text('Relazioni', style: tema.textTheme.titleSmall),
      for (final r in mie)
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          title: Text(leggi(r)),
          trailing: AzioneModifica(
            child: IconButton(tooltip: 'Elimina la relazione', icon: const IconaElimina(size: 20),
                onPressed: () => _togli('relazioni/${r['id']}', 'la relazione')),
          ),
        ),
      Align(
        alignment: Alignment.centerLeft,
        child: AzioneModifica(
          child: TextButton.icon(
            onPressed: () => _relazione(c, classi, tipi), icon: const Icon(Icons.add), label: const Text('Aggiungi relazione')),
        ),
      ),
    ];
  }
}
