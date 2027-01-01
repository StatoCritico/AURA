import 'package:flutter/material.dart';

import '../../../util/download.dart';
import '../../../util/scelta_file.dart';
import '../../comuni.dart';
import '../../permessi.dart';
import '../../scarica_tabella.dart';

/// Parti comuni a Materiali e CAM e a Sicurezza di cantiere: campi, documenti con scadenza, stati.

typedef Riga = Map<String, dynamic>;

List<Riga> righeDi(Object? v) => (v as List? ?? const []).cast<Riga>();

/// Le voci di una scelta come le manda l'API: codice → nome.
Map<String, String> vociDi(Object? v) => (v as Map? ?? const {}).map((k, n) => MapEntry('$k', '$n'));

String? testoO(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();

const estensioniDocumento = ['pdf', 'p7m', 'jpg', 'jpeg', 'png', 'docx', 'odt', 'xlsx', 'ods', 'zip'];

/// Una data facoltativa in una finestra: si sceglie dal calendario e si toglie.
class CampoData extends StatelessWidget {
  const CampoData(this.etichetta, this.valore, this.cambia, {super.key, this.aiuto});

  final String etichetta;
  final String? valore; // AAAA-MM-GG
  final ValueChanged<String?> cambia;
  final String? aiuto;

  @override
  Widget build(BuildContext context) => InkWell(
        onTap: () async {
          final d = await scegliData(context, daIso(valore));
          if (d != null) cambia(isoData(d));
        },
        child: InputDecorator(
          isEmpty: valore == null,
          decoration: InputDecoration(
            labelText: etichetta,
            helperText: aiuto,
            helperMaxLines: 3,
            suffixIcon: valore == null
                ? const Icon(Icons.calendar_today_outlined)
                : IconButton(tooltip: 'Togli la data', icon: const Icon(Icons.clear), onPressed: () => cambia(null)),
          ),
          child: Text(valore == null ? '' : formatData(valore)),
        ),
      );
}

class CampoTesto extends StatelessWidget {
  const CampoTesto(this.etichetta, this.controllo, {super.key, this.righe = 1, this.massimo, this.numero = false, this.aiuto, this.cambia});

  final String etichetta;
  final TextEditingController controllo;
  final int righe;
  final int? massimo;
  final bool numero;
  final String? aiuto;
  final ValueChanged<String>? cambia;

  @override
  Widget build(BuildContext context) => TextField(
        controller: controllo,
        minLines: 1,
        maxLines: righe,
        maxLength: massimo,
        onChanged: cambia,
        keyboardType: numero ? TextInputType.number : null,
        decoration: InputDecoration(labelText: etichetta, helperText: aiuto, helperMaxLines: 3, counterText: ''),
      );
}

/// Finestra di un modulo: resta aperta con i dati e l'errore se il salvataggio non riesce.
class FinestraModulo extends StatefulWidget {
  const FinestraModulo({super.key, required this.titolo, required this.campi, required this.salva, this.pronto = true, this.pulsante = 'Salva'});

  final String titolo;
  final List<Widget> campi;
  final Future<void> Function() salva;
  final bool pronto;
  final String pulsante;

  @override
  State<FinestraModulo> createState() => _FinestraModuloState();
}

class _FinestraModuloState extends State<FinestraModulo> {
  String? _errore;
  bool _inCorso = false;

  Future<void> _salva() async {
    final fatto = await salvaDallaFinestra(context, widget.salva, (e, c) => setState(() {
          _errore = e;
          _inCorso = c;
        }));
    if (fatto && mounted) Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.titolo),
        insetPadding: const EdgeInsets.all(16),
        content: SizedBox(
          width: 560,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, spacing: 10, children: [
              ...widget.campi,
              if (_inCorso) const LinearProgressIndicator(),
              if (_errore != null) Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: _inCorso ? null : () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _inCorso || !widget.pronto ? null : _salva, child: Text(widget.pulsante)),
        ],
      );
}

/// Carica un documento nuovo o corregge i dati di uno registrato ([documento]).
class FinestraDocumento extends StatefulWidget {
  const FinestraDocumento({
    super.key,
    required this.tipi,
    required this.indirizzo,
    this.documento,
    this.tipo,
    this.avviso,
    this.esitiPos = const {},
    this.aiutoScadenza,
    this.conTesto = false,
    this.scegli = scegliFile,
  });

  final Map<String, String> tipi;

  /// Dove si manda: POST con il file se è nuovo, PUT se si corregge.
  final String indirizzo;
  final Riga? documento;
  final String? tipo;
  final String? avviso;
  final Map<String, String> esitiPos;
  final String? aiutoScadenza;

  /// Per i verbali del CSE: si può scrivere il testo invece di caricare il file.
  final bool conTesto;
  final Future<FileScelto?> Function(List<String>) scegli;

  @override
  State<FinestraDocumento> createState() => _FinestraDocumentoState();
}

class _FinestraDocumentoState extends State<FinestraDocumento> {
  late final Riga _d = widget.documento ?? const {};
  late String _tipo = '${_d['tipo'] ?? widget.tipo ?? widget.tipi.keys.first}';
  late String? _data = _d['data'] as String?, _scadenza = _d['scadenza'] as String?, _esito = _d['esito'] as String?, _esitoIl = _d['esito_il'] as String?;
  late final _nome = TextEditingController(text: '${_d['nome'] ?? ''}'),
      _numero = TextEditingController(text: '${_d['numero'] ?? ''}'),
      _note = TextEditingController(text: '${_d['note'] ?? ''}'),
      _testo = TextEditingController(text: '${_d['testo'] ?? ''}'),
      _esitoDa = TextEditingController(text: '${_d['esito_da'] ?? ''}');
  FileScelto? _file;

  bool get _nuovo => widget.documento == null;
  bool get _verbale => widget.conTesto && _tipo == 'verbale_cse';

  Future<void> _salva() async {
    final campi = {'tipo': _tipo, 'nome': testoO(_nome), 'numero': testoO(_numero), 'data': _data, 'scadenza': _scadenza, 'note': testoO(_note), if (_verbale) 'testo': testoO(_testo)};
    if (!_nuovo) {
      await apiDi(context).put(widget.indirizzo, {
        ...campi,
        'versione': _d['versione'],
        if (_tipo == 'pos' && _esito != null) ...{'esito': _esito, 'esito_il': _esitoIl, 'esito_da': testoO(_esitoDa)},
      });
      return;
    }
    final file = _file;
    final modulo = {for (final c in campi.entries) if (c.value != null) c.key: '${c.value}'};
    if (file == null) {
      await apiDi(context).postMultipartFiles(widget.indirizzo, campi: modulo, campoFile: 'file', files: const []);
    } else {
      await apiDi(context).postMultipart(widget.indirizzo, campi: modulo, campoFile: 'file', bytes: file.bytes, nomeFile: file.name);
    }
  }

  @override
  Widget build(BuildContext context) => LiberaAllaFine(
        [_nome, _numero, _note, _testo, _esitoDa],
        child: FinestraModulo(
          titolo: _nuovo ? 'Aggiungi un documento' : 'Modifica il documento',
          pronto: !_nuovo || _file != null || _nome.text.trim().isNotEmpty || (_verbale && _data != null),
          salva: _salva,
          campi: [
            if (widget.avviso != null) Text(widget.avviso!, style: Theme.of(context).textTheme.bodySmall),
            DropdownButtonFormField<String>(
              initialValue: widget.tipi.containsKey(_tipo) ? _tipo : null,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Tipo'),
              items: [for (final t in widget.tipi.entries) DropdownMenuItem(value: t.key, child: Text(t.value, overflow: TextOverflow.ellipsis))],
              onChanged: (v) => setState(() => _tipo = v ?? _tipo),
            ),
            if (_nuovo)
              OutlinedButton.icon(
                key: const Key('scegli-file'),
                onPressed: () async {
                  final f = await widget.scegli(estensioniDocumento);
                  if (f != null && mounted) setState(() => _file = f);
                },
                icon: const Icon(Icons.attach_file),
                label: Text(_file?.name ?? 'Scegli il file', overflow: TextOverflow.ellipsis),
              ),
            CampoTesto('Nome del documento', _nome, massimo: 255, cambia: (_) => setState(() {}), aiuto: _nuovo ? 'Se lo lasci vuoto vale il nome del file' : null),
            CampoTesto('Numero', _numero, massimo: 60),
            CampoData('Data', _data, (v) => setState(() => _data = v)),
            if (!_verbale) CampoData('Scadenza', _scadenza, (v) => setState(() => _scadenza = v), aiuto: widget.aiutoScadenza),
            if (_verbale) CampoTesto('Testo del verbale', _testo, righe: 10, massimo: 20000, aiuto: 'Solo se il verbale si scrive in AURA. Senza i nomi dei lavoratori'),
            if (!_nuovo && _tipo == 'pos' && widget.esitiPos.isNotEmpty) ...[
              DropdownButtonFormField<String?>(
                initialValue: _esito,
                decoration: const InputDecoration(labelText: 'Verifica del CSE'),
                items: [
                  const DropdownMenuItem(value: null, child: Text('Non ancora verificato')),
                  for (final e in widget.esitiPos.entries) DropdownMenuItem(value: e.key, child: Text(e.value)),
                ],
                onChanged: (v) => setState(() => _esito = v),
              ),
              if (_esito != null) ...[
                CampoTesto('Chi ha verificato', _esitoDa, massimo: 150),
                CampoData('Data della verifica', _esitoIl, (v) => setState(() => _esitoIl = v)),
              ],
            ],
            CampoTesto('Note', _note, righe: 3, massimo: 1000),
          ],
        ),
      );
}

const _stati = {
  'presente': ('Presente', Icons.check_circle_outline),
  'manca': ('Manca', Icons.error_outline),
  'scaduto': ('Scaduto', Icons.event_busy_outlined),
  'in_scadenza': ('In scadenza', Icons.schedule),
  'senza_file': ('Senza file', Icons.insert_drive_file_outlined),
};

/// Icona e nome dello stato di un documento.
class StatoDocumento extends StatelessWidget {
  const StatoDocumento(this.stato, {super.key});

  final Object? stato;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    final (nome, icona) = _stati[stato] ?? ('$stato', Icons.help_outline);
    final colore = switch (stato) { 'presente' => c.primary, 'manca' || 'scaduto' => c.error, _ => c.tertiary };
    return Row(mainAxisSize: MainAxisSize.min, spacing: 4, children: [Icon(icona, size: 16, color: colore), Text(nome, style: TextStyle(color: colore))]);
  }
}

/// I documenti registrati, con apertura, correzione ed eliminazione, e il file da scaricare in tabella.
class ElencoDocumenti extends StatelessWidget {
  const ElencoDocumenti({
    super.key,
    required this.titolo,
    required this.documenti,
    required this.tipi,
    required this.base,
    required this.modificabile,
    required this.ricarica,
    this.esitiPos = const {},
    this.conStampa = false,
    this.scadenze = true,
  });

  final String titolo;
  final List<Riga> documenti;
  final Map<String, String> tipi;

  /// `/api/v1/esecuzione/<area>/<contratto>/documenti`
  final String base;
  final bool modificabile;
  final VoidCallback ricarica;
  final Map<String, String> esitiPos;
  final bool conStampa;

  /// Falso se le scadenze non contano più (materiale posato o rifiutato).
  final bool scadenze;

  Future<void> _modifica(BuildContext context, Riga d) async {
    final fatto = await showDialog<bool>(
        context: context,
        builder: (_) => FinestraDocumento(tipi: tipi, indirizzo: '$base/${d['id']}', documento: d, esitiPos: esitiPos, conTesto: d['testo'] != null));
    if (fatto == true) ricarica();
  }

  Future<void> _elimina(BuildContext context, Riga d) async {
    if (!await conferma(context, 'Togliere il documento?', '«${d['nome']}» non compare più qui. Il file resta nella cartella del contratto.') || !context.mounted) return;
    try {
      await apiDi(context).delete('$base/${d['id']}');
      ricarica();
    } catch (e) {
      if (context.mounted) mostraErrore(context, e);
    }
  }

  void _apri(BuildContext context, Riga d) {
    if (soloConsultazione(context) && d['pdf'] != true) {
      return mostraMessaggio(context, 'Con la sola consultazione si aprono i PDF: per gli altri formati serve il permesso «Usa»');
    }
    salvaFile(apiDi(context), '$base/${d['id']}/file', '${d['nome']}');
  }

  String _dettagli(Riga d) => [
        if (d['numero'] != null) 'n. ${d['numero']}',
        if (d['data'] != null) 'del ${formatData(d['data'])}',
        if (d['scadenza'] != null) 'scade il ${formatData(d['scadenza'])}',
        if (d['esito'] != null) '${esitiPos[d['esito']] ?? d['esito']} per ${d['esito_da']}, ${formatData(d['esito_il'])}',
        if (d['note'] != null) '${d['note']}',
      ].join(' · ');

  @override
  Widget build(BuildContext context) {
    if (documenti.isEmpty) return const SizedBox.shrink();
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final d in documenti)
        Row(key: Key('documento-${d['id']}'), crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('${tipi[d['tipo']] ?? d['tipo']}: ${d['nome']}'),
                if (_dettagli(d).isNotEmpty) Text(_dettagli(d), style: Theme.of(context).textTheme.bodySmall),
                if (scadenze || d['ha_file'] != true) StatoDocumento(d['stato']),
              ]),
            ),
          ),
          if (d['ha_file'] == true)
            IconButton(tooltip: 'Apri ${d['nome']}', icon: const Icon(Icons.open_in_new), onPressed: () => _apri(context, d)),
          if (conStampa && d['testo'] != null)
            AzioneModifica(
              child: IconButton(
                  tooltip: 'PDF da firmare', icon: const Icon(Icons.print_outlined), onPressed: () => salvaFile(apiDi(context), '$base/${d['id']}/stampa', 'verbale.pdf', query: const {'formato': 'pdf'})),
            ),
          if (modificabile)
            AzioneModifica(
              child: PopupMenuButton<String>(
                tooltip: 'Azioni su ${d['nome']}',
                onSelected: (v) => v == 'modifica' ? _modifica(context, d) : _elimina(context, d),
                itemBuilder: (_) => [
                  PopupMenuItem(value: 'modifica', child: Text(d['tipo'] == 'pos' && esitiPos.isNotEmpty ? 'Modifica o scrivi la verifica del CSE' : 'Modifica')),
                  const PopupMenuItem(value: 'elimina', child: Text('Togli')),
                ],
              ),
            ),
        ]),
      ScaricaTabella.mappe(titolo: titolo, elenco: documenti, compatto: true, colonne: {
        'Tipo': (Map d) => tipi[d['tipo']] ?? d['tipo'],
        'Nome': 'nome',
        'Numero': 'numero',
        'Data': 'data',
        'Scadenza': 'scadenza',
        'Stato': (Map d) => _stati[d['stato']]?.$1 ?? d['stato'],
        'Verifica': (Map d) => esitiPos[d['esito']],
        'Note': 'note',
      }),
    ]);
  }
}

/// Le cose da sistemare (in rosso) e gli avvisi di una scheda.
class Problemi extends StatelessWidget {
  const Problemi(this.problemi, this.avvisi, {super.key});

  final List<dynamic> problemi, avvisi;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    Widget riga(Object? testo, IconData icona, Color colore) => Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, spacing: 6, children: [
            Icon(icona, size: 18, color: colore),
            Expanded(child: Text('$testo', style: TextStyle(color: colore))),
          ]),
        );
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final p in problemi) riga(p, Icons.error_outline, c.error),
      for (final a in avvisi) riga(a, Icons.info_outline, c.tertiary),
    ]);
  }
}
