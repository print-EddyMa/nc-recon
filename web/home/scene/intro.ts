import * as THREE from 'three'
import { NOISE } from './geo'

/** Every picture holds the same circle in the same place, so each one opens out of the last. */
export const SHOTS = ['eclipse', 'owl', 'sun', 'trails', 'jupiter', 'helix', 'hexagon', 'richat', 'hector', 'heat'] as const

export class Intro {
  scene = new THREE.Scene()
  cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)
  /** whole numbers rest on a shot; the fraction opens the next one */
  play = { at: -1, out: 0 }
  private tex: THREE.Texture[] = []
  private mat: THREE.ShaderMaterial

  constructor() {
    const blank = new THREE.DataTexture(new Uint8Array([4, 6, 9, 255]), 1, 1)
    blank.needsUpdate = true
    this.mat = new THREE.ShaderMaterial({
      transparent: true, depthTest: false,
      uniforms: { a: { value: blank }, b: { value: blank }, k: { value: 0 }, out_: { value: 0 }, t: { value: 0 }, res: { value: new THREE.Vector2(1, 1) }, r: { value: 300 }, za: { value: 1 }, zb: { value: 1 } },
      vertexShader: 'void main(){ gl_Position = vec4(position.xy, 0., 1.); }',
      fragmentShader: /* glsl */ `uniform sampler2D a, b; uniform float k, out_, t, r, za, zb; uniform vec2 res; ${NOISE}
      vec3 shot(sampler2D s, vec2 p, float z){
        vec2 q = p / z; vec2 uv = .5 + q * vec2(300./1600., 300./1000.);
        uv = abs(uv); uv = 1. - abs(1. - uv);
        float v = smoothstep(3.3, 1.35, length(q * vec2(.86, 1.)));
        // a tall screen sees past the picture: end it in the dark, not in its mirror image
        float e = res.y > res.x ? 1. - smoothstep(1.02, 1.64, length(q * vec2(.62, 1.))) : 1.;
        return texture2D(s, uv).rgb * (.10 + .90 * v) * e;
      }
      void main(){
        vec2 p = (gl_FragCoord.xy - res * .5) / r; float d = length(p), g = atan(p.y, p.x);
        // the next picture opens from the pupil outwards, a little ragged, turning as it comes
        float e = k * 4.6; float rag = .06 * sin(g * 23.) + .05 * sin(g * 57. + 2.);
        float m = smoothstep(e + .02, e - .34, d + rag * min(e, 1.));
        float tw = (1. - k) * .35 * exp(-d);
        vec2 pb = mat2(cos(tw), -sin(tw), sin(tw), cos(tw)) * p;
        vec3 c = mix(shot(a, p, za), shot(b, pb, zb), k > 0. ? m : 0.);
        c += vec3(1.,.75,.4) * exp(-pow((d - e) * 9., 2.)) * .22 * step(.001, k) * (1. - k);
        // leaving: the circle becomes the live Earth, the surround goes last
        float hole = out_ * 1.6; float al = 1. - smoothstep(hole + .02, hole - .5, d * .9);
        al = out_ <= 0. ? 1. : al * (1. - smoothstep(.55, 1., out_));
        gl_FragColor = vec4(film(c, t) , al);
      }`,
    })
    const q = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.mat)
    q.frustumCulled = false
    this.scene.add(q)
    this.tex = [blank]
  }

  async load(base: string, loader: THREE.TextureLoader) {
    const all = await Promise.all(SHOTS.map((n) => loader.loadAsync(`${base}shot_${n}.webp`)))
    for (const t of all) t.colorSpace = THREE.NoColorSpace
    this.tex = [this.tex[0], ...all]
  }
  warm(r: THREE.WebGLRenderer) {
    for (const t of this.tex) r.initTexture(t)
  }

  update(t: number, w: number, h: number, dpr: number, disc: number) {
    const u = this.mat.uniforms
    const x = this.play.at + 1 // 0 is the dark start
    const i = Math.max(0, Math.min(this.tex.length - 1, Math.floor(x)))
    const f = x - Math.floor(x)
    u.a.value = this.tex[i]
    u.b.value = this.tex[Math.min(this.tex.length - 1, i + 1)]
    u.k.value = i + 1 < this.tex.length ? f : 0
    // a slow push in on every shot, continuous across the cut
    u.za.value = 1 + 0.05 * (f + 0.6)
    u.zb.value = 1 + 0.05 * Math.max(0, f - 0.4)
    u.out_.value = this.play.out
    u.t.value = t
    u.res.value.set(w * dpr, h * dpr)
    u.r.value = disc * dpr
  }
  dispose() {
    for (const t of this.tex) t.dispose()
    this.mat.dispose()
  }
}
