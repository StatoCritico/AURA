import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'consegna.dart' show percorsoConsegna;
import 'stato_bim.dart';

/// Come si scrive un titolo in un campo: minuscolo, senza spazi né accenti.
String campoDaTitolo(String titolo) {
  const da = 'àáèéìíòóùú', a = 'aaeeiioouu';
  final b = StringBuffer();
  for (final c in titolo.toLowerCase().split('')) {
    final i = da.indexOf(c);
    b.write(i >= 0 ? a[i] : (RegExp('[a-z0-9]').hasMatch(c) ? c : '_'));
  }
  final t = b.toString().replaceAll(RegExp('_+'), '_').replaceAll(RegExp(r'^[_0-9]+|_+$'), '');
  return t.isEmpty ? 'campo' : (t.length > 40 ? t.substring(0, 40) : t);
}

/// BIM → Consegna as built → Colonne e documenti: da quale proprietà del modello viene ogni colonna, quali classi sono asset e quali
/// documenti si aspettano. Vale per tutto l'ente e per le estrazioni da qui in avanti.
class ColonneConsegna extends StatefulWidget {
  const ColonneConsegna({super.key});

  @override
  State<ColonneConsegna> createState() => _ColonneConsegnaState();
}

class _ColonneConsegnaState extends State<ColonneConsegna> {
  Riga? _dati;
  Object? _errore;
  String _tipo = 'asset';
  late Riga _config;
  bool _cambiata = false, _occupato = false;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      final r = oggettoDi(await apiDi(context).get('$percorsoConsegna/config'));
      if (mounted) _prendi(r);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _prendi(Riga r) => setState(() {
        _dati = r;
        _errore = null;
        _config = _copia(oggettoDi(r['config']));
        _cambiata = false;
      });

  static Riga _copia(Riga c) => {
        for (final t in ['locali', 'asset', 'documenti']) t: elencoDi(c[t]),
        'classi_asset': [for (final x in vociDi(c['classi_asset'])) '$x'],
      };

  void _cambia(VoidCallback f) => setState(() {
        f();
        _cambiata = true;
      });

  Future<void> _salva() async {
    setState(() => _occupato = true);
    try {
      final r = oggettoDi(await apiDi(context).put('$percorsoConsegna/config', {'config': _config, 'versione': _dati!['versione']}));
      if (!mounted) return;
      _prendi(r);
      mostraMessaggio(context, 'Salvato: vale dal prossimo «Controlla ed estrai»');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  List<Riga> get _colonne => _config[_tipo] as List<Riga>;

  String _nomeFonte(String f) {
    final noti = {...oggettoDi(_dati!['speciali']), ...oggettoDi(_dati!['semplici'])};
    if (noti[f] case final n?) return '$n';
    return f.startsWith('pset.') ? f.substring(5) : f.startsWith('quantita.') ? 'quantità ${f.substring(9)}' : f;
  }

  /// Le proprietà fra cui scegliere: quelle generali e quelle che ci sono davvero nei modelli as built della sede scelta.
  Future<List<Riga>> _proprieta() async {
    final api = apiDi(context);
    final sede = context.read<StatoBim>().sedeId;
    final voci = <String, String>{
      for (final gruppo in ['speciali', 'semplici']) for (final e in oggettoDi(_dati![gruppo]).entries) if (_tipo == 'asset' || e.key != '@locale') e.key: '${e.value}',
    };
    if (sede != null) {
      final modelli = elencoDi((await api.get('$percorsoConsegna/modelli', query: {'sede_id': sede}) as Map)['modelli']);
      for (final m in modelli.take(6)) {
        final campi = oggettoDi(await api.get('$percorsoBim/versioni/${elencoDi(m['versioni']).first['id']}/campi'));
        for (final p in oggettoDi(campi['pset']).entries) {
          for (final n in vociDi(p.value)) {
            voci.putIfAbsent('pset.${p.key}.$n', () => 'Proprietà di ${m['titolo']}');
          }
        }
        for (final q in vociDi(campi['quantita'])) {
          voci.putIfAbsent('quantita.$q', () => 'Quantità di ${m['titolo']}');
        }
      }
    }
    return [for (final e in voci.entries) {'fonte': e.key, 'nota': e.value}];
  }

  Future<String?> _scegliFonte(BuildContext context) async {
    late final List<Riga> tutte;
    try {
      tutte = await _proprieta();
    } catch (e) {
      if (context.mounted) mostraErrore(context, e);
      return null;
    }
    if (!context.mounted) return null;
    final scelta = await cercaVoce(
      context,
      titolo: 'Scegli la proprietà',
      suggerimento: 'Una parte del nome, o pset.Insieme.Proprietà',
      cerca: (q) async {
        final parole = q.toLowerCase().split(RegExp(r'\s+')).where((p) => p.isNotEmpty);
        return [
          // si può scrivere anche una proprietà che nei modelli di adesso non c'è
          if (RegExp(r'^(pset\.[^.]+\.|quantita\.).+').hasMatch(q) && !tutte.any((v) => v['fonte'] == q)) {'fonte': q, 'nota': 'Come scritta: nei modelli della sede scelta non c\'è'},
          for (final v in tutte) if (parole.every('${v['fonte']} ${v['nota']}'.toLowerCase().contains)) v,
        ].take(200).toList();
      },
      testo: (v) => (_nomeFonte('${v['fonte']}'), '${v['nota']}'),
    );
    return scelta?['fonte'] as String?;
  }

  Future<void> _colonna([Riga? prima]) async {
    final titolo = TextEditingController(text: testoDi(prima?['titolo']));
    final fonti = [for (final f in vociDi(prima?['fonti'])) '$f'];
    var obbligatorio = prima?['obbligatorio'] == true, esporta = prima?['esporta'] != false;
    final predefinita = prima != null && oggettoDi(oggettoDi(_dati!['campi'])[_tipo]).containsKey(prima['campo']);
    Riga? nuova;
    await apriModulo(
      context,
      titolo: prima == null ? 'Nuova colonna' : 'Colonna «${prima['titolo']}»',
      etichettaSalva: 'Fatto',
      contenuto: (context, aggiorna) => LiberaAllaFine([titolo],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(key: const ValueKey('colonna-titolo'), controller: titolo, decoration: const InputDecoration(labelText: 'Titolo nel foglio', isDense: true)),
            const SizedBox(height: 12),
            Text('Da quale proprietà del modello', style: Theme.of(context).textTheme.titleSmall),
            const Text('Si prova dalla prima: vale quella che nel modello ha un valore.'),
            if (fonti.isEmpty) const Padding(padding: EdgeInsets.symmetric(vertical: 8), child: Text('Nessuna: la colonna resta vuota.')),
            for (final (i, f) in fonti.indexed)
              ListTile(
                key: ValueKey('fonte-$f'),
                dense: true,
                contentPadding: EdgeInsets.zero,
                leading: Text('${i + 1}.'),
                title: Text(_nomeFonte(f)),
                trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                  if (i > 0)
                    IconButton(
                      tooltip: 'Prima',
                      icon: const Icon(Icons.arrow_upward, size: 18),
                      onPressed: () => aggiorna(() => fonti.insert(i - 1, fonti.removeAt(i))),
                    ),
                  IconButton(tooltip: 'Togli', icon: const Icon(Icons.close, size: 18), onPressed: () => aggiorna(() => fonti.removeAt(i))),
                ]),
              ),
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                key: const ValueKey('colonna-fonte'),
                onPressed: () async {
                  final f = await _scegliFonte(context);
                  if (f != null && !fonti.contains(f)) aggiorna(() => fonti.add(f));
                },
                icon: const Icon(Icons.add),
                label: const Text('Aggiungi una proprietà'),
              ),
            ),
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              value: obbligatorio,
              title: const Text('Obbligatoria: il controllo dice quante righe non ce l\'hanno'),
              onChanged: (v) => aggiorna(() => obbligatorio = v ?? false),
            ),
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              value: esporta,
              title: const Text('Va nel foglio per il gestionale'),
              onChanged: (v) => aggiorna(() => esporta = v ?? true),
            ),
          ])),
      azioni: prima == null || prima['campo'] == 'codice'
          ? null
          : (c) => [
                TextButton(
                  onPressed: () {
                    Navigator.pop(c, false);
                    _cambia(() => _colonne.removeWhere((x) => x['campo'] == prima['campo']));
                  },
                  child: Text(predefinita ? 'Togli la colonna' : 'Elimina la colonna'),
                ),
              ],
      salva: () async {
        final t = titolo.text.trim();
        if (t.isEmpty) throw 'Scrivi il titolo della colonna.';
        if (_colonne.any((c) => c['campo'] != prima?['campo'] && '${c['titolo']}'.toLowerCase() == t.toLowerCase())) throw 'C\'è già una colonna «$t».';
        var campo = prima?['campo'] as String? ?? campoDaTitolo(t);
        if (prima == null) {
          final base = campo.length > 36 ? campo.substring(0, 36) : campo;
          for (var n = 2; _colonne.any((c) => c['campo'] == campo); n++) {
            campo = '${base}_$n';
          }
        }
        nuova = {'campo': campo, 'titolo': t, 'fonti': fonti, 'obbligatorio': obbligatorio, 'esporta': esporta};
      },
    );
    if (nuova == null || !mounted) return;
    _cambia(() {
      final i = _colonne.indexWhere((c) => c['campo'] == nuova!['campo']);
      i < 0 ? _colonne.add(nuova!) : _colonne[i] = nuova!;
    });
  }

  Future<void> _documento([Riga? prima]) async {
    final documenti = _config['documenti'] as List<Riga>;
    final nome = TextEditingController(text: testoDi(prima?['nome']));
    final classi = TextEditingController(text: vociDi(prima?['classi']).join(', '));
    var obbligatorio = prima == null || prima['obbligatorio'] == true;
    Riga? nuovo;
    await apriModulo(
      context,
      titolo: prima == null ? 'Nuovo documento atteso' : testoDi(prima['nome']),
      etichettaSalva: 'Fatto',
      contenuto: (context, aggiorna) => LiberaAllaFine([nome, classi],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(key: const ValueKey('atteso-nome'), controller: nome, decoration: const InputDecoration(labelText: 'Documento', isDense: true)),
            const SizedBox(height: 12),
            TextField(
              controller: classi,
              decoration: const InputDecoration(labelText: 'Per quali classi IFC', helperText: 'Separate da virgola, per esempio IfcBoiler, IfcPump. Vuoto: tutti gli asset', isDense: true),
            ),
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              value: obbligatorio,
              title: const Text('Obbligatorio'),
              onChanged: (v) => aggiorna(() => obbligatorio = v ?? false),
            ),
          ])),
      azioni: prima == null
          ? null
          : (c) => [
                TextButton(
                  onPressed: () {
                    Navigator.pop(c, false);
                    _cambia(() => documenti.removeWhere((x) => x['chiave'] == prima['chiave']));
                  },
                  child: const Text('Togli'),
                ),
              ],
      salva: () async {
        final n = nome.text.trim();
        if (n.isEmpty) throw 'Scrivi il nome del documento.';
        var chiave = prima?['chiave'] as String? ?? campoDaTitolo(n);
        if (prima == null) {
          final base = chiave.length > 36 ? chiave.substring(0, 36) : chiave;
          for (var i = 2; chiave == 'altro' || documenti.any((d) => d['chiave'] == chiave); i++) {
            chiave = '${base}_$i';
          }
        }
        nuovo = {'chiave': chiave, 'nome': n, 'obbligatorio': obbligatorio, 'classi': _classi(classi.text)};
      },
    );
    if (nuovo == null || !mounted) return;
    _cambia(() {
      final i = documenti.indexWhere((d) => d['chiave'] == nuovo!['chiave']);
      i < 0 ? documenti.add(nuovo!) : documenti[i] = nuovo!;
    });
  }

  static List<String> _classi(String t) => [for (final c in t.split(RegExp(r'[,;\s]+'))) if (c.isNotEmpty) c];

  Future<void> _classiAsset() async {
    final testo = TextEditingController(text: (_config['classi_asset'] as List).join(', '));
    List<String>? nuove;
    await apriModulo(
      context,
      titolo: 'Classi degli asset',
      etichettaSalva: 'Fatto',
      contenuto: (context, _) => LiberaAllaFine([testo],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Ogni classe comprende quelle più precise: IfcFlowMovingDevice prende pompe e ventilatori. Con le classi di partenza tubi, canali, cavi e raccordi restano fuori.'),
            const SizedBox(height: 12),
            TextField(controller: testo, minLines: 3, maxLines: 10, decoration: const InputDecoration(labelText: 'Classi IFC, separate da virgola')),
          ])),
      salva: () async {
        nuove = _classi(testo.text);
        if (nuove!.isEmpty) throw 'Scrivi almeno una classe.';
      },
    );
    if (nuove != null && mounted) _cambia(() => _config['classi_asset'] = nuove!);
  }

  @override
  Widget build(BuildContext context) {
    if (_errore != null) {
      return RiquadroAvviso(icona: Icons.error_outline, errore: true, titolo: 'Colonne non disponibili', righe: ['$_errore'], azioni: [
        FilledButton(onPressed: _leggi, child: const Text('Riprova')),
      ]);
    }
    if (_dati == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final tema = Theme.of(context);
    final documenti = _config['documenti'] as List<Riga>;
    return Column(children: [
      Expanded(
        child: ListView(padding: const EdgeInsets.all(12), children: [
          const Text('Da quale proprietà del modello viene ogni dato. Vale per tutto l\'ente, dal prossimo «Controlla ed estrai»: le consegne già fatte non cambiano.'),
          if (_dati!['formati_codici'] != true)
            const Padding(
              padding: EdgeInsets.only(top: 8),
              child: Text('I formati dei codici non sono configurati (Verifica progetto → Codici → Formati): per ora il codice è il nome del locale e il Tag dell\'asset.'),
            ),
          const SizedBox(height: 12),
          Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            SegmentedButton<String>(
              key: const ValueKey('colonne-tipo'),
              showSelectedIcon: false,
              segments: const [ButtonSegment(value: 'locali', label: Text('Locali')), ButtonSegment(value: 'asset', label: Text('Asset'))],
              selected: {_tipo},
              onSelectionChanged: (s) => setState(() => _tipo = s.first),
            ),
            AzioneModifica(
              child: OutlinedButton.icon(key: const ValueKey('colonna-nuova'), onPressed: _colonna, icon: const Icon(Icons.add), label: const Text('Colonna')),
            ),
            ScaricaTabella.mappe(titolo: 'Colonne ${_tipo == 'locali' ? 'dei locali' : 'degli asset'}', compatto: true, elenco: _colonne, colonne: {
              'Titolo': 'titolo',
              'Proprietà del modello': (c) => [for (final f in vociDi(c['fonti'])) _nomeFonte('$f')].join('; '),
              'Obbligatoria': 'obbligatorio',
              'Nel foglio': 'esporta',
            }),
          ]),
          const SizedBox(height: 8),
          Card(
            child: Column(children: [
              for (final (i, c) in _colonne.indexed)
                ListTile(
                  key: ValueKey('colonna-${c['campo']}'),
                  dense: true,
                  title: Text('${c['titolo']}${c['obbligatorio'] == true ? ' *' : ''}${c['esporta'] == false ? ' (non va nel foglio)' : ''}'),
                  subtitle: Text(vociDi(c['fonti']).isEmpty ? 'nessuna proprietà: resta vuota' : [for (final f in vociDi(c['fonti'])) _nomeFonte('$f')].join(', altrimenti ')),
                  onTap: soloConsultazione(context) ? null : () => _colonna(c),
                  trailing: i == 0
                      ? null
                      : AzioneModifica(
                          child: IconButton(
                            tooltip: 'Sposta «${c['titolo']}» prima',
                            icon: const Icon(Icons.arrow_upward, size: 18),
                            onPressed: () => _cambia(() => _colonne.insert(i - 1, _colonne.removeAt(i))),
                          ),
                        ),
                ),
            ]),
          ),
          Text('* obbligatoria', style: tema.textTheme.bodySmall),
          if (_tipo == 'asset') ...[
            const SizedBox(height: 16),
            Row(children: [
              Expanded(child: Text('Quali elementi sono asset', style: tema.textTheme.titleSmall)),
              AzioneModifica(child: TextButton(key: const ValueKey('colonne-classi'), onPressed: _classiAsset, child: const Text('Cambia'))),
            ]),
            Text((_config['classi_asset'] as List).join(', ')),
          ],
          const SizedBox(height: 16),
          Row(children: [
            Expanded(child: Text('Documenti attesi per gli asset', style: tema.textTheme.titleSmall)),
            AzioneModifica(
              child: TextButton.icon(key: const ValueKey('atteso-nuovo'), onPressed: _documento, icon: const Icon(Icons.add), label: const Text('Documento')),
            ),
          ]),
          if (documenti.isEmpty) const Text('Nessuno: il controllo non dice quali documenti mancano.'),
          for (final d in documenti)
            ListTile(
              key: ValueKey('atteso-${d['chiave']}'),
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.description_outlined),
              title: Text('${d['nome']}${d['obbligatorio'] == true ? '' : ' (facoltativo)'}'),
              subtitle: Text(vociDi(d['classi']).isEmpty ? 'per tutti gli asset' : 'per ${vociDi(d['classi']).join(', ')}'),
              onTap: soloConsultazione(context) ? null : () => _documento(d),
            ),
        ]),
      ),
      if (_cambiata)
        Material(
          elevation: 4,
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Wrap(alignment: WrapAlignment.end, spacing: 8, runSpacing: 8, children: [
              TextButton(onPressed: _occupato ? null : () => _prendi(_dati!), child: const Text('Annulla')),
              FilledButton(key: const ValueKey('colonne-salva'), onPressed: _occupato ? null : _salva, child: Text(_occupato ? 'Attendi…' : 'Salva per tutto l\'ente')),
            ]),
          ),
        ),
    ]);
  }
}
