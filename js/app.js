// 사장님 키우기 RPG 메인 UI 컨트롤러 (현실 월급·자동화구축·경영방침·B2B협상·성장차트·위기배틀 통합)
(() => {
  const E = window.BizRpgEngine;
  const A = window.BizAudio;
  const S = window.BizSprites;
  const W = window.BizWorld;

  let state = null;
  let draft = null;
  let world = null;
  let activePanel = null;
  let subTab = "tasks"; // tasks|quests, build|staff|hero
  let dialogues = [];
  let dlgIndex = 0;
  let dlgTypeTimer = null;
  let dlgFullText = "";
  let dlgTyping = false;
  let lastDlgSig = "";
  let portraitAnimTick = 0;

  const $ = (id) => document.getElementById(id);

  function fmtMan(v, signed = false) {
    const man = Math.round(v / 10000);
    if (signed) return `${man >= 0 ? "+" : ""}${man.toLocaleString()}만`;
    return `${man.toLocaleString()}만`;
  }

  function makeDefaultDraft(st) {
    const stance = st.fatigue >= 4 ? "balanced" : (st.lastStance || "balanced");
    const ap = E.computeApBudget(st, stance);
    const picks = [];
    let rem = ap.freeAp;
    const tryPick = (id) => {
      const t = E.TASKS.find((x) => x.id === id);
      if (t && t.ap <= rem && !picks.includes(id)) {
        picks.push(id);
        rem -= t.ap;
      }
    };
    if (st.csBacklog >= 10) tryPick("cs_fire");
    else if (st.csBacklog >= 3) tryPick("cs_review");
    if (st.stockUninsp >= 70) tryPick("qa_deep");
    else if (st.stockUninsp > 0) tryPick("qa_sample");
    if (st.automationLevel < 2) tryPick("auto_bot");
    tryPick("mkt_reels");
    tryPick("mkt_detail");
    tryPick("b2b_sample");

    const sups = E.getSuppliers(st);
    return {
      stance,
      taskIds: picks,
      supplierId: sups[0].id,
      poTerms: "split50",
      poQty: 0,
      price: st.price,
      promoPct: 0,
      adChannel: st.lastAdChannel || "search",
      adBudget: st.stockInsp + st.stockUninsp > 0 ? 200_000 : 0,
      factoringAmount: 0,
      hireIds: [],
      fireIds: [],
    };
  }

  function refreshTitleContinueButton() {
    const saved = E.loadGame();
    const btnCont = $("btnContinueSave");
    if (saved && saved.hero) {
      btnCont.classList.remove("hidden");
      btnCont.textContent = `💾 이어하기 (${saved.hero.name} · W${saved.week}/52 · ${fmtMan(saved.cash)})`;
      btnCont.onclick = () => {
        A.coin();
        startSession(saved);
      };
    } else {
      btnCont.classList.add("hidden");
    }
  }

  function initTitleScreen() {
    const titleCanvas = $("titleHeroCanvas");
    let frame = 0;
    setInterval(() => {
      if ($("titleScreen").classList.contains("hidden")) return;
      const ctx = titleCanvas.getContext("2d");
      ctx.imageSmoothingEnabled = false;
      ctx.clearRect(0, 0, 96, 96);
      ctx.fillStyle = "#16223C";
      ctx.fillRect(0, 0, 96, 96);
      ctx.strokeStyle = "#38BDF8";
      ctx.lineWidth = 4;
      ctx.strokeRect(2, 2, 92, 92);
      frame = (frame + 1) % 2;
      S.drawChar(ctx, "hero", 24, 18, frame, 4, 2);
    }, 380);

    let chosenDiff = "starter";
    $("diffGrid").querySelectorAll(".diff-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        A.tap();
        chosenDiff = btn.dataset.diff;
        $("diffGrid").querySelectorAll(".diff-btn").forEach((b) => b.classList.toggle("active", b === btn));
      });
    });

    refreshTitleContinueButton();

    $("btnStartNew").onclick = () => {
      A.quest();
      const fresh = E.createNewGame({
        heroName: $("inputName").value,
        brandName: $("inputBrand").value,
        diffId: chosenDiff,
      });
      E.saveGame(fresh);
      startSession(fresh);
    };
  }

  function startSession(st) {
    state = st;
    draft = makeDefaultDraft(state);
    lastDlgSig = "";
    $("titleScreen").classList.add("hidden");
    closeSheet();
    refreshAll();
    if (state.pendingCrisis) openBattleModal();
    else if (state.pendingB2bOffer) openB2bOfferModal();
    else if (state.status !== "RUNNING") openEndingModal();
  }

  function refreshAll() {
    if (!state) return;
    const prev = E.previewDraft(state, draft);
    const ap = E.computeApBudget(state, draft.stance);
    const job = E.getJobClass(state.hero.level);
    const seas = E.getSeasonInfo(Math.max(1, state.week + 1));
    const xpNeed = E.xpRequiredForLevel(state.hero.level);

    $("hudLv").textContent = `Lv.${state.hero.level}`;
    $("hudJob").textContent = `${state.hero.name} · ${job.title}`;
    $("hudXpFill").style.width = `${Math.min(100, Math.round((state.hero.xp / xpNeed) * 100))}%`;
    const dot = $("hudStatDot");
    const readyBuilds = E.BUILD_PROJECTS.filter((p) => !E.hasProject(state, p.id) && p.checkReq(state) && state.cash >= p.cost + 1_500_000).length;
    if (state.hero.statPoints > 0) {
      dot.textContent = `+${state.hero.statPoints}`;
      dot.classList.remove("hidden");
    } else if (readyBuilds > 0) {
      dot.textContent = `구축${readyBuilds}`;
      dot.classList.remove("hidden");
    } else {
      dot.classList.add("hidden");
    }

    $("hudWeek").textContent = `W${String(state.week).padStart(2, "0")}/${state.horizon}`;
    $("hudSeason").textContent = `${seas.label} ×${seas.mult.toFixed(1)}`;
    $("hudCash").textContent = fmtMan(state.cash);
    $("hudCashChip").classList.toggle("danger", state.cash < 5_000_000);

    const remAp = Math.max(0, ap.freeAp - prev.taskTotals.apUsed);
    $("hudAp").textContent = `${remAp}/${ap.freeAp}h`;
    $("hudApChip").classList.toggle("warn", remAp === 0);

    const totalStock = state.stockInsp + state.stockUninsp;
    $("hudStock").textContent = `${totalStock}개`;
    $("hudStockChip").classList.toggle("warn", totalStock === 0 && state.openPos.length === 0);
    $("hudRating").textContent = state.rating.toFixed(2);

    const activeQ = E.getActiveMainQuest(state);
    if (activeQ) {
      const curStr = activeQ.target >= 1_000_000 ? fmtMan(activeQ.current) : activeQ.current;
      const tgtStr = activeQ.target >= 1_000_000 ? fmtMan(activeQ.target) : activeQ.target;
      $("hudQuestText").textContent = `📜 ${activeQ.title} (${curStr}/${tgtStr})`;
    } else {
      $("hudQuestText").textContent = "🏆 모든 메인 퀘스트 달성!";
    }
    $("hudCliffBadge").classList.toggle("hidden", !prev.cliffWeek);
    $("btnNextWeek").classList.toggle("danger-next", Boolean(prev.cliffWeek));

    // 상단 선택 계획 미니칩
    const pills = [];
    const stObj = E.STANCES.find((x) => x.id === draft.stance);
    if (stObj && stObj.id !== "balanced") pills.push(stObj.name);
    if (draft.taskIds.length) pills.push(`⚔️ 업무 ${draft.taskIds.length} (+${prev.taskTotals.xpEst}XP)`);
    if (draft.poQty > 0) pills.push(`📦 발주 ${draft.poQty}개${draft.poTerms === "prepay100" ? "(-5%)" : ""}`);
    if (draft.factoringAmount > 0) pills.push(`💳 빠른정산 ${fmtMan(draft.factoringAmount)}`);
    if (draft.promoPct > 0) pills.push(`🔥 -${draft.promoPct}% 떨이`);
    if (draft.hireIds.length) pills.push(`👥 채용 ${draft.hireIds.length}명`);
    $("planPillBar").innerHTML = pills.map((p) => `<span class="plan-pill">${p}</span>`).join("");

    dialogues = E.buildDialogues(state, prev);
    if (dlgIndex >= dialogues.length) dlgIndex = 0;
    renderDialogue(false, false);

    world.update(state, draft, prev);
    if (activePanel) renderSheetContent(activePanel);
  }

  function renderDialogue(instant = false, forceRestart = false) {
    if (!dialogues.length) return;
    const d = dialogues[dlgIndex % dialogues.length];
    const sig = `${d.id}|${d.mood}|${d.text}`;
    const job = E.getJobClass(state.hero.level);
    $("dlgName").textContent = d.name;
    $("dlgRole").textContent = `· ${d.role}`;
    $("dlgPager").textContent = `▼ ${(dlgIndex % dialogues.length) + 1}/${dialogues.length}`;
    dlgFullText = d.text;

    if (!instant && !forceRestart && sig === lastDlgSig) return;
    lastDlgSig = sig;

    if (dlgTypeTimer) {
      clearInterval(dlgTypeTimer);
      dlgTypeTimer = null;
    }

    if (instant) {
      dlgTyping = false;
      $("dlgText").textContent = dlgFullText;
      S.drawPortrait($("portraitCanvas"), d.id, d.mood, job.tier, { talking: false, blink: false });
      return;
    }

    dlgTyping = true;
    let pos = 0;
    $("dlgText").textContent = "";
    dlgTypeTimer = setInterval(() => {
      pos = Math.min(dlgFullText.length, pos + 2);
      $("dlgText").textContent = dlgFullText.slice(0, pos);
      portraitAnimTick += 1;
      S.drawPortrait($("portraitCanvas"), d.id, d.mood, job.tier, {
        talking: pos < dlgFullText.length && (portraitAnimTick % 2 === 0),
        blink: false,
      });
      if (pos >= dlgFullText.length) {
        clearInterval(dlgTypeTimer);
        dlgTypeTimer = null;
        dlgTyping = false;
      }
    }, 24);
  }

  function openSheet(panel, defaultSub = null) {
    activePanel = panel;
    if (defaultSub) subTab = defaultSub;
    else if (panel === "tasks") subTab = "tasks";
    else if (panel === "hero") subTab = "build";

    $("sheetBackdrop").classList.remove("hidden");
    $("drawerSheet").classList.remove("hidden");
    $("drawerSheet").setAttribute("aria-hidden", "false");
    $("cmdBar").querySelectorAll(".cmd-btn").forEach((b) => b.classList.toggle("active", b.dataset.panel === panel));
    renderSheetContent(panel);
  }

  function closeSheet() {
    activePanel = null;
    $("sheetBackdrop").classList.add("hidden");
    $("drawerSheet").classList.add("hidden");
    $("drawerSheet").setAttribute("aria-hidden", "true");
    $("cmdBar").querySelectorAll(".cmd-btn").forEach((b) => b.classList.remove("active"));
  }

  // 초선명 SVG 기업 성장 추이 차트 (월환산 매출 · 순자산 · 현금)
  function buildGrowthSvg(history) {
    if (!history || history.length < 2) {
      return `<div class="task-desc" style="padding:12px 0;text-align:center;">2주 이상 진행하면 1인 기업 성장 곡선 그래프가 표시됩니다.</div>`;
    }
    const w = 320;
    const h = 112;
    const padL = 8;
    const padR = 8;
    const padT = 10;
    const padB = 14;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;

    const mrrSeries = history.map((_, idx) => {
      const slice = history.slice(Math.max(0, idx - 3), idx + 1);
      const avg = slice.reduce((a, x) => a + x.revenueNetWeek, 0) / slice.length;
      return avg * 4;
    });
    const nwSeries = history.map((x) => x.netWorthEnd);
    const cashSeries = history.map((x) => x.cashEnd);

    const allVals = [...mrrSeries, ...nwSeries, ...cashSeries, 0];
    const minV = Math.min(...allVals);
    const maxV = Math.max(25_000_000, ...allVals);
    const span = Math.max(1, maxV - minV);

    const toPts = (arr) =>
      arr
        .map((v, i) => {
          const x = padL + (i / Math.max(1, arr.length - 1)) * plotW;
          const y = padT + (1 - (v - minV) / span) * plotH;
          return `${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join(" ");

    const zeroY = padT + (1 - (0 - minV) / span) * plotH;
    return `
      <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:112px;display:block;">
        <line x1="${padL}" y1="${zeroY.toFixed(1)}" x2="${w - padR}" y2="${zeroY.toFixed(1)}" stroke="#475569" stroke-dasharray="3,3" stroke-width="1"/>
        <polyline fill="none" stroke="#FACC15" stroke-width="2.2" points="${toPts(mrrSeries)}"/>
        <polyline fill="none" stroke="#34D399" stroke-width="2.2" points="${toPts(nwSeries)}"/>
        <polyline fill="none" stroke="#38BDF8" stroke-width="2.2" points="${toPts(cashSeries)}"/>
      </svg>
      <div class="chart-legend">
        <span style="color:#FACC15;">● 월환산 매출</span>
        <span style="color:#34D399;">● 순자산</span>
        <span style="color:#38BDF8;">● 현금 잔고</span>
      </div>
    `;
  }

  // ---------- 바텀 시트 4종 렌더러 ----------

  function renderSheetContent(panel) {
    const body = $("sheetBody");
    const prev = E.previewDraft(state, draft);
    const ap = E.computeApBudget(state, draft.stance);

    if (panel === "tasks") {
      $("sheetTitle").textContent = "⚔️ 이번 주 경영 방침 · 업무 · 퀘스트";
      const tabHtml = `
        <div class="sub-tabs">
          <button class="sub-tab-btn ${subTab === "tasks" ? "active" : ""}" data-sub="tasks">📋 방침 & 업무 (${prev.taskTotals.apUsed}/${ap.freeAp}h)</button>
          <button class="sub-tab-btn ${subTab === "quests" ? "active" : ""}" data-sub="quests">📜 퀘스트 (${state.completedQuests.length}/${E.MAIN_QUESTS.length})</button>
        </div>
      `;
      if (subTab === "tasks") {
        const remAp = Math.max(0, ap.freeAp - prev.taskTotals.apUsed);
        const curStance = E.STANCES.find((x) => x.id === draft.stance) || E.STANCES[0];
        const stanceBtns = E.STANCES.map((s) => `
          <button type="button" class="pill-choice ${draft.stance === s.id ? "active" : ""}" data-stance="${s.id}">${s.name}</button>
        `).join("");

        const cardsHtml = E.TASKS.map((t) => {
          const sel = draft.taskIds.includes(t.id);
          const dis = !sel && t.ap > remAp;
          return `
            <button type="button" class="task-card ${sel ? "selected" : ""} ${dis ? "disabled" : ""}" data-task="${t.id}" ${dis ? "disabled" : ""}>
              <div class="task-card-top"><span>${t.icon} ${t.name}</span><span class="task-ap">${t.ap}h · +${t.xp}XP</span></div>
              <div class="task-desc">${t.desc}</div>
            </button>
          `;
        }).join("");

        body.innerHTML = `
          ${tabHtml}
          <div class="rpg-section">
            <div class="rpg-sec-title"><span>🧭 이번 주 CEO 경영 방침</span><span class="tag-badge ${state.fatigue >= 4 ? "red" : ""}">피로도 ${state.fatigue}/8${ap.fatiguePen ? ` (-${ap.fatiguePen}h)` : ""}</span></div>
            <div class="choice-row-btns">${stanceBtns}</div>
            <div class="task-desc" style="margin-top:6px;">${curStance.desc}</div>
          </div>

          <div class="rpg-section">
            <div class="kv-line"><span>총 AP · 고정운영 · 강제CS</span><strong>${ap.totalAp}h / -${ap.fixedOps}h / -${ap.forcedCs}h</strong></div>
            <div class="kv-line"><span>남은 자유 행동력 / 예상 XP</span><strong class="kv-pos">${remAp}h 남음 · +${prev.taskTotals.xpEst} XP</strong></div>
            <div class="choice-row-btns">
              <button type="button" class="btn-pixel btn-sm" id="btnRecTasks">✨ 추천 스케줄</button>
              <button type="button" class="btn-pixel btn-sm" id="btnClearTasks">🧹 전부 해제</button>
            </div>
          </div>
          <div class="task-grid">${cardsHtml}</div>
        `;

        body.querySelectorAll("[data-stance]").forEach((b) => {
          b.onclick = () => {
            A.tap();
            draft.stance = b.dataset.stance;
            // 방침 변경으로 AP가 줄어들면 초과 업무 자동 정리
            const nextAp = E.computeApBudget(state, draft.stance).freeAp;
            let sum = 0;
            draft.taskIds = draft.taskIds.filter((tid) => {
              const t = E.TASKS.find((x) => x.id === tid);
              if (t && sum + t.ap <= nextAp) {
                sum += t.ap;
                return true;
              }
              return false;
            });
            refreshAll();
          };
        });
        body.querySelectorAll("[data-task]").forEach((btn) => {
          btn.onclick = () => {
            const tid = btn.dataset.task;
            const idx = draft.taskIds.indexOf(tid);
            const t = E.TASKS.find((x) => x.id === tid);
            A.tap();
            if (idx >= 0) draft.taskIds.splice(idx, 1);
            else {
              draft.taskIds.push(tid);
              if (t) {
                world.walkToStation(t.station, false);
                world.setBubble(t.bubble, 80);
              }
            }
            refreshAll();
          };
        });
        $("btnRecTasks").onclick = () => { A.tap(); draft.taskIds = makeDefaultDraft(state).taskIds; refreshAll(); };
        $("btnClearTasks").onclick = () => { A.tap(); draft.taskIds = []; refreshAll(); };
      } else {
        const sideHtml = state.weeklySideQuests.map((id) => {
          const sq = E.getSideQuestById(id);
          return `
            <div class="quest-card">
              <div class="quest-head"><span>⭐ [주간] ${sq.title}</span><span class="quest-reward">+${sq.xp}XP ${sq.cash ? `· +${fmtMan(sq.cash)}` : ""}</span></div>
              <div class="task-desc">${sq.desc}</div>
            </div>
          `;
        }).join("");
        const mainHtml = E.MAIN_QUESTS.map((q) => {
          const done = state.completedQuests.includes(q.id);
          const cur = Math.min(q.target, q.metric(state));
          const curS = q.target >= 1_000_000 ? fmtMan(cur) : cur;
          const tgtS = q.target >= 1_000_000 ? fmtMan(q.target) : q.target;
          return `
            <div class="quest-card ${done ? "done" : ""}">
              <div class="quest-head"><span>${done ? "✅" : "📜"} ${q.title}</span><span class="quest-reward">+${q.xp}XP ${q.cash ? `· +${fmtMan(q.cash)}` : ""}</span></div>
              <div class="task-desc">${q.desc} (${curS}/${tgtS})</div>
            </div>
          `;
        }).join("");
        body.innerHTML = `${tabHtml}<div class="rpg-sec-title">이번 주 의뢰</div>${sideHtml}<div class="rpg-sec-title">메인 스토리 퀘스트</div>${mainHtml}`;
      }
      body.querySelectorAll("[data-sub]").forEach((b) => {
        b.onclick = () => { A.tap(); subTab = b.dataset.sub; renderSheetContent("tasks"); };
      });
      return;
    }

    if (panel === "finance") {
      $("sheetTitle").textContent = "🏭 발주 조건 · 가격마진 · 현금 레이더";
      const sups = E.getSuppliers(state);
      const sup = sups.find((s) => s.id === draft.supplierId) || sups[0];
      const prepay = draft.poTerms === "prepay100";
      const unitEff = prepay ? Math.round(sup.unitCost * 0.95) : sup.unitCost;
      const poOpts = [0, sup.moq, sup.moq + 50, sup.moq + 100, sup.moq + 200, sup.moq * 2];
      const poGross = draft.poQty > 0 ? Math.round(unitEff * draft.poQty * 1.1) : 0;
      const poDep = prepay ? poGross : Math.round(poGross * 0.5);
      const maxFac = E.getMaxFactorable(state);
      const facRatePct = (E.getFactoringFeeRate(state) * 100).toFixed(1);
      const diff = E.DIFFICULTIES[state.diffId];
      const odLim = E.getEffectiveOverdraftLimit(state);
      const facNetEst = draft.factoringAmount > 0 ? draft.factoringAmount - Math.round(draft.factoringAmount * E.getFactoringFeeRate(state)) : 0;
      const buyPower = state.cash + facNetEst - E.getBankruptcyThreshold(state);
      const ue = prev.unitEcon;

      const maxAbs = Math.max(10_000_000, ...prev.forecast.map((f) => Math.abs(f.endingCash)));
      const radarHtml = prev.forecast.map((f) => {
        const pct = Math.max(8, Math.min(100, Math.round((Math.max(0, f.endingCash) / maxAbs) * 100)));
        const col = f.isCliff ? "#EF4444" : f.endingCash < 0 ? "#F59E0B" : "#38BDF8";
        return `
          <div class="radar-col ${f.isCliff ? "cliff" : ""}">
            <div>W${f.week}</div>
            <div class="radar-bar-track"><div class="radar-bar-fill" style="height:${pct}%;background:${col}"></div></div>
            <div style="color:${col}">${fmtMan(f.endingCash)}</div>
            ${f.isPayday ? `<div class="payday-tag">월급</div>` : f.isVat ? `<div class="payday-tag">부가세</div>` : ""}
          </div>
        `;
      }).join("");

      const wosTxt = prev.weeksOfSupply !== null ? `${prev.weeksOfSupply.toFixed(1)}주치` : "재고 없음";
      const adChObj = E.AD_CHANNELS.find((c) => c.id === draft.adChannel) || E.AD_CHANNELS[0];

      body.innerHTML = `
        <div class="rpg-section">
          <div class="rpg-sec-title"><span>📉 향후 6주 현금 레이더 (월급날·잔금 반영)</span><span>파산선 ${odLim > 0 ? `-${fmtMan(odLim)}` : "0원"}</span></div>
          <div class="radar-bars">${radarHtml}</div>
          <div class="kv-line" style="margin-top:6px;"><span>🎯 예상 판매 / 재고 여유</span><strong>B2C ${prev.expB2cSold}·B2B ${prev.expB2bShip} (${wosTxt})</strong></div>
          <div class="kv-line"><span>💹 대당 순마진 (수수료 ${(ue.feeRate * 100).toFixed(1)}% · 물류 ${ue.shipUnit.toLocaleString()}원)</span><strong class="${ue.unitMargin > 0 ? "kv-pos" : "kv-neg"}">${ue.unitMargin.toLocaleString()}원 (${ue.marginPct}%)</strong></div>
        </div>

        <div class="rpg-section">
          <div class="rpg-sec-title"><span>🏭 공장 2원화 · 결제조건 협상</span><span>단가 ${unitEff.toLocaleString()}원 · ${sup.lead}주</span></div>
          <div class="choice-row-btns">
            ${sups.map((s) => `<button type="button" class="pill-choice ${s.id === sup.id ? "active" : ""}" data-sup="${s.id}">${s.name}<br/>${(s.unitCost / 1000).toFixed(1)}천 · ${s.lead}주</button>`).join("")}
          </div>
          <div class="choice-row-btns">
            <button type="button" class="pill-choice ${!prepay ? "active" : ""}" data-terms="split50">표준 선금50 / 잔금50</button>
            <button type="button" class="pill-choice ${prepay ? "active" : ""}" data-terms="prepay100">⚡ 전액 선결제 (원가 -5%)</button>
          </div>
          <div class="choice-row-btns">
            ${poOpts.map((q) => {
              const g = q > 0 ? Math.round(unitEff * q * 1.1) : 0;
              const needDep = prepay ? g : Math.round(g * 0.5);
              const overDep = q > 0 && needDep > buyPower;
              return `<button type="button" class="pill-choice ${draft.poQty === q ? "active" : ""}" data-poq="${q}" ${overDep ? "disabled" : ""}>${q === 0 ? "안함" : q + "개"}</button>`;
            }).join("")}
          </div>
          ${draft.poQty > 0
            ? `<div class="kv-line" style="margin-top:5px;"><span>즉시 출금 / 입고 주(W${state.week + 1 + sup.lead}) 잔금</span><strong class="kv-neg">-${fmtMan(poDep)} / ${poGross - poDep > 0 ? `-${fmtMan(poGross - poDep)}` : "0원"}</strong></div>`
            : `<div class="task-desc" style="margin-top:5px;">현재 즉시 발주 여력 · ${fmtMan(Math.max(0, buyPower))}</div>`}
        </div>

        <div class="rpg-section">
          <div class="rpg-sec-title"><span>💳 미수금 빠른정산 (팩토링)</span><span>수수료 ${facRatePct}%</span></div>
          ${!diff.factoringEnabled
            ? `<div class="task-desc">하드코어 모드에서는 빠른정산이 비활성화되어 있습니다.</div>`
            : maxFac <= 0
              ? `<div class="task-desc">현재 조기 현금화할 정산대기 미수금이 없습니다.</div>`
              : `<div class="choice-row-btns">
                  <button type="button" class="pill-choice ${draft.factoringAmount === 0 ? "active" : ""}" data-fac="0">미사용</button>
                  <button type="button" class="pill-choice ${draft.factoringAmount === Math.round(maxFac * 0.5) ? "active" : ""}" data-fac="${Math.round(maxFac * 0.5)}">50% (${fmtMan(maxFac * 0.5)})</button>
                  <button type="button" class="pill-choice ${draft.factoringAmount === maxFac ? "active" : ""}" data-fac="${maxFac}">최대 (${fmtMan(maxFac)})</button>
                </div>`}
        </div>

        <div class="rpg-section">
          <div class="rpg-sec-title"><span>📣 가격 · 광고 채널 믹스 · 1주 떨이</span><span>실효가 ${prev.effPrice.toLocaleString()}원</span></div>
          <div class="task-desc">판매가 미세 조정 (기준 ${E.hasProject(state, "prod_pro") ? "68,000 Pro" : "59,000"}원)</div>
          <div class="choice-row-btns">
            <button type="button" class="pill-choice" data-pstep="-2000">-2천</button>
            <button type="button" class="pill-choice" data-pstep="-1000">-1천</button>
            <button type="button" class="pill-choice" data-pset="${E.hasProject(state, "prod_pro") ? 68000 : 59000}">권장가</button>
            <button type="button" class="pill-choice" data-pstep="1000">+1천</button>
            <button type="button" class="pill-choice" data-pstep="2000">+2천</button>
          </div>
          <div class="task-desc" style="margin-top:7px;">광고 채널 전략 · ${adChObj.desc}</div>
          <div class="choice-row-btns">
            ${E.AD_CHANNELS.map((c) => `<button type="button" class="pill-choice ${draft.adChannel === c.id ? "active" : ""}" data-adch="${c.id}">${c.name}</button>`).join("")}
          </div>
          <div class="choice-row-btns">
            ${[0, 200_000, 400_000, 700_000].map((a) => `<button type="button" class="pill-choice ${draft.adBudget === a ? "active" : ""}" data-ad="${a}">${a === 0 ? "광고 0원" : fmtMan(a)}</button>`).join("")}
          </div>
          <div class="task-desc" style="margin-top:7px;">1주 재고 떨이 프로모션 (다음 주 자동 정가 복귀)</div>
          <div class="choice-row-btns">
            ${[0, 10, 20, 30].map((p) => `<button type="button" class="pill-choice ${draft.promoPct === p ? "active" : ""}" data-promo="${p}">${p === 0 ? "정가" : `-${p}%`}</button>`).join("")}
          </div>
        </div>
      `;

      body.querySelectorAll("[data-sup]").forEach((b) => {
        b.onclick = () => { A.tap(); draft.supplierId = b.dataset.sup; draft.poQty = 0; refreshAll(); };
      });
      body.querySelectorAll("[data-terms]").forEach((b) => {
        b.onclick = () => { A.tap(); draft.poTerms = b.dataset.terms; draft.poQty = 0; refreshAll(); };
      });
      body.querySelectorAll("[data-poq]").forEach((b) => {
        b.onclick = () => {
          A.tap();
          draft.poQty = Number(b.dataset.poq);
          if (draft.poQty > 0) {
            world.walkToStation("warehouse", false);
            world.setBubble(`${draft.poQty}개 발주!`, 90);
          }
          refreshAll();
        };
      });
      body.querySelectorAll("[data-fac]").forEach((b) => {
        b.onclick = () => { A.coin(); draft.factoringAmount = Number(b.dataset.fac); refreshAll(); };
      });
      body.querySelectorAll("[data-pstep]").forEach((b) => {
        b.onclick = () => { A.tap(); draft.price = Math.max(39_000, Math.min(99_000, draft.price + Number(b.dataset.pstep))); refreshAll(); };
      });
      body.querySelectorAll("[data-pset]").forEach((b) => {
        b.onclick = () => { A.tap(); draft.price = Number(b.dataset.pset); refreshAll(); };
      });
      body.querySelectorAll("[data-adch]").forEach((b) => {
        b.onclick = () => { A.tap(); draft.adChannel = b.dataset.adch; refreshAll(); };
      });
      body.querySelectorAll("[data-ad]").forEach((b) => {
        b.onclick = () => { A.tap(); draft.adBudget = Number(b.dataset.ad); refreshAll(); };
      });
      body.querySelectorAll("[data-promo]").forEach((b) => {
        b.onclick = () => { A.tap(); draft.promoPct = Number(b.dataset.promo); refreshAll(); };
      });
      return;
    }

    if (panel === "hero") {
      $("sheetTitle").textContent = "🏗️ 자동화·인프라 구축 · 팀원(월급) · 스탯";
      const job = E.getJobClass(state.hero.level);
      const nextJob = E.JOB_CLASSES[job.tier + 1] || null;
      const tabHtml = `
        <div class="sub-tabs-3">
          <button class="sub-tab-btn ${subTab === "build" ? "active" : ""}" data-sub="build">🏗️ 구축 (${state.builtProjects.length}/${E.BUILD_PROJECTS.length})</button>
          <button class="sub-tab-btn ${subTab === "staff" ? "active" : ""}" data-sub="staff">👥 팀원 (${state.hiredStaff.length}/${E.STAFF_ROSTER.length})</button>
          <button class="sub-tab-btn ${subTab === "hero" ? "active" : ""}" data-sub="hero">🧙 스탯 ${state.hero.statPoints > 0 ? `(+${state.hero.statPoints})` : `Lv.${state.hero.level}`}</button>
        </div>
      `;

      if (subTab === "build") {
        const threshold = E.getBankruptcyThreshold(state);
        const upkeep = E.getMonthlyProjectUpkeep(state);
        const buildHtml = E.BUILD_PROJECTS.map((p) => {
          const isBuilt = E.hasProject(state, p.id);
          const reqOk = p.checkReq(state);
          const cashOk = state.cash - p.cost >= threshold;
          const statusCls = isBuilt ? "built" : (reqOk && cashOk) ? "ready" : "locked";
          let actionHtml = "";
          if (isBuilt) {
            actionHtml = `<span class="tag-badge green">🏆 구축 완료</span>`;
          } else if (!reqOk) {
            actionHtml = `<span class="tag-badge">🔒 여건 미달 · ${p.reqText}</span>`;
          } else if (!cashOk) {
            actionHtml = `<span class="tag-badge red">💰 현금 부족 (${fmtMan(p.cost)} 필요)</span>`;
          } else {
            actionHtml = `<button type="button" class="btn-pixel btn-sm btn-gold" data-build="${p.id}">🏗️ 즉시 구축 (-${fmtMan(p.cost)})</button>`;
          }
          return `
            <div class="build-card ${statusCls}">
              <div class="quest-head">
                <span>${p.icon} ${p.name}</span>
                <span class="quest-reward">${fmtMan(p.cost)}${p.monthlyUpkeep > 0 ? ` · 월${fmtMan(p.monthlyUpkeep)}` : ""}</span>
              </div>
              <div class="task-desc" style="color:#E2E8F0;margin-bottom:5px;">${p.effectText}</div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                <span class="tag-badge">${p.cat}</span>
                ${actionHtml}
              </div>
            </div>
          `;
        }).join("");

        body.innerHTML = `
          ${tabHtml}
          <div class="rpg-section">
            <div class="kv-line"><span>자동화 숙련 / 월간 시스템 유지비</span><strong>${Math.round(state.automationHours)}h (Lv.${state.automationLevel}) / 월 ${fmtMan(upkeep)}</strong></div>
            <div class="task-desc">여건(매출·판매·스탯)이 갖춰지면 직원 고용 대신 시스템 구축·자사몰·신제품 투자를 직접 결정해 회사를 키우세요!</div>
          </div>
          ${buildHtml}
        `;

        body.querySelectorAll("[data-build]").forEach((b) => {
          b.onclick = () => {
            const res = E.buildProject(state, b.dataset.build);
            if (res.ok) {
              A.quest();
              world.celebrate(res.leveled.length ? "level" : "quest");
              world.spawnFloater(`${res.project.icon} 구축 완료!`, "#FACC15", 156, 86, true);
              if (res.leveled.length) A.levelUp();
              draft.price = state.price;
              refreshAll();
            } else {
              A.alarm();
            }
          };
        });
      } else if (subTab === "staff") {
        const staffInfo = E.getStaffBonuses(state);
        const nextPayWeek = Math.ceil((state.week + 1) / 4) * 4;
        const staffHtml = E.STAFF_ROSTER.map((r) => {
          const isHired = state.hiredStaff.includes(r.id);
          const pendingHire = draft.hireIds.includes(r.id);
          const pendingFire = draft.fireIds.includes(r.id);
          const btnLabel = isHired
            ? (pendingFire ? "계약종료 취소" : "계약 종료")
            : (pendingHire ? "채용 예약 취소" : `채용 예약 (온보딩 -${fmtMan(r.hireFee)})`);
          return `
            <div class="quest-card ${isHired ? "done" : ""}">
              <div class="quest-head">
                <span>${r.icon} ${r.name} · ${r.role}</span>
                <span class="tag-badge ${r.empType === "정규직" ? "gold" : ""}">${r.empType}</span>
              </div>
              <div class="kv-line" style="font-size:12px;">
                <span>기본 월급 / 4대보험 포함 회사 실부담</span>
                <strong class="kv-neg">월 ${fmtMan(r.baseSalaryMonth)} / 실부담 ${fmtMan(r.monthlyCost)}</strong>
              </div>
              <div class="task-desc" style="margin-top:3px;">${r.perks}</div>
              <div style="margin-top:7px;">
                <button type="button" class="btn-pixel btn-sm ${isHired ? "btn-danger" : "btn-gold"}" data-hr="${r.id}">${btnLabel}</button>
              </div>
            </div>
          `;
        }).join("");

        body.innerHTML = `
          ${tabHtml}
          <div class="rpg-section">
            <div class="kv-line"><span>현재 월 인건비 총액 (매 4주 월급날 지급)</span><strong class="kv-neg">월 ${fmtMan(staffInfo.monthlyPayroll)}</strong></div>
            <div class="kv-line"><span>다음 월급날 / 현재 월매출 페이스</span><strong>W${nextPayWeek} / ${fmtMan(E.getMonthlyRevenuePace(state))}</strong></div>
            <div class="task-desc">정규직 1명당 월 275~352만 원의 현금이 4주마다 일괄 출금됩니다. 월매출 2,000만 전에는 알바·자동화로 버티는 게 안전합니다!</div>
          </div>
          ${staffHtml}
        `;
        body.querySelectorAll("[data-hr]").forEach((b) => {
          b.onclick = () => {
            A.tap();
            const id = b.dataset.hr;
            const isHired = state.hiredStaff.includes(id);
            if (isHired) {
              const i = draft.fireIds.indexOf(id);
              if (i >= 0) draft.fireIds.splice(i, 1);
              else draft.fireIds.push(id);
            } else {
              const i = draft.hireIds.indexOf(id);
              if (i >= 0) draft.hireIds.splice(i, 1);
              else draft.hireIds.push(id);
            }
            refreshAll();
          };
        });
      } else {
        const statsHtml = E.STAT_DEFS.map((sd) => `
          <div class="stat-row">
            <div>
              <div><strong>${sd.icon} ${sd.name} Lv.${state.hero.stats[sd.key]}</strong></div>
              <div class="task-desc">${sd.desc}</div>
            </div>
            <button type="button" class="btn-pixel btn-sm ${state.hero.statPoints > 0 ? "btn-gold" : ""}" data-up="${sd.key}" ${state.hero.statPoints <= 0 ? "disabled" : ""}>+1 찍기</button>
          </div>
        `).join("");

        body.innerHTML = `
          ${tabHtml}
          <div class="rpg-section">
            <div class="kv-line"><span>직업 등급</span><strong style="color:#FACC15;">Lv.${state.hero.level} ${job.title}</strong></div>
            <div class="kv-line"><span>사무실</span><strong>${job.officeName}</strong></div>
            <div class="kv-line"><span>경험치 / 남은 스탯 포인트</span><strong>${state.hero.xp}/${E.xpRequiredForLevel(state.hero.level)} XP · ${state.hero.statPoints}pt</strong></div>
            ${nextJob ? `<div class="task-desc" style="margin-top:4px;">다음 전직 · Lv.${nextJob.minLv} <b>${nextJob.title}</b> (${nextJob.officeName} · AP +${nextJob.bonusAp}h)</div>` : `<div class="task-desc">최고 전직 달성!</div>`}
          </div>
          <div class="rpg-section">
            <div class="rpg-sec-title"><span>사업가 5대 능력치</span><span>투자 가능 ${state.hero.statPoints}pt</span></div>
            ${statsHtml}
          </div>
        `;
        body.querySelectorAll("[data-up]").forEach((b) => {
          b.onclick = () => {
            if (E.allocateStat(state, b.dataset.up)) {
              A.coin();
              E.saveGame(state);
              world.celebrate("coin");
              world.spawnFloater(`${b.dataset.up.toUpperCase()} UP!`, "#6EE7B7", undefined, undefined, true);
              refreshAll();
            }
          };
        });
      }

      body.querySelectorAll("[data-sub]").forEach((b) => {
        b.onclick = () => { A.tap(); subTab = b.dataset.sub; renderSheetContent("hero"); };
      });
      return;
    }

    if (panel === "ledger") {
      $("sheetTitle").textContent = "📈 1인 기업 성장 대시보드 · 장부 · 회귀";
      const op = E.getOperatingProfit(state);
      const nw = E.computeNetWorth(state);
      const stage = E.getCompanyStage(state);
      const nextStage = E.COMPANY_STAGES.find((s) => s.stage === stage.stage + 1) || null;
      const stagePct = nextStage ? Math.min(100, Math.round((stage.monthlyRev / nextStage.minMonthlyRev) * 100)) : 100;

      const rwBtns = state.snapshots
        .filter((s) => s.week < state.week)
        .slice(-6)
        .map((s) => `<button type="button" class="pill-choice" data-rw="${s.week}">W${s.week} (${fmtMan(s.cash)})</button>`)
        .join("");

      const msHtml = (state.milestones || []).slice(0, 10).map((m) => `
        <div class="timeline-item">
          <span class="timeline-wk">W${String(m.week).padStart(2, "0")}</span>
          <div><strong>${m.icon} ${m.title}</strong><div class="task-desc">${m.detail}</div></div>
        </div>
      `).join("");

      const recentLogs = state.ledgerLog.slice(0, 10).map((l) => `
        <div class="kv-line">
          <span>W${l.week} ${l.memo}</span>
          <strong class="${l.amount >= 0 ? "kv-pos" : "kv-neg"}">${fmtMan(l.amount, true)}</strong>
        </div>
      `).join("");

      body.innerHTML = `
        <div class="rpg-section">
          <div class="rpg-sec-title"><span>🚀 ${stage.name}</span><span class="tag-badge gold">월매출 ${fmtMan(stage.monthlyRev)}</span></div>
          <div class="xp-track" style="height:8px;"><div class="xp-fill" style="width:${stagePct}%"></div></div>
          <div class="task-desc" style="margin-top:5px;">${nextStage ? `다음 성장 단계 · <b>${nextStage.name}</b> (목표 월매출 ${fmtMan(nextStage.minMonthlyRev)})` : "최고 단계 히든챔피언 달성!"}</div>
          <div class="growth-chart-box">${buildGrowthSvg(state.history)}</div>
        </div>

        <div class="rpg-section">
          <div class="rpg-sec-title"><span>📊 핵심 재무 요약 (VAT 제외 손익)</span></div>
          <div class="kv-line"><span>순자산 / 기말 현금</span><strong>${fmtMan(nw)} / ${fmtMan(state.cash)}</strong></div>
          <div class="kv-line"><span>누적 순매출 (필터구독 ${fmtMan(state.pnl.filterRevNet || 0)})</span><strong>${fmtMan(state.pnl.revenueNet)}</strong></div>
          <div class="kv-line"><span>누적 인건비 / 최종 영업이익</span><strong class="${op >= 0 ? "kv-pos" : "kv-neg"}">-${fmtMan(state.pnl.payroll || 0)} / ${fmtMan(op, true)}</strong></div>
          <div class="kv-line"><span>정산대기 미수금 / 누적 부가세</span><strong>${fmtMan(E.getReceivablesTotal(state))} / ${fmtMan(E.getVatPayable(state))}</strong></div>
        </div>

        <div class="rpg-section">
          <div class="rpg-sec-title"><span>🏛️ ${state.hero.brand} 성장 연혁 타임라인</span></div>
          ${msHtml || `<div class="task-desc">회사의 역사가 이곳에 기록됩니다.</div>`}
        </div>

        <div class="rpg-section">
          <div class="rpg-sec-title"><span>⏪ 타임머신 (과거 주차 되감기)</span></div>
          ${rwBtns ? `<div class="choice-row-btns">${rwBtns}</div>` : `<div class="task-desc">1주 이상 진행하면 과거로 되감아 다른 전략을 시험할 수 있습니다.</div>`}
        </div>

        <div class="rpg-section">
          <div class="rpg-sec-title"><span>💳 최근 현금 원장</span></div>
          ${recentLogs || `<div class="task-desc">아직 거래 내역이 없습니다.</div>`}
        </div>

        <button type="button" class="btn-pixel btn-danger" style="width:100%;" id="btnBackTitle">🏠 타이틀 화면으로 (새 게임)</button>
      `;

      body.querySelectorAll("[data-rw]").forEach((b) => {
        b.onclick = () => {
          A.quest();
          const restored = E.rewindToWeek(state, Number(b.dataset.rw));
          if (restored) {
            state = restored;
            draft = makeDefaultDraft(state);
            E.saveGame(state);
            closeSheet();
            world.spawnFloater(`⏪ W${state.week} 회귀!`, "#38BDF8", undefined, undefined, true);
            refreshAll();
          }
        };
      });
      $("btnBackTitle").onclick = () => {
        A.tap();
        closeSheet();
        refreshTitleContinueButton();
        $("titleScreen").classList.remove("hidden");
      };
    }
  }

  // ---------- B2B 계약 제안서 직접 협상 모달 ----------

  function openB2bOfferModal() {
    const offer = state.pendingB2bOffer;
    if (!offer) return;
    A.quest();
    const totalQty = offer.qtyPerWeek * offer.weeks;
    const totalRev = totalQty * offer.unitPriceNet;
    const negChance = Math.min(80, 42 + state.hero.stats.b2b * 8);

    $("resultCard").innerHTML = `
      <div class="result-title">🤝 B2B 대형 납품 제안 도착!</div>
      <div class="rpg-section">
        <div class="kv-line"><span>바이어</span><strong style="color:#7DD3FC;">${offer.buyerName}</strong></div>
        <div class="kv-line"><span>납품 물량</span><strong>매주 ${offer.qtyPerWeek}개 × ${offer.weeks}주 (총 ${totalQty}개)</strong></div>
        <div class="kv-line"><span>제안 도매단가 (VAT 제외)</span><strong>${offer.unitPriceNet.toLocaleString()}원/개</strong></div>
        <div class="kv-line"><span>총 계약 규모 / 대금 정산</span><strong class="kv-pos">${fmtMan(totalRev)} · ${offer.lagWeeks}주 뒤 정산</strong></div>
        <div class="task-desc" style="margin-top:6px;">현재 보유 재고(${state.stockInsp + state.stockUninsp}개)와 ${offer.lagWeeks}주 정산 시차를 고려해 CEO로서 직접 판단하세요!</div>
      </div>
      <button type="button" class="btn-pixel btn-primary-lg" id="btnB2bAccept" style="margin-bottom:7px;">🤝 조건 수락 (즉시 계약 체결 +90 XP)</button>
      <button type="button" class="btn-pixel btn-gold" id="btnB2bNeg" style="width:100%;min-height:44px;margin-bottom:7px;">🗣️ 단가 +6% 인상 협상 시도 (성공률 ${negChance}%)</button>
      <button type="button" class="btn-pixel btn-danger" id="btnB2bDecline" style="width:100%;min-height:42px;">❌ 현금·재고 보호를 위해 이번엔 거절</button>
    `;
    $("resultOverlay").classList.remove("hidden");

    const finish = (dec) => {
      const res = E.resolveB2bOffer(state, dec);
      $("resultOverlay").classList.add("hidden");
      if (res) {
        if (res.accepted) {
          A.quest();
          world.celebrate("quest");
          world.spawnFloater("🤝 B2B 계약!", "#A855F7", 160, 140, true);
        } else {
          A.tap();
        }
        showResultCard({ title: "🤝 B2B 협상 결과", lines: res.msgs, leveled: res.leveled });
      }
      draft = makeDefaultDraft(state);
      refreshAll();
    };
    $("btnB2bAccept").onclick = () => finish("accept");
    $("btnB2bNeg").onclick = () => finish("negotiate");
    $("btnB2bDecline").onclick = () => finish("decline");
  }

  // ---------- 포켓몬식 위기 배틀 모달 ----------

  function openBattleModal() {
    if (!state.pendingCrisis) return;
    const crisis = E.CRISES[state.pendingCrisis];
    if (!crisis) return;
    A.battle();
    $("battleOverlay").classList.remove("hidden");
    $("battleBanner").textContent = crisis.title;
    W.renderBattleCanvas($("battleCanvas"), crisis, state);
    $("battleDialog").textContent = crisis.intro;

    const threshold = E.getBankruptcyThreshold(state);
    const anyAffordable = crisis.choices.some((c) => state.cash + c.cashDelta >= threshold);

    $("battleChoices").innerHTML = crisis.choices.map((c) => {
      const aff = state.cash + c.cashDelta >= threshold;
      const blocked = !aff && anyAffordable;
      return `
        <button type="button" class="battle-choice-btn ${blocked ? "blocked" : ""}" data-bc="${c.id}" ${blocked ? "disabled" : ""}>
          <div class="battle-choice-title">▶ ${c.label} ${blocked ? "(현금 부족)" : !aff ? "(💥 파산 위험)" : ""}</div>
          <div class="battle-choice-meta">${c.desc}</div>
        </button>
      `;
    }).join("");

    $("battleChoices").querySelectorAll("[data-bc]").forEach((btn) => {
      btn.onclick = () => {
        W.stopBattleAnim();
        const res = E.resolveCrisisChoice(state, btn.dataset.bc);
        $("battleOverlay").classList.add("hidden");
        if (state.status === "BANKRUPT") {
          A.bankrupt();
          world.celebrate("danger");
          openEndingModal();
        } else if (res) {
          A.coin();
          world.celebrate(res.leveled.length ? "level" : "quest");
          world.spawnFloater("+55 XP!", "#FACC15", undefined, undefined, true);
          if (res.leveled.length) A.levelUp();
          showResultCard({
            title: `⚔️ ${res.crisis.title} 대응 완료`,
            lines: res.msgs,
            leveled: res.leveled,
          });
        }
        draft = makeDefaultDraft(state);
        refreshAll();
      };
    });
  }

  // ---------- 주간 결산 & 레벨업 / 52주 엔딩 / 파산 팝업 ----------

  function showResultCard({ title, lines, leveled = [], quests = [], summary = null }) {
    const lvHtml = leveled.map((lv) => `
      <div class="quest-card done">
        <div class="quest-head"><span>🌟 LEVEL UP! Lv.${lv.newLevel} 달성!</span><span class="quest-reward">+2 스탯 포인트</span></div>
        ${lv.promoted ? `<div class="task-desc" style="color:#FACC15;">🎉 전직 승급! <b>${lv.promoted.title}</b> (${lv.promoted.officeName})</div>` : ""}
      </div>
    `).join("");

    const qHtml = quests.map((q) => `
      <div class="quest-card done">
        <div class="quest-head"><span>🏆 ${q.kind} 클리어: ${q.title}</span><span class="quest-reward">+${q.xp}XP ${q.cash ? `· +${fmtMan(q.cash)}` : ""}</span></div>
      </div>
    `).join("");

    const sumHtml = summary ? `
      <div class="rpg-section">
        <div class="kv-line"><span>판매 (B2C / B2B / 품절)</span><strong>${summary.b2cSold}개 / ${summary.b2bShipped}개 / 품절 ${summary.b2cLost}</strong></div>
        <div class="kv-line"><span>주간 순매출 / 영업이익</span><strong class="${summary.opProfitWeek >= 0 ? "kv-pos" : "kv-neg"}">${fmtMan(summary.revenueNetWeek)} / ${fmtMan(summary.opProfitWeek, true)}</strong></div>
        <div class="kv-line"><span>현금 증감 / 획득 XP</span><strong>${fmtMan(summary.cashDelta, true)} · +${summary.xpGained} XP</strong></div>
      </div>
    ` : "";

    const notesHtml = lines.length
      ? `<div class="rpg-section">${lines.map((l) => `<div class="task-desc" style="color:#E2E8F0;padding:2px 0;">• ${l}</div>`).join("")}</div>`
      : "";

    $("resultCard").innerHTML = `
      <div class="result-title">${title}</div>
      ${sumHtml}
      ${lvHtml}
      ${qHtml}
      ${notesHtml}
      <button type="button" class="btn-pixel btn-primary-lg" id="btnCloseResult">확인</button>
    `;
    $("resultOverlay").classList.remove("hidden");
    $("btnCloseResult").onclick = () => {
      A.tap();
      $("resultOverlay").classList.add("hidden");
      if (state.pendingCrisis) openBattleModal();
      else if (state.pendingB2bOffer) openB2bOfferModal();
      else if (state.status !== "RUNNING") openEndingModal();
    };
  }

  function openEndingModal() {
    const isBankrupt = state.status === "BANKRUPT";
    const nw = E.computeNetWorth(state);
    const op = E.getOperatingProfit(state);
    const job = E.getJobClass(state.hero.level);
    const stage = E.getCompanyStage(state);
    const rank = isBankrupt ? "F (파산)" : nw >= 90_000_000 ? "S (전설의 총수)" : nw >= 55_000_000 ? "A (강소기업 CEO)" : nw >= 30_000_000 ? "B (생존 성공)" : "C (간신히 생존)";
    const rwTarget = Math.max(0, state.week - 3);
    const canRw = state.snapshots.some((s) => s.week === rwTarget);

    $("resultCard").innerHTML = `
      <div class="result-title">${isBankrupt ? "💥 자금 경색 파산!" : "🏆 52주 1인 기업 생존 완주!"}</div>
      <div class="rpg-section">
        <div class="kv-line"><span>최종 등급 / 직업</span><strong style="color:#FACC15;">${rank} · Lv.${state.hero.level} ${job.title}</strong></div>
        <div class="kv-line"><span>기업 성장 단계</span><strong>${stage.name}</strong></div>
        <div class="kv-line"><span>최종 순자산 / 기말 현금</span><strong>${fmtMan(nw)} / ${fmtMan(state.cash)}</strong></div>
        <div class="kv-line"><span>누적 순매출 / 영업이익</span><strong>${fmtMan(state.pnl.revenueNet)} / ${fmtMan(op, true)}</strong></div>
        ${isBankrupt && state.bankruptReason ? `<div class="task-desc" style="color:#FCA5A5;margin-top:6px;">파산 원인 · W${state.bankruptReason.week} ${state.bankruptReason.cause} ${op > 0 ? "(흑자 도산!)" : ""}</div>` : ""}
      </div>
      ${isBankrupt && canRw ? `<button type="button" class="btn-pixel btn-gold" style="width:100%;min-height:46px;margin-bottom:8px;" id="btnEndRewind">⏪ 파산 3주 전(W${rwTarget})으로 타임머신 되감기</button>` : ""}
      <button type="button" class="btn-pixel btn-primary-lg" id="btnEndNew">🚀 새 게임 시작하기</button>
    `;
    $("resultOverlay").classList.remove("hidden");

    const rwBtn = $("btnEndRewind");
    if (rwBtn) {
      rwBtn.onclick = () => {
        A.quest();
        const restored = E.rewindToWeek(state, rwTarget);
        if (restored) {
          state = restored;
          draft = makeDefaultDraft(state);
          E.saveGame(state);
          $("resultOverlay").classList.add("hidden");
          refreshAll();
        }
      };
    }
    $("btnEndNew").onclick = () => {
      A.tap();
      $("resultOverlay").classList.add("hidden");
      refreshTitleContinueButton();
      $("titleScreen").classList.remove("hidden");
    };
  }

  function bindEvents() {
    world = W.createWorld($("worldCanvas"), (station) => {
      if (!state || state.status !== "RUNNING") return;
      openSheet(station.panel);
    });

    $("dpad").querySelectorAll(".dpad-btn").forEach((btn) => {
      const dir = btn.dataset.dir;
      if (dir === "act") {
        btn.addEventListener("click", () => world.interactNear());
        return;
      }
      const start = (e) => { e.preventDefault(); world.setDir(dir, true); };
      const stop = () => world.setDir(dir, false);
      btn.addEventListener("pointerdown", start);
      btn.addEventListener("pointerup", stop);
      btn.addEventListener("pointerleave", stop);
      btn.addEventListener("pointercancel", stop);
    });

    const keyMap = { ArrowUp: "up", KeyW: "up", ArrowDown: "down", KeyS: "down", ArrowLeft: "left", KeyA: "left", ArrowRight: "right", KeyD: "right" };
    window.addEventListener("keydown", (e) => {
      if (keyMap[e.code]) world.setDir(keyMap[e.code], true);
      if (e.code === "Space" && !activePanel && $("titleScreen").classList.contains("hidden")) world.interactNear();
    });
    window.addEventListener("keyup", (e) => {
      if (keyMap[e.code]) world.setDir(keyMap[e.code], false);
    });

    $("cmdBar").querySelectorAll("[data-panel]").forEach((btn) => {
      btn.onclick = () => {
        A.tap();
        const p = btn.dataset.panel;
        if (activePanel === p) closeSheet();
        else openSheet(p);
      };
    });

    $("btnCloseSheet").onclick = () => { A.tap(); closeSheet(); };
    $("sheetBackdrop").onclick = () => { A.tap(); closeSheet(); };
    $("btnOpenCharQuick").onclick = () => { A.tap(); openSheet("hero", "hero"); };
    $("hudQuestStrip").onclick = () => {
      A.tap();
      const prev = E.previewDraft(state, draft);
      if (prev.cliffWeek) openSheet("finance");
      else openSheet("tasks", "quests");
    };
    $("dialogueBar").onclick = () => {
      A.blip();
      if (dlgTyping) {
        renderDialogue(true, true);
        return;
      }
      dlgIndex = (dlgIndex + 1) % Math.max(1, dialogues.length);
      renderDialogue(false, true);
    };

    setInterval(() => {
      if (!state || dlgTyping || !dialogues.length) return;
      const d = dialogues[dlgIndex % dialogues.length];
      const job = E.getJobClass(state.hero.level);
      S.drawPortrait($("portraitCanvas"), d.id, d.mood, job.tier, { talking: false, blink: true });
      setTimeout(() => {
        if (!state || dlgTyping || !dialogues.length) return;
        S.drawPortrait($("portraitCanvas"), d.id, d.mood, job.tier, { talking: false, blink: false });
      }, 140);
    }, 3400);

    $("btnSoundToggle").onclick = () => {
      const m = A.toggleMute();
      $("btnSoundToggle").textContent = m ? "🔇" : "🔊";
    };
    $("btnHelpHint").onclick = () => {
      A.tap();
      showResultCard({
        title: "🎮 1인 기업 CEO 핵심 판단 가이드",
        lines: [
          "1) 현실 월급제: 정규직 직원은 월 250~320만 원(4대보험 포함 275~352만)이 매 4주 월급날 일괄 출금됩니다. 초반에는 파트타임 알바나 자동화 ERP·AI 챗봇으로 버티는 전략이 핵심입니다.",
          "2) 구축·투자: 매출·판매 여건이 갖춰지면 '구축·팀원'에서 자사몰(카본필터 정기구독)·라이브 스튜디오·2세대 Pro 신제품에 투자해 월매출을 6단계까지 끌어올리세요.",
          "3) CEO 의사결정: 매주 경영 방침(균형/야근/긴축/프리미엄), 발주 결제조건(50/50 vs 선결제 -5%), 광고 채널 믹스, B2B 계약 수락·협상을 직접 판단합니다.",
          "4) '성장·장부'에서 월환산 매출·순자산·현금 성장 그래프와 회사 연혁 타임라인, 타임머신 되감기를 언제든 확인할 수 있습니다.",
        ],
      });
    };

    $("btnNextWeek").onclick = () => {
      if (!state || state.status !== "RUNNING") return;
      closeSheet();
      const res = E.runWeek(state, draft);
      if (!res) return;

      if (res.bankrupt) {
        A.bankrupt();
        world.celebrate("danger");
        refreshAll();
        openEndingModal();
        return;
      }

      if (res.leveled.length) {
        A.levelUp();
        world.celebrate("level");
      } else if (res.questsCleared.length) {
        A.quest();
        world.celebrate("quest");
      } else if (res.opProfitWeek > 0) {
        A.coin();
        world.celebrate("coin");
      } else {
        A.tap();
      }

      world.spawnFloater(`+${res.xpGained} XP`, "#38BDF8", undefined, undefined, false);
      if (res.revenueNetWeek > 0) world.spawnFloater(`+${fmtMan(res.revenueNetWeek)}`, "#FACC15", 168, 96, true);
      if (res.leveled.length) world.spawnFloater("🌟 LEVEL UP!", "#6EE7B7", 150, 74, true);

      draft = makeDefaultDraft(state);
      refreshAll();

      showResultCard({
        title: `📅 W${String(res.week).padStart(2, "0")} 주간 결산`,
        summary: res,
        lines: res.notes,
        leveled: res.leveled,
        quests: res.questsCleared,
      });
    };
  }

  initTitleScreen();
  bindEvents();

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("./sw.js").catch(() => {});
    });
  }
})();
