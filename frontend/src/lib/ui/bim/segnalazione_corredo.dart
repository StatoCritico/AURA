import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'archivio.dart';
import 'comuni_bim.dart';

/// Tipi che si caricano: gli stessi del giornale dei lavori (`ALLEGATI` di api/src/routers/bim.py).
const estensioniAllegati = ['pdf', 'jpg', 'jpeg', 'png', 'heic', 'webp', 'p7m', 'zip', 'txt', 'dxf', 'dwg', 'mp4', 'docx', 'xlsx', 'odt', 'ods'];

/// I documenti di una segnalazione: file dell'archivio dell'ente (restano dove sono) e allegati caricati.
class DocumentiSegnalazione extends StatefulWidget {
  const DocumentiSegnalazione({super.key, required this.segnalazione, required this.documenti, required this.cambiati});

  final String segnalazione;
  final List<Riga> documenti;
  final VoidCallback cambiati;

  @override
  State<DocumentiSegnalazione> createState() => _DocumentiSegnalazioneState();
}

class _DocumentiSegnalazioneState extends State<DocumentiSegnalazione> {
  bool _occupato = false;

  String get _indirizzo => '$percorsoBim/segnalazioni/${widget.segnalazione}/documenti';

  Future<void> _fai(Future<void> Function() azione) async {
    setState(() => _occupato = true);
    try {
      await azione();
      if (mounted) widget.cambiati();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _dallArchivio() async {
    final api = apiDi(context);
    final percorso = await scegliDallArchivio(context, elenco: '$percorsoBim/segnalazioni/${widget.segnalazione}/archivio', tipi: 'documenti',
        vuoto: 'Nessuna cartella della sede o del contratto nell\'archivio. Controlla la sede e il contratto della segnalazione, oppure carica il file.');
    if (percorso != null && mounted) await _fai(() => api.post(_indirizzo, {'percorso': percorso}));
  }

  Future<void> _carica() async {
    final api = apiDi(context);
    final file = await scegliFile(estensioniAllegati);
    if (file == null || !mounted) return;
    await _fai(() => api.postMultipart(_indirizzo, campi: const {}, campoFile: 'file', bytes: file.bytes, nomeFile: file.name));
  }

  Future<void> _togli(Riga d) async {
    final api = apiDi(context);
    if (!await conferma(context, 'Togliere «${d['nome']}»?', 'Non sarà più collegato alla segnalazione; il file resta nell\'archivio.')) return;
    if (mounted) await _fai(() => api.delete('$_indirizzo/${d['id']}'));
  }

  @override
  Widget build(BuildContext context) {
    final api = apiDi(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Documenti (${widget.documenti.length})', style: Theme.of(context).textTheme.titleSmall),
      for (final d in widget.documenti)
        ListTile(
          key: ValueKey('documento-${d['id']}'),
          dense: true,
          contentPadding: EdgeInsets.zero,
          leading: Icon(d['origine'] == 'archivio' ? Icons.folder_outlined : Icons.attach_file),
          title: Text(testoDi(d['nome'])),
          subtitle: Text([
            d['origine'] == 'archivio' ? 'archivio: ${testoDi(d['percorso'])}' : 'allegato',
            dimensioneFile(d['dimensione']),
          ].where((x) => x.isNotEmpty).join(' · ')),
          onTap: () => salvaFile(api, '$_indirizzo/${d['id']}', testoDi(d['nome'])),
          trailing: AzioneModifica(
            child: IconButton(
              tooltip: 'Togli ${d['nome']}',
              icon: const Icon(Icons.link_off, size: 18),
              onPressed: _occupato ? null : () => _togli(d),
            ),
          ),
        ),
      Wrap(spacing: 8, runSpacing: 4, children: [
        AzioneModifica(
          child: TextButton.icon(
            key: const ValueKey('documento-archivio'),
            onPressed: _occupato ? null : _dallArchivio,
            icon: const Icon(Icons.folder_open_outlined, size: 18),
            label: const Text('Collega dall\'archivio'),
          ),
        ),
        AzioneModifica(
          child: TextButton.icon(
            key: const ValueKey('documento-carica'),
            onPressed: _occupato ? null : _carica,
            icon: const Icon(Icons.upload_file, size: 18),
            label: const Text('Carica un file'),
          ),
        ),
      ]),
    ]);
  }
}

const _campi = {
  'titolo': 'Titolo', 'descrizione': 'Descrizione', 'tipo': 'Tipo', 'stato': 'Stato', 'priorita': 'Priorità', //
  'assegnato_a': 'Assegnata a', 'scadenza': 'Scadenza', 'etichette': 'Etichette', 'documento': 'Documento',
};

/// Chi ha cambiato che cosa, dal più recente; chiuso finché non serve.
class StoricoSegnalazione extends StatelessWidget {
  const StoricoSegnalazione(this.passi, {super.key});

  final List<Riga> passi;

  static String testo(Riga p) {
    final campo = p['campo'];
    final nome = _campi[campo] ?? testoDi(campo);
    String valore(Object? v) => v == null ? 'niente' : (campo == 'scadenza' ? formatData(v) : '«${testoDi(v)}»');
    if (campo == 'documento') return p['dopo'] == null ? 'Tolto il documento ${valore(p['prima'])}' : 'Aggiunto il documento ${valore(p['dopo'])}';
    if (campo == 'email') return 'Commento inviato per e-mail a ${testoDi(p['dopo'])}';
    if (campo == 'descrizione') return 'Descrizione cambiata';
    if (campo == 'creazione') return 'Creata da un controllo automatico${p['dopo'] == null ? '' : ': ${testoDi(p['dopo'])}'}';
    return '$nome: da ${valore(p['prima'])} a ${valore(p['dopo'])}';
  }

  @override
  Widget build(BuildContext context) => passi.isEmpty
      ? const SizedBox.shrink()
      : ExpansionTile(
          key: const ValueKey('segnalazione-storico'),
          tilePadding: EdgeInsets.zero,
          shape: const Border(),
          title: Text('Storico dei cambiamenti (${passi.length})', style: Theme.of(context).textTheme.titleSmall),
          children: [
            for (final p in passi)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: Text(testo(p)),
                subtitle: Text([testoDi(p['utente']), dataOra(p['quando'])].where((x) => x.isNotEmpty).join(' · ')),
              ),
          ],
        );
}
