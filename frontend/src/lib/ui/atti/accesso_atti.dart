import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../stato/percorso.dart';
import '../../util/download.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'accesso_moduli.dart';
import 'accesso_oscuramento.dart';

/// Atti → Accesso agli atti (31/12/2026): registro delle richieste con i termini e, per ognuna, controinteressati, documenti del fascicolo con la copia
/// oscurata e bozze delle lettere. AURA prepara: comunicazioni, firme e consegne si fanno fuori.
class AccessoAttiPagina extends StatefulWidget {
  const AccessoAttiPagina({super.key});

  @override
  State<AccessoAttiPagina> createState() => _AccessoAttiPaginaState();
}

class _AccessoAttiPaginaState extends State<AccessoAttiPagina> {
  late final ApiClient _api = context.read<ApiClient>();
  late Future<Map<String, dynamic>> _elenco = _leggi();
  int? _aperta;
  bool _chiuse = false;

  Future<Map<String, dynamic>> _leggi() => _api.get(percorsoAccesso).then((r) => r as Map<String, dynamic>);

  void _ricarica() => setState(() => _elenco = _leggi());

  void _apri(int? id) => setState(() {
        if (id == null) _elenco = _leggi();
        _aperta = id;
      });

  Future<void> _nuova(Map<String, dynamic> d) async {
    final r = await showDialog<Map<String, dynamic>>(context: context, builder: (_) => FinestraRichiesta(api: _api, elenco: d));
    if (r != null && mounted) _apri((r['richiesta'] as Map)['id'] as int);
  }

  @override
  Widget build(BuildContext context) => SchedaNelPercorso(
        aperta: _aperta,
        apri: (id) {
          _apri(id);
          return true;
        },
        child: _aperta != null
            ? SchedaRichiesta(key: ValueKey(_aperta), api: _api, id: _aperta!, indietro: () => _apri(null))
            : Caricamento<Map<String, dynamic>>(future: _elenco, riprova: _ricarica, builder: _tabella),
      );

  Widget _tabella(BuildContext context, Map<String, dynamic> d) {
    final tutte = (d['richieste'] as List).cast<Map<String, dynamic>>();
    final righe = [for (final r in tutte) if (_chiuse || r['stato'] != 'Conclusa' && r['stato'] != 'Ritirata') r];
    final rosso = Theme.of(context).colorScheme.error;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
        child: Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: FilledButton.icon(icon: const Icon(Icons.add), label: const Text('Nuova richiesta'), onPressed: () => _nuova(d)),
          ),
          FilterChip(label: const Text('Anche le chiuse'), selected: _chiuse, onSelected: (v) => setState(() => _chiuse = v)),
          ScaricaTabella.mappe(titolo: 'richieste di accesso', elenco: righe, colonne: {
            'Numero': (Map r) => '${r['numero']}/${r['anno']}', 'Tipo': 'tipo_nome', 'Richiedente': 'richiedente', 'Protocollo': 'protocollo', 'Data': 'data',
            'Contratto': 'contratto', 'Oggetto': 'oggetto', 'Rispondere entro': 'scadenza', 'Giorni': 'giorni', 'Stato': 'stato', 'Esito': 'esito', 'Data dell\'esito': 'esito_data',
          }), // fmt: skip
          IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh, size: 20), onPressed: _ricarica),
        ]),
      ),
      const Divider(height: 1),
      Expanded(
        child: righe.isEmpty
            ? const Center(child: Text('Nessuna richiesta aperta.'))
            : LayoutBuilder(
                builder: (context, spazio) => SingleChildScrollView(
                  child: SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: ConstrainedBox(
                      constraints: BoxConstraints(minWidth: spazio.maxWidth),
                      child: TabellaLettura(DataTable(
                        showCheckboxColumn: false,
                        columnSpacing: 20,
                        columns: const [
                          DataColumn(label: Text('Numero')),
                          DataColumn(label: Text('Rispondere entro')),
                          DataColumn(label: Text('Giorni'), numeric: true),
                          DataColumn(label: Text('Tipo')),
                          DataColumn(label: Text('Richiedente')),
                          DataColumn(label: Text('Contratto')),
                          DataColumn(label: Text('Oggetto')),
                          DataColumn(label: Text('Stato')),
                        ],
                        rows: [
                          for (final r in righe)
                            DataRow(onSelectChanged: (_) => _apri(r['id'] as int), cells: [
                              DataCell(Text('${r['numero']}/${r['anno']}')),
                              DataCell(Text(r['scadenza'] == null ? '–' : '${formatData(r['scadenza'])}${r['provvisorio'] == true ? ' (stimata)' : ''}')),
                              DataCell(Text(r['sospeso'] == true ? 'sospesa' : '${r['giorni'] ?? '–'}', style: r['giorni'] is num && (r['giorni'] as num) < 5 ? TextStyle(color: rosso) : null)),
                              DataCell(Text('${r['tipo_nome']}'.split(' (').first)),
                              DataCell(Text('${r['richiedente']}')),
                              DataCell(Text('${r['contratto'] ?? '–'}')),
                              DataCell(ConstrainedBox(constraints: const BoxConstraints(maxWidth: 360), child: Text('${r['oggetto']}', maxLines: 2, overflow: TextOverflow.ellipsis))),
                              DataCell(Text([r['stato'], r['esito']].nonNulls.join(': '))),
                            ]),
                        ],
                      )),
                    ),
                  ),
                ),
              ),
      ),
    ]);
  }
}

/// Una richiesta: dati e termini, controinteressati, documenti, bozze. Ogni modifica restituisce la scheda intera.
class SchedaRichiesta extends StatefulWidget {
  const SchedaRichiesta({super.key, required this.api, required this.id, required this.indietro});

  final ApiClient api;
  final int id;
  final VoidCallback indietro;

  @override
  State<SchedaRichiesta> createState() => _SchedaRichiestaState();
}

class _SchedaRichiestaState extends State<SchedaRichiesta> {
  Map<String, dynamic>? _d;
  Object? _errore;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      _mostra(await widget.api.get('$percorsoAccesso/${widget.id}'));
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _mostra(Object? r) {
    if (mounted && r is Map<String, dynamic>) {
      setState(() {
        _d = r;
        _errore = null;
      });
    }
  }

  Future<void> _fai(Future<Object?> Function() azione) async {
    setState(() => _lavoro = true);
    try {
      _mostra(await azione());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _togli(String percorso, String domanda) async {
    if (!await conferma(context, domanda, 'L\'operazione non si annulla.') || !mounted) return;
    await _fai(() async {
      await widget.api.delete('$percorsoAccesso/$percorso');
      return widget.api.get('$percorsoAccesso/${widget.id}');
    });
  }

  Future<void> _elimina() async {
    if (!await conferma(context, 'Eliminare la richiesta?', 'Si eliminano anche controinteressati, copie oscurate e bozze. Usalo solo per una riga scritta per errore.') || !mounted) return;
    try {
      await widget.api.delete('$percorsoAccesso/${widget.id}');
      widget.indietro();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _finestra(Widget Function(BuildContext) costruisci) async => _mostra(await showDialog<Map<String, dynamic>>(context: context, builder: costruisci));

  Widget _sezione(String titolo, List<Widget> azioni, List<Widget> figli) => Card(
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text(titolo, style: Theme.of(context).textTheme.titleMedium),
              for (final a in azioni) AzioneModifica(child: a),
            ]),
            const SizedBox(height: 8),
            ...figli,
          ]),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final d = _d;
    if (d == null) {
      return _errore == null
          ? const Center(child: CircularProgressIndicator())
          : Center(child: Column(mainAxisSize: MainAxisSize.min, children: [Text('$_errore'), TextButton(onPressed: widget.indietro, child: const Text('Torna all\'elenco'))]));
    }
    final r = d['richiesta'] as Map<String, dynamic>;
    return Column(children: [
      if (_lavoro) const LinearProgressIndicator(minHeight: 2),
      Expanded(
        child: ListView(padding: const EdgeInsets.all(12), children: [
          Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            IconButton(icon: const Icon(Icons.arrow_back), tooltip: 'Torna all\'elenco', onPressed: widget.indietro),
            Text('Richiesta ${r['numero']}/${r['anno']}', style: Theme.of(context).textTheme.titleLarge),
          ]),
          const SizedBox(height: 8),
          _dati(r),
          _controinteressati(d, r),
          _documenti(d, r),
          _lettere(d, r),
        ]),
      ),
    ]);
  }

  Widget _dati(Map<String, dynamic> r) {
    final giorni = r['giorni'] as num?;
    final colore = giorni != null && giorni < 5 ? Theme.of(context).colorScheme.error : null;
    String? data(String testo, String campo) => r[campo] == null ? null : '$testo ${formatData(r[campo])}';
    return _sezione('Dati e termini', [
      IconButton(
        icon: const Icon(Icons.edit_outlined),
        tooltip: 'Modifica',
        onPressed: _lavoro ? null : () => _finestra((_) => FinestraRichiesta(api: widget.api, richiesta: r)),
      ),
      if (r['stato'] != 'Conclusa') IconButton(icon: const Icon(Icons.delete_outline), tooltip: 'Elimina la richiesta', onPressed: _lavoro ? null : _elimina),
    ], [
      Text('${r['tipo_nome']} – ${[r['stato'], r['esito']].nonNulls.join(': ')}', style: Theme.of(context).textTheme.titleSmall),
      Text([
        if (r['sospeso'] == true) 'Termine sospeso',
        if (r['scadenza'] != null) 'Rispondere entro il ${formatData(r['scadenza'])}${giorni == null ? '' : ' ($giorni giorni)'}',
        data('Si può decidere dal', 'decidere_dal'),
        data('Documenti da dare non prima del', 'consegnare_dal'),
      ].nonNulls.join(' · '), style: TextStyle(color: colore, fontWeight: FontWeight.w600)),
      for (final n in r['note_termini'] as List) Text('$n', style: Theme.of(context).textTheme.bodySmall),
      const SizedBox(height: 8),
      SelectableText([
        'Richiedente: ${[r['richiedente'], r['contatti']].nonNulls.join(', ')}',
        'Presentata il ${formatData(r['data'])}${r['protocollo'] == null ? '' : ', prot. ${r['protocollo']}'}',
        if (r['contratto'] != null) 'Contratto: ${r['contratto']}',
        'Oggetto: ${r['oggetto']}',
        if (r['motivazione'] != null) 'Motivazione: ${r['motivazione']}',
        if (r['esito_motivo'] != null) 'Motivo dell\'esito: ${r['esito_motivo']}',
        if (r['note'] != null) 'Note: ${r['note']}',
      ].join('\n')),
    ]);
  }

  Widget _controinteressati(Map<String, dynamic> d, Map<String, dynamic> r) {
    final elenco = (d['controinteressati'] as List).cast<Map<String, dynamic>>(), proposti = (d['proposti'] as List).cast<Map<String, dynamic>>();
    final via = '$percorsoAccesso/${widget.id}/controinteressati';
    return _sezione('Controinteressati', [
      TextButton.icon(icon: const Icon(Icons.add), label: const Text('Aggiungi'), onPressed: _lavoro ? null : () => _finestra((_) => FinestraControinteressato(api: widget.api, richiesta: widget.id))),
    ], [
      for (final p in proposti)
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.lightbulb_outline),
          title: Text('${p['nome']}'),
          subtitle: Text('Proposto: ${p['perche']} del contratto'),
          trailing: AzioneModifica(
            child: TextButton(onPressed: _lavoro ? null : () => _fai(() => widget.api.post(via, {'nome': p['nome'], 'contatti': p['contatti']})), child: const Text('Conferma')),
          ),
        ),
      if (elenco.isEmpty && proposti.isEmpty) const Text('Nessuno.'),
      for (final c in elenco)
        ListTile(
          contentPadding: EdgeInsets.zero,
          title: Text([c['nome'], c['contatti']].nonNulls.join(', ')),
          subtitle: Text([
            c['comunicazione'] == null ? 'da avvisare' : 'avvisato il ${formatData(c['comunicazione'])}',
            if (c['ricevuta'] != null) 'ricevuto il ${formatData(c['ricevuta'])}',
            if (c['opposizione'] != null) 'opposizione del ${formatData(c['opposizione'])}' else if (c['opposizione_entro'] != null) 'può opporsi fino al ${formatData(c['opposizione_entro'])}',
          ].join(' · ')),
          trailing: AzioneModifica(
            child: Row(mainAxisSize: MainAxisSize.min, children: [
              IconButton(
                icon: const Icon(Icons.edit_outlined),
                tooltip: 'Date e opposizione',
                onPressed: _lavoro ? null : () => _finestra((_) => FinestraControinteressato(api: widget.api, richiesta: widget.id, dati: c)),
              ),
              IconButton(icon: const Icon(Icons.delete_outline), tooltip: 'Togli', onPressed: _lavoro ? null : () => _togli('controinteressati/${c['id']}', 'Togliere ${c['nome']}?')),
            ]),
          ),
        ),
    ]);
  }

  Widget _documenti(Map<String, dynamic> d, Map<String, dynamic> r) {
    final elenco = (d['documenti'] as List).cast<Map<String, dynamic>>();
    return _sezione('Documenti', [
      TextButton.icon(
        icon: const Icon(Icons.folder_open_outlined),
        label: const Text('Scegli dal fascicolo'),
        onPressed: _lavoro || r['contratto_id'] == null ? null : () => _finestra((_) => FinestraFascicolo(api: widget.api, richiesta: widget.id)),
      ),
    ], [
      if (r['contratto_id'] == null) const Text('Collega il contratto per scegliere i documenti.') else if (elenco.isEmpty) const Text('Nessun documento scelto.'),
      for (final x in elenco)
        if (x['nascosto'] == true)
          ListTile(contentPadding: EdgeInsets.zero, leading: const Icon(Icons.lock_outline), title: Text('${x['nome']}'))
        else
          ListTile(
            contentPadding: EdgeInsets.zero,
            title: Text('${x['nome']}'),
            subtitle: Text([
              {'integrale': 'Integrale', 'oscurato': 'Con parti oscurate', 'escluso': 'Escluso'}['${x['decisione']}'],
              if (x['motivo'] != null) '${x['motivo']}',
              if (x['copia_il'] != null) 'copia oscurata del ${formatData(x['copia_il'])}' else if (x['decisione'] == 'oscurato') 'copia da produrre',
              if (x['impedimento'] != null) '${x['impedimento']}',
            ].nonNulls.join(' · ')),
            trailing: AzioneModifica(
              child: Row(mainAxisSize: MainAxisSize.min, children: [
                if (x['copia_il'] != null)
                  IconButton(icon: const Icon(Icons.download_outlined), tooltip: 'Scarica la copia oscurata', onPressed: () => salvaFile(widget.api, '$percorsoAccesso/documenti/${x['id']}/copia', '${x['nome']}')),
                IconButton(
                  icon: const Icon(Icons.auto_fix_high_outlined),
                  tooltip: x['impedimento'] == null ? 'Oscura' : '${x['impedimento']}',
                  onPressed: _lavoro || x['impedimento'] != null
                      ? null
                      : () async {
                          await showDialog<void>(context: context, barrierDismissible: false, builder: (_) => FinestraOscuramento(api: widget.api, documento: x));
                          if (mounted) await _carica();
                        },
                ),
                IconButton(icon: const Icon(Icons.rule_outlined), tooltip: 'Integrale o escluso', onPressed: _lavoro ? null : () => _finestra((_) => FinestraDecisione(api: widget.api, documento: x))),
                IconButton(icon: const Icon(Icons.delete_outline), tooltip: 'Togli dalla richiesta', onPressed: _lavoro ? null : () => _togli('documenti/${x['id']}', 'Togliere il documento dalla richiesta?')),
              ]),
            ),
          ),
    ]);
  }

  Widget _lettere(Map<String, dynamic> d, Map<String, dynamic> r) {
    final elenco = (d['lettere'] as List).cast<Map<String, dynamic>>();
    return _sezione('Bozze', [
      PopupMenuButton<String>(
        tooltip: 'Prepara una bozza',
        onSelected: (t) => _fai(() => widget.api.post('$percorsoAccesso/${widget.id}/lettere', {'tipo': t})),
        itemBuilder: (_) => [for (final e in (d['tipi_lettera'] as Map).entries) PopupMenuItem(value: '${e.key}', child: Text('${e.value}'))],
        child: const Padding(padding: EdgeInsets.all(8), child: Row(mainAxisSize: MainAxisSize.min, children: [Icon(Icons.add, size: 18), SizedBox(width: 6), Text('Prepara')])),
      ),
    ], [
      const Text('Da completare e protocollare: AURA non invia.'),
      for (final l in elenco)
        ListTile(
          contentPadding: EdgeInsets.zero,
          title: Text('${l['titolo']}'),
          subtitle: 'Da verificare:'.allMatches('${l['testo']}').isEmpty ? null : Text('Punti da verificare: ${'Da verificare:'.allMatches('${l['testo']}').length}'),
          trailing: AzioneModifica(
            child: Row(mainAxisSize: MainAxisSize.min, children: [
              IconButton(icon: const Icon(Icons.edit_outlined), tooltip: 'Leggi e correggi', onPressed: _lavoro ? null : () => _finestra((_) => FinestraLettera(api: widget.api, lettera: l))),
              IconButton(icon: const Icon(Icons.download_outlined), tooltip: 'Scarica in Word', onPressed: () => salvaFile(widget.api, '$percorsoAccesso/lettere/${l['id']}/file', '${l['titolo']}.docx')),
              IconButton(icon: const Icon(Icons.delete_outline), tooltip: 'Elimina la bozza', onPressed: _lavoro ? null : () => _togli('lettere/${l['id']}', 'Eliminare la bozza?')),
            ]),
          ),
        ),
    ]);
  }
}
