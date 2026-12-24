import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import 'liquidazione_amministrativi.dart';
import 'liquidazione_comuni.dart';
import 'liquidazione_esamina.dart';
import 'liquidazione_esiti.dart';
import 'liquidazione_firma.dart';
import 'liquidazione_scheda.dart';
import 'liquidazione_trasmetti.dart';

/// Contabilità → Liquidazione: il RUP prende le fatture, le firma tutte insieme fuori da AURA, le ricarica, le assegna ai
/// contratti e le trasmette; gli Amministrativi le liquidano o le rimandano.
class LiquidazionePagina extends StatefulWidget {
  const LiquidazionePagina({super.key});

  @override
  State<LiquidazionePagina> createState() => _LiquidazionePaginaState();
}

class _LiquidazionePaginaState extends State<LiquidazionePagina> {
  Riga? _s;
  Object? _errore;
  int _passo = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _carica() : null);
  }

  Future<void> _carica() async {
    try {
      final s = await context.read<ApiClient>().get('$baseLiquidazione/situazione') as Riga;
      if (mounted) {
        setState(() {
          // gli Amministrativi aprono sulle fatture da liquidare
          if (_s == null && s['liquida'] == true && s['admin'] != true) _passo = 1;
          _s = s;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<bool> _apri(String id) async {
    final api = context.read<ApiClient>();
    await Navigator.push<void>(context, MaterialPageRoute(builder: (_) => SchedaLiquidazione(api: api, id: id)));
    return mounted;
  }

  void _vai(int passo) {
    setState(() => _passo = passo);
    _carica();
  }

  @override
  Widget build(BuildContext context) {
    final s = _s;
    if (s == null) {
      return Center(
          child: _errore == null
              ? const CircularProgressIndicator()
              : Column(mainAxisSize: MainAxisSize.min, children: [
                  Padding(padding: const EdgeInsets.all(16), child: Text('$_errore')),
                  FilledButton(onPressed: _carica, child: const Text('Riprova')),
                ]));
    }
    if (s['ruolo'] == 'nessuno') return Align(alignment: Alignment.topLeft, child: Padding(padding: const EdgeInsets.all(16), child: Nota('${s['messaggio']}')));
    final firma = s['ruolo'] == 'rup' || s['admin'] == true;
    final passi = <(IconData, String, Widget)>[
      if (firma) ...[
        (Icons.inbox_outlined, 'Preleva ed esamina', PassoEsamina(situazione: s, apri: _apri, allaFirma: () => _vai(1))),
        (Icons.draw_outlined, 'Firma', PassoFirma(situazione: s, aggiorna: _carica, avanti: () => _vai(2))),
        (Icons.send_outlined, 'Assegna e trasmetti', PassoTrasmetti(situazione: s, apri: _apri, fatto: () => _vai(3))),
        (Icons.fact_check_outlined, 'Esiti', PassoEsiti(situazione: s, apri: _apri)),
      ] else
        (Icons.inbox_outlined, 'Preleva ed esamina', PassoEsamina(situazione: s, apri: _apri)),
      if (s['liquida'] == true) (Icons.payments_outlined, 'Da liquidare', DaLiquidare(situazione: s, apri: _apri)),
      if (!firma) (Icons.fact_check_outlined, 'Esiti', PassoEsiti(situazione: s, apri: _apri)),
    ];
    final passo = _passo.clamp(0, passi.length - 1);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.fromLTRB(16, 10, 16, 6),
        child: Row(spacing: 8, children: [
          for (final (i, p) in passi.indexed)
            ChoiceChip(
              key: ValueKey('passo-$i'),
              avatar: Icon(p.$1, size: 18),
              showCheckmark: false,
              label: Text(firma && i < 4 ? '${i + 1}. ${p.$2}' : p.$2),
              selected: i == passo,
              onSelected: (_) => _vai(i),
            ),
        ]),
      ),
      const Divider(height: 1),
      Expanded(child: KeyedSubtree(key: ValueKey('contenuto-$passo'), child: passi[passo].$3)),
    ]);
  }
}
