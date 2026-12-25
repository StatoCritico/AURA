import 'package:flutter/material.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';

/// Amministrazione → Configurazione → Stato dei servizi (AURA): verifica in un colpo solo i servizi da cui dipende
/// AURA (database, coda, modelli, converter, RAG, Normattiva, server MCP, visure, catasto,
/// cartelle, posta) e per ciascuno dice com'è, che cosa non funziona se manca e che cosa fare.
/// Ispirata al comando /doctor di BetterCallClaude Italia. Il risultato del server resta valido
/// 30 secondi; «Controlla di nuovo» rifà subito tutti i controlli.
class StatoServiziPage extends StatefulWidget {
  const StatoServiziPage({super.key});

  @override
  State<StatoServiziPage> createState() => _StatoServiziPageState();
}

/// Icona, colore ed etichetta di uno stato (ok, avviso, errore, non_configurato).
(IconData, Color, String) aspettoStato(String? stato) => switch (stato) {
      'ok' => (Icons.check_circle, Colors.green.shade700, 'Funziona'),
      'avviso' => (Icons.warning_amber_rounded, Colors.orange.shade800, 'Da controllare'),
      'errore' => (Icons.error, Colors.red.shade700, 'Non funziona'),
      _ => (Icons.remove_circle_outline, Colors.blueGrey, 'Non configurato'),
    };

class _StatoServiziPageState extends State<StatoServiziPage> {
  Map<String, dynamic>? _dati;
  Object? _errore;
  bool _inCorso = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _carica());
  }

  Future<void> _carica({bool forza = false}) async {
    setState(() {
      _inCorso = true;
      _errore = null;
    });
    try {
      final v = await apiDi(context).get('/api/v1/stato-servizi', query: forza ? {'forza': '1'} : null);
      if (!mounted) return;
      setState(() => _dati = v as Map<String, dynamic>);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  String _ora(String? iso) {
    final d = daIso(iso)?.toLocal();
    if (d == null) return '—';
    String due(int n) => n.toString().padLeft(2, '0');
    return '${formatData(iso)} alle ${due(d.hour)}:${due(d.minute)}:${due(d.second)}';
  }

  @override
  Widget build(BuildContext context) {
    final dati = _dati;
    final grigio = Theme.of(context).colorScheme.onSurfaceVariant;
    final servizi = [for (final s in (dati?['servizi'] as List? ?? const [])) Map<String, dynamic>.from(s as Map)];
    final gruppi = <String>[];
    for (final s in servizi) {
      final g = s['gruppo'] as String? ?? '';
      if (!gruppi.contains(g)) gruppi.add(g);
    }
    final riepilogo = Map<String, dynamic>.from(dati?['riepilogo'] as Map? ?? const {});
    return ListView(padding: const EdgeInsets.all(16), children: [
      Sezione(
        titolo: 'Stato dei servizi',
        azioni: [
          FilledButton.icon(
            onPressed: _inCorso ? null : () => _carica(forza: true),
            icon: const Icon(Icons.refresh),
            label: const Text('Controlla di nuovo'),
          ),
          ScaricaTabella.mappe(titolo: 'Stato dei servizi', elenco: servizi, colonne: {
            'Gruppo': 'gruppo',
            'Servizio': 'nome',
            'Stato': (s) => aspettoStato(s['stato'] as String?).$3,
            'Impatto': 'impatto',
            'Cosa fare': 'rimedio',
            'Dettaglio': 'dettaglio',
            'Durata (ms)': 'durata_ms',
          }),
        ],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Text('Verifica i servizi da cui dipende AURA e spiega che cosa non funziona se uno manca e '
              'che cosa fare. I controlli sono leggeri: non si inviano email e il modello esterno non viene chiamato.'),
          const SizedBox(height: 12),
          if (_inCorso)
            Semantics(
              liveRegion: true,
              label: 'Controllo in corso',
              child: const LinearProgressIndicator(),
            ),
          if (_errore != null)
            Semantics(
              liveRegion: true,
              child: Text(_errore.toString(), style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ),
          if (dati != null) ...[
            const SizedBox(height: 8),
            Wrap(spacing: 16, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              for (final stato in const ['ok', 'avviso', 'errore', 'non_configurato'])
                if ((riepilogo[stato] as num? ?? 0) > 0) _Conteggio(stato: stato, numero: riepilogo[stato] as num),
            ]),
            const SizedBox(height: 8),
            Text(
              'Ultimo controllo: ${_ora(dati['controllato_il'] as String?)}'
              '${dati['dalla_cache'] == true ? ' (risultato recente, riusato)' : ' (durata ${dati['durata_ms']} ms)'}',
              style: TextStyle(color: grigio),
            ),
          ],
        ]),
      ),
      for (final g in gruppi)
        Sezione(
          titolo: g,
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            for (final s in servizi)
              if ((s['gruppo'] as String? ?? '') == g) _RigaServizio(servizio: s),
          ]),
        ),
    ]);
  }
}

class _Conteggio extends StatelessWidget {
  const _Conteggio({required this.stato, required this.numero});

  final String stato;
  final num numero;

  @override
  Widget build(BuildContext context) {
    final (icona, colore, etichetta) = aspettoStato(stato);
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Icon(icona, color: colore, size: 20),
      const SizedBox(width: 4),
      Text('$etichetta: $numero'),
    ]);
  }
}

/// Una riga: icona di stato, nome, impatto e cosa fare; il dettaglio tecnico si apre con un clic.
class _RigaServizio extends StatelessWidget {
  const _RigaServizio({required this.servizio});

  final Map<String, dynamic> servizio;

  @override
  Widget build(BuildContext context) {
    final s = servizio;
    final (icona, colore, etichetta) = aspettoStato(s['stato'] as String?);
    final grigio = Theme.of(context).colorScheme.onSurfaceVariant;
    final rimedio = s['rimedio'] as String?;
    return ExpansionTile(
      tilePadding: const EdgeInsets.symmetric(horizontal: 4),
      childrenPadding: const EdgeInsets.fromLTRB(44, 0, 8, 12),
      expandedCrossAxisAlignment: CrossAxisAlignment.start,
      leading: Semantics(label: etichetta, child: Icon(icona, color: colore)),
      title: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text(s['nome'] as String? ?? '', style: const TextStyle(fontWeight: FontWeight.w600)),
        Text(etichetta, style: TextStyle(color: colore, fontSize: 13)),
      ]),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const SizedBox(height: 2),
        Text(s['impatto'] as String? ?? '', style: TextStyle(color: grigio)),
        if (rimedio != null && rimedio.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text.rich(TextSpan(children: [
              const TextSpan(text: 'Cosa fare: ', style: TextStyle(fontWeight: FontWeight.w600)),
              TextSpan(text: rimedio),
            ])),
          ),
      ]),
      children: [
        SelectableText(s['dettaglio'] as String? ?? '—'),
        const SizedBox(height: 4),
        Text('Durata del controllo: ${s['durata_ms']} ms', style: TextStyle(color: grigio, fontSize: 12)),
      ],
    );
  }
}
