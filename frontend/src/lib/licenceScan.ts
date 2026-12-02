// ─── DRIVING LICENCE SCAN ────────────────────────────────────────────────────
// Reads an Indian driving licence from a photo, entirely in the browser (Tesseract OCR): the picture never leaves the
// device and is not stored. The text recogniser is loaded only when someone scans (it is a few MB).
//
// Indian licence numbers are SS RR YYYY NNNNNNN: state code, RTO number, year of issue, 7-digit serial
// (e.g. MH04 20150088319). OCR often reads 0 as O, 1 as I or l, 5 as S, 8 as B; those are corrected only where the
// format expects a digit. What is read fills the form for a person to check against the card; nothing is trusted.

/** State and union-territory codes used on Indian licences. */
const STATE_CODES = new Set(('AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB PY RJ SK TN TR TS UK UP WB').split(' '))
const DIGIT_FIX: Record<string, string> = { O: '0', Q: '0', D: '0', I: '1', L: '1', '|': '1', S: '5', B: '8', Z: '2', G: '6', T: '7' }

export interface LicenceFields {
  licenceNumber: string | null      // formatted "MH04 20150088319"
  name: string | null
  validTill: string | null          // YYYY-MM-DD
  expired: boolean
}

const digits = (s: string) => s.split('').map(c => DIGIT_FIX[c] ?? c).join('')

/** The licence number in OCR text, corrected and formatted, or null. */
export function findLicenceNumber(text: string): string | null {
  // Join each line's characters (OCR splits "MH04 2015 0088319" in different ways) and scan for the shape.
  const lines = text.toUpperCase().split(/\n+/)
  for (const raw of [...lines, lines.join(' ')]) {
    const squashed = raw.replace(/[\s\-–./:]/g, '')
    const re = /([A-Z]{2})([0-9OQDILSBZGT|]{2})((?:19|20|I9|2O|1Q)[0-9OQDILSBZGT|]{2})([0-9OQDILSBZGT|]{7})/g
    for (let m = re.exec(squashed); m; m = re.exec(squashed)) {
      const [state, rto, year, serial] = [m[1], digits(m[2]), digits(m[3]), digits(m[4])]
      const y = Number(year)
      if (!STATE_CODES.has(state) || !/^\d{2}$/.test(rto) || !/^\d{7}$/.test(serial) || y < 1950 || y > new Date().getFullYear()) {
        re.lastIndex = m.index + 1
        continue
      }
      return `${state}${rto} ${year}${serial}`
    }
  }
  return null
}

/** The holder's name: the value after a "Name" label (not "Father's name" / "S/D/W of"). */
export function findName(text: string): string | null {
  for (const line of text.split(/\n+/)) {
    const m = line.match(/^\s*name\s*[:.\-]?\s*([A-Za-z][A-Za-z .']{2,60})$/i)
    if (m) {
      const name = m[1].replace(/\s+/g, ' ').trim()
      if (name.split(' ').length <= 5) return name.toLowerCase().replace(/\b[a-z]/g, c => c.toUpperCase())
    }
  }
  return null
}

/** "Valid Till: 14-03-2041", "Validity (NT) 13/05/2035" -> "2041-03-14". Takes the latest date if several. */
export function findValidTill(text: string): string | null {
  const re = /valid(?:ity)?\s*(?:till|upto|up\s*to)?\s*(?:\((?:nt|tr)\))?\s*[:.\-]?\s*(\d{2})[\/\-.](\d{2})[\/\-.](\d{4})/gi
  let best: string | null = null
  for (let m = re.exec(text); m; m = re.exec(text)) {
    const [d, mo, y] = [Number(m[1]), Number(m[2]), Number(m[3])]
    if (d < 1 || d > 31 || mo < 1 || mo > 12) continue
    const iso = `${y}-${String(mo).padStart(2, '0')}-${String(d).padStart(2, '0')}`
    if (!best || iso > best) best = iso
  }
  return best
}

export function parseLicence(text: string, today = new Date()): LicenceFields {
  const validTill = findValidTill(text)
  return { licenceNumber: findLicenceNumber(text), name: findName(text), validTill,
    expired: validTill != null && validTill < today.toISOString().slice(0, 10) }
}

/** Shrinks big phone photos and turns them grey: faster and more accurate OCR. */
async function prepare(file: Blob): Promise<HTMLCanvasElement> {
  const bitmap = await createImageBitmap(file)
  const scale = Math.min(1, 2000 / Math.max(bitmap.width, bitmap.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(bitmap.width * scale)
  canvas.height = Math.round(bitmap.height * scale)
  const ctx = canvas.getContext('2d')!
  ctx.filter = 'grayscale(1) contrast(1.25)'
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  bitmap.close()
  return canvas
}

/** OCR the photo and pick out the licence fields. onProgress gets 0..1 while the recogniser works. */
export async function scanLicence(file: Blob, onProgress?: (p: number) => void): Promise<LicenceFields & { text: string }> {
  const { createWorker } = await import('tesseract.js')
  const worker = await createWorker('eng', 1, {
    logger: (m: { status: string; progress: number }) => { if (m.status === 'recognizing text') onProgress?.(m.progress) },
  })
  try {
    const { data } = await worker.recognize(await prepare(file))
    return { ...parseLicence(data.text), text: data.text }
  } finally {
    await worker.terminate()
  }
}
