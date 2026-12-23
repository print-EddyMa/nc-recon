import * as THREE from 'three'

const D = Math.PI / 180

/** lat/lon to a point on the unit sphere (three's own sphere UV layout). */
export function ll(lat: number, lon: number, r = 1, out = new THREE.Vector3()) {
  const phi = (90 - lat) * D
  const th = (lon + 180) * D
  return out.set(-r * Math.sin(phi) * Math.cos(th), r * Math.cos(phi), r * Math.sin(phi) * Math.sin(th))
}

/** A piece of the sphere between two corners, for a picture in plain lat/lon. */
export function patch(w: number, s: number, e: number, n: number, r: number, seg = 24) {
  const pos: number[] = []
  const uv: number[] = []
  const idx: number[] = []
  const p = new THREE.Vector3()
  for (let j = 0; j <= seg; j++)
    for (let i = 0; i <= seg; i++) {
      ll(s + ((n - s) * j) / seg, w + ((e - w) * i) / seg, r, p)
      pos.push(p.x, p.y, p.z)
      uv.push(i / seg, j / seg)
    }
  for (let j = 0; j < seg; j++)
    for (let i = 0; i < seg; i++) {
      const a = j * (seg + 1) + i
      idx.push(a, a + 1, a + seg + 2, a, a + seg + 2, a + seg + 1)
    }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3))
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2))
  g.setIndex(idx)
  return g
}

export interface View {
  lat: number
  lon: number
  /** natural log of the height above ground, in Earth radii */
  alt: number
  /** degrees from straight down */
  pitch: number
  /** how far the picture sits below centre, in screen heights */
  shift: number
}

const U = new THREE.Vector3()
const N = new THREE.Vector3()
const E = new THREE.Vector3()
const T = new THREE.Vector3()
const Y = new THREE.Vector3(0, 1, 0)

export function place(cam: THREE.PerspectiveCamera, v: View, w: number, h: number, sway = 0, nod = 0) {
  ll(v.lat, v.lon, 1, T)
  U.copy(T).normalize()
  E.crossVectors(Y, U).normalize()
  N.crossVectors(U, E)
  const a = Math.exp(v.alt)
  const p = (v.pitch + nod) * D
  cam.position
    .copy(T)
    .addScaledVector(U, a * Math.cos(p))
    .addScaledVector(N, -a * Math.sin(p))
    .addScaledVector(E, a * sway)
  cam.up.copy(N).multiplyScalar(Math.cos(p)).addScaledVector(U, Math.sin(p))
  cam.lookAt(T)
  cam.near = Math.max(a * 0.05, 1e-6)
  cam.far = a + 12
  cam.aspect = w / h
  cam.setViewOffset(w, h, 0, -v.shift * h, w, h)
  cam.updateProjectionMatrix()
  cam.updateMatrixWorld()
}

/** Height at which the whole Earth is a disc of radius px on screen. */
export function altForDisc(px: number, h: number, fov: number) {
  const ang = Math.atan((px / (h / 2)) * Math.tan((fov / 2) * D))
  return 1 / Math.sin(ang) - 1
}

export const NOISE = /* glsl */ `
float hash(vec2 p){ vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
// film grain that changes 12 times a second, strongest in the mid tones
vec3 film(vec3 c, float t){ float n = hash(gl_FragCoord.xy + floor(t * 12.) * 17.) - .5; float l = dot(c, vec3(.3,.59,.11)); return c + n * (.035 + .11 * l * (1. - l)); }
`
