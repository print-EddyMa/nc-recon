import * as THREE from 'three'

/** Pictures decoded off the main thread and put on the graphics card as they arrive, so the
    first frame that shows one never waits for it. */
export class Pictures {
  private r: THREE.WebGLRenderer
  private aniso: number
  constructor(r: THREE.WebGLRenderer) {
    this.r = r
    this.aniso = Math.min(8, r.capabilities.getMaxAnisotropy())
  }

  async get(url: string) {
    const a = await fetch(url)
    if (!a.ok) throw new Error(`${a.status} ${url}`)
    const bmp = await createImageBitmap(await a.blob(), { imageOrientation: 'flipY', premultiplyAlpha: 'none', colorSpaceConversion: 'none' })
    const t = new THREE.Texture(bmp)
    t.flipY = false // the bitmap already is
    t.colorSpace = THREE.NoColorSpace // graded by eye in the shaders, shown as is
    t.anisotropy = this.aniso
    t.needsUpdate = true
    t.onUpdate = () => bmp.close()
    this.r.initTexture(t)
    return t
  }
}
