import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../stato/auth_state.dart';
import '../comuni.dart';
import '../../util/scelta_file.dart';

/// Profilo dell'ente, comune a tutti i moduli: logo nei documenti generati,
/// caratteristiche dell'amministrazione, date all'LLM come contesto delle analisi, e testo per
/// l'assistenza agli utenti (pagina di accesso, menu dell'app, pagine di aiuto).
class ProfiloEntePage extends StatefulWidget {
  const ProfiloEntePage({super.key});

  @override
  State<ProfiloEntePage> createState() => _ProfiloEntePageState();
}

class _ProfiloEntePageState extends State<ProfiloEntePage> {
  late Future<Map<String, dynamic>> _profilo;
  Future<Uint8List>? _logo;
  final _caratteristiche = TextEditingController();
  final _assistenza = TextEditingController();
  final _benvenuto = TextEditingController();
  final _dichiarazione = TextEditingController();
  // territorio (migrazione 0118): codice fiscale, nome breve e vista d'apertura della mappa
  final _codiceFiscale = TextEditingController();
  final _territorio = TextEditingController();
  final _riquadro = [for (var i = 0; i < 4; i++) TextEditingController()]; // sud, ovest, nord, est
  bool _salvataggio = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _caratteristiche.dispose();
    _assistenza.dispose();
    _benvenuto.dispose();
    _dichiarazione.dispose();
    _codiceFiscale.dispose();
    _territorio.dispose();
    for (final c in _riquadro) {
      c.dispose();
    }
    super.dispose();
  }

  void _carica() {
    final api = apiDi(context);
    setState(() {
      _profilo = api.get('/api/v1/ente/profilo').then((v) {
        final p = v as Map<String, dynamic>;
        _caratteristiche.text = p['caratteristiche'] as String? ?? '';
        _assistenza.text = p['assistenza'] as String? ?? '';
        _benvenuto.text = p['benvenuto'] as String? ?? '';
        _dichiarazione.text = p['dichiarazione_accessibilita'] as String? ?? '';
        _codiceFiscale.text = p['codice_fiscale'] as String? ?? '';
        _territorio.text = p['territorio'] as String? ?? '';
        final r = p['mappa_riquadro'];
        final valori = r is List && r.length == 2 ? [...(r[0] as List), ...(r[1] as List)] : const [];
        for (var i = 0; i < 4; i++) {
          _riquadro[i].text = i < valori.length ? '${valori[i]}' : '';
        }
        _logo = p['logo'] == true ? api.getBytes('/api/v1/ente/logo') : null;
        return p;
      });
    });
  }

  /// Riquadro della mappa dai quattro campi: null se sono tutti vuoti, eccezione se incompleto.
  static List<List<double>>? riquadroDaTesti(List<String> testi) {
    final t = [for (final x in testi) x.trim().replaceAll(',', '.')];
    if (t.every((x) => x.isEmpty)) return null;
    final n = [for (final x in t) double.tryParse(x)];
    if (n.any((x) => x == null)) throw const FormatException('Indica sud, ovest, nord ed est in gradi decimali');
    return [
      [n[0]!, n[1]!],
      [n[2]!, n[3]!],
    ];
  }

  Future<void> _salvaTerritorio() async {
    List<List<double>>? riquadro;
    try {
      riquadro = riquadroDaTesti([for (final c in _riquadro) c.text]);
    } on FormatException catch (e) {
      mostraErrore(context, e.message);
      return;
    }
    await _salva({
      'codice_fiscale': _codiceFiscale.text.trim(),
      'territorio': _territorio.text.trim(),
      'mappa_riquadro': riquadro,
    });
  }

  /// Salva solo i campi indicati (gli altri restano come sono).
  Future<void> _salva(Map<String, Object?> campi) async {
    setState(() => _salvataggio = true);
    try {
      await apiDi(context).put('/api/v1/ente/profilo', campi);
      if (mounted) mostraMessaggio(context, 'Profilo dell\'ente salvato');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvataggio = false);
    }
  }

  Future<void> _caricaLogo() async {
    final file = await scegliFile(['png', 'jpg', 'jpeg']);
    if (file == null || !mounted) return;
    try {
      await apiDi(context).postMultipart(
        '/api/v1/ente/logo',
        campi: {},
        campoFile: 'file',
        bytes: file.bytes,
        nomeFile: file.name,
      );
      if (!mounted) return;
      context.read<AuthState>().impostaLogo(file.bytes);
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _eliminaLogo() async {
    if (!await conferma(context, 'Togliere il logo?', 'I documenti generati non avranno il logo.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete('/api/v1/ente/logo');
      if (!mounted) return;
      context.read<AuthState>().impostaLogo(null);
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Caricamento<Map<String, dynamic>>(
      future: _profilo,
      riprova: _carica,
      builder: (context, profilo) => ListView(padding: const EdgeInsets.all(16), children: [
        Sezione(
          titolo: 'Logo',
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Immagine PNG o JPEG (al massimo 2 MB) riportata in testa ai documenti '
                'generati, come le schede e i verbali della trasparenza, e usata come icona e sfondo dell\'app.'),
            const SizedBox(height: 12),
            if (_logo != null)
              FutureBuilder<Uint8List>(
                future: _logo,
                builder: (context, s) => s.hasData
                    ? Image.memory(s.data!, height: 96, fit: BoxFit.contain, alignment: Alignment.centerLeft)
                    : const SizedBox(height: 96),
              )
            else
              const Text('Nessun logo caricato.'),
            const SizedBox(height: 8),
            Wrap(spacing: 8, children: [
              OutlinedButton.icon(
                onPressed: _caricaLogo,
                icon: const Icon(Icons.upload_file),
                label: Text(_logo == null ? 'Carica il logo' : 'Sostituisci'),
              ),
              if (_logo != null) TextButton(onPressed: _eliminaLogo, child: const Text('Togli')),
            ]),
          ]),
        ),
        Sezione(
          titolo: 'Caratteristiche dell\'amministrazione',
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Descrizione dell\'ente usata come contesto nelle analisi con l\'IA: tipo di '
                'amministrazione, dimensione, organi, società partecipate, obblighi che non la '
                'riguardano...'),
            const SizedBox(height: 12),
            TextField(
              controller: _caratteristiche,
              minLines: 5,
              maxLines: 15,
              maxLength: 10000,
              decoration: InputDecoration(labelText: profilo['nome'] as String),
            ),
            Align(
              alignment: Alignment.centerLeft,
              child: FilledButton.icon(
                onPressed: _salvataggio ? null : () => _salva({'caratteristiche': _caratteristiche.text}),
                icon: const Icon(Icons.save),
                label: const Text('Salva'),
              ),
            ),
          ]),
        ),
        Sezione(
          titolo: 'Assistenza agli utenti',
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Frase mostrata dove l\'utente può aver bisogno di aiuto: pagina di accesso ("Serve aiuto?"), '
                'voce Assistenza del menu dell\'utente, pagina della normativa della trasparenza. Indirizzi email e '
                'link diventano cliccabili. Vuoto: non compare da nessuna parte.'),
            const SizedBox(height: 12),
            TextField(
              controller: _assistenza,
              minLines: 2,
              maxLines: 6,
              maxLength: 2000,
              decoration: const InputDecoration(
                labelText: 'Testo per l\'assistenza',
                hintText: 'es. Per assistenza scrivi a supporto@ente.it o chiama l\'interno 1234',
              ),
            ),
            Align(
              alignment: Alignment.centerLeft,
              child: FilledButton.icon(
                onPressed: _salvataggio ? null : () => _salva({'assistenza': _assistenza.text}),
                icon: const Icon(Icons.save),
                label: const Text('Salva'),
              ),
            ),
          ]),
        ),
        Sezione(
          titolo: 'Messaggio nella pagina iniziale',
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Compare in evidenza nella Home di tutti gli utenti dell\'ente, subito dopo l\'accesso: '
                'per esempio una scadenza o un avviso. Indirizzi email e link diventano cliccabili. Vuoto: non compare.'),
            const SizedBox(height: 12),
            TextField(
              controller: _benvenuto,
              minLines: 2,
              maxLines: 6,
              maxLength: 2000,
              decoration: const InputDecoration(
                labelText: 'Messaggio',
                hintText: 'es. Entro il 31 gennaio va completato il monitoraggio delle misure anticorruzione',
              ),
            ),
            Align(
              alignment: Alignment.centerLeft,
              child: FilledButton.icon(
                onPressed: _salvataggio ? null : () => _salva({'benvenuto': _benvenuto.text}),
                icon: const Icon(Icons.save),
                label: const Text('Salva'),
              ),
            ),
          ]),
        ),
        Sezione(
          titolo: 'Territorio',
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Codice fiscale dell\'ente (proposto negli import del censimento MEF e dei contratti ANAC in '
                'Archivi), nome breve del territorio (pulsante della mappa del Patrimonio che torna alla vista '
                'd\'insieme) e vista d\'apertura della mappa in gradi decimali. Vuoti: «Territorio» e l\'Italia intera.'),
            const SizedBox(height: 12),
            TextField(
              controller: _codiceFiscale,
              maxLength: 16,
              decoration: const InputDecoration(labelText: 'Codice fiscale dell\'ente', hintText: 'es. 01234567890'),
            ),
            TextField(
              controller: _territorio,
              maxLength: 100,
              decoration: const InputDecoration(labelText: 'Nome breve del territorio', hintText: 'es. Provincia'),
            ),
            Wrap(spacing: 12, runSpacing: 8, children: [
              for (final (i, etichetta) in const [(0, 'Sud'), (1, 'Ovest'), (2, 'Nord'), (3, 'Est')])
                SizedBox(
                  width: 140,
                  child: TextField(
                    key: ValueKey('riquadro-$i'),
                    controller: _riquadro[i],
                    keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
                    decoration: InputDecoration(labelText: etichetta, hintText: 'gradi'),
                  ),
                ),
            ]),
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: FilledButton.icon(
                onPressed: _salvataggio ? null : _salvaTerritorio,
                icon: const Icon(Icons.save),
                label: const Text('Salva'),
              ),
            ),
          ]),
        ),
        Sezione(
          titolo: 'Dichiarazione di accessibilità',
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Indirizzo della dichiarazione di accessibilità dell\'ente (compilata su form.agid.gov.it): '
                'compare in fondo alle pagine pubbliche per i cittadini, insieme al modulo per segnalare un problema '
                'di accessibilità. Le segnalazioni arrivano in "Ricerche e feedback".'),
            const SizedBox(height: 12),
            TextField(
              controller: _dichiarazione,
              keyboardType: TextInputType.url,
              decoration: const InputDecoration(
                labelText: 'Indirizzo della dichiarazione',
                hintText: 'https://form.agid.gov.it/view/...',
              ),
            ),
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: FilledButton.icon(
                onPressed: _salvataggio ? null : () => _salva({'dichiarazione_accessibilita': _dichiarazione.text.trim()}),
                icon: const Icon(Icons.save),
                label: const Text('Salva'),
              ),
            ),
          ]),
        ),
      ]),
    );
  }
}
