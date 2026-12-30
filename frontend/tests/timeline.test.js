import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildEventIntervals,
  buildPirIntervals,
  clipIntervalsToAvailable,
  eventIntervalCat,
  segmentBaseCat,
  TL_MIN_EVENT_SECONDS,
  topIntervalAt
} from '../src/utils/timeline.js'

const DAY_START = new Date('2026-12-29T00:00:00').getTime()
const DAY_END = DAY_START + 24 * 3600 * 1000

test('分段底色只由录像 url 与 AI 判定决定', () => {
  assert.equal(segmentBaseCat({ url: null }), 'missing')
  assert.equal(segmentBaseCat({ url: '/rec/a.mp4' }), 'recorded')
  assert.equal(segmentBaseCat({ url: '/rec/a.mp4', ai: '没有猫' }), 'none')
  assert.equal(segmentBaseCat({ url: '/rec/a.mp4', ai: '没有猫（1 帧误检）' }), 'none')
  assert.equal(segmentBaseCat({ url: '/rec/a.mp4', ai: '有猫 · 食盆区' }), 'eat')
  assert.equal(segmentBaseCat({ url: '/rec/a.mp4', ai: '有猫 · 水盆区' }), 'drink')
  assert.equal(segmentBaseCat({ url: '/rec/a.mp4', ai: '有猫 · 只是出现' }), 'present')
})

test('事件类别映射：进食/饮水/异常，其余忽略', () => {
  assert.equal(eventIntervalCat('进食'), 'eat')
  assert.equal(eventIntervalCat('饮水'), 'drink')
  assert.equal(eventIntervalCat('异常'), 'present')
  assert.equal(eventIntervalCat('其他'), null)
  assert.equal(eventIntervalCat(undefined), null)
})

test('进食区间按事件真实起止时间换算，不按分段整段染色', () => {
  const events = [
    { id: 'eat-1', type: '进食', startMs: DAY_START + 3600 * 1000, endMs: DAY_START + 3730 * 1000 },
    { id: 'drink-1', type: '饮水', startMs: DAY_START + 4000 * 1000, endMs: DAY_START + 4060 * 1000 },
    { id: 'ignore', type: '其他', startMs: DAY_START + 1000, endMs: DAY_START + 2000 }
  ]
  const intervals = buildEventIntervals(events, '2026-12-29', DAY_START, DAY_END)
  assert.deepEqual(
    intervals.map((iv) => [iv.id, iv.cat, iv.from, iv.to]),
    [
      ['drink-1', 'drink', 4000, 4060],
      ['eat-1', 'eat', 3600, 3730]
    ]
  )
})

test('点事件按最小显示时长展开，durationS 可兜底', () => {
  const events = [
    { id: 'point', type: '异常', startMs: DAY_START + 1000, endMs: DAY_START + 1000 },
    { id: 'dur', type: '进食', startMs: DAY_START + 5000, endMs: DAY_START + 5000, durationS: 180 }
  ]
  const intervals = buildEventIntervals(events, '2026-12-29', DAY_START, DAY_END)
  const point = intervals.find((iv) => iv.id === 'point')
  const dur = intervals.find((iv) => iv.id === 'dur')
  assert.equal(point.to - point.from, TL_MIN_EVENT_SECONDS)
  assert.equal(dur.to - dur.from, 180)
})

test('跨午夜事件在当天与前一天各自裁剪', () => {
  const events = [{ id: 'midnight', type: '进食', startMs: DAY_START - 30 * 1000, endMs: DAY_START + 90 * 1000 }]
  const today = buildEventIntervals(events, '2026-12-29', DAY_START, DAY_END)
  assert.deepEqual(
    today.map((iv) => [iv.from, iv.to]),
    [[0, 90]]
  )
  const prevStart = DAY_START - 24 * 3600 * 1000
  const prev = buildEventIntervals(events, '2026-12-28', prevStart, DAY_START)
  assert.deepEqual(
    prev.map((iv) => [iv.from, iv.to]),
    [[86400 - 30, 86400]]
  )
})

test('当天外事件忽略，无 startMs 的告警事件用 date + sec 回退', () => {
  const events = [
    { id: 'old', type: '进食', startMs: DAY_START - 5000, endMs: DAY_START - 1000 },
    { id: 'alert', type: '异常', date: '2026-12-29', sec: 7200 }
  ]
  const intervals = buildEventIntervals(events, '2026-12-29', DAY_START, DAY_END)
  assert.equal(intervals.length, 1)
  assert.equal(intervals[0].id, 'alert')
  assert.deepEqual([intervals[0].from, intervals[0].to], [7200, 7200 + TL_MIN_EVENT_SECONDS])
})

test('事件区间裁剪到可用录像分段，缺失分段与缺口不叠加', () => {
  const segments = [
    { url: '/rec/a.mp4', from: 0, to: 3600 },
    { url: null, from: 3600, to: 4000 },
    { url: '/rec/b.mp4', from: 4000, to: 7200 }
  ]
  const intervals = [{ id: 'eat-1', cat: 'eat', from: 3500, to: 4200 }]
  const clipped = clipIntervalsToAvailable(intervals, segments)
  assert.deepEqual(
    clipped.map((iv) => [iv.id, iv.from, iv.to]),
    [
      ['eat-1', 3500, 3600],
      ['eat-1', 4000, 4200]
    ]
  )
  assert.deepEqual(clipIntervalsToAvailable(intervals, [{ url: null, from: 0, to: 86400 }]), [])
})

test('夜间热源活动区间换算与跨午夜裁剪', () => {
  const records = [
    { id: 1, node_id: 'pir-01', start_ts_ms: DAY_START + 3600 * 1000, end_ts_ms: DAY_START + 4200 * 1000 },
    { id: 2, node_id: 'pir-01', start_ts_ms: DAY_START - 30 * 1000, end_ts_ms: DAY_START + 90 * 1000 },
    { id: 3, node_id: 'pir-02', start_ts_ms: DAY_END + 10 * 1000, end_ts_ms: DAY_END + 20 * 1000 }
  ]
  const intervals = buildPirIntervals(records, DAY_START, DAY_END, DAY_END + 1000)
  assert.deepEqual(
    intervals
      .map((iv) => [iv.id, iv.cat, iv.kind, iv.from, iv.to])
      .sort((a, b) => String(a[0]).localeCompare(String(b[0]))),
    [
      ['pir-1', 'night', 'night', 3600, 4200],
      ['pir-2', 'night', 'night', 0, 90]
    ]
  )
  assert.ok(intervals.every((iv) => iv.event.nodeId === 'pir-01'))
})

test('进行中的热源活动区间裁剪到当前时刻/当天结束', () => {
  const openToday = [{ id: 4, node_id: 'pir-01', start_ts_ms: DAY_START + 1000, end_ts_ms: null }]
  const today = buildPirIntervals(openToday, DAY_START, DAY_END, DAY_START + 5000)
  assert.deepEqual(
    today.map((iv) => [iv.from, iv.to]),
    [[1, 5]]
  )
  const crossDay = [{ id: 5, node_id: 'pir-01', start_ts_ms: DAY_START - 30 * 1000, end_ts_ms: null }]
  const clipped = buildPirIntervals(crossDay, DAY_START, DAY_END, DAY_START + 30 * 1000)
  assert.deepEqual(
    clipped.map((iv) => [iv.from, iv.to]),
    [[0, 30]]
  )
})

test('夜间热源区间优先级最低：与进食重叠时进食在上层', () => {
  const night = buildPirIntervals(
    [{ id: 6, node_id: 'pir-01', start_ts_ms: DAY_START + 1000, end_ts_ms: DAY_START + 9000 }],
    DAY_START,
    DAY_END,
    DAY_END
  )
  const eat = buildEventIntervals(
    [{ id: 'eat-1', type: '进食', startMs: DAY_START + 3000, endMs: DAY_START + 5000 }],
    '2026-12-29',
    DAY_START,
    DAY_END
  )
  const combined = [...night, ...eat].sort((a, b) => (a.cat === 'night' ? 0 : 1) - (b.cat === 'night' ? 0 : 1))
  assert.equal(topIntervalAt(combined, 4)?.cat, 'eat')
  assert.equal(topIntervalAt(combined, 1.5)?.cat, 'night')
})

test('重叠区间悬停按 异常 > 进食 > 饮水 取优先级最高', () => {
  const intervals = buildEventIntervals(
    [
      { id: 'drink', type: '饮水', startMs: DAY_START + 12 * 1000, endMs: DAY_START + 18 * 1000 },
      { id: 'eat', type: '进食', startMs: DAY_START + 14 * 1000, endMs: DAY_START + 16 * 1000 },
      { id: 'abn', type: '异常', startMs: DAY_START + 15 * 1000, endMs: DAY_START + 20 * 1000 }
    ],
    '2026-12-29',
    DAY_START,
    DAY_END
  )
  assert.equal(topIntervalAt(intervals, 15)?.id, 'abn')
  assert.equal(topIntervalAt(intervals, 14)?.id, 'eat')
  assert.equal(topIntervalAt(intervals, 13)?.id, 'drink')
  assert.equal(topIntervalAt(intervals, 25), null)
})
