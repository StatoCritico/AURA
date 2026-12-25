import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune.dart';
import 'fatture_comuni.dart';
import 'riepilogo_contratto.dart';

/// Riepilogo, la stessa scheda in Procedimento e in Contabilità: senza un contratto scelto, tutti i contratti con avanzamento
/// e semaforo; con un contratto, i limiti di lavori e somme a disposizione e le fatture classificate (riepilogo_contratto.dart).
class RiepilogoPagina extends StatelessWidget {
  const RiepilogoPagina({super.key});

  @override
  Widget build(BuildContext context) {
    final scelto = context.watch<ContrattoScelto>();
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        const SceltaContratto(),
        if (scelto.id != null)
          TextButton.icon(
              key: const ValueKey('tutti-i-contratti'), onPressed: () => scelto.scegli(null), icon: const Icon(Icons.arrow_back), label: const Text('Tutti i contratti')),
      ]),
      const SizedBox(height: 12),
      if (scelto.id == null) const VistaInsieme() else RiepilogoContratto(key: ValueKey('riepilogo-${scelto.id}'), contrattoId: scelto.id!),
    ]);
  }
}

/// Tutti i contratti: filtri, totali, semaforo; un clic apre il contratto.
class VistaInsieme extends StatefulWidget {
  const VistaInsieme({super.key});

  @override
  State<VistaInsieme> createState() => _VistaInsiemeState();
}

class _VistaInsiemeState extends State<VistaInsieme> {
  final _cerca = TextEditingController();
  Timer? _attesa;
  String? _anno, _rup, _fase, _semaforo;
  bool _conDati = true, _lavoro = false;
  int _pagina = 1, _giro = 0;
  Map<String, dynamic>? _r;
  Object? _errore;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    _cerca.dispose();
    super.dispose();
  }

  Map<String, String> get _query => {
        if (_cerca.text.trim().isNotEmpty) 'q': _cerca.text.trim(),
        'anno': ?_anno,
        'rup': ?_rup,
        'stato': ?_fase,
        'semaforo': ?_semaforo,
        if (_conDati) 'con_dati': '1',
      };

  Future<void> _carica({int pagina = 1}) async {
    final giro = ++_giro;
    setState(() => _lavoro = true);
    try {
      final r = await context.read<ApiClient>().get('$baseContabilita/quadri/panoramica', query: {..._query, 'pagina': '$pagina'}) as Map<String, dynamic>;
      if (!mounted || giro != _giro) return;
      setState(() {
        _r = r;
        _pagina = pagina;
        _errore = null;
      });
    } catch (e) {
      if (mounted && giro == _giro) setState(() => _errore = e);
    } finally {
      if (mounted && giro == _giro) setState(() => _lavoro = false);
    }
  }

  void _cambia(void Function() f) {
    setState(f);
    _carica();
  }

  Widget _menu(String etichetta, String? valore, List<(String, String)> voci, ValueChanged<String?> suCambio, {double larghezza = 180}) => DropdownMenu<String?>(
        key: ValueKey('$etichetta-$valore-${voci.length}'),
        label: Text(etichetta),
        initialSelection: valore,
        width: larghezza,
        menuHeight: 360,
        requestFocusOnTap: false,
        dropdownMenuEntries: [
          const DropdownMenuEntry(value: null, label: 'Tutti'),
          for (final v in voci) DropdownMenuEntry(value: v.$1, label: v.$2),
        ],
        onSelected: (v) => _cambia(() => suCambio(v)),
      );

  @override
  Widget build(BuildContext context) {
    final r = _r;
    final somme = (r?['somme'] as Map?) ?? const {};
    final semafori = (r?['semafori'] as Map?) ?? const {};
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 300),
          child: TextField(
            key: const ValueKey('cerca-contratti'),
            controller: _cerca,
            decoration: const InputDecoration(labelText: 'Filtra', hintText: 'Codice, titolo, CIG, operatore', isDense: true, prefixIcon: Icon(Icons.filter_alt_outlined)),
            onChanged: (_) {
              _attesa?.cancel();
              _attesa = Timer(const Duration(milliseconds: 350), () => mounted ? _carica() : null);
            },
          ),
        ),
        _menu('Anno', _anno, [for (final a in (r?['anni'] as List?) ?? const []) ('$a', '$a')], (v) => _anno = v, larghezza: 130),
        _menu('RUP', _rup, [for (final a in (r?['rup'] as List?) ?? const []) ('$a', '$a')], (v) => _rup = v, larghezza: 260),
        _menu('Fase', _fase, [for (final a in (r?['fasi'] as List?) ?? const []) ('$a', '$a')], (v) => _fase = v),
        FilterChip(label: const Text('Solo con SAL, fatture o quadro'), selected: _conDati, onSelected: (v) => _cambia(() => _conDati = v)),
        AzioneModifica(
          child: PopupMenuButton<String>(
            tooltip: 'Esporta',
            icon: const Icon(Icons.download_outlined),
            onSelected: (f) => salvaFile(context.read<ApiClient>(), '$baseContabilita/quadri/panoramica/esporta', 'contratti_avanzamento.$f', query: {..._query, 'formato': f}),
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'xlsx', child: Text('Excel')),
              PopupMenuItem(value: 'csv', child: Text('CSV')),
              PopupMenuItem(value: 'pdf', child: Text('PDF')),
            ],
          ),
        ),
      ]),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 4, children: [
        for (final s in const ['errore', 'attenzione', 'ok', 'non_verificabile'])
          if (_semaforo == s || (semafori[s] ?? 0) != 0)
            FilterChip(
              avatar: IconaEsito(s, dimensione: 18),
              label: Text('${aspettoEsito(context, s).$3}${semafori[s] == null ? '' : ': ${semafori[s]}'}'),
              selected: _semaforo == s,
              onSelected: (v) => _cambia(() => _semaforo = v ? s : null),
            ),
      ]),
      const SizedBox(height: 4),
      if (_lavoro) const LinearProgressIndicator() else const SizedBox(height: 4),
      if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (r != null) ...[
        Card(
          margin: const EdgeInsets.symmetric(vertical: 8),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Dati([
              ('Contratti', '${r['totale']}'),
              ('Affidato e varianti', '${euro(somme['aggiornato'] ?? 0)} €'),
              ('Contabilizzato', '${euro(somme['contabilizzato'] ?? 0)} €'),
              ('Fatturato', '${euro(somme['fatturato'] ?? 0)} €'),
              ('Liquidato', '${euro(somme['liquidato'] ?? 0)} €'),
              ('Pagato', '${euro(somme['pagato'] ?? 0)} €'),
            ]),
          ),
        ),
        Text('Importi IVA esclusa. Nell\'affidato gli accordi quadro non sono sommati: ci sono i loro contratti applicativi.', style: Theme.of(context).textTheme.bodySmall),
        if ((r['contratti'] as List).isEmpty)
          const Padding(padding: EdgeInsets.all(12), child: Text('Nessun contratto con quadro, SAL o fatture. Scegline uno qui sopra, o togli il filtro.')),
        if ((r['contratti'] as List).isNotEmpty)
          Align(
            alignment: Alignment.centerLeft,
            child: ScaricaTabella.server(
              titolo: 'Contratti e avanzamento',
              percorso: '$baseContabilita/quadri/panoramica/esporta',
              query: () => _query,
            ),
          ),
        for (final c in (r['contratti'] as List).cast<Map<String, dynamic>>()) _RigaContratto(c),
        if ((r['totale'] as int) > (r['per_pagina'] as int))
          Row(mainAxisAlignment: MainAxisAlignment.center, children: [
            IconButton(icon: const Icon(Icons.chevron_left), tooltip: 'Pagina precedente', onPressed: _pagina > 1 ? () => _carica(pagina: _pagina - 1) : null),
            Text('Pagina $_pagina di ${((r['totale'] as int) / (r['per_pagina'] as int)).ceil()}'),
            IconButton(
                icon: const Icon(Icons.chevron_right),
                tooltip: 'Pagina successiva',
                onPressed: _pagina * (r['per_pagina'] as int) < (r['totale'] as int) ? () => _carica(pagina: _pagina + 1) : null),
          ]),
      ],
    ]);
  }
}

class _RigaContratto extends StatelessWidget {
  const _RigaContratto(this.c);

  final Map<String, dynamic> c;

  @override
  Widget build(BuildContext context) {
    final p = c['percentuali'] as Map;
    final problemi = (c['problemi'] as List).toSet().join(', ');
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 4),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => context.read<ContrattoScelto>().scegli(c),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            IconaEsito('${c['semaforo']}', dettaglio: problemi),
            const SizedBox(width: 12),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text([c['codice'], c['titolo']].where((x) => x != null).join(' – '), style: const TextStyle(fontWeight: FontWeight.w600)),
                Text([
                  if (c['operatore'] != null) '${c['operatore']}',
                  '${c['aggiornato'] == null ? 'importo non indicato' : '${euro(c['aggiornato'])} €'}${c['accordo_quadro'] == true ? ', accordo quadro' : ''}',
                  if (c['ha_quadro'] != true) 'senza quadro economico',
                ].join(' · ')),
                if (problemi.isNotEmpty) Text('Da guardare: $problemi', style: Theme.of(context).textTheme.bodySmall),
                const SizedBox(height: 6),
                for (final (k, n) in const [('contabilizzato', 'Contabilizzato'), ('fatturato', 'Fatturato'), ('pagato', 'Pagato')])
                  if (c[k] != null) Barra(nome: n, importo: c[k], percento: p[k]),
              ]),
            ),
          ]),
        ),
      ),
    );
  }
}

/// Barra di avanzamento sul totale del contratto. Oltre il 100% la barra è piena, di un altro colore, e il testo lo dice.
class Barra extends StatelessWidget {
  const Barra({super.key, required this.nome, required this.importo, this.percento, this.fonte, this.altezza = 8});

  final String nome;
  final Object? importo, percento;
  final String? fonte;
  final double altezza;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    final p = double.tryParse('${percento ?? ''}');
    final testo = importo == null ? 'non presente in AURA' : '${euro(importo)} €${p == null ? '' : ', ${euro(p, decimali: 1)}%'}';
    return MergeSemantics(
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Wrap(alignment: WrapAlignment.spaceBetween, spacing: 12, children: [Text(nome), Text(testo, style: const TextStyle(fontWeight: FontWeight.w600))]),
          if (importo != null && p != null)
            ExcludeSemantics(
              child: ClipRRect(
                borderRadius: BorderRadius.circular(4),
                child: Stack(children: [
                  Container(height: altezza, color: c.surfaceContainerHighest),
                  FractionallySizedBox(widthFactor: (p / 100).clamp(0, 1), child: Container(height: altezza, color: p > 100.05 ? c.error : c.primary)),
                ]),
              ),
            ),
          if (fonte != null) Text(fonte!, style: Theme.of(context).textTheme.bodySmall),
        ]),
      ),
    );
  }
}
