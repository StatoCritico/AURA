import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../energia/sottoschede.dart' show dataItaliana, numeroItaliano;
import '../patrimonio/pagina_tabella.dart';
import 'comuni_pi.dart';
import 'squadra.dart';

const _filtroSede = [FiltroSuperiore('sede_id', 'sedi', 'Sede')];

Future<Map<String, dynamic>> Function() _leggi(BuildContext context, String percorso, [Map<String, String>? query]) {
  final api = context.read<ApiClient>();
  return () async => await api.get('$percorsoPrevenzione/$percorso', query: query) as Map<String, dynamic>;
}

/// Scheda «SGSA» (sistema di gestione della sicurezza antincendio): squadre e centri di gestione delle emergenze,
/// calcolo della squadra, addetti designati, formazione, piani di emergenza, eventi.
class SgsaAntincendio extends StatelessWidget {
  const SgsaAntincendio({super.key});

  @override
  Widget build(BuildContext context) => SottoschedePI(voci: [
        SottoschedaPI(
          const Scheda.testo('Squadre e CGE', suggerimento: 'Squadra antincendio e centro di gestione delle emergenze di ogni struttura'),
          tabelle: const ['pi_sgsa'],
          (schede, c) => PaginaTabella(
            tabella: 'pi_sgsa',
            schede: schede,
            controllerSchede: c,
            filtriSuperiori: _filtroSede,
            sopra: const RiepilogoSquadre(),
          ),
        ),
        SottoschedaPI(
          const Scheda.testo('Calcolo squadra', suggerimento: 'Componenti della squadra di una sede secondo il D.M. 19/3/2015'),
          (schede, c) => PaginaConSchede(schede: schede, controller: c, child: const SquadraAntincendio()),
        ),
        SottoschedaPI(
          const Scheda.testo('Addetti', suggerimento: 'Totale degli addetti designati, senza nomi'),
          tabelle: const ['pi_addetti'],
          (schede, c) => PaginaTabella(tabella: 'pi_addetti', schede: schede, controllerSchede: c),
        ),
        SottoschedaPI(
          const Scheda.testo('Formazione ed esercitazioni', suggerimento: 'Edizioni e costi, previsti e svolti'),
          tabelle: const ['pi_formazione'],
          (schede, c) => FormazioneAntincendio(schede: schede, controller: c),
        ),
        SottoschedaPI(
          const Scheda.testo('Piani di emergenza', suggerimento: 'Revisioni, determine e prossime revisioni'),
          tabelle: const ['pi_piani_emergenza'],
          (schede, c) => PaginaTabella(
            tabella: 'pi_piani_emergenza',
            schede: schede,
            controllerSchede: c,
            filtriSuperiori: _filtroSede,
            sopra: const ControlloPiani(),
          ),
        ),
        SottoschedaPI(
          const Scheda.testo('Eventi', suggerimento: 'Incendi, principi di incendio e falsi allarmi'),
          tabelle: const ['pi_eventi'],
          (schede, c) => PaginaTabella(tabella: 'pi_eventi', schede: schede, controllerSchede: c, filtriSuperiori: _filtroSede),
        ),
      ]);
}

/// Addetti di squadra e di compartimento, e le righe in cui la composizione non fa il totale.
class RiepilogoSquadre extends StatelessWidget {
  const RiepilogoSquadre({super.key});

  @override
  Widget build(BuildContext context) => RiepilogoPI(
        carica: _leggi(context, 'sgsa/squadre'),
        contenuto: (context, d) {
          RigaTabella riga(String nome, String chiave, {bool totale = false}) {
            final g = d[chiave] as Map<String, dynamic>;
            return RigaTabella([nome, '${g['strutture']}', '${g['squadra']}', '${g['compartimento']}'], totale: totale);
          }

          final incoerenti = (d['incoerenti'] as List).cast<Map<String, dynamic>>();
          final senza = d['senza_numero'] as int;
          return [
            for (final r in incoerenti)
              RigaApribile(
                '${r['denominazione']}: tecnici e sanitari ${(r['errori'] as List).join(', ')}',
                icona: Icons.warning_amber_outlined,
                colore: coloreAvviso(context),
                onTap: apriRiga(context, 'pi_sgsa', r['id'] as int?),
              ),
            TabellaCompatta(titolo: 'Addetti antincendio', colonne: const ['Gruppo', 'Strutture', 'Addetti squadra', 'Addetti compartimento'], righe: [
              riga('Ospedali', 'ospedali'),
              riga('Altre strutture', 'altre'),
              riga('Totale', 'totale', totale: true),
            ]),
            if (senza > 0) Text(senza == 1 ? '1 struttura senza il numero di addetti.' : '$senza strutture senza il numero di addetti.'),
          ];
        },
      );
}

/// Corsi ed esercitazioni di un anno (o tutti), con i totali.
class FormazioneAntincendio extends StatefulWidget {
  const FormazioneAntincendio({super.key, required this.schede, required this.controller});

  final List<Scheda> schede;
  final TabController controller;

  @override
  State<FormazioneAntincendio> createState() => _FormazioneAntincendioState();
}

class _FormazioneAntincendioState extends State<FormazioneAntincendio> {
  int? _anno;

  @override
  Widget build(BuildContext context) => PaginaTabella(
        tabella: 'pi_formazione',
        schede: widget.schede,
        controllerSchede: widget.controller,
        filtriFissi: {if (_anno != null) 'anno': '$_anno'},
        sopra: RiepilogoPI(
          key: ValueKey(_anno),
          carica: _leggi(context, 'sgsa/formazione', {if (_anno != null) 'anno': '$_anno'}),
          contenuto: (context, d) {
            RigaTabella riga(String nome, Map<String, dynamic> g, {bool totale = false}) => RigaTabella([
                  nome,
                  numeroItaliano(g['edizioni_previste']),
                  numeroItaliano(g['edizioni_svolte']),
                  euro(g['costo_previsto']),
                  euro(g['costo_sostenuto']),
                ], totale: totale);
            final anni = {...(d['anni'] as List).cast<int>(), ?_anno};
            return [
              DropdownButton<int?>(
                key: const ValueKey('anno-formazione'),
                value: _anno,
                items: [
                  const DropdownMenuItem(value: null, child: Text('Tutti gli anni')),
                  for (final a in anni) DropdownMenuItem(value: a, child: Text('Anno $a')),
                ],
                onChanged: (a) => setState(() => _anno = a),
              ),
              TabellaCompatta(
                titolo: 'Formazione antincendio',
                colonne: const ['Tipo', 'Edizioni previste', 'Edizioni svolte', 'Costo previsto', 'Costo sostenuto'],
                righe: [
                  for (final t in (d['tipi'] as List).cast<Map<String, dynamic>>()) riga('${t['tipo']}', t),
                  riga('Totale', d['totale'] as Map<String, dynamic>, totale: true),
                ],
              ),
            ];
          },
        ),
      );
}

/// Sedi soggette a SGSA senza piano di emergenza e piani con la revisione passata.
class ControlloPiani extends StatelessWidget {
  const ControlloPiani({super.key});

  @override
  Widget build(BuildContext context) => RiepilogoPI(
        carica: _leggi(context, 'sgsa/piani'),
        contenuto: (context, d) {
          final senza = (d['senza_piano'] as List).cast<Map<String, dynamic>>();
          final vecchi = (d['da_rivedere'] as List).cast<Map<String, dynamic>>();
          final sedi = d['sedi'] as int;
          return [
            if (sedi == 0) const Text('Nessuna sede in Squadre e CGE: il controllo dei piani parte da lì.'),
            if (sedi > 0 && senza.isEmpty)
              Text(sedi == 1 ? 'La sede soggetta a SGSA ha il piano di emergenza.' : 'Tutte le $sedi sedi soggette a SGSA hanno il piano di emergenza.'),
            if (senza.isNotEmpty) ...[
              Text('Sedi soggette a SGSA senza piano: ${senza.length} su $sedi', style: Theme.of(context).textTheme.titleSmall),
              for (final s in senza)
                RigaApribile('${s['sede']}', icona: Icons.warning_amber_outlined, colore: coloreAvviso(context)),
            ],
            if (vecchi.isNotEmpty) ...[
              Text('Revisione passata: ${vecchi.length}', style: Theme.of(context).textTheme.titleSmall),
              for (final p in vecchi)
                RigaApribile(
                  '${p['sede']}: revisione prevista il ${dataItaliana(p['prossima_revisione'])} '
                  '(${traGiorni(p['giorni'] as int)})',
                  icona: Icons.error_outline,
                  colore: Theme.of(context).colorScheme.error,
                  onTap: apriRiga(context, 'pi_piani_emergenza', p['id'] as int?),
                ),
            ],
          ];
        },
      );
}
