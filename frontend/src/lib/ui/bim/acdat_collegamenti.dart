import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'acdat.dart';
import 'comuni_bim.dart';

const _accessi = {
  'oauth2': 'Account di ogni persona (OAuth2, consigliato)',
  'client_credentials': 'Credenziali del servizio (OAuth2)',
  'bearer': 'Token fisso',
  'basic': 'Nome utente e password',
};

/// ACDat → Collegamenti: gli ACDat dell'ente, che cosa offrono, l'account di chi guarda.
class CollegamentiAcdat extends StatefulWidget {
  const CollegamentiAcdat({super.key});

  @override
  State<CollegamentiAcdat> createState() => _CollegamentiAcdatState();
}

class _CollegamentiAcdatState extends State<CollegamentiAcdat> {
  late Future<Riga> _dati = _leggi();
  String? _inCorso; // collegamento in verifica

  Future<Riga> _leggi() async => oggettoDi(await apiDi(context).get('$percorsoAcdat/collegamenti'));

  void _carica() => setState(() {
        _dati = _leggi();
      });

  Future<void> _fai(String id, Future<void> Function() azione) async {
    setState(() => _inCorso = id);
    try {
      await azione();
      if (mounted) _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _inCorso = null);
    }
  }

  Future<void> _collega(Riga c, bool perServizio) => _fai('${c['id']}', () async {
        final r = oggettoDi(await apiDi(context).post('$percorsoAcdat/collegamenti/${c['id']}/accesso', {'per_servizio': perServizio}));
        if (!mounted) return;
        final o = await passaDallAcdat(context, r,
            titolo: 'Collega il tuo account',
            spiegazione: 'Nelle pagine di «${c['nome']}» accedi e approva AURA. AURA non vede la tua password e potrà fare solo quello che '
                'puoi fare tu${perServizio ? '; lo stesso account servirà anche per gli aggiornamenti automatici' : ''}.');
        if (o != null && mounted) mostraMessaggio(context, 'Account collegato');
      });

  Future<void> _elimina(Riga c) async {
    if (!await conferma(context, 'Elimina il collegamento',
            'Si cancellano le credenziali e gli account collegati a «${c['nome']}». Modelli, documenti e segnalazioni già in AURA restano.') ||
        !mounted) {
      return;
    }
    await _fai('${c['id']}', () => apiDi(context).delete('$percorsoAcdat/collegamenti/${c['id']}'));
  }

  Future<void> _modulo([Riga? c]) async {
    if (await _apriCollegamento(context, c) && mounted) _carica();
  }

  @override
  Widget build(BuildContext context) => Caricamento<Riga>(
        future: _dati,
        riprova: _carica,
        builder: (context, d) {
          final admin = d['amministratore'] == true;
          final collegamenti = elencoDi(d['collegamenti']);
          final nuovo = AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('acdat-nuovo'),
              onPressed: _modulo,
              icon: const Icon(Icons.add_link),
              label: const Text('Nuovo collegamento'),
            ),
          );
          return ListView(padding: const EdgeInsets.all(16), children: [
            if (admin) ...[
              Wrap(spacing: 8, runSpacing: 8, children: [nuovo]),
              const SizedBox(height: 12),
              if (d['cifratura'] != true)
                Text('Manca CHIAVE_CIFRATURA nel server: le credenziali non si possono salvare.',
                    style: TextStyle(color: Theme.of(context).colorScheme.error)),
              _Ritorno(testoDi(d['ritorno'])),
            ],
            if (collegamenti.isEmpty)
              const NessunCollegamento()
            else
              Align(
                alignment: Alignment.centerRight,
                child: ScaricaTabella.mappe(titolo: 'Collegamenti ACDat', elenco: collegamenti, colonne: {
                  'Nome': 'nome',
                  'Indirizzo': 'url_base',
                  'Accesso': (c) => _accessi[c['tipo_accesso']] ?? c['tipo_accesso'],
                  'Attivo': 'attivo',
                  'Stato': (c) => statiCollegamento[c['stato']]?.$1 ?? c['stato'],
                  'Esito': 'esito',
                  'Verificato il': (c) => dataOra(c['verificato_il']),
                }),
              ),
            for (final c in collegamenti) _scheda(c, admin),
          ]);
        },
      );

  Widget _scheda(Riga c, bool admin) {
    final (etichetta, icona) = statiCollegamento[c['stato']] ?? ('${c['stato']}', Icons.help_outline);
    final id = '${c['id']}';
    final occupato = _inCorso == id;
    final mio = c['mio_accesso'] is Map ? oggettoDi(c['mio_accesso']) : null;
    final servizio = c['accesso_servizio'] is Map ? oggettoDi(c['accesso_servizio']) : null;
    final oauth = c['tipo_accesso'] == 'oauth2';
    final tema = Theme.of(context);
    return Sezione(
      key: ValueKey('acdat-$id'),
      titolo: testoDi(c['nome']),
      azioni: [
        AzioneModifica(
          child: TextButton.icon(
            key: ValueKey('acdat-verifica-$id'),
            onPressed: occupato || c['attivo'] != true
                ? null
                : () => _fai(id, () => apiDi(context).post('$percorsoAcdat/collegamenti/$id/verifica')),
            icon: const Icon(Icons.refresh),
            label: Text(occupato ? 'Attendi…' : 'Verifica'),
          ),
        ),
        if (admin) ...[
          AzioneModifica(
            child: IconButton(
              key: ValueKey('acdat-modifica-$id'),
              tooltip: 'Modifica il collegamento',
              icon: const Icon(Icons.edit_outlined),
              onPressed: occupato ? null : () => _modulo(c),
            ),
          ),
          AzioneModifica(
            child: IconButton(
              key: ValueKey('acdat-elimina-$id'),
              tooltip: 'Elimina il collegamento',
              icon: const Icon(Icons.delete_outline),
              onPressed: occupato ? null : () => _elimina(c),
            ),
          ),
        ],
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          c['attivo'] == true
              ? EtichettaStato(etichetta, icona: icona, colore: coloreEsito(context, c['stato']))
              : const EtichettaStato('Spento', icona: Icons.pause_circle_outline),
          SelectableText(testoDi(c['url_base'])),
        ]),
        if (testoDi(c['esito']).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text(testoDi(c['esito']))),
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text(
              c['verificato_il'] == null
                  ? 'Mai verificato'
                  : 'Verificato il ${dataOra(c['verificato_il'])}'
                      '${c['riuscito_il'] != null && c['riuscito_il'] != c['verificato_il'] ? '; la tabella qui sotto è del ${dataOra(c['riuscito_il'])}' : ''}',
              style: tema.textTheme.bodySmall),
        ),
        if (oauth && c['attivo'] == true) ...[
          const SizedBox(height: 8),
          Text(mio == null
              ? 'Il tuo account non è collegato: serve per prendere, scegliere e inviare.'
              : mio['valido'] == true
                  ? 'Il tuo account: ${testoDi(mio['account']).isEmpty ? 'collegato' : mio['account']}'
                  : 'Il tuo accesso è scaduto: collegalo di nuovo.'),
          Text(servizio == null
              ? 'Aggiornamenti automatici: nessun account scelto, quindi non partono.'
              : 'Aggiornamenti automatici con l\'account di ${servizio['utente']}${servizio['valido'] == true ? '' : ' (scaduto)'}.'),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 8, children: [
            AzioneModifica(
              child: OutlinedButton.icon(
                key: ValueKey('acdat-collega-$id'),
                onPressed: occupato ? null : () => _collega(c, false),
                icon: const Icon(Icons.person_add_alt_1_outlined),
                label: Text(mio == null ? 'Collega il mio account' : 'Collega di nuovo'),
              ),
            ),
            if (admin)
              AzioneModifica(
                child: OutlinedButton.icon(
                  key: ValueKey('acdat-servizio-$id'),
                  onPressed: occupato ? null : () => _collega(c, true),
                  icon: const Icon(Icons.schedule),
                  label: const Text('Usa anche per i lavori automatici'),
                ),
              ),
            if (mio != null)
              AzioneModifica(
                child: TextButton(
                  onPressed: occupato ? null : () => _fai(id, () => apiDi(context).delete('$percorsoAcdat/collegamenti/$id/accesso')),
                  child: const Text('Scollega'),
                ),
              ),
          ]),
        ],
        if (elencoDi(c['capacita']).isNotEmpty) ...[const SizedBox(height: 12), MatriceCapacita(c)],
      ]),
    );
  }
}

/// L'indirizzo da registrare nell'ACDat, da copiare.
class _Ritorno extends StatelessWidget {
  const _Ritorno(this.indirizzo);

  final String indirizzo;

  @override
  Widget build(BuildContext context) => Sezione(
        titolo: 'Indirizzo di ritorno da registrare nell\'ACDat',
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Chi gestisce l\'ACDat registra AURA come applicazione con questo indirizzo, uguale lettera per lettera. È lo stesso per '
              'l\'accesso e per i documenti.'),
          const SizedBox(height: 8),
          SelectableText(indirizzo, key: const ValueKey('acdat-ritorno')),
          TextButton.icon(
            onPressed: () async {
              await Clipboard.setData(ClipboardData(text: indirizzo));
              if (context.mounted) mostraMessaggio(context, 'Indirizzo copiato');
            },
            icon: const Icon(Icons.copy, size: 18),
            label: const Text('Copia'),
          ),
        ]),
      );
}

/// Che cosa offre davvero l'ACDat, per gruppi: sì, no (con il motivo), non ancora provato.
class MatriceCapacita extends StatelessWidget {
  const MatriceCapacita(this.collegamento, {super.key});

  final Riga collegamento;

  static const _gruppi = {'accesso': 'Accesso', 'documenti': 'Documenti', 'bcf': 'Segnalazioni (BCF)'};

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final capacita = elencoDi(collegamento['capacita']);
    final api = elencoDi(collegamento['api']);
    final daProvare = capacita.where((c) => c['usabile'] == true && c['esito'] != 'si').length;
    return ExpansionTile(
      key: ValueKey('acdat-matrice-${collegamento['id']}'),
      tilePadding: EdgeInsets.zero,
      childrenPadding: const EdgeInsets.only(bottom: 8),
      expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
      title: Text('Che cosa offre: ${capacita.where((c) => c['usabile'] == true).length} funzioni su ${capacita.length}'
          '${daProvare == 0 ? '' : ', $daProvare da provare'}'),
      children: [
        for (final g in _gruppi.entries) ...[
          Padding(
            padding: const EdgeInsets.only(top: 8, bottom: 2),
            child: Text(
                [g.value, for (final a in api) if (a['in_uso'] == true && a['api'] == const {'documenti': 'documents', 'bcf': 'bcf'}[g.key]) 'versione ${a['versione']}']
                    .join(', '),
                style: tema.textTheme.titleSmall),
          ),
          for (final c in capacita.where((c) => '${c['chiave']}'.startsWith('${g.key}.'))) _riga(context, c),
        ],
        for (final a in api.where((a) => testoDi(a['motivo']).isNotEmpty))
          Text('${a['api']} ${a['versione']}: ${a['motivo']}', style: tema.textTheme.bodySmall),
      ],
    );
  }

  Widget _riga(BuildContext context, Riga c) {
    final (icona, detto, colore) = switch (c['esito']) {
      'si' => (Icons.check_circle_outline, 'Sì', coloreEsito(context, 'ok')),
      'no' => (Icons.cancel_outlined, 'No', coloreEsito(context, 'errore')),
      _ => (Icons.help_outline, c['usabile'] == true ? 'Da provare' : 'Non verificabile', coloreEsito(context, null)),
    };
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(icona, size: 18, color: colore),
        const SizedBox(width: 8),
        Expanded(
          child: Text.rich(TextSpan(children: [
            TextSpan(text: '${c['nome']}: ', style: const TextStyle(fontWeight: FontWeight.w600)),
            TextSpan(text: detto, style: TextStyle(color: colore)),
            if (testoDi(c['motivo']).isNotEmpty) TextSpan(text: '. ${c['motivo']}'),
          ])),
        ),
      ]),
    );
  }
}

Future<bool> _apriCollegamento(BuildContext context, Riga? c) {
  final api = apiDi(context);
  TextEditingController campo(String k) => TextEditingController(text: testoDi(c?[k]));
  final nome = campo('nome'), url = campo('url_base'), client = campo('client_id'), ambito = campo('ambito'), segreto = TextEditingController();
  final host = TextEditingController(text: vociDi(c?['host_ammessi']).join('\n'));
  final massimo = TextEditingController(text: '${c?['massimo_mb'] ?? 500}');
  var tipo = testoDi(c?['tipo_accesso']).isEmpty ? 'oauth2' : '${c!['tipo_accesso']}';
  var interna = c?['rete_interna'] == true, nelCorpo = c?['segreto_nel_corpo'] == true, attivo = c?['attivo'] != false;
  const spazio = SizedBox(height: 12);

  Widget testo(TextEditingController t, String etichetta, String chiave, {String? aiuto, bool nascosto = false, int righe = 1}) => TextField(
        key: ValueKey('acdat-campo-$chiave'),
        controller: t,
        obscureText: nascosto,
        autocorrect: false,
        enableSuggestions: false,
        minLines: righe,
        maxLines: righe,
        decoration: InputDecoration(labelText: etichetta, helperText: aiuto, helperMaxLines: 4, isDense: true),
      );

  return apriModulo(
    context,
    titolo: c == null ? 'Nuovo collegamento' : 'Modifica il collegamento',
    etichettaSalva: 'Salva e verifica',
    contenuto: (context, aggiorna) => LiberaAllaFine([nome, url, client, ambito, segreto, host, massimo],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          testo(nome, 'Nome', 'nome', aiuto: 'Es. ACDat della Regione'),
          spazio,
          testo(url, 'Indirizzo dell\'ACDat', 'url', aiuto: 'Deve iniziare con https://. Cambiandolo si cancellano credenziali e account collegati.'),
          spazio,
          SceltaBim(etichetta: 'Accesso', valore: tipo, voci: _accessi, onCambia: (v) => aggiorna(() => tipo = v ?? 'oauth2')),
          spazio,
          if (tipo != 'bearer') ...[testo(client, tipo == 'basic' ? 'Nome utente' : 'Identificativo del client', 'client'), spazio],
          testo(segreto, tipo == 'bearer' ? 'Token' : tipo == 'basic' ? 'Password' : 'Segreto del client', 'segreto',
              nascosto: true,
              aiuto: c?['segreto_impostato'] == true
                  ? 'Già salvato, cifrato: scrivi solo per cambiarlo.'
                  : tipo == 'oauth2'
                      ? 'Si salva cifrato e non si rivede. Vuoto se l\'ACDat registra AURA come client pubblico.'
                      : 'Si salva cifrato e non si rivede.'),
          spazio,
          if (tipo == 'oauth2' || tipo == 'client_credentials') ...[
            testo(ambito, 'Permessi da chiedere (scope)', 'ambito', aiuto: 'Come li indica l\'ACDat, separati da spazi; vuoto = quelli registrati'),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Segreto nel corpo della richiesta'),
              subtitle: const Text('Solo se l\'ACDat non accetta quello solito (HTTP Basic)'),
              value: nelCorpo,
              onChanged: (v) => aggiorna(() => nelCorpo = v),
            ),
          ],
          testo(host, 'Altri host del servizio', 'host',
              righe: 3,
              aiuto: 'Uno per riga, senza https://. Servono se accesso, API o file stanno su altri indirizzi: AURA non va in nessun posto che non '
                  'sia scritto qui.'),
          SwitchListTile(
            key: const ValueKey('acdat-rete-interna'),
            contentPadding: EdgeInsets.zero,
            title: const Text('Rete interna'),
            subtitle: const Text('Eccezione: ammette indirizzi privati e, solo verso quelli, http'),
            value: interna,
            onChanged: (v) => aggiorna(() => interna = v),
          ),
          testo(massimo, 'File più grande da prendere (MB)', 'massimo'),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Attivo'),
            value: attivo,
            onChanged: (v) => aggiorna(() => attivo = v),
          ),
        ])),
    salva: () async {
      final mb = int.tryParse(massimo.text.trim());
      if (mb == null || mb < 1) throw 'La dimensione massima è un numero di MB.';
      final corpo = {
        'nome': nome.text.trim(),
        'url_base': url.text.trim(),
        'tipo_accesso': tipo,
        'client_id': client.text.trim(),
        'ambito': ambito.text.trim(),
        'segreto_nel_corpo': nelCorpo,
        'host_ammessi': [for (final h in host.text.split(RegExp(r'[\s,;]+'))) if (h.isNotEmpty) h],
        'rete_interna': interna,
        'attivo': attivo,
        'massimo_mb': mb,
        if (segreto.text.isNotEmpty) 'segreto': segreto.text,
      };
      c == null ? await api.post('$percorsoAcdat/collegamenti', corpo) : await api.patch('$percorsoAcdat/collegamenti/${c['id']}', corpo);
    },
  );
}
