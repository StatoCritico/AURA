import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'persona.dart';
import 'sedi.dart';
import 'stato_bim.dart';

/// Stati della revisione (common/bim/flussi.py): valgono per le versioni dei modelli e per le serie di tavole.
const statiApprovazione = {
  'in_lavorazione': 'In lavorazione', 'condivisa': 'Condivisa', 'in_verifica': 'In verifica', 'approvata': 'Approvata', //
  'respinta': 'Respinta', 'superata': 'Superata',
};

/// (testo del pulsante, icona) di ogni passaggio.
const _azioni = <String, (String, IconData)>{
  'condividi': ('Condividi', Icons.share_outlined),
  'manda': ('Manda in verifica', Icons.send_outlined),
  'verificata': ('Verifica positiva', Icons.rule),
  'approva': ('Approva', Icons.verified_outlined),
  'respingi': ('Respingi', Icons.block),
  'riprendi': ('Riporta in lavorazione', Icons.undo),
  'riapri': ('Riapri', Icons.lock_open_outlined),
};

const _registro = {
  'condividi': 'Condivisa', 'manda': 'Mandata in verifica', 'verificata': 'Verifica positiva', 'approva': 'Approvata', 'respingi': 'Respinta', //
  'riprendi': 'Riportata in lavorazione', 'riapri': 'Riaperta', 'supera': 'Superata', //
  'cambiata': 'Contenuto cambiato: da rimandare in verifica',
};

/// Stati che un cambio delle tavole toglie (common/bim/flussi.py, `contenuto_cambiato`).
bool siPerdeCambiando(Object? stato) => const {'condivisa', 'in_verifica', 'approvata'}.contains(stato);

const avvertenzaApprovazione = 'È un registro interno di chi ha verificato e approvato: non è una firma digitale e non la sostituisce.';

/// Lo stato di approvazione, uguale ovunque (modelli, cronologia, tavole).
class EtichettaApprovazione extends StatelessWidget {
  const EtichettaApprovazione(this.stato, {super.key});

  final Object? stato;

  @override
  Widget build(BuildContext context) {
    final (colore, icona) = switch (stato) {
      'approvata' => (Colors.green.shade800, Icons.verified_outlined),
      'respinta' => (Theme.of(context).colorScheme.error, Icons.block),
      'in_verifica' => (Colors.purple.shade700, Icons.rule),
      'condivisa' => (Theme.of(context).colorScheme.primary, Icons.share_outlined),
      'superata' => (null, Icons.history),
      _ => (null, Icons.edit_outlined),
    };
    return EtichettaStato(statiApprovazione[stato] ?? 'In lavorazione', colore: colore, icona: icona);
  }
}

const _tipi = {'versione': 'Modello', 'serie': 'Serie di tavole'};

/// BIM → Modelli → Approvazioni: l'ultima versione di ogni modello, quelle che hanno già uno stato e le serie di tavole mandate in revisione.
class ApprovazioniBim extends StatefulWidget {
  const ApprovazioniBim({super.key});

  @override
  State<ApprovazioniBim> createState() => _ApprovazioniBimState();
}

class _ApprovazioniBimState extends State<ApprovazioniBim> {
  String? _sede;
  Future<(List<Riga>, Riga)>? _dati;
  String? _stato;
  bool _mie = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final stato = context.watch<StatoBim>();
    if (stato.sedeId != _sede) {
      _sede = stato.sedeId;
      _carica();
    }
    // da un'e-mail: «versione:<id>»
    if (stato.prendiDaAprire('approvazione')?.split(':') case [final tipo, final id]) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _apri(tipo, id);
      });
    }
  }

  Future<(List<Riga>, Riga)> _leggi(String sede) async {
    final api = apiDi(context);
    final vedeTavole = vedeScheda(context, 'bim', 'Tavole');
    final elenco = [
      ...elencoDi(await api.get('$percorsoBim/approvazioni', query: {'oggetto_tipo': 'versione', 'sede_id': sede})),
      // le serie di tavole già condivise o mandate in verifica; le altre si mandano da Tavole
      if (vedeTavole) ...elencoDi(await api.get('$percorsoBim/approvazioni', query: {'oggetto_tipo': 'serie', 'sede_id': sede})),
    ];
    return (elenco, oggettoDi(await api.get('$percorsoBim/approvazioni/regola')));
  }

  void _carica() {
    final sede = _sede;
    if (sede == null) return;
    setState(() {
      _dati = _leggi(sede);
    });
  }

  Future<void> _apri(String tipo, String id) async {
    await apriApprovazione(context, tipo, id);
    if (mounted) _carica();
  }

  Future<void> _regola(bool v) async {
    try {
      await apiDi(context).put('$percorsoBim/approvazioni/regola', {'chi_carica_approva': v});
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (mounted) _carica();
  }

  @override
  Widget build(BuildContext context) {
    if (_sede == null) return const ServeLaSede(perche: 'Le approvazioni sono dei modelli e delle tavole di una sede.');
    return Caricamento<(List<Riga>, Riga)>(
      future: _dati!,
      riprova: _carica,
      builder: (context, dati) {
        final (tutte, regola) = dati;
        final mie = tutte.where((r) => r['tocca_a_me'] == true).length;
        final visibili = [
          for (final r in tutte)
            if ((_stato == null || r['stato'] == _stato) && (!_mie || r['tocca_a_me'] == true)) r,
        ];
        return ListView(padding: const EdgeInsets.all(12), children: [
          const Text(avvertenzaApprovazione),
          const SizedBox(height: 10),
          Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            SceltaBim(
              etichetta: 'Stato', larghezza: 170, tutti: 'Tutti', valore: _stato, voci: statiApprovazione, //
              onCambia: (v) => setState(() => _stato = v),
            ),
            FilterChip(
              key: const ValueKey('approvazioni-mie'),
              label: Text('Toccano a me ($mie)'),
              selected: _mie,
              onSelected: (v) => setState(() => _mie = v),
            ),
            IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _carica),
            ScaricaTabella.mappe(titolo: 'Approvazioni', elenco: visibili, colonne: {
              'Modello o serie': 'titolo',
              'Tipo': (r) => _tipi[r['oggetto_tipo']],
              'Stato': 'nome_stato',
              'Autore': 'autore',
              'Verifica': (r) => oggettoDi(r['verifica'])['nome'],
              'Verificata il': 'verificata_il',
              'Approva': (r) => oggettoDi(r['approva'])['nome'],
              'Ultimo passaggio': 'aggiornato_il',
            }),
          ]),
          const SizedBox(height: 8),
          if (visibili.isEmpty)
            Padding(
              padding: const EdgeInsets.all(24),
              child: Text(tutte.isEmpty ? 'Nessun modello per questa sede.' : 'Niente con questi filtri.', textAlign: TextAlign.center),
            ),
          for (final r in visibili)
            Card(
              child: ListTile(
                key: ValueKey('approvazione-${r['oggetto_id']}'),
                leading: Icon(r['oggetto_tipo'] == 'serie' ? Icons.architecture : Icons.view_in_ar_outlined),
                title: Text(r['oggetto_tipo'] == 'serie' ? 'Serie di tavole: ${testoDi(r['titolo'])}' : testoDi(r['titolo'])),
                subtitle: Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                    EtichettaApprovazione(r['stato']),
                    if (r['tocca_a_me'] == true) const EtichettaStato('Tocca a te', icona: Icons.priority_high),
                    if (r['stato'] == 'in_verifica') Text(_chi(r)),
                  ]),
                ),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => _apri('${r['oggetto_tipo'] ?? 'versione'}', '${r['oggetto_id']}'),
              ),
            ),
          const Divider(height: 28),
          if (regola['modificabile'] == true)
            SwitchListTile(
              key: const ValueKey('approvazioni-regola'),
              contentPadding: EdgeInsets.zero,
              title: const Text('Chi carica non può approvare'),
              subtitle: const Text('Chi ha caricato una versione, o creato una serie di tavole, non può verificarla né approvarla. Vale per tutto l\'ente.'),
              value: regola['chi_carica_approva'] != true,
              onChanged: (v) => _regola(!v),
            )
          else
            Text(regola['chi_carica_approva'] == true
                ? 'In questo ente chi ha caricato una versione può anche approvarla.'
                : 'In questo ente chi ha caricato una versione non può verificarla né approvarla.'),
        ]);
      },
    );
  }
}

String _chi(Riga r) {
  final verifica = oggettoDi(r['verifica']), approva = oggettoDi(r['approva']);
  return [
    if (verifica.isNotEmpty) r['verificata_il'] == null ? 'verifica: ${verifica['nome']}' : 'verificata da ${verifica['nome']}',
    if (approva.isNotEmpty) 'approva: ${approva['nome']}',
  ].join(' · ');
}

/// Stato, persone, passaggi possibili e registro di una versione (`tipo` versione) o di una serie di tavole (`tipo` serie).
Future<void> apriApprovazione(BuildContext context, String tipo, String id) => apriModulo(
      context,
      titolo: 'Revisione e approvazione',
      contenuto: (context, _) => DettaglioApprovazione(tipo: tipo, id: id),
    );

class DettaglioApprovazione extends StatefulWidget {
  const DettaglioApprovazione({super.key, required this.tipo, required this.id});

  final String tipo;
  final String id;

  @override
  State<DettaglioApprovazione> createState() => _DettaglioApprovazioneState();
}

class _DettaglioApprovazioneState extends State<DettaglioApprovazione> {
  Riga? _dati;
  Object? _errore;

  String get _indirizzo => '$percorsoBim/approvazioni/${widget.tipo}/${widget.id}';

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      final r = oggettoDi(await apiDi(context).get(_indirizzo));
      if (mounted) {
        setState(() {
          _dati = r;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _passa(String azione) async {
    final api = apiDi(context);
    final (testo, _) = _azioni[azione]!;
    final serveNota = const {'respingi', 'riapri'}.contains(azione);
    final nota = TextEditingController();
    var verifica = const PersonaScelta(), approva = const PersonaScelta();
    Riga? dopo;
    final ok = await apriModulo(
      context,
      titolo: testo,
      etichettaSalva: testo,
      larghezza: 460,
      contenuto: (context, _) => LiberaAllaFine([nota],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(testoDi(_dati!['titolo'])),
            const SizedBox(height: 12),
            if (azione == 'manda') ...[
              CampoPersona(
                key: const ValueKey('approvazione-verifica'),
                etichetta: 'Chi verifica (facoltativo)', per: widget.tipo, valore: verifica, onCambia: (p) => verifica = p, //
              ),
              const SizedBox(height: 12),
              CampoPersona(
                key: const ValueKey('approvazione-approva'),
                etichetta: 'Chi approva', per: widget.tipo, valore: approva, onCambia: (p) => approva = p, //
              ),
              const SizedBox(height: 12),
            ],
            if (widget.tipo == 'serie' && const {'manda', 'approva'}.contains(azione)) ...[
              const Text('Vale per le tavole come sono adesso: quelle cambiate dopo non risultano approvate.'),
              const SizedBox(height: 12),
            ],
            if (azione == 'approva') ...[
              if (widget.tipo == 'versione') const Text('Se ce n\'è una già approvata, diventa «superata».'),
              const SizedBox(height: 4),
              const Text(avvertenzaApprovazione),
              const SizedBox(height: 12),
            ],
            TextField(
              key: const ValueKey('approvazione-nota'),
              controller: nota,
              minLines: 2,
              maxLines: 6,
              decoration: InputDecoration(labelText: serveNota ? 'Motivo (obbligatorio)' : 'Nota (facoltativa)', alignLabelWithHint: true),
            ),
          ])),
      salva: () async {
        if (serveNota && nota.text.trim().isEmpty) throw 'Scrivi il motivo: resta nel registro.';
        if (azione == 'manda') {
          if (approva.id == null) throw 'Scegli dall\'elenco chi approva.';
          if (verifica.nome.isNotEmpty && verifica.id == null) throw 'Scegli dall\'elenco chi verifica, o lascia vuoto.';
        }
        dopo = oggettoDi(await api.post(_indirizzo, {
          'azione': azione,
          'nota': nota.text.trim().isEmpty ? null : nota.text.trim(),
          if (azione == 'manda') ...{'verifica_id': verifica.id, 'approva_id': approva.id},
        }));
      },
    );
    if (!mounted) return;
    ok && dopo != null ? setState(() => _dati = dopo) : _leggi(); // non riuscito: può averlo cambiato qualcun altro
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final d = _dati;
    if (d == null) {
      return _errore == null
          ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'))
          : Column(children: [Text('$_errore'), TextButton(onPressed: _leggi, child: const Text('Riprova'))]);
    }
    final registro = elencoDi(d['registro']);
    final possibili = [for (final a in _azioni.keys) if (vociDi(d['azioni']).contains(a)) a];
    final chi = _chi(d);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text(testoDi(d['titolo']), key: const ValueKey('approvazione-titolo'), style: tema.textTheme.titleMedium),
      const SizedBox(height: 6),
      Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
        EtichettaApprovazione(d['stato']),
        if (chi.isNotEmpty) Text(chi),
      ]),
      const SizedBox(height: 10),
      Wrap(spacing: 8, runSpacing: 8, children: [
        for (final a in possibili)
          a == 'approva' || (a == 'verificata') || (a == 'manda' && !possibili.contains('approva'))
              ? FilledButton.icon(
                  key: ValueKey('passaggio-$a'), onPressed: () => _passa(a), icon: Icon(_azioni[a]!.$2, size: 18), label: Text(_azioni[a]!.$1))
              : OutlinedButton.icon(
                  key: ValueKey('passaggio-$a'), onPressed: () => _passa(a), icon: Icon(_azioni[a]!.$2, size: 18), label: Text(_azioni[a]!.$1)),
      ]),
      // perché non si può fare quello che lo stato permetterebbe (tocca ad altri, manca la verifica)
      // «la verifica spetta alla persona scelta» non dice niente se nessuno è stato scelto per verificare
      for (final m in {for (final e in oggettoDi(d['impedimenti']).entries) if (e.key != 'verificata' || d['verifica'] != null) e.value})
        Padding(padding: const EdgeInsets.only(top: 6), child: Text('$m.', style: tema.textTheme.bodySmall)),
      const SizedBox(height: 10),
      Text(avvertenzaApprovazione, style: tema.textTheme.bodySmall),
      const Divider(height: 24),
      Row(children: [
        Expanded(child: Text('Registro dei passaggi (${registro.length})', style: tema.textTheme.titleSmall)),
        ScaricaTabella.mappe(titolo: 'Registro di ${testoDi(d['titolo'])}', compatto: true, elenco: registro, colonne: {
          'Quando': 'quando',
          'Chi': 'utente',
          'Passaggio': (r) => _registro[r['azione']] ?? r['azione'],
          'Da': (r) => statiApprovazione[r['da']] ?? r['da'],
          'A': (r) => statiApprovazione[r['a']] ?? r['a'],
          'Nota': 'nota',
          'Persone': 'persone',
        }),
      ]),
      if (registro.isEmpty) const Text('Ancora nessun passaggio.'),
      for (final p in registro)
        ListTile(
          contentPadding: EdgeInsets.zero,
          dense: true,
          title: Text(_registro[p['azione']] ?? testoDi(p['azione'])),
          subtitle: Text([
            [testoDi(p['utente']), dataOra(p['quando'])].where((x) => x.isNotEmpty).join(' · '),
            testoDi(p['persone']),
            testoDi(p['nota']),
          ].where((x) => x.isNotEmpty).join('\n')),
        ),
    ]);
  }
}
