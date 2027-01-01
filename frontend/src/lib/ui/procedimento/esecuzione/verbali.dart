import 'package:flutter/material.dart';

import '../../../api/api_client.dart';
import '../../comune/tabella_lettura.dart';
import '../../comuni.dart';
import '../../permessi.dart';
import '../../scarica_tabella.dart';
import '../procedimento_api.dart' show Avvisi;
import 'verbali_dettaglio.dart';
import 'verbali_finestra.dart';

/// Rotte di api/src/routers/esecuzione_verbali.py.
class VerbaliApi {
  VerbaliApi(this.api, this.contratto);

  final ApiClient api;
  final String contratto;

  static const radice = '/api/v1/esecuzione/verbali';
  String get base => '$radice/$contratto';

  Future<Map<String, dynamic>> pagina() async => await api.get(base) as Map<String, dynamic>;
}

/// Procedimento → Esecuzione → Verbali e ordini: in alto i termini dei lavori, poi gli avvisi e il registro. Un verbale si registra
/// (quello del direttore dei lavori, con il suo file) o si compila in AURA e si fa firmare fuori.
class VerbaliEsecuzione extends StatefulWidget {
  const VerbaliEsecuzione({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<VerbaliEsecuzione> createState() => _VerbaliEsecuzioneState();
}

class _VerbaliEsecuzioneState extends State<VerbaliEsecuzione> {
  Map<String, dynamic>? _d;
  Object? _errore;
  bool _occupato = false;
  final _durata = TextEditingController();
  final Set<String> _nonRiportare = {};

  VerbaliApi get _api => VerbaliApi(apiDi(context), widget.contrattoId);

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _durata.dispose();
    super.dispose();
  }

  Future<void> _carica() async {
    try {
      final d = await _api.pagina();
      if (mounted) _mostra(d);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _mostra(Map<String, dynamic> d) => setState(() {
        _d = d;
        _errore = null;
      });

  Future<void> _fai(Future<dynamic> Function() f, String fatto) async {
    setState(() => _occupato = true);
    try {
      final d = await f();
      if (!mounted) return;
      _mostra(d as Map<String, dynamic>);
      mostraMessaggio(context, fatto);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _salvaDurata() async {
    final n = int.tryParse(_durata.text.trim());
    if (n == null || n < 1) return mostraMessaggio(context, 'Scrivi i giorni con un numero, per esempio 120');
    await _fai(() => _api.api.put('${_api.base}/durata', {'giorni': n}), 'Durata scritta nel contratto');
  }

  Future<void> _nuovo({required bool compila}) async {
    final d = await showDialog<Map<String, dynamic>>(
        context: context, barrierDismissible: false, builder: (_) => FinestraVerbale(api: _api, pagina: _d!, compila: compila));
    if (d != null && mounted) _mostra(d);
  }

  Future<void> _apri(Map<String, dynamic> v) async {
    await showDialog<void>(
        context: context, builder: (_) => DettaglioVerbale(api: _api, pagina: _d!, id: '${v['id']}', modificabile: _modificabile, cambiata: (d) => _mostra(d)));
    if (mounted) await _carica();
  }

  bool get _modificabile => _d?['modificabile'] == true && !soloConsultazione(context);

  @override
  Widget build(BuildContext context) {
    if (_errore != null) {
      return Center(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
        Text('$_errore', textAlign: TextAlign.center),
        TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
      ]));
    }
    final d = _d;
    if (d == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final daRiportare = (d['da_riportare'] as List).cast<Map<String, dynamic>>();
    final controlli = (d['controlli'] as List).cast<Map<String, dynamic>>();
    return ListView(padding: const EdgeInsets.all(12), children: [
      Avvisi(d['avvisi'] as List),
      if ((d['avvisi'] as List).isNotEmpty) const SizedBox(height: 12),
      _termini(context, d),
      if (daRiportare.isNotEmpty) _riporta(context, daRiportare, d['puo_riportare'] == true),
      if (controlli.isNotEmpty) _controlli(context, controlli),
      _registro(context, (d['verbali'] as List).cast<Map<String, dynamic>>()),
    ]);
  }

  // --- termini

  Widget _voce(String nome, String valore, {String? nota, Color? colore}) {
    final t = Theme.of(context).textTheme;
    return SizedBox(
      width: 168,
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(nome, style: t.bodySmall),
        Text(valore, style: t.titleMedium?.copyWith(color: colore)),
        if (nota != null) Text(nota, style: t.bodySmall),
      ]),
    );
  }

  static String _giorni(Object? n) => n == 1 ? '1 giorno' : '$n giorni';

  (String, String, bool) _stato(Map<String, dynamic> t) {
    final n = t['giorni'] as int?;
    if (t['finiti'] == true) {
      final fine = formatData(t['ultimazione']);
      return ('Ultimati il', fine, n != null && n < 0);
    }
    if (n == null) return ('Giorni che mancano', 'Non calcolabili', false);
    return n < 0 ? ('In ritardo di', _giorni(-n), true) : ('Mancano', _giorni(n), false);
  }

  Widget _termini(BuildContext context, Map<String, dynamic> d) {
    final t = d['termini'] as Map<String, dynamic>, fonti = t['fonti'] as Map, tema = Theme.of(context);
    final (titolo, valore, male) = _stato(t);
    final n = t['giorni'] as int?;
    String? fonte(String k) => fonti[k] == 'scheda' ? 'da CRE e collaudo' : null;
    final ordini = (d['termini_ordini'] as Map).values.cast<Map<String, dynamic>>();
    return Sezione(
      titolo: 'Termini',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 16, runSpacing: 12, children: [
          _voce('Consegna', t['consegna'] == null ? 'Manca' : formatData(t['consegna']), nota: fonte('consegna')),
          _voce('Durata', t['durata_giorni'] == null ? 'Manca' : _giorni(t['durata_giorni'])),
          _voce('Sospensioni', _giorni(t['giorni_sospensione']),
              nota: t['sospeso_dal'] != null ? 'aperta dal ${formatData(t['sospeso_dal'])}' : fonte('sospensione')),
          _voce('Proroghe', _giorni(t['giorni_proroga']), nota: fonte('proroga')),
          _voce('Scadenza', t['scadenza'] == null ? 'Non calcolabile' : formatData(t['scadenza']),
              nota: t['scadenza_provvisoria'] == null ? null : '${formatData(t['scadenza_provvisoria'])} riprendendo oggi'),
          _voce(titolo, valore,
              colore: male ? tema.colorScheme.error : null,
              nota: t['finiti'] == true && n != null
                  ? (n < 0 ? 'in ritardo di ${_giorni(-n)}' : n == 0 ? 'nell\'ultimo giorno utile' : '${_giorni(n)} prima della scadenza')
                  : null),
        ]),
        for (final a in t['avvisi'] as List)
          Padding(padding: const EdgeInsets.only(top: 6), child: Text('$a', style: tema.textTheme.bodySmall)),
        if (t['durata_giorni'] == null && d['durata_scrivibile'] == true && _modificabile)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              SizedBox(
                width: 200,
                child: TextField(
                  key: const Key('durata'),
                  controller: _durata,
                  keyboardType: TextInputType.number,
                  onSubmitted: (_) => _salvaDurata(),
                  decoration: const InputDecoration(labelText: 'Durata del contratto, in giorni', isDense: true, border: OutlineInputBorder()),
                ),
              ),
              FilledButton(onPressed: _occupato ? null : _salvaDurata, child: const Text('Scrivi nel contratto')),
            ]),
          ),
        for (final o in ordini)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text('${o['nome']}: consegna ${o['consegna'] == null ? 'manca' : formatData(o['consegna'])}, '
                '${o['scadenza'] == null ? 'scadenza non calcolabile' : 'scadenza ${formatData(o['scadenza'])}'}'
                '${o['ultimazione'] == null ? '' : ', ultimato il ${formatData(o['ultimazione'])}'}'),
          ),
      ]),
    );
  }

  // --- scheda CRE e collaudo

  static String _valore(Object? v) => v == null ? 'vuoto' : v is num ? _giorni(v) : formatData(v);

  Widget _riporta(BuildContext context, List<Map<String, dynamic>> righe, bool puo) {
    final scelte = [for (final r in righe) if (!_nonRiportare.contains(r['campo'])) r];
    return Sezione(
      titolo: 'Date da riportare in «CRE e collaudo»',
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('I verbali dicono una cosa, la scheda «CRE e collaudo» un\'altra. AURA non cambia niente da sola: scegli che cosa riportare.'),
        for (final r in righe)
          CheckboxListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            value: !_nonRiportare.contains(r['campo']),
            title: Text('${r['nome']}: ${_valore(r['proposto'])}'),
            subtitle: Text('Ora nella scheda: ${_valore(r['attuale'])}'),
            onChanged: !_modificabile || !puo
                ? null
                : (v) => setState(() => v == true ? _nonRiportare.remove(r['campo']) : _nonRiportare.add('${r['campo']}')),
          ),
        if (puo)
          AzioneModifica(
            child: FilledButton(
              onPressed: _occupato || !_modificabile || scelte.isEmpty
                  ? null
                  : () => _fai(
                      () => _api.api.post('${_api.base}/riporta', {
                            'campi': [for (final r in scelte) {'campo': r['campo'], 'attuale': r['attuale'], 'proposto': r['proposto']}]
                          }),
                      'Scheda «CRE e collaudo» aggiornata'),
              child: const Text('Riporta le date scelte'),
            ),
          )
        else
          const Text('Per riportarle serve il permesso «Usa» sulla scheda «CRE e collaudo».'),
      ]),
    );
  }

  // --- controlli

  Widget _controlli(BuildContext context, List<Map<String, dynamic>> controlli) {
    final c = Theme.of(context).colorScheme;
    return Sezione(
      titolo: 'Che cosa controllare',
      azioni: [
        ScaricaTabella.mappe(
            titolo: 'Avvisi sui verbali', elenco: controlli, colonne: const {'Gravità': 'livello', 'Avviso': 'testo', 'Riferimento': 'norma'}),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        for (final x in controlli)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 4),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Icon(
                switch (x['livello']) { 'errore' => Icons.error_outline, 'attenzione' => Icons.warning_amber_outlined, _ => Icons.info_outline },
                size: 20,
                color: switch (x['livello']) { 'errore' => c.error, 'attenzione' => c.tertiary, _ => c.outline },
                semanticLabel: switch (x['livello']) { 'errore' => 'Errore', 'attenzione' => 'Attenzione', _ => 'Nota' },
              ),
              const SizedBox(width: 8),
              Expanded(child: Text('${x['testo']}${x['norma'] == null ? '' : ' (${x['norma']})'}')),
            ]),
          ),
      ]),
    );
  }

  // --- registro

  static String _tipo(Map<String, dynamic> v) => [v['tipo_nome'], if (v['modalita_nome'] != null) '${v['modalita_nome']}'.toLowerCase()].join(' ');

  Widget _registro(BuildContext context, List<Map<String, dynamic>> verbali) {
    final tema = Theme.of(context);
    Widget stato(Map<String, dynamic> v) => Text('${v['stato_nome']}',
        style: switch (v['stato']) {
          'annullato' => TextStyle(color: tema.colorScheme.outline, decoration: TextDecoration.lineThrough),
          'bozza' => TextStyle(color: tema.colorScheme.tertiary),
          _ => null,
        });
    return Sezione(
      titolo: 'Verbali e ordini',
      azioni: [
        ScaricaTabella.mappe(titolo: 'Verbali e ordini', elenco: verbali, colonne: const {
          'Data': 'data', 'Tipo': 'tipo_nome', 'Genere': 'modalita_nome', 'Numero': 'numero', 'Oggetto': 'oggetto', 'Stato': 'stato_nome', 'Giorni': 'giorni',
          'Motivo': 'motivo', 'Riferimento': 'riferimento', 'Ordine di lavoro': 'ordine', 'File firmato': 'firmato', 'Fase': 'fase',
          'Motivo dell\'annullamento': 'motivo_annullamento',
        }),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 8, runSpacing: 8, children: [
          AzioneModifica(
            child: FilledButton.icon(
                key: const Key('registra-verbale'),
                onPressed: _d!['modificabile'] != true ? null : () => _nuovo(compila: false),
                icon: const Icon(Icons.upload_file_outlined),
                label: const Text('Registra un verbale')),
          ),
          AzioneModifica(
            child: OutlinedButton.icon(
                key: const Key('compila-verbale'),
                onPressed: _d!['modificabile'] != true ? null : () => _nuovo(compila: true),
                icon: const Icon(Icons.edit_document),
                label: const Text('Compila in AURA')),
          ),
        ]),
        if (_d!['modificabile'] != true)
          const Padding(padding: EdgeInsets.only(top: 6), child: Text('Puoi leggere questi verbali, ma modifichi solo quelli dei tuoi contratti.')),
        const SizedBox(height: 8),
        if (verbali.isEmpty)
          const Text('Non c\'è ancora nessun verbale. «Registra un verbale» serve se il direttore dei lavori lo ha già fatto: bastano i dati e il file firmato. '
              '«Compila in AURA» prepara il testo con i dati del contratto, da far firmare. Si comincia dalla consegna.')
        else
          LayoutBuilder(builder: (context, vincoli) {
            if (vincoli.maxWidth < 700) {
              return Column(children: [
                for (final v in verbali)
                  ListTile(
                    key: Key('verbale-${v['id']}'),
                    contentPadding: EdgeInsets.zero,
                    title: Text('${_tipo(v)} n. ${v['numero']}'),
                    subtitle: Text('${formatData(v['data'])} · ${v['oggetto']}'),
                    trailing: stato(v),
                    onTap: () => _apri(v),
                  ),
              ]);
            }
            return SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: TabellaLettura(DataTable(
                columnSpacing: 20,
                columns: [for (final c in const ['Data', 'Tipo', 'Numero', 'Oggetto', 'Stato', 'File firmato', 'Scheda']) DataColumn(label: Text(c))],
                rows: [
                  for (final v in verbali)
                    DataRow(cells: [
                      DataCell(Text(formatData(v['data']))),
                      DataCell(Text(_tipo(v))),
                      DataCell(Text('${v['numero']}${v['ordine'] == null ? '' : ' (${v['ordine']})'}')),
                      DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 320), child: Text('${v['oggetto']}', overflow: TextOverflow.ellipsis))),
                      DataCell(stato(v)),
                      DataCell(Text(v['firmato'] == null ? 'Manca' : 'Sì')),
                      DataCell(TextButton(key: Key('verbale-${v['id']}'), onPressed: () => _apri(v), child: const Text('Apri'))),
                    ]),
                ],
              )),
            );
          }),
      ]),
    );
  }
}
