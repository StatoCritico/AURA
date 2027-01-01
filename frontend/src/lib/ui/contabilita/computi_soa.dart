import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'computi_classifica.dart';
import 'computi_controlli.dart';
import 'comune.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

/// Categorie SOA di un computo per la gara: importi, prevalente e scorporabili, classifiche, manodopera e sicurezza.
class FinestraSoa extends StatefulWidget {
  const FinestraSoa({super.key, required this.api, required this.computo});

  final ApiClient api;
  final ComputoScelto computo;

  @override
  State<FinestraSoa> createState() => _FinestraSoaState();
}

class _FinestraSoaState extends State<FinestraSoa> {
  Dati? _dati;
  Object? _errore;
  bool _aParte = false, _lavoro = false;

  Map<String, String> get _query => {if (_aParte) 'ripartisci': '0'};

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await widget.api.get('${widget.computo.verifiche}/soa', query: _query) as Dati;
      if (mounted) setState(() => _dati = r);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  /// Una bozza nel modulo «Nuovi affidamenti» con importi, manodopera, oneri e categorie. Il resto lo scrive il RUP.
  Future<void> _porta(Dati p) async {
    final righe = elencoDi(p['righe']);
    final senza = num.tryParse('${p['importo_senza_incidenza']}') ?? 0;
    final testo = [
      'AURA apre una bozza in Contratti → Nuovi affidamenti con: lavori ${euro(p['lavori'])} €, oneri della sicurezza ${euro(p['sicurezza'])} €, manodopera ${euro(p['manodopera'])} €, '
          'categorie ${[for (final r in righe) if (r['ruolo'] != 'assorbita') r['codice']].join(', ')}.',
      if (senza > 0) 'La manodopera non comprende voci per ${euro(p['importo_senza_incidenza'])} €, che non ne indicano l\'incidenza: completala nel modulo.',
    ].join('\n\n');
    if (!await conferma(context, 'Porta in Nuovi affidamenti', testo) || !mounted) return;
    setState(() => _lavoro = true);
    try {
      await widget.api.post('/api/v1/contratti/proposte', {
        'categoria': 'L', 'natura': 'lavori', 'oggetto_rup': widget.computo.titolo, 'importo_base': p['lavori'], 'oneri_inclusi': false, 'oneri_sicurezza_tipo': 'euro', //
        'oneri_sicurezza': p['sicurezza'], if (p['manodopera'] != null) 'manodopera_tipo': 'euro', if (p['manodopera'] != null) 'manodopera_euro': p['manodopera'], //
        'soa_categorie': [for (final r in righe) if (r['ruolo'] != 'assorbita') r['codice']], //
      });
      if (mounted) mostraMessaggio(context, 'Bozza creata in Contratti → Nuovi affidamenti');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _dati;
    return FinestraLavori(
      titolo: 'Categorie SOA e manodopera – ${widget.computo.titolo}',
      larghezza: 1200,
      corpo: d == null
          ? Center(child: _errore == null ? const CircularProgressIndicator() : Padding(padding: const EdgeInsets.all(16), child: Text('$_errore')))
          : ElencoClassificazione(
              api: widget.api,
              percorso: '${widget.computo.verifiche}/soa',
              modello: '${widget.computo.verifiche}/soa/modello',
              dati: d,
              nome: 'categoria',
              perCategoria: true,
              aggiorna: (r) {
                setState(() => _dati = r);
                if (_aParte) _carica();
              },
              testa: _testa(d['prospetto'] as Dati),
            ),
    );
  }

  List<Widget> _testa(Dati p) {
    final righe = elencoDi(p['righe']), testi = Theme.of(context).textTheme;
    return [
      Text('Assegna una categoria OG/OS alle voci, o a una categoria intera del computo. Vale prima la scelta sulla voce. Una proposta conta solo dopo la conferma.', style: testi.bodySmall),
      const SizedBox(height: 12),
      Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        FilterChip(
          key: const ValueKey('sicurezza-a-parte'),
          label: const Text('Sicurezza a parte'),
          tooltip: 'Altrimenti i costi della sicurezza si dividono fra le categorie in proporzione ai lavori',
          selected: _aParte,
          onSelected: (v) {
            setState(() => _aParte = v);
            _carica();
          },
        ),
        MenuStampa(api: widget.api, percorso: '${widget.computo.verifiche}/soa/documento', nome: 'categorie_lavori', testo: 'Prospetto', query: _query),
        AzioneModifica(
          child: FilledButton.tonalIcon(
            key: const ValueKey('porta-affidamento'),
            onPressed: p['completo'] == true && !_lavoro ? () => _porta(p) : null,
            icon: const Icon(Icons.post_add_outlined),
            label: const Text('Porta in Nuovi affidamenti'),
          ),
        ),
        ScaricaTabella.mappe(titolo: 'Categorie dei lavori', elenco: righe, colonne: {
          'Categoria': 'codice', 'Descrizione': 'nome', 'Ruolo': 'nome_ruolo', 'Lavori €': (r) => num.tryParse('${r['lavori']}'), 'Sicurezza €': (r) => num.tryParse('${r['sicurezza']}'),
          'Totale €': (r) => num.tryParse('${r['totale']}'), '%': (r) => num.tryParse('${r['percentuale']}'), 'Manodopera €': (r) => num.tryParse('${r['manodopera']}'), //
          'Manodopera %': (r) => num.tryParse('${r['manodopera_percentuale']}'), 'Qualificazione': 'qualificazione',
        }),
      ]),
      const SizedBox(height: 8),
      if (righe.isEmpty) const Text('Nessuna voce ha ancora una categoria: conferma le proposte qui sotto o scegli tu.'),
      if (righe.isNotEmpty)
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: TabellaLettura(DataTable(
            columnSpacing: 24,
            columns: const [
              DataColumn(label: Text('Categoria')),
              DataColumn(label: Text('Ruolo')),
              DataColumn(label: Text('Lavori €'), numeric: true),
              DataColumn(label: Text('Sicurezza €'), numeric: true),
              DataColumn(label: Text('Totale €'), numeric: true),
              DataColumn(label: Text('%'), numeric: true),
              DataColumn(label: Text('Manodopera €'), numeric: true),
              DataColumn(label: Text('Manod. %'), numeric: true),
              DataColumn(label: Text('Qualificazione')),
            ],
            rows: [
              for (final r in righe)
                DataRow(cells: [
                  DataCell(Tooltip(message: '${r['nome']}', child: Text('${r['codice']}'))),
                  DataCell(Text('${r['nome_ruolo']}')),
                  for (final k in const ['lavori', 'sicurezza', 'totale', 'percentuale', 'manodopera', 'manodopera_percentuale']) DataCell(Text(euro(r[k]))),
                  DataCell(Text('${r['qualificazione']}')),
                ]),
              DataRow(cells: [
                const DataCell(Text('Totale')),
                const DataCell(Text('')),
                for (final k in const ['lavori', 'sicurezza', 'totale']) DataCell(Text(euro(p[k]))),
                const DataCell(Text('')),
                for (final k in const ['manodopera', 'manodopera_percentuale']) DataCell(Text(euro(p[k]))),
                const DataCell(Text('')),
              ]),
            ],
          )),
        ),
      Avvisi((p['avvisi'] as List?) ?? const []),
      Text('${p['fonte']}', style: testi.bodySmall),
    ];
  }
}
