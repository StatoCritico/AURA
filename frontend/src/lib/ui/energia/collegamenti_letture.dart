part of 'collegamenti.dart';

/// Consumi mensili, curve e produzione degli impianti letti dalla fonte: anteprima, poi conferma. Resta ferma finché le API
/// non sono documentate. API: POST /energia/collegamenti/{fonte}/leggi.
class LettureFonte extends StatefulWidget {
  const LettureFonte({super.key, required this.base, required this.nome, required this.pronta, required this.documentato});

  final String base, nome;
  final bool pronta, documentato;

  @override
  State<LettureFonte> createState() => _LettureFonteState();
}

class _LettureFonteState extends State<LettureFonte> {
  static const _cose = {'consumi': 'Consumi mensili', 'curve': 'Curve di carico', 'produzione': 'Produzione degli impianti'};

  String _cosa = 'consumi';
  late final _dal = TextEditingController(text: _data(DateTime(DateTime.now().year, DateTime.now().month - 1)));
  late final _al = TextEditingController(text: _data(DateTime(DateTime.now().year, DateTime.now().month, 0)));
  late final _anno = TextEditingController(text: '${DateTime.now().year}');
  final Map<String, int> _impianti = {}; // impianti scelti per quelli della fonte senza abbinamento
  Map<String, dynamic>? _esito;
  bool _occupato = false;

  static String _data(DateTime d) => d.toIso8601String().substring(0, 10);

  @override
  void dispose() {
    for (final c in [_dal, _al, _anno]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _leggi({bool conferma = false}) async {
    setState(() => _occupato = true);
    try {
      final r = await apiDi(context).post('${widget.base}/leggi', {
        'cosa': _cosa,
        'conferma': conferma,
        if (_cosa == 'consumi') 'anni': [?int.tryParse(_anno.text.trim())] else ...{'dal': _dal.text.trim(), 'al': _al.text.trim()},
        if (_cosa == 'produzione') 'impianti': _impianti,
      }) as Map<String, dynamic>;
      if (mounted) setState(() => _esito = r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  void _cambia(VoidCallback f) => setState(() {
        f();
        _esito = null; // l'anteprima vale solo per ciò che si è chiesto
      });

  Widget _campo(TextEditingController c, String etichetta, String chiave) => SizedBox(
        width: 150,
        child: TextField(
          key: ValueKey(chiave),
          controller: c,
          decoration: InputDecoration(labelText: etichetta, isDense: true),
          onChanged: (_) => _cambia(() {}),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final e = _esito;
    return Sezione(
      titolo: 'Lettura dei dati',
      azioni: [
        AzioneModifica(
          child: OutlinedButton(
            key: const ValueKey('leggi-anteprima'),
            onPressed: !widget.pronta || _occupato ? null : _leggi,
            child: const Text('Anteprima'),
          ),
        ),
        if (e != null && e['applicata'] != true) ...[
          const SizedBox(width: 8),
          AzioneModifica(
            child: FilledButton(
              key: const ValueKey('leggi-salva'),
              onPressed: _occupato ? null : () => _leggi(conferma: true),
              child: const Text('Salva'),
            ),
          ),
        ],
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(widget.documentato
            ? 'AURA legge da ${widget.nome} i dati dei contatori e degli impianti collegati e mostra che cosa cambia prima di salvare. '
                'Se un\'altra fonte prevale (Impostazioni) si aggiungono solo le misure che mancano.'
            : 'Consumi, curve e produzione degli impianti: pronta, si attiva quando ${widget.nome} consegna la documentazione delle API.'),
        const SizedBox(height: 8),
        Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          DropdownButton<String>(
            key: const ValueKey('leggi-cosa'),
            value: _cosa,
            items: [for (final x in _cose.entries) DropdownMenuItem(value: x.key, child: Text(x.value))],
            onChanged: _occupato ? null : (v) => _cambia(() => _cosa = v!),
          ),
          if (_cosa == 'consumi') _campo(_anno, 'Anno', 'leggi-anno') else ...[
            _campo(_dal, 'Dal (AAAA-MM-GG)', 'leggi-dal'),
            _campo(_al, 'Al (AAAA-MM-GG)', 'leggi-al'),
          ],
        ]),
        if (_occupato) const LinearProgressIndicator(),
        if (e != null) ..._risultato(e),
      ]),
    );
  }

  List<Widget> _risultato(Map<String, dynamic> e) {
    final c = e['conteggi'] as Map<String, dynamic>?;
    final senza = (e['senza_dati'] as List?) ?? const [];
    return [
      const SizedBox(height: 8),
      Text(e['applicata'] == true ? 'Salvato.' : 'Anteprima: niente è ancora salvato.'),
      if (c != null) Text('Righe nuove ${c['nuove']}, da aggiornare ${c['aggiornate']}, invariate ${c['invariate']}'),
      for (final a in (e['avvisi'] as List?) ?? const []) Text('$a'),
      for (final p in ((e['punti'] as List?) ?? const []).cast<Map<String, dynamic>>())
        Text('${p['codice']} ${p['descrizione']}: ${p['errore'] ?? (p['mesi'] as List).map((m) => '${m['mese']} ${m['esito']}'
            '${'${m['avviso'] ?? ''}'.isEmpty ? '' : ' (${m['avviso']})'}').join(', ')}'),
      if (senza.isNotEmpty) Text('Senza misure nel periodo: ${senza.join(', ')}'),
      for (final x in ((e['da_abbinare'] as List?) ?? const []).cast<Map<String, dynamic>>())
        Row(children: [
          Expanded(child: Text('${x['descrizione']}: ${x['messaggio']}')),
          SceltaImpianto(
            key: ValueKey('impianto-${x['riferimento']}'),
            proposte: (x['proposte'] as List).cast<Map<String, dynamic>>(),
            valore: _impianti[x['riferimento']],
            su: (id) {
              _impianti['${x['riferimento']}'] = id;
              _leggi(); // l'anteprima si rifà con l'impianto scelto
            },
          ),
        ]),
    ];
  }
}

/// Impianto di AURA per uno della fonte: prima le proposte (stesso POD o codice), poi tutti gli altri.
class SceltaImpianto extends StatefulWidget {
  const SceltaImpianto({super.key, required this.proposte, required this.su, this.valore});

  final List<Map<String, dynamic>> proposte;
  final int? valore;
  final void Function(int id) su;

  @override
  State<SceltaImpianto> createState() => _SceltaImpiantoState();
}

class _SceltaImpiantoState extends State<SceltaImpianto> {
  late final _tutti = ApiPatrimonio(apiDi(context)).voci('energia_impianti');

  @override
  Widget build(BuildContext context) => FutureBuilder<List<Voce>>(
        future: _tutti,
        builder: (context, dati) {
          final primi = {for (final p in widget.proposte) p['id'] as int: '★ ${p['etichetta']}'};
          final voci = {...primi, for (final v in dati.data ?? const <Voce>[]) if (!primi.containsKey(v.id)) v.id: v.etichetta};
          return DropdownButton<int>(
            value: voci.containsKey(widget.valore) ? widget.valore : null,
            hint: const Text('Scegli l\'impianto'),
            items: [for (final v in voci.entries) DropdownMenuItem(value: v.key, child: Text(v.value))],
            onChanged: (v) => widget.su(v!),
          );
        },
      );
}

/// Sottoscheda «Impostazioni»: ordine delle fonti per le curve e per i consumi. La prima prevale quando due fonti danno valori
/// diversi; la cambia solo l'amministratore. API: /energia/collegamenti/impostazioni.
class ImpostazioniFonti extends StatefulWidget {
  const ImpostazioniFonti({super.key});

  @override
  State<ImpostazioniFonti> createState() => _ImpostazioniFontiState();
}

class _ImpostazioniFontiState extends State<ImpostazioniFonti> {
  static const _percorso = '$percorsoCollegamenti/impostazioni';
  late Future<Map<String, dynamic>> _dati = _carica();
  bool _occupato = false;

  Future<Map<String, dynamic>> _carica() => apiDi(context).get(_percorso).then((r) => r as Map<String, dynamic>);

  Future<void> _salva(String ambito, List<String> ordine) async {
    setState(() => _occupato = true);
    try {
      final r = await apiDi(context).put(_percorso, {
        'ordine': {ambito: ordine},
      }) as Map<String, dynamic>;
      if (mounted) setState(() => _dati = Future.value(r));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: () => setState(() => _dati = _carica()),
        builder: (context, dati) {
          final modificabile = dati['modificabile'] == true && !_occupato;
          return ListView(padding: const EdgeInsets.all(16), children: [
            Text('Quando due fonti danno valori diversi per lo stesso dato vale la prima dell\'elenco; le altre completano solo ciò che '
                'manca. Un file caricato a mano e confermato sostituisce comunque.'
                '${dati['modificabile'] == true ? '' : ' L\'ordine lo cambia l\'amministratore.'}'),
            const SizedBox(height: 12),
            for (final o in (dati['ordini'] as List).cast<Map<String, dynamic>>()) _elenco(context, o, modificabile),
          ]);
        },
      );

  Widget _elenco(BuildContext context, Map<String, dynamic> o, bool modificabile) {
    final ambito = '${o['ambito']}';
    final fonti = (o['fonti'] as List).cast<Map<String, dynamic>>();
    final chiavi = [for (final f in fonti) '${f['chiave']}'];
    void sposta(int da, int a) => _salva(ambito, ([...chiavi]..removeAt(da))..insert(a, chiavi[da]));
    return Sezione(
      titolo: '${o['etichetta']}',
      child: Column(children: [
        for (final (i, f) in fonti.indexed)
          ListTile(
            key: ValueKey('fonte-$ambito-${f['chiave']}'),
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: Text('${i + 1}'),
            title: Text('${f['etichetta']}${i == 0 ? ' – prevale' : ''}'),
            trailing: Row(mainAxisSize: MainAxisSize.min, children: [
              for (final (icona, testo, a) in [(Icons.arrow_upward, 'Sposta su', i - 1), (Icons.arrow_downward, 'Sposta giù', i + 1)])
                AzioneModifica(
                  child: IconButton(
                    key: ValueKey('${a < i ? 'su' : 'giu'}-$ambito-${f['chiave']}'),
                    tooltip: testo,
                    onPressed: !modificabile || a < 0 || a >= fonti.length ? null : () => sposta(i, a),
                    icon: Icon(icona, size: 18),
                  ),
                ),
            ]),
          ),
      ]),
    );
  }
}
