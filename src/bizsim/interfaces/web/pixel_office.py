# 포켓몬·카이로소프트 감성의 HTML5 Canvas 도트 오피스 및 RPG NPC 대화창 렌더링 모듈
from __future__ import annotations

import json
from typing import Any


def render_pixel_office_html(scene_payload: dict[str, Any]) -> str:
    """실시간 기업 상태를 반영한 60fps 픽셀아트 사무실 캔버스 + 포켓몬풍 대화창 HTML을 생성한다."""
    data_json = json.dumps(scene_payload, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<style>
  @import url('https://cdn.jsdelivr.net/gh/projectnoonnu/noonfonts_six@1.2/DungGeunMo.woff');
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: transparent;
    font-family: 'DungGeunMo', 'Malgun Gothic', 'Apple SD Gothic Neo', monospace;
    color: #F8FAFC;
    overflow: hidden;
    user-select: none;
    -webkit-user-select: none;
  }}
  .game-shell {{
    width: 100%;
    background: #0B1220;
    border: 3px solid #334155;
    border-radius: 10px;
    overflow: hidden;
    box-shadow: 0 8px 24px rgba(0,0,0,0.45);
  }}
  .canvas-wrap {{
    position: relative;
    width: 100%;
    background: #0E1729;
    border-bottom: 3px solid #334155;
  }}
  canvas#officeCanvas {{
    display: block;
    width: 100%;
    height: auto;
    aspect-ratio: 320 / 168;
    image-rendering: pixelated;
    image-rendering: crisp-edges;
  }}
  .rpg-box {{
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 12px;
    background: linear-gradient(180deg, #16223C 0%, #0F172A 100%);
    border-top: 2px solid #475569;
    cursor: pointer;
    min-height: 86px;
    position: relative;
  }}
  .rpg-box:active {{
    background: #1C2B4B;
  }}
  .portrait-frame {{
    flex: 0 0 54px;
    width: 54px;
    height: 54px;
    background: #0B1220;
    border: 2px solid #64748B;
    border-radius: 6px;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: inset 0 0 0 2px #1E293B;
  }}
  canvas#portraitCanvas {{
    width: 48px;
    height: 48px;
    image-rendering: pixelated;
    image-rendering: crisp-edges;
  }}
  .rpg-content {{
    flex: 1;
    min-width: 0;
  }}
  .rpg-header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    margin-bottom: 4px;
  }}
  .rpg-speaker {{
    font-size: 13px;
    font-weight: 700;
    color: #38BDF8;
    letter-spacing: -0.02em;
  }}
  .rpg-role {{
    font-size: 11px;
    color: #94A3B8;
    margin-left: 4px;
  }}
  .rpg-pager {{
    font-size: 11px;
    color: #FDE047;
    white-space: nowrap;
  }}
  .rpg-text {{
    font-size: 13px;
    line-height: 1.45;
    color: #F1F5F9;
    word-break: keep-all;
  }}
  .mood-panic .rpg-speaker {{ color: #FCA5A5; }}
  .mood-warn .rpg-speaker {{ color: #FCD34D; }}
  .mood-happy .rpg-speaker {{ color: #6EE7B7; }}
  .blink-tri {{
    display: inline-block;
    animation: blink 0.9s steps(2, start) infinite;
    color: #FDE047;
    margin-left: 4px;
  }}
  @keyframes blink {{
    to {{ visibility: hidden; }}
  }}
</style>
</head>
<body>
<div class="game-shell">
  <div class="canvas-wrap">
    <canvas id="officeCanvas" width="320" height="168"></canvas>
  </div>
  <div id="rpgBox" class="rpg-box" title="탭하면 다음 캐릭터 대사를 볼 수 있습니다">
    <div class="portrait-frame">
      <canvas id="portraitCanvas" width="16" height="16"></canvas>
    </div>
    <div class="rpg-content">
      <div class="rpg-header">
        <div><span id="rpgSpeaker" class="rpg-speaker"></span><span id="rpgRole" class="rpg-role"></span></div>
        <div id="rpgPager" class="rpg-pager"></div>
      </div>
      <div id="rpgText" class="rpg-text"></div>
    </div>
  </div>
</div>

<script>
const STATE = {data_json};

// 12x16 픽셀 캐릭터 스프라이트 템플릿 (팔레트 키 치환)
const CHAR_TEMPLATE = [
  "....HHHH....",
  "...HHHHHH...",
  "..HHHHHHHH..",
  "..HSSSSSSH..",
  "..HSESES.H..",
  "..HSSSSSSH..",
  "...SSMMSS...",
  "....SSSS....",
  "..CCCCCCCC..",
  ".CCACCCCACC.",
  ".CCACCCCACC.",
  "..CCCCCCCC..",
  "...PP..PP...",
  "...PP..PP...",
  "..BB....BB..",
  "............"
];
const CHAR_WALK_ALT = [
  "....HHHH....",
  "...HHHHHH...",
  "..HHHHHHHH..",
  "..HSSSSSSH..",
  "..HSESES.H..",
  "..HSSSSSSH..",
  "...SSMMSS...",
  "....SSSS....",
  "..CCCCCCCC..",
  ".CCACCCCACC.",
  ".CCACCCCACC.",
  "..CCCCCCCC..",
  "..PP....PP..",
  "...PP..PP...",
  "...BB..BB...",
  "............"
];

const PALETTES = {{
  ceo:         {{ H: "#1E293B", S: "#FCD5B5", E: "#0F172A", M: "#D97757", C: "#2563EB", A: "#F8FAFC", P: "#1E293B", B: "#0F172A" }},
  cfo:         {{ H: "#334155", S: "#FCD5B5", E: "#38BDF8", M: "#C26D53", C: "#0F766E", A: "#99F6E4", P: "#1E293B", B: "#0F172A" }},
  factory:     {{ H: "#F59E0B", S: "#F0BA8C", E: "#0F172A", M: "#B45309", C: "#475569", A: "#FBBF24", P: "#334155", B: "#1E293B" }},
  buyer:       {{ H: "#4C1D95", S: "#FDE2C8", E: "#0F172A", M: "#D97757", C: "#7C3AED", A: "#E9D5FF", P: "#1F2937", B: "#111827" }},
  cs_parttime: {{ H: "#EC4899", S: "#FDE2C8", E: "#0F172A", M: "#FB7185", C: "#F472B6", A: "#FCE7F3", P: "#334155", B: "#1E293B" }},
  qa_inspector:{{ H: "#EAB308", S: "#FCD5B5", E: "#0F172A", M: "#C26D53", C: "#16A34A", A: "#BBF7D0", P: "#1E293B", B: "#0F172A" }},
  marketer:    {{ H: "#06B6D4", S: "#FDE2C8", E: "#0F172A", M: "#F472B6", C: "#0EA5E9", A: "#E0F2FE", P: "#1E293B", B: "#0F172A" }},
  customer:    {{ H: "#DC2626", S: "#FCD5B5", E: "#7F1D1D", M: "#EF4444", C: "#991B1B", A: "#FCA5A5", P: "#374151", B: "#111827" }},
}};

function drawSprite(ctx, grid, pal, ox, oy, scale=1) {{
  for (let y = 0; y < grid.length; y++) {{
    const row = grid[y];
    for (let x = 0; x < row.length; x++) {{
      const ch = row[x];
      if (ch === ".") continue;
      const col = pal[ch];
      if (!col) continue;
      ctx.fillStyle = col;
      ctx.fillRect(Math.round(ox + x * scale), Math.round(oy + y * scale), scale, scale);
    }}
  }}
}}

function drawPortrait(speakerId, mood) {{
  const pCanvas = document.getElementById("portraitCanvas");
  const pCtx = pCanvas.getContext("2d");
  pCtx.clearRect(0, 0, 16, 16);
  const bgMap = {{ normal: "#1E293B", happy: "#064E3B", warn: "#78350F", panic: "#7F1D1D" }};
  pCtx.fillStyle = bgMap[mood] || "#1E293B";
  pCtx.fillRect(0, 0, 16, 16);
  const pal = PALETTES[speakerId] || PALETTES.ceo;
  // 16x16 클로즈업 픽셀 초상화
  const face = [
    "....HHHHHHHH....",
    "...HHHHHHHHHH...",
    "..HHHHHHHHHHHH..",
    "..HHSSSSSSSSHH..",
    "..HSSSSSSSSSSH..",
    "..HSSESSSSESHH..",
    "..HSSESSSSESHH..",
    "..HSSSSSSSSSSH..",
    "..HSSSSMMSSSSH..",
    "...HSSSSSSSS H..",
    "....SSSSSSSS....",
    "..CCCCCCCCCCCC..",
    ".CCCACCCCCCACCC.",
    ".CCCACCCCCCACCC.",
    ".CCCCCCCCCCCCCC.",
    ".CCCCCCCCCCCCCC."
  ];
  for (let y = 0; y < 16; y++) {{
    for (let x = 0; x < 16; x++) {{
      const ch = face[y][x];
      if (ch === "." || ch === " ") continue;
      if (pal[ch]) {{
        pCtx.fillStyle = pal[ch];
        pCtx.fillRect(x, y, 1, 1);
      }}
    }}
  }}
  // 소품 픽셀 포인트 (안경/헤드셋/안전모/화남표시)
  if (speakerId === "cfo") {{
    pCtx.fillStyle = "#38BDF8";
    pCtx.fillRect(4, 5, 3, 2); pCtx.fillRect(9, 5, 3, 2); pCtx.fillRect(7, 6, 2, 1);
  }} else if (speakerId === "cs_parttime") {{
    pCtx.fillStyle = "#F43F5E";
    pCtx.fillRect(1, 5, 2, 4); pCtx.fillRect(13, 5, 2, 4); pCtx.fillRect(2, 8, 4, 1);
  }} else if (speakerId === "customer" || mood === "panic") {{
    pCtx.fillStyle = "#EF4444";
    pCtx.fillRect(12, 2, 3, 1); pCtx.fillRect(13, 1, 1, 3);
  }}
}}

// 포켓몬풍 RPG 대화창 로직
const DIALOGUES = (STATE.dialogues && STATE.dialogues.length) ? STATE.dialogues : [
  {{ speaker_id: "ceo", speaker_name: "대표 (나)", speaker_role: "CEO", mood: "normal", text: "오늘도 회사를 힘차게 경영해 보자!" }}
];
let dlgIdx = 0;
function renderDialogue() {{
  const d = DIALOGUES[dlgIdx % DIALOGUES.length];
  const box = document.getElementById("rpgBox");
  box.className = "rpg-box mood-" + (d.mood || "normal");
  document.getElementById("rpgSpeaker").textContent = d.speaker_name;
  document.getElementById("rpgRole").textContent = "· " + d.speaker_role;
  document.getElementById("rpgPager").textContent = "▶ 탭 (" + ((dlgIdx % DIALOGUES.length) + 1) + "/" + DIALOGUES.length + ")";
  document.getElementById("rpgText").innerHTML = d.text + '<span class="blink-tri">▼</span>';
  drawPortrait(d.speaker_id, d.mood || "normal");
}}
document.getElementById("rpgBox").addEventListener("click", () => {{
  dlgIdx = (dlgIdx + 1) % DIALOGUES.length;
  renderDialogue();
}});
renderDialogue();

// ---------- 60fps 픽셀 오피스 캔버스 ----------
const canvas = document.getElementById("officeCanvas");
const ctx = canvas.getContext("2d");
ctx.imageSmoothingEnabled = false;

const TIER = STATE.office_level || 1;
const SEASON = STATE.season_label || "평수기";
const HIRED = STATE.hired_staff || [];
const INV_UNITS = STATE.inventory_units || 0;
const UNINSP = STATE.inventory_uninspected || 0;
const HAS_CLIFF = !!STATE.has_cash_cliff;
const OVERDRAFT = (STATE.overdraft_used || 0) > 0;
const CS_BACKLOG = STATE.cs_backlog || 0;
const OPEN_PO = STATE.open_po_qty || 0;
const LAST_PROFIT = STATE.last_op_profit || 0;
const TARGET_STATIONS = (STATE.active_stations && STATE.active_stations.length) ? STATE.active_stations : ["desk"];

const STATION_COORDS = {{
  desk:       {{ x: 148, y: 92, label: "경영중!" }},
  qa:         {{ x: 244, y: 112, label: "🔍 검수!" }},
  cs:         {{ x: 74,  y: 92, label: "📞 CS대응!" }},
  marketing:  {{ x: 58,  y: 126, label: "🎬 촬영!" }},
  b2b:        {{ x: 184, y: 124, label: "🤝 영업!" }},
  automation: {{ x: 118, y: 88, label: "🤖 자동화!" }},
}};

const ceo = {{
  x: 148, y: 96,
  targetIdx: 0,
  waitTimer: 40,
  bubble: STATE.ceo_bubble || "열일중!",
  frame: 0,
}};

const weatherParts = Array.from({{ length: 18 }}, (_, i) => ({{
  x: (i * 19) % 72,
  y: (i * 13) % 28,
  speed: 0.25 + (i % 3) * 0.14
}}));

const coins = LAST_PROFIT > 0 ? Array.from({{ length: 6 }}, (_, i) => ({{
  x: 130 + i * 16,
  y: 100 - (i % 3) * 12,
  vy: 0.35 + (i % 2) * 0.15,
  life: i * 12
}})) : [];

let tick = 0;

function drawPixelBubble(x, y, text, bg="#FFFFFF", fg="#0F172A") {{
  ctx.font = "bold 7px monospace";
  const w = Math.max(28, text.length * 6 + 8);
  const bx = Math.max(4, Math.min(316 - w, Math.round(x - w / 2)));
  const by = Math.max(18, Math.round(y - 16));
  ctx.fillStyle = "#0F172A";
  ctx.fillRect(bx - 1, by - 1, w + 2, 12);
  ctx.fillStyle = bg;
  ctx.fillRect(bx, by, w, 10);
  ctx.fillRect(Math.round(x) - 1, by + 10, 3, 2);
  ctx.fillStyle = fg;
  ctx.fillText(text, bx + 4, by + 8);
}}

function drawWindow(wx, wy, ww, wh) {{
  ctx.fillStyle = "#1E293B";
  ctx.fillRect(wx - 2, wy - 2, ww + 4, wh + 4);
  const sky = SEASON === "극성수기" ? "#1E3A5F" : (SEASON === "비수기" ? "#334155" : (SEASON === "성수기" ? "#0369A1" : "#1D4ED8"));
  ctx.fillStyle = sky;
  ctx.fillRect(wx, wy, ww, wh);
  // 도시 실루엣
  ctx.fillStyle = "#0F172A";
  for (let bx = 0; bx < ww; bx += 9) {{
    const bh = 6 + ((bx * 7) % 10);
    ctx.fillRect(wx + bx, wy + wh - bh, 7, bh);
  }}
  // 계절 날씨 파티클
  weatherParts.forEach(p => {{
    p.y = (p.y + p.speed) % wh;
    p.x = (p.x + (SEASON === "성수기" ? 0.2 : 0.05)) % ww;
    ctx.fillStyle = SEASON === "극성수기" ? "#F8FAFC" : (SEASON === "성수기" ? "#F9A8D4" : (SEASON === "비수기" ? "#60A5FA" : "#FDE047"));
    ctx.fillRect(Math.round(wx + p.x), Math.round(wy + p.y), SEASON === "비수기" ? 1 : 2, SEASON === "비수기" ? 3 : 2);
  }});
  // 창틀 십자
  ctx.fillStyle = "#334155";
  ctx.fillRect(wx + Math.floor(ww / 2), wy, 2, wh);
  ctx.fillRect(wx, wy + Math.floor(wh / 2), ww, 2);
}}

function drawDesk(dx, dy, monitorOn=true, accent="#38BDF8") {{
  ctx.fillStyle = "#78350F";
  ctx.fillRect(dx, dy, 34, 14);
  ctx.fillStyle = "#92400E";
  ctx.fillRect(dx + 1, dy + 1, 32, 6);
  ctx.fillStyle = "#451A03";
  ctx.fillRect(dx + 2, dy + 14, 3, 5);
  ctx.fillRect(dx + 29, dy + 14, 3, 5);
  // 모니터
  ctx.fillStyle = "#0F172A";
  ctx.fillRect(dx + 11, dy - 7, 12, 9);
  ctx.fillStyle = monitorOn ? (tick % 40 < 20 ? accent : "#0EA5E9") : "#334155";
  ctx.fillRect(dx + 12, dy - 6, 10, 6);
  ctx.fillStyle = "#64748B";
  ctx.fillRect(dx + 16, dy + 2, 2, 2);
}}

function drawOfficeBackground() {{
  // 벽 & 바닥 타일 (사무실 Lv.1 ~ Lv.3 진화!)
  if (TIER === 1) {{
    // Lv.1 원룸 자취방 창고 (따뜻한 우드 + 작은 침대)
    ctx.fillStyle = "#292524";
    ctx.fillRect(0, 16, 320, 44);
    ctx.fillStyle = "#44403C";
    ctx.fillRect(0, 58, 320, 4);
    for (let y = 62; y < 168; y += 10) {{
      for (let x = 0; x < 320; x += 24) {{
        ctx.fillStyle = ((x / 24 + y / 10) % 2 === 0) ? "#574332" : "#4A3829";
        ctx.fillRect(x, y, 24, 10);
      }}
    }}
    drawWindow(124, 22, 72, 28);
    // 자취방 침대 (좌상단)
    ctx.fillStyle = "#334155"; ctx.fillRect(10, 68, 42, 22);
    ctx.fillStyle = "#E2E8F0"; ctx.fillRect(12, 70, 10, 16); // 베개
    ctx.fillStyle = "#2563EB"; ctx.fillRect(23, 70, 27, 18); // 이불
    // 대표 책상
    drawDesk(136, 78, true, "#38BDF8");
    // 촬영 삼각대 (작은)
    ctx.fillStyle = "#94A3B8"; ctx.fillRect(42, 126, 2, 14);
    ctx.fillStyle = "#FDE047"; ctx.fillRect(40, 122, 6, 4);
  }} else if (TIER === 2) {{
    // Lv.2 성수동 공유오피스 (모던 네이비·유리 파티션·커피머신)
    ctx.fillStyle = "#1E293B";
    ctx.fillRect(0, 16, 320, 44);
    ctx.fillStyle = "#334155";
    ctx.fillRect(0, 58, 320, 4);
    for (let y = 62; y < 168; y += 12) {{
      for (let x = 0; x < 320; x += 16) {{
        ctx.fillStyle = ((x / 16 + y / 12) % 2 === 0) ? "#1E293B" : "#172033";
        ctx.fillRect(x, y, 16, 12);
      }}
    }}
    drawWindow(116, 20, 88, 30);
    // 화이트보드 (우측 벽)
    ctx.fillStyle = "#E2E8F0"; ctx.fillRect(220, 22, 46, 24);
    ctx.fillStyle = "#10B981"; ctx.fillRect(226, 38, 8, 4); ctx.fillRect(236, 34, 8, 8); ctx.fillRect(246, 28, 8, 14);
    // 커피 머신 (좌측 벽)
    ctx.fillStyle = "#475569"; ctx.fillRect(16, 42, 16, 18);
    ctx.fillStyle = "#EF4444"; ctx.fillRect(20, 46, 8, 5);
    // 책상 3대 (CS, 대표, 마케팅/B2B)
    drawDesk(60, 78, HIRED.includes("cs_parttime"), "#F472B6");
    drawDesk(136, 78, true, "#38BDF8");
    drawDesk(42, 122, HIRED.includes("marketer"), "#0EA5E9");
    // B2B 회의 테이블
    ctx.fillStyle = "#334155"; ctx.fillRect(166, 126, 44, 18);
    ctx.fillStyle = "#475569"; ctx.fillRect(168, 128, 40, 12);
  }} else {{
    // Lv.3 단독 브랜드 사옥 & 물류센터 (스튜디오 + 네온사인 + 트로피 + 대형 랙)
    ctx.fillStyle = "#0F172A";
    ctx.fillRect(0, 16, 320, 44);
    ctx.fillStyle = "#0EA5E9";
    ctx.fillRect(0, 58, 320, 3);
    for (let y = 61; y < 168; y += 12) {{
      for (let x = 0; x < 320; x += 16) {{
        ctx.fillStyle = ((x / 16 + y / 12) % 2 === 0) ? "#162036" : "#111A2E";
        ctx.fillRect(x, y, 16, 12);
      }}
    }}
    drawWindow(108, 18, 104, 30);
    // 네온 브랜드 간판
    ctx.fillStyle = "#1E293B"; ctx.fillRect(14, 22, 74, 16);
    ctx.fillStyle = (tick % 50 < 40) ? "#38BDF8" : "#FDE047";
    ctx.font = "bold 8px monospace";
    ctx.fillText("MINI HOOD HQ", 20, 33);
    // 트로피 진열장
    ctx.fillStyle = "#334155"; ctx.fillRect(224, 22, 40, 26);
    ctx.fillStyle = "#FACC15"; ctx.fillRect(230, 30, 6, 8); ctx.fillRect(241, 28, 6, 10); ctx.fillRect(252, 31, 6, 7);
    // 스튜디오 조명 호리존
    ctx.fillStyle = "#1E293B"; ctx.fillRect(22, 114, 52, 36);
    ctx.fillStyle = "#FEF08A"; ctx.fillRect(26, 116, 8, 8); ctx.fillRect(62, 116, 8, 8);
    // CEO·팀원 데스크 & B2B 쇼룸
    drawDesk(64, 78, HIRED.includes("cs_parttime"), "#F472B6");
    drawDesk(136, 78, true, "#38BDF8");
    ctx.fillStyle = "#1E3A5F"; ctx.fillRect(166, 124, 48, 20);
    ctx.fillStyle = "#38BDF8"; ctx.fillRect(170, 128, 40, 12);
  }}

  // 우측 창고 구역 (보유 재고만큼 실제 택배 박스 쌓임!)
  ctx.fillStyle = "rgba(15, 23, 42, 0.55)";
  ctx.fillRect(230, 68, 82, 86);
  ctx.strokeStyle = "#475569";
  ctx.lineWidth = 1;
  ctx.strokeRect(230.5, 68.5, 81, 85);
  ctx.font = "bold 6px monospace";
  ctx.fillStyle = "#94A3B8";
  ctx.fillText("WAREHOUSE " + INV_UNITS, 234, 76);

  const totalBoxes = Math.min(24, Math.ceil(INV_UNITS / 25));
  const uninspBoxes = Math.min(totalBoxes, Math.ceil(UNINSP / 25));
  for (let i = 0; i < totalBoxes; i++) {{
    const col = i % 6;
    const row = Math.floor(i / 6);
    const bx = 235 + col * 12;
    const by = 138 - row * 12;
    const isUninsp = i >= (totalBoxes - uninspBoxes);
    ctx.fillStyle = isUninsp ? "#B45309" : "#D97706";
    ctx.fillRect(bx, by, 10, 10);
    ctx.fillStyle = isUninsp ? "#FDE047" : "#FEF3C7";
    ctx.fillRect(bx + 1, by + 1, 8, 2);
    if (isUninsp) {{
      ctx.fillStyle = "#EF4444";
      ctx.fillRect(bx + 4, by + 4, 2, 4);
    }} else {{
      ctx.fillStyle = "#10B981";
      ctx.fillRect(bx + 3, by + 5, 4, 2);
    }}
  }}

  // 입고 대기 PO 트럭 표시
  if (OPEN_PO > 0) {{
    const tx = 276 + Math.round(Math.sin(tick * 0.08) * 2);
    ctx.fillStyle = "#38BDF8"; ctx.fillRect(tx, 52, 24, 12);
    ctx.fillStyle = "#F8FAFC"; ctx.fillRect(tx + 24, 55, 10, 9);
    ctx.fillStyle = "#0F172A"; ctx.fillRect(tx + 4, 63, 4, 4); ctx.fillRect(tx + 25, 63, 4, 4);
    ctx.fillStyle = "#0F172A"; ctx.font = "bold 6px monospace"; ctx.fillText("PO", tx + 6, 61);
  }}

  // 현금 절벽 / 마이너스 경보 사이렌
  if (HAS_CLIFF || OVERDRAFT) {{
    const flash = (tick % 24) < 12;
    ctx.fillStyle = flash ? "#EF4444" : "#7F1D1D";
    ctx.fillRect(286, 22, 16, 12);
    ctx.fillStyle = "#FEE2E2";
    ctx.font = "bold 7px monospace";
    ctx.fillText("!", 292, 31);
    if (flash) {{
      ctx.fillStyle = "rgba(239, 68, 68, 0.14)";
      ctx.fillRect(0, 16, 320, 152);
    }}
  }}
}}

function drawStaffAndCeo() {{
  const walkFrame = (Math.floor(tick / 12) % 2 === 0) ? CHAR_TEMPLATE : CHAR_WALK_ALT;

  // 채용된 팀원 캐릭터들
  if (HIRED.includes("cs_parttime")) {{
    drawSprite(ctx, walkFrame, PALETTES.cs_parttime, 72, 74, 1);
    if (tick % 160 < 50) drawPixelBubble(78, 74, "CS완료!", "#FCE7F3", "#9D174D");
  }}
  if (HIRED.includes("qa_inspector")) {{
    drawSprite(ctx, walkFrame, PALETTES.qa_inspector, 250, 94, 1);
    if (tick % 180 >= 60 && tick % 180 < 110) drawPixelBubble(256, 94, "검수OK!", "#DCFCE7", "#166534");
  }}
  if (HIRED.includes("marketer")) {{
    drawSprite(ctx, walkFrame, PALETTES.marketer, 52, 114, 1);
    if (tick % 200 >= 110 && tick % 200 < 160) drawPixelBubble(58, 114, "릴스UP!", "#E0F2FE", "#075985");
  }}

  // CEO 이동 AI (선택된 업무 스테이션 순회)
  const stKey = TARGET_STATIONS[ceo.targetIdx % TARGET_STATIONS.length] || "desk";
  const tgt = STATION_COORDS[stKey] || STATION_COORDS.desk;
  const dx = tgt.x - ceo.x;
  const dy = tgt.y - ceo.y;
  const dist = Math.hypot(dx, dy);
  let moving = false;
  if (dist > 1.5) {{
    ceo.x += (dx / dist) * 0.75;
    ceo.y += (dy / dist) * 0.75;
    moving = true;
  }} else {{
    ceo.waitTimer -= 1;
    if (ceo.waitTimer <= 0) {{
      ceo.targetIdx = (ceo.targetIdx + 1) % TARGET_STATIONS.length;
      ceo.waitTimer = 85;
    }}
  }}
  const ceoGrid = moving ? walkFrame : CHAR_TEMPLATE;
  drawSprite(ctx, ceoGrid, PALETTES.ceo, ceo.x, ceo.y, 1);

  // CEO 말풍선 (CS 폭증 시 땀방울 경보 우선)
  if (CS_BACKLOG >= 12) {{
    drawPixelBubble(ceo.x + 6, ceo.y, "CS폭주!", "#FEE2E2", "#991B1B");
  }} else if (!moving && tick % 120 < 75) {{
    drawPixelBubble(ceo.x + 6, ceo.y, tgt.label || ceo.bubble, "#FFFFFF", "#0F172A");
  }}

  // 흑자 코인 이펙트
  coins.forEach(c => {{
    c.y -= c.vy;
    c.life += 1;
    if (c.life > 75) {{
      c.y = 104;
      c.life = 0;
    }}
    ctx.fillStyle = "#FACC15";
    ctx.fillRect(Math.round(c.x), Math.round(c.y), 4, 4);
    ctx.fillStyle = "#FEF9C3";
    ctx.fillRect(Math.round(c.x) + 1, Math.round(c.y) + 1, 2, 2);
  }});
}}

function drawTopHud() {{
  ctx.fillStyle = "#090F1C";
  ctx.fillRect(0, 0, 320, 16);
  ctx.fillStyle = "#1E293B";
  ctx.fillRect(0, 15, 320, 1);
  ctx.font = "bold 8px monospace";
  ctx.fillStyle = "#FACC15";
  ctx.fillText("LV." + TIER + " " + (STATE.office_short || "OFFICE"), 6, 11);
  ctx.fillStyle = "#38BDF8";
  ctx.fillText("W" + String(STATE.week || 0).padStart(2, "0") + "/52", 142, 11);
  ctx.fillStyle = "#6EE7B7";
  ctx.fillText("TEAM:" + (1 + HIRED.length), 196, 11);
  ctx.fillStyle = "#CBD5E1";
  ctx.fillText(SEASON, 260, 11);
}}

function loop() {{
  tick += 1;
  ctx.clearRect(0, 0, 320, 168);
  drawOfficeBackground();
  drawStaffAndCeo();
  drawTopHud();
  requestAnimationFrame(loop);
}}
loop();
</script>
</body>
</html>
"""
