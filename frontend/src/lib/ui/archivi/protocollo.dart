import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../procedimento/procedimento_api.dart' show dataOra;

/// Archivi → Server MCP → «Protocollo» (progettazione/aura_corrispondenza.md): web service SOAP del protocollo,
/// accesso e prova. AURA legge soltanto. Si attiva dopo una prova riuscita. API: /api/v1/protocollo.
class ProtocolloPanel extends StatefulWidget {
  const ProtocolloPanel({super.key});

  @override
  State<ProtocolloPanel> createState() => _ProtocolloPanelState();
}

class _ProtocolloPanelState extends State<ProtocolloPanel> {
  static const _percorso = '/api/v1/protocollo/impostazioni';
  static const _nomi = {
    'url': 'Indirizzo del web service',
    'utente': 'Utente',
    'ruolo': 'Ruolo',
    'codice_amministrazione': 'Codice amministrazione',
    'codice_aoo': 'Codice AOO',
  };

  Map<String, dynamic>? _d;
  Object? _errore;
  bool _occupato = false;
  Map<String, dynamic>? _prova;
  late final Map<String, TextEditingController> _campi = {for (final k in _nomi.keys) k: TextEditingController()};
  final _cid = TextEditingController(), _numero = TextEditingController(), _anno = TextEditingController();

  @override
  void initState() {
    super.initState();
    _esegui(() => apiDi(context).get(_percorso));
  }

  @override
  void dispose() {
    for (final c in [..._campi.values, _cid, _numero, _anno]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<bool> _esegui(Future<Object?> Function() azione) async {
    setState(() => _occupato = true);
    try {
      final d = (await azione() as Map).cast<String, dynamic>();
      if (!mounted) return false;
      setState(() {
        _d = d;
        _errore = null;
        for (final e in _campi.entries) {
          e.value.text = '${d[e.key] ?? ''}';
        }
        _cid.clear();
      });
      return true;
    } catch (e) {
      if (mounted) _d == null ? setState(() => _errore = e) : mostraErrore(context, e);
      return false;
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<bool> _salva() => _esegui(() => apiDi(context).put(_percorso, {
        for (final e in _campi.entries) e.key: e.value.text.trim(),
        if (_cid.text.trim().isNotEmpty) 'cid': _cid.text.trim(),
      }));

  Future<void> _provaOra() async {
    setState(() => _prova = null);
    if (!await _salva() || !mounted) return;
    setState(() => _occupato = true);
    try {
      final r = await apiDi(context).post('/api/v1/protocollo/prova', {'anno': int.tryParse(_anno.text.trim()), 'numero': int.tryParse(_numero.text.trim())});
      if (mounted) setState(() => _prova = (r as Map).cast<String, dynamic>());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (mounted) await _esegui(() => apiDi(context).get(_percorso));
  }

  @override
  Widget build(BuildContext context) {
    final d = _d;
    if (_errore != null) return Text('Impostazioni del protocollo non disponibili: $_errore');
    if (d == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    final tema = Theme.of(context);
    final numero = _prova?['numero'] as Map?;
    return Sezione(
      titolo: 'Collegamento al protocollo',
      azioni: [
        Tooltip(
          message: d['attivo'] == true ? 'Attivo' : 'Disattivato: si attiva dopo una prova riuscita',
          child: AzioneModifica(
            child: Switch(
              value: d['attivo'] == true,
              onChanged: _occupato ? null : (v) => _esegui(() => apiDi(context).put(_percorso, {'attivo': v})),
            ),
          ),
        ),
      ],
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('AURA legge il protocollo e non scrive mai. Servono l\'indirizzo del servizio SOAP e un\'utenza di sola lettura, da chiedere a chi '
            'gestisce il protocollo.'),
        const SizedBox(height: 8),
        Wrap(spacing: 16, runSpacing: 8, children: [
          for (final e in _campi.entries)
            SizedBox(width: e.key == 'url' ? 460 : 220, child: TextField(controller: e.value, decoration: InputDecoration(labelText: _nomi[e.key]))),
          SizedBox(
            width: 260,
            child: TextField(
              controller: _cid,
              obscureText: true,
              decoration: InputDecoration(labelText: 'Connessione (CID)', helperText: d['cid_impostato'] == true ? 'Salvata; scrivi solo per cambiarla' : 'Si salva cifrata'),
            ),
          ),
        ]),
        const SizedBox(height: 8),
        Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.end, children: [
          AzioneModifica(child: OutlinedButton(onPressed: _occupato ? null : _salva, child: const Text('Salva'))),
          SizedBox(
              width: 170,
              child: TextField(controller: _numero, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: 'Numero noto (prova)'))),
          SizedBox(width: 90, child: TextField(controller: _anno, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: 'Anno'))),
          AzioneModifica(
            child: FilledButton.icon(
                onPressed: _occupato ? null : _provaOra, icon: const Icon(Icons.wifi_tethering), label: const Text('Salva e prova')),
          ),
        ]),
        if (_prova != null) ...[
          const SizedBox(height: 8),
          Text(
            _prova!['ok'] == true ? 'Il servizio risponde. Letture disponibili: ${(_prova!['operazioni'] as List).join(', ')}' : '${_prova!['errore']}',
            style: _prova!['ok'] == true ? null : TextStyle(color: tema.colorScheme.error),
          ),
          if (numero != null)
            Text(numero['trovato'] == true
                ? 'Il numero c\'è, del ${formatData(numero['data'])}: controlla che la data sia giusta.'
                : 'Il numero indicato non c\'è nel protocollo.'),
        ],
        if (d['ultimo_giro'] != null) Text('Ultimo giro: ${dataOra(d['ultimo_giro'])}'),
        if (d['messaggio'] != null) Text('${d['messaggio']}', style: d['errore'] == true ? TextStyle(color: tema.colorScheme.error) : null),
      ]),
    );
  }
}
