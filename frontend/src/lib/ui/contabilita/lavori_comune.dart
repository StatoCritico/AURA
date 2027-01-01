import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'comune.dart';
import 'firmati.dart';

/// Parti comuni di «Computi e SAL» e «Certificati di pagamento».

const nomiTipoFile = {'computo': 'Computo', 'contabilita': 'Contabilità', 'variante': 'Variante'};

const documentiSal = <(String, String)>[
  ('sal', 'Stato di avanzamento'),
  ('libretto', 'Libretto delle misure'),
  ('registro', 'Registro di contabilità'),
  ('sommario', 'Sommario del registro'),
  ('situazione', 'Situazione contabile'),
  ('manodopera', 'Manodopera e sicurezza'),
  ('conto_finale', 'Voci per il conto finale'),
];
const documentiFile = <(String, String)>[
  ('computo', 'Computo'),
  ('elenco_prezzi', 'Elenco prezzi'),
  ('libretto', 'Libretto delle misure'),
  ('registro', 'Registro di contabilità'),
  ('sommario', 'Sommario del registro'),
  ('situazione', 'Situazione contabile'),
  ('manodopera', 'Manodopera e sicurezza'),
];

/// Valore dell'API in una casella: con la virgola.
String perCasella(Object? v) => '${v ?? ''}'.replaceAll('.', ',');

/// Come [numeroApi], ma null se la casella è vuota.
String? numeroONull(TextEditingController c) => c.text.trim().isEmpty ? null : numeroApi(c.text);

List<Map<String, dynamic>> elencoDi(Object? v) => ((v as List?) ?? const []).cast<Map<String, dynamic>>();

/// Ordine di lavoro del contratto scelto (OdL con contabilità propria); null = tutto il contratto. [builder] riceve il
/// contratto e l'OdL; senza contratto [senza].
class ConOrdine extends StatefulWidget {
  const ConOrdine({super.key, required this.builder, required this.senza});

  final Widget Function(BuildContext context, int contratto, String? ordine, Widget scelta) builder;
  final Widget Function(BuildContext context, Widget scelta) senza;

  @override
  State<ConOrdine> createState() => _ConOrdineState();
}

class _ConOrdineState extends State<ConOrdine> {
  int? _contratto;
  String? _ordine;
  List<Map<String, dynamic>> _ordini = const [];

  Future<void> _leggi(int id) async {
    try {
      final r = await context.read<ApiClient>().get('$baseContabilita/contratti/$id') as Map<String, dynamic>;
      if (mounted && id == _contratto) setState(() => _ordini = elencoDi(r['ordini']));
    } on ApiException {
      // senza elenco degli OdL si lavora sul contratto intero
    }
  }

  @override
  Widget build(BuildContext context) {
    final id = context.watch<ContrattoScelto>().id;
    if (id != _contratto) {
      _contratto = id;
      _ordine = null;
      _ordini = const [];
      if (id != null) WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _leggi(id) : null);
    }
    final scelta = Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
      const SceltaContratto(),
      if (_ordini.isNotEmpty)
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 320),
          child: DropdownButtonFormField<String?>(
            key: ValueKey('odl-$id'),
            initialValue: _ordine,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Ordine di lavoro', isDense: true),
            items: [
              const DropdownMenuItem(value: null, child: Text('Tutto il contratto')),
              for (final o in _ordini)
                DropdownMenuItem(value: '${o['id']}', child: Text('OdL ${o['numero']} ${o['oggetto'] ?? ''}', overflow: TextOverflow.ellipsis)),
            ],
            onChanged: (v) => setState(() => _ordine = v),
          ),
        ),
    ]);
    return id == null ? widget.senza(context, scelta) : widget.builder(context, id, _ordine, scelta);
  }
}

/// Finestra a tutto schermo sul telefono, larga [larghezza] sul computer; i pulsanti restano in vista in basso.
class FinestraLavori extends StatelessWidget {
  const FinestraLavori({super.key, required this.titolo, required this.corpo, this.azioni = const [], this.larghezza = 900});

  final String titolo;
  final Widget corpo;
  final List<Widget> azioni;
  final double larghezza;

  @override
  Widget build(BuildContext context) {
    final schermo = MediaQuery.sizeOf(context);
    final stretta = schermo.width < 700;
    final contenuto = Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 8, 0),
        child: Row(children: [
          Expanded(child: Text(titolo, style: Theme.of(context).textTheme.titleLarge, maxLines: 2, overflow: TextOverflow.ellipsis)),
          IconButton(icon: const Icon(Icons.close), tooltip: 'Chiudi', onPressed: () => Navigator.maybePop(context)),
        ]),
      ),
      const Divider(),
      Expanded(child: corpo),
      if (azioni.isNotEmpty)
        Padding(
          padding: const EdgeInsets.all(12),
          child: Align(alignment: Alignment.centerRight, child: Wrap(spacing: 8, runSpacing: 8, alignment: WrapAlignment.end, children: azioni)),
        ),
    ]);
    if (stretta) return Dialog.fullscreen(child: SafeArea(child: contenuto));
    return Dialog(child: SizedBox(width: larghezza, height: schermo.height * 0.88, child: contenuto));
  }
}

/// Casella di testo stretta per importi, percentuali e numeri.
class CasellaNumero extends StatelessWidget {
  const CasellaNumero(this.controllo, this.etichetta, {super.key, this.suffisso, this.aiuto, this.larghezza = 180, this.cambia});

  final TextEditingController controllo;
  final String etichetta;
  final String? suffisso, aiuto;
  final double larghezza;
  final VoidCallback? cambia;

  @override
  Widget build(BuildContext context) => SizedBox(
        width: larghezza,
        child: TextField(
          controller: controllo,
          keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
          textAlign: TextAlign.right,
          decoration: InputDecoration(labelText: etichetta, suffixText: suffisso, helperText: aiuto, helperMaxLines: 3, isDense: true),
          onChanged: cambia == null ? null : (_) => cambia!(),
        ),
      );
}

/// Data con il calendario; si può togliere.
class CasellaData extends StatelessWidget {
  const CasellaData(this.etichetta, this.valore, this.cambia, {super.key, this.larghezza = 200});

  final String etichetta;
  final DateTime? valore;
  final ValueChanged<DateTime?> cambia;
  final double larghezza;

  @override
  Widget build(BuildContext context) => SizedBox(
        width: larghezza,
        child: InkWell(
          onTap: () async {
            final d = await scegliData(context, valore);
            if (d != null) cambia(d);
          },
          child: InputDecorator(
            isEmpty: valore == null,
            decoration: InputDecoration(
              labelText: etichetta,
              isDense: true,
              suffixIcon: valore == null
                  ? const Icon(Icons.calendar_today_outlined)
                  : IconButton(icon: const Icon(Icons.clear), tooltip: 'Togli la data', onPressed: () => cambia(null)),
            ),
            child: valore == null ? null : Text(giorno(isoData(valore!))),
          ),
        ),
      );
}

/// Menu a tendina con larghezza massima.
class Tendina<T> extends StatelessWidget {
  const Tendina(this.etichetta, this.valore, this.voci, this.cambia, {super.key, this.larghezza = 280});

  final String etichetta;
  final T valore;
  final Map<T, String> voci;
  final ValueChanged<T?> cambia;
  final double larghezza;

  @override
  Widget build(BuildContext context) => ConstrainedBox(
        constraints: BoxConstraints(maxWidth: larghezza),
        child: DropdownButtonFormField<T>(
          key: ValueKey('$etichetta-$valore'),
          initialValue: voci.containsKey(valore) ? valore : null,
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, isDense: true),
          items: [for (final v in voci.entries) DropdownMenuItem(value: v.key, child: Text(v.value, overflow: TextOverflow.ellipsis))],
          onChanged: cambia,
        ),
      );
}

/// Avvisi dei controlli: gravità, voce e spiegazione. Oltre i primi [visibili] si aprono a richiesta.
class ElencoAvvisi extends StatefulWidget {
  const ElencoAvvisi(this.avvisi, {super.key, this.visibili = 6});

  final List<Map<String, dynamic>> avvisi;
  final int visibili;

  @override
  State<ElencoAvvisi> createState() => _ElencoAvvisiState();
}

class _ElencoAvvisiState extends State<ElencoAvvisi> {
  bool _tutti = false;

  @override
  Widget build(BuildContext context) {
    final colori = Theme.of(context).colorScheme;
    final avvisi = widget.avvisi;
    if (avvisi.isEmpty) {
      return Row(children: [Icon(Icons.check_circle_outlined, color: Colors.green.shade700), const SizedBox(width: 8), const Flexible(child: Text('Nessuna segnalazione'))]);
    }
    (IconData, Color, String) stile(Object? g) => switch (g) {
          'errore' => (Icons.error_outline, colori.error, 'Errore'),
          'avviso' => (Icons.warning_amber_outlined, Colors.orange.shade800, 'Avviso'),
          _ => (Icons.info_outline, colori.outline, 'Nota'),
        };
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final a in _tutti ? avvisi : avvisi.take(widget.visibili))
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(stile(a['gravita']).$1, size: 18, color: stile(a['gravita']).$2, semanticLabel: stile(a['gravita']).$3),
            const SizedBox(width: 8),
            Expanded(
              child: Text.rich(TextSpan(children: [
                if (a['voce'] != null || a['codice'] != null)
                  TextSpan(
                      text: '${[if (a['voce'] != null) 'Voce ${a['voce']}', if (a['codice'] != null) a['codice']].join(', ')}: ',
                      style: const TextStyle(fontWeight: FontWeight.w600)),
                TextSpan(text: '${a['messaggio']}'),
              ])),
            ),
          ]),
        ),
      if (avvisi.length > widget.visibili)
        TextButton(
          onPressed: () => setState(() => _tutti = !_tutti),
          child: Text(_tutti ? 'Mostra solo i primi' : 'Mostra tutte le ${avvisi.length} segnalazioni'),
        ),
    ]);
  }
}

/// Righe «nome – valore», con i totali in grassetto.
class RigheImporti extends StatelessWidget {
  const RigheImporti(this.righe, {super.key});

  final List<({String nome, String? come, String valore, bool forte})> righe;

  @override
  Widget build(BuildContext context) {
    final testi = Theme.of(context).textTheme;
    return Column(children: [
      for (final r in righe)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(r.nome, style: r.forte ? const TextStyle(fontWeight: FontWeight.w700) : null),
                if ((r.come ?? '').isNotEmpty) Text(r.come!, style: testi.bodySmall),
              ]),
            ),
            const SizedBox(width: 12),
            Text(r.valore, style: r.forte ? const TextStyle(fontWeight: FontWeight.w700) : null),
          ]),
        ),
    ]);
  }
}

/// Menu dei documenti di un file, di un SAL o di un certificato: PDF, Excel, LibreOffice e, se [archivia], la cartella
/// del contratto. [percorso] dà l'indirizzo di un documento.
class MenuDocumenti extends StatelessWidget {
  const MenuDocumenti({super.key, required this.documenti, required this.percorso, this.archivia = false, this.archiviaIn, this.firmati});

  final List<(String, String)> documenti;
  final String Function(String documento) percorso;
  final bool archivia;

  /// Indirizzo per l'archiviazione, se non è quello del documento con «/archivia».
  final String? archiviaIn;

  /// Tipo (sal, certificato, revisione) e id del documento di cui caricare le copie firmate.
  final (String, String)? firmati;

  Future<void> _fai(BuildContext context, String documento, String formato) async {
    final api = context.read<ApiClient>();
    try {
      if (formato == 'archivia') {
        final r = await api.post('${archiviaIn ?? '${percorso(documento)}/archivia'}?formato=pdf') as Map<String, dynamic>;
        if (context.mounted) mostraMessaggio(context, 'Salvato in ${r['percorso']}');
      } else {
        await salvaFile(api, percorso(documento), '$documento.$formato', query: {'formato': formato});
      }
    } catch (e) {
      if (context.mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => AzioneModifica(
        child: MenuAnchor(
          builder: (_, controllo, _) => IconButton(
            icon: const Icon(Icons.description_outlined),
            tooltip: 'Documenti',
            onPressed: () => controllo.isOpen ? controllo.close() : controllo.open(),
          ),
          menuChildren: [
            for (final (chiave, nome) in documenti)
              SubmenuButton(
                menuChildren: [
                  for (final (formato, testo) in [
                    ('pdf', 'PDF'),
                    ('xlsx', 'Excel'),
                    ('ods', 'LibreOffice'),
                    if (archivia) ('archivia', 'Salva il PDF nella cartella del contratto'),
                  ])
                    MenuItemButton(onPressed: () => _fai(context, chiave, formato), child: Text(testo)),
                ],
                child: Text(nome),
              ),
            if (firmati case (final tipo, final id))
              MenuItemButton(
                key: ValueKey('firmati-$id'),
                leadingIcon: const Icon(Icons.draw_outlined),
                onPressed: () => showDialog<void>(context: context, builder: (_) => FinestraFirmati(api: context.read<ApiClient>(), tipo: tipo, id: id)),
                child: const Text('Copie firmate…'),
              ),
          ],
        ),
      );
}
