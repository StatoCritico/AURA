import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comune/avviso_costruzione.dart';
import '../comuni.dart';
import '../energia/sottoschede.dart' show dataItaliana;
import '../patrimonio/pagina_tabella.dart';
import 'comuni_pi.dart';

/// Scheda «Programma e risorse»: fabbisogno per scadenza di legge, finanziamenti, stime comunicate, spese del SGSA.
class ProgrammaAntincendio extends StatelessWidget {
  const ProgrammaAntincendio({super.key});

  @override
  Widget build(BuildContext context) => SottoschedePI(voci: [
        SottoschedaPI(
          const Scheda.testo('Fabbisogno', suggerimento: 'Costo degli interventi da fare, per scadenza di legge, ambito e struttura'),
          (schede, c) => PaginaConSchede(schede: schede, controller: c, child: const FabbisognoAntincendio()),
        ),
        SottoschedaPI(
          const Scheda.testo('Finanziamenti', suggerimento: 'Importo, impegnato e residuo'),
          tabelle: const ['pi_finanziamenti'],
          (schede, c) => PaginaTabella(
            tabella: 'pi_finanziamenti',
            schede: schede,
            controllerSchede: c,
            sopra: const RiepilogoFinanziamenti(),
          ),
        ),
        SottoschedaPI(
          const Scheda.testo('Stime comunicate', suggerimento: 'Importi comunicati ad altri enti; il confronto è in Fabbisogno'),
          tabelle: const ['pi_stime'],
          (schede, c) => PaginaTabella(tabella: 'pi_stime', schede: schede, controllerSchede: c),
        ),
        SottoschedaPI(
          const Scheda.testo('Spese SGSA', suggerimento: 'Spese previste e sostenute, IVA compresa'),
          tabelle: const ['pi_spese_sgsa'],
          (schede, c) => PaginaTabella(
            tabella: 'pi_spese_sgsa',
            schede: schede,
            controllerSchede: c,
            sopra: const RiepilogoSpese(),
          ),
        ),
      ]);
}

List<Map<String, dynamic>> _elenco(Object? v) => (v as List? ?? const []).cast<Map<String, dynamic>>();

/// Costo degli interventi ancora da fare (GET /prevenzione-incendi/fabbisogno): i calcoli sono del server.
class FabbisognoAntincendio extends StatefulWidget {
  const FabbisognoAntincendio({super.key});

  @override
  State<FabbisognoAntincendio> createState() => _FabbisognoAntincendioState();
}

class _FabbisognoAntincendioState extends State<FabbisognoAntincendio> {
  late Future<Map<String, dynamic>> _dati;

  @override
  void initState() {
    super.initState();
    _dati = _carica();
  }

  Future<Map<String, dynamic>> _carica() async =>
      await context.read<ApiClient>().get('$percorsoPrevenzione/fabbisogno') as Map<String, dynamic>;

  void _aggiorna() => setState(() => _dati = _carica());

  static String _scadenza(Object? iso) => iso == null ? 'Senza scadenza di legge' : dataItaliana(iso);

  static List<String> _importi(Map<String, dynamic> r) =>
      [euro(r['ospedali']), euro(r['territorio']), euro(r['totale']), '${r['interventi']}'];

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _aggiorna,
        builder: (context, d) {
          final tema = Theme.of(context);
          final totali = d['totali'] as Map<String, dynamic>;
          final aggiorna = IconButton(tooltip: 'Aggiorna', onPressed: _aggiorna, icon: const Icon(Icons.refresh, size: 20));
          final altrove = _elenco(d['compresi_altrove']);
          final senza = _elenco(d['senza_importo']);
          final stime = [for (final s in _elenco(d['stime'])) if (s['attuale'] == true) s];
          final strutture = _elenco(d['per_struttura']);
          final date = [for (final r in _elenco(d['per_scadenza'])) r['scadenza']];
          Widget titolo(String testo) =>
              Padding(padding: const EdgeInsets.only(top: 20, bottom: 4), child: Text(testo, style: tema.textTheme.titleMedium));
          return ListView(padding: const EdgeInsets.all(16), children: [
            Row(children: [
              Expanded(
                child: Text(
                  totali['interventi'] == 0 && altrove.isEmpty
                      ? 'Nessun intervento da fare in Adeguamento.'
                      : 'Fabbisogno: ${euro(totali['totale'])} per ${totali['interventi']} interventi da fare',
                  style: tema.textTheme.titleMedium,
                ),
              ),
              aggiorna,
            ]),
            AvvisoCostruzione(d['in_costruzione']),
            if (altrove.isNotEmpty)
              Text('Non sommati ${altrove.length} interventi con il costo già compreso in un\'altra struttura.', style: tema.textTheme.bodySmall),
            if (totali['interventi'] != 0) ...[
              titolo('Per scadenza di legge'),
              TabellaCompatta(
                titolo: 'Fabbisogno per scadenza',
                testuali: 2,
                colonne: const ['Scadenza', 'Step', 'Ospedali', 'Territorio', 'Totale', 'Interventi'],
                righe: [
                  for (final r in _elenco(d['per_scadenza']))
                    RigaTabella([
                      '${_scadenza(r['scadenza'])}${r['scaduta'] == true ? ' (scaduta)' : ''}',
                      (r['step'] as List).join(', '),
                      ..._importi(r),
                    ], colore: r['scaduta'] == true ? tema.colorScheme.error : null),
                  RigaTabella(['Totale', '', ..._importi(totali)], totale: true),
                ],
              ),
            ],
            if (stime.isNotEmpty) ...[
              titolo('Confronto con le stime comunicate nel ${stime.first['anno']}'),
              TabellaCompatta(
                titolo: 'Confronto con le stime',
                testuali: 3,
                colonne: const ['Voce', 'Tipologia', 'Step', 'Comunicato', 'Dalle schede', 'Differenza'],
                righe: [
                  for (final s in stime)
                    RigaTabella([
                      '${s['voce']}',
                      '${s['tipologia'] ?? 'Tutte'}',
                      '${s['step'] ?? 'Tutti'}',
                      euro(s['importo']),
                      euro(s['calcolato']),
                      '${(s['differenza'] as num? ?? 0) > 0 ? '+' : ''}${euro(s['differenza'])}',
                    ], onTap: apriRiga(context, 'pi_stime', s['id'] as int?)),
                ],
              ),
              Text('Differenza: importo delle schede meno importo comunicato.', style: tema.textTheme.bodySmall),
            ],
            if (_elenco(d['per_ambito']).isNotEmpty) ...[
              titolo('Per ambito'),
              TabellaCompatta(
                titolo: 'Fabbisogno per ambito',
                colonne: const ['Ambito', 'Ospedali', 'Territorio', 'Totale', 'Interventi'],
                righe: [for (final r in _elenco(d['per_ambito'])) RigaTabella(['${r['ambito']}', ..._importi(r)])],
              ),
            ],
            if (strutture.isNotEmpty) ...[
              titolo('Per struttura'),
              TabellaCompatta(
                titolo: 'Fabbisogno per struttura',
                testuali: 2,
                colonne: ['Struttura', 'Tipologia', for (final x in date) _scadenza(x), 'Totale', 'Interventi'],
                righe: [
                  for (final r in strutture)
                    RigaTabella([
                      '${r['struttura']}',
                      '${r['tipologia']}',
                      for (final x in date)
                        euro(_elenco(r['per_scadenza']).where((p) => p['scadenza'] == x).map((p) => p['importo']).firstOrNull),
                      euro(r['totale']),
                      '${r['interventi']}',
                    ], onTap: apriRiga(context, 'pi_strutture', r['struttura_id'] as int?)),
                ],
              ),
            ],
            if (senza.isNotEmpty) ...[
              titolo('Interventi senza importo (${senza.length})'),
              for (final i in senza)
                RigaApribile(
                  '${i['struttura']}: ${i['descrizione']}',
                  icona: Icons.warning_amber_outlined,
                  colore: coloreAvviso(context),
                  onTap: apriRiga(context, 'pi_interventi', i['id'] as int?),
                ),
            ],
          ]);
        },
      );
}

/// Importo, impegnato (interventi collegati) e residuo di ogni finanziamento.
class RiepilogoFinanziamenti extends StatelessWidget {
  const RiepilogoFinanziamenti({super.key});

  @override
  Widget build(BuildContext context) {
    final api = context.read<ApiClient>();
    return RiepilogoPI(
      carica: () async => await api.get('$percorsoPrevenzione/programma/finanziamenti') as Map<String, dynamic>,
      contenuto: (context, d) {
        final righe = _elenco(d['finanziamenti']);
        if (righe.isEmpty) return const [Text('Nessun finanziamento. L\'impegnato si calcola dagli interventi collegati.')];
        final senza = righe.fold<int>(0, (a, r) => a + (r['senza_importo'] as int));
        return [
          TabellaCompatta(
            titolo: 'Finanziamenti antincendio',
            colonne: const ['Finanziamento', 'Importo', 'Impegnato', 'Residuo', 'Interventi'],
            righe: [
              for (final r in righe)
                RigaTabella(
                  ['${r['nome']}', euro(r['importo']), euro(r['impegnato']), euro(r['residuo']), '${r['interventi']}'],
                  colore: (r['residuo'] as num? ?? 0) < 0 ? Theme.of(context).colorScheme.error : null,
                ),
              RigaTabella(['Totale', euro(d['importo']), euro(d['impegnato']), '', ''], totale: true),
            ],
          ),
          if (senza > 0) Text('Interventi collegati ancora senza importo: $senza.'),
        ];
      },
    );
  }
}

/// Spese del SGSA per anno, con la formazione letta da SGSA → Formazione ed esercitazioni.
class RiepilogoSpese extends StatelessWidget {
  const RiepilogoSpese({super.key});

  @override
  Widget build(BuildContext context) {
    final api = context.read<ApiClient>();
    return RiepilogoPI(
      carica: () async => await api.get('$percorsoPrevenzione/programma/spese') as Map<String, dynamic>,
      contenuto: (context, d) => [
        const Text('La formazione si legge da SGSA → Formazione ed esercitazioni: qui non va riscritta.'),
        if (_elenco(d['anni']).isNotEmpty)
          TabellaCompatta(
            titolo: 'Spese SGSA',
            colonne: const [
              'Anno', 'Previsto', 'Formazione prevista', 'Totale previsto', 'Sostenuto', 'Formazione sostenuta', 'Totale sostenuto', //
            ],
            righe: [
              for (final r in _elenco(d['anni']))
                RigaTabella([
                  '${r['anno']}',
                  for (final k in [
                    'previsto', 'formazione_prevista', 'totale_previsto', 'sostenuto', 'formazione_sostenuta', 'totale_sostenuto', //
                  ])
                    euro(r[k]),
                ]),
            ],
          ),
      ],
    );
  }
}
