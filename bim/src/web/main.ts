import { App } from "./app";
import { ascolta, inFinestra, invia, ricordata } from "./messaggi";
import { h, messaggioErrore } from "./ui/dom";

const radice = document.getElementById("app")!;
try {
  const app = new App(radice);
  let arrivato = false;
  ascolta((m) => {
    arrivato = true;
    app.ricevi(m);
  });
  // solo nelle prove (VITE_PROVA=1): il calcolo delle finestre senza passare dall'interfaccia
  if (import.meta.env.VITE_PROVA) void import("./adattatore/finestre").then((f) => Object.assign(window, { provaFinestre: f, provaApp: app }));
  invia({ tipo: "pronto" });
  if (inFinestra) {
    // la pagina di partenza risponde subito; se non c'è più si riparte da ciò che questa finestra aveva aperto
    setTimeout(() => {
      if (arrivato) return;
      const m = ricordata();
      if (m) app.ricevi(m);
      else radice.replaceChildren(h("p", { class: "fatale" }, "Chiudi questa finestra e riaprila dal visualizzatore di AURA, con «Apri a pieno schermo»."));
    }, 2000);
  }
} catch (e) {
  // il caso più frequente: WebGL spento o scheda grafica non disponibile
  const messaggio = /webgl|context/i.test(messaggioErrore(e))
    ? "Il browser non riesce a disegnare in 3D (WebGL non disponibile). Controlla l'accelerazione grafica o prova un altro browser."
    : `Il visualizzatore non parte: ${messaggioErrore(e)}`;
  radice.replaceChildren(h("p", { class: "fatale", role: "alert" }, messaggio));
  invia({ tipo: "errore", messaggio });
  console.error(e);
}
