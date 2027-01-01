import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comune/tabella_lettura.dart';
import '../scarica_tabella.dart' hide numero;
import 'computi_controlli.dart';
import 'comune.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

/// Scelta del prezzario con cui confrontare un computo: propone quello del contratto. [escludi]: quello che il computo usa già.
class SceltaDelComputo extends StatelessWidget {
  const SceltaDelComputo({super.key, required this.elenco, required this.valore, required this.cambia, this.escludi});

  /// Risposta di GET …/prezzari.
  final Dati elenco;
  final String? valore, escludi;
  final ValueChanged<String?> cambia;

  @override
  Widget build(BuildContext context) => Tendina<String?>(
        'Prezzario',
        valore,
        {
          for (final p in elencoDi(elenco['prezzari']))
            if (p['id'] != escludi) '${p['id']}': '${nomePrezzario(p)}${p['id'] == elenco['predefinito'] ? ' (${'${elenco['perche']}'.toLowerCase()})' : ''}',
        },
        cambia,
        larghezza: 420,
      );
}

/// I prezzi di un computo contro un prezzario: riepilogo per esito e articoli, dal più pesante.
class FinestraPrezzi extends StatefulWidget {
  const FinestraPrezzi({super.key, required this.api, required this.computo});

  final ApiClient api;
  final ComputoScelto computo;

  @override
  State<FinestraPrezzi> createState() => _FinestraPrezziState();
}

class _FinestraPrezziState extends State<FinestraPrezzi> {
  Dati? _prezzari, _esito;
  String? _scelto, _filtro;
  Object? _errore;
  bool _lavoro = true;

  @override
  void initState() {
    super.initState();
    _apri();
  }

  Future<void> _apri() async {
    try {
      final r = await widget.api.get('${widget.computo.verifiche}/prezzari') as Dati;
      if (!mounted) return;
      setState(() {
        _prezzari = r;
        _scelto = (r['predefinito'] ?? r['del_computo']) as String?;
        _lavoro = false;
      });
      if (_scelto != null) await _controlla();
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = e;
          _lavoro = false;
        });
      }
    }
  }

  Future<void> _controlla() async {
    final id = _scelto;
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.get('${widget.computo.verifiche}/prezzi', query: {'prezzario_id': id!}) as Dati;
      if (mounted && id == _scelto) {
        setState(() {
          _esito = r;
          _filtro = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final r = _esito, testi = Theme.of(context).textTheme;
    final sintesi = elencoDi(r?['riepilogo']);
    final righe = [for (final x in elencoDi(r?['righe'])) if (_filtro == null || x['esito'] == _filtro) x];
    return FinestraLavori(
      titolo: 'Controllo dei prezzi – ${widget.computo.titolo}',
      larghezza: 1200,
      corpo: CustomScrollView(slivers: [
        SliverPadding(
          padding: const EdgeInsets.all(16),
          sliver: SliverList.list(children: [
            Text('Ogni articolo del computo si confronta con la voce del prezzario che ha lo stesso codice, anche di un\'altra edizione.', style: testi.bodySmall),
            const SizedBox(height: 12),
            if (_prezzari != null && elencoDi(_prezzari!['prezzari']).isEmpty) const Text('Non ci sono prezzari: importane uno in Contabilità → Prezzari.'),
            if (_prezzari != null && elencoDi(_prezzari!['prezzari']).isNotEmpty)
              Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
                SceltaDelComputo(
                  elenco: _prezzari!,
                  valore: _scelto,
                  cambia: (v) {
                    if (v == null || v == _scelto) return;
                    _scelto = v;
                    _controlla();
                  },
                ),
                if (r != null) ...[
                  MenuStampa(api: widget.api, percorso: '${widget.computo.verifiche}/prezzi/documento', nome: 'controllo_prezzi', testo: 'Relazione', query: {'prezzario_id': '$_scelto'}),
                  ScaricaTabella.mappe(titolo: 'Controllo dei prezzi', elenco: righe, colonne: {
                    'Codice': 'codice', 'Descrizione': 'descrizione', 'U.M.': 'um', 'Quantità': (x) => num.tryParse('${x['quantita']}'), 'Prezzo del computo': (x) => num.tryParse('${x['prezzo']}'),
                    'Codice nel prezzario': 'codice_prezzario', 'U.M. nel prezzario': 'um_prezzario', 'Prezzo del prezzario': (x) => num.tryParse('${x['prezzo_prezzario']}'), //
                    'Differenza €': (x) => num.tryParse('${x['differenza']}'), 'Differenza %': (x) => num.tryParse('${x['percentuale']}'), 'Importo €': (x) => num.tryParse('${x['importo']}'),
                    'Effetto sul totale €': (x) => num.tryParse('${x['effetto']}'), 'Esito': 'nome_esito', 'Note': 'note',
                  }),
                ],
              ]),
            if (_prezzari != null && _scelto == null && elencoDi(_prezzari!['prezzari']).isNotEmpty)
              const Padding(padding: EdgeInsets.only(top: 12), child: Text('Il contratto non indica un prezzario: scegli quello con cui confrontare.')),
            if (_lavoro) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
            if (_errore != null) Padding(padding: const EdgeInsets.only(top: 12), child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
            if (r != null) ...[
              AvvisoValidita(r['prezzario'] as Dati?),
              const SizedBox(height: 8),
              if (r['ribasso'] != null)
                Text('Sembra un ribasso già nei prezzi: ${euro((r['ribasso'] as Map)['percentuale'])}%', key: const ValueKey('ribasso'), style: testi.titleMedium),
              Avvisi((r['avvisi'] as List?) ?? const []),
              const SizedBox(height: 8),
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: TabellaLettura(DataTable(
                  columns: const [
                    DataColumn(label: Text('Esito')),
                    DataColumn(label: Text('Articoli'), numeric: true),
                    DataColumn(label: Text('Importo €'), numeric: true),
                    DataColumn(label: Text('% del totale'), numeric: true),
                    DataColumn(label: Text('Effetto sul totale €'), numeric: true),
                  ],
                  rows: [
                    for (final x in sintesi)
                      DataRow(cells: [
                        DataCell(Text('${x['nome']}')),
                        DataCell(Text('${x['articoli']}')),
                        DataCell(Text(euro(x['importo']))),
                        DataCell(Text(euro(x['percentuale']))),
                        DataCell(Text(euro(x['effetto']))),
                      ]),
                  ],
                )),
              ),
              const SizedBox(height: 12),
              Wrap(spacing: 8, runSpacing: 8, children: [
                ChoiceChip(label: const Text('Tutti'), selected: _filtro == null, onSelected: (_) => setState(() => _filtro = null)),
                for (final x in sintesi)
                  ChoiceChip(
                    key: ValueKey('esito-${x['esito']}'),
                    label: Text('${x['nome']} (${x['articoli']})'),
                    selected: _filtro == x['esito'],
                    onSelected: (_) => setState(() => _filtro = '${x['esito']}'),
                  ),
              ]),
            ],
          ]),
        ),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
          sliver: SliverList.builder(itemCount: righe.length, itemBuilder: (_, i) => _riga(context, righe[i])),
        ),
      ]),
    );
  }

  Widget _riga(BuildContext context, Dati x) => ListTile(
        contentPadding: EdgeInsets.zero,
        title: Text('${'${x['codice']}'.isEmpty ? 'senza codice' : x['codice']} – ${x['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
        subtitle: Text([
          '${x['nome_esito']}',
          'computo ${prezzo(x['prezzo'])} €/${x['um']}',
          if (x['prezzo_prezzario'] != null) 'prezzario ${prezzo(x['prezzo_prezzario'])} €/${x['um_prezzario'] ?? '–'}',
          if (x['differenza'] != null && num.tryParse('${x['differenza']}') != 0) '${prezzo(x['differenza'])} € (${variazione(x['percentuale'])})',
          if ('${x['note']}'.isNotEmpty) '${x['note']}',
        ].join(' · ')),
        trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
          Text('${euro(x['importo'])} €'),
          if (x['effetto'] != null && num.tryParse('${x['effetto']}') != 0) Text('effetto ${euro(x['effetto'])}', style: Theme.of(context).textTheme.bodySmall),
        ]),
      );
}
