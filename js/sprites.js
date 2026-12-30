// GBA·포켓몬 스타일 12x16 도트 캐릭터 스프라이트 및 16x16 초상화 렌더러 모듈
window.BizSprites = (() => {
  const WALK_A = [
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
    "............",
  ];

  const WALK_B = [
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
    "............",
  ];

  const PORTRAIT_FACE = [
    "....HHHHHHHH....",
    "...HHHHHHHHHH...",
    "..HHHHHHHHHHHH..",
    "..HHSSSSSSSSHH..",
    "..HSSSSSSSSSSH..",
    "..HSSESSSSESHH..",
    "..HSSESSSSESHH..",
    "..HSSSSSSSSSSH..",
    "..HSSSSMMSSSSH..",
    "...HSSSSSSSS.H..",
    "....SSSSSSSS....",
    "..CCCCCCCCCCCC..",
    ".CCCACCCCCCACCC.",
    ".CCCACCCCCCACCC.",
    ".CCCCCCCCCCCCCC.",
    ".CCCCCCCCCCCCCC.",
  ];

  // 직업 승급(전직)에 따라 대표 복장 색상이 업그레이드됨
  const HERO_CLASS_PALETTES = [
    // Tier 0: 방구석 예비사장 (후드티)
    { H: "#1E293B", S: "#FCD5B5", E: "#0F172A", M: "#D97757", C: "#3B82F6", A: "#DBEAFE", P: "#334155", B: "#0F172A" },
    // Tier 1: 1인 브랜드 셀러 (네이비 블레이저 + 흰 셔츠)
    { H: "#1E293B", S: "#FCD5B5", E: "#0F172A", M: "#D97757", C: "#1D4ED8", A: "#F8FAFC", P: "#1E293B", B: "#0F172A" },
    // Tier 2: 강소기업 대표 (다크 정장 + 골드 타이)
    { H: "#0F172A", S: "#FCD5B5", E: "#0F172A", M: "#D97757", C: "#1E293B", A: "#FACC15", P: "#0F172A", B: "#090E1A" },
    // Tier 3: 브랜드 총수 (로열 수트 + 골드 크라운 포인트)
    { H: "#FACC15", S: "#FCD5B5", E: "#0F172A", M: "#D97757", C: "#4C1D95", A: "#FDE047", P: "#1E1B4B", B: "#090E1A" },
  ];

  const NPC_PALETTES = {
    cfo:         { H: "#334155", S: "#FCD5B5", E: "#38BDF8", M: "#C26D53", C: "#0F766E", A: "#99F6E4", P: "#1E293B", B: "#0F172A" },
    factory:     { H: "#F59E0B", S: "#F0BA8C", E: "#0F172A", M: "#B45309", C: "#475569", A: "#FBBF24", P: "#334155", B: "#1E293B" },
    fast_factory:{ H: "#10B981", S: "#FCD5B5", E: "#0F172A", M: "#C26D53", C: "#047857", A: "#A7F3D0", P: "#1F2937", B: "#111827" },
    buyer:       { H: "#4C1D95", S: "#FDE2C8", E: "#0F172A", M: "#D97757", C: "#7C3AED", A: "#E9D5FF", P: "#1F2937", B: "#111827" },
    cs_parttime: { H: "#EC4899", S: "#FDE2C8", E: "#0F172A", M: "#FB7185", C: "#F472B6", A: "#FCE7F3", P: "#334155", B: "#1E293B" },
    qa_inspector:{ H: "#EAB308", S: "#FCD5B5", E: "#0F172A", M: "#C26D53", C: "#16A34A", A: "#BBF7D0", P: "#1E293B", B: "#0F172A" },
    marketer:    { H: "#06B6D4", S: "#FDE2C8", E: "#0F172A", M: "#F472B6", C: "#0EA5E9", A: "#E0F2FE", P: "#1E293B", B: "#0F172A" },
    copycat:     { H: "#111827", S: "#E5E7EB", E: "#EF4444", M: "#6B7280", C: "#374151", A: "#EF4444", P: "#111827", B: "#030712" },
    customer:    { H: "#DC2626", S: "#FCD5B5", E: "#7F1D1D", M: "#EF4444", C: "#991B1B", A: "#FCA5A5", P: "#374151", B: "#111827" },
    taxman:      { H: "#1E3A8A", S: "#FCD5B5", E: "#FACC15", M: "#C26D53", C: "#1E40AF", A: "#FDE047", P: "#1E293B", B: "#0F172A" },
  };

  function getPalette(id, heroTier = 0) {
    if (id === "hero" || id === "ceo") {
      return HERO_CLASS_PALETTES[Math.min(HERO_CLASS_PALETTES.length - 1, Math.max(0, heroTier))];
    }
    return NPC_PALETTES[id] || HERO_CLASS_PALETTES[0];
  }

  function drawChar(ctx, id, x, y, stepFrame = 0, scale = 1, heroTier = 0) {
    const grid = stepFrame ? WALK_B : WALK_A;
    const pal = getPalette(id, heroTier);
    // 그림자 타원
    ctx.fillStyle = "rgba(0,0,0,0.34)";
    ctx.fillRect(Math.round(x + 2 * scale), Math.round(y + 14 * scale), 8 * scale, 2 * scale);

    for (let r = 0; r < grid.length; r++) {
      const line = grid[r];
      for (let c = 0; c < line.length; c++) {
        const ch = line[c];
        if (ch === ".") continue;
        const col = pal[ch];
        if (!col) continue;
        ctx.fillStyle = col;
        ctx.fillRect(Math.round(x + c * scale), Math.round(y + r * scale), scale, scale);
      }
    }
    // 캐릭터별 시그니처 소품 픽셀
    if (id === "hero" && heroTier >= 3) {
      ctx.fillStyle = "#FACC15";
      ctx.fillRect(Math.round(x + 3 * scale), Math.round(y - 2 * scale), 6 * scale, 2 * scale);
    } else if (id === "cfo") {
      ctx.fillStyle = "#38BDF8";
      ctx.fillRect(Math.round(x + 3 * scale), Math.round(y + 4 * scale), 2 * scale, scale);
      ctx.fillRect(Math.round(x + 6 * scale), Math.round(y + 4 * scale), 2 * scale, scale);
    } else if (id === "cs_parttime") {
      ctx.fillStyle = "#F43F5E";
      ctx.fillRect(Math.round(x + 1 * scale), Math.round(y + 4 * scale), scale, 3 * scale);
      ctx.fillRect(Math.round(x + 10 * scale), Math.round(y + 4 * scale), scale, 3 * scale);
    } else if (id === "copycat") {
      ctx.fillStyle = "#EF4444";
      ctx.fillRect(Math.round(x + 3 * scale), Math.round(y + 4 * scale), 6 * scale, scale);
    }
  }

  function drawPortrait(canvas, id, mood = "normal", heroTier = 0) {
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    const w = canvas.width;
    const h = canvas.height;
    const scale = Math.max(1, Math.floor(w / 16));
    const bgMap = { normal: "#1E293B", happy: "#064E3B", warn: "#78350F", panic: "#7F1D1D" };
    ctx.fillStyle = bgMap[mood] || "#1E293B";
    ctx.fillRect(0, 0, w, h);

    const pal = getPalette(id, heroTier);
    for (let r = 0; r < 16; r++) {
      for (let c = 0; c < 16; c++) {
        const ch = PORTRAIT_FACE[r][c];
        if (ch === "." || ch === " ") continue;
        if (pal[ch]) {
          ctx.fillStyle = pal[ch];
          ctx.fillRect(c * scale, r * scale, scale, scale);
        }
      }
    }
    if (id === "cfo") {
      ctx.fillStyle = "#38BDF8";
      ctx.fillRect(4 * scale, 5 * scale, 3 * scale, 2 * scale);
      ctx.fillRect(9 * scale, 5 * scale, 3 * scale, 2 * scale);
      ctx.fillRect(7 * scale, 6 * scale, 2 * scale, 1 * scale);
    } else if (id === "cs_parttime") {
      ctx.fillStyle = "#F43F5E";
      ctx.fillRect(1 * scale, 5 * scale, 2 * scale, 4 * scale);
      ctx.fillRect(13 * scale, 5 * scale, 2 * scale, 4 * scale);
    } else if (id === "copycat") {
      ctx.fillStyle = "#111827";
      ctx.fillRect(3 * scale, 5 * scale, 10 * scale, 2 * scale);
      ctx.fillStyle = "#EF4444";
      ctx.fillRect(5 * scale, 5 * scale, 2 * scale, 1 * scale);
      ctx.fillRect(9 * scale, 5 * scale, 2 * scale, 1 * scale);
    } else if (id === "customer" || mood === "panic") {
      ctx.fillStyle = "#EF4444";
      ctx.fillRect(12 * scale, 2 * scale, 3 * scale, 1 * scale);
      ctx.fillRect(13 * scale, 1 * scale, 1 * scale, 3 * scale);
    }
  }

  return { drawChar, drawPortrait, getPalette };
})();
