/**
 * RecallTech label OCR text parsing (read-only, no network / database calls).
 * Never guesses IMEI or serial values. Values must be present in OCR text.
 */
export function isValidIMEI(value) {
  if (!/^\d{15}$/.test(value || '')) return false
  let total = 0
  for (let i = 0; i < 15; i++) {
    let n = Number(value[i])
    if (i % 2 === 1) {
      n *= 2
      if (n > 9) n -= 9
    }
    total += n
  }
  return total % 10 === 0
}

const cleaned = text => String(text || '').normalize('NFKC')
  .replace(/[\u200b-\u200d\ufeff]/g, '')
  .replace(/[\u2010-\u2015]/g, '-')
  .replace(/\u00a0/g, ' ')

function findModel(text) {
  const patterns = [
    { brand: 'Apple', category: 'phone', re: /\biPhone\s*\d{1,2}\s*(?:Pro\s*Max|Pro|Plus|mini|Air|e)?\b/ig },
    { brand: 'Apple', category: 'tablet', re: /\biPad\s*(?:Pro|Air|mini)?\s*(?:\d+(?:st|nd|rd|th)?\s*(?:gen(?:eration)?)?|M\d)?\b/ig },
    { brand: 'Apple', category: 'laptop', re: /\bMacBook\s*(?:Pro|Air)\s*(?:\d{2}(?:-inch)?)?\b/ig },
    { brand: 'Samsung', category: 'phone', re: /\b(?:Samsung\s*)?Galaxy\s*(?:S\s*\d{1,2}\s*(?:Ultra|Plus|\+|FE)?|A\s*\d{1,2}\s*(?:5G)?|Z\s*(?:Fold|Flip)\s*\d+|Note\s*\d+\s*(?:Ultra)?|M\s*\d{1,2})\b/ig },
    { brand: 'Samsung', category: 'tablet', re: /\bGalaxy\s*Tab\s*S\s*\d+(?:\s*(?:Ultra|Plus|\+|FE))?\b/ig },
    { brand: 'Google', category: 'phone', re: /\b(?:Google\s*)?Pixel\s*\d{1,2}\s*(?:Pro\s*XL|Pro|XL|a)?\b/ig },
  ]
  const matches = []
  for (const p of patterns) {
    for (const m of text.matchAll(p.re)) {
      let model = m[0].replace(/\s+/g, ' ').trim()
      if (p.brand === 'Samsung') model = model.replace(/^Samsung\s+/i, '')
      if (p.brand === 'Google') model = model.replace(/^Google\s+/i, '')
      matches.push({ brand: p.brand, category: p.category, model })
    }
  }
  // Longest match keeps 'Pro Max' rather than just 'Pro'.
  matches.sort((a, b) => b.model.length - a.model.length)
  if (matches[0]) return matches[0]
  return findSamsungModelCode(text)
}

// Samsung boxes print a model CODE ("SM-S948B/DS") rather than the marketing
// name. Used only when no named model was found. OCR often reads the letter
// after "SM-" as the digit 5, so S/5 is accepted in that one position.
function findSamsungModelCode(text) {
  const re = /\b[S5]M\s*[-\u2013]?\s*([A-Z5])(\d{3,4})([A-Z]{0,2})(?:\s*\/\s*[A-Z]{1,3})?\b/g
  const codes = []
  for (const m of text.toUpperCase().matchAll(re)) {
    const series = m[1] === '5' ? 'S' : m[1]
    codes.push({ series, code: `SM-${series}${m[2]}${m[3]}` })
  }
  const distinct = [...new Set(codes.map(c => c.code))]
  if (distinct.length !== 1) return null
  const series = codes[0].series
  const category = ['X', 'T', 'P'].includes(series) ? 'tablet' : ['R', 'L'].includes(series) ? '' : 'phone'
  return { brand: 'Samsung', category, model: distinct[0] }
}

function findCapacity(lines) {
  const hits = []
  const warnings = []
  const tentative = []
  for (const line of lines) {
    // Do not confuse a laptop's RAM with its storage capacity.
    const isRam = /\b(?:RAM|memory|LPDDR|DDR[345])\b/i.test(line) && !/\b(?:storage|capacity|SSD|ROM)\b/i.test(line)
    if (isRam) continue
    const priority = /\b(?:storage|capacity|SSD|ROM)\b/i.test(line) ? 3 : /\b(?:iPhone|Galaxy|Pixel|iPad|MacBook)\b/i.test(line) ? 2 : 1
    // Accept clear units, plus common single-character OCR confusions
    // such as 128G8 (B read as 8) or 256 G B (spaces). Never manufacture
    // an entire missing unit from digits alone.
    const re = /\b(32|64|128|256|512|1024|2048)\s*G\s*[B86](?![A-Za-z0-9])|\b(1|2|4)\s*T\s*[B8](?![A-Za-z0-9])/gi
    for (const m of line.matchAll(re)) {
      const value = m[1] ? `${m[1]}GB` : `${m[2]}TB`
      hits.push({ value, priority })
    }
    // E.g. the user's iPhone box was OCR'd as "12853", though the
    // actual label reads 128GB. This is *not* reliable enough to autofill.
    // Flag it to the operator for manual confirmation instead.
    if (/\b(?:32|64|128|256|512|1024|2048)(?:53|58|G3|G5)(?!\d)/i.test(line) && priority >= 2) {
      warnings.push('Possible storage-capacity OCR error (for example 12853). Check the printed GB value and enter storage manually.')
      for (const m of line.matchAll(/\b(32|64|128|256|512|1024|2048)(?:53|58|G3|G5)(?!\d)/gi)) {
        tentative.push(`${m[1]}GB`) // Review candidate only, NEVER automatically applied.
      }
    }
  }
  const distinct = [...new Set(hits.map(x => x.value))]
  if (distinct.length > 1) {
    warnings.push('Conflicting storage capacities detected. Confirm the printed capacity manually.')
    return { value: '', warnings, candidates: [] }
  }
  hits.sort((a, b) => b.priority - a.priority)
  return { value: hits[0]?.value || '', warnings, candidates: hits.length ? [] : [...new Set(tentative)] }
}

const colours = [
  'Desert Titanium', 'Natural Titanium', 'White Titanium', 'Black Titanium', 'Blue Titanium',
  'Sierra Blue', 'Pacific Blue', 'Alpine Green', 'Deep Purple', 'Dark Purple', 'Rose Gold',
  'Space Black', 'Space Grey', 'Space Gray', 'Cosmic Orange', 'Cloud White',
  'Midnight Green', 'Titanium Gray', 'Titanium Grey', 'Graphite', 'Starlight',
  // Samsung colour names
  'Titanium Black', 'Titanium Violet', 'Titanium Yellow', 'Titanium Silverblue',
  'Titanium Silver', 'Titanium Jetblack', 'Titanium Whitesilver', 'Titanium Blue',
  'Phantom Black', 'Phantom Silver', 'Onyx Black', 'Marble Grey', 'Marble Gray',
  'Cobalt Violet', 'Amber Yellow', 'Jade Green', 'Icyblue', 'Icy Blue', 'Navy',
  'Silver Shadow', 'Mint Green', 'Light Blue', 'Lavender', 'Cream',
  'Midnight', 'Ultramarine', 'Obsidian', 'Porcelain', 'Hazel', 'Mint', 'Teal',
  'Silver', 'Gold', 'Purple', 'Green', 'Yellow', 'Orange', 'Pink',
  'Black', 'White', 'Blue', 'Gray', 'Grey', 'Red'
]
function findColour(lines) {
  const normalizeLine = s => s.replace(/\s+/g, ' ').replace(/\b(?:Titaniurn|Titanlum|Titaniurn)\b/gi, 'Titanium')
  const hits = []
  for (const line of lines) {
    const corrected = normalizeLine(line)
    for (const colour of colours) {
      const escaped = colour.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
      if (new RegExp(`\\b${escaped}\\b`, 'i').test(corrected)) {
        const priority = /\b(?:colou?r|finish)\b/i.test(line) ? 3 : /\b(?:iPhone|Galaxy|Pixel|iPad|MacBook)\b/i.test(line) ? 2 : 1
        hits.push({ colour, priority, length: colour.length })
      }
    }
  }
  hits.sort((a, b) => b.priority - a.priority || b.length - a.length)
  return hits[0]?.colour || ''
}

// Only convert lookalike letters in a string explicitly labelled IMEI.
function numericCandidate(fragment) {
  const chars = String(fragment).replace(/[^0-9OQIl|SBZ]/gi, '')
    .replace(/[OQ]/gi, '0').replace(/[Il|]/g, '1')
    .replace(/S/gi, '5').replace(/B/gi, '8').replace(/Z/gi, '2')
  return chars.length === 15 && isValidIMEI(chars) ? chars : ''
}

function findIMEI(lines) {
  const matches = []
  let imeiLabelSeen = false
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    const label = /\bIME[I1l](?:\s*[/\-]\s*MEID)?(?:\s*[12])?\b/i.exec(line)
    if (!label) continue
    imeiLabelSeen = true
    const labelNumber = /(?:\s*2)\b/.test(label[0]) ? 2 : 1
    const remaining = line.slice(label.index + label[0].length)
    const sources = [remaining, lines[i + 1] || '']
    for (const [offset, candidateLine] of sources.entries()) {
      if (offset === 1 && /\b(?:IMEI|Serial|SN|EID|Model|Part)\b/i.test(candidateLine)) continue
      // Fifteen OCR digit-like chars, with optional spaces/hyphens between them.
      const re = /(^|[^A-Za-z0-9])([0-9OQIl|SBZ](?:[\s\-]*[0-9OQIl|SBZ]){14})(?![A-Za-z0-9])/g
      for (const m of candidateLine.matchAll(re)) {
        const candidate = numericCandidate(m[2])
        if (candidate) matches.push({ value: candidate, priority: labelNumber, line: i })
      }
      if (matches.some(m => m.line === i)) break
    }
  }
  matches.sort((a, b) => a.priority - b.priority || a.line - b.line)
  const distinct = [...new Set(matches.map(m => m.value))]
  return { value: matches[0]?.value || '', labelSeen: imeiLabelSeen, values: distinct }
}

function findSerial(lines) {
  const labelRe = /\b(?:serial(?:\s*(?:no\.?|number|#))?|s\s*[\/]\s*n|s\.\s*n\.?)\b\s*[:#\-\.]?\s*/i
  let serialLabelSeen = false
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    const m = labelRe.exec(line)
    if (!m) continue
    serialLabelSeen = true
    const fragments = [line.slice(m.index + m[0].length), lines[i + 1] || '']
    for (const [idx, fragment] of fragments.entries()) {
      if (idx === 1 && /^(?:IMEI|EID|Model|Part|Colour|Color|Storage)\b/i.test(fragment)) continue
      const token = /^\s*[:#\-.]*\s*([A-Z0-9]{8,20})(?![A-Z0-9])/i.exec(fragment)
      if (!token) continue
      const value = token[1].toUpperCase()
      if (value === 'NUMBER' || (value.length === 15 && /^\d+$/.test(value))) continue
      return { value, labelSeen: serialLabelSeen }
    }
  }
  return { value: '', labelSeen: serialLabelSeen }
}

export function parseBoxLabel(rawText) {
  const text = cleaned(rawText)
  const lines = text.split(/\r?\n/).map(s => s.trim()).filter(Boolean)
  const model = findModel(text)
  const imei = findIMEI(lines)
  const serial = findSerial(lines)
  const capacity = findCapacity(lines)
  const details = {
    ...(model ? { ...(model.category ? { category: model.category } : {}), brand: model.brand, model: model.model } : {}),
    colour: findColour(lines),
    storage_capacity: capacity.value,
    imei: imei.value,
    serial_number: serial.value
  }
  return {
    details,
    imeiLabelSeen: imei.labelSeen,
    serialLabelSeen: serial.labelSeen,
    imeiCandidates: imei.values,
    // These candidates are ONLY for explicit human selection in the UI.
    reviewCandidates: { storage_capacity: capacity.candidates, serial_number: [] },
    warnings: [
      ...capacity.warnings,
      ...(imei.labelSeen && !imei.value ? ['IMEI text was seen but no valid 15-digit IMEI passed its checksum. Enter it manually.'] : []),
      ...(serial.labelSeen && !serial.value ? ['Serial label was seen but the serial number could not be read confidently.'] : []),
    ]
  }
}

export function mergeLabelPasses(first, second) {
  const details = { ...first.details }
  for (const [key, value] of Object.entries(second.details)) {
    if (!details[key] && value) details[key] = value
  }
  const warnings = [...new Set([...first.warnings, ...second.warnings])]
    .filter(w => !(details.imei && w.includes('no valid 15-digit IMEI')))
    .filter(w => !(details.serial_number && w.includes('serial number could not')))
  const reviewCandidates = { storage_capacity: [], serial_number: [] }

  if (first.details.imei && second.details.imei && first.details.imei !== second.details.imei) {
    details.imei = ''
    warnings.push('OCR passes found different IMEI values. Check the printed IMEI manually; never select between IMEIs by guesswork.')
  }
  if (first.details.serial_number && second.details.serial_number && first.details.serial_number !== second.details.serial_number) {
    details.serial_number = ''
    // Preserve BOTH actual OCR readings for human confirmation; don't auto-correct S/5, O/0, etc.
    reviewCandidates.serial_number = [...new Set([first.details.serial_number, second.details.serial_number])]
    warnings.push('OCR passes disagree on the serial number. Select a candidate only after checking the actual printed label.')
  }
  if (first.details.storage_capacity && second.details.storage_capacity && first.details.storage_capacity !== second.details.storage_capacity) {
    details.storage_capacity = ''
    warnings.push('OCR passes disagree on storage capacity. Check the label and enter it manually.')
  }
  // A malformed unit such as 12853 suggests a possible value, but cannot prove one.
  // If there is any clear contradictory capacity, withhold all tentative values.
  const tentative = [...new Set([
    ...(first.reviewCandidates?.storage_capacity || []),
    ...(second.reviewCandidates?.storage_capacity || [])
  ])]
  if (!details.storage_capacity && !first.details.storage_capacity && !second.details.storage_capacity) {
    reviewCandidates.storage_capacity = tentative
  }
  return { details, warnings: [...new Set(warnings)], reviewCandidates }
}
