import * as THREE from 'three'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'

import { ll } from './geo'

const HERE = ll(34, -84)

/** Earth-watching satellites on polar orbits (98.2 degrees, about 700 km up),
 * drawn far larger than life. One sweeps a scan line over the ground. */
export class Satellites {
  group = new THREE.Group()
  private sats: { obj: THREE.Group; q: THREE.Quaternion; phase: number; speed: number; r: number; line: THREE.Line }[] = []
  private swath: THREE.Mesh
  private swathMat: THREE.ShaderMaterial

  constructor(renderer: THREE.WebGLRenderer, sun: THREE.Vector3, narrow: boolean) {
    const pm = new THREE.PMREMGenerator(renderer)
    const env = pm.fromScene(new RoomEnvironment(), 0.04).texture
    pm.dispose()
    const std = (o: THREE.MeshStandardMaterialParameters) => new THREE.MeshStandardMaterial({ envMap: env, envMapIntensity: 0.9, ...o })
    const foil = std({ color: 0xe0a040, metalness: 1, roughness: 0.32, flatShading: true })
    const grey = std({ color: 0xd8d4c8, metalness: 0.7, roughness: 0.4 })
    const cell = std({ color: 0x2c55b4, metalness: 0.6, roughness: 0.25, map: cells(), emissive: 0x17388f, emissiveMap: cells(), emissiveIntensity: 0.4 })
    const light = new THREE.DirectionalLight(0xffe8c4, 3.2)
    light.position.copy(sun).multiplyScalar(5)
    this.group.add(light, new THREE.AmbientLight(0x7fa0b8, 1.1))

    // Five passes, half a minute apart, so one is nearly always over the picture.
    // Each is set by where and when it crosses 35 north, and which way it is going.
    const I = (98.2 * Math.PI) / 180
    const speed = 0.042
    const passes = [
      { lon: -66, at: 10, up: false, s: 0.0165 },
      { lon: -101, at: 38, up: true, s: 0.013 },
      { lon: -72, at: 68, up: false, s: 0.015 },
      { lon: -92, at: 98, up: false, s: 0.012 },
      { lon: -62, at: 126, up: true, s: 0.014 },
    ].map((q) => {
      const rise = Math.asin(Math.sin((35 * Math.PI) / 180) / Math.sin(I))
      const a = q.up ? rise : Math.PI - rise
      const lon0 = (Math.atan2(Math.sin(a) * Math.cos(I), Math.cos(a)) * 180) / Math.PI
      return { node: (narrow ? -84 + (q.lon + 84) * 0.42 : q.lon) - lon0, phase: a - speed * q.at, speed, r: 1.11, s: q.s * (narrow ? 0.8 : 1.15) }
    })
    for (const p of passes) {
      const obj = build(foil, grey, cell)
      obj.scale.setScalar(p.s)
      const q = new THREE.Quaternion()
        .setFromAxisAngle(new THREE.Vector3(0, 1, 0), (p.node * Math.PI) / 180)
        .multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), (98.2 * Math.PI) / 180))
      const pts = Array.from({ length: 97 }, (_, i) => {
        const a = -(i / 96) * 1.5
        return new THREE.Vector3(Math.cos(a), 0, -Math.sin(a)).multiplyScalar(p.r)
      })
      const g = new THREE.BufferGeometry().setFromPoints(pts)
      g.setAttribute('color', new THREE.Float32BufferAttribute(pts.flatMap((_, i) => [1, 0.82, 0.55].map((c) => c * (1 - i / 96) ** 2 * 0.55)), 3))
      const line = new THREE.Line(g, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }))
      line.renderOrder = 21
      this.group.add(obj, line)
      this.sats.push({ obj, q, phase: p.phase, speed: p.speed, r: p.r, line })
    }
    this.swathMat = new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
      uniforms: { t: { value: 0 }, k: { value: 1 } },
      vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.); }',
      fragmentShader: 'uniform float t, k; varying vec2 vUv; void main(){ float g = smoothstep(0., .97, vUv.y); float beam = exp(-pow((vUv.x - (.5 + .5 * sin(t * 1.7))) * 9., 2.)); vec3 c = vec3(1.,.55,.22); gl_FragColor = vec4(c * k * (.05 + .10 * g + beam * .38 * (.25 + g) + step(.985, vUv.y) * .8), 1.); }',
    })
    const sg = new THREE.BufferGeometry()
    sg.setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array((33 + 33) * 3), 3))
    sg.setAttribute('uv', new THREE.Float32BufferAttribute([...Array(33)].flatMap((_, i) => [i / 32, 0]).concat([...Array(33)].flatMap((_, i) => [i / 32, 1])), 2))
    sg.setIndex([...Array(32)].flatMap((_, i) => [i, 33 + i, 34 + i, i, 34 + i, i + 1]))
    this.swath = new THREE.Mesh(sg, this.swathMat)
    this.swath.frustumCulled = false
    this.swath.renderOrder = 22
    this.group.add(this.swath)
  }

  private a = new THREE.Vector3()
  private b = new THREE.Vector3()
  private c = new THREE.Vector3()
  private m = new THREE.Matrix4()
  update(t: number, alt: number) {
    // low over the ground there is nothing overhead to see
    this.group.visible = alt > -1.9
    if (!this.group.visible) return
    // the one nearest the middle of the picture does the scanning
    let lead = 0
    let best = -1
    this.sats.forEach((s, i) => {
      const a = s.phase + t * s.speed
      const near = this.a.set(Math.cos(a), 0, -Math.sin(a)).applyQuaternion(s.q).dot(HERE)
      if (near > best) { best = near; lead = i }
    })
    this.swathMat.uniforms.k.value = Math.min(1, Math.max(0, (best - 0.72) / 0.14))
    this.sats.forEach((s, i) => {
      const a = s.phase + t * s.speed
      const p = this.a.set(Math.cos(a), 0, -Math.sin(a)).applyQuaternion(s.q)
      const v = this.b.set(-Math.sin(a), 0, -Math.cos(a)).applyQuaternion(s.q) // direction of travel
      const side = this.c.crossVectors(v, p)
      s.obj.position.copy(p).multiplyScalar(s.r)
      s.obj.quaternion.setFromRotationMatrix(this.m.makeBasis(side, p, v.clone().negate()))
      s.line.quaternion.copy(s.q).multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), a))
      if (i === lead) {
        const pos = this.swath.geometry.attributes.position as THREE.BufferAttribute
        const from = p.clone().multiplyScalar(s.r)
        for (let k = 0; k <= 32; k++) {
          const w = (k / 32 - 0.5) * 0.36
          const g = p.clone().multiplyScalar(Math.cos(w)).addScaledVector(side, Math.sin(w)).multiplyScalar(1.002)
          pos.setXYZ(k, from.x, from.y, from.z)
          pos.setXYZ(33 + k, g.x, g.y, g.z)
        }
        pos.needsUpdate = true
      }
    })
    this.swathMat.uniforms.t.value = t
  }
}

function cells() {
  const c = document.createElement('canvas')
  c.width = 128
  c.height = 64
  const x = c.getContext('2d')!
  x.fillStyle = '#fff'
  x.fillRect(0, 0, 128, 64)
  x.strokeStyle = '#8b8f9c'
  for (let i = 0; i <= 8; i++) { x.beginPath(); x.moveTo(i * 16, 0); x.lineTo(i * 16, 64); x.stroke() }
  for (let i = 0; i <= 4; i++) { x.beginPath(); x.moveTo(0, i * 16); x.lineTo(128, i * 16); x.stroke() }
  return new THREE.CanvasTexture(c)
}

function build(foil: THREE.Material, grey: THREE.Material, cell: THREE.Material) {
  const g = new THREE.Group()
  const add = (geo: THREE.BufferGeometry, m: THREE.Material, x: number, y: number, z: number, rx = 0) => {
    const o = new THREE.Mesh(geo, m)
    o.position.set(x, y, z)
    o.rotation.x = rx
    g.add(o)
    return o
  }
  // crinkled foil body
  const body = new THREE.BoxGeometry(0.8, 0.8, 1.5, 5, 5, 8)
  const p = body.attributes.position
  for (let i = 0; i < p.count; i++) {
    const n = Math.sin(p.getX(i) * 31 + p.getY(i) * 47 + p.getZ(i) * 23) * 0.018
    p.setXYZ(i, p.getX(i) + n, p.getY(i) + n, p.getZ(i) - n)
  }
  body.computeVertexNormals()
  add(body, foil, 0, 0, 0)
  add(new THREE.CylinderGeometry(0.26, 0.3, 0.5, 24), grey, 0, -0.6, 0.35)
  add(new THREE.CylinderGeometry(0.17, 0.17, 0.3, 24), foil, 0, -0.55, -0.35)
  add(new THREE.SphereGeometry(0.34, 24, 10, 0, Math.PI * 2, 0, 0.9), grey, 0, -0.62, -0.95, Math.PI)
  for (const s of [-1, 1]) {
    add(new THREE.BoxGeometry(0.5, 0.05, 0.05), grey, s * 0.6, 0.1, 0)
    for (let i = 0; i < 3; i++) add(new THREE.BoxGeometry(1.05, 0.03, 1.15), cell, s * (1.4 + i * 1.1), 0.1, 0, 0.35)
  }
  return g
}
