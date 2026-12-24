import 'package:flutter/material.dart';

import '../comuni.dart';
import '../icone_aura.dart';
import '../permessi.dart';
import 'attivita.dart';
import 'certificato.dart';
import 'collegamenti.dart';
import 'corrispondenza.dart';
import 'economico.dart';
import 'fasi.dart';
import 'procedimento_api.dart';
import 'protocollo.dart';

/// Voce «Procedimento» del menu (23/12/2026, progettazione/aura_procedimento.md): si sceglie un contratto e si vede che cosa
/// è stato fatto e che cosa manca. Fasi, Attività, Corrispondenza, Protocollo, Riepilogo economico, CRE e collaudo,
/// Collegamenti con gli incarichi. Il contratto resta scelto passando da una scheda all'altra.
class ProcedimentoPage extends StatefulWidget {
  const ProcedimentoPage({super.key, this.contrattoId, this.scheda});

  final String? contrattoId;
  final String? scheda;

  static const voci = <(IconData, String)>[
    (Icons.account_tree_outlined, 'Fasi'),
    (Icons.timeline, 'Attività'),
    (Icons.swap_horiz, 'Corrispondenza'),
    (Icons.confirmation_number_outlined, 'Protocollo'),
    (Icons.euro_outlined, 'Riepilogo economico'),
    (Icons.verified_outlined, 'CRE e collaudo'),
    (IconeAura.collegamenti, 'Collegamenti'),
  ];

  @override
  State<ProcedimentoPage> createState() => _ProcedimentoPageState();
}

class _ProcedimentoPageState extends State<ProcedimentoPage> with SingleTickerProviderStateMixin {
  late final TabController _schede;
  late final List<int> _visibili;
  late Future<List<Map<String, dynamic>>> _contratti;
  String? _id;

  /// L'ultimo contratto aperto: si ritrova tornando nella voce.
  static String? _ultimo;

  @override
  void initState() {
    super.initState();
    _visibili = [
      for (final (i, v) in ProcedimentoPage.voci.indexed)
        if (vedeScheda(context, 'procedimento', v.$2)) i,
    ];
    final iniziale = _visibili.indexWhere((i) => ProcedimentoPage.voci[i].$2 == widget.scheda);
    _schede = TabController(length: _visibili.length, vsync: this, initialIndex: iniziale < 0 ? 0 : iniziale);
    _id = widget.contrattoId ?? _ultimo;
    _contratti = ProcedimentoApi(apiDi(context)).contratti();
  }

  @override
  void dispose() {
    _schede.dispose();
    super.dispose();
  }

  void _scegli(String id) => setState(() => _ultimo = _id = id);

  void _vaiA(String scheda) {
    final i = _visibili.indexWhere((i) => ProcedimentoPage.voci[i].$2 == scheda);
    if (i >= 0) _schede.animateTo(i);
  }

  Widget _pagina(int i, String? id) {
    final chiave = ValueKey('$i-$id');
    if (ProcedimentoPage.voci[i].$2 == 'Corrispondenza') return CorrispondenzaProcedimento(key: chiave, contrattoId: id);
    if (ProcedimentoPage.voci[i].$2 == 'Protocollo') return ProtocolloProcedimento(key: chiave, contrattoId: id);
    if (id == null) return const _SenzaContratto();
    return switch (ProcedimentoPage.voci[i].$2) {
      'Fasi' => FasiProcedimento(key: chiave, contrattoId: id),
      'Attività' => AttivitaProcedimento(key: chiave, contrattoId: id),
      'Riepilogo economico' => EconomicoProcedimento(key: chiave, contrattoId: id),
      'CRE e collaudo' => CertificatoProcedimento(key: chiave, contrattoId: id, vaiA: _vaiA),
      _ => CollegamentiProcedimento(key: chiave, contrattoId: id, apri: _scegli),
    };
  }

  @override
  Widget build(BuildContext context) => Caricamento<List<Map<String, dynamic>>>(
        future: _contratti,
        riprova: () => setState(() {
              _contratti = ProcedimentoApi(apiDi(context)).contratti();
            }),
        builder: (context, contratti) {
          final scelto = contratti.where((c) => c['id'] == _id).firstOrNull;
          final id = scelto == null ? null : _id;
          return Column(children: [
            BarraSchede(
              controller: _schede,
              schede: [for (final i in _visibili) Scheda(Icon(ProcedimentoPage.voci[i].$1), ProcedimentoPage.voci[i].$2)],
              guida: guidaProcedimento,
            ),
            BarraContratto(contratti: contratti, scelto: scelto, onScelto: _scegli),
            Expanded(
              child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
                for (final i in _visibili)
                  PermessoScheda.di(context, 'procedimento', ProcedimentoPage.voci[i].$2, child: _pagina(i, id)),
              ]),
            ),
          ]);
        },
      );
}

const guidaProcedimento = Guida('Procedimento', [
  'Scegli il contratto in alto: vale per tutte le schede.',
  'Fasi: a sinistra tutte le fasi, a destra che cosa contiene quella scelta. AURA dice se la fase è necessaria secondo il codice dei '
      'contratti e perché; se non sei d\'accordo cambi l\'esito e scrivi il motivo.',
  '«Saltata» vuol dire: necessaria, senza documenti in cartella, con fasi successive già avviate. Il documento può esistere altrove.',
  'Attività: atti, lettere, documenti e date in ordine, per data o per fase.',
  'Corrispondenza: lettere, PEC ed e-mail ricostruite dalle cartelle e dal protocollo. Un clic apre il documento.',
  'Riepilogo economico: importi IVA esclusa. Varianti, SAL e pagamenti che non sono atti di AURA si aggiungono a mano.',
  'CRE e collaudo: quale certificato serve, entro quando, che cosa manca, e «Redigi».',
  'Collegamenti: per un contratto di lavori, gli incarichi professionali e i servizi che lo riguardano, ruolo per ruolo.',
  'I riferimenti normativi sono una guida: vanno controllati prima di usarli in un atto.',
]);

class _SenzaContratto extends StatelessWidget {
  const _SenzaContratto();

  @override
  Widget build(BuildContext context) =>
      const Center(child: Padding(padding: EdgeInsets.all(24), child: Text('Scegli un contratto per vederne il procedimento.')));
}

/// Il contratto scelto e la ricerca per codice, oggetto, operatore o CIG.
class BarraContratto extends StatelessWidget {
  const BarraContratto({super.key, required this.contratti, required this.scelto, required this.onScelto});

  final List<Map<String, dynamic>> contratti;
  final Map<String, dynamic>? scelto;
  final ValueChanged<String> onScelto;

  Future<void> _cerca(BuildContext context) async {
    final id = await showDialog<String>(context: context, builder: (_) => ScegliContratto(contratti: contratti));
    if (id != null) onScelto(id);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Material(
      color: tema.colorScheme.surfaceContainerLow,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
        child: Row(children: [
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(scelto == null ? 'Nessun contratto scelto' : '${scelto!['etichetta']}',
                  style: tema.textTheme.titleSmall, maxLines: 1, overflow: TextOverflow.ellipsis),
              if (scelto?['operatore'] != null)
                Text('${scelto!['operatore']}', style: tema.textTheme.bodySmall, maxLines: 1, overflow: TextOverflow.ellipsis),
            ]),
          ),
          const SizedBox(width: 8),
          TextButton.icon(
            onPressed: () => _cerca(context),
            icon: const Icon(Icons.search),
            label: Text(scelto == null ? 'Scegli' : 'Cambia'),
          ),
        ]),
      ),
    );
  }
}

class ScegliContratto extends StatefulWidget {
  const ScegliContratto({super.key, required this.contratti});

  final List<Map<String, dynamic>> contratti;

  @override
  State<ScegliContratto> createState() => _ScegliContrattoState();
}

class _ScegliContrattoState extends State<ScegliContratto> {
  String _testo = '';

  @override
  Widget build(BuildContext context) {
    final parole = _testo.toLowerCase().split(RegExp(r'\s+')).where((p) => p.isNotEmpty);
    final trovati = [
      for (final c in widget.contratti)
        if (parole.every('${c['etichetta']} ${c['operatore'] ?? ''} ${c['cig'] ?? ''}'.toLowerCase().contains)) c,
    ];
    return AlertDialog(
      title: const Text('Scegli il contratto'),
      content: SizedBox(
        width: 640,
        height: 480,
        child: Column(children: [
          TextField(
            autofocus: true,
            decoration: const InputDecoration(labelText: 'Codice, oggetto, operatore o CIG', prefixIcon: Icon(Icons.search)),
            onChanged: (v) => setState(() => _testo = v),
          ),
          const SizedBox(height: 8),
          Expanded(
            child: trovati.isEmpty
                ? const Center(child: Text('Nessun contratto trovato'))
                : ListView.builder(
                    itemCount: trovati.length,
                    itemBuilder: (context, i) => ListTile(
                      dense: true,
                      title: Text('${trovati[i]['etichetta']}'),
                      subtitle: trovati[i]['operatore'] == null ? null : Text('${trovati[i]['operatore']}'),
                      onTap: () => Navigator.pop(context, '${trovati[i]['id']}'),
                    ),
                  ),
          ),
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
    );
  }
}
