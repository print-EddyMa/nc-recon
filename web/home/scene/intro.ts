import * as THREE from 'three'
import type { Pictures } from './pictures'

/** The opening is one long turn along the horizon the hero ends on: slow, then fast, then slow
    into the live Earth. Each picture was unrolled round that horizon, so its edge never moves
    while the picture spins past. In order, with seconds on screen; the light climbs and falls
    with the speed, so nothing flickers. */
const SHOTS = [
  ['moon', 1.15], ['eclipse', 0.62], ['trails', 0.38], ['beetle', 0.25], ['sun', 0.17], ['venus', 0.13], ['io', 0.11],
  ['richat', 0.1], ['dish', 0.1], ['pluto', 0.11], ['jupiter', 0.14], ['enceladus', 0.21], ['storm', 0.42], ['night', 0.85],
] as const
/** on screen long enough for a big display to show every pixel */
const LONG = new Set(['moon', 'eclipse', 'storm', 'night'])
/** how the pictures were unrolled; the same numbers as site/assets/home_art.py */
const HALF = { l: 70, m: 70, s: 40 }
const B0 = 0.5
const B1 = 1.7

const N = SHOTS.length
const CUT = SHOTS.reduce<number[]>((a, [, d]) => [...a, a[a.length - 1] + d], [0])
export const LENGTH = CUT[N]
/** the last picture melts into the live Earth over this long */
const LAND = 0.75
/** the turn waits here, still drifting, until every picture is in */
const GATE = 0.55

/** degrees a second: the shorter a picture's stay, the faster the turn */
const pace = (hold: number) => 3.2 * hold ** -1.42
const mid = (i: number) => (CUT[i] + CUT[i + 1]) / 2
function speed(t: number) {
  let i = 0
  while (i < N - 1 && t > mid(i + 1)) i++
  const j = Math.min(N - 1, i + 1)
  if (t <= mid(0) || i === j) return pace(SHOTS[i][1])
  const k = (t - mid(i)) / (mid(j) - mid(i))
  return Math.exp(Math.log(pace(SHOTS[i][1])) * (1 - k) + Math.log(pace(SHOTS[j][1])) * k)
}
/** the turn so far, every 5 ms */
const TURN = [0]
for (let i = 1; i <= (LENGTH + LAND + 0.1) * 200; i++) TURN.push(TURN[i - 1] + speed((i - 0.5) / 200) / 200)
const turn = (t: number) => {
  const x = Math.max(0, Math.min(TURN.length - 1.001, t * 200))
  return TURN[Math.floor(x)] * (1 - (x % 1)) + TURN[Math.floor(x) + 1] * (x % 1)
}

export class Intro {
  scene = new THREE.Scene()
  cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)
  /** seconds into the turn */
  t = 0
  ready = false
  onland: () => void = () => {}
  onend: () => void = () => {}
  private all = false
  private wait = 0
  private lit = 0
  private landed = false
  private leaving = 0
  private dead = false
  private tex: (THREE.Texture | null)[] = SHOTS.map(() => null)
  private mat: THREE.ShaderMaterial
  private size: 's' | 'm' | 'l'

  constructor(tall: boolean, pixels: number) {
    this.size = tall ? 's' : pixels > 1800 ? 'l' : 'm'
    this.mat = new THREE.ShaderMaterial({
      depthTest: false, transparent: true,
      uniforms: {
        a: { value: null }, b: { value: null }, k: { value: 0 }, ta: { value: 0 }, tb: { value: 0 }, blur: { value: 0 }, lit: { value: 0 }, over: { value: 1 },
        half_: { value: (HALF[this.size] * Math.PI) / 180 }, res: { value: new THREE.Vector2(1, 1) },
        inv: { value: new THREE.Matrix4() }, eye: { value: new THREE.Vector3() }, up: { value: new THREE.Vector3() },
      },
      vertexShader: 'void main(){ gl_Position = vec4(position.xy, 0., 1.); }',
      fragmentShader: /* glsl */ `precision highp float;
      uniform sampler2D a, b; uniform float k, ta, tb, blur, lit, over, half_; uniform vec2 res; uniform vec3 eye, up; uniform mat4 inv;
      float hash(vec2 p){ vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
      vec3 spin(sampler2D s, float g, float v, float j){
        if (blur < .0006) return texture2D(s, vec2(g / half_ * .5 + .5, v)).rgb;
        vec3 c = vec3(0.);
        for (int i = 0; i < 16; i++) { vec3 x = texture2D(s, vec2((g + blur * ((float(i) + j) / 16. - .5)) / half_ * .5 + .5, v)).rgb; c += x * x; }
        return sqrt(c / 16.);
      }
      void main(){
        // where this pixel's ray passes the Earth's centre: 1 is the horizon, on any screen
        vec4 w = inv * vec4(gl_FragCoord.xy / res * 2. - 1., .5, 1.);
        vec3 d = normalize(w.xyz / w.w - eye), ax = -normalize(eye);
        vec3 u = normalize(up - ax * dot(up, ax)), r = cross(ax, u);
        float g = atan(dot(d, r), dot(d, u)), h = length(cross(d, ax)) * length(eye);
        float v = (h - ${B0.toFixed(1)}) / ${(B1 - B0).toFixed(1)}, j = hash(gl_FragCoord.xy);
        vec3 c = k < 1. ? spin(a, g + ta, v, j) : vec3(0.);
        if (k > 0.) c = mix(c, spin(b, g + tb, v, j), k);
        gl_FragColor = vec4(c * lit + (j - .5) / 255., over);
      }`,
    })
    const m = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.mat)
    m.frustumCulled = false
    this.scene.add(m)
  }

  /** Resolves with the first two pictures; the rest arrive under the first one's slow drift. */
  async load(base: string, pics: Pictures) {
    const get = async (i: number) => {
      const n = SHOTS[i][0]
      const t = await pics.get(`${base}in_${n}_${this.size === 'l' && !LONG.has(n) ? 'm' : this.size}.webp`, false)
      if (this.dead) t.dispose()
      else this.tex[i] = t
    }
    await Promise.all([get(0), get(1)])
    // in the order they are needed; one that never comes ends the opening early
    void Promise.all(SHOTS.slice(2).map((_, i) => get(i + 2))).then(() => (this.all = true), () => {})
  }
  warm(r: THREE.WebGLRenderer) {
    this.mat.uniforms.a.value = this.mat.uniforms.b.value = this.tex[0]
    r.compile(this.scene, this.cam)
    this.ready = true
  }

  /** Straight to the page: a quick melt from wherever the turn is. */
  leave() {
    if (!this.leaving) this.leaving = 0.001
    this.land()
  }
  private land() {
    if (this.landed) return
    this.landed = true
    this.onland()
  }

  step(dt: number) {
    const s = dt > 0.1 ? 0.016 : dt // a hiccup holds the turn, it never skips a picture
    this.lit = Math.min(1, this.lit + s / 0.7)
    if (this.leaving) this.leaving += Math.min(dt, 0.2)
    else if (this.t >= GATE && !this.all) {
      this.wait += s
      if (this.wait > 3) this.leave()
    }
    if (this.all || this.t < GATE) this.t += s
    if (this.t > LENGTH - 0.35) this.land()
    if (this.t > LENGTH + LAND - 0.35 || this.leaving > 0.4) this.onend()
  }

  update(w: number, h: number, dpr: number, eye: THREE.PerspectiveCamera) {
    const u = this.mat.uniforms
    let i = N - 1
    while (i > 0 && this.t < CUT[i]) i--
    // slow pictures melt a little, fast ones cut
    const melt = (n: number) => Math.min(0.3, SHOTS[Math.min(n, N - 1)][1] * 0.34)
    let k = 0
    let j = Math.min(N - 1, i + 1)
    if (i < N - 1 && this.t > CUT[i + 1] - melt(i) / 2) k = 0.5 * ((this.t - CUT[i + 1]) / (melt(i) / 2) + 1)
    else if (i > 0 && this.t < CUT[i] + melt(i - 1) / 2) {
      k = 0.5 + 0.5 * ((this.t - CUT[i]) / (melt(i - 1) / 2))
      j = i--
    }
    const at = (n: number) => ((turn(this.t) - turn(mid(n)) + (n ? 0 : this.wait * pace(SHOTS[0][1]))) * Math.PI) / 180
    u.a.value = this.tex[i]
    u.b.value = this.tex[j] ?? this.tex[i]
    u.k.value = k * k * (3 - 2 * k)
    u.ta.value = at(i)
    u.tb.value = at(j)
    u.blur.value = Math.max(0, speed(this.t) - 9) * 0.022 * (Math.PI / 180)
    u.lit.value = this.lit * this.lit * (3 - 2 * this.lit)
    const out = this.leaving ? this.leaving / 0.4 : (this.t - (LENGTH - 0.35)) / LAND
    const o = Math.max(0, Math.min(1, out))
    u.over.value = 1 - o * o * (3 - 2 * o)
    u.res.value.set(w * dpr, h * dpr)
    u.eye.value.copy(eye.position)
    u.up.value.copy(eye.up)
    u.inv.value.multiplyMatrices(eye.matrixWorld, eye.projectionMatrixInverse)
    // what has gone past gives its memory back
    for (let n = 0; n < i; n++) { this.tex[n]?.dispose(); if (n < i) this.tex[n] = null }
  }
  get covers() { return this.mat.uniforms.over.value > 0.999 }
  dispose() {
    this.dead = true
    for (const x of this.tex) x?.dispose()
    this.mat.dispose()
  }
}
