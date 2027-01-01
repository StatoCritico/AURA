import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../manutenzione/documenti_riga.dart';
import '../navigazione.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'classi_it.dart';
import 'codici.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';

/// Un codice (o una parte) nei modelli della sede, con gli impianti censiti in Manutenzione e i loro documenti.
class CercaCodice extends StatefulWidget {
  const CercaCodice({super.key});

  @override
  State<CercaCodice> createState() => _CercaCodiceState();
}

class _CercaCodiceState extends State<CercaCodice> {
  final _q = TextEditingController();
  Future<Riga>? _esito;

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  void _cerca() {
    final q = _q.text.trim();
    if (q.length < 3) return mostraMessaggio(context, 'Scrivi almeno tre caratteri del codice.');
    final sede = context.read<StatoBim>().sedeId!;
    setState(() {
      _esito = apiDi(context).get('$percorsoBim/codici/cerca', query: {'sede_id': sede, 'codice': q}).then(oggettoDi);
    });
  }

  @override
  Widget build(BuildContext context) => ListView(padding: const EdgeInsets.all(12), children: [
        TextField(
          key: const ValueKey('codici-cerca'),
          controller: _q,
          textInputAction: TextInputAction.search,
          onSubmitted: (_) => _cerca(),
          decoration: InputDecoration(
            labelText: 'Codice di un locale o di un asset, anche solo una parte',
            suffixIcon: IconButton(tooltip: 'Cerca', icon: const Icon(Icons.search), onPressed: _cerca),
          ),
        ),
        const SizedBox(height: 8),
        if (_esito case final esito?)
          Caricamento<Riga>(future: esito, riprova: _cerca, builder: (context, r) => EsitoCodice(r))
        else
          const Text('Cerca nei modelli della sede scelta e, se il codice è completo, fra gli impianti censiti in Manutenzione.'),
      ]);
}

/// Elementi con il codice, impianti censiti e documenti.
class EsitoCodice extends StatelessWidget {
  const EsitoCodice(this.dati, {super.key, this.conElementi = true});

  final Riga dati;
  final bool conElementi;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final elementi = elencoDi(dati['elementi']);
    final impianti = elencoDi(dati['impianti']);
    final modelli = elencoDi(dati['modelli']);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (conElementi) ...[
        Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('Nei modelli: ${elementi.length}${dati['troncato'] == true ? ' (elenco parziale)' : ''}', style: tema.textTheme.titleSmall),
          if (elementi.length > 1)
            TextButton.icon(onPressed: () => mostraElementi(context, elementi), icon: const Icon(Icons.threed_rotation, size: 18), label: const Text('Mostra tutti')),
          ScaricaTabella.mappe(titolo: 'Elementi per codice', compatto: true, elenco: elementi, colonne: const {
            'Codice': 'codice', 'Classe': 'classe', 'Nome': 'nome', 'Piano': 'piano', 'Modello': 'modello', 'GUID': 'guid', //
          }),
        ]),
        Text(
          modelli.isEmpty ? 'La sede non ha modelli pronti.' : 'Letti: ${[for (final m in modelli) '${m['titolo']} (v${m['numero']})'].join(', ')}',
          style: tema.textTheme.bodySmall,
        ),
        for (final e in elementi)
          ListTile(
            key: ValueKey('codice-${e['versione']}-${e['guid']}'),
            contentPadding: EdgeInsets.zero,
            dense: true,
            leading: Icon(e['tipo'] == 'locali' ? Icons.meeting_room_outlined : Icons.settings_input_component_outlined),
            title: Text(testoDi(e['codice']).isEmpty ? 'senza codice' : testoDi(e['codice'])),
            subtitle: Text([nomeClasse(e['classe']), for (final k in const ['nome', 'piano', 'modello']) testoDi(e[k])].where((x) => x.isNotEmpty).join(' · ')),
            trailing: IconButton(tooltip: 'Vedi nel modello', icon: const Icon(Icons.threed_rotation), onPressed: () => mostraElementi(context, [e])),
          ),
        const SizedBox(height: 12),
      ],
      if (dati['impianti_cercati'] == true) ...[
        Text('Impianti censiti e documenti: ${impianti.length}', style: tema.textTheme.titleSmall),
        if (impianti.isEmpty)
          Text('Nessun impianto censito e nessun documento con questo codice, fra le schede che il tuo gruppo vede.', style: tema.textTheme.bodySmall),
        for (final i in impianti)
          ListTile(
            key: ValueKey('impianto-${i['tabella']}-${i['riga_id']}'),
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.folder_open_outlined),
            title: Text([testoDi(i['registro']), testoDi(i['etichetta'])].where((x) => x.isNotEmpty).join(': ')),
            subtitle: Text([
              if (testoDi(i['codice']).isEmpty) 'il codice è nel nome di un documento',
              if (elencoDi(i['documenti']).isEmpty) 'nessun documento' else [for (final d in elencoDi(i['documenti']).take(4)) testoDi(d['nome'])].join(', '),
            ].join(' · ')),
            onTap: () => apriDocumentiImpianto(context, i),
          ),
      ] else if (elementi.isNotEmpty)
        Text('Per gli impianti censiti e i documenti serve il codice completo di un solo elemento.', style: tema.textTheme.bodySmall),
    ]);
  }
}

/// I documenti della riga del registro, con i permessi della sua scheda di Manutenzione.
Future<void> apriDocumentiImpianto(BuildContext context, Riga i) => showDialog<void>(
      context: context,
      builder: (c) => PointerInterceptor(
        child: PermessoScheda.voce(
          c,
          '${i['scheda']}',
          child: AlertDialog(
            title: Text([testoDi(i['registro']), testoDi(i['etichetta'])].where((x) => x.isNotEmpty).join(': ')),
            insetPadding: const EdgeInsets.all(16),
            content: SizedBox(
              width: 640,
              child: SingleChildScrollView(child: DocumentiRiga(tabella: '${i['tabella']}', rigaId: (i['riga_id'] as num).toInt())),
            ),
            actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
          ),
        ),
      ),
    );

/// Il codice, gli impianti censiti e i documenti dell'elemento scelto nel visualizzatore.
Future<void> apriCodiceElemento(BuildContext context, String guid) async {
  final sede = context.read<StatoBim>().sedeId;
  if (sede == null) return;
  final esito = apiDi(context).get('$percorsoBim/codici/cerca', query: {'sede_id': sede, 'guid': guid}).then(oggettoDi);
  await apriModulo(
    context,
    titolo: 'Codice e documenti',
    contenuto: (_, _) => Caricamento<Riga>(
      future: esito,
      builder: (_, r) {
        final e = elencoDi(r['elementi']);
        final codice = testoDi(r['codice']);
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SelectableText(
            codice.isNotEmpty ? codice : (e.isEmpty ? 'Nessuna regola dice dove sta il codice di questo elemento.' : 'L\'elemento non ha un codice.'),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 8),
          if (codice.isNotEmpty) EsitoCodice(r, conElementi: false),
        ]);
      },
    ),
  );
}

/// «Vedi nel modello» di un impianto censito in Manutenzione: compare a chi vede il visualizzatore, se la riga ha un codice.
class VediNelModello extends StatefulWidget {
  const VediNelModello({super.key, required this.tabella, required this.rigaId});

  final String tabella;
  final int rigaId;

  @override
  State<VediNelModello> createState() => _VediNelModelloState();
}

class _VediNelModelloState extends State<VediNelModello> {
  bool _inCorso = false;

  Future<void> _apri() async {
    setState(() => _inCorso = true);
    try {
      final r = oggettoDi(await apiDi(context)
          .get('$percorsoBim/codici/impianto', query: {'tabella': widget.tabella, 'riga_id': '${widget.rigaId}'}));
      if (!mounted) return;
      final elementi = elencoDi(r['elementi']);
      if (elementi.isEmpty) {
        mostraMessaggio(context, r['modelli_letti'] == 0
            ? 'La sede non ha modelli BIM pronti.'
            : 'Nessun elemento con il codice ${r['codice']} nei modelli della sede.');
        return;
      }
      apriNelBim(oggettoDi(r['sede']), elencoDi(r['modelli']), elementi);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (!vedeScheda(context, 'bim', 'Visualizzatore')) return const SizedBox.shrink();
    return Align(
      alignment: Alignment.centerLeft,
      child: OutlinedButton.icon(
        key: const ValueKey('vedi-nel-modello'),
        onPressed: _inCorso ? null : _apri,
        icon: const Icon(Icons.threed_rotation, size: 18),
        label: Text(_inCorso ? 'Cerco nei modelli…' : 'Vedi nel modello BIM'),
      ),
    );
  }
}

/// Da un'altra voce di AURA al visualizzatore, con i [modelli] aperti e gli [elementi] evidenziati (li prende bim_page.dart).
void apriNelBim(Riga sede, List<Riga> modelli, List<Riga> elementi) => NavigazioneAura.istanza.vai('bim', scheda: 'Visualizzatore', parametri: {
      'sede': sede,
      'modelli': modelli,
      'elementi': [for (final e in elementi) {'versione': '${e['versione']}', 'guid': '${e['guid']}'}],
    });

/// Da una mappa delle sedi alla voce BIM con la sede già scelta: «Modelli» o, se il gruppo non la vede, la prima scheda che vede.
/// [sede]: una riga di `GET /patrimonio/mappa/sedi`.
void apriSedeNelBim(BuildContext context, Map<String, dynamic> sede) => NavigazioneAura.istanza.vai('bim',
    scheda: vedeScheda(context, 'bim', 'Modelli') ? 'Modelli' : null,
    parametri: {
      'sede': <String, dynamic>{'id': sede['id'], 'codice': sede['codice'], 'nome': sede['denominazione']},
    });
