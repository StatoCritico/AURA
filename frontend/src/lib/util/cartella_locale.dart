// Una cartella del computer in cui scrivere e rileggere i documenti da firmare (File System Access API: Chrome ed Edge, in
// https). Con gli altri browser, e fuori dal browser, [cartellaLocaleDisponibile] è falso e resta lo ZIP.
export 'cartella_locale_vm.dart' if (dart.library.js_interop) 'cartella_locale_web.dart';
