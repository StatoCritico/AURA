import 'package:flutter/material.dart';

import '../../stato/percorso.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'sigle_contratti.dart';

/// AURA – Amministrazione → Organizzazione → «Destinatari delle e-mail» (20/12/2026; pagina a sé dal 23/12): per ogni
/// tipo di e-mail che AURA manda (common/destinatari_email.py; il primo è «Attivatori»: chi riceve l'avviso che un
/// affidamento del modulo RUP è pronto) una scheda con gli utenti che la ricevono. Senza nessuno scelto vale il gruppo
/// di ripiego del tipo. Un tipo può limitare la scelta a un gruppo (`candidati` dell'API): gli Attivatori si scelgono solo
/// fra gli Amministrativi. Le sigle per i contratti vuote le compila AURA con le iniziali (common/contratti/sigle.py).
class DestinatariEmailPage extends StatefulWidget {
  const DestinatariEmailPage({super.key});

  @override
  State<DestinatariEmailPage> createState() => _DestinatariEmailPageState();
}

class _DestinatariEmailPageState extends State<DestinatariEmailPage> {
  static const _base = '/api/v1/amministrazione';
  List<Map<String, dynamic>>? _tipi;
  List<Map<String, dynamic>> _utenti = const [];
  final Map<String, Set<String>> _scelti = {};
  Map<String, dynamic> _sigle = {};
  Object? _errore;
  bool _salvataggio = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final api = apiDi(context);
      final risposta = await api.get('$_base/email-destinatari') as Map;
      final tipi = (risposta['tipi'] as List).cast<Map<String, dynamic>>();
      final utenti = (await api.get('$_base/utenti') as List).cast<Map<String, dynamic>>();
      if (!mounted) return;
      setState(() {
        _tipi = tipi;
        _sigle = (risposta['sigle'] as Map? ?? const {}).cast<String, dynamic>();
        _utenti = [for (final u in utenti) if (u['attivo'] != false) u];
        for (final t in tipi) {
          // scelti di prima fuori dal gruppo del tipo (es. Attivatori non più Amministrativi): non si ripropongono
          final ammessi = t['candidati'] is List ? {for (final c in t['candidati'] as List) '${c['id']}'} : null;
          _scelti['${t['codice']}'] = {
            for (final x in t['utenti'] as List)
              if (ammessi == null || ammessi.contains('$x')) '$x',
          };
        }
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _salva(String tipo) async {
    setState(() => _salvataggio = true);
    try {
      final r = await apiDi(context).put('$_base/email-destinatari/$tipo', {'utenti': _scelti[tipo]!.toList()});
      if (!mounted) return;
      setState(() => _tipi = ((r as Map)['tipi'] as List).cast<Map<String, dynamic>>());
      mostraMessaggio(context, 'Destinatari salvati');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvataggio = false);
    }
  }

  Future<void> _sigla(Map<String, dynamic> u) => chiediSigla(context, u,
      attuale: _sigle['${u['id']}'] as String?,
      salvata: (s) {
        if (mounted) setState(() => _sigle['${u['id']}'] = s);
      });

  /// Gli utenti fra cui si scelgono i destinatari del tipo [t]: quelli del suo gruppo (`candidati`, per gli
  /// Attivatori gli Amministrativi) o, se il tipo non limita la scelta, tutti gli utenti attivi.
  List<Map<String, dynamic>> _sceglibili(Map<String, dynamic> t) => t['candidati'] is List
      ? (t['candidati'] as List).cast<Map<String, dynamic>>()
      : _utenti;

  @override
  Widget build(BuildContext context) {
    final tipi = _tipi;
    if (_errore != null) return Center(child: Text('$_errore'));
    if (tipi == null) return const Center(child: CircularProgressIndicator());
    return DefaultTabController(
      length: tipi.length,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraNelPercorso(
          nomi: [for (final t in tipi) '${t['nome']}'],
          child: TabBar(isScrollable: true, tabAlignment: TabAlignment.start, tabs: [
            for (final t in tipi) Tab(key: Key('tipo-email-${t['codice']}'), text: '${t['nome']}'),
          ]),
        ),
        Expanded(child: TabBarView(children: [for (final t in tipi) _tipo(context, t)])),
      ]),
    );
  }

  Widget _tipo(BuildContext context, Map<String, dynamic> t) {
    final codice = '${t['codice']}';
    final scelti = _scelti[codice]!;
    final sceglibili = _sceglibili(t);
    return Align(
      alignment: Alignment.topLeft,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 820),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${t['descrizione']}'),
              const SizedBox(height: 4),
              Text(
                scelti.isEmpty
                    ? 'Nessuno scelto: ricevono gli utenti del gruppo ${t['ripiego'] ?? '—'} (${(t['effettivi'] as List).length})'
                    : 'Ricevono ${scelti.length} utenti scelti'
                        '${t['solo_gruppo'] != null ? ' (solo del gruppo ${t['solo_gruppo']})' : ''}',
                style: const TextStyle(fontStyle: FontStyle.italic),
              ),
              if (codice == 'attivatori')
                const Text('Sigla per i contratti: se è vuota AURA mette le iniziali di nome e cognome, quando sono di uno solo.'),
              if (sceglibili.isEmpty)
                Text('Nessun utente attivo${t['solo_gruppo'] == null ? '' : ' nel gruppo ${t['solo_gruppo']}'}',
                    style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ]),
          ),
          Expanded(
            child: ListView(children: [
              for (final u in sceglibili)
                CheckboxListTile(
                  key: Key('destinatario-$codice-${u['id']}'),
                  dense: true,
                  value: scelti.contains('${u['id']}'),
                  title: Text('${u['nome_completo'] ?? u['username']}'),
                  subtitle: Text('${u['email'] ?? 'senza e-mail'}'),
                  secondary: codice == 'attivatori'
                      ? TextButton(
                          key: Key('sigla-${u['id']}'),
                          onPressed: soloConsultazione(context) ? null : () => _sigla(u),
                          child: Text('Sigla: ${_sigle['${u['id']}'] ?? '—'}'),
                        )
                      : null,
                  onChanged: (v) => setState(() => v == true ? scelti.add('${u['id']}') : scelti.remove('${u['id']}')),
                ),
            ]),
          ),
          const Divider(height: 1),
          Padding(
            padding: const EdgeInsets.all(12),
            child: Align(
              alignment: Alignment.centerRight,
              child: AzioneModifica(
                child: FilledButton(
                  key: Key('salva-destinatari-$codice'),
                  onPressed: _salvataggio ? null : () => _salva(codice),
                  child: const Text('Salva'),
                ),
              ),
            ),
          ),
        ]),
      ),
    );
  }
}
