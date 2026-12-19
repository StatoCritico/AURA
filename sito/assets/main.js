/* SPDX-License-Identifier: AGPL-3.0-or-later
   AURA – script del sito di documentazione. Nessun cookie, nessun tracciamento, nessuna
   richiesta a terzi: legge solo cerca.json dal sito stesso.
   Senza JavaScript il sito resta usabile: caroselli come elenchi, immagini che si aprono
   da sole, menu superiore sempre visibile. */
(function () {
  "use strict";
  var doc = document, root = doc.documentElement;
  var RADICE = root.getAttribute("data-radice") || "";
  var riduci = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function $$(sel, ctx) { return Array.prototype.slice.call((ctx || doc).querySelectorAll(sel)); }
  var live = doc.getElementById("annuncio");
  function annuncia(t) { if (!live) return; live.textContent = ""; setTimeout(function () { live.textContent = t; }, 60); }
  var tpl = doc.getElementById("icone-js");
  function svg(nome) {
    // icone SVG scritte dal generatore nel <template id="icone-js">
    var s = tpl && tpl.content.querySelector('[data-n="' + nome + '"] svg');
    return s ? s.cloneNode(true) : doc.createTextNode("");
  }

  /* ---------- Dialoghi ---------- */
  function apri(dlg, bottone) {
    if (!dlg || dlg.open) return;
    dlg._da = bottone || doc.activeElement;
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
    if (bottone) bottone.setAttribute("aria-expanded", "true");
  }
  function chiudi(dlg) { if (dlg && dlg.open) dlg.close(); }
  $$("dialog").forEach(function (d) { prepara(d); });
  function prepara(d) {
    d.addEventListener("close", function () {
      var b = doc.querySelector('[aria-controls="' + d.id + '"]');
      if (b) b.setAttribute("aria-expanded", "false");
      if (d._da && d._da.focus) d._da.focus();
    });
    d.addEventListener("click", function (ev) {
      if (ev.target === d) chiudi(d); // clic sullo sfondo
      if (ev.target.closest(".chiudi-dialogo")) chiudi(d);
    });
  }

  /* ---------- Menu a cassetto (schermi stretti) ---------- */
  var cassetto = doc.getElementById("cassetto"), btnCassetto = doc.getElementById("apri-cassetto");
  if (cassetto && btnCassetto) {
    btnCassetto.addEventListener("click", function () { apri(cassetto, btnCassetto); });
    cassetto.addEventListener("click", function (ev) { if (ev.target.closest("a")) chiudi(cassetto); });
    window.addEventListener("resize", function () { if (getComputedStyle(btnCassetto).display === "none") chiudi(cassetto); });
  }

  /* ---------- Menu ad albero della Guida ---------- */
  $$("[data-albero]").forEach(function (b) {
    b.addEventListener("click", function () {
      var aprire = b.getAttribute("data-albero") === "apri";
      $$(".albero details", b.closest(".albero")).forEach(function (d) { d.open = aprire; });
      annuncia(aprire ? "Tutte le voci espanse." : "Tutte le voci compresse.");
    });
  });
  function evidenziaAlbero() {
    var qui = location.pathname.split("/").pop() || "index.html", h = location.hash;
    $$(".albero details a").forEach(function (a) {
      var u = a.getAttribute("href"), file = u.split("#")[0].split("/").pop(), anc = u.indexOf("#") >= 0 ? "#" + u.split("#")[1] : "";
      var si = file === qui && h && anc === h;
      a.classList.toggle("attiva", si);
      if (si) { var d = a.closest("details"); if (d) d.open = true; }
    });
  }
  evidenziaAlbero();
  window.addEventListener("hashchange", evidenziaAlbero);

  /* ---------- Barra delle schede: scheda attiva secondo la posizione ---------- */
  var barra = doc.querySelector(".barra-schede");
  if (barra && "IntersectionObserver" in window) {
    var links = $$("a", barra), mappa = {}, visibili = {};
    links.forEach(function (a) {
      var id = decodeURIComponent(a.getAttribute("href").slice(1)), t = doc.getElementById(id);
      if (t) mappa[id] = { a: a, t: t };
    });
    function attiva(id) {
      links.forEach(function (a) { a.removeAttribute("aria-current"); });
      if (!mappa[id]) return;
      var a = mappa[id].a, ul = a.parentNode.parentNode;
      a.setAttribute("aria-current", "true");
      var l = a.offsetLeft, r = l + a.offsetWidth;
      if (l < ul.scrollLeft || r > ul.scrollLeft + ul.clientWidth) ul.scrollLeft = l - 24;
    }
    var oss = new IntersectionObserver(function (voci) {
      voci.forEach(function (v) { visibili[v.target.id] = v.isIntersecting; });
      // la prima sezione il cui titolo è passato sopra la metà alta dello schermo
      var scelto = null;
      Object.keys(mappa).forEach(function (id) {
        if (mappa[id].t.getBoundingClientRect().top < window.innerHeight * 0.35) scelto = id;
      });
      attiva(scelto || Object.keys(mappa)[0]);
    }, { rootMargin: "-120px 0px -50% 0px", threshold: [0, 1] });
    Object.keys(mappa).forEach(function (id) { oss.observe(mappa[id].t); });
  }

  /* ---------- Caroselli: una diapositiva alla volta ----------
     Pulsanti precedente/successivo, punti, frecce (←/→), Inizio/Fine, scorrimento con il dito.
     Nessuna rotazione automatica. Le diapositive non visibili sono «inert» (fuori dal Tab). */
  $$(".carosello").forEach(function (car) {
    var binario = car.querySelector(".car-binario");
    var diap = $$(".car-diap", car);
    var prec = car.querySelector(".car-prec"), succ = car.querySelector(".car-succ");
    var stato = car.querySelector(".car-stato"), punti = car.querySelector(".car-punti");
    var comandi = car.querySelector(".car-comandi");
    if (!binario || !diap.length) return;
    var n = diap.length, cur = 0;
    if (punti && comandi) comandi.appendChild(punti);
    var bottoni = diap.map(function (d, i) {
      var b = doc.createElement("button");
      b.type = "button";
      b.className = "car-punto";
      var h = d.querySelector("h3, h4");
      b.setAttribute("aria-label", "Diapositiva " + (i + 1) + (h ? ": " + h.textContent : ""));
      b.addEventListener("click", function () { vai(i, true); });
      if (punti) punti.appendChild(b);
      return b;
    });
    if (n === 1 && comandi) comandi.hidden = true;
    function aggiorna(i) {
      cur = i;
      diap.forEach(function (d, k) {
        if (k === i) { d.removeAttribute("inert"); d.removeAttribute("aria-hidden"); }
        else { d.setAttribute("inert", ""); }
      });
      bottoni.forEach(function (b, k) { if (k === i) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current"); });
      var fuoco = doc.activeElement;
      if (prec) prec.disabled = i === 0;
      if (succ) succ.disabled = i === n - 1;
      // il pulsante appena disattivato perde il fuoco: lo passa all'altro
      if (fuoco === prec && prec.disabled && succ) succ.focus();
      if (fuoco === succ && succ.disabled && prec) prec.focus();
      if (stato) stato.textContent = (i + 1) + " di " + n;
    }
    function vai(i, annunciare) {
      i = Math.max(0, Math.min(n - 1, i));
      binario.scrollTo({ left: i * binario.clientWidth, behavior: riduci ? "auto" : "smooth" });
      aggiorna(i);
      if (annunciare) {
        var h = diap[i].querySelector("h3, h4");
        annuncia("Diapositiva " + (i + 1) + " di " + n + (h ? ": " + h.textContent : ""));
      }
    }
    if (prec) prec.addEventListener("click", function () { vai(cur - 1, true); });
    if (succ) succ.addEventListener("click", function () { vai(cur + 1, true); });
    car.addEventListener("keydown", function (ev) {
      if (ev.target.closest("input, textarea, select")) return;
      var d = { ArrowLeft: cur - 1, ArrowRight: cur + 1, Home: 0, End: n - 1 }[ev.key];
      if (d === undefined) return;
      ev.preventDefault();
      vai(d, true);
      var b = bottoni[cur];
      if (ev.target.classList.contains("car-punto") && b) b.focus();
    });
    var t;
    binario.addEventListener("scroll", function () {
      clearTimeout(t);
      t = setTimeout(function () {
        var i = Math.round(binario.scrollLeft / Math.max(1, binario.clientWidth));
        if (i !== cur) aggiorna(i);
      }, 90);
    }, { passive: true });
    window.addEventListener("resize", function () { binario.scrollLeft = cur * binario.clientWidth; });
    // apertura con l'ancora di una diapositiva (es. #home-mappa-3)
    var h = location.hash.slice(1), start = 0;
    diap.forEach(function (d, k) { if (d.id === h) start = k; });
    aggiorna(start);
    if (start) binario.scrollLeft = start * binario.clientWidth;
  });

  /* ---------- Ingrandimento delle immagini ---------- */
  var lb = null;
  function lightbox() {
    if (lb) return lb;
    lb = doc.createElement("dialog");
    lb.className = "lightbox";
    lb.setAttribute("aria-label", "Immagine ingrandita");
    var b = doc.createElement("button");
    b.type = "button";
    b.className = "btn-icona chiudi-dialogo";
    b.setAttribute("aria-label", "Chiudi l'immagine");
    b.appendChild(svg("chiudi"));
    var fig = doc.createElement("figure"), img = doc.createElement("img"), cap = doc.createElement("figcaption");
    fig.appendChild(img); fig.appendChild(cap);
    lb.appendChild(b); lb.appendChild(fig);
    img.addEventListener("click", function () { chiudi(lb); });
    doc.body.appendChild(lb);
    prepara(lb);
    return lb;
  }
  doc.addEventListener("click", function (ev) {
    var a = ev.target.closest("a.zoom");
    if (!a || ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
    ev.preventDefault();
    var d = lightbox(), src = a.querySelector("img");
    var img = d.querySelector("img"), cap = d.querySelector("figcaption");
    img.src = a.getAttribute("href");
    img.alt = src ? src.alt : "";
    var fc = a.closest("figure") && a.closest("figure").querySelector("figcaption");
    var titolo = a.closest(".car-diap") && a.closest(".car-diap").querySelector("h3, h4");
    cap.textContent = fc ? fc.textContent : (titolo ? titolo.textContent : (src ? src.alt : ""));
    apri(d, a);
    d.querySelector(".chiudi-dialogo").focus();
  });

  /* ---------- Blocchi di comandi: pulsante «Copia» ---------- */
  function copia(testo) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(testo);
    return new Promise(function (ok, ko) {
      var ta = doc.createElement("textarea");
      ta.value = testo; ta.setAttribute("readonly", ""); ta.className = "vh";
      doc.body.appendChild(ta); ta.select();
      try { doc.execCommand("copy") ? ok() : ko(); } catch (e) { ko(e); }
      doc.body.removeChild(ta);
    });
  }
  $$("pre.cmd").forEach(function (pre) {
    var box = doc.createElement("div");
    box.className = "cmd-box";
    pre.parentNode.insertBefore(box, pre);
    box.appendChild(pre);
    var b = doc.createElement("button");
    b.type = "button";
    b.className = "cmd-copia";
    b.appendChild(svg("copia"));
    var et = doc.createElement("span"); et.textContent = "Copia"; b.appendChild(et);
    b.setAttribute("aria-label", "Copia il comando");
    b.addEventListener("click", function () {
      copia(pre.textContent.replace(/\n$/, "")).then(function () {
        et.textContent = "Copiato"; annuncia("Comando copiato negli appunti.");
        setTimeout(function () { et.textContent = "Copia"; }, 2000);
      }, function () { annuncia("Copia non riuscita: seleziona il testo e usa Ctrl+C."); });
    });
    box.appendChild(b);
  });

  /* ---------- Indirizzi e-mail offuscati ---------- */
  function decodifica(s) { try { return atob(s).split("").reverse().join(""); } catch (e) { return ""; } }
  $$("a.email[data-e]").forEach(function (a) {
    var e = decodifica(a.getAttribute("data-e"));
    if (!e) return;
    a.href = "mailto:" + e;
    a.textContent = e;
  });

  /* ---------- Modulo dei contatti (mailto con testo precompilato) ---------- */
  var form = doc.getElementById("modulo-contatti");
  if (form) {
    var dest = decodifica(form.getAttribute("data-e"));
    var errBox = doc.getElementById("c-errori"), esito = doc.getElementById("c-esito");
    var antBox = doc.getElementById("c-anteprima-box"), ant = doc.getElementById("c-anteprima");
    function val(id) { var el = doc.getElementById(id); return el ? el.value.trim() : ""; }
    function tipo() { var r = form.querySelector('input[name="tipo"]:checked'); return r ? r.value : "Richiesta"; }
    function controlla() {
      var errori = [];
      [["c-nome", "Scrivi il nome e cognome."],
       ["c-email", "Scrivi l'e-mail a cui risponderti."],
       ["c-oggetto", "Scrivi l'oggetto."],
       ["c-testo", "Scrivi la descrizione."]].forEach(function (c) {
        var el = doc.getElementById(c[0]), msg = el.value.trim() ? "" : c[1];
        if (!msg && c[0] === "c-email" && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(el.value.trim())) msg = "L'e-mail non sembra valida (esempio: nome@ente.it).";
        if (msg) { el.setAttribute("aria-invalid", "true"); errori.push([c[0], msg]); } else el.removeAttribute("aria-invalid");
      });
      errBox.textContent = "";
      if (!errori.length) { errBox.hidden = true; return true; }
      var p = doc.createElement("p"); p.textContent = "Controlla questi campi:"; errBox.appendChild(p);
      var ul = doc.createElement("ul");
      errori.forEach(function (e) {
        var li = doc.createElement("li"), a = doc.createElement("a");
        a.href = "#" + e[0]; a.textContent = e[1];
        a.addEventListener("click", function (ev) { ev.preventDefault(); doc.getElementById(e[0]).focus(); });
        li.appendChild(a); ul.appendChild(li);
      });
      errBox.appendChild(ul);
      errBox.hidden = false;
      errBox.focus();
      return false;
    }
    function oggetto() { return "[AURA] " + tipo() + ": " + val("c-oggetto"); }
    function corpo() {
      var r = [
        "Tipo: " + tipo(),
        "Nome: " + val("c-nome"),
        "E-mail per la risposta: " + val("c-email")
      ];
      if (val("c-ente")) r.push("Ente o azienda: " + val("c-ente"));
      if (val("c-ruolo")) r.push("Ruolo: " + val("c-ruolo"));
      r.push("", val("c-testo"), "", "--", "Messaggio preparato dal modulo di aura.statocritico.it");
      return r.join("\n");
    }
    function mostraAnteprima() {
      ant.value = "A: " + dest + "\nOggetto: " + oggetto() + "\n\n" + corpo();
      antBox.hidden = false;
    }
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (!controlla()) return;
      mostraAnteprima();
      var url = "mailto:" + dest + "?subject=" + encodeURIComponent(oggetto()) +
        "&body=" + encodeURIComponent(corpo()).replace(/%0A/g, "%0D%0A");
      esito.textContent = "Si sta aprendo il programma di posta con il messaggio pronto. Se non si apre nulla, usa «Copia il testo».";
      window.location.href = url;
    });
    doc.getElementById("c-copia").addEventListener("click", function () {
      if (!controlla()) return;
      mostraAnteprima();
      copia("Oggetto: " + oggetto() + "\n\n" + corpo()).then(function () {
        esito.textContent = "Testo copiato. Incollalo in un'e-mail a " + dest + ".";
      }, function () {
        ant.focus(); ant.select();
        esito.textContent = "Copia automatica non riuscita: il testo è selezionato qui sotto, premi Ctrl+C (⌘+C sul Mac).";
      });
    });
  }

  /* ---------- Ricerca nel sito (indice cerca.json) ---------- */
  var dlgCerca = doc.getElementById("dlg-cerca"), btnCerca = doc.getElementById("apri-cerca");
  var q = doc.getElementById("cerca-q"), lista = doc.getElementById("cerca-risultati"), statoC = doc.getElementById("cerca-stato");
  var indice = null, caricamento = null;
  function norm(s) { return (s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }
  function carica() {
    if (caricamento) return caricamento;
    caricamento = fetch(RADICE + "cerca.json").then(function (r) { return r.json(); }).then(function (d) {
      indice = d.map(function (v) { v.n = norm(v.t + " " + v.s + " " + v.x); v.nt = norm(v.t + " " + v.s); return v; });
    }).catch(function () { statoC.textContent = "Indice di ricerca non disponibile."; });
    return caricamento;
  }
  function evidenzia(el, testo, termini) {
    var n = norm(testo), pos = 0, re = [];
    termini.forEach(function (t) { var i = n.indexOf(t); while (i >= 0) { re.push([i, i + t.length]); i = n.indexOf(t, i + t.length); } });
    re.sort(function (a, b) { return a[0] - b[0]; });
    re.forEach(function (r) {
      if (r[0] < pos) return;
      el.appendChild(doc.createTextNode(testo.slice(pos, r[0])));
      var m = doc.createElement("mark"); m.textContent = testo.slice(r[0], r[1]); el.appendChild(m);
      pos = r[1];
    });
    el.appendChild(doc.createTextNode(testo.slice(pos)));
  }
  function estratto(x, termine) {
    var i = norm(x).indexOf(termine);
    if (i < 0) return x.slice(0, 160) + (x.length > 160 ? "…" : "");
    var a = Math.max(0, i - 60);
    return (a ? "…" : "") + x.slice(a, a + 180) + (x.length > a + 180 ? "…" : "");
  }
  function cerca() {
    var testo = norm(q.value.trim());
    lista.textContent = "";
    if (testo.length < 2) { statoC.textContent = testo ? "Scrivi almeno due lettere." : ""; return; }
    if (!indice) { statoC.textContent = "Caricamento…"; carica().then(cerca); return; }
    var termini = testo.split(/\s+/).filter(Boolean);
    var ris = indice.filter(function (v) { return termini.every(function (t) { return v.n.indexOf(t) >= 0; }); })
      .map(function (v) {
        var p = 0; termini.forEach(function (t) { if (v.nt.indexOf(t) >= 0) p += 10; });
        if (!v.s) p += 1; return [p, v];
      })
      .sort(function (a, b) { return b[0] - a[0]; }).slice(0, 25);
    statoC.textContent = ris.length ? ris.length + (ris.length === 1 ? " risultato" : " risultati") + (ris.length === 25 ? " (i primi 25)" : "") : "Nessun risultato.";
    ris.forEach(function (r) {
      var v = r[1], li = doc.createElement("li"), a = doc.createElement("a");
      a.href = RADICE + v.u;
      var s = doc.createElement("strong"); evidenzia(s, v.s ? v.t + " › " + v.s : v.t, termini);
      var sm = doc.createElement("small"); evidenzia(sm, estratto(v.x, termini[0]), termini);
      a.appendChild(s); a.appendChild(sm); li.appendChild(a); lista.appendChild(li);
      a.addEventListener("click", function () { chiudi(dlgCerca); });
    });
  }
  if (dlgCerca && btnCerca && q) {
    btnCerca.addEventListener("click", function () { apri(dlgCerca, btnCerca); carica(); q.focus(); q.select(); });
    var tq;
    q.addEventListener("input", function () { clearTimeout(tq); tq = setTimeout(cerca, 120); });
    q.addEventListener("keydown", function (ev) {
      var primo = lista.querySelector("a");
      if (ev.key === "ArrowDown" && primo) { ev.preventDefault(); primo.focus(); }
      if (ev.key === "Enter" && primo) { ev.preventDefault(); primo.click(); location.href = primo.href; }
    });
    lista.addEventListener("keydown", function (ev) {
      var tutti = $$("a", lista), i = tutti.indexOf(doc.activeElement);
      if (ev.key === "ArrowDown" && i < tutti.length - 1) { ev.preventDefault(); tutti[i + 1].focus(); }
      if (ev.key === "ArrowUp") { ev.preventDefault(); (i > 0 ? tutti[i - 1] : q).focus(); }
    });
    doc.addEventListener("keydown", function (ev) {
      if (ev.key === "/" && !ev.target.closest("input, textarea, select, [contenteditable]") && !dlgCerca.open) {
        ev.preventDefault(); btnCerca.click();
      }
    });
  }
})();
