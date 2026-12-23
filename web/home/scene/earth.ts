import * as THREE from 'three'
import { ll, NOISE, patch } from './geo'

/** Earth on 26 September 2024 (NOAA-20), with closer views nested over western North Carolina. */
const NEST: { n: string; box: [number, number, number, number]; on: [number, number]; off: [number, number]; lift: number; clear?: true }[] = [
  // on/off: natural log heights (Earth radii) where a layer arrives and where a cloudy one clears
  { n: 'z1', box: [-102.4, 15.6, -62.4, 55.6], on: [2.5, 1.4], off: [-9, -10], lift: 1.02 },
  // the same coast on clear days: 18 and 5 October 2024
  { n: 'z2', box: [-91.5, 23, -67.5, 47], on: [9, 8], off: [-20, -21], lift: 1.9, clear: true },
  { n: 'z3', box: [-85.6, 32.4, -79.2, 38.8], on: [-1.7, -2.3], off: [-20, -21], lift: 1.6, clear: true },
  { n: 'z4', box: [-83.6, 34.4, -81.2, 36.8], on: [-2.7, -3.4], off: [-20, -21], lift: 1.15 },
  { n: 'z5', box: [-82.8, 35.2, -82.0, 36.0], on: [-3.9, -4.5], off: [-20, -21], lift: 1.15 },
  { n: 'z6', box: [-82.52, 35.48, -82.28, 35.72], on: [-5.1, -5.7], off: [-20, -21], lift: 1.15 },
]
const step = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)))
  return t * t * (3 - 2 * t)
}

const GROUND = /* glsl */ `
uniform sampler2D map; uniform vec3 sun; uniform float flat_, t, lift, alpha, edge; uniform vec3 eye;
varying vec2 vUv; varying vec3 vP;
${NOISE}
void main(){
  vec3 n = normalize(vP), v = normalize(eye - vP);
  float face = dot(n, v); if (face < -.02) discard;
  vec3 c = texture2D(map, vUv).rgb * lift;
  float l = dot(c, vec3(.3,.59,.11));
  c = mix(c, c * c * (1.55 - .55 * c), .55 * flat_ * step(lift, 1.1)); // keep the folds in bright cloud
  // one ink set for every picture: petrol shadows, cream lights
  vec3 ink = mix(vec3(.008,.035,.06), vec3(.05,.26,.33), smoothstep(0.,.34,l));
  ink = mix(ink, vec3(1.,.95,.86), smoothstep(.22,.95,l));
  c = mix(c, ink, .58);
  float day = mix(smoothstep(-.12, .62, dot(n, sun)), 1., flat_);
  vec3 dusk = mix(vec3(1.), vec3(1.25,.72,.42), (1.-flat_) * smoothstep(.55, .0, dot(n, sun)));
  c *= dusk * (.012 + 1.12 * day);
  // the lit rim: gold into teal, like a wing case
  float rim = pow(1. - max(face, 0.), 3.2) * (1. - flat_);
  c += rim * smoothstep(-.25,.5,dot(n,sun)) * mix(vec3(.12,.62,.60), vec3(1.05,.74,.32), smoothstep(.3,1.,rim)) * 1.1;
  vec2 q = min(vUv, 1. - vUv);
  float a = alpha * mix(1., smoothstep(0., .16, min(q.x, q.y)), edge);
  gl_FragColor = vec4(film(c, t), a);
}`
const VERT = /* glsl */ `varying vec2 vUv; varying vec3 vP; void main(){ vUv = uv; vP = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`

export class Earth {
  group = new THREE.Group()
  time = { value: 0 }
  sun = { value: ll(38, 10) }
  flat = { value: 0 }
  eye = { value: new THREE.Vector3() }
  /** 0 lets the low sun shape the globe, 1 lights it evenly */
  even = { value: 0 }
  /** 0 is the storm, 1 the clear day under it */
  clear = { value: 0 }
  counties: THREE.LineSegments
  private layers: { mat: THREE.ShaderMaterial; mesh: THREE.Mesh; d: (typeof NEST)[number] }[] = []
  private loader: THREE.TextureLoader
  private base: string
  private globe: THREE.ShaderMaterial
  private glow: THREE.ShaderMaterial

  private aniso: number

  constructor(base: string, loader: THREE.TextureLoader, aniso: number) {
    this.aniso = aniso
    this.base = base
    this.loader = loader
    const mat = (edge: number, lift: number) =>
      new THREE.ShaderMaterial({
        vertexShader: VERT,
        fragmentShader: GROUND,
        transparent: edge > 0,
        depthTest: edge === 0,
        depthWrite: edge === 0,
        uniforms: {
          map: { value: null }, sun: this.sun, flat_: this.flat, t: this.time, eye: this.eye,
          lift: { value: lift }, alpha: { value: edge ? 0 : 1 }, edge: { value: edge },
        },
      })
    this.globe = mat(0, 1)
    this.group.add(new THREE.Mesh(new THREE.SphereGeometry(1, 128, 96), this.globe))
    NEST.forEach((d, i) => {
      const m = mat(1, d.lift)
      const mesh = new THREE.Mesh(patch(...d.box, 1), m)
      mesh.renderOrder = i + 1
      mesh.visible = false
      this.group.add(mesh)
      this.layers.push({ mat: m, mesh, d })
    })
    this.glow = new THREE.ShaderMaterial({
      side: THREE.BackSide, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { sun: this.sun, eye: this.eye, k: { value: 1 }, t: this.time },
      vertexShader: VERT,
      fragmentShader: /* glsl */ `uniform vec3 sun, eye; uniform float k, t; varying vec3 vP; ${NOISE}
      void main(){
        vec3 d = normalize(vP - eye); float b = length(cross(eye, d)); // how close the view ray passes to the centre
        float h = clamp((b - 1.) / .055, 0., 1.);
        vec3 near = normalize(eye + d * dot(-eye, d));
        float lit = smoothstep(-.35, .55, dot(near, sun));
        vec3 c = mix(vec3(1.1,.80,.42), vec3(.05,.42,.50), smoothstep(0.,.34,h));
        float a = exp(-h * 5.2) * (1. - h) * lit * k;
        gl_FragColor = vec4(film(c * a, t), 1.);
      }`,
    })
    const shell = new THREE.Mesh(new THREE.SphereGeometry(1.06, 96, 64), this.glow)
    shell.renderOrder = 20
    this.group.add(shell)
    this.counties = new THREE.LineSegments(
      new THREE.BufferGeometry(),
      new THREE.LineBasicMaterial({ color: 0xfff1d6, transparent: true, opacity: 0, depthTest: false }),
    )
    this.counties.renderOrder = 15
    this.group.add(this.counties)
  }

  private tex(n: string) {
    return new Promise<THREE.Texture>((ok, no) =>
      this.loader.load(`${this.base}${n}.webp`, (t) => {
        t.colorSpace = THREE.NoColorSpace // graded by eye in the shader, shown as is
        t.anisotropy = this.aniso
        ok(t)
      }, undefined, no),
    )
  }

  async loadGlobe(big: boolean) {
    this.globe.uniforms.map.value = await this.tex('globe_s')
    this.need(0)
    if (big) this.tex('globe').then((t) => (this.globe.uniforms.map.value = t)).catch(() => {})
  }
  private asked = new Set<number>()
  private need(i: number) {
    const l = this.layers[i]
    if (!l || this.asked.has(i)) return
    this.asked.add(i)
    this.tex(l.d.n).then((t) => (l.mat.uniforms.map.value = t)).catch(() => this.asked.delete(i))
  }
  loadNest() {
    this.layers.forEach((_, i) => this.need(i))
  }
  async loadCounties() {
    const rings: [number, number][][] = await (await fetch(`${this.base}counties.json`)).json()
    const pts: number[] = []
    const p = new THREE.Vector3()
    for (const r of rings)
      for (let i = 0; i + 1 < r.length; i++)
        for (const [lon, lat] of [r[i], r[i + 1]]) {
          ll(lat, lon, 1.0002, p)
          pts.push(p.x, p.y, p.z)
        }
    this.counties.geometry.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3))
  }

  update(t: number, alt: number, cam: THREE.Camera) {
    this.time.value = t
    this.eye.value.copy(cam.position)
    this.flat.value = Math.max(this.even.value, 1 - step(-2.4, -0.1, alt))
    this.glow.uniforms.k.value = 1 - step(-1.6, -2.6, alt)
    for (const l of this.layers) {
      const a = l.mat.uniforms.map.value ? step(l.d.on[0], l.d.on[1], alt) * (1 - step(l.d.off[0], l.d.off[1], alt)) * (l.d.clear ? this.clear.value : 1) : 0
      l.mat.uniforms.alpha.value = a
      l.mesh.visible = a > 0.003
    }
  }
}
