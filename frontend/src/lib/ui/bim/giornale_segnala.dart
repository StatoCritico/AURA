import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'sedi.dart';
import 'segnalazione_nuova.dart';
import 'stato_bim.dart';

/// Dal giornale dei lavori a una segnalazione (31/12/2026, common/bim/giornale_segnalazioni.py): il modulo già compilato con il testo
/// della riga, il contratto, la sede, il giorno e le foto della pagina [indirizzo]. true se è stata creata.
Future<bool> segnalaDalGiornale(BuildContext context, String indirizzo, {required String parte, int? riga, String? allegato}) async {
  final api = apiDi(context);
  final stato = context.read<StatoBim>();
  final Riga p;
  try {
    p = oggettoDi(await api.get('$indirizzo/segnalazioni/proposta', query: {
      'parte': parte,
      if (riga != null) 'riga': '$riga',
      'allegato_id': ?allegato,
    }));
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return false;
  }
  if (!context.mounted) return false;
  // le segnalazioni si leggono sede per sede: se la pagina non ne ha una si usa quella di lavoro, o si sceglie
  var sede = p['sede'] is Map ? oggettoDi(p['sede']) : stato.sede;
  if (sede == null) {
    sede = await sceglieSede(context);
    if (sede == null || !context.mounted) return false;
  }
  final foto = [for (final f in elencoDi(p['foto'])) if (f['scelta'] == true) '${f['id']}'];
  final scelta = sede;
  return apriModuloSegnalazione(
    context,
    dati: {'titolo': p['titolo'], 'descrizione': p['descrizione'], 'tipo': 'Problema'},
    indirizzo: '$indirizzo/segnalazioni',
    insieme: {
      'sede_id': scelta['id'], 'versioni': vociDi(p['versioni']), 'foto': foto, //
      'parte': p['parte'], 'riga': p['riga'], 'allegato_id': p['allegato_id'],
    },
    inizio: (aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Dal giornale del ${formatData(p['data'])}, pagina ${p['progressivo']}'
          '${testoDi(p['contratto']).isEmpty ? '' : ' · contratto ${p['contratto']}'} · sede ${testoDi(scelta['codice'])}'),
      if (elencoDi(p['foto']).isNotEmpty) ...[
        const SizedBox(height: 8),
        Text('Foto e allegati della pagina da collegare', style: Theme.of(context).textTheme.labelLarge),
        for (final f in elencoDi(p['foto']))
          CheckboxListTile(
            key: ValueKey('segnala-foto-${f['id']}'),
            dense: true,
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            value: foto.contains('${f['id']}'),
            title: Text(testoDi(f['nome'])),
            onChanged: (v) => aggiorna(() => v == true ? foto.add('${f['id']}') : foto.remove('${f['id']}')),
          ),
      ],
    ]),
  );
}

/// Le segnalazioni aperte da una pagina, con lo stato di adesso. Stanno fuori dalla pagina: quella chiusa non cambia.
class SegnalazioniDellaPagina extends StatelessWidget {
  const SegnalazioniDellaPagina(this.elenco, {super.key, required this.apri, required this.giorno});

  final List<Riga> elenco;
  final ValueChanged<String> apri;
  final String giorno;

  @override
  Widget build(BuildContext context) => Card(
        key: const ValueKey('pagina-segnalazioni'),
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              Expanded(child: Text('Segnalazioni aperte da questa pagina (${elenco.length})', style: Theme.of(context).textTheme.titleSmall)),
              ScaricaTabella.mappe(titolo: 'Segnalazioni del giornale $giorno', compatto: true, elenco: elenco, colonne: const {
                'Numero': 'numero', 'Titolo': 'titolo', 'Stato': 'stato', 'Assegnata a': 'assegnato_a', 'Scadenza': 'scadenza', //
                'Nata da': 'parte_nome', 'Testo nella pagina': 'testo',
              }),
            ]),
            for (final s in elenco)
              ListTile(
                key: ValueKey('nata-${s['id']}'),
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.flag_outlined),
                title: Text('${s['numero']}. ${testoDi(s['titolo'])}', maxLines: 2, overflow: TextOverflow.ellipsis),
                subtitle: Text([
                  testoDi(s['stato']),
                  testoDi(s['parte_nome']),
                  testoDi(s['assegnato_a']),
                  if (s['scadenza'] != null) 'entro il ${formatData(s['scadenza'])}',
                ].where((x) => x.isNotEmpty).join(' · ')),
                onTap: () => apri('${s['id']}'),
              ),
          ]),
        ),
      );
}

/// Nel dettaglio di una segnalazione nata dal giornale: il giorno di origine, e un tocco ci torna.
class GiornoDiOrigine extends StatelessWidget {
  const GiornoDiOrigine(this.origine, {super.key});

  final Riga origine;

  @override
  Widget build(BuildContext context) {
    final contratto = origine['contratto'];
    return Align(
      alignment: Alignment.centerLeft,
      child: TextButton.icon(
        key: const ValueKey('segnalazione-giornale'),
        onPressed: contratto is! Map
            ? null
            : () => context.read<StatoBim>()
              ..scegliContratto(oggettoDi(contratto))
              ..chiediApertura('giornale', '${origine['pagina_id']}'),
        icon: const Icon(Icons.menu_book_outlined, size: 18),
        label: Text('Dal giornale del ${formatData(origine['data'])}, pagina ${origine['progressivo']} (${testoDi(origine['parte_nome']).toLowerCase()})'),
      ),
    );
  }
}
