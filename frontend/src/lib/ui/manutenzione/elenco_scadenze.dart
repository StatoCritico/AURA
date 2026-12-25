import 'package:flutter/material.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import 'comune_manutenzione.dart';
import 'stato_sedi.dart';

/// Tutte le scadenze dei registri che l'utente vede, con i rinnovi di Prev. incendi (GET /manutenzione/scadenze), dalla più
/// vecchia; con [sede] solo le sue. Un clic apre la riga; [onSede] apre il fascicolo della sede.
class ElencoScadenze extends StatefulWidget {
  const ElencoScadenze({super.key, this.sede, this.padiglione, this.onSede});

  final int? sede;
  final int? padiglione;
  final ValueChanged<int>? onSede;

  @override
  State<ElencoScadenze> createState() => _ElencoScadenzeState();
}

class _ElencoScadenzeState extends State<ElencoScadenze> {
  late int _entro = widget.sede == null ? 365 : 0;
  String _materia = '';
  final _cerca = TextEditingController();
  late Future<Map<String, dynamic>> _dati = _leggi();

  Future<Map<String, dynamic>> _leggi() async => await apiDi(context).get('$percorsoManutenzione/scadenze', query: {
        'entro': '$_entro',
        if (widget.sede != null) 'sede_id': '${widget.sede}',
        if (widget.padiglione != null) 'padiglione_id': '${widget.padiglione}',
      }) as Map<String, dynamic>;

  void _ricarica() => setState(() {
        _dati = _leggi();
      });

  @override
  void didUpdateWidget(ElencoScadenze vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.sede != widget.sede || vecchio.padiglione != widget.padiglione) _ricarica();
  }

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Future<void> _apri(Map<String, dynamic> r) async {
    await apriRigaRegistro(context,
        tabella: '${r['tabella']}', id: r['id'] as int, titolo: '${r['registro']} · ${r['sede']}', scheda: r['scheda'] as String?);
    if (mounted) _ricarica();
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) {
          final tema = Theme.of(context);
          final tutte = (d['scadenze'] as List).cast<Map<String, dynamic>>();
          final materie = {for (final r in tutte) '${r['materia']}': '${r['etichetta_materia']}'};
          final parole = _cerca.text.toLowerCase().split(' ').where((p) => p.isNotEmpty);
          final righe = [
            for (final r in tutte)
              if ((!materie.containsKey(_materia) || r['materia'] == _materia) &&
                  parole.every('${r['sede']} ${r['padiglione']} ${r['etichetta']} ${r['che_cosa']} ${r['etichetta_materia']}'.toLowerCase().contains))
                r,
          ];
          final scadute = righe.where((r) => r['esito'] == 'scaduta').length;
          final vicine = righe.where((r) => r['esito'] == 'in_scadenza').length;
          final nascosti = (d['nascosti'] as List? ?? const []).cast<String>();
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
            Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text('Scadute: $scadute · entro ${d['preavviso']} giorni: $vicine · in elenco: ${righe.length}',
                  style: tema.textTheme.titleSmall),
              if (widget.sede == null)
                SizedBox(
                  width: 260,
                  child: TextField(
                    key: const ValueKey('scadenze-cerca'),
                    controller: _cerca,
                    onChanged: (_) => setState(() {}),
                    decoration: const InputDecoration(
                        labelText: 'Cerca sede o scadenza', isDense: true, border: OutlineInputBorder(), prefixIcon: Icon(Icons.search)),
                  ),
                ),
              DropdownButton<String>(
                value: materie.containsKey(_materia) ? _materia : '',
                items: [
                  const DropdownMenuItem(value: '', child: Text('Tutte le materie')),
                  for (final e in materie.entries) DropdownMenuItem(value: e.key, child: Text(e.value)),
                ],
                onChanged: (v) => setState(() => _materia = v ?? ''),
              ),
              DropdownButton<int>(
                value: _entro,
                items: const [
                  DropdownMenuItem(value: 90, child: Text('Entro 3 mesi')),
                  DropdownMenuItem(value: 180, child: Text('Entro 6 mesi')),
                  DropdownMenuItem(value: 365, child: Text('Entro 1 anno')),
                  DropdownMenuItem(value: 730, child: Text('Entro 2 anni')),
                  DropdownMenuItem(value: 0, child: Text('Tutte le date')),
                ],
                onChanged: (v) {
                  _entro = v ?? 365;
                  _ricarica();
                },
              ),
              IconButton(tooltip: 'Aggiorna', onPressed: _ricarica, icon: const Icon(Icons.refresh)),
              ScaricaTabella.mappe(titolo: 'Scadenze', elenco: righe, colonne: {
                'Sede': 'sede', 'Padiglione': 'padiglione', 'Materia': 'etichetta_materia', 'Voce': 'etichetta', 'Che cosa scade': 'che_cosa',
                'Scadenza': 'scadenza', 'Giorni': 'giorni', 'Registro': 'registro',
              }),
            ]),
            if (nascosti.isNotEmpty)
              Text('Non comprese, perché non puoi vederle: ${nascosti.join(', ')}.', style: tema.textTheme.bodySmall),
            const SizedBox(height: 8),
            if (righe.isEmpty) const Padding(padding: EdgeInsets.all(12), child: Text('Nessuna scadenza nel periodo scelto.')),
            for (final r in righe.take(500)) _riga(tema, r),
            if (righe.length > 500) Text('Mostrate le prime 500 di ${righe.length}: restringi la ricerca, o usa «Scarica» per averle tutte.'),
          ]);
        },
      );

  Widget _riga(ThemeData tema, Map<String, dynamic> r) {
    final scaduta = r['esito'] == 'scaduta';
    final (colore, icona, _) = statiSede[scaduta ? 'rosso' : r['esito'] == 'in_scadenza' ? 'giallo' : 'verde']!;
    return ListTile(
      key: ValueKey('scadenza-${r['tabella']}-${r['id']}'),
      dense: true,
      leading: Icon(icona, color: colore, semanticLabel: scaduta ? 'Scaduta' : r['esito'] == 'in_scadenza' ? 'Vicina' : 'Lontana'),
      title: Text([if (widget.sede == null) r['sede'], r['padiglione'], r['etichetta']].nonNulls.join(' · ')),
      subtitle: Text([r['etichetta_materia'], r['che_cosa'], quandoScade(r)].nonNulls.join(' · '),
          style: scaduta ? TextStyle(color: tema.colorScheme.error) : null),
      trailing: widget.onSede == null
          ? const Icon(Icons.open_in_new, size: 18, semanticLabel: 'Apri la scheda')
          : IconButton(
              tooltip: 'Fascicolo della sede',
              onPressed: () => widget.onSede!(r['sede_id'] as int),
              icon: const Icon(Icons.folder_open_outlined, size: 20)),
      onTap: () => _apri(r),
    );
  }
}
