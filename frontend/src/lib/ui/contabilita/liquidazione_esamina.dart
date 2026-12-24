import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'liquidazione_comuni.dart';
import 'liquidazione_firma.dart';

/// Passo 1: prelievo dalla fonte attiva ed esame delle fatture.
class PassoEsamina extends StatefulWidget {
  const PassoEsamina({super.key, required this.situazione, required this.apri, this.allaFirma});

  final Riga situazione;
  final Future<bool> Function(String id) apri;

  /// Dopo la creazione di un lotto; null per chi non firma.
  final VoidCallback? allaFirma;

  @override
  State<PassoEsamina> createState() => _PassoEsaminaState();
}

class _PassoEsaminaState extends State<PassoEsamina> {
  final _elenco = GlobalKey<ElencoLiquidazioneState>();
  bool _prelievo = false;
  String? _progresso;
  Riga? _esito;

  Future<void> _preleva({bool cartella = false}) async {
    final api = context.read<ApiClient>();
    setState(() {
      _prelievo = true;
      _progresso = null;
      _esito = null;
    });
    final file = <Riga>[];
    Riga? r;
    try {
      int? prima;
      while (true) {
        r = await api.post('$baseLiquidazione/preleva', {'solo_cartella': cartella}) as Riga;
        file.addAll(righe(r['file']));
        final rimasti = (r['rimasti'] as int?) ?? 0;
        if (rimasti == 0 || rimasti == prima || !mounted) break;
        prima = rimasti;
        setState(() => _progresso = 'Lettura dei file: ne restano $rimasti');
      }
      if (!mounted) return;
      setState(() => _esito = {...r!, 'file': file});
      await _elenco.currentState?.ricarica();
    } on ApiException catch (e) {
      if (!mounted) return;
      final corpo = e.corpo, dettaglio = corpo is Map ? corpo['detail'] : null;
      if (dettaglio is Map && dettaglio['codice'] == 'gestionale' && await conferma(context, 'Gestionale non raggiunto', '${e.messaggio}\n\nLeggere intanto le fatture dalla cartella?')) {
        if (mounted) await _preleva(cartella: true);
      } else if (mounted) {
        mostraErrore(context, e);
      }
    } finally {
      if (mounted) setState(() => _prelievo = false);
    }
  }

  Future<void> _stato(List<Riga> scelte, String azione, String titolo, Future<void> Function() ricarica) async {
    String? motivo;
    if (azione == 'contesta' || azione == 'respingi') {
      motivo = await chiediTesto(context,
          titolo: '$titolo ${quante(scelte.length)}',
          etichetta: 'Motivo',
          aiuto: azione == 'respingi'
              ? 'AURA segna la fattura come respinta: il rifiuto verso il Sistema di Interscambio, ammesso solo per le cause qui sotto, si fa nel gestionale.'
              : 'La fattura resta ferma finché non la riapri. La contestazione al fornitore si manda fuori da AURA.',
          suggeriti: azione == 'respingi' ? [for (final c in (widget.situazione['cause_rifiuto'] as List? ?? const [])) '$c'] : const []);
      if (motivo == null) return;
    }
    if (!mounted) return;
    final r = await prova(context, () async => await context.read<ApiClient>().post('$baseLiquidazione/fatture/stato',
        {'fatture': [for (final x in scelte) x['id']], 'azione': azione, 'motivo': motivo}) as Riga);
    if (r == null || !mounted) return;
    await ricarica();
    if (mounted) await mostraEscluse(context, righe(r['escluse']));
  }

  Future<void> _firma(List<Riga> scelte, Future<void> Function() ricarica) async {
    final fatto = await showDialog<bool>(
        context: context,
        builder: (_) => FinestraLotto(api: context.read<ApiClient>(), situazione: widget.situazione, fatture: scelte));
    if (fatto == true && mounted) widget.allaFirma?.call();
  }

  Widget _riepilogo(Riga r) {
    final file = righe(r['file']), scartati = [for (final f in file) if (f['esito'] == 'scartata') f];
    final nuove = r['nuove'] as int? ?? 0;
    return Card(
      child: ExpansionTile(
        initiallyExpanded: scartati.isNotEmpty,
        title: Text(nuove == 0 ? 'Nessuna fattura nuova' : nuove == 1 ? 'Presa 1 fattura nuova' : 'Prese $nuove fatture nuove'),
        subtitle: Text('Da: ${r['descrizione']} · già prese: ${r['gia_presi']}${scartati.isEmpty ? '' : ' · non lette: ${scartati.length}'}'),
        children: [
          for (final a in (r['avvisi'] as List? ?? const [])) ListTile(dense: true, leading: const Icon(Icons.info_outline), title: Text('$a')),
          for (final f in file.take(200))
            ListTile(
              dense: true,
              leading: Icon(f['esito'] == 'scartata' ? Icons.error_outline : Icons.check, size: 20),
              title: Text(f['numero'] == null ? '${f['file']}' : '${f['fornitore'] ?? ''} n. ${f['numero']}'),
              subtitle: Text('${f['messaggio']}'),
            ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final s = widget.situazione, fonte = s['fonte'] as Riga;
    final testata = Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 8, children: [
      Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(
          child: FilledButton.icon(
              key: const ValueKey('preleva'),
              onPressed: _prelievo ? null : _preleva,
              icon: _prelievo ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.download_outlined),
              label: const Text('Preleva le fatture')),
        ),
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 700),
          child: Text(_progresso ?? 'Arrivano da: ${fonte['descrizione']}${fonte['avviso'] == null ? '' : '. ${fonte['avviso']}'}',
              style: Theme.of(context).textTheme.bodySmall),
        ),
      ]),
      if (fonte['manca'] != null) Nota('${fonte['manca']}', errore: true),
      if (_esito != null) _riepilogo(_esito!),
    ]);
    final stati = (s['stati'] as Map).cast<String, String>();
    return ElencoLiquidazione(
      key: _elenco,
      stati: const ['da_esaminare', 'contestata', 'respinta'],
      sceltaStati: stati,
      rup: righe(s['rup']),
      testata: testata,
      vuoto: 'Nessuna fattura da esaminare.',
      apri: widget.apri,
      azioni: (scelte, ricarica) {
        final chiuse = scelte.every((r) => r['stato'] == 'contestata' || r['stato'] == 'respinta');
        final aperte = scelte.every((r) => const ['da_esaminare', 'in_firma', 'firmata'].contains(r['stato']));
        return [
          if (widget.allaFirma != null && aperte)
            AzioneModifica(
              child: FilledButton.icon(
                  key: const ValueKey('alla-firma'),
                  onPressed: () => _firma(scelte, ricarica),
                  icon: const Icon(Icons.draw_outlined),
                  label: const Text('Prepara per la firma')),
            ),
          if (aperte) ...[
            AzioneModifica(child: OutlinedButton(onPressed: () => _stato(scelte, 'contesta', 'Contesta', ricarica), child: const Text('Contesta'))),
            AzioneModifica(child: OutlinedButton(onPressed: () => _stato(scelte, 'respingi', 'Respingi', ricarica), child: const Text('Respingi'))),
          ],
          if (aperte && scelte.every((r) => r['rimandata'] == true))
            AzioneModifica(
                child: OutlinedButton(
                    onPressed: () => _stato(scelte, 'riprendi', 'Riprendi', ricarica), child: const Text('Il documento firmato va ancora bene'))),
          if (chiuse) AzioneModifica(child: OutlinedButton(onPressed: () => _stato(scelte, 'riapri', 'Riapri', ricarica), child: const Text('Riapri'))),
        ];
      },
    );
  }
}
