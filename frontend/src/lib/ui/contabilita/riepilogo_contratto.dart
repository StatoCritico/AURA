import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune.dart';
import 'fatture_comuni.dart';
import 'fatture_scheda.dart';
import '../procedimento/economico.dart' show ImportiAMano;
import 'riepilogo.dart';

/// Il riepilogo di un contratto: limiti distinti per lavori e somme a disposizione, spesa per voce, fatture classificate, incarichi
/// collegati, avanzamento con i residui, quadratura e importi scritti a mano. Il quadro si scrive in Procedimento → Quadro economico.
class RiepilogoContratto extends StatefulWidget {
  const RiepilogoContratto({super.key, required this.contrattoId});

  final int contrattoId;

  @override
  State<RiepilogoContratto> createState() => _RiepilogoContrattoState();
}

class _RiepilogoContrattoState extends State<RiepilogoContratto> {
  Map<String, dynamic>? _d;
  Object? _errore;
  String? _ordine, _gruppo;
  bool _tutte = false;

  String get _url => '$baseContabilita/contratti/${widget.contrattoId}';

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await context.read<ApiClient>().get('$_url/quadro') as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _d = r;
        _errore = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _fai(Future<Object?> Function(ApiClient api) azione) async {
    try {
      await azione(context.read<ApiClient>());
      if (mounted) await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _d;
    if (_errore != null) return Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error));
    if (d == null) return const LinearProgressIndicator();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _limiti(context, d),
      _voci(context, d),
      _fatture(d),
      _collegati(context, d),
      _avanzamento(context, d),
      _quadratura(d),
      if ((d['applicativi'] as List).isNotEmpty)
        Sezione(
          titolo: 'Contratti applicativi',
          child: Column(children: [for (final a in d['applicativi'] as List) _Riga('${a['codice']}', [a['importo'] == null ? 'importo non indicato' : '${euro(a['importo'])} €'])]),
        ),
      ImportiAMano(contrattoId: '${widget.contrattoId}', cambiato: _carica),
    ]);
  }

  Widget _avanzamento(BuildContext context, Map<String, dynamic> d) {
    final ordini = (d['ordini'] as List).cast<Map<String, dynamic>>();
    final ordine = ordini.where((o) => o['id'] == _ordine).firstOrNull;
    final a = (ordine?['avanzamento'] ?? d['avanzamento']) as Map<String, dynamic>;
    final residui = a['residui'] as Map, fonti = a['fonti'] as Map, percentuali = a['percentuali'] as Map;
    String? importo(Object? v) => v == null ? null : '${euro(v)} €';
    return Sezione(
      titolo: 'Avanzamento',
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (ordini.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: DropdownMenu<String?>(
              label: const Text('Contratto o ordine di lavoro'),
              initialSelection: _ordine,
              width: 300,
              menuHeight: 360,
              requestFocusOnTap: false,
              dropdownMenuEntries: [
                const DropdownMenuEntry(value: null, label: 'Tutto il contratto'),
                for (final o in ordini) DropdownMenuEntry(value: '${o['id']}', label: 'OdL ${'${o['numero']}'.padLeft(2, '0')}${o['oggetto'] == null ? '' : ' – ${o['oggetto']}'}'),
              ],
              onSelected: (v) => setState(() => _ordine = v),
            ),
          ),
        Dati([
          ('Affidato', importo(a['affidato']) ?? 'non indicato'),
          if ((num.tryParse('${a['varianti']}') ?? 0) != 0) ...[
            ('Varianti', importo(a['varianti'])),
            ('Contratto e varianti', importo(a['aggiornato'])),
          ],
          ('Revisione dei prezzi, a parte', importo(a['revisione_prezzi'])),
          ('PDF da confermare, a parte', importo(a['da_confermare'])),
        ]),
        const SizedBox(height: 8),
        for (final (k, n) in const [
          ('contabilizzato', 'Contabilizzato'), ('certificato', 'Certificato'), ('fatturato', 'Fatturato'), ('liquidato', 'Liquidato'), ('pagato', 'Pagato'), //
        ])
          Barra(nome: n, importo: a[k], percento: percentuali[k], fonte: a[k] == null ? null : fonti[k] as String?, altezza: 12),
        const SizedBox(height: 12),
        Text('Residui', style: Theme.of(context).textTheme.titleSmall),
        const SizedBox(height: 6),
        Dati([
          ('Da contabilizzare', importo(residui['da_contabilizzare'])),
          ('Da fatturare, sul ${a['residuo_da_fatturare_su']}', importo(residui['da_fatturare'])),
          ('Da liquidare', importo(residui['da_liquidare'])),
          ('Da pagare', importo(residui['da_pagare'])),
          ('Residuo del contratto', importo(residui['contrattuale'])),
        ]),
        for (final n in a['note'] as List) Padding(padding: const EdgeInsets.only(top: 8), child: Text('$n')),
        const SizedBox(height: 8),
        Text('Importi IVA esclusa; le note di credito sono sottratte.', style: Theme.of(context).textTheme.bodySmall),
      ]),
    );
  }

  Widget _quadratura(Map<String, dynamic> d) {
    final v = (d['quadratura'] as List).cast<Map<String, dynamic>>();
    final daGuardare = v.where((x) => x['esito'] == 'errore' || x['esito'] == 'attenzione').toList();
    final (_, _, nome) = aspettoEsito(context, '${d['semaforo']}');
    return Sezione(
      titolo: 'Quadratura: ${nome.toLowerCase()}',
      azioni: [TextButton(key: const ValueKey('tutte-le-verifiche'), onPressed: () => setState(() => _tutte = !_tutte), child: Text(_tutte ? 'Solo da guardare' : 'Tutte le ${v.length} verifiche'))],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (!_tutte && daGuardare.isEmpty) RigaVerifica(esito: '${d['semaforo']}', testo: 'Nessuna differenza nelle verifiche che si possono fare'),
        for (final x in _tutte ? v : daGuardare)
          RigaVerifica(esito: '${x['esito']}', titolo: '${x['titolo']}', testo: '${x['spiegazione']}', differenza: x['differenza']),
        if (_tutte) Text('Tolleranza: ${euro(d['tolleranza'])} €, si cambia nella scheda Fatture.', style: Theme.of(context).textTheme.bodySmall),
      ]),
    );
  }

  Widget _limiti(BuildContext context, Map<String, dynamic> d) {
    final r = d['riepilogo'] as Map<String, dynamic>;
    final verifiche = (r['verifiche'] as List).cast<Map<String, dynamic>>();
    final testi = Theme.of(context).textTheme;
    String importo(Object? v) => v == null ? 'non indicato' : '${euro(v)} €';
    return Sezione(
      titolo: 'Limiti: ${aspettoEsito(context, '${r['semaforo']}').$3.toLowerCase()}',
      azioni: [
        AzioneModifica(
          child: PopupMenuButton<String>(
            key: const ValueKey('scarica-riepilogo'),
            tooltip: 'Scarica il riepilogo',
            icon: const Icon(Icons.download_outlined),
            onSelected: (f) => salvaFile(context.read<ApiClient>(), '$_url/quadro/documento', 'riepilogo.$f', query: {'formato': f}),
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'pdf', child: Text('PDF')),
              PopupMenuItem(value: 'xlsx', child: Text('Excel')),
              PopupMenuItem(value: 'ods', child: Text('OpenOffice o LibreOffice')),
              PopupMenuItem(value: 'csv', child: Text('Fatture classificate in CSV')),
            ],
          ),
        ),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (r['quadro'] != null) Text('Quadro vigente: ${r['quadro']}', style: testi.bodySmall),
        const SizedBox(height: 8),
        for (final g in (r['gruppi'] as List).cast<Map<String, dynamic>>())
          Padding(
            padding: const EdgeInsets.only(bottom: 16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Row(children: [
                IconaEsito('${g['esito']}'),
                const SizedBox(width: 8),
                Expanded(child: Text('${g['nome']}', style: testi.titleSmall)),
              ]),
              Barra(nome: 'Fatturato', importo: g['fatturato'], percento: g['percentuale'], altezza: 12),
              Dati([
                ('Limite', importo(g['importo'])),
                if (g['codice'] == 'somme' && r['economie'] != null) ('di cui economie da ribasso', importo(r['economie'])),
                if (g['impegnato'] != null) (g['codice'] == 'lavori' ? 'Contratto e varianti' : 'Incarichi collegati', importo(g['impegnato'])),
                ('Residuo', importo(g['residuo'])),
              ]),
            ]),
          ),
        for (final v in verifiche)
          if (v['esito'] != 'ok') RigaVerifica(esito: '${v['esito']}', titolo: '${v['titolo']}', testo: '${v['spiegazione']}', differenza: v['differenza']),
        Text('Importi IVA esclusa. I due limiti si verificano separatamente: quello che avanza in uno non copre l\'altro.', style: testi.bodySmall),
      ]),
    );
  }

  Widget _voci(BuildContext context, Map<String, dynamic> d) {
    final voci = ((d['riepilogo'] as Map)['voci'] as List).cast<Map<String, dynamic>>();
    if (voci.isEmpty) return const SizedBox.shrink();
    return Sezione(
      titolo: 'Spesa per voce',
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        for (final v in voci)
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Padding(padding: const EdgeInsets.only(top: 5, right: 8), child: IconaEsito('${v['esito']}', dimensione: 18)),
            Expanded(
              child: _Riga([if (v['codice'] != 'A' && v['codice'] != '') '${v['codice']}', '${v['nome']}'].join(' '), [
                v['importo'] == null ? 'senza importo' : 'importo ${euro(v['importo'])} €',
                if (v['impegnato'] != null) 'impegnato ${euro(v['impegnato'])} €',
                'fatturato ${euro(v['fatturato'])} €',
                if (v['residuo'] != null) 'residuo ${euro(v['residuo'])} €',
              ]),
            ),
          ]),
        Text('Le voci affidate si verificano insieme: le fatture del contratto non distinguono lavori e sicurezza.', style: Theme.of(context).textTheme.bodySmall),
      ]),
    );
  }

  List<Map<String, dynamic>> _vociPossibili(Map<String, dynamic> d) => (d['voci_possibili'] as List).cast<Map<String, dynamic>>();

  Future<void> _voceFattura(Map<String, dynamic> d, Map<String, dynamic> f) async {
    final v = await showDialog<Object>(
        context: context,
        builder: (_) => _ScegliVoce(titolo: 'Voce della fattura n. ${f['numero']}', voci: _vociPossibili(d), scelta: f['origine'] == 'scelta' ? f['voce'] as String? : null));
    if (v is String && mounted) await _fai((api) => api.put('$baseContabilita/quote/${f['id']}/voce', {'voce': v.isEmpty ? null : v}));
  }

  Widget _fatture(Map<String, dynamic> d) {
    final r = d['riepilogo'] as Map<String, dynamic>;
    final tutte = (r['fatture'] as List).cast<Map<String, dynamic>>();
    final gruppi = {for (final g in r['gruppi'] as List) '${g['codice']}': '${g['nome']}', 'nessuno': 'Da scegliere'};
    String gruppo(Map<String, dynamic> f) => '${f['gruppo'] ?? 'nessuno'}';
    final conteggi = {for (final g in gruppi.keys) g: tutte.where((f) => gruppo(f) == g).length};
    final scelte = [for (final f in tutte) if (_gruppo == null || gruppo(f) == _gruppo) f];
    final origini = r['origini'] as Map;
    final apre = vedeScheda(context, 'contabilita', 'Fatture');
    return Sezione(
      titolo: 'Fatture classificate',
      child: tutte.isEmpty
          ? const Text('Nessuna fattura collegata: si caricano in Contabilità → Fatture.')
          : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Wrap(spacing: 8, runSpacing: 4, children: [
                for (final g in gruppi.entries)
                  if (conteggi[g.key]! > 0)
                    FilterChip(
                        label: Text('${g.value}: ${conteggi[g.key]}'), selected: _gruppo == g.key, onSelected: (v) => setState(() => _gruppo = v ? g.key : null)),
              ]),
              Align(
                alignment: Alignment.centerLeft,
                child: ScaricaTabella.mappe(titolo: 'Fatture classificate', elenco: scelte, colonne: {
                  'Numero': 'numero', 'Data': 'data', 'Fornitore': 'fornitore', 'Importo €': (f) => numero(f['importo']), 'Gruppo': (f) => gruppi['${f['gruppo'] ?? 'nessuno'}'],
                  'Voce': 'voce', 'Contratto': 'contratto', 'Stato': 'stato_nome', 'Da confermare': 'da_confermare',
                }),
              ),
              for (final f in scelte)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text('n. ${'${f['numero']}'.isEmpty ? '–' : f['numero']} del ${giorno(f['data'])} · ${euro(f['importo'])} €'),
                  subtitle: Text([
                    '${gruppi[gruppo(f)]}${f['voce'] == null ? '' : ', voce ${f['voce']}'} (${origini[f['origine']]})',
                    if (f['propria'] != true) '${f['contratto']}',
                    if (f['fornitore'] != null) '${f['fornitore']}',
                    f['da_confermare'] == true ? 'da confermare, non contata' : '${f['stato_nome']}'.toLowerCase(),
                    if (f['proposta'] == true) 'abbinamento da confermare',
                  ].join(' · ')),
                  onTap: !apre
                      ? null
                      : () async {
                          final api = context.read<ApiClient>();
                          await Navigator.push<void>(
                              context,
                              MaterialPageRoute(
                                  builder: (c) => PermessoScheda.di(c, 'contabilita', 'Fatture', child: SchedaFattura(api: api, id: '${f['fattura_id']}'))));
                          if (mounted) await _carica();
                        },
                  trailing: f['origine'] == 'incarico'
                      ? null
                      : AzioneModifica(
                          child: IconButton(
                              key: ValueKey('voce-${f['id']}'), icon: const Icon(Icons.label_outline), tooltip: 'Cambia la voce', onPressed: () => _voceFattura(d, f))),
                ),
            ]),
    );
  }

  Widget _collegati(BuildContext context, Map<String, dynamic> d) {
    final elenco = (d['collegati'] as List).cast<Map<String, dynamic>>().where((c) => c['applicativo'] != true).toList();
    final nomi = {for (final v in _vociPossibili(d)) v['codice']: '${v['descrizione']}'};
    Future<void> apri([Map<String, dynamic>? c]) async {
      final fatto = await showDialog<Object>(
          context: context, builder: (_) => _FinestraCollegato(api: context.read<ApiClient>(), url: '$_url/collegati', voci: _vociPossibili(d), collegato: c));
      if (fatto != null && mounted) await _carica();
    }

    return Sezione(
      titolo: 'Incarichi e servizi nelle somme a disposizione',
      azioni: [
        AzioneModifica(
            child: TextButton.icon(key: const ValueKey('aggiungi-collegato'), onPressed: apri, icon: const Icon(Icons.add), label: const Text('Aggiungi un contratto'))),
        ScaricaTabella.mappe(titolo: 'Incarichi e servizi', elenco: elenco, colonne: {
          'Codice': 'codice', 'Titolo': 'titolo', 'Ruoli': 'ruoli', 'Operatore': 'operatore', 'Importo €': (c) => numero(c['importo']), 'Voce': 'voce',
          'Percentuale': (c) => numero(c['percentuale']), 'Escluso': 'escluso',
        }),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(
            elenco.isEmpty
                ? 'Nessuno. Arrivano da soli gli incarichi che hanno un ruolo su questo contratto (Procedimento → Collegamenti); gli altri si aggiungono qui.'
                : 'Le loro fatture si contano nella voce indicata. La voce viene dal ruolo, finché non la scegli tu.',
            style: Theme.of(context).textTheme.bodySmall),
        for (final c in elenco)
          ListTile(
            contentPadding: EdgeInsets.zero,
            leading: Icon(c['escluso'] == true ? Icons.remove_circle_outline : c['conta'] == true ? Icons.badge_outlined : Icons.help_outline),
            title: Text([c['codice'], c['titolo']].where((x) => x != null).join(' – ')),
            subtitle: Text([
              if ((c['ruoli'] as List).isNotEmpty) (c['ruoli'] as List).join(', '),
              if (c['operatore'] != null) '${c['operatore']}',
              c['importo'] == null ? 'importo non indicato' : '${euro(c['importo'])} €',
              if (c['escluso'] == true) 'tolto dal riepilogo' else ...[
                c['voce'] == null ? 'voce da scegliere' : 'voce ${c['voce']}${nomi[c['voce']] == null ? '' : ' (${nomi[c['voce']]})'}',
                if ('${c['percentuale']}' != '100' && '${c['percentuale']}' != '100.00') 'per il ${euro(c['percentuale'])}%',
                if (c['conta'] != true) 'serve ${c['serviti']} contratti: indica la parte che riguarda questo, per ora non è contato',
              ],
            ].join(' · ')),
            trailing: AzioneModifica(
                child: IconButton(key: ValueKey('collegato-${c['id']}'), icon: const Icon(Icons.edit_outlined), tooltip: 'Voce e parte', onPressed: () => apri(c))),
          ),
      ]),
    );
  }
}

/// La voce del quadro: vuota = la sceglie AURA.
class _ScegliVoce extends StatelessWidget {
  const _ScegliVoce({required this.titolo, required this.voci, this.scelta});

  final String titolo;
  final List<Map<String, dynamic>> voci;
  final String? scelta;

  @override
  Widget build(BuildContext context) => SimpleDialog(title: Text(titolo), children: [
        for (final (codice, nome) in [('', 'Classifica AURA'), for (final v in voci) ('${v['codice']}', '${v['codice']} ${v['descrizione']}')])
          SimpleDialogOption(
            onPressed: () => Navigator.pop(context, codice),
            child: Row(children: [
              Icon((scelta ?? '') == codice ? Icons.radio_button_checked : Icons.radio_button_unchecked, size: 20),
              const SizedBox(width: 12),
              Expanded(child: Text(nome)),
            ]),
          ),
      ]);
}

class _FinestraCollegato extends StatefulWidget {
  const _FinestraCollegato({required this.api, required this.url, required this.voci, this.collegato});

  final ApiClient api;
  final String url;
  final List<Map<String, dynamic>> voci;
  final Map<String, dynamic>? collegato;

  @override
  State<_FinestraCollegato> createState() => _FinestraCollegatoState();
}

class _FinestraCollegatoState extends State<_FinestraCollegato> {
  final _contratto = ContrattoScelto();
  late final _parte = TextEditingController(text: inCasella(widget.collegato?['percentuale'] ?? '100'));
  late String? _voce = widget.collegato?['voce'] as String?;
  late bool _escluso = widget.collegato?['escluso'] == true;

  @override
  void dispose() {
    _contratto.dispose();
    _parte.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.collegato;
    final voci = [for (final v in widget.voci) if (v['sezione'] != 'A' || v['codice'] == 'A4') v];
    return FinestraModulo(
      titolo: c == null ? 'Aggiungi un contratto' : '${c['codice']}',
      salva: () async {
        final id = c?['id'] ?? _contratto.id;
        if (id == null) throw ApiException(422, 'Scegli il contratto');
        await widget.api.put('${widget.url}/$id', {'voce': _voce, 'percentuale': numeroApi(_parte.text), 'escluso': _escluso});
        return true;
      },
      contenuto: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (c == null) ...[
          MultiProvider(providers: [
            Provider<ApiClient>.value(value: widget.api),
            ChangeNotifierProvider<ContrattoScelto>.value(value: _contratto),
          ], child: const SceltaContratto()),
          const SizedBox(height: 12),
        ],
        DropdownButtonFormField<String?>(
          key: const ValueKey('voce-collegato'),
          initialValue: voci.any((v) => v['codice'] == _voce) ? _voce : null,
          isExpanded: true,
          decoration: const InputDecoration(labelText: 'Voce del quadro', isDense: true, border: OutlineInputBorder()),
          items: [
            const DropdownMenuItem(child: Text('Dal ruolo')),
            for (final v in voci) DropdownMenuItem(value: '${v['codice']}', child: Text('${v['codice']} ${v['descrizione']}', overflow: TextOverflow.ellipsis)),
          ],
          onChanged: (v) => setState(() => _voce = v),
        ),
        const SizedBox(height: 12),
        SizedBox(
          width: 260,
          child: TextField(
              controller: _parte,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: const InputDecoration(
                  labelText: 'Parte che riguarda questo contratto', suffixText: '%', helperText: 'Meno di 100 se l\'incarico serve più lavori', helperMaxLines: 2, isDense: true)),
        ),
        if (c != null) ...[
          CheckboxListTile(
            value: _escluso,
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: const Text('Togli dal riepilogo'),
            onChanged: (v) => setState(() => _escluso = v ?? false),
          ),
          if (c['confermato'] == true || c['escluso'] == true)
            TextButton(
              onPressed: () async {
                try {
                  await widget.api.delete('${widget.url}/${c['id']}');
                  if (context.mounted) Navigator.pop(context, true);
                } catch (e) {
                  if (context.mounted) mostraErrore(context, e);
                }
              },
              child: Text(c['da_ruolo'] == true ? 'Torna alla proposta di AURA' : 'Elimina il collegamento'),
            ),
        ],
      ]),
    );
  }
}

/// Un testo e i suoi valori, che vanno sotto se lo spazio non basta.
class _Riga extends StatelessWidget {
  const _Riga(this.testo, this.valori);

  final String testo;
  final List<String> valori;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 5),
        child: LayoutBuilder(builder: (context, v) {
          final numeri = Text(valori.join(' · '), textAlign: TextAlign.end);
          return spazioStretto(context, v.maxWidth)
              ? Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(testo, style: const TextStyle(fontWeight: FontWeight.w600)), Text(valori.join(' · '))])
              : Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Expanded(child: Text(testo)), const SizedBox(width: 16), Expanded(child: numeri)]);
        }),
      );
}
