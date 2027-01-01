import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import 'comuni_bim.dart';
import 'immagine_dati.dart';
import 'persona.dart';
import 'stato_bim.dart';

/// Vocabolari delle segnalazioni: quelli dell'app; un file .bcfzip può portarne altri, che si mostrano come sono.
const tipiSegnalazione = <String, String>{
  'Problema': 'Problema',
  'Interferenza': 'Interferenza',
  'Richiesta': 'Richiesta',
  'Osservazione': 'Osservazione',
  'Errore': 'Errore',
};
const statiSegnalazione = <String, String>{
  'Aperta': 'Aperta',
  'In corso': 'In corso',
  'Da verificare': 'Da verificare',
  'Risolta': 'Risolta',
  'Chiusa': 'Chiusa',
};
const prioritaSegnalazione = <String, String>{'Alta': 'Alta', 'Media': 'Media', 'Bassa': 'Bassa'};

/// Il modulo di una segnalazione, nuova ([id] null) o da modificare. true se salvata. [indirizzo] e [inizio]: per quelle che nascono
/// da un'altra pagina (il giornale), dove si manda la nuova e che cosa mostrare sopra i campi.
Future<bool> apriModuloSegnalazione(BuildContext context,
    {Riga dati = const {}, String? id, Riga insieme = const {}, String? indirizzo, Widget Function(void Function(VoidCallback) aggiorna)? inizio}) async {
  final api = apiDi(context);
  final stato = context.read<StatoBim>();
  final titolo = TextEditingController(text: testoDi(dati['titolo']));
  final descrizione = TextEditingController(text: testoDi(dati['descrizione']));
  var assegnato = PersonaScelta(id: dati['assegnato_id'] as String?, nome: testoDi(dati['assegnato_a']));
  final etichette = TextEditingController(text: vociDi(dati['etichette']).join(', '));
  var tipo = dati['tipo'] as String? ?? 'Osservazione';
  var st = dati['stato'] as String? ?? 'Aperta';
  var priorita = dati['priorita'] as String?;
  var scadenza = daIso(dati['scadenza'] as String?);
  final immagine = insieme['immagine'] as String?;
  const spazio = SizedBox(height: 12);
  return apriModulo(
    context,
    titolo: id == null ? 'Nuova segnalazione' : 'Modifica la segnalazione',
    contenuto: (context, aggiorna) => LiberaAllaFine([titolo, descrizione, etichette],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (immagine != null) ...[
            ImmagineDati(immagine, altezza: 180),
            spazio,
          ],
          if (inizio != null) ...[inizio(aggiorna), spazio],
          TextField(
            key: const ValueKey('segnalazione-titolo'),
            controller: titolo,
            decoration: const InputDecoration(labelText: 'Titolo', isDense: true),
          ),
          spazio,
          TextField(
            controller: descrizione,
            minLines: 3,
            maxLines: 8,
            decoration: const InputDecoration(labelText: 'Descrizione', isDense: true),
          ),
          spazio,
          SceltaBim(etichetta: 'Tipo', valore: tipo, voci: tipiSegnalazione, onCambia: (v) => aggiorna(() => tipo = v ?? tipo)),
          spazio,
          SceltaBim(etichetta: 'Stato', valore: st, voci: statiSegnalazione, onCambia: (v) => aggiorna(() => st = v ?? st)),
          spazio,
          SceltaBim(
            etichetta: 'Priorità',
            tutti: 'Non indicata',
            valore: priorita,
            voci: prioritaSegnalazione,
            onCambia: (v) => aggiorna(() => priorita = v),
          ),
          spazio,
          CampoPersona(
            key: const ValueKey('segnalazione-assegnata'),
            etichetta: 'Assegnata a',
            libero: true,
            valore: assegnato,
            onCambia: (p) => assegnato = p,
          ),
          spazio,
          CampoData(etichetta: 'Scadenza', valore: scadenza, onCambia: (d) => aggiorna(() => scadenza = d)),
          spazio,
          TextField(
            controller: etichette,
            decoration: const InputDecoration(labelText: 'Etichette, separate da virgola', isDense: true),
          ),
        ])),
    salva: () async {
      if (titolo.text.trim().isEmpty) throw 'Scrivi il titolo della segnalazione.';
      String? oNulla(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();
      final corpo = <String, Object?>{
        'titolo': titolo.text.trim(),
        'descrizione': oNulla(descrizione),
        'tipo': tipo,
        'stato': st,
        'priorita': priorita,
        'assegnato_a': assegnato.nome.isEmpty ? null : assegnato.nome,
        'assegnato_id': assegnato.id,
        'scadenza': scadenza == null ? null : isoData(scadenza!),
        'etichette': [for (final e in etichette.text.split(',')) if (e.trim().isNotEmpty) e.trim()],
      };
      if (id != null) {
        await api.patch('$percorsoBim/segnalazioni/$id', corpo);
      } else {
        await api.post(indirizzo ?? '$percorsoBim/segnalazioni', {
          'sede_id': stato.sede?['id'],
          'versioni': [for (final m in stato.aperti) m.versione],
          ...corpo,
          for (final e in insieme.entries) if (e.key != 'immagine') e.key: e.value,
        });
      }
    },
  );
}

/// Dal visualizzatore («Segnala»): la vista BCF di adesso con la sua immagine.
Future<void> nuovaSegnalazioneDaVista(BuildContext context, {required Object? bcf, String? immagine}) async {
  // l'immagine nella forma della BCF API: {snapshot_type, snapshot_data} con il solo base64
  final foto = immagine == null || !immagine.contains(',')
      ? null
      : {'snapshot_type': immagine.contains('image/jpeg') ? 'jpg' : 'png', 'snapshot_data': immagine.substring(immagine.indexOf(',') + 1)};
  final vista = <String, Object?>{...oggettoDi(bcf), 'snapshot': ?foto};
  final ok = await apriModuloSegnalazione(context, insieme: {'viste': [vista], 'immagine': immagine});
  if (ok && context.mounted) mostraMessaggio(context, 'Segnalazione creata: è in Cantiere e BCF');
}

/// Una data con il calendario e «Togli».
class CampoData extends StatelessWidget {
  const CampoData({super.key, required this.etichetta, required this.valore, required this.onCambia});

  final String etichetta;
  final DateTime? valore;
  final ValueChanged<DateTime?>? onCambia;

  @override
  Widget build(BuildContext context) => InkWell(
        onTap: onCambia == null
            ? null
            : () async {
                final d = await scegliData(context, valore);
                if (d != null) onCambia!(d);
              },
        child: InputDecorator(
          decoration: InputDecoration(
            labelText: etichetta,
            isDense: true,
            floatingLabelBehavior: FloatingLabelBehavior.always,
            suffixIcon: valore == null || onCambia == null
                ? const Icon(Icons.calendar_month_outlined, size: 18)
                : IconButton(tooltip: 'Togli: $etichetta', icon: const Icon(Icons.clear, size: 18), onPressed: () => onCambia!(null)),
          ),
          child: Text(valore == null ? '–' : formatData(isoData(valore!))),
        ),
      );
}
