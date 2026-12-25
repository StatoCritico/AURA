import 'dart:async';

import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune.dart';
import 'prezzari_comune.dart';

/// I siti ufficiali dei prezzari regionali: tutti controllati una notte alla settimana, quelli accesi anche scaricati.
class FontiPrezzari extends StatefulWidget {
  const FontiPrezzari({super.key, required this.stato, required this.apri});

  final StatoPrezzari stato;
  final ValueChanged<String> apri;

  @override
  State<FontiPrezzari> createState() => _FontiPrezzariState();
}

class _FontiPrezzariState extends State<FontiPrezzari> {
  static const _base = '$basePrezzari/fonti';
  List<Dati>? _fonti;
  int _ora = -1, _giorno = 7;
  static const _giorni = ['ogni notte', 'ogni lunedì', 'ogni martedì', 'ogni mercoledì', 'ogni giovedì', 'ogni venerdì', 'ogni sabato', 'ogni domenica'];
  Object? _errore;
  Timer? _attesa;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    super.dispose();
  }

  bool _lavora(Dati f) =>
      f['in_corso'] == true || (f['edizioni'] as List).any((e) => (e as Dati)['stato'] == 'in_coda' || '${e['messaggio']}'.startsWith('Lettura in corso'));

  Future<void> _carica() async {
    _attesa?.cancel();
    final prima = (_fonti ?? const <Dati>[]).any(_lavora);
    try {
      final r = await widget.stato.api.get(_base) as Dati;
      if (!mounted) return;
      setState(() {
        _fonti = (r['fonti'] as List).cast<Dati>();
        _ora = r['ora'] as int;
        _giorno = r['giorno'] as int? ?? 0;
        _errore = null;
      });
      final adesso = _fonti!.any(_lavora);
      if (prima && !adesso) await widget.stato.carica();
      if (adesso && mounted) _attesa = Timer(const Duration(seconds: 15), _carica);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _fai(Future<Object?> Function() azione) async {
    try {
      await azione();
      await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  void _scegli(Dati f, {bool? attiva, bool? importa, String? variante}) => _fai(() => widget.stato.api.put('$_base/${f['sigla']}', {
        'attiva': attiva ?? f['attiva'],
        'importa': importa ?? f['importa'],
        'variante': variante ?? f['variante'],
      }));

  Future<void> _accendiTutte(List<Dati> spente) async {
    final automatiche = [for (final f in spente) if (f['automatica'] == true) f];
    if (!await conferma(context, 'Accendi tutte le Regioni',
            'AURA scarica i prezzari di ${automatiche.length} Regioni e Province e li aggiunge: ci vogliono alcune ore e ogni prezzario occupa decine di migliaia di voci. Dove c\'è un file per zona, scegli poi la zona.') ||
        !mounted) {
      return;
    }
    await _fai(() async {
      for (final f in automatiche) {
        await widget.stato.api.put('$_base/${f['sigla']}', {'attiva': true, 'importa': f['importa'], 'variante': f['variante']});
      }
      return null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final testi = Theme.of(context).textTheme;
    final fonti = _fonti ?? const <Dati>[];
    final accese = [for (final f in fonti) if (f['attiva'] == true) f];
    final spente = [for (final f in fonti) if (f['attiva'] != true && f['controllabile'] == true) f];
    final aMano = [for (final f in fonti) if (f['controllabile'] != true) f];
    return ListView(padding: const EdgeInsets.all(16), children: [
      Text(
          'AURA controlla le pagine ufficiali ${_ora < 0 ? 'solo su richiesta' : '${_giorni[_giorno.clamp(0, 7)]} dalle $_ora di notte'}, per tutte le Regioni. Di quelle accese scarica '
          'l\'edizione nuova, o il file corretto, e la aggiunge ai prezzari senza toccare quelli che ci sono; delle altre avvisa soltanto. Le novità arrivano per e-mail.',
          style: testi.bodyMedium),
      const SizedBox(height: 12),
      if (_errore != null)
        Row(children: [
          Expanded(child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
          TextButton(onPressed: _carica, child: const Text('Riprova')),
        ])
      else if (_fonti == null)
        const LinearProgressIndicator(),
      if (_fonti != null && accese.isEmpty) const Text('Nessuna fonte accesa: accendi quella della tua Regione.'),
      if (spente.any((f) => f['automatica'] == true))
        Align(
          alignment: Alignment.centerLeft,
          child: AzioneModifica(
            child: OutlinedButton.icon(
                key: const ValueKey('accendi-tutte'), onPressed: () => _accendiTutte(spente), icon: const Icon(Icons.cloud_download_outlined), label: const Text('Accendi tutte le Regioni')),
          ),
        ),
      if (fonti.isNotEmpty)
        Align(
          alignment: Alignment.centerLeft,
          child: ScaricaTabella.mappe(titolo: 'Fonti dei prezzari', elenco: fonti, colonne: const {
            'Territorio': 'territorio', 'Accesa': 'attiva', 'Controllabile': 'controllabile', 'Ultimo controllo': 'ultimo_controllo', 'Esito': 'esito', 'Messaggio': 'messaggio', 'Pagina': 'pagina',
          }),
        ),
      const SizedBox(height: 8),
      for (final f in accese) _scheda(f),
      if (spente.isNotEmpty) _titolo('Solo controllate: AURA avvisa e non scarica'),
      for (final f in spente) _scheda(f),
      if (aMano.isNotEmpty) _titolo('Da scaricare a mano'),
      for (final f in aMano) _scheda(f),
    ]);
  }

  Widget _titolo(String t) => Padding(padding: const EdgeInsets.fromLTRB(4, 16, 4, 4), child: Text(t, style: Theme.of(context).textTheme.titleMedium));

  Widget _scheda(Dati f) {
    final testi = Theme.of(context).textTheme;
    final colori = Theme.of(context).colorScheme;
    final attiva = f['attiva'] == true, controllabile = f['controllabile'] == true, si = !soloConsultazione(context);
    final edizioni = (f['edizioni'] as List).cast<Dati>();
    final varianti = (f['varianti'] as List).cast<String>();
    final errore = f['esito'] == 'errore';
    return Card(
      key: ValueKey('fonte-${f['sigla']}'),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 12, 12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text('${f['territorio']}', style: testi.titleMedium)),
            if (controllabile)
              Semantics(
                label: 'Scarica ${f['territorio']}',
                child: Switch(key: ValueKey('attiva-${f['sigla']}'), value: attiva, onChanged: si ? (v) => _scegli(f, attiva: v) : null),
              ),
          ]),
          if (f['cadenza'] != null) Text('Uscita: ${f['cadenza']}', style: testi.bodySmall),
          if (f['automatica'] != true) Text('${f['motivo']}.${controllabile ? ' AURA avvisa quando compare un anno nuovo.' : ''}', style: testi.bodySmall),
          if (f['provata'] != true) Text('Sito non ancora provato: controlla l\'esito del primo controllo.', style: testi.bodySmall),
          if (controllabile) ...[
            const SizedBox(height: 4),
            if (_lavora(f))
              Text('Lavoro in corso: di solito parte entro un minuto e può durarne alcuni.', style: testi.bodyMedium)
            else if (f['ultimo_controllo'] != null)
              Text('Ultimo controllo: ${_quando(f['ultimo_controllo'])}${f['esito'] == 'invariata' ? ', nessuna novità' : ''}', style: testi.bodyMedium),
            if (f['messaggio'] != null && !_lavora(f)) Text('${f['messaggio']}', style: testi.bodyMedium?.copyWith(color: errore ? colori.error : null)),
            if (attiva && varianti.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 320),
                  child: DropdownButtonFormField<String>(
                    key: ValueKey('zona-${f['sigla']}-${f['variante']}'),
                    initialValue: varianti.contains(f['variante']) ? f['variante'] as String : null,
                    isExpanded: true,
                    decoration: const InputDecoration(labelText: 'Zona', isDense: true, border: OutlineInputBorder()),
                    items: [for (final v in varianti) DropdownMenuItem(value: v, child: Text(_zona(v)))],
                    onChanged: si ? (v) => _scegli(f, variante: v) : null,
                  ),
                ),
              ),
            if (attiva && f['automatica'] == true)
              CheckboxListTile(
                value: f['importa'] == true,
                contentPadding: EdgeInsets.zero,
                dense: true,
                controlAffinity: ListTileControlAffinity.leading,
                title: const Text('Aggiungi da sola ai prezzari le edizioni lette senza dubbi'),
                onChanged: si ? (v) => _scegli(f, importa: v) : null,
              ),
          ],
          for (final e in edizioni) _edizione(f, e),
          const SizedBox(height: 4),
          Wrap(spacing: 8, runSpacing: 4, children: [
            if (controllabile)
              AzioneModifica(
                child: OutlinedButton.icon(
                  key: ValueKey('controlla-${f['sigla']}'),
                  onPressed: _lavora(f) ? null : () => _fai(() => widget.stato.api.post('$_base/${f['sigla']}/controlla', const {})),
                  icon: const Icon(Icons.refresh),
                  label: const Text('Controlla ora'),
                ),
              ),
            TextButton.icon(onPressed: () => launchUrl(Uri.parse('${f['pagina']}'), webOnlyWindowName: '_blank'), icon: const Icon(Icons.open_in_new, size: 18), label: const Text('Pagina ufficiale')),
            if (f['condizioni_url'] != null) TextButton(onPressed: () => launchUrl(Uri.parse('${f['condizioni_url']}'), webOnlyWindowName: '_blank'), child: const Text('Condizioni d\'uso')),
          ]),
          if (f['condizioni'] != null) Text('Condizioni d\'uso: ${f['condizioni']}', style: testi.bodySmall),
        ]),
      ),
    );
  }

  Widget _edizione(Dati f, Dati e) {
    final testi = Theme.of(context).textTheme;
    final stato = '${e['stato']}';
    final (icona, testo) = switch (stato) {
      'importata' => (Icons.check_circle_outline, 'fra i prezzari'),
      'in_coda' => (Icons.hourglass_empty, 'importazione in corso'),
      'da_vedere' => (Icons.error_outline, 'da controllare'),
      'annunciata' => (Icons.campaign_outlined, f['automatica'] == true ? 'sul sito' : 'da scaricare a mano'),
      'ignorata' => (Icons.visibility_off_outlined, 'ignorata'),
      _ => (Icons.download_done_outlined, 'scaricata'),
    };
    final presente = widget.stato.conId(e['prezzario_id'] as String?) != null;
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(icona, size: 20),
        const SizedBox(width: 8),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(
                [
                  'Edizione ${e['anno']}${e['motivo'] == 'corretta' ? ', file corretto' : ''}',
                  if (e['variante'] != null) _zona('${e['variante']}'),
                  testo,
                  if (e['voci'] != null) '${euro(e['voci'], decimali: 0)} voci',
                ].join(' · '),
                style: testi.bodyMedium),
            Text('Trovata il ${giorno(e['trovata_il'])}${e['messaggio'] == null ? '' : '. ${e['messaggio']}'}', style: testi.bodySmall),
            Wrap(spacing: 4, children: [
              if (presente) TextButton(onPressed: () => widget.apri('${e['prezzario_id']}'), child: const Text('Cerca voci')),
              if (stato == 'scaricata' || stato == 'da_vedere' || stato == 'ignorata')
                AzioneModifica(
                  child: TextButton(
                      key: ValueKey('importa-${e['id']}'), onPressed: () => _fai(() => widget.stato.api.post('$_base/edizioni/${e['id']}/importa', const {})), child: const Text('Importa')),
                ),
              if ((e['file'] as List).isNotEmpty)
                AzioneModifica(
                  child: TextButton(
                      onPressed: () => salvaFile(widget.stato.api, '$_base/edizioni/${e['id']}/file', (e['file'] as List).length == 1 ? '${(e['file'] as List).single}' : 'prezzario_${f['sigla']}_${e['anno']}.zip'),
                      child: const Text('Scarica il file')),
                ),
              if (stato == 'scaricata' || stato == 'da_vedere' || stato == 'annunciata')
                AzioneModifica(child: TextButton(onPressed: () => _fai(() => widget.stato.api.post('$_base/edizioni/${e['id']}/ignora', const {})), child: const Text('Ignora'))),
            ]),
          ]),
        ),
      ]),
    );
  }

  String _zona(String v) => v.split('-').map((p) => p.isEmpty ? p : p[0].toUpperCase() + p.substring(1)).join(' ');

  String _quando(Object? v) {
    final d = DateTime.tryParse('$v');
    return d == null ? '–' : '${giorno(v)} alle ${d.hour}:${'${d.minute}'.padLeft(2, '0')}';
  }
}
