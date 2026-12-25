import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'prezzari_comune.dart';
import 'prezzari_ricerca.dart';

/// Due edizioni a confronto: variazioni di prezzo, voci nuove e tolte, medie per capitolo.
class ConfrontoPrezzari extends StatefulWidget {
  const ConfrontoPrezzari({super.key, required this.stato});

  final StatoPrezzari stato;

  @override
  State<ConfrontoPrezzari> createState() => _ConfrontoPrezzariState();
}

class _ConfrontoPrezzariState extends State<ConfrontoPrezzari> {
  static const _stati = {
    'cambiate': 'Tutto ciò che cambia', 'aumentato': 'Aumentate', 'diminuito': 'Diminuite', 'uguale': 'Uguali', 'nuova': 'Nuove', 'tolta': 'Tolte',
    'um_diversa': 'U.M. diversa', 'descrizione_diversa': 'Descrizione diversa', //
  };
  final _testo = TextEditingController();
  String? _prima, _dopo;
  String _filtro = 'cambiate';
  Dati? _esito;
  List<Dati> _righe = const [];
  Object? _errore;
  bool _lavoro = false;
  int _giro = 0;

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  Map<String, String> get _query => {'prima': _prima!, 'dopo': _dopo!, 'stato': _filtro, 'q': _testo.text};

  Future<void> _carica({bool altre = false}) async {
    if (_prima == null || _dopo == null) return;
    final giro = ++_giro;
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.stato.api.get('$basePrezzari/confronto', query: {..._query, 'n': '50', if (altre) 'da': '${_righe.length}'}) as Dati;
      if (!mounted || giro != _giro) return;
      setState(() {
        _esito = r;
        _righe = [if (altre) ..._righe, ...(r['righe'] as List).cast<Dati>()];
        _lavoro = false;
      });
    } catch (e) {
      if (mounted && giro == _giro) {
        setState(() {
          _errore = e;
          _esito = null;
          _righe = const [];
          _lavoro = false;
        });
      }
    }
  }

  Future<void> _esporta(String formato) async {
    try {
      final b = await widget.stato.api.getBytes('$basePrezzari/confronto/esporta', query: {..._query, 'formato': formato});
      widget.stato.scarica(b, 'confronto_prezzari.$formato');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final testi = Theme.of(context).textTheme;
    final n = _esito?['conteggi'] as Dati?;
    final capitoli = ((_esito?['capitoli'] as List?) ?? const []).cast<Dati>();
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 12, runSpacing: 12, children: [
        SceltaPrezzario(
            stato: widget.stato,
            valore: _prima,
            etichetta: 'Prima',
            cambia: (v) {
              _prima = v;
              _carica();
            }),
        SceltaPrezzario(
            stato: widget.stato,
            valore: _dopo,
            etichetta: 'Dopo',
            cambia: (v) {
              _dopo = v;
              _carica();
            }),
      ]),
      const SizedBox(height: 8),
      Text('Le voci si abbinano per codice, senza il prefisso dell\'edizione (RER25-, TOS26_…). Un codice cambiato risulta tolto e nuovo.', style: testi.bodySmall),
      if (_lavoro) const LinearProgressIndicator(),
      if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (n != null) ...[
        const SizedBox(height: 12),
        Text(
            _esito!['media'] == null
                ? 'Nessuna voce con lo stesso codice e la stessa unità di misura'
                : 'Variazione media ${variazione(_esito!['media'])} sulle voci comuni (media semplice, non pesata sulle quantità)',
            style: testi.titleMedium),
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 8, children: [
          for (final s in _stati.entries)
            ChoiceChip(
              label: Text(s.key == 'cambiate' ? s.value : '${s.value} (${n[s.key]})'),
              selected: _filtro == s.key,
              onSelected: (_) {
                _filtro = s.key;
                _carica();
              },
            ),
        ]),
        const SizedBox(height: 8),
        Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 300),
            child: TextField(
                controller: _testo,
                decoration: const InputDecoration(labelText: 'Codice o capitolo', isDense: true, prefixIcon: Icon(Icons.search)),
                onSubmitted: (_) => _carica()),
          ),
          AzioneModifica(child: OutlinedButton.icon(onPressed: () => _esporta('xlsx'), icon: const Icon(Icons.table_view_outlined), label: const Text('Excel'))),
          AzioneModifica(child: OutlinedButton.icon(onPressed: () => _esporta('pdf'), icon: const Icon(Icons.picture_as_pdf_outlined), label: const Text('PDF'))),
          ScaricaTabella.mappe(
            titolo: 'Confronto dei prezzari',
            elenco: _righe,
            totale: _esito!['totale'] as int,
            tutte: () => ScaricaTabella.tutteLePagine(_esito!['totale'] as int,
                (lette) async => (await widget.stato.api.get('$basePrezzari/confronto', query: {..._query, 'n': '200', 'da': '$lette'}) as Map)['righe'] as List),
            colonne: {
              'Codice': (r) => ((r['dopo'] ?? r['prima']) as Map)['codice'], 'Descrizione': (r) => ((r['dopo'] ?? r['prima']) as Map)['descrizione'],
              'U.M.': (r) => ((r['dopo'] ?? r['prima']) as Map)['um'], 'Prezzo prima €': (r) => num.tryParse('${(r['prima'] as Map?)?['prezzo']}'),
              'Prezzo dopo €': (r) => num.tryParse('${(r['dopo'] as Map?)?['prezzo']}'), 'Variazione %': (r) => num.tryParse('${r['variazione']}'),
            },
          ),
        ]),
        if (capitoli.length > 1)
          ExpansionTile(tilePadding: EdgeInsets.zero, title: const Text('Variazione media per capitolo'), children: [
            for (final c in capitoli)
              ListTile(dense: true, contentPadding: EdgeInsets.zero, title: Text('${c['capitolo']}'), subtitle: Text('${c['voci']} voci comuni'), trailing: Text(variazione(c['media']))),
          ]),
        Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Text('${_esito!['totale']} voci', style: testi.bodySmall)),
        for (final r in _righe) _riga(r),
        if (_righe.length < (_esito!['totale'] as int))
          Center(child: OutlinedButton(onPressed: _lavoro ? null : () => _carica(altre: true), child: const Text('Mostra altre'))),
      ],
    ]);
  }

  Widget _riga(Dati r) {
    final prima = r['prima'] as Dati?, dopo = r['dopo'] as Dati?;
    final v = (dopo ?? prima)!;
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 3),
      child: ListTile(
        onTap: () => showDialog<bool>(context: context, builder: (_) => FinestraVoce(stato: widget.stato, id: v['id'] as int)),
        title: Text('${v['codice']} · ${switch ((prima, dopo)) {
          (null, _) => 'nuova, ${prezzo(dopo!['prezzo'])} €/${dopo['um'] ?? '–'}',
          (_, null) => 'tolta, era ${prezzo(prima!['prezzo'])} €/${prima['um'] ?? '–'}',
          _ => '${prezzo(prima!['prezzo'])} → ${prezzo(dopo!['prezzo'])} €/${dopo['um'] ?? '–'}',
        }}'),
        subtitle: Text('${v['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
        trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
          if (r['variazione'] != null) Text(variazione(r['variazione'])),
          if (r['um_diversa'] == true) Text('u.m. ${prima?['um'] ?? '–'} → ${dopo?['um'] ?? '–'}', style: Theme.of(context).textTheme.bodySmall),
          if (r['descrizione_diversa'] == true) Text('testo diverso', style: Theme.of(context).textTheme.bodySmall),
        ]),
      ),
    );
  }
}
