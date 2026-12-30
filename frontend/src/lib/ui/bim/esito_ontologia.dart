import 'package:flutter/material.dart';

import '../scarica_tabella.dart';
import 'classi_it.dart';
import 'comuni_bim.dart';

String _percento(Object? v) => v is num ? '${'$v'.replaceAll('.', ',')}%' : 'non calcolabile';

/// L'esito del controllo di un modello con l'ontologia (common/bim/ontologia.py, controlla): coperti, conformi, che cosa
/// manca classe per classe e gli elementi che nessuna classe descrive.
class EsitoOntologia extends StatelessWidget {
  const EsitoOntologia(this.esito, {super.key});

  final Riga esito;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final r = oggettoDi(esito['riepilogo']);
    final classi = elencoDi(esito['classi']);
    final scoperti = elencoDi(esito['non_coperti']);
    final ambigui = elencoDi(esito['ambigui']);
    final mancanze = elencoDi(esito['mancanze']);
    Widget titolo(String t) =>
        Padding(padding: const EdgeInsets.only(top: 16, bottom: 4), child: Text(t, style: tema.textTheme.titleSmall));
    return Column(key: const ValueKey('esito-ontologia'), crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('${r['elementi'] ?? 0} elementi: ${r['coperti'] ?? 0} descritti dall\'ontologia (${_percento(r['percentuale_coperti'])}), '
          'di cui ${r['conformi'] ?? 0} conformi (${_percento(r['percentuale_conformi'])}).'),
      if (testoDi(esito['avviso']).isNotEmpty)
        Padding(padding: const EdgeInsets.only(top: 4), child: Text(testoDi(esito['avviso']), style: tema.textTheme.bodySmall)),
      if (classi.isNotEmpty) titolo('Classi'),
      for (final c in classi)
        ExpansionTile(
          tilePadding: EdgeInsets.zero,
          shape: const Border(),
          title: Text('${c['codice']} – ${c['nome']}'),
          subtitle: Text('${c['conformi']} conformi su ${c['elementi']} (${_percento(c['percentuale'])})'),
          children: [
            for (final p in elencoDi(c['problemi']))
              ListTile(
                dense: true,
                title: Text([testoDi(p['pset']), testoDi(p['proprieta'])].where((x) => x.isNotEmpty).join('.').isEmpty
                    ? 'Classe IFC diversa da quella attesa'
                    : '${p['pset']}.${p['proprieta']}'),
                subtitle: Text(switch (p['problema']) {
                  'manca' => 'proprietà obbligatoria assente',
                  'fuori_valori' => 'valore non ammesso',
                  _ => testoDi(p['problema']).replaceAll('_', ' '),
                }),
                trailing: Text('${p['elementi']}'),
              ),
            if (elencoDi(c['problemi']).isEmpty) const ListTile(dense: true, title: Text('Nessun problema')),
          ],
        ),
      if (scoperti.isNotEmpty) titolo('Elementi che nessuna classe descrive (${r['non_coperti'] ?? ''})'),
      for (final g in scoperti)
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          title: Text(testoDi(g['classe'])),
          trailing: Text('${g['elementi']}'),
        ),
      if (ambigui.isNotEmpty) titolo('Elementi con più classi possibili (${r['ambigui'] ?? ''})'),
      for (final g in ambigui)
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          title: Text(vociDi(g['classi']).join(' / ')),
          trailing: Text('${g['elementi']}'),
        ),
      if (mancanze.isNotEmpty) ...[
        titolo('Primi elementi da correggere${r['mancanze'] is num ? ' (${r['mancanze']} in tutto)' : ''}'),
        Align(
          alignment: Alignment.centerLeft,
          child: ScaricaTabella.mappe(titolo: 'Elementi da correggere', elenco: mancanze, colonne: const {
            'Classe': 'classe', 'Nome': 'nome', 'Pset': 'pset', 'Proprietà': 'proprieta', 'Motivo': 'motivo', 'Valore': 'valore', //
          }),
        ),
        for (final m in mancanze.take(50))
          ListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            title: Text('${nomeClasse(m['classe'])} ${testoDi(m['nome'])}'),
            subtitle: Text([
              [testoDi(m['pset']), testoDi(m['proprieta'])].where((x) => x.isNotEmpty).join('.'),
              testoDi(m['motivo']),
              if (testoDi(m['valore']).isNotEmpty) 'valore: ${m['valore']}',
            ].where((x) => x.isNotEmpty).join(' · ')),
          ),
      ],
    ]);
  }
}
