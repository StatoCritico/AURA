import 'dart:async';

import 'package:flutter/material.dart';

import '../comuni.dart';
import 'ccnl_api.dart';

/// Proposte di AURA per il campo: la callback restituisce le proposte (chiavi di
/// `SuggerimentoCcnl.come_dict()` di common/ccnl/assistenza.py: codice, titolo, settore, punteggio, motivo,
/// parole, attivita, principale, di_settore, dipendenti, scadenza, scaduto, fonte).
typedef SuggerimentiCcnl = Future<List<Map<String, dynamic>>> Function();

/// Campo «CCNL» di un affidamento (20/12/2026): lo sceglie l'attivatore (ufficio amministrativo) sulle
/// proposte di AURA, che può verificare con l'impresa. Stesso schema di `CampoCpv`: [valore] è il codice
/// alfanumerico unico del CNEL (es. «F012») o «NA» (non applicabile); [natura] la natura della prestazione
/// del modulo RUP (filtra la ricerca); [suggerimenti] la callback delle proposte (l'endpoint della
/// proposta, che compone oggetto, CPV e testo dei preventivi); senza callback la scheda «Proposte di AURA»
/// usa `POST /api/v1/ccnl/suggerisci` con [testoProposte] e [cpv]. [onChanged] null = sola lettura.
class CampoCcnl extends StatefulWidget {
  const CampoCcnl({
    super.key,
    required this.valore,
    this.natura,
    this.onChanged,
    this.suggerimenti,
    this.testoProposte,
    this.cpv,
    this.etichetta = 'CCNL applicato',
    this.errore,
  });

  final String? valore;
  final String? natura;
  final ValueChanged<String?>? onChanged;
  final SuggerimentiCcnl? suggerimenti;
  final String? testoProposte;
  final List<String>? cpv;
  final String etichetta;
  final String? errore;

  @override
  State<CampoCcnl> createState() => _CampoCcnlState();
}

class _CampoCcnlState extends State<CampoCcnl> {
  // titoli già letti (codice -> titolo), comuni a tutti i campi della pagina
  static final Map<String, String> _titoli = {CcnlApi.nonApplicabile: 'Non applicabile'};
  String? _titolo;

  @override
  void initState() {
    super.initState();
    _leggiTitolo();
  }

  @override
  void didUpdateWidget(CampoCcnl vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.valore != widget.valore) _leggiTitolo();
  }

  Future<void> _leggiTitolo() async {
    // la parte sincrona non chiama setState: viene da initState o didUpdateWidget, seguiti da build
    final codice = widget.valore;
    _titolo = codice == null ? null : _titoli[codice];
    if (codice == null || codice.isEmpty || _titoli.containsKey(codice)) return;
    try {
      final d = await CcnlApi(apiDi(context)).dettaglio(codice);
      _titoli[codice] = (d['titolo'] as String?) ?? '';
    } catch (_) {
      _titoli[codice] = '(non trovato nell\'archivio del CNEL caricato in AURA)';
    }
    if (mounted && widget.valore == codice) setState(() => _titolo = _titoli[codice]);
  }

  Future<void> _scegli() async {
    final scelto = await scegliCcnl(context,
        natura: widget.natura,
        valore: widget.valore,
        suggerimenti: widget.suggerimenti,
        testoProposte: widget.testoProposte,
        cpv: widget.cpv);
    if (scelto == null || !mounted) return;
    _titoli[scelto.codice] = scelto.titolo;
    widget.onChanged?.call(scelto.codice);
  }

  @override
  Widget build(BuildContext context) {
    final valore = widget.valore;
    final vuoto = valore == null || valore.isEmpty;
    final modificabile = widget.onChanged != null;
    final testo = vuoto
        ? 'Nessun CCNL scelto'
        : valore == CcnlApi.nonApplicabile
            ? 'Non applicabile'
            : '$valore — ${_titolo ?? '…'}';
    return InputDecorator(
      decoration: InputDecoration(
        labelText: widget.etichetta,
        errorText: widget.errore,
        helperText: modificabile ? 'Codice del CNEL: scegli fra le proposte di AURA, cerca o sfoglia per settore' : null,
        suffixIcon: !modificabile
            ? null
            : Row(mainAxisSize: MainAxisSize.min, children: [
                if (!vuoto)
                  IconButton(
                      tooltip: 'Togli il CCNL', icon: const Icon(Icons.clear), onPressed: () => widget.onChanged!(null)),
                IconButton(tooltip: 'Scegli il CCNL', icon: const Icon(Icons.manage_search), onPressed: _scegli),
              ]),
      ),
      child: InkWell(
        onTap: modificabile ? _scegli : null,
        child: Text(testo, style: vuoto ? TextStyle(color: Theme.of(context).hintColor) : null),
      ),
    );
  }
}

/// CCNL scelto nel dialogo.
class CcnlScelto {
  const CcnlScelto(this.codice, this.titolo);

  final String codice;
  final String titolo;
}

/// Dialogo di scelta del CCNL con tre schede: Proposte di AURA, Cerca, Per settore. Restituisce il CCNL
/// scelto (anche «Non applicabile») o null se si annulla.
Future<CcnlScelto?> scegliCcnl(
  BuildContext context, {
  String? natura,
  String? valore,
  SuggerimentiCcnl? suggerimenti,
  String? testoProposte,
  List<String>? cpv,
}) {
  final api = CcnlApi(apiDi(context));
  final SuggerimentiCcnl? proposte = suggerimenti ??
      ((testoProposte ?? '').trim().isEmpty && (cpv ?? const []).isEmpty
          ? null
          : () => api.suggerisci(testo: testoProposte ?? '', natura: natura, cpv: cpv));
  return showDialog<CcnlScelto>(
    context: context,
    builder: (c) => DialogoCcnl(api: api, natura: natura, valore: valore, suggerimenti: proposte),
  );
}

class DialogoCcnl extends StatelessWidget {
  const DialogoCcnl({super.key, required this.api, this.natura, this.valore, this.suggerimenti});

  final CcnlApi api;
  final String? natura;
  final String? valore;
  final SuggerimentiCcnl? suggerimenti;

  @override
  Widget build(BuildContext context) {
    final dimensioni = MediaQuery.sizeOf(context);
    return Dialog(
      child: SizedBox(
        width: dimensioni.width < 900 ? dimensioni.width * 0.95 : 860,
        height: dimensioni.height * 0.85,
        child: DefaultTabController(
          length: 3,
          initialIndex: suggerimenti == null ? 1 : 0,
          child: Column(children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(24, 20, 24, 0),
              child: Row(children: [
                Expanded(
                  child: Semantics(
                    header: true,
                    child: Text('Contratto collettivo (CCNL)', style: Theme.of(context).textTheme.titleLarge),
                  ),
                ),
                if (valore != null && valore!.isNotEmpty) Chip(label: Text('Attuale: $valore')),
              ]),
            ),
            const Padding(
              padding: EdgeInsets.fromLTRB(24, 4, 24, 0),
              child: Text('Il CCNL deve riguardare l\'attività svolta dai lavoratori nell\'appalto ed essere firmato '
                  'dalle organizzazioni comparativamente più rappresentative (art. 11 d.lgs. 36/2023). Se il '
                  'preventivo non lo dice, si può verificare con l\'impresa.'),
            ),
            const TabBar(tabs: [
              Tab(icon: Icon(Icons.auto_awesome_outlined), text: 'Proposte di AURA'),
              Tab(icon: Icon(Icons.search), text: 'Cerca'),
              Tab(icon: Icon(Icons.account_tree_outlined), text: 'Per settore'),
            ]),
            Expanded(
              child: TabBarView(children: [
                _Proposte(suggerimenti: suggerimenti),
                _Cerca(api: api, natura: natura),
                _PerSettore(api: api),
              ]),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
              child: Row(children: [
                TextButton.icon(
                  icon: const Icon(Icons.do_not_disturb_alt_outlined),
                  label: const Text('Non applicabile'),
                  onPressed: () => Navigator.pop(context, const CcnlScelto(CcnlApi.nonApplicabile, 'Non applicabile')),
                ),
                const Spacer(),
                TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
              ]),
            ),
          ]),
        ),
      ),
    );
  }
}

String _dipendenti(Object? n) {
  if (n is! num || n <= 0) return '';
  final s = n.round().toString();
  final gruppi = <String>[];
  for (var i = s.length; i > 0; i -= 3) {
    gruppi.insert(0, s.substring(i - 3 < 0 ? 0 : i - 3, i));
  }
  return '${gruppi.join('.')} dipendenti';
}

/// Una riga dell'elenco: codice, titolo, segni (preventivo, CGIL-CISL-UIL, di settore, scaduto) e motivo.
class _VoceCcnl extends StatelessWidget {
  const _VoceCcnl(this.voce, {this.conMotivo = false});

  final Map<String, dynamic> voce;
  final bool conMotivo;

  @override
  Widget build(BuildContext context) {
    final codice = voce['codice'] as String;
    final na = codice == CcnlApi.nonApplicabile;
    final titolo = (voce['titolo'] as String?) ?? '';
    final segni = <Widget>[
      if (voce['fonte'] == 'preventivo') const _Segno('Indicato nel preventivo', Icons.description_outlined),
      if (voce['principale'] == true) const _Segno('CGIL, CISL, UIL', Icons.verified_outlined),
      if (voce['di_settore'] == true) const _Segno('Di settore', Icons.category_outlined),
      if (voce['scaduto'] == true) const _Segno('Scaduto, si applica fino al rinnovo', Icons.history),
      if (voce['proponibile'] == false) _Segno((voce['stato_descrizione'] as String?) ?? 'Non vigente', Icons.block),
      if (_dipendenti(voce['dipendenti']).isNotEmpty) _Segno(_dipendenti(voce['dipendenti']), Icons.groups_outlined),
    ];
    final motivo = conMotivo ? (voce['motivo'] as String?) : null;
    final settore = (voce['settore'] as String?) ?? '';
    return ListTile(
      leading: CircleAvatar(child: Text(na ? '—' : codice.substring(0, 1))),
      title: Text(na ? titolo : '$codice — $titolo'),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (settore.isNotEmpty) Text(settore, style: Theme.of(context).textTheme.bodySmall),
        if (segni.isNotEmpty) Wrap(spacing: 6, runSpacing: 4, children: segni),
        if (motivo != null && motivo.isNotEmpty)
          Padding(padding: const EdgeInsets.only(top: 4), child: Text(motivo)),
      ]),
      isThreeLine: true,
      onTap: () => Navigator.pop(context, CcnlScelto(codice, titolo)),
      trailing: const Icon(Icons.chevron_right),
    );
  }
}

class _Segno extends StatelessWidget {
  const _Segno(this.testo, this.icona);

  final String testo;
  final IconData icona;

  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
        Icon(icona, size: 14, color: Theme.of(context).colorScheme.primary),
        const SizedBox(width: 2),
        Text(testo, style: Theme.of(context).textTheme.labelSmall),
      ]);
}

class _Proposte extends StatefulWidget {
  const _Proposte({this.suggerimenti});

  final SuggerimentiCcnl? suggerimenti;

  @override
  State<_Proposte> createState() => _ProposteState();
}

class _ProposteState extends State<_Proposte> {
  Future<List<Map<String, dynamic>>>? _proposte;

  @override
  void initState() {
    super.initState();
    _proposte = widget.suggerimenti?.call();
  }

  void _carica() {
    if (widget.suggerimenti == null) return;
    setState(() {
      _proposte = widget.suggerimenti!();
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_proposte == null) {
      return const Center(
        child: Padding(
          padding: EdgeInsets.all(24),
          child: Text('Nessuna proposta: mancano l\'oggetto e la natura dell\'affidamento. Usa «Cerca» o «Per settore».'),
        ),
      );
    }
    return Caricamento<List<Map<String, dynamic>>>(
      future: _proposte!,
      riprova: _carica,
      builder: (context, proposte) => proposte.isEmpty
          ? const Center(child: Text('AURA non ha trovato CCNL adatti: usa «Cerca» o «Per settore».'))
          : ListView(children: [for (final p in proposte) _VoceCcnl(p, conMotivo: true)]),
    );
  }
}

class _Cerca extends StatefulWidget {
  const _Cerca({required this.api, this.natura});

  final CcnlApi api;
  final String? natura;

  @override
  State<_Cerca> createState() => _CercaState();
}

class _CercaState extends State<_Cerca> {
  final _testo = TextEditingController();
  Timer? _attesa;
  bool _tutti = false;
  Future<List<Map<String, dynamic>>>? _risultati;

  @override
  void dispose() {
    _attesa?.cancel();
    _testo.dispose();
    super.dispose();
  }

  void _cerca() {
    _attesa?.cancel();
    final q = _testo.text.trim();
    setState(() {
      _risultati = q.isEmpty ? null : widget.api.cerca(q, natura: widget.natura, tutti: _tutti);
    });
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
        child: TextField(
          controller: _testo,
          autofocus: true,
          decoration: const InputDecoration(
            labelText: 'Codice o parole del titolo',
            hintText: 'es. F012, edili, multiservizi, vigilanza',
            prefixIcon: Icon(Icons.search),
          ),
          onChanged: (_) {
            _attesa?.cancel();
            _attesa = Timer(const Duration(milliseconds: 400), _cerca);
          },
          onSubmitted: (_) => _cerca(),
        ),
      ),
      CheckboxListTile(
        value: _tutti,
        dense: true,
        title: const Text('Anche i CCNL non vigenti, dei dirigenti e gli accordi economici'),
        onChanged: (v) {
          _tutti = v ?? false;
          _cerca();
        },
      ),
      Expanded(
        child: _risultati == null
            ? const Center(child: Text('Scrivi un codice del CNEL o una parola del titolo.'))
            : Caricamento<List<Map<String, dynamic>>>(
                future: _risultati!,
                riprova: _cerca,
                builder: (context, voci) => voci.isEmpty
                    ? const Center(child: Text('Nessun CCNL trovato.'))
                    : ListView(children: [for (final v in voci) _VoceCcnl(v)]),
              ),
      ),
    ]);
  }
}

class _PerSettore extends StatefulWidget {
  const _PerSettore({required this.api});

  final CcnlApi api;

  @override
  State<_PerSettore> createState() => _PerSettoreState();
}

class _PerSettoreState extends State<_PerSettore> {
  late Future<Map<String, dynamic>> _settori;
  final Map<String, Future<List<Map<String, dynamic>>>> _elenchi = {};

  @override
  void initState() {
    super.initState();
    _settori = widget.api.settori();
  }

  @override
  Widget build(BuildContext context) {
    return Caricamento<Map<String, dynamic>>(
      future: _settori,
      riprova: () => setState(() {
        _settori = widget.api.settori();
      }),
      builder: (context, dati) {
        final settori = (dati['settori'] as List).cast<Map<String, dynamic>>();
        return ListView(children: [
          for (final s in settori)
            ExpansionTile(
              key: PageStorageKey('ccnl-settore-${s['lettera']}'),
              leading: CircleAvatar(child: Text(s['lettera'] as String)),
              title: Text(s['nome'] as String),
              subtitle: Text('${s['vigenti']} CCNL vigenti'),
              onExpansionChanged: (aperto) {
                if (!aperto) return;
                setState(() {
                  _elenchi.putIfAbsent(s['lettera'] as String, () => widget.api.elenco(s['lettera'] as String));
                });
              },
              children: [
                if (_elenchi[s['lettera']] case final elenco?)
                  Caricamento<List<Map<String, dynamic>>>(
                    future: elenco,
                    builder: (context, voci) => Column(children: [for (final v in voci) _VoceCcnl(v)]),
                  ),
              ],
            ),
          if (dati['attribuzione'] case final String attribuzione)
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text('$attribuzione · ${dati['versione'] ?? ''}', style: Theme.of(context).textTheme.bodySmall),
            ),
        ]);
      },
    );
  }
}
