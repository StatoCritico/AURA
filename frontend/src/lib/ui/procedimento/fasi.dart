import 'package:flutter/material.dart';

import '../atti/gruppi_fasi.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';
import '../permessi.dart';
import 'procedimento_api.dart';

/// Procedimento → Fasi: a sinistra la tabella delle fasi con i flag (necessaria, cartella, documenti, stato), a destra il
/// contenuto di quella scelta. Su schermi stretti il contenuto si apre in una pagina sua.
class FasiProcedimento extends StatefulWidget {
  const FasiProcedimento({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<FasiProcedimento> createState() => _FasiProcedimentoState();
}

class _FasiProcedimentoState extends State<FasiProcedimento> {
  Map<String, dynamic>? _dati;
  Object? _errore;
  String? _fase;
  bool _soloUtili = true; // nasconde quelle «secondo i casi» senza documenti; attivo in partenza (utente, 25/12/2026)
  bool _nonNecessarie = false; // le vuote non necessarie non si indicano (decisione del 24/12/2026); si riaprono per cambiare idea

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final d = await ProcedimentoApi(apiDi(context)).leggi(widget.contrattoId, 'fasi');
      if (!mounted) return;
      setState(() {
        _dati = d;
        _errore = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _apri(String codice, bool largo) {
    setState(() => _fase = codice);
    if (largo) return;
    Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (_) => Scaffold(
        appBar: AppBar(title: const Text('Fase')),
        body: DettaglioFase(contrattoId: widget.contrattoId, codice: codice, modificabile: _modificabile, cambiata: _carica),
      ),
    ));
  }

  bool get _modificabile => _dati?['modificabile'] == true && !soloConsultazione(context);

  @override
  Widget build(BuildContext context) {
    if (_errore != null) {
      return Center(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text('$_errore', textAlign: TextAlign.center),
          TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
        ]),
      );
    }
    final d = _dati;
    if (d == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final fasi = (d['fasi'] as List).cast<Map<String, dynamic>>();
    final r = d['riepilogo'] as Map<String, dynamic>;
    final visibili = [
      for (final f in fasi)
        if (!(f['documenti'] == 0 && f['atti'] == 0) ||
            !((f['stato'] == 'NON_NECESSARIA' && !_nonNecessarie) || (f['stato'] == 'SECONDO_CASI' && _soloUtili)))
          f,
    ];
    return LayoutBuilder(builder: (context, vincoli) {
      final largo = vincoli.maxWidth >= 1000;
      final tabella = _Tabella(fasi: visibili, scelta: largo ? _fase : null, stretta: vincoli.maxWidth < 620, onScelta: (c) => _apri(c, largo));
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Avvisi(d['avvisi'] as List),
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
          child: Wrap(spacing: 16, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Text('Fasi necessarie fatte: ${r['necessarie_fatte']} su ${r['necessarie']}', style: Theme.of(context).textTheme.titleSmall),
            Text('Saltate: ${r['saltata']}'),
            Text('Da fare: ${r['da_fare']}'),
            FilterChip(
              label: const Text('Nascondi le facoltative vuote'),
              tooltip: 'Le fasi che servono solo in certi casi e non contengono niente',
              selected: _soloUtili,
              onSelected: (v) => setState(() => _soloUtili = v),
            ),
            FilterChip(
              label: const Text('Mostra le non necessarie'),
              tooltip: 'Di norma le fasi vuote non necessarie non compaiono; qui si riaprono per cambiarle',
              selected: _nonNecessarie,
              onSelected: (v) => setState(() => _nonNecessarie = v),
            ),
            ScaricaTabella.mappe(titolo: 'Fasi del procedimento', elenco: visibili, colonne: {
              'Codice': 'codice', 'Fase': 'nome', 'Serve': 'necessita', 'Motivo': (f) => (f['regola'] as Map?)?['motivo'],
              'Cartella creata': 'cartella_creata', 'Documenti': 'documenti', 'Atti': 'atti', 'Stato': 'stato',
            }),
          ]),
        ),
        Expanded(
          child: largo
              ? Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  SizedBox(width: vincoli.maxWidth * 0.55, child: tabella),
                  const VerticalDivider(width: 1),
                  Expanded(
                    child: _fase == null
                        ? const Center(child: Padding(padding: EdgeInsets.all(24), child: Text('Scegli una fase per vedere che cosa contiene.')))
                        : DettaglioFase(
                            key: ValueKey(_fase), contrattoId: widget.contrattoId, codice: _fase!, modificabile: _modificabile, cambiata: _carica),
                  ),
                ])
              : tabella,
        ),
      ]);
    });
  }
}

class _Tabella extends StatelessWidget {
  const _Tabella({required this.fasi, required this.scelta, required this.stretta, required this.onScelta});

  final List<Map<String, dynamic>> fasi;
  final String? scelta;
  final bool stretta;
  final ValueChanged<String> onScelta;

  static const _necessita = {'NECESSARIA': ('Sì', 'Necessaria'), 'NON_NECESSARIA': ('No', 'Non necessaria'), 'SECONDO_CASI': ('Dipende', 'Secondo i casi')};

  Widget _cella(double larghezza, Widget child) => SizedBox(width: larghezza, child: Align(alignment: Alignment.centerLeft, child: child));

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final righe = <Widget>[];
    String? gruppo;
    for (final f in fasi) {
      if (f['gruppo'] != gruppo) {
        gruppo = f['gruppo'] as String?;
        final g = gruppiFasi.where((g) => g.codice == gruppo).firstOrNull;
        righe.add(Container(
          color: tema.colorScheme.surfaceContainerHighest,
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
          child: Text(g?.nome ?? 'Altre fasi', style: tema.textTheme.labelLarge),
        ));
      }
      final (breve, esteso) = _necessita[f['necessita']] ?? ('—', '');
      final n = f['documenti'] as int, atti = f['atti'] as int;
      righe.add(InkWell(
        key: Key('fase-${f['codice']}'),
        onTap: () => onScelta('${f['codice']}'),
        child: Container(
          color: scelta == f['codice'] ? tema.colorScheme.secondaryContainer : null,
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          child: stretta
              ? Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${f['codice']} ${f['nome']}', style: tema.textTheme.titleSmall),
                  const SizedBox(height: 2),
                  Wrap(spacing: 12, runSpacing: 2, children: [
                    StatoFase(f['stato']),
                    Text('Necessaria: $breve'),
                    Text(f['cartella_creata'] == true ? 'Cartella creata' : 'Senza cartella'),
                    Text('Documenti: $n'),
                    if (atti > 0) Text('Atti: $atti'),
                  ]),
                ])
              : Row(children: [
                  Expanded(
                    child: Text('${f['codice']} ${f['nome']}${f['scelta_utente'] == true ? ' *' : ''}', overflow: TextOverflow.ellipsis),
                  ),
                  _cella(80, Tooltip(message: '$esteso. ${(f['regola'] as Map)['motivo']}', child: Text(breve))),
                  _cella(
                      70,
                      Icon(f['cartella_creata'] == true ? Icons.folder : Icons.folder_off_outlined,
                          size: 18,
                          color: f['cartella_creata'] == true ? tema.colorScheme.primary : tema.colorScheme.outline,
                          semanticLabel: f['cartella_creata'] == true ? 'Cartella creata' : 'Cartella non creata')),
                  _cella(80, Text(n == 0 ? '—' : '$n')),
                  _cella(50, Text(atti == 0 ? '—' : '$atti')),
                  _cella(140, StatoFase(f['stato'])),
                ]),
        ),
      ));
      righe.add(const Divider(height: 1));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (!stretta)
        Container(
          color: tema.colorScheme.surfaceContainerHigh,
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          child: DefaultTextStyle.merge(
            style: tema.textTheme.labelLarge,
            child: Row(children: [
              const Expanded(child: Text('Fase')),
              _cella(80, const Text('Serve')),
              _cella(70, const Text('Cartella')),
              _cella(80, const Text('Documenti')),
              _cella(50, const Text('Atti')),
              _cella(140, const Text('Stato')),
            ]),
          ),
        ),
      Expanded(child: ListView(children: righe)),
    ]);
  }
}

/// Che cosa c'è in una fase, perché serve, e le scelte dell'utente.
class DettaglioFase extends StatefulWidget {
  const DettaglioFase({super.key, required this.contrattoId, required this.codice, required this.modificabile, required this.cambiata});

  final String contrattoId;
  final String codice;
  final bool modificabile;
  final VoidCallback cambiata;

  @override
  State<DettaglioFase> createState() => _DettaglioFaseState();
}

class _DettaglioFaseState extends State<DettaglioFase> {
  Map<String, dynamic>? _d;
  Object? _errore;
  bool _occupato = false;

  String get _percorso => '${ProcedimentoApi.base}/${widget.contrattoId}/fasi/${widget.codice}';

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final d = await apiDi(context).get(_percorso) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _d = d;
        _errore = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _salva(Map<String, dynamic> scelta) async {
    setState(() => _occupato = true);
    try {
      final d = await apiDi(context).put(_percorso, scelta) as Map<String, dynamic>;
      if (mounted) setState(() => _d = d);
      widget.cambiata();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _cambiaNecessita(Map<String, dynamic> f) async {
    final necessaria = f['necessita'] != 'NECESSARIA';
    final motivo = await showDialog<String>(context: context, builder: (_) => _Motivo(necessaria: necessaria));
    if (motivo != null) await _salva({'necessaria': necessaria, 'completata': f['completata_scelta'], 'motivo': motivo});
  }

  Future<void> _creaCartella() async {
    setState(() => _occupato = true);
    try {
      await apiDi(context).post('$_percorso/cartella');
      await _carica();
      widget.cambiata();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_errore != null) return Center(child: Text('$_errore'));
    final d = _d;
    if (d == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final f = d['fase'] as Map<String, dynamic>;
    final regola = f['regola'] as Map<String, dynamic>;
    final documenti = (d['documenti'] as List).cast<Map<String, dynamic>>();
    final atti = (d['atti'] as List).cast<Map<String, dynamic>>();
    final lettere = (d['corrispondenza'] as List).cast<Map<String, dynamic>>();
    final tema = Theme.of(context);
    final fatta = f['stato'] == 'FATTA';
    return ListView(padding: const EdgeInsets.all(16), children: [
      Text('${f['codice']} ${f['nome']}', style: tema.textTheme.titleLarge),
      if ('${f['contenuto'] ?? ''}'.isNotEmpty) Text('${f['contenuto']}', style: tema.textTheme.bodySmall),
      const SizedBox(height: 8),
      StatoFase(f['stato']),
      const SizedBox(height: 8),
      Text('${regola['motivo']}'),
      if ('${regola['riferimento']}'.isNotEmpty) Text('${regola['riferimento']}', style: tema.textTheme.bodySmall),
      if (f['necessaria_scelta'] != null)
        Text('Scelta dell\'ufficio: ${f['necessaria_scelta'] == true ? 'necessaria' : 'non necessaria'}. ${f['motivo_scelta'] ?? ''}',
            style: const TextStyle(fontStyle: FontStyle.italic)),
      if (widget.modificabile) ...[
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 8, children: [
          OutlinedButton(
            onPressed: _occupato
                ? null
                : () => _salva({'necessaria': f['necessaria_scelta'], 'completata': !fatta, 'motivo': f['motivo_scelta']}),
            child: Text(fatta ? 'Segna come da fare' : 'Segna come fatta'),
          ),
          OutlinedButton(
            onPressed: _occupato ? null : () => _cambiaNecessita(f),
            child: Text(f['necessita'] == 'NECESSARIA' ? 'Non è necessaria' : 'È necessaria'),
          ),
          if (f['scelta_utente'] == true)
            TextButton(onPressed: _occupato ? null : () => _salva(const {}), child: const Text('Torna alla regola')),
          if (f['cartella_creata'] != true)
            OutlinedButton.icon(
                onPressed: _occupato ? null : _creaCartella,
                icon: const Icon(Icons.create_new_folder_outlined),
                label: const Text('Crea la cartella')),
        ]),
      ],
      const SizedBox(height: 16),
      if (documenti.isEmpty && atti.isEmpty && lettere.isEmpty)
        Text(f['cartella_creata'] == true ? 'La cartella ${f['cartella']} è vuota.' : 'La cartella ${f['cartella']} non c\'è.'),
      if (documenti.isNotEmpty) ...[
        Text('Documenti in cartella (${documenti.length})', style: tema.textTheme.titleSmall),
        for (final x in documenti)
          ListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.insert_drive_file_outlined),
            title: Text('${x['nome']}'),
            subtitle: Text([if (x['sottocartella'] != null) '${x['sottocartella']}', 'modificato il ${formatData(x['modificato_il'])}'].join(' · ')),
            onTap: () => apriFileContratto(context, widget.contrattoId, '${x['percorso']}'),
          ),
      ],
      if (atti.isNotEmpty) ...[
        const SizedBox(height: 8),
        Text('Atti di AURA (${atti.length})', style: tema.textTheme.titleSmall),
        for (final x in atti)
          ListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.edit_document),
            title: Text('${x['oggetto']}'),
            subtitle: Text(formatData(x['data'])),
            onTap: x['apribile'] == true ? () => apriBozza(context, '${x['id']}') : null,
          ),
      ],
      if (lettere.isNotEmpty) ...[
        const SizedBox(height: 8),
        Text('Corrispondenza (${lettere.length})', style: tema.textTheme.titleSmall),
        for (final x in lettere)
          ListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: Icon(versoDi(x['verso']).$2, color: coloreVerso(context, x['verso']), semanticLabel: versoDi(x['verso']).$1),
            title: Text('${x['oggetto'] ?? 'Senza oggetto'}'),
            subtitle: Text([x['data_testo'], if (x['protocollo'] != null) 'prot. ${x['protocollo']}', x['corrispondente']].whereType<String>().join(' · ')),
            onTap: () => apriLettera(context, x),
          ),
      ],
    ]);
  }
}

class _Motivo extends StatefulWidget {
  const _Motivo({required this.necessaria});

  final bool necessaria;

  @override
  State<_Motivo> createState() => _MotivoState();
}

class _MotivoState extends State<_Motivo> {
  final _testo = TextEditingController();

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.necessaria ? 'La fase è necessaria' : 'La fase non è necessaria'),
        content: SizedBox(
          width: 420,
          child: TextField(
            controller: _testo,
            autofocus: true,
            maxLength: 1000,
            maxLines: 3,
            decoration: const InputDecoration(labelText: 'Motivo', helperText: 'Resta scritto nel procedimento'),
            onChanged: (_) => setState(() {}),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _testo.text.trim().isEmpty ? null : () => Navigator.pop(context, _testo.text.trim()), child: const Text('Salva')),
        ],
      );
}
