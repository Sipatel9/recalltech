// Conservative extraction from photographed electronics box labels.
// Evidence is copied from PRINTED OCR text; no IMEI/serial catalogue requests.
const tidy = s => String(s || '').replace(/\s+/g, ' ').trim()
const luhn15 = value => {
  if (!/^\d{15}$/.test(value)) return false
  let sum = 0
  for (let i = 0; i < 15; i++) {
    let n = Number(value[i])
    if (i % 2) { n *= 2; if (n > 9) n -= 9 }
    sum += n
  }
  return sum % 10 === 0
}
const appleModels = /\biPhone\s+(?:1[0-9]|[2-9])\s*(?:Pro\s*Max|Pro|Plus|mini|e)?\b/ig
const capacities = /\b(64|128|256|512)\s*(?:GB|G[B8])\b|\b(1|2)\s*TB\b/ig
const colours = ['Natural Titanium','Blue Titanium','White Titanium','Black Titanium','Desert Titanium','Space Black','Space Gray','Space Grey','Silver','Gold','Rose Gold','Midnight','Starlight','Deep Purple','Purple','Sierra Blue','Pacific Blue','Alpine Green','Green','Pink','Blue','Black','White','Red','Yellow','Teal','Ultramarine']

export function extractElectronicsLabelEvidence(rawText) {
  const text = String(rawText || '').slice(0, 12000)
  const lines = text.split(/\r?\n/).map(tidy).filter(Boolean)
  const result = { fields: {}, evidence: {}, warnings: [] }
  // Require explicit iPhone model lettering, not inferred from a barcode/part number.
  const candidates = [...text.matchAll(appleModels)].map(m => tidy(m[0]).replace(/\s+/g, ' '))
  if (candidates.length) {
    const distinct = [...new Set(candidates.map(v => v.toLowerCase()))]
    if (distinct.length === 1) {
      result.fields.brand = 'Apple'
      result.fields.model = candidates[0].replace(/iPhone/i, 'iPhone')
      result.evidence.model = candidates[0]
    } else result.warnings.push('Multiple different iPhone models appeared; check the printed label manually.')
  }
  // Storage must include units. Reject ambiguity rather than guessing.
  const stores = [...text.matchAll(capacities)].map(m => tidy(m[0]).toUpperCase().replace(/\s+/g, ''))
  const uniqueStores = [...new Set(stores)]
  if (uniqueStores.length === 1) {
    result.fields.storage_capacity = uniqueStores[0]
    result.evidence.storage_capacity = uniqueStores[0]
  } else if (uniqueStores.length > 1) result.warnings.push('Multiple capacities detected; storage was not suggested.')
  // Colour must be in the OCR near a printed colour label, or an explicit Apple colour name.
  const colourLine = lines.find(line => /\bcolou?r\s*[:\-]/i.test(line))
  const colourText = colourLine || (result.fields.model ? text : '')
  const colourHits = colours.filter(c => new RegExp(`\\b${c.replace(/ /g, '\\s+')}\\b`, 'i').test(colourText))
  // Prevent 'Black' colliding with 'Space Black' etc.
  const longest = colourHits.filter(c => !colourHits.some(other => other.length > c.length && other.toLowerCase().includes(c.toLowerCase())))
  if (longest.length === 1) {
    result.fields.colour = longest[0]
    result.evidence.colour = colourLine || longest[0]
  } else if (longest.length > 1) result.warnings.push('Multiple colours detected; colour was not suggested.')
  // Personal identifiers only with an explicit nearby label and validation.
  const imeis = [...text.matchAll(/\bIMEI\s*(?:1|2)?\s*[:#-]?\s*(\d[\d\s-]{13,22}\d)/ig)]
    .map(m => m[1].replace(/\D/g, '')).filter(luhn15)
  if ([...new Set(imeis)].length === 1) {
    result.fields.imei = imeis[0]
    result.evidence.imei = 'IMEI-labelled 15-digit number, checksum passed'
  } else if (imeis.length > 1) result.warnings.push('Conflicting IMEIs detected; enter manually.')
  const serials = [...text.matchAll(/\b(?:Serial(?:\s+No(?:\.|umber)?)?|S\/N)\s*[:#-]\s*([A-Z0-9]{8,18})\b/ig)]
    .map(m => m[1].toUpperCase())
  if ([...new Set(serials)].length === 1) {
    result.fields.serial_number = serials[0]
    result.evidence.serial_number = 'Printed serial label'
  } else if (serials.length > 1) result.warnings.push('Conflicting serial numbers detected; enter manually.')
  if (!Object.keys(result.fields).length) result.warnings.push('No unambiguous electronics details found. Use manual review.')
  return result
}
