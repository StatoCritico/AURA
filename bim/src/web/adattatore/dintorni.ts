import * as THREE from "three";
import { api } from "../api";
import { aIfc, aTerra, type Collocazione, Impronta, quotaTerra } from "../dati/collocazione";
import type { Modello } from "../dati/modello";
import type { ConfigMappa, ContestoSede, DatiContesto, SfondoContesto, VersioneAperta } from "../tipi";
import { messaggioErrore } from "../ui/dom";
import { type Calcoli, type Corpo, costruisciEdifici, type Edifici3d, type Strato } from "./edifici3d";
import { daIfc, type Motore } from "./motore";
import { type Proiezione, Suolo } from "./suolo";

interface Archivio { nome?: string; attribuzione?: string }
interface Attorno { proj: Proiezione; corpi: Corpo[]; archivi: Archivio[] }
interface Pagina {
  EUGENIO_EDIFICI?: Edifici3d & { proiezione(lon: number, lat: number): Proiezione };
  EUGENIO_VISTA3D?: { _calcoli: Calcoli };
  AURA_CORPI?: {
    archivi(base: string): Promise<unknown[]>;
    crea(o: { scelti: () => Record<string, unknown>; raggio: number }): { attorno(base: string, archivi: unknown[], centro: [number, number], valido: () => boolean): Promise<Attorno | null> };
  };
}
/** metri attorno al modello: più della mappa (300), che oltre quel raggio disegna gli edifici in un altro modo */
const RAGGIO = 600;
const pagina = window as unknown as Pagina;
// gli stessi file della mappa di Patrimonio: stessi dati, stesse regole per i tetti
const FILE = ["eugenio/edifici_calcoli.js", "eugenio/vista3d.js", "aura_tetti.js", "aura_corpi.js"];
let file: Promise<void> | null = null;
function caricaFile(): Promise<void> {
  file ??= FILE.reduce((p, f) => p.then(() => new Promise<void>((ok, no) => {
    const s = document.createElement("script");
    s.src = `/mappa3d/${f}`;
    s.onload = () => ok();
    s.onerror = () => no(new Error("I file della mappa 3D non arrivano: serve la stessa versione di AURA su tutti i server."));
    document.head.append(s);
  })), Promise.resolve()).then(() => {
    if (!pagina.EUGENIO_EDIFICI || !pagina.EUGENIO_VISTA3D || !pagina.AURA_CORPI) throw new Error("I file della mappa 3D non sono quelli attesi.");
  });
  file.catch(() => (file = null)); // si riprova alla prossima accensione
  return file;
}

/** I dintorni della sede attorno al modello: edifici con i tetti, terreno con l'ortofoto o la mappa. */
export class Dintorni {
  acceso = false;
  stato: "spento" | "carica" | "pronto" | "errore" = "spento";
  errore = "";
  avvisi: string[] = [];
  sfondo: SfondoContesto = "ortofoto";
  finestre = true;
  /** mostra anche gli edifici che stanno al posto del modello */
  sovrapposti = false;
  sede: ContestoSede | null = null;
  posizione: Collocazione | null = null;
  suCambio: (() => void) | null = null;
  quanti = 0;
  nascosti = 0;

  #gruppo = new THREE.Group();
  #giro = 0;
  #config: ConfigMappa | null = null;
  #automatica: Collocazione | null = null;
  #proj: Proiezione | null = null;
  #corpi: Corpo[] = [];
  #archivi: Archivio[] = [];
  #edifici: Strato | null = null;
  #finestre: Strato | null = null;
  #suolo: Suolo | null = null;
  #impronta: Impronta | null = null;

  constructor(private readonly motore: Motore, private readonly modelli: () => Modello[], private readonly versioni: () => VersioneAperta[]) {
    this.#gruppo.matrixAutoUpdate = false;
  }

  async accendi(o?: DatiContesto): Promise<void> {
    if (o) {
      this.sfondo = o.sfondo;
      this.finestre = o.finestre;
      this.sovrapposti = o.sovrapposti;
    }
    this.acceso = true;
    await this.#carica();
  }
  spegni(): void {
    this.acceso = false;
    this.#giro++;
    this.#svuota();
    this.stato = "spento";
    this.#cambiato();
  }
  /** I modelli aperti sono cambiati. */
  async aggiorna(): Promise<void> {
    if (!this.acceso) return this.#svuota();
    if (this.modelli().length) await this.#carica();
    else this.spegni();
  }
  dati(): DatiContesto {
    return { acceso: this.acceso, sfondo: this.sfondo, finestre: this.finestre, sovrapposti: this.sovrapposti };
  }

  async #carica(): Promise<void> {
    const giro = ++this.#giro;
    const valido = () => giro === this.#giro;
    this.#svuota();
    this.stato = "carica";
    this.errore = "";
    this.avvisi = [];
    this.#cambiato();
    try {
      const modelli = this.modelli();
      const box = await this.motore.riquadro();
      if (!modelli.length || box.isEmpty()) throw new Error("Apri prima un modello.");
      const r = this.motore.riquadroIfc(box);
      const [cx, cy] = [(r[0] + r[3]) / 2, (r[1] + r[4]) / 2];
      const [contesto, config] = await Promise.all([api.contesto(this.versioni().map((v) => v.id), cx, cy), this.#config ?? api.configMappa(), caricaFile()]);
      if (!valido()) return;
      this.#config = config;
      this.sede = contesto;
      const { sede, posizione: p } = contesto;
      if (!sede || !p) throw new Error("La sede di questo modello non ha le coordinate: si aggiungono in Patrimonio, nella scheda della sede.");
      if (contesto.avviso) this.avvisi.push(contesto.avviso);
      const centro: [number, number] = p.lat != null && p.lon != null ? [p.lon, p.lat] : [sede.lon, sede.lat];
      const pr = pagina.EUGENIO_EDIFICI!.proiezione(...centro);
      this.#proj = pr;
      const terra = p.quota ?? quotaTerra(modelli.flatMap((m) => m.piani), r[2], r[5]);
      const c: Collocazione = { cx, cy, est: 0, nord: 0, rotazione: p.rotazione, terra };
      // il punto noto (l'origine o quello salvato) sta nell'origine del piano: il centro del modello viene di conseguenza
      if (p.lat != null) [c.est, c.nord] = aTerra({ ...c, cx: p.x ?? 0, cy: p.y ?? 0 }, cx, cy);
      this.#automatica = { ...c };
      this.#impronta = new Impronta(modelli.flatMap((m) => m.elementi));
      this.posizione = c;
      this.motore.mondo.scene.three.add(this.#gruppo);
      this.#colloca();
      this.#posaSuolo();
      if (config.edifici3d) {
        try {
          const [archivi, tetti] = await Promise.all([pagina.AURA_CORPI!.archivi(config.edifici3d),
            api.tetti().catch(() => { this.avvisi.push("I tetti scelti in Patrimonio non sono arrivati: si vedono quelli stimati."); return {}; })]);
          const x = await pagina.AURA_CORPI!.crea({ scelti: () => tetti, raggio: RAGGIO }).attorno(config.edifici3d, archivi, centro, valido);
          if (!valido() || !x) return;
          this.#corpi = x.corpi.filter((k) => Math.hypot(...pagina.EUGENIO_EDIFICI!.centroide(k.ring)) <= RAGGIO);
          this.#archivi = x.archivi;
          const g = costruisciEdifici(this.#corpi, pagina.EUGENIO_VISTA3D!._calcoli, pagina.EUGENIO_EDIFICI!);
          this.#edifici = g.edifici;
          this.#finestre = g.finestre;
          this.#gruppo.add(g.edifici.maglia, g.finestre.maglia);
          if (!this.#corpi.length) this.avvisi.push("Per questa zona non ci sono edifici 3D.");
          this.#filtra();
        } catch (e) {
          if (!valido()) return;
          this.avvisi.push(`Edifici 3D non arrivati: ${messaggioErrore(e)}`);
        }
      } else this.avvisi.push("Gli edifici 3D sono spenti in questa installazione.");
      this.stato = "pronto";
    } catch (e) {
      if (!valido()) return;
      this.#svuota();
      this.stato = "errore";
      this.acceso = false;
      this.errore = messaggioErrore(e);
    }
    this.#cambiato();
  }

  // ---- aspetto --------------------------------------------------------------------------------------
  cambiaSfondo(s: SfondoContesto): void {
    this.sfondo = s;
    this.#posaSuolo();
    this.#cambiato();
  }
  cambiaFinestre(si: boolean): void {
    this.finestre = si;
    this.#filtra();
  }
  cambiaSovrapposti(si: boolean): void {
    this.sovrapposti = si;
    this.#filtra();
    this.#cambiato();
  }
  #posaSuolo(): void {
    this.#suolo?.chiudi();
    this.#suolo = null;
    const f = this.sfondo === "nessuno" ? null : this.#config?.fonti.find((x) => x.id === this.sfondo);
    if (!f || !this.#proj) return void this.motore.sveglia();
    const s = (this.#suolo = new Suolo(f, this.#proj, () => this.motore.sveglia()));
    this.#gruppo.add(s.gruppo);
    void s.carica().then(() => {
      if (this.#suolo !== s) return;
      if (!s.gruppo.children.length) this.avvisi.push(`${f.nome}: le immagini non arrivano.`);
      this.#cambiato();
    });
  }
  #filtra(): void {
    const c = this.posizione;
    if (!this.#edifici || !c) return;
    const coperti = new Set<number>();
    this.#corpi.forEach((k, i) => { if (this.#impronta!.copre(c, k.ring)) coperti.add(i); });
    const si = (i: number) => this.sovrapposti || !coperti.has(i);
    const edifici = (quali: (i: number) => boolean) => new Set(this.#corpi.filter((_, i) => quali(i)).map((k) => k.edificio ?? k.id)).size;
    this.nascosti = edifici((i) => coperti.has(i));
    this.quanti = edifici(si);
    this.#edifici.mostra(si);
    this.#finestre!.mostra(si);
    this.#finestre!.maglia.visible = this.finestre;
    this.motore.sveglia();
  }

  // ---- posizione ------------------------------------------------------------------------------------
  /** Scostamento del centro del modello dal punto della sede, in metri. */
  scostamento(): [number, number] {
    const [e, n] = this.#proj!.avanti([this.sede!.sede!.lon, this.sede!.sede!.lat]);
    return [this.posizione!.est - e, this.posizione!.nord - n];
  }
  sposta(est: number, nord: number, rotazione: number, terra: number): void {
    const [e, n] = this.#proj!.avanti([this.sede!.sede!.lon, this.sede!.sede!.lat]);
    Object.assign(this.posizione!, { est: est + e, nord: nord + n, rotazione, terra });
    this.#colloca();
    this.#filtra();
  }
  /** Come all'apertura del contesto. */
  annullaSpostamento(): void {
    this.posizione = { ...this.#automatica! };
    this.#colloca();
    this.#filtra();
    this.#cambiato();
  }
  async salva(): Promise<void> {
    const c = this.posizione!, [lon, lat] = this.#proj!.indietro([c.est, c.nord]);
    await api.salvaPosizione({ versioni: this.versioni().map((v) => v.id), x: c.cx, y: c.cy, lat, lon, rotazione: c.rotazione, quota: c.terra });
    await this.#carica();
  }
  async togliSalvata(): Promise<void> {
    await api.togliPosizione(this.versioni().map((v) => v.id));
    await this.#carica();
  }
  /** Porta i dintorni nello spazio del modello: il modello non si muove, così misure, sezioni e viste restano giuste. */
  #colloca(): void {
    const c = this.posizione!;
    const p = (e: number, n: number, z: number) => daIfc([...aIfc(c, e, n), z + c.terra]);
    const o = p(0, 0, 0);
    this.#gruppo.matrix.makeBasis(p(1, 0, 0).sub(o), p(0, 0, 1).sub(o), p(0, -1, 0).sub(o)).setPosition(o)
      .premultiply(this.motore.frammenti.baseCoordinationMatrix);
    this.#gruppo.matrixWorldNeedsUpdate = true;
    this.motore.sveglia();
  }
  async inquadra(): Promise<void> {
    const b = await this.motore.riquadro();
    for (const x of [-1, 1]) for (const z of [-1, 1]) b.expandByPoint(new THREE.Vector3(x * 100, 0, z * 100).applyMatrix4(this.#gruppo.matrix));
    await this.motore.inquadraRiquadro(b);
  }
  attribuzioni(): string[] {
    if (!this.acceso || this.stato !== "pronto") return [];
    const f = this.sfondo === "nessuno" ? null : this.#config?.fonti.find((x) => x.id === this.sfondo);
    const anni = [...(this.#suolo?.anni ?? [])].sort().join(", ");
    return [...new Set([f?.attribuzione.replace("{anni}", anni), ...this.#archivi.map((a) => a.attribuzione)].filter((x): x is string => !!x))];
  }
  #svuota(): void {
    this.#suolo?.chiudi();
    this.#edifici?.chiudi();
    this.#finestre?.chiudi();
    this.#suolo = this.#edifici = this.#finestre = null;
    this.#corpi = [];
    this.#archivi = [];
    this.quanti = this.nascosti = 0;
    this.posizione = null;
    this.#gruppo.clear();
    this.#gruppo.removeFromParent();
    this.motore.sveglia();
  }
  #cambiato(): void {
    this.motore.sveglia();
    this.suCambio?.();
  }
}
