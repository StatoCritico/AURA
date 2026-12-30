import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/api_client.dart';
import '../comune/avviso_costruzione.dart';
import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import '../scarica_tabella.dart';
import 'scheda_sede.dart';
import 'sottoschede.dart';

const _link = {'atto_link': 'Atto di adesione', 'documenti_link': 'Documenti', 'sito': 'Sito'};

/// Un pulsante per ogni indirizzo web della CER (atto, documenti, sito).
List<Widget> linkCer(Map<String, dynamic> cer) => [
      for (final MapEntry(key: campo, value: nome) in _link.entries)
        if (RegExp(r'^https?://').hasMatch('${cer[campo] ?? ''}'))
          TextButton.icon(
            onPressed: () => launchUrl(Uri.parse('${cer[campo]}'), webOnlyWindowName: '_blank'),
            icon: const Icon(Icons.open_in_new, size: 16),
            label: Text(nome),
          ),
    ];

/// CER: le comunità energetiche a cui l'ente aderisce, con cabine primarie, ruoli dell'ente e POD.
class CerPagina extends StatelessWidget {
  const CerPagina({super.key});

  static const _filtro = [FiltroSuperiore('cer_id', 'energia_cer', 'CER')];

  @override
  Widget build(BuildContext context) => SottoschedeEnergia(voci: [
        Sottoscheda(
          const Scheda.testo('Quadro', suggerimento: 'Ogni CER con ruoli, cabine, POD e link; avvisi sui POD'),
          (schede, c) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            BarraSecondaria(schede: schede, controller: c),
            const Expanded(child: QuadroCer()),
          ]),
        ),
        Sottoscheda(
          const Scheda.testo('Comunità', suggerimento: 'Dati, atto di adesione e documenti'),
          (schede, c) => PaginaTabella(
            tabella: 'energia_cer',
            schede: schede,
            controllerSchede: c,
            azioniScheda: (_, riga) => linkCer(riga),
          ),
        ),
        for (final (tabella, nome, aiuto) in const [
          ('energia_cer_cabine', 'Cabine primarie', 'Codici delle aree convenzionali del GSE'),
          ('energia_cer_ruoli', 'Ruoli', 'Socio fondatore, prosumer, produttore, consumer'),
          ('energia_cer_pod', 'POD', 'I POD dell\'ente presenti in ogni CER'),
        ])
          Sottoscheda(
            Scheda.testo(nome, suggerimento: aiuto),
            (schede, c) => PaginaTabella(
              tabella: tabella,
              schede: schede,
              controllerSchede: c,
              filtriSuperiori: [..._filtro, if (tabella == 'energia_cer_pod') const FiltroSuperiore('sede_id', 'sedi', 'Sede')],
            ),
          ),
      ]);
}

/// Le CER in riquadri, con gli avvisi in cima.
class QuadroCer extends StatelessWidget {
  const QuadroCer({super.key});

  @override
  Widget build(BuildContext context) {
    final api = context.read<ApiClient>();
    final tema = Theme.of(context);
    return SingleChildScrollView(
      padding: const EdgeInsets.all(12),
      child: DatiAggiornabili(
        carica: () async => await api.get('$percorsoEnergia/gse/cer/riepilogo') as Map<String, dynamic>,
        mostra: (context, dati, aggiorna) {
          final cer = (dati['cer'] as List).cast<Map<String, dynamic>>();
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              Expanded(child: Text(cer.isEmpty ? 'Nessuna CER registrata: aggiungila in «Comunità»' : '${cer.length} CER')),
              ScaricaTabella.mappe(titolo: 'Quadro delle CER', elenco: cer, colonne: {
                'Denominazione': 'denominazione', 'Stato': 'stato', 'Ruoli': 'ruoli', 'Cabine primarie': 'cabine', 'POD': 'pod', 'Impianti kW': 'potenza_kw',
                'Atto di adesione': 'atto_adesione', 'Cartella': 'cartella_documenti',
              }),
              aggiorna,
            ]),
            AvvisoCostruzione(dati['in_costruzione']),
            for (final a in (dati['avvisi'] as List).cast<String>())
              Row(children: [
                Icon(Icons.warning_amber_outlined, size: 18, color: Colors.orange.shade800),
                const SizedBox(width: 6),
                Expanded(child: Text(a)),
              ]),
            for (final c in cer)
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('${c['denominazione']} (${c['stato']})', style: tema.textTheme.titleSmall),
                    Text('Ruoli dell\'ente: ${_elenco(c['ruoli'])}'),
                    Text('Cabine primarie: ${_elenco(c['cabine'])}'),
                    Text('POD: ${c['pod']}${_perRuolo(c['pod_per_ruolo'] as Map)} · impianti ${numeroItaliano(c['potenza_kw'])} kW'),
                    if (c['atto_adesione'] != null) Text('Atto di adesione: ${c['atto_adesione']}'),
                    if (c['cartella_documenti'] != null) SelectableText('Cartella: ${c['cartella_documenti']}'),
                    Wrap(spacing: 8, children: linkCer(c)),
                  ]),
                ),
              ),
          ]);
        },
      ),
    );
  }

  static String _elenco(Object? v) => (v as List).isEmpty ? 'non indicati' : v.join(', ');

  static String _perRuolo(Map ruoli) =>
      ruoli.isEmpty ? '' : ' (${ruoli.entries.map((e) => '${e.value} ${e.key}').join(', ')})';
}
