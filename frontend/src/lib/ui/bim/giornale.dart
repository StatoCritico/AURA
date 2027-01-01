import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'comuni_bim.dart';
import 'giornale_pagina.dart';
import 'modulo_modello.dart';
import 'segnalazione_nuova.dart' show CampoData;
import 'stato_bim.dart';

const mesi = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre',
  'novembre', 'dicembre'];
const _giorni = ['lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato', 'domenica'];

/// «giovedì 24 dicembre 2026».
String giornoIntero(DateTime d) => '${_giorni[d.weekday - 1]} ${d.day} ${mesi[d.month - 1]} ${d.year}';

/// Giornale dei lavori di un contratto (D.Lgs. 36/2023, allegato II.14, art. 12): le pagine del mese nel calendario o in
/// elenco, la pagina del giorno in un modulo comodo dal telefono.
class GiornaleBim extends StatefulWidget {
  const GiornaleBim({super.key, this.oggi});

  /// Il giorno di oggi (per le prove).
  final DateTime? oggi;

  @override
  State<GiornaleBim> createState() => _GiornaleBimState();
}

class _GiornaleBimState extends State<GiornaleBim> {
  late final DateTime _oggi = DateUtils.dateOnly(widget.oggi ?? DateTime.now());
  late DateTime _mese = DateTime(_oggi.year, _oggi.month);
  Future<List<Riga>>? _pagine;
  Object? _contratto;
  bool _calendario = true;

  /// La pagina aperta: id di una esistente, o il giorno di una nuova.
  String? _aperta;
  DateTime? _nuova;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final stato = context.watch<StatoBim>();
    final c = stato.contratto?['id'];
    if (c != _contratto) {
      _contratto = c;
      _aperta = null;
      _nuova = null;
      _carica();
    }
    if (stato.prendiDaAprire('giornale') case final id?) {
      _aperta = id; // da una segnalazione nata qui
      _nuova = null;
    }
  }

  void _carica() {
    if (_contratto == null) return;
    setState(() {
      _pagine = apiDi(context)
          .get('$percorsoBim/giornale', query: {'contratto_id': '$_contratto'})
          .then((r) => elencoDi(r, 'pagine')
            ..sort((a, b) {
              final c = '${b['data']}'.compareTo('${a['data']}');
              return c != 0 ? c : ((b['progressivo'] as num?) ?? 0).compareTo((a['progressivo'] as num?) ?? 0);
            }));
    });
  }

  Future<void> _scegliContratto() async {
    final stato = context.read<StatoBim>();
    final c = await scegliContratto(context);
    if (c != null) stato.scegliContratto(c);
  }

  /// Un giorno del calendario: la sua pagina (o le sue: rettifiche), oppure una nuova.
  Future<void> _apriGiorno(DateTime g, List<Riga> pagine) async {
    final del = [for (final p in pagine) if ('${p['data']}'.startsWith(isoData(g))) p];
    if (del.length == 1) return setState(() => _aperta = '${del.first['id']}');
    if (del.length > 1) {
      final id = await showModalBottomSheet<String>(
        context: context,
        builder: (c) => SafeArea(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            for (final p in del) ListTile(title: Text(_titolo(p)), onTap: () => Navigator.pop(c, '${p['id']}')),
          ]),
        ),
      );
      if (id != null && mounted) setState(() => _aperta = id);
      return;
    }
    if (soloConsultazione(context)) return mostraMessaggio(context, 'Nessuna pagina per il ${formatData(isoData(g))}.');
    if (g.isAfter(_oggi)) return mostraMessaggio(context, 'Il giornale si compila il giorno stesso: questa data non è ancora arrivata.');
    setState(() => _nuova = g);
  }

  static String _titolo(Riga p) =>
      'Pagina ${p['progressivo'] ?? ''} · ${formatData(p['data'])}${testoDi(p['rettifica_di']).isEmpty ? '' : ' · rettifica'}';

  Future<void> _esporta() async {
    DateTime? dal, al;
    var formato = 'pdf';
    var segnalazioni = false;
    final api = apiDi(context);
    await apriModulo(
      context,
      titolo: 'Scarica il giornale',
      etichettaSalva: 'Scarica',
      larghezza: 420,
      contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        CampoData(etichetta: 'Dal (vuoto: dall\'inizio)', valore: dal, onCambia: (d) => aggiorna(() => dal = d)),
        const SizedBox(height: 12),
        CampoData(etichetta: 'Al (vuoto: fino all\'ultima pagina)', valore: al, onCambia: (d) => aggiorna(() => al = d)),
        const SizedBox(height: 12),
        SceltaBim(
          etichetta: 'Formato',
          valore: formato,
          voci: const {'pdf': 'PDF', 'docx': 'DOCX (Word)'},
          onCambia: (v) => aggiorna(() => formato = v ?? formato),
        ),
        CheckboxListTile(
          key: const ValueKey('giornale-stampa-segnalazioni'),
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          value: segnalazioni,
          onChanged: (v) => aggiorna(() => segnalazioni = v ?? false),
          title: const Text('Riporta le segnalazioni aperte dalle pagine'),
          subtitle: const Text('Numero e stato di oggi: non fanno parte della pagina chiusa'),
        ),
      ]),
      salva: () async {
        if (dal != null && al != null && al!.isBefore(dal!)) throw 'La data finale viene prima di quella iniziale.';
        await salvaFile(api, '$percorsoBim/giornale/esporta', 'giornale.$formato', query: {
          'formato': formato,
          'contratto_id': '$_contratto',
          'dal': dal == null ? '' : isoData(dal!),
          'al': al == null ? '' : isoData(al!),
          if (segnalazioni) 'segnalazioni': '1',
        });
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final contratto = context.watch<StatoBim>().contratto;
    if (contratto == null) {
      return RiquadroAvviso(
        icona: Icons.menu_book_outlined,
        titolo: 'Scegli il contratto',
        righe: const ['Il giornale dei lavori è uno per contratto, con le pagine in ordine di data.'],
        azioni: [
          FilledButton.icon(
            key: const ValueKey('giornale-contratto'),
            onPressed: _scegliContratto,
            icon: const Icon(Icons.search),
            label: const Text('Scegli il contratto'),
          ),
        ],
      );
    }
    if (_aperta != null || _nuova != null) {
      return PaginaGiornale(
        key: ValueKey('${_aperta ?? _nuova}'),
        id: _aperta,
        giorno: _nuova,
        contrattoId: _contratto!,
        chiudi: () {
          setState(() {
            _aperta = null;
            _nuova = null;
          });
          _carica();
        },
        apri: (id) => setState(() {
          _aperta = id;
          _nuova = null;
        }),
      );
    }
    final (codice, oggetto) = testoContratto(contratto);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 4, 0),
        child: Row(children: [
          Expanded(
            child: Text([codice, oggetto].where((x) => x.isNotEmpty).join(' – '),
                maxLines: 2, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleSmall),
          ),
          TextButton(onPressed: _scegliContratto, child: const Text('Cambia')),
        ]),
      ),
      Expanded(
        child: Caricamento<List<Riga>>(
          future: _pagine!,
          riprova: _carica,
          builder: (context, pagine) => ListView(padding: const EdgeInsets.fromLTRB(12, 4, 12, 16), children: [
            Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              FilledButton.icon(
                key: const ValueKey('giornale-oggi'),
                onPressed: () => _apriGiorno(_oggi, pagine),
                icon: const Icon(Icons.today),
                label: const Text('Pagina di oggi'),
              ),
              SegmentedButton<bool>(
                segments: const [
                  ButtonSegment(value: true, icon: Icon(Icons.calendar_month_outlined), tooltip: 'Calendario'),
                  ButtonSegment(value: false, icon: Icon(Icons.list), tooltip: 'Elenco'),
                ],
                selected: {_calendario},
                showSelectedIcon: false,
                onSelectionChanged: (s) => setState(() => _calendario = s.first),
              ),
              AzioneModifica(
                child: OutlinedButton.icon(
                  key: const ValueKey('giornale-esporta'),
                  onPressed: pagine.isEmpty ? null : _esporta,
                  icon: const Icon(Icons.download_outlined),
                  label: const Text('PDF o DOCX'),
                ),
              ),
              ScaricaTabella.mappe(titolo: 'Giornale dei lavori', elenco: pagine, colonne: {
                'Pagina': 'progressivo',
                'Data': 'data',
                'Stato': (p) => p['stato'] == 'chiuso' ? 'chiusa' : 'bozza',
                'Rettifica': (p) => testoDi(p['rettifica_di']).isEmpty ? '' : 'sì',
                'Meteo': 'meteo',
                'Operai': (p) => _operai(p),
                'Lavorazioni': (p) => _lavori(p),
              }),
            ]),
            const SizedBox(height: 8),
            if (_calendario) _griglia(pagine) else ...[
              if (pagine.isEmpty)
                const Padding(padding: EdgeInsets.all(24), child: Text('Ancora nessuna pagina.', textAlign: TextAlign.center)),
              for (final p in pagine) _riga(p),
            ],
          ]),
        ),
      ),
    ]);
  }

  static num _operai(Map p) => vociDi(p['operai']).fold<num>(0, (t, o) => t + (o is Map && o['numero'] is num ? o['numero'] as num : 0));

  static String _lavori(Map p) => [for (final l in vociDi(p['lavorazioni'])) l is Map ? testoDi(l['testo']) : '$l'].join('; ');

  Widget _riga(Riga p) {
    final chiusa = p['stato'] == 'chiuso';
    final operai = _operai(p);
    final lavori = _lavori(p);
    return Card(
      child: ListTile(
        key: ValueKey('pagina-${p['id']}'),
        leading: Icon(chiusa ? Icons.lock_outline : Icons.edit_note, semanticLabel: chiusa ? 'Chiusa' : 'Bozza'),
        title: Text(_titolo(p)),
        subtitle: Text([
          chiusa ? 'chiusa' : 'bozza',
          testoDi(p['meteo']),
          if (operai > 0) '$operai operai',
          lavori,
        ].where((x) => x.isNotEmpty).join(' · '), maxLines: 2, overflow: TextOverflow.ellipsis),
        onTap: () => setState(() => _aperta = '${p['id']}'),
      ),
    );
  }

  Widget _griglia(List<Riga> pagine) {
    final tema = Theme.of(context);
    final perGiorno = <String, List<Riga>>{};
    for (final p in pagine) {
      final d = '${p['data']}';
      if (d.length >= 10) perGiorno.putIfAbsent(d.substring(0, 10), () => []).add(p);
    }
    final vuote = _mese.weekday - 1;
    final n = DateUtils.getDaysInMonth(_mese.year, _mese.month);
    void vaiA(int mesiDaOra) => setState(() => _mese = DateTime(_mese.year, _mese.month + mesiDaOra));
    Widget casella(DateTime g) {
      final del = perGiorno[isoData(g)] ?? const <Riga>[];
      final chiusa = del.isNotEmpty && del.every((p) => p['stato'] == 'chiuso');
      final oggi = g == _oggi;
      final stato = del.isEmpty ? 'nessuna pagina' : (chiusa ? 'pagina chiusa' : 'bozza');
      return Semantics(
        button: true,
        label: '${giornoIntero(g)}, $stato',
        excludeSemantics: true,
        child: InkWell(
          key: ValueKey('giorno-${isoData(g)}'),
          onTap: () => _apriGiorno(g, pagine),
          borderRadius: BorderRadius.circular(8),
          child: Container(
            height: 48,
            decoration: BoxDecoration(
              color: del.isEmpty ? null : (chiusa ? Colors.green.shade50 : Colors.orange.shade50),
              borderRadius: BorderRadius.circular(8),
              border: Border.all(
                color: oggi ? tema.colorScheme.primary : tema.colorScheme.outlineVariant,
                width: oggi ? 2 : 1,
              ),
            ),
            child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
              Text('${g.day}', style: TextStyle(color: g.weekday >= 6 && del.isEmpty ? tema.colorScheme.outline : null)),
              if (del.isNotEmpty)
                Icon(chiusa ? Icons.lock_outline : Icons.edit_note, size: 16,
                    color: chiusa ? Colors.green.shade800 : Colors.orange.shade900),
            ]),
          ),
        ),
      );
    }

    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 560),
        child: Column(children: [
          Row(children: [
            IconButton(tooltip: 'Mese precedente', icon: const Icon(Icons.chevron_left), onPressed: () => vaiA(-1)),
            Expanded(
              child: Text('${mesi[_mese.month - 1]} ${_mese.year}',
                  key: const ValueKey('giornale-mese'), textAlign: TextAlign.center, style: tema.textTheme.titleMedium),
            ),
            IconButton(tooltip: 'Mese successivo', icon: const Icon(Icons.chevron_right), onPressed: () => vaiA(1)),
          ]),
          Row(children: [
            for (final g in _giorni)
              Expanded(child: Text(g.substring(0, 3), textAlign: TextAlign.center, style: tema.textTheme.bodySmall)),
          ]),
          const SizedBox(height: 4),
          for (var s = 0; s < (vuote + n + 6) ~/ 7; s++)
            Row(children: [
              for (var c = 0; c < 7; c++)
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.all(2),
                    child: switch (s * 7 + c - vuote + 1) {
                      final g when g >= 1 && g <= n => casella(DateTime(_mese.year, _mese.month, g)),
                      _ => const SizedBox(height: 48),
                    },
                  ),
                ),
            ]),
          const SizedBox(height: 8),
          Wrap(spacing: 16, runSpacing: 4, children: [
            for (final (i, c, t) in [
              (Icons.lock_outline, Colors.green.shade800, 'pagina chiusa'),
              (Icons.edit_note, Colors.orange.shade900, 'bozza'),
            ])
              Row(mainAxisSize: MainAxisSize.min, children: [Icon(i, size: 16, color: c), const SizedBox(width: 4), Text(t)]),
          ]),
        ]),
      ),
    );
  }
}
