import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../patrimonio/api_patrimonio.dart';
import '../permessi.dart';
import 'sottoschede.dart';

const percorsoImpianti = '/api/v1/energia/impianti';

/// Impianti importati senza la sede, per ambito: come le unità del catasto da associare, si sceglie la sede vera (AURA
/// ne propone alcune) e si preme «Associa».
class ImpiantiDaAssociare extends StatefulWidget {
  const ImpiantiDaAssociare({super.key, this.suCambiati});

  /// Quanti restano, a ogni lettura.
  final void Function(int quanti)? suCambiati;

  @override
  State<ImpiantiDaAssociare> createState() => _ImpiantiDaAssociareState();
}

class _ImpiantiDaAssociareState extends State<ImpiantiDaAssociare> {
  late final ApiClient _api = context.read<ApiClient>();
  Map<String, dynamic>? _dati;
  Object? _errore;
  bool _lavoro = false;
  List<Voce> _sedi = const [];
  final Map<int, int> _scelte = {}; // impianto → sede

  @override
  void initState() {
    super.initState();
    ApiPatrimonio(_api).voci('sedi').then((v) {
      if (mounted) setState(() => _sedi = v.where((s) => !RegExp(r'^[1-9][0-9]?XXX\b').hasMatch(s.etichetta)).toList());
    }, onError: (_) {}); // senza l'elenco restano le sedi proposte
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await _api.get('$percorsoImpianti/da_associare') as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _dati = r;
        _errore = null;
      });
      widget.suCambiati?.call(r['totale'] as int? ?? 0);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _associa(Map<String, dynamic> i, int sede) async {
    setState(() => _lavoro = true);
    try {
      final r = await _api.post('$percorsoImpianti/associa', {'id': i['id'], 'sede_id': sede}) as Map<String, dynamic>;
      _scelte.remove(i['id']);
      await _carica();
      if (mounted) {
        mostraMessaggio(context, '«${i['denominazione']}» associato'
            '${r['ricordato'] == true ? '; «${i['luogo_nel_file']}» si ricorda per le prossime importazioni' : ''}');
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final ambiti = ((_dati?['ambiti'] as List?) ?? const []).cast<Map<String, dynamic>>();
    return ListView(padding: const EdgeInsets.all(12), children: [
      if (_lavoro || _dati == null && _errore == null) const LinearProgressIndicator(),
      Row(children: [
        const Expanded(
          child: Text('Impianti importati senza una sede riconosciuta: stanno sulla sede del loro ambito finché non scegli quella vera. '
              'Se la sede non c\'è ancora, aggiungila in Patrimonio.'),
        ),
        IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh, size: 20), onPressed: _lavoro ? null : _carica),
      ]),
      if (_errore != null) Text('Dati non disponibili: $_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (_dati != null && ambiti.isEmpty)
        const Padding(padding: EdgeInsets.symmetric(vertical: 24), child: Text('Nessun impianto da associare.')),
      for (final a in ambiti) ...[
        Padding(
          padding: const EdgeInsets.only(top: 16, bottom: 4),
          child: Text('Ambito ${a['numero']} – ${a['nome'] ?? ''} (${(a['impianti'] as List).length})',
              style: Theme.of(context).textTheme.titleMedium),
        ),
        for (final i in (a['impianti'] as List).cast<Map<String, dynamic>>()) _impianto(context, i),
      ],
    ]);
  }

  Widget _impianto(BuildContext context, Map<String, dynamic> i) {
    final id = i['id'] as int;
    final proposte = (i['proposte'] as List).cast<Map<String, dynamic>>();
    final idProposti = {for (final p in proposte) p['id'] as int};
    final scelta = _scelte[id] ?? (proposte.isEmpty ? null : proposte.first['id'] as int);
    final descrizione = Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('${i['denominazione']}', style: Theme.of(context).textTheme.titleSmall),
      Text([
        '${i['tipo']}',
        if (i['potenza_kw'] != null) '${numeroItaliano(i['potenza_kw'])} kW',
        '${i['stato']}',
        if (i['ubicazione'] != null) '${i['ubicazione']}',
      ].join(' · ')),
    ]);
    final sede = DropdownButton<int>(
      key: ValueKey('sede-$id'),
      isExpanded: true,
      value: scelta,
      hint: const Text('Scegli la sede'),
      items: [
        for (final p in proposte)
          DropdownMenuItem(value: p['id'] as int, child: Text('★ ${p['etichetta']}', overflow: TextOverflow.ellipsis)),
        for (final s in _sedi)
          if (!idProposti.contains(s.id)) DropdownMenuItem(value: s.id, child: Text(s.etichetta, overflow: TextOverflow.ellipsis)),
      ],
      onChanged: _lavoro ? null : (v) => setState(() => v == null ? _scelte.remove(id) : _scelte[id] = v),
    );
    final associa = AzioneModifica(
      child: FilledButton(
        key: ValueKey('associa-$id'),
        onPressed: _lavoro || scelta == null || _dati?['modificabile'] != true ? null : () => _associa(i, scelta),
        child: const Text('Associa'),
      ),
    );
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: LayoutBuilder(
          builder: (context, spazio) => spazio.maxWidth < 700
              ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  descrizione,
                  sede,
                  Align(alignment: Alignment.centerRight, child: associa),
                ])
              : Row(children: [
                  Expanded(child: descrizione),
                  const SizedBox(width: 12),
                  SizedBox(width: 340, child: sede),
                  const SizedBox(width: 12),
                  associa,
                ]),
        ),
      ),
    );
  }
}
