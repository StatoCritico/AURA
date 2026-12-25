import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../contabilita/comune.dart';
import '../contabilita/prezzari_comune.dart';
import '../contabilita/prezzari_ricerca.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'file_lavori.dart';

const _base = '$basePrezzi/adeguamento';

/// Revisione prezzi → Adeguamento: gli adeguamenti straordinari del contratto (L. 199/2025, c. 490) e il calcolo dal
/// file di contabilità. Il conto lo fa l'API (common/contabilita/adeguamento.py).
class AdeguamentoPagina extends StatefulWidget {
  const AdeguamentoPagina({super.key, this.scegli = scegliFile});

  final ScegliFile scegli;

  @override
  State<AdeguamentoPagina> createState() => _AdeguamentoPaginaState();
}

class _AdeguamentoPaginaState extends State<AdeguamentoPagina> {
  int? _contratto;
  Dati? _dati, _aperto;
  Object? _errore;
  bool _nuovo = false;

  Future<void> _carica(int id) async {
    try {
      final r = await context.read<ApiClient>().get('$_base/contratto/$id') as Dati;
      if (mounted && id == _contratto) {
        setState(() {
          _dati = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted && id == _contratto) setState(() => _errore = e);
    }
  }

  Future<void> _apri(Dati a) async {
    try {
      final r = await context.read<ApiClient>().get('$_base/${a['id']}') as Dati;
      if (mounted) setState(() => _aperto = r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _azione(Dati a, String v) async {
    final api = context.read<ApiClient>();
    try {
      if (v != 'elimina') return await salvaFile(api, '$_base/${a['id']}/documento', 'adeguamento.$v', query: {'formato': v});
      if (!await conferma(context, 'Elimina l\'adeguamento', 'Togliere «${a['titolo']}»?')) return;
      await api.delete('$_base/${a['id']}');
      if (mounted) await _carica(_contratto!);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final id = context.watch<ContrattoScelto>().id;
    if (id != _contratto) {
      _contratto = id;
      _dati = _aperto = null;
      _errore = null;
      if (id != null) WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _carica(id) : null);
    }
    if (_nuovo || _aperto != null) {
      return CalcoloAdeguamento(
        key: ValueKey(_aperto?['id'] ?? 'nuovo'),
        salvato: _aperto,
        scegli: widget.scegli,
        chiudi: () {
          setState(() {
            _nuovo = false;
            _aperto = null;
          });
          if (_contratto != null) _carica(_contratto!);
        },
      );
    }
    final righe = ((_dati?['adeguamenti'] as List?) ?? const []).cast<Dati>();
    final testi = Theme.of(context).textTheme;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        const SceltaContratto(),
        FilledButton.icon(
            key: const ValueKey('nuovo-adeguamento'), onPressed: () => setState(() => _nuovo = true), icon: const Icon(Icons.add), label: const Text('Nuovo adeguamento')),
        if (righe.isNotEmpty)
          ScaricaTabella.mappe(titolo: 'Adeguamenti dei prezzi', elenco: righe, colonne: {
            'Titolo': 'titolo', 'SAL n.': 'sal_numero', 'Dal': 'periodo_dal', 'Al': 'periodo_al', 'Importo €': (a) => num.tryParse('${a['importo']}'), 'Completo': 'completo',
          }),
      ]),
      const SizedBox(height: 12),
      Text('Per i lavori con offerte entro il 30/6/2023: AURA confronta le lavorazioni dal 1/1/2026, ai prezzi di contratto, con quelle al prezzario regionale vigente e '
          'riconosce il 90% o l\'80% del saldo positivo. Si può calcolare anche senza contratto; per salvare serve.', style: testi.bodySmall),
      const SizedBox(height: 12),
      if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (id != null && _dati == null && _errore == null) const LinearProgressIndicator(),
      if (_dati != null && righe.isEmpty) const Text('Nessun adeguamento registrato per questo contratto.'),
      for (final a in righe)
        Card(
          child: ListTile(
            onTap: () => _apri(a),
            title: Text('${a['titolo']}'),
            subtitle: Text([
              if (a['sal_numero'] != null) 'SAL n. ${a['sal_numero']}',
              'dal ${giorno(a['periodo_dal'])} al ${giorno(a['periodo_al'])}',
              '${euro(a['importo'])} €',
              if (a['completo'] != true) 'voci da abbinare',
            ].join(' · ')),
            trailing: AzioneModifica(
              child: PopupMenuButton<String>(
                tooltip: 'Documento ed eliminazione',
                onSelected: (v) => _azione(a, v),
                itemBuilder: (_) => const [
                  PopupMenuItem(value: 'pdf', child: Text('Prospetto PDF')),
                  PopupMenuItem(value: 'xlsx', child: Text('Prospetto Excel')),
                  PopupMenuItem(value: 'ods', child: Text('Prospetto OpenOffice')),
                  PopupMenuItem(value: 'csv', child: Text('Voci in CSV')),
                  PopupMenuItem(value: 'elimina', child: Text('Elimina')),
                ],
              ),
            ),
          ),
        ),
      if (righe.isNotEmpty)
        Padding(padding: const EdgeInsets.all(12), child: Text('Totale degli adeguamenti: ${euro(_dati!['totale'])} €, IVA esclusa', style: testi.titleMedium)),
    ]);
  }
}

/// Un adeguamento: file, dati della gara e del periodo, voci abbinate al prezzario, risultato e risorse.
class CalcoloAdeguamento extends StatefulWidget {
  const CalcoloAdeguamento({super.key, required this.chiudi, required this.scegli, this.salvato});

  final Dati? salvato;
  final VoidCallback chiudi;
  final ScegliFile scegli;

  @override
  State<CalcoloAdeguamento> createState() => _CalcoloAdeguamentoState();
}

class _CalcoloAdeguamentoState extends State<CalcoloAdeguamento> {
  late final StatoPrezzari _prezzari;
  late final Dati _prima = (widget.salvato?['dati'] as Dati?) ?? const {};
  late final _c = {
    for (final k in const ['da_voce', 'a_voce', 'ribasso', 'gia_riconosciuto']) k: TextEditingController(text: '${_prima[k] ?? ''}'.replaceAll('.', ',')),
    for (final k in _risorse.keys) k: TextEditingController(text: '${(_prima['copertura'] as Map?)?[k] ?? ''}'.replaceAll('.', ',')),
    'titolo': TextEditingController(text: '${widget.salvato?['titolo'] ?? ''}'),
    'sal': TextEditingController(text: '${widget.salvato?['sal_numero'] ?? ''}'),
    'note': TextEditingController(text: '${widget.salvato?['note'] ?? ''}'),
  };
  static const _risorse = {
    'imprevisti': 'Imprevisti nel quadro €', 'imprevisti_impegnati': 'Imprevisti già impegnati €', 'altre_somme': 'Altre somme a disposizione €', 'ribassi': 'Ribassi d\'asta utilizzabili €', //
  };
  static const _filtri = {'da_vedere': 'Da guardare', 'tutte': 'Tutte', 'aumento': 'In aumento', 'calo': 'In calo', 'esclusa': 'Escluse'};
  late Dati? _file = widget.salvato == null
      ? null
      : {
          'nome_file': widget.salvato!['nome_file'] ?? 'File', 'righe': _prima['righe'], 'avvisi': const [], //
          'totale': '${[for (final r in _prima['righe'] as List) num.tryParse('${r['importo']}') ?? 0].fold<num>(0, (a, b) => a + b)}',
        };
  late DateTime? _offerte = daIso(_prima['offerte_entro'] as String?), _dal = daIso(_prima['periodo_dal'] as String?), _al = daIso(_prima['periodo_al'] as String?);
  late String? _prezzario = _prima['prezzario_id'] as String?;
  Dati? _delContratto;
  late bool _ribassati = _prima['prezzi_ribassati'] == true;
  late final Map<String, dynamic> _scelte = {...?(_prima['scelte'] as Map?)?.cast<String, dynamic>()};
  late Dati? _esito = widget.salvato?['calcolo'] as Dati?;
  bool _lavoro = false, _vecchio = false;
  String? _errore;
  String _filtro = 'da_vedere';
  int _mostrate = 50;

  @override
  void initState() {
    super.initState();
    _prezzari = StatoPrezzari(context.read<ApiClient>());
    final contratto = context.read<ContrattoScelto>().id;
    _prezzari.carica().then((_) async {
      _delContratto = await prezzarioDelContratto(_prezzari.api, contratto);
      if (!mounted) return;
      setState(() => _prezzario ??= _proposto());
    });
  }

  /// L'edizione in vigore della Regione del contratto: l'adeguamento usa i prezzi aggiornati, non quelli del contratto. Se la Regione
  /// non si conosce e i prezzari sono di più Regioni si sceglie a mano.
  String? _proposto() {
    final regionali = [for (final p in _prezzari.prezzari ?? const <Dati>[]) if (p['tipo'] == 'regionale' && (p['validita'] as Dati?)?['stato'] != 'futuro') p];
    final regione = _delContratto?['territorio'] ?? (regionali.map((p) => p['territorio']).toSet().length == 1 ? regionali.first['territorio'] : null);
    return regionali.where((p) => regione != null && p['territorio'] == regione).map((p) => '${p['id']}').firstOrNull;
  }

  @override
  void dispose() {
    _prezzari.dispose();
    for (final c in _c.values) {
      c.dispose();
    }
    super.dispose();
  }

  Dati get _dati => {
        'righe': _file!['righe'],
        'prezzario_id': _prezzario,
        for (final (k, d) in [('offerte_entro', _offerte), ('periodo_dal', _dal), ('periodo_al', _al)]) k: d == null ? null : isoData(d),
        for (final k in const ['da_voce', 'a_voce']) k: int.tryParse(_c[k]!.text.trim()),
        for (final k in const ['ribasso', 'gia_riconosciuto']) k: numeroApiONull(_c[k]!.text),
        'prezzi_ribassati': _ribassati,
        'scelte': _scelte,
        'copertura': {for (final k in _risorse.keys) k: numeroApiONull(_c[k]!.text)},
      };

  Future<void> _esegui(Future<void> Function(ApiClient api) azione) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      await azione(context.read<ApiClient>());
    } catch (e) {
      _errore = '$e';
    }
    if (mounted) setState(() => _lavoro = false);
  }

  Future<void> _calcola() => _esegui((api) async {
        _esito = await api.post('$_base/calcola', _dati) as Dati;
        _vecchio = false;
        if (((_esito!['conteggi'] as Map)['da_abbinare'] as int) == 0 && _filtro == 'da_vedere' && _righe.isEmpty) _filtro = 'tutte';
      });

  Future<void> _salva() => _esegui((api) async {
        final contratto = context.read<ContrattoScelto>().id;
        if (contratto == null) throw const _Messaggio('Scegli il contratto in alto per salvare');
        final corpo = {'titolo': _c['titolo']!.text.trim(), 'sal_numero': int.tryParse(_c['sal']!.text.trim()), 'nome_file': _file!['nome_file'], 'note': _c['note']!.text, 'dati': _dati};
        if (corpo['titolo'] == '') throw const _Messaggio('Scrivi un titolo');
        final id = widget.salvato?['id'];
        id == null ? await api.post('$_base/contratto/$contratto', corpo) : await api.put('$_base/$id', corpo);
        if (mounted) {
          mostraMessaggio(context, 'Adeguamento salvato');
          widget.chiudi();
        }
      });

  void _cambia([VoidCallback? f]) => setState(() {
        f?.call();
        _vecchio = _esito != null;
      });

  Future<void> _scegli(Dati r, Object? scelta) async {
    final n = '${r['n']}';
    scelta == null ? _scelte.remove(n) : _scelte[n] = scelta;
    await _calcola();
  }

  Future<void> _abbina(Dati r) async {
    final v = await showDialog<Dati>(
      context: context,
      builder: (context) => FinestraLarga(
        titolo: 'Voce aggiornata per ${r['codice']}',
        azioni: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${r['descrizione']} · ${r['um']}', maxLines: 4, overflow: TextOverflow.ellipsis),
          SizedBox(height: 480, child: RicercaVoci(stato: _prezzari, scegli: (v) => Navigator.pop(context, v))),
        ]),
      ),
    );
    if (v != null && mounted) await _scegli(r, {'voce_id': v['id']});
  }

  Future<void> _prezzoAMano(Dati r) async {
    final c = TextEditingController(text: r['nuovo_prezzo'] == null ? '' : prezzo(r['nuovo_prezzo']));
    final v = await showDialog<String>(
      context: context,
      builder: (context) => LiberaAllaFine([c],
          child: AlertDialog(
            title: Text('Prezzo aggiornato di ${r['codice']}'),
            content: TextField(controller: c, autofocus: true, decoration: InputDecoration(labelText: 'Euro per ${r['um']}, prima del ribasso')),
            actions: [
              TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
              FilledButton(onPressed: () => Navigator.pop(context, numeroApiONull(c.text)), child: const Text('Usa')),
            ],
          )),
    );
    if (v != null && mounted) await _scegli(r, {'prezzo': v});
  }

  Future<void> _sicurezza(Dati r) async {
    for (final x in _file!['righe'] as List) {
      if (x['n'] == r['n']) x['sicurezza'] = r['sicurezza'] != true;
    }
    await _calcola();
  }

  num _n(Object? v) => num.tryParse('$v') ?? 0;

  List<Dati> get _righe => [
        for (final r in ((_esito?['righe'] as List?) ?? const []).cast<Dati>())
          if (switch (_filtro) {
            'da_vedere' => (r['stato'] != 'abbinata' && r['stato'] != 'esclusa') || r['descrizione_diversa'] == true,
            'aumento' => _n(r['nuovo_importo']) > _n(r['importo']),
            'calo' => _n(r['nuovo_importo']) < _n(r['importo']),
            'esclusa' => r['stato'] == 'esclusa',
            _ => true,
          })
            r,
      ];

  Widget _data(String etichetta, DateTime? v, void Function(DateTime) cambia) => OutlinedButton.icon(
        key: ValueKey('data-$etichetta'),
        icon: const Icon(Icons.event_outlined),
        label: Text('$etichetta: ${v == null ? 'scegli' : giorno(isoData(v))}'),
        onPressed: () async {
          final d = await scegliData(context, v);
          if (d != null && mounted) _cambia(() => cambia(d));
        },
      );

  Widget _titolo(String t) => Padding(padding: const EdgeInsets.only(top: 20, bottom: 8), child: Text(t, style: Theme.of(context).textTheme.titleMedium));

  Widget _voce(Dati r) {
    final tema = Theme.of(context);
    final differenza = _n(r['nuovo_importo']) - _n(r['importo']);
    final stato = r['stato'] == 'abbinata' ? null : '${(_esito!['stati'] as Map)[r['stato']]}';
    return Card(
      key: ValueKey('voce-${r['n']}'),
      margin: const EdgeInsets.symmetric(vertical: 3),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 6, 4, 6),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Wrap(spacing: 12, children: [
                Text('${r['n']}. ${r['codice']}', style: tema.textTheme.titleSmall),
                if (r['nuovo_codice'] != null && r['nuovo_codice'] != r['codice']) Text('→ ${r['nuovo_codice']}', style: tema.textTheme.titleSmall),
                if (stato != null) Text(stato, style: TextStyle(color: r['stato'] == 'esclusa' ? tema.hintColor : tema.colorScheme.error)),
                if (r['descrizione_diversa'] == true) Text('descrizione diversa dal prezzario', style: TextStyle(color: tema.colorScheme.error)),
                if (r['sicurezza'] == true) const Text('sicurezza, senza ribasso'),
              ]),
              Text('${r['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
              Text('${numero(r['quantita'])} ${r['um']} × ${prezzo(r['prezzo'])} € → ${r['nuovo_prezzo'] == null ? 'prezzo di contratto' : '${prezzo(r['nuovo_prezzo'])} €'}', style: tema.textTheme.bodySmall),
            ]),
          ),
          Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
            Text('${euro(r['importo'])} €'),
            Text('${differenza > 0 ? '+' : ''}${euro(differenza)} €', style: tema.textTheme.titleSmall),
          ]),
          PopupMenuButton<String>(
            tooltip: 'Cambia la voce',
            onSelected: (v) => switch (v) {
              'abbina' => _abbina(r),
              'prezzo' => _prezzoAMano(r),
              'escludi' => _scegli(r, {'escludi': true}),
              'sicurezza' => _sicurezza(r),
              _ => _scegli(r, null),
            },
            itemBuilder: (_) => [
              const PopupMenuItem(value: 'abbina', child: Text('Abbina a una voce del prezzario')),
              const PopupMenuItem(value: 'prezzo', child: Text('Scrivi il prezzo aggiornato')),
              const PopupMenuItem(value: 'escludi', child: Text('Escludi dal confronto')),
              PopupMenuItem(value: 'sicurezza', child: Text(r['sicurezza'] == true ? 'Non è sicurezza' : 'È sicurezza: senza ribasso')),
              if (r['a_mano'] == true) const PopupMenuItem(value: 'automatico', child: Text('Torna all\'abbinamento di AURA')),
            ],
          ),
        ]),
      ),
    );
  }

  Widget _risultato(Dati e) {
    final tema = Theme.of(context);
    final cop = e['copertura'] as Dati?;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Adeguamento: ${euro(e['riconosciuto'])} €', key: const ValueKey('riconosciuto'), style: tema.textTheme.headlineSmall),
          Text('${e['messaggio']}'),
          const SizedBox(height: 8),
          Text('Al netto del ribasso: ${euro(e['aggiornato'])} € ai prezzi aggiornati − ${euro(e['contratto'])} € di contratto = ${euro(e['differenza'])} €'),
          Text('Quota ${numero(e['quota'])}%: ${euro(e['lordo'])} €, meno ${euro(e['gia_riconosciuto'])} € già riconosciuti'),
          if (_vecchio) const Avviso('Hai cambiato i dati: premi «Calcola» per aggiornare il risultato', grave: true),
          for (final a in (e['avvisi'] as List)) Avviso('$a'),
          if (cop != null) ...[
            const Divider(height: 24),
            Text('Risorse: ${euro(cop['disponibile'])} € utilizzabili, di cui ${euro(cop['imprevisti_usabili'])} € di imprevisti entro il 70%. Residuo ${euro(cop['residuo'])} €.'),
            if (cop['basta'] != true) const Avviso('Le risorse indicate non bastano', grave: true),
            if (cop['reintegro'] == true) const Avviso('Impegnato almeno l\'80% delle somme: va avviato il reintegro (L. 199/2025, c. 493)', grave: true),
          ],
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final e = _esito, righe = _righe;
    final pronto = !_lavoro && ((_file?['righe'] as List?)?.isNotEmpty ?? false) && _prezzario != null;
    final visibili = righe.length < _mostrate ? righe.length : _mostrate;
    return ListView.builder(
      padding: const EdgeInsets.all(16),
      itemCount: visibili + 2,
      itemBuilder: (context, i) {
        if (i > visibili) {
          return righe.length > visibili
              ? Center(child: TextButton(onPressed: () => setState(() => _mostrate += 100), child: Text('Mostra altre voci (${righe.length - visibili})')))
              : const SizedBox(height: 24);
        }
        if (i > 0) return _voce(righe[i - 1]);
        return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            TextButton.icon(key: const ValueKey('indietro'), onPressed: widget.chiudi, icon: const Icon(Icons.arrow_back), label: const Text('Elenco')),
            if (widget.salvato == null) const SceltaContratto(),
          ]),
          _titolo('1. File di contabilità'),
          PannelloFile(
              api: context.read<ApiClient>(),
              letto: _file,
              scegli: widget.scegli,
              cambia: (r) => _cambia(() {
                    _file = r;
                    _scelte.clear();
                    _esito = null;
                  })),
          _titolo('2. Gara e periodo'),
          Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            _data('Termine delle offerte', _offerte, (d) => _offerte = d),
            _data('Lavorazioni dal', _dal, (d) => _dal = d),
            _data('Lavorazioni al', _al, (d) => _al = d),
          ]),
          const SizedBox(height: 12),
          Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Casella(_c['da_voce']!, 'Dalla voce n.', larghezza: 130, cambia: (_) => _cambia()),
            Casella(_c['a_voce']!, 'Alla voce n.', larghezza: 130, cambia: (_) => _cambia()),
            Casella(_c['ribasso']!, 'Ribasso %', larghezza: 130, cambia: (_) => _cambia()),
            Casella(_c['gia_riconosciuto']!, 'Già riconosciuto €', larghezza: 180, cambia: (_) => _cambia()),
            FilterChip(label: const Text('Prezzi già ribassati nel file'), selected: _ribassati, onSelected: (v) => _cambia(() => _ribassati = v)),
            ListenableBuilder(
                listenable: _prezzari,
                builder: (_, _) => SceltaPrezzario(stato: _prezzari, valore: _prezzario, etichetta: 'Prezzario con i prezzi aggiornati', cambia: (v) => _cambia(() => _prezzario = v))),
          ]),
          const SizedBox(height: 6),
          Text('Voci vuote = tutto il file. Per un file progressivo indica la prima e l\'ultima voce del periodo. Il ribasso serve anche se i prezzi del file sono già ribassati: '
              'si toglie dai prezzi aggiornati.', style: Theme.of(context).textTheme.bodySmall),
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            title: const Text('Risorse per la copertura (facoltative)'),
            children: [
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Wrap(spacing: 12, runSpacing: 12, children: [for (final r in _risorse.entries) Casella(_c[r.key]!, r.value, larghezza: 230, cambia: (_) => _cambia())]),
              ),
            ],
          ),
          const SizedBox(height: 8),
          FilledButton.icon(key: const ValueKey('calcola'), onPressed: pronto ? _calcola : null, icon: const Icon(Icons.calculate_outlined), label: const Text('Calcola')),
          if (_lavoro) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
          if (_errore != null) Avviso(_errore!, grave: true),
          if (e != null) ...[
            _titolo('3. Risultato'),
            _risultato(e),
            const SizedBox(height: 8),
            Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Casella(_c['titolo']!, 'Titolo', larghezza: 280, suggerimento: 'es. SAL 7, primo semestre 2026'),
              Casella(_c['sal']!, 'SAL n.', larghezza: 100),
              Casella(_c['note']!, 'Note', larghezza: 320),
              AzioneModifica(child: FilledButton(key: const ValueKey('salva'), onPressed: _lavoro || _vecchio ? null : _salva, child: const Text('Salva'))),
            ]),
            _titolo('4. Voci'),
            Wrap(spacing: 8, runSpacing: 8, children: [
              for (final f in _filtri.entries)
                ChoiceChip(
                    label: Text(f.value),
                    selected: _filtro == f.key,
                    onSelected: (_) => setState(() {
                          _filtro = f.key;
                          _mostrate = 50;
                        })),
            ]),
            Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Text(righe.isEmpty ? 'Nessuna voce in questo gruppo.' : '${righe.length} voci')),
          ],
        ]);
      },
    );
  }
}

class _Messaggio implements Exception {
  const _Messaggio(this.testo);

  final String testo;

  @override
  String toString() => testo;
}
