import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'comune.dart';
import 'fatture_comuni.dart';
import 'fatture_scheda.dart';
import 'quadro.dart';
import 'quadro_versione.dart';

/// Il contratto: avanzamento con le barre, residui, quadratura, versioni del quadro economico, OdL e fatture.
class QuadroContratto extends StatefulWidget {
  const QuadroContratto({super.key, required this.contrattoId});

  final int contrattoId;

  @override
  State<QuadroContratto> createState() => _QuadroContrattoState();
}

class _QuadroContrattoState extends State<QuadroContratto> {
  Map<String, dynamic>? _d;
  Object? _errore;
  String? _ordine, _versione;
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
        if (!(r['quadri'] as List).any((q) => q['id'] == _versione)) _versione = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _nuova(Map<String, dynamic> d, [Map<String, dynamic>? da]) async {
    final r = await showDialog<Object>(context: context, builder: (_) => FinestraNuovaVersione(api: context.read<ApiClient>(), url: '$_url/quadri', dati: d, da: da));
    if (r is Map && mounted) {
      setState(() => _versione = '${r['id']}');
      await _carica();
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _d;
    if (_errore != null) return Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error));
    if (d == null) return const LinearProgressIndicator();
    final quadri = (d['quadri'] as List).cast<Map<String, dynamic>>();
    final scelta = quadri.where((q) => q['id'] == _versione).firstOrNull ?? quadri.where((q) => q['vigente'] == true).firstOrNull ?? quadri.lastOrNull;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _avanzamento(context, d),
      _quadratura(d),
      if (quadri.isEmpty)
        Sezione(
          titolo: 'Quadro economico',
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Il contratto non ha ancora un quadro economico. AURA lo prepara con le voci previste e con gli importi che conosce dal contratto e dal modulo del '
                'RUP; gli altri restano vuoti.'),
            const SizedBox(height: 12),
            AzioneModifica(
              child: FilledButton.icon(
                  key: const ValueKey('nuovo-quadro'), onPressed: () => _nuova(d), icon: const Icon(Icons.add), label: const Text('Prepara il quadro economico')),
            ),
          ]),
        )
      else ...[
        Sezione(
          titolo: 'Quadro economico',
          azioni: [
            AzioneModifica(
              child: TextButton.icon(
                  key: const ValueKey('nuova-versione'), onPressed: () => _nuova(d, scelta), icon: const Icon(Icons.copy_outlined), label: const Text('Nuova versione')),
            ),
          ],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Wrap(spacing: 8, runSpacing: 4, children: [
              for (final q in quadri)
                ChoiceChip(
                  label: Text('${q['versione']}. ${q['nome']}${q['vigente'] == true ? ' (vigente)' : ''}'),
                  selected: q['id'] == scelta?['id'],
                  onSelected: (_) => setState(() => _versione = '${q['id']}'),
                ),
            ]),
            const SizedBox(height: 12),
            if (scelta != null)
              VersioneQuadro(key: ValueKey('versione-${scelta['id']}-${scelta['updated_at']}'), quadro: scelta, dati: d, cambiato: _carica),
          ]),
        ),
        _voci(context, d),
      ],
      if ((d['confronto'] as List?)?.any((x) => (num.tryParse('${x['differenza']}') ?? 0) != 0) ?? false)
        Sezione(
          titolo: 'Differenze rispetto a «${d['confronto_con']}»',
          child: Column(children: [
            for (final x in d['confronto'] as List)
              if ((num.tryParse('${x['differenza']}') ?? 0) != 0)
                _Riga('${x['codice']} ${x['descrizione']}', ['${euro(x['prima'])} → ${euro(x['dopo'])}', '${(num.tryParse('${x['differenza']}') ?? 0) > 0 ? '+' : ''}${euro(x['differenza'])} €']),
          ]),
        ),
      if ((d['applicativi'] as List).isNotEmpty)
        Sezione(
          titolo: 'Contratti applicativi',
          child: Column(children: [for (final a in d['applicativi'] as List) _Riga('${a['codice']}', [a['importo'] == null ? 'importo non indicato' : '${euro(a['importo'])} €'])]),
        ),
      _fatture(d),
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
      azioni: [
        AzioneModifica(
          child: PopupMenuButton<String>(
            tooltip: 'Scarica il documento',
            icon: const Icon(Icons.download_outlined),
            onSelected: (f) => salvaFile(context.read<ApiClient>(), '$_url/quadro/documento', 'avanzamento.$f', query: {'formato': f}),
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'pdf', child: Text('PDF')),
              PopupMenuItem(value: 'xlsx', child: Text('Excel')),
              PopupMenuItem(value: 'ods', child: Text('LibreOffice')),
            ],
          ),
        ),
      ],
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

  Widget _voci(BuildContext context, Map<String, dynamic> d) {
    final voci = (d['voci'] as List).cast<Map<String, dynamic>>().where((v) => v['importo'] != null || (num.tryParse('${v['speso']}') ?? 0) != 0).toList();
    if (voci.isEmpty) return const SizedBox.shrink();
    return Sezione(
      titolo: 'Spesa per voce',
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        for (final v in voci)
          _Riga([v['codice'], v['descrizione']].where((x) => x != null).join(' '), [
            if (v['importo'] != null) 'importo ${euro(v['importo'])} €',
            'speso ${euro(v['speso'])} €',
            if (v['residuo'] != null) 'residuo ${euro(v['residuo'])} €',
          ]),
        Text('Speso = fatture collegate alla voce. La voce si sceglie nella fattura, in «Contratti».', style: Theme.of(context).textTheme.bodySmall),
      ]),
    );
  }

  Widget _fatture(Map<String, dynamic> d) {
    final fatture = (d['fatture'] as List).cast<Map<String, dynamic>>();
    return Sezione(
      titolo: 'Fatture',
      child: fatture.isEmpty
          ? const Text('Nessuna fattura collegata: si caricano nella scheda Fatture.')
          : Column(children: [
              for (final f in fatture)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text('n. ${'${f['numero']}'.isEmpty ? '–' : f['numero']} del ${giorno(f['data'])}'),
                  subtitle: Text([
                    '${f['segno'] == -1 ? '−' : ''}${euro(f['imponibile'])} €',
                    f['da_confermare'] == true ? 'da confermare' : '${f['stato_nome']}'.toLowerCase(),
                    if (f['proposta'] == true) 'abbinamento da confermare',
                    if (f['voce_quadro'] != null) 'voce ${f['voce_quadro']}',
                  ].join(' · ')),
                  trailing: vedeScheda(context, 'contabilita', 'Fatture') ? const Icon(Icons.chevron_right) : null,
                  onTap: !vedeScheda(context, 'contabilita', 'Fatture')
                      ? null
                      : () async {
                          final api = context.read<ApiClient>();
                          await Navigator.push<void>(
                              context,
                              MaterialPageRoute(
                                  builder: (c) => PermessoScheda.di(c, 'contabilita', 'Fatture', child: SchedaFattura(api: api, id: '${f['fattura_id']}'))));
                          if (mounted) await _carica();
                        },
                ),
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
