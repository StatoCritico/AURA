import 'package:flutter/material.dart';

import '../../util/scelta_file.dart';
import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'contratti_api.dart';

/// Colonne dell'anagrafica dei RUP (tabella `rup` dell'archivio più `rup_anagrafica` di AURA).
/// Codice fiscale e data di nascita: modificabili e in chiaro solo con «Usa» sulla scheda RUP,
/// altrimenti mascherati. L'e-mail non si cambia da qui: la usano i contratti.
List<ColonnaTabella> colonneRup({required bool modificabili, required bool riservati}) {
  final m = modificabili;
  String mascherato(Map<String, dynamic> r, String campo, String presente) =>
      riservati ? (r[campo] == null ? '' : (campo == 'data_nascita' ? formatData(r[campo]) : '${r[campo]}'))
          : (r[presente] == true ? '•••••• (riservato)' : '');
  return [
    const ColonnaTabella('nome_rup', 'Nome e cognome', larghezza: 220),
    ColonnaTabella('titolo', 'Titolo', larghezza: 90, modificabile: m),
    const ColonnaTabella('email', 'E-mail', larghezza: 260),
    ColonnaTabella('attivo', 'Attivo', tipo: TipoColonna.booleano, larghezza: 80, modificabile: m),
    ColonnaTabella('nome', 'Nome', larghezza: 140, modificabile: m),
    ColonnaTabella('cognome', 'Cognome', larghezza: 140, modificabile: m),
    ColonnaTabella('forma', 'Forma del testo', tipo: TipoColonna.scelta, larghezza: 130, modificabile: m,
        scelte: const [('maschile', 'maschile'), ('femminile', 'femminile')]),
    ColonnaTabella('luogo_nascita', 'Luogo di nascita', larghezza: 160, modificabile: m),
    ColonnaTabella('data_nascita', 'Data di nascita', tipo: TipoColonna.data, larghezza: 130, modificabile: m && riservati,
        testo: (r) => mascherato(r, 'data_nascita', 'data_nascita_presente')),
    ColonnaTabella('codice_fiscale', 'Codice fiscale', larghezza: 180, modificabile: m && riservati,
        testo: (r) => mascherato(r, 'codice_fiscale', 'codice_fiscale_presente')),
    ColonnaTabella('unita_operativa', 'Unità operativa', larghezza: 300, modificabile: m),
    const ColonnaTabella('nome_firma', 'Nome per i documenti', larghezza: 200),
    const ColonnaTabella('dichiarazione', 'Testo «Il sottoscritto…»', tipo: TipoColonna.testoLungo, larghezza: 360,
        nellElenco: false),
    const ColonnaTabella('servizio', 'Testo «in servizio presso…»', tipo: TipoColonna.testoLungo, larghezza: 360,
        nellElenco: false),
    const ColonnaTabella('fonte_import', 'Importato da', larghezza: 180),
    const ColonnaTabella('importato_il', 'Importato il', larghezza: 140),
    const ColonnaTabella('id', 'ID', tipo: TipoColonna.intero, larghezza: 60),
  ];
}

/// Scheda «RUP» di Contratti: l'anagrafica dei RUP per gli atti, con «Importa RUP da Word».
/// Nessun RUP si cancella; si disattiva togliendo «Attivo».
class RupPage extends StatefulWidget {
  const RupPage({super.key, this.solaLettura = false});

  final bool solaLettura;

  @override
  State<RupPage> createState() => _RupPageState();
}

class _RupPageState extends State<RupPage> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<Map<String, dynamic>> _dati = _api.rup();
  Map<String, dynamic>? _datiRighe;
  List<Map<String, dynamic>> _righe = const [];

  void _ricarica() => setState(() => _dati = _api.rup());

  List<Map<String, dynamic>> _righeDi(Map<String, dynamic>? dati) {
    if (!identical(dati, _datiRighe)) {
      _datiRighe = dati;
      _righe = (dati?['rup'] as List? ?? const []).cast<Map<String, dynamic>>();
    }
    return _righe;
  }

  Future<void> _importa() async {
    final fatto = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => ImportaRupDialog(api: _api),
    );
    if (fatto == true) _ricarica();
  }

  @override
  Widget build(BuildContext context) {
    final azioni = <Widget>[
      TestoGuida(
        titolo: 'Importa RUP da Word',
        testo: 'Carica il documento Word con l\'elenco dei RUP («Il sottoscritto … individuato quale»): AURA mostra '
            'un\'anteprima con i RUP nuovi, quelli da aggiornare e il testo che non riconosce. Non si scrive nulla '
            'finché non confermi; nessun RUP assente dal file viene disattivato.',
        child: AzioneModifica(
          consultazione: widget.solaLettura,
          child: FilledButton.tonalIcon(
              onPressed: _importa, icon: const Icon(Icons.upload_file), label: const Text('Importa RUP da Word')),
        ),
      ),
    ];
    return FutureBuilder<Map<String, dynamic>>(
      future: _dati,
      builder: (context, snap) {
        final riservati = snap.data?['riservati_visibili'] == true;
        return TabellaScheda(
          azioni: azioni,
          caricamento: snap.connectionState != ConnectionState.done,
          errore: snap.error,
          riprova: _ricarica,
          colonne: colonneRup(modificabili: !widget.solaLettura, riservati: riservati),
          righe: _righeDi(snap.data),
          vuota: 'Nessun RUP: importali da Word',
          titoloScheda: (r) => '${r['nome_rup'] ?? ''}',
          onSalvaCampo: widget.solaLettura ? null : (riga, campo, valore) => _api.modificaRup(riga['id'] as Object, {campo: valore}),
        );
      },
    );
  }
}

const _etichetteAzione = {
  'nuovo': 'Nuovo',
  'aggiorna': 'Da aggiornare',
  'invariato': 'Invariato',
  'da_sistemare': 'Da sistemare',
  'non_riconosciuto': 'Non riconosciuto',
};

const _statiEmail = {
  'confermata_ad': 'confermata da Active Directory',
  'corretta_ad': 'corretta da Active Directory',
  'da_ad': 'da Active Directory',
  'ad_ambigua': 'più persone in Active Directory',
  'non_trovata_ad': 'solo dal modello (non trovata in Active Directory)',
  'solo_modello': 'solo dal modello',
  'esistente': 'quella del RUP già presente',
  'mancante': 'non trovata',
};

/// Una riga dell'anteprima con i valori correggibili.
class _Riga {
  _Riga(this.dati) {
    final d = (dati['dati'] as Map?)?.cast<String, dynamic>() ?? const {};
    for (final k in const ['titolo', 'nome', 'cognome', 'email', 'unita_operativa']) {
      campi[k] = TextEditingController(text: '${d[k] ?? ''}');
    }
    forma = d['forma'] as String?;
    inclusa = dati['selezionata'] == true;
    for (final diff in (dati['differenze'] as List? ?? const []).cast<Map<String, dynamic>>()) {
      if (diff['proposta'] == true) scelti.add('${diff['campo']}');
    }
  }

  final Map<String, dynamic> dati;
  final campi = <String, TextEditingController>{};
  String? forma;
  bool inclusa = false;
  final scelti = <String>{};

  String get azione => '${dati['azione']}';
  bool get importabile => azione != 'non_riconosciuto';
  bool get esistente => dati['rup_id'] != null;

  /// Corpo per la conferma: i dati letti con le correzioni dell'utente.
  Map<String, dynamic> perConferma() {
    final d = Map<String, dynamic>.of((dati['dati'] as Map).cast<String, dynamic>());
    for (final e in campi.entries) {
      final t = e.value.text.trim();
      d[e.key] = t.isEmpty ? null : t;
    }
    d['forma'] = forma;
    return {'indice': dati['indice'], 'rup_id': dati['rup_id'], 'dati': d, 'campi': scelti.toList()};
  }

  void dispose() {
    for (final c in campi.values) {
      c.dispose();
    }
  }
}

/// Finestra «Importa RUP da Word»: scelta del file, modello dell'e-mail (ricordato per l'ente),
/// credenziali facoltative di Active Directory (non si salvano), anteprima con caselle per
/// includere o escludere, campi correggibili, avvisi e testo non riconosciuto, conferma e riepilogo.
class ImportaRupDialog extends StatefulWidget {
  const ImportaRupDialog({super.key, required this.api, this.file});

  final ContrattiApi api;

  /// File già scelto (altrimenti «Scegli file»).
  final FileScelto? file;

  @override
  State<ImportaRupDialog> createState() => _ImportaRupDialogState();
}

class _ImportaRupDialogState extends State<ImportaRupDialog> {
  ContrattiApi get _api => widget.api;
  final _modello = TextEditingController();
  final _adUtente = TextEditingController();
  final _adPassword = TextEditingController();
  String _nomi = 'tutti', _cognomi = 'tutti', _separatore = '', _paroleMultiple = 'nome_doppio';
  bool _adConfigurato = false;
  bool _caricamento = true;
  bool _lavoro = false;
  late FileScelto? _file = widget.file;
  Map<String, dynamic>? _anteprima;
  List<_Riga> _righe = const [];
  String _filtro = '';

  @override
  void initState() {
    super.initState();
    _caricaImpostazioni();
  }

  Future<void> _caricaImpostazioni() async {
    try {
      final i = await _api.impostazioniImportRup();
      if (!mounted) return;
      setState(() {
        _modello.text = '${i['modello'] ?? ''}';
        _nomi = '${i['nomi'] ?? 'tutti'}';
        _cognomi = '${i['cognomi'] ?? 'tutti'}';
        _separatore = '${i['separatore'] ?? ''}';
        _paroleMultiple = '${i['parole_multiple'] ?? 'nome_doppio'}';
        _adConfigurato = i['ad_configurato'] == true;
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _caricamento = false);
    }
  }

  @override
  void dispose() {
    for (final r in _righe) {
      r.dispose();
    }
    _modello.dispose();
    _adUtente.dispose();
    _adPassword.dispose();
    super.dispose();
  }

  Map<String, dynamic> get _regole => {
        'modello': _modello.text.trim(),
        'nomi': _nomi,
        'cognomi': _cognomi,
        'separatore': _separatore,
        'parole_multiple': _paroleMultiple,
      };

  Future<void> _scegli() async {
    final f = await scegliFile(const ['docx']);
    if (f != null) setState(() => _file = f);
  }

  Future<void> _analizza() async {
    final file = _file;
    if (file == null) return;
    setState(() => _lavoro = true);
    try {
      await _api.salvaImpostazioniImportRup(_regole); // il modello si ricorda per l'ente
      final campi = <String, String>{
        for (final e in _regole.entries) e.key: '${e.value}',
        if (_adConfigurato && _adUtente.text.trim().isNotEmpty) 'ad_utente': _adUtente.text.trim(),
        if (_adConfigurato && _adPassword.text.isNotEmpty) 'ad_password': _adPassword.text,
      };
      final a = await _api.anteprimaImportRup(file.name, file.bytes, campi);
      if (!mounted) return;
      for (final r in _righe) {
        r.dispose();
      }
      setState(() {
        _anteprima = a;
        _righe = [for (final r in (a['righe'] as List).cast<Map<String, dynamic>>()) _Riga(r)];
        _filtro = '';
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      _adPassword.clear(); // la password serve una volta sola
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _importa() async {
    final scelte = [for (final r in _righe) if (r.inclusa && r.importabile) r.perConferma()];
    if (scelte.isEmpty) return;
    setState(() => _lavoro = true);
    try {
      final esito = await _api.confermaImportRup('${_anteprima?['file'] ?? _file?.name ?? ''}', scelte);
      if (!mounted) return;
      setState(() => _lavoro = false);
      await showDialog<void>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('Importazione dei RUP completata'),
          content: Text('Nuovi: ${esito['nuovi']} · aggiornati: ${esito['aggiornati']} · invariati: ${esito['invariati']}.\n'
              'Nessun RUP assente dal file è stato disattivato o cancellato.'),
          actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
        ),
      );
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        await showDialog<void>(
          context: context,
          builder: (c) => AlertDialog(
            title: const Text('Importazione non eseguita'),
            content: SingleChildScrollView(child: SelectableText(e.toString())),
            actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Widget _impostazioni() {
    DropdownButtonFormField<String> scelta(String etichetta, String valore, List<(String, String)> voci,
            ValueChanged<String> cambia, {double larghezza = 230}) =>
        DropdownButtonFormField<String>(
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, isDense: true),
          items: [for (final (v, e) in voci) DropdownMenuItem(value: v, child: Text(e, overflow: TextOverflow.ellipsis))],
          onChanged: (v) => setState(() => cambia(v ?? voci.first.$1)),
        );
    return Wrap(spacing: 16, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.end, children: [
      SizedBox(
        width: 420,
        child: TextField(
          controller: _modello,
          decoration: const InputDecoration(
            labelText: 'Modello dell\'e-mail',
            hintText: '{nome}.{cognome}@dominio',
            helperText: 'Segnaposto: {nome} {cognome} {iniziale_nome} {iniziale_cognome}. Minuscolo, senza accenti, '
                'apostrofi e spazi. Vuoto: nessuna proposta.',
            helperMaxLines: 2,
            isDense: true,
          ),
        ),
      ),
      SizedBox(
          width: 230,
          child: scelta('Nomi doppi', _nomi, const [('tutti', 'tutti (mariagrazia)'), ('primo', 'solo il primo (maria)')],
              (v) => _nomi = v)),
      SizedBox(
          width: 230,
          child: scelta('Cognomi doppi', _cognomi,
              const [('tutti', 'tutti (delucarossi)'), ('primo', 'solo il primo (deluca)')], (v) => _cognomi = v)),
      SizedBox(
          width: 200,
          child: scelta('Fra le parti', _separatore,
              const [('', 'nulla (mariagrazia)'), ('.', 'punto (maria.grazia)'), ('-', 'trattino'), ('_', 'trattino basso')],
              (v) => _separatore = v)),
      SizedBox(
          width: 320,
          child: scelta('Tre o più parole senza codice fiscale utile', _paroleMultiple,
              const [('nome_doppio', 'l\'ultima è il cognome'), ('cognome_doppio', 'la prima è il nome')],
              (v) => _paroleMultiple = v)),
      if (_adConfigurato) ...[
        SizedBox(
          width: 200,
          child: TextField(
            controller: _adUtente,
            decoration: const InputDecoration(labelText: 'Utente di Active Directory', isDense: true),
          ),
        ),
        SizedBox(
          width: 200,
          child: TextField(
            controller: _adPassword,
            obscureText: true,
            decoration: const InputDecoration(
                labelText: 'Password', isDense: true, helperText: 'Solo per questa ricerca: non si salva'),
          ),
        ),
      ],
    ]);
  }

  Widget _riepilogo(ThemeData tema) {
    final a = _anteprima!;
    final conteggi = (a['conteggi'] as Map? ?? const {}).cast<String, dynamic>();
    final ad = (a['ad'] as Map? ?? const {}).cast<String, dynamic>();
    return Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
      ChoiceChip(label: Text('Tutti (${_righe.length})'), selected: _filtro.isEmpty, onSelected: (_) => setState(() => _filtro = '')),
      for (final e in _etichetteAzione.entries)
        if ((conteggi[e.key] ?? 0) > 0)
          ChoiceChip(
            label: Text('${e.value} (${conteggi[e.key]})'),
            selected: _filtro == e.key,
            onSelected: (_) => setState(() => _filtro = e.key),
          ),
      const SizedBox(width: 12),
      Text('${ad['messaggio'] ?? ''}', style: tema.textTheme.bodySmall),
    ]);
  }

  Color _coloreAzione(ThemeData tema, String azione) => switch (azione) {
        'nuovo' => Colors.green.shade700,
        'aggiorna' => tema.colorScheme.primary,
        'da_sistemare' => Colors.orange.shade800,
        'non_riconosciuto' => tema.colorScheme.error,
        _ => tema.colorScheme.outline,
      };

  Widget _avvisi(ThemeData tema, List avvisi) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        for (final a in avvisi.cast<Map<String, dynamic>>())
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Icon(
                switch (a['livello']) {
                  'errore' => Icons.error_outline,
                  'attenzione' => Icons.warning_amber_outlined,
                  _ => Icons.info_outline,
                },
                size: 16,
                color: switch (a['livello']) {
                  'errore' => tema.colorScheme.error,
                  'attenzione' => Colors.orange.shade800,
                  _ => tema.colorScheme.outline,
                },
              ),
              const SizedBox(width: 6),
              Expanded(child: Text('${a['testo']}', style: tema.textTheme.bodySmall)),
            ]),
          ),
      ]);

  Widget _scheda(ThemeData tema, _Riga r) {
    final d = r.dati;
    final dati = (d['dati'] as Map?)?.cast<String, dynamic>();
    final email = (d['email'] as Map?)?.cast<String, dynamic>();
    final diff = (d['differenze'] as List? ?? const []).cast<Map<String, dynamic>>();
    final testi = (d['testi'] as Map?)?.cast<String, dynamic>();
    final colore = _coloreAzione(tema, r.azione);
    void cambiato(String campo) {
      if (!r.esistente) return;
      setState(() {
        if (campo == 'nome' || campo == 'cognome') {
          r.scelti.addAll(const ['nome', 'cognome', 'nome_rup']);
        } else {
          r.scelti.add(campo);
        }
      });
    }

    Widget campo(String k, String etichetta, double larghezza) => SizedBox(
          width: larghezza,
          child: TextField(
            controller: r.campi[k],
            decoration: InputDecoration(labelText: etichetta, isDense: true),
            onChanged: (_) => cambiato(k),
          ),
        );
    return Card(
      key: ValueKey('rup-${d['indice']}'),
      shape: RoundedRectangleBorder(side: BorderSide(color: colore.withValues(alpha: 0.5)), borderRadius: BorderRadius.circular(8)),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Checkbox(
              value: r.inclusa && r.importabile,
              onChanged: r.importabile ? (v) => setState(() => r.inclusa = v ?? false) : null,
            ),
            Chip(
              label: Text(_etichetteAzione[r.azione] ?? r.azione),
              labelStyle: TextStyle(color: colore),
              side: BorderSide(color: colore),
              visualDensity: VisualDensity.compact,
            ),
            const SizedBox(width: 8),
            Text('Blocco ${d['indice']}', style: tema.textTheme.bodySmall),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                [d['titolo'], d['nome_completo']].where((x) => x != null && '$x'.isNotEmpty).join(' '),
                style: tema.textTheme.titleSmall,
                overflow: TextOverflow.ellipsis,
              ),
            ),
            if (d['rup_esistente'] != null)
              Text('RUP presente: id ${(d['rup_esistente'] as Map)['id']} (per ${d['corrispondenza']})',
                  style: tema.textTheme.bodySmall),
          ]),
          if (dati != null) ...[
            const SizedBox(height: 8),
            Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.end, children: [
              campo('titolo', 'Titolo', 110),
              campo('nome', 'Nome', 160),
              campo('cognome', 'Cognome', 180),
              SizedBox(
                width: 190,
                child: DropdownButtonFormField<String?>(
                  initialValue: r.forma,
                  isDense: true,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Forma del testo', isDense: true),
                  items: const [
                    DropdownMenuItem(value: null, child: Text('da scegliere')),
                    DropdownMenuItem(value: 'maschile', child: Text('maschile')),
                    DropdownMenuItem(value: 'femminile', child: Text('femminile')),
                  ],
                  onChanged: (v) {
                    setState(() => r.forma = v);
                    cambiato('forma');
                  },
                ),
              ),
              SizedBox(
                width: 300,
                child: TextField(
                  controller: r.campi['email'],
                  decoration: InputDecoration(
                    labelText: 'E-mail',
                    isDense: true,
                    helperText: email == null ? null : (_statiEmail['${email['stato']}'] ?? '${email['stato']}'),
                  ),
                  onChanged: (_) => cambiato('email'),
                ),
              ),
              campo('unita_operativa', 'Unità operativa', 360),
            ]),
            const SizedBox(height: 6),
            Text(
              [
                if (dati['luogo_nascita'] != null) 'Luogo di nascita: ${dati['luogo_nascita']}',
                if (dati['data_nascita'] != null) 'data: ${formatData(dati['data_nascita'])}',
                if (dati['codice_fiscale'] != null) 'codice fiscale: ${dati['codice_fiscale']}',
              ].join(' · '),
              style: tema.textTheme.bodySmall,
            ),
          ],
          if (diff.isNotEmpty) ...[
            const SizedBox(height: 6),
            Text('Differenze con il RUP presente (si aggiornano solo i campi spuntati):', style: tema.textTheme.bodySmall),
            Wrap(spacing: 8, children: [
              for (final x in diff)
                FilterChip(
                  label: Text('${x['etichetta']}: ${x['attuale'] ?? '—'} → ${x['nuovo']}'),
                  selected: r.scelti.contains(x['campo']),
                  onSelected: (v) => setState(() => v ? r.scelti.add('${x['campo']}') : r.scelti.remove(x['campo'])),
                ),
            ]),
          ],
          if ((d['avvisi'] as List? ?? const []).isNotEmpty) _avvisi(tema, d['avvisi'] as List),
          if (testi != null)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text('${testi['dichiarazione']}\n${testi['servizio']}',
                  style: tema.textTheme.bodySmall?.copyWith(fontStyle: FontStyle.italic)),
            ),
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            dense: true,
            initiallyExpanded: !r.importabile,
            title: Text(r.importabile ? 'Testo originale' : 'Testo non riconosciuto', style: tema.textTheme.bodySmall),
            children: [
              Align(
                alignment: Alignment.centerLeft,
                child: SelectableText('${d['testo']}', style: tema.textTheme.bodySmall),
              ),
            ],
          ),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final visibili = [for (final r in _righe) if (_filtro.isEmpty || r.azione == _filtro) r];
    final selezionate = _righe.where((r) => r.inclusa && r.importabile).length;
    return Dialog(
      insetPadding: const EdgeInsets.all(24),
      child: SizedBox(
        width: 1200,
        height: 860,
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: _caricamento
              ? const Center(child: CircularProgressIndicator())
              : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('Importa RUP da Word', style: tema.textTheme.titleLarge),
                  const SizedBox(height: 4),
                  Text(
                    'Il documento si legge solo per l\'anteprima (non si salva) e nessun dato va al modello linguistico. '
                    'Non si scrive nulla finché non premi «Importa le righe selezionate».',
                    style: tema.textTheme.bodySmall,
                  ),
                  const SizedBox(height: 12),
                  Row(children: [
                    OutlinedButton.icon(
                        onPressed: _lavoro ? null : _scegli, icon: const Icon(Icons.attach_file), label: const Text('Scegli file')),
                    const SizedBox(width: 12),
                    Expanded(child: Text(_file?.name ?? 'Nessun file scelto (.docx)', overflow: TextOverflow.ellipsis)),
                    FilledButton.icon(
                      onPressed: _file == null || _lavoro ? null : _analizza,
                      icon: const Icon(Icons.preview_outlined),
                      label: Text(_anteprima == null ? 'Mostra l\'anteprima' : 'Rifai l\'anteprima'),
                    ),
                  ]),
                  const SizedBox(height: 12),
                  _impostazioni(),
                  const Divider(height: 24),
                  if (_lavoro) const LinearProgressIndicator(),
                  if (_anteprima != null) ...[
                    _riepilogo(tema),
                    const SizedBox(height: 8),
                    Expanded(
                      child: visibili.isEmpty
                          ? const Center(child: Text('Nessun blocco in questa vista'))
                          : ListView(children: [for (final r in visibili) _scheda(tema, r)]),
                    ),
                  ] else
                    const Expanded(child: Center(child: Text('Scegli il file e premi «Mostra l\'anteprima».'))),
                  const SizedBox(height: 12),
                  Row(children: [
                    Text(_anteprima == null ? '' : 'Righe selezionate: $selezionate', style: tema.textTheme.bodyMedium),
                    const Spacer(),
                    TextButton(onPressed: _lavoro ? null : () => Navigator.pop(context, false), child: const Text('Chiudi')),
                    const SizedBox(width: 8),
                    FilledButton.icon(
                      onPressed: selezionate == 0 || _lavoro ? null : _importa,
                      icon: const Icon(Icons.check),
                      label: const Text('Importa le righe selezionate'),
                    ),
                  ]),
                ]),
        ),
      ),
    );
  }
}
