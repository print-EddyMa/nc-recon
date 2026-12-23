import * as THREE from 'three'
import { NOISE } from './geo'

/** The valley in 3D: USGS 3DEP elevation under NC OneMap imagery, building
 * outlines standing on it. Outlines are neutral: no damage levels here.
 * Units are kilometres; the block is 7.2 by 5 km. */
const W = 7.2
const H = 5
const DW = 432
const DH = 300
const LIFT = 1.5

export class Valley {
  scene = new THREE.Scene()
  cam = new THREE.PerspectiveCamera(35, 1, 0.05, 40)
  ready = false
  /** 0 hidden, 1 shown */
  fade = { value: 0 }
  /** camera: 0 straight down (matches the last aerial view), 1 low over the town */
  low = 0
  private t = { value: 0 }
  private scan = { value: -1 }
  private dem = new Float32Array(DW * DH)
  private began: Promise<void> | null = null

  private web: string
  private loader: THREE.TextureLoader
  private aniso: number

  constructor(web: string, loader: THREE.TextureLoader, aniso: number) {
    this.web = web
    this.loader = loader
    this.aniso = aniso
  }

  load() {
    return (this.began ??= this.build().catch((e) => {
      this.began = null
      throw e
    }))
  }

  private at(u: number, v: number) {
    const x = Math.min(DW - 1, Math.max(0, u * (DW - 1)))
    const y = Math.min(DH - 1, Math.max(0, v * (DH - 1)))
    return this.dem[Math.round(y) * DW + Math.round(x)]
  }

  private async build() {
    const [b64, boxes, tex] = await Promise.all([
      fetch(`${this.web}dem.json`).then((r) => r.json() as Promise<string>),
      fetch(`${this.web}home/buildings.json`).then((r) => r.json() as Promise<number[][]>),
      this.loader.loadAsync(`${this.web}post.webp`),
    ])
    const raw = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))
    const dm = new Uint16Array(raw.buffer)
    let lo = Infinity
    for (const d of dm) lo = Math.min(lo, d)
    for (let i = 0; i < DW * DH; i++) this.dem[i] = ((dm[i] - lo) / 10000) * LIFT

    tex.colorSpace = THREE.NoColorSpace
    tex.anisotropy = this.aniso
    const g = new THREE.PlaneGeometry(W, H, DW - 1, DH - 1)
    g.rotateX(-Math.PI / 2)
    const p = g.attributes.position
    for (let i = 0; i < p.count; i++) p.setY(i, this.dem[i])
    g.computeVertexNormals()
    const u = { t: this.t, fade: this.fade, scan: this.scan, map: { value: tex } }
    this.scene.add(new THREE.Mesh(g, new THREE.ShaderMaterial({
      transparent: true, uniforms: u,
      vertexShader: 'varying vec2 vUv; varying vec3 vN, vP; void main(){ vUv = uv; vN = normal; vP = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.); }',
      fragmentShader: /* glsl */ `uniform sampler2D map; uniform float t, fade, scan; varying vec2 vUv; varying vec3 vN, vP; ${NOISE}
      void main(){
        vec3 c = texture2D(map, vUv).rgb; float l = dot(c, vec3(.3,.59,.11));
        vec3 ink = mix(vec3(.01,.045,.06), vec3(.13,.30,.27), smoothstep(.05,.42,l)); ink = mix(ink, vec3(1.,.93,.80), smoothstep(.34,.95,l));
        c = mix(c, ink, .5);
        float sun = max(dot(normalize(vN), normalize(vec3(-.6,.55,-.45))), 0.);
        c *= .42 + 1.25 * sun;
        float d = vP.x - scan;
        c += vec3(1.,.42,.12) * (exp(-d * d * 900.) * .9 + smoothstep(-.55, 0., d) * step(d, 0.) * .13);
        vec2 q = min(vUv, 1. - vUv) * vec2(${(W / H).toFixed(2)}, 1.);
        float a = smoothstep(0., .22, min(q.x, q.y));
        gl_FragColor = vec4(film(c * a, t), fade);
      }`,
    })))

    const box = new THREE.BoxGeometry(1, 1, 1)
    box.translate(0, 0.5, 0)
    const n = boxes.length
    const mat = new THREE.ShaderMaterial({
      transparent: true, uniforms: { t: this.t, fade: this.fade, scan: this.scan },
      vertexShader: /* glsl */ `varying vec3 vN; varying float vX, vY; uniform float scan, fade;
      void main(){
        vec4 o = instanceMatrix * vec4(0.,0.,0.,1.); vX = o.x; vY = position.y;
        vec3 q = position; q.y *= fade * (.35 + .65 * smoothstep(-.05, .25, scan - vX) + .35 * exp(-pow((scan - vX - .12) * 7., 2.)));
        vN = mat3(instanceMatrix) * normal; gl_Position = projectionMatrix * modelViewMatrix * instanceMatrix * vec4(q,1.); }`,
      fragmentShader: /* glsl */ `varying vec3 vN; varying float vX, vY; uniform float t, fade, scan; ${NOISE}
      void main(){ float s = .5 + .5 * max(dot(normalize(vN), normalize(vec3(-.6,.7,-.4))), 0.); float hot = exp(-max(scan - vX, 0.) * 3.2) * step(vX, scan);
        vec3 c = mix(vec3(.93,.88,.78), vec3(1.,.40,.10), hot) * s * (.6 + .4 * vY); gl_FragColor = vec4(film(c, t), fade); }`,
    })
    const inst = new THREE.InstancedMesh(box, mat, n)
    const m = new THREE.Matrix4()
    const q = new THREE.Quaternion()
    const up = new THREE.Vector3(0, 1, 0)
    boxes.forEach(([bu, bv, w, h, deg], i) => {
      const big = Math.min(w, h)
      q.setFromAxisAngle(up, (deg * Math.PI) / 180)
      m.compose(new THREE.Vector3((bu - 0.5) * W, this.at(bu, bv) - 0.002, (bv - 0.5) * H), q, new THREE.Vector3(w / 1000, (big > 30 ? 0.016 : 0.011) * LIFT, h / 1000))
      inst.setMatrixAt(i, m)
    })
    inst.frustumCulled = false
    this.scene.add(inst)
    this.ready = true
  }

  /** straight-down view covering the same ground as the Earth camera at height km */
  update(t: number, w: number, h: number, km: number, sway: number, nod: number, drag: number) {
    this.t.value = t
    // one pass every 9 s along the built-up strip
    this.scan.value = -1.1 + ((t % 9) / 9) * 3.4
    const k = this.low * this.low * (3 - 2 * this.low)
    const tx = 0.17
    const tz = -0.08
    const ty = 0.05
    const ang = -0.5 * k + Math.sin(t * 0.07) * 0.22 * k + sway * 0.6 * k + drag
    const pitch = (1.12 + nod * 0.012) * k
    const dist = THREE.MathUtils.lerp(km, w < h ? 2.5 : 1.75, k)
    this.cam.position.set(
      tx + Math.sin(ang) * Math.sin(pitch) * dist,
      ty + Math.cos(pitch) * dist,
      tz + Math.cos(ang) * Math.sin(pitch) * dist,
    )
    this.cam.up.set(-Math.sin(ang) * Math.cos(pitch), Math.sin(pitch), -Math.cos(ang) * Math.cos(pitch))
    this.cam.lookAt(tx, ty, tz)
    this.cam.aspect = w / h
    this.cam.setViewOffset(w, h, 0, -0.04 * k * h, w, h)
    this.cam.updateProjectionMatrix()
  }
}
