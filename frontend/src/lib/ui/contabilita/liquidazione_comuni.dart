import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';
import 'comune.dart';

const baseLiquidazione = '$baseContabilita/liquidazione';

typedef Riga = Map<String, dynamic>;

/// Centesimi di un importo dell'API («1234.56»): le somme si fanno su interi.
int centesimi(Object? v) {
  final m = RegExp(r'^(-?)(\d+)(?:\.(\d{1,2})\d*)?$').firstMatch('${v ?? ''}');
  if (m == null) return 0;
  final n = int.parse(m[2]!) * 100 + int.parse((m[3] ?? '').padRight(2, '0'));
  return m[1] == '-' ? -n : n;
}

/// «1.234,56» dai centesimi.
String euroCent(int c) => euro('${c < 0 ? '-' : ''}${c.abs() ~/ 100}.${(c.abs() % 100).toString().padLeft(2, '0')}');

/// Totale delle fatture, con le note di credito in meno.
int totaleCent(Iterable<Riga> righe) => righe.fold(0, (s, r) => s + centesimi(r['totale']) * ((r['segno'] as int?) ?? 1));

String quante(int n) => n == 1 ? '1 fattura' : '$n fatture';

/// «2026-12-23T16:40:00» → «23/12/2026 16:40».
String quandoOra(Object? v) {
  final t = '${v ?? ''}';
  return t.length >= 16 ? '${giorno(t)} ${t.substring(11, 16)}' : giorno(t);
}

List<Riga> righe(Object? v) => ((v as List?) ?? const []).cast<Riga>();

class StatoGiro extends StatelessWidget {
  const StatoGiro(this.riga, {super.key});

  final Riga riga;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    final (sfondo, testo) = switch (riga['stato']) {
      'firmata' || 'trasmessa' => (c.secondaryContainer, c.onSecondaryContainer),
      'liquidata' => (c.primaryContainer, c.onPrimaryContainer),
      'respinta' || 'contestata' => (c.errorContainer, c.onErrorContainer),
      _ => (c.surfaceContainerHighest, c.onSurfaceVariant),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(color: sfondo, borderRadius: BorderRadius.circular(8)),
      child: Text(riga['rimandata'] == true ? 'Rimandata dagli amministrativi' : '${riga['stato_nome']}',
          style: Theme.of(context).textTheme.labelMedium?.copyWith(color: testo)),
    );
  }
}

/// Scadenza con i giorni che mancano.
String scadenza(Riga r) {
  if (r['scadenza'] == null) return 'senza scadenza';
  final g = r['giorni'] as int?;
  if (g != null && g < 0) return 'scaduta il ${giorno(r['scadenza'])}, da ${-g} giorn${g == -1 ? 'o' : 'i'}';
  final quando = switch (g) {
    null => '',
    0 => ', oggi',
    1 => ', domani',
    _ => ', fra $g giorni',
  };
  return 'scade il ${giorno(r['scadenza'])}$quando';
}

String nomeContratti(Riga r) => [
      for (final c in righe(r['contratti']))
        '${c['codice'] ?? c['contratto_id']}${c['ordine'] == null ? '' : ' OdL ${'${c['ordine']}'.padLeft(2, '0')}'}${c['proposta'] == true ? ' (da confermare)' : ''}',
    ].join(', ');

/// Una fattura dell'elenco: si tocca per aprirla, la casella la sceglie.
class VoceFattura extends StatelessWidget {
  const VoceFattura({super.key, required this.riga, required this.apri, this.scelta, this.scegli});

  final Riga riga;
  final VoidCallback apri;
  final bool? scelta;
  final ValueChanged<bool>? scegli;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context), piccolo = tema.textTheme.bodySmall;
    final gravi = [for (final a in righe(riga['avvisi'])) if (a['livello'] != 'info') a];
    final rosso = tema.colorScheme.error;
    final segno = riga['segno'] == -1 ? '-' : '';
    final contratti = nomeContratti(riga);
    final scaduta = ((riga['giorni'] as int?) ?? 0) < 0;
    final dati = Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('${riga['fornitore'] ?? 'Fornitore non indicato'}', style: tema.textTheme.titleSmall),
      Text([
        '${riga['segno'] == -1 ? 'Nota di credito ' : ''}n. ${riga['numero']} del ${giorno(riga['data'])}',
        if ((riga['cig'] as List?)?.isNotEmpty ?? false) 'CIG ${(riga['cig'] as List).join(', ')}',
      ].join(' · '), style: piccolo),
      Text(
          contratti.isNotEmpty
              ? 'Contratto $contratti'
              : riga['senza_cig_motivo'] != null ? 'Senza contratto: ${riga['senza_cig_motivo']}' : 'Contratto da assegnare',
          style: piccolo?.copyWith(color: contratti.isEmpty && riga['senza_cig_motivo'] == null ? rosso : null)),
      if (riga['motivo'] != null) Text('Motivo: ${riga['motivo']}', style: piccolo?.copyWith(fontWeight: FontWeight.w600)),
      if (riga['da_confermare'] == true)
        Text('Letta da un PDF: conferma i dati in Fatture prima di firmarla', style: piccolo?.copyWith(color: rosso)),
      for (final a in gravi.take(2))
        Padding(
          padding: const EdgeInsets.only(top: 2),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(a['livello'] == 'errore' ? Icons.error_outline : Icons.warning_amber_outlined, size: 16, color: rosso),
            const SizedBox(width: 4),
            Expanded(child: Text('${a['messaggio']}', style: piccolo)),
          ]),
        ),
      if (gravi.length > 2) Text(gravi.length == 3 ? 'e un altro avviso' : 'e altri ${gravi.length - 2} avvisi', style: piccolo),
    ]);
    final importi = <Widget>[
      Text('$segno${euro(riga['totale'])} €', style: tema.textTheme.titleSmall),
      Text(scadenza(riga), textAlign: TextAlign.end, style: piccolo?.copyWith(color: scaduta ? rosso : null)),
      StatoGiro(riga),
    ];
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 3),
      child: InkWell(
        onTap: apri,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(4, 8, 12, 8),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (scegli != null)
              Checkbox(value: scelta ?? false, onChanged: (v) => scegli!(v ?? false), semanticLabel: 'Scegli la fattura ${riga['numero']}')
            else
              const SizedBox(width: 8),
            Expanded(
              child: LayoutBuilder(
                builder: (_, s) => s.maxWidth > 560
                    ? Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Expanded(child: dati),
                        const SizedBox(width: 12),
                        SizedBox(width: 230, child: Column(crossAxisAlignment: CrossAxisAlignment.end, spacing: 2, children: importi)),
                      ])
                    : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        dati,
                        const SizedBox(height: 4),
                        Wrap(spacing: 10, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: importi),
                      ]),
              ),
            ),
          ]),
        ),
      ),
    );
  }
}

/// Elenco con filtri, scelta multipla e pulsanti per le fatture scelte.
class ElencoLiquidazione extends StatefulWidget {
  const ElencoLiquidazione({
    super.key,
    required this.stati,
    required this.apri,
    this.azioni,
    this.rup = const [],
    this.testata,
    this.vuoto = 'Nessuna fattura.',
    this.sceltaStati = const {},
  });

  /// Stati mostrati all'apertura; vuoto = tutti.
  final List<String> stati;

  /// Stati fra cui filtrare (chiave → nome); vuoto = nessun filtro.
  final Map<String, String> sceltaStati;
  final Future<bool> Function(String id) apri;

  /// Pulsanti per le fatture scelte: ricarica l'elenco se restituiscono vero.
  final List<Widget> Function(List<Riga> scelte, Future<void> Function() ricarica)? azioni;
  final List<Riga> rup;
  final Widget? testata;
  final String vuoto;

  @override
  State<ElencoLiquidazione> createState() => ElencoLiquidazioneState();
}

class ElencoLiquidazioneState extends State<ElencoLiquidazione> {
  final _cerca = TextEditingController();
  final Map<String, Riga> _scelte = {};
  List<Riga>? _righe;
  Riga _r = const {};
  Object? _errore;
  String? _rup, _scadenza, _stato;
  bool _avvisi = false, _lavoro = false;
  int _pagina = 1, _giro = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? ricarica() : null);
  }

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Map<String, String> get _query => {
        'stato': _stato ?? widget.stati.join(','),
        'q': _cerca.text.trim(),
        'rup': ?_rup,
        'scadenza': ?_scadenza,
        if (_avvisi) 'avvisi': '1',
      };

  Future<void> ricarica({bool altre = false}) async {
    final giro = ++_giro, pagina = altre ? _pagina + 1 : 1;
    setState(() => _lavoro = true);
    try {
      final r = await context.read<ApiClient>().get('$baseLiquidazione/fatture', query: {
        ..._query,
        'pagina': '$pagina',
        'per_pagina': '200',
      }) as Riga;
      if (!mounted || giro != _giro) return;
      setState(() {
        _r = r;
        _pagina = pagina;
        _righe = [if (altre) ...?_righe, ...righe(r['fatture'])];
        if (!altre) {
          final presenti = {for (final x in _righe!) '${x['id']}': x};
          _scelte.removeWhere((k, _) => !presenti.containsKey(k));
          _scelte.updateAll((k, _) => presenti[k]!);
        }
        _errore = null;
      });
    } catch (e) {
      if (mounted && giro == _giro) setState(() => _errore = e);
    } finally {
      if (mounted && giro == _giro) setState(() => _lavoro = false);
    }
  }

  void _filtra(VoidCallback f) {
    setState(f);
    ricarica();
  }

  Widget _tendina(String nome, String? valore, Map<String, String> voci, ValueChanged<String?> cambia, {double largo = 190}) => SizedBox(
        width: largo,
        child: DropdownButtonFormField<String>(
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: nome, isDense: true),
          items: [
            const DropdownMenuItem(value: null, child: Text('Tutti')),
            for (final e in voci.entries) DropdownMenuItem(value: e.key, child: Text(e.value, overflow: TextOverflow.ellipsis)),
          ],
          onChanged: (v) => _filtra(() => cambia(v)),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final elenco = _righe, scelte = _scelte.values.toList(), tema = Theme.of(context);
    final tutte = elenco != null && elenco.isNotEmpty && scelte.length == elenco.length;
    final trovate = (_r['trovate'] as int?) ?? 0;
    final filtri = Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
      SizedBox(
        width: 260,
        child: TextField(
          controller: _cerca,
          onSubmitted: (_) => ricarica(),
          decoration: InputDecoration(
              labelText: 'Fornitore, numero, CIG o codice',
              isDense: true,
              suffixIcon: IconButton(icon: const Icon(Icons.search), tooltip: 'Cerca', onPressed: ricarica)),
        ),
      ),
      if (widget.sceltaStati.isNotEmpty) _tendina('Stato', _stato, widget.sceltaStati, (v) => _stato = v),
      _tendina('Scadenza', _scadenza, const {'scadute': 'Già scadute', '7': 'Entro 7 giorni', '15': 'Entro 15 giorni', '30': 'Entro 30 giorni'},
          (v) => _scadenza = v, largo: 160),
      if (widget.rup.isNotEmpty) _tendina('RUP', _rup, {for (final r in widget.rup) '${r['email']}': '${r['nome']}'}, (v) => _rup = v),
      FilterChip(label: const Text('Con avvisi'), selected: _avvisi, onSelected: (v) => _filtra(() => _avvisi = v)),
      IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _lavoro ? null : ricarica),
    ]);
    return Column(children: [
      Expanded(
        child: CustomScrollView(slivers: [
          SliverPadding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
            sliver: SliverList.list(children: [
              if (widget.testata != null) ...[widget.testata!, const SizedBox(height: 12)],
              filtri,
              if (_lavoro) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
              if (_errore != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text('$_errore', style: TextStyle(color: tema.colorScheme.error))),
              if (elenco != null && elenco.isEmpty) Padding(padding: const EdgeInsets.symmetric(vertical: 24), child: Text(widget.vuoto)),
              if (elenco != null && elenco.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Row(children: [
                    if (widget.azioni != null)
                      Checkbox(
                          key: const ValueKey('scegli-tutte'),
                          value: tutte ? true : scelte.isEmpty ? false : null,
                          tristate: true,
                          semanticLabel: 'Scegli tutte',
                          onChanged: (_) => setState(() {
                                if (tutte) {
                                  _scelte.clear();
                                } else {
                                  _scelte.addAll({for (final r in elenco) '${r['id']}': r});
                                }
                              })),
                    Expanded(
                        child: Text('${quante(trovate)}, ${euro(_r['totale'])} €${trovate > elenco.length ? ' (qui le prime ${elenco.length})' : ''}',
                            style: tema.textTheme.bodySmall)),
                    ScaricaTabella.mappe(
                      titolo: 'Fatture da liquidare',
                      elenco: elenco,
                      totale: trovate,
                      tutte: () => ScaricaTabella.tutteLePagine(trovate, (lette) async => (await context.read<ApiClient>().get('$baseLiquidazione/fatture',
                          query: {..._query, 'per_pagina': '200', 'pagina': '${lette ~/ 200 + 1}'}) as Map)['fatture'] as List),
                      colonne: {
                        'Numero': 'numero', 'Data': 'data', 'Fornitore': 'fornitore', 'Imponibile €': (r) => numero(r['imponibile']), 'IVA €': (r) => numero(r['iva']),
                        'Netto da pagare €': (r) => numero(r['netto_a_pagare']), 'Scadenza': 'scadenza', 'Stato': 'stato_nome',
                        'Avvisi': (r) => [for (final a in (r['avvisi'] as List? ?? const [])) (a as Map)['messaggio']].join('; '),
                      },
                    ),
                  ]),
                ),
            ]),
          ),
          SliverPadding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            sliver: SliverList.builder(
              itemCount: elenco?.length ?? 0,
              itemBuilder: (_, i) {
                final r = elenco![i], id = '${r['id']}';
                return VoceFattura(
                  key: ValueKey(id),
                  riga: r,
                  apri: () async {
                    if (await widget.apri(id) && mounted) await ricarica();
                  },
                  scelta: _scelte.containsKey(id),
                  scegli: widget.azioni == null ? null : (v) => setState(() => v ? _scelte[id] = r : _scelte.remove(id)),
                );
              },
            ),
          ),
          if (elenco != null && trovate > elenco.length)
            SliverToBoxAdapter(
              child: Center(child: TextButton(onPressed: _lavoro ? null : () => ricarica(altre: true), child: const Text('Mostra le altre'))),
            ),
          const SliverToBoxAdapter(child: SizedBox(height: 24)),
        ]),
      ),
      if (scelte.isNotEmpty && widget.azioni != null)
        Material(
          elevation: 6,
          color: tema.colorScheme.surfaceContainerHigh,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
            child: SizedBox(
              width: double.infinity,
              child: Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Text('${quante(scelte.length)}: ${euroCent(totaleCent(scelte))} €', style: tema.textTheme.titleSmall),
                ...widget.azioni!(scelte, ricarica),
                TextButton(onPressed: () => setState(_scelte.clear), child: const Text('Annulla scelta')),
              ]),
            ),
          ),
        ),
    ]);
  }
}

/// Fatture su cui un'operazione in blocco non è riuscita, con il perché.
Future<void> mostraEscluse(BuildContext context, List<Riga> escluse, {String titolo = 'Alcune fatture sono rimaste fuori'}) async {
  if (escluse.isEmpty || !context.mounted) return;
  await showDialog<void>(
    context: context,
    builder: (c) => AlertDialog(
      title: Text(titolo),
      content: SizedBox(
        width: 480,
        child: ListView(shrinkWrap: true, children: [
          for (final e in escluse)
            ListTile(contentPadding: EdgeInsets.zero, dense: true, title: Text('${e['fornitore'] ?? ''} n. ${e['numero']}'), subtitle: Text('${e['motivo']}')),
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
    ),
  );
}

/// Chiede un testo (il motivo); null se si annulla.
Future<String?> chiediTesto(BuildContext context, {required String titolo, required String etichetta, String? aiuto, String bottone = 'Conferma', String? iniziale, int minimo = 5,
    List<String> suggeriti = const []}) =>
    showDialog<String>(
        context: context,
        builder: (_) => _FinestraTesto(titolo: titolo, etichetta: etichetta, aiuto: aiuto, bottone: bottone, iniziale: iniziale, minimo: minimo, suggeriti: suggeriti));

class _FinestraTesto extends StatefulWidget {
  const _FinestraTesto({required this.titolo, required this.etichetta, this.aiuto, required this.bottone, this.iniziale, required this.minimo, required this.suggeriti});

  final String titolo, etichetta, bottone;
  final String? aiuto, iniziale;
  final int minimo;
  final List<String> suggeriti;

  @override
  State<_FinestraTesto> createState() => _FinestraTestoState();
}

class _FinestraTestoState extends State<_FinestraTesto> {
  late final _testo = TextEditingController(text: widget.iniziale);

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.titolo),
        content: SizedBox(
          width: 480,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, spacing: 10, children: [
              if (widget.aiuto != null) Text(widget.aiuto!),
              TextField(
                  key: const ValueKey('testo'),
                  controller: _testo,
                  autofocus: true,
                  minLines: 2,
                  maxLines: 6,
                  onChanged: (_) => setState(() {}),
                  decoration: InputDecoration(labelText: widget.etichetta, border: const OutlineInputBorder())),
              for (final s in widget.suggeriti)
                ActionChip(label: Text(s, maxLines: 2), onPressed: () => setState(() => _testo.text = s)),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(
              onPressed: _testo.text.trim().length < widget.minimo ? null : () => Navigator.pop(context, _testo.text.trim()), child: Text(widget.bottone)),
        ],
      );
}

/// Riquadro con un avviso o un'istruzione.
class Nota extends StatelessWidget {
  const Nota(this.testo, {super.key, this.icona = Icons.info_outline, this.errore = false, this.azione});

  final String testo;
  final IconData icona;
  final bool errore;
  final Widget? azione;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: errore ? c.errorContainer : c.surfaceContainerHighest, borderRadius: BorderRadius.circular(12)),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(icona, size: 20, color: errore ? c.onErrorContainer : c.onSurfaceVariant),
        const SizedBox(width: 8),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            SelectableText(testo, style: TextStyle(color: errore ? c.onErrorContainer : c.onSurfaceVariant)),
            ?azione,
          ]),
        ),
      ]),
    );
  }
}

/// Esegue [f] mostrando l'errore all'utente; null se non è riuscita.
Future<T?> prova<T>(BuildContext context, Future<T> Function() f) async {
  try {
    return await f();
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return null;
  }
}
