import 'package:flutter/material.dart';

import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../patrimonio/api_patrimonio.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import '../trasparenza/browser.dart' show scaricaBytes;
import 'comune_manutenzione.dart';
import 'con_schede.dart' show ConSchede;
import 'schede_registro.dart';

/// Manutenzione → Sanità → Registro eventi (25/12/2026): casi, cluster e campioni positivi di Legionella di ogni sede, con interventi ed
/// esiti; si scarica e si importa nella forma dell'allegato del programma di controllo.
class RegistroEventiPage extends StatelessWidget {
  const RegistroEventiPage({super.key});

  @override
  Widget build(BuildContext context) => SchedeRegistro(voci: [
        (
          const Scheda.testo('Eventi', suggerimento: 'Casi, cluster e campioni positivi di ogni sede'),
          (s, c) => PaginaTabella(
              tabella: 'mt_legionella_eventi', schede: s, controllerSchede: c, filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')]),
        ),
        (
          const Scheda.testo('Interventi ed esiti', suggerimento: 'Che cosa si è fatto per ogni evento e come è andata'),
          (s, c) => PaginaTabella(
              tabella: 'mt_legionella_azioni',
              schede: s,
              controllerSchede: c,
              filtriSuperiori: const [FiltroSuperiore('evento_id', 'mt_legionella_eventi', 'Evento')]),
        ),
        (
          const Scheda.testo('Registro in Excel', suggerimento: 'Scarica il registro di una sede o importa quello dell\'ufficio'),
          (s, c) => ConSchede(schede: s, controller: c, child: const RegistroExcel()),
        ),
      ]);
}

/// Il registro di una sede in Excel: si scarica, o si importa quello che c'è già dopo averlo visto.
class RegistroExcel extends StatefulWidget {
  const RegistroExcel({super.key, this.scegli = scegliFile});

  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  @override
  State<RegistroExcel> createState() => _RegistroExcelState();
}

class _RegistroExcelState extends State<RegistroExcel> {
  static const _via = '$percorsoManutenzione/legionella/registro';
  late final _api = apiDi(context);
  List<(int, String)> _sedi = const [];
  int? _sede;
  FileScelto? _file;
  Map<String, dynamic>? _letto;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    _fai(() async => _sedi = [for (final s in await ApiPatrimonio(_api).voci('sedi')) (s.id, s.etichetta)]);
  }

  Future<void> _fai(Future<void> Function() azione) async {
    if (mounted) setState(() => _lavoro = true);
    try {
      await azione();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (mounted) setState(() => _lavoro = false);
  }

  Future<Map<String, dynamic>> _manda({required bool conferma}) async => await _api.postMultipart('$_via/importa',
      campoFile: 'file', bytes: _file!.bytes, nomeFile: _file!.name, campi: {'sede_id': '$_sede', if (conferma) 'conferma': '1'}) as Map<String, dynamic>;

  Future<void> _scegliFoglio() async {
    final f = await widget.scegli(const ['xlsx']);
    if (f == null) return;
    await _fai(() async {
      _file = f;
      _letto = null;
      _letto = await _manda(conferma: false);
    });
  }

  Future<void> _conferma() => _fai(() async {
        final r = await _manda(conferma: true);
        _letto = null;
        _file = null;
        if (mounted) mostraMessaggio(context, 'Importati ${r['creati']} eventi');
      });

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final eventi = ((_letto?['eventi'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final nuovi = eventi.where((e) => e['presente'] != true).length;
    return ListView(padding: const EdgeInsets.all(12), children: [
      Wrap(spacing: 8, runSpacing: 10, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SceltaSede(
            sedi: _sedi,
            scelta: _sede,
            larghezza: 420,
            attiva: !_lavoro,
            onScelta: (v) => setState(() {
                  _sede = v;
                  _letto = null;
                })),
        AzioneModifica(
          child: FilledButton.tonalIcon(
            onPressed: _sede == null || _lavoro ? null : () => _fai(() async => scaricaBytes(await _api.getBytes(_via, query: {'sede_id': '$_sede'}), 'registro_eventi.xlsx')),
            icon: const Icon(Icons.download_outlined),
            label: const Text('Scarica il registro'),
          ),
        ),
        AzioneModifica(
          child: OutlinedButton.icon(
              onPressed: _sede == null || _lavoro ? null : _scegliFoglio, icon: const Icon(Icons.upload_file_outlined), label: const Text('Importa un registro…')),
        ),
        if (_letto != null) ...[
          AzioneModifica(
            child: FilledButton(onPressed: nuovi == 0 || _lavoro ? null : _conferma, child: Text('Conferma: importa $nuovi eventi')),
          ),
          ScaricaTabella.mappe(titolo: 'Eventi letti', elenco: eventi, colonne: const {
            'N.': 'numero', 'Periodo': 'periodo', 'Tipologia': 'tipo', 'Descrizione': 'descrizione', 'Ubicazione': 'ubicazione', 'Documentazione': 'documentazione',
          }),
        ],
      ]),
      const SizedBox(height: 8),
      if (_lavoro) const LinearProgressIndicator(),
      if (_letto == null)
        const Text('Il file ha le colonne del registro: N, Data/Periodo, Tipologia, Descrizione, Ubicazione / Impresa, Documentazione. '
            'Prima di importare si vede che cosa AURA ha letto. Gli eventi con un numero già presente nella sede si saltano.'),
      for (final a in ((_letto?['avvisi'] as List?) ?? const []))
        ListTile(dense: true, leading: Icon(Icons.warning_amber_outlined, color: tema.colorScheme.error), title: Text('$a')),
      for (final e in eventi)
        Card(
          child: ExpansionTile(
            title: Text('${e['numero'] ?? '–'} · ${e['tipo']} · ${e['periodo'] ?? 'senza data'}${e['presente'] == true ? ' (già presente)' : ''}'),
            subtitle: Text('${e['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
            children: [
              for (final a in (e['azioni'] as List).cast<Map<String, dynamic>>())
                ListTile(dense: true, title: Text('${a['periodo'] ?? 'senza data'} · ${a['tipo']}'), subtitle: Text('${a['descrizione']}')),
            ],
          ),
        ),
    ]);
  }
}
