import 'dart:js_interop';
import 'dart:js_interop_unsafe';
import 'dart:typed_data';

import 'package:web/web.dart' as web;

import 'scelta_file.dart';

@JS('showDirectoryPicker')
external JSPromise<web.FileSystemDirectoryHandle> _scegli(JSObject opzioni);

bool get cartellaLocaleDisponibile => web.window.isSecureContext && globalContext.has('showDirectoryPicker');

/// La cartella scelta dall'utente, null se annulla. Il browser chiede il permesso di leggere e scrivere.
Future<CartellaLocale?> scegliCartellaLocale() async {
  try {
    final opzioni = JSObject()
      ..setProperty('id'.toJS, 'aura-firma'.toJS)
      ..setProperty('mode'.toJS, 'readwrite'.toJS);
    return CartellaLocale(await _scegli(opzioni).toDart);
  } catch (e) {
    if ('$e'.contains('AbortError')) return null;
    rethrow;
  }
}

class CartellaLocale {
  CartellaLocale(this._cartella);

  final web.FileSystemDirectoryHandle _cartella;

  String get nome => _cartella.name;

  Future<void> scrivi(String nome, Uint8List contenuto) async {
    final file = await _cartella.getFileHandle(nome, web.FileSystemGetFileOptions(create: true)).toDart;
    final flusso = await file.createWritable().toDart;
    await flusso.write(contenuto.toJS).toDart;
    await flusso.close().toDart;
  }

  /// I file della cartella e delle sue sottocartelle dirette, saltando quelli nascosti e quelli oltre [massimo] byte.
  Future<List<FileScelto>> leggi({int massimo = 50 * 1024 * 1024}) async {
    final uscita = <FileScelto>[];
    Future<void> visita(web.FileSystemDirectoryHandle c, int livello) async {
      final voci = c.callMethod<JSObject>('values'.toJS); // iteratore asincrono: package:web non lo espone
      while (true) {
        final passo = await voci.callMethod<JSPromise<JSObject>>('next'.toJS).toDart;
        if (passo.getProperty<JSBoolean?>('done'.toJS)?.toDart ?? false) return;
        final voce = passo.getProperty<web.FileSystemHandle>('value'.toJS);
        if (voce.name.startsWith('.') || voce.name.startsWith('~')) continue;
        if (voce.kind == 'directory') {
          if (livello == 0) await visita(voce as web.FileSystemDirectoryHandle, 1);
          continue;
        }
        final file = await (voce as web.FileSystemFileHandle).getFile().toDart;
        if (file.size > massimo) continue;
        uscita.add(FileScelto(voce.name, (await file.arrayBuffer().toDart).toDart.asUint8List()));
      }
    }

    await visita(_cartella, 0);
    return uscita;
  }
}
