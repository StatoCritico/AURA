import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../../api/api_client.dart' show ApiException;
import '../../stato/auth_state.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../pagina_aperta.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import '../trasparenza/browser.dart' show scaricaBytes;
import 'modelli.dart';
import 'pulsante_procedure.dart';
import 'richiesta_macro.dart';
import 'stato_procedure.dart';

/// Il riquadro delle procedure guidate: le procedure della pagina aperta (e quelle in sospeso), oppure l'esecuzione in corso.
class PannelloProcedure extends StatefulWidget {
  const PannelloProcedure({super.key, required this.stato, required this.utente, this.telefono = false, this.scegliFile = scegliFiles});

  final StatoProcedure stato;
  final Utente utente;

  /// Sul telefono il riquadro copre la pagina: serve un pulsante per vederla.
  final bool telefono;

  /// Scelta dei file dal computer (sostituibile nei test).
  final Future<List<FileScelto>> Function(List<String> estensioni) scegliFile;

  @override
  State<PannelloProcedure> createState() => _PannelloProcedureState();
}

class _PannelloProcedureState extends State<PannelloProcedure> {
  final _cerca = TextEditingController();
  final _scorrimento = ScrollController();

  /// Aprendo il riquadro il fuoco passa qui: Esc lo chiude e le caselle si riempiono subito.
  final _fuoco = FocusScopeNode();
  Future<List<({String chiave, List<ProceduraGuidata> procedure})>>? _diPagina;
  PaginaAperta? _pagina;
  List<EsecuzioneMacro> _sospese = const [];
  bool _sospeseLette = false;
  int _visti = 0;
  bool _inFondoOra = true;
  double _altezzaVista = 0;
  Object? _richiestaVista;

  StatoProcedure get _s => widget.stato;

  @override
  void initState() {
    super.initState();
    _s.addListener(_aggiornato);
    _s.pagina.addListener(_cambiaPagina);
    _cambiaPagina();
    if (_s.esecuzione == null) _leggiSospese();
    _inFondo();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && !_fuoco.hasFocus) _fuoco.requestFocus();
    });
  }

  @override
  void dispose() {
    _s.removeListener(_aggiornato);
    _s.pagina.removeListener(_cambiaPagina);
    _cerca.dispose();
    _scorrimento.dispose();
    _fuoco.dispose();
    super.dispose();
  }

  void _cambiaPagina() {
    if (!mounted || _pagina == _s.pagina.aperta) return;
    setState(() {
      _pagina = _s.pagina.aperta;
      _diPagina = null; // si legge quando l'elenco si vede
    });
  }

  void _aggiornato() {
    if (!mounted) return;
    setState(() {});
    final e = _s.esecuzione;
    if (e == null) {
      _visti = 0;
      if (!_s.lavora && !_sospeseLette) _leggiSospese();
      return;
    }
    _sospeseLette = false;
    if (e.eventi.length != _visti || e.richiesta?.id != _richiestaVista) _inFondo();
    _visti = e.eventi.length;
    _richiestaVista = e.richiesta?.id;
  }

  Future<void> _leggiSospese() async {
    _sospeseLette = true;
    try {
      final tutte = await _s.esecuzioni(apiDi(context));
      if (mounted) setState(() => _sospese = [for (final e in tutte) if (e.sospesa) e]);
    } catch (_) {
      // l'elenco delle procedure dirà l'errore; le sospese si vedono anche in Strumenti → Macro
    }
  }

  void _inFondo() => WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted || !_scorrimento.hasClients) return;
        _scorrimento.jumpTo(_scorrimento.position.maxScrollExtent);
        _inFondoOra = true;
      });

  void _avvia(String codice, [Map<String, dynamic> valori = const {}]) => _s.avvia(apiDi(context), codice: codice, valori: valori);

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final colori = tema.colorScheme;
    final e = _s.esecuzione;
    final conElenco = e == null && _s.scelta == null && !_s.lavora;
    // PointerInterceptor: sotto possono esserci la mappa o l'editor (iframe), che altrimenti riceverebbero i clic
    return PointerInterceptor(
      child: PermessoScheda.voce(
        context,
        _s.pagina.aperta.voce,
        child: CallbackShortcuts(
          bindings: {const SingleActivator(LogicalKeyboardKey.escape): _s.chiudi},
          child: FocusScope(
            node: _fuoco,
            child: Material(
              elevation: 8,
              color: colori.surface,
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Container(
                  color: colori.surfaceContainerLow,
                  padding: EdgeInsets.fromLTRB(conElenco ? 14 : 4, 2, 4, 2),
                  child: Row(children: [
                    if (conElenco)
                      Icon(PulsanteProcedure.icona, size: 22, color: colori.primary)
                    else
                      IconButton(
                        tooltip: e != null && e.sospesa ? 'Torna all\'elenco: la procedura resta in sospeso' : 'Torna all\'elenco',
                        icon: const Icon(Icons.arrow_back, size: 20),
                        onPressed: _s.lascia,
                      ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Semantics(
                        header: true,
                        child: Text(e?.titolo ?? _s.scelta?.titolo ?? PulsanteProcedure.testo, style: tema.textTheme.titleMedium, maxLines: 2, overflow: TextOverflow.ellipsis),
                      ),
                    ),
                    IconButton(tooltip: 'Chiudi le procedure', icon: const Icon(Icons.close, size: 20), onPressed: _s.chiudi),
                  ]),
                ),
                if (e != null && !e.finita)
                  LinearProgressIndicator(value: _s.lavora ? _s.avanzamento : (_s.avanzamento ?? 0), semanticsLabel: 'Avanzamento della procedura', minHeight: 3)
                else
                  const Divider(height: 1),
                Expanded(
                  child: e != null
                      ? _esecuzione(e, tema)
                      : _s.lavora
                          ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Avvio in corso'))
                          : _s.scelta != null
                              ? _Avvio(key: ValueKey(_s.scelta), stato: _s, proposta: _s.scelta!, onAvvia: _avvia)
                              : _elenco(tema),
                ),
              ]),
            ),
          ),
        ),
      ),
    );
  }

  // --- elenco ---------------------------------------------------------------------------------------------

  Widget _elenco(ThemeData tema) {
    final api = apiDi(context);
    final cercato = _cerca.text.trim();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
        child: TextField(
          controller: _cerca,
          onChanged: (_) => setState(() {}),
          decoration: InputDecoration(
            hintText: 'Cerca fra tutte le procedure',
            prefixIcon: const Icon(Icons.search, size: 20),
            suffixIcon: cercato.isEmpty
                ? null
                : IconButton(tooltip: 'Togli la ricerca', icon: const Icon(Icons.close, size: 18), onPressed: () => setState(_cerca.clear)),
            border: const OutlineInputBorder(),
            isDense: true,
          ),
        ),
      ),
      if (_s.errore case final x?)
        Padding(padding: const EdgeInsets.fromLTRB(12, 4, 12, 4), child: Text(x, style: TextStyle(color: tema.colorScheme.error))),
      Expanded(
        child: cercato.isNotEmpty
            ? _attendi(_s.procedure(api), (tutte) {
                final trovate = [for (final p in tutte) if (p.contiene(cercato)) p];
                return [
                  _sezione(trovate.isEmpty ? 'Nessuna procedura trovata' : 'Trovate ${trovate.length}', tema),
                  for (final p in trovate) _tessera(p, conPagina: true),
                ];
              })
            : _attendi(
                _diPagina ??= _s.diPagina(api, _s.pagina.aperta),
                (gruppi) => [
                  if (_sospese.isNotEmpty) ...[
                    _sezione('In sospeso', tema),
                    for (final e in _sospese) _sospesa(e, tema),
                  ],
                  if (gruppi.isEmpty)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 16),
                      child: Text('Nessuna procedura per questa pagina. Cercane una fra tutte, o scrivila in Strumenti → Macro.', style: tema.textTheme.bodyMedium),
                    ),
                  for (final g in gruppi) ...[
                    _sezione(g.chiave == _s.pagina.aperta.chiave ? 'In questa pagina: ${_s.pagina.aperta.nome}' : 'In ${PaginaAperta.nomeDi(g.chiave)}', tema),
                    for (final p in g.procedure) _tessera(p),
                  ],
                ],
              ),
      ),
    ]);
  }

  Widget _attendi<T>(Future<T> dati, List<Widget> Function(T) contenuto) => FutureBuilder<T>(
        key: ValueKey(dati),
        future: dati,
        builder: (context, snap) {
          if (snap.hasError) {
            final e = snap.error;
            return Center(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  Text(e is ApiException ? e.messaggio : 'AURA non risponde: controlla la connessione e riprova', textAlign: TextAlign.center),
                  TextButton.icon(onPressed: () => setState(() => _diPagina = null), icon: const Icon(Icons.refresh), label: const Text('Riprova')),
                ]),
              ),
            );
          }
          if (!snap.hasData) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
          return ListView(padding: const EdgeInsets.fromLTRB(12, 0, 12, 12), children: contenuto(snap.data as T));
        },
      );

  Widget _sezione(String testo, ThemeData tema) => Padding(
        padding: const EdgeInsets.only(top: 10, bottom: 6),
        child: Semantics(header: true, child: Text(testo, style: tema.textTheme.labelLarge?.copyWith(color: tema.colorScheme.onSurfaceVariant))),
      );

  Widget _tessera(ProceduraGuidata p, {bool conPagina = false}) => TesseraProcedura(
        procedura: p,
        dove: conPagina && p.pagine.isNotEmpty ? PaginaAperta.nomeDi(p.pagine.first) : null,
        onApri: () => _s.proponi(ProceduraProposta(p.codice, titolo: p.titolo, descrizione: p.descrizione)),
        onAvvia: () => _avvia(p.codice),
      );

  Widget _sospesa(EsecuzioneMacro e, ThemeData tema) => Card(
        margin: const EdgeInsets.only(bottom: 8),
        color: tema.colorScheme.secondaryContainer,
        child: ListTile(
          dense: true,
          contentPadding: const EdgeInsets.only(left: 12, right: 4),
          title: Text(e.titolo),
          subtitle: Text('${e.etichettaStato}${e.aggiornataIl == null ? '' : ' · ${dataOra(e.aggiornataIl)}'}'),
          onTap: () => _s.riprendi(apiDi(context), e.id),
          trailing: Row(mainAxisSize: MainAxisSize.min, children: [
            TextButton(onPressed: () => _s.riprendi(apiDi(context), e.id), child: const Text('Riprendi')),
            IconButton(
              tooltip: 'Annulla la procedura in sospeso',
              icon: const Icon(Icons.close, size: 18),
              onPressed: () async {
                if (!await conferma(context, 'Annullare la procedura?', '«${e.titolo}»: quello che ha già fatto resta.') || !mounted) return;
                try {
                  await _s.annulla(apiDi(context), e.id);
                  await _leggiSospese();
                } catch (x) {
                  if (mounted) mostraErrore(context, x);
                }
              },
            ),
          ]),
        ),
      );

  // --- esecuzione --------------------------------------------------------------------------------------------

  Widget _esecuzione(EsecuzioneMacro e, ThemeData tema) {
    final api = apiDi(context);
    final colori = tema.colorScheme;
    final ultimo = e.eventi.lastOrNull;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Expanded(
        // si resta in fondo anche quando la domanda cresce (un file scelto, un errore); non è un ListView: serve l'altezza vera
        child: NotificationListener<ScrollMetricsNotification>(
          onNotification: (n) {
            if (n.depth == 0) {
              final cresciuta = n.metrics.maxScrollExtent > _altezzaVista;
              if (cresciuta && _inFondoOra) _inFondo();
              _altezzaVista = n.metrics.maxScrollExtent;
            }
            return false;
          },
          child: NotificationListener<ScrollUpdateNotification>(
            onNotification: (n) {
              if (n.depth == 0) _inFondoOra = n.metrics.pixels >= n.metrics.maxScrollExtent - 24;
              return false;
            },
            child: SingleChildScrollView(controller: _scorrimento, padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          for (final v in e.eventi) _evento(v, e, tema),
          if (_s.lavora)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Row(children: [
                const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
                const SizedBox(width: 10),
                Expanded(child: Semantics(liveRegion: true, child: Text('Sto lavorando…', style: tema.textTheme.bodySmall))),
              ]),
            ),
          if (e.richiesta case final r? when !e.finita && e.stato != 'da_verificare')
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: ModuloRichiesta(
                key: ValueKey('${e.id} ${r.id}'),
                richiesta: r,
                attiva: !_s.lavora,
                scegli: widget.scegliFile,
                carica: (f) => _s.carica(api, f),
                onVediPagina: widget.telefono ? _s.chiudi : null,
                onRisposta: (v) => _s.rispondi(api, v),
              ),
            ),
          if (e.stato == 'da_verificare' && !_s.lavora) _daVerificare(e, tema),
          if (e.stato == 'errore' && !_s.lavora) _nonRiuscita(e, tema),
          if (_s.errore case final x?)
            _riquadro(colori.errorContainer, [
              Text(x),
              if (_s.interrotta || e.richiesta == null) TextButton(onPressed: () => _s.riallinea(api), child: const Text('Riprova')),
            ]),
          if (e.stato == 'conclusa' && ultimo?.tipo != 'fine') _esito('Procedura conclusa', Icons.check_circle, Colors.green.shade700, tema),
          if (e.stato == 'annullata' && ultimo?.tipo != 'fine') _esito('Procedura annullata: quello che era già stato fatto resta.', Icons.cancel_outlined, colori.onSurfaceVariant, tema),
          if (_s.daAggiornare)
            _riquadro(colori.secondaryContainer, [
              const Text('La pagina aperta non è ancora aggiornata: hai un dettaglio aperto o modifiche non salvate.'),
              TextButton(onPressed: _s.aggiornaPagina, child: const Text('Aggiorna la pagina')),
            ]),
            ])),
          ),
        ),
      ),
      const Divider(height: 1),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 6, 8, 6),
        child: Wrap(alignment: WrapAlignment.spaceBetween, crossAxisAlignment: WrapCrossAlignment.center, spacing: 8, runSpacing: 4, children: [
          Text(
              e.finita || e.istruzioni <= 0 ? e.etichettaStato : '${e.etichettaStato} · passo ${e.istruzione.clamp(1, e.istruzioni)} di ${e.istruzioni}',
              style: tema.textTheme.bodySmall,
          ),
          if (e.finita)
            Wrap(spacing: 4, runSpacing: 4, children: [
              if (e.codice != null && e.stato != 'errore') TextButton(onPressed: () => _avvia(e.codice!), child: const Text('Esegui di nuovo')),
              FilledButton.tonal(onPressed: _s.lascia, child: const Text('Altre procedure')),
            ])
          else
            TextButton(
              onPressed: () async {
                if (await conferma(context, 'Annullare la procedura?', 'Quello che ha già fatto resta.') && mounted) await _s.annulla(api);
              },
              child: const Text('Annulla la procedura'),
            ),
        ]),
      ),
    ]);
  }

  Widget _daVerificare(EsecuzioneMacro e, ThemeData tema) {
    final api = apiDi(context);
    final ultima = e.eventi.where((v) => v.tipo == 'operazione').lastOrNull?.testo;
    final testoVerifica = switch (e.richiesta?.testo) { final t? when t.isNotEmpty => t, _ => e.errore };
    return _riquadro(tema.colorScheme.errorContainer, [
      Text('Da verificare', style: tema.textTheme.titleSmall),
      const SizedBox(height: 4),
      Text(testoVerifica ??
          'La procedura si è interrotta mentre scriveva${ultima == null || ultima.isEmpty ? '' : ' («$ultima»)'} e non so se l\'operazione è riuscita. '
              'Controlla nella pagina: se manca scegli «Ripeti», se c\'è già scegli «Salta».'),
      for (final d in e.richiesta?.dettagli ?? const <String>[]) Text('• $d', style: tema.textTheme.bodySmall),
      const SizedBox(height: 8),
      Wrap(spacing: 8, children: [
        OutlinedButton(onPressed: () => _s.rispondi(api, 'ripeti'), child: const Text('Ripeti')),
        OutlinedButton(onPressed: () => _s.rispondi(api, 'salta'), child: const Text('Salta')),
        if (widget.telefono) TextButton(onPressed: _s.chiudi, child: const Text('Vedi la pagina')),
      ]),
    ]);
  }

  Widget _nonRiuscita(EsecuzioneMacro e, ThemeData tema) {
    final api = apiDi(context);
    return _riquadro(tema.colorScheme.errorContainer, [
      Text('La procedura si è fermata', style: tema.textTheme.titleSmall),
      const SizedBox(height: 4),
      SelectableText(e.errore ?? 'Errore non descritto'),
      const SizedBox(height: 8),
      Wrap(spacing: 8, children: [
        FilledButton.tonal(onPressed: () => _s.rispondi(api, 'riprova'), child: const Text('Riprova')),
        if (e.codice != null) TextButton(onPressed: () => _avvia(e.codice!), child: const Text('Ricomincia da capo')),
      ]),
    ]);
  }

  Widget _riquadro(Color colore, List<Widget> figli) => Semantics(
        liveRegion: true,
        container: true,
        child: Container(
          margin: const EdgeInsets.only(top: 10),
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(color: colore, borderRadius: BorderRadius.circular(10)),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: figli),
        ),
      );

  Widget _esito(String testo, IconData icona, Color colore, ThemeData tema) => Padding(
        padding: const EdgeInsets.only(top: 10),
        child: Semantics(liveRegion: true, child: _conIcona(icona, colore, Text(testo, style: tema.textTheme.titleSmall))),
      );

  Widget _conIcona(IconData icona, Color colore, Widget testo) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(icona, size: 18, color: colore),
          const SizedBox(width: 8),
          Expanded(child: testo),
        ]),
      );

  Widget _evento(EventoMacro v, EsecuzioneMacro e, ThemeData tema) {
    final colori = tema.colorScheme;
    final piccolo = tema.textTheme.bodySmall?.copyWith(color: colori.onSurfaceVariant);
    switch (v.tipo) {
      case 'messaggio':
        return _conIcona(Icons.chat_bubble_outline, colori.primary, SelectableText(v.testo));
      case 'avviso':
        return _conIcona(Icons.warning_amber_rounded, Colors.orange.shade800, SelectableText(v.testo));
      case 'apri':
        final chiave = '${v.dati['pagina']}';
        final mancante = _s.paginaMancante.contains(chiave);
        return _conIcona(
          mancante ? Icons.warning_amber_rounded : Icons.open_in_new,
          mancante ? Colors.orange.shade800 : colori.onSurfaceVariant,
          InkWell(
            onTap: () {
              if (widget.telefono) _s.chiudi();
              _s.suApri?.call(chiave);
            },
            child: Text(
              mancante ? '${PaginaAperta.nomeDi(chiave)}: la pagina non si è aperta, forse il tuo gruppo non la vede' : 'Pagina: ${PaginaAperta.nomeDi(chiave)}',
              style: piccolo?.copyWith(decoration: TextDecoration.underline),
            ),
          ),
        );
      case 'operazione':
        final ok = v.dati['esito'] != 'errore';
        return _conIcona(
          ok ? Icons.check : Icons.error_outline,
          ok ? Colors.green.shade700 : colori.error,
          Text(v.testo, style: ok ? piccolo : tema.textTheme.bodySmall?.copyWith(color: colori.error)),
        );
      case 'risposta':
        return _conIcona(Icons.reply, colori.onSurfaceVariant, Text.rich(TextSpan(style: piccolo, children: [
          TextSpan(text: '${'${v.dati['etichetta'] ?? 'Risposta'}'.replaceFirst(RegExp(r'[:.]\s*$'), '')}${'${v.dati['etichetta']}'.endsWith('?') ? '' : ':'} '),
          TextSpan(text: RegExp(r'^-?\d+\.\d+$').hasMatch(v.testo) ? v.testo.replaceAll('.', ',') : v.testo, style: const TextStyle(fontWeight: FontWeight.w600)),
        ])));
      case 'tabella':
        return _tabella(v, tema);
      case 'file':
        return _file(v, e, tema);
      case 'fine':
        // finché si avanza un messaggio di fine può venire da una sottoprocedura
        final (icona, colore) = switch (e.stato) {
          'errore' => (Icons.error_outline, colori.error),
          'annullata' => (Icons.cancel_outlined, colori.onSurfaceVariant),
          _ => (Icons.check_circle, Colors.green.shade700),
        };
        return _esito(
            v.testo.isEmpty ? 'Procedura conclusa' : (e.stato == 'annullata' ? '${v.testo.replaceFirst(RegExp(r'\.$'), '')}: quello che era già stato fatto resta.' : v.testo), icona, colore, tema);
      case _:
        return v.testo.isEmpty ? const SizedBox.shrink() : _conIcona(Icons.circle_outlined, colori.onSurfaceVariant, Text(v.testo));
    }
  }

  static const _righeAVideo = 15;

  Widget _tabella(EventoMacro v, ThemeData tema) {
    final righe = v.righe;
    final colonne = v.colonne;
    final titolo = '${v.dati['titolo'] ?? ''}'.trim();
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 6),
      decoration: BoxDecoration(border: Border.all(color: tema.colorScheme.outlineVariant), borderRadius: BorderRadius.circular(8)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [
          const SizedBox(width: 10),
          Expanded(child: Text('${titolo.isEmpty ? 'Tabella' : titolo} (${righe.length})', style: tema.textTheme.titleSmall)),
          IconButton(
            tooltip: 'Vedi tutta la tabella',
            visualDensity: VisualDensity.compact,
            icon: const Icon(Icons.open_in_full, size: 18),
            onPressed: righe.isEmpty ? null : () => _tabellaIntera(titolo, colonne, righe),
          ),
          _scarica(titolo, colonne, righe),
        ]),
        if (righe.isEmpty)
          const Padding(padding: EdgeInsets.fromLTRB(10, 0, 10, 10), child: Text('Nessuna riga'))
        else
          _GrigliaTabella(colonne: colonne, righe: righe.take(_righeAVideo).toList()),
        if (righe.length > _righeAVideo)
          Padding(
            padding: const EdgeInsets.fromLTRB(10, 4, 10, 8),
            child: Text('Ce ne sono altre ${righe.length - _righeAVideo}: vedi tutta la tabella o scaricala.', style: tema.textTheme.bodySmall),
          ),
      ]),
    );
  }

  Widget _scarica(String titolo, Map<String, String> colonne, List<Map<String, dynamic>> righe) => ScaricaTabella.mappe(
        titolo: titolo.isEmpty ? 'Tabella' : titolo,
        elenco: righe,
        colonne: {for (final c in colonne.entries) c.key: (Map r) => campoDi(r, c.value)},
        voce: _s.pagina.aperta.voce,
        compatto: true,
      );

  Future<void> _tabellaIntera(String titolo, Map<String, String> colonne, List<Map<String, dynamic>> righe) => showDialog<void>(
        context: context,
        builder: (c) => PointerInterceptor(
          child: AlertDialog(
            title: Row(children: [Expanded(child: Text(titolo.isEmpty ? 'Tabella' : titolo)), _scarica(titolo, colonne, righe)]),
            content: SizedBox(width: 1100, height: 560, child: SingleChildScrollView(child: _GrigliaTabella(colonne: colonne, righe: righe))),
            actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
          ),
        ),
      );

  Widget _file(EventoMacro v, EsecuzioneMacro e, ThemeData tema) {
    final nome = '${v.dati['nome'] ?? 'file'}';
    final byte = v.dati['dimensione'];
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: OutlinedButton.icon(
        style: OutlinedButton.styleFrom(alignment: Alignment.centerLeft, padding: const EdgeInsets.all(10)),
        icon: const Icon(Icons.download_outlined),
        label: Text('Scarica $nome${byte is num ? ' (${dimensione(byte)})' : ''}'),
        onPressed: () async {
          try {
            scaricaBytes(await apiDi(context).getBytes('$apiMacro/esecuzioni/${e.id}/file/${v.dati['file']}'), nome);
          } catch (x) {
            if (mounted) mostraErrore(context, x);
          }
        },
      ),
    );
  }
}

/// «2026-12-26T10:15:00» → «26/12/2026 10:15».
String dataOra(String? iso) {
  final d = iso == null ? null : DateTime.tryParse(iso)?.toLocal();
  if (d == null) return formatData(iso);
  return '${formatData(isoData(d))} ${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';
}

String dimensione(num byte) => byte < 1024
    ? '$byte byte'
    : byte < 1024 * 1024
        ? '${(byte / 1024).round()} kB'
        : '${(byte / 1024 / 1024).toStringAsFixed(1).replaceAll('.', ',')} MB';

/// Il campo di una riga, anche dentro un oggetto («sede.codice»).
Object? campoDi(Map riga, String campo) {
  if (riga.containsKey(campo)) return riga[campo];
  Object? v = riga;
  for (final p in campo.split('.')) {
    v = v is Map ? v[p] : null;
  }
  return v;
}

/// Le righe di una tabella della macro, con le date all'italiana e i numeri allineati a destra.
class _GrigliaTabella extends StatelessWidget {
  const _GrigliaTabella({required this.colonne, required this.righe});

  final Map<String, String> colonne;
  final List<Map<String, dynamic>> righe;

  static String _testo(Object? v) => switch (v) {
        null => '',
        true => 'sì',
        false => 'no',
        final num n => numeroItaliano(n),
        final String s when RegExp(r'^\d{4}-\d{2}-\d{2}($|T)').hasMatch(s) => s.length > 10 && !s.contains('T00:00:00') ? dataOra(s) : formatData(s),
        final List l => l.map(_testo).join(', '),
        _ => '$v',
      };

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: DataTable(
        headingRowHeight: 32,
        dataRowMinHeight: 28,
        dataRowMaxHeight: 36,
        columnSpacing: 16,
        horizontalMargin: 10,
        headingTextStyle: tema.textTheme.bodySmall?.copyWith(fontWeight: FontWeight.w700),
        dataTextStyle: tema.textTheme.bodySmall,
        columns: [for (final t in colonne.keys) DataColumn(label: Text(t))],
        rows: [
          for (final r in righe)
            DataRow(cells: [
              for (final c in colonne.values)
                DataCell(ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 260),
                  child: Text(_testo(campoDi(r, c)), maxLines: 2, overflow: TextOverflow.ellipsis),
                )),
            ]),
        ],
      ),
    );
  }
}

/// Una procedura dell'elenco: titolo, descrizione, durata e se chiede conferme o passi da fare a mano.
class TesseraProcedura extends StatelessWidget {
  const TesseraProcedura({super.key, required this.procedura, required this.onAvvia, this.onApri, this.dove, this.azioni = const []});

  final ProceduraGuidata procedura;
  final VoidCallback onAvvia;
  final VoidCallback? onApri;

  /// La pagina della procedura, se non è quella aperta.
  final String? dove;
  final List<Widget> azioni;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final p = procedura;
    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: onApri,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 6, 8),
          child: Row(children: [
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(p.titolo, style: tema.textTheme.titleSmall),
                if (p.descrizione.isNotEmpty) Text(p.descrizione, style: tema.textTheme.bodySmall),
                if (dove != null) Text(dove!, style: tema.textTheme.labelSmall?.copyWith(color: tema.colorScheme.primary)),
                const SizedBox(height: 4),
                SegniProcedura(p),
              ]),
            ),
            ...azioni,
            IconButton.filledTonal(
              tooltip: p.eseguibile ? 'Avvia: ${p.titolo}' : (p.motivo ?? 'Non la puoi eseguire'),
              icon: const Icon(Icons.play_arrow),
              onPressed: p.eseguibile ? onAvvia : null,
            ),
          ]),
        ),
      ),
    );
  }
}

/// Durata, conferme, passi a mano, macro propria o condivisa.
class SegniProcedura extends StatelessWidget {
  const SegniProcedura(this.procedura, {super.key});

  final ProceduraGuidata procedura;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final p = procedura;
    Widget segno(IconData icona, String testo, String spiegazione, [Color? colore]) => Tooltip(
          message: spiegazione,
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            Icon(icona, size: 14, color: colore ?? tema.colorScheme.onSurfaceVariant),
            const SizedBox(width: 3),
            Text(testo, style: tema.textTheme.labelSmall?.copyWith(color: colore ?? tema.colorScheme.onSurfaceVariant)),
          ]),
        );
    return Wrap(spacing: 10, runSpacing: 2, children: [
      if (p.durata != null) segno(Icons.schedule, '${p.durata} min', 'Durata indicativa'),
      if (p.conferme > 0) segno(Icons.warning_amber_rounded, 'chiede conferma', 'Elimina, invia, pubblica o sostituisce qualcosa: prima chiede conferma', tema.colorScheme.error),
      if (p.aMano > 0) segno(Icons.pan_tool_alt_outlined, 'passi a mano', 'Alcuni passi li fai tu nella pagina: la procedura ti ci porta e ti dice come'),
      if (p.permesso == 'mostra') segno(Icons.visibility_outlined, 'sola lettura', 'Non modifica nulla'),
      if (p.origine == 'mia') segno(Icons.person_outline, 'mia', 'Una tua macro (Strumenti → Macro)'),
      if (p.origine == 'condivisa') segno(Icons.group_outlined, 'condivisa', 'Una macro condivisa con tutto l\'ente'),
      if (!p.eseguibile && p.motivo != null) segno(Icons.block, p.motivo!, 'Perché non la puoi eseguire', tema.colorScheme.error),
    ]);
  }
}

/// La procedura scelta, prima di avviarla: che cosa fa, i passi e i valori proposti.
class _Avvio extends StatefulWidget {
  const _Avvio({super.key, required this.stato, required this.proposta, required this.onAvvia});

  final StatoProcedure stato;
  final ProceduraProposta proposta;
  final void Function(String codice, Map<String, dynamic> valori) onAvvia;

  @override
  State<_Avvio> createState() => _AvvioState();
}

class _AvvioState extends State<_Avvio> {
  late Future<ProceduraGuidata> _dati = _leggi();

  Future<ProceduraGuidata> _leggi() async =>
      ProceduraGuidata.daJson(await apiDi(context).get('$apiMacro/procedure/${Uri.encodeComponent(widget.proposta.codice)}') as Map<String, dynamic>);

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final proposta = widget.proposta;
    return FutureBuilder<ProceduraGuidata>(
      future: _dati,
      builder: (context, snap) {
        final p = snap.data;
        final eseguibile = snap.connectionState == ConnectionState.done && !snap.hasError && (p?.eseguibile ?? false);
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Expanded(
            child: ListView(padding: const EdgeInsets.all(14), children: [
              Text(p?.descrizione ?? proposta.descrizione),
              if (p != null) Padding(padding: const EdgeInsets.only(top: 8), child: SegniProcedura(p)),
              if (proposta.valori.isNotEmpty) ...[
                const SizedBox(height: 14),
                Text('Valori proposti', style: tema.textTheme.titleSmall),
                Text('Te li chiede comunque: qui sotto li trovi già scritti.', style: tema.textTheme.bodySmall),
                for (final v in proposta.valori.entries)
                  Padding(padding: const EdgeInsets.only(top: 4), child: Text('${v.key.replaceAll('_', ' ')}: ${v.value is Map || v.value is List ? 'già scelto' : v.value}')),
              ],
              if (snap.hasError)
                Padding(
                  padding: const EdgeInsets.only(top: 12),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('${snap.error}', style: TextStyle(color: tema.colorScheme.error)),
                    TextButton(
                        onPressed: () => setState(() {
                              _dati = _leggi();
                            }),
                        child: const Text('Riprova')),
                  ]),
                ),
              if (snap.connectionState != ConnectionState.done) const Padding(padding: EdgeInsets.only(top: 16), child: LinearProgressIndicator()),
              if (p != null && p.passi.isNotEmpty) ...[
                const SizedBox(height: 14),
                Text('Che cosa fa', style: tema.textTheme.titleSmall),
                for (final t in p.passi)
                  Padding(padding: EdgeInsets.only(top: 4, left: 12.0 * t.livello), child: Text('• ${t.testo}', style: tema.textTheme.bodySmall)),
              ],
            ]),
          ),
          if (widget.stato.errore case final x?)
            Padding(padding: const EdgeInsets.fromLTRB(14, 0, 14, 8), child: Text(x, style: TextStyle(color: tema.colorScheme.error))),
          if (p != null && !p.eseguibile)
            Padding(padding: const EdgeInsets.fromLTRB(14, 0, 14, 8), child: Text(p.motivo ?? 'Non la puoi eseguire', style: TextStyle(color: tema.colorScheme.error))),
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
            child: Row(children: [
              Expanded(
                child: FilledButton.icon(
                  icon: const Icon(Icons.play_arrow),
                  label: const Text('Avvia'),
                  onPressed: eseguibile ? () => widget.onAvvia(proposta.codice, proposta.valori) : null,
                ),
              ),
            ]),
          ),
        ]);
      },
    );
  }
}
