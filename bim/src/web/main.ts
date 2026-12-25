import { App } from "./app";
import { ascolta, invia } from "./messaggi";
import { h, messaggioErrore } from "./ui/dom";

const radice = document.getElementById("app")!;
try {
  const app = new App(radice);
  ascolta((m) => app.ricevi(m));
  invia({ tipo: "pronto" });
} catch (e) {
  // il caso più frequente: WebGL spento o scheda grafica non disponibile
  const messaggio = /webgl|context/i.test(messaggioErrore(e))
    ? "Il browser non riesce a disegnare in 3D (WebGL non disponibile). Controlla l'accelerazione grafica o prova un altro browser."
    : `Il visualizzatore non parte: ${messaggioErrore(e)}`;
  radice.replaceChildren(h("p", { class: "fatale", role: "alert" }, messaggio));
  invia({ tipo: "errore", messaggio });
  console.error(e);
}
