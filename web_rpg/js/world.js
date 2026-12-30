// HiDPI 초선명 한글 + 60fps 살아 움직이는 도트 오피스 월드(자율 행동·파티클·조명·택배출고) 및 애니메이션 위기 배틀 렌더러
window.BizWorld = (() => {
  const WORLD_W = 320;
  const WORLD_H = 224;

  const STATIONS = [
    { id: "cs",        label: "CS·고객",    panel: "tasks",   x: 56,  y: 96,  rx: 22, ry: 64, rw: 68, rh: 42 },
    { id: "desk",      label: "구축·성장",   panel: "hero",    x: 152, y: 102, rx: 118, ry: 70, rw: 68, rh: 44 },
    { id: "cfo",       label: "CFO·재무",    panel: "finance", x: 248, y: 94,  rx: 210, ry: 62, rw: 82, rh: 40 },
    { id: "studio",    label: "촬영·마케팅", panel: "tasks",   x: 60,  y: 170, rx: 20, ry: 138, rw: 78, rh: 52 },
    { id: "b2b",       label: "B2B 미팅",    panel: "tasks",   x: 162, y: 170, rx: 122, ry: 140, rw: 76, rh: 48 },
    { id: "warehouse", label: "창고·발주",   panel: "finance", x: 262, y: 168, rx: 218, ry: 118, rw: 92, rh: 92 },
  ];

  const IDLE_CHATTER = {
    desk:      ["매크로 코딩 중!", "오늘도 매출 떡상!", "카페인 충전 ☕", "전략 구상 중..."],
    studio:    ["릴스 촬영 찰칵!", "상세페이지 수정!", "조명 완벽해 ✨"],
    warehouse: ["로트 검수 OK!", "재고 수량 체크!", "포장 상태 완벽!"],
    cs:        ["리뷰 정성 답글!", "고객님 감사합니다!", "클레임 방어 중!"],
    b2b:       ["입점 제안서 정리!", "바이어 미팅 준비!", "대량 납품 가자!"],
    cfo:       ["현금흐름 체크!", "정산 예정 확인!", "부가세 대비 중!"],
  };

  function createWorld(canvas, onInteractStation) {
    const ctx = canvas.getContext("2d");

    const hero = {
      x: 152, y: 114, tx: 152, ty: 114,
      flipX: false,
      bubble: "창업 화이팅!", bubbleTimer: 120,
      moving: false,
      idleFrames: 0,
      workStation: "desk",
      workTimer: 100,
    };

    // 살아 움직이는 NPC 자율 순찰 상태
    const npcs = {
      cfo:          { x: 234, y: 80,  tx: 234, ty: 80,  flipX: false, wait: 60,  pts: [[234, 80], [260, 84], [202, 92]], bubble: "", bTimer: 0 },
      buyer:        { x: 156, y: 152, tx: 156, ty: 152, flipX: false, wait: 90,  pts: [[142, 152], [174, 154], [156, 174]], bubble: "", bTimer: 0 },
      cs_parttime:  { x: 46,  y: 78,  tx: 46,  ty: 78,  flipX: false, wait: 50,  pts: [[36, 80], [64, 84], [52, 96]], bubble: "", bTimer: 0 },
      qa_inspector: { x: 244, y: 138, tx: 244, ty: 138, flipX: false, wait: 55,  pts: [[234, 134], [268, 140], [248, 166]], bubble: "", bTimer: 0 },
      marketer:     { x: 44,  y: 154, tx: 44,  ty: 154, flipX: false, wait: 45,  pts: [[34, 154], [72, 156], [52, 176]], bubble: "", bTimer: 0 },
      ops_lead:     { x: 144, y: 146, tx: 144, ty: 146, flipX: false, wait: 65,  pts: [[134, 144], [176, 148], [154, 164]], bubble: "", bTimer: 0 },
      courier:      { x: 332, y: 176, active: false, phase: 0, cooldown: 160, flipX: true },
    };

    const heldDirs = { up: false, down: false, left: false, right: false };
    const floaters = [];   // { x, y, text, color, life, maxLife, big }
    const particles = [];  // { x, y, vx, vy, color, size, life, maxLife, kind }
    const ripples = [];    // { x, y, r, maxR, color, life }
    const weather = Array.from({ length: 26 }, (_, i) => ({
      x: (i * 19) % 108,
      y: (i * 11) % 36,
      sp: 0.22 + (i % 4) * 0.12,
    }));

    let stateRef = null;
    let draftRef = null;
    let previewRef = null;
    let tick = 0;
    let shakeTimer = 0;
    let studioFlash = 0;
    let pendingStationClick = null;

    // 현재 캔버스 HiDPI 좌표 변환 캐시
    let view = { dpr: 1, s: 1, ox: 0, oy: 0, cw: WORLD_W, ch: WORLD_H };

    function syncCanvasSize() {
      const rect = canvas.getBoundingClientRect ? canvas.getBoundingClientRect() : { width: 320, height: 224 };
      const cssW = Math.max(240, rect.width || 320);
      const cssH = Math.max(180, rect.height || 224);
      const dpr = Math.min(3, Math.max(1, (typeof window !== "undefined" && window.devicePixelRatio) || 1));
      const targetW = Math.round(cssW * dpr);
      const targetH = Math.round(cssH * dpr);
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW;
        canvas.height = targetH;
      }
      const s = Math.min(targetW / WORLD_W, targetH / WORLD_H);
      const ox = Math.floor((targetW - WORLD_W * s) / 2);
      const oy = Math.floor((targetH - WORLD_H * s) / 2);
      view = { dpr, s, ox, oy, cw: targetW, ch: targetH };
    }

    function wx(x) { return view.ox + x * view.s; }
    function wy(y) { return view.oy + y * view.s; }
    function pxRect(x, y, w, h, color) {
      if (color) ctx.fillStyle = color;
      ctx.fillRect(
        Math.floor(view.ox + x * view.s),
        Math.floor(view.oy + y * view.s),
        Math.max(1, Math.ceil(w * view.s)),
        Math.max(1, Math.ceil(h * view.s))
      );
    }

    function spawnFloater(text, color = "#FACC15", x = hero.x + 6, y = hero.y - 8, big = false) {
      floaters.push({ x, y, text, color, life: 88, maxLife: 88, big });
    }

    function spawnParticle(x, y, color, kind = "spark", count = 1) {
      for (let i = 0; i < count; i++) {
        const ang = Math.random() * Math.PI * 2;
        const spd = kind === "confetti" ? 0.7 + Math.random() * 1.4 : kind === "steam" ? 0.15 : 0.25 + Math.random() * 0.65;
        particles.push({
          x, y,
          vx: kind === "steam" ? (Math.random() - 0.5) * 0.18 : Math.cos(ang) * spd,
          vy: kind === "steam" ? -0.35 - Math.random() * 0.2 : kind === "confetti" ? -1.4 - Math.random() * 1.2 : Math.sin(ang) * spd - 0.35,
          color,
          size: kind === "confetti" ? 2.6 : kind === "dust" ? 2.0 : 2.2,
          life: kind === "confetti" ? 56 : kind === "steam" ? 34 : 26,
          maxLife: kind === "confetti" ? 56 : kind === "steam" ? 34 : 26,
          kind,
        });
      }
    }

    function celebrate(kind = "coin") {
      if (kind === "level") {
        shakeTimer = 14;
        const cols = ["#FACC15", "#38BDF8", "#34D399", "#F472B6", "#FFFFFF"];
        for (let i = 0; i < 28; i++) {
          spawnParticle(hero.x + 6, hero.y + 4, cols[i % cols.length], "confetti", 1);
        }
      } else if (kind === "quest") {
        shakeTimer = 8;
        spawnParticle(hero.x + 6, hero.y + 4, "#FACC15", "confetti", 14);
        spawnParticle(hero.x + 6, hero.y + 4, "#38BDF8", "confetti", 10);
      } else if (kind === "danger") {
        shakeTimer = 12;
      } else {
        spawnParticle(hero.x + 6, hero.y + 4, "#FACC15", "spark", 10);
      }
    }

    function setBubble(text, dur = 120) {
      hero.bubble = text;
      hero.bubbleTimer = dur;
    }

    function walkToStation(stationId, triggerCallback = false) {
      const st = STATIONS.find((s) => s.id === stationId);
      if (!st) return;
      hero.tx = st.x;
      hero.ty = st.y;
      hero.idleFrames = 0;
      pendingStationClick = triggerCallback ? st : null;
    }

    function findNearestStation() {
      let best = null;
      let bestDist = 44;
      for (const st of STATIONS) {
        const d = Math.hypot(hero.x - st.x, hero.y - st.y);
        if (d < bestDist) {
          bestDist = d;
          best = st;
        }
      }
      return best;
    }

    // 캔버스 터치/클릭 -> 바닥 리플 + 캐릭터 이동 및 스테이션 상호작용
    canvas.addEventListener("pointerdown", (e) => {
      syncCanvasSize();
      const rect = canvas.getBoundingClientRect();
      const canvasX = (e.clientX - rect.left) * view.dpr;
      const canvasY = (e.clientY - rect.top) * view.dpr;
      const cx = (canvasX - view.ox) / view.s;
      const cy = (canvasY - view.oy) / view.s;
      if (cx < 0 || cx > WORLD_W || cy < 0 || cy > WORLD_H) return;

      hero.idleFrames = 0;
      ripples.push({ x: cx, y: cy, r: 2, maxR: 16, color: "#38BDF8", life: 20 });

      const hit = STATIONS.find((s) => cx >= s.rx && cx <= s.rx + s.rw && cy >= s.ry && cy <= s.ry + s.rh);
      if (hit) {
        window.BizAudio.tap();
        hero.tx = hit.x;
        hero.ty = hit.y;
        setBubble(hit.label + "!", 80);
        pendingStationClick = hit;
      } else {
        hero.tx = Math.max(14, Math.min(296, cx - 6));
        hero.ty = Math.max(66, Math.min(202, cy - 8));
        pendingStationClick = null;
      }
    });

    // 초선명 HiDPI 라운드 사각형 헬퍼
    function roundRectPath(x, y, w, h, r) {
      ctx.beginPath();
      ctx.moveTo(x + r, y);
      ctx.lineTo(x + w - r, y);
      ctx.quadraticCurveTo(x + w, y, x + w, y + r);
      ctx.lineTo(x + w, y + h - r);
      ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
      ctx.lineTo(x + r, y + h);
      ctx.quadraticCurveTo(x, y + h, x, y + h - r);
      ctx.lineTo(x, y + r);
      ctx.quadraticCurveTo(x, y, x + r, y);
      ctx.closePath();
    }

    // 초선명 HiDPI 말풍선 (안드로이드 고해상도 화면에서도 흐릿함 0%!)
    function drawCrispBubble(worldX, worldY, text, bg = "#FFFFFF", fg = "#0F172A", border = "#0F172A") {
      const fontSize = Math.max(11, Math.round(10.5 * view.dpr));
      ctx.font = `800 ${fontSize}px 'Pretendard', 'Malgun Gothic', sans-serif`;
      const padX = Math.round(7 * view.dpr);
      const boxH = Math.round(fontSize + 9 * view.dpr);
      const textW = ctx.measureText(text).width;
      const boxW = Math.ceil(textW + padX * 2);

      const sx = wx(worldX);
      const sy = wy(worldY) - Math.round(8 * view.dpr);
      const bx = Math.max(6, Math.min(view.cw - boxW - 6, Math.round(sx - boxW / 2)));
      const by = Math.max(6, Math.round(sy - boxH));

      // 드롭 섀도우
      ctx.fillStyle = "rgba(0, 0, 0, 0.35)";
      roundRectPath(bx + 1, by + 2, boxW, boxH, Math.round(5 * view.dpr));
      ctx.fill();

      ctx.fillStyle = bg;
      roundRectPath(bx, by, boxW, boxH, Math.round(5 * view.dpr));
      ctx.fill();
      ctx.strokeStyle = border;
      ctx.lineWidth = Math.max(1.5, 1.2 * view.dpr);
      ctx.stroke();

      // 말풍선 꼬리 삼각형
      const tipX = Math.max(bx + 8, Math.min(bx + boxW - 8, sx));
      ctx.beginPath();
      ctx.moveTo(tipX - 4 * view.dpr, by + boxH - 1);
      ctx.lineTo(tipX + 4 * view.dpr, by + boxH - 1);
      ctx.lineTo(tipX, by + boxH + 4.5 * view.dpr);
      ctx.closePath();
      ctx.fillStyle = bg;
      ctx.fill();

      ctx.fillStyle = fg;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(text, bx + boxW / 2, by + boxH / 2 + 0.5);
      ctx.textAlign = "left";
      ctx.textBaseline = "alphabetic";
    }

    // 초선명 스테이션 배지 (고해상도 네이티브 렌더)
    function drawStationBadge(st, isNear, alertKind) {
      const fontSize = Math.max(10.5, Math.round(10 * view.dpr));
      ctx.font = `800 ${fontSize}px 'Pretendard', 'Malgun Gothic', sans-serif`;
      const padX = Math.round(6 * view.dpr);
      const boxH = Math.round(fontSize + 6 * view.dpr);
      const textW = ctx.measureText(st.label).width;
      const boxW = Math.ceil(textW + padX * 2);

      const cx = wx(st.rx + st.rw / 2);
      const by = wy(st.ry + st.rh) - Math.round(boxH * 0.72);
      const bx = Math.max(4, Math.min(view.cw - boxW - 4, Math.round(cx - boxW / 2)));

      ctx.fillStyle = isNear ? "rgba(14, 165, 233, 0.92)" : "rgba(8, 14, 27, 0.86)";
      roundRectPath(bx, by, boxW, boxH, Math.round(5 * view.dpr));
      ctx.fill();
      ctx.strokeStyle = isNear ? "#FEF08A" : "rgba(125, 211, 252, 0.55)";
      ctx.lineWidth = Math.max(1.2, 1.1 * view.dpr);
      ctx.stroke();

      ctx.fillStyle = isNear ? "#081224" : "#F1F5F9";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(st.label, bx + boxW / 2, by + boxH / 2 + 0.5);

      // 주의·퀘스트 통통 튀는 느낌표 / 별 비콘!
      if (alertKind) {
        const bounce = Math.sin(tick * 0.14) * 3.5 * view.dpr;
        const ax = wx(st.rx + st.rw - 10);
        const ay = wy(st.ry + 4) + bounce;
        const r = Math.round(8.5 * view.dpr);
        ctx.beginPath();
        ctx.arc(ax, ay, r, 0, Math.PI * 2);
        ctx.fillStyle = alertKind === "danger" ? "#EF4444" : alertKind === "star" ? "#FACC15" : "#F59E0B";
        ctx.fill();
        ctx.strokeStyle = "#090E1A";
        ctx.lineWidth = Math.max(1.5, 1.3 * view.dpr);
        ctx.stroke();
        ctx.fillStyle = alertKind === "star" ? "#090E1A" : "#FFFFFF";
        ctx.font = `900 ${Math.round(11 * view.dpr)}px sans-serif`;
        ctx.fillText(alertKind === "star" ? "★" : "!", ax, ay + 0.5);
      }

      ctx.textAlign = "left";
      ctx.textBaseline = "alphabetic";
    }

    function drawWindow(wx0, wy0, ww, wh, season) {
      pxRect(wx0 - 2, wy0 - 2, ww + 4, wh + 4, "#1E293B");
      const sky = season === "극성수기" ? "#1E3A5F" : season === "비수기" ? "#334155" : season === "성수기" ? "#0284C7" : "#2563EB";
      pxRect(wx0, wy0, ww, wh, sky);

      // 도시 스카이라인 + 반짝이는 빌딩 창문
      for (let bx = 0; bx < ww; bx += 11) {
        const bh = 8 + ((bx * 7) % 13);
        pxRect(wx0 + bx, wy0 + wh - bh, 9, bh, "#0F172A");
        if ((bx + Math.floor(tick / 45)) % 3 !== 0) {
          pxRect(wx0 + bx + 2, wy0 + wh - bh + 3, 2, 2, "#FEF08A");
          pxRect(wx0 + bx + 5, wy0 + wh - bh + 6, 2, 2, "#38BDF8");
        }
      }

      // 살아 움직이는 계절 날씨 입자
      for (const p of weather) {
        p.y = (p.y + p.sp) % wh;
        p.x = (p.x + (season === "성수기" ? 0.28 : season === "비수기" ? 0.08 : 0.06)) % ww;
        const col = season === "극성수기" ? "#FFFFFF" : season === "성수기" ? "#F9A8D4" : season === "비수기" ? "#93C5FD" : "#FDE047";
        pxRect(wx0 + p.x, wy0 + p.y, season === "비수기" ? 1 : 2, season === "비수기" ? 3.5 : 2, col);
      }

      // 창틀
      pxRect(wx0 + Math.floor(ww / 2), wy0, 2, wh, "#334155");
      pxRect(wx0, wy0 + Math.floor(wh / 2), ww, 2, "#334155");

      // 창문에서 바닥으로 비스듬히 쏟아지는 자연광 빔!
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(wx(wx0 + 4), wy(wy0 + wh));
      ctx.lineTo(wx(wx0 + ww - 4), wy(wy0 + wh));
      ctx.lineTo(wx(wx0 + ww + 26), wy(wy0 + wh + 68));
      ctx.lineTo(wx(wx0 - 16), wy(wy0 + wh + 68));
      ctx.closePath();
      const beamCol = season === "비수기" ? "rgba(147, 197, 253, 0.06)" : season === "성수기" ? "rgba(251, 207, 232, 0.08)" : "rgba(254, 240, 138, 0.08)";
      ctx.fillStyle = beamCol;
      ctx.fill();
      ctx.restore();
    }

    function drawDesk(dx, dy, on, accent = "#38BDF8", withCoffee = false) {
      // 책상 그림자
      pxRect(dx + 2, dy + 17, 38, 5, "rgba(0,0,0,0.28)");
      pxRect(dx, dy, 40, 15, "#78350F");
      pxRect(dx + 1, dy + 1, 38, 7, "#9A4B16");
      pxRect(dx + 2, dy + 15, 3, 5, "#451A03");
      pxRect(dx + 35, dy + 15, 3, 5, "#451A03");
      // 듀얼 모니터
      pxRect(dx + 11, dy - 9, 18, 11, "#0F172A");
      pxRect(dx + 12, dy - 8, 16, 8, on ? "#0C1E35" : "#334155");
      if (on) {
        // 살아 움직이는 미니 차트 / 코드 막대!
        const bar1 = 2 + ((Math.floor(tick / 12) + 1) % 5);
        const bar2 = 2 + ((Math.floor(tick / 10) + 3) % 5);
        const bar3 = 2 + ((Math.floor(tick / 14) + 2) % 5);
        pxRect(dx + 14, dy - 1 - bar1, 3, bar1, accent);
        pxRect(dx + 18, dy - 1 - bar2, 3, bar2, "#34D399");
        pxRect(dx + 22, dy - 1 - bar3, 3, bar3, "#FACC15");
      }
      // 키보드
      pxRect(dx + 13, dy + 4, 14, 3, "#CBD5E1");
      // 김 모락모락 나는 커피머그
      if (withCoffee) {
        pxRect(dx + 32, dy + 2, 4, 5, "#F8FAFC");
        pxRect(dx + 33, dy + 3, 2, 2, "#78350F");
        if (tick % 18 === 0) spawnParticle(dx + 34, dy + 1, "rgba(241,245,249,0.7)", "steam", 1);
      }
    }

    function drawPlant(x, y) {
      const sway = Math.round(Math.sin(tick * 0.06) * 0.9);
      pxRect(x + 2, y + 10, 8, 7, "#B45309");
      pxRect(x + 1, y + 9, 10, 2, "#D97706");
      pxRect(x + 3 + sway, y + 3, 6, 7, "#15803D");
      pxRect(x + 1 + sway, y + 5, 4, 4, "#22C55E");
      pxRect(x + 7 + sway, y + 4, 4, 4, "#16A34A");
      pxRect(x + 4 + sway, y + 1, 4, 3, "#4ADE80");
    }

    function drawRoom(state, preview) {
      const E = window.BizRpgEngine;
      const job = E.getJobClass(state.hero.level);
      const officeBonusTier = E.hasProject(state, "infra_office") ? 3 : E.hasProject(state, "ch_ownmall") ? 1 : 0;
      const tier = Math.min(3, Math.max(job.tier, officeBonusTier, state.hiredStaff.length >= 2 ? 2 : state.hiredStaff.length >= 1 ? 1 : 0));
      const seas = E.getSeasonInfo(Math.max(1, state.week + 1)).label;

      // 벽 & 바닥 타일 (Lv.1 자취방 -> Lv.2 공유오피스 -> Lv.3 단독스튜디오 -> Lv.4 펜트하우스 HQ)
      const wallCol = ["#292524", "#1E293B", "#131F38", "#1E143B"][tier];
      const trimCol = ["#78716C", "#3B82F6", "#38BDF8", "#FACC15"][tier];
      const tileA   = ["#5A4634", "#1F2C44", "#17243D", "#231B40"][tier];
      const tileB   = ["#4D3B2B", "#192438", "#121D33", "#1B1433"][tier];

      pxRect(0, 0, WORLD_W, 56, wallCol);
      pxRect(0, 54, WORLD_W, 3, trimCol);

      for (let y = 57; y < WORLD_H; y += 14) {
        for (let x = 0; x < WORLD_W; x += 20) {
          pxRect(x, y, 20, 14, ((Math.floor(x / 20) + Math.floor(y / 14)) % 2 === 0) ? tileA : tileB);
        }
      }

      // 창문 (계절 날씨 + 도시 야경 + 햇살 빔)
      drawWindow(106, 10, 108, 36, seas);

      // 등급별 벽 장식
      if (tier === 0) {
        pxRect(14, 16, 28, 24, "#334155");
        pxRect(17, 20, 22, 4, "#FACC15");
        pxRect(17, 27, 15, 3, "#38BDF8");
        drawPlant(4, 44);
      } else if (tier === 1) {
        pxRect(16, 30, 16, 24, "#475569");
        pxRect(20, 34, 8, 6, "#EF4444");
        pxRect(228, 12, 56, 30, "#E2E8F0");
        pxRect(234, 32, 9, 6, "#10B981");
        pxRect(246, 25, 9, 13, "#0EA5E9");
        pxRect(258, 18, 9, 20, "#F59E0B");
        drawPlant(4, 44);
      } else {
        // 네온 사인 보드 (고해상도 텍스트는 별도 렌더)
        pxRect(10, 14, 88, 22, "#0B1120");
        ctx.strokeStyle = tier >= 3 ? "#FACC15" : "#38BDF8";
        ctx.lineWidth = Math.max(1.5, 1.3 * view.dpr);
        ctx.strokeRect(wx(10), wy(14), 88 * view.s, 22 * view.s);
        // 트로피 장식장
        pxRect(226, 12, 58, 30, "#1E293B");
        pxRect(233, 22, 8, 12, "#FACC15");
        pxRect(250, 17, 8, 17, "#FDE047");
        pxRect(267, 23, 8, 11, "#38BDF8");
        drawPlant(4, 44);
        drawPlant(298, 44);
      }

      // 1) CS·고객 데스크 (좌상단)
      drawDesk(34, 76, state.hiredStaff.includes("cs_parttime") || state.csBacklog > 0, "#F472B6", false);
      // CS 백로그 있으면 전화기 떨림 + 빨간 진동파!
      if (state.csBacklog > 0) {
        const ring = (tick % 12 < 6) ? -1 : 1;
        pxRect(37 + ring, 77, 6, 4, "#EF4444");
        if (tick % 26 < 13) {
          ctx.strokeStyle = "#FCA5A5";
          ctx.lineWidth = Math.max(1, view.dpr);
          ctx.beginPath();
          ctx.arc(wx(40), wy(76), (5 + (tick % 13) * 0.5) * view.s, Math.PI * 1.1, Math.PI * 1.9);
          ctx.stroke();
        }
      }

      // 2) 대표 책상 (중앙) + 김 나는 커피 + 구축한 자동화 시스템 소품!
      drawDesk(132, 82, true, "#38BDF8", true);
      // ERP 구축 완료 시 깜빡이는 서버랙 등장!
      if (E.hasProject(state, "sys_erp")) {
        pxRect(178, 66, 14, 24, "#0F172A");
        pxRect(180, 68, 10, 19, "#1E293B");
        pxRect(182, 70, 3, 2, (tick % 20 < 10) ? "#10B981" : "#38BDF8");
        pxRect(186, 70, 2, 2, "#FACC15");
        pxRect(182, 75, 6, 2, (tick % 30 < 15) ? "#38BDF8" : "#0EA5E9");
        pxRect(182, 80, 6, 2, "#10B981");
      }
      // AI CS 챗봇 구축 시 CS 책상 위 시안 홀로그램 아이콘!
      if (E.hasProject(state, "sys_csbot")) {
        const bob = Math.sin(tick * 0.14) * 1.6;
        pxRect(68, 64 + bob, 11, 9, "#0EA5E9");
        pxRect(70, 66 + bob, 7, 5, "#E0F2FE");
        pxRect(71, 68 + bob, 2, 2, "#0284C7");
        pxRect(74, 68 + bob, 2, 2, "#0284C7");
      }
      // 2세대 Pro 신제품 출시 시 중앙 골드 전시대 등장!
      if (E.hasProject(state, "prod_pro")) {
        pxRect(102, 116, 16, 16, "#1E293B");
        pxRect(104, 118, 12, 10, "#FACC15");
        pxRect(107, 112 + Math.sin(tick * 0.1) * 1.2, 6, 7, "#F8FAFC");
        pxRect(108, 114 + Math.sin(tick * 0.1) * 1.2, 4, 2, "#38BDF8");
      }
      // 자사몰+카본필터 구독몰 구축 시 필터 구독 코너 등장!
      if (E.hasProject(state, "ch_ownmall")) {
        pxRect(202, 128, 13, 18, "#064E3B");
        pxRect(204, 130, 9, 5, "#34D399");
        pxRect(204, 137, 9, 7, "#10B981");
      }

      // 3) CFO 금고 & 정산 우체통 (우상단)
      pxRect(222, 66, 28, 22, "#1E293B");
      pxRect(225, 70, 22, 14, state.cash < 0 ? "#EF4444" : "#FACC15");
      pxRect(234, 75, 4, 4, "#0F172A");
      const rec = window.BizRpgEngine.getReceivablesTotal(state);
      pxRect(256, 70, 26, 18, "#0F172A");
      if (rec > 0) {
        const bob = Math.sin(tick * 0.12) * 1.8;
        pxRect(260, 74 + bob, 18, 10, "#38BDF8");
        pxRect(266, 77 + bob, 6, 4, "#FEF08A");
      }

      // 4) 촬영 스튜디오 (좌하단) + 주기적 카메라 플래시!
      pxRect(20, 144, 78, 48, "rgba(14, 165, 233, 0.14)");
      ctx.strokeStyle = "#38BDF8";
      ctx.lineWidth = Math.max(1.2, view.dpr);
      ctx.strokeRect(wx(20), wy(144), 78 * view.s, 48 * view.s);
      const flashOn = studioFlash > 0 || ((state.hiredStaff.includes("marketer") || E.hasProject(state, "ch_live")) && tick % 95 < 6);
      if (studioFlash > 0) studioFlash -= 1;
      pxRect(25, 148, 9, 9, flashOn ? "#FFFFFF" : "#FEF08A");
      pxRect(84, 148, 9, 9, flashOn ? "#FFFFFF" : "#FEF08A");
      pxRect(54, 168, 9, 6, "#94A3B8");
      if (E.hasProject(state, "ch_live")) {
        // 라이브커머스 링라이트 삼각대!
        pxRect(56, 148, 6, 14, "#334155");
        pxRect(53, 142, 12, 10, "#38BDF8");
        pxRect(55, 144, 8, 6, "#FFFFFF");
      }
      if (flashOn) {
        pxRect(20, 144, 78, 48, "rgba(255, 255, 255, 0.34)");
      }

      // 5) B2B 미팅 라운지 (중앙 하단)
      pxRect(128, 152, 66, 26, "#334155");
      pxRect(132, 156, 58, 16, "#475569");
      pxRect(148, 160, 10, 7, "#F8FAFC"); // 계약서 서류
      pxRect(164, 162, 5, 5, "#FACC15");

      // 6) 우측 물류 창고 (실제 재고 박스 쌓임 + 입고 트럭!)
      pxRect(218, 118, 94, 92, "rgba(15, 23, 42, 0.68)");
      ctx.strokeStyle = "#64748B";
      ctx.lineWidth = Math.max(1.2, view.dpr);
      ctx.strokeRect(wx(218), wy(118), 94 * view.s, 92 * view.s);

      const totalStock = state.stockInsp + state.stockUninsp;
      const boxCount = Math.min(28, Math.ceil(totalStock / 20));
      const uninspBoxes = Math.min(boxCount, Math.ceil(state.stockUninsp / 20));
      for (let i = 0; i < boxCount; i++) {
        const col = i % 7;
        const row = Math.floor(i / 7);
        const bx = 224 + col * 12;
        const by = 194 - row * 12;
        const isUn = i >= (boxCount - uninspBoxes);
        pxRect(bx, by, 10, 10, isUn ? "#B45309" : "#D97706");
        pxRect(bx + 1, by + 1, 8, 2, isUn ? "#FDE047" : "#FEF3C7");
        pxRect(bx + 3, by + 5, 4, 2, isUn ? "#EF4444" : "#10B981");
      }

      // 입고 대기 트럭 (엔진 진동 + 헤드라이트 + 배기가스 퐁퐁!)
      if (state.openPos.length > 0) {
        const tx = 274 + Math.sin(tick * 0.14) * 1.4;
        const ty = 102 + (tick % 10 < 5 ? 0 : 0.6);
        pxRect(tx, ty, 24, 11, "#0EA5E9");
        pxRect(tx + 24, ty + 2, 11, 9, "#F8FAFC");
        pxRect(tx + 26, ty + 4, 6, 4, "#38BDF8");
        pxRect(tx + 4, ty + 10, 4, 3, "#0F172A");
        pxRect(tx + 27, ty + 10, 4, 3, "#0F172A");
        // 헤드라이트 불빛
        pxRect(tx + 35, ty + 6, 4, 3, (tick % 20 < 12) ? "#FEF08A" : "#F59E0B");
        if (tick % 22 === 0) spawnParticle(tx - 2, ty + 9, "rgba(203,213,225,0.65)", "steam", 1);
      }

      // 바닥 터치 리플 링
      for (let i = ripples.length - 1; i >= 0; i--) {
        const rp = ripples[i];
        rp.r += 0.85;
        rp.life -= 1;
        ctx.strokeStyle = `rgba(56, 189, 248, ${rp.life / 20})`;
        ctx.lineWidth = Math.max(1.5, 1.4 * view.dpr);
        ctx.beginPath();
        ctx.arc(wx(rp.x), wy(rp.y), rp.r * view.s, 0, Math.PI * 2);
        ctx.stroke();
        if (rp.life <= 0) ripples.splice(i, 1);
      }

      // 현금 절벽 적색 사이렌 경고
      if ((preview && preview.cliffWeek) || state.cash < 0) {
        const flash = (tick % 24) < 12;
        pxRect(292, 14, 20, 15, flash ? "#EF4444" : "#7F1D1D");
        if (flash) pxRect(0, 0, WORLD_W, WORLD_H, "rgba(239, 68, 68, 0.11)");
      }

      // 티어 2+ 네온 브랜드 사인 초선명 텍스트
      if (tier >= 2) {
        const fontSize = Math.max(10, Math.round(9.5 * view.dpr));
        ctx.font = `800 ${fontSize}px 'Pretendard', 'Malgun Gothic', sans-serif`;
        ctx.fillStyle = (tick % 48 < 38) ? (tier >= 3 ? "#FACC15" : "#7DD3FC") : "#FFFFFF";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(state.hero.brand.slice(0, 9), wx(54), wy(25));
        ctx.textAlign = "left";
        ctx.textBaseline = "alphabetic";
      }
    }

    function updateNpcPatrol(npc, chatterList) {
      const dx = npc.tx - npc.x;
      const dy = npc.ty - npc.y;
      const d = Math.hypot(dx, dy);
      if (d > 1.5) {
        npc.x += (dx / d) * 0.55;
        npc.y += (dy / d) * 0.55;
        if (Math.abs(dx) > 0.2) npc.flipX = dx < 0;
        return true;
      }
      npc.wait -= 1;
      if (npc.wait <= 0) {
        const nextPt = npc.pts[Math.floor(Math.random() * npc.pts.length)];
        npc.tx = nextPt[0];
        npc.ty = nextPt[1];
        npc.wait = 70 + Math.floor(Math.random() * 110);
        if (chatterList && Math.random() < 0.38) {
          npc.bubble = chatterList[Math.floor(Math.random() * chatterList.length)];
          npc.bTimer = 95;
        }
      }
      return false;
    }

    function drawActorsAndOverlays(state, preview) {
      const step = Math.floor(tick / 9) % 2;
      const breath = Math.sin(tick * 0.1) * 0.45;
      const job = window.BizRpgEngine.getJobClass(state.hero.level);
      const drawList = []; // Y정렬(깊이감!)
      const activeBubbles = [];

      // 1) 민수 세무사 (CFO 존 자율 순찰)
      const cfoMoving = updateNpcPatrol(npcs.cfo, ["현금흐름 양호!", "부가세 체크!", "정산 대기 확인!"]);
      drawList.push({ y: npcs.cfo.y, id: "cfo", x: npcs.cfo.x, step: cfoMoving ? step : 0, flipX: npcs.cfo.flipX, breath });
      if (npcs.cfo.bTimer > 0) {
        npcs.cfo.bTimer -= 1;
        activeBubbles.push({ x: npcs.cfo.x + 6, y: npcs.cfo.y, text: npcs.cfo.bubble, bg: "#E0F2FE", fg: "#0C4A6E", border: "#0284C7" });
      }

      // 2) 박 과장 (B2B 파이프라인 또는 계약 중 자율 순찰)
      if (state.b2bPipeline >= 6 || state.b2bContracts.some((c) => c.status === "ACTIVE")) {
        const bm = updateNpcPatrol(npcs.buyer, ["B2B 발주 OK!", "매장 반응 굿!", "다음 주 납품!"]);
        drawList.push({ y: npcs.buyer.y, id: "buyer", x: npcs.buyer.x, step: bm ? step : 0, flipX: npcs.buyer.flipX, breath });
        if (npcs.buyer.bTimer > 0) {
          npcs.buyer.bTimer -= 1;
          activeBubbles.push({ x: npcs.buyer.x + 6, y: npcs.buyer.y, text: npcs.buyer.bubble, bg: "#F3E8FF", fg: "#581C87", border: "#9333EA" });
        }
      }

      // 3) 채용 팀원 실제 출근 + 자율 업무 + 작업 파티클!
      if (state.hiredStaff.includes("cs_parttime")) {
        const m = updateNpcPatrol(npcs.cs_parttime, ["CS 해결 완료!", "별점 5점 감사!", "친절 응대 중!"]);
        drawList.push({ y: npcs.cs_parttime.y, id: "cs_parttime", x: npcs.cs_parttime.x, step: m ? step : 0, flipX: npcs.cs_parttime.flipX, breath });
        if (tick % 55 === 0) spawnParticle(npcs.cs_parttime.x + 6, npcs.cs_parttime.y, "#F472B6", "spark", 2);
        if (npcs.cs_parttime.bTimer > 0) {
          npcs.cs_parttime.bTimer -= 1;
          activeBubbles.push({ x: npcs.cs_parttime.x + 6, y: npcs.cs_parttime.y, text: npcs.cs_parttime.bubble, bg: "#FCE7F3", fg: "#9D174D", border: "#EC4899" });
        }
      }
      if (state.hiredStaff.includes("qa_inspector")) {
        const m = updateNpcPatrol(npcs.qa_inspector, ["불량 0% 도전!", "검수 완료 ✓", "박스 체크 중!"]);
        drawList.push({ y: npcs.qa_inspector.y, id: "qa_inspector", x: npcs.qa_inspector.x, step: m ? step : 0, flipX: npcs.qa_inspector.flipX, breath });
        if (tick % 50 === 0) spawnParticle(npcs.qa_inspector.x + 6, npcs.qa_inspector.y, "#34D399", "spark", 2);
        if (npcs.qa_inspector.bTimer > 0) {
          npcs.qa_inspector.bTimer -= 1;
          activeBubbles.push({ x: npcs.qa_inspector.x + 6, y: npcs.qa_inspector.y, text: npcs.qa_inspector.bubble, bg: "#DCFCE7", fg: "#166534", border: "#16A34A" });
        }
      }
      if (state.hiredStaff.includes("marketer")) {
        const m = updateNpcPatrol(npcs.marketer, ["릴스 떡상각!", "촬영 찰칵 📸", "유입 늘어난다!"]);
        drawList.push({ y: npcs.marketer.y, id: "marketer", x: npcs.marketer.x, step: m ? step : 0, flipX: npcs.marketer.flipX, breath });
        if (tick % 65 === 0) spawnParticle(npcs.marketer.x + 6, npcs.marketer.y, "#38BDF8", "spark", 2);
        if (npcs.marketer.bTimer > 0) {
          npcs.marketer.bTimer -= 1;
          activeBubbles.push({ x: npcs.marketer.x + 6, y: npcs.marketer.y, text: npcs.marketer.bubble, bg: "#E0F2FE", fg: "#075985", border: "#0EA5E9" });
        }
      }
      if (state.hiredStaff.includes("ops_lead")) {
        const m = updateNpcPatrol(npcs.ops_lead, ["B2B 2건 동시 가동!", "운영 완벽 체크!", "매출 스케일업!"]);
        drawList.push({ y: npcs.ops_lead.y, id: "ops_lead", x: npcs.ops_lead.x, step: m ? step : 0, flipX: npcs.ops_lead.flipX, breath });
        if (tick % 60 === 0) spawnParticle(npcs.ops_lead.x + 6, npcs.ops_lead.y, "#A855F7", "spark", 2);
        if (npcs.ops_lead.bTimer > 0) {
          npcs.ops_lead.bTimer -= 1;
          activeBubbles.push({ x: npcs.ops_lead.x + 6, y: npcs.ops_lead.y, text: npcs.ops_lead.bubble, bg: "#F3E8FF", fg: "#581C87", border: "#9333EA" });
        }
      }

      // 4) 택배 출고 기사 (재고나 판매가 있으면 창고에 들러 박스를 픽업해 출고!)
      const cr = npcs.courier;
      if (state.stockInsp + state.stockUninsp > 0 || state.statsLog.soldTotal > 0) {
        if (!cr.active) {
          cr.cooldown -= 1;
          if (cr.cooldown <= 0) {
            cr.active = true;
            cr.phase = 0;
            cr.x = 324;
            cr.y = 178;
            cr.flipX = true;
          }
        } else {
          if (cr.phase === 0) {
            cr.x -= 1.05;
            if (cr.x <= 264) {
              cr.phase = 1;
              cr.cooldown = 32;
              spawnParticle(266, 174, "#FACC15", "spark", 5);
              spawnFloater("📦 출고!", "#6EE7B7", 268, 168, false);
            }
          } else if (cr.phase === 1) {
            cr.cooldown -= 1;
            if (cr.cooldown <= 0) {
              cr.phase = 2;
              cr.flipX = false;
            }
          } else {
            cr.x += 1.1;
            if (cr.x > 330) {
              cr.active = false;
              cr.cooldown = 220 + Math.floor(Math.random() * 140);
            }
          }
          drawList.push({ y: cr.y, id: "courier", x: cr.x, step: cr.phase === 1 ? 0 : step, flipX: cr.flipX, breath: 0 });
        }
      }

      // 5) 주인공 사업가 이동 + 자율 업무 생동감!
      let vx = 0;
      let vy = 0;
      if (heldDirs.left) vx -= 1.75;
      if (heldDirs.right) vx += 1.75;
      if (heldDirs.up) vy -= 1.75;
      if (heldDirs.down) vy += 1.75;

      if (vx !== 0 || vy !== 0) {
        hero.x = Math.max(12, Math.min(296, hero.x + vx));
        hero.y = Math.max(66, Math.min(200, hero.y + vy));
        hero.tx = hero.x;
        hero.ty = hero.y;
        if (Math.abs(vx) > 0.1) hero.flipX = vx < 0;
        hero.moving = true;
        hero.idleFrames = 0;
        pendingStationClick = null;
      } else {
        const dx = hero.tx - hero.x;
        const dy = hero.ty - hero.y;
        const d = Math.hypot(dx, dy);
        if (d > 2) {
          hero.x += (dx / d) * 1.9;
          hero.y += (dy / d) * 1.9;
          if (Math.abs(dx) > 0.2) hero.flipX = dx < 0;
          hero.moving = true;
        } else {
          hero.moving = false;
          if (pendingStationClick) {
            const st = pendingStationClick;
            pendingStationClick = null;
            if (onInteractStation) onInteractStation(st);
          } else {
            // 플레이어 입력이 없으면 선택된 업무 존으로 스스로 걸어가 열일하는 생동감!
            hero.idleFrames += 1;
            if (hero.idleFrames > 140) {
              hero.workTimer -= 1;
              if (hero.workTimer <= 0) {
                const candidateStations = [];
                if (draftRef && draftRef.taskIds && draftRef.taskIds.length) {
                  for (const tid of draftRef.taskIds) {
                    const t = window.BizRpgEngine.TASKS.find((x) => x.id === tid);
                    if (t && !candidateStations.includes(t.station)) candidateStations.push(t.station);
                  }
                }
                if (!candidateStations.length) candidateStations.push("desk", "warehouse", "studio", "cfo");
                const pickId = candidateStations[Math.floor(Math.random() * candidateStations.length)];
                const st = STATIONS.find((s) => s.id === pickId) || STATIONS[1];
                hero.workStation = st.id;
                hero.tx = st.x + (Math.random() * 14 - 7);
                hero.ty = st.y + (Math.random() * 8 - 4);
                hero.workTimer = 170 + Math.floor(Math.random() * 90);
                const lines = IDLE_CHATTER[st.id] || IDLE_CHATTER.desk;
                setBubble(lines[Math.floor(Math.random() * lines.length)], 105);
                if (st.id === "studio") studioFlash = 8;
                spawnParticle(st.x + 6, st.y, "#38BDF8", "spark", 4);
              }
            }
          }
        }
      }

      // 걸을 때 발밑 먼지 퐁퐁
      if (hero.moving && tick % 8 === 0) {
        spawnParticle(hero.x + 6, hero.y + 15, "rgba(226, 232, 240, 0.55)", "dust", 1);
      }

      drawList.push({ y: hero.y, id: "hero", x: hero.x, step: hero.moving ? step : 0, flipX: hero.flipX, breath: hero.moving ? 0 : breath, isHero: true });

      // 깊이(Y) 순 정렬로 겹침 자연스럽게 렌더!
      drawList.sort((a, b) => a.y - b.y);
      for (const a of drawList) {
        window.BizSprites.drawChar(
          ctx,
          a.id,
          wx(a.x),
          wy(a.y),
          a.step,
          view.s,
          a.isHero ? job.tier : 0,
          { flipX: a.flipX, breathY: a.breath }
        );
      }

      // 파티클 (스파크·먼지·커피김·축하 콘페티)
      for (let i = particles.length - 1; i >= 0; i--) {
        const p = particles[i];
        p.x += p.vx;
        p.y += p.vy;
        if (p.kind === "confetti") p.vy += 0.06;
        p.life -= 1;
        ctx.globalAlpha = Math.max(0, p.life / p.maxLife);
        pxRect(p.x, p.y, p.size, p.size, p.color);
        ctx.globalAlpha = 1;
        if (p.life <= 0) particles.splice(i, 1);
      }

      // 스테이션 초선명 한글 배지 + 주의/퀘스트/구축가능 비콘
      const E = window.BizRpgEngine;
      const canBuildNow = E.BUILD_PROJECTS.some((p) => !E.hasProject(state, p.id) && p.checkReq(state) && state.cash >= p.cost + 1_500_000);
      const nearSt = findNearestStation();
      for (const st of STATIONS) {
        let alertKind = null;
        if (st.id === "cfo" && ((preview && preview.cliffWeek) || state.cash < 0)) alertKind = "danger";
        else if (st.id === "warehouse" && ((state.stockInsp + state.stockUninsp === 0 && state.openPos.length === 0) || state.stockUninsp >= 50)) alertKind = "warn";
        else if (st.id === "desk" && (state.hero.statPoints > 0 || canBuildNow)) alertKind = "star";
        else if (st.id === "cs" && state.csBacklog >= 12) alertKind = "danger";
        drawStationBadge(st, nearSt && nearSt.id === st.id, alertKind);
      }

      // 우하단 실시간 1인 기업 성장 단계 & 월매출 페이스 배지
      const stage = E.getCompanyStage(state);
      const stTxt = `${stage.badge} · 월매출 ${Math.round(stage.monthlyRev / 10000).toLocaleString()}만`;
      const stFont = Math.max(10, Math.round(9.5 * view.dpr));
      ctx.font = `800 ${stFont}px 'Pretendard', 'Malgun Gothic', sans-serif`;
      const stW = Math.ceil(ctx.measureText(stTxt).width + 14 * view.dpr);
      const stH = Math.round(stFont + 8 * view.dpr);
      const stX = view.cw - stW - Math.round(8 * view.dpr);
      const stY = view.ch - stH - Math.round(8 * view.dpr);
      ctx.fillStyle = "rgba(8, 14, 27, 0.88)";
      roundRectPath(stX, stY, stW, stH, Math.round(6 * view.dpr));
      ctx.fill();
      ctx.strokeStyle = "rgba(250, 204, 21, 0.65)";
      ctx.lineWidth = Math.max(1.2, 1.1 * view.dpr);
      ctx.stroke();
      ctx.fillStyle = "#FEF08A";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(stTxt, stX + stW / 2, stY + stH / 2 + 0.5);
      ctx.textAlign = "left";
      ctx.textBaseline = "alphabetic";

      // 주인공 초선명 이름표
      const tag = `Lv.${state.hero.level} ${state.hero.name}`;
      const tagFont = Math.max(10.5, Math.round(10 * view.dpr));
      ctx.font = `800 ${tagFont}px 'Pretendard', 'Malgun Gothic', sans-serif`;
      const tw = Math.ceil(ctx.measureText(tag).width + 12 * view.dpr);
      const th = Math.round(tagFont + 6 * view.dpr);
      const tx = Math.round(wx(hero.x + 6) - tw / 2);
      const ty = Math.round(wy(hero.y + 17));
      ctx.fillStyle = "rgba(8, 14, 27, 0.9)";
      roundRectPath(tx, ty, tw, th, Math.round(4 * view.dpr));
      ctx.fill();
      ctx.strokeStyle = "#FACC15";
      ctx.lineWidth = Math.max(1.2, 1.1 * view.dpr);
      ctx.stroke();
      ctx.fillStyle = "#FEF08A";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(tag, tx + tw / 2, ty + th / 2 + 0.5);
      ctx.textAlign = "left";
      ctx.textBaseline = "alphabetic";

      // NPC 및 주인공 초선명 말풍선
      if (state.csBacklog >= 12) {
        activeBubbles.push({ x: 54, y: 72, text: `CS 폭주 ${state.csBacklog}건!`, bg: "#FEE2E2", fg: "#991B1B", border: "#EF4444" });
      }
      for (const b of activeBubbles) {
        drawCrispBubble(b.x, b.y, b.text, b.bg, b.fg, b.border);
      }
      if (hero.bubbleTimer > 0) {
        hero.bubbleTimer -= 1;
        drawCrispBubble(hero.x + 6, hero.y, hero.bubble, "#FFFFFF", "#090E1A", "#38BDF8");
      }

      // 초선명 떠오르는 +XP / +₩ / LEVEL UP 팝업
      for (let i = floaters.length - 1; i >= 0; i--) {
        const f = floaters[i];
        f.y -= 0.42;
        f.life -= 1;
        const alpha = Math.min(1, f.life / 24);
        const fSize = Math.round((f.big ? 15 : 12.5) * view.dpr);
        ctx.save();
        ctx.globalAlpha = alpha;
        ctx.font = `900 ${fSize}px 'Pretendard', 'Malgun Gothic', sans-serif`;
        ctx.textAlign = "center";
        ctx.lineWidth = Math.max(3, 3.2 * view.dpr);
        ctx.strokeStyle = "#050A14";
        ctx.strokeText(f.text, wx(f.x), wy(f.y));
        ctx.fillStyle = f.color;
        ctx.fillText(f.text, wx(f.x), wy(f.y));
        ctx.restore();
        if (f.life <= 0) floaters.splice(i, 1);
      }
    }

    function frame() {
      tick += 1;
      if (stateRef) {
        syncCanvasSize();
        ctx.imageSmoothingEnabled = false;
        ctx.clearRect(0, 0, view.cw, view.ch);

        // 화면 전체 배경 채우기
        ctx.fillStyle = "#080F1E";
        ctx.fillRect(0, 0, view.cw, view.ch);

        // 마이크로 스크린 쉐이크 적용 (레벨업/위기 타격감!)
        ctx.save();
        if (shakeTimer > 0) {
          shakeTimer -= 1;
          const mag = (shakeTimer / 14) * 4 * view.dpr;
          ctx.translate((Math.random() - 0.5) * mag * 2, (Math.random() - 0.5) * mag * 2);
        }

        drawRoom(stateRef, previewRef);
        drawActorsAndOverlays(stateRef, previewRef);
        ctx.restore();
      }
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);

    return {
      update(state, draft, preview) {
        stateRef = state;
        draftRef = draft;
        previewRef = preview;
      },
      setDir(dir, active) {
        if (dir in heldDirs) heldDirs[dir] = active;
      },
      interactNear() {
        const near = findNearestStation();
        if (near && onInteractStation) {
          window.BizAudio.tap();
          setBubble(near.label + "!", 70);
          onInteractStation(near);
        } else {
          setBubble("존 가까이 가자!", 60);
        }
      },
      walkToStation,
      setBubble,
      spawnFloater,
      celebrate,
    };
  }

  // ---------- 살아 움직이는 HiDPI 포켓몬 위기 배틀 렌더러 ----------
  let battleRaf = null;
  let battleTick = 0;

  function stopBattleAnim() {
    if (battleRaf) {
      cancelAnimationFrame(battleRaf);
      battleRaf = null;
    }
  }

  function renderBattleCanvas(canvas, crisis, state) {
    if (!canvas) return;
    stopBattleAnim();
    const ctx = canvas.getContext("2d");

    function drawBattleFrame() {
      battleTick += 1;
      const rect = canvas.getBoundingClientRect ? canvas.getBoundingClientRect() : { width: 380, height: 175 };
      const dpr = Math.min(3, Math.max(1, (typeof window !== "undefined" && window.devicePixelRatio) || 1));
      const w = Math.round(Math.max(320, rect.width || 380) * dpr);
      const h = Math.round(Math.max(160, rect.height || 175) * dpr);
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }

      ctx.imageSmoothingEnabled = false;
      const grad = ctx.createLinearGradient(0, 0, 0, h);
      grad.addColorStop(0, "#1E1B4B");
      grad.addColorStop(0.62, "#312E81");
      grad.addColorStop(1, "#0B1120");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, w, h);

      // 역동적인 스피드 라인 배경
      ctx.strokeStyle = "rgba(125, 211, 252, 0.09)";
      ctx.lineWidth = Math.max(1.5, 1.5 * dpr);
      for (let i = 0; i < 9; i++) {
        const ly = ((i * 26 + battleTick * 1.4) % (h + 40)) - 20;
        ctx.beginPath();
        ctx.moveTo(0, ly);
        ctx.lineTo(w, ly - 18 * dpr);
        ctx.stroke();
      }

      const spScale = Math.max(2.5, Math.min(w / 84, h / 46));
      const bossBob = Math.sin(battleTick * 0.1) * 3.5 * dpr;
      const heroBob = Math.sin(battleTick * 0.12 + 1.5) * 2.5 * dpr;

      // 배틀 플랫폼
      ctx.fillStyle = "rgba(239, 68, 68, 0.34)";
      ctx.beginPath();
      ctx.ellipse(w * 0.74, h * 0.56, w * 0.16, h * 0.09, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "rgba(56, 189, 248, 0.32)";
      ctx.beginPath();
      ctx.ellipse(w * 0.25, h * 0.86, w * 0.16, h * 0.08, 0, 0, Math.PI * 2);
      ctx.fill();

      // 보스 & 주인공 픽셀 스프라이트 (살아 움직이는 자세!)
      window.BizSprites.drawChar(ctx, crisis.bossId, w * 0.74 - 6 * spScale, h * 0.14 + bossBob, Math.floor(battleTick / 16) % 2, spScale, 0, { flipX: true });
      const job = window.BizRpgEngine.getJobClass(state.hero.level);
      window.BizSprites.drawChar(ctx, "hero", w * 0.25 - 6 * spScale, h * 0.44 + heroBob, Math.floor(battleTick / 14) % 2, spScale, job.tier, { flipX: false });

      // 보스 초선명 상태창 (좌상단)
      const boxW = Math.round(w * 0.52);
      const boxH = Math.round(46 * dpr);
      const bx1 = Math.round(10 * dpr);
      const by1 = Math.round(10 * dpr);
      ctx.fillStyle = "rgba(10, 17, 32, 0.92)";
      ctx.fillRect(bx1, by1, boxW, boxH);
      ctx.strokeStyle = "#EF4444";
      ctx.lineWidth = Math.max(2, 1.8 * dpr);
      ctx.strokeRect(bx1, by1, boxW, boxH);

      ctx.fillStyle = "#FECACA";
      ctx.font = `800 ${Math.round(12 * dpr)}px 'Pretendard', 'Malgun Gothic', sans-serif`;
      ctx.fillText(crisis.bossName, bx1 + 9 * dpr, by1 + 18 * dpr);
      ctx.fillStyle = "#334155";
      ctx.fillRect(bx1 + 9 * dpr, by1 + 26 * dpr, boxW - 18 * dpr, 9 * dpr);
      ctx.fillStyle = (battleTick % 30 < 15) ? "#EF4444" : "#F87171";
      ctx.fillRect(bx1 + 9 * dpr, by1 + 26 * dpr, boxW - 18 * dpr, 9 * dpr);

      // 대표 현금 HP 초선명 상태창 (우하단)
      const threshold = window.BizRpgEngine.getBankruptcyThreshold(state);
      const maxRef = Math.max(25_000_000, state.cash - threshold);
      const hpRatio = Math.max(0.05, Math.min(1, (state.cash - threshold) / maxRef));
      const bx2 = w - boxW - Math.round(10 * dpr);
      const by2 = h - Math.round(56 * dpr) - Math.round(8 * dpr);
      const boxH2 = Math.round(56 * dpr);

      ctx.fillStyle = "rgba(10, 17, 32, 0.92)";
      ctx.fillRect(bx2, by2, boxW, boxH2);
      ctx.strokeStyle = "#38BDF8";
      ctx.strokeRect(bx2, by2, boxW, boxH2);

      ctx.fillStyle = "#FFFFFF";
      ctx.font = `800 ${Math.round(12 * dpr)}px 'Pretendard', 'Malgun Gothic', sans-serif`;
      ctx.fillText(`Lv.${state.hero.level} ${state.hero.name}`, bx2 + 9 * dpr, by2 + 18 * dpr);
      ctx.fillStyle = "#334155";
      ctx.fillRect(bx2 + 9 * dpr, by2 + 24 * dpr, boxW - 18 * dpr, 8 * dpr);
      ctx.fillStyle = hpRatio < 0.25 ? "#EF4444" : "#10B981";
      ctx.fillRect(bx2 + 9 * dpr, by2 + 24 * dpr, Math.round((boxW - 18 * dpr) * hpRatio), 8 * dpr);

      ctx.fillStyle = "#FACC15";
      ctx.font = `700 ${Math.round(10.5 * dpr)}px 'Pretendard', 'Malgun Gothic', sans-serif`;
      ctx.fillText(
        `현금 ${Math.floor(state.cash / 10000).toLocaleString()}만 (한도 ${Math.floor(threshold / 10000).toLocaleString()}만)`,
        bx2 + 9 * dpr,
        by2 + 47 * dpr
      );

      battleRaf = requestAnimationFrame(drawBattleFrame);
    }

    drawBattleFrame();
  }

  return { createWorld, renderBattleCanvas, stopBattleAnim, STATIONS };
})();
