// 60fps 인터랙티브 도트 오피스 월드(터치 이동·가상패드·4단계 사옥 진화) 및 포켓몬식 위기 배틀 렌더러 모듈
window.BizWorld = (() => {
  const STATIONS = [
    { id: "cs",        label: "CS·고객",   panel: "tasks",   x: 56,  y: 92,  rx: 26, ry: 68, rw: 62, rh: 36 },
    { id: "desk",      label: "대표·자동화", panel: "hero",    x: 150, y: 102, rx: 122, ry: 74, rw: 60, rh: 40 },
    { id: "cfo",       label: "CFO·재무",   panel: "finance", x: 244, y: 92,  rx: 214, ry: 66, rw: 76, rh: 36 },
    { id: "studio",    label: "촬영·마케팅", panel: "tasks",   x: 60,  y: 168, rx: 24, ry: 140, rw: 74, rh: 46 },
    { id: "b2b",       label: "B2B 미팅",   panel: "tasks",   x: 162, y: 168, rx: 126, ry: 142, rw: 74, rh: 44 },
    { id: "warehouse", label: "창고·발주",   panel: "finance", x: 260, y: 166, rx: 222, ry: 118, rw: 86, rh: 88 },
  ];

  function createWorld(canvas, onInteractStation) {
    const ctx = canvas.getContext("2d");
    ctx.imageSmoothingEnabled = false;

    const hero = { x: 150, y: 118, tx: 150, ty: 118, bubble: "열일중!", bubbleTimer: 90, moving: false };
    const heldDirs = { up: false, down: false, left: false, right: false };
    const floaters = []; // { x, y, text, color, life }
    const weather = Array.from({ length: 22 }, (_, i) => ({
      x: (i * 17) % 100,
      y: (i * 13) % 30,
      sp: 0.25 + (i % 3) * 0.14,
    }));

    let stateRef = null;
    let draftRef = null;
    let previewRef = null;
    let tick = 0;
    let pendingStationClick = null;

    function spawnFloater(text, color = "#FACC15", x = hero.x + 6, y = hero.y - 6) {
      floaters.push({ x, y, text, color, life: 78 });
    }

    function setBubble(text, dur = 110) {
      hero.bubble = text;
      hero.bubbleTimer = dur;
    }

    function walkToStation(stationId, triggerCallback = false) {
      const st = STATIONS.find((s) => s.id === stationId);
      if (!st) return;
      hero.tx = st.x;
      hero.ty = st.y;
      pendingStationClick = triggerCallback ? st : null;
    }

    function findNearestStation() {
      let best = null;
      let bestDist = 42;
      for (const st of STATIONS) {
        const d = Math.hypot(hero.x - st.x, hero.y - st.y);
        if (d < bestDist) {
          bestDist = d;
          best = st;
        }
      }
      return best;
    }

    // 캔버스 터치/클릭 -> 해당 위치로 이동 및 스테이션 상호작용
    canvas.addEventListener("pointerdown", (e) => {
      const rect = canvas.getBoundingClientRect();
      const cx = ((e.clientX - rect.left) / rect.width) * canvas.width;
      const cy = ((e.clientY - rect.top) / rect.height) * canvas.height;
      const hit = STATIONS.find((s) => cx >= s.rx && cx <= s.rx + s.rw && cy >= s.ry && cy <= s.ry + s.rh);
      if (hit) {
        window.BizAudio.tap();
        hero.tx = hit.x;
        hero.ty = hit.y;
        setBubble(hit.label, 80);
        pendingStationClick = hit;
      } else {
        hero.tx = Math.max(16, Math.min(296, cx - 6));
        hero.ty = Math.max(66, Math.min(202, cy - 8));
        pendingStationClick = null;
      }
    });

    function drawPixelBubble(x, y, text, bg = "#FFFFFF", fg = "#0F172A") {
      ctx.font = "bold 8px monospace";
      const w = Math.max(32, text.length * 6.5 + 10);
      const bx = Math.max(4, Math.min(316 - w, Math.round(x - w / 2)));
      const by = Math.max(6, Math.round(y - 16));
      ctx.fillStyle = "#090E1A";
      ctx.fillRect(bx - 1, by - 1, w + 2, 13);
      ctx.fillStyle = bg;
      ctx.fillRect(bx, by, w, 11);
      ctx.fillRect(Math.round(x) - 1, by + 11, 3, 2);
      ctx.fillStyle = fg;
      ctx.fillText(text, bx + 5, by + 8.5);
    }

    function drawWindow(wx, wy, ww, wh, season) {
      ctx.fillStyle = "#1E293B";
      ctx.fillRect(wx - 2, wy - 2, ww + 4, wh + 4);
      const sky = season === "극성수기" ? "#1E3A5F" : season === "비수기" ? "#334155" : season === "성수기" ? "#0284C7" : "#1D4ED8";
      ctx.fillStyle = sky;
      ctx.fillRect(wx, wy, ww, wh);
      ctx.fillStyle = "#0F172A";
      for (let bx = 0; bx < ww; bx += 10) {
        const bh = 7 + ((bx * 7) % 12);
        ctx.fillRect(wx + bx, wy + wh - bh, 8, bh);
      }
      for (const p of weather) {
        p.y = (p.y + p.sp) % wh;
        p.x = (p.x + (season === "성수기" ? 0.25 : 0.05)) % ww;
        ctx.fillStyle = season === "극성수기" ? "#F8FAFC" : season === "성수기" ? "#F9A8D4" : season === "비수기" ? "#60A5FA" : "#FDE047";
        ctx.fillRect(Math.round(wx + p.x), Math.round(wy + p.y), season === "비수기" ? 1 : 2, season === "비수기" ? 3 : 2);
      }
      ctx.fillStyle = "#334155";
      ctx.fillRect(wx + Math.floor(ww / 2), wy, 2, wh);
      ctx.fillRect(wx, wy + Math.floor(wh / 2), ww, 2);
    }

    function drawDesk(dx, dy, on, accent = "#38BDF8") {
      ctx.fillStyle = "#78350F";
      ctx.fillRect(dx, dy, 38, 15);
      ctx.fillStyle = "#92400E";
      ctx.fillRect(dx + 1, dy + 1, 36, 7);
      ctx.fillStyle = "#451A03";
      ctx.fillRect(dx + 2, dy + 15, 3, 5);
      ctx.fillRect(dx + 33, dy + 15, 3, 5);
      ctx.fillStyle = "#0F172A";
      ctx.fillRect(dx + 12, dy - 8, 14, 10);
      ctx.fillStyle = on ? (tick % 40 < 20 ? accent : "#0EA5E9") : "#334155";
      ctx.fillRect(dx + 13, dy - 7, 12, 7);
    }

    function drawRoom(state, preview) {
      const job = window.BizRpgEngine.getJobClass(state.hero.level);
      const tier = Math.max(job.tier, state.hiredStaff.length >= 2 ? 2 : state.hiredStaff.length >= 1 ? 1 : 0);
      const seas = window.BizRpgEngine.getSeasonInfo(Math.max(1, state.week + 1)).label;

      // 벽 & 바닥 타일 (Lv.1 자취방 -> Lv.2 공유오피스 -> Lv.3 단독스튜디오 -> Lv.4 펜트하우스 HQ)
      const wallCol = ["#292524", "#1E293B", "#131C31", "#1B1336"][tier];
      const trimCol = ["#57534E", "#334155", "#0EA5E9", "#FACC15"][tier];
      const tileA   = ["#574332", "#1E293B", "#162036", "#1F1A38"][tier];
      const tileB   = ["#4A3829", "#172033", "#111A2E", "#17132B"][tier];

      ctx.fillStyle = wallCol;
      ctx.fillRect(0, 0, 320, 56);
      ctx.fillStyle = trimCol;
      ctx.fillRect(0, 54, 320, 3);

      for (let y = 57; y < 224; y += 14) {
        for (let x = 0; x < 320; x += 20) {
          ctx.fillStyle = ((Math.floor(x / 20) + Math.floor(y / 14)) % 2 === 0) ? tileA : tileB;
          ctx.fillRect(x, y, 20, 14);
        }
      }

      // 창문 (계절 날씨)
      drawWindow(108, 12, 104, 34, seas);

      // 등급별 벽 장식
      if (tier === 0) {
        // 자취방 침대 & 포스터
        ctx.fillStyle = "#334155"; ctx.fillRect(14, 16, 26, 24);
        ctx.fillStyle = "#FACC15"; ctx.fillRect(17, 20, 20, 4); ctx.fillRect(17, 27, 14, 3);
      } else if (tier === 1) {
        // 공유오피스 커피머신 & 성장 차트 화이트보드
        ctx.fillStyle = "#475569"; ctx.fillRect(16, 32, 16, 22);
        ctx.fillStyle = "#EF4444"; ctx.fillRect(20, 36, 8, 6);
        ctx.fillStyle = "#E2E8F0"; ctx.fillRect(228, 14, 52, 28);
        ctx.fillStyle = "#10B981"; ctx.fillRect(234, 32, 8, 6); ctx.fillRect(245, 26, 8, 12); ctx.fillRect(256, 20, 8, 18);
      } else {
        // 단독 스튜디오 / 펜트하우스 네온 브랜드 사인 & 트로피장
        ctx.fillStyle = "#0F172A"; ctx.fillRect(12, 14, 84, 20);
        ctx.strokeStyle = tier >= 3 ? "#FACC15" : "#38BDF8";
        ctx.strokeRect(12.5, 14.5, 83, 19);
        ctx.fillStyle = (tick % 48 < 38) ? (tier >= 3 ? "#FACC15" : "#38BDF8") : "#F8FAFC";
        ctx.font = "bold 8px monospace";
        ctx.fillText(state.hero.brand.slice(0, 10), 18, 27);

        ctx.fillStyle = "#1E293B"; ctx.fillRect(226, 14, 54, 28);
        ctx.fillStyle = "#FACC15";
        ctx.fillRect(233, 24, 7, 10); ctx.fillRect(249, 20, 7, 14); ctx.fillRect(265, 25, 7, 9);
      }

      // 6개 인터랙티브 존 바닥 러그 & 가구
      // 1) CS·고객 데스크 (좌상단)
      drawDesk(34, 76, state.hiredStaff.includes("cs_parttime") || state.csBacklog > 0, "#F472B6");
      // 2) 대표 책상 (중앙)
      drawDesk(134, 82, true, "#38BDF8");
      // 3) CFO 금고 & 정산 우체통 (우상단)
      ctx.fillStyle = "#1E293B"; ctx.fillRect(222, 66, 28, 22);
      ctx.fillStyle = state.cash < 0 ? "#EF4444" : "#FACC15"; ctx.fillRect(226, 71, 20, 12);
      // 미수금 정산함 (파란 봉투)
      const rec = window.BizRpgEngine.getReceivablesTotal(state);
      ctx.fillStyle = "#0F172A"; ctx.fillRect(256, 70, 26, 18);
      if (rec > 0) {
        const bob = Math.round(Math.sin(tick * 0.1) * 1.5);
        ctx.fillStyle = "#38BDF8"; ctx.fillRect(260, 74 + bob, 18, 10);
        ctx.fillStyle = "#FEF08A"; ctx.fillRect(266, 77 + bob, 6, 4);
      }
      // 4) 촬영 스튜디오 (좌하단)
      ctx.fillStyle = "rgba(14, 165, 233, 0.14)";
      ctx.fillRect(22, 146, 74, 48);
      ctx.strokeStyle = "#38BDF8";
      ctx.strokeRect(22.5, 146.5, 73, 47);
      ctx.fillStyle = "#FEF08A"; ctx.fillRect(26, 150, 9, 9); ctx.fillRect(83, 150, 9, 9);
      ctx.fillStyle = "#94A3B8"; ctx.fillRect(54, 168, 8, 6); // 카메라
      // 5) B2B 미팅 테이블 (중앙 하단)
      ctx.fillStyle = "#334155"; ctx.fillRect(130, 154, 62, 24);
      ctx.fillStyle = "#475569"; ctx.fillRect(134, 158, 54, 14);
      // 6) 우측 물류 창고 (실제 재고 박스 쌓임!)
      ctx.fillStyle = "rgba(15, 23, 42, 0.65)";
      ctx.fillRect(220, 118, 92, 92);
      ctx.strokeStyle = "#475569";
      ctx.strokeRect(220.5, 118.5, 91, 91);

      const totalStock = state.stockInsp + state.stockUninsp;
      const boxCount = Math.min(28, Math.ceil(totalStock / 20));
      const uninspBoxes = Math.min(boxCount, Math.ceil(state.stockUninsp / 20));
      for (let i = 0; i < boxCount; i++) {
        const col = i % 7;
        const row = Math.floor(i / 7);
        const bx = 225 + col * 12;
        const by = 194 - row * 12;
        const isUn = i >= (boxCount - uninspBoxes);
        ctx.fillStyle = isUn ? "#B45309" : "#D97706";
        ctx.fillRect(bx, by, 10, 10);
        ctx.fillStyle = isUn ? "#FDE047" : "#FEF3C7";
        ctx.fillRect(bx + 1, by + 1, 8, 2);
        ctx.fillStyle = isUn ? "#EF4444" : "#10B981";
        ctx.fillRect(bx + 3, by + 5, 4, 2);
      }

      // 입고 대기 트럭
      if (state.openPos.length > 0) {
        const tx = 278 + Math.round(Math.sin(tick * 0.08) * 1.5);
        ctx.fillStyle = "#38BDF8"; ctx.fillRect(tx, 104, 24, 11);
        ctx.fillStyle = "#F8FAFC"; ctx.fillRect(tx + 24, 106, 10, 9);
        ctx.fillStyle = "#0F172A"; ctx.fillRect(tx + 4, 114, 4, 3); ctx.fillRect(tx + 26, 114, 4, 3);
      }

      // 스테이션 인터랙션 미니 라벨 (탭 유도)
      ctx.font = "bold 7px monospace";
      for (const st of STATIONS) {
        const lw = st.label.length * 6.4 + 6;
        const lx = Math.max(2, Math.min(318 - lw, Math.round(st.rx + st.rw / 2 - lw / 2)));
        const ly = st.ry + st.rh - 9;
        ctx.fillStyle = "rgba(9, 14, 26, 0.78)";
        ctx.fillRect(lx, ly, lw, 10);
        ctx.fillStyle = "#CBD5E1";
        ctx.fillText(st.label, lx + 3, ly + 7.5);
      }

      // 현금 절벽 적색 사이렌 경고
      if ((preview && preview.cliffWeek) || state.cash < 0) {
        const flash = (tick % 24) < 12;
        ctx.fillStyle = flash ? "#EF4444" : "#7F1D1D";
        ctx.fillRect(292, 16, 18, 14);
        ctx.fillStyle = "#fff";
        ctx.font = "bold 9px monospace";
        ctx.fillText("!", 299, 26);
        if (flash) {
          ctx.fillStyle = "rgba(239, 68, 68, 0.11)";
          ctx.fillRect(0, 0, 320, 224);
        }
      }
    }

    function drawActors(state) {
      const step = Math.floor(tick / 10) % 2;
      const job = window.BizRpgEngine.getJobClass(state.hero.level);

      // 민수 세무사 (항상 CFO 존 상주)
      window.BizSprites.drawChar(ctx, "cfo", 232, 78, (tick % 90 < 20) ? step : 0, 1);

      // B2B 박 과장 (파이프라인 8 이상 또는 계약 중 방문)
      if (state.b2bPipeline >= 8 || state.b2bContracts.some((c) => c.status === "ACTIVE")) {
        window.BizSprites.drawChar(ctx, "buyer", 156, 146, (tick % 80 < 20) ? step : 0, 1);
        if (tick % 160 < 55) drawPixelBubble(162, 146, "B2B OK!", "#EDE9FE", "#4C1D95");
      }

      // 채용된 팀원 실제 출근!
      if (state.hiredStaff.includes("cs_parttime")) {
        window.BizSprites.drawChar(ctx, "cs_parttime", 48, 72, step, 1);
        if (tick % 150 < 45) drawPixelBubble(54, 72, "CS완료!", "#FCE7F3", "#9D174D");
      }
      if (state.hiredStaff.includes("qa_inspector")) {
        window.BizSprites.drawChar(ctx, "qa_inspector", 242, 134, step, 1);
        if (tick % 170 >= 50 && tick % 170 < 100) drawPixelBubble(248, 134, "검수OK!", "#DCFCE7", "#166534");
      }
      if (state.hiredStaff.includes("marketer")) {
        window.BizSprites.drawChar(ctx, "marketer", 44, 152, step, 1);
        if (tick % 190 >= 100 && tick % 190 < 150) drawPixelBubble(50, 152, "릴스UP!", "#E0F2FE", "#075985");
      }

      // CS 백로그 경고 말풍선
      if (state.csBacklog >= 12) {
        drawPixelBubble(54, 68, `CS ${state.csBacklog}!`, "#FEE2E2", "#991B1B");
      }

      // 주인공 사업가 캐릭터 이동 (가상 패드 또는 터치 목표)
      let vx = 0;
      let vy = 0;
      if (heldDirs.left) vx -= 1.5;
      if (heldDirs.right) vx += 1.5;
      if (heldDirs.up) vy -= 1.5;
      if (heldDirs.down) vy += 1.5;

      if (vx !== 0 || vy !== 0) {
        hero.x = Math.max(12, Math.min(296, hero.x + vx));
        hero.y = Math.max(66, Math.min(200, hero.y + vy));
        hero.tx = hero.x;
        hero.ty = hero.y;
        hero.moving = true;
        pendingStationClick = null;
      } else {
        const dx = hero.tx - hero.x;
        const dy = hero.ty - hero.y;
        const d = Math.hypot(dx, dy);
        if (d > 2) {
          hero.x += (dx / d) * 1.8;
          hero.y += (dy / d) * 1.8;
          hero.moving = true;
        } else {
          hero.moving = false;
          if (pendingStationClick) {
            const st = pendingStationClick;
            pendingStationClick = null;
            if (onInteractStation) onInteractStation(st);
          }
        }
      }

      window.BizSprites.drawChar(ctx, "hero", hero.x, hero.y, hero.moving ? step : 0, 1, job.tier);
      // 머리 위 이름표
      ctx.font = "bold 7px monospace";
      const tag = `Lv.${state.hero.level} ${state.hero.name}`;
      const tw = tag.length * 5.6 + 6;
      ctx.fillStyle = "rgba(9, 14, 26, 0.82)";
      ctx.fillRect(Math.round(hero.x + 6 - tw / 2), Math.round(hero.y + 17), tw, 9);
      ctx.fillStyle = "#FACC15";
      ctx.fillText(tag, Math.round(hero.x + 9 - tw / 2), Math.round(hero.y + 24));

      if (hero.bubbleTimer > 0) {
        hero.bubbleTimer -= 1;
        drawPixelBubble(hero.x + 6, hero.y, hero.bubble, "#FFFFFF", "#0F172A");
      }

      // 떠오르는 XP/코인/레벨업 팝업
      for (let i = floaters.length - 1; i >= 0; i--) {
        const f = floaters[i];
        f.y -= 0.45;
        f.life -= 1;
        ctx.font = "bold 9px monospace";
        ctx.fillStyle = "#090E1A";
        ctx.fillText(f.text, Math.round(f.x) + 1, Math.round(f.y) + 1);
        ctx.fillStyle = f.color;
        ctx.fillText(f.text, Math.round(f.x), Math.round(f.y));
        if (f.life <= 0) floaters.splice(i, 1);
      }
    }

    function frame() {
      tick += 1;
      if (stateRef) {
        ctx.clearRect(0, 0, 320, 224);
        drawRoom(stateRef, previewRef);
        drawActors(stateRef);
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
          setBubble(near.label, 70);
          onInteractStation(near);
        } else {
          setBubble("가까이 가자!", 50);
        }
      },
      walkToStation,
      setBubble,
      spawnFloater,
    };
  }

  // 포켓몬 스타일 위기 배틀 캔버스 렌더러
  function renderBattleCanvas(canvas, crisis, state) {
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, 320, 152);

    // 레트로 배틀 배경
    const grad = ctx.createLinearGradient(0, 0, 0, 152);
    grad.addColorStop(0, "#1E1B4B");
    grad.addColorStop(0.6, "#312E81");
    grad.addColorStop(1, "#0F172A");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 320, 152);

    // 배틀 플랫폼 타원 (우상단 보스 / 좌하단 대표)
    ctx.fillStyle = "rgba(239, 68, 68, 0.35)";
    ctx.fillRect(194, 72, 98, 18);
    ctx.fillStyle = "rgba(56, 189, 248, 0.32)";
    ctx.fillRect(28, 126, 98, 18);

    // 보스 3배 확대 픽셀 스프라이트
    window.BizSprites.drawChar(ctx, crisis.bossId, 224, 28, 0, 3);
    // 대표 3배 확대 픽셀 스프라이트
    const job = window.BizRpgEngine.getJobClass(state.hero.level);
    window.BizSprites.drawChar(ctx, "hero", 58, 82, 0, 3, job.tier);

    // 보스 상태창 (좌상단)
    ctx.fillStyle = "#0F172A"; ctx.fillRect(12, 12, 162, 38);
    ctx.strokeStyle = "#EF4444"; ctx.strokeRect(12.5, 12.5, 161, 37);
    ctx.fillStyle = "#FCA5A5"; ctx.font = "bold 9px monospace";
    ctx.fillText(crisis.bossName, 18, 25);
    ctx.fillStyle = "#334155"; ctx.fillRect(18, 32, 146, 8);
    ctx.fillStyle = "#EF4444"; ctx.fillRect(18, 32, 146, 8);

    // 대표 현금 HP 바 (우하단)
    const threshold = window.BizRpgEngine.getBankruptcyThreshold(state);
    const maxRef = Math.max(25_000_000, state.cash - threshold);
    const hpRatio = Math.max(0.04, Math.min(1, (state.cash - threshold) / maxRef));
    ctx.fillStyle = "#0F172A"; ctx.fillRect(148, 100, 160, 42);
    ctx.strokeStyle = "#38BDF8"; ctx.strokeRect(148.5, 100.5, 159, 41);
    ctx.fillStyle = "#F8FAFC"; ctx.font = "bold 9px monospace";
    ctx.fillText(`Lv.${state.hero.level} ${state.hero.name}`, 154, 113);
    ctx.fillStyle = "#334155"; ctx.fillRect(154, 119, 146, 7);
    ctx.fillStyle = hpRatio < 0.25 ? "#EF4444" : "#10B981";
    ctx.fillRect(154, 119, Math.round(146 * hpRatio), 7);
    ctx.fillStyle = "#FACC15"; ctx.font = "bold 8px monospace";
    ctx.fillText(`현금 ${Math.floor(state.cash / 10000).toLocaleString()}만 (한도 ${Math.floor(threshold / 10000).toLocaleString()}만)`, 154, 136);
  }

  return { createWorld, renderBattleCanvas, STATIONS };
})();
