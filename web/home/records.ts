import * as THREE from 'three'

/** 16,933,535 damage records, one point per 1,000. The points settle as an iris,
 * wind up into a storm, and settle again; the pointer pushes them aside. */
export const POINTS = Math.round(16_933_535 / 1000)

export function records(canvas: HTMLCanvasElement, still: boolean) {
  const r = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: true })
  r.outputColorSpace = THREE.LinearSRGBColorSpace
  const scene = new THREE.Scene()
  const cam = new THREE.PerspectiveCamera(30, 1, 0.1, 20)
  cam.position.set(0, 0, 4.6)
  const seed = new Float32Array(POINTS * 4)
  let s = 5
  const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647)
  for (let i = 0; i < POINTS; i++) seed.set([rnd(), rnd(), rnd(), rnd()], i * 4)
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(POINTS * 3), 3))
  g.setAttribute('seed', new THREE.BufferAttribute(seed, 4))
  const m = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, depthTest: false,
    uniforms: { t: { value: 0 }, k: { value: 0 }, ptr: { value: new THREE.Vector2(9, 9) }, size: { value: 2 } },
    vertexShader: /* glsl */ `attribute vec4 seed; uniform float t, k, size; uniform vec2 ptr; varying vec3 vC; varying float vA;
    void main(){
      // iris: fibres running out from the pupil
      float fib = floor(seed.x * 220.) / 220. * 6.28318; float rr = .36 + .64 * pow(seed.y, .8);
      float wob = sin(fib * 9.) * .05 + sin(fib * 31. + rr * 6.) * .03;
      vec2 a = vec2(cos(fib + wob * rr + t * .02), sin(fib + wob * rr + t * .02)) * rr * (1. + .035 * sin(fib * 13. + t * .6));
      // storm: two arms round the same eye
      float q = pow(seed.y, .6); float arm = floor(seed.x * 2.) * 3.14159; float rs = .20 + 1.15 * q;
      float an = arm - log(rs) * 2.5 + (seed.z - .5) * (1.5 * q + .5) - t * (.34 / (.35 + rs));
      vec2 b = vec2(cos(an), sin(an) * .94) * rs;
      vec2 xy = mix(a, b, k) + (seed.zw - .5) * .012;
      float z = mix((seed.w - .5) * .1, (seed.w - .5) * .3 * (1.2 - q), k);
      vec2 d = xy - ptr; float f = exp(-dot(d, d) * 22.); xy += normalize(d + 1e-4) * f * .16; z += f * .35;
      vec3 deep = vec3(.05,.36,.42), gold = vec3(.98,.62,.22), pale = vec3(1.,.94,.82);
      float w = mix(smoothstep(.36,.62,rr), q, k);
      vC = mix(gold, deep * 1.6, smoothstep(0., .75, w)); vC = mix(vC, pale, step(.86, seed.z) * .8 + f * .6);
      vA = (.35 + .65 * seed.w) * mix(1. - smoothstep(.86, 1.02, rr) * .7, 1. - .6 * q, k);
      vec4 mv = modelViewMatrix * vec4(xy, z, 1.); gl_Position = projectionMatrix * mv; gl_PointSize = size * (.55 + .9 * seed.w * seed.w + f) * (4.6 / -mv.z);
    }`,
    fragmentShader: 'varying vec3 vC; varying float vA; void main(){ float d = length(gl_PointCoord - .5); gl_FragColor = vec4(vC, vA * smoothstep(.5, .3, d)); }',
  })
  const pts = new THREE.Points(g, m)
  pts.frustumCulled = false
  scene.add(pts)
  let seen = false
  const ptr = new THREE.Vector2(9, 9)
  const size = () => {
    const b = canvas.parentElement!.getBoundingClientRect()
    const dpr = Math.min(2, devicePixelRatio || 1)
    r.setPixelRatio(dpr)
    r.setSize(b.width, b.height, false)
    cam.aspect = b.width / b.height
    cam.position.z = cam.aspect < 1 ? 4.6 / cam.aspect : 4.6
    cam.updateProjectionMatrix()
    m.uniforms.size.value = Math.max(2.5, Math.min(b.width, b.height) / 270) * dpr
    if (still) draw(0)
  }
  const draw = (t: number) => {
    m.uniforms.t.value = t
    const c = (t % 24) / 24
    const e = (x: number) => x * x * (3 - 2 * x)
    m.uniforms.k.value = c < 0.38 ? 0 : c < 0.54 ? e((c - 0.38) / 0.16) : c < 0.84 ? 1 : 1 - e((c - 0.84) / 0.16)
    m.uniforms.ptr.value.lerp(ptr, ptr.x > 5 ? 1 : 0.14)
    pts.rotation.x = -0.12
    r.render(scene, cam)
  }
  new ResizeObserver(size).observe(canvas.parentElement!)
  size()
  if (still) return
  canvas.addEventListener('pointermove', (e) => {
    const b = canvas.getBoundingClientRect()
    const hh = Math.tan((15 * Math.PI) / 180) * cam.position.z
    const x = ((e.clientX - b.left) / b.width) * 2 - 1
    const y = 1 - ((e.clientY - b.top) / b.height) * 2
    if (ptr.x > 5) m.uniforms.ptr.value.set(x * hh * cam.aspect, y * hh)
    ptr.set(x * hh * cam.aspect, y * hh)
  }, { passive: true })
  canvas.addEventListener('pointerleave', () => ptr.set(9, 9))
  new IntersectionObserver(([e]) => (seen = e.isIntersecting)).observe(canvas)
  const t0 = performance.now()
  r.setAnimationLoop(() => { if (seen && !document.hidden) draw((performance.now() - t0) / 1000) })
}
