// Stands in for p5's friendly-error helper, which downloads its translations
// from a CDN on load. This page sends nothing to other sites.
const quiet = () => ''
export const r = Object.assign(quiet, { addTranslations: quiet, setLanguage: quiet })
export class t { static disableFriendlyErrors = true; static log() {} static error() {} static warn() {} }
export class n {}
export { quiet as a, quiet as c, quiet as i, quiet as l, quiet as o, quiet as s, quiet as u }
