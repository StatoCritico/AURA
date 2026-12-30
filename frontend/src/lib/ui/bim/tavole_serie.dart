import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'approvazioni.dart';
import 'comuni_bim.dart';
import 'modulo_modello.dart';
import 'sedi.dart';
import 'segnalazione_nuova.dart' show CampoData;
import 'stato_bim.dart';
import 'tavole_comuni.dart';
import 'tavole_genera.dart';
import 'tavole_revisioni.dart';
import 'vista_bim.dart';
import 'visualizzatore.dart';

/// Tavole → Serie: le serie della sede (o di tutte), le tavole di una serie con le miniature, l'editor del foglio.
class SerieTavole extends StatefulWidget {
  const SerieTavole({super.key, this.controllo});

  /// Per le prove: collegamento con l'editor.
  final ControlloVistaBim? controllo;

  @override
  State<SerieTavole> createState() => _SerieTavoleState();
}

class _SerieTavoleState extends State<SerieTavole> {
  Future<List<Riga>>? _serie;
  String? _sede;
  bool _tutte = false;
  Riga? _aperta;
  Riga? _tavola;

  /// La serie arrivata da un avviso: si apre con la sua approvazione.
  String? _daApprovare;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (_serie == null || sede != _sede) {
      _sede = sede;
      if (_aperta != null && '${_aperta!['sede_id']}' != sede) _aperta = _tavola = null;
      _carica();
    }
    // da un'e-mail: «serie:<id>»
    if (context.read<StatoBim>().prendiDaAprire('approvazione-serie') case final oggetto?) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _daAvviso(oggetto.substring(6));
      });
    }
  }

  /// La serie di un avviso, con la sua approvazione sopra.
  Future<void> _daAvviso(String id) async {
    try {
      final s = oggettoDi(await apiDi(context).get('$percorsoTavole/serie/$id'));
      if (!mounted) return;
      setState(() {
        _tavola = null;
        _aperta = s;
        _daApprovare = id;
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _carica() {
    if (!mounted) return;
    setState(() {
      _serie = apiDi(context)
          .get('$percorsoTavole/serie', query: {if (!_tutte && _sede != null) 'sede_id': _sede!})
          .then((r) => elencoDi(r));
    });
  }

  Future<void> _nuova() async {
    final sede = context.read<StatoBim>().sede;
    if (sede == null) return mostraMessaggio(context, 'Scegliere prima la sede.');
    final s = await apriModuloSerie(context, sedeId: sede['id']);
    if (s != null) {
      _carica();
      if (mounted) setState(() => _aperta = s);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_tavola != null) {
      return EditorTavola(
        key: ValueKey('editor-${_tavola!['id']}'),
        tavola: _tavola!,
        controllo: widget.controllo,
        chiudi: () => setState(() => _tavola = null),
      );
    }
    if (_aperta != null) {
      return DettaglioSerie(
        key: ValueKey('serie-${_aperta!['id']}'),
        serie: _aperta!,
        approvazione: _daApprovare == '${_aperta!['id']}',
        chiudi: () {
          setState(() {
            _aperta = null;
            _daApprovare = null;
          });
          _carica();
        },
        apri: (s) => setState(() => _aperta = s),
        apriTavola: (t) => setState(() {
          _tavola = t;
          _daApprovare = null; // tornando dal foglio il dialogo non si riapre
        }),
      );
    }
    if (_sede == null && !_tutte) {
      return Column(children: [
        Align(alignment: Alignment.centerRight, child: _interruttore()),
        const Expanded(child: ServeLaSede(perche: 'Le serie di tavole sono raccolte per sede.')),
      ]);
    }
    return Caricamento<List<Riga>>(
      future: _serie!,
      riprova: _carica,
      builder: (context, serie) => ListView(padding: const EdgeInsets.fromLTRB(12, 8, 12, 16), children: [
        Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          azioneTavole(chiave: 'serie-nuova', icona: Icons.add, testo: 'Nuova serie', su: _nuova, principale: true),
          _interruttore(),
          ScaricaTabella.mappe(titolo: 'Serie di tavole', elenco: serie, colonne: const {
            'Sede': 'sede', 'Codice': 'codice', 'Titolo': 'titolo', 'Disciplina': 'disciplina', 'Contratto': 'contratto', 'Tavole': 'tavole',
            'Stato': 'stato_nome', 'Creata il': 'creato_il',
          }),
        ]),
        const SizedBox(height: 8),
        if (serie.isEmpty)
          const RiquadroAvviso(
            icona: Icons.architecture,
            titolo: 'Ancora nessuna serie',
            righe: ['Una serie raccoglie le tavole di un progetto, con lo stesso cartiglio e la stessa numerazione. '
                'Si può riempire in un colpo dai modelli: piante, prospetti e sezioni.'],
          ),
        for (final s in serie)
          Card(
            child: ListTile(
              key: ValueKey('apri-serie-${s['id']}'),
              leading: Icon(iconaDisciplina(s['disciplina'])),
              title: Text([testoDi(s['codice']), testoDi(s['titolo'])].where((x) => x.isNotEmpty).join(' – ')),
              subtitle: Text([
                if (_tutte) testoDi(s['sede']),
                conta(s['tavole'], 'tavola', 'tavole'),
                testoDi(s['contratto']),
              ].where((x) => x.isNotEmpty).join(' · ')),
              trailing: EtichettaApprovazione(s['stato']),
              onTap: () => setState(() => _aperta = s),
            ),
          ),
      ]),
    );
  }

  Widget _interruttore() => FilterChip(
        key: const ValueKey('serie-tutte-sedi'),
        label: const Text('Tutte le sedi'),
        selected: _tutte,
        onSelected: (v) {
          _tutte = v;
          _carica();
        },
      );
}

/// Crea o modifica una serie. Restituisce la serie salvata.
Future<Riga?> apriModuloSerie(BuildContext context, {required Object? sedeId, Riga? serie}) async {
  final api = apiDi(context);
  final d = <String, Object?>{
    'titolo': testoDi(serie?['titolo']), 'codice': testoDi(serie?['codice']), 'disciplina': serie?['disciplina'] ?? 'architettonico',
    'contratto_id': serie?['contratto_id'], 'cartiglio_id': serie?['cartiglio_id'], 'indici': serie?['indici'] ?? 'numeri', 'note': testoDi(serie?['note']),
  };
  final campi = {for (final e in oggettoDi(serie?['campi']).entries) e.key: testoDi(e.value)};
  var contratto = testoDi(serie?['contratto']);
  Map<String, String>? cartigli;
  try {
    final c = elencoDi(await api.get('$percorsoTavole/cartigli'));
    cartigli = {for (final x in c) '${x['id']}': testoDi(x['nome'])};
    if (serie == null) d['cartiglio_id'] = c.where((x) => x['predefinito'] == true).firstOrNull?['id'] ?? 'aura';
  } catch (_) {
    cartigli = {'aura': 'Cartiglio di AURA'}; // si può scegliere dopo
  }
  if (!context.mounted) return null;
  Riga? salvata;
  Widget testo(String etichetta, String iniziale, ValueChanged<String> su, {int massimo = 255, String? chiave, int righe = 1}) => TextFormField(
        key: chiave == null ? null : ValueKey(chiave),
        initialValue: iniziale,
        maxLength: massimo,
        maxLines: righe,
        decoration: InputDecoration(labelText: etichetta, isDense: true, counterText: ''),
        onChanged: su,
      );
  await apriModulo(
    context,
    titolo: serie == null ? 'Nuova serie di tavole' : 'Modifica la serie',
    contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      testo('Titolo', d['titolo']! as String, (v) => d['titolo'] = v, chiave: 'serie-titolo'),
      const SizedBox(height: 12),
      Wrap(spacing: 12, runSpacing: 12, children: [
        SizedBox(width: 160, child: testo('Codice (es. PE-ARCH)', d['codice']! as String, (v) => d['codice'] = v, massimo: 40)),
        SceltaBim(etichetta: 'Disciplina', valore: d['disciplina']! as String, voci: disciplineBim, larghezza: 200, onCambia: (v) => d['disciplina'] = v),
        SceltaBim(
          etichetta: 'Indici delle revisioni',
          valore: d['indici']! as String,
          voci: const {'numeri': '00, 01, 02…', 'lettere': 'A, B, C…'},
          larghezza: 180,
          onCambia: (v) => d['indici'] = v,
        ),
      ]),
      const SizedBox(height: 12),
      Row(children: [
        Expanded(child: Text(contratto.isEmpty ? 'Nessun contratto collegato' : 'Contratto: $contratto')),
        TextButton(
          onPressed: () async {
            final c = await scegliContratto(context);
            if (c != null) {
              aggiorna(() {
                d['contratto_id'] = c['id'];
                contratto = testoContratto(c).$1;
              });
            }
          },
          child: Text(contratto.isEmpty ? 'Collega' : 'Cambia'),
        ),
        if (contratto.isNotEmpty)
          IconButton(
            tooltip: 'Scollega il contratto',
            icon: const Icon(Icons.link_off),
            onPressed: () => aggiorna(() {
              d['contratto_id'] = null;
              contratto = '';
            }),
          ),
      ]),
      const Text('Dal contratto il cartiglio prende oggetto, CIG e CUP.'),
      const SizedBox(height: 12),
      SceltaBim(etichetta: 'Cartiglio delle tavole nuove', valore: '${d['cartiglio_id'] ?? 'aura'}', voci: cartigli!, onCambia: (v) => d['cartiglio_id'] = v),
      const SizedBox(height: 12),
      for (final (k, e) in const [('progettista', 'Progettista'), ('disegnatore', 'Disegnatore'), ('verificatore', 'Verificatore'), ('approvato_da', 'Approvato da')])
        Padding(padding: const EdgeInsets.only(bottom: 12), child: testo(e, campi[k] ?? '', (v) => campi[k] = v)),
      testo('Note', d['note']! as String, (v) => d['note'] = v, massimo: 5000, righe: 3),
    ]),
    salva: () async {
      if (testoDi(d['titolo']).isEmpty) throw 'Il titolo è obbligatorio.';
      final corpo = {
        ...d,
        'codice': testoDi(d['codice']).isEmpty ? null : testoDi(d['codice']),
        'note': testoDi(d['note']).isEmpty ? null : testoDi(d['note']),
        'campi': {for (final e in campi.entries) if (e.value.trim().isNotEmpty) e.key: e.value.trim()},
      };
      salvata = oggettoDi(serie == null
          ? await api.post('$percorsoTavole/serie', {...corpo, 'sede_id': sedeId})
          : await api.patch('$percorsoTavole/serie/${serie['id']}', corpo));
    },
  );
  return salvata;
}

/// Una serie: le sue tavole con le miniature, e tutto ciò che ci si fa.
class DettaglioSerie extends StatefulWidget {
  const DettaglioSerie({super.key, required this.serie, required this.chiudi, required this.apri, required this.apriTavola, this.approvazione = false});

  final Riga serie;
  final VoidCallback chiudi;
  final ValueChanged<Riga> apri;
  final ValueChanged<Riga> apriTavola;

  /// Si arriva da un avviso di approvazione: si apre subito il suo dialogo.
  final bool approvazione;

  @override
  State<DettaglioSerie> createState() => _DettaglioSerieState();
}

class _DettaglioSerieState extends State<DettaglioSerie> {
  late Riga _serie = widget.serie;
  late Future<List<Riga>> _tavole = _leggi();
  final Set<String> _scelte = {};

  @override
  void initState() {
    super.initState();
    if (widget.approvazione) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _approvazione();
      });
    }
  }

  String get _id => '${_serie['id']}';
  ApiClient get _api => apiDi(context);

  Future<List<Riga>> _leggi() async {
    final api = apiDi(context);
    final tavole = elencoDi(await api.get('$percorsoTavole/serie/${widget.serie['id']}/tavole'));
    final prima = _serie['stato'];
    // un cambio delle tavole toglie l'approvazione: l'etichetta segue e si dice perché
    final ora = tavole.isEmpty ? prima : tavole.first['stato'];
    if (ora != null && ora != prima && mounted) {
      setState(() => _serie = {..._serie, 'stato': ora, 'stato_nome': statiApprovazione[ora]});
      if (siPerdeCambiando(prima) && ora == 'in_lavorazione') {
        mostraMessaggio(context, 'La serie è cambiata: non è più «${statiApprovazione[prima]}» e va rimandata in verifica');
      }
    }
    return tavole;
  }

  void _carica() {
    if (mounted) {
      setState(() {
        _tavole = _leggi();
      });
    }
  }

  /// Un'azione sull'API: poi si rilegge, e l'errore si dice.
  Future<void> _fai(Future<void> Function() f, [String? fatto]) async {
    try {
      await f();
      if (mounted && fatto != null) mostraMessaggio(context, fatto);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    _carica();
  }

  Future<void> _nuovaTavola() async {
    var titolo = '', numero = '', formato = 'A3';
    Riga? nata;
    await apriModulo(
      context,
      titolo: 'Nuova tavola',
      etichettaSalva: 'Crea',
      larghezza: 420,
      contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        TextFormField(
          key: const ValueKey('tavola-titolo'),
          autofocus: true,
          maxLength: 255,
          decoration: const InputDecoration(labelText: 'Titolo', isDense: true, counterText: ''),
          onChanged: (v) => titolo = v,
        ),
        const SizedBox(height: 12),
        TextFormField(
          maxLength: 40,
          decoration: const InputDecoration(labelText: 'Numero (vuoto: il successivo)', isDense: true, counterText: ''),
          onChanged: (v) => numero = v,
        ),
        const SizedBox(height: 12),
        SceltaBim(etichetta: 'Formato', valore: formato, voci: formatiCarta, onCambia: (v) => aggiorna(() => formato = v ?? formato)),
      ]),
      salva: () async {
        if (titolo.trim().isEmpty) throw 'Il titolo è obbligatorio.';
        nata = oggettoDi(await _api.post('$percorsoTavole/serie/$_id/tavole', {
          'titolo': titolo.trim(), if (numero.trim().isNotEmpty) 'numero': numero.trim(), 'formato': formato,
        }));
      },
    );
    if (nata != null && mounted) widget.apriTavola(nata!);
  }

  Future<void> _rinomina(Riga t) async {
    var titolo = testoDi(t['titolo']), numero = testoDi(t['numero']);
    final ok = await apriModulo(
      context,
      titolo: 'Numero e titolo',
      larghezza: 420,
      contenuto: (_, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        TextFormField(initialValue: numero, maxLength: 40, decoration: const InputDecoration(labelText: 'Numero', counterText: ''), onChanged: (v) => numero = v),
        const SizedBox(height: 12),
        TextFormField(initialValue: titolo, maxLength: 255, decoration: const InputDecoration(labelText: 'Titolo', counterText: ''), onChanged: (v) => titolo = v),
      ]),
      salva: () => _api.patch('$percorsoTavole/${t['id']}', {'titolo': titolo, 'numero': numero, 'aggiornato_il': t['aggiornato_il']}),
    );
    if (ok) _carica();
  }

  Future<void> _sposta(List<Riga> tavole, int da, int a) async {
    final ids = [for (final t in tavole) '${t['id']}'];
    ids.insert(a, ids.removeAt(da));
    await _fai(() => _api.post('$percorsoTavole/serie/$_id/ordina', {'tavole': ids}));
  }

  Future<void> _duplicaSerie() async {
    var titolo = '${_serie['titolo']} (copia)';
    Object? sede = _serie['sede_id'];
    var nomeSede_ = testoDi(_serie['sede']);
    Riga? nata;
    await apriModulo(
      context,
      titolo: 'Duplica la serie',
      etichettaSalva: 'Duplica',
      larghezza: 460,
      contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        TextFormField(initialValue: titolo, maxLength: 255, decoration: const InputDecoration(labelText: 'Titolo', counterText: ''), onChanged: (v) => titolo = v),
        Row(children: [
          Expanded(child: Text('Sede: $nomeSede_')),
          TextButton(
            onPressed: () async {
              final s = await sceglieSede(context);
              if (s != null) {
                aggiorna(() {
                  sede = s['id'];
                  nomeSede_ = nomeSede(s);
                });
              }
            },
            child: const Text('Cambia'),
          ),
        ]),
        const Text('Si copiano i fogli con i loro numeri. Le revisioni già emesse restano della serie di partenza.'),
      ]),
      salva: () async => nata = oggettoDi(await _api.post('$percorsoTavole/serie/$_id/duplica', {
        'titolo': titolo, if (sede != _serie['sede_id']) 'sede_id': sede,
      })),
    );
    if (nata != null && mounted) widget.apri(nata!);
  }

  Future<void> _emetti(List<Riga> tavole) async {
    final scelte = tavole.where((t) => _scelte.isEmpty || _scelte.contains('${t['id']}')).toList();
    final s = await chiediRevisione(context, scelte);
    if (s == null || !mounted) return;
    if (await eseguiLavoroTavole(context, LavoroTavole.stampa(s))) _carica();
  }

  /// Revisione e approvazione: gli stessi stati, persone e registro delle versioni dei modelli.
  Future<void> _approvazione() async {
    await apriApprovazione(context, 'serie', _id);
    if (!mounted) return;
    try {
      final s = oggettoDi(await _api.get('$percorsoTavole/serie/$_id'));
      if (mounted) setState(() => _serie = s);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    _carica();
  }

  Future<void> _menuSerie(String v, List<Riga> tavole) async {
    switch (v) {
      case 'modifica':
        final s = await apriModuloSerie(context, sedeId: _serie['sede_id'], serie: _serie);
        if (s != null && mounted) setState(() => _serie = s);
        _carica();
      case 'duplica':
        await _duplicaSerie();
      case 'aggiorna':
        if (!await conferma(context, 'Aggiornare i modelli?',
            'Le finestre di tutte le tavole passeranno all\'ultima versione pronta dei loro modelli. Le revisioni già emesse non cambiano.')) {
          return;
        }
        await _fai(() async {
          final r = oggettoDi(await _api.post('$percorsoTavole/serie/$_id/aggiorna-modelli', const <String, Object?>{}));
          if (mounted) mostraMessaggio(context, r['tavole'] == 0 ? 'Le tavole usano già le ultime versioni.' : 'Tavole aggiornate: ${r['tavole']}.');
        });
      case 'elimina':
        if (!await conferma(context, 'Eliminare la serie?', 'Le sue tavole (${tavole.length}) non si vedranno più. Le revisioni emesse restano in archivio.')) return;
        try {
          await _api.delete('$percorsoTavole/serie/$_id');
          if (mounted) widget.chiudi();
        } catch (e) {
          if (mounted) mostraErrore(context, e);
        }
    }
  }

  Future<void> _menuTavola(String v, List<Riga> tavole, int i) async {
    final t = tavole[i];
    switch (v) {
      case 'apri':
        widget.apriTavola(t);
      case 'pdf':
        await salvaFile(_api, '$percorsoTavole/revisioni/${revisioneDi(t)!['id']}/pdf', '${t['numero']}.pdf');
      case 'revisioni':
        await mostraRevisioni(context, t);
      case 'rinomina':
        await _rinomina(t);
      case 'duplica':
        await _fai(() => _api.post('$percorsoTavole/${t['id']}/duplica', const <String, Object?>{}));
      case 'su':
        await _sposta(tavole, i, i - 1);
      case 'giu':
        await _sposta(tavole, i, i + 1);
      case 'stampa':
        await stampaTavole(context, [t], suggerito: '${t['numero']} ${t['titolo']}');
        _carica();
      case 'elimina':
        if (await conferma(context, 'Eliminare la tavola ${t['numero']}?', 'Le revisioni già emesse restano in archivio.')) {
          await _fai(() => _api.delete('$percorsoTavole/${t['id']}'));
        }
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final sola = soloConsultazione(context);
    final nome = [testoDi(_serie['codice']), testoDi(_serie['titolo'])].where((x) => x.isNotEmpty).join(' – ');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Row(children: [
        IconButton(key: const ValueKey('serie-indietro'), tooltip: 'Tutte le serie', icon: const Icon(Icons.arrow_back), onPressed: widget.chiudi),
        Expanded(child: Text(nome, maxLines: 2, overflow: TextOverflow.ellipsis, style: tema.textTheme.titleMedium)),
        EtichettaApprovazione(_serie['stato']),
        const SizedBox(width: 12),
      ]),
      if (!sola && siPerdeCambiando(_serie['stato']))
        Padding(
          key: const ValueKey('serie-avviso-stato'),
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 4),
          child: Text(
            'La serie è «${statiApprovazione[_serie['stato']]}»: se si cambia, si aggiunge o si toglie una tavola torna «In lavorazione» e va rimandata in verifica.',
            style: tema.textTheme.bodySmall,
          ),
        ),
      Expanded(
        child: Caricamento<List<Riga>>(
          future: _tavole,
          riprova: _carica,
          builder: (context, tavole) {
            final scelte = tavole.where((t) => _scelte.contains('${t['id']}')).toList();
            return CustomScrollView(slivers: [
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 8),
                sliver: SliverToBoxAdapter(
                  child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                    azioneTavole(chiave: 'serie-genera', icona: Icons.auto_awesome_mosaic_outlined, testo: 'Genera dai modelli', principale: tavole.isEmpty, su: () async {
                      final r = await chiediGenerazione(context, _serie);
                      if (r != null && context.mounted && await eseguiLavoroTavole(context, LavoroTavole.genera(r))) _carica();
                    }),
                    azioneTavole(chiave: 'tavola-nuova', icona: Icons.add, testo: 'Nuova tavola', su: _nuovaTavola),
                    azioneTavole(
                      chiave: 'serie-stampa',
                      icona: Icons.print_outlined,
                      testo: scelte.isEmpty ? 'Stampa tutte' : 'Stampa (${scelte.length})',
                      su: tavole.isEmpty
                          ? null
                          : () async {
                              await stampaTavole(context, scelte.isEmpty ? tavole : scelte, suggerito: nome);
                              _carica();
                            },
                    ),
                    azioneTavole(
                      chiave: 'serie-emetti',
                      icona: Icons.outbox_outlined,
                      testo: scelte.isEmpty ? 'Emetti revisione' : 'Emetti (${scelte.length})',
                      su: tavole.isEmpty ? null : () => _emetti(tavole),
                    ),
                    OutlinedButton.icon(
                      key: const ValueKey('serie-approvazione'),
                      onPressed: _approvazione,
                      icon: const Icon(Icons.verified_outlined, size: 18),
                      label: const Text('Approvazione'),
                    ),
                    ScaricaTabella.mappe(titolo: 'Tavole $nome', elenco: tavole, colonne: {
                      'Numero': 'numero', 'Titolo': 'titolo', 'Formato': 'formato', 'Scala': 'scale',
                      'Revisione': (t) => revisioneDi(Map<String, dynamic>.from(t))?['indice'],
                      'Data revisione': (t) => revisioneDi(Map<String, dynamic>.from(t))?['data'],
                      'Modificata il': 'aggiornato_il',
                    }),
                    if (!sola)
                      PopupMenuButton<String>(
                        key: const ValueKey('serie-menu'),
                        tooltip: 'Altro sulla serie',
                        onSelected: (v) => _menuSerie(v, tavole),
                        itemBuilder: (_) => [
                          voceMenu('modifica', 'Modifica la serie'),
                          voceMenu('duplica', 'Duplica la serie'),
                          voceMenu('aggiorna', 'Aggiorna ai modelli più recenti'),
                          voceMenu('elimina', 'Elimina la serie'),
                        ],
                      ),
                  ]),
                ),
              ),
              if (tavole.isEmpty)
                const SliverToBoxAdapter(
                  child: Padding(padding: EdgeInsets.all(24), child: Text('La serie è vuota: generare le tavole dai modelli o crearne una.', textAlign: TextAlign.center)),
                ),
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(12, 0, 12, 16),
                sliver: SliverGrid.builder(
                  gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(maxCrossAxisExtent: 300, mainAxisExtent: 268, crossAxisSpacing: 8, mainAxisSpacing: 8),
                  itemCount: tavole.length,
                  itemBuilder: (context, i) => _scheda(tavole, i, sola),
                ),
              ),
            ]);
          },
        ),
      ),
    ]);
  }

  Widget _scheda(List<Riga> tavole, int i, bool sola) {
    final t = tavole[i];
    final id = '${t['id']}';
    final emessa = revisioneDi(t) != null;
    return Card(
      clipBehavior: Clip.antiAlias,
      margin: EdgeInsets.zero,
      child: InkWell(
        key: ValueKey('tavola-$id'),
        onTap: () => widget.apriTavola(t),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Expanded(
            child: Stack(fit: StackFit.expand, children: [
              MiniaturaTavola(t),
              if (!sola)
                Align(
                  alignment: Alignment.topLeft,
                  child: Checkbox(
                    semanticLabel: 'Scegli la tavola ${t['numero']}',
                    value: _scelte.contains(id),
                    onChanged: (v) => setState(() => v == true ? _scelte.add(id) : _scelte.remove(id)),
                  ),
                ),
            ]),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 4, 0, 4),
            child: Row(children: [
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${t['numero']} – ${t['titolo']}', maxLines: 2, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleSmall),
                  Text(sottotitoloTavola(t), maxLines: 3, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.bodySmall),
                ]),
              ),
              PopupMenuButton<String>(
                key: ValueKey('menu-$id'),
                tooltip: 'Azioni sulla tavola ${t['numero']}',
                onSelected: (v) => _menuTavola(v, tavole, i),
                itemBuilder: (_) => [
                  voceMenu('apri', sola ? 'Guarda' : 'Apri nell\'editor'),
                  if (emessa) voceMenu('revisioni', 'Revisioni e confronto'),
                  if (!sola) ...[
                    if (emessa) voceMenu('pdf', 'PDF dell\'ultima revisione'),
                    voceMenu('stampa', 'Stampa in PDF'),
                    voceMenu('rinomina', 'Numero e titolo'),
                    voceMenu('duplica', 'Duplica'),
                    if (i > 0) voceMenu('su', 'Sposta prima'),
                    if (i < tavole.length - 1) voceMenu('giu', 'Sposta dopo'),
                    voceMenu('elimina', 'Elimina'),
                  ],
                ],
              ),
            ]),
          ),
        ]),
      ),
    );
  }
}

/// Indice, descrizione e data della revisione: apre l'emissione. null = annullato.
Future<Riga?> chiediRevisione(BuildContext context, List<Riga> tavole) async {
  final api = apiDi(context);
  var descrizione = '', indice = '', autore = '';
  DateTime? data = DateUtils.dateOnly(DateTime.now());
  Riga? stampa;
  final senza = tavole.where((t) => revisioneDi(t) != null && t['cambiata_dopo'] != true).length;
  await apriModulo(
    context,
    titolo: tavole.length == 1 ? 'Emetti la tavola ${tavole.first['numero']}' : 'Emetti ${tavole.length} tavole',
    etichettaSalva: 'Emetti',
    larghezza: 460,
    contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      TextFormField(
        key: const ValueKey('revisione-descrizione'),
        autofocus: true,
        maxLength: 500,
        decoration: const InputDecoration(labelText: 'Descrizione (va nel cartiglio)', isDense: true, counterText: ''),
        onChanged: (v) => descrizione = v,
      ),
      const SizedBox(height: 12),
      TextFormField(
        maxLength: 10,
        decoration: const InputDecoration(labelText: 'Indice (vuoto: il successivo di ogni tavola)', isDense: true, counterText: ''),
        onChanged: (v) => indice = v,
      ),
      const SizedBox(height: 12),
      CampoData(etichetta: 'Data', valore: data, onCambia: (d) => aggiorna(() => data = d)),
      const SizedBox(height: 12),
      TextFormField(
        maxLength: 255,
        decoration: const InputDecoration(labelText: 'Autore (vuoto: chi emette)', isDense: true, counterText: ''),
        onChanged: (v) => autore = v,
      ),
      const SizedBox(height: 12),
      if (senza > 0) Text(senza == 1 ? '1 tavola non è cambiata dopo l\'ultima emissione.' : '$senza tavole non sono cambiate dopo l\'ultima emissione.'),
      const Text('Si conservano il foglio e il PDF di adesso: una revisione emessa non si modifica e non si elimina.'),
    ]),
    salva: () async {
      if (descrizione.trim().isEmpty) throw 'La descrizione è obbligatoria.';
      stampa = oggettoDi(await api.post('$percorsoTavole/stampe', {
        'scopo': 'emissione',
        'tavole': [for (final t in tavole) t['id']],
        'revisione': {
          'descrizione': descrizione.trim(),
          if (indice.trim().isNotEmpty) 'indice': indice.trim(),
          if (data != null) 'data': isoData(data!),
          if (autore.trim().isNotEmpty) 'autore': autore.trim(),
        },
      }));
    },
  );
  return stampa;
}

/// Il foglio nel visualizzatore (spazio carta), a tutto spazio.
class EditorTavola extends StatefulWidget {
  const EditorTavola({super.key, required this.tavola, required this.chiudi, this.controllo});

  final Riga tavola;
  final VoidCallback chiudi;
  final ControlloVistaBim? controllo;

  @override
  State<EditorTavola> createState() => _EditorTavolaState();
}

class _EditorTavolaState extends State<EditorTavola> {
  late final ControlloVistaBim _controllo = widget.controllo ?? ControlloVistaBim();
  bool _daSalvare = false;

  Future<void> _esci() async {
    if (_daSalvare && !await conferma(context, 'Uscire senza salvare?', 'Il foglio ha modifiche non ancora salvate.')) return;
    widget.chiudi();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        Row(children: [
          IconButton(key: const ValueKey('editor-indietro'), tooltip: 'Torna alla serie', icon: const Icon(Icons.arrow_back), onPressed: _esci),
          Expanded(
            child: Text('${widget.tavola['numero']} – ${widget.tavola['titolo']}',
                maxLines: 1, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleSmall),
          ),
          if (_daSalvare) const Padding(padding: EdgeInsets.only(right: 12), child: Text('Da salvare')),
        ]),
        Expanded(
          child: QuadroBim(
            modo: 'carta',
            tavola: '${widget.tavola['id']}',
            controllo: _controllo,
            suMessaggio: (m) {
              if (m['tipo'] == 'tavola' && mounted) setState(() => _daSalvare = m['salvata'] == false);
            },
          ),
        ),
      ]);
}
