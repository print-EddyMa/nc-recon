import * as THREE from 'three'

const AS = { imageOrientation: 'flipY', premultiplyAlpha: 'none', colorSpaceConversion: 'none' } as const

/** Some browsers take the flip option and ignore it, which would stand the Earth on its head. */
async function flips() {
  try {
    const c = document.createElement('canvas')
    c.width = 1
    c.height = 2
    const g = c.getContext('2d', { willReadFrequently: true })!
    g.fillStyle = '#fff'
    g.fillRect(0, 0, 1, 1)
    const b = await new Promise<Blob | null>((ok) => c.toBlob(ok))
    const m = await createImageBitmap(b!, AS)
    g.clearRect(0, 0, 1, 2)
    g.drawImage(m, 0, 0)
    return g.getImageData(0, 1, 1, 1).data[3] > 200 && g.getImageData(0, 0, 1, 1).data[3] < 50
  } catch {
    return false
  }
}

/** Pictures decoded off the main thread and put on the graphics card as they arrive, so the
    first frame that shows one never waits for it. */
export class Pictures {
  private r: THREE.WebGLRenderer
  private aniso: number
  private fast = flips()
  private kept = new Map<THREE.Texture, string>()

  constructor(r: THREE.WebGLRenderer) {
    this.r = r
    this.aniso = Math.min(8, r.capabilities.getMaxAnisotropy())
    // a phone may take the graphics card away from a page in the background; fetch them again
    r.domElement.addEventListener('webglcontextlost', () => { for (const t of this.kept.keys()) t.image = null })
    r.domElement.addEventListener('webglcontextrestored', () => {
      for (const [t, url] of this.kept) this.bitmap(url).then((b) => this.put(t, b)).catch(() => {})
    })
  }

  private async bitmap(url: string) {
    const a = await fetch(url)
    if (!a.ok) throw new Error(`${a.status} ${url}`)
    return createImageBitmap(await a.blob(), AS)
  }
  private put(t: THREE.Texture, b: ImageBitmap) {
    t.image = b
    t.needsUpdate = true
    t.onUpdate = () => { b.close(); t.onUpdate = null }
    this.r.initTexture(t)
  }

  async get(url: string, shrinks = true) {
    const fast = await this.fast
    const t = fast ? new THREE.Texture() : await new THREE.TextureLoader().loadAsync(url)
    t.colorSpace = THREE.NoColorSpace // graded by eye in the shaders, shown as is
    t.anisotropy = shrinks ? this.aniso : 1
    if (!shrinks) { // shown at about its own size: no smaller copies needed
      t.generateMipmaps = false
      t.minFilter = THREE.LinearFilter
    }
    if (!fast) {
      this.r.initTexture(t)
      return t
    }
    t.flipY = false // the bitmap already is
    this.put(t, await this.bitmap(url))
    this.kept.set(t, url)
    t.addEventListener('dispose', () => this.kept.delete(t))
    return t
  }
}
