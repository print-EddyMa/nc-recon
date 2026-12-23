import * as THREE from 'three'
import { NOISE } from './geo'
import type { Pictures } from './pictures'

/** The opening: hard cuts between stills, never a blend. Every picture was bent so its own edge
    lies on the horizon the hero ends on, so the cuts fly past and the line never moves.
    Each shot and how long it holds, in seconds: quick, then settling. */
export const SHOTS = [
  ['dish', 0.233], ['saturn', 0.167], ['trails', 0.167], ['sun', 0.167],
  ['jupiter', 0.183], ['richat', 0.2], ['moon', 0.25], ['limb', 0.333],
] as const

/** The pictures' frame in Earth radii; the same numbers as site/assets/home_art.py */
const FRAME = { wide: [1.06, 0.5, 1.6], tall: [0.5, 0.5, 1.6] } as const

export class Intro {
  scene = new THREE.Scene()
  cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)
  at = 0
  ready = false
  private tex: THREE.Texture[] = []
  private mat: THREE.ShaderMaterial
  private tall: boolean

  constructor(tall: boolean) {
    this.tall = tall
    this.mat = new THREE.ShaderMaterial({
      depthTest: false,
      uniforms: {
        s: { value: null }, t: { value: 0 }, res: { value: new THREE.Vector2(1, 1) }, f: { value: new THREE.Vector3(...FRAME[tall ? 'tall' : 'wide']) },
        inv: { value: new THREE.Matrix4() }, eye: { value: new THREE.Vector3() }, up: { value: new THREE.Vector3() },
      },
      vertexShader: 'void main(){ gl_Position = vec4(position.xy, 0., 1.); }',
      fragmentShader: /* glsl */ `precision highp float; uniform sampler2D s; uniform float t; uniform vec2 res; uniform vec3 f, eye, up; uniform mat4 inv; ${NOISE}
      void main(){
        // where this pixel's ray passes the Earth's centre: 1 is the horizon, for any screen
        vec4 w = inv * vec4(gl_FragCoord.xy / res * 2. - 1., .5, 1.);
        vec3 d = normalize(w.xyz / w.w - eye), ax = -normalize(eye);
        vec3 u = normalize(up - ax * dot(up, ax)), r = cross(ax, u);
        vec2 q = vec2(dot(d, r), dot(d, u));
        vec2 p = normalize(q) * length(cross(d, ax)) * length(eye);
        vec2 uv = vec2(p.x / f.x * .5 + .5, (p.y - f.y) / (f.z - f.y));
        gl_FragColor = vec4(film(texture2D(s, uv).rgb, t), 1.);
      }`,
    })
    const m = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.mat)
    m.frustumCulled = false
    this.scene.add(m)
  }

  async load(base: string, pics: Pictures) {
    this.tex = await Promise.all(SHOTS.map(([n]) => pics.get(`${base}${this.tall ? 'arcs' : 'arc'}_${n}.webp`)))
  }
  /** The shader too is ready before the first cut: one late frame would break the beat. */
  warm(r: THREE.WebGLRenderer) {
    this.mat.uniforms.s.value = this.tex[0]
    r.compile(this.scene, this.cam)
    this.ready = true
  }

  update(t: number, w: number, h: number, dpr: number, eye: THREE.PerspectiveCamera) {
    const u = this.mat.uniforms
    u.s.value = this.tex[Math.min(this.at, this.tex.length - 1)]
    u.t.value = t
    u.res.value.set(w * dpr, h * dpr)
    u.eye.value.copy(eye.position)
    u.up.value.copy(eye.up)
    u.inv.value.multiplyMatrices(eye.matrixWorld, eye.projectionMatrixInverse)
  }
  dispose() {
    for (const x of this.tex) x.dispose()
    this.mat.dispose()
  }
}
