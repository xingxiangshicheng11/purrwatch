/* eslint-disable no-unused-vars, no-useless-assignment */
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import {
  GridComponent,
  LegendComponent,
  DataZoomComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import Hls from 'hls.js'

import * as MOCK from '../mock/data'
import { createPoller } from '../utils/polling.js'
import {
  buildEventIntervals,
  clipIntervalsToAvailable,
  segmentBaseCat,
  topIntervalAt
} from '../utils/timeline.js'
import {
  buildChartOption,
  buildSensorCards,
  buildSensorSummary,
  describeLastActivity,
  describeNodeStatus,
  formatPirState,
  formatSmokeAlarm,
  getNodeDef,
  isSupportedSensorNodeId,
  nodeStatusCode,
  resolveLastActivityTs,
  SENSOR_NODE_DEFS,
  SIMULATED_WEIGHT_NOTICE,
  SMOKE_DISCLAIMER
} from '../utils/sensors.js'

echarts.use([
  LineChart,
  GridComponent,
  LegendComponent,
  DataZoomComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
  CanvasRenderer
])

/* =========================================================
   PurrWatch · PurrWatch · 管理端
   纯前端 / 无外部依赖 / SVG 原创插画（沿用底本视觉语言）
   说明：本文件基于 WorkBuddy 初版改造，已按《成员分工说明》
   2.10「项目不包含的内容」删除双向语音、定时投喂计划、
   多路机位等功能；数据口径对齐 docs/contracts/*。
   ========================================================= */

let uid = 0;
const nextId = (p = 'g') => `${p}${++uid}`;

/* ---------- 图标 ---------- */
const I = {
  home: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5 12 3l9 7.5"/><path d="M5.5 9.5V20h13V9.5"/><path d="M9.5 20v-6h5v6"/></svg>',
  live: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="6" width="13" height="12" rx="3"/><path d="m16 10 5-3v10l-5-3"/><circle cx="9.5" cy="12" r="2.5"/></svg>',
  replay: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 12a8.5 8.5 0 1 0 2.2-5.7"/><path d="M3.5 4.5V9h4.5"/><path d="M12 8v4.5l3 1.8"/></svg>',
  alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/></svg>',
  cat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 10.5 3.5 4.5l4.7 3.2a9 9 0 0 1 7.6 0l4.7-3.2-.5 6"/><path d="M4.5 10.5c0 4.8 3.4 8.5 7.5 8.5s7.5-3.7 7.5-8.5c0-2.8-2.8-4.5-7.5-4.5s-7.5 1.7-7.5 4.5Z"/><path d="M9 12.5h.01M15 12.5h.01M10.5 15.5c.9.8 2.1.8 3 0"/></svg>',
  env: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17.5 8 12l3.5 3.5L17 9l4 4.5"/><path d="M3 20.5h18"/><circle cx="8" cy="12" r="1.2"/><circle cx="17" cy="9" r="1.2"/></svg>',
  device: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M8 9.5h8M8 14h4"/><circle cx="16.5" cy="14" r="1.5"/></svg>',
  history: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6h16M4 12h16M4 18h10"/><circle cx="19" cy="18" r="2"/></svg>',
  gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3.2"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V22a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H2a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.6-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H8.3a1.7 1.7 0 0 0 1-1.5V2a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9v.1a1.7 1.7 0 0 0 1.5 1H22a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/></svg>',
  play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.5v13l11-6.5z"/></svg>',
  pause: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="7" y="5" width="3.5" height="14" rx="1"/><rect x="13.5" y="5" width="3.5" height="14" rx="1"/></svg>',
  mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M9 21h6"/></svg>',
  cam: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h11v10H4z"/><path d="m15 10 5-3v10l-5-3"/></svg>',
  rec: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5" fill="currentColor" stroke="none"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12.5 4.5 4.5L19 7"/></svg>',
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 5 7 7-7 7"/></svg>',
  expand: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V4h5M20 15v5h-5M15 4h5v5M9 20H4v-5"/></svg>',
  chevD: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>',
  user: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8.5" r="3.8"/><path d="M4.8 20.2a7.6 7.6 0 0 1 14.4 0"/></svg>',
  shield: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5 5 6v6c0 4.4 3 7.6 7 8.5 4-.9 7-4.1 7-8.5V6l-7-2.5Z"/><path d="m9.2 12.2 2 2 3.6-3.8"/></svg>'
};

/* ---------- 猫咪资料 ---------- */
/* 真实档案由 GET /api/cats 填充（applyCats），这里不预置演示猫 */
const CATS = {};

/* ---------- 原创 SVG 插画 ---------- */
function catAvatar(catId) {
  const c = CATS[catId] || CAT_PALETTE[0];
  const gid = nextId('av');
  const patch = catId === 'cat_1'
    ? `<path d="M28 46c1-11 9-18 17-18-3 8-11 13-17 18Z" fill="${c.stripe}" opacity=".85"/>
       <path d="M92 46c-1-11-9-18-17-18 3 8 11 13 17 18Z" fill="${c.stripe}" opacity=".85"/>
       <path d="M43 35h5l-2 10-4-3Z" fill="${c.stripe}" opacity=".7"/>`
    : catId === 'cat_2'
    ? `<path d="M26 48c0-12 8-20 18-22-2 10-8 17-18 22Z" fill="${c.stripe}" opacity=".8"/>
       <path d="M94 48c0-12-8-20-18-22 2 10 8 17 18 22Z" fill="${c.stripe}" opacity=".8"/>`
    : `<path d="M27 48c1-12 10-20 19-20-4 9-11 15-19 20Z" fill="${c.stripe}"/>
       <path d="M93 44c-1-11-8-17-16-18 2 8 7 14 16 18Z" fill="#4C4540"/>
       <path d="M88 70c6 4 8 12 4 18-7 1-12-4-12-10Z" fill="#4C4540" opacity=".85"/>`;
  return `<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">
    <defs><linearGradient id="${gid}" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#EAF3FC"/><stop offset="1" stop-color="#D6E9F8"/></linearGradient></defs>
    <rect width="120" height="120" rx="24" fill="url(#${gid})"/>
    <circle cx="92" cy="26" r="22" fill="#fff" opacity=".35"/>
    <ellipse cx="60" cy="116" rx="36" ry="26" fill="${c.body}"/>
    <ellipse cx="60" cy="112" rx="19" ry="16" fill="${c.muzzle}"/>
    <path d="M27 56 23 25c-.3-4 3-6 6-3l18 15Z" fill="${c.body}"/>
    <path d="M93 56l4-31c.3-4-3-6-6-3L73 37Z" fill="${c.body}"/>
    <path d="m30 47-2-17 12 10Z" fill="${c.ear}"/>
    <path d="m90 47 2-17-12 10Z" fill="${c.ear}"/>
    <ellipse cx="60" cy="62" rx="35" ry="31" fill="${c.body}"/>
    ${patch}
    <ellipse cx="60" cy="75" rx="20" ry="14" fill="${c.muzzle}"/>
    <ellipse cx="47" cy="60" rx="4.2" ry="5.2" fill="${c.eye}"/>
    <ellipse cx="73" cy="60" rx="4.2" ry="5.2" fill="${c.eye}"/>
    <circle cx="48.4" cy="58.2" r="1.5" fill="#fff"/>
    <circle cx="74.4" cy="58.2" r="1.5" fill="#fff"/>
    <path d="M57 70h6l-3 3Z" fill="#E89296"/>
    <path d="M60 73v2m0 0c-2 3-5 3-6 1m6-1c2 3 5 3 6 1" stroke="#7A6250" stroke-width="1.4" fill="none" stroke-linecap="round"/>
    <g stroke="#8A7868" stroke-width="1.2" stroke-linecap="round" opacity=".7">
      <path d="M38 71 23 68M38 75 23 76M82 71l15-3M82 75l15 1"/>
    </g>
  </svg>`;
}

function catFigure(catId, pose, x, y, s = 1) {
  const c = CATS[catId] || CAT_PALETTE[0];
  const g = nextId('cf');
  if (pose === 'sleep') {
    return `<g transform="translate(${x} ${y}) scale(${s})">
      <ellipse cx="52" cy="58" rx="50" ry="8" fill="#6D5341" opacity=".13"/>
      <path d="M12 48c-8-10-3-22 12-26 12-3 30-4 44 3 12 6 15 18 8 26-8 9-48 11-64-3Z" fill="${c.body}"/>
      <path d="M27 30c4 8 4 17 1 24M42 27c4 9 4 18 1 26M57 28c4 9 4 18 1 26" stroke="${c.stripe}" stroke-width="4" stroke-linecap="round" opacity=".55" fill="none"/>
      <path d="M76 52c16 7 26 2 24-6-2-7-11-7-17-3" stroke="${c.body}" stroke-width="9" stroke-linecap="round" fill="none"/>
      <ellipse cx="22" cy="43" rx="19" ry="16" fill="${c.body}"/>
      <path d="M8 34 6 20l11 8Z" fill="${c.body}"/><path d="M34 33l3-13-11 8Z" fill="${c.body}"/>
      <path d="M10 30 9 23l6 4ZM32 29l1-7-6 4Z" fill="${c.ear}"/>
      <ellipse cx="22" cy="47" rx="11" ry="7" fill="${c.muzzle}"/>
      <path d="M14 44c2 2 5 2 7 0m3 0c2 2 5 2 7 0" stroke="#6A5444" stroke-width="1.6" stroke-linecap="round" fill="none"/>
      <path d="M20 49h4l-2 2Z" fill="#E89296"/>
    </g>`;
  }
  if (pose === 'sit') {
    return `<g transform="translate(${x} ${y}) scale(${s})">
      <ellipse cx="34" cy="84" rx="32" ry="7" fill="#6D5341" opacity=".14"/>
      <path d="M56 80c18 4 28-4 26-16-2-10-11-12-17-8" stroke="${c.body}" stroke-width="9" stroke-linecap="round" fill="none"/>
      <path d="M16 82c0-24 6-40 20-40s20 16 20 40Z" fill="${c.body}"/>
      <ellipse cx="36" cy="77" rx="12" ry="11" fill="${c.muzzle}"/>
      <path d="M17 36 13 17l14 10Z" fill="${c.body}"/><path d="M55 36l4-19-14 10Z" fill="${c.body}"/>
      <path d="m17 31-2-10 8 6ZM55 31l2-10-8 6Z" fill="${c.ear}"/>
      <ellipse cx="36" cy="39" rx="22" ry="19" fill="${c.body}"/>
      <path d="M19 27c2 6 3 11 2 16M53 27c-2 6-3 11-2 16" stroke="${c.stripe}" stroke-width="3" opacity=".55" stroke-linecap="round" fill="none"/>
      <ellipse cx="36" cy="47" rx="12" ry="8" fill="${c.muzzle}"/>
      <ellipse cx="28" cy="38" rx="2.8" ry="3.6" fill="${c.eye}"/><ellipse cx="44" cy="38" rx="2.8" ry="3.6" fill="${c.eye}"/>
      <circle cx="29" cy="36.8" r="1" fill="#fff"/><circle cx="45" cy="36.8" r="1" fill="#fff"/>
      <path d="M34.5 45h3l-1.5 1.6Z" fill="#E89296"/>
      <path d="M36 47v1.5m0 0c-1.2 2-3 2-3.5.6m3.5-.6c1.2 2 3 2 3.5.6" stroke="#7A6250" stroke-width="1.1" fill="none" stroke-linecap="round"/>
      <ellipse cx="27" cy="82" rx="7" ry="4" fill="${c.muzzle}"/><ellipse cx="45" cy="82" rx="7" ry="4" fill="${c.muzzle}"/>
    </g>`;
  }
  // loaf 趴卧
  return `<g transform="translate(${x} ${y}) scale(${s})">
    <ellipse cx="44" cy="58" rx="44" ry="7" fill="#6D5341" opacity=".13"/>
    <path d="M8 54c0-20 14-32 36-32s36 12 36 32Z" fill="${c.body}"/>
    <path d="M28 27c3 7 3 16 1 24M44 24c3 8 3 18 1 27M60 27c3 7 3 16 1 24" stroke="${c.stripe}" stroke-width="3.5" opacity=".5" stroke-linecap="round" fill="none"/>
    <path d="M82 52c14 5 20-1 17-7" stroke="${c.body}" stroke-width="8" stroke-linecap="round" fill="none"/>
    <ellipse cx="18" cy="40" rx="17" ry="15" fill="${c.body}"/>
    <path d="M5 32 3 18l11 8Z" fill="${c.body}"/><path d="M30 31l2-14-11 8Z" fill="${c.body}"/>
    <path d="m7 28-1-7 6 4ZM29 27l1-7-6 4Z" fill="${c.ear}"/>
    <ellipse cx="18" cy="45" rx="10" ry="7" fill="${c.muzzle}"/>
    <ellipse cx="12" cy="39" rx="2.3" ry="3" fill="${c.eye}"/><ellipse cx="24" cy="39" rx="2.3" ry="3" fill="${c.eye}"/>
    <path d="M16.5 44h3l-1.5 1.5Z" fill="#E89296"/>
  </g>`;
}

function sceneArt(scene = 'living', catId = 'cat_1', opts = {}) {
  const gid = nextId('sc');
  const cat = catFigure(catId, opts.pose || (scene === 'living' ? 'sleep' : 'sit'), opts.cx || 0, opts.cy || 0, opts.cs || 1);
  const commonDefs = `<defs>
    <linearGradient id="wall-${gid}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#F4F9FD"/><stop offset="1" stop-color="#E4EFF8"/></linearGradient>
    <linearGradient id="floor-${gid}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#DCE8F2"/><stop offset="1" stop-color="#C9DBE9"/></linearGradient>
    <linearGradient id="sun-${gid}" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#E9F4FF" stop-opacity=".75"/><stop offset="1" stop-color="#E9F4FF" stop-opacity="0"/></linearGradient>
  </defs>`;
  const windowEl = (x, y) => `<g>
    <rect x="${x}" y="${y}" width="170" height="150" rx="8" fill="#DCE9EC" stroke="#FFFFFF" stroke-width="9"/>
    <path d="M${x} ${y+75}h170M${x+85} ${y}v150" stroke="#FFFFFF" stroke-width="7"/>
    <path d="M${x+12} ${y+105}c28-30 60-24 90-50 22-19 44-20 56-12v107H${x+12}Z" fill="#D7E7C8" opacity=".75"/>
    <circle cx="${x+125}" cy="${y+42}" r="20" fill="#FFF2C8"/>
    <path d="M${x+15} ${y+150}  ${x+215} ${y+380}  ${x+40} ${y+380}Z" fill="url(#sun-${gid})"/>
  </g>`;

  let content = '';
  if (scene === 'living') {
    content = `
      <rect width="800" height="450" fill="url(#wall-${gid})"/>
      <rect y="305" width="800" height="145" fill="url(#floor-${gid})"/>
      <path d="M0 305h800" stroke="#C0D3E4" stroke-width="3"/>
      ${windowEl(52, 55)}
      <!-- 落地灯 -->
      <path d="M690 305V165" stroke="#9AB1C7" stroke-width="5"/><path d="M655 168h70l-12-46h-46Z" fill="#EDF6FD"/>
      <ellipse cx="690" cy="306" rx="28" ry="6" fill="#9AB1C7"/>
      <!-- 地毯 -->
      <ellipse cx="410" cy="382" rx="255" ry="48" fill="#EAF2FA" opacity=".9"/>
      <!-- 沙发 -->
      <rect x="235" y="232" width="350" height="104" rx="24" fill="#D9E6F2"/>
      <rect x="250" y="206" width="320" height="86" rx="22" fill="#EEF5FB"/>
      <rect x="222" y="252" width="42" height="96" rx="18" fill="#CFDFEE"/>
      <rect x="556" y="252" width="42" height="96" rx="18" fill="#CFDFEE"/>
      <rect x="268" y="222" width="58" height="52" rx="12" fill="#9CC0E0" transform="rotate(-7 297 248)"/>
      <rect x="505" y="224" width="52" height="48" rx="12" fill="#8FC8BC" transform="rotate(8 531 248)"/>
      <rect x="290" y="320" width="16" height="24" rx="4" fill="#9AB1C7"/><rect x="514" y="320" width="16" height="24" rx="4" fill="#9AB1C7"/>
      <!-- 猫碗与绿植 -->
      <ellipse cx="142" cy="378" rx="26" ry="8" fill="#B8CCDE"/><path d="M118 374q24 14 48 0v10q-24 12-48 0Z" fill="#2B82C9"/>
      <rect x="72" y="312" width="34" height="40" rx="6" fill="#9CB8D0"/>
      <path d="M89 312c-22-12-24-40-8-52 4 18 12 26 8 52Zm0 0c22-14 28-36 14-50-6 18-14 26-14 50Z" fill="#7FA184"/>
      ${catFigure(catId, opts.pose || 'sleep', 330, 186, 1.05)}
      <g opacity=".22"><path d="M470 150c0 0 18 22 18 34a18 18 0 0 1-36 0c0-12 18-34 18-34Z" fill="#fff"/></g>`;
  } else if (scene === 'balcony') {
    content = `
      <rect width="800" height="450" fill="#EAF4FA"/>
      <rect y="316" width="800" height="134" fill="url(#floor-${gid})"/>
      <rect x="30" y="36" width="740" height="280" rx="10" fill="#D7E8EE" stroke="#FFFFFF" stroke-width="12"/>
      <path d="M30 190h740M280 36v280M520 36v280" stroke="#FFFFFF" stroke-width="9"/>
      <path d="M50 260c80-60 150-40 230-95 80-55 160-30 230-85 80-55 150-30 240-70v260H50Z" fill="#CFE2CB" opacity=".8"/>
      <circle cx="620" cy="100" r="34" fill="#FFF1C4"/>
      <path d="M40 36h720" stroke="#E4EEF7" stroke-width="26"/>
      <path d="M62 40c12 40 12 80 0 120M738 40c-12 40-12 80 0 120" stroke="#FFFFFF" stroke-width="16" opacity=".8" fill="none"/>
      <!-- 猫爬架 -->
      <rect x="470" y="150" width="150" height="18" rx="8" fill="#B9D0E4"/>
      <rect x="520" y="168" width="22" height="160" fill="#A5C1D9"/>
      <rect x="455" y="200" width="90" height="16" rx="7" fill="#B9D0E4"/>
      <rect x="490" y="216" width="18" height="112" fill="#A5C1D9"/>
      <rect x="560" y="248" width="120" height="80" rx="14" fill="#D6E5F2"/>
      <circle cx="620" cy="288" r="20" fill="#B2C9DC"/>
      <rect x="440" y="312" width="220" height="16" rx="6" fill="#B9D0E4"/>
      <!-- 盆栽 -->
      <rect x="110" y="272" width="58" height="56" rx="8" fill="#A3BED6"/>
      <path d="M139 272c-30-18-36-58-16-80 8 28 24 42 16 80Zm0 0c32-20 38-54 20-76-10 26-22 40-20 76Z" fill="#6F9A78"/>
      ${catFigure(catId, 'sit', 482, 84, 1.02)}`;
    content = `
      <rect width="800" height="450" fill="url(#wall-${gid})"/>
      <rect y="315" width="800" height="135" fill="url(#floor-${gid})"/>
      <!-- 门 -->
      <rect x="88" y="58" width="176" height="258" rx="10" fill="#CFDFEE" stroke="#AFC7DD" stroke-width="5"/>
      <rect x="112" y="82" width="128" height="210" rx="6" fill="#E2EDF7"/>
      <circle cx="236" cy="192" r="7" fill="#8FAAC4"/>
      <!-- 玄关柜 -->
      <rect x="380" y="212" width="310" height="110" rx="12" fill="#D9E6F2"/>
      <path d="M380 266h310" stroke="#BED2E5" stroke-width="3"/>
      <circle cx="430" cy="240" r="4" fill="#8FAAC4"/><circle cx="640" cy="240" r="4" fill="#8FAAC4"/>
      <rect x="410" y="176" width="60" height="36" rx="8" fill="#EDF5FB"/>
      <rect x="590" y="166" width="70" height="46" rx="10" fill="#9CC0E0"/>
      <!-- 猫抓板 -->
      <rect x="490" y="330" width="170" height="22" rx="8" fill="#B8CFE3"/>
      <rect x="510" y="308" width="130" height="26" rx="6" fill="#DAE8F4"/>
      ${catFigure(catId, 'loaf', 350, 250, 0.95)}`;
  }
  return `<svg class="scene" viewBox="0 0 800 450" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg">${commonDefs}${content}</svg>`;
}

/* =========================================================
   PurrWatch · 基于嵌入式 AI 的多宠物居家智能监测与远程管理
   管理端界面（数据来自后端 API，口径对齐 docs/contracts/*）
   底本：为猫弄的（WorkBuddy 初版）· 改造版另存于 D:\purrwatch-demo
   ========================================================= */

/* ---------- 常量与往返映射 ---------- */

/* 摄像头：来自 GET /api/cameras，进入页面后由 loadBackend 填真实值 */
const CAM = {
  id: '', name: '—', online: false, count: 0,
  rtsp: '—', hls: '—', lastFrame: '—', offlineSince: '—'
};

/* 系统健康：首页只展示摄像头 / 传感器节点 / 智能设备三项真实在线情况 */
const SYSTEM = {
  camera: { name: '摄像头',     ok: false, detail: '—' },
  sensor: { name: '传感器节点', ok: null,  detail: '—' },
  device: { name: '智能设备',   ok: null,  detail: '—' }
};

const SCENES = {
  living: { name: '客厅', cat: 'cat_1', state: '画面中检测到猫 · 食盆区', ai: '猫 · 检测框', box: { left: '38%', top: '37%', width: '16%', height: '27%' }, pose: 'sit', cx: 330, cy: 186, cs: 1.05 }
};

const NAV = [
  { id: 'home', label: '首页', icon: 'home', title: '首页' },
  { id: 'env', label: '环境与盆重', icon: 'env', title: '环境与盆重' },
  { id: 'live', label: '监控与回放', icon: 'live', title: '监控与回放' },
  { id: 'alerts', label: '告警', icon: 'alert', title: '告警' },
  { id: 'devices', label: '设备与授权', icon: 'device', title: '设备与授权' },
  { id: 'cats', label: '猫档案', icon: 'cat', title: '猫档案' }
];

/* 事件：字段对齐 api.md —— type / cat_id / identity / confidence / weight_change_g
   真实数据来自 GET /api/events + GET /api/alerts（loadBackend），不预置演示事件 */
const EVENTS = [];

const MARK_TYPES = { '全部': 'chip-gray', '进食': 'chip-sage', '饮水': 'chip-blue', '异常': 'chip-rose' };
const TYPE_COLOR = { '进食': '#2AA37E', '饮水': '#2B82C9', '异常': '#E06C7A' };

/* 录像分段与缺口：不再写死，由 GET /api/recordings 的片段按天算（见 daySegments / dayGaps） */

/* 环境与盆重：温湿度（SHT31）+ 食盆/水盆称重平台，数值由 GET /api/telemetry 填 */
const ENV_METRICS = {
  temp: { name: '客厅温度', unit: '°C', color: '#2B82C9', band: [18, 30], min: 12, max: 36,
    good: '阈值 18–30 °C', data: [] },
  humi: { name: '客厅湿度', unit: '%', color: '#4E86C4', band: [30, 70], min: 20, max: 85,
    good: '阈值 30–70 %', data: [] },
  food: { name: '食盆重量', unit: 'g', color: '#2AA37E', band: [80, 260], min: 0, max: 260,
    good: '低粮阈值 80 g', data: [] },
  water:{ name: '水盆重量', unit: 'g', color: '#D89B32', band: [150, 1400], min: 1000, max: 1400,
    good: '低水阈值 150 g', data: [] },
  light: { name: '客厅光照', unit: 'lux', color: '#E0A526', band: [100, 1000], min: 0, max: 2000,
    good: '参考区间 100–1000 lux', data: [] }
};

/* 设备：枚举对齐 mqtt_topics.md（无摄像头/传感器；摄像头与传感器单独显示）
   真实数据来自 GET /api/devices（loadBackend） */
const DEVICE_DATA = [];

/* 指令三态记录：来自 GET /api/devices/{id}/commands */
const COMMANDS = [];
const CMD_LABEL = { ok: '已确认', wait: '已发送', fail: '超时', reject: '已拒绝' };

/* 自动规则：只做设备控制或提示，不做自动加粮/补水 */
const RULE_KIND = {
  temp: ['温度', '°C', 30, '持续 10 分钟'],
  humi: ['湿度', '%', 70, ''],
  food: ['食盆重量', 'g', 80, ''],
  water: ['水盆重量', 'g', 150, '']
};
const RULE_ACT = {
  ac_heat: ['制热', '需空调已授权'],
  ac_cool: ['制冷', '需空调已授权'],
  ac_dry: ['开启除湿', '需空调已授权'],
  fan1: ['开启风扇 1 档', '需风扇已授权'],
  humi_low: ['开启加湿（低档）', '需加湿器已授权'],
  dehumi: ['开启除湿机', '需除湿机已授权'],
  notice: ['仅提示，不自动执行', '不实现自动加粮/补水机构']
};
/* 执行动作 = 执行设备 × 监测条件：温度/湿度对应的可选动作不同 */
const ACT_MATRIX = {
  ac: { temp: ['ac_cool', 'ac_heat', 'notice'], humi: ['ac_dry', 'notice'], food: ['notice'], water: ['notice'] },
  fan: { temp: ['fan1', 'notice'], humi: ['fan1', 'notice'], food: ['notice'], water: ['notice'] },
  humidifier: { humi: ['humi_low', 'notice'], temp: ['notice'], food: ['notice'], water: ['notice'] },
  dehumidifier: { humi: ['dehumi', 'notice'], temp: ['notice'], food: ['notice'], water: ['notice'] },
  pet_feeder: { temp: ['notice'], humi: ['notice'], food: ['notice'], water: ['notice'] },
  water_fountain: { temp: ['notice'], humi: ['notice'], food: ['notice'], water: ['notice'] }
};
const actsFor = (devKind, condKind) => (ACT_MATRIX[devKind] && ACT_MATRIX[devKind][condKind]) || ['notice'];
/* 监测条件同样按设备收窄：空调/风扇看温湿度，加湿器/除湿机只看湿度，出粮器看食盆、饮水机看水盆 */
const COND_MATRIX = {
  ac: ['temp', 'humi'],
  fan: ['temp', 'humi'],
  humidifier: ['humi'],
  dehumidifier: ['humi'],
  pet_feeder: ['food'],
  water_fountain: ['water']
};
const condsFor = devKind => COND_MATRIX[devKind] || Object.keys(RULE_KIND);
const condOptionsHtml = (devKind, cur) => {
  const keys = condsFor(devKind);
  const sel = keys.includes(cur) ? cur : keys[0];
  return keys.map(k => `<option value="${k}" ${sel === k ? 'selected' : ''}>${RULE_KIND[k][0]}</option>`).join('');
};
/* 带目标温度的动作：只有空调制冷/制热，选中后才展开温度控件 */
const actNeedsTemp = act => act === 'ac_cool' || act === 'ac_heat';
/* 自动规则：来自 GET /api/auto-rules，不预置演示规则 */
const RULES = [];
function ruleCond(r) {
  const [name, unit, , extra] = RULE_KIND[r.kind] || RULE_KIND.temp;
  return `${name} ${r.op} ${r.val} ${unit}${extra ? ' ' + extra : ''}`;
}
function ruleAct(r) {
  if (actNeedsTemp(r.act)) {
    return { act: `空调${r.act === 'ac_heat' ? '制热' : '制冷'} ${ruleTempOf(r)} °C`, need: '需空调已授权' };
  }
  const a = RULE_ACT[r.act] || RULE_ACT.notice;
  return { act: a[0], need: a[1] };
}
/* 空调目标温度：16–30 °C，从规则描述里回读，读不到按 26 °C */
const AC_TEMP_MIN = 16;
const AC_TEMP_MAX = 30;
/* 弹窗内记住上次选的动作与温度，换设备/换条件来回切时不丢已填的值 */
const actDraft = { act: 'ac_cool', temp: 26 };
function ruleTempOf(r) {
  /* 只认动作段里的「空调制热/制冷 XX °C」，避免误抓监测条件里的温度 */
  const m = /空调(?:制热|制冷)\s*(\d+)\s*°C/.exec((r && (r.desc || r.description)) || '');
  const t = m ? Number(m[1]) : NaN;
  return t >= AC_TEMP_MIN && t <= AC_TEMP_MAX ? t : 26;
}
function tempBlockHtml(t) {
  const v = t >= AC_TEMP_MIN && t <= AC_TEMP_MAX ? t : 26;
  return `<div class="temp-block">
      <div class="temp-head"><span>目标温度</span><span class="temp-now"><b id="ruleTempShow">${v}</b> °C</span></div>
      <div class="temp-row">
        <button type="button" class="temp-step" data-action="rule-temp" data-step="-1" aria-label="降低 1 度">−</button>
        <input id="ruleTempRange" type="range" min="${AC_TEMP_MIN}" max="${AC_TEMP_MAX}" step="1" value="${v}" />
        <button type="button" class="temp-step" data-action="rule-temp" data-step="1" aria-label="升高 1 度">＋</button>
      </div>
      <p class="field-hint">触发后按此目标温度执行，±1 °C 内不重复下发指令。</p>
    </div>`;
}
/* 执行动作区：下拉具体动作，选项由「执行设备 + 监测条件」决定；制冷/制热才附目标温度 */
function ruleActAreaHtml(devKind, condKind, cur, temp) {
  const acts = actsFor(devKind, condKind);
  const sel = acts.includes(cur) ? cur : acts[0];
  const opts = acts.map(k => `<option value="${k}" ${sel === k ? 'selected' : ''}>${RULE_ACT[k][0]}</option>`).join('');
  return `<select id="ruleAct">${opts}</select>${actNeedsTemp(sel) ? tempBlockHtml(temp) : ''}`;
}
/* 执行动作区随「执行设备 / 监测条件 / 已选动作」重算，同时记住用户填过的动作与温度 */
function refreshActArea(patch) {
  const area = $('#ruleActArea');
  if (!area) return;
  const sel = $('#ruleAct');
  if (sel) actDraft.act = sel.value;
  const range = document.querySelector('#ruleTempRange');
  if (range) actDraft.temp = Number(range.value);
  const devKind = patch && patch.dev !== undefined ? patch.dev : area.dataset.dev;
  const condKind = patch && patch.cond !== undefined ? patch.cond : area.dataset.cond;
  area.dataset.dev = devKind || '';
  area.dataset.cond = condKind || '';
  area.innerHTML = ruleActAreaHtml(devKind, condKind, actDraft.act, actDraft.temp);
}
/* 换执行设备：监测条件选项跟着收窄，数值/单位/执行动作一起同步 */
function syncCondForDevice(devKind) {
  const kindSel = $('#ruleKind');
  if (!kindSel) return;
  const prev = kindSel.value;
  const keys = condsFor(devKind);
  const cond = keys.includes(prev) ? prev : keys[0];
  kindSel.innerHTML = condOptionsHtml(devKind, cond);
  const meta = RULE_KIND[cond] || RULE_KIND.temp;
  const val = $('#ruleVal');
  if (val) val.value = String(meta[2]);
  const unit = $('#ruleValUnit');
  if (unit) unit.textContent = meta[1];
  refreshActArea({ dev: devKind, cond });
}
function nowHM() {
  const d = new Date();
  return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
}
function ruleModal(rule) {
  const r = rule || { id: '', kind: 'temp', op: '>', val: 30, act: 'ac_cool' };
  const devDefault = rule && rule.devId
    ? rule.devId
    : ((state.devices.find(d => d.kind === RULE_DEVICE[r.kind]) || state.devices[0] || {}).id || '');
  const defDevKind = (state.devices.find(d => d.id === devDefault) || {}).kind;
  /* 监测条件先按执行设备收窄，原规则条件不在允许范围内就退到第一个 */
  const initCond = condsFor(defDevKind).includes(r.kind) ? r.kind : condsFor(defDevKind)[0];
  const condMeta = RULE_KIND[initCond] || RULE_KIND.temp;
  const kindOpts = condOptionsHtml(defDevKind, initCond);
  actDraft.act = r.act;
  actDraft.temp = rule ? ruleTempOf(r) : 26;
  const actHtml = ruleActAreaHtml(defDevKind, initCond, r.act, actDraft.temp);
  const devOpts = state.devices.length
    ? state.devices.map(d => `<option value="${esc(d.id)}" ${devDefault === d.id ? 'selected' : ''}>${esc(d.name)}（${esc(d.kind)}）${d.online ? '' : ' · 离线'}${d.authorized ? ' · 已授权' : ' · 未授权'}</option>`).join('')
    : '<option value="">还没有设备，请先添加设备</option>';
  openModal(`<h3>${rule ? '编辑自动规则' : '新增自动规则'}</h3>
    <div class="field"><label>执行设备</label><select id="ruleDevice">${devOpts}</select></div>
    <div class="row" style="gap:10px;align-items:flex-start">
      <div class="field" style="flex:1;min-width:0"><label>监测条件</label><select id="ruleKind">${kindOpts}</select></div>
      <div class="field" style="flex:0 0 86px"><label>比较</label><select id="ruleOp"><option value=">" ${r.op === '>' ? 'selected' : ''}>大于</option><option value="<" ${r.op === '<' ? 'selected' : ''}>小于</option></select></div>
      <div class="field" style="flex:0 0 104px"><label>数值<span id="ruleValUnit" class="unit-tag">${condMeta[1]}</span></label><input id="ruleVal" type="number" value="${rule ? r.val : condMeta[2]}" /></div>
    </div>
    <div class="field"><label>执行动作</label><div id="ruleActArea" data-dev="${esc(defDevKind || '')}" data-cond="${esc(initCond)}">${actHtml}</div></div>
    <div class="modal-actions">
      ${rule ? `<button class="btn btn-ghost" data-action="del-rule" data-id="${r.id}" style="margin-right:auto;color:#C04C5D">删除规则</button>` : ''}
      <button class="btn btn-ghost" data-action="close-modal">取消</button>
      <button class="btn btn-primary" data-action="save-rule" data-id="${r.id}">${rule ? '保存' : '添加'}</button>
    </div>`);
}
function limitsModal(d) {
  const L = state.limits[d.id];
  if (!L) return;
  const perOpts = L.opts.map(v => `<option value="${v}" ${L.per === v ? 'selected' : ''}>${v} ${L.unit}</option>`).join('');
  openModal(`<h3>「${d.name}」操作限制</h3><p class="modal-sub">超限的指令会被直接拒绝，不会下发到设备。今日已执行 ${L.used} 次。</p>
    <div class="field"><label>每日最多操作次数</label><input id="limDaily" type="number" min="1" max="24" value="${L.daily}" /></div>
    <div class="field"><label>单次${d.kind === 'pet_feeder' ? '出粮量' : '出水量'}</label><select id="limPer">${perOpts}</select></div>
    <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="save-limits" data-id="${d.id}">保存</button></div>`);
}

/* 阈值与 ROI（默认值对齐 contracts） */
const THRESHOLDS = {
  temp_min: 18, temp_max: 30, humi_min: 30, humi_max: 70,
  food_low: 80, water_low: 150, offline: 30, retention: 7, smoke: 1500
};
const ROI = {
  feeder: { x: 14, y: 66, w: 18, h: 22 },
  water: { x: 34, y: 64, w: 18, h: 24 },
  forbid: []
};
const normToPct = arr => (Array.isArray(arr) && arr.length === 4)
  ? { x: +(arr[0] * 100).toFixed(2), y: +(arr[1] * 100).toFixed(2), w: +(arr[2] * 100).toFixed(2), h: +(arr[3] * 100).toFixed(2) }
  : null;
const ROI_HANDLES = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
const roiHandlesHtml = () => ROI_HANDLES.map(h => `<i class="roi-handle roi-handle-${h}" data-handle="${h}"></i>`).join('');
let roiSeq = 0;
function resetRoi() {
  state.roi = JSON.parse(JSON.stringify(ROI));
}
async function loadRoiForCurrentCamera() {
  roiSeq += 1;
  const seq = roiSeq;
  const cameraId = CAM.id;
  resetRoi();
  if (!cameraId) return;
  try {
    const roi = await apiGet('/api/settings/roi?camera_id=' + encodeURIComponent(cameraId));
    if (seq !== roiSeq || CAM.id !== cameraId) return;
    const z = (roi && roi.zones) || {};
    state.roi.feeder = normToPct(z.food) || state.roi.feeder;
    state.roi.water = normToPct(z.water) || state.roi.water;
    state.roi.forbid = Array.isArray(z.forbidden)
      ? z.forbidden.map(normToPct).filter(Boolean)
      : [];
  } catch (e) { /* 没存过 ROI 就使用默认比例，避免串用上一路摄像头 */ }
}

const API_BASE = '';
const isMockMode = () => authToken() === 'mock-offline' || localStorage.getItem('pw_mock') === '1';
const CAM_TABS = () => [
  { id: 'all', name: '全部摄像头' },
  ...(state.cameras || []).map(c => ({ id: c.id, name: c.name }))
];

/* 档案待办：按接口真实字段生成（参考图张数 / 体重记录），不预置演示待办 */
const CARE_ITEMS = {};

/* ---------- 状态 ---------- */
const state = {
  page: 'home',
  camOnline: true,
  replayPlaying: false,
  replaySec: 0,
  selectedEvent: null,
  replayType: '全部',
  speedMenu: null,
  speedReplay: '1.0×',
  alertFilter: 'all',
  alertLevel: 'critical',
  alertType: '全部',
  events: JSON.parse(JSON.stringify(EVENTS)),
  selectedCat: 'cat_1',
  envMetric: 'temp',
  envRange: 'today',
  envSeries: [],
  envWeightSeries: [],
  envWeightLatest: null,
  envWeightError: '',
  envWeightSeriesError: '',
  envSeriesRange: '',
  envSeriesLoading: false,
  envSeriesError: '',
  envSeriesUpdatedAt: 0,
  devices: JSON.parse(JSON.stringify(DEVICE_DATA)),
  rules: JSON.parse(JSON.stringify(RULES)),
  commands: JSON.parse(JSON.stringify(COMMANDS)),
  limits: {
    pet_feeder: { daily: 3, per: 15, used: 1, unit: 'g', opts: [5, 10, 15] },
    water_fountain: { daily: 6, per: 100, used: 2, unit: 'mL', opts: [50, 100, 150] }
  },
  care: JSON.parse(JSON.stringify(CARE_ITEMS)),
  careDone: {},
  refErrors: {},
  recordings: [],
  activities: [],
  telemetry: [],
  sensors: [],
  sensorNodes: [],
  sensorLatest: {},
  sensorErrors: {},
  sensorUpdatedAt: 0,
  sensorLoading: true,
  sensorRefreshing: false,
  sensorError: '',
  sensorSelected: 'env-01',
  sensorHours: '24',
  sensorSeries: [],
  sensorSeriesNode: '',
  sensorSeriesHours: '',
  sensorSeriesLoading: false,
  sensorSeriesError: '',
  sensorSeriesUpdatedAt: 0,
  lastActivityByNode: {},
  cameras: [],
  alerts: [],
  camId: null,
  refBlobs: {},
  liveHlsUrl: '',
  liveError: '',
  liveRoiOn: false,
  replayCam: 'all',
  replayAutoPlay: false,
  replayShowAll: false,
  replaySegKey: '',
  health: null,
  backendAt: 0,
  thresholds: Object.assign({}, THRESHOLDS),
  roi: JSON.parse(JSON.stringify(ROI)),
  prefs: { offline: true, dnd: false },
  me: null,
  homeFeedOpen: true,
  liveTab: 'today',
  folds: { 'env-bowl': true, cmds: true, clips: true, prefs: true, 'replay-marks': true }
};

/* 默认折叠区：只留一行标题与摘要 */
function fold(id, title, hint, inner, extra = '') {
  return `<details class="fold" data-fold="${id}" ${state.folds[id] ? 'open' : ''}>
    <summary><span class="fold-title">${title}</span><span class="fold-hint">${hint}</span>${extra ? `<span class="fold-extra">${extra}</span>` : ''}<span class="fold-chev">›</span></summary>
    <div class="fold-body">${inner}</div>
  </details>`;
}
function bindFolds() {
  document.querySelectorAll('#pageArea details[data-fold]').forEach(d => {
    d.addEventListener('toggle', () => { state.folds[d.dataset.fold] = d.open; });
  });
}

/* ROI 预览：直接拖动框体移动，拖拽 8 个手柄缩放；坐标仍以百分比写回 state.roi */
function bindRoiDrag() {
  const preview = document.getElementById('roiPreview');
  if (!preview || preview.__roiDragBound) return;
  preview.__roiDragBound = true;
  const readout = document.getElementById('roiReadout');
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const round2 = v => Math.round(v * 100) / 100;
  const MIN_SIZE = 2;
  const boxInfo = key => {
    if (key === 'feeder') return { box: state.roi.feeder, label: '食盆区域' };
    if (key === 'water') return { box: state.roi.water, label: '水盆区域' };
    const m = /^forbid-(\d+)$/.exec(key || '');
    if (!m) return null;
    const b = (state.roi.forbid || [])[Number(m[1])];
    return b ? { box: b, label: `禁区 ${Number(m[1]) + 1}` } : null;
  };
  const showReadout = (label, b) => {
    if (!readout) return;
    readout.textContent = `${label}：x ${b.x.toFixed(1)}% · y ${b.y.toFixed(1)}% · 宽 ${b.w.toFixed(1)}% · 高 ${b.h.toFixed(1)}%`;
  };
  const paintBox = (el, b) => {
    el.style.left = `${b.x}%`;
    el.style.top = `${b.y}%`;
    el.style.width = `${b.w}%`;
    el.style.height = `${b.h}%`;
  };
  preview.addEventListener('pointerdown', e => {
    const boxEl = e.target.closest('.roi-box');
    if (!boxEl || !preview.contains(boxEl)) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    const info = boxInfo(boxEl.dataset.roi);
    if (!info) return;
    const handle = e.target.closest('.roi-handle')?.dataset.handle || '';
    e.preventDefault();
    e.stopPropagation();
    const rect = preview.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const pointerId = e.pointerId;
    const startX = e.clientX;
    const startY = e.clientY;
    const startBox = { ...info.box };
    preview.querySelectorAll('.roi-box.active').forEach(el => el.classList.remove('active'));
    boxEl.classList.add('active');
    showReadout(info.label, info.box);
    try { preview.setPointerCapture(pointerId); } catch (err) { /* 忽略 */ }
    const onMove = ev => {
      if (ev.pointerId !== pointerId) return;
      const dx = (ev.clientX - startX) / rect.width * 100;
      const dy = (ev.clientY - startY) / rect.height * 100;
      let x = startBox.x, y = startBox.y, w = startBox.w, h = startBox.h;
      if (!handle) {
        x = clamp(startBox.x + dx, 0, 100 - startBox.w);
        y = clamp(startBox.y + dy, 0, 100 - startBox.h);
      } else {
        if (handle.includes('e')) w = clamp(startBox.w + dx, MIN_SIZE, 100 - startBox.x);
        if (handle.includes('s')) h = clamp(startBox.h + dy, MIN_SIZE, 100 - startBox.y);
        if (handle.includes('w')) {
          const right = startBox.x + startBox.w;
          const nextX = clamp(startBox.x + dx, 0, right - MIN_SIZE);
          x = nextX;
          w = right - nextX;
        }
        if (handle.includes('n')) {
          const bottom = startBox.y + startBox.h;
          const nextY = clamp(startBox.y + dy, 0, bottom - MIN_SIZE);
          y = nextY;
          h = bottom - nextY;
        }
      }
      info.box.x = round2(clamp(x, 0, 100));
      info.box.y = round2(clamp(y, 0, 100));
      info.box.w = round2(clamp(w, MIN_SIZE, 100 - info.box.x));
      info.box.h = round2(clamp(h, MIN_SIZE, 100 - info.box.y));
      paintBox(boxEl, info.box);
      showReadout(info.label, info.box);
      ev.preventDefault();
    };
    const onUp = ev => {
      if (ev.pointerId !== pointerId) return;
      try { preview.releasePointerCapture(pointerId); } catch (err) { /* 忽略 */ }
      preview.removeEventListener('pointermove', onMove);
      preview.removeEventListener('pointerup', onUp);
      preview.removeEventListener('pointercancel', onUp);
      boxEl.classList.remove('active');
      showReadout(info.label, info.box);
    };
    preview.addEventListener('pointermove', onMove);
    preview.addEventListener('pointerup', onUp);
    preview.addEventListener('pointercancel', onUp);
  });
}

/* ---------- 工具 ---------- */
const $ = (sel, root = document) => root.querySelector(sel);
const pad = n => String(n).padStart(2, '0');
const fmtSec = sec => `${pad(Math.floor(sec / 3600))}:${pad(Math.floor(sec % 3600 / 60))}:${pad(Math.floor(sec % 60))}`;
const toSec = t => (+t.split(':')[0]) * 3600 + (+t.split(':')[1]) * 60;

/* ---------- 日期与按天数据 ---------- */
const currentDateStr = () => {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};
let TODAY = currentDateStr();
const shiftDate = (d, n) => {
  const t = new Date(d + 'T00:00:00');
  t.setDate(t.getDate() + n);
  return `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`;
};
const dayBoundsMs = date => {
  const start = new Date(date + 'T00:00:00');
  const end = new Date(start);
  end.setDate(end.getDate() + 1);
  return [start.getTime(), end.getTime()];
};
function syncToday() {
  const next = currentDateStr();
  if (next === TODAY) return false;
  const old = TODAY;
  TODAY = next;
  if (state.replayDate === old) state.replayDate = next;
  if (state.alertDate === old) state.alertDate = next;
  return true;
}
const mdLabel = d => `${+d.slice(5, 7)}/${+d.slice(8, 10)}`;
const dayLabel = d => d === TODAY ? '今天' : d === shiftDate(TODAY, -1) ? '昨天'
  : d === shiftDate(TODAY, -2) ? '前天' : `${mdLabel(d)} 周${'日一二三四五六'[new Date(d + 'T00:00:00').getDay()]}`;

state.replayDate = TODAY;
state.alertDate = TODAY;
state.retentionDays = 7;
state.catQuery = '';
state.events.forEach(e => { e.date = TODAY; });

/* ---------- 演示用历史数据（显式开启） ----------
   默认关闭，避免 REAL 模式在后端没有历史数据时静默展示编造事件/录像。
   本地演示时通过 `?demoHistory=1` 或 localStorage `pw_demo_history=1` 显式开启。 */
const DEMO_HISTORY_ON = (() => {
  try {
    if (typeof location !== 'undefined' && new URLSearchParams(location.search).get('demoHistory') === '1') return true;
    return typeof localStorage !== 'undefined' && localStorage.getItem('pw_demo_history') === '1';
  } catch (e) { return false; }
})();
const DEMO_EVENT_DURATION_S = { 进食: 120, 饮水: 60, 异常: 60 };
const DEMO_HISTORY = (() => {
  const days = {};
  const add = (offset, evs, ranges) => {
    const date = shiftDate(TODAY, offset);
    const dayStartMs = dayBoundsMs(date)[0];
    const secOf = t => { const [h, m] = t.split(':'); return (+h) * 3600 + (+m) * 60; };
    days[date] = {
      events: evs.map((x, i) => {
        const sec = secOf(x[0]), type = x[1], label = x[2];
        const startMs = dayStartMs + sec * 1000;
        const durationS = DEMO_EVENT_DURATION_S[type] || 60;
        return {
          id: `demo-${date}-${i + 1}`, date, time: x[0], sec, type,
          startMs, endMs: startMs + durationS * 1000, durationS,
          cameraId: null,
          title: type === '异常' ? label : `${label} · 猫 · 身份不确定`,
          cat: null, catName: null, identity: '不适用', conf: 0.78,
          weight: type === '进食' ? '+12.6 g' : type === '饮水' ? '+43.2 g' : '—',
          shared: false, trackIds: [], tag: type === '异常' ? '画面事件' : null,
          desc: type === '异常'
            ? `${label}，读数与画面同时记录，标注为疑似，需人工确认`
            : `${type === '进食' ? '食盆' : '水盆'}重量变化记录为整体重量，标注为疑似，需人工确认`,
          read: true, alertId: null, source: 'event',
          clip: null, clipPath: null, dur: null
        };
      }),
      ranges: ranges.map(r => ({ from: secOf(r[0]), to: secOf(r[1]), url: r[2] || null }))    };
  };
  add(-1, [
    ['06:12', '异常', '疑似猫冲突'],
    ['07:05', '进食', '疑似进食'],
    ['08:26', '饮水', '疑似饮水'],
    ['10:38', '异常', '室内温度过高'],
    ['12:00', '进食', '疑似进食'],
    ['12:01', '饮水', '疑似饮水'],
    ['15:31', '异常', '疑似水盆倾倒'],
    ['17:48', '饮水', '疑似饮水'],
    ['19:22', '异常', '疑似画面遮挡'],
    ['21:36', '进食', '疑似进食']
  ], [['00:00', '03:00'], ['04:05', '12:00'], ['12:00', '12:02', '/media/eat.mp4'], ['12:02', '18:30'], ['18:30', '23:00']]);
  add(-2, [
    ['07:14', '进食', '疑似进食'],
    ['09:03', '饮水', '疑似饮水'],
    ['14:20', '异常', '疑似烟雾异常'],
    ['18:41', '进食', '疑似进食']
  ], [['00:00', '24:00']]);
  /* 本地素材 AI 实测：把 1–7.mp4 / eat.mp4 放进回放，逐段给出 ai-service 同口径
     （YOLO 猫检测 + ByteTrack + 区域锚点）跑出来的判定，方便在页面里直接核对。
     判定原始数据见 docs/experiments/ai-video-check-2026-12-28/out/behaviors.json。 */
  const clipTable = [
    ['1.mp4', 20.92, '有猫 · 只是出现', '画面最多 3 只，未进盆区', '3 只 · 3 条轨迹'],
    ['2.mp4', 14.83, '有猫 · 只是出现', '窗台 + 柜上多猫，无盆区', '最多 3 只 · 93% 帧有猫'],
    ['3.mp4', 9.87, '有猫 · 食盆区', '1 只进过食盆区，另 1 只趴着', '2 只 · 食盆区 10 帧'],
    ['4.mp4', 31.10, '没有猫', '画面是象群，检测 0 帧', '0 只'],
    ['5.mp4', 39.83, '没有猫', '自然与海底素材，检测 0 帧', '0 只'],
    ['6.mp4', 39.50, '没有猫（1 帧误检）', '金毛犬，40 帧里 2 帧被误判成猫', '误检 5% 帧'],
    ['7.mp4', 20.43, '有猫 · 水盆区', '猫在出水口下方，按盆区口径命中 15 帧', '1 只 · 水盆区 15 帧'],
    ['eat.mp4', 158.37, '有猫 · 食盆区', '近景猫低头吃盘里食物，命中 136 帧', '1 只 · 食盆区 136 帧']
  ];
  const demoDate = shiftDate(TODAY, -3);
  add(-3, [], []);
  let clipAt = 9 * 3600;
  days[demoDate].ranges = clipTable.map(([name, dur, verdict, note, detail]) => {
    const from = Math.round(clipAt);
    const to = Math.round(clipAt + dur);
    clipAt = to + 20;
    return { from, to, url: `/media/${name}`, ai: verdict, note, detail, video: name };
  });
  days[demoDate].clips = clipTable.map(([name, dur, verdict, note, detail]) => ({ name, dur, verdict, note, detail }));
  return days;
})();
const demoDay = date => (DEMO_HISTORY_ON ? DEMO_HISTORY[date] || null : null);

/* 按天取真实数据：事件来自 GET /api/events，录像分段来自 GET /api/recordings。
   后端那天没有任何事件时，回落到上面的演示历史数据（DEMO_HISTORY_ON 控制）。 */
function dayEvents(date, camId) {
  const real = state.events
    .filter(e => (e.date || TODAY) === date && (!camId || camId === 'all' || !e.cameraId || e.cameraId === camId))
    .sort((a, b) => a.sec - b.sec);
  if (real.length) return real;
  const demo = demoDay(date);
  return demo ? demo.events.slice().sort((a, b) => a.sec - b.sec) : real;
}

/* 时间轴用：按事件区间与当天有重叠取事件，覆盖跨午夜/跨天事件；没有真实事件时回落演示数据 */
function dayTimelineEvents(date, camId) {
  const [dayStartMs, dayEndMs] = dayBoundsMs(date);
  const real = state.events
    .filter(e => {
      if (camId && camId !== 'all' && e.cameraId && e.cameraId !== camId) return false;
      const startMs = Number(e.startMs);
      if (Number.isFinite(startMs) && startMs > 0) {
        const endMs = Number(e.endMs);
        const effEnd = Number.isFinite(endMs) && endMs > startMs ? endMs : startMs + 1000;
        return startMs < dayEndMs && effEnd > dayStartMs;
      }
      return (e.date || TODAY) === date;
    })
    .sort((a, b) => a.sec - b.sec);
  if (real.length) return real;
  const demo = demoDay(date);
  return demo ? demo.events.slice().sort((a, b) => a.sec - b.sec) : real;
}

/* 某天的录像分段：按时间区间与自然日重叠裁剪，支持跨午夜/跨天分段 */
function daySegments(date, camId) {
  const [dayStartMs, dayEndMs] = dayBoundsMs(date);
  const camFilter = camId && camId !== 'all' ? camId : null;
  const list = [];
  (state.recordings || []).forEach(r => {
    if (camFilter && r.camera_id !== camFilter) return;
    const startMs = Number(r.start_ts_ms);
    const endMs = Number(r.end_ts_ms);
    if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs) return;
    const clipStart = Math.max(startMs, dayStartMs);
    const clipEnd = Math.min(endMs, dayEndMs);
    if (clipEnd <= clipStart) return;
    const from = Math.max(0, Math.floor((clipStart - dayStartMs) / 1000));
    const to = Math.min(86400, Math.ceil((clipEnd - dayStartMs) / 1000));
    if (to <= from) return;
    if (list.some(x => x.id === r.id || (x.cam === r.camera_id && x.startMs === startMs && x.endMs === endMs))) return;
    list.push({
      from,
      to,
      startMs,
      endMs,
      cam: r.camera_id,
      ok: !!r.available && !!r.play_url,
      id: r.id,
      url: r.play_url || null
    });
  });
  list.sort((a, b) => a.startMs - b.startMs);
  if (list.length) return list;
  /* 这一天后端没有任何录像分段：用演示分段撑起播放器（有演示 mp4 的分段真播，其余走占位） */
  const demo = demoDay(date);
  if (!demo) return list;
  const camKey = CAM.id || 'cam_bowls';
  if (camId && camId !== 'all' && camId !== camKey) return list;
  return demo.ranges.map((r, i) => ({
    from: r.from, to: r.to,
    startMs: dayStartMs + r.from * 1000, endMs: dayStartMs + r.to * 1000,
    cam: camKey, ok: !!r.url, demo: true,
    id: `demo-seg-${date}-${i}`, url: r.url,
    ai: r.ai || '', note: r.note || '', video: r.video || ''
  }));
}

function availableSegments(date, camId) {
  return daySegments(date, camId).filter(s => s.ok && s.url);
}

function nearestAvailableSegment(date, sec, camId) {
  const segs = availableSegments(date, camId);
  if (!segs.length) return null;
  const distance = s => (sec < s.from ? s.from - sec : sec > s.to ? sec - s.to : 0);
  return segs.reduce((best, s) => (distance(s) < distance(best) ? s : best), segs[0]);
}

/* 录像缺口：同一摄像头头尾相接的分段之间空出超过 60 秒就算缺口 */
function dayGaps(date, camId) {
  const segs = daySegments(date, camId);
  if (!segs.length) return [];
  const gaps = [];
  for (let i = 1; i < segs.length; i++) {
    if (segs[i].cam !== segs[i - 1].cam) continue;
    const d = segs[i].from - segs[i - 1].to;
    if (d > 60) gaps.push({ start: fmtSec(segs[i - 1].to).slice(0, 5), end: fmtSec(segs[i].from).slice(0, 5), reason: `连续 ${Math.round(d / 60)} 分钟没有录像分段` });
  }
  return gaps;
}

/* 同一时间点可能有多个摄像头的分段：优先当前回放摄像头，其次任意可用分段 */
function segmentAt(date, sec, camId) {
  const camFilter = camId && camId !== 'all' ? camId : null;
  const all = daySegments(date, camFilter);
  /* 相邻分段边界按 [from, to) 归属下一段，避免点在下一段开头却播回上一段 */
  let segs = all.filter(s => sec >= s.from && sec < s.to);
  if (!segs.length) segs = all.filter(s => sec >= s.from && sec <= s.to);
  if (!segs.length) return null;
  const wanted = camId && camId !== 'all' ? camId : CAM.id;
  /* 边界上可能同时命中两段：优先真正的文件，并优先起始更晚（后一段）的分段 */
  const ordered = segs.slice().sort((a, b) => b.from - a.from);
  return ordered.find(s => s.cam === wanted && s.url)
    || ordered.find(s => s.url)
    || ordered.find(s => s.cam === wanted)
    || ordered[0];
}

/* HLS 地址：后端默认写 127.0.0.1:8888，手机通过热点打开页面时换成本机局域网地址 */
function hlsUrlFor(url) {
  if (!url || url === '—') return '';
  try {
    const u = new URL(url, location.href);
    if (['127.0.0.1', 'localhost', '0.0.0.0'].includes(u.hostname) && !['127.0.0.1', 'localhost'].includes(location.hostname)) {
      u.hostname = location.hostname;
    }
    return u.toString();
  } catch (e) {
    return url;
  }
}
const mediaUrl = url => {
  if (!url) return '';
  if (url.startsWith('http://') || url.startsWith('https://')) return url;
  return API_BASE + url;
};
const withToken = url => `${mediaUrl(url)}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(authToken())}`;
const momentOf = (evs, sec) => {
  let best = null, bestD = 1e9;
  evs.forEach(e => { const d = Math.abs(e.sec - sec); if (d < bestD) { bestD = d; best = e; } });
  return bestD <= 150 ? best : null;
};
const esc = s => String(s).replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
const unreadCount = () => (state.alerts && state.alerts.length
  ? state.alerts.filter(a => !a.read).length
  : state.events.filter(e => !e.read && e.type === '异常').length);
const catName = id => (CATS[id] ? CATS[id].name : '未识别');

/* ===== 历史与活动记录 ===== */
function histRecords(date) {
  const out = [];
  dayEvents(date).forEach(e => out.push({
    date, time: e.time, sec: e.sec,
    kind: e.type === '异常' ? 'alert' : e.type === '进食' ? 'eat' : 'water',
    cat: e.cat,
    text: e.type === '异常' ? (e.title || '异常') : `疑似${e.type} · 重量 ${e.weight}`,
    sub: e.type === '异常' ? (e.tag || '') : (e.cat ? '已确认' : '身份不确定'),
    evId: e.id, bad: e.type === '异常'
  }));
  /* 活动记录：GET /api/activity/records */
  (state.activities || []).forEach(a => {
    const p = tsParts(a.enter_ts_ms);
    if (p.date !== date) return;
    const dur = a.duration_s ? ` · 停留 ${Math.round(a.duration_s)} s` : '';
    out.push({
      date, time: p.time, sec: p.sec, kind: 'act', cat: mapCat(a.cat_id),
      text: `${a.zone || a.camera_id || '画面'} 出现活动${dur}`,
      sub: a.source || ''
    });
  });
  /* 设备指令：来自 /api/devices/{id}/commands */
  (state.commands || []).forEach(c => {
    if (c.date !== date) return;
    out.push({
      date, time: c.time, sec: toSec(c.time), kind: 'dev', cat: null,
      text: `${c.dev} · ${c.action}`, sub: c.note,
      bad: c.state === 'fail' || c.state === 'reject'
    });
  });
  out.sort((a, b) => b.sec - a.sec);
  return out;
}

const SPEEDS = ['0.5×', '1.0×', '1.5×', '2.0×'];
const speedPop = (scope, cur) => `<div class="speed-pop">${SPEEDS.map(v =>
  `<button class="${v === cur ? 'on' : ''}" data-action="speed-set" data-scope="${scope}" data-val="${v}"><span>${v}</span>${v === cur ? I.check : ''}</button>`).join('')}</div>`;

function syncSpeedMenuDom() {
  document.querySelectorAll('.vp-wrap').forEach(wrap => {
    const btn = wrap.querySelector('[data-action="speed"]');
    if (!btn) return;
    const scope = btn.dataset.scope || 'replay';
    const old = wrap.querySelector('.speed-pop');
    if (state.speedMenu === scope) {
      if (!old) wrap.insertAdjacentHTML('beforeend', speedPop(scope, state.speedReplay));
    } else if (old) {
      old.remove();
    }
  });
}

function toast(text, emoji = '🐾') {
  const stack = $('#toastStack');
  // 同一条提示只保留一个：重复触发时复用已有那条并重新计时
  const same = [...stack.children].find(n => n.dataset.text === text);
  if (same) { resetToastTimer(same); return; }
  const el = document.createElement('div');
  el.className = 'toast';
  el.dataset.text = text;
  el.innerHTML = `<span class="t-emoji">${emoji}</span><span>${esc(text)}</span>`;
  stack.appendChild(el);
  resetToastTimer(el);
}

function resetToastTimer(el) {
  if (el._toastTimer) clearTimeout(el._toastTimer);
  el.style.opacity = '1';
  el.style.transform = 'none';
  el._toastTimer = setTimeout(() => {
    el.style.opacity = '0'; el.style.transform = 'translateY(6px)'; el.style.transition = '.25s';
    setTimeout(() => el.remove(), 260);
  }, 2800);
}

function openModal(html) {
  $('#modal').innerHTML = html;
  $('#modalBackdrop').hidden = false;
}
function closeModal() { $('#modalBackdrop').hidden = true; }

/* 局部更新辅助：只替换指定容器，不整页重绘、不跳滚动位置 */
function patchDom(id, html) {
  const el = document.getElementById(id);
  if (el) el.innerHTML = html;
}
function setControlBusy(el, busy, busyText = '处理中…') {
  if (!el || !el.dataset) return;
  if (busy) {
    if (el.dataset.busy === '1') return;
    el.dataset.busy = '1';
    el.dataset.prevDisabled = el.disabled ? '1' : '0';
    el.dataset.prevHtml = el.innerHTML;
    el.disabled = true;
    if (busyText && !el.classList.contains('switch')) el.textContent = busyText;
    return;
  }
  el.dataset.busy = '';
  el.disabled = el.dataset.prevDisabled === '1';
  if (el.dataset.prevHtml !== undefined && !el.classList.contains('switch')) el.innerHTML = el.dataset.prevHtml;
}

function confChip(v) {
  const cls = v >= 0.8 ? '' : v >= 0.6 ? 'mid' : 'low';
  return `<span class="conf"><span class="conf-track"><span class="conf-fill ${cls}" style="width:${Math.round(v * 100)}%"></span></span>${Math.round(v * 100)}%</span>`;
}

function healthChip(key) {
  const s = SYSTEM[key];
  return `<span class="health-chip ${s.ok ? '' : 'down'}"><i></i><b>${s.name}</b><em>${s.ok ? '正常' : '异常'}</em></span>`;
}

/* ---------- 图表 ---------- */
const METRIC_FIELD = { temp: 'temp_c', humi: 'humidity', food: 'food_g', water: 'water_g', light: 'illuminance' };
const ENV_RANGE_HOURS = { today: 24, '7d': 168, '30d': 720 };
const ENV_TODAY_SLOTS = 1440; /* 今日按 1 分钟分桶，便于看到当前小时内趋势 */
/* 按时间槽取监控数据：今天 1 分钟一格，7 天 / 30 天按天，没读数的格子留 null */
function metricSeries(metric, range, rows = state.telemetry) {
  const field = METRIC_FIELD[metric];
  const n = range === 'today' ? ENV_TODAY_SLOTS : range === '7d' ? 7 : 30;
  const slots = new Array(n).fill(null);
  const todayStart = new Date(TODAY + 'T00:00:00').getTime();
  (rows || []).forEach(r => {
    const v = r[field];
    if (v === null || v === undefined) return;
    const d = new Date(r.ts_ms);
    if (range === 'today') {
      const dd = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
      if (dd === TODAY) {
        const slot = Math.min(ENV_TODAY_SLOTS - 1, d.getHours() * 60 + d.getMinutes());
        slots[slot] = +v;
      }
      return;
    }
    const dayStart = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    const diff = Math.round((todayStart - dayStart) / 86400000);
    if (diff >= 0 && diff <= n - 1) slots[n - 1 - diff] = +v;
  });
  return slots;
}
/* 阈值说明跟着 /api/settings 走，不写死数字 */
function goodText(key) {
  const th = state.thresholds || {};
  if (key === 'temp') return `阈值 ${th.temp_min}–${th.temp_max} °C`;
  if (key === 'humi') return `阈值 ${th.humi_min}–${th.humi_max} %`;
  if (key === 'food') return `低粮阈值 ${th.food_low} g`;
  if (key === 'light') return '参考区间 100–1000 lux';
  return `低水阈值 ${th.water_low} g`;
}
function envNodeId() {
  const card = (state.sensorNodes || []).find(n => n.kind === 'env');
  if (card) return card.node_id;
  const raw = (state.sensors || []).find(n => String(n.node_id || '').startsWith('env-'));
  return raw ? raw.node_id : '';
}
function smokeNodeId() {
  const card = (state.sensorNodes || []).find(n => n.kind === 'smoke');
  if (card) return card.node_id;
  const raw = (state.sensors || []).find(n => String(n.node_id || '').startsWith('smoke-'));
  return raw ? raw.node_id : '';
}
function envLatest() {
  if (isMockMode()) return state.latest || null;
  const id = envNodeId();
  return id ? state.sensorLatest[id] || null : null;
}
function envSmokeLatest() {
  if (isMockMode()) return state.latest || null;
  const id = smokeNodeId();
  return id ? state.sensorLatest[id] || null : null;
}
function envMetricSeries(metric, range) {
  if (isMockMode()) return metricSeries(metric, range, state.telemetry);
  const rows = metric === 'food' || metric === 'water' ? state.envWeightSeries : state.envSeries;
  return metricSeries(metric, range, rows);
}
function envWeightLatest() {
  return isMockMode() ? state.latest || null : state.envWeightLatest || null;
}
function envGoodText(key) {
  return goodText(key);
}
function metricLabels(range) {
  if (range === 'today') {
    return Array.from({ length: ENV_TODAY_SLOTS }, (_, i) => `${pad(Math.floor(i / 60))}:${pad(i % 60)}`);
  }
  const n = range === '7d' ? 7 : 30;
  return Array.from({ length: n }, (_, i) => {
    const d = shiftDate(TODAY, -(n - 1 - i));
    return range === '7d' ? `周${'日一二三四五六'[new Date(d + 'T00:00:00').getDay()]}` : mdLabel(d);
  });
}

function lineChart(metric, range) {
  const mock = isMockMode();
  if (!mock && state.envSeriesLoading && state.envSeriesRange !== range) {
    return '<div class="empty" style="padding:44px 0">加载历史数据中...</div>';
  }
  const weightMetric = metric === 'food' || metric === 'water';
  const values = envMetricSeries(metric, range);
  const real = values.filter(v => v !== null);
  if (real.length < 2) {
    const msg = real.length
      ? (mock ? '这个区间只有 1 个读数，画不出趋势' : '这个区间只有 1 个时间点有读数，至少需要 2 个时间点才能画趋势')
      : (mock
          ? '这一时段还没有遥测数据'
          : weightMetric
            ? '模拟称重节点在这一时段暂无数据'
            : '环境监测节点在这一时段暂无温湿度数据');
    return `<div class="empty" style="padding:44px 0">${msg}</div>`;
  }
  return '<div class="chart-wrap" style="position:relative"><div id="envChart" style="width:100%;height:280px"></div></div>';
}

let envChart = null;
function renderEnvChart() {
  const el = document.getElementById('envChart');
  if (!el) return;
  if (envChart && envChart.getDom() !== el) {
    envChart.dispose();
    envChart = null;
  }
  if (!envChart) envChart = echarts.init(el);
  const metric = state.envMetric;
  const m = ENV_METRICS[metric];
  const values = envMetricSeries(metric, state.envRange);
  const labels = metricLabels(state.envRange);
  const th = state.thresholds || {};
  const lowHigh = {
    temp: [th.temp_min, th.temp_max],
    humi: [th.humi_min, th.humi_max],
    food: [0, th.food_low],
    water: [0, th.water_low]
  }[metric] || m.band;
  const decimals = metric === 'temp' ? 1 : 0;
  envChart.setOption(
    {
      animationDuration: 320,
      grid: { left: 48, right: 20, top: 24, bottom: 34 },
      tooltip: {
        trigger: 'axis',
        valueFormatter: (v) => (v === null || v === undefined ? '无读数' : `${Number(v).toFixed(decimals)} ${m.unit}`)
      },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: labels,
        axisLine: { lineStyle: { color: '#D6E2EE' } },
        axisTick: { show: false },
        axisLabel: { color: '#92A5B8', fontSize: 11, interval: values.length === ENV_TODAY_SLOTS ? 179 : 'auto' }
      },
      yAxis: {
        type: 'value',
        scale: true,
        splitLine: { lineStyle: { color: '#E7EFF6' } },
        axisLabel: { color: '#92A5B8', fontSize: 11 }
      },
      series: [
        {
          name: m.name,
          type: 'line',
          smooth: true,
          connectNulls: true,
          showSymbol: values.filter(v => v !== null).length < 10,
          symbolSize: 6,
          data: values,
          lineStyle: { width: 2.6, color: m.color },
          itemStyle: { color: m.color },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: m.color + '44' },
              { offset: 1, color: m.color + '00' }
            ])
          },
          markArea:
            metric === 'temp' || metric === 'humi'
              ? {
                  silent: true,
                  itemStyle: { color: m.color + '12' },
                  data: [[{ yAxis: lowHigh[0] }, { yAxis: lowHigh[1] }]]
                }
              : undefined,
          markLine:
            metric === 'food' || metric === 'water'
              ? {
                  silent: true,
                  symbol: 'none',
                  lineStyle: { type: 'dashed', color: '#D89B32' },
                  label: { formatter: `低${metric === 'food' ? '粮' : '水'}阈值 ${lowHigh[1]} ${m.unit}`, color: '#B37A1E', fontSize: 11 },
                  data: [{ yAxis: lowHigh[1] }]
                }
              : undefined
        }
      ]
    },
    true
  );
  envChart.resize();
}

function sparkline(vals, color, w = 76, h = 26) {
  const min = Math.min(...vals), max = Math.max(...vals);
  const pts = vals.map((v, i) => `${(i * w / (vals.length - 1)).toFixed(1)},${(h - 3 - (v - min) / (max - min || 1) * (h - 6)).toFixed(1)}`).join(' ');
  return `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}

/* ---------- 页面渲染 ---------- */
function catListHtml() {
  const q = (state.catQuery || '').trim();
  const list = Object.values(CATS).filter(c => !q || [c.name, c.breed, c.tag, c.code].some(v => String(v || '').includes(q)));
  return list.length ? list.map(c => {
    const col = c.refs >= 5 ? '#2AA37E' : c.refs >= 3 ? '#D89B32' : '#E06C7A';
    return `<div class="cat-item ${state.selectedCat === c.id ? 'on' : ''}">
      <button class="ci-main" data-action="select-cat" data-id="${c.id}">
        <span class="ci-avatar">${catAvatar(c.id)}</span>
        <span class="ci-body"><strong>${c.name}</strong></span>
        <i class="ci-dot" style="background:${col}"></i>
      </button>
      <button class="ci-del" data-action="del-cat" data-id="${c.id}" title="删除「${esc(c.name)}」">删除</button>
    </div>`;
  }).join('') : '<div class="empty" style="padding:16px 0;font-size:12px">没有匹配的猫</div>';
}

const renderers = {};

/* ---------- 三节点真实数据（N6-C 能力迁移） ---------- */
let sensorPoller = null;
let sensorPollIntervalMs = 0;
let wsConnected = false;
let sensorDomTimer = null;
let sensorSeriesController = null;
let sensorSeriesSeq = 0;
let envSeriesController = null;
let envSeriesSeq = 0;
let sensorChart = null;

function sensorNodeStatusText(card) {
  if (card.status_code === 'ONLINE') return describeNodeStatus(true);
  if (card.status_code === 'OFFLINE') return describeNodeStatus(false);
  return describeNodeStatus(null);
}

function sensorStatusClass(card) {
  if (card.status_code === 'ONLINE') return 'chip-sage';
  if (card.status_code === 'OFFLINE') return 'chip-rose';
  return 'chip-gray';
}

function sensorCardsHtml() {
  if (state.sensorLoading && !state.sensorNodes.length) {
    return '<div class="empty">加载三节点数据中...</div>';
  }
  if (!state.sensorNodes.length) {
    return `<div class="empty">${state.sensorError ? '尚未取得节点数据，请重试。' : '尚未登记 env-* / pir-* / smoke-* 节点，可在右上角「传感器管理」添加。'}</div>`;
  }
  return state.sensorNodes
    .map((card) => {
      const latest = state.sensorLatest[card.node_id] || null;
      const err = state.sensorErrors[card.node_id] || '';
      const stale = card.status_code !== 'ONLINE' || Boolean(err) || Boolean(state.sensorError);
      const metrics = latest ? buildSensorSummary(card.kind, latest) : [];
      let body = '<div class="empty" style="padding:14px 0">暂无有效遥测数据</div>';
      if (latest) {
        if (card.kind === 'pir') {
          body = `<div class="sensor-pir">
            <strong>${esc(formatPirState(latest.pir_motion))}</strong>
            <span class="faint">${esc(describeLastActivity(state.lastActivityByNode[card.node_id]))}</span>
            <p class="sensor-note">PIR 仅表示人体/热源活动，不代表猫识别或猫在场判断。</p>
          </div>`;
        } else if (metrics.length) {
          body = `<div class="sensor-metrics">${metrics
            .map(
              (m) => `<div class="sensor-metric"><span class="faint">${esc(m.label)}</span><strong>${esc(m.value)}<small>${esc(m.unit || '')}</small></strong></div>`
            )
            .join('')}</div>`;
        }
        if (card.kind === 'smoke') {
          body += `<div class="sensor-disclaimer">${esc(SMOKE_DISCLAIMER)}<br>后端烟雾告警字段：${esc(formatSmokeAlarm(latest.smoke_alarm))}（不代表已完成传感器标定）</div>`;
        }
        body += `<div class="faint sensor-sample">数据采样时间：${esc(fmtTs(latest.ts_ms))}</div>`;
      }
      return `<article class="card sensor-card ${stale ? 'offline' : ''}">
        <div class="row-between">
          <strong>${esc(card.name)}</strong>
          <span class="chip ${sensorStatusClass(card)}">${esc(sensorNodeStatusText(card))}</span>
        </div>
        <div class="row sensor-tags">
          <span class="chip chip-gray">${esc(card.board)}</span>
          <span class="chip chip-blue">真实硬件</span>
          ${stale && latest ? '<span class="chip chip-amber">数据过期</span>' : ''}
        </div>
        <div class="faint">节点编号：${esc(card.node_id)} · 最近上报：${esc(fmtTs(card.last_seen_ts_ms))}</div>
        ${stale ? '<div class="sensor-note warn">节点离线或数据更新失败：以下保留最后一次有效数据，不是实时数据。</div>' : ''}
        ${err ? `<div class="sensor-note danger">该节点最新数据更新失败：${esc(err)}（保留上次有效数据）</div>` : ''}
        ${body}
      </article>`;
    })
    .join('');
}

function sensorUpdatedLabel() {
  const time = state.sensorUpdatedAt ? fmtTs(state.sensorUpdatedAt) : '—';
  return `最近刷新：${time}`;
}

function appendTelemetrySeries(rows, data, limit = 5000) {
  const ts = Number(data && data.ts_ms);
  if (!Number.isFinite(ts)) return rows;
  if (!Array.isArray(rows)) return rows;
  const exists = rows.some((row) => row && Number(row.ts_ms) === ts);
  if (exists) return rows.map((row) => (row && Number(row.ts_ms) === ts ? { ...row, ...data } : row));
  const next = rows.concat([data]);
  next.sort((a, b) => Number(a.ts_ms) - Number(b.ts_ms));
  if (next.length > limit) next.splice(0, next.length - limit);
  return next;
}

function scheduleSensorDomUpdate() {
  if (sensorDomTimer) return;
  sensorDomTimer = setTimeout(() => {
    sensorDomTimer = null;
    updateSensorDom();
    if (state.page === 'env') renderEnvChart();
    if (state.page === 'env') renderSensorChart();
  }, 200);
}

/* WS telemetry：实时写入对应节点最新值与当前曲线，不再靠 5 秒 HTTP 轮询才能看到变化 */
function handleWsTelemetry(data) {
  if (!data || !data.node_id || isMockMode()) return;
  const nodeId = data.node_id;
  const ts = Number(data.ts_ms);
  state.wsLastTelemetryTs = state.wsLastTelemetryTs || {};
  if (Number.isFinite(ts) && state.wsLastTelemetryTs[nodeId] && ts < state.wsLastTelemetryTs[nodeId]) return;
  if (Number.isFinite(ts)) state.wsLastTelemetryTs[nodeId] = ts;

  if (nodeId === 'bowls-01') {
    state.envWeightLatest = data;
    state.envWeightError = '';
    state.envWeightSeries = appendTelemetrySeries(state.envWeightSeries, data);
  } else {
    const known =
      (state.sensorNodes || []).some((n) => n.node_id === nodeId) ||
      Object.prototype.hasOwnProperty.call(SENSOR_NODE_DEFS, nodeId) ||
      isSupportedSensorNodeId(nodeId);
    if (!known) return;
    state.sensorLatest = { ...state.sensorLatest, [nodeId]: data };
    const nextErrors = { ...state.sensorErrors };
    delete nextErrors[nodeId];
    state.sensorErrors = nextErrors;
    state.lastActivityByNode = {
      ...state.lastActivityByNode,
      [nodeId]: resolveLastActivityTs(data, state.lastActivityByNode[nodeId])
    };
    const node = (state.sensorNodes || []).find((n) => n.node_id === nodeId);
    if (node) {
      node.online = true;
      node.status_code = nodeStatusCode(true);
      if (Number.isFinite(ts) && (!node.last_seen_ts_ms || ts > node.last_seen_ts_ms)) node.last_seen_ts_ms = ts;
      if (data.sampling_mode) node.sampling_mode = data.sampling_mode;
    }
    if (nodeId === envNodeId()) state.envSeries = appendTelemetrySeries(state.envSeries, data);
    if (state.sensorSeriesNode === nodeId) state.sensorSeries = appendTelemetrySeries(state.sensorSeries, data);
  }
  if (nodeId === 'bowls-01' && (!state.latest || state.latest.node_id === 'bowls-01')) {
    state.latest = { ...(state.latest || {}), ...data };
  }
  state.sensorUpdatedAt = Date.now();
  state.sensorLoading = false;
  scheduleSensorDomUpdate();
}

/* WS sensor_state：节点上线/离线/采样模式变化立即反映到三节点卡片与环境页提示 */
function handleWsSensorState(data) {
  if (!data || !data.node_id || isMockMode()) return;
  const node = (state.sensorNodes || []).find((n) => n.node_id === data.node_id);
  if (!node) return;
  const prevOnline = node.online;
  if (typeof data.online === 'boolean') {
    node.online = data.online;
    node.status_code = nodeStatusCode(data.online);
  }
  if (data.last_seen_ts_ms != null) node.last_seen_ts_ms = data.last_seen_ts_ms;
  if (data.sampling_mode) node.sampling_mode = data.sampling_mode;
  state.sensorUpdatedAt = Date.now();
  if (prevOnline !== node.online) {
    toast(`${node.name || data.node_id} ${node.online ? '已恢复在线' : '已离线'}`, node.online ? '🟢' : '🔴');
  }
  updateSensorDom();
}

function sensorErrorBannerHtml() {
  if (!state.sensorError) return '';
  return `<div class="sensor-error-banner"><strong>数据加载失败</strong><span>${esc(state.sensorError)}</span><button class="btn btn-ghost btn-sm" data-action="sensor-refresh">重试</button></div>`;
}

function sensorSeriesReady() {
  return state.sensorSeriesNode === state.sensorSelected && String(state.sensorSeriesHours) === String(state.sensorHours);
}

function updateSensorDom() {
  updateLiveWeightDom();
  if (state.page !== 'env') return;
  const refreshBtn = document.getElementById('sensorRefreshBtn');
  if (refreshBtn) {
    refreshBtn.disabled = state.sensorRefreshing;
    refreshBtn.textContent = state.sensorRefreshing ? '刷新中…' : '立即刷新';
  }
  updateEnvDom();
}

/* 只重画历史数据卡片（切换设备 / 时间范围、加载中、失败时），不整页重渲染也不跳滚动位置 */
function rerenderSensorHistory() {
  if (state.page !== 'env') return;
  const card = document.getElementById('sensorHistoryCard');
  if (!card) { renderPage(); return; }
  card.outerHTML = sensorHistoryHtml();
  renderSensorChart();
}

async function loadSensors({ signal, manual = false } = {}) {
  if (!authToken() || isMockMode()) {
    state.sensorLoading = false;
    updateSensorDom();
    return;
  }
  if (manual) state.sensorRefreshing = true;
  if (!state.sensorUpdatedAt) state.sensorLoading = true;
  /* 监控页右栏同样展示食盆/水盆重量，两页都要取称重节点 */
  const wantWeight = state.page === 'env' || state.page === 'live';
  const previousIds = (state.sensorNodes || []).map((node) => node.node_id).join(',');
  const previousSelected = state.sensorSelected;
  let nodeListChanged = false;
  try {
    const nodeData = await apiGet('/api/sensor-nodes', { signal });
    const list = buildSensorCards(Array.isArray(nodeData) ? nodeData : []);
    const requests = list.map((node) => apiGet('/api/telemetry/latest?node_id=' + encodeURIComponent(node.node_id), { signal }));
    const weightSignal = wantWeight ? apiGet('/api/telemetry/latest?node_id=bowls-01', { signal }) : null;
    if (weightSignal) requests.push(weightSignal);
    const results = await Promise.allSettled(requests);
    if (signal?.aborted) return;
    const nextLatest = { ...state.sensorLatest };
    const nextErrors = {};
    const nextActivity = { ...state.lastActivityByNode };
    list.forEach((node, index) => {
      const result = results[index];
      if (result.status === 'fulfilled') {
        nextLatest[node.node_id] = result.value;
        nextActivity[node.node_id] = resolveLastActivityTs(result.value, nextActivity[node.node_id]);
      } else {
        if (result.reason?.name === 'AbortError') return;
        if (result.reason?.status === 404) {
          nextLatest[node.node_id] = null;
        } else {
          nextErrors[node.node_id] = result.reason?.message || '最新数据获取失败';
          if (!(node.node_id in nextLatest)) nextLatest[node.node_id] = null;
        }
      }
    });
    state.sensorNodes = list;
    state.sensorLatest = nextLatest;
    state.sensorErrors = nextErrors;
    state.lastActivityByNode = nextActivity;
    if (list.length && !list.some((node) => node.node_id === state.sensorSelected)) {
      state.sensorSelected = (list.find((node) => node.kind === 'env') || list[0]).node_id;
      if (state.page === 'env') loadSensorSeries();
    }
    nodeListChanged =
      previousIds !== list.map((node) => node.node_id).join(',') || previousSelected !== state.sensorSelected;
    if (weightSignal) {
      const weightResult = results[list.length];
      if (weightResult.status === 'fulfilled') {
        state.envWeightLatest = weightResult.value;
        state.envWeightError = '';
      } else if (weightResult.reason?.name !== 'AbortError') {
        if (weightResult.reason?.status === 404) {
          state.envWeightLatest = null;
          state.envWeightError = '';
        } else {
          state.envWeightError = weightResult.reason?.message || '模拟称重最新数据获取失败';
        }
      }
    }
    state.sensorError = '';
    state.sensorUpdatedAt = Date.now();
    state.sensorLoading = false;
  } catch (err) {
    if (err?.name === 'AbortError') return;
    if (!state.sensorUpdatedAt) state.sensorLoading = false;
    state.sensorError = err?.message || '获取三节点数据失败';
  } finally {
    if (manual) state.sensorRefreshing = false;
    updateSensorDom();
    if (nodeListChanged && state.page === 'env') rerenderSensorHistory();
  }
}

async function loadSensorSeries() {
  if (!authToken() || isMockMode()) {
    state.sensorSeries = [];
    state.sensorSeriesNode = '';
    state.sensorSeriesHours = '';
    state.sensorSeriesError = '';
    rerenderSensorHistory();
    return;
  }
  const nodeId = state.sensorSelected;
  const hours = String(state.sensorHours);
  const sameQuery = state.sensorSeriesNode === nodeId && String(state.sensorSeriesHours) === hours;
  if (!sameQuery) {
    state.sensorSeries = [];
    state.sensorSeriesNode = '';
    state.sensorSeriesHours = '';
  }
  if (sensorSeriesController) sensorSeriesController.abort();
  const controller = new AbortController();
  sensorSeriesController = controller;
  const seq = ++sensorSeriesSeq;
  state.sensorSeriesLoading = true;
  state.sensorSeriesError = '';
  rerenderSensorHistory();
  try {
    const data = await apiGet(
      '/api/telemetry/series?node_id=' + encodeURIComponent(nodeId) + '&hours=' + encodeURIComponent(hours),
      { signal: controller.signal }
    );
    if (seq !== sensorSeriesSeq) return;
    state.sensorSeries = Array.isArray(data) ? data : [];
    state.sensorSeriesNode = nodeId;
    state.sensorSeriesHours = hours;
    state.sensorSeriesUpdatedAt = Date.now();
  } catch (err) {
    if (err?.name === 'AbortError' || seq !== sensorSeriesSeq) return;
    state.sensorSeriesError = err?.message || '历史数据加载失败，请稍后重试';
  } finally {
    if (seq === sensorSeriesSeq) {
      state.sensorSeriesLoading = false;
      rerenderSensorHistory();
    }
  }
}

function reconfigureSensorPoller() {
  if (!sensorPoller) return;
  const intervalMs = wsConnected ? 30000 : 5000;
  if (sensorPollIntervalMs === intervalMs) return;
  const wasRunning = sensorPoller.isRunning();
  sensorPoller.stop();
  sensorPoller = createPoller({
    task: ({ signal }) => loadSensors({ signal }),
    intervalMs
  });
  sensorPollIntervalMs = intervalMs;
  if (wasRunning) sensorPoller.start();
}

/* WebSocket 正常时只保留 30 秒低频兜底；WS 断开才切回 5 秒 HTTP 轮询 */
function ensureSensorPoller() {
  if (isMockMode() || !authToken()) return;
  const intervalMs = wsConnected ? 30000 : 5000;
  if (!sensorPoller) {
    sensorPoller = createPoller({
      task: ({ signal }) => loadSensors({ signal }),
      intervalMs
    });
    sensorPollIntervalMs = intervalMs;
  } else if (sensorPollIntervalMs !== intervalMs) {
    reconfigureSensorPoller();
  }
  sensorPoller.start();
}

function ensureEnvData() {
  if (isMockMode() || !authToken()) return;
  ensureSensorPoller();
  if (sensorPoller && !sensorPoller.isInFlight()) sensorPoller.refresh();
  loadEnvSeries();
}

async function loadEnvSeries() {
  if (!authToken() || isMockMode()) {
    state.envSeries = [];
    state.envWeightSeries = [];
    state.envSeriesRange = '';
    state.envSeriesError = '';
    state.envWeightSeriesError = '';
    state.envSeriesLoading = false;
    return;
  }
  const range = state.envRange;
  const hours = ENV_RANGE_HOURS[range] || 24;
  const same = state.envSeriesRange === range;
  if (!same) {
    state.envSeries = [];
    state.envWeightSeries = [];
    state.envSeriesRange = '';
  }
  if (envSeriesController) envSeriesController.abort();
  const controller = new AbortController();
  envSeriesController = controller;
  const seq = ++envSeriesSeq;
  state.envSeriesLoading = true;
  state.envSeriesError = '';
  state.envWeightSeriesError = '';
  if (state.page === 'env') { updateEnvDom(); renderEnvChart(); }
  try {
    const envId = envNodeId();
    const [envResult, weightResult] = await Promise.allSettled([
      envId
        ? apiGet(`/api/telemetry/series?node_id=${encodeURIComponent(envId)}&hours=${encodeURIComponent(hours)}`, {
            signal: controller.signal
          })
        : Promise.resolve([]),
      apiGet(`/api/telemetry/series?node_id=bowls-01&hours=${encodeURIComponent(hours)}`, {
        signal: controller.signal
      })
    ]);
    if (seq !== envSeriesSeq) return;
    if (envResult.status === 'fulfilled') {
      state.envSeries = Array.isArray(envResult.value) ? envResult.value : [];
      state.envSeriesError = '';
    } else if (envResult.reason?.name !== 'AbortError') {
      state.envSeriesError = envResult.reason?.message || '历史数据加载失败，请稍后重试';
    }
    if (weightResult.status === 'fulfilled') {
      state.envWeightSeries = Array.isArray(weightResult.value) ? weightResult.value : [];
      state.envWeightSeriesError = '';
    } else if (weightResult.reason?.name !== 'AbortError') {
      if (weightResult.reason?.status === 404) {
        state.envWeightSeries = [];
        state.envWeightSeriesError = '';
      } else {
        state.envWeightSeriesError = weightResult.reason?.message || '模拟称重历史加载失败';
      }
    }
    state.envSeriesRange = range;
    state.envSeriesUpdatedAt = Date.now();
  } catch (err) {
    if (err?.name === 'AbortError' || seq !== envSeriesSeq) return;
    state.envSeriesError = err?.message || '历史数据加载失败，请稍后重试';
  } finally {
    if (seq === envSeriesSeq) {
      state.envSeriesLoading = false;
      if (state.page === 'env') { updateEnvDom(); renderEnvChart(); }
    }
  }
}

function renderSensorChart() {
  const el = document.getElementById('sensorChart');
  if (!el) {
    if (sensorChart) {
      sensorChart.dispose();
      sensorChart = null;
    }
    return;
  }
  if (sensorChart && sensorChart.getDom() !== el) {
    sensorChart.dispose();
    sensorChart = null;
  }
  if (!sensorChart) sensorChart = echarts.init(el);
  const rows = sensorSeriesReady() ? state.sensorSeries : [];
  if (!rows.length) {
    sensorChart.clear();
    return;
  }
  sensorChart.setOption(buildChartOption(state.sensorSelected, rows), true);
  sensorChart.resize();
}

/* 环境监测设备历史数据：从原「三节点监测」页迁过来，按 node_id 独立查询 */
function sensorHistoryHtml() {
  const options = state.sensorNodes.length
    ? state.sensorNodes
    : ['env-01', 'pir-01', 'smoke-01'].map((id) => ({ node_id: id, name: getNodeDef(id).name }));
  const nodeOptions = options
    .map(
      (node) =>
        `<option value="${esc(node.node_id)}" ${state.sensorSelected === node.node_id ? 'selected' : ''}>${esc(node.name)}</option>`
    )
    .join('');
  const hourOptions = [1, 6, 24, 72]
    .map(
      (h) =>
        `<option value="${h}" ${String(state.sensorHours) === String(h) ? 'selected' : ''}>最近 ${h} 小时</option>`
    )
    .join('');
  const rows = sensorSeriesReady() ? state.sensorSeries : [];
  const chartHtml = state.sensorSeriesLoading
    ? '<div class="empty" style="padding:36px 0">加载历史数据中...</div>'
    : rows.length
      ? '<div id="sensorChart" class="sensor-chart"></div>'
      : '<div class="empty" style="padding:36px 0">所选时间范围暂无历史数据。</div>';
  return `<section class="card" id="sensorHistoryCard" style="margin-top:16px">
    <div class="section-head" style="margin-bottom:10px">
      <div><h2 style="font-size:16px">环境监测设备历史数据</h2></div>
      <div class="row" style="gap:10px">
        <label class="faint" for="sensorNode">设备</label>
        <select id="sensorNode">${nodeOptions}</select>
        <label class="faint" for="sensorHours">时间范围</label>
        <select id="sensorHours">${hourOptions}</select>
      </div>
    </div>
    ${state.sensorSeriesError ? `<div class="sensor-note danger">历史查询失败：${esc(state.sensorSeriesError)} <button class="btn btn-ghost btn-sm" data-action="sensor-refresh">重试</button></div>` : ''}
    ${chartHtml}
  </section>`;
}

function homeFeedHtml() {
  const feed = state.events.slice().sort((a, b) => b.sec - a.sec).slice(0, 5);
  return `<div class="timeline">
    ${feed.length ? feed.map(e => `<button class="tl-item ${e.type === '进食' ? 'blue' : e.type === '饮水' ? 'blue' : 'rose'}" style="background:none;text-align:left;width:100%;padding:0 0 20px" data-action="open-event" data-id="${e.id}">
      <div class="tl-time num">${e.time} · ${e.type}${e.identity === '不确定' ? ' · 身份不确定' : ''}</div>
      <div class="tl-title" style="display:flex;gap:10px;align-items:center">${esc(e.desc.split('；')[0])}</div>
    </button>`).join('') : '<div class="empty">暂无事件记录</div>'}
  </div>`;
}

function homeStatusHtml() {
  return ['camera', 'sensor', 'device'].map(k => {
    const it = SYSTEM[k];
    const dot = it.ok === true ? 'var(--sage)' : it.ok === false ? 'var(--rose)' : 'var(--line-2, #D6DEE8)';
    return `<div class="hero-dev">
      <div class="hero-dev-name"><span class="dot" style="background:${dot}"></span>${it.name}</div>
      <div class="hero-dev-val">${it.detail}</div>
    </div>`;
  }).join('');
}

renderers.home = () => {
  const feed = state.events.slice().sort((a, b) => b.sec - a.sec).slice(0, 5);
  const latest = state.latest || null;
  const foodNow = latest && latest.food_g != null ? Math.round(latest.food_g) : null;
  const waterNow = latest && latest.water_g != null ? Math.round(latest.water_g) : null;
  return `<div class="page">
    <section class="hero">
      <div class="hero-copy">
        <div class="hero-stats">
          <div class="hero-stat"><strong class="num">${foodNow === null ? '—' : foodNow}<small style="font-size:12px"> g</small></strong><span>食盆</span></div>
          <div class="hero-stat"><strong class="num">${waterNow === null ? '—' : waterNow}<small style="font-size:12px"> g</small></strong><span>水盆</span></div>
        </div>
        <div class="hero-devices" id="homeStatus">${homeStatusHtml()}</div>
      </div>
      <div class="hero-art" id="homeCam">
        ${sceneArt('living', 'cat_1', { pose: 'sit', cx: 330, cy: 186, cs: 1.05 })}
        <div class="hero-live"><i style="${CAM.online ? 'background:var(--ink-3)' : 'background:var(--rose)'}"></i> ${CAM.online ? '示意画面' : '离线'}</div>
        <div class="vp-tools">
          <button class="vp-tool" data-action="fullscreen" data-target="homeCam">${I.expand}<span class="fs-label">全屏</span></button>
        </div>
      </div>
    </section>

    <div style="margin-top:24px;display:block">
      <section style="max-width:900px">
        <div class="section-head"><div><h2>今日事件</h2></div>
          <div class="row" style="gap:18px">
            <button class="link-btn" data-action="toggle-home-feed">${state.homeFeedOpen ? '收起' : `展开 ${feed.length} 条`} ${state.homeFeedOpen ? '⌃' : '⌄'}</button>
            <button class="link-btn" data-action="go-replay">看回放 ${I.arrow}</button>
          </div>
        </div>
        ${state.homeFeedOpen ? `<div class="scroll-y" style="max-height:360px" id="homeFeedList">${homeFeedHtml()}</div>` : ''}
      </section>
    </div>
  </div>`;
};

function liveFeedHtml() {
  const feed = state.events.slice().sort((a, b) => b.sec - a.sec).slice(0, 4);
  return feed.map(e => `<div class="ai-feed-item"><span class="t num">${e.time}</span><p>${esc(e.title || e.type)} · ${Math.round(e.conf * 100)}%
    ${e.identity === '不确定' ? '<br><span class="faint" style="font-size:11px">身份不确定，仅记录整体重量</span>' : ''}</p></div>`).join('') || '<div class="empty" style="padding:12px 0">暂无事件</div>';
}

renderers.live = () => {
  const s = SCENES.living;
  const cams = state.cameras || [];
  const feed = state.events.slice().sort((a, b) => b.sec - a.sec).slice(0, 60);
  const online = CAM.online;
  const hls = hlsUrlFor(CAM.hls);
  state.liveHlsUrl = hls;
  const tab = state.liveTab === 'replay' ? 'replay' : 'today';
  const tabs = `<button class="${tab === 'today' ? 'active' : ''}" data-action="live-tab" data-tab="today">今天</button><button class="${tab === 'replay' ? 'active' : ''}" data-action="live-tab" data-tab="replay">回放</button>`;
  if (tab === 'replay') {
    /* 时间轴上点过位置后不要再被「吸附到最近事件」拉走 */
    if (state.replaySkipSnap) state.replaySkipSnap = false;
    else snapReplayToEvent();
    return `<div class="page">
      <div class="row-between wrap" style="margin-bottom:14px">
        <div class="tabs" id="liveCamTabs">${tabs}</div>
        <div class="row" style="gap:10px">
          <button class="btn btn-ghost btn-sm" data-action="manage-cameras">摄像头管理</button>
        </div>
      </div>
      ${replayBody(true)}
    </div>`;
  }
  const placeholder = !cams.length
    ? { title: '还没有摄像头' }
    : !online
      ? { title: '摄像头离线' }
      : !hls
        ? { title: '未配置视频流地址' }
        : null;
  return `<div class="page">
    <div class="row-between wrap" style="margin-bottom:18px">
      <div class="tabs" id="liveCamTabs">${tabs}</div>
      <div class="row" style="gap:14px">
        <span class="chip ${online ? 'chip-sage' : 'chip-rose'}">${online ? '在线' : '离线'}</span>
        <button class="btn btn-ghost btn-sm" data-action="manage-cameras">摄像头管理</button>
      </div>
    </div>
    ${cams.length > 1 ? `<div class="tabs" style="margin-bottom:14px">${cams.map(c => `<button class="${c.id === CAM.id ? 'active' : ''}" data-action="cam-select" data-id="${esc(c.id)}">${esc(c.name)}</button>`).join('')}</div>` : ''}

    <div class="cam-layout">
      <section class="card card-focus cam-stage">
        <div class="cam-viewport" id="camViewport">
          ${placeholder
            ? `<div class="cam-offline">
                <div><div class="off-ico">📵</div><strong>${esc(placeholder.title)}</strong></div>
              </div>`
            : `<video id="liveVideo" class="cam-live-video" playsinline autoplay muted></video>
              <div class="cam-scanline"></div>
              <div class="cam-overlay-top">
                <div class="cam-live"><i></i> LIVE · ${esc(CAM.name)}</div>
                <div class="cam-timecode" id="camTimecode"></div>
              </div>
              <div class="det-layer" id="detLayer"></div>
              <div class="cam-overlay-bottom"><span class="det-status" id="aiStateChip">识别状态：正在连接…</span></div>
              <div class="cam-offline" id="liveErr" hidden>
                <div><div class="off-ico">⚠️</div><strong>视频流暂时无法播放</strong>
                <p id="liveErrMsg">正在连接 MediaMTX HLS…</p></div>
              </div>`}
          <div class="vp-tools">
            <button class="vp-tool ${state.liveRoiOn ? 'on' : ''}" data-action="live-roi" title="显示/隐藏区域标记">区域</button>
            <button class="vp-tool" data-action="fullscreen" data-target="camViewport">${I.expand}<span class="fs-label">全屏</span></button>
          </div>
        </div>
        <div class="cam-controls">
          <div class="cam-ctrl-group">
            <button class="ctrl-btn" data-action="go-replay" data-today="1" title="回放今天">${I.replay}</button>
            <span class="faint" style="font-size:12px;margin-left:4px" id="aiStateHint">${placeholder ? '' : '直播画面与实时检测框'}</span>
          </div>
          <button class="link-btn" data-action="go-replay" data-today="1">看今天回放 ${I.arrow}</button>
        </div>
      </section>

      <div class="cam-side">
        <section>
          <div class="section-head"><div><h3>AI 实时播报</h3><div class="sub">${online ? s.state : ''}</div></div><span class="chip ${online ? 'chip-sage' : 'chip-gray'}">${online ? '识别中' : '已暂停'}</span></div>
          <div class="scroll-y live-feed" id="liveAiFeed">${liveFeedHtml()}</div>
        </section>

        <section>
          <div class="live-weight-kpis" id="liveWeightKpis">${liveWeightKpisHtml()}</div>
        </section>
      </div>
    </div>
  </div>`;
};

let liveHls = null;
function setupLive() {
  if (liveHls) {
    liveHls.destroy();
    liveHls = null;
  }
  const video = document.getElementById('liveVideo');
  if (!video) return;
  const url = state.liveHlsUrl;
  const fail = (msg) => {
    const box = document.getElementById('liveErr');
    const label = document.getElementById('liveErrMsg');
    if (label) label.textContent = msg;
    if (box) box.hidden = false;
  };
  if (!url) {
    fail('没有可用的 HLS 地址');
    return;
  }
  const start = () => video.play().catch(() => {});
  video.addEventListener('playing', () => {
    const box = document.getElementById('liveErr');
    if (box) box.hidden = true;
  });
  if (Hls.isSupported()) {
    liveHls = new Hls({ liveSyncDurationCount: 2, manifestLoadingMaxRetry: 2, levelLoadingMaxRetry: 2 });
    liveHls.loadSource(url);
    liveHls.attachMedia(video);
    liveHls.on(Hls.Events.MANIFEST_PARSED, start);
    liveHls.on(Hls.Events.ERROR, (_, data) => {
      if (data && data.fatal) fail(`视频流连接失败（${data.type || 'network'}）：${url}`);
    });
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = url;
    video.addEventListener('loadedmetadata', start);
    video.addEventListener('error', () => fail(`视频流播放失败：${url}`));
  } else {
    fail('当前浏览器不支持 HLS 播放');
  }
}

/* 回放日期上限：今天及最近保留天数内的录像都可查看 */
function replayMaxDate() {
  return TODAY;
}

/* 回放内容主体：hideToday=true 时隐藏额外的时间轴/统计区，仅保留播放器与分段（监控页回放标签使用） */
const replayBody = (hideToday = false) => {
  const date = state.replayDate;
  const camFilter = state.replayCam === 'all' ? null : state.replayCam;
  const evs = dayEvents(date, state.replayCam);
  const gaps = dayGaps(date, camFilter);
  const usableSegs = daySegments(date, state.replayCam).filter(s => s.ok && s.url);
  const filtered = evs.filter(e => state.replayType === '全部' || e.type === state.replayType);
  const pct = state.replaySec / 86400 * 100;
  /* 原来「历史记录」页的统计，挪到回放页；按当前回放日期与真实记录算 */
  const statOf = d => {
    const rs = histRecords(d);
    return {
      d,
      eat: rs.filter(r => r.kind === 'eat').length,
      water: rs.filter(r => r.kind === 'water').length,
      alert: rs.filter(r => r.kind === 'alert').length,
      act: rs.filter(r => r.kind === 'act').length
    };
  };
  const statToday = statOf(date);
  const trend7 = Array.from({ length: 7 }, (_, i) => statOf(shiftDate(date, -(6 - i))));
  const maxEat = Math.max(2, ...trend7.map(t => t.eat));
  const maxAct = Math.max(4, ...trend7.map(t => t.act));
  return `
    ${hideToday ? '' : `<div class="row-between wrap" style="margin-bottom:12px">
      ${CAM_TABS().length > 1 ? `<div class="tabs">${CAM_TABS().map(c => `<button class="${state.replayCam === c.id ? 'active' : ''}" data-action="replay-cam" data-id="${esc(c.id)}">${esc(c.name)}</button>`).join('')}</div>` : '<span class="faint" style="font-size:12px">单路摄像头回放</span>'}
      <span class="faint" style="font-size:12px">回放画面取 ${esc(CAM.name)} 的录像分段${camFilter ? `，事件只看 ${esc(camFilter)}` : ''}</span>
    </div>`}
    <div class="day-bar">
      <div class="day-quick">
        ${[['今天', TODAY], ['昨天', shiftDate(TODAY, -1)], ['前天', shiftDate(TODAY, -2)]].map(([label, d]) =>
          `<button class="day-chip ${date === d ? 'on' : ''}" data-action="day-set" data-date="${d}">${label}</button>`).join('')}
        <details class="day-more">
          <summary>近 30 天 ${I.chevD}</summary>
          <div class="day-menu">
            ${Array.from({ length: 30 }, (_, idx) => {
              const i = idx;
              const d = shiftDate(TODAY, -i);
              const ok = i <= state.retentionDays - 1;
              return `<button class="day-opt ${date === d ? 'on' : ''}" data-action="day-set" data-date="${d}">
                <span class="num">${mdLabel(d)}</span><em>${i === 0 ? '今天' : dayLabel(d)}${ok ? '' : ' · 超出保留'}</em>
              </button>`;
            }).join('')}
          </div>
        </details>
      </div>
      <div class="day-picker">
        <button class="day-step" data-action="day-step" data-step="-1" aria-label="前一天">‹</button>
        <label class="day-field">
          <input type="date" id="replayDate" value="${date}" min="${shiftDate(TODAY, -(state.retentionDays - 1))}" max="${TODAY}" />
        </label>
        <button class="day-step" data-action="day-step" data-step="1" aria-label="后一天">›</button>
        <span class="day-tag">${dayLabel(date)} · ${mdLabel(date)}</span>
      </div>
    </div>

    <div class="replay-layout solo">
      <div class="stack" style="gap:18px">
        <section class="card card-focus" style="padding:16px">
          <div class="replay-player" id="replayStage">
            ${(() => {
              const seg = segmentAt(date, state.replaySec, state.replayCam);
              if (seg && seg.url) {
                state.replaySegKey = `${seg.id}:${state.replaySec}`;
                return `<video id="replayVideo" class="replay-video" src="${withToken(seg.url)}" data-seg-start="${seg.startMs}" data-seg-end="${seg.endMs}" data-seg-cam="${esc(seg.cam)}" controls playsinline preload="metadata"></video>`;
              }
              state.replaySegKey = '';
              if (seg && seg.demo) return sceneArt('living', 'cat_1', { pose: 'sit', cx: 330, cy: 186, cs: 1.05 });
              const noSegs = usableSegs.length === 0;
              const title = seg ? '这一段没有可用录像文件' : (noSegs ? '当天还没有可用录像文件' : '当前时刻不在录像分段内');
              const desc = seg
                ? '分段已登记但视频文件缺失，请检查录像文件后刷新录像。'
                : (noSegs ? '' : '当天已有录像分段，可点击下方时间轴色块、可用分段按钮，或“跳到最近可用分段”。');
              return `${sceneArt('living', 'cat_1', { pose: 'sit', cx: 330, cy: 186, cs: 1.05 })}
              <div class="replay-noseg">
                <strong>${title}</strong>
                ${desc ? `<span>${desc}</span>` : ''}
                <div class="row" style="gap:8px;justify-content:center;margin-top:10px;flex-wrap:wrap">
                  ${noSegs || seg
                    ? '<button class="btn btn-primary btn-sm" data-action="refresh-recordings">刷新录像</button>'
                    : '<button class="btn btn-primary btn-sm" data-action="jump-nearest-segment">跳到最近可用分段</button>'}
                </div>
              </div>`;
            })()}
            <div class="cam-overlay-top"><div class="cam-live" style="background:rgba(20,36,54,.64)">回放 · ${mdLabel(date)}</div><div class="cam-timecode" id="replayClock">${fmtSec(state.replaySec).slice(0, 5)}</div></div>
            ${(() => {
              const seg = segmentAt(date, state.replaySec, state.replayCam);
              if (!seg || !seg.ai) return '';
              const cls = seg.ai.includes('没有猫') ? 's-no_cat' : seg.ai.includes('盆区') ? 's-detecting' : '';
              return `<div class="cam-overlay-chip"><span class="det-status ${cls}">AI 实测 · ${esc(seg.ai)}${seg.video ? ` · ${esc(seg.video)}` : ''}</span></div>`;
            })()}
            <div class="vp-tools">
              <div class="vp-wrap">
                <button class="vp-tool" data-action="speed" data-scope="replay">${state.speedReplay}${I.chevD}</button>
                ${state.speedMenu === 'replay' ? speedPop('replay', state.speedReplay) : ''}
              </div>
              <button class="vp-tool" data-action="fullscreen" data-target="replayStage">${I.expand}<span class="fs-label">全屏</span></button>
            </div>
          </div>
          <div class="replay-bar">
            <button class="play-btn" data-action="replay-toggle" aria-label="播放">${state.replayPlaying ? I.pause : I.play}</button>
            <span class="time-label num" id="replayTime">${fmtSec(state.replaySec).slice(0, 5)} / 24:00</span>
            <div style="flex:1"></div>
            <div class="vp-wrap">
              <button class="btn btn-ghost btn-sm ${state.speedReplay !== '1.0×' ? 'is-on' : ''}" data-action="speed" data-scope="replay">${state.speedReplay}${I.chevD}</button>
              ${state.speedMenu === 'replay' ? speedPop('replay', state.speedReplay) : ''}
            </div>
            <button class="btn btn-ghost btn-sm" data-action="fullscreen" data-target="replayStage">${I.expand}<span class="fs-label">全屏</span></button>
            <button class="btn btn-ghost btn-sm" data-action="refresh-recordings">刷新录像</button>
          </div>
          ${replayTimeline()}
          ${hideToday ? (() => {
            const shown = usableSegs.slice(-10);
            return `<div class="row wrap" style="gap:8px;margin-top:12px;align-items:center">
              <span class="faint" style="font-size:11.5px">可用录像分段（${usableSegs.length}）</span>
              ${shown.length
                ? shown.map(s => `<button class="btn btn-ghost btn-sm" data-action="seg-jump" data-from="${s.from}">${fmtSec(s.from).slice(0, 5)}–${fmtSec(s.to).slice(0, 5)}</button>`).join('')
                : '<span class="faint" style="font-size:11.5px">暂无</span>'}
            </div>`;
          })() : ''}
        </section>

        ${hideToday ? '' : `<section>
          <div class="section-head"><div><h2>${mdLabel(date)} 时间轴</h2><div class="sub">蓝线是已经走到的时间位置，灰底斜纹块是录像缺口，圆点是事件，点一下跳过去</div></div></div>
          <div class="timeline-rail">
            <div class="rail-track"></div>
            <div class="rail-fill" style="width:${pct.toFixed(2)}%"></div>
            ${gaps.map(g => {
              const s = toSec(g.start), e2 = toSec(g.end);
              return `<span class="rail-gap" title="${g.start}–${g.end} 无录像" style="left:${(s / 86400 * 100).toFixed(2)}%;width:${((e2 - s) / 86400 * 100).toFixed(2)}%"><b>缺口</b></span>`;
            }).join('')}
            ${evs.map(e => `<button class="rail-marker ${state.selectedEvent === e.id ? 'active' : ''}" title="${e.time} · ${e.type}" data-action="open-event" data-id="${e.id}" style="left:${(e.sec / 86400 * 100).toFixed(2)}%;background:${TYPE_COLOR[e.type]}">●</button>`).join('')}
          </div>
          <div class="rail-hours">${[0, 4, 8, 12, 16, 20, 24].map(h => `<span>${pad(h)}:00</span>`).join('')}</div>
          <div class="rail-legend">
            <span><i class="lg-fill"></i>蓝线 = 播放位置（拖动上方进度靠点事件跳转）</span>
            <span><i class="lg-gap"></i>灰底斜纹块 = 录像缺口，来自分段清单：该时段没有 mp4 文件</span>
            <span><i class="lg-dot"></i>圆点 = 事件标记，颜色按进食 / 饮水 / 异常</span>
          </div>
          ${gaps.length
            ? `<div class="row wrap" style="gap:14px;margin-top:8px;font-size:11.5px;color:#C04C5D">${gaps.map(g => `<span>${g.start}–${g.end} ${g.reason}</span>`).join('')}</div>`
            : `<div class="faint" style="margin-top:8px;font-size:11.5px">${daySegments(date).length ? '这一天没有录像缺口，分段完整。' : '这一天没有任何录像分段，时间轴上不显示缺口块。'}</div>`}
        </section>`}
      </div>
    </div>

    ${hideToday ? '' : `<section class="replay-stats">
      <div class="section-head"><div><h2>当天统计与近 7 天趋势</h2><div class="sub">按 ${mdLabel(date)} 的真实记录计数（第一版不按猫归因） · 柱高＝当天条数，绿色进食、蓝色活动</div></div><span class="chip chip-gray">只读 · 不做趋势预测</span></div>
      <div class="stats-trend-grid">
        <div>
          <div class="faint" style="font-size:11px;margin-bottom:8px">当天（${mdLabel(date)}）</div>
          <div class="hist-stats">
            <div class="fact"><span>进食</span><strong class="num">${statToday.eat}</strong></div>
            <div class="fact"><span>饮水</span><strong class="num">${statToday.water}</strong></div>
            <div class="fact"><span>异常</span><strong class="num">${statToday.alert}</strong></div>
            <div class="fact"><span>活动记录</span><strong class="num">${statToday.act}</strong></div>
          </div>
        </div>
        <div>
          <div class="row-between" style="margin-bottom:8px"><h3 style="margin:0;font-size:14px">近 7 天趋势</h3>
            <div class="row" style="gap:14px"><span class="legend-dot" style="background:#2AA37E"></span><span class="faint" style="font-size:11px">进食</span><span class="legend-dot" style="background:#2B82C9"></span><span class="faint" style="font-size:11px">活动</span></div></div>
          <div class="hist-trend">${trend7.map(t => `<div class="hist-col">
            <div class="hist-bars"><i class="b-eat" style="height:${Math.max(4, Math.round(t.eat / maxEat * 62))}px" title="进食 ${t.eat} 次"></i><i class="b-act" style="height:${Math.max(4, Math.round(t.act / maxAct * 62))}px" title="活动 ${t.act} 条"></i></div>
            <span class="faint">${t.d.slice(5).replace('-', '/')}</span>
          </div>`).join('')}</div>
        </div>
      </div>
    </section>`}

    ${hideToday ? '' : `<section class="mark-section">
      <div class="section-head">
        <div><h2>事件标记</h2><div class="sub">${mdLabel(date)} 共 ${evs.length} 条 · 点一条跳到那一刻</div></div>
        <div class="pill-tabs">${Object.keys(MARK_TYPES).map(t => `<button class="${state.replayType === t ? 'active' : ''}" data-action="replay-type" data-type="${t}">${t}</button>`).join('')}</div>
      </div>
      <div id="replayMarksFold">${replayMarksFoldHtml()}</div>
    </section>`}
  `;
};

function replayMarksFoldHtml() {
  const date = state.replayDate;
  const evs = dayEvents(date, state.replayCam);
  const filtered = evs.filter(e => state.replayType === '全部' || e.type === state.replayType);
  const recent = filtered.slice().sort((a, b) => b.sec - a.sec);
  const showCount = Math.min(5, recent.length);
  const visible = state.replayShowAll ? recent : recent.slice(0, showCount);
  const hidden = Math.max(0, recent.length - showCount);
  return fold('replay-marks', '事件列表', `默认显示最近 ${showCount} 条 · 共 ${filtered.length} 条 · 点开收起`, `<div class="scroll-y" style="max-height:560px">
    <div class="mark-list">
      ${visible.map(e => {
        const conf = Math.round(e.conf * 100);
        const note = e.type === '异常' ? '' : e.identity === '不确定' ? `最高 ${conf}%，未达 72% 阈值` : `${conf}%`;
        const chipText = e.type === '异常' ? (e.tag || '异常') : (e.cat ? (catDisplayName(e.cat) || '猫') : '猫 · 身份不确定');
        const chipCls = e.cat ? 'chip-gray' : (e.type === '异常' ? MARK_TYPES[e.type] : 'chip-amber');
        return `<div class="mark-row ${state.selectedEvent === e.id ? 'active' : ''}" data-action="open-event" data-id="${e.id}">
          <span class="mark-time num">${e.time}</span>
          <span class="mark-spine"><i style="background:${TYPE_COLOR[e.type]}"></i></span>
          <div class="mark-card">
            <div class="mark-head"><strong>${e.type === '异常' ? esc(e.title) : '疑似' + e.type}</strong>
              <span class="chip ${chipCls}">${chipText}</span>
              ${note ? `<em class="mark-note">${note}</em>` : ''}</div>
            <div class="mark-body">
              <p class="mark-sub">${esc(e.desc)}</p>
              <span class="mark-thumb" aria-label="暂无抓拍图">${e.type === '进食' ? '🍚' : e.type === '饮水' ? '💧' : '⚠️'}<b class="mark-play">▶</b>${e.dur ? `<em>${e.dur}</em>` : ''}</span>
            </div>
          </div>
        </div>`;
      }).join('') || '<div class="empty">这一天没有这类事件</div>'}
    </div>
  </div>
  ${hidden ? `<div style="text-align:center;margin-top:10px"><button class="btn btn-ghost btn-sm" data-action="toggle-events">${state.replayShowAll ? `收起，只看最近 ${showCount} 条` : `展开其余 ${hidden} 条`}</button></div>` : ''}`);
}

function patchReplayMarksDom() {
  patchDom('replayMarksFold', replayMarksFoldHtml());
  bindFolds();
  document.querySelectorAll('.pill-tabs [data-action="replay-type"]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.type === state.replayType);
  });
}
/* ---------- 回放页「全天概览」时间轴 ----------
   复刻 WorkBuddy 的 purrwatch-timeline-mockup：色块=录像分段状态，播放头=当前时刻，
   点任意位置跳转，滚轮以光标为锚缩放刻度，按住拖拽平移视图。 */
const TL_DAY = 86400;
const TL_CATS = {
  recorded: { label: '已录像（无 AI 事件）', swatch: 'cat-recorded' },
  none: { label: '没有猫', swatch: 'cat-none' },
  present: { label: '有猫/其他事件', swatch: 'cat-present' },
  drink: { label: '疑似饮水', swatch: 'cat-drink' },
  eat: { label: '疑似进食', swatch: 'cat-eat' },
  missing: { label: '录像缺失', swatch: 'cat-missing' }
};
const TL_ZOOMS = [
  { span: TL_DAY, label: '全天' },
  { span: 14400, label: '4 小时' },
  { span: 3600, label: '1 小时' },
  { span: 1800, label: '30 分钟' }
];
const TL_TICKS = [15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 14400, 21600, 43200];

let tlSegs = [];
let tlIntervals = [];
let tlDrag = null;

const replayTimeline = () => `<div class="tl-panel" id="tlPanel">
      <div class="tl-panel-head">
        <div class="tl-panel-title">全天概览</div>
        <div class="tl-zoom" id="tlZoom">${TL_ZOOMS.map(z => `<button data-span="${z.span}">${z.label}</button>`).join('')}</div>
      </div>
      <div class="tl-row">
        <div class="tl-hover" id="tlHover"></div>
        <div class="tl-bubble" id="tlBubble">${fmtSec(state.replaySec)}</div>
        <div class="tl-track" id="tlTrack">
          <div class="tl-cells" id="tlCells"></div>
          <div class="tl-head-line" id="tlHeadLine"></div>
          <div class="tl-guide" id="tlGuide"></div>
        </div>
      </div>
      <div class="tl-ruler" id="tlRuler"></div>
      <div class="tl-legend">${Object.keys(TL_CATS).map(k => `<span class="tl-lg"><i class="tl-sw ${TL_CATS[k].swatch}"></i>${TL_CATS[k].label}</span>`).join('')}<span class="faint" style="font-size:11px">事件按实际持续时段叠加高亮</span></div>
    </div>`;

const tlCatOf = seg => segmentBaseCat(seg);

function tlView() {
  const span = Math.max(300, Math.min(TL_DAY, Number(state.tlSpan) || 3600));
  const start = Math.max(0, Math.min(TL_DAY - span, Number.isFinite(state.tlStart) ? state.tlStart : 0));
  state.tlSpan = span;
  state.tlStart = start;
  return { start, span };
}

/* 播放头 / 气泡：播放推进时只动这两个节点，不整页重绘，避免视频被重新加载 */
function tlSyncHead() {
  const track = document.getElementById('tlTrack');
  const head = document.getElementById('tlHeadLine');
  const bubble = document.getElementById('tlBubble');
  if (!track || !head) return;
  const { start, span } = tlView();
  head.style.left = `${((state.replaySec - start) / span) * 100}%`;
  const w = track.clientWidth;
  if (bubble) {
    bubble.textContent = fmtSec(state.replaySec);
    if (w) {
      const px = ((state.replaySec - start) / span) * w;
      bubble.style.left = `${Math.max(44, Math.min(w - 44, px))}px`;
    }
  }
  const guide = document.getElementById('tlGuide');
  if (guide && tlDrag) guide.style.display = 'block';
}

function tlPaintRuler() {
  const ruler = document.getElementById('tlRuler');
  const track = document.getElementById('tlTrack');
  if (!ruler || !track) return;
  const { start, span } = tlView();
  const end = start + span;
  const width = ruler.clientWidth || track.clientWidth || 600;
  const pxPerSec = width / span;
  const step = TL_TICKS.find(s => s * pxPerSec >= 92) || TL_TICKS[TL_TICKS.length - 1];
  const withSec = step < 60;
  let html = '';
  for (let t = Math.ceil(start / step) * step; t <= end + 0.001; t += step) {
    const pos = ((t - start) / span) * 100;
    const align = pos < 3 ? 'left:0;transform:none;' : pos > 97 ? 'left:auto;right:0;transform:none;' : '';
    html += `<div class="tl-tick" style="left:${pos}%"><span style="${align}">${withSec ? fmtSec(t) : fmtSec(t).slice(0, 5)}</span></div>`;
  }
  ruler.innerHTML = html;
}

function tlPaintCells() {
  const cells = document.getElementById('tlCells');
  const track = document.getElementById('tlTrack');
  if (!cells || !track) return;
  const { start, span } = tlView();
  const end = start + span;
  let html = '';
  tlSegs.forEach(s => {
    const a = Math.max(s.from, start);
    const b = Math.min(s.to, end);
    if (b <= a) return;
    const left = ((a - start) / span) * 100;
    const width = ((b - a) / span) * 100;
    html += `<div class="tl-cell ${TL_CATS[s.cat].swatch}" style="left:${left}%;width:${width}%"></div>`;
  });
  tlIntervals.forEach(iv => {
    const a = Math.max(iv.from, start);
    const b = Math.min(iv.to, end);
    if (b <= a) return;
    const left = ((a - start) / span) * 100;
    const width = ((b - a) / span) * 100;
    html += `<div class="tl-interval ${TL_CATS[iv.cat].swatch}" style="left:${left}%;width:${width}%"></div>`;
  });
  cells.innerHTML = html;
  const zoom = document.getElementById('tlZoom');
  if (zoom) [...zoom.children].forEach(b => b.classList.toggle('active', Math.abs(Number(b.dataset.span) - span) < 1));
  tlPaintRuler();
  tlSyncHead();
}

/* 悬停卡：优先显示光标所在事件区间的类别、真实起止与时长，否则显示分段信息 */
function tlShowHover(clientX) {
  const track = document.getElementById('tlTrack');
  const card = document.getElementById('tlHover');
  const guide = document.getElementById('tlGuide');
  if (!track || !card) return;
  const r = track.getBoundingClientRect();
  const ratio = Math.max(0, Math.min(1, (clientX - r.left) / r.width));
  const { start, span } = tlView();
  const t = start + ratio * span;
  const seg = tlSegs.find(s => t >= s.from && t < s.to);
  const hit = topIntervalAt(tlIntervals, t);
  const cat = hit ? hit.cat : (seg ? seg.cat : 'none');
  const meta = TL_CATS[cat];
  card.className = `tl-hover cat-${cat}`;
  card.style.display = 'block';
  const half = (card.offsetWidth || 252) / 2;
  card.style.left = `${Math.max(half + 6, Math.min(r.width - half - 6, clientX - r.left))}px`;
  let range;
  let note;
  if (hit) {
    const ev = hit.event || {};
    const dur = Math.max(1, Math.round(hit.to - hit.from));
    range = `事件 ${fmtSec(hit.from)} – ${fmtSec(hit.to)} · 持续 ${dur} 秒`;
    note = ev.title || ev.type || ev.desc || '';
    if (seg) range += ` · 所在片段 ${fmtSec(seg.from)} – ${fmtSec(seg.to)}`;
  } else {
    range = seg ? `片段 ${fmtSec(seg.from)} – ${fmtSec(seg.to)} · ${Math.round(seg.to - seg.from)} 秒` : `没有录像分段`;
    note = seg ? (seg.note || seg.ai || '') : '';
  }
  card.innerHTML = `<div class="tl-hover-top"><i class="tl-sw ${meta.swatch}"></i><b>${meta.label}</b><span class="num">${fmtSec(t)}</span></div>
    <div class="tl-hover-sub">${range}${note ? ` · ${esc(note)}` : ''}</div>`;
  if (guide) {
    guide.style.display = 'block';
    guide.style.left = `${ratio * 100}%`;
  }
  const row = track.parentElement;
  if (row) row.classList.add('hovering');
}

function tlHideHover() {
  const card = document.getElementById('tlHover');
  const guide = document.getElementById('tlGuide');
  if (card) card.style.display = 'none';
  if (guide) guide.style.display = 'none';
  const row = document.querySelector('.tl-row');
  if (row) row.classList.remove('hovering');
}

function tlSeek(t) {
  state.replaySec = Math.max(0, Math.min(TL_DAY - 1, Math.round(t)));
  state.replayPlaying = false;
  state.replaySkipSnap = true;
  state.selectedEvent = null;
  renderPage();
}

function rebuildTlModel() {
  const replayEvs = dayTimelineEvents(state.replayDate, state.replayCam);
  tlSegs = daySegments(state.replayDate, state.replayCam).map(s => ({
    ...s,
    cat: tlCatOf(s),
    note: s.note || ''
  }));
  const [dayStartMs, dayEndMs] = dayBoundsMs(state.replayDate);
  tlIntervals = clipIntervalsToAvailable(
    buildEventIntervals(replayEvs, state.replayDate, dayStartMs, dayEndMs),
    tlSegs
  );
  tlSegs = tlSegs.map(s => {
    const labels = [...new Set(tlIntervals
      .filter(iv => iv.from < s.to && iv.to > s.from)
      .map(iv => iv.event.type === '进食' ? '疑似进食' : iv.event.type === '饮水' ? '疑似饮水' : '异常事件'))];
    const eventNote = labels.join(' / ');
    return {
      ...s,
      note: s.note ? (eventNote ? `${eventNote} · ${s.note}` : s.note) : eventNote
    };
  });
}

function refreshReplayEventsDom() {
  if (!(state.page === 'live' && state.liveTab === 'replay')) return;
  if (document.getElementById('tlPanel')) {
    rebuildTlModel();
    tlPaintCells();
  }
  patchReplayMarksDom();
}

function bindReplayTimeline() {
  const panel = document.getElementById('tlPanel');
  const track = document.getElementById('tlTrack');
  if (!panel || !track) return;
  rebuildTlModel();
  tlDrag = null;
  /* 换了日期就把视图重新以播放位置为中心、1 小时刻度；同一天内保留用户缩放过的时间窗 */
  if (state.tlDate !== state.replayDate) {
    state.tlDate = state.replayDate;
    state.tlSpan = 3600;
    state.tlStart = Math.max(0, Math.min(TL_DAY - 3600, state.replaySec - 1800));
  }
  tlPaintCells();

  track.addEventListener('pointerdown', e => {
    track.setPointerCapture(e.pointerId);
    const { start, span } = tlView();
    tlDrag = { x: e.clientX, start, span, moved: false };
    e.preventDefault();
  });
  track.addEventListener('pointermove', e => {
    if (tlDrag && Math.abs(e.clientX - tlDrag.x) > 4) {
      tlDrag.moved = true;
      const dx = (e.clientX - tlDrag.x) / (track.clientWidth || 1);
      state.tlStart = Math.max(0, Math.min(TL_DAY - tlDrag.span, tlDrag.start - dx * tlDrag.span));
      tlPaintCells();
      tlHideHover();
      return;
    }
    tlShowHover(e.clientX);
  });
  track.addEventListener('pointerleave', () => { if (!tlDrag) tlHideHover(); });
  track.addEventListener('pointerup', e => {
    if (tlDrag && !tlDrag.moved) {
      const r = track.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
      const { start, span } = tlView();
      tlDrag = null;
      tlHideHover();
      tlSeek(start + ratio * span);
      return;
    }
    tlDrag = null;
    tlHideHover();
  });

  /* 滚轮缩放：以光标所在时刻为锚点，刻度变细时色块按比例展开 */
  panel.addEventListener('wheel', e => {
    e.preventDefault();
    const r = track.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
    const { start, span } = tlView();
    const factor = Math.max(0.72, Math.min(1.35, Math.exp(Math.max(-160, Math.min(160, e.deltaY)) * 0.0022)));
    const nextSpan = Math.max(300, Math.min(TL_DAY, span * factor));
    const anchor = start + ratio * span;
    state.tlSpan = nextSpan;
    state.tlStart = Math.max(0, Math.min(TL_DAY - nextSpan, anchor - ratio * nextSpan));
    tlPaintCells();
  }, { passive: false });

  const zoom = document.getElementById('tlZoom');
  if (zoom) {
    zoom.addEventListener('click', e => {
      const b = e.target.closest('button[data-span]');
      if (!b) return;
      const span = Number(b.dataset.span);
      const center = state.replaySec;
      state.tlSpan = span;
      state.tlStart = Math.max(0, Math.min(TL_DAY - span, center - span / 2));
      tlPaintCells();
    });
  }
}

function alertsMainHtml() {
  // 只有「需要处理 / 需要关注」两档算告警；info（提示与记录）不计入
  const LEVELS = [
    { key: 'critical', label: '需要处理', tone: 'rose' },
    { key: 'warning', label: '需要关注', tone: 'amber' }
  ];
  const alertItems = (state.alerts || [])
    .slice()
    .sort((a, b) => b.created_ts_ms - a.created_ts_ms)
    .filter(a => LEVELS.some(l => l.key === a.level))
    .map(a => ({ ...mapAlert(a), refId: a.event_id && state.events.some(e => e.id === a.event_id) ? a.event_id : 'alert-' + a.id }));
  const pending = alertItems.filter(a => !a.read).length;
  const countOf = key => alertItems.filter(a => a.level === key).length;
  /* 分类必选：当前选中哪一类，下面的列表就只出这一类，读/未读只看这一类内部的计数 */
  const alertLevel = LEVELS.some(l => l.key === state.alertLevel) ? state.alertLevel : 'critical';
  const inLevel = alertItems.filter(a => a.level === alertLevel);
  const levelPending = inLevel.filter(a => !a.read).length;
  const alertFilter = state.alertFilter || 'all';
  const alertList = inLevel.filter(a => {
    if (alertFilter === 'pending') return !a.read;
    if (alertFilter === 'read') return a.read;
    return true;
  });
  const statusTabs = [
    ['all', '全部', inLevel.length],
    ['pending', '未读', levelPending],
    ['read', '已读', inLevel.length - levelPending]
  ];
  const levelTabs = LEVELS.map(l => ({ key: l.key, label: l.label, n: countOf(l.key), tone: l.tone }));
  const toneOf = lv => (LEVELS.find(l => l.key === lv) || {}).tone || 'rose';
  return `<div class="alert-summary"><strong class="num">${pending}</strong> 条未读告警 · 共 ${alertItems.length} 条告警</div>

    <section style="margin-top:18px">
      <div class="section-head"><div><h2>告警</h2></div>
        <button class="link-btn" data-action="mark-all">全部标为已读</button>
      </div>
      <div class="al-filter-row">
        <div class="seg">${levelTabs.map(l => `<button class="${alertLevel === l.key ? 'active' : ''}" data-action="alert-level" data-level="${l.key}"><i class="tab-dot ${l.tone}"></i>${l.label} ${l.n}</button>`).join('')}</div>
        <div class="seg al-seg-right">${statusTabs.map(([k, label, n]) => `<button class="${alertFilter === k ? 'active' : ''}" data-action="alert-filter" data-filter="${k}">${label} ${n}</button>`).join('')}</div>
      </div>
      ${alertList.length
        ? `<div class="al-list">${alertList.map(a => `<div class="al-row ${a.read ? 'is-read' : 'is-unread'}">
          <span class="al-dot ${toneOf(a.level)}"></span>
          <div class="al-title">${esc(a.title || '告警')}</div>
          <button class="al-detail" data-action="event-detail" data-id="${esc(a.refId)}">详情 ${I.arrow}</button>
        </div>`).join('')}</div>`
        : `<div class="empty">没有${alertLevel === 'critical' ? '需要处理' : '需要关注'}的告警${alertFilter === 'pending' ? '（未读）' : alertFilter === 'read' ? '（已读）' : ''}</div>`}
    </section>`;
}

function patchAlertsDom() {
  const box = document.getElementById('alertsMain');
  if (box) box.innerHTML = alertsMainHtml();
  renderNav();
}

renderers.alerts = () => `<div class="page">
    <div id="alertsMain">${alertsMainHtml()}</div>

    <section style="margin-top:24px">
      <div class="section-head"><div><h2>环境与盆重阈值</h2></div><button class="btn btn-primary btn-sm" data-action="save-thresholds">${I.check} 保存</button></div>
      ${thRow('temp_min', '温度下限', '', '°C', 5, 30)}
      ${thRow('temp_max', '温度上限', '', '°C', 20, 40)}
      ${thRow('humi_min', '湿度下限', '', '%', 10, 60)}
      ${thRow('humi_max', '湿度上限', '', '%', 50, 95)}
      ${thRow('food_low', '食盆低粮阈值', '', 'g', 0, 300)}
      ${thRow('water_low', '水盆低水阈值', '', 'g', 0, 500)}
    </section>

    <section style="margin-top:26px">
      <div class="section-head"><div><h3>其它</h3></div><button class="btn btn-primary btn-sm" data-action="save-thresholds">${I.check} 保存</button></div>
      ${thRow('offline', '设备离线判定', '', 's', 10, 300, 5)}
      ${thRow('retention', '录像保留天数', '', '天', 1, 30)}
      ${thRow('smoke', '烟雾报警阈值（MQ-2）', '', 'mV', 200, 5000, 50)}
    </section>

    <div id="roiSection">${roiSectionHtml()}</div>
  </div>`;

function roiSectionHtml() {
  return `<section class="card card-focus" style="margin-top:26px">
      <div class="section-head" style="margin-bottom:14px"><div><h3>区域配置</h3><div class="sub">当前摄像头：${esc(CAM.name || CAM.id || '未配置')} · 在预览图上标出食盆区、水盆区和禁入区域，保存后生效</div></div><button class="btn btn-ghost btn-sm" data-action="save-roi">${I.check} 保存区域</button></div>
      ${(state.cameras || []).length > 1 ? `<div class="tabs" style="margin-bottom:12px">${state.cameras.map(c => `<button class="${c.id === CAM.id ? 'active' : ''}" data-action="cam-select" data-id="${esc(c.id)}">${esc(c.name)}</button>`).join('')}</div>` : ''}
      <div class="roi-preview" id="roiPreview">
        ${sceneArt('living', 'cat_1', { pose: 'sit', cx: 330, cy: 186, cs: 1.05 })}
        ${[['feeder', '食盆区域'], ['water', '水盆区域']].map(([k, label]) => `<div class="roi-box" data-roi="${k}" style="left:${state.roi[k].x}%;top:${state.roi[k].y}%;width:${state.roi[k].w}%;height:${state.roi[k].h}%"><span class="roi-label">${label}</span>${roiHandlesHtml()}</div>`).join('')}
        ${(state.roi.forbid || []).map((b, idx) => `<div class="roi-box forbid" data-roi="forbid-${idx}" style="left:${b.x}%;top:${b.y}%;width:${b.w}%;height:${b.h}%"><span class="roi-label">禁区 ${idx + 1}</span>${roiHandlesHtml()}</div>`).join('')}
      </div>
      <div class="roi-readout" id="roiReadout">拖动框体移动，拖拽 8 个手柄缩放；完成后点击「保存区域」</div>
      <div class="section-head" style="margin-top:18px;margin-bottom:8px"><div><h3 style="font-size:14px">禁入区域</h3><div class="sub">猫进入这些区域会生成告警并记录事件</div></div><button class="link-btn" data-action="add-forbid">${I.plus} 添加禁区</button></div>
      ${(state.roi.forbid || []).map((b, idx) => `<div class="roi-forbid-row">
        <i class="roi-dot forbid"></i>
        <span>禁区 ${idx + 1}</span>
        <span class="faint" style="font-size:11.5px;margin-left:auto">在预览图上拖动/拉伸</span>
        <button class="link-btn" data-action="del-forbid" data-idx="${idx}" style="color:#C04C5D">删除</button>
      </div>`).join('') || '<div class="faint" style="font-size:11.5px">还没有禁区（可选）</div>'}
      <p class="faint" style="font-size:11.5px;margin:14px 0 0">食盆区、水盆区用来判断猫是否在进食或饮水；其余区域用于识别猫的位置和活动。可在监控页顶部切换已配置摄像头。</p>
    </section>`;
}

function patchRoiSectionDom() {
  patchDom('roiSection', roiSectionHtml());
  bindRoiDrag();
}

renderers.cats = () => {
  const c = CATS[state.selectedCat];
  if (!c) {
    return `<div class="page"><div class="section-head"><div><h2>猫档案</h2></div><button class="btn btn-primary btn-sm" data-action="add-cat">${I.plus} 添加一只猫</button></div>
      <div class="empty" style="padding:48px 0">还没有猫档案，点右上角添加一只猫</div></div>`;
  }
  const items = state.care[state.selectedCat] || [];
  return `<div class="page">
    <div class="section-head"><div><h2>猫档案</h2></div></div>
    <div class="cats-layout">
      <aside class="cat-side">
        <div class="cat-search">
          <input id="catSearch" type="text" placeholder="搜名字 / 品种 / 编号" value="${esc(state.catQuery || '')}" />
        </div>
        <div class="cat-list" id="catList">${catListHtml()}</div>
        <button class="btn btn-ghost btn-sm" data-action="add-cat">${I.plus} 添加一只猫</button>
      </aside>
      <div class="cat-stack" id="catStack">${catStackHtml(c, state.care[state.selectedCat] || [])}</div>
    </div>
  </div>`;
};

function catStackHtml(c, items) {
  return `<section class="card card-focus cat-card">
    <div class="cat-card-actions">
      <button class="link-btn" data-action="edit-cat" data-id="${c.id}">编辑档案</button>
      <button class="link-btn" data-action="upload-ref" data-id="${c.id}">上传参考图</button>
    </div>
    <div class="profile-hero">
      <span class="cat-avatar">${catAvatar(c.id)}</span>
      <div><div class="row wrap" style="gap:8px"><h2>${c.name}</h2></div><p class="muted" style="margin:4px 0 0;font-size:13px">${c.breed} · ${c.age} · ${c.gender} · ${c.weight == null ? '体重未记录' : c.weight + ' kg'}</p>${c.tag ? `<p class="muted" style="margin:4px 0 0;font-size:13px">${esc(c.tag)}</p>` : ''}</div>
    </div>
    <div style="margin-top:18px">
      ${(c.refPaths || []).length
        ? `<div class="section-head" style="margin-bottom:0"><div><h3>参考图</h3></div></div>
        <div class="ref-thumbs">${(c.refPaths || []).map((path, i) => {
            const url = state.refBlobs[path];
            const name = String(path).split('/').pop();
            const failed = !!state.refErrors[path];
            const placeholder = failed
              ? '<span class="faint" style="font-size:10px;text-align:center;line-height:1.3">加载失败</span>'
              : '<span class="faint" style="font-size:10px;text-align:center;line-height:1.3">加载中…</span>';
            return `<div class="ref-thumb-item" title="${esc(name)}">${url ? `<img src="${url}" alt="参考图 ${i + 1}" />` : placeholder}<button class="ref-del" data-action="del-ref" data-id="${c.id}" data-file="${esc(name)}" title="删除这张参考图" aria-label="删除参考图 ${i + 1}">×</button></div>`;
          }).join('')}</div>`
        : ''}
    </div>
  </section>

  <div class="care-bar">
    <div class="care-bar-head"><strong>档案待办</strong><span class="fold-hint">${items.filter(it => !it.done).length} 项待办${items.length ? ` · 共 ${items.length} 项` : ''}</span></div>
    ${items.length ? items.map(it => `<div class="care-item"><div><strong>${it.title}</strong><span>${it.date}</span></div><button class="check-btn ${it.done ? 'done' : ''}" data-action="care-toggle" data-id="${it.id}">${I.check}</button></div>`).join('') : '<div class="empty" style="padding:12px 0">没有待办</div>'}
  </div>`;
}

function envNoticeHtml() {
  if (isMockMode()) return '';
  const errs = [];
  if (state.sensorError) errs.push(state.sensorError);
  Object.entries(state.sensorErrors || {}).forEach(([nodeId, message]) => {
    if (message) errs.push(`${nodeId}：${message}`);
  });
  if (state.envWeightError) errs.push(`模拟称重：${state.envWeightError}`);
  if (!errs.length) return '';
  return `<div class="sensor-error-banner"><strong>数据加载失败</strong><span>${esc(errs.join('；'))}（保留上次有效数据，不是实时数据）</span><button class="btn btn-ghost btn-sm" data-action="sensor-refresh">重试</button></div>`;
}

function envKpisHtml() {
  const mock = isMockMode();
  const latest = envLatest();
  const weightLatest = envWeightLatest();
  const th = state.thresholds || THRESHOLDS;
  const pick = key => {
    const src = key === 'food_g' || key === 'water_g' ? weightLatest : latest;
    return src && src[key] != null ? src[key] : null;
  };
  const pending = !mock && !latest && !state.sensorUpdatedAt && !state.sensorError;
  const kpiList = [
    ['temp', '🌡️', ENV_METRICS.temp, pick('temp_c'), '°C', v => (+v).toFixed(1)],
    ['humi', '💧', ENV_METRICS.humi, pick('humidity'), '%', v => Math.round(v)],
    ['food', '🍚', ENV_METRICS.food, pick('food_g'), 'g', v => Math.round(v)],
    ['water', '🥣', ENV_METRICS.water, pick('water_g'), 'g', v => Math.round(v)],
    ['light', '☀️', ENV_METRICS.light, pick('illuminance'), 'lux', v => Math.round(v)]
  ];
  const kpiBadge = (key, v) => {
    if (v === null) {
      if (pending) return ['加载中', 'chip-gray'];
      if (!mock && (key === 'food' || key === 'water')) return ['模拟节点无数据', 'chip-gray'];
      return ['无读数', 'chip-gray'];
    }
    if (key === 'temp') return v > th.temp_max ? [`高于 ${th.temp_max} °C`, 'chip-rose'] : v < th.temp_min ? [`低于 ${th.temp_min} °C`, 'chip-blue'] : ['正常', 'chip-sage'];
    if (key === 'humi') return v > th.humi_max ? [`高于 ${th.humi_max} %`, 'chip-rose'] : v < th.humi_min ? [`低于 ${th.humi_min} %`, 'chip-blue'] : ['正常', 'chip-sage'];
    if (key === 'food') return v < th.food_low ? [`低于 ${th.food_low} g`, 'chip-amber'] : ['正常', 'chip-sage'];
    if (key === 'light') {
      const [lo, hi] = ENV_METRICS.light.band;
      return v < lo ? [`偏暗 &lt; ${lo} lux`, 'chip-blue'] : v > hi ? [`偏亮 &gt; ${hi} lux`, 'chip-amber'] : ['正常', 'chip-sage'];
    }
    return v < th.water_low ? [`低于 ${th.water_low} g`, 'chip-amber'] : ['正常', 'chip-sage'];
  };
  return kpiList.map(([key, ico, metric, val, unit, fmt]) => {
    const badge = kpiBadge(key, val);
    return `<article class="card env-kpi">
      <div class="k-head"><span class="k-name">${ico} ${metric.name}</span><span class="chip ${badge[1]}">${badge[0]}</span></div>
      <div class="k-val"><strong class="num">${val === null ? '—' : fmt(val)}</strong><small>${unit}</small></div>
      <div class="k-foot">${envGoodText(key)}</div>
    </article>`;
  }).join('');
}

/* 监控页「今天」右栏的食盆/水盆重量：与「环境与盆重」同口径同数据 */
function liveWeightKpisHtml() {
  const mock = isMockMode();
  const weightLatest = envWeightLatest();
  const th = state.thresholds || THRESHOLDS;
  const pending = !mock && !weightLatest && !state.sensorUpdatedAt && !state.envWeightError;
  const card = (key, ico, metric) => {
    const field = key === 'food' ? 'food_g' : 'water_g';
    const val = weightLatest && weightLatest[field] != null ? weightLatest[field] : null;
    let badge;
    if (val === null) badge = [pending ? '加载中' : '无读数', 'chip-gray'];
    else if (key === 'food') badge = val < th.food_low ? [`低于 ${th.food_low} g`, 'chip-amber'] : ['正常', 'chip-sage'];
    else badge = val < th.water_low ? [`低于 ${th.water_low} g`, 'chip-amber'] : ['正常', 'chip-sage'];
    return `<article class="env-kpi live-kpi">
      <div class="k-head"><span class="k-name">${ico} ${metric.name}</span><span class="chip ${badge[1]}">${badge[0]}</span></div>
      <div class="k-val"><strong class="num">${val === null ? '—' : Math.round(val)}</strong><small>g</small></div>
      <div class="k-foot">${envGoodText(key)}</div>
    </article>`;
  };
  return card('food', '🍚', ENV_METRICS.food) + card('water', '🥣', ENV_METRICS.water);
}

function updateLiveWeightDom() {
  if (state.page !== 'live') return;
  const box = document.getElementById('liveWeightKpis');
  if (box) box.innerHTML = liveWeightKpisHtml();
}

function updateEnvDom() {
  if (state.page !== 'env') return;
  const notice = document.getElementById('envSensorNotice');
  if (notice) notice.innerHTML = envNoticeHtml();
  const kpis = document.getElementById('envKpis');
  if (kpis) kpis.innerHTML = envKpisHtml();
  const updated = document.getElementById('envUpdatedAt');
  if (updated) updated.textContent = sensorUpdatedLabel();
  const refreshBtn = document.getElementById('envRefreshBtn');
  if (refreshBtn) {
    refreshBtn.disabled = state.sensorRefreshing;
    refreshBtn.textContent = state.sensorRefreshing ? '刷新中…' : '立即刷新';
  }
}

renderers.env = () => {
  const mock = isMockMode();
  return `<div class="page">
    <div class="section-head">
      <div>
        <h2>环境与盆重</h2>
        ${mock ? '<div class="sub">离线演示模式，显示内置样例数据。</div>' : ''}
      </div>
      <div class="row" style="gap:10px">
        <span class="faint" id="envUpdatedAt" style="font-size:11.5px">${sensorUpdatedLabel()}</span>
        ${mock ? '' : `<button class="btn btn-ghost btn-sm" data-action="manage-sensors">传感器管理</button><button class="btn btn-primary btn-sm" id="envRefreshBtn" data-action="sensor-refresh" ${state.sensorRefreshing ? 'disabled' : ''}>${state.sensorRefreshing ? '刷新中…' : '立即刷新'}</button>`}
      </div>
    </div>
    <div id="envSensorNotice">${envNoticeHtml()}</div>
    <div id="envKpis" class="env-kpis">${envKpisHtml()}</div>
    ${sensorHistoryHtml()}
  </div>`;
};

function deviceActLabel(d) {
  return d.kind === 'pet_feeder' && state.limits[d.id] ? `手动出粮 ${state.limits[d.id].per} g` : d.action;
}

function deviceFormModal(dev) {
  const editing = !!dev;
  const d = dev || null;
  const opts = [
    ['ac', '空调'], ['fan', '风扇'], ['humidifier', '加湿器'], ['dehumidifier', '除湿机'],
    ['pet_feeder', '智能出粮器'], ['water_fountain', '智能饮水机']
  ];
  openModal(`<h3>${editing ? '编辑设备' : '添加设备'}</h3>
    ${editing
      ? `<div class="field"><label>设备 ID</label><input value="${esc(d.id)}" disabled /></div>`
      : `<div class="field"><label>设备 ID（可选，留空自动生成）</label><input id="newDevId" placeholder="例如：feeder_01" /></div>`}
    <div class="field"><label>设备类型</label><select id="newDevType" ${editing ? 'disabled' : ''}>${opts.map(o => `<option value="${o[0]}" ${d && d.kind === o[0] ? 'selected' : ''}>${o[1]}</option>`).join('')}</select></div>
    <div class="field"><label>名称</label><input id="newDevName" value="${esc(d ? d.name : '')}" placeholder="例如：卧室风扇" /></div>
    <div class="field"><label>位置</label><input id="newDevRoom" value="${esc(d ? (d.room || '') : '')}" placeholder="例如：卧室" /></div>
    <div class="row" style="gap:10px;align-items:flex-start">
      <div class="field" style="flex:1;min-width:0"><label>品牌（可选）</label><input id="newDevBrand" value="${esc(d ? (d.brand || '') : '')}" placeholder="例如：Demo" /></div>
      <div class="field" style="flex:1;min-width:0"><label>型号（可选）</label><input id="newDevModel" value="${esc(d ? (d.model || '') : '')}" placeholder="例如：AC-01" /></div>
    </div>
    <p class="field-hint">新设备默认为离线；设备使用该 ID 上报状态后会自动在线，授权后才能下发控制。</p>
    <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="save-device" data-edit="${editing ? '1' : '0'}" data-id="${esc(d ? d.id : '')}">${editing ? '保存' : '加入清单'}</button></div>`);
}

function deviceRowHtml(d) {
  return `<div class="device-row ${d.online ? '' : 'off'}" data-device-id="${esc(d.id)}">
    <span class="device-ico">${d.icon}</span>
    <div class="device-info">
      <div class="row" style="gap:8px">
        <strong>${d.name}</strong>
        <span class="chip ${d.online ? 'chip-sage' : 'chip-rose'}" data-device-online>${d.online ? '在线' : '离线'}</span>
        <span class="chip ${d.authorized ? 'chip-blue' : 'chip-gray'}" data-device-auth>${d.authorized ? '已授权控制' : '未授权'}</span>
      </div>
      <span data-device-meta>${d.meta}</span>
      <span class="faint" style="font-size:11px">ID：${esc(d.id)}</span>
    </div>
    <button class="link-btn" data-action="edit-device" data-id="${esc(d.id)}">编辑</button>
    ${state.limits[d.id] ? `<button class="link-btn" data-action="limits" data-id="${d.id}">操作限制</button>` : ''}
    <button class="btn btn-soft btn-sm" data-action="device-act" data-id="${d.id}" ${(!d.authorized || !d.online) ? 'style="color:var(--ink-3)"' : ''}>${deviceActLabel(d)}</button>
    <button class="switch ${d.authorized ? 'on' : ''}" data-action="auth-toggle" data-id="${d.id}" aria-label="授权 ${d.name}"></button>
    <button class="del-device" data-action="del-device" data-id="${d.id}" aria-label="移除 ${d.name}" title="移除设备">✕</button>
  </div>`;
}

function deviceRosterHtml() {
  return state.devices.map(deviceRowHtml).join('') || '<div class="empty">还没有接入设备，点右上角添加</div>';
}

function patchDeviceRow(d) {
  if (!d || state.page !== 'devices') return;
  const row = [...document.querySelectorAll('#deviceRoster .device-row')].find(r => r.dataset.deviceId === d.id);
  if (!row) return;
  row.classList.toggle('off', !d.online);
  const online = row.querySelector('[data-device-online]');
  if (online) {
    online.textContent = d.online ? '在线' : '离线';
    online.className = `chip ${d.online ? 'chip-sage' : 'chip-rose'}`;
  }
  const auth = row.querySelector('[data-device-auth]');
  if (auth) {
    auth.textContent = d.authorized ? '已授权控制' : '未授权';
    auth.className = `chip ${d.authorized ? 'chip-blue' : 'chip-gray'}`;
  }
  const meta = row.querySelector('[data-device-meta]');
  if (meta) meta.textContent = d.meta;
  const act = row.querySelector('[data-action="device-act"]');
  if (act) {
    act.textContent = deviceActLabel(d);
    act.style.color = (!d.authorized || !d.online) ? 'var(--ink-3)' : '';
  }
  const sw = row.querySelector('[data-action="auth-toggle"]');
  if (sw) {
    sw.classList.toggle('on', !!d.authorized);
    sw.setAttribute('aria-label', `授权 ${d.name}`);
  }
}

function setDeviceRowBusy(id, busy) {
  if (state.page !== 'devices') return;
  const rows = document.querySelectorAll('#deviceRoster .device-row');
  for (const row of rows) {
    if (row.dataset.deviceId !== id) continue;
    row.querySelectorAll('[data-action="auth-toggle"], [data-action="device-act"]').forEach(btn => { btn.disabled = !!busy; });
    return;
  }
}

function patchHomeStatusDom() {
  if (state.page === 'home') patchDom('homeStatus', homeStatusHtml());
}

function patchDeviceStatusSummary() {
  SYSTEM.device.ok = state.devices.length ? state.devices.some(d => d.online) : null;
  SYSTEM.device.detail = state.devices.length
    ? `${state.devices.filter(d => d.online).length}/${state.devices.length} 台在线`
    : '未接入设备';
  patchHomeStatusDom();
}

function rulesFoldHtml() {
  return fold('rules', '自动规则', `${state.rules.length ? state.rules.filter(r => r.on).length + ' 条启用' : '暂无规则'}`, (state.rules.length ? state.rules.map(r => {
    const a = ruleAct(r);
    return `<div class="switch-row" data-rule-id="${esc(r.id)}">
      <div><strong>${ruleCond(r)}</strong><span>${a.act} · ${a.need}</span></div>
      <div class="row" style="gap:10px;flex:0 0 auto"><button class="link-btn" data-action="edit-rule" data-id="${r.id}">编辑</button>
      <button class="switch ${r.on ? 'on' : ''}" data-action="rule-toggle" data-id="${r.id}" aria-label="${ruleCond(r)}"></button></div>
    </div>`;
  }).join('') : '<div class="empty" style="padding:12px 0">还没有自动规则</div>'), `<button class="link-btn" data-action="add-rule">＋ 新增规则</button>`);
}

function commandsFoldHtml() {
  return fold('cmds', '指令记录', `${state.commands.length} 条 · 三态`, `${state.commands.length ? state.commands.map(c => `<div class="cmd-row">
      <span class="cmd-t num">${c.time}</span>
      <span class="cmd-say">${esc(c.say)}</span>
      <span class="cmd-note faint">${c.note}</span>
      <span class="cmd-state ${c.state}">${CMD_LABEL[c.state]}</span>
    </div>`).join('') : '<div class="empty" style="padding:12px 0">还没有下发过指令</div>'}`);
}

function patchRulesDom() {
  patchDom('rulesFold', rulesFoldHtml());
  bindFolds();
}

function setRuleRowBusy(id, busy) {
  if (state.page !== 'devices') return;
  const row = document.querySelector(`#rulesFold .switch-row[data-rule-id="${String(id).replace(/"/g, '\\"')}"]`);
  if (row) row.querySelectorAll('button').forEach(btn => { btn.disabled = !!busy; });
}

function patchCommandsDom() {
  patchDom('cmdsFold', commandsFoldHtml());
  bindFolds();
}

function patchDevicesDom() {
  patchDom('deviceRoster', deviceRosterHtml());
  patchRulesDom();
  patchCommandsDom();
}

renderers.devices = () => `<div class="page">
  <div class="section-head lv-fold"><div><h2>设备与授权</h2></div>
    <div class="row" style="gap:10px"><button class="btn btn-primary btn-sm" data-action="add-device">${I.plus} 添加设备</button></div></div>
  <div class="device-list" id="deviceRoster">${deviceRosterHtml()}</div>

  <div style="margin-top:26px">
    <div id="rulesFold">${rulesFoldHtml()}</div>
    <div id="cmdsFold">${commandsFoldHtml()}</div>
  </div>
</div>`;

/* 阈值输入行：事件与告警页使用，读 state.thresholds */
const thRow = (key, title, desc, unit, min, max, step = 1) => `<div class="th-row">
    <div><strong>${title}</strong>${desc ? `<span>${desc}</span>` : ''}</div>
    <div class="th-inline"><input class="num-input th-input" data-key="${key}" type="number" min="${min}" max="${max}" step="${step}" value="${state.thresholds[key]}" /><span class="faint" style="font-size:11.5px">${unit}</span></div>
  </div>`;


/* ---------- 时间格式化 ---------- */
const fmtTs = ms => {
  if (!ms) return '—';
  const d = new Date(ms);
  return `${d.getFullYear()}/${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

/* ================= 后端数据接入：页面上的猫、事件、告警、设备都来自后端 API（同源代理） ================= */

function loginInfo() {
  try {
    const raw = localStorage.getItem('pw_login') || sessionStorage.getItem('pw_login');
    return JSON.parse(raw || 'null');
  } catch (e) { return null; }
}
function authToken() {
  const info = loginInfo();
  if (info && info.token) return info.token;
  return localStorage.getItem('pw_token') || sessionStorage.getItem('pw_token') || '';
}
function handleUnauthorized() {
  try {
    localStorage.removeItem('pw_mock');
    sessionStorage.removeItem('pw_mock');
  } catch (e) { /* 忽略 */ }
  if (window.__pwLogoutHook) {
    window.__pwLogoutHook();
    return true;
  }
  return false;
}
async function apiGet(path, options = {}) {
  if (isMockMode()) throw new Error('MOCK 离线演示模式只读');
  let res;
  try {
    res = await fetch(API_BASE + path, {
      headers: { Authorization: 'Bearer ' + authToken() },
      signal: options.signal
    });
  } catch (err) {
    if (err?.name === 'AbortError') throw err;
    throw new Error('网络异常，无法连接后端服务', { cause: err });
  }
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  if (res.status === 401) {
    handleUnauthorized();
    throw new Error('登录已失效，请重新登录');
  }
  if (!res.ok) {
    const detail = data && (data.detail || data.message);
    const msg = typeof detail === 'string' ? detail : (detail ? JSON.stringify(detail) : 'HTTP ' + res.status);
    const error = new Error(msg);
    error.status = res.status;
    throw error;
  }
  return data;
}
/* 写接口：真实发到后端，失败把后端 detail 抛出来给 toast 显示 */
async function apiSend(method, path, body) {
  if (isMockMode()) throw new Error('离线演示模式只读，请启动后端服务后再保存');
  const res = await fetch(API_BASE + path, {
    method,
    headers: { Authorization: 'Bearer ' + authToken(), 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  if (res.status === 401) {
    handleUnauthorized();
    throw new Error('登录已失效，请重新登录');
  }
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  if (!res.ok) {
    const d = data && (data.detail || data.message);
    throw new Error(typeof d === 'string' ? d : (d ? JSON.stringify(d) : 'HTTP ' + res.status));
  }
  return data;
}
function apiErr(e) {
  toast('后端拒绝了这次操作：' + (e && e.message ? e.message : '未知错误'), '⚠️');
}

const CAT_PALETTE = [
  { color: '#F0A35E', body: '#F0A35E', ear: '#F6C0B6', muzzle: '#FFF6EA', stripe: '#D9833F', eye: '#4E3C2B' },
  { color: '#B9BEC6', body: '#B9BEC6', ear: '#F2C3C6', muzzle: '#F8F6F2', stripe: '#96A0AD', eye: '#C98A3E' },
  { color: '#F7F1E6', body: '#FAF3E8', ear: '#F4BFBA', muzzle: '#FFFFFF', stripe: '#E79A55', eye: '#6F9B6E' },
  { color: '#D6C3A8', body: '#E3D3BB', ear: '#F0C9C2', muzzle: '#FFFDF8', stripe: '#B99A72', eye: '#4E3C2B' }
];
const EV_LABEL = {
  suspected_eating: '进食事件',
  suspected_drinking: '饮水事件',
  anomaly_temp_high: '室内温度过高',
  anomaly_temp_low: '室内温度过低',
  anomaly_humidity_high: '室内湿度过高',
  anomaly_humidity_low: '室内湿度过低',
  anomaly_bowl_tipped: '疑似水盆倾倒',
  anomaly_food_low: '食盆余量偏低',
  anomaly_water_low: '水盆余量偏低',
  anomaly_no_activity: '长时间未检测到活动',
  anomaly_activity_drop: '活动量明显下降',
  anomaly_camera_offline: '摄像头离线',
  anomaly_device_offline: '设备离线',
  anomaly_control_failed: '智能设备控制失败',
  anomaly_cat_conflict: '疑似猫冲突',
  anomaly_leak: '漏水异常',
  anomaly_smoke: '烟雾异常',
  zone_intrusion: '进入禁区',
  prolonged_stay: '疑似被困',
  abnormal_activity: '异常剧烈活动',
  cat_conflict: '疑似猫冲突'
};
const FEEDER_GRAMS_PER_PORTION = 15;
const feedGrams = portions => Math.round(Number(portions || 0) * FEEDER_GRAMS_PER_PORTION * 10) / 10;
const gramsToPortions = grams => Number(grams) / FEEDER_GRAMS_PER_PORTION;
const DEV_UI = {
  pet_feeder: { icon: '🍚', action: '手动出粮 15 g' },
  water_fountain: { icon: '💧', action: '切换流动模式' },
  ac: { icon: '❄️', action: '开启制冷 26 °C' },
  fan: { icon: '🌀', action: '开启 1 档' },
  humidifier: { icon: '💦', action: '切到低档' },
  dehumidifier: { icon: '🌫️', action: '开启除湿' }
};
/* 设备清单固定排列：客厅空调 → 客厅风扇 → 加湿器 → 智能出粮器 → 智能饮水机，其余类型排最后 */
const DEV_ORDER = ['ac', 'fan', 'humidifier', 'pet_feeder', 'water_fountain'];
const devRank = kind => {
  const i = DEV_ORDER.indexOf(kind);
  return i === -1 ? DEV_ORDER.length : i;
};
const sortDevices = list => (list || []).slice().sort((a, b) => devRank(a.kind) - devRank(b.kind));
const RULE_METRIC = { temp_c: 'temp', temp: 'temp', humidity: 'humi', humi: 'humi', food_g: 'food', food: 'food', water_g: 'water', water: 'water' };
const RULE_DEVICE_ACT = { ac: 'ac_cool', fan: 'fan1', humidifier: 'humi_low', dehumidifier: 'dehumi' };
/* 写接口要用的反向映射：界面 kind → 契约 metric / 默认设备 / 动作命令 */
const RULE_DEVICE = { temp: 'ac', humi: 'humidifier', food: 'pet_feeder', water: 'water_fountain' };
const RULE_CMD = { ac_cool: 'turn_on', ac_heat: 'turn_on', ac_dry: 'turn_on', fan1: 'turn_on', humi_low: 'turn_on', dehumi: 'turn_on', notice: 'notify' };
const SETTINGS_MAP = {
  temp_min: 'temp_min_c', temp_max: 'temp_max_c', humi_min: 'humidity_min', humi_max: 'humidity_max',
  food_low: 'food_low_g', water_low: 'water_low_g', offline: 'offline_threshold_s',
  retention: 'recording_retention_days', smoke: 'smoke_mv_threshold'
};
const CMD_ACTION = {
  feed: '手动出粮', power_on: '开启', power_off: '关闭', turn_on: '开启', turn_off: '关闭',
  set_temp: '设置温度', set_speed: '设置档位', set_mode: '切换模式'
};

let CAT_ALIAS = { cat_a: 'cat_1', cat_b: 'cat_2', cat_c: 'cat_3' };

function tsParts(ms) {
  const d = new Date(ms);
  return {
    date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`,
    time: `${pad(d.getHours())}:${pad(d.getMinutes())}`,
    sec: d.getHours() * 3600 + d.getMinutes() * 60 + d.getSeconds()
  };
}
function mapCat(catId) {
  if (!catId || catId === 'unknown') return null;
  if (CATS[catId]) return catId;
  return CAT_ALIAS[catId] || null;
}

function catDisplayName(catKey) {
  const cat = catKey ? CATS[catKey] : null;
  return cat && cat.name ? cat.name : null;
}

function applyCats(list) {
  const old = Object.assign({}, CATS);
  Object.keys(CATS).forEach(k => { delete CATS[k]; });
  list.forEach((c, i) => {
    const id = 'cat_' + (i + 1);
    CAT_ALIAS['cat_' + String.fromCharCode(97 + i)] = id;
    const pal = CAT_PALETTE[i % CAT_PALETTE.length];
    const prev = old[id] || {};
    const refPaths = Array.isArray(c.reference_images) ? c.reference_images : [];
    CATS[id] = Object.assign({}, pal, {
      id,
      rawId: String(c.id),
      code: 'cat_' + c.id,
      name: c.name,
      rawBreed: c.breed || '',
      rawAge: c.age,
      breed: c.breed || '品种未记录',
      age: c.age ? c.age + ' 岁' : '年龄未记录',
      gender: c.gender || prev.gender || '未记录',
      weight: c.weight_kg,
      refPaths,
      refs: refPaths.length,
      tag: c.tag || prev.tag || '',
      status: prev.status || '',
      mood: prev.mood || '',
      food: prev.food || '', water: prev.water || '',
      like: prev.like || '', fear: prev.fear || '',
      notes: refPaths.length + ' 张参考图（后端 records）'
    });
  });
  if (!CATS[state.selectedCat]) state.selectedCat = Object.keys(CATS)[0] || 'cat_1';
  buildCare(list);
}

/* 档案待办：只按后端字段生成，勾选状态由后端 /api/care 持久化 */
function buildCare(list) {
  const done = state.careDone || {};
  const care = {};
  Object.keys(CATS).forEach(id => {
    const c = CATS[id];
    const base = `cat${c.rawId}`;
    const items = [];
    if (!c.refs) {
      items.push({ id: `${base}-ref0`, title: '还没有参考图', date: '0 张', done: false });
    } else if (c.refs < 3) {
      items.push({ id: `${base}-ref`, title: '可补充参考图', date: `当前 ${c.refs} 张`, done: false });
    }
    if (c.weight == null) {
      items.push({ id: `${base}-w`, title: '还没记录体重', date: '档案里还没有体重记录', done: false });
    }
    care[id] = items.map(it => ({ ...it, done: !!done[it.id] }));
  });
  state.care = care;
}

function mapEvent(ev, alertByEvent) {
  const p = tsParts(ev.start_ts_ms);
  const cat = mapCat(ev.cat_id);
  const catLabel = catDisplayName(cat);
  const type = ev.category === 'eating' ? '进食' : ev.category === 'drinking' ? '饮水' : '异常';
  const label = EV_LABEL[ev.event_type] || (type === '异常' ? '异常事件' : type + '事件');
  const w = ev.weight_change_g;
  const meta = ev.meta || {};
  const durS = meta.duration_s ? meta.duration_s : null;
  const startMs = Number(ev.start_ts_ms);
  const rawEndMs = Number(ev.end_ts_ms);
  const endMs = Number.isFinite(startMs)
    ? (Number.isFinite(rawEndMs) && rawEndMs > startMs ? rawEndMs : (durS ? startMs + Number(durS) * 1000 : startMs))
    : null;
  const zone = meta.zone === 'water' ? '水盆' : meta.zone === 'forbidden' ? '禁区' : '食盆';
  const shared = !!meta.shared;
  const weight = (w === null || w === undefined) ? '—' : `${w < 0 ? '−' : '+'}${Math.abs(w).toFixed(1)} g`;
  const desc = type === '异常'
    ? `${label}（${ev.event_type}），读数与画面同时记录，标注为疑似，需人工确认`
    : `${zone}重量 ${weight}${durS ? `，持续 ${Math.floor(durS / 60)} 分 ${durS % 60} 秒` : ''}${shared ? '；多猫共用容器，仅记录整体重量变化' : ''}`;
  const alert = alertByEvent ? alertByEvent.get(ev.id) : null;
  return {
    id: ev.id, date: p.date, time: p.time, sec: p.sec, type,
    startMs: Number.isFinite(startMs) ? startMs : null,
    endMs,
    durationS: durS,
    cameraId: ev.camera_id || null,
    title: type === '异常' ? label : `${label} · ${catLabel || '猫 · 身份不确定'}`,
    cat,
    catName: catLabel,
    identity: ev.identity === 'confirmed' ? '确定' : ev.identity === 'uncertain' ? '不确定' : '不适用',
    conf: ev.confidence, weight,
    shared,
    trackIds: Array.isArray(meta.track_ids) ? meta.track_ids : [],
    tag: type === '异常' ? '画面事件' : null,
    desc,
    read: alert ? !!alert.read : true,
    alertId: alert ? alert.id : null,
    source: 'event',
    clip: ev.clip_path ? String(ev.clip_path).split('/').pop() : null,
    clipPath: ev.clip_path || null,
    dur: durS ? `${Math.floor(durS / 60)}:${pad(durS % 60)}` : null
  };
}

function mapAlert(a) {
  const p = tsParts(a.created_ts_ms);
  return {
    id: 'alert-' + a.id, alertId: a.id, eventId: a.event_id || null, source: 'alert',
    date: p.date, time: p.time, sec: p.sec, type: '异常',
    title: a.title, cat: null, identity: '不适用', conf: 1, weight: '—',
    tag: a.level === 'critical' ? '严重告警' : '系统告警', level: a.level,
    desc: a.message, read: !!a.read, clip: null, dur: null
  };
}

function mapDevice(d) {
  const ui = DEV_UI[d.device_type] || { icon: '🔌', action: '下发控制' };
  const st = d.state || {};
  const kv = [];
  if (st.power) kv.push('电源' + (st.power === 'on' ? '开' : '关'));
  if (st.target_temp_c !== undefined && st.target_temp_c !== null) kv.push('目标 ' + st.target_temp_c + ' °C');
  if (st.last_feed_portions !== undefined && st.last_feed_portions !== null) kv.push('上次出粮 ' + feedGrams(st.last_feed_portions) + ' g');
  const isPetDevice = d.device_type === 'pet_feeder' || d.device_type === 'water_fountain';
  const on = st.power === 'on';
  return {
    id: d.id, name: d.name, icon: ui.icon, room: d.room || '位置未标注',
    online: !!d.online, authorized: !!d.authorized, on,
    kind: d.device_type,
    meta: kv.length ? kv.join(' · ') : (d.online ? '已连接，暂无状态上报' : '离线，等待设备重新上报'),
    action: isPetDevice ? ui.action : on ? '关闭' : ui.action,
    brand: d.brand || '',
    model: d.model || ''
  };
}

function mapRule(r, devices) {
  const cond = r.condition || {};
  const kind = RULE_METRIC[cond.metric] || 'temp';
  const dev = devices.find(d => d.id === r.device_id);
  let act = dev ? (RULE_DEVICE_ACT[dev.kind] || 'notice') : 'notice';
  /* 空调制热/制冷/除湿下发的是同一条 turn_on 指令，回读时按描述里的动作文案还原 */
  if (dev && dev.kind === 'ac') {
    if (/制热/.test(r.description || '')) act = 'ac_heat';
    else if (/除湿/.test(r.description || '')) act = 'ac_dry';
  }
  const op = cond.operator === '<' || cond.operator === '<=' ? '<' : '>';
  return {
    id: String(r.id), devId: r.device_id, kind, op, val: cond.value, act, on: !!r.enabled,
    desc: r.description, device: dev ? dev.name : r.device_id
  };
}

/* 指令记录：读每台设备的 /commands 合并（写指令后也用它刷新） */
function buildCommands(cmdLists) {
  const cmds = [];
  cmdLists.forEach(arr => (arr || []).forEach(c => {
    const dev = state.devices.find(d => d.id === c.device_id);
    const p = tsParts(c.issued_ts_ms);
    const rawPortions = c.params ? Number(c.params.portions) : NaN;
    const portions = c.command === 'feed' && Number.isFinite(rawPortions) && rawPortions > 0
      ? ` ${feedGrams(rawPortions)} g`
      : (c.params && c.params.portions ? ` ${c.params.portions} 份` : '');
    const msg = c.message || '';
    let note = msg;
    if (/command applied/i.test(msg)) {
      const cost = c.acked_ts_ms ? ((c.acked_ts_ms - c.issued_ts_ms) / 1000).toFixed(1) : null;
      note = cost ? `设备已回执 · ${cost} s` : '设备已回执';
    } else if (/operation limit exceeded/i.test(msg)) {
      note = '超过每日操作上限，未执行';
    } else if (/single feed limit|single water limit/i.test(msg)) {
      note = '超过单次上限，未执行';
    } else if (!msg) {
      note = c.status === 'pending' ? '已送达，等待回执' : '无回执信息';
    }
    const failedByLimit = c.status === 'failed' && /limit/i.test(msg);
    const devName = dev ? dev.name : c.device_id;
    const action = (CMD_ACTION[c.command] || c.command) + portions;
    /* 整行读成一句话：「客厅空调已关闭」/「客厅风扇开启 1 档」 */
    const say = /^关闭/.test(action) ? `${devName}已关闭` : `${devName}${action}`;
    cmds.push({
      ts: c.issued_ts_ms,
      date: p.date,
      time: p.time,
      dev: devName,
      action,
      say,
      state: c.status === 'success' ? 'ok' : failedByLimit ? 'reject' : c.status === 'rejected' ? 'reject' : c.status === 'failed' ? 'fail' : 'wait',
      note
    });
  }));
  cmds.sort((a, b) => b.ts - a.ts);
  return cmds.slice(0, 20);
}
async function loadCommands() {
  if (!state.devices.length) { state.commands = []; return; }
  const lists = await Promise.all(
    state.devices.map(d => apiGet('/api/devices/' + d.id + '/commands').catch(() => []))
  );
  const cmds = buildCommands(lists);
  if (cmds.length) state.commands = cmds;
  else state.commands = [];
}
async function reloadCommands() { await loadCommands(); }

/* 操作限制：GET /api/devices/{id}/limits，今日已执行次数按今天的指令数算 */
async function loadLimits() {
  const targets = state.devices.filter(d => d.kind === 'pet_feeder' || d.kind === 'water_fountain');
  await Promise.all(targets.map(async d => {
    try {
      const out = await apiGet('/api/devices/' + d.id + '/limits');
      const isFeeder = d.kind === 'pet_feeder';
      const prev = state.limits[d.id] || {};
      const rawLimit = out.single_feed_limit != null ? out.single_feed_limit : null;
      const fallbackPer = prev.per != null ? prev.per : (isFeeder ? 15 : 100);
      state.limits[d.id] = {
        daily: out.daily_operation_limit != null ? out.daily_operation_limit : (prev.daily != null ? prev.daily : 3),
        per: rawLimit != null ? (isFeeder ? feedGrams(rawLimit) : rawLimit) : fallbackPer,
        used: out.used_today ?? prev.used ?? 0,
        unit: isFeeder ? 'g' : 'mL',
        opts: isFeeder ? [5, 10, 15] : [50, 100, 150]
      };
    } catch (e) { /* 没有限制记录就不显示入口 */ }
  }));
}

/* 自动规则：GET /api/auto-rules 单独拉一次（增删改后刷新） */
async function loadRules() {
  try {
    const rules = await apiGet('/api/auto-rules');
    state.rules = (rules || []).map(r => mapRule(r, state.devices));
  } catch (e) { state.rules = []; }
}

/* 猫档案：增删改后重新拉 /api/cats，保持与后端一致 */
async function reloadCats() {
  try {
    const list = await apiGet('/api/cats');
    if (Array.isArray(list)) applyCats(list);
  } catch (e) { /* 拉不到就保留当前显示 */ }
}

/* 参考图文件需要带 token 读取：拉成 blob 后转成本地 URL 给 <img> 显示 */
async function loadRefImages() {
  if (isMockMode()) return;
  let loaded = 0;
  for (const c of Object.values(CATS)) {
    for (const path of c.refPaths || []) {
      if (state.refBlobs[path]) continue;
      const filename = String(path).split('/').pop();
      try {
        const res = await fetch(API_BASE + '/api/cats/' + encodeURIComponent(c.rawId || c.code.replace('cat_', '')) + '/reference-images/' + encodeURIComponent(filename), {
          headers: { Authorization: 'Bearer ' + authToken() }
        });
        if (!res.ok) { state.refErrors[path] = true; continue; }
        const blob = await res.blob();
        state.refBlobs[path] = URL.createObjectURL(blob);
        delete state.refErrors[path];
        loaded += 1;
      } catch (e) { state.refErrors[path] = true; }
    }
  }
  if ((loaded || Object.keys(state.refErrors).length) && state.page === 'cats') renderPage();
}

function applyCamera(cam) {
  if (!cam) return;
  CAM.id = cam.id;
  CAM.name = cam.name;
  CAM.online = cam.status === 'online';
  CAM.rtsp = cam.rtsp_url || '—';
  CAM.hls = cam.hls_url || '—';
  CAM.lastFrame = cam.last_seen_ts_ms ? tsParts(cam.last_seen_ts_ms).time : '—';
  CAM.offlineSince = cam.last_seen_ts_ms ? tsParts(cam.last_seen_ts_ms).time : '—';
  state.camOnline = CAM.online;
  state.camId = cam.id;
  state.liveError = '';
  /* 换摄像头后旧缓冲失效，避免拿上一路摄像头的框去画 */
  detBuf = [];
}

let backendLoaded = false;

/* 离线演示：只有登录页明确进入 Mock 模式才走这里，展示内置样例数据，写操作只读 */
function loadMockData() {
  const now = Date.now();
  applyCats(MOCK.cats || []);
  state.alerts = (MOCK.alerts || []).map(a => ({ ...a }));
  const alertByEvent = new Map(state.alerts.filter(a => a.event_id).map(a => [a.event_id, a]));
  const list = (MOCK.events || []).map(ev => mapEvent(ev, alertByEvent)).concat(state.alerts.filter(a => !a.event_id).map(mapAlert));
  list.sort((a, b) => a.sec - b.sec);
  state.events = list;
  state.devices = sortDevices((MOCK.devices || []).map(mapDevice));
  state.rules = (MOCK.autoRules || []).map(r => mapRule(r, state.devices));
  state.commands = buildCommands([MOCK.commands || []]);
  state.latest = MOCK.latestTelemetry || null;
  state.telemetry = Array.isArray(MOCK.telemetrySeries) ? MOCK.telemetrySeries : [];
  state.envSeries = [];
  state.envWeightSeries = [];
  state.envWeightLatest = null;
  state.envWeightError = '';
  state.envWeightSeriesError = '';
  state.envSeriesRange = '';
  state.envSeriesLoading = false;
  state.envSeriesError = '';
  state.recordings = Array.isArray(MOCK.recordings) ? MOCK.recordings : [];
  state.activities = [];
  state.sensors = [];
  state.cameras = MOCK.cameras || [];
  const chosen = state.cameras.find(c => c.status === 'online') || state.cameras[0];
  if (chosen) applyCamera(chosen);
  CAM.count = state.cameras.length;
  state.thresholds = Object.assign({}, THRESHOLDS);
  state.retentionDays = 7;
  state.roi = JSON.parse(JSON.stringify(ROI));
  state.me = { id: 0, username: '离线演示', role: 'demo', created_ts_ms: now };
  state.health = { status: 'ok', service: 'PurrWatch Mock', version: 'demo' };
  state.backendAt = now;
  SYSTEM.camera.ok = state.cameras.some(c => c.status === 'online');
  SYSTEM.camera.detail = `${state.cameras.filter(c => c.status === 'online').length}/${state.cameras.length} 路在线（Mock）`;
  SYSTEM.sensor.ok = true;
  SYSTEM.sensor.detail = 'Mock 遥测数据';
  SYSTEM.device.ok = state.devices.some(d => d.online);
  SYSTEM.device.detail = `${state.devices.filter(d => d.online).length}/${state.devices.length} 台在线（Mock）`;
  backendLoaded = true;
  markDataState('MOCK 离线演示模式：当前显示内置样例数据；所有写操作需要启动后端后才会保存。');
  renderPage();
}

async function loadRecordings() {
  if (!authToken() || isMockMode()) return state.recordings;
  const list = await apiGet('/api/recordings');
  if (Array.isArray(list)) state.recordings = list;
  return state.recordings;
}

let backendSeq = 0;
let eventsSeq = 0;
let devicesSeq = 0;
let eventsRefreshTimer = null;
let devicesRefreshTimer = null;

function applyEventsAndAlerts(events, alerts) {
  state.alerts = Array.isArray(alerts) ? alerts : [];
  const rows = Array.isArray(events) ? events : [];
  const alertByEvent = new Map(state.alerts.filter(a => a.event_id).map(a => [a.event_id, a]));
  const eventIds = new Set(rows.map(ev => ev.id));
  const list = rows.map(ev => mapEvent(ev, alertByEvent))
    .concat(state.alerts.filter(a => !a.event_id || !eventIds.has(a.event_id)).map(mapAlert));
  list.sort((a, b) => a.sec - b.sec);
  state.events = list;
  if (!list.some(e => e.id === state.selectedEvent)) {
    const firstAbn = list.filter(e => e.type === '异常').slice(-1)[0];
    state.selectedEvent = (firstAbn || list[list.length - 1] || {}).id || null;
  }
}

function syncEventViews() {
  renderNav();
  if (state.page === 'home') patchDom('homeFeedList', homeFeedHtml());
  else if (state.page === 'alerts') patchAlertsDom();
  else if (state.page === 'live') {
    if (state.liveTab === 'replay') refreshReplayEventsDom();
    else patchDom('liveAiFeed', liveFeedHtml());
  }
}

async function refreshEventsAndAlerts() {
  if (!authToken() || isMockMode()) return;
  const seq = ++eventsSeq;
  try {
    const [events, alerts] = await Promise.all([apiGet('/api/events?limit=200'), apiGet('/api/alerts')]);
    if (seq !== eventsSeq) return;
    applyEventsAndAlerts(events, alerts);
    syncEventViews();
  } catch (e) { /* 保留上次有效数据 */ }
}

function queueEventsRefresh() {
  clearTimeout(eventsRefreshTimer);
  eventsRefreshTimer = setTimeout(() => {
    eventsRefreshTimer = null;
    refreshEventsAndAlerts();
  }, 900);
}

async function refreshDevicesAndCommands() {
  if (!authToken() || isMockMode()) return;
  const seq = ++devicesSeq;
  try {
    const [devices, rules] = await Promise.all([apiGet('/api/devices'), apiGet('/api/auto-rules')]);
    if (seq !== devicesSeq) return;
    state.devices = sortDevices((Array.isArray(devices) ? devices : []).map(mapDevice));
    state.rules = (Array.isArray(rules) ? rules : []).map(r => mapRule(r, state.devices));
    const feeder = state.devices.find(d => d.kind === 'pet_feeder');
    if (feeder) state.limits[feeder.id] = state.limits[feeder.id] || { daily: 3, per: 15, used: 0, unit: 'g', opts: [5, 10, 15] };
    await loadLimits();
    await loadCommands();
    if (seq !== devicesSeq) return;
    patchDeviceStatusSummary();
    if (state.page === 'devices') patchDevicesDom();
  } catch (e) { /* 保留上次有效数据 */ }
}

function queueDevicesRefresh() {
  clearTimeout(devicesRefreshTimer);
  devicesRefreshTimer = setTimeout(() => {
    devicesRefreshTimer = null;
    refreshDevicesAndCommands();
  }, 300);
}

function applyCameraState(data) {
  if (!data || !data.camera_id || isMockMode()) return;
  const cam = (state.cameras || []).find(c => c.id === data.camera_id);
  if (!cam) return;
  const prevOnline = CAM.online;
  cam.status = data.status || (data.online ? 'online' : 'offline');
  if (data.last_seen_ts_ms !== undefined && data.last_seen_ts_ms !== null) cam.last_seen_ts_ms = data.last_seen_ts_ms;
  const online = cam.status === 'online';
  if (cam.id === CAM.id) {
    CAM.online = online;
    state.camOnline = online;
    CAM.lastFrame = cam.last_seen_ts_ms ? tsParts(cam.last_seen_ts_ms).time : '—';
    CAM.offlineSince = CAM.lastFrame;
  }
  const onCount = (state.cameras || []).filter(c => c.status === 'online').length;
  SYSTEM.camera.ok = state.cameras.length ? onCount > 0 : null;
  SYSTEM.camera.detail = state.cameras.length ? `${onCount}/${state.cameras.length} 路在线` : '未配置摄像头';
  patchHomeStatusDom();
  if (prevOnline !== online && state.page === 'live' && state.liveTab !== 'replay') renderPage();
}

function applyDeviceState(data) {
  if (!data || !data.device_id || isMockMode()) return;
  const d = state.devices.find(x => x.id === data.device_id);
  if (!d) return;
  if (typeof data.online === 'boolean') d.online = data.online;
  if (data.state && typeof data.state === 'object') {
    const st = data.state;
    d.on = st.power === 'on';
    const kv = [];
    if (st.power) kv.push('电源' + (st.power === 'on' ? '开' : '关'));
    if (st.target_temp_c !== undefined && st.target_temp_c !== null) kv.push('目标 ' + st.target_temp_c + ' °C');
    if (st.last_feed_portions !== undefined && st.last_feed_portions !== null) kv.push('上次出粮 ' + st.last_feed_portions + ' 份');
    d.meta = kv.length ? kv.join(' · ') : (d.online ? '已连接，暂无状态上报' : '离线，等待设备重新上报');
  }
  const ui = DEV_UI[d.kind] || { action: '下发控制' };
  const isPetDevice = d.kind === 'pet_feeder' || d.kind === 'water_fountain';
  d.action = isPetDevice ? ui.action : d.on ? '关闭' : ui.action;
  patchDeviceRow(d);
  patchDeviceStatusSummary();
}

async function loadBackend() {
  if (!authToken()) return;
  if (isMockMode()) {
    loadMockData();
    return;
  }
  const seq = ++backendSeq;
  try {
    const res = await Promise.all([
      apiGet('/api/cats'),
      apiGet('/api/events?limit=200'),
      apiGet('/api/alerts'),
      apiGet('/api/devices'),
      apiGet('/api/auto-rules'),
      apiGet('/api/settings'),
      apiGet('/api/telemetry/latest').catch(() => null),
      apiGet('/api/cameras').catch(() => []),
      apiGet('/api/recordings').catch(() => []),
      apiGet('/api/telemetry/series?hours=720').catch(() => []),
      apiGet('/api/sensor-nodes').catch(() => []),
      apiGet('/api/activity/records?limit=500').catch(() => []),
      apiGet('/api/care').catch(() => ({})),
      fetch(API_BASE + '/health').then(r => r.ok ? r.json() : null).catch(() => null)
    ]);
    const [cats, events, alerts, devices, rules, settings, latest, cameras, recordings, series, sensors, activities, careDone, health] = res;
    if (seq !== backendSeq) return;

    apiGet('/api/auth/me').then(me => { syncStoredUser(me); paintUserChrome(); }).catch(() => { state.me = null; });

    state.careDone = careDone && typeof careDone === 'object' && !Array.isArray(careDone) ? careDone : {};
    if (Array.isArray(cats)) applyCats(cats);

    applyEventsAndAlerts(events, alerts);

    state.devices = sortDevices((Array.isArray(devices) ? devices : []).map(mapDevice));
    state.rules = (Array.isArray(rules) ? rules : []).map(r => mapRule(r, state.devices));
    const feeder = state.devices.find(d => d.kind === 'pet_feeder');
    if (feeder) state.limits[feeder.id] = state.limits[feeder.id] || { daily: 3, per: 15, used: 0, unit: 'g', opts: [5, 10, 15] };
    await loadLimits();

    // 指令记录：把每台设备的指令按时间倒序合并
    await loadCommands();
    if (seq !== backendSeq) return;

    Object.keys(SETTINGS_MAP).forEach(k => {
      const v = settings[SETTINGS_MAP[k]];
      if (v !== undefined && v !== null) state.thresholds[k] = v;
    });
    if (state.thresholds.retention) state.retentionDays = Math.max(1, Math.round(state.thresholds.retention));

    state.latest = latest || null;
    if (latest) ENV_METRICS.__ts = latest.ts_ms;
    state.telemetry = Array.isArray(series) ? series : [];
    state.recordings = Array.isArray(recordings) ? recordings : [];
    state.activities = Array.isArray(activities) ? activities : [];
    state.sensors = Array.isArray(sensors) ? sensors : [];
    state.health = health;
    state.backendAt = Date.now();

    /* 系统健康：只填后端真查得到的项 */
    if (Array.isArray(cameras)) {
      state.cameras = cameras;
      const on = cameras.filter(c => c.status === 'online');
      const chosen = cameras.find(c => c.id === state.camId) || on[0] || cameras[0];
      if (chosen) applyCamera(chosen);
      CAM.count = cameras.length;
      SYSTEM.camera.ok = cameras.length ? on.length > 0 : null;
      SYSTEM.camera.detail = cameras.length ? `${on.length}/${cameras.length} 路在线` : '未配置摄像头';
    }
    SYSTEM.sensor.ok = state.sensors.length ? state.sensors.some(s => s.online) : null;
    SYSTEM.sensor.detail = state.sensors.length
      ? `${state.sensors.filter(s => s.online).length}/${state.sensors.length} 个节点在线`
      : '未配置传感器节点';
    SYSTEM.device.ok = state.devices.length ? state.devices.some(d => d.online) : null;
    SYSTEM.device.detail = state.devices.length
      ? `${state.devices.filter(d => d.online).length}/${state.devices.length} 台在线`
      : '未接入设备';

    /* ROI 按当前摄像头隔离读取：先重置默认值，再覆盖后端已存配置 */
    await loadRoiForCurrentCamera();
    if (seq !== backendSeq) return;

    backendLoaded = true;
    markDataState('');
    renderPage();
    loadRefImages();
  } catch (err) {
    if (seq !== backendSeq) return;
    backendLoaded = false;
    /* 后端没连上时清空演示数据，页面给空态，不拿假数据糊上 */
    state.events = [];
    state.alerts = [];
    state.devices = [];
    state.rules = [];
    state.commands = [];
    state.telemetry = [];
    state.envSeries = [];
    state.envWeightSeries = [];
    state.envWeightLatest = null;
    state.envWeightError = '';
    state.envWeightSeriesError = '';
    state.envSeriesRange = '';
    state.envSeriesError = '';
    state.recordings = [];
    state.cameras = [];
    Object.keys(CATS).forEach(k => delete CATS[k]);
    Object.keys(SYSTEM).forEach(k => { SYSTEM[k].ok = null; SYSTEM[k].detail = '后端不可用'; });
    markDataState('数据加载失败：' + (err.message || '后端数据加载失败'));
    renderPage();
  }
}

function markDataState(msg) {
  const el = document.getElementById('pwDataNote');
  if (!el) return;
  if (msg) {
    el.innerHTML = `<span>${esc(msg)}</span><button class="link-btn" data-action="reload-backend" style="margin-left:12px">重新加载</button>`;
    el.hidden = false;
  } else {
    el.hidden = true;
  }
}

/* ---------- 渲染主流程 ---------- */
const defaultAvatarSrc = () => 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(catAvatar('cat_1'));
const userAvatarSrc = () => (state.me && state.me.avatar_data_url) || defaultAvatarSrc();
const userDisplayName = () => (state.me && (state.me.display_name || state.me.username)) || 'demo';

function syncStoredUser(user) {
  if (!user) return;
  state.me = user;
  for (const store of [localStorage, sessionStorage]) {
    if (store.getItem('pw_user') !== null) {
      try { store.setItem('pw_user', JSON.stringify(user)); } catch (e) { /* 写不进不影响当前页面 */ }
    }
  }
}

function paintUserChrome() {
  const src = userAvatarSrc();
  ['#topAvatar', '#sideAvatar', '#menuAvatar'].forEach(sel => {
    const el = $(sel);
    if (el) el.src = src;
  });
  const name = userDisplayName();
  ['#sideUserName', '#menuName', '#pwUser'].forEach(sel => {
    const el = $(sel);
    if (el) el.textContent = name;
  });
}

function renderNav() {
  const pending = unreadCount();
  $('#navList').innerHTML = NAV.map(n => `<button class="nav-item ${state.page === n.id ? 'active' : ''}" data-action="nav" data-page="${n.id}" title="${n.label}">
    ${I[n.icon] || I.gear}
    <span>${n.label}</span>
    ${n.id === 'alerts' && pending ? `<span class="nav-count">${pending}</span>` : ''}
  </button>`).join('');
  $('#bellBadge').textContent = pending;
  $('#bellBadge').hidden = !pending;
  paintUserChrome();
  const headerTime = $('#camTimecode');
  if (!headerTime) return;
}

function renderPage() {
  syncToday();
  /* 401 跳转登录页时外壳可能已卸载，异步请求收尾不得再操作旧 DOM */
  const pageTitleEl = $('#pageTitle');
  const pageAreaEl = $('#pageArea');
  if (!pageTitleEl || !pageAreaEl) return;
  const nav = NAV.find(n => n.id === state.page) || NAV[0];
  pageTitleEl.textContent = nav.title;
  try {
    pageAreaEl.innerHTML = renderers[state.page]();
  } catch (err) {
    /* 单个页面渲染失败不拖垮整个外壳：外壳照常渲染，内容区给出错误信息 */
    pageAreaEl.innerHTML = `<div class="page"><div class="err-bar"><strong>页面渲染出错</strong><span>${esc(err.message)}</span></div></div>`;
    console.error('[console] render ' + state.page, err);
  }
  renderNav();
  bindChartHover();
  bindRoiDrag();
  bindFolds();
  if (state.page === 'env') renderEnvChart();
  else if (envChart) {
    envChart.dispose();
    envChart = null;
  }
  if (state.page === 'env') renderSensorChart();
  else if (sensorChart) {
    sensorChart.dispose();
    sensorChart = null;
  }
  if (state.page === 'live') {
    if (state.liveTab === 'replay') {
      if (liveHls) { liveHls.destroy(); liveHls = null; }
    } else {
      setupLive();
      startTrackingPoll();
    }
  } else if (liveHls) {
    liveHls.destroy();
    liveHls = null;
  }
  if (state.page === 'live' && state.liveTab === 'replay') {
    syncReplayVideo();
    startReplayTick();
    bindReplayTimeline();
  }
}

function bindChartHover() {
  const wrap = $('.chart-wrap');
  if (!wrap) return;
  const tip = $('.chart-tooltip', wrap);
  wrap.querySelectorAll('.chart-hit').forEach(hit => {
    hit.addEventListener('mouseenter', () => {
      const x = +hit.dataset.x, y = +hit.dataset.y;
      tip.hidden = false;
      tip.textContent = `${hit.dataset.label} · ${hit.dataset.val}${ENV_METRICS[state.envMetric].unit}`;
      tip.style.left = `${x / 860 * 100}%`;
      tip.style.top = `${y / 280 * 100}%`;
    });
    hit.addEventListener('mouseleave', () => { tip.hidden = true; });
  });
}

/* ---------- 交互分发 ---------- */
function findEvent(id) {
  const real = state.events.find(e => e.id === id);
  if (real) return real;
  /* 演示历史事件不在 state.events 里，也要能被点开/跳转 */
  if (DEMO_HISTORY_ON) {
    for (const d of Object.keys(DEMO_HISTORY)) {
      const hit = DEMO_HISTORY[d].events.find(e => e.id === id);
      if (hit) return hit;
    }
  }
  return null;
}

/* ---------- 摄像头 / 传感器节点配置 ---------- */
function cameraFormModal(cam) {
  const editing = !!cam;
  const v = cam || {};
  openModal(`<h3>${editing ? '编辑摄像头' : '添加摄像头'}</h3>
    <div class="field"><label>摄像头 ID（字母/数字/下划线/横线）</label><input id="camId" value="${esc(v.id || '')}" ${editing ? 'disabled' : ''} placeholder="留空自动生成" /></div>
    <div class="field"><label>名称（必填）</label><input id="camName" value="${esc(v.name || '')}" placeholder="例如：宿舍摄像头" /></div>
    <div class="field"><label>位置</label><input id="camLocation" value="${esc(v.location || '')}" placeholder="例如：宿舍" /></div>
    <div class="field"><label>RTSP 地址（可选）</label><input id="camRtsp" value="${esc(v.rtsp_url || '')}" placeholder="例如：rtsp://192.168.1.64:554/Streaming/Channels/101" /></div>
    <div class="field"><label>HLS 播放地址（用于网页直播）</label><input id="camHls" value="${esc(v.hls_url || '')}" placeholder="例如：http://127.0.0.1:8888/cam_bowls/index.m3u8" /></div>
    <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="save-camera" data-edit="${editing ? '1' : '0'}" data-id="${esc(v.id || '')}">保存</button></div>`);
}

function sensorFormModal(node) {
  const editing = !!node;
  const v = node || {};
  openModal(`<h3>${editing ? '编辑传感器节点' : '添加传感器节点'}</h3><p class="modal-sub">节点 ID 需以 env- / pir- / smoke- 开头并与设备保持一致（如 env-01、smoke-02）；创建后不可修改。</p>
    <div class="field"><label>节点 ID（env-* / pir-* / smoke-*）</label><input id="sensorNodeId" value="${esc(v.node_id || '')}" ${editing ? 'disabled' : ''} placeholder="例如：env-02" /></div>
    <div class="field"><label>名称</label><input id="sensorName" value="${esc(v.name || '')}" placeholder="例如：环境监测节点" /></div>
    <div class="field"><label>位置</label><input id="sensorLocation" value="${esc(v.location || '')}" placeholder="例如：客厅" /></div>
    <p class="field-hint">节点创建后初始为离线，设备开始上报数据后会自动在线。称重模拟节点由系统预置，不在这里新增。</p>
    <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="save-sensor" data-edit="${editing ? '1' : '0'}" data-id="${esc(v.node_id || '')}">保存</button></div>`);
}

const actions = {
  nav: el => {
    state.page = el.dataset.page;
    location.hash = state.page;
    if (window.innerWidth <= 900) $('#sidebar')?.classList.remove('open');
    window.scrollTo({ top: 0, behavior: 'instant' });
    renderPage();
    if (state.page === 'env') {
      ensureEnvData();
      if (!isMockMode() && !sensorSeriesReady()) loadSensorSeries();
    }
    /* 监控页右栏也展示食盆/水盆重量，进入该页时同样拉取一次 */
    if (state.page === 'live' && state.liveTab !== 'replay') ensureEnvData();
  },
  'toggle-home-feed': () => {
    state.homeFeedOpen = !state.homeFeedOpen;
    renderPage();
  },
  'live-tab': async el => {
    state.liveTab = el.dataset.tab === 'replay' ? 'replay' : 'today';
    if (state.liveTab === 'replay') {
      await loadRecordings().catch(() => {});
      snapReplayToEvent();
    } else {
      state.replaySkipSnap = false;
      ensureEnvData();
    }
    renderPage();
  },
  'sensor-refresh': async () => {
    if (isMockMode()) return;
    state.sensorRefreshing = true;
    updateSensorDom();
    if (state.page !== 'env') renderPage();
    const pollTask = sensorPoller ? sensorPoller.refresh() : loadSensors({ manual: true });
    const tasks = [pollTask, loadSensorSeries()];
    if (state.page === 'env') tasks.push(loadEnvSeries());
    try {
      await Promise.all(tasks);
    } finally {
      state.sensorRefreshing = false;
      updateSensorDom();
    }
  },
  'cam-select': async el => {
    const cam = (state.cameras || []).find(c => c.id === el.dataset.id);
    if (!cam) return;
    applyCamera(cam);
    state.liveError = '';
    resetRoi();
    await loadRoiForCurrentCamera();
    if (state.page === 'alerts') patchRoiSectionDom();
    else renderPage();
  },
  'manage-cameras': () => {
    if (isMockMode()) { toast('离线演示模式只读，不能管理摄像头', '📷'); return; }
    const cams = state.cameras || [];
    openModal(`<h3>摄像头管理</h3>
      <div class="device-list">${cams.length ? cams.map(c => `<div class="device-row">
        <span class="device-ico">📷</span>
        <div class="device-info"><div class="row" style="gap:8px"><strong>${esc(c.name)}</strong><span class="chip ${c.status === 'online' ? 'chip-sage' : 'chip-rose'}">${c.status === 'online' ? '在线' : '离线'}</span></div></div>
        <div class="row" style="gap:16px">
          <button class="link-btn" data-action="camera-form" data-id="${esc(c.id)}">编辑</button>
          <button class="link-btn" data-action="del-camera" data-id="${esc(c.id)}">删除</button>
        </div>
      </div>`).join('') : '<div class="empty" style="padding:20px 0">还没有摄像头，点下方添加</div>'}</div>
      <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">关闭</button><button class="btn btn-primary" data-action="camera-form">＋ 添加摄像头</button></div>`);
  },
  'del-camera': el => {
    const cam = (state.cameras || []).find(c => c.id === el.dataset.id);
    if (!cam) return;
    openModal(`<h3>删除摄像头「${esc(cam.name)}」</h3><p class="modal-sub">这条摄像头配置会从当前账号移除，监控页不再显示它。</p>
      <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">先留着</button><button class="btn btn-primary" data-action="confirm-del-camera" data-id="${esc(cam.id)}" style="background:#C04C5D">确认删除</button></div>`);
  },
  'confirm-del-camera': async el => {
    const id = el.dataset.id;
    const cam = (state.cameras || []).find(c => c.id === id);
    try {
      await apiSend('DELETE', '/api/cameras/' + encodeURIComponent(id));
      await loadBackend();
      closeModal();
      renderPage();
      toast(`已删除摄像头「${cam ? cam.name : id}」`, '🗑️');
    } catch (e) { apiErr(e); }
  },
  'camera-form': el => {
    if (isMockMode()) { toast('离线演示模式只读，不能修改摄像头', '📷'); return; }
    const id = el.dataset.id || '';
    const cam = id ? (state.cameras || []).find(c => c.id === id) : null;
    if (id && !cam) { toast('摄像头已不存在，请刷新后重试', '📷'); return; }
    cameraFormModal(cam);
  },
  'save-camera': async el => {
    const editing = el.dataset.edit === '1';
    const name = ($('#camName')?.value || '').trim();
    const id = editing ? (el.dataset.id || '') : ($('#camId')?.value || '').trim();
    if (!name) { toast('请填写摄像头名称', '📷'); return; }
    const payload = {
      name,
      location: ($('#camLocation')?.value || '').trim() || null,
      rtsp_url: ($('#camRtsp')?.value || '').trim() || null,
      hls_url: ($('#camHls')?.value || '').trim() || null
    };
    try {
      let saved;
      if (editing) {
        saved = await apiSend('PATCH', '/api/cameras/' + encodeURIComponent(id), payload);
      } else {
        if (id) payload.id = id;
        saved = await apiSend('POST', '/api/cameras', payload);
      }
      if (saved && saved.id) state.camId = saved.id;
      await loadBackend();
      closeModal();
      renderPage();
      toast(editing ? `摄像头「${name}」已更新` : `摄像头「${name}」已添加`, '📷');
    } catch (e) { apiErr(e); }
  },
  'manage-sensors': () => {
    if (isMockMode()) { toast('离线演示模式只读，不能管理传感器节点', '📡'); return; }
    const nodes = state.sensors || [];
    openModal(`<h3>传感器节点管理</h3>
      <div class="device-list">${nodes.length ? nodes.map(n => `<div class="device-row">
        <span class="device-ico">📡</span>
        <div class="device-info"><div class="row" style="gap:8px"><strong>${esc(n.name || n.node_id)}</strong><span class="chip ${n.online ? 'chip-sage' : 'chip-gray'}">${n.online ? '在线' : '离线'}</span></div><span>${n.location ? esc(n.location) : ''}</span></div>
        <button class="link-btn" data-action="sensor-form" data-id="${esc(n.node_id)}">编辑</button>
      </div>`).join('') : '<div class="empty" style="padding:20px 0">还没有传感器节点，点下方添加</div>'}</div>
      <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">关闭</button><button class="btn btn-primary" data-action="sensor-form">＋ 添加节点</button></div>`);
  },
  'sensor-form': el => {
    if (isMockMode()) { toast('离线演示模式只读，不能修改传感器节点', '📡'); return; }
    const id = el.dataset.id || '';
    const node = id ? (state.sensors || []).find(n => n.node_id === id) : null;
    if (id && !node) { toast('传感器节点已不存在，请刷新后重试', '📡'); return; }
    sensorFormModal(node);
  },
  'save-sensor': async el => {
    const editing = el.dataset.edit === '1';
    const nodeId = editing ? (el.dataset.id || '') : ($('#sensorNodeId')?.value || '').trim();
    if (!editing && !isSupportedSensorNodeId(nodeId)) { toast('节点 ID 必须以 env- / pir- / smoke- 开头，例如 env-02', '📡'); return; }
    if (!/^[A-Za-z0-9_-]+$/.test(nodeId)) { toast('节点 ID 只能包含字母、数字、下划线、横线', '📡'); return; }
    const payload = {
      name: ($('#sensorName')?.value || '').trim() || null,
      location: ($('#sensorLocation')?.value || '').trim() || null
    };
    try {
      let saved;
      if (editing) {
        saved = await apiSend('PATCH', '/api/sensor-nodes/' + encodeURIComponent(nodeId), payload);
      } else {
        saved = await apiSend('POST', '/api/sensor-nodes', { node_id: nodeId, ...payload });
      }
      if (!editing && saved && saved.node_id) state.sensorSelected = saved.node_id;
      await loadBackend();
      if (state.page === 'env' && !isMockMode()) {
        ensureEnvData();
        loadSensorSeries();
      }
      closeModal();
      renderPage();
      toast(editing ? `节点「${nodeId}」已更新` : `节点「${nodeId}」已添加，等待遥测上线`, '📡');
    } catch (e) { apiErr(e); }
  },
  'replay-cam': el => {
    state.replayCam = el.dataset.id;
    state.selectedEvent = null;
    renderPage();
  },
  'seg-jump': el => {
    state.replaySec = Number(el.dataset.from) || 0;
    state.selectedEvent = null;
    state.replayPlaying = true;
    state.replayAutoPlay = true;
    state.replaySkipSnap = true;
    renderPage();
  },
  'refresh-recordings': async el => {
    if (isMockMode()) { toast('离线演示模式不读取实时录像', '🎞️'); return; }
    setControlBusy(el, true, '刷新中…');
    try {
      await apiSend('POST', '/api/recordings/scan');
      await loadRecordings();
      snapReplayToEvent();
      renderPage();
      const count = availableSegments(state.replayDate, state.replayCam).length;
      toast(`录像列表已刷新，${dayLabel(state.replayDate)} 可用 ${count} 段`, '🎞️');
    } catch (e) { setControlBusy(el, false); apiErr(e); }
  },
  'jump-nearest-segment': () => {
    const seg = nearestAvailableSegment(state.replayDate, state.replaySec, state.replayCam);
    if (!seg) { toast('这一天还没有可用录像，请先启动录制并刷新录像', '🎞️'); return; }
    state.replaySec = seg.from;
    state.selectedEvent = null;
    state.replayPlaying = true;
    state.replayAutoPlay = true;
    state.replaySkipSnap = true;
    renderPage();
  },
  'reload-backend': async () => {
    if (isMockMode()) { loadMockData(); return; }
    await loadBackend();
    if (state.page === 'env') ensureEnvData();
    if (backendLoaded) toast('已重新连接后端并刷新数据', '🔄');
  },
  /* 所有“看回放”入口统一落到 监控 → 回放 标签（含今天） */
  'go-replay': async el => {
    await loadRecordings().catch(() => {});
    state.page = 'live';
    state.liveTab = 'replay';
    const ev = el && el.dataset && el.dataset.id ? findEvent(el.dataset.id) : null;
    if (ev) {
      const d = ev.date || TODAY;
      state.replayDate = d;
      state.replayAutoPlay = true;
      state.replayPlaying = true;
      state.replayType = '全部';
      state.replaySkipSnap = true;
      const covering = availableSegments(d, 'all').find(s => ev.sec >= s.from && ev.sec < s.to);
      if (covering) {
        state.selectedEvent = ev.id;
        state.replaySec = ev.sec;
      } else {
        const near = nearestAvailableSegment(d, ev.sec, 'all');
        if (near) {
          state.selectedEvent = null;
          state.replaySec = near.from;
          toast('该事件时刻没有录像文件，已跳到最近可用分段', '🎞️');
        } else {
          state.selectedEvent = ev.id;
          state.replaySec = ev.sec;
          toast('这一天还没有可用录像，请先启动录制并刷新录像', '🎞️');
        }
      }
    } else {
      state.replayDate = TODAY;
      state.replaySec = 12 * 3600;
      state.selectedEvent = null;
      state.replayShowAll = false;
      state.replaySkipSnap = false;
      snapReplayToEvent();
    }
    location.hash = 'live';
    window.scrollTo({ top: 0, behavior: 'instant' });
    renderPage();
  },
  'open-event': async el => {
    closeModal();
    const e = findEvent(el.dataset.id);
    if (!e) return;
    await loadRecordings().catch(() => {});
    const d = e.date || TODAY;
    state.replayCam = 'all';
    state.replayAutoPlay = true;
    state.replayPlaying = true;
    state.replayType = '全部';
    state.page = 'live';
    state.liveTab = 'replay';
    state.replayDate = d;
    state.replaySkipSnap = true;
    const covering = availableSegments(d, 'all').find(s => e.sec >= s.from && e.sec < s.to);
    if (covering) {
      state.selectedEvent = e.id;
      state.replaySec = e.sec;
    } else {
      const near = nearestAvailableSegment(d, e.sec, 'all');
      if (near) {
        state.selectedEvent = null;
        state.replaySec = near.from;
        toast('该事件时刻没有录像文件，已跳到最近可用分段', '🎞️');
      } else {
        state.selectedEvent = e.id;
        state.replaySec = e.sec;
        toast('该事件所在日期没有可用录像，请先启动录制并刷新录像', '🎞️');
      }
    }
    location.hash = 'live';
    window.scrollTo({ top: 0, behavior: 'instant' });
    renderPage();
  },
  'event-detail': el => {
    const e = findEvent(el.dataset.id); if (!e) return;
    if (e.source === 'alert') {
      openModal(`<div class="modal-head"><h3>${esc(e.title || e.type)}</h3><button class="icon-btn" data-action="close-modal" aria-label="关闭">✕</button></div>
        <div class="modal-sub num">${e.time}${e.read ? '' : ' · 未读'}</div>
        <div class="detail-list">
          <div><span>告警级别</span><strong>${e.level === 'critical' ? '严重' : e.level === 'warning' ? '需关注' : '提示'}</strong></div>
          <div><span>告警内容</span><strong>${esc(e.desc || '')}</strong></div>
          <div><span>关联事件</span><strong>${e.eventId ? esc(e.eventId) : '无关联事件（仅告警）'}</strong></div>
        </div>
        <div class="modal-actions">
          <button class="btn btn-ghost" data-action="close-modal">关闭</button>
          ${!e.read ? `<button class="btn btn-ghost" data-action="alert-read" data-id="${e.id}">标为已读</button>` : ''}
          ${e.eventId ? `<button class="btn btn-primary" data-action="open-event" data-id="${esc(e.eventId)}">查看回放</button>` : ''}
        </div>`);
      return;
    }
    const sharedText = e.shared ? '仅记录整体重量变化（多猫共用容器，不分别分摊）' : '';
    openModal(`<div class="modal-head"><h3>${esc(e.title || e.type)}</h3><button class="icon-btn" data-action="close-modal" aria-label="关闭">✕</button></div>
      <div class="modal-sub num">${e.time} · ${e.type}${e.read ? '' : ' · 未读'}${e.cameraId ? ' · ' + esc(e.cameraId) : ''}</div>
      <div class="detail-list">
        <div><span>疑似对象</span><strong>${e.cat ? esc(catDisplayName(e.cat) || '猫') : '猫 · 身份不确定'}${e.shared ? ' · 共用容器' : ''}</strong></div>
        <div><span>重量变化</span><strong class="num">${e.weight}</strong></div>
        <div><span>置信度</span><strong class="num">${Math.round(e.conf * 100)}%${e.identity === '不确定' ? ' · 身份不确定' : ''}</strong></div>
${sharedText ? `<div><span>归因说明</span><strong>${sharedText}${e.trackIds.length ? ' · 跟踪 ID ' + e.trackIds.join(' / ') : ''}</strong></div>` : ''}
        <div><span>事件片段</span><strong>${esc(e.clip || '无')}</strong></div>
      </div>
      ${e.desc && e.type !== '异常' ? `<p class="detail-desc">${esc(e.desc)}</p>` : ''}
      <div class="modal-actions">
        <button class="btn btn-ghost" data-action="close-modal">关闭</button>
        ${e.clip && e.clipPath ? `<button class="btn btn-ghost" data-action="event-clip" data-id="${e.id}">播放事件片段</button>` : ''}
        ${e.alertId && !e.read ? `<button class="btn btn-ghost" data-action="alert-read" data-id="${e.id}">标为已读</button>` : ''}
        <button class="btn btn-primary" data-action="open-event" data-id="${e.id}">查看回放</button>
      </div>`);
  },
'event-clip': async el => {
    const e = findEvent(el.dataset.id);
    if (!e) return;
    if (isMockMode()) { toast('离线演示模式没有真实片段文件，请启动后端与录像服务', '🎞️'); return; }
    try {
      const info = await apiGet('/api/events/' + encodeURIComponent(e.id) + '/clip');
      if (!info || !info.available || !info.clip_url) {
        openModal(`<div class="modal-head"><h3>事件片段</h3><button class="icon-btn" data-action="close-modal" aria-label="关闭">✕</button></div>
          <p class="detail-desc">${esc(e.clip || '该事件没有关联片段')}：${info && info.message ? esc(info.message) : '片段文件尚未生成或不存在'}。可在回放页查看对应时间段的普通录像。</p>
          <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">关闭</button><button class="btn btn-primary" data-action="open-event" data-id="${esc(e.id)}">查看回放</button></div>`);
        return;
      }
      openModal(`<div class="modal-head"><h3>事件片段 · ${esc(e.title || e.type)}</h3><button class="icon-btn" data-action="close-modal" aria-label="关闭">✕</button></div>
        <div class="modal-sub num">${e.time} · ${esc(e.clip)}</div>
        <video class="clip-video" src="${withToken(info.clip_url)}" controls autoplay playsinline style="width:100%;border-radius:10px;background:#0E1B2A;margin:10px 0"></video>
        <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">关闭</button><button class="btn btn-primary" data-action="open-event" data-id="${esc(e.id)}">看整段回放</button></div>`);
    } catch (err) {
      apiErr(err);
    }
  },
  'replay-type': el => { state.replayType = el.dataset.type; state.replayShowAll = false; patchReplayMarksDom(); },
  'toggle-events': () => { state.replayShowAll = !state.replayShowAll; patchReplayMarksDom(); },
  'day-step': async el => {
    const next = shiftDate(state.replayDate, +el.dataset.step);
    const min = shiftDate(TODAY, -(state.retentionDays - 1));
    const max = replayMaxDate();
    if (next > max) { toast('今天之后还没有录像', '📅'); return; }
    if (next < min) { toast(`只保留最近 ${state.retentionDays} 天，可在「事件与告警」里调大`, '📅'); return; }
    await loadRecordings().catch(() => {});
    state.replayDate = next;
    state.replaySec = 12 * 3600;
    state.selectedEvent = null;
    state.replayShowAll = false;
    state.replaySkipSnap = false;
    snapReplayToEvent();
    renderPage();
  },
  'day-set': async el => {
    const d = el.dataset.date;
    const min = shiftDate(TODAY, -(state.retentionDays - 1));
    if (d > TODAY) { toast('今天之后还没有录像', '📅'); return; }
    if (d < min) { toast(`这天已超出保留范围（当前保留 ${state.retentionDays} 天），可在「事件与告警」调大`, '📅'); return; }
    await loadRecordings().catch(() => {});
    state.replayDate = d; state.replaySec = 12 * 3600; state.selectedEvent = null; state.replayShowAll = false; state.replaySkipSnap = false;
    snapReplayToEvent();
    renderPage();
  },
  'replay-toggle': () => {
    const v = document.getElementById('replayVideo');
    if (v) {
      if (v.paused) {
        state.replayPlaying = true;
        v.play().catch(() => {});
      } else {
        state.replayPlaying = false;
        v.pause();
      }
      const btn = document.querySelector('[data-action="replay-toggle"]');
      if (btn) btn.innerHTML = state.replayPlaying ? I.pause : I.play;
      return;
    }
    state.replayPlaying = !state.replayPlaying;
    renderPage();
    if (state.replayPlaying) startReplayTick();
  },
  'speed': el => { const scope = el.dataset.scope || 'replay'; state.speedMenu = state.speedMenu === scope ? null : scope; syncSpeedMenuDom(); },
  'speed-set': el => {
    state.speedReplay = el.dataset.val;
    state.speedMenu = null;
    syncSpeedMenuDom();
    document.querySelectorAll('[data-action="speed"]').forEach(btn => { btn.innerHTML = `${state.speedReplay}${I.chevD}`; });
    document.querySelectorAll('.replay-bar [data-action="speed"]').forEach(btn => btn.classList.toggle('is-on', state.speedReplay !== '1.0×'));
    const v = document.getElementById('replayVideo');
    if (v) v.playbackRate = parseFloat(state.speedReplay) || 1;
    toast(`播放速度 ${state.speedReplay}`, '⏩');
  },
  'live-roi': el => {
    state.liveRoiOn = !state.liveRoiOn;
    const btn = el.closest('.vp-tool') || el;
    if (btn && btn.classList) btn.classList.toggle('on', state.liveRoiOn);
    detTickFn();
    toast(state.liveRoiOn ? 'ROI 叠层已打开：直接看归一化区域和检测框是否对齐' : 'ROI 叠层已关闭', '🎯');
  },
  'fullscreen': el => {
    const target = document.getElementById(el.dataset.target);
    if (!target) return;
    if (document.fullscreenElement) { document.exitFullscreen().catch(() => {}); return; }
    if (!target.requestFullscreen) { toast('这个浏览器不支持全屏', '⚠️'); return; }
    target.requestFullscreen().catch(() => toast('浏览器没允许全屏', '⚠️'));
  },
  'alert-filter': el => { state.alertFilter = el.dataset.filter; patchAlertsDom(); },
  'alert-level': el => { state.alertLevel = el.dataset.level; state.alertFilter = 'all'; patchAlertsDom(); },
  'alert-read': async el => {
    const e = findEvent(el.dataset.id);
    const alertId = el.dataset.alertId ? Number(el.dataset.alertId) : e && e.alertId;
    const prevRaw = alertId ? (state.alerts || []).find(a => a.id === alertId) : null;
    const prevRead = prevRaw ? !!prevRaw.read : false;
    setControlBusy(el, true, '处理中…');
    try {
      if (alertId) await apiSend('POST', '/api/alerts/' + alertId + '/read');
      if (prevRaw) prevRaw.read = true;
      state.events.filter(x => x.alertId === alertId).forEach(x => { x.read = true; });
      if (e) e.read = true;
      closeModal();
      if (state.page === 'alerts') patchAlertsDom();
      else syncEventViews();
      toast('已标为已读（写回后端），回放里仍能查到', '✅');
    } catch (err) {
      if (prevRaw) prevRaw.read = prevRead;
      setControlBusy(el, false);
      apiErr(err);
    }
  },
  'mark-all': async el => {
    const unread = (state.alerts || []).filter(a => !a.read);
    if (!unread.length) { toast('没有未读告警', '✅'); return; }
    const prev = unread.map(a => a.id);
    setControlBusy(el, true, '处理中…');
    unread.forEach(a => { a.read = true; });
    state.events.forEach(x => { if (x.alertId && prev.includes(x.alertId)) x.read = true; });
    if (state.page === 'alerts') patchAlertsDom();
    try {
      await Promise.all(unread.map(a => apiSend('POST', '/api/alerts/' + a.id + '/read')));
      setControlBusy(el, false);
      if (state.page === 'alerts') patchAlertsDom();
      toast(`已把 ${unread.length} 条告警标为已读（写回后端）`, '✅');
    } catch (e) {
      setControlBusy(el, false);
      state.alerts.forEach(a => { if (prev.includes(a.id)) a.read = false; });
      state.events.forEach(x => { if (x.alertId && prev.includes(x.alertId)) x.read = false; });
      if (state.page === 'alerts') patchAlertsDom();
      apiErr(e);
    }
  },
  'select-cat': el => {
    state.selectedCat = el.dataset.id;
    const c = CATS[state.selectedCat];
    if (!c) { renderPage(); return; }
    patchDom('catList', catListHtml());
    patchDom('catStack', catStackHtml(c, state.care[state.selectedCat] || []));
  },
  'care-toggle': async el => {
    let hit = null;
    for (const list of Object.values(state.care)) {
      const it = list.find(x => x.id === el.dataset.id);
      if (it) { hit = it; break; }
    }
    if (!hit) return;
    const prev = !!hit.done;
    hit.done = !prev;
    state.careDone = { ...(state.careDone || {}) };
    if (hit.done) state.careDone[hit.id] = true;
    else delete state.careDone[hit.id];
    el.classList.toggle('done', hit.done);
    const items = state.care[state.selectedCat] || [];
    const hint = document.querySelector('.care-bar-head .fold-hint');
    if (hint) hint.textContent = `${items.filter(it => !it.done).length} 项待办${items.length ? ` · 共 ${items.length} 项` : ''}`;
    try {
      const map = await apiSend('PUT', '/api/care/' + encodeURIComponent(hit.id), { done: hit.done });
      state.careDone = map && typeof map === 'object' ? map : state.careDone;
      toast(hit.done ? '已标记为已完成' : '已取消勾选', '📋');
    } catch (err) {
      hit.done = prev;
      state.careDone = { ...(state.careDone || {}) };
      if (prev) state.careDone[hit.id] = true;
      else delete state.careDone[hit.id];
      el.classList.toggle('done', prev);
      apiErr(err);
    }
  },
  'del-ref': el => {
    const c = CATS[el.dataset.id];
    const name = el.dataset.file;
    if (!c || !name) return;
    openModal(`<h3>删除这张参考图</h3>
      <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">先留着</button><button class="btn btn-primary" data-action="confirm-del-ref" data-id="${c.id}" data-file="${esc(name)}" style="background:#C04C5D">确认删除</button></div>`);
  },
  'confirm-del-ref': async el => {
    const c = CATS[el.dataset.id];
    const name = el.dataset.file;
    if (!c || !name) { closeModal(); return; }
    if (el.dataset.busy === '1') return;
    el.dataset.busy = '1';
    el.disabled = true;
    const path = (c.refPaths || []).find(p => String(p).split('/').pop() === name) || '';
    if (isMockMode()) {
      c.refPaths = (c.refPaths || []).filter(p => p !== path);
      c.refs = c.refPaths.length;
      buildCare(Object.values(CATS));
      closeModal(); renderPage();
      toast('已删除这张参考图（演示数据）', '🗑️');
      return;
    }
    try {
      const res = await fetch(API_BASE + '/api/cats/' + encodeURIComponent(c.rawId || c.code.replace('cat_', '')) + '/reference-images/' + encodeURIComponent(name), {
        method: 'DELETE',
        headers: { Authorization: 'Bearer ' + authToken() }
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error((data && (data.detail || data.message)) || 'HTTP ' + res.status);
      if (path && state.refBlobs[path]) { URL.revokeObjectURL(state.refBlobs[path]); delete state.refBlobs[path]; }
      await reloadCats();
      await loadRefImages();
      closeModal(); renderPage();
      toast(`已删除参考图「${name}」`, '🗑️');
    } catch (err) {
      el.dataset.busy = '';
      el.disabled = false;
      apiErr(err);
    }
  },
  'upload-ref': el => {
    const c = CATS[el.dataset.id];
    openModal(`<h3>上传「${c.name}」的参考图</h3><p class="modal-sub">可一次选多张；参考图仅用于档案展示与后续扩展，第一版不做个体身份识别。</p>
      <div class="field"><label>选择图片（可多选 JPG/PNG）</label><input id="refFiles" type="file" accept="image/*" multiple /></div>
      <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="save-ref" data-id="${c.id}">上传</button></div>`);
  },
  'save-ref': async el => {
    const c = CATS[el.dataset.id];
    const input = document.getElementById('refFiles');
    const files = input && input.files ? Array.from(input.files) : [];
    if (!files.length) { toast('请先选择至少一张图片', '🖼️'); return; }
    if (el.dataset.busy === '1') return;
    el.dataset.busy = '1';
    el.disabled = true;
    const form = new FormData();
    files.forEach(f => form.append('files', f));
    try {
      const res = await fetch(API_BASE + '/api/cats/' + encodeURIComponent(c.rawId || c.code.replace('cat_', '')) + '/reference-images', {
        method: 'POST',
        headers: { Authorization: 'Bearer ' + authToken() },
        body: form
      });
      const data = await res.json().catch(() => null);
      if (!res.ok) throw new Error((data && (data.detail || data.message)) || 'HTTP ' + res.status);
      await reloadCats();
      await loadRefImages();
      closeModal();
      renderPage();
      toast(`已上传 ${files.length} 张参考图并保存到后端`, '🖼️');
    } catch (err) {
      el.dataset.busy = '';
      el.disabled = false;
      apiErr(err);
    }
  },
  'add-cat': () => openModal(`<h3>添加一只猫</h3><p class="modal-sub">先记录名字和基础档案，参考图仅用于档案展示与后续扩展</p>
    <div class="field"><label>名字</label><input id="newCatName" placeholder="例如：汤圆" /></div>
    <div class="field"><label>品种</label><input id="newCatBreed" placeholder="例如：银渐层" /></div>
    <div class="field"><label>性别</label><input id="newCatGender" placeholder="例如：公 / 母 / 未知" /></div>
    <div class="field"><label>一句话</label><input id="newCatTag" placeholder="例如：慢热 · 爱蹭腿" /></div>
    <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="save-cat">加入档案</button></div>`),
  'edit-cat': el => {
    const c = CATS[el.dataset.id];
    if (!c) return;
    openModal(`<h3>编辑「${c.name}」的档案</h3><p class="modal-sub">档案编号与参考图目录不变，改名只影响页面显示。</p>
      <div class="row" style="gap:10px;align-items:flex-start">
        <div class="field" style="flex:1;min-width:0"><label>名字</label><input id="editCatName" value="${esc(c.name)}" /></div>
        <div class="field" style="flex:1;min-width:0"><label>品种</label><input id="editCatBreed" value="${esc(c.breed)}" /></div>
      </div>
      <div class="row" style="gap:10px;align-items:flex-start">
        <div class="field" style="flex:1;min-width:0"><label>年龄</label><input id="editCatAge" value="${esc(c.age)}" /></div>
        <div class="field" style="flex:1;min-width:0"><label>性别</label><input id="editCatGender" value="${esc(c.gender)}" /></div>
        <div class="field" style="flex:0 0 104px"><label>体重 kg</label><input id="editCatWeight" type="number" step="0.1" value="${c.weight}" /></div>
      </div>
      <div class="field"><label>一句话</label><input id="editCatTag" value="${esc(c.tag)}" /></div>
      <div class="modal-actions">
        <button class="btn btn-ghost" data-action="del-cat" data-id="${c.id}" style="margin-right:auto;color:#C04C5D">删除档案</button>
        <button class="btn btn-ghost" data-action="close-modal">取消</button>
        <button class="btn btn-primary" data-action="save-edit-cat" data-id="${c.id}">保存</button>
      </div>`);
  },
  'save-edit-cat': async el => {
    const c = CATS[el.dataset.id];
    if (!c) { closeModal(); return; }
    const name = $('#editCatName').value.trim();
    if (!name) { toast('名字不能为空', '🐾'); return; }
    const catId = String(c.code || '').replace('cat_', '');
    const ageRaw = $('#editCatAge').value.trim();
    const age = parseInt(ageRaw, 10);
    const breedInput = $('#editCatBreed').value.trim();
    const body = {
      name,
      breed: breedInput && breedInput !== '品种未记录' ? breedInput : null,
      age: Number.isNaN(age) ? null : age,
      weight_kg: Number.isNaN(parseFloat($('#editCatWeight').value)) ? null : parseFloat($('#editCatWeight').value),
      gender: $('#editCatGender').value.trim() || null,
      tag: $('#editCatTag').value.trim() || null
    };
    try {
      await apiSend('PATCH', '/api/cats/' + catId, body);
      await reloadCats();
      closeModal(); renderPage(); toast(`「${name}」的档案已更新`, '✏️');
    } catch (e) { apiErr(e); }
  },
  'del-cat': el => {
    const c = CATS[el.dataset.id];
    if (!c) return;
    if (Object.keys(CATS).length <= 1) { toast('至少要留一只猫的档案', '🐾'); return; }
    openModal(`<h3>删除「${c.name}」的档案</h3>
      <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">先留着</button><button class="btn btn-primary" data-action="confirm-del-cat" data-id="${c.id}" style="background:#C04C5D">确认删除</button></div>`);
  },
  'confirm-del-cat': async el => {
    const id = el.dataset.id;
    const name = CATS[id] ? CATS[id].name : '猫';
    const catId = CATS[id] ? String(CATS[id].code || '').replace('cat_', '') : '';
    try {
      await apiSend('DELETE', '/api/cats/' + catId);
      delete CATS[id];
      delete state.care[id];
      await reloadCats();
      closeModal(); renderPage(); toast(`已删除「${name}」的档案`, '🗑️');
    } catch (e) { apiErr(e); }
  },
  'save-cat': async () => {
    const name = $('#newCatName').value.trim();
    if (!name) { toast('先给它起个名字吧', '🐾'); return; }
    try {
      const out = await apiSend('POST', '/api/cats', {
        name,
        breed: $('#newCatBreed').value.trim() || null,
        age: null,
        weight_kg: null,
        gender: ($('#newCatGender')?.value || '').trim() || null,
        tag: ($('#newCatTag')?.value || '').trim() || null
      });
      await reloadCats();
      const added = Object.values(CATS).find(c => c.rawId === String(out && out.id));
      if (added) state.selectedCat = added.id;
      closeModal(); renderPage(); toast(`${name} 已加入猫档案`, '🎉');
    } catch (e) { apiErr(e); }
  },
  'auth-toggle': async el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    if (!d) return;
    const prev = !!d.authorized;
    const next = !prev;
    d.authorized = next;
    patchDeviceRow(d);
    setDeviceRowBusy(d.id, true);
    try {
      const out = await apiSend('PATCH', '/api/devices/' + d.id + '/authorization', { authorized: next });
      if (out) {
        d.authorized = !!out.authorized;
        d.online = !!out.online;
      }
      patchDeviceRow(d);
      setDeviceRowBusy(d.id, false);
      renderNav();
      toast(next ? `已授权「${d.name}」控制` : `已收回「${d.name}」控制授权，转为只读`, next ? '🔓' : '🔒');
    } catch (e) {
      d.authorized = prev;
      patchDeviceRow(d);
      setDeviceRowBusy(d.id, false);
      apiErr(e);
    }
  },
  'device-act': async el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    if (!d) return;
    if (!d.authorized) { toast(`「${d.name}」未授权，只能查看状态`, '🔒'); return; }
    if (!d.online) { toast(`「${d.name}」离线，指令下发会超时`, '📵'); return; }
    const short = d.name.replace('智能', '');
    const L = state.limits[d.id];
    let command = d.on ? 'turn_off' : 'turn_on', params = {}, action = d.on ? '关闭' : d.action;
    if (d.kind === 'pet_feeder') {
      const grams = L ? L.per : 15;
      command = 'feed';
      params = { portions: gramsToPortions(grams) };
      action = `出粮 ${grams} g`;
    }
    else if (d.kind === 'water_fountain') { command = 'dispense_water'; params = { amount_ml: L ? L.per : 100 }; action = `出水 ${L ? L.per : 100} mL`; }
    else if (!d.on && d.kind === 'ac') { params = { target_temp_c: 26 }; }
    setControlBusy(el, true, '处理中…');
    try {
      const out = await apiSend('POST', '/api/devices/' + d.id + '/commands', { command, params });
      if (out && out.status === 'success' && L) L.used++;
      await refreshDevicesAndCommands();
      if (out && out.status === 'success') {
        toast(`已向「${d.name}」下发：${action}（已确认；手动控制后自动授权按契约收回）`, '✅');
      } else {
        toast(`已向「${d.name}」下发：${action}（${CMD_LABEL.pending}，等回执）`, '📤');
      }
    } catch (e) {
      await refreshDevicesAndCommands();
      setControlBusy(el, false);
      apiErr(e);
    }
  },
  'limits': el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    if (d) limitsModal(d);
  },
  'save-limits': async el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    const L = d && state.limits[d.id];
    if (!L) { closeModal(); return; }
    const daily = parseInt($('#limDaily').value, 10);
    const per = parseInt($('#limPer').value, 10);
    setControlBusy(el, true, '保存中…');
    try {
      const out = await apiSend('PATCH', '/api/devices/' + d.id + '/limits', {
        daily_operation_limit: Number.isNaN(daily) ? null : daily,
        single_feed_limit: Number.isNaN(per) ? null : (d.kind === 'pet_feeder' ? gramsToPortions(per) : per)
      });
      if (!Number.isNaN(daily)) L.daily = out.daily_operation_limit ?? daily;
      if (!Number.isNaN(per)) L.per = per;
      L.used = out.used_today ?? L.used ?? 0;
      closeModal();
      if (state.page === 'devices') patchDeviceRow(d);
      toast(`「${d.name}」限制已保存：每日 ${L.daily} 次，单次 ${L.per} ${L.unit}`, '✅');
    } catch (e) { setControlBusy(el, false); apiErr(e); }
  },
  'add-rule': () => ruleModal(null),
  'edit-rule': el => {
    const r = state.rules.find(x => x.id === el.dataset.id);
    if (r) ruleModal(r);
  },
  'save-rule': async el => {
    const id = el.dataset.id;
    const kind = $('#ruleKind').value, op = $('#ruleOp').value;
    /* 具体动作来自下拉；制冷/制热另带目标温度 */
    const act = $('#ruleAct') ? $('#ruleAct').value : 'notice';
    const range = document.querySelector('#ruleTempRange');
    const temp = range ? Number(range.value) : actDraft.temp;
    const actText = actNeedsTemp(act)
      ? `空调${act === 'ac_heat' ? '制热' : '制冷'} ${temp} °C`
      : (RULE_ACT[act] || RULE_ACT.notice)[0];
    const val = parseFloat($('#ruleVal').value);
    const def = RULE_DEVICE[kind] || RULE_DEVICE.temp;
    const picked = $('#ruleDevice') ? $('#ruleDevice').value : '';
    if (Number.isNaN(val)) { toast('请填写条件数值', '⚠️'); return; }
    const condition = { metric: RULE_METRIC[kind], operator: op === '>' ? '>=' : '<=', value: val, action: RULE_CMD[act] };
    const existing = state.rules.find(r => r.id === id);
    const device_id = (existing && existing.devId) || picked || (state.devices.find(d => d.kind === def) || {}).id || def;
    if (!existing && !picked) { toast('请先添加并选择一台执行设备', '⚠️'); return; }
    setControlBusy(el, true, '保存中…');
    try {
      if (id) {
        await apiSend('PATCH', '/api/auto-rules/' + id, { description: ruleCond({ kind, op, val }) + ' · ' + actText, condition });
        toast(`规则已更新：${ruleCond({ kind, op, val })}`, '⚙️');
      } else {
        await apiSend('POST', '/api/auto-rules', { device_id, description: ruleCond({ kind, op, val }) + ' · ' + actText, condition, enabled: true });
        toast(`已新增规则：${ruleCond({ kind, op, val })}`, '➕');
      }
      await loadRules();
      closeModal();
      if (state.page === 'devices') patchRulesDom();
    } catch (e) { setControlBusy(el, false); apiErr(e); }
  },
  'del-rule': async el => {
    const r = state.rules.find(x => x.id === el.dataset.id);
    try {
      await apiSend('DELETE', '/api/auto-rules/' + el.dataset.id);
      await loadRules();
      closeModal();
      if (state.page === 'devices') patchRulesDom();
      toast(r ? `已删除规则：${ruleCond(r)}` : '规则已删除', '🗑️');
    } catch (e) { apiErr(e); }
  },
  'rule-temp': el => {
    const box = el.closest('.temp-block');
    const range = box && box.querySelector('#ruleTempRange');
    if (!range) return;
    const next = Math.max(AC_TEMP_MIN, Math.min(AC_TEMP_MAX, Number(range.value) + Number(el.dataset.step)));
    range.value = String(next);
    actDraft.temp = next;
    const show = box.querySelector('#ruleTempShow');
    if (show) show.textContent = String(next);
  },
  'rule-toggle': async el => {
    const r = state.rules.find(x => x.id === el.dataset.id);
    if (!r) return;
    const prev = !!r.on;
    const next = !prev;
    r.on = next;
    if (state.page === 'devices') { patchRulesDom(); setRuleRowBusy(r.id, true); }
    try {
      await apiSend('PATCH', '/api/auto-rules/' + r.id, { enabled: next });
      await loadRules();
      if (state.page === 'devices') patchRulesDom();
      toast(`规则「${ruleCond(r)}」已${next ? '启用' : '停用'}`, '⚙️');
    } catch (e) {
      r.on = prev;
      if (state.page === 'devices') patchRulesDom();
      apiErr(e);
    }
  },
  'add-device': () => deviceFormModal(null),
  'edit-device': el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    if (d) deviceFormModal(d);
  },
  'save-device': async el => {
    const editing = el.dataset.edit === '1';
    const map = {
      ac: '空调', fan: '风扇', humidifier: '加湿器', dehumidifier: '除湿机',
      pet_feeder: '智能出粮器', water_fountain: '智能饮水机'
    };
    const type = $('#newDevType')?.value || 'ac';
    const name = ($('#newDevName')?.value || '').trim() || map[type] || '智能设备';
    const room = ($('#newDevRoom')?.value || '').trim() || null;
    const brand = ($('#newDevBrand')?.value || '').trim() || null;
    const model = ($('#newDevModel')?.value || '').trim() || null;
    const deviceId = editing ? (el.dataset.id || '') : ($('#newDevId')?.value || '').trim();
    if (deviceId && !/^[A-Za-z0-9_-]+$/.test(deviceId)) { toast('设备 ID 只能包含字母、数字、下划线和横线', '⚠️'); return; }
    setControlBusy(el, true, '保存中…');
    try {
      if (editing) {
        await apiSend('PATCH', '/api/devices/' + encodeURIComponent(deviceId), { name, room, brand, model });
      } else {
        const payload = { name, device_type: type, room, brand, model, online: false, state: {}, authorized: false };
        if (deviceId) payload.id = deviceId;
        await apiSend('POST', '/api/devices', payload);
      }
      await refreshDevicesAndCommands();
      closeModal();
      toast(editing ? `设备「${name}」已更新` : `已加入「${name}」，授权后才能下发控制`, editing ? '✏️' : '➕');
    } catch (e) { setControlBusy(el, false); apiErr(e); }
  },
  'del-device': el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    if (!d) return;
    openModal(`<h3>移除「${d.name}」</h3><p class="modal-sub">移除后它不再出现在授权清单里，自动规则也不会再选它；物理设备本身不受影响，下次可以重新添加。</p>
      <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">先留着</button><button class="btn btn-primary" data-action="confirm-del-device" data-id="${d.id}">确认移除</button></div>`);
  },
  'confirm-del-device': async el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    setControlBusy(el, true, '移除中…');
    try {
      await apiSend('DELETE', '/api/devices/' + el.dataset.id);
      await refreshDevicesAndCommands();
      closeModal();
      toast(`已移除「${d ? d.name : '设备'}」`, '🗑️');
    } catch (e) { setControlBusy(el, false); apiErr(e); }
  },
  'save-thresholds': async el => {
    const body = {};
    document.querySelectorAll('.th-input').forEach(inp => {
      const v = parseFloat(inp.value);
      if (Number.isNaN(v)) return;
      const field = SETTINGS_MAP[inp.dataset.key];
      state.thresholds[inp.dataset.key] = v;
      if (field) body[field] = v;
    });
    setControlBusy(el, true, '保存中…');
    try {
      if (Object.keys(body).length) {
        const out = await apiSend('PATCH', '/api/settings', body);
        Object.keys(SETTINGS_MAP).forEach(k => {
          const v = out[SETTINGS_MAP[k]];
          if (v !== undefined && v !== null) state.thresholds[k] = v;
        });
      }
      state.retentionDays = state.thresholds.retention || 7;
      setControlBusy(el, false);
      toast(`阈值已保存到后端，回放可查最近 ${state.retentionDays} 天`, '✅');
    } catch (e) { setControlBusy(el, false); apiErr(e); }
  },
  'add-forbid': () => {
    state.roi.forbid = state.roi.forbid || [];
    state.roi.forbid.push({ x: 60, y: 20, w: 20, h: 20 });
    patchRoiSectionDom();
  },
  'del-forbid': el => {
    const idx = Number(el.dataset.idx);
    if (state.roi.forbid && state.roi.forbid[idx]) {
      state.roi.forbid.splice(idx, 1);
      patchRoiSectionDom();
    }
  },
  'save-password': async el => {
    const current = ($('#pwdCurrent')?.value || '');
    const next = ($('#pwdNew')?.value || '');
    const confirm = ($('#pwdConfirm')?.value || '');
    if (!current) { toast('请填写当前密码', '⚠️'); return; }
    if (next.length < 6) { toast('新密码至少 6 位', '⚠️'); return; }
    if (next !== confirm) { toast('两次输入的新密码不一致', '⚠️'); return; }
    setControlBusy(el, true, '提交中…');
    try {
      await apiSend('POST', '/api/auth/password', { current_password: current, new_password: next });
      closeModal();
      toast('密码已修改，请重新登录', '✅');
      setTimeout(() => { if (window.__pwLogoutHook) window.__pwLogoutHook(); }, 600);
    } catch (e) { setControlBusy(el, false); apiErr(e); }
  },
  'save-roi': async el => {
    if (!state.cameras.length) { toast('还没有配置摄像头，ROI 需要先有摄像头（可在后台 API 新增摄像头）', '🎯'); return; }
    setControlBusy(el, true, '保存中…');
    const conv = b => [b.x, b.y, b.w, b.h].map(v => +(Number(v) / 100).toFixed(4));
    const zones = {
      food: conv(state.roi.feeder),
      water: conv(state.roi.water),
      forbidden: (state.roi.forbid || []).map(conv)
    };
    try {
      const out = await apiSend('PUT', '/api/settings/roi', { camera_id: CAM.id, zones });
      const z = (out && out.zones) || {};
      if (normToPct(z.food)) state.roi.feeder = normToPct(z.food);
      if (normToPct(z.water)) state.roi.water = normToPct(z.water);
      state.roi.forbid = Array.isArray(z.forbidden)
        ? z.forbidden.map(normToPct).filter(Boolean)
        : [];
      patchRoiSectionDom();
      toast('ROI 已保存到后端，并推给 AI 的 ROI 配置', '🎯');
    } catch (e) { setControlBusy(el, false); apiErr(e); }
  },
  'close-modal': closeModal
};


/* ---------- 挂载（Vue 外壳调用） ---------- */
/* 实时推送：/ws/events 有新事件/告警/设备状态就整体刷新一次数据（合并 1.5 s 内的多条） */
let wsTimer = null, wsRetry = null, wsConn = null;
function connectWs() {
  const token = authToken();
  if (!token || isMockMode() || typeof WebSocket === 'undefined') return;
  if (wsConn) {
    try { wsConn.onclose = null; wsConn.close(); } catch (e) { /* 忽略 */ }
    wsConn = null;
  }
  const proto = location.protocol === 'https:' ? 'wss://' : 'ws://';
  let ws;
  try {
    ws = new WebSocket(proto + location.host + '/ws/events?token=' + encodeURIComponent(token));
  } catch (e) { return; }
  wsConn = ws;
  ws.onopen = () => {
    if (wsConn !== ws) return;
    wsConnected = true;
    reconfigureSensorPoller();
    updateSensorDom();
  };
  ws.onmessage = ev => {
    let msg = null;
    try { msg = JSON.parse(ev.data); } catch (e) { msg = null; }
    const data = (msg && msg.data) || {};
    if (msg && msg.type === 'tracking') {
      pushTracking(data);
      return;
    }
    if (msg && msg.type === 'telemetry') {
      handleWsTelemetry(data);
      return;
    }
    if (msg && msg.type === 'sensor_state') {
      handleWsSensorState(data);
      return;
    }
    if (msg && msg.type === 'camera_state') {
      applyCameraState(data);
      return;
    }
    if (msg && msg.type === 'device_state') {
      applyDeviceState(data);
      return;
    }
    if (msg && msg.type === 'alert') {
      toast(`新告警：${data.title || '请查看事件与告警'}`, '⚠️');
      queueEventsRefresh();
      return;
    }
    if (msg && msg.type === 'event') {
      toast(`新事件：${EV_LABEL[data.event_type] || data.event_type || '已入库'}`, '🐾');
      queueEventsRefresh();
      return;
    }
    if (msg && msg.type === 'device_ack') {
      toast(`设备指令回执：${data.status || ''}`, '📡');
      queueDevicesRefresh();
      return;
    }
  };
  ws.onclose = () => {
    if (wsConn === ws) wsConn = null;
    wsConnected = false;
    reconfigureSensorPoller();
    updateSensorDom();
    clearTimeout(wsRetry);
    wsRetry = setTimeout(() => { if (authToken()) connectWs(); }, 8000);
  };
  ws.onerror = () => { try { ws.close(); } catch (e) { /* 关闭失败忽略 */ } };
}
/* 实时检测框：WS tracking 推送优先，轮询 /api/cameras/{id}/tracking 兜底；只画后端真给的 bbox。
   三个问题在这里一起收口：
   1) 坐标映射：tracking 的 bbox 是「原始帧（默认 640×480 / 4:3）」的归一化坐标，视频用
      object-fit: contain 显示在 16:9 容器里，所以叠层先缩到视频真正占用的内容矩形，
      检测框再按帧内百分比铺——缩放、窗口变化、全屏都不再偏移；
   2) 时间同步：HLS 有播放延迟，先按 hls.js 的实时延迟把「现在看到的画面时刻」换算成
      「采集时刻」，再取那个时刻的 tracking 快照来画，检测框就不会比画面快一截；
   3) 刷新稳定性：WS 和轮询都只往缓冲区写，真正绘制由一个固定节拍统一完成，
      偶发丢包/重复推送不会把框闪空，只有 tracking 真的超时才清空。 */
let detTimer = null;
let detTick = null;
let detBuf = [];                       /* [{ ts, w, h, dets }] 按 ts 递增 */
const DET_BUF_MS = 60000;              /* 缓冲区只留最近 60 秒 */
const DET_CLEAR_MS = 6000;             /* 超过 6 秒没有新 tracking 视为 AI 停止 */
const DET_TICK_MS = 200;
let detFrame = { w: 640, h: 480 };     /* 原始帧尺寸，优先用 tracking 的 frame_width/height */
let detLatency = null;                 /* HLS 播放延迟估计（毫秒，平滑后） */
let detState = '';

function pushTracking(out) {
  if (!out || out.camera_id !== CAM.id) return;
  const ts = Number(out.ts_ms) || Date.now();
  const last = detBuf[detBuf.length - 1];
  if (last && ts < last.ts) return;
  const w = Number(out.frame_width) || detFrame.w;
  const h = Number(out.frame_height) || detFrame.h;
  if (w > 0 && h > 0) detFrame = { w, h };
  const dets = (Array.isArray(out.detections) ? out.detections : [])
    .filter(d => d && Array.isArray(d.bbox) && d.bbox.length === 4);
  if (last && last.ts === ts) {
    last.dets = dets;
    last.w = detFrame.w;
    last.h = detFrame.h;
  } else {
    detBuf.push({ ts, w: detFrame.w, h: detFrame.h, dets });
  }
  const cut = ts - DET_BUF_MS;
  if (detBuf.length > 1200 || (detBuf.length && detBuf[0].ts < cut)) detBuf = detBuf.filter(x => x.ts >= cut);
}

/* HLS 延迟估计：hls.js 的 latency 是「当前播放位置落后直播边沿多少秒」，
   取它换算毫秒；拿不到就沿用上一次估计，第一次没有就直接当 0（直连 mp4 场景）。 */
function videoLatencyMs() {
  let ms = null;
  try {
    if (liveHls && typeof liveHls.latency === 'number' && Number.isFinite(liveHls.latency)) {
      ms = Math.max(0, Math.min(liveHls.latency * 1000, 20000));
    }
  } catch (e) { ms = null; }
  if (ms === null) return detLatency === null ? 0 : detLatency;
  detLatency = detLatency === null ? ms : detLatency * 0.7 + ms * 0.3;
  return detLatency;
}

/* 叠层几何：把 #detLayer 对齐到视频内容矩形（contain 之后的居中区域） */
function fitDetLayer() {
  const layer = document.getElementById('detLayer');
  const vp = document.getElementById('camViewport');
  if (!layer || !vp) return;
  const v = document.getElementById('liveVideo');
  let fw = detFrame.w;
  let fh = detFrame.h;
  if (v && v.videoWidth && v.videoHeight) { fw = v.videoWidth; fh = v.videoHeight; }
  const box = vp.getBoundingClientRect();
  if (!box.width || !box.height || !fw || !fh) return;
  const scale = Math.min(box.width / fw, box.height / fh);
  const cw = fw * scale;
  const ch = fh * scale;
  layer.style.inset = 'auto';
  layer.style.left = `${(box.width - cw) / 2}px`;
  layer.style.top = `${(box.height - ch) / 2}px`;
  layer.style.width = `${cw}px`;
  layer.style.height = `${ch}px`;
}

function roiOverlayHtml() {
  const boxes = [['feeder', '食盆区', 'food'], ['water', '水盆区', 'water']];
  return boxes.map(([key, label]) => {
    const b = state.roi[key];
    if (!b) return '';
    return `<span class="det-roi" style="left:${b.x}%;top:${b.y}%;width:${b.w}%;height:${b.h}%"><span>${label}</span></span>`;
  }).join('') + (state.roi.forbid || []).map((b, i) => `<span class="det-roi forbid" style="left:${b.x}%;top:${b.y}%;width:${b.w}%;height:${b.h}%"><span>禁区 ${i + 1}</span></span>`).join('');
}

/* 画面状态：摄像头离线 / 视频中断 / AI 停止 / 画面正常但没猫 / 检测到 N 只 */
const DET_STATE_TEXT = {
  offline: '摄像头离线 · 没有心跳，画面与识别都停',
  video_broken: '视频中断 · HLS 拉流失败，检测框暂停',
  ai_stopped: 'AI 停止上报 · tracking 超过 6 秒未更新',
  no_cat: '画面正常 · 当前帧没有检测到猫',
  detecting: '画面正常 · 检测中'
};

function setDetState(st, snap) {
  detState = st;
  const chip = document.getElementById('aiStateChip');
  const hint = document.getElementById('aiStateHint');
  const n = snap ? snap.dets.length : 0;
  const text = st === 'detecting' ? `识别中 · 检测到 ${n} 只猫` : (DET_STATE_TEXT[st] || '识别状态未知');
  if (chip) {
    chip.textContent = text;
    chip.className = `det-status s-${st}`;
    chip.hidden = false;
  }
  if (hint) hint.textContent = st === 'detecting' ? '检测框按原始帧坐标映射到当前画面，HLS 延迟已按播放延迟对齐' : text;
}

function paintDetections(snap) {
  const layer = document.getElementById('detLayer');
  if (!layer) return;
  const roi = state.liveRoiOn ? roiOverlayHtml() : '';
  const boxes = (snap ? snap.dets : []).map(d => {
    const b = d.bbox || [];
    if (b.length !== 4) return '';
    const baseLabel = d.cat_name ? d.cat_name : '猫';
    const label = d.track_id && d.cat_name ? `${baseLabel} #${d.track_id}` : (d.track_id ? `猫 #${d.track_id}` : baseLabel);
    return `<span class="det-box" style="left:${(b[0] * 100).toFixed(2)}%;top:${(b[1] * 100).toFixed(2)}%;width:${(b[2] * 100).toFixed(2)}%;height:${(b[3] * 100).toFixed(2)}%"><span class="det-label">${esc(label)}</span></span>`;
  }).join('');
  layer.innerHTML = roi + boxes;
}

function detTickFn() {
  const layer = document.getElementById('detLayer');
  if (!layer) { clearInterval(detTick); detTick = null; return; }
  fitDetLayer();
  const v = document.getElementById('liveVideo');
  const errBox = document.getElementById('liveErr');
  const now = Date.now();
  const newest = detBuf.length ? detBuf[detBuf.length - 1] : null;
  const latency = videoLatencyMs();
  const target = now - latency;
  /* 取最接近「画面采集时刻」的快照；差太远说明这一段没有对应数据，就不画 */
  let snap = null;
  let bestDiff = Infinity;
  for (const s of detBuf) {
    const diff = Math.abs(s.ts - target);
    if (diff < bestDiff) { bestDiff = diff; snap = s; }
  }
  if (bestDiff > Math.max(4000, latency + 1500)) snap = null;
  const fresh = newest ? now - newest.ts : Infinity;
  const videoBroken = !!(errBox && !errBox.hidden);
  let st;
  if (!CAM.online) st = 'offline';
  else if (videoBroken || (v && v.error)) st = 'video_broken';
  else if (fresh > DET_CLEAR_MS) st = 'ai_stopped';
  else if (snap && snap.dets.length) st = 'detecting';
  else st = 'no_cat';
  paintDetections(st === 'detecting' ? snap : null);
  setDetState(st, snap);
}

async function pollTracking() {
  const layer = document.getElementById('detLayer');
  if (!layer) return;
  if (isMockMode() || !CAM.online) return;
  try {
    const out = await apiGet('/api/cameras/' + encodeURIComponent(CAM.id) + '/tracking');
    /* 轮询失败或 stale 都只让缓冲区自然老化，不立刻清空，避免框闪 */
    pushTracking(out);
  } catch (e) { /* 网络抖动不打断已有检测框 */ }
}

function startTrackingPoll() {
  clearInterval(detTimer);
  clearInterval(detTick);
  detBuf = [];
  detLatency = null;
  detFrame = { w: 640, h: 480 };
  pollTracking();
  detTick = setInterval(() => {
    if (state.page !== 'live' || state.liveTab === 'replay') {
      clearInterval(detTick);
      detTick = null;
      return;
    }
    detTickFn();
  }, DET_TICK_MS);
  detTimer = setInterval(() => {
    if (state.page !== 'live') { clearInterval(detTimer); return; }
    pollTracking();
  }, 2000);
}
let replayTimer = null;
let dateRolloverTimer = null;
function syncReplayVideo() {
  const v = document.getElementById('replayVideo');
  if (!v) return;
  const startMs = Number(v.dataset.segStart);
  const endMs = Number(v.dataset.segEnd);
  const [dayStartMs] = dayBoundsMs(state.replayDate);
  const targetMs = dayStartMs + state.replaySec * 1000;
  const offset = Math.max(0, (targetMs - startMs) / 1000);
  let applied = false;
  const setBtn = () => {
    const btn = document.querySelector('[data-action="replay-toggle"]');
    if (btn) btn.innerHTML = state.replayPlaying ? I.pause : I.play;
  };
  const applySeek = () => {
    if (applied) return;
    applied = true;
    const dur = Number.isFinite(v.duration) && v.duration > 0 ? v.duration : (endMs - startMs) / 1000;
    try {
      v.currentTime = Math.max(0, Math.min(offset, Math.max(0, dur - 0.2)));
    } catch (e) { /* 元数据未就绪时跳过 */ }
    v.playbackRate = parseFloat(state.speedReplay) || 1;
    if (state.replayPlaying) v.play().catch(() => {});
  };
  if (v.readyState >= 1) applySeek();
  else v.addEventListener('loadedmetadata', applySeek, { once: true });
  v.onplay = () => { state.replayPlaying = true; setBtn(); };
  v.onpause = () => { if (document.body.contains(v)) { state.replayPlaying = false; setBtn(); } };
  v.ontimeupdate = () => {
    const sec = (startMs + v.currentTime * 1000 - dayStartMs) / 1000;
    if (!Number.isFinite(sec)) return;
    state.replaySec = Math.max(0, Math.min(86399, sec));
    const t = fmtSec(state.replaySec).slice(0, 5);
    const label = $('#replayTime');
    const fill = $('.rail-fill');
    const clock = $('#replayClock');
    if (label) label.textContent = `${t} / 24:00`;
    if (fill) fill.style.width = `${(state.replaySec / 86400 * 100).toFixed(2)}%`;
    if (clock) clock.textContent = t;
    tlSyncHead();
  };
  v.onerror = () => toast('回放视频加载失败：文件缺失或无权限', '⚠️');
  v.onended = () => {
    const cam = v.dataset.segCam;
    const next = availableSegments(state.replayDate, state.replayCam).find(
      s => s.cam === cam && s.startMs >= endMs - 1000 && s.startMs <= endMs + 5000
    );
    if (next) {
      state.replaySec = next.from;
      state.replayPlaying = true;
      state.replayAutoPlay = true;
      state.replaySkipSnap = true;
      renderPage();
    } else {
      state.replayPlaying = false;
      const btn = document.querySelector('[data-action="replay-toggle"]');
      if (btn) btn.innerHTML = I.play;
    }
  };
}
/* 进入回放时，如果当前时刻附近没有事件，就落到最近的一条疑似事件上，
   这样右侧「此刻」和事件列表是同一个时刻，而不是一条都没选中 */
function snapReplayToEvent() {
  const cam = state.replayCam;
  const evs = dayEvents(state.replayDate, cam);
  const usable = availableSegments(state.replayDate, cam);
  if (usable.length) {
    /* 当前播放位置已经在可用分段内：只有附近有事件时才对到事件，不把用户拉出录像 */
    const currentSeg = usable.find(s => state.replaySec >= s.from && state.replaySec < s.to);
    if (currentSeg) {
      if (evs.length && !momentOf(evs, state.replaySec)) {
        const evInSeg = evs.find(e => e.sec >= currentSeg.from && e.sec < currentSeg.to);
        if (evInSeg) {
          state.replaySec = evInSeg.sec;
          state.selectedEvent = evInSeg.id;
        }
      }
      return;
    }
    /* 优先落到有录像覆盖的事件上，避免事件时刻没有 mp4 */
    const eventInSeg = evs.find(e => usable.some(s => e.sec >= s.from && e.sec < s.to));
    if (eventInSeg) {
      state.replaySec = eventInSeg.sec;
      state.selectedEvent = eventInSeg.id;
      return;
    }
    const near = nearestAvailableSegment(state.replayDate, state.replaySec, cam);
    if (near) {
      state.replaySec = near.from;
      state.selectedEvent = null;
    }
    return;
  }
  /* 当天没有任何可用录像文件：仍定位到事件，但由回放空态明确提示需要录制 */
  if (!evs.length) {
    const segs = daySegments(state.replayDate, cam);
    if (segs.length && !segs.some(s => state.replaySec >= s.from && state.replaySec <= s.to)) {
      state.replaySec = segs[0].from;
      state.selectedEvent = null;
    }
    return;
  }
  if (momentOf(evs, state.replaySec)) return;
  const near = evs.reduce((a, b) => (Math.abs(b.sec - state.replaySec) < Math.abs(a.sec - state.replaySec) ? b : a), evs[0]);
  state.replaySec = near.sec;
  state.selectedEvent = near.id;
}

function startReplayTick() {
  clearInterval(replayTimer);
  replayTimer = setInterval(() => {
    if (!(state.page === 'live' && state.liveTab === 'replay')) { clearInterval(replayTimer); return; }
    if (document.getElementById('replayVideo')) return;
    if (!state.replayPlaying) return;
    state.replaySec = (state.replaySec + 60 * (parseFloat(state.speedReplay) || 1)) % 86400;
    const label = $('#replayTime');
    const fill = $('.rail-fill');
    if (label) label.textContent = `${fmtSec(state.replaySec).slice(0, 5)} / 24:00`;
    if (fill) fill.style.width = `${(state.replaySec / 86400 * 100).toFixed(2)}%`;
    const clock = $('#replayClock');
    if (clock) clock.textContent = fmtSec(state.replaySec).slice(0, 5);
    tlSyncHead();
  }, 1000);
}

/* 侧栏：桌面只保留收起/展开，宽度固定；≤900px 变抽屉 + 遮罩 */
function initSidebar() {
  const shell = document.querySelector('.app-shell');
  const sb = $('#sidebar');
  const btn = $('#sidebarToggle');
  if (!shell || !sb || !btn) return;
  const isMobile = () => window.innerWidth <= 900;
  /* 早期版本支持拖动调宽（会存到本机），这里清掉残留宽度，回到固定宽度 */
  localStorage.removeItem('pw_sidebar_w');
  const resetWidth = () => {
    shell.classList.remove('side-resized');
    shell.style.removeProperty('--sidebar-w');
    const rz = $('#sidebarResizer');
    if (rz) rz.remove();
  };
  const closeMobile = () => sb.classList.remove('open');
  const syncMode = () => {
    if (isMobile()) {
      const collapsed = localStorage.getItem('pw_side') === 'collapsed';
      shell.classList.toggle('side-collapsed', collapsed);
      shell.classList.remove('side-resized');
      shell.style.removeProperty('--sidebar-w');
      if (collapsed) closeMobile();
      btn.setAttribute('aria-label', collapsed ? '展开侧栏' : '收起侧栏');
    } else {
      closeMobile();
      const collapsed = localStorage.getItem('pw_side') === 'collapsed';
      shell.classList.toggle('side-collapsed', collapsed);
      resetWidth();
      btn.setAttribute('aria-label', collapsed ? '展开侧栏' : '收起侧栏');
    }
  };
  window.__pwSyncSidebar = syncMode;
  /* 自测钩子：把一条 tracking 快照喂进缓冲区并立刻重绘一次，
     方便在没有实机摄像头时用本地视频验证坐标映射/时间同步（只读，不改页面状态） */
  window.__pwDetProbe = (out, opts = {}) => {
    if (opts.reset !== false) detBuf = [];
    if (opts.latency !== undefined) detLatency = opts.latency;
    const prevOnline = CAM.online;
    if (opts.online) CAM.online = true;
    pushTracking(out);
    detTickFn();
    CAM.online = prevOnline;
    return { frame: detFrame, latency: detLatency, state: detState, boxes: document.querySelectorAll('#detLayer .det-box').length };
  };

  const menuBtn = $('#mobileMenu');
  if (menuBtn && !menuBtn.__pwBound) {
    menuBtn.__pwBound = true;
    menuBtn.addEventListener('click', () => {
      if (isMobile() && shell.classList.contains('side-collapsed')) {
        shell.classList.remove('side-collapsed');
        localStorage.setItem('pw_side', 'open');
        sb.classList.add('open');
        btn.setAttribute('aria-label', '收起侧栏');
        return;
      }
      sb.classList.toggle('open');
    });
  }
  const backdrop = $('#sidebarBackdrop');
  if (backdrop && !backdrop.__pwBound) {
    backdrop.__pwBound = true;
    backdrop.addEventListener('click', closeMobile);
  }
  if (!btn.__pwBound) {
    btn.__pwBound = true;
    btn.addEventListener('click', () => {
      if (isMobile()) {
        const collapsed = shell.classList.toggle('side-collapsed');
        localStorage.setItem('pw_side', collapsed ? 'collapsed' : 'open');
        if (collapsed) {
          closeMobile();
          shell.classList.remove('side-resized');
          shell.style.removeProperty('--sidebar-w');
        } else {
          sb.classList.add('open');
        }
        btn.setAttribute('aria-label', collapsed ? '展开侧栏' : '收起侧栏');
        return;
      }
      const collapsed = shell.classList.toggle('side-collapsed');
      localStorage.setItem('pw_side', collapsed ? 'collapsed' : 'open');
      resetWidth();
      btn.setAttribute('aria-label', collapsed ? '展开侧栏' : '收起侧栏');
    });
  }

  resetWidth();
  syncMode();
}

let __pwBound = false
export function initConsole() {
  if (!__pwBound) {
  __pwBound = true
document.addEventListener('click', e => {
  const el = e.target.closest('[data-action]');
  if (el && actions[el.dataset.action]) {
    e.stopPropagation();
    // 折叠块标题行里的按钮：不要让点击顺带把折叠块开合
    if (el.closest('summary')) e.preventDefault();
    actions[el.dataset.action](el);
    return;
  }
  if (e.target.id === 'modalBackdrop') closeModal();
});

document.addEventListener('change', e => {
  if (e.target.id === 'sensorNode') {
    state.sensorSelected = e.target.value;
    loadSensorSeries();
    return;
  }
  if (e.target.id === 'sensorHours') {
    state.sensorHours = e.target.value;
    loadSensorSeries();
    return;
  }
  if (e.target.id === 'ruleDevice') {
    const dev = state.devices.find(d => d.id === e.target.value);
    syncCondForDevice(dev ? dev.kind : '');
    return;
  }
  if (e.target.id === 'ruleKind') {
    refreshActArea({ cond: e.target.value });
    /* 换条件时把数值重置成该指标的合理默认值（温度 30、湿度 70、食盆 80、水盆 150） */
    const def = RULE_KIND[e.target.value];
    const val = $('#ruleVal');
    if (def && val) val.value = String(def[2]);
    const unit = $('#ruleValUnit');
    if (def && unit) unit.textContent = def[1];
    return;
  }
  if (e.target.id === 'ruleAct') {
    refreshActArea({});
    return;
  }
  if (e.target.id === 'replayDate') {
    const d = e.target.value;
    if (!d) return;
    if (d > TODAY) { toast('今天之后还没有录像', '📅'); e.target.value = TODAY; return; }
    loadRecordings().catch(() => {}).finally(() => {
      state.replayDate = d; state.replaySec = 12 * 3600; state.selectedEvent = null; state.replayShowAll = false; state.replaySkipSnap = false;
      snapReplayToEvent(); renderPage();
    });
    return;
  }
  if (e.target.id === 'alertDate') { state.alertDate = e.target.value || TODAY; renderPage(); return; }
  const el = e.target.closest('.roi-input');
  if (!el) return;
  const v = Math.max(0, Math.min(100, parseFloat(el.value) || 0));
  let box = null;
  let b = null;
  if (el.dataset.box === 'forbid') {
    const idx = Number(el.dataset.idx);
    if (state.roi.forbid && state.roi.forbid[idx]) {
      state.roi.forbid[idx][el.dataset.pos] = v;
      b = state.roi.forbid[idx];
      box = document.querySelector(`.roi-box[data-roi="forbid-${idx}"]`);
    }
  } else {
    state.roi[el.dataset.box][el.dataset.pos] = v;
    b = state.roi[el.dataset.box];
    box = document.querySelector(`.roi-box[data-roi="${el.dataset.box}"]`);
  }
  if (box && b) {
    box.style.left = `${b.x}%`;
    box.style.top = `${b.y}%`;
    box.style.width = `${b.w}%`;
    box.style.height = `${b.h}%`;
  }
  toast('ROI 已更新，请点「保存 ROI」写入后端', '🎯');
});

document.addEventListener('input', e => {
  if (e.target.id === 'ruleTempRange') {
    actDraft.temp = Number(e.target.value);
    const show = document.querySelector('#ruleTempShow');
    if (show) show.textContent = String(actDraft.temp);
    return;
  }
  if (e.target.id === 'catSearch') {
    state.catQuery = e.target.value;
    const q = state.catQuery.trim();
    const hit = Object.values(CATS).filter(c => !q || [c.name, c.breed, c.tag, c.code].some(v => String(v || '').includes(q)));
    if (hit.length && !hit.some(c => c.id === state.selectedCat)) {
      const pos = e.target.selectionStart;
      state.selectedCat = hit[0].id;
      renderPage();
      const s = $('#catSearch');
      if (s) { s.focus(); s.setSelectionRange(pos, pos); }
      return;
    }
    const box = $('#catList');
    if (box) box.innerHTML = catListHtml();
  }
});

window.addEventListener('hashchange', () => {
  const p = location.hash.replace('#', '');
  if (NAV.some(n => n.id === p) && p !== state.page) {
    state.page = p;
    window.scrollTo({ top: 0, behavior: 'instant' });
    renderPage();
    if (state.page === 'env') {
      ensureEnvData();
      if (!isMockMode() && !sensorSeriesReady()) loadSensorSeries();
    }
  }
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });
window.addEventListener('resize', () => {
  if (envChart) envChart.resize();
  if (window.__pwSyncSidebar) window.__pwSyncSidebar();
  /* 容器尺寸变了，检测叠层要重新按视频内容矩形对齐（全屏、侧栏拖拽都走这里） */
  if (state.page === 'live' && document.getElementById('detLayer')) {
    fitDetLayer();
    detTickFn();
  }
});
document.addEventListener('fullscreenchange', () => {
  const on = !!document.fullscreenElement;
  document.querySelectorAll('[data-action="fullscreen"] .fs-label').forEach(s => { s.textContent = on ? '退出' : '全屏'; });
  /* 全屏后 #camViewport 尺寸变化不在 resize 里，这里补一次对齐 */
  if (document.getElementById('detLayer')) {
    fitDetLayer();
    detTickFn();
  }
});
setInterval(() => {
  const el = $('#camTimecode');
  if (el) {
    const now = new Date();
    el.textContent = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
  }
}, 1000);
  } /* end global listeners: 只绑定一次 */

  /* 每次进入控制台（含退出后重新登录）都重新绑定外壳并拉取数据 */
$('#bellBtn').addEventListener('click', () => { state.page = 'alerts'; location.hash = 'alerts'; window.scrollTo({ top: 0, behavior: 'instant' }); renderPage(); });

function saveCustomAvatar(file) {
  if (!file) return;
  if (!/^image\//.test(file.type)) { toast('请选择图片文件', '⚠️'); return; }
  const reader = new FileReader();
  reader.onload = () => {
    const img = new Image();
    img.onload = () => {
      const size = 128;
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = size;
      const ctx = canvas.getContext('2d');
      const side = Math.min(img.width, img.height) || 1;
      ctx.drawImage(img, (img.width - side) / 2, (img.height - side) / 2, side, side, 0, 0, size, size);
      const dataUrl = canvas.toDataURL('image/jpeg', 0.9);
      apiSend('PATCH', '/api/auth/me', { avatar_data_url: dataUrl })
        .then(user => {
          syncStoredUser(user);
          paintUserChrome();
          closeUserMenu();
          toast('头像已更新', '✅');
        })
        .catch(err => apiErr(err));
    };
    img.onerror = () => toast('这张图读不出来，换一张试试', '⚠️');
    img.src = reader.result;
  };
  reader.readAsDataURL(file);
}

const userWrap = document.querySelector('.user-wrap');
const avatarBtnEl = $('#avatarBtn');
const sideUserEl = $('#sideUser');
const userMenuEl = $('#userMenu');
const renameForm = $('#menuRenameForm');
const closeUserMenu = () => {
  if (!userMenuEl || userMenuEl.hidden) return;
  userMenuEl.hidden = true;
  userMenuEl.classList.remove('from-side');
  userMenuEl.style.left = '';
  userMenuEl.style.bottom = '';
  if (renameForm) renameForm.hidden = true;
  if (avatarBtnEl) avatarBtnEl.setAttribute('aria-expanded', 'false');
  if (sideUserEl) sideUserEl.setAttribute('aria-expanded', 'false');
};
/* fromSide：从左下角头像打开，菜单贴到侧栏右侧、与头像底对齐 */
const openUserMenu = (fromSide) => {
  userMenuEl.classList.toggle('from-side', !!fromSide);
  if (fromSide) {
    const bar = document.getElementById('sidebar');
    const anchor = sideUserEl.getBoundingClientRect();
    const left = (bar ? bar.getBoundingClientRect().right : anchor.right) + 10;
    userMenuEl.style.left = `${Math.round(left)}px`;
    userMenuEl.style.bottom = `${Math.max(12, Math.round(window.innerHeight - anchor.bottom))}px`;
  } else {
    userMenuEl.style.left = '';
    userMenuEl.style.bottom = '';
  }
  userMenuEl.hidden = false;
  if (renameForm) renameForm.hidden = true;
  if (avatarBtnEl) avatarBtnEl.setAttribute('aria-expanded', String(!fromSide));
  if (sideUserEl) sideUserEl.setAttribute('aria-expanded', String(!!fromSide));
};
if (avatarBtnEl && userMenuEl) {
  paintUserChrome();
  avatarBtnEl.addEventListener('click', e => {
    e.stopPropagation();
    if (userMenuEl.hidden || userMenuEl.classList.contains('from-side')) openUserMenu(false);
    else closeUserMenu();
  });
  if (sideUserEl) {
    sideUserEl.addEventListener('click', e => {
      e.stopPropagation();
      if (userMenuEl.hidden || !userMenuEl.classList.contains('from-side')) openUserMenu(true);
      else closeUserMenu();
    });
  }
  document.addEventListener('click', e => {
    if (sideUserEl && sideUserEl.contains(e.target)) return;
    if (userWrap && !userWrap.contains(e.target)) closeUserMenu();
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') closeUserMenu();
  });

  const avatarPick = $('#menuAvatarPick');
  const avatarFile = $('#avatarFile');
  if (avatarPick && avatarFile) {
    avatarPick.addEventListener('click', () => avatarFile.click());
    avatarFile.addEventListener('change', () => {
      saveCustomAvatar(avatarFile.files && avatarFile.files[0]);
      avatarFile.value = '';
    });
  }

  const renameBtn = $('#menuRename');
  const renameInput = $('#menuRenameInput');
  if (renameBtn && renameForm && renameInput) {
    renameBtn.addEventListener('click', () => {
      renameForm.hidden = !renameForm.hidden;
      if (!renameForm.hidden) {
        renameInput.value = userDisplayName();
        renameInput.focus();
        renameInput.select();
      }
    });
    renameForm.addEventListener('submit', async e => {
      e.preventDefault();
      const next = (renameInput.value || '').trim();
      if (next.length < 2 || next.length > 16) { toast('显示昵称需 2～16 个字', '⚠️'); return; }
      try {
        const user = await apiSend('PATCH', '/api/auth/me', { display_name: next });
        syncStoredUser(user);
        paintUserChrome();
        closeUserMenu();
        toast('显示昵称已更新', '✅');
      } catch (err) { apiErr(err); }
    });
    renameForm.addEventListener('click', e => e.stopPropagation());
  }

  const menuPassword = $('#menuPassword');
  if (menuPassword) {
    menuPassword.addEventListener('click', () => {
      closeUserMenu();
      openModal(`<h3>修改密码</h3><p class="modal-sub">修改成功后需要重新登录。</p>
        <div class="field"><label>当前密码</label><input id="pwdCurrent" type="password" autocomplete="current-password" /></div>
        <div class="field"><label>新密码（至少 6 位）</label><input id="pwdNew" type="password" autocomplete="new-password" /></div>
        <div class="field"><label>确认新密码</label><input id="pwdConfirm" type="password" autocomplete="new-password" /></div>
        <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="save-password">确认修改</button></div>`);
    });
  }

  const menuLogout = $('#menuLogout');
  if (menuLogout) {
    menuLogout.addEventListener('click', () => {
      closeUserMenu();
      if (window.__pwLogoutHook) window.__pwLogoutHook();
    });
  }
}
initSidebar();

/* ---------- 启动 ---------- */
const initial = location.hash.replace('#', '');
if (NAV.some(n => n.id === initial)) state.page = initial;
renderPage();
loadBackend();
connectWs();
if (state.page === 'env' && !isMockMode()) {
  ensureSensorPoller();
  if (sensorPoller && !sensorPoller.isInFlight()) sensorPoller.refresh();
  loadSensorSeries();
}
if (state.page === 'env' || state.page === 'live') ensureEnvData();
dateRolloverTimer = setInterval(() => {
  if (!syncToday()) return;
  const refresh = () => {
    if (state.page === 'live' || state.page === 'alerts' || state.page === 'home') renderPage();
  };
  if (authToken() && !isMockMode()) loadRecordings().catch(() => {}).finally(refresh);
  else refresh();
}, 60 * 1000);

}

export function teardownConsole() {
  if (sensorPoller) { sensorPoller.stop(); sensorPoller = null; }
  sensorPollIntervalMs = 0;
  wsConnected = false;
  clearTimeout(sensorDomTimer); sensorDomTimer = null;
  if (sensorSeriesController) { sensorSeriesController.abort(); sensorSeriesController = null; }
  envSeriesSeq++;
  if (envSeriesController) { envSeriesController.abort(); envSeriesController = null; }
  clearTimeout(wsRetry); clearTimeout(wsTimer); clearTimeout(eventsRefreshTimer); clearTimeout(devicesRefreshTimer);
  eventsRefreshTimer = null; devicesRefreshTimer = null;
  clearInterval(detTimer); clearInterval(detTick); clearInterval(replayTimer);
  clearInterval(dateRolloverTimer); dateRolloverTimer = null;
  detTick = null;
  detBuf = [];
  wsRetry = null; wsTimer = null;
  if (wsConn) { try { wsConn.onclose = null; wsConn.close(); } catch (e) { /* 忽略 */ } wsConn = null; }
  if (sensorChart) { sensorChart.dispose(); sensorChart = null; }
  if (envChart) { envChart.dispose(); envChart = null; }
}
