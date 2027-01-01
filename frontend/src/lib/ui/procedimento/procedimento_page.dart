import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../stato/percorso.dart';
import '../comuni.dart';
import '../contabilita/comune.dart' show ContrattoScelto;
import '../contabilita/riepilogo.dart';
import '../icone_aura.dart';
import '../permessi.dart';
import 'attivita.dart';
import 'certificato.dart';
import 'collegamenti.dart';
import 'corrispondenza.dart';
import 'esecuzione/esecuzione.dart';
import 'fascicolo.dart';
import 'fasi.dart';
import 'prezzi.dart';
import 'procedimento_api.dart';
import 'protocollo.dart';
import 'quadro.dart';

/// Voce «Procedimento» del menu (23/12/2026, progettazione/aura_procedimento.md): si sceglie un contratto e si vede che cosa
/// è stato fatto e che cosa manca. Quadro economico (anche prima dell'appalto), Collegamenti con gli incarichi, Fasi, Attività,
/// Corrispondenza, Protocollo, Revisione prezzi, Riepilogo, CRE e collaudo. Riepilogo e Revisione prezzi sono anche in Contabilità. Il contratto resta scelto passando da una scheda all'altra.
class ProcedimentoPage extends StatefulWidget {
  const ProcedimentoPage({super.key, this.contrattoId, this.scheda});

  final String? contrattoId;
  final String? scheda;

  static const voci = <(IconData, String)>[
    (Icons.request_quote_outlined, 'Quadro economico'),
    (IconeAura.collegamenti, 'Collegamenti'),
    (Icons.account_tree_outlined, 'Fasi'),
    (Icons.timeline, 'Attività'),
    (Icons.swap_horiz, 'Corrispondenza'),
    (Icons.confirmation_number_outlined, 'Protocollo'),
    (Icons.price_change_outlined, 'Revisione prezzi'),
    (Icons.euro_outlined, 'Riepilogo'),
    (Icons.engineering_outlined, 'Esecuzione'),
    (Icons.verified_outlined, 'CRE e collaudo'),
    (Icons.folder_copy_outlined, 'Fascicolo dell\'opera'),
  ];

  @override
  State<ProcedimentoPage> createState() => _ProcedimentoPageState();
}

class _ProcedimentoPageState extends State<ProcedimentoPage> with SingleTickerProviderStateMixin {
  late final TabController _schede;
  late final List<int> _visibili;
  late Future<List<Map<String, dynamic>>> _contratti;
  String? _id;
  List<Map<String, dynamic>> _elenco = const [];

  /// Il contratto per Quadro economico, Riepilogo e Revisione prezzi, che hanno la ricerca di Contabilità.
  final _scelto = ContrattoScelto(soloLavori: true);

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
    _schede.addListener(() => setState(() {})); // la barra del contratto non serve alle schede che hanno la loro
    _scelto.addListener(() {
      final id = _scelto.id?.toString();
      if (id != _id) setState(() => _ultimo = _id = id);
    });
    _contratti = ProcedimentoApi(apiDi(context)).contratti();
  }

  @override
  void dispose() {
    _schede.dispose();
    _scelto.dispose();
    super.dispose();
  }

  void _scegli(String id) {
    setState(() => _ultimo = _id = id);
    _scelto.scegli({'id': int.tryParse(id), 'titolo': _elenco.where((c) => c['id'] == id).firstOrNull?['etichetta']});
  }

  void _vaiA(String scheda) {
    final i = _visibili.indexWhere((i) => ProcedimentoPage.voci[i].$2 == scheda);
    if (i >= 0) _schede.animateTo(i);
  }

  Widget _pagina(int i, String? id) {
    final chiave = ValueKey('$i-$id');
    if (ProcedimentoPage.voci[i].$2 == 'Corrispondenza') return CorrispondenzaProcedimento(key: chiave, contrattoId: id);
    if (ProcedimentoPage.voci[i].$2 == 'Protocollo') return ProtocolloProcedimento(key: chiave, contrattoId: id);
    if (ProcedimentoPage.voci[i].$2 == 'Quadro economico') return const QuadroEconomicoPagina();
    if (ProcedimentoPage.voci[i].$2 == 'Riepilogo') return const RiepilogoPagina();
    if (ProcedimentoPage.voci[i].$2 == 'Revisione prezzi') return const PrezziPagina();
    if (id == null) return const _SenzaContratto();
    return switch (ProcedimentoPage.voci[i].$2) {
      'Fasi' => FasiProcedimento(key: chiave, contrattoId: id),
      'Attività' => AttivitaProcedimento(key: chiave, contrattoId: id),
      'Esecuzione' => EsecuzioneProcedimento(key: chiave, contrattoId: id),
      'Fascicolo dell\'opera' => FascicoloProcedimento(key: chiave, contrattoId: id),
      'CRE e collaudo' => CertificatoProcedimento(key: chiave, contrattoId: id, vaiA: _vaiA),
      _ => CollegamentiProcedimento(key: chiave, contrattoId: id, apri: _scegli),
    };
  }

  @override
  Widget build(BuildContext context) => ChangeNotifierProvider<ContrattoScelto>.value(value: _scelto, child: Caricamento<List<Map<String, dynamic>>>(
        future: _contratti,
        riprova: () => setState(() {
              _contratti = ProcedimentoApi(apiDi(context)).contratti();
            }),
        builder: (context, contratti) {
          _elenco = contratti;
          final scelto = contratti.where((c) => c['id'] == _id).firstOrNull;
          final id = scelto == null ? null : _id;
          if (scelto != null && _scelto.contratto == null) {
            _scelto.contratto = {'id': int.tryParse(_id!), 'titolo': scelto['etichetta']}; // nessuno lo ascolta ancora: non serve avvisare
          }
          final senzaBarra = const {'Quadro economico', 'Riepilogo', 'Revisione prezzi'}.contains(ProcedimentoPage.voci[_visibili[_schede.index]].$2);
          // il contratto è la «riga» dell'indirizzo: /vai/procedimento/fasi?id=12
          return SchedaNelPercorso(
            aperta: int.tryParse(id ?? ''),
            apri: (n) {
              if (!contratti.any((c) => '${c['id']}' == '$n')) return false;
              _scegli('$n');
              return true;
            },
            child: Column(children: [
            BarraSchede(
              controller: _schede,
              schede: [for (final i in _visibili) Scheda(Icon(ProcedimentoPage.voci[i].$1), ProcedimentoPage.voci[i].$2)],
              guida: guidaProcedimento,
            ),
            if (!senzaBarra) BarraContratto(contratti: contratti, scelto: scelto, onScelto: _scegli),
            Expanded(
              child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
                for (final i in _visibili)
                  PermessoScheda.di(context, 'procedimento', ProcedimentoPage.voci[i].$2, child: _pagina(i, id)),
              ]),
            ),
          ]));
        },
      ));
}

const guidaProcedimento = Guida('Procedimento', [
  'Scegli il contratto di lavori in alto: vale per tutte le schede.',
  'Quadro economico: si scrive prima dell\'appalto, anche senza contratto, nella tabella o nel modello Excel; poi si collega al contratto e continua per versioni.',
  'Collegamenti: per un contratto di lavori, gli incarichi professionali e i servizi che lo riguardano, ruolo per ruolo.',
  'Fasi: a sinistra tutte le fasi, a destra che cosa contiene quella scelta. AURA dice se la fase è necessaria secondo il codice dei '
      'contratti e perché; se non sei d\'accordo cambi l\'esito e scrivi il motivo.',
  '«Saltata» vuol dire: necessaria, senza documenti in cartella, con fasi successive già avviate. Il documento può esistere altrove.',
  'Attività: atti, lettere, documenti e date in ordine, per data o per fase.',
  'Corrispondenza: lettere, PEC ed e-mail ricostruite dalle cartelle e dal protocollo. Un clic apre il documento.',
  'Revisione prezzi: adeguamento e revisione dal file di contabilità, come in Contabilità. I prezzari sono in Contabilità → Prezzari.',
  'Riepilogo: ogni fattura in una voce del quadro, e i limiti di lavori e somme a disposizione verificati separatamente. È la stessa scheda di Contabilità.',
  'CRE e collaudo: quale certificato serve, entro quando, che cosa manca, e «Redigi».',
  'I riferimenti normativi sono una guida: vanno controllati prima di usarli in un atto.',
]);

class _SenzaContratto extends StatelessWidget {
  const _SenzaContratto();

  @override
  Widget build(BuildContext context) =>
      const Center(child: Padding(padding: EdgeInsets.all(24), child: Text('Scegli un contratto per vederne il procedimento.')));
}

/// Il contratto scelto e la ricerca per codice, oggetto, operatore o CIG. Si propongono solo i lavori (richiesta dell'utente,
/// 30/12/2026); incarichi e servizi si aprono dalla scheda Collegamenti del loro lavoro.
class BarraContratto extends StatelessWidget {
  const BarraContratto({super.key, required this.contratti, required this.scelto, required this.onScelto});

  final List<Map<String, dynamic>> contratti;
  final Map<String, dynamic>? scelto;
  final ValueChanged<String> onScelto;

  Future<void> _cerca(BuildContext context) async {
    final id = await showDialog<String>(context: context, builder: (_) => ScegliContratto(contratti: [for (final c in contratti) if (c['lavori'] != false) c]));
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
      title: const Text('Scegli il contratto di lavori'),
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
                ? const Center(child: Text('Nessun contratto di lavori trovato'))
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
