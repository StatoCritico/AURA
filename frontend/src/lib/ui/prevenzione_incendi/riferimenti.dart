import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../energia/sottoschede.dart' show dataItaliana;
import '../patrimonio/pagina_tabella.dart';
import 'comuni_pi.dart';

/// Scheda «Riferimenti»: scadenze di legge, norme e procedure, gruppo di lavoro.
class RiferimentiAntincendio extends StatelessWidget {
  const RiferimentiAntincendio({super.key});

  @override
  Widget build(BuildContext context) => SottoschedePI(voci: [
        SottoschedaPI(
          const Scheda.testo('Scadenze di legge', suggerimento: 'Scadenze dell\'adeguamento per tipologia e step, con le proroghe'),
          tabelle: const ['pi_scadenze_legge'],
          (schede, c) => PaginaTabella(
            tabella: 'pi_scadenze_legge',
            schede: schede,
            controllerSchede: c,
            sopra: const ProssimeScadenzeLegge(),
          ),
        ),
        SottoschedaPI(
          const Scheda.testo('Norme e procedure', suggerimento: 'Norme, procedure aziendali e atti citati nel documento'),
          tabelle: const ['pi_riferimenti'],
          (schede, c) => PaginaTabella(tabella: 'pi_riferimenti', schede: schede, controllerSchede: c),
        ),
        SottoschedaPI(
          const Scheda.testo('Gruppo di lavoro', suggerimento: 'Componenti in carica e passati'),
          tabelle: const ['pi_gruppo'],
          (schede, c) => GruppoAntincendio(schede: schede, controller: c),
        ),
      ]);
}

/// Le scadenze di legge non ancora passate, con i giorni che mancano; in evidenza quelle da verificare.
class ProssimeScadenzeLegge extends StatelessWidget {
  const ProssimeScadenzeLegge({super.key});

  @override
  Widget build(BuildContext context) {
    final api = context.read<ApiClient>();
    return RiepilogoPI(
      carica: () async => await api.get('$percorsoPrevenzione/riferimenti/scadenze-legge') as Map<String, dynamic>,
      contenuto: (context, d) {
        final righe = (d['scadenze'] as List).cast<Map<String, dynamic>>();
        if (righe.isEmpty) return const [Text('Nessuna scadenza di legge nei prossimi anni.')];
        return [
          Text('Prossime scadenze', style: Theme.of(context).textTheme.titleSmall),
          for (final r in righe)
            RigaApribile(
              '${dataItaliana(r['scadenza'])} (${traGiorni(r['giorni'] as int)}): ${r['tipologia']}'
              '${r['percorso'] == 'Tutti' ? '' : ', ${r['percorso']}'}, step ${r['step']}'
              '${r['requisito'] == null ? '' : ' – ${r['requisito']}'}${r['da_verificare'] == true ? '. Da verificare' : ''}',
              icona: r['da_verificare'] == true ? Icons.warning_amber_outlined : Icons.event_outlined,
              colore: r['da_verificare'] == true ? coloreAvviso(context) : null,
              onTap: apriRiga(context, 'pi_scadenze_legge', r['id'] as int?),
            ),
        ];
      },
    );
  }
}

class GruppoAntincendio extends StatefulWidget {
  const GruppoAntincendio({super.key, required this.schede, required this.controller});

  final List<Scheda> schede;
  final TabController controller;

  @override
  State<GruppoAntincendio> createState() => _GruppoAntincendioState();
}

class _GruppoAntincendioState extends State<GruppoAntincendio> {
  bool _tutti = false;

  @override
  Widget build(BuildContext context) => PaginaTabella(
        tabella: 'pi_gruppo',
        schede: widget.schede,
        controllerSchede: widget.controller,
        filtriFissi: {if (!_tutti) 'al': '_vuoto'},
        sopra: Align(
          alignment: Alignment.centerLeft,
          child: SegmentedButton<bool>(
            segments: const [
              ButtonSegment(value: false, label: Text('In carica')),
              ButtonSegment(value: true, label: Text('Tutti')),
            ],
            selected: {_tutti},
            onSelectionChanged: (s) => setState(() => _tutti = s.first),
          ),
        ),
      );
}
