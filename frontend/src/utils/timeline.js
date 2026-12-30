export const TL_DAY_SECONDS = 86400
export const TL_MIN_EVENT_SECONDS = 60

const EVENT_CATEGORY = {
  进食: 'eat',
  饮水: 'drink',
  异常: 'present'
}

export const CAT_PRIORITY = {
  present: 3,
  eat: 2,
  drink: 1,
  night: 0
}

export function eventIntervalCat(type) {
  return EVENT_CATEGORY[type] || null
}

export function segmentBaseCat(seg = {}) {
  if (!seg.url) return 'missing'
  const ai = seg.ai || ''
  if (ai.includes('没有猫')) return 'none'
  if (ai.includes('食盆')) return 'eat'
  if (ai.includes('水盆')) return 'drink'
  if (ai) return 'present'
  return 'recorded'
}

export function buildEventIntervals(events, date, dayStartMs, dayEndMs, minSeconds = TL_MIN_EVENT_SECONDS) {
  const out = []
  const minMs = Math.max(1, Number(minSeconds) || 1) * 1000
  ;(events || []).forEach((ev) => {
    const cat = eventIntervalCat(ev.type)
    if (!cat) return
    let startMs = Number(ev.startMs)
    let endMs = Number(ev.endMs)
    if (!Number.isFinite(startMs)) {
      if ((ev.date || '') !== date) return
      const sec = Number(ev.sec)
      if (!Number.isFinite(sec)) return
      startMs = dayStartMs + sec * 1000
      endMs = startMs
    }
    if (!Number.isFinite(endMs) || endMs <= startMs) {
      const durationS = Number(ev.durationS)
      const spanMs = Number.isFinite(durationS) && durationS > 0 ? durationS * 1000 : minMs
      endMs = startMs + spanMs
    }
    const clipStart = Math.max(startMs, dayStartMs)
    const clipEnd = Math.min(endMs, dayEndMs)
    if (clipEnd <= clipStart) return
    out.push({
      id: ev.id,
      cat,
      from: (clipStart - dayStartMs) / 1000,
      to: (clipEnd - dayStartMs) / 1000,
      startMs,
      endMs,
      event: ev
    })
  })
  out.sort((a, b) => (CAT_PRIORITY[a.cat] || 0) - (CAT_PRIORITY[b.cat] || 0))
  return out
}

function mergeAvailableRanges(segments) {
  const available = (segments || [])
    .filter((s) => s && s.url)
    .map((s) => [Number(s.from), Number(s.to)])
    .filter(([from, to]) => Number.isFinite(from) && Number.isFinite(to) && to > from)
    .sort((a, b) => a[0] - b[0])
  const merged = []
  available.forEach(([from, to]) => {
    const last = merged[merged.length - 1]
    if (last && from <= last[1]) last[1] = Math.max(last[1], to)
    else merged.push([from, to])
  })
  return merged
}

export function buildPirIntervals(records, dayStartMs, dayEndMs, nowMs = Date.now()) {
  const out = []
  ;(records || []).forEach((r) => {
    const startMs = Number(r.start_ts_ms)
    if (!Number.isFinite(startMs)) return
    const rawEnd = r.end_ts_ms == null ? dayEndMs : Number(r.end_ts_ms)
    if (!Number.isFinite(rawEnd)) return
    const openEnd = Math.min(Number.isFinite(nowMs) ? nowMs : dayEndMs, dayEndMs)
    const endMs = r.end_ts_ms == null ? Math.max(startMs + 1000, openEnd) : rawEnd
    const clipStart = Math.max(startMs, dayStartMs)
    const clipEnd = Math.min(endMs > startMs ? endMs : startMs + 1000, dayEndMs)
    if (clipEnd <= clipStart) return
    out.push({
      id: `pir-${r.id}`,
      cat: 'night',
      kind: 'night',
      from: (clipStart - dayStartMs) / 1000,
      to: (clipEnd - dayStartMs) / 1000,
      startMs,
      endMs,
      record: r,
      event: {
        id: r.id,
        type: '夜间热源活动',
        nodeId: r.node_id,
        title: r.node_id ? `节点 ${r.node_id}` : '',
        desc: 'PIR 热源活动'
      }
    })
  })
  out.sort((a, b) => (CAT_PRIORITY[a.cat] || 0) - (CAT_PRIORITY[b.cat] || 0))
  return out
}

export function clipIntervalsToAvailable(intervals, segments) {
  const ranges = mergeAvailableRanges(segments)
  if (!ranges.length) return []
  const out = []
  ;(intervals || []).forEach((iv) => {
    ranges.forEach(([segFrom, segTo]) => {
      const from = Math.max(iv.from, segFrom)
      const to = Math.min(iv.to, segTo)
      if (to > from) out.push({ ...iv, from, to })
    })
  })
  out.sort((a, b) => (CAT_PRIORITY[a.cat] || 0) - (CAT_PRIORITY[b.cat] || 0))
  return out
}

export function topIntervalAt(intervals, t) {
  let best = null
  ;(intervals || []).forEach((iv) => {
    if (t < iv.from || t >= iv.to) return
    if (!best || (CAT_PRIORITY[iv.cat] || 0) >= (CAT_PRIORITY[best.cat] || 0)) best = iv
  })
  return best
}
