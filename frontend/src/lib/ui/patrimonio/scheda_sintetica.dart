import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import 'api_patrimonio.dart';
import 'navigazione.dart';

/// Scheda sintetica di una sede (clic su una sede nella mappa o negli elenchi collegati), con
/// la freccia che apre la pagina Sedi con la scheda singola di quella sede e la X che la chiude
/// (17/12/2026: sopra la mappa il clic fuori dalla finestra lo prende l'iframe, non la chiude).
/// [modelliBim] e [apriBim]: dalla mappa, per chi vede il BIM, quanti modelli ha la sede e «Apri nel BIM».
Future<void> mostraSchedaSintetica(BuildContext context, int sedeId, {int modelliBim = 0, VoidCallback? apriBim}) async {
  // il navigatore si prende qui: la finestra non sta sotto la pagina Patrimonio
  final navigatore = navigatoreDi(context);
  final ap = ApiPatrimonio(apiDi(context));
  await showDialog<void>(
    context: context,
    builder: (c) => PointerInterceptor(
      child: Dialog(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 460),
          child: FutureBuilder<Map<String, dynamic>>(
            future: ap.scheda('sedi', sedeId),
            builder: (c, snap) {
              if (snap.connectionState != ConnectionState.done) {
                return const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator()));
              }
              if (snap.hasError) {
                return Padding(
                  padding: const EdgeInsets.all(12),
                  child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Expanded(child: Padding(padding: const EdgeInsets.all(12), child: Text('${snap.error}'))),
                    IconButton(
                        key: const ValueKey('chiudi-scheda-sintetica'),
                        tooltip: 'Chiudi',
                        onPressed: () => Navigator.pop(c),
                        icon: const Icon(Icons.close)),
                  ]),
                );
              }
              return _Sintesi(
                dati: snap.data!,
                apri: () {
                  Navigator.pop(c);
                  navigatore.vai('sedi', id: sedeId);
                },
                chiudi: () => Navigator.pop(c),
                modelliBim: modelliBim,
                apriBim: modelliBim == 0 || apriBim == null
                    ? null
                    : () {
                        Navigator.pop(c);
                        apriBim();
                      },
              );
            },
          ),
        ),
      ),
    ),
  );
}

class _Sintesi extends StatelessWidget {
  const _Sintesi({required this.dati, required this.apri, required this.chiudi, this.modelliBim = 0, this.apriBim});

  final Map<String, dynamic> dati;
  final VoidCallback apri;
  final VoidCallback chiudi;
  final int modelliBim;
  final VoidCallback? apriBim;

  @override
  Widget build(BuildContext context) {
    final r = dati['riga'] as Map<String, dynamic>;
    final et = dati['etichette'] as Map<String, dynamic>;
    final collegati = dati['collegati'] as Map<String, dynamic>;
    String? rif(String campo) => (et[campo] as Map<String, dynamic>?)?['${r[campo]}']?.toString();
    String num(Object? v) => v == null ? '—' : v.toString().replaceAll('.', ',');
    final righe = <(String, String)>[
      ('Tipo', [r['tipo'], r['categoria']].where((x) => x != null).join(' · ')),
      if (r['dismessa'] == true) ('Stato', 'dismessa'),
      if (r['in_costruzione'] == true)
        ('Stato', 'in costruzione${r['fine_lavori_prevista'] == null ? '' : ', fine lavori prevista ${formatData(r['fine_lavori_prevista'])}'}'),
      ('Possesso', r['possesso_dettaglio']?.toString() ?? r['possesso']?.toString() ?? '—'),
      ('Ambito', rif('ambito_id') ?? '—'),
      ('Comune', rif('comune_id') ?? '—'),
      ('Indirizzo', [r['indirizzo'], r['localita']].where((x) => x != null).join(', ')),
      ('Destinazione', r['destinazione']?.toString() ?? '—'),
      ('Superficie interna', '${num(r['superficie_interna_mq'])} m²'),
      ('Centro di costo', r['centro_costo']?.toString() ?? '—'),
      ('Padiglioni', '${(collegati['padiglioni'] as List?)?.length ?? 0}'),
      ('Unità catastali', '${(collegati['catasto'] as List?)?.length ?? 0}'),
    ];
    final tema = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.all(20),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(dati['etichetta'].toString(), style: tema.textTheme.titleMedium)),
          IconButton.filled(
            tooltip: 'Apri la scheda della sede',
            onPressed: apri,
            icon: const Icon(Icons.arrow_forward),
          ),
          const SizedBox(width: 4),
          IconButton(
            key: const ValueKey('chiudi-scheda-sintetica'),
            tooltip: 'Chiudi',
            onPressed: chiudi,
            icon: const Icon(Icons.close),
          ),
        ]),
        const SizedBox(height: 12),
        for (final (k, v) in righe)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 2),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              SizedBox(width: 130, child: Text(k, style: tema.textTheme.bodySmall)),
              Expanded(child: Text(v.isEmpty ? '—' : v)),
            ]),
          ),
        if (apriBim != null)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: OutlinedButton.icon(
              key: const ValueKey('apri-nel-bim'),
              onPressed: apriBim,
              icon: const Icon(Icons.view_in_ar, size: 18),
              label: Text('Apri nel BIM ($modelliBim modell${modelliBim == 1 ? 'o' : 'i'})'),
            ),
          ),
      ]),
    );
  }
}
