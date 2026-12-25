import 'dart:async';
import 'dart:math' show min;

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../../stato/auth_state.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune.dart';
import 'fatture_comuni.dart';
import 'fatture_dati.dart';
import 'fatture_scadenzario.dart';
import 'fatture_scheda.dart';

/// Contabilità → Fatture: caricamento di XML, .p7m, zip e PDF, elenco con filtri, scadenzario. La scheda della singola
/// fattura è in fatture_scheda.dart.
class FatturePagina extends StatefulWidget {
  const FatturePagina({super.key, this.scegli});

  /// Per le prove: file al posto della finestra di scelta.
  final Future<List<FileScelto>> Function()? scegli;

  @override
  State<FatturePagina> createState() => _FatturePaginaState();
}

class _FatturePaginaState extends State<FatturePagina> {
  final _cerca = TextEditingController();
  final Set<String> _soloCon = {};
  Timer? _attesa;
  String? _stato, _dal, _al;
  String _ordina = 'data';
  int? _contratto;
  int _pagina = 1, _giro = 0;
  Map<String, dynamic>? _r;
  Object? _errore;
  bool _lavoro = false, _scadenzario = false, _avviato = false;

  static const _filtriRapidi = {
    'da_confermare': 'PDF da confermare', 'da_abbinare': 'Abbinamento da confermare', 'senza_contratto': 'Senza contratto',
    'scadute': 'Scadute', 'con_avvisi': 'Con avvisi', //
  };

  @override
  void dispose() {
    _attesa?.cancel();
    _cerca.dispose();
    super.dispose();
  }

  Map<String, String> get _query => {
        if (_cerca.text.trim().isNotEmpty) 'q': _cerca.text.trim(),
        'stato': ?_stato,
        'dal': ?_dal,
        'al': ?_al,
        if (_contratto != null) 'contratto_id': '$_contratto',
        for (final f in _soloCon) f: '1',
        'ordina': _ordina,
        'verso': _ordina == 'data' || _ordina == 'importo' ? 'giu' : 'su',
      };

  Future<void> _carica({int pagina = 1}) async {
    final giro = ++_giro;
    setState(() => _lavoro = true);
    try {
      final r = await context.read<ApiClient>().get(percorsoFatture, query: {..._query, 'pagina': '$pagina'}) as Map<String, dynamic>;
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

  Future<void> _caricaFile() async {
    final api = context.read<ApiClient>();
    final file = await (widget.scegli?.call() ?? scegliFiles(const ['xml', 'p7m', 'zip', 'pdf']));
    if (file.isEmpty || !mounted) return;
    setState(() => _lavoro = true);
    try {
      // i PDF possono essere scansioni da leggere (qualche secondo ciascuna): a gruppi, dopo gli altri file
      bool pdf(FileScelto f) => f.name.toLowerCase().contains('.pdf');
      final altri = [for (final f in file) if (!pdf(f)) f], scansioni = [for (final f in file) if (pdf(f)) f];
      final r = <String, dynamic>{'esiti': <dynamic>[], 'conteggi': <String, dynamic>{}};
      for (final gruppo in [if (altri.isNotEmpty) altri, for (var i = 0; i < scansioni.length; i += 8) scansioni.sublist(i, min(i + 8, scansioni.length))]) {
        final p = await api.postMultipartFiles('$percorsoFatture/carica',
            campi: {if (_contratto != null) 'contratto_id': '$_contratto'}, campoFile: 'file', files: [for (final f in gruppo) (f.name, f.bytes)]) as Map<String, dynamic>;
        (r['esiti'] as List).addAll(p['esiti'] as List);
        final conteggi = r['conteggi'] as Map<String, dynamic>;
        for (final c in (p['conteggi'] as Map).entries) {
          conteggi['${c.key}'] = ((conteggi[c.key] as int?) ?? 0) + (c.value as int);
        }
      }
      if (!mounted) return;
      setState(() => _lavoro = false);
      final apri = await showDialog<String>(context: context, builder: (_) => EsitoCaricamento(r));
      if (!mounted) return;
      await _carica();
      if (apri != null && mounted) await _apri(apri);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _apri(String id) async {
    final api = context.read<ApiClient>();
    await Navigator.push<void>(context, MaterialPageRoute(builder: (_) => SchedaFattura(api: api, id: id)));
    if (mounted) await _carica(pagina: _pagina);
  }

  Future<void> _nuova() async {
    final r = await showDialog<Object>(
        context: context, builder: (_) => FinestraDatiFattura(api: context.read<ApiClient>(), contrattoId: _contratto));
    if (r is Map && mounted) await _apri('${r['id']}');
  }

  /// Solo Amministrativi e Admin (richiesta dell'utente, 25/12/2026); lo controlla anche l'API.
  bool _cambiaTermini(BuildContext context) {
    final u = context.watch<AuthState?>()?.utente;
    return u != null && (u.isAdmin || u.gruppo?['codice'] == 'AMMINISTRATIVI');
  }

  Future<void> _impostazioni() async {
    final r = await showDialog<Object>(context: context, builder: (_) => FinestraImpostazioni(api: context.read<ApiClient>()));
    if (r != null && mounted) await _carica();
  }

  Future<void> _abbina() async {
    try {
      final r = await context.read<ApiClient>().post('$percorsoFatture/abbina') as Map<String, dynamic>;
      if (!mounted) return;
      mostraMessaggio(context, 'Fatture senza contratto esaminate: ${r['esaminate']}, abbinate: ${r['abbinate']}');
      await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _esporta(String formato) => salvaFile(context.read<ApiClient>(), '$percorsoFatture/esporta', 'fatture.$formato', query: {..._query, 'formato': formato});

  @override
  Widget build(BuildContext context) {
    final contratto = context.watch<ContrattoScelto>().id;
    if (!_avviato || contratto != _contratto) {
      _avviato = true;
      _contratto = contratto;
      WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _carica() : null);
    }
    final righe = ((_r?['fatture'] as List?) ?? const []).cast<Map<String, dynamic>>();
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(
          child: FilledButton.icon(
              key: const ValueKey('carica-fatture'), onPressed: _lavoro ? null : _caricaFile, icon: const Icon(Icons.upload_file_outlined), label: const Text('Carica fatture')),
        ),
        AzioneModifica(child: OutlinedButton.icon(onPressed: _nuova, icon: const Icon(Icons.edit_outlined), label: const Text('Scrivi a mano'))),
        SegmentedButton<bool>(
          segments: const [
            ButtonSegment(value: false, label: Text('Elenco'), icon: Icon(Icons.list_outlined)),
            ButtonSegment(value: true, label: Text('Scadenze'), icon: Icon(Icons.event_outlined)),
          ],
          selected: {_scadenzario},
          onSelectionChanged: (v) => setState(() => _scadenzario = v.first),
        ),
        AzioneModifica(
          child: Tooltip(
            message: _cambiaTermini(context) ? 'Giorni per il pagamento e tolleranza delle quadrature' : 'Li cambiano solo Amministrativi e Admin',
            child: OutlinedButton.icon(
              key: const ValueKey('termini'),
              onPressed: _cambiaTermini(context) ? _impostazioni : null,
              icon: const Icon(Icons.event_available_outlined),
              label: const Text('Termini'),
            ),
          ),
        ),
        AzioneModifica(
          child: PopupMenuButton<String>(
            tooltip: 'Altre azioni',
            icon: const Icon(Icons.more_vert),
            onSelected: (v) => switch (v) { 'abbina' => _abbina(), _ => _esporta(v) },
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'xlsx', child: Text('Esporta l\'elenco in Excel')),
              PopupMenuItem(value: 'csv', child: Text('Esporta l\'elenco in CSV')),
              PopupMenuItem(value: 'pdf', child: Text('Esporta l\'elenco in PDF')),
              PopupMenuDivider(),
              PopupMenuItem(value: 'abbina', child: Text('Cerca di nuovo i contratti')),
            ],
          ),
        ),
      ]),
      const SizedBox(height: 12),
      const Align(alignment: Alignment.centerLeft, child: SceltaContratto()),
      const SizedBox(height: 12),
      if (_scadenzario)
        Scadenzario(key: ValueKey('scadenze-$_contratto-$_giro'), contrattoId: _contratto, apri: _apri)
      else ...[
        Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 300),
            child: TextField(
              key: const ValueKey('cerca-fatture'),
              controller: _cerca,
              decoration: const InputDecoration(labelText: 'Cerca', hintText: 'Fornitore, numero, partita IVA, CIG', isDense: true, prefixIcon: Icon(Icons.search)),
              onChanged: (_) {
                _attesa?.cancel();
                _attesa = Timer(const Duration(milliseconds: 350), () => mounted ? _carica() : null);
              },
            ),
          ),
          DropdownMenu<String?>(
            key: ValueKey('stato-$_stato'),
            label: const Text('Stato'),
            initialSelection: _stato,
            width: 170,
            requestFocusOnTap: false,
            dropdownMenuEntries: [
              const DropdownMenuEntry(value: null, label: 'Tutti'),
              for (final s in nomiStati.entries) DropdownMenuEntry(value: s.key, label: s.value),
            ],
            onSelected: (v) => _cambia(() => _stato = v),
          ),
          CampoData(etichetta: 'Dal', valore: _dal, larghezza: 160, suCambio: (v) => _cambia(() => _dal = v)),
          CampoData(etichetta: 'Al', valore: _al, larghezza: 160, suCambio: (v) => _cambia(() => _al = v)),
          DropdownMenu<String>(
            label: const Text('Ordina per'),
            initialSelection: _ordina,
            width: 210,
            requestFocusOnTap: false,
            dropdownMenuEntries: const [
              DropdownMenuEntry(value: 'data', label: 'Data, più recenti'),
              DropdownMenuEntry(value: 'fornitore', label: 'Fornitore'),
              DropdownMenuEntry(value: 'importo', label: 'Importo'),
              DropdownMenuEntry(value: 'scadenza', label: 'Scadenza'),
            ],
            onSelected: (v) => _cambia(() => _ordina = v ?? 'data'),
          ),
        ]),
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 4, children: [
          for (final f in _filtriRapidi.entries)
            FilterChip(
              label: Text(f.value),
              selected: _soloCon.contains(f.key),
              onSelected: (v) => _cambia(() => v ? _soloCon.add(f.key) : _soloCon.remove(f.key)),
            ),
        ]),
        const SizedBox(height: 8),
        if (_lavoro) const LinearProgressIndicator() else const SizedBox(height: 4),
        if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
        if (_r != null) ...[
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Text(
                '${_r!['totale']} ${_r!['totale'] == 1 ? 'fattura' : 'fatture'} · imponibile ${euro(_r!['somme']['imponibile'])} € · IVA ${euro(_r!['somme']['iva'])} €'
                '${(_r!['da_confermare'] as int) > 0 ? ' · ${_r!['da_confermare']} da confermare, fuori dai totali' : ''}',
                style: Theme.of(context).textTheme.titleSmall),
          ),
          if (righe.isEmpty)
            const Padding(
              padding: EdgeInsets.all(12),
              child: Text('Nessuna fattura. Carica i file XML, .p7m o zip che arrivano dal Sistema di Interscambio, oppure i PDF.'),
            ),
          Align(
            alignment: Alignment.centerLeft,
            child: ScaricaTabella.mappe(
              titolo: 'Fatture',
              elenco: righe,
              totale: _r!['totale'] as int,
              tutte: () => ScaricaTabella.tutteLePagine(_r!['totale'] as int, (lette) async =>
                  (await context.read<ApiClient>().get(percorsoFatture, query: {..._query, 'per_pagina': '200', 'pagina': '${lette ~/ 200 + 1}'}) as Map)['fatture'] as List),
              colonne: {
                'Numero': 'numero', 'Data': 'data', 'Fornitore': 'fornitore', 'Imponibile €': (f) => numero(f['imponibile']), 'IVA €': (f) => numero(f['iva']),
                'Scadenza': 'data_scadenza', 'Stato': (f) => nomiStati[f['stato']] ?? f['stato'],
                'Contratti': (f) => [for (final c in (f['contratti'] as List? ?? const [])) (c as Map)['codice']],
              },
            ),
          ),
          for (final f in righe) RigaFattura(f, apri: () => _apri('${f['id']}')),
          _Pagine(pagina: _pagina, totale: _r!['totale'] as int, perPagina: _r!['per_pagina'] as int, vai: (p) => _carica(pagina: p)),
        ],
      ],
    ]);
  }
}

class _Pagine extends StatelessWidget {
  const _Pagine({required this.pagina, required this.totale, required this.perPagina, required this.vai});

  final int pagina, totale, perPagina;
  final ValueChanged<int> vai;

  @override
  Widget build(BuildContext context) {
    final ultima = (totale / perPagina).ceil();
    if (ultima <= 1) return const SizedBox.shrink();
    return Row(mainAxisAlignment: MainAxisAlignment.center, children: [
      IconButton(icon: const Icon(Icons.chevron_left), tooltip: 'Pagina precedente', onPressed: pagina > 1 ? () => vai(pagina - 1) : null),
      Text('Pagina $pagina di $ultima'),
      IconButton(icon: const Icon(Icons.chevron_right), tooltip: 'Pagina successiva', onPressed: pagina < ultima ? () => vai(pagina + 1) : null),
    ]);
  }
}

/// Una fattura negli elenchi.
class RigaFattura extends StatelessWidget {
  const RigaFattura(this.f, {super.key, required this.apri, this.aggiunta});

  final Map<String, dynamic> f;
  final VoidCallback apri;
  final String? aggiunta;

  @override
  Widget build(BuildContext context) {
    final contratti = (f['contratti'] as List? ?? const []).cast<Map<String, dynamic>>();
    final nota = f['segno'] == -1;
    final importo = Text('${nota ? '−' : ''}${euro(f['imponibile'])} €', style: Theme.of(context).textTheme.titleSmall);
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 4),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: apri,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            IconaEsito('${f['livello']}', dettaglio: (f['avvisi'] as int? ?? 0) > 0 ? '${f['avvisi']} avvisi' : null),
            const SizedBox(width: 12),
            Expanded(
              child: LayoutBuilder(builder: (context, v) {
                final testo = Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${f['fornitore'] ?? 'Fornitore da scrivere'}', style: const TextStyle(fontWeight: FontWeight.w600)),
                  Text([
                    '${nota ? 'Nota di credito' : f['tipo'] ?? 'Fattura'} n. ${'${f['numero']}'.isEmpty ? '–' : f['numero']} del ${giorno(f['data'])}',
                    if (contratti.isNotEmpty) contratti.map((c) => c['codice']).toSet().join(', '),
                    if (contratti.isEmpty && (f['cig'] as List).isNotEmpty) 'CIG ${(f['cig'] as List).join(', ')}',
                    ?aggiunta,
                  ].join(' · ')),
                  const SizedBox(height: 4),
                  Wrap(spacing: 6, runSpacing: 4, children: [
                    EtichettaStato(nomiStati[f['stato']] ?? '${f['stato']}', allarme: f['stato'] == 'contestata' || f['stato'] == 'rifiutata'),
                    if (f['da_confermare'] == true) const EtichettaStato('Da confermare', allarme: true),
                    if (contratti.isEmpty) const EtichettaStato('Senza contratto'),
                    if (contratti.any((c) => c['proposta'] == true)) const EtichettaStato('Abbinamento proposto'),
                    if (f['scaduta'] == true) EtichettaStato('Scaduta il ${giorno(f['data_scadenza'])}', allarme: true),
                  ]),
                ]);
                return spazioStretto(context, v.maxWidth)
                    ? Column(crossAxisAlignment: CrossAxisAlignment.start, children: [testo, const SizedBox(height: 4), importo])
                    : Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Expanded(child: testo), const SizedBox(width: 12), importo]);
              }),
            ),
          ]),
        ),
      ),
    );
  }
}

/// Che cosa è successo a ogni file caricato; restituisce l'id della fattura da aprire.
class EsitoCaricamento extends StatelessWidget {
  const EsitoCaricamento(this.r, {super.key});

  final Map<String, dynamic> r;

  @override
  Widget build(BuildContext context) {
    final esiti = (r['esiti'] as List).cast<Map<String, dynamic>>();
    final conteggi = r['conteggi'] as Map<String, dynamic>;
    const nomi = {'nuova': 'nuove', 'aggiornata': 'aggiornate', 'invariata': 'già presenti', 'scartata': 'scartate'};
    return AlertDialog(
      insetPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 24),
      title: const Text('Esito del caricamento'),
      content: SizedBox(
        width: 640,
        child: ListView(shrinkWrap: true, children: [
          Text([for (final n in nomi.entries) if (conteggi[n.key] != null) '${conteggi[n.key]} ${n.value}'].join(' · ')),
          const SizedBox(height: 8),
          for (final e in esiti)
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: IconaEsito(e['esito'] == 'scartata' ? 'errore' : e['da_confermare'] == true || (e['contratti'] as List).isEmpty ? 'attenzione' : 'ok'),
              title: Text(e['numero'] == null ? '${e['file']}' : '${e['fornitore'] ?? 'Fornitore da scrivere'}, n. ${e['numero']}'),
              subtitle: Text([
                '${e['messaggio']}',
                if (e['fattura_id'] != null)
                  (e['contratti'] as List).isEmpty ? 'nessun contratto riconosciuto' : 'contratto ${(e['contratti'] as List).map((c) => c['codice']).join(', ')}',
                if (e['numero'] != null) '${e['file']}',
              ].join(' · ')),
              trailing: e['fattura_id'] == null ? null : TextButton(onPressed: () => Navigator.pop(context, '${e['fattura_id']}'), child: const Text('Apri')),
            ),
        ]),
      ),
      actions: [FilledButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
    );
  }
}
