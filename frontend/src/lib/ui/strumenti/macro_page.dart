import 'dart:async';

import 'package:flutter/material.dart';

import '../../api/api_client.dart' show ApiException;
import '../comuni.dart';
import '../pagina_aperta.dart' show PaginaAperta;
import '../permessi.dart';
import '../procedure/modelli.dart';
import '../procedure/pannello_procedure.dart' show SegniProcedura, dataOra;
import '../procedure/stato_procedure.dart';
import '../scarica_tabella.dart';
import '../../stato/voci_menu.dart';
import 'macro_editor.dart';

/// Strumenti → Macro (26/12/2026, progettazione/aura_macro.md): le macro dell'utente, le procedure già pronte di ogni pagina con il
/// loro testo, le esecuzioni.
class MacroPage extends StatefulWidget {
  const MacroPage({super.key});

  static const schede = [
    Scheda.testo('Le mie macro', suggerimento: 'Macro scritte da te o condivise con l\'ente: nuova, modifica, prova, elimina'),
    Scheda.testo('Procedure', suggerimento: 'Le procedure già pronte di ogni voce del menu: si leggono, si avviano e si duplicano'),
    Scheda.testo('Esecuzioni', suggerimento: 'Le procedure che hai avviato, con l\'esito, e quelle in sospeso da riprendere'),
  ];

  static const guida = Guida('Macro', [
    'Una macro è un testo con un\'istruzione per riga: apre pagine, legge e scrive dati con le stesse operazioni di AURA, chiede dati, scelte e file, si ferma per le conferme.',
    'Le mie macro: quelle scritte da te e quelle condivise dall\'amministratore. «Nuova macro» apre l\'editor, con l\'elenco delle operazioni, la guida del linguaggio e l\'assistente che ne scrive una bozza da una descrizione.',
    'Procedure: quelle già pronte, le stesse del pulsante «Procedure» di ogni pagina. Non si modificano: si duplicano e si cambia la copia.',
    'Esecuzioni: quelle avviate da te. Una procedura in sospeso si riprende da dove era.',
  ]);

  @override
  State<MacroPage> createState() => _MacroPageState();
}

class _MacroPageState extends State<MacroPage> with SingleTickerProviderStateMixin {
  TabController? _creato;
  TabController get _sotto => _creato ??= TabController(length: MacroPage.schede.length, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _creato?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSecondaria(schede: MacroPage.schede, controller: _sotto, guida: MacroPage.guida),
        Expanded(
          child: TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: const [
            _ElencoProcedure(predefinite: false),
            _ElencoProcedure(predefinite: true),
            _Esecuzioni(),
          ]),
        ),
      ]);
}

/// Testo di partenza di una macro nuova.
const macroNuova = '''procedura mia.nuova_macro
titolo "Nuova macro"
descrizione "Che cosa fa, in una frase."
pagine strumenti.macro
permesso usa
durata 2

chiedi nome testo "Come ti chiami?" obbligatorio
mostra "Ciao {{nome}}."
''';

/// Le macro proprie e condivise, o le procedure predefinite, divise per voce del menu.
class _ElencoProcedure extends StatefulWidget {
  const _ElencoProcedure({required this.predefinite});

  final bool predefinite;

  @override
  State<_ElencoProcedure> createState() => _ElencoProcedureState();
}

class _ElencoProcedureState extends State<_ElencoProcedure> {
  late Future<List<ProceduraGuidata>> _dati = _leggi();
  final _cerca = TextEditingController();

  bool get _admin => utenteDi(context)?.isAdmin ?? false;

  Future<List<ProceduraGuidata>> _leggi() async {
    final r = await apiDi(context).get('$apiMacro/procedure');
    final tutte = [for (final p in (r is Map ? r['procedure'] : r) as List? ?? const []) ProceduraGuidata.daJson(p as Map<String, dynamic>)];
    return [for (final p in tutte) if (p.predefinita == widget.predefinite) p];
  }

  void _ricarica() {
    if (!mounted) return;
    Procedure.di(context)?.dimentica();
    setState(() {
      _dati = _leggi();
    });
  }

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Future<ProceduraGuidata> _conSorgente(ProceduraGuidata p) async =>
      ProceduraGuidata.daJson(await apiDi(context).get('$apiMacro/procedure/${Uri.encodeComponent(p.codice)}') as Map<String, dynamic>);

  /// Apre l'editor: macro nuova ([sorgente]), da modificare o, se predefinita, da leggere.
  Future<void> _editor({ProceduraGuidata? procedura, String? sorgente, bool soloLettura = false}) async {
    // il riquadro e il registro delle pagine stanno sopra il navigatore della voce: l'editor li ritrova da sé
    final salvata = await Navigator.of(context).push<bool>(MaterialPageRoute(
      builder: (_) => EditorMacro(codice: sorgente == null ? procedura?.codice : null, sorgente: sorgente ?? procedura?.sorgente ?? '', condivisa: sorgente == null && procedura?.origine == 'condivisa', soloLettura: soloLettura),
    ));
    if (salvata ?? false) _ricarica();
  }

  Future<void> _prova(Future<void> Function() azione) async {
    try {
      await azione();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _apri(ProceduraGuidata p) => _prova(() async {
        final letta = await _conSorgente(p);
        await _editor(procedura: letta, soloLettura: letta.origine != 'mia' && !(_admin && letta.origine == 'condivisa'));
      });

  Future<void> _duplica(ProceduraGuidata p) => _prova(() async {
        final letta = await _conSorgente(p);
        await _editor(sorgente: copiaDi(letta.sorgente ?? '', p.codice));
      });

  Future<void> _condividi(ProceduraGuidata p) => _prova(() async {
        final condivisa = p.origine != 'condivisa';
        if (!await conferma(
            context,
            condivisa ? 'Condividere la macro?' : 'Togliere la condivisione?',
            condivisa
                ? '«${p.titolo}» comparirà a tutti gli utenti dell\'ente nelle pagine a cui è collegata. Ognuno la esegue con i propri permessi.'
                : '«${p.titolo}» resterà solo a chi l\'ha scritta.')) {
          return;
        }
        if (!mounted) return;
        final letta = await _conSorgente(p);
        if (!mounted) return;
        await apiDi(context).put('$apiMacro/procedure/${Uri.encodeComponent(p.codice)}', {'sorgente': letta.sorgente ?? '', 'condivisa': condivisa});
        _ricarica();
      });

  Future<void> _elimina(ProceduraGuidata p) => _prova(() async {
        if (!await conferma(context, 'Eliminare la macro?', '«${p.titolo}» non si potrà recuperare. Le esecuzioni già fatte restano.') || !mounted) return;
        await apiDi(context).delete('$apiMacro/procedure/${Uri.encodeComponent(p.codice)}');
        _ricarica();
      });

  Widget _riga(ProceduraGuidata p) {
    final modificabile = p.origine == 'mia' || (_admin && p.origine == 'condivisa');
    final procedure = Procedure.di(context);
    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      child: ListTile(
        title: Text(p.titolo),
        subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (p.descrizione.isNotEmpty) Text(p.descrizione),
          Text([p.codice, if (p.pagine.isNotEmpty) p.pagine.map(PaginaAperta.nomeDi).join(', ')].join(' · '), style: Theme.of(context).textTheme.labelSmall),
          const SizedBox(height: 4),
          SegniProcedura(p),
        ]),
        onTap: () => _apri(p),
        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
          IconButton(
            tooltip: p.eseguibile ? 'Avvia' : (p.motivo ?? 'Non la puoi eseguire'),
            icon: const Icon(Icons.play_arrow),
            onPressed: p.eseguibile && procedure != null ? () => procedure.avvia(apiDi(context), codice: p.codice) : null,
          ),
          PopupMenuButton<VoidCallback>(
            tooltip: 'Altre azioni',
            onSelected: (f) => f(),
            itemBuilder: (_) => [
              for (final (testo, azione, attiva) in <(String, VoidCallback, bool)>[
                (modificabile ? 'Modifica' : 'Leggi il testo', () => _apri(p), true),
                ('Duplica', () => _duplica(p), !soloConsultazione(context)),
                if (_admin && !p.predefinita) (p.origine == 'condivisa' ? 'Togli la condivisione' : 'Condividi con l\'ente', () => _condividi(p), true),
                if (!p.predefinita) ('Elimina', () => _elimina(p), modificabile),
              ])
                PopupMenuItem(value: azione, enabled: attiva, child: Text(testo)),
            ],
          ),
        ]),
      ),
    );
  }

  Widget _scarica(List<ProceduraGuidata> elenco) => ScaricaTabella(
        titolo: widget.predefinite ? 'Procedure guidate' : 'Le mie macro',
        intestazioni: const ['Codice', 'Titolo', 'Descrizione', 'Pagine', 'Durata (minuti)', 'Origine'],
        attivo: elenco.isNotEmpty,
        righe: () => [
          for (final p in elenco) [p.codice, p.titolo, p.descrizione, p.pagine.map(PaginaAperta.nomeDi).join(', '), p.durata, p.origine],
        ],
      );

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Caricamento<List<ProceduraGuidata>>(
      future: _dati,
      riprova: _ricarica,
      builder: (context, tutte) {
        final cercato = _cerca.text.trim();
        final elenco = [for (final p in tutte) if (cercato.isEmpty || p.contiene(cercato)) p];
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
            child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              SizedBox(
                width: 300,
                child: TextField(
                  controller: _cerca,
                  onChanged: (_) => setState(() {}),
                  decoration: const InputDecoration(hintText: 'Cerca', prefixIcon: Icon(Icons.search, size: 20), border: OutlineInputBorder(), isDense: true),
                ),
              ),
              if (!widget.predefinite)
                AzioneModifica(
                  child: FilledButton.icon(icon: const Icon(Icons.add), label: const Text('Nuova macro'), onPressed: () => _editor(sorgente: macroNuova)),
                ),
              _scarica(elenco),
            ]),
          ),
          Expanded(
            child: elenco.isEmpty
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(24),
                      child: Text(
                        cercato.isNotEmpty
                            ? 'Nessuna procedura trovata'
                            : widget.predefinite
                                ? 'Nessuna procedura pronta.'
                                : 'Non hai ancora macro. Creane una con «Nuova macro», o duplica una procedura pronta dalla scheda «Procedure».',
                        textAlign: TextAlign.center,
                      ),
                    ),
                  )
                : ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 16), children: [
                    if (!widget.predefinite)
                      for (final p in elenco) _riga(p)
                    else
                      for (final (voce, sue) in _perVoce(elenco)) ...[
                        ExpansionTile(
                          key: PageStorageKey('$voce ${cercato.isEmpty}'),
                          initiallyExpanded: cercato.isNotEmpty,
                          shape: const Border(),
                          title: Text(voce, style: tema.textTheme.titleSmall),
                          subtitle: Text(sue.length == 1 ? '1 procedura' : '${sue.length} procedure'),
                          children: [for (final p in sue) _riga(p)],
                        ),
                      ],
                  ]),
          ),
        ]);
      },
    );
  }

  /// Le procedure per voce principale, nell'ordine del menu (quella della prima pagina di ognuna).
  static List<(String, List<ProceduraGuidata>)> _perVoce(List<ProceduraGuidata> elenco) {
    final gruppi = <String, List<ProceduraGuidata>>{};
    for (final p in elenco) {
      final chiave = (p.pagine.firstOrNull ?? '').split('#').first.split('.').first;
      (gruppi[chiave] ??= []).add(p);
    }
    return [
      for (final v in vociMenu)
        if (v.isPrincipale)
          if (gruppi.remove(v.chiave) case final sue?) (v.etichetta, sue),
      if (gruppi.isNotEmpty) ('Altre', [for (final g in gruppi.values) ...g]),
    ];
  }
}

/// Il testo [sorgente] con un codice nuovo, per duplicarla: `mia.<codice>` e il titolo «… (copia)».
String copiaDi(String sorgente, String codice) => sorgente
    .replaceFirst(RegExp(r'^\s*procedura\s+\S+', multiLine: true, caseSensitive: false),
        'procedura mia.${codice.replaceFirst(RegExp(r'^mia\.'), '').replaceAll('.', '_')}${codice.startsWith('mia.') ? '_copia' : ''}')
    .replaceFirstMapped(RegExp(r'^(\s*titolo\s+")((?:[^"\\]|\\.)*)"', multiLine: true, caseSensitive: false), (m) => '${m[1]}${m[2]} (copia)"');

/// Le esecuzioni dell'utente, dalla più recente.
class _Esecuzioni extends StatefulWidget {
  const _Esecuzioni();

  @override
  State<_Esecuzioni> createState() => _EsecuzioniState();
}

class _EsecuzioniState extends State<_Esecuzioni> {
  late Future<List<EsecuzioneMacro>> _dati = _leggi();
  StatoProcedure? _procedure;
  String? _statoVisto;

  Future<List<EsecuzioneMacro>> _leggi() async {
    final r = await apiDi(context).get('$apiMacro/esecuzioni');
    return [for (final e in (r is Map ? r['esecuzioni'] : r) as List? ?? const []) EsecuzioneMacro.daJson(e as Map<String, dynamic>)];
  }

  void _ricarica() {
    if (!mounted) return;
    setState(() {
      _dati = _leggi();
    });
  }

  @override
  void initState() {
    super.initState();
    _procedure = Procedure.di(context)?..addListener(_suEsecuzione);
  }

  @override
  void dispose() {
    _procedure?.removeListener(_suEsecuzione);
    super.dispose();
  }

  /// L'esecuzione nel riquadro cambia stato: l'elenco si aggiorna.
  void _suEsecuzione() {
    final e = _procedure?.esecuzione;
    if (_procedure!.lavora) return;
    final ora = e == null ? null : '${e.id} ${e.stato}';
    if (ora == _statoVisto) return;
    _statoVisto = ora;
    if (ora != null) _ricarica();
  }

  Future<void> _annulla(EsecuzioneMacro e) async {
    if (!await conferma(context, 'Annullare la procedura?', '«${e.titolo}»: quello che ha già fatto resta.') || !mounted) return;
    try {
      await apiDi(context).post('$apiMacro/esecuzioni/${e.id}/annulla');
      _ricarica();
    } on ApiException catch (x) {
      if (mounted) mostraErrore(context, x);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Caricamento<List<EsecuzioneMacro>>(
      future: _dati,
      riprova: _ricarica,
      builder: (context, elenco) => ListView(padding: const EdgeInsets.all(16), children: [
        Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('Quelle concluse si cancellano dopo 90 giorni, i file dopo 7.', style: tema.textTheme.bodySmall),
          IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh, size: 20), onPressed: _ricarica),
          ScaricaTabella(
            titolo: 'Esecuzioni delle procedure',
            intestazioni: const ['Procedura', 'Codice', 'Stato', 'Avviata', 'Aggiornata', 'Errore'],
            attivo: elenco.isNotEmpty,
            righe: () => [for (final e in elenco) [e.titolo, e.codice, e.etichettaStato, e.creataIl, e.aggiornataIl, e.errore]],
          ),
        ]),
        const SizedBox(height: 8),
        if (elenco.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Text('Non hai ancora eseguito procedure.', textAlign: TextAlign.center)),
        for (final e in elenco)
          Card(
            margin: const EdgeInsets.only(bottom: 8),
            child: ListTile(
              leading: Icon(
                switch (e.stato) {
                  'conclusa' => Icons.check_circle_outline,
                  'errore' => Icons.error_outline,
                  'annullata' => Icons.cancel_outlined,
                  'da_verificare' => Icons.warning_amber_rounded,
                  _ => Icons.pause_circle_outline,
                },
                color: switch (e.stato) {
                  'conclusa' => Colors.green.shade700,
                  'errore' || 'da_verificare' => tema.colorScheme.error,
                  'annullata' => tema.colorScheme.onSurfaceVariant,
                  _ => tema.colorScheme.primary,
                },
              ),
              title: Text(e.titolo),
              subtitle: Text([
                e.etichettaStato,
                if (e.creataIl != null) 'avviata ${dataOra(e.creataIl)}',
                if (e.aggiornataIl != null) 'ultimo passo ${dataOra(e.aggiornataIl)}',
                ?e.errore,
              ].join(' · ')),
              onTap: _procedure == null ? null : () => _procedure!.riprendi(apiDi(context), e.id),
              trailing: _procedure == null
                  ? null
                  : Row(mainAxisSize: MainAxisSize.min, children: [
                      TextButton(onPressed: () => _procedure!.riprendi(apiDi(context), e.id), child: Text(e.sospesa ? 'Riprendi' : 'Vedi')),
                      if (e.sospesa) IconButton(tooltip: 'Annulla la procedura', icon: const Icon(Icons.close, size: 20), onPressed: () => _annulla(e)),
                    ]),
            ),
          ),
      ]),
    );
  }
}
