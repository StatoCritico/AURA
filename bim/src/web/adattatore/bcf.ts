import * as THREE from "three";
import type { ViewpointBcf, Xyz } from "../tipi";
import type { Motore } from "./motore";
import type { Sezioni } from "./sezioni";

/**
 * Viewpoint nel formato BCF-API (buildingSMART): coordinate del modello in metri con Z in alto; la
 * direzione di un piano di taglio punta verso la parte tolta. Qui stanno camera e piani; i componenti
 * li mette chi conosce lo stato della scena.
 */
const xyz = ([x, y, z]: readonly number[]): Xyz => ({ x, y, z });
const lista = (v: Xyz): [number, number, number] => [Number(v.x), Number(v.y), Number(v.z)];

export function guid(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  // fuori da un contesto sicuro (http in rete interna) randomUUID non c'è
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 15) | 64;
  b[8] = (b[8] & 63) | 128;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

export function creaViewpoint(motore: Motore, sezioni: Sezioni): ViewpointBcf {
  const c = motore.mondo.camera.three;
  c.updateMatrixWorld();
  const camera = {
    camera_view_point: xyz(motore.puntoIfc(c.getWorldPosition(new THREE.Vector3()))),
    camera_direction: xyz(motore.direzioneIfc(c.getWorldDirection(new THREE.Vector3()))),
    camera_up_vector: xyz(motore.direzioneIfc(new THREE.Vector3(0, 1, 0).applyQuaternion(c.quaternion))),
    aspect_ratio: motore.contenitore.clientWidth / Math.max(1, motore.contenitore.clientHeight),
  };
  const v: ViewpointBcf = { guid: guid(), format_version: 2 };
  if (c instanceof THREE.PerspectiveCamera) v.perspective_camera = { ...camera, field_of_view: c.fov };
  else v.orthogonal_camera = { ...camera, view_to_world_scale: (c.top - c.bottom) / (c.zoom || 1) };
  const piani = sezioni.dati().filter((s) => s.attiva);
  if (piani.length) {
    v.clipping_planes = piani.map((s) => ({
      location: xyz(s.punto),
      direction: xyz(s.normale.map((n) => -n + 0) as [number, number, number]),
    }));
  }
  return v;
}

export async function ripristinaViewpoint(motore: Motore, sezioni: Sezioni, v: ViewpointBcf): Promise<void> {
  sezioni.ripristina(
    (v.clipping_planes ?? []).map((p, i) => ({
      nome: `Sezione ${i + 1}`,
      punto: lista(p.location),
      normale: lista(p.direction).map((n) => -n) as [number, number, number],
      attiva: true,
    })),
  );
  const camera = v.perspective_camera ?? v.orthogonal_camera;
  if (!camera) return;
  if (motore.navigazione !== "orbita") await motore.naviga("orbita");
  await motore.proiezione(!v.perspective_camera);
  const p = motore.puntoScena(lista(camera.camera_view_point));
  const d = motore.direzioneScena(lista(camera.camera_direction));
  // il bersaglio (centro di rotazione) si mette dove lo sguardo incontra il modello
  const b = await motore.riquadro();
  const distanza = b.isEmpty() ? 20 : Math.max(1, b.getCenter(new THREE.Vector3()).sub(p).dot(d));
  const t = p.clone().addScaledVector(d, distanza);
  if (Math.abs(d.y) > 0.999 && camera.camera_up_vector) {
    // vista dall'alto: l'orientamento viene dal vettore «su»
    const su = motore.direzioneScena(lista(camera.camera_up_vector));
    t.addScaledVector(su, -Math.sign(d.y) * distanza * 1e-3);
  }
  motore.sveglia(1500);
  const k = motore.mondo.camera;
  const mosse: Promise<unknown>[] = [k.controls.setLookAt(p.x, p.y, p.z, t.x, t.y, t.z, true)];
  if (v.perspective_camera) {
    const campo = Number(v.perspective_camera.field_of_view);
    if (campo > 5 && campo < 150) {
      k.threePersp.fov = campo;
      k.threePersp.updateProjectionMatrix();
    }
  } else {
    const alta = Number(v.orthogonal_camera!.view_to_world_scale);
    const { top, bottom } = k.threeOrtho;
    if (alta > 0) mosse.push(k.controls.zoomTo((top - bottom) / alta, true));
  }
  await Promise.all(mosse);
  await motore.frammenti.core.update(true);
}
