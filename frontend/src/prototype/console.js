/* eslint-disable no-unused-vars, no-useless-assignment */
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

/* 系统健康：只列后端能真实查到的项；首版没有接口的项标「未接入」，不编数值 */
const SYSTEM = {
  api:    { name: '后端服务', ok: true,  detail: '—' },
  camera: { name: '摄像头',   ok: false, detail: '—' },
  sensor: { name: '传感器节点', ok: null, detail: '—' },
  device: { name: '智能设备', ok: null, detail: '—' },
  mqtt:   { name: 'MQTT 接入', ok: null, detail: '首版不开放接入状态查询' },
  ai:     { name: 'AI 推理',   ok: null, detail: '首版不开放推理指标' },
  storage:{ name: '录像存储',  ok: null, detail: '首版不开放磁盘容量上报' },
  host:   { name: '主机状态',  ok: null, detail: '首版不做主机状态上报' }
};

const SCENES = {
  living: { name: '客厅', cat: 'cat_1', state: '画面中检测到猫 · 食盆区', ai: '猫 · 检测框', box: { left: '38%', top: '37%', width: '16%', height: '27%' }, pose: 'sit', cx: 330, cy: 186, cs: 1.05 }
};

const NAV = [
  { id: 'home', label: '首页', icon: 'home', title: '首页' },
  { id: 'live', label: '实时监控', icon: 'live', title: '实时监控' },
  { id: 'replay', label: '回放与标记', icon: 'replay', title: '回放与标记' },
  { id: 'alerts', label: '事件与告警', icon: 'alert', title: '事件与告警' },
  { id: 'history', label: '历史记录', icon: 'history', title: '历史与活动记录' },
  { id: 'cats', label: '猫档案', icon: 'cat', title: '猫档案' },
  { id: 'env', label: '环境与盆重', icon: 'env', title: '环境与盆重' },
  { id: 'devices', label: '设备与授权', icon: 'device', title: '设备与授权' },
  { id: 'settings', label: '阈值与 ROI', icon: 'gear', title: '阈值与 ROI' },
  { id: 'profile', label: '个人中心', icon: 'user', title: '个人中心' }
];

/* 事件：字段对齐 api.md —— type / cat_id / identity / confidence / weight_change_g
   真实数据来自 GET /api/events + GET /api/alerts（loadBackend），不预置演示事件 */
const EVENTS = [];

const MARK_TYPES = { '全部': 'chip-gray', '进食': 'chip-orange', '饮水': 'chip-blue', '异常': 'chip-rose' };
const TYPE_COLOR = { '进食': '#2B82C9', '饮水': '#4E86C4', '异常': '#E06C7A' };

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
    good: '低水阈值 150 g', data: [] }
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
  ac_cool: ['空调制冷 26 °C', '需空调已授权'],
  fan1: ['风扇 1 档', '需风扇已授权'],
  humi_low: ['加湿器低档', '需加湿器已授权'],
  dehumi: ['除湿机开启', '需除湿机已授权'],
  notice: ['仅提示，不自动执行', '不实现自动加粮/补水机构']
};
/* 自动规则：来自 GET /api/auto-rules，不预置演示规则 */
const RULES = [];
function ruleCond(r) {
  const [name, unit, , extra] = RULE_KIND[r.kind] || RULE_KIND.temp;
  return `${name} ${r.op} ${r.val} ${unit}${extra ? ' ' + extra : ''}`;
}
function ruleAct(r) {
  const a = RULE_ACT[r.act] || RULE_ACT.notice;
  return { act: a[0], need: a[1] };
}
function nowHM() {
  const d = new Date();
  return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
}
function ruleModal(rule) {
  const r = rule || { id: '', kind: 'temp', op: '>', val: 30, act: 'ac_cool' };
  const kindOpts = Object.keys(RULE_KIND).map(k => `<option value="${k}" ${r.kind === k ? 'selected' : ''}>${RULE_KIND[k][0]}</option>`).join('');
  const actOpts = Object.keys(RULE_ACT).map(k => `<option value="${k}" ${r.act === k ? 'selected' : ''}>${RULE_ACT[k][0]}</option>`).join('');
  openModal(`<h3>${rule ? '编辑自动规则' : '新增自动规则'}</h3><p class="modal-sub">规则只在对应设备已授权时执行；食盆/水盆不足只会提示，不会自动补粮补水。</p>
    <div class="row" style="gap:10px;align-items:flex-start">
      <div class="field" style="flex:1;min-width:0"><label>监测条件</label><select id="ruleKind">${kindOpts}</select></div>
      <div class="field" style="flex:0 0 86px"><label>比较</label><select id="ruleOp"><option value=">" ${r.op === '>' ? 'selected' : ''}>大于</option><option value="<" ${r.op === '<' ? 'selected' : ''}>小于</option></select></div>
      <div class="field" style="flex:0 0 104px"><label>数值</label><input id="ruleVal" type="number" value="${r.val}" /></div>
    </div>
    <div class="field"><label>执行动作</label><select id="ruleAct">${actOpts}</select></div>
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
    <div class="field"><label>单次${d.id === 'pet_feeder' ? '出粮量' : '出水量'}</label><select id="limPer">${perOpts}</select></div>
    <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="save-limits" data-id="${d.id}">保存</button></div>`);
}

/* 阈值与 ROI（默认值对齐 contracts） */
const THRESHOLDS = {
  temp_min: 18, temp_max: 30, humi_min: 30, humi_max: 70,
  food_low: 80, water_low: 150, offline: 30, cam_stall: 15, retention: 7, bitrate: 3.0, smoke: 1500
};
const ROI = {
  feeder: { x: 14, y: 66, w: 18, h: 22 },
  water: { x: 34, y: 64, w: 18, h: 24 }
};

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
  alertType: '全部',
  histRange: '7d',
  histCat: 'all',
  histKind: 'all',
  histLoading: false,
  histFail: false,
  events: JSON.parse(JSON.stringify(EVENTS)),
  selectedCat: 'cat_1',
  envMetric: 'temp',
  envRange: 'today',
  devices: JSON.parse(JSON.stringify(DEVICE_DATA)),
  rules: JSON.parse(JSON.stringify(RULES)),
  commands: JSON.parse(JSON.stringify(COMMANDS)),
  limits: {
    pet_feeder: { daily: 3, per: 15, used: 1, unit: 'g', opts: [5, 10, 15] },
    water_fountain: { daily: 6, per: 100, used: 2, unit: 'mL', opts: [50, 100, 150] }
  },
  care: JSON.parse(JSON.stringify(CARE_ITEMS)),
  recordings: [],
  activities: [],
  telemetry: [],
  sensors: [],
  health: null,
  backendAt: 0,
  thresholds: Object.assign({}, THRESHOLDS),
  roi: JSON.parse(JSON.stringify(ROI)),
  prefs: { eat: true, water: true, identity: true, offline: true, dnd: false },
  me: null,
  folds: { 'env-bowl': true, cmds: true, clips: true, prefs: true }
};

/* 默认折叠区：只留一行标题与摘要 */
function fold(id, title, hint, inner) {
  return `<details class="fold" data-fold="${id}" ${state.folds[id] ? 'open' : ''}>
    <summary><span class="fold-title">${title}</span><span class="fold-hint">${hint}</span><span class="fold-chev">›</span></summary>
    <div class="fold-body">${inner}</div>
  </details>`;
}
function bindFolds() {
  document.querySelectorAll('#pageArea details[data-fold]').forEach(d => {
    d.addEventListener('toggle', () => { state.folds[d.dataset.fold] = d.open; });
  });
}

/* ---------- 工具 ---------- */
const $ = (sel, root = document) => root.querySelector(sel);
const pad = n => String(n).padStart(2, '0');
const fmtSec = sec => `${pad(Math.floor(sec / 3600))}:${pad(Math.floor(sec % 3600 / 60))}:${pad(Math.floor(sec % 60))}`;
const toSec = t => (+t.split(':')[0]) * 3600 + (+t.split(':')[1]) * 60;

/* ---------- 日期与按天数据 ---------- */
const TODAY = (() => {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
})();
const shiftDate = (d, n) => {
  const t = new Date(d + 'T00:00:00');
  t.setDate(t.getDate() + n);
  return `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}`;
};
const mdLabel = d => `${+d.slice(5, 7)}/${+d.slice(8, 10)}`;
const dayLabel = d => d === TODAY ? '今天' : d === shiftDate(TODAY, -1) ? '昨天'
  : d === shiftDate(TODAY, -2) ? '前天' : `${mdLabel(d)} 周${'日一二三四五六'[new Date(d + 'T00:00:00').getDay()]}`;

state.replayDate = TODAY;
state.alertDate = TODAY;
state.retentionDays = 7;
state.catQuery = '';
state.events.forEach(e => { e.date = TODAY; });

/* 按天取真实数据：事件来自 GET /api/events，录像分段来自 GET /api/recordings。
   后端没有这一天的记录就返回空数组，前端显示空态，不再按日期 hash 编造。 */
function dayEvents(date) {
  return state.events.filter(e => (e.date || TODAY) === date).sort((a, b) => a.sec - b.sec);
}

/* 某天的录像分段（同一时刻多路摄像头合并成一段，只要有一路有文件就算有录像） */
function daySegments(date) {
  const list = [];
  state.recordings.forEach(r => {
    const s = tsParts(r.start_ts_ms), e = tsParts(r.end_ts_ms);
    if (s.date !== date) return;
    if (list.some(x => x.from <= s.sec && x.to >= e.sec)) return;
    list.push({ from: s.sec, to: e.sec, cam: r.camera_id, ok: !!r.available, id: r.id, url: r.play_url || null });
  });
  list.sort((a, b) => a.from - b.from);
  return list;
}

/* 录像缺口：同一头尾相接的分段之间空出超过 60 秒就算缺口 */
function dayGaps(date) {
  const segs = daySegments(date);
  if (!segs.length) return [];
  const gaps = [];
  for (let i = 1; i < segs.length; i++) {
    const d = segs[i].from - segs[i - 1].to;
    if (d > 60) gaps.push({ start: fmtSec(segs[i - 1].to).slice(0, 5), end: fmtSec(segs[i].from).slice(0, 5), reason: `连续 ${Math.round(d / 60)} 分钟没有录像分段` });
  }
  return gaps;
}
const momentOf = (evs, sec) => {
  let best = null, bestD = 1e9;
  evs.forEach(e => { const d = Math.abs(e.sec - sec); if (d < bestD) { bestD = d; best = e; } });
  return bestD <= 150 ? best : null;
};
const esc = s => String(s).replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
const unreadCount = () => state.events.filter(e => !e.read && e.type === '异常').length;
const catName = id => (CATS[id] ? CATS[id].name : '未识别');

/* ===== 历史与活动记录 ===== */
const HIST_KIND = {
  act: ['活动', 'chip-blue'],
  eat: ['进食', 'chip-sage'],
  water: ['饮水', 'chip-blue'],
  alert: ['异常', 'chip-rose'],
  dev: ['设备', 'chip-gray']
};
/* 切筛选时的骨架占位：数据本身来自 state，不重新打后端 */
function loadHist() {
  state.histLoading = true;
  renderPage();
  setTimeout(() => { state.histLoading = false; renderPage(); }, 260);
}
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

function toast(text, emoji = '🐾') {
  const el = document.createElement('div');
  el.className = 'toast';
  el.innerHTML = `<span class="t-emoji">${emoji}</span><span>${esc(text)}</span>`;
  $('#toastStack').appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transform = 'translateY(6px)'; el.style.transition = '.25s'; setTimeout(() => el.remove(), 260); }, 2800);
}

function openModal(html) {
  $('#modal').innerHTML = html;
  $('#modalBackdrop').hidden = false;
}
function closeModal() { $('#modalBackdrop').hidden = true; }

function confChip(v) {
  const cls = v >= 0.8 ? '' : v >= 0.6 ? 'mid' : 'low';
  return `<span class="conf"><span class="conf-track"><span class="conf-fill ${cls}" style="width:${Math.round(v * 100)}%"></span></span>${Math.round(v * 100)}%</span>`;
}

function healthChip(key) {
  const s = SYSTEM[key];
  return `<span class="health-chip ${s.ok ? '' : 'down'}"><i></i><b>${s.name}</b><em>${s.ok ? '正常' : '异常'}</em></span>`;
}

/* ---------- 图表 ---------- */
const METRIC_FIELD = { temp: 'temp_c', humi: 'humidity', food: 'food_g', water: 'water_g' };
/* 按时间槽取真实遥测：今天按小时 24 格，7 天 / 30 天按天，没读数的格子留 null */
function metricSeries(metric, range) {
  const field = METRIC_FIELD[metric];
  const n = range === 'today' ? 24 : range === '7d' ? 7 : 30;
  const slots = new Array(n).fill(null);
  const todayStart = new Date(TODAY + 'T00:00:00').getTime();
  (state.telemetry || []).forEach(r => {
    const v = r[field];
    if (v === null || v === undefined) return;
    const d = new Date(r.ts_ms);
    if (range === 'today') {
      const dd = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
      if (dd === TODAY) slots[d.getHours()] = +v;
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
  return `低水阈值 ${th.water_low} g`;
}
function metricLabels(range) {  if (range === 'today') return Array.from({ length: 24 }, (_, i) => `${pad(i)}:00`);
  const n = range === '7d' ? 7 : 30;
  return Array.from({ length: n }, (_, i) => {
    const d = shiftDate(TODAY, -(n - 1 - i));
    return range === '7d' ? `周${'日一二三四五六'[new Date(d + 'T00:00:00').getDay()]}` : mdLabel(d);
  });
}

function lineChart(metric, range) {
  const m = ENV_METRICS[metric];
  const values = metricSeries(metric, range);
  const labels = metricLabels(range);
  const real = values.map((v, i) => ({ v, i })).filter(p => p.v !== null);
  if (real.length < 2) {
    return `<div class="empty" style="padding:44px 0">${real.length ? '这个区间只有 1 个读数，画不出趋势' : '后端还没有这一时段的遥测数据（/api/telemetry/series 返回空）'}</div>`;
  }
  const vals = real.map(p => p.v);
  const lo = Math.min(m.min, ...vals), hi = Math.max(m.max, ...vals);
  const W = 860, H = 280, pl = 48, pr = 20, pt = 24, pb = 34;
  const cw = W - pl - pr, ch = H - pt - pb;
  const yOf = v => pt + ch - (v - lo) / (hi - lo) * ch;
  const xOf = i => pl + (values.length === 1 ? cw / 2 : i * cw / (values.length - 1));
  const pts = real.map(p => [xOf(p.i), yOf(p.v)]);
  const d = pts.map((p, i) => `${i ? 'L' : 'M'} ${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(' ');
  const area = `${d} L ${pts[pts.length - 1][0].toFixed(1)} ${pt + ch} L ${pts[0][0].toFixed(1)} ${pt + ch} Z`;
  const gid = nextId('ar');
  const bandTop = yOf(Math.min(m.band[1], hi));
  const bandBot = yOf(Math.max(m.band[0], lo));
  const grid = [0, .25, .5, .75, 1].map(f => {
    const v = lo + (hi - lo) * (1 - f);
    const y = pt + ch * f;
    return `<line x1="${pl}" y1="${y}" x2="${W - pr}" y2="${y}" stroke="#E2EBF3" stroke-width="1"/><text x="${pl - 10}" y="${y + 4}" text-anchor="end" font-size="11" fill="#92A5B8">${v >= 100 ? Math.round(v) : v.toFixed(1)}</text>`;
  }).join('');
  const step = values.length === 24 ? 4 : values.length === 7 ? 1 : 5;
  const xTicks = labels.map((l, i) => {
    if (i % step !== 0 && i !== values.length - 1) return '';
    return `<text x="${xOf(i)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#92A5B8">${l}</text>`;
  }).join('');
  const dots = pts.map((p, i) => `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="${i === pts.length - 1 ? 4.5 : 2.5}" fill="#fff" stroke="${m.color}" stroke-width="2"/>`).join('');
  const hits = real.map((p, i) => `<rect class="chart-hit" data-i="${i}" data-val="${p.v}" data-label="${labels[p.i]}" data-x="${pts[i][0]}" data-y="${pts[i][1]}" x="${pts[i][0] - cw / Math.max(1, values.length) / 2}" y="${pt}" width="${Math.max(8, cw / Math.max(1, values.length))}" height="${ch}" fill="transparent"/>`).join('');
  return `<div class="chart-wrap" style="position:relative"><svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">
    <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="${m.color}" stop-opacity=".26"/><stop offset="1" stop-color="${m.color}" stop-opacity="0"/></linearGradient></defs>
    <rect x="${pl}" y="${bandTop}" width="${cw}" height="${Math.max(0, bandBot - bandTop)}" fill="${m.color}" opacity=".055" rx="6"/>
    ${grid}
    <path d="${area}" fill="url(#${gid})"/>
    <path d="${d}" fill="none" stroke="${m.color}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
    ${dots}${xTicks}${hits}
  </svg><div class="chart-tooltip" hidden></div></div>`;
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
    const rel = c.refs >= 5 ? '识别稳定' : c.refs >= 3 ? '识别偏弱' : '不可识别';
    return `<button class="cat-item ${state.selectedCat === c.id ? 'on' : ''}" data-action="select-cat" data-id="${c.id}">
      <span class="ci-avatar">${catAvatar(c.id)}</span>
      <span class="ci-body"><strong>${c.name}</strong><em>${c.refs} 张 · ${rel}</em></span>
      <i class="ci-dot" style="background:${col}"></i>
    </button>`;
  }).join('') : '<div class="empty" style="padding:16px 0;font-size:12px">没有匹配的猫</div>';
}

function momentBody(date, evs, sec) {
  const near = momentOf(evs, sec);
  const gaps = dayGaps(date);
  const t = fmtSec(sec).slice(0, 5);
  const inGap = gaps.find(g => sec >= toSec(g.start) && sec < toSec(g.end));
  const headChip = inGap ? '<span class="chip chip-rose">录像缺口</span>'
    : near ? `<span class="chip ${MARK_TYPES[near.type]}">${near.type}</span>`
    : '<span class="chip chip-gray">无事件</span>';
  const detail = inGap
    ? `<div class="moment-empty"><strong>这一段没有录像</strong><p>${inGap.start}–${inGap.end} ${inGap.reason}，画面跳过，事件仍然留在下面的列表里。</p></div>`
    : near
      ? `<article class="moment-now">
          <div class="row wrap" style="gap:8px;align-items:center"><strong class="num">${near.time}</strong>
            <span class="chip ${MARK_TYPES[near.type]}">${near.type}</span>
            <span class="chip chip-gray">猫 · 身份不确定</span></div>
          <p class="muted" style="margin:6px 0 0;font-size:12.5px;line-height:1.6">${esc(near.desc)}</p>
          <div class="ev-meta" style="margin-top:8px"><span>重量 ${near.weight}</span><span>置信度 ${Math.round(near.conf * 100)}%</span><span>${near.clip || '无片段'}</span></div>
        </article>`
      : `<div class="moment-empty"><strong>${t} 没有记录到事件</strong><p>画面继续往下走，出现异常时这里会自动换掉。</p></div>`;
  return `<div class="section-head"><div><h3>此刻 ${t}</h3><div class="sub">跟着播放位置变，往下翻是这一天的全部事件</div></div>${headChip}</div>
    ${detail}
    <div class="moment-list">
      ${evs.map(e => `<button class="moment-item ${near && near.id === e.id ? 'on' : ''}" data-action="open-event" data-id="${e.id}">
        <span class="mi-time num">${e.time}</span>
        <i class="dot" style="background:${TYPE_COLOR[e.type]}"></i>
        <span class="mi-title">${e.type === '异常' ? esc(e.title) : '疑似' + e.type}</span>
        <span class="mi-cat">猫 · 未归因</span>
      </button>`).join('')}
    </div>`;
}

const renderers = {};

renderers.home = () => {
  const feed = state.events.slice().sort((a, b) => b.sec - a.sec).slice(0, 5);
  const pending = unreadCount();
  const todayEvs = dayEvents(TODAY);
  const nUncertain = todayEvs.filter(e => e.identity === '不确定').length;
  const nEat = todayEvs.filter(e => e.type === '进食').length;
  const nWater = todayEvs.filter(e => e.type === '饮水').length;
  const nAbn = todayEvs.filter(e => e.type === '异常').length;
  const sysKeys = Object.keys(SYSTEM);
  const badCnt = sysKeys.filter(k => SYSTEM[k].ok === false).length;
  const naCnt = sysKeys.filter(k => SYSTEM[k].ok === null).length;
  const allOk = badCnt === 0;
  const latest = state.latest || null;
  const foodNow = latest && latest.food_g != null ? Math.round(latest.food_g) : null;
  const waterNow = latest && latest.water_g != null ? Math.round(latest.water_g) : null;
  return `<div class="page">
    <section class="hero">
      <div class="hero-copy">
        <div class="hero-status-line"><span class="status-dot" style="${allOk ? '' : 'background:var(--rose)'}"></span>${allOk ? '可查项全部正常' : badCnt + ' 项需要检查'}${naCnt ? ` · ${naCnt} 项首版未开放` : ''} · ${Object.keys(CATS).length} 只猫 · ${CAM.count ? CAM.count + ' 路摄像头' : '无摄像头'} · ${state.devices.filter(d => d.authorized).length}/${state.devices.length} 个设备已授权</div>
        <div class="hero-stats">
          <div class="hero-stat"><strong class="num">${todayEvs.length}</strong><span>事件</span></div>
          <div class="hero-stat"><strong class="num">${nUncertain}</strong><span>身份不确定</span></div>
          <div class="hero-stat"><strong class="num">${foodNow === null ? '—' : foodNow}<small style="font-size:12px"> g</small></strong><span>食盆</span></div>
          <div class="hero-stat"><strong class="num">${waterNow === null ? '—' : waterNow}<small style="font-size:12px"> g</small></strong><span>水盆</span></div>
        </div>
        <div class="hero-chart">
          <div class="hero-chart-head"><b>今日进食 / 饮水</b><span>进食 ${nEat} · 饮水 ${nWater} · 异常 ${nAbn}</span></div>
          <div class="hero-bars">
            ${Array.from({ length: 24 }, (_, h) => {
              const evs = todayEvs.filter(e => Math.floor(e.sec / 3600) === h);
              const seg = evs.map(e => `<i class="${e.type === '进食' ? 'food' : e.type === '饮水' ? 'water' : 'abn'}" title="${e.time} ${e.type}"></i>`).join('');
              return `<div class="hero-bar">${seg || '<i class="none"></i>'}</div>`;
            }).join('')}
          </div>
          <div class="hero-bars-axis"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>
        </div>
      </div>
      <div class="hero-art" id="homeCam">
        ${sceneArt('living', 'cat_1', { pose: 'sit', cx: 330, cy: 186, cs: 1.05 })}
        <div class="hero-live"><i style="${CAM.online ? '' : 'background:var(--rose)'}"></i> ${CAM.online ? 'LIVE' : '离线'} · ${CAM.name}</div>
        <div class="vp-tools">
          <button class="vp-tool" data-action="fullscreen" data-target="homeCam">${I.expand}<span class="fs-label">全屏</span></button>
        </div>
      </div>
    </section>

    <div class="grid-2" style="margin-top:24px">
      <section>
        <div class="section-head"><div><h2>今日事件</h2><div class="sub">自动标记的进食 / 饮水 / 异常，点开跳到回放</div></div><button class="link-btn" data-action="nav" data-page="replay">看回放 ${I.arrow}</button></div>
        <div class="timeline">
          ${feed.length ? feed.map(e => `<button class="tl-item ${e.type === '进食' ? 'blue' : e.type === '饮水' ? 'blue' : 'rose'}" style="background:none;text-align:left;width:100%;padding:0 0 20px" data-action="open-event" data-id="${e.id}">
            <div class="tl-time num">${e.time} · ${e.type}${e.identity === '不确定' ? ' · 身份不确定' : ''}</div>
            <div class="tl-title" style="display:flex;gap:10px;align-items:center">${esc(e.desc.split('；')[0])}</div>
            <div class="tl-desc">猫 · 身份不确定 · 重量 ${e.weight} · 置信度 ${Math.round(e.conf * 100)}%</div>
          </button>`).join('') : '<div class="empty">后端暂无事件记录（/api/events 返回 0 条）</div>'}
        </div>
      </section>

      <section class="card card-focus">
        <div class="section-head" style="margin-bottom:14px"><div><h2>系统健康</h2><div class="sub">只显示后端真实可查的项，首版不提供的标「未接入」</div></div><span class="chip ${allOk ? 'chip-sage' : 'chip-rose'}">${allOk ? '可查项正常' : badCnt + ' 项异常'}</span></div>
        ${sysKeys.map(k => `<div class="row-between" style="padding:9px 0;border-bottom:1px solid var(--line)">
          <div class="row" style="gap:8px"><span class="dot" style="background:${SYSTEM[k].ok === true ? 'var(--sage)' : SYSTEM[k].ok === false ? 'var(--rose)' : 'var(--line-2, #D6DEE8)'}"></span><strong style="font-size:12.5px">${SYSTEM[k].name}</strong></div>
          <span class="faint" style="font-size:11.5px">${SYSTEM[k].ok === null ? `<span class="chip chip-gray" style="margin-right:6px">未接入</span>${SYSTEM[k].detail}` : SYSTEM[k].detail}</span>
        </div>`).join('')}
        <div class="row" style="margin-top:16px;gap:14px">
          <button class="btn btn-primary" style="flex:1" data-action="nav" data-page="live">${I.cam} 看实时画面</button>
          <button class="btn btn-ghost" data-action="nav" data-page="alerts">处理事件</button>
        </div>
        ${pending ? `<button class="peace-note" data-action="nav" data-page="alerts">还有 ${pending} 条事件未读，收在「事件与告警」 ${I.arrow}</button>` : ''}
      </section>
    </div>
  </div>`;
};

renderers.live = () => {
  const s = SCENES.living;
  const feed = state.events.slice().sort((a, b) => b.sec - a.sec).slice(0, 4);
  const online = state.camOnline;
  return `<div class="page">
    <div class="row-between wrap" style="margin-bottom:18px">
      <div class="tabs"><button class="active">${CAM.name}</button></div>
      <div class="row" style="gap:14px">
        <span class="chip ${online ? 'chip-sage' : 'chip-rose'}"><span class="dot" style="background:${online ? 'var(--sage)' : 'var(--rose)'}"></span> ${online ? '在线 · RTSP 已连' : '离线'}</span>
        <span class="faint" style="font-size:12px">离线/在线状态来自 GET /api/cameras 与心跳，页面不做模拟开关</span>
      </div>
    </div>

    <div class="cam-layout">
      <section class="card card-focus cam-stage">
        <div class="cam-viewport" id="camViewport">
          ${online ? `${sceneArt('living', 'cat_1', { pose: s.pose, cx: s.cx, cy: s.cy, cs: s.cs })}
          <div class="cam-scanline"></div>
          <div class="cam-overlay-top">
            <div class="cam-live"><i></i> LIVE · ${s.name}</div>
            <div class="cam-timecode" id="camTimecode">2026-12-23 15:39:58</div>
          </div>
          <div class="ai-box" style="${Object.entries(s.box).map(([k, v]) => `${k}:${v}`).join(';')}">
            <span class="ai-box-label">${s.ai}</span>
          </div>
          <div class="det-layer" id="detLayer"></div>`
          : `<div class="cam-offline">
              <div><div class="off-ico">📵</div><strong>摄像头离线</strong>
              <p>最后在线 ${CAM.offlineSince}（MQTT 心跳超时 30 s）<br>该时段没有录像，恢复后自动续录</p></div>
            </div>`}
          <div class="vp-tools">
            <button class="vp-tool" data-action="fullscreen" data-target="camViewport">${I.expand}<span class="fs-label">全屏</span></button>
          </div>
        </div>
        <div class="cam-controls">
          <div class="cam-ctrl-group">
            <button class="ctrl-btn" data-action="snapshot" title="抓一帧">${I.cam}</button>
            <button class="ctrl-btn" data-action="nav" data-page="replay" title="回放">${I.replay}</button>
            <span class="faint" style="font-size:12px;margin-left:4px">${online ? '目标框为 ROI 内检测结果（推理指标首版不开放）' : '无视频流 · 页面保留占位与最后在线时间'}</span>
          </div>
          <button class="link-btn" data-action="nav" data-page="replay">回放看细节 ${I.arrow}</button>
        </div>
      </section>

      <div class="cam-side">
        <section>
          <div class="section-head"><div><h3>AI 实时播报</h3><div class="sub">${online ? s.state : '摄像头离线，事件流暂停'}</div></div><span class="chip ${online ? 'chip-sage' : 'chip-gray'}">${online ? '识别中' : '已暂停'}</span></div>
          ${feed.map(e => `<div class="ai-feed-item"><span class="t num">${e.time}</span><p>${esc(e.title || e.type)} · 猫 · 身份不确定 · ${Math.round(e.conf * 100)}%
            ${e.identity === '不确定' ? '<br><span class="faint" style="font-size:11px">身份不确定，仅记录整体重量</span>' : ''}</p></div>`).join('') || '<div class="empty" style="padding:12px 0">暂无事件</div>'}
        </section>
      </div>
    </div>
  </div>`;
};

renderers.replay = () => {
  const date = state.replayDate;
  const evs = dayEvents(date);
  const gaps = dayGaps(date);
  const filtered = evs.filter(e => state.replayType === '全部' || e.type === state.replayType);
  const pct = state.replaySec / 86400 * 100;
  return `<div class="page">
    <div class="day-bar">
      <div class="day-quick">
        ${[['今天', TODAY], ['昨天', shiftDate(TODAY, -1)], ['前天', shiftDate(TODAY, -2)]].map(([label, d]) =>
          `<button class="day-chip ${date === d ? 'on' : ''}" data-action="day-set" data-date="${d}">${label}</button>`).join('')}
        <details class="day-more">
          <summary>近 30 天 ${I.chevD}</summary>
          <div class="day-menu">
            ${Array.from({ length: 30 }, (_, i) => {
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

    <div class="replay-layout">
      <div class="stack" style="gap:18px">
        <section class="card card-focus" style="padding:16px">
          <div class="replay-player" id="replayStage">
            ${(() => {
              const seg = daySegments(date).find(s => state.replaySec >= s.from && state.replaySec <= s.to);
              if (seg && seg.url) {
                return `<video class="replay-video" src="${API_BASE + seg.url}${seg.url.includes('?') ? '&' : '?'}token=${encodeURIComponent(authToken())}" controls playsinline preload="metadata"></video>`;
              }
              return `${sceneArt('living', 'cat_1', { pose: 'sit', cx: 330, cy: 186, cs: 1.05 })}
              <div class="replay-noseg">
                <strong>${seg ? '这一段没有可用录像文件' : '当前时刻不在任何录像分段内'}</strong>
                <span>${seg ? '分段记录存在，但 storage/recordings 下没有对应 mp4（available=false）' : '/api/recordings 里这一天的分段没有覆盖到该时间点'}</span>
              </div>`;
            })()}
            <div class="cam-overlay-top"><div class="cam-live" style="background:rgba(20,36,54,.64)">回放 · ${mdLabel(date)} · ${CAM.name}</div><div class="cam-timecode" id="replayClock">${fmtSec(state.replaySec).slice(0, 5)}</div></div>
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
            <button class="btn btn-ghost btn-sm" data-action="snapshot">抓一帧</button>
          </div>
        </section>

        <section>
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
            : `<div class="faint" style="margin-top:8px;font-size:11.5px">${daySegments(date).length ? '这一天没有录像缺口，分段完整。' : '这一天没有任何录像分段（/api/recordings 里没有该日期的文件），时间轴上不显示缺口块。'}</div>`}
        </section>
      </div>

      <section class="moment-side">
        <div id="momentBody">${momentBody(date, evs, state.replaySec)}</div>
      </section>
    </div>

    <section class="mark-section">
      <div class="section-head">
        <div><h2>事件标记</h2><div class="sub">${mdLabel(date)} 共 ${evs.length} 条 · 点一条跳到那一刻</div></div>
        <div class="pill-tabs">${Object.keys(MARK_TYPES).map(t => `<button class="${state.replayType === t ? 'active' : ''}" data-action="replay-type" data-type="${t}">${t}</button>`).join('')}</div>
      </div>
      <div class="mark-list">
          ${filtered.map(e => {
            const conf = Math.round(e.conf * 100);
            const note = e.type === '异常' ? '' : e.identity === '不确定' ? `最高 ${conf}%，未达 72% 阈值` : `${conf}%`;
            const chipText = e.type === '异常' ? (e.tag || '异常') : '猫 · 身份不确定';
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
                  <span class="mark-thumb">${sceneArt('living', e.cat || 'cat_1', { pose: 'sit', cx: 330, cy: 186, cs: 1.05 })}<b class="mark-play">▶</b>${e.dur ? `<em>${e.dur}</em>` : ''}</span>
                </div>
              </div>
            </div>`;
          }).join('') || '<div class="empty">这一天没有这类事件</div>'}
      </div>
    </section>
  </div>`;
};
renderers.alerts = () => {
  const date = state.alertDate;
  const dayList = dayEvents(date).filter(e => e.type === '异常');
  const list = dayList.filter(e => state.alertFilter === 'all' || (state.alertFilter === 'pending' ? !e.read : e.read));
  const pending = dayList.filter(e => !e.read).length;
  const filters = [['all', '全部'], ['pending', '未读'], ['read', '已读']];
  const prefs = [
    ['eat', '进食记录', '只记到事件与回放，不进本列表'],
    ['water', '饮水记录', '只记到事件与回放，不进本列表'],
    ['identity', '身份不确定事件', '单独标出，不强行归到某只猫'],
    ['offline', '摄像头 / 设备离线', 'MQTT 心跳超时 30 s 触发（只针对设备）'],
    ['dnd', '免打扰时段 23:00–07:00', '非紧急事件静默记录，仍可在列表查看']
  ];
  return `<div class="page">
    <div class="alert-summary"><strong class="num">${pending}</strong> 条未读 · ${dayLabel(date)}（${mdLabel(date)}）共 ${dayList.length} 条异常</div>

    <div class="alert-layout" style="margin-top:18px">
      <div class="stack">
        <div class="filter-bar">
          <div class="seg">${filters.map(([k, v]) => `<button class="${state.alertFilter === k ? 'active' : ''}" data-action="alert-filter" data-filter="${k}">${v}${k === 'pending' && pending ? ` ${pending}` : ''}</button>`).join('')}</div>
          <div class="filter-right">
            <label class="date-mini"><input type="date" id="alertDate" value="${date}" min="${shiftDate(TODAY, -(state.retentionDays - 1))}" max="${TODAY}" /><span class="faint">${dayLabel(date)}</span></label>
            <button class="link-btn" data-action="mark-all">全部标为已读</button>
          </div>
        </div>
        <div class="alert-list">${list.map(e => `<article class="alert-card ${e.read ? 'done' : 'unread'} level-${e.type === '异常' ? 'high' : e.type === '进食' ? 'low' : 'mid'}">
          <div class="alert-head">
            <span class="alert-ico">${e.type === '进食' ? '🍚' : e.type === '饮水' ? '💧' : '⚠️'}</span>
            <h3>${esc(e.title || e.type)}</h3>
            ${e.identity === '不确定' ? '<span class="chip chip-amber">身份不确定</span>' : '<span class="chip-ghost"></span>'}
            <span class="alert-time num">${e.time}${e.read ? '' : ' · 未读'}</span>
            <span class="chip ${MARK_TYPES[e.type]}">${e.type}</span>
            <div class="alert-actions">
              <button class="btn btn-soft btn-sm" data-action="event-detail" data-id="${e.id}">详情</button>
              <button class="btn btn-soft btn-sm" data-action="open-event" data-id="${e.id}">回放 ${I.arrow}</button>
            </div>
          </div>
        </article>`).join('') || '<div class="empty">这一天没有这类事件 🐾</div>'}</div>
      </div>

      <div>
        ${fold('prefs', '提醒项', '本机偏好 · 后端暂未存这一组开关', `${prefs.map(([k, title, desc]) => `<div class="switch-row"><div><strong>${title}</strong><span>${desc}</span></div><button class="switch ${state.prefs[k] ? 'on' : ''}" data-action="pref" data-key="${k}" aria-label="${title}"></button></div>`).join('')}
        <p class="fold-foot">这组开关只作用于本机页面显示（存在浏览器里）；要跨设备生效需要后端在 /api/settings 里加 reminder_prefs 字段。断网/离线会自动重连并补记事件；烟雾传感器已纳入第一版（critical 告警 + 回放标 anomaly_smoke），漏水传感器与主机断电提醒首版不实现，只保留扩展接口。</p>`)}
      </div>
    </div>
  </div>`;
};

renderers.history = () => {
  const ranges = [['1d', '今天'], ['7d', '近 7 天'], ['30d', '近 30 天']];
  const days = state.histRange === '1d' ? 1 : state.histRange === '7d' ? 7 : 30;
  const dates = Array.from({ length: days }, (_, i) => shiftDate(TODAY, -i));
  let recs = [];
  dates.forEach(d => { recs = recs.concat(histRecords(d)); });
  const list = recs.filter(r => state.histKind === 'all' || r.kind === state.histKind);
  const shown = list.slice(0, 60);
  const trend = Array.from({ length: 7 }, (_, i) => {
    const d = shiftDate(TODAY, -(6 - i));
    const rs = histRecords(d);
    return { d, eat: rs.filter(r => r.kind === 'eat').length, act: rs.filter(r => r.kind === 'act').length, alert: rs.filter(r => r.kind === 'alert').length };
  });
  const maxEat = Math.max(2, ...trend.map(t => t.eat));
  const maxAct = Math.max(4, ...trend.map(t => t.act));
  /* 关注提醒：全部由真实记录算，不做个体归因、不下疾病结论 */
  const focusItems = [];
  {
    const actRecs = recs.filter(r => r.kind === 'act');
    const eatRecs = recs.filter(r => r.kind === 'eat');
    const waterRecs = recs.filter(r => r.kind === 'water');
    const covered = new Set(recs.map(r => r.date)).size;
    if (covered >= 2 && waterRecs.length) {
      const perDay = waterRecs.length / covered;
      const todayN = waterRecs.filter(r => r.date === TODAY).length;
      if (todayN === 0 || todayN < perDay * 0.5) {
        focusItems.push({ title: '饮水偏少', head: `今天 ${todayN} 次饮水，近 ${covered} 天日均 ${perDay.toFixed(1)} 次`, desc: '只作为日常关注提示，可留意水盆位置与水质，不判断生病。' });
      }
    }
    if (covered >= 2 && eatRecs.length) {
      const perDay = eatRecs.length / covered;
      const todayN = eatRecs.filter(r => r.date === TODAY).length;
      if (todayN === 0 || todayN < perDay * 0.5) {
        focusItems.push({ title: '进食偏少', head: `今天 ${todayN} 次进食，近 ${covered} 天日均 ${perDay.toFixed(1)} 次`, desc: '只作参考；猫可能只是换了作息，对照回放确认再判断。' });
      }
    }
    if (actRecs.length) {
      const todays = actRecs.filter(r => r.date === TODAY);
      if (todays.length) {
        const latest = todays.reduce((a, b) => (a.time > b.time ? a : b));
        const [hh, mm] = latest.time.split(':').map(Number);
        const now = new Date();
        const gap = (now.getHours() * 60 + now.getMinutes()) - (hh * 60 + mm);
        if (gap >= 360) {
          focusItems.push({ title: '长时间无活动', head: `最后一次活动 ${latest.time}，已 ${Math.floor(gap / 60)} 小时没有新记录`, desc: '可能只是躲起来睡觉；对照回放确认，不要直接当成异常。' });
        }
      }
    }
  }
  const kindOpts = [['all', '全部类型']].concat(Object.keys(HIST_KIND).map(k => [k, HIST_KIND[k][0]]));
  const sum = {
    eat: recs.filter(r => r.kind === 'eat').length,
    water: recs.filter(r => r.kind === 'water').length,
    alert: recs.filter(r => r.kind === 'alert').length,
    act: recs.filter(r => r.kind === 'act').length
  };
  const rows = state.histLoading
    ? Array.from({ length: 6 }).map(() => '<div class="hist-row skel"><span class="sk"></span><span class="sk"></span><span class="sk"></span><span class="sk"></span><span class="sk"></span></div>').join('')
    : (() => {
      if (!shown.length) return '<div class="empty">这段时间没有符合条件记录，换个范围或类型试试</div>';
      let lastDate = null;
      return shown.map(r => {
        let head = '';
        if (r.date !== lastDate) {
          lastDate = r.date;
          const cnt = shown.filter(x => x.date === r.date).length;
          head = `<div class="hist-day">${r.date === TODAY ? '今天' : dayLabel(r.date)} · ${mdLabel(r.date)}<span>${cnt} 条</span></div>`;
        }
        return `${head}<div class="hist-row" data-action="hist-detail" data-date="${r.date}" data-time="${r.time}" data-kind="${r.kind}">
        <span class="hist-time num">${r.time}</span>
        <span class="chip ${HIST_KIND[r.kind][1]}">${HIST_KIND[r.kind][0]}</span>
        <span class="hist-cat">猫 · 未归因</span>
        <span class="hist-text">${esc(r.text)}</span>
        <span class="hist-sub ${r.bad ? 'bad' : ''}">${esc(r.sub || '')}</span>
      </div>`;
      }).join('');
    })();
  return `<div class="page">
    <div class="section-head"><div><h2>历史与活动记录</h2><div class="sub">按时间查活动、进食饮水、异常和设备记录（第一版不按猫归因） · 近 ${days} 天 ${recs.length} 条</div></div>
      <div class="row" style="gap:10px"><span class="chip chip-gray">只读 · 不做趋势预测</span><button class="btn btn-soft btn-sm" data-action="hist-reload">重新加载</button></div></div>

    <div class="filter-bar">
      <div class="seg">${ranges.map(([k, v]) => `<button class="${state.histRange === k ? 'active' : ''}" data-action="hist-range" data-range="${k}">${v}</button>`).join('')}</div>
      <div class="filter-right">
        <select class="mini-select" id="histKind">${kindOpts.map(([k, v]) => `<option value="${k}" ${state.histKind === k ? 'selected' : ''}>${v}</option>`).join('')}</select>
      </div>
    </div>

    ${state.histFail ? `<div class="err-bar"><strong>数据加载失败</strong><span>后端接口请求失败，下面可能不完整。</span><button class="link-btn" data-action="hist-retry">重试</button></div>` : ''}

    <div class="hist-stats">
      <div class="fact"><span>进食</span><strong class="num">${sum.eat}</strong></div>
      <div class="fact"><span>饮水</span><strong class="num">${sum.water}</strong></div>
      <div class="fact"><span>异常</span><strong class="num">${sum.alert}</strong></div>
      <div class="fact"><span>活动记录</span><strong class="num">${sum.act}</strong></div>
    </div>

    <section class="card" style="margin-top:16px">
      <div class="section-head" style="margin-bottom:8px"><div><h3>近 7 天趋势</h3><div class="sub">柱高＝当天条数，绿色进食、蓝色活动</div></div><div class="row" style="gap:14px"><span class="legend-dot" style="background:#2AA37E"></span><span class="faint" style="font-size:11px">进食</span><span class="legend-dot" style="background:#2B82C9"></span><span class="faint" style="font-size:11px">活动</span></div></div>
      <div class="hist-trend">${trend.map(t => `<div class="hist-col">
        <div class="hist-bars"><i class="b-eat" style="height:${Math.max(4, Math.round(t.eat / maxEat * 62))}px" title="进食 ${t.eat} 次"></i><i class="b-act" style="height:${Math.max(4, Math.round(t.act / maxAct * 62))}px" title="活动 ${t.act} 条"></i></div>
        <span class="faint">${t.d.slice(5).replace('-', '/')}</span>
      </div>`).join('')}</div>
    </section>

    ${fold('hist-focus', '关注提醒', focusItems.length ? `${focusItems.length} 条 · 只作参考，不是疾病判断` : '暂无 · 按真实记录算', focusItems.length ? focusItems.map(f => `<div class="focus-row"><span class="chip chip-amber">${f.title}</span><div><strong>${f.head}</strong><span>${f.desc}</span></div></div>`).join('') : `<div class="empty" style="padding:12px 0">后端记录还不够算关注提醒（需要至少 1 天活动与进食饮水数据）</div>`)}

    <section style="margin-top:16px">
      <div class="section-head" style="margin-bottom:4px"><div><h3>记录</h3><div class="sub">${state.histKind === 'all' ? '全部类型' : HIST_KIND[state.histKind][0]} · 共 ${list.length} 条${list.length > 60 ? '（先显示 60 条）' : ''}</div></div></div>
      <div class="hist-list">${rows}</div>
    </section>
  </div>`;
};

renderers.cats = () => {
  const c = CATS[state.selectedCat];
  const items = state.care[state.selectedCat] || [];
  const rel = c.refs >= 5 ? ['识别可靠', 'chip-sage'] : c.refs >= 3 ? ['识别偏弱', 'chip-amber'] : ['无法个体识别', 'chip-rose'];
  const nameCount = Object.keys(CATS).length;
  if (!c) {
    return `<div class="page"><div class="section-head"><div><h2>猫档案</h2><div class="sub">来自 /api/cats</div></div></div>
      <div class="empty" style="padding:48px 0">后端还没有猫档案，先添加一只猫</div></div>`;
  }
  return `<div class="page">
    <div class="section-head"><div><h2>猫档案</h2><div class="sub">${nameCount} 只 · 参考图张数决定个体识别是否可用</div></div><span class="chip chip-gray">猫多了用左边搜</span></div>
    <div class="cats-layout">
      <aside class="cat-side">
        <div class="cat-search">
          <input id="catSearch" type="text" placeholder="搜名字 / 品种 / 编号" value="${esc(state.catQuery || '')}" />
          <span class="faint">${nameCount} 只</span>
        </div>
        <div class="cat-list" id="catList">${catListHtml()}</div>
        <button class="btn btn-ghost btn-sm" data-action="add-cat">${I.plus} 添加一只猫</button>
      </aside>
      <div class="cat-stack">
      <section class="card card-focus">
        <div class="profile-hero">
          <span class="cat-avatar">${catAvatar(c.id)}</span>
          <div><div class="row" style="gap:8px"><h2>${c.name}</h2><span class="chip ${rel[1]}">${rel[0]}</span><button class="link-btn" data-action="edit-cat" data-id="${c.id}">编辑档案</button></div><p class="muted" style="margin:4px 0 0;font-size:13px">${c.breed} · ${c.age} · ${c.gender}</p><p class="faint" style="margin:4px 0 0;font-size:12px">档案编号 ${c.code} · 对应 data/cat_gallery/${c.code}/</p></div>
        </div>
        <div class="fact-grid" style="grid-template-columns:repeat(auto-fit,minmax(96px,1fr))">
          <div class="fact"><span>参考图</span><strong class="num">${c.refs} 张</strong></div>
          <div class="fact"><span>体重</span><strong class="num">${c.weight == null ? '—' : c.weight + ' kg'}</strong></div>
          <div class="fact"><span>档案编号</span><strong class="num">${esc(c.code || '—')}</strong></div>
          <div class="fact"><span>身份归因</span><strong>${c.refs >= 3 ? '可用' : '不可用'}</strong></div>
        </div>
        <div style="margin-top:14px">
          ${fold('refs-' + c.id, '参考图', `${c.refs} 张 · 不足 3 张不出个体结论`,
            `<div class="row-between" style="margin-bottom:8px"><span class="faint" style="font-size:12px">参考图只用于个体识别；特征注册接口首版固定返回 deferred，上传后不会立刻参与识别</span><button class="link-btn" data-action="upload-ref" data-id="${c.id}">${I.plus} 上传参考图</button></div>
            ${c.refs === 0 ? '<div class="empty" style="padding:16px 0">还没有参考图</div>'
              : Array.from({ length: c.refs }).map((_, i) => `<div class="ref-row">
                  <span class="ref-thumb">${catAvatar(c.id)}</span>
                  <div class="ref-info"><strong>参考图 ${i + 1}</strong><span>${c.code} · 后端 reference_images 记录</span></div>
                  <span class="chip chip-sage">已入库</span>
                </div>`).join('')}`)}
        </div>
      </section>

      <div class="cat-bottom">
        <section>
          <div class="section-head"><div><h3>体重</h3><div class="sub">来自档案记录 · 称重平台的历史体重接口首版未提供</div></div><span class="chip chip-sage">${c.weight == null ? '未记录' : c.weight + ' kg'}</span></div>
          ${c.weight == null
            ? '<div class="empty" style="padding:24px 0">还没有记录过体重</div>'
            : `<div class="row" style="align-items:flex-end;gap:12px"><strong class="num" style="font-size:30px">${c.weight}</strong><span class="faint" style="font-size:12px;padding-bottom:6px">kg · 最近一次档案记录</span></div>
               <p class="faint" style="font-size:11.5px;margin:8px 0 0">后端只保存当前体重，没有按日的历史曲线；补了体重时序接口后这里换回曲线。</p>`}
        </section>
        <section>
          <div class="section-head"><h3>今日事件</h3></div>
          <div class="empty" style="padding:10px 0;text-align:left">第一版事件不归因到具体猫（cat_id=null、identity=uncertain），所以这里不按档案列事件；同一天的进食、饮水与异常在「回放与标记」和「历史记录」里看。</div>
        </section>
        <div>${fold('care', '档案待办', `${items.filter(it => !it.done).length} 项待办`, items.length ? items.map(it => `<div class="care-item"><div><strong>${it.title}</strong><span>${it.date}</span></div><button class="check-btn ${it.done ? 'done' : ''}" data-action="care-toggle" data-id="${it.id}">${I.check}</button></div>`).join('') : '<div class="empty" style="padding:12px 0">没有待办</div>')}</div>
      </div>
      </div>
    </div>
  </div>`;
};

renderers.env = () => {
  const m = ENV_METRICS[state.envMetric];
  const ranges = [['today', '今日'], ['7d', '近 7 天'], ['30d', '近 30 天']];
  const th = state.thresholds;
  const latest = state.latest || null;
  const pick = key => (latest && latest[key] != null ? latest[key] : null);
  const kpiList = [
    ['temp', '🌡️', ENV_METRICS.temp, pick('temp_c'), '°C', v => (+v).toFixed(1)],
    ['humi', '💧', ENV_METRICS.humi, pick('humidity'), '%', v => Math.round(v)],
    ['food', '🍚', ENV_METRICS.food, pick('food_g'), 'g', v => Math.round(v)],
    ['water', '🥣', ENV_METRICS.water, pick('water_g'), 'g', v => Math.round(v)]
  ];
  const kpiBadge = (key, v) => {
    if (v === null) return ['无读数', 'chip-gray'];
    if (key === 'temp') return v > th.temp_max ? [`高于 ${th.temp_max} °C`, 'chip-rose'] : v < th.temp_min ? [`低于 ${th.temp_min} °C`, 'chip-blue'] : ['正常', 'chip-sage'];
    if (key === 'humi') return v > th.humi_max ? [`高于 ${th.humi_max} %`, 'chip-rose'] : v < th.humi_min ? [`低于 ${th.humi_min} %`, 'chip-blue'] : ['正常', 'chip-sage'];
    if (key === 'food') return v < th.food_low ? [`低于 ${th.food_low} g`, 'chip-amber'] : ['正常', 'chip-sage'];
    return v < th.water_low ? [`低于 ${th.water_low} g`, 'chip-amber'] : ['正常', 'chip-sage'];
  };
  /* 盆重与进食联动：用当天真实的进食 / 饮水事件，没有就空态 */
  const todayEvs = dayEvents(TODAY);
  const eatEvs = todayEvs.filter(e => e.type !== '异常');
  const bowlRows = eatEvs.length
    ? eatEvs.map(e => `<div class="tip-item"><span class="tip-emoji">${e.type === '进食' ? '🍚' : '🥣'}</span><div><strong>${e.time} ${e.type} · ${e.weight}</strong><p>${esc(e.desc)}${e.identity === '不确定' ? '（身份不确定，只记整体重量）' : ''}</p></div></div>`).join('')
    : '<div class="empty" style="padding:12px 0">今天没有进食 / 饮水事件记录</div>';
  /* 环境提示：只有超阈值才提示 */
  const envTips = [];
  if (latest) {
    if (latest.temp_c != null && (latest.temp_c > th.temp_max || latest.temp_c < th.temp_min)) envTips.push(`<div class="tip-item"><span class="tip-emoji">☀️</span><div><strong>客厅温度 ${(+latest.temp_c).toFixed(1)} °C</strong><p>超出 ${th.temp_min}–${th.temp_max} °C 阈值；持续越界才触发空调 / 加湿规则（需设备已授权）。</p></div></div>`);
    if (latest.humidity != null && (latest.humidity > th.humi_max || latest.humidity < th.humi_min)) envTips.push(`<div class="tip-item"><span class="tip-emoji">💧</span><div><strong>客厅湿度 ${Math.round(latest.humidity)} %</strong><p>超出 ${th.humi_min}–${th.humi_max} % 阈值。</p></div></div>`);
    if (latest.food_g != null && latest.food_g < th.food_low) envTips.push(`<div class="tip-item"><span class="tip-emoji">🍚</span><div><strong>食盆 ${Math.round(latest.food_g)} g</strong><p>低于低粮阈值 ${th.food_low} g，只提示，不自动补粮。</p></div></div>`);
    if (latest.water_g != null && latest.water_g < th.water_low) envTips.push(`<div class="tip-item"><span class="tip-emoji">🥣</span><div><strong>水盆 ${Math.round(latest.water_g)} g</strong><p>低于低水阈值 ${th.water_low} g，只提示，不自动补水。</p></div></div>`);
    if (latest.smoke_alarm === true || (latest.smoke_mv != null && latest.smoke_mv >= th.smoke)) envTips.push(`<div class="tip-item"><span class="tip-emoji">🔔</span><div><strong>烟感 ${latest.smoke_mv != null ? Math.round(latest.smoke_mv) + ' mV' : '设备侧报警'}</strong><p>达到烟感阈值 ${th.smoke} mV，后台会生成 critical「烟雾异常」告警与 anomaly_smoke 回放标记，请人工确认现场。</p></div></div>`);
  }
  const envTipHtml = envTips.length ? envTips.join('') : `<div class="empty" style="padding:12px 0">${latest ? '最新读数在阈值内' : '后端暂无遥测读数'}</div>`;
  return `<div class="page">
    <div class="env-kpis">
      ${kpiList.map(([key, ico, metric, val, unit, fmt]) => {
        const badge = kpiBadge(key, val);
        const series = metricSeries(key, 'today');
        const vals = series.filter(v => v !== null);
        return `<article class="card env-kpi ${state.envMetric === key ? 'active' : ''}" style="cursor:pointer" data-action="env-metric" data-metric="${key}">
        <div class="row-between"><span class="k-name">${ico} ${metric.name}</span><span class="chip ${badge[1]}">${badge[0]}</span></div>
        <div class="row-between" style="align-items:flex-end"><div><strong class="num">${val === null ? '—' : fmt(val)}</strong><small>${unit}</small></div>${vals.length > 1 ? sparkline(vals.slice(-12), metric.color) : ''}</div>
        <div class="k-foot">${goodText(key)}</div>
      </article>`;
      }).join('')}
    </div>
    ${(() => {
      const mv = latest && latest.smoke_mv != null ? latest.smoke_mv : null;
      const alarm = latest ? (latest.smoke_alarm === true || (mv != null && mv >= th.smoke)) : false;
      const known = latest && (mv != null || latest.smoke_alarm != null);
      return `<div class="card" style="margin-top:14px;padding:12px 16px;display:flex;align-items:center;gap:14px;flex-wrap:wrap">
        <span class="k-name">🔔 烟感（MQ-2）</span>
        <strong class="num">${mv == null ? '—' : Math.round(mv) + ' mV'}</strong>
        <span class="chip ${known ? (alarm ? 'chip-rose' : 'chip-sage') : 'chip-gray'}">${known ? (alarm ? '超阈值报警' : '正常') : '后端未上报读数'}</span>
        <span class="faint" style="font-size:11.5px">阈值 ${th.smoke} mV（阈值与 ROI 里可改）· 越界生成 critical「烟雾异常」并在回放标 anomaly_smoke</span>
      </div>`;
    })()}
      <section class="card card-focus">
        <div class="section-head"><div><h2>${m.name}趋势</h2><div class="sub">${goodText(state.envMetric)} · 数据来自 /api/telemetry · 鼠标移到曲线上看具体数值</div></div>
          <div class="tabs">${ranges.map(([k, v]) => `<button class="${state.envRange === k ? 'active' : ''}" data-action="env-range" data-range="${k}">${v}</button>`).join('')}</div>
        </div>
        ${lineChart(state.envMetric, state.envRange)}
        <div class="row wrap" style="gap:16px;margin-top:12px;font-size:11.5px;color:var(--ink-2)">
          <span><i class="dot" style="background:${m.color}"></i> 实测曲线</span>
          <span><i class="dot" style="background:${m.color};opacity:.25"></i> 阈值区间（可在「阈值与 ROI」改）</span>
          <span style="margin-left:auto">${latest ? `最新读数 ${tsParts(latest.ts_ms).time} · 节点 ${latest.node_id}` : '后端暂无读数'}</span>
        </div>
      </section>
      <div class="stack" style="gap:0">
        ${fold('env-bowl', '盆重与进食联动', eatEvs.length ? `今日 ${eatEvs.filter(e => e.type === '进食').length} 次进食 · ${eatEvs.filter(e => e.type === '饮水').length} 次饮水` : '今日暂无记录', `${bowlRows}
          <div class="tip-item"><span class="tip-emoji">⚖️</span><div><strong>称重平台</strong><p>盆放在称重平台上，扣掉盆自重后得到净重量；不做专用盆，用户现有容器即可。多猫共用一个盆时只记整体重量，不分摊到单只猫。</p></div></div>`)}
        ${fold('env-tips', '环境提示', envTips.length ? `${envTips.length} 条` : '无', envTipHtml)}
      </div>
    </div>
  </div>`;
};

renderers.devices = () => `<div class="page">
  <div class="section-head"><div><h2>设备与授权</h2><div class="sub">${state.devices.length} 个可接入设备 · 未授权的设备只能看状态，不能下发控制</div></div>
    <div class="row" style="gap:10px"><span class="chip chip-gray">授权范围可随时收回</span><button class="btn btn-primary btn-sm" data-action="add-device">${I.plus} 添加设备</button></div></div>
  <div class="device-list">
    ${state.devices.map(d => `<div class="device-row ${d.online ? '' : 'off'}">
      <span class="device-ico">${d.icon}</span>
      <div class="device-info">
        <div class="row" style="gap:8px">
          <strong>${d.name}</strong>
          <span class="chip ${d.online ? 'chip-sage' : 'chip-rose'}">${d.online ? '在线' : '离线'}</span>
          <span class="chip ${d.authorized ? 'chip-blue' : 'chip-gray'}">${d.authorized ? '已授权控制' : '未授权'}</span>
        </div>
        <span>${d.meta}</span>
      </div>
      ${state.limits[d.id] ? `<button class="link-btn" data-action="limits" data-id="${d.id}">操作限制</button>` : ''}
      <button class="btn btn-soft btn-sm" data-action="device-act" data-id="${d.id}" ${(!d.authorized || !d.online) ? 'style="color:var(--ink-3)"' : ''}>${d.action}</button>
      <button class="switch ${d.authorized ? 'on' : ''}" data-action="auth-toggle" data-id="${d.id}" aria-label="授权 ${d.name}"></button>
      <button class="del-device" data-action="del-device" data-id="${d.id}" aria-label="移除 ${d.name}" title="移除设备">✕</button>
    </div>`).join('') || '<div class="empty">还没有接入设备，点右上角添加</div>'}
  </div>
  <p class="faint" style="font-size:11.5px;margin:10px 0 0">开关是「授权」而不是电源：授权后系统才能下发控制与执行自动规则，收回授权即只读。移除设备只影响这份授权清单，不影响物理设备本身。</p>

  <div style="margin-top:26px">
    ${fold('cmds', '指令记录', `${state.commands.length} 条 · 三态`, `${state.commands.length ? state.commands.map(c => `<div class="cmd-row">
        <span class="cmd-t num">${c.time}</span>
        <strong class="cmd-dev">${c.dev}</strong>
        <span class="cmd-act">${c.action}</span>
        <span class="cmd-note faint">${c.note}</span>
        <span class="cmd-state ${c.state}">${CMD_LABEL[c.state]}</span>
      </div>`).join('') : '<div class="empty" style="padding:12px 0">还没有下发过指令（/api/devices/{id}/commands 返回空）</div>'}`)}
    ${fold('rules', '自动规则', `${state.rules.length ? state.rules.filter(r => r.on).length + ' 条启用' : '暂无规则'}`, `<div class="rule-head"><button class="link-btn" data-action="add-rule">＋ 新增规则</button></div>` + (state.rules.length ? state.rules.map(r => {
      const a = ruleAct(r);
      return `<div class="switch-row">
        <div><strong>${ruleCond(r)}</strong><span>${a.act} · ${a.need}</span></div>
        <div class="row" style="gap:10px;flex:0 0 auto"><button class="link-btn" data-action="edit-rule" data-id="${r.id}">编辑</button>
        <button class="switch ${r.on ? 'on' : ''}" data-action="rule-toggle" data-id="${r.id}" aria-label="${ruleCond(r)}"></button></div>
      </div>`;
    }).join('') : '<div class="empty" style="padding:12px 0">后端还没有自动规则（/api/auto-rules 返回空）</div>') + '<p class="fold-foot">规则只在设备已授权时执行；食盆/水盆不足只会提示，不会自动补粮补水。</p>')}
    ${fold('supply', '耗材余量', '首版未开放', '<div class="empty" style="padding:12px 0">后端没有耗材（猫粮余量、滤芯、水箱）上报接口，首版不做这块，只保留设备在线状态与指令记录。</div>')}
  </div>
</div>`;

renderers.settings = () => {
  const t = state.thresholds;
  const row = (key, title, desc, unit, min, max, step = 1) => `<div class="th-row">
    <div><strong>${title}</strong><span>${desc}</span></div>
    <div class="th-inline"><input class="num-input th-input" data-key="${key}" type="number" min="${min}" max="${max}" step="${step}" value="${t[key]}" /><span class="faint" style="font-size:11.5px">${unit}</span></div>
  </div>`;
  const roiBoxes = [['feeder', '食盆区域'], ['water', '水盆区域']];
  return `<div class="page">
    <div class="section-head"><div><h2>阈值与 ROI</h2><div class="sub">改完点保存，写入 GET/PUT /api/settings，页面按新阈值重算提示</div></div><button class="btn btn-primary btn-sm" data-action="save-thresholds">${I.check} 保存</button></div>

    <div class="grid-2" style="grid-template-columns:1.15fr 1fr">
      <section>
        <div class="section-head"><h3>环境与盆重阈值</h3></div>
        ${row('temp_min', '温度下限', '低于此值提示偏冷，不自动开取暖', '°C', 5, 30)}
        ${row('temp_max', '温度上限', '超过并持续 10 分钟触发空调规则', '°C', 20, 40)}
        ${row('humi_min', '湿度下限', '低于此值触发加湿器规则', '%', 10, 60)}
        ${row('humi_max', '湿度上限', '高于此值触发除湿机规则', '%', 50, 95)}
        ${row('food_low', '食盆低粮阈值', '只提示，不自动补粮', 'g', 0, 300)}
        ${row('water_low', '水盆低水阈值', '只提示，不自动补水', 'g', 0, 500)}
        <div class="section-head" style="margin-top:24px"><h3>录像与离线</h3></div>
        ${row('offline', '设备离线判定', '设备 MQTT 心跳超时多久算离线（称重/温湿度/智能设备）', 's', 10, 300, 5)}
        ${row('cam_stall', '摄像头断流判定', 'HLS 连续多久收不到画面算断流，与心跳分开算', 's', 5, 120, 5)}
        ${row('retention', '录像保留', '本地循环覆盖；调大后回放能选的日期更早，磁盘占用同比增加', '天', 1, 365)}
        ${row('bitrate', '码率上限', '首版 1 路建议 ≤2 Mbps', 'Mbps', 0.5, 8, 0.5)}
        <div class="section-head" style="margin-top:24px"><h3>烟感</h3></div>
        ${row('smoke', '烟感报警阈值（MQ-2）', '电压 ≥ 此值判为烟雾异常：生成 critical 告警，并在回放标 anomaly_smoke', 'mV', 200, 5000, 50)}
      </section>

      <section class="card card-focus">
        <div class="section-head" style="margin-bottom:14px"><div><h3>ROI 配置</h3><div class="sub">只在这些框里做检测，减少误判；改完点保存，写入 PUT /api/settings/roi</div></div><button class="btn btn-ghost btn-sm" data-action="save-roi">${I.check} 保存 ROI</button></div>
        <div class="roi-preview">
          ${sceneArt('living', 'cat_1', { pose: 'sit', cx: 330, cy: 186, cs: 1.05 })}
          ${roiBoxes.map(([k, label]) => `<span class="roi-box ${k === 'forbid' ? 'forbid' : ''}" style="left:${state.roi[k].x}%;top:${state.roi[k].y}%;width:${state.roi[k].w}%;height:${state.roi[k].h}%"><span>${label}</span></span>`).join('')}
        </div>
        <div class="roi-grid" style="margin-top:16px">
          ${roiBoxes.map(([k, label]) => `<div>
            <div class="faint" style="font-size:11px;margin-bottom:6px">${label}</div>
            <div class="th-inline" style="gap:6px">
              <input class="num-input roi-input" data-box="${k}" data-pos="x" type="number" value="${state.roi[k].x}" min="0" max="100" /><span class="faint" style="font-size:11px">%x</span>
              <input class="num-input roi-input" data-box="${k}" data-pos="y" type="number" value="${state.roi[k].y}" min="0" max="100" /><span class="faint" style="font-size:11px">%y</span>
            </div>
            <div class="th-inline" style="gap:6px;margin-top:6px">
              <input class="num-input roi-input" data-box="${k}" data-pos="w" type="number" value="${state.roi[k].w}" min="4" max="100" /><span class="faint" style="font-size:11px">宽</span>
              <input class="num-input roi-input" data-box="${k}" data-pos="h" type="number" value="${state.roi[k].h}" min="4" max="100" /><span class="faint" style="font-size:11px">高</span>
            </div>
          </div>`).join('')}
        </div>
        <p class="faint" style="font-size:11.5px;margin:14px 0 0">食盆区、水盆区用来判断「有没有猫在吃 / 在喝」；画面其余区域一并检测，用于识别猫的位置和活动。摄像头固定在客厅一角，不做多机位切换。</p>
      </section>
    </div>
  </div>`;
};

/* ---------- 个人中心 ---------- */
const fmtTs = ms => {
  if (!ms) return '—';
  const d = new Date(ms);
  return `${d.getFullYear()}/${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

renderers.profile = () => {
  const me = state.me || null;
  const info = loginInfo() || { token: authToken(), mode: 'api', at: null };
  const name = (me && me.username) || window.__pwUser || '—';
  const roleMap = { admin: '管理员', member: '成员', user: '成员' };
  const role = me ? (roleMap[me.role] || me.role) : '—';
  const store = (localStorage.getItem('pw_login') || localStorage.getItem('pw_token')) ? 'localStorage · 记住我'
    : ((sessionStorage.getItem('pw_login') || sessionStorage.getItem('pw_token')) ? 'sessionStorage · 仅本次会话' : '—');
  const token = info.token || '';
  const tokenShown = token ? token.slice(0, 10) + '…' + token.slice(-6) : '未取到 token';
  const loginAtMs = info.at || Number(localStorage.getItem('pw_login_at') || sessionStorage.getItem('pw_login_at') || 0);
  const loginAt = loginAtMs ? fmtTs(loginAtMs) : '—';
  const mode = info.mode === 'preview' ? '预览模式（未连后台）' : (info.mode === 'api' ? '账号密码登录' : '—');
  const row = (k, v, cls = '') => `<div class="row-between" style="padding:11px 0;border-bottom:1px solid var(--line)">
    <span class="faint" style="font-size:12px">${k}</span><strong style="font-size:12.5px;font-weight:700" class="${cls}">${v}</strong></div>`;
  return `<div class="page">
    <div class="profile-layout">
      <section class="card card-focus profile-card">
        <div class="profile-avatar">${esc(name.slice(0, 1).toUpperCase())}</div>
        <strong class="profile-name">${esc(name)}</strong>
        <span class="chip ${me ? 'chip-sage' : 'chip-rose'}">${me ? role : '未取到账号信息'}</span>
        <div class="profile-meta">${me ? '账号 ID ' + me.id + ' · ' + fmtTs(me.created_ts_ms).slice(0, 10) + ' 创建' : '后端 /api/auth/me 未返回，点「重新校验」重试'}</div>
        <div class="profile-kvgroup">
          <div class="profile-kv"><span>未读告警</span><b>${unreadCount()} 条</b></div>
          <div class="profile-kv"><span>数据同步</span><b>每 10 秒</b></div>
        </div>
        <div class="profile-actions">
          <button class="btn btn-ghost btn-sm" data-action="profile-refresh">${I.shield} 重新校验</button>
          <button class="btn btn-danger btn-sm" data-action="logout">退出登录</button>
        </div>
      </section>

      <div class="profile-side">
        <section class="card">
          <div class="section-head" style="margin-bottom:6px"><div><h3>账号信息</h3><div class="sub">来自 GET /api/auth/me</div></div></div>
          ${row('用户名', esc(name))}
          ${row('角色', me ? role : '—')}
          ${row('账号创建时间', me ? fmtTs(me.created_ts_ms) : '—')}
          ${row('最近登录', loginAt)}
          ${row('登录方式', mode)}
        </section>

        <section class="card">
          <div class="section-head" style="margin-bottom:6px"><div><h3>登录与安全</h3><div class="sub">登录状态保存在本浏览器，换浏览器要重新登录</div></div></div>
          ${row('登录凭证', `<span class="num" style="font-size:11.5px">${esc(tokenShown)}</span>`)}
          ${row('保存位置', store)}
          ${row('后台地址', 'http://127.0.0.1:8000')}
          ${row('会话校验', me ? 'token 有效（/api/auth/me 已通过）' : '未通过，可能已过期', me ? '' : 'text-rose')}
          <div class="row" style="margin-top:16px;gap:12px">
            <button class="btn btn-ghost btn-sm" data-action="pwd-change">修改密码</button>
            <span class="faint" style="font-size:11.5px">修改后可继续使用当前登录状态，下次登录请使用新密码</span>
          </div>
        </section>
      </div>
    </div>
  </div>`;
};

/* ================= 后端数据接入：页面上的猫、事件、告警、设备都来自 8000 ================= */
const API_BASE = 'http://127.0.0.1:8000';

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
async function apiGet(path) {
  const res = await fetch(API_BASE + path, { headers: { Authorization: 'Bearer ' + authToken() } });
  if (!res.ok) throw new Error('HTTP ' + res.status + ' · ' + path);
  return res.json();
}
/* 写接口：真实发到后端，失败把后端 detail 抛出来给 toast 显示 */
async function apiSend(method, path, body) {
  const res = await fetch(API_BASE + path, {
    method,
    headers: { Authorization: 'Bearer ' + authToken(), 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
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
  anomaly_camera_offline: '摄像头离线'
};
const DEV_UI = {
  pet_feeder: { icon: '🍚', action: '手动出粮 15 g' },
  water_fountain: { icon: '💧', action: '切换流动模式' },
  ac: { icon: '❄️', action: '开启制冷 26 °C' },
  fan: { icon: '🌀', action: '开启 1 档' },
  humidifier: { icon: '💦', action: '切到低档' },
  dehumidifier: { icon: '🌫️', action: '开启除湿' }
};
const RULE_METRIC = { temp_c: 'temp', temp: 'temp', humidity: 'humi', humi: 'humi', food_g: 'food', food: 'food', water_g: 'water', water: 'water' };
const RULE_DEVICE_ACT = { ac: 'ac_cool', fan: 'fan1', humidifier: 'humi_low', dehumidifier: 'dehumi' };
/* 写接口要用的反向映射：界面 kind → 契约 metric / 默认设备 / 动作命令 */
const RULE_DEVICE = { temp: 'ac', humi: 'humidifier', food: 'pet_feeder', water: 'water_fountain' };
const RULE_CMD = { ac_cool: 'turn_on', fan1: 'turn_on', humi_low: 'turn_on', dehumi: 'turn_on', notice: 'notify' };
const SETTINGS_MAP = {
  temp_min: 'temp_min_c', temp_max: 'temp_max_c', humi_min: 'humidity_min', humi_max: 'humidity_max',
  food_low: 'food_low_g', water_low: 'water_low_g', offline: 'offline_threshold_s',
  retention: 'recording_retention_days', bitrate: 'recording_bitrate_limit_mbps', smoke: 'smoke_mv_threshold'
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

function applyCats(list) {
  const old = Object.assign({}, CATS);
  Object.keys(CATS).forEach(k => { delete CATS[k]; });
  list.forEach((c, i) => {
    const id = 'cat_' + (i + 1);
    CAT_ALIAS['cat_' + String.fromCharCode(97 + i)] = id;
    const pal = CAT_PALETTE[i % CAT_PALETTE.length];
    const prev = old[id] || {};
    CATS[id] = Object.assign({}, pal, {
      id,
      code: 'cat_' + c.id,
      name: c.name,
      breed: c.breed || '品种未记录',
      age: c.age ? c.age + ' 岁' : '年龄未记录',
      gender: prev.gender || '未记录',
      weight: c.weight_kg,
      refs: (c.reference_images || []).length,
      tag: prev.tag || '',
      status: prev.status || '',
      mood: prev.mood || '',
      food: prev.food || '', water: prev.water || '',
      like: prev.like || '', fear: prev.fear || '',
      notes: (c.reference_images || []).length + ' 张参考图（后端 records）'
    });
  });
  if (!CATS[state.selectedCat]) state.selectedCat = Object.keys(CATS)[0] || 'cat_1';
  buildCare(list);
}

/* 档案待办：只按后端字段生成，不写死文案 */
function buildCare(list) {
  const care = {};
  Object.keys(CATS).forEach((id, i) => {
    const c = CATS[id];
    const items = [];
    if (!c.refs) {
      items.push({ id: id + '-ref0', title: '还没有参考图', date: '0 张 · 个体识别不可用，事件只记整体重量', done: false });
    } else if (c.refs < 3) {
      items.push({ id: id + '-ref', title: `参考图补到 3 张以上`, date: `当前 ${c.refs} 张 · 不足 3 张不出个体结论`, done: false });
    }
    if (c.weight == null) {
      items.push({ id: id + '-w', title: '还没记录体重', date: '档案里 weight_kg 为空', done: false });
    }
    care[id] = items;
  });
  state.care = care;
}

function mapEvent(ev, unreadIds) {
  const p = tsParts(ev.start_ts_ms);
  const cat = mapCat(ev.cat_id);
  const type = ev.category === 'eating' ? '进食' : ev.category === 'drinking' ? '饮水' : '异常';
  const label = EV_LABEL[ev.event_type] || (type === '异常' ? '异常事件' : type + '事件');
  const w = ev.weight_change_g;
  const durS = ev.meta && ev.meta.duration_s ? ev.meta.duration_s : null;
  const zone = ev.meta && ev.meta.zone === 'water' ? '水盆' : '食盆';
  const weight = (w === null || w === undefined) ? '—' : `${w < 0 ? '−' : '+'}${Math.abs(w).toFixed(1)} g`;
  const desc = type === '异常'
    ? `${label}（${ev.event_type}），读数与画面同时记录，标注为疑似，需人工确认`
    : `${zone}重量 ${weight}${durS ? `，持续 ${Math.floor(durS / 60)} 分 ${durS % 60} 秒` : ''}`;
  return {
    id: ev.id, date: p.date, time: p.time, sec: p.sec, type,
    title: type === '异常' ? label : `${label} · 猫 · 身份不确定`,
    cat,
    identity: ev.identity === 'confirmed' ? '确定' : ev.identity === 'uncertain' ? '不确定' : '不适用',
    conf: ev.confidence, weight,
    tag: type === '异常' ? '画面事件' : null,
    desc,
    read: !unreadIds.has(ev.id),
    clip: ev.clip_path ? String(ev.clip_path).split('/').pop() : null,
    dur: durS ? `${Math.floor(durS / 60)}:${pad(durS % 60)}` : null
  };
}

function mapAlert(a) {
  const p = tsParts(a.created_ts_ms);
  return {
    id: 'alert-' + a.id, alertId: a.id, date: p.date, time: p.time, sec: p.sec, type: '异常',
    title: a.title, cat: null, identity: '不适用', conf: 1, weight: '—',
    tag: a.level === 'critical' ? '严重告警' : '系统告警',
    desc: a.message, read: !!a.read, clip: null, dur: null
  };
}

function mapDevice(d) {
  const ui = DEV_UI[d.device_type] || { icon: '🔌', action: '下发控制' };
  const st = d.state || {};
  const kv = [];
  if (st.power) kv.push('电源' + (st.power === 'on' ? '开' : '关'));
  if (st.target_temp_c !== undefined && st.target_temp_c !== null) kv.push('目标 ' + st.target_temp_c + ' °C');
  if (st.last_feed_portions !== undefined && st.last_feed_portions !== null) kv.push('上次出粮 ' + st.last_feed_portions + ' 份');
  return {
    id: d.id, name: d.name, icon: ui.icon, room: d.room || '位置未标注',
    online: !!d.online, authorized: !!d.authorized, on: st.power === 'on',
    kind: d.device_type,
    meta: kv.length ? kv.join(' · ') : (d.online ? '已连接，暂无状态上报' : '离线，等待设备重新上报'),
    action: ui.action
  };
}

function mapRule(r, devices) {
  const cond = r.condition || {};
  const kind = RULE_METRIC[cond.metric] || 'temp';
  const dev = devices.find(d => d.id === r.device_id);
  const act = dev ? (RULE_DEVICE_ACT[dev.kind] || 'notice') : 'notice';
  const op = cond.operator === '<' || cond.operator === '<=' ? '<' : '>';
  return {
    id: 'r' + r.id, devId: r.device_id, kind, op, val: cond.value, act, on: !!r.enabled,
    desc: r.description, device: dev ? dev.name : r.device_id
  };
}

/* 指令记录：读每台设备的 /commands 合并（写指令后也用它刷新） */
function buildCommands(cmdLists) {
  const cmds = [];
  cmdLists.forEach(arr => (arr || []).forEach(c => {
    const dev = state.devices.find(d => d.id === c.device_id);
    const p = tsParts(c.issued_ts_ms);
    const portions = c.params && c.params.portions ? ` ${c.params.portions} 份` : '';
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
    cmds.push({
      ts: c.issued_ts_ms,
      date: p.date,
      time: p.time,
      dev: dev ? dev.name : c.device_id,
      action: (CMD_ACTION[c.command] || c.command) + portions,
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
      state.limits[d.id] = {
        daily: out.daily_operation_limit != null ? out.daily_operation_limit : (prev.daily != null ? prev.daily : 3),
        per: out.single_feed_limit != null ? out.single_feed_limit : (prev.per != null ? prev.per : (isFeeder ? 15 : 100)),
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

let backendLoaded = false;

async function loadBackend() {
  if (!authToken()) return;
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
      fetch(API_BASE + '/health').then(r => r.ok ? r.json() : null).catch(() => null)
    ]);
    const [cats, events, alerts, devices, rules, settings, latest, cameras, recordings, series, sensors, activities, health] = res;

    apiGet('/api/auth/me').then(me => { state.me = me; }).catch(() => { state.me = null; });

    if (Array.isArray(cats) && cats.length) applyCats(cats);

    const unreadIds = new Set(alerts.filter(a => a.event_id && !a.read).map(a => a.event_id));
  state.alerts = alerts || [];
    const list = events.map(ev => mapEvent(ev, unreadIds))
      .concat(alerts.filter(a => !a.event_id).map(mapAlert));
    list.sort((a, b) => a.sec - b.sec);
    state.events = list;
    if (!list.some(e => e.id === state.selectedEvent)) {
      const firstAbn = list.filter(e => e.type === '异常').slice(-1)[0];
      state.selectedEvent = (firstAbn || list[list.length - 1] || {}).id || null;
    }

    state.devices = devices.map(mapDevice);
    state.rules = rules.map(r => mapRule(r, state.devices));
    const feeder = state.devices.find(d => d.kind === 'pet_feeder');
    if (feeder) state.limits[feeder.id] = state.limits[feeder.id] || { daily: 3, per: 15, used: 0, unit: 'g', opts: [5, 10, 15] };
    await loadLimits();

    // 指令记录：把每台设备的指令按时间倒序合并
    await loadCommands();

    Object.keys(SETTINGS_MAP).forEach(k => {
      const v = settings[SETTINGS_MAP[k]];
      if (v !== undefined && v !== null) state.thresholds[k] = v;
    });
    if (state.thresholds.retention) state.retentionDays = Math.max(1, Math.round(state.thresholds.retention));

    if (latest) {
      state.latest = latest;
      ENV_METRICS.__ts = latest.ts_ms;
    }
    state.telemetry = Array.isArray(series) ? series : [];
    state.recordings = Array.isArray(recordings) ? recordings : [];
    state.activities = Array.isArray(activities) ? activities : [];
    state.sensors = Array.isArray(sensors) ? sensors : [];
    state.health = health;
    state.backendAt = Date.now();

    /* 系统健康：只填后端真查得到的项 */
    SYSTEM.api.ok = !!(health && health.status === 'ok');
    SYSTEM.api.detail = health ? `${health.service} ${health.version}` : 'GET /health 无响应';
    if (Array.isArray(cameras)) {
      const on = cameras.filter(c => c.status === 'online');
      const first = on[0] || cameras[0];
      if (first) {
        CAM.id = first.id;
        CAM.name = first.name;
        CAM.online = first.status === 'online';
        CAM.rtsp = first.rtsp_url || '—';
        CAM.hls = first.hls_url || '—';
        CAM.lastFrame = first.last_seen_ts_ms ? tsParts(first.last_seen_ts_ms).time : '—';
        CAM.offlineSince = first.last_seen_ts_ms ? tsParts(first.last_seen_ts_ms).time : '—';
        state.camOnline = CAM.online;
      }
      CAM.count = cameras.length;
      SYSTEM.camera.ok = on.length > 0;
      SYSTEM.camera.detail = cameras.length ? `${on.length}/${cameras.length} 路在线` : '未配置摄像头';
    }
    SYSTEM.sensor.ok = state.sensors.some(s => s.online);
    SYSTEM.sensor.detail = state.sensors.length
      ? `${state.sensors.filter(s => s.online).length}/${state.sensors.length} 个节点在线`
      : '未配置传感器节点';
    SYSTEM.device.ok = state.devices.some(d => d.online);
    SYSTEM.device.detail = state.devices.length
      ? `${state.devices.filter(d => d.online).length}/${state.devices.length} 台在线`
      : '未接入设备';

    /* ROI 用后端存的值（contracts 里是 0–1 归一化坐标，界面按百分比显示） */
    try {
      const roi = await apiGet('/api/settings/roi?camera_id=' + encodeURIComponent(CAM.id));
      const z = (roi && roi.zones) || {};
      const toPct = (arr, fallback) => (Array.isArray(arr) && arr.length === 4)
        ? { x: Math.round(arr[0] * 100), y: Math.round(arr[1] * 100), w: Math.round(arr[2] * 100), h: Math.round(arr[3] * 100) }
        : fallback;
      state.roi.feeder = toPct(z.food, state.roi.feeder);
      state.roi.water = toPct(z.water, state.roi.water);
    } catch (e) { /* 没存过 ROI 就沿用默认比例，只是预览框 */ }

    backendLoaded = true;
    markDataState('');
    renderPage();
  } catch (err) {
    backendLoaded = false;
    /* 后端没连上时清空演示数据，页面给空态，不拿假数据糊上 */
    state.events = [];
    state.devices = [];
    state.rules = [];
    state.commands = [];
    state.telemetry = [];
    state.recordings = [];
    Object.keys(CATS).forEach(k => delete CATS[k]);
    Object.keys(SYSTEM).forEach(k => { SYSTEM[k].ok = null; SYSTEM[k].detail = '后端不可用'; });
    markDataState(err.message || '后端数据加载失败');
    renderPage();
  }
}

function markDataState(msg) {
  const el = document.getElementById('pwDataNote');
  if (!el) return;
  if (msg) {
    el.textContent = msg;
    el.hidden = false;
  } else {
    el.hidden = true;
  }
}

/* ---------- 渲染主流程 ---------- */
function renderNav() {
  const pending = unreadCount();
  $('#navList').innerHTML = NAV.map(n => `<button class="nav-item ${state.page === n.id ? 'active' : ''}" data-action="nav" data-page="${n.id}" title="${n.label}">
    ${I[n.icon] || I.gear}
    <span>${n.label}</span>
    ${n.id === 'alerts' && pending ? `<span class="nav-count">${pending}</span>` : ''}
  </button>`).join('');
  $('#bellBadge').textContent = pending;
  $('#bellBadge').hidden = !pending;
  const bad = Object.keys(SYSTEM).filter(k => SYSTEM[k].ok === false);
  const na = Object.keys(SYSTEM).filter(k => SYSTEM[k].ok === null);
  $('#sideSystemTitle').textContent = bad.length ? `${bad.length} 项异常` : '可查项正常';
  $('#sideSystemDesc').textContent = bad.length
    ? bad.map(k => SYSTEM[k].name).join(' / ') + ' 需要检查'
    : `后端 · 摄像头 · 传感器 · 设备${na.length ? ` · ${na.length} 项首版未开放` : ''}`;
  $('#topAvatar').src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(catAvatar('cat_1'));
  const headerTime = $('#camTimecode');
  if (!headerTime) return;
}

function renderPage() {
  const nav = NAV.find(n => n.id === state.page) || NAV[0];
  $('#pageTitle').textContent = nav.title;
  try {
    $('#pageArea').innerHTML = renderers[state.page]();
  } catch (err) {
    /* 单个页面渲染失败不拖垮整个外壳：外壳照常渲染，内容区给出错误信息 */
    $('#pageArea').innerHTML = `<div class="page"><div class="err-bar"><strong>页面渲染出错</strong><span>${esc(err.message)}</span></div></div>`;
    console.error('[console] render ' + state.page, err);
  }
  renderNav();
  bindChartHover();
  bindFolds();
  if (state.page === 'live') startTrackingPoll();
  if (state.page === 'replay') startReplayTick();
  window.scrollTo({ top: 0, behavior: 'instant' });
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
  return state.events.find(e => e.id === id) || null;
}
const actions = {
  nav: el => { state.page = el.dataset.page; location.hash = state.page; renderPage(); },
  logout: () => {
    localStorage.removeItem('pw_login');
    sessionStorage.removeItem('pw_login');
    localStorage.removeItem('pw_token');
    sessionStorage.removeItem('pw_token');
    if (window.__pwLogoutHook) { window.__pwLogoutHook(); return; }
    location.replace('./login.html');
  },
  'profile-refresh': async () => {
    try {
      state.me = await apiGet('/api/auth/me');
      renderPage();
      toast('身份已重新校验：' + state.me.username, '✅');
    } catch (e) {
      toast('校验失败，登录可能已过期，请重新登录', '⚠️');
    }
  },
  'pwd-change': () => openModal(`<div class="modal-head"><div><h3>修改密码</h3><div class="sub">POST /api/auth/password</div></div><button class="icon-btn" data-action="close-modal" aria-label="关闭">✕</button></div>
    <div class="field"><label>当前密码</label><input id="pwdCurrent" type="password" autocomplete="current-password" /></div>
    <div class="field"><label>新密码（6～128 位）</label><input id="pwdNew" type="password" autocomplete="new-password" /></div>
    <div class="field"><label>确认新密码</label><input id="pwdConfirm" type="password" autocomplete="new-password" /></div>
    <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="pwd-submit">保存</button></div>`),
  'pwd-submit': async () => {
    const currentPassword = $('#pwdCurrent')?.value || '';
    const newPassword = $('#pwdNew')?.value || '';
    const confirmPassword = $('#pwdConfirm')?.value || '';
    if (!currentPassword) { toast('请输入当前密码'); return; }
    if (newPassword.length < 6 || newPassword.length > 128) { toast('新密码长度需为 6～128 位'); return; }
    if (newPassword !== confirmPassword) { toast('两次输入的新密码不一致'); return; }
    try {
      await apiSend('POST', '/api/auth/password', { current_password: currentPassword, new_password: newPassword });
      closeModal();
      toast('密码已修改，请使用新密码登录');
    } catch (e) { apiErr(e); }
  },
  snapshot: () => toast('已抓一帧，保存到 storage/snapshots/（演示）', '📸'),
  'open-event': el => { closeModal(); const e = findEvent(el.dataset.id); if (!e) return; state.replayDate = e.date || TODAY; state.selectedEvent = e.id; state.replaySec = e.sec; state.page = 'replay'; location.hash = 'replay'; renderPage(); },
  'event-detail': el => {
    const e = findEvent(el.dataset.id); if (!e) return;
    openModal(`<div class="modal-head"><h3>${esc(e.title || e.type)}</h3><button class="icon-btn" data-action="close-modal" aria-label="关闭">✕</button></div>
      <div class="modal-sub num">${e.time} · ${e.type}${e.read ? '' : ' · 未读'}</div>
      <div class="detail-list">
        <div><span>疑似对象</span><strong>猫 · 身份不确定</strong></div>
        <div><span>重量变化</span><strong class="num">${e.weight}</strong></div>
        <div><span>置信度</span><strong class="num">${Math.round(e.conf * 100)}%${e.identity === '不确定' ? ' · 身份不确定' : ''}</strong></div>
        <div><span>事件片段</span><strong>${esc(e.clip || '无')}</strong></div>
      </div>
      <p class="detail-desc">${esc(e.desc)}</p>
      <div class="modal-actions">
        <button class="btn btn-ghost" data-action="close-modal">关闭</button>
        ${!e.read ? `<button class="btn btn-ghost" data-action="alert-read" data-id="${e.id}">标为已读</button>` : ''}
        <button class="btn btn-primary" data-action="open-event" data-id="${e.id}">查看回放</button>
      </div>`);
  },
  'replay-type': el => { state.replayType = el.dataset.type; renderPage(); },
  'replay-day': () => toast('回放只展示后端有录像分段的时段', '📅'),
  'day-step': el => {
    const next = shiftDate(state.replayDate, +el.dataset.step);
    const min = shiftDate(TODAY, -(state.retentionDays - 1));
    if (next > TODAY) { toast('今天之后还没有录像', '📅'); return; }
    if (next < min) { toast(`只保留最近 ${state.retentionDays} 天，可在「阈值与 ROI」里调大`, '📅'); return; }
    state.replayDate = next;
    state.replaySec = 12 * 3600;
    state.selectedEvent = null;
    renderPage();
  },
  'day-today': () => { state.replayDate = TODAY; state.replaySec = 12 * 3600; state.selectedEvent = null; renderPage(); },
  'day-set': el => {
    const d = el.dataset.date;
    const min = shiftDate(TODAY, -(state.retentionDays - 1));
    if (d > TODAY) { toast('今天之后还没有录像', '📅'); return; }
    if (d < min) { toast(`这天已超出保留范围（当前保留 ${state.retentionDays} 天），可在「阈值与 ROI」调大`, '📅'); return; }
    state.replayDate = d; state.replaySec = 12 * 3600; state.selectedEvent = null;
    renderPage();
  },
  'replay-toggle': () => { state.replayPlaying = !state.replayPlaying; renderPage(); if (state.replayPlaying) startReplayTick(); },
  'speed': el => { const scope = el.dataset.scope || 'replay'; state.speedMenu = state.speedMenu === scope ? null : scope; renderPage(); },
  'speed-set': el => { state.speedReplay = el.dataset.val; state.speedMenu = null; renderPage(); toast(`播放速度 ${state.speedReplay}`, '⏩'); },
  'fullscreen': el => {
    const target = document.getElementById(el.dataset.target);
    if (!target) return;
    if (document.fullscreenElement) { document.exitFullscreen().catch(() => {}); return; }
    if (!target.requestFullscreen) { toast('这个浏览器不支持全屏', '⚠️'); return; }
    target.requestFullscreen().catch(() => toast('浏览器没允许全屏', '⚠️'));
  },
  'alert-filter': el => { state.alertFilter = el.dataset.filter; renderPage(); },
  'alert-type': el => { state.alertType = el.dataset.type; renderPage(); },
  'alert-read': el => { const e = findEvent(el.dataset.id); if (e) { e.read = true; closeModal(); renderPage(); toast('已标为已读，回放里仍能查到', '✅'); } },
  'mark-all': async () => {
    const unread = (state.alerts || []).filter(a => !a.read);
    if (!unread.length) { toast('没有未读告警', '✅'); return; }
    try {
      await Promise.all(unread.map(a => apiSend('POST', '/api/alerts/' + a.id + '/read')));
      await loadBackend();
      renderPage();
      toast(`已把 ${unread.length} 条告警标为已读（写回后端）`, '✅');
    } catch (e) { apiErr(e); }
  },
  pref: el => { const k = el.dataset.key; state.prefs[k] = !state.prefs[k]; renderPage(); toast(`「${k === 'dnd' ? '免打扰时段' : '提醒项'}」已${state.prefs[k] ? '开启' : '关闭'}`, '🔔'); },
  'select-cat': el => { state.selectedCat = el.dataset.id; renderPage(); },
  'care-toggle': el => { for (const list of Object.values(state.care)) { const it = list.find(x => x.id === el.dataset.id); if (it) { it.done = !it.done; toast(it.done ? '已打勾记下 ✓' : '已取消勾选', '📋'); break; } } renderPage(); },
  'upload-ref': el => {
    const c = CATS[el.dataset.id];
    openModal(`<h3>上传「${c.name}」的参考图</h3><p class="modal-sub">存到 storage/reference_images/${c.code}/，建议正面、侧脸、俯视各一张，总数 ≥5 张识别才稳。</p>
      <div class="field"><label>文件名</label><input id="refName" value="ref_00${c.refs + 1}.jpg" /></div>
      <div class="field"><label>拍摄说明</label><input id="refNote" placeholder="例如：正面 · 自然光 · 手机拍摄" /></div>
      <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="save-ref" data-id="${c.id}">保存</button></div>`);
  },
  'save-ref': el => {
    const c = CATS[el.dataset.id];
    c.refs += 1;
    state.care[c.id] = state.care[c.id] || [];
    closeModal(); renderPage();
    toast('特征注册接口首版固定返回 deferred，参考图暂不参与识别', '🖼️');
  },
  'add-cat': () => openModal(`<h3>添加一只猫</h3><p class="modal-sub">先记名字和参考图目录，识别能力随参考图增加</p>
    <div class="field"><label>名字</label><input id="newCatName" placeholder="例如：汤圆" /></div>
    <div class="field"><label>品种</label><input id="newCatBreed" placeholder="例如：银渐层" /></div>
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
    const body = {
      name,
      breed: $('#editCatBreed').value.trim() || null,
      age: Number.isNaN(age) ? null : age,
      weight_kg: Number.isNaN(parseFloat($('#editCatWeight').value)) ? null : parseFloat($('#editCatWeight').value)
    };
    try {
      await apiSend('PATCH', '/api/cats/' + catId, body);
      c.tag = $('#editCatTag').value.trim() || c.tag;
      await reloadCats();
      closeModal(); renderPage(); toast(`「${name}」的档案已更新`, '✏️');
    } catch (e) { apiErr(e); }
  },
  'del-cat': el => {
    const c = CATS[el.dataset.id];
    if (!c) return;
    if (Object.keys(CATS).length <= 1) { toast('至少要留一只猫的档案', '🐾'); return; }
    openModal(`<h3>删除「${c.name}」的档案</h3><p class="modal-sub">档案和它的参考图目录会一起移除；历史事件里仍保留「${c.name}」的记录，不做批量改写。</p>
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
        weight_kg: null
      });
      await reloadCats();
      state.selectedCat = 'cat_' + (Math.max(1, Number(out && out.id) || 1));
      closeModal(); renderPage(); toast(`${name} 已加入猫档案`, '🎉');
    } catch (e) { apiErr(e); }
  },
  'env-metric': el => { state.envMetric = el.dataset.metric; renderPage(); },
  'hist-range': el => { state.histRange = el.dataset.range; loadHist(); },
  'hist-reload': () => loadHist(),
  'hist-retry': () => { state.histFail = false; loadHist(); toast('正在重新拉取历史记录', '🔄'); },
  'hist-detail': el => {
    const date = el.dataset.date, time = el.dataset.time, kind = el.dataset.kind;
    const r = histRecords(date).find(x => x.time === time && x.kind === kind);
    if (!r) return;
    openModal(`<div class="modal-head"><h3>${HIST_KIND[r.kind][0]}记录</h3><button class="icon-btn" data-action="close-modal" aria-label="关闭">✕</button></div>
      <div class="modal-sub num">${r.date} ${r.time}</div>
      <div class="detail-list">
        <div><span>对象</span><strong>不归因到具体猫</strong></div>
        <div><span>内容</span><strong>${esc(r.text)}</strong></div>
        <div><span>来源</span><strong>${r.kind === 'dev' ? '设备指令回执' : r.kind === 'act' ? 'AI 区域事件（区域进出 + 停留时长）' : '称重事件 + 画面事件'}</strong></div>
        <div><span>状态</span><strong>${esc(r.sub || '已记录')}</strong></div>
      </div>
      ${r.kind === 'alert' ? `<div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">关闭</button><button class="btn btn-primary" data-action="open-event" data-id="${r.evId}">看回放</button></div>` : ''}`);
  },
  'env-range': el => { state.envRange = el.dataset.range; renderPage(); },
  'auth-toggle': async el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    if (!d) return;
    const next = !d.authorized;
    try {
      await apiSend('PATCH', '/api/devices/' + d.id + '/authorization', { authorized: next });
      d.authorized = next; renderPage();
      toast(next ? `已授权「${d.name}」控制` : `已收回「${d.name}」控制授权，转为只读`, next ? '🔓' : '🔒');
    } catch (e) { apiErr(e); }
  },
  'device-act': async el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    if (!d) return;
    if (!d.authorized) { toast(`「${d.name}」未授权，只能查看状态`, '🔒'); return; }
    if (!d.online) { toast(`「${d.name}」离线，指令下发会超时`, '📵'); return; }
    const short = d.name.replace('智能', '');
    const L = state.limits[d.id];
    let command = 'turn_on', params = {}, action = d.action;
    if (d.type === 'pet_feeder') { command = 'feed'; params = { portions: (L ? L.per : 15) / 15 }; action = `出粮 ${L ? L.per : 15} g`; }
    else if (d.type === 'water_fountain') { command = 'dispense_water'; params = { amount_ml: L ? L.per : 100 }; action = `出水 ${L ? L.per : 100} mL`; }
    try {
      const out = await apiSend('POST', '/api/devices/' + d.id + '/commands', { command, params });
      await reloadCommands();
      renderPage();
      if (out && out.status === 'success') {
        if (L) L.used++;
        toast(`已向「${d.name}」下发：${action}（已确认）`, '✅');
      } else {
        toast(`已向「${d.name}」下发：${action}（${CMD_LABEL.pending}，等回执）`, '📤');
      }
    } catch (e) {
      await reloadCommands();
      renderPage();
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
    try {
      const out = await apiSend('PATCH', '/api/devices/' + d.id + '/limits', {
        daily_operation_limit: Number.isNaN(daily) ? null : daily,
        single_feed_limit: Number.isNaN(per) ? null : per
      });
      if (!Number.isNaN(daily)) L.daily = out.daily_operation_limit ?? daily;
      if (!Number.isNaN(per)) L.per = per;
      L.used = out.used_today ?? L.used ?? 0;
      closeModal(); renderPage();
      toast(`「${d.name}」限制已保存：每日 ${L.daily} 次，单次 ${L.per} ${L.unit}`, '✅');
    } catch (e) { apiErr(e); }
  },
  'add-rule': () => ruleModal(null),
  'edit-rule': el => {
    const r = state.rules.find(x => x.id === el.dataset.id);
    if (r) ruleModal(r);
  },
  'save-rule': async el => {
    const id = el.dataset.id;
    const kind = $('#ruleKind').value, op = $('#ruleOp').value, act = $('#ruleAct').value;
    const val = parseFloat($('#ruleVal').value);
    const def = RULE_DEVICE[kind] || RULE_DEVICE.temp;
    if (Number.isNaN(val)) { toast('请填写条件数值', '⚠️'); return; }
    const condition = { metric: RULE_METRIC[kind], operator: op === '>' ? '>=' : '<=', value: val, action: RULE_CMD[act] };
    const device_id = (state.rules.find(r => r.id === id) || {}).devId || def;
    try {
      if (id) {
        await apiSend('PATCH', '/api/auto-rules/' + id, { description: ruleCond({ kind, op, val }) + ' · ' + ruleAct({ act }).act, condition });
        toast(`规则已更新：${ruleCond({ kind, op, val })}`, '⚙️');
      } else {
        await apiSend('POST', '/api/auto-rules', { device_id, description: ruleCond({ kind, op, val }) + ' · ' + ruleAct({ act }).act, condition, enabled: true });
        toast(`已新增规则：${ruleCond({ kind, op, val })}`, '➕');
      }
      await loadRules();
      closeModal(); renderPage();
    } catch (e) { apiErr(e); }
  },
  'del-rule': async el => {
    const r = state.rules.find(x => x.id === el.dataset.id);
    try {
      await apiSend('DELETE', '/api/auto-rules/' + el.dataset.id);
      await loadRules();
      closeModal(); renderPage();
      toast(r ? `已删除规则：${ruleCond(r)}` : '规则已删除', '🗑️');
    } catch (e) { apiErr(e); }
  },
  'rule-toggle': async el => {
    const r = state.rules.find(x => x.id === el.dataset.id);
    if (!r) return;
    try {
      await apiSend('PATCH', '/api/auto-rules/' + r.id, { enabled: !r.on });
      await loadRules(); renderPage();
      toast(`规则「${ruleCond(r)}」已${!r.on ? '启用' : '停用'}`, '⚙️');
    } catch (e) { apiErr(e); }
  },
  'add-device': () => {
    const opts = [
      ['ac', '空调', '❄️', '开启制冷 26 °C'],
      ['fan', '风扇', '🌀', '开启 1 档'],
      ['humidifier', '加湿器', '💦', '切到低档'],
      ['dehumidifier', '除湿机', '🌫️', '开启除湿'],
      ['pet_feeder', '智能出粮器', '🍚', '手动出粮 15 g'],
      ['water_fountain', '智能饮水机', '💧', '切换流动模式']
    ];
    openModal(`<h3>添加设备</h3><p class="modal-sub">只登记设备与授权，不改变物理连接；同一类设备可以加多台。</p>
      <div class="field"><label>设备类型</label><select id="newDevType">${opts.map(o => `<option value="${o[0]}">${o[1]}</option>`).join('')}</select></div>
      <div class="field"><label>名称</label><input id="newDevName" placeholder="例如：卧室风扇" /></div>
      <div class="field"><label>位置</label><input id="newDevRoom" placeholder="例如：卧室" /></div>
      <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">取消</button><button class="btn btn-primary" data-action="save-device">加入清单</button></div>`);
  },
  'save-device': async () => {
    const map = {
      ac: ['空调', '❄️', '开启制冷 26 °C'], fan: ['风扇', '🌀', '开启 1 档'],
      humidifier: ['加湿器', '💦', '切到低档'], dehumidifier: ['除湿机', '🌫️', '开启除湿'],
      pet_feeder: ['智能出粮器', '🍚', '手动出粮 15 g'], water_fountain: ['智能饮水机', '💧', '切换流动模式']
    };
    const type = $('#newDevType').value;
    const [defName] = map[type] || map.ac;
    const name = $('#newDevName').value.trim() || defName;
    const room = $('#newDevRoom').value.trim() || null;
    try {
      await apiSend('POST', '/api/devices', { name, device_type: type, room, online: false, state: {}, authorized: false });
      await loadBackend();
      closeModal(); renderPage(); toast(`已加入「${name}」，授权后才能下发控制`, '➕');
    } catch (e) { apiErr(e); }
  },
  'del-device': el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    if (!d) return;
    openModal(`<h3>移除「${d.name}」</h3><p class="modal-sub">移除后它不再出现在授权清单里，自动规则也不会再选它；物理设备本身不受影响，下次可以重新添加。</p>
      <div class="modal-actions"><button class="btn btn-ghost" data-action="close-modal">先留着</button><button class="btn btn-primary" data-action="confirm-del-device" data-id="${d.id}">确认移除</button></div>`);
  },
  'confirm-del-device': async el => {
    const d = state.devices.find(x => x.id === el.dataset.id);
    try {
      await apiSend('DELETE', '/api/devices/' + el.dataset.id);
      await loadBackend();
      closeModal(); renderPage(); toast(`已移除「${d ? d.name : '设备'}」`, '🗑️');
    } catch (e) { apiErr(e); }
  },
  'save-thresholds': async () => {
    const body = {};
    document.querySelectorAll('.th-input').forEach(inp => {
      const v = parseFloat(inp.value);
      if (Number.isNaN(v)) return;
      const field = SETTINGS_MAP[inp.dataset.key];
      state.thresholds[inp.dataset.key] = v;
      if (field) body[field] = v;
    });
    try {
      if (Object.keys(body).length) {
        const out = await apiSend('PATCH', '/api/settings', body);
        Object.keys(SETTINGS_MAP).forEach(k => {
          const v = out[SETTINGS_MAP[k]];
          if (v !== undefined && v !== null) state.thresholds[k] = v;
        });
      }
      state.retentionDays = state.thresholds.retention || 7;
      renderPage();
      toast(`阈值已保存到后端，回放可查最近 ${state.retentionDays} 天`, '✅');
    } catch (e) { apiErr(e); }
  },
  'save-roi': async () => {
    const conv = b => [b.x, b.y, b.w, b.h].map(v => +(Number(v) / 100).toFixed(3));
    const zones = {
      food: conv(state.roi.feeder),
      water: conv(state.roi.water),
      forbidden: []
    };
    try {
      await apiSend('PUT', '/api/settings/roi', { camera_id: CAM.id, zones });
      toast('ROI 已保存到后端，并推给 AI 的 ROI 配置', '🎯');
    } catch (e) { apiErr(e); }
  },
  'close-modal': closeModal
};


/* ---------- 挂载（Vue 外壳调用） ---------- */
/* 实时推送：/ws/events 有新事件/告警/设备状态就整体刷新一次数据（合并 1.5 s 内的多条） */
let wsTimer = null, wsRetry = null;
function connectWs() {
  const token = authToken();
  if (!token || typeof WebSocket === 'undefined') return;
  let ws;
  try {
    ws = new WebSocket(API_BASE.replace(/^http/, 'ws') + '/ws/events?token=' + encodeURIComponent(token));
  } catch (e) { return; }
  ws.onmessage = () => {
    clearTimeout(wsTimer);
    wsTimer = setTimeout(() => { if (authToken()) loadBackend(); }, 1500);
  };
  ws.onclose = () => { clearTimeout(wsRetry); wsRetry = setTimeout(() => { if (authToken()) connectWs(); }, 8000); };
  ws.onerror = () => { try { ws.close(); } catch (e) { /* 关闭失败忽略 */ } };
}
/* 实时检测框：GET /api/cameras/{id}/tracking，只画后端真给的 bbox（标签统一「猫」/「猫 #track_id」） */
let detTimer = null;
async function pollTracking() {
  const layer = document.getElementById('detLayer');
  if (!layer) return;
  if (!CAM.online) { layer.innerHTML = ''; return; }
  try {
    const out = await apiGet('/api/cameras/' + encodeURIComponent(CAM.id) + '/tracking');
    const dets = (out && out.detections) || [];
    if (!out || out.stale || !dets.length) { layer.innerHTML = ''; return; }
    layer.innerHTML = dets.map(d => {
      const b = d.bbox || [];
      if (b.length !== 4) return '';
      const label = d.track_id ? `猫 #${d.track_id}` : '猫';
      return `<span class="det-box" style="left:${(b[0] * 100).toFixed(2)}%;top:${(b[1] * 100).toFixed(2)}%;width:${(b[2] * 100).toFixed(2)}%;height:${(b[3] * 100).toFixed(2)}%"><span class="det-label">${label}</span></span>`;
    }).join('');
  } catch (e) { layer.innerHTML = ''; }
}
function startTrackingPoll() {
  clearInterval(detTimer);
  pollTracking();
  detTimer = setInterval(() => {
    if (state.page !== 'live') { clearInterval(detTimer); return; }
    pollTracking();
  }, 3000);
}
let replayTimer = null;
function startReplayTick() {
  clearInterval(replayTimer);
  replayTimer = setInterval(() => {
    if (!state.replayPlaying || state.page !== 'replay') { clearInterval(replayTimer); return; }
    state.replaySec = (state.replaySec + 60 * (parseFloat(state.speedReplay) || 1)) % 86400;
    const label = $('#replayTime');
    const fill = $('.rail-fill');
    if (label) label.textContent = `${fmtSec(state.replaySec).slice(0, 5)} / 24:00`;
    if (fill) fill.style.width = `${(state.replaySec / 86400 * 100).toFixed(2)}%`;
    const clock = $('#replayClock');
    if (clock) clock.textContent = fmtSec(state.replaySec).slice(0, 5);
    const mb = $('#momentBody');
    if (mb) mb.innerHTML = momentBody(state.replayDate, dayEvents(state.replayDate), state.replaySec);
  }, 1000);
}

let __pwInited = false
export function initConsole() {
  if (__pwInited) return
  __pwInited = true
document.addEventListener('click', e => {
  const el = e.target.closest('[data-action]');
  if (el && actions[el.dataset.action]) {
    e.stopPropagation();
    actions[el.dataset.action](el);
    return;
  }
  if (e.target.id === 'modalBackdrop') closeModal();
});

document.addEventListener('change', e => {
  if (e.target.id === 'replayDate') {
    const d = e.target.value;
    if (!d) return;
    if (d > TODAY) { toast('今天之后还没有录像', '📅'); e.target.value = TODAY; return; }
    state.replayDate = d; state.replaySec = 12 * 3600; state.selectedEvent = null; renderPage(); return;
  }
  if (e.target.id === 'alertDate') { state.alertDate = e.target.value || TODAY; renderPage(); return; }
  if (e.target.id === 'histKind') { state.histKind = e.target.value; loadHist(); return; }
  const el = e.target.closest('.roi-input');
  if (!el) return;
  const v = Math.max(0, Math.min(100, parseFloat(el.value) || 0));
  state.roi[el.dataset.box][el.dataset.pos] = v;
  renderPage();
  toast('ROI 已更新，预览框同步', '🎯');
});

document.addEventListener('input', e => {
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

$('#bellBtn').addEventListener('click', () => { state.page = 'alerts'; location.hash = 'alerts'; renderPage(); });
$('#avatarBtn').addEventListener('click', () => { state.page = 'cats'; location.hash = 'cats'; renderPage(); });
$('#mobileMenu').addEventListener('click', () => $('#sidebar').classList.toggle('open'));

/* 侧栏收起 / 展开，记住选择 */
(() => {
  const shell = document.querySelector('.app-shell');
  const btn = $('#sidebarToggle');
  if (!shell || !btn) return;
  if (localStorage.getItem('pw_side') === 'collapsed') shell.classList.add('side-collapsed');
  btn.addEventListener('click', () => {
    shell.classList.toggle('side-collapsed');
    const collapsed = shell.classList.contains('side-collapsed');
    localStorage.setItem('pw_side', collapsed ? 'collapsed' : 'open');
    btn.setAttribute('aria-label', collapsed ? '展开侧栏' : '收起侧栏');
  });
})();
window.addEventListener('hashchange', () => {
  const p = location.hash.replace('#', '');
  if (NAV.some(n => n.id === p) && p !== state.page) { state.page = p; renderPage(); }
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });
document.addEventListener('fullscreenchange', () => {
  const on = !!document.fullscreenElement;
  document.querySelectorAll('[data-action="fullscreen"] .fs-label').forEach(s => { s.textContent = on ? '退出' : '全屏'; });
});


setInterval(() => {
  const el = $('#camTimecode');
  if (el) {
    const now = new Date();
    el.textContent = `2026-12-23 ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
  }
}, 1000);

/* ---------- 启动 ---------- */
const initial = location.hash.replace('#', '');
if (NAV.some(n => n.id === initial)) state.page = initial;
renderPage();
loadBackend();
connectWs();





}
