// 52주 1인 OEM 현실 재무(정산시차·발주·부가세·빠른정산·마통)와 사업가 RPG(레벨·전직·스탯·퀘스트·배틀)를 통합한 순수 JS 엔진
window.BizRpgEngine = (() => {
  const SAVE_KEY = "solo_biz_rpg_save_v1";

  const DIFFICULTIES = {
    starter: {
      id: "starter",
      label: "🟢 입문 (추천)",
      initialCash: 25_000_000,
      initialStock: 120,
      initialUninsp: 40,
      bankruptcyThreshold: -5_000_000,
      overdraftWeeklyRate: 0.0035,
      settlementLag: 2,
      b2bLag: 5,
      fixedWeeklyGross: 220_000,
      factoringEnabled: true,
      factoringFeeBase: 0.035,
      dualFactory: true,
      mainMoq: 300,
      fastMoq: 120,
      fastCost: 26_500,
    },
    standard: {
      id: "standard",
      label: "🟡 실전 표준",
      initialCash: 20_000_000,
      initialStock: 0,
      initialUninsp: 0,
      bankruptcyThreshold: -3_000_000,
      overdraftWeeklyRate: 0.0045,
      settlementLag: 3,
      b2bLag: 7,
      fixedWeeklyGross: 270_500,
      factoringEnabled: true,
      factoringFeeBase: 0.04,
      dualFactory: true,
      mainMoq: 400,
      fastMoq: 150,
      fastCost: 27_500,
    },
    hardcore: {
      id: "hardcore",
      label: "🔴 하드코어",
      initialCash: 20_000_000,
      initialStock: 0,
      initialUninsp: 0,
      bankruptcyThreshold: 0,
      overdraftWeeklyRate: 0.0,
      settlementLag: 3,
      b2bLag: 8,
      fixedWeeklyGross: 270_500,
      factoringEnabled: false,
      factoringFeeBase: 0.05,
      dualFactory: false,
      mainMoq: 400,
      fastMoq: 400,
      fastCost: 27_500,
    },
  };

  // 사업가 직업 전직 트리 (레벨 달성 시 자동 승급 + 보너스)
  const JOB_CLASSES = [
    { tier: 0, minLv: 1,  title: "방구석 예비사장",       officeName: "Lv.1 원룸 자취방 창고",    bonusAp: 0, desc: "침대 옆에 택배 박스가 쌓이는 1인 창업 시작점" },
    { tier: 1, minLv: 5,  title: "1인 브랜드 셀러",       officeName: "Lv.2 성수동 공유오피스",   bonusAp: 2, desc: "매출과 체력이 붙으며 주간 행동력 +2h 해방!" },
    { tier: 2, minLv: 10, title: "신흥 라이프스타일 대표", officeName: "Lv.3 단독 촬영 스튜디오",  bonusAp: 4, desc: "브랜드 파워 상승! 주간 행동력 +4h & B2B 신뢰도 증가" },
    { tier: 3, minLv: 16, title: "강소 OEM 브랜드 총수",  officeName: "Lv.4 미니후드 펜트하우스 HQ", bonusAp: 6, desc: "최고 전직! 주간 행동력 +6h & 자금 조달 우대" },
  ];

  // 대표 5대 RPG 스탯 (실제 경영 공식에 직접 반영)
  const STAT_DEFS = [
    { key: "qa",  icon: "🔍", name: "품질안목", desc: "레벨당 QA 검수 속도 +12%, 출고 불량률 -4%" },
    { key: "mkt", icon: "📣", name: "마케팅감각", desc: "레벨당 광고·바이럴 효율 +9%, 인지도 상승 +10%" },
    { key: "b2b", icon: "🗣️", name: "영업설득", desc: "레벨당 B2B 계약 확률 +10%, 도매 단가 방어 +1%" },
    { key: "sys", icon: "⚙️", name: "시스템화", desc: "레벨당 고정 운영시간 -5%, 자동화 XP +10%" },
    { key: "cfo", icon: "💰", name: "재무감각", desc: "레벨당 빠른정산 수수료 -0.3%p, 마통 한도 +50만" },
  ];

  // 세분화된 12종 회사 업무 카드 (AP 소모 -> 실제 업무 + 캐릭터 XP + 스탯 숙련)
  const TASKS = [
    { id: "qa_sample",   dept: "품질·창고", icon: "📦", name: "박스 샘플 검수",    ap: 4,  cat: "qa",   xp: 22, station: "warehouse", bubble: "샘플 검수!", desc: "미검수 재고 기본 점검 (QA +4h)" },
    { id: "qa_deep",     dept: "품질·창고", icon: "🔬", name: "로트 전수 검수",    ap: 10, cat: "qa",   xp: 52, station: "warehouse", bubble: "전수 검수!", desc: "대량 미검수 재고 불량 차단 (QA +10h)" },
    { id: "cs_review",   dept: "CS·고객",  icon: "💌", name: "리뷰 정성 답글",    ap: 3,  cat: "cs",   xp: 18, station: "cs",        bubble: "리뷰 답글!", desc: "평점 방어 및 잔여 백로그 정리 (CS +3h)" },
    { id: "cs_fire",     dept: "CS·고객",  icon: "📞", name: "클레임 해피콜",     ap: 7,  cat: "cs",   xp: 38, station: "cs",        bubble: "클레임 진화!", desc: "폭증한 CS 백로그 긴급 해소 (CS +7h)" },
    { id: "mkt_reels",   dept: "스튜디오", icon: "🎬", name: "릴스·쇼츠 촬영",    ap: 5,  cat: "mkt",  xp: 28, station: "studio",    bubble: "릴스 촬영!", desc: "짧은 영상으로 인지도 빠르게 상승 (MKT +5h)" },
    { id: "mkt_detail",  dept: "스튜디오", icon: "🖼️", name: "상세페이지 리뉴얼", ap: 8,  cat: "mkt",  xp: 45, station: "studio",    bubble: "상페 개선!", desc: "전환율·브랜드 신뢰 집중 강화 (MKT +8h)" },
    { id: "mkt_seed",    dept: "스튜디오", icon: "🎁", name: "체험단 바이럴 시딩",ap: 12, cat: "mkt",  xp: 68, station: "studio",    bubble: "체험단 발송!", desc: "인플루언서 시딩으로 대형 유입 (MKT +12h)" },
    { id: "b2b_mail",    dept: "B2B 영업", icon: "📧", name: "입점 제안서 발송",  ap: 4,  cat: "b2b",  xp: 24, station: "b2b",       bubble: "제안서 발송!", desc: "편집샵 MD 파이프라인 축적 (B2B +4h)" },
    { id: "b2b_sample",  dept: "B2B 영업", icon: "🚚", name: "바이어 샘플·콜드콜",ap: 8,  cat: "b2b",  xp: 48, station: "b2b",       bubble: "바이어 콜!", desc: "대형 법인 납품 계약 성사 가속 (B2B +8h)" },
    { id: "b2b_visit",   dept: "B2B 영업", icon: "👔", name: "유통 MD 미팅 출장", ap: 12, cat: "b2b",  xp: 72, station: "b2b",       bubble: "MD 미팅!", desc: "계약 체결 확률 집중 부스트 (B2B +12h)" },
    { id: "auto_excel",  dept: "시스템실", icon: "📊", name: "송장 엑셀 자동화",  ap: 5,  cat: "auto", xp: 30, station: "desk",      bubble: "매크로 코딩!", desc: "주간 고정 운영시간 영구 절감 누적 (SYS +5h)" },
    { id: "auto_bot",    dept: "시스템실", icon: "🤖", name: "CS 챗봇·발주 봇",   ap: 10, cat: "auto", xp: 60, station: "desk",      bubble: "자동화 구축!", desc: "자동화 레벨업 및 야근 해방 (SYS +10h)" },
  ];

  // 채용 가능한 팀원 로스터
  const STAFF_ROSTER = [
    { id: "cs_parttime",  name: "지수", role: "CS 전담 알바",  icon: "🎧", salary: 260_000, hireFee: 100_000, bonus: { qa: 0, cs: 10, mkt: 0, b2b: 0 }, desc: "매주 CS +10h 자동 처리 · 대표 강제 CS 잠금 해방" },
    { id: "qa_inspector", name: "철수", role: "품질 검수원",   icon: "🔍", salary: 300_000, hireFee: 150_000, bonus: { qa: 10, cs: 0, mkt: 0, b2b: 0 }, desc: "매주 QA +10h 자동 검수 · 불량 폭증·반품 차단" },
    { id: "marketer",     name: "유진", role: "콘텐츠 마케터", icon: "🎬", salary: 360_000, hireFee: 200_000, bonus: { qa: 0, cs: 0, mkt: 10, b2b: 3 }, desc: "매주 마케팅 +10h · B2B +3h · 매출 성장 가속" },
  ];

  // 8대 메인 스토리 퀘스트 (경영 전체 흐름을 RPG 퀘스트로 녹여냄)
  const MAIN_QUESTS = [
    { id: "q1_po",       title: "Q1. 첫 OEM 생산 발주",      desc: "화성 공장 또는 김포 급행 공장에 첫 발주 넣기", target: 1,     xp: 120, cash: 500_000,   statBonus: null,  metric: (s) => s.statsLog.poCount },
    { id: "q2_sell100",  title: "Q2. 첫 100개 완판 돌파!",   desc: "누적 판매량 100개 달성하기",                 target: 100,   xp: 180, cash: 0,         statBonus: "mkt", metric: (s) => s.statsLog.soldTotal },
    { id: "q3_qa80",     title: "Q3. 품질은 브랜드의 생명",   desc: "누적 QA 검수 80개 완료하기",                 target: 80,    xp: 200, cash: 0,         statBonus: "qa",  metric: (s) => s.statsLog.qaInspectedTotal },
    { id: "q4_hire",     title: "Q4. 첫 팀원 영입!",         desc: "지수·철수·유진 중 첫 팀원 1명 채용하기",      target: 1,     xp: 260, cash: 400_000,   statBonus: null,  metric: (s) => s.hiredStaff.length },
    { id: "q5_b2b",      title: "Q5. 대형 편집샵 B2B 입점",   desc: "박 과장(유통 MD)과 B2B 납품 계약 1건 성사",   target: 1,     xp: 360, cash: 1_000_000, statBonus: "b2b", metric: (s) => s.b2bContracts.length },
    { id: "q6_vat26",    title: "Q6. W26 반기 부가세 생존전", desc: "26주차 반기 부가세 납부 후 흑자 생존하기",    target: 26,    xp: 450, cash: 0,         statBonus: "cfo", metric: (s) => s.week },
    { id: "q7_rev80m",   title: "Q7. 누적 순매출 8,000만",    desc: "강소 브랜드 스케일업 (누적 순매출 8천만)",    target: 80_000_000, xp: 600, cash: 1_500_000, statBonus: "sys", metric: (s) => s.pnl.revenueNet },
    { id: "q8_survive52",title: "Q8. 52주 1인 기업 완주!",    desc: "1년(52주) 생존 및 최종 CEO 등급 판정",       target: 52,    xp: 900, cash: 0,         statBonus: null,  metric: (s) => s.week },
  ];

  // 52주 현실 계절성 곡선 (v1.1/v1.2 계승)
  const SEASONALITY = [
    0.92, 0.94, 1.02, 1.32, 1.50, 1.62, 1.70, 1.70, 1.65, 1.55, 1.45, 1.32, 1.18,
    1.05, 0.92, 0.80, 0.72, 0.68, 0.66, 0.66, 0.68, 0.72, 0.76, 0.80, 0.85, 0.90,
    0.95, 1.00, 1.06, 1.12, 1.16, 1.20, 1.22, 1.20, 1.16, 1.12, 1.08, 1.02, 0.98,
    0.94, 0.90, 0.88, 0.86, 0.86, 0.90, 0.98, 1.42, 1.58, 1.58, 0.75, 0.68, 0.62,
  ];

  // 포켓몬 배틀 스타일 4대 위기 보스전 정의
  const CRISES = {
    factory_delay: {
      id: "factory_delay",
      bossId: "factory",
      bossName: "김 공장장 (화성 OEM)",
      title: "⚡ 화성 공장 생산 라인 지연!",
      intro: "\"사장님 큰일났수다! 부품이 2주 밀렸어요. 입고가 늦어지는데 어쩌실래요?\"",
      choices: [
        { id: "wait",  label: "지연 수용 (비용 0원)", desc: "입고 +2주, 잔금 지급도 +2주 연기", cashDelta: 0, ratingDelta: 0, apPenalty: 0 },
        { id: "split", label: "절반 긴급 분할 선적", desc: "현금 -120만 · 절반 정시 입고, 절반 +3주", cashDelta: -1_200_000, ratingDelta: 0.02, apPenalty: 0 },
        { id: "air",   label: "전량 긴급 특송 복구", desc: "현금 -160만 · 원래 납기 완벽 사수!", cashDelta: -1_600_000, ratingDelta: 0.04, apPenalty: 0 },
      ],
    },
    copycat_entry: {
      id: "copycat_entry",
      bossId: "copycat",
      bossName: "야생의 카피캣 셀러",
      title: "⚔️ 저가 카피캣 라이벌 출현!",
      intro: "\"흐흐, 잘 팔리는 미니 후드네? 내가 15% 싸게 똑같이 찍어서 다 뺏어가주지!\" (기본 수요 -25% 압박)",
      choices: [
        { id: "match", label: "가격 -5% 맞대응", desc: "판매가 -5% 인하로 수요 하락 일부 방어", cashDelta: 0, ratingDelta: 0, apPenalty: 0 },
        { id: "ip",    label: "디자인권 침해 신고", desc: "현금 -60만 · AP -6h · 45% 확률로 카피캣 즉각 퇴출!", cashDelta: -600_000, ratingDelta: 0.05, apPenalty: 6 },
        { id: "diff",  label: "프리미엄 패키지 리뉴얼", desc: "현금 -120만 · 12주간 브랜드 매력·수요 회복", cashDelta: -1_200_000, ratingDelta: 0.08, apPenalty: 0 },
        { id: "hold",  label: "정가 고수하며 관망", desc: "비용 0원 · 마진 유지 (단기 수요 감소 감수)", cashDelta: 0, ratingDelta: 0, apPenalty: 0 },
      ],
    },
    defect_surge: {
      id: "defect_surge",
      bossId: "customer",
      bossName: "분노한 클레임 고객단",
      title: "🔥 불량률 폭증 · 리뷰 테러 위기!",
      intro: "\"필터 모터에서 소음 나요! 환불해 주세요!\" (CS 티켓 +55건 폭증, 정산 3주 보류 위험)",
      choices: [
        { id: "replace", label: "불량 고객 신속 1:1 교환", desc: "현금 -45만 · AP -6h · 평점 -0.06으로 선방", cashDelta: -450_000, ratingDelta: -0.06, apPenalty: 6 },
        { id: "recall",  label: "통 큰 전량 리콜·사과문", desc: "현금 -130만 · AP -10h · 평점 오히려 +0.12 상승!", cashDelta: -1_300_000, ratingDelta: 0.12, apPenalty: 10 },
        { id: "ignore",  label: "안내문만 띄우고 버티기", desc: "비용 0원 · 평점 -0.35 급락 & 추가 CS 폭증", cashDelta: 0, ratingDelta: -0.35, apPenalty: 0 },
      ],
    },
    settlement_hold: {
      id: "settlement_hold",
      bossId: "taxman",
      bossName: "플랫폼 정산 심사팀",
      title: "🧊 플랫폼 정산 보류 경보!",
      intro: "\"최근 품절·CS 급증이 감지되어 정산 심사에 들어갑니다. 소명하지 않으면 정산이 4주 보류됩니다!\"",
      choices: [
        { id: "audit",  label: "긴급 소명 서류 제출", desc: "현금 -25만 · AP -5h · 정산 보류 1주로 단축", cashDelta: -250_000, ratingDelta: 0.02, apPenalty: 5 },
        { id: "accept", label: "4주 정산 보류 수용", desc: "비용 0원 · 향후 미수금 4주 지연 (빠른정산 활용 권장)", cashDelta: 0, ratingDelta: -0.04, apPenalty: 0 },
      ],
    },
  };

  function krw(v) { return Math.round(v); }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  // 결정론적 시드 난수 (Mulberry32)
  function rngNext(state) {
    let t = (state.rngState += 0x6D2B79F5);
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }

  function xpRequiredForLevel(lv) {
    return 100 + (lv - 1) * 75;
  }

  function getJobClass(level) {
    let cur = JOB_CLASSES[0];
    for (const jc of JOB_CLASSES) {
      if (level >= jc.minLv) cur = jc;
    }
    return cur;
  }

  function getSeasonInfo(week) {
    const idx = clamp(week - 1, 0, SEASONALITY.length - 1);
    const mult = SEASONALITY[idx];
    let label = "평수기";
    if (mult >= 1.40) label = "극성수기";
    else if (mult >= 1.10) label = "성수기";
    else if (mult < 0.80) label = "비수기";
    return { mult, label };
  }

  function getEffectiveOverdraftLimit(state) {
    const diff = DIFFICULTIES[state.diffId];
    if (diff.bankruptcyThreshold >= 0) return 0; // 하드코어 무차입 유지
    return Math.abs(diff.bankruptcyThreshold) + state.hero.stats.cfo * 500_000;
  }

  function getBankruptcyThreshold(state) {
    const lim = getEffectiveOverdraftLimit(state);
    return lim > 0 ? -lim : 0;
  }

  function getFactoringFeeRate(state) {
    const diff = DIFFICULTIES[state.diffId];
    return Math.max(0.015, diff.factoringFeeBase - state.hero.stats.cfo * 0.003);
  }

  function getSuppliers(state) {
    const diff = DIFFICULTIES[state.diffId];
    const list = [
      { id: "factory_a", name: "화성 메인 OEM", unitCost: 22_000, moq: diff.mainMoq, lead: 3, defect: 0.028 },
    ];
    if (diff.dualFactory) {
      list.push({ id: "factory_fast", name: "김포 소량 급행", unitCost: diff.fastCost, moq: diff.fastMoq, lead: 2, defect: 0.018 });
    }
    return list;
  }

  function getStaffBonuses(state) {
    const out = { qa: 0, cs: 0, mkt: 0, b2b: 0, payroll: 0 };
    for (const sid of state.hiredStaff) {
      const r = STAFF_ROSTER.find((x) => x.id === sid);
      if (!r) continue;
      out.qa += r.bonus.qa;
      out.cs += r.bonus.cs;
      out.mkt += r.bonus.mkt;
      out.b2b += r.bonus.b2b;
      out.payroll += r.salary;
    }
    return out;
  }

  function getReceivablesTotal(state) {
    return state.schedule
      .filter((f) => f.amount > 0 && (f.type === "B2C_IN" || f.type === "B2B_IN"))
      .reduce((acc, f) => acc + f.amount, 0);
  }

  function getMaxFactorable(state) {
    const diff = DIFFICULTIES[state.diffId];
    if (!diff.factoringEnabled) return 0;
    return krw(getReceivablesTotal(state) * 0.8);
  }

  function getVatPayable(state) {
    return Math.max(0, Math.floor((state.vat.output - state.vat.input) / 10) * 10);
  }

  function computeNetWorth(state) {
    const invVal = (state.stockInsp + state.stockUninsp) * 22_000;
    const rec = getReceivablesTotal(state);
    const prepay = state.openPos.reduce((a, p) => a + p.deposit, 0);
    const vatLiab = getVatPayable(state);
    return state.cash + invVal + rec + prepay - vatLiab;
  }

  function computeApBudget(state) {
    const job = getJobClass(state.hero.level);
    const staff = getStaffBonuses(state);
    const totalAp = Math.max(10, 50 + job.bonusAp - state.nextWeekApPenalty);
    const autoSave = Math.min(0.55, state.automationLevel * 0.12 + state.hero.stats.sys * 0.05);
    const fixedOps = Math.round(5 * (1 - autoSave));
    const csReq = Math.max(0, state.csBacklog * 0.35 * (1 - autoSave) - staff.cs);
    const forcedCs = Math.min(28, Math.ceil(csReq));
    const freeAp = Math.max(0, totalAp - fixedOps - forcedCs);
    return { totalAp, fixedOps, forcedCs, freeAp, autoSave, staff };
  }

  function pickWeeklySideQuests(state) {
    const pool = [
      { id: "sq_no_stockout", title: "품절 제로 방어", desc: "이번 주 품절 0개 유지", xp: 65, cash: 150_000, check: (r) => r.b2cSold > 0 && r.b2cLost === 0 },
      { id: "sq_rating_hi",   title: "별점 장인 유지", desc: "종료 평점 4.32 이상 유지", xp: 60, cash: 100_000, check: (r, s) => s.rating >= 4.32 },
      { id: "sq_qa_run",      title: "꼼꼼한 검수 루틴", desc: "이번 주 QA 업무 4h 이상 수행", xp: 55, cash: 0, check: (r) => r.qaHours >= 4 },
      { id: "sq_mkt_push",    title: "브랜드 홍보 데이", desc: "마케팅 업무 5h 이상 수행", xp: 60, cash: 0, check: (r) => r.mktHours >= 5 },
      { id: "sq_auto_up",     title: "야근 탈출 연구", desc: "시스템 자동화 5h 이상 투자", xp: 65, cash: 0, check: (r) => r.autoHours >= 5 },
      { id: "sq_profit_pos",  title: "주간 흑자 달성", desc: "이번 주 영업이익 흑자 내기", xp: 75, cash: 200_000, check: (r) => r.opProfitWeek > 0 },
    ];
    const i1 = (state.week * 3 + state.seed) % pool.length;
    const i2 = (i1 + 2) % pool.length;
    return [pool[i1].id, pool[i2].id];
  }

  function getSideQuestById(id) {
    const all = [
      { id: "sq_no_stockout", title: "품절 제로 방어", desc: "이번 주 품절 0개 유지", xp: 65, cash: 150_000 },
      { id: "sq_rating_hi",   title: "별점 장인 유지", desc: "종료 평점 4.32 이상 유지", xp: 60, cash: 100_000 },
      { id: "sq_qa_run",      title: "꼼꼼한 검수 루틴", desc: "이번 주 QA 업무 4h 이상 수행", xp: 55, cash: 0 },
      { id: "sq_mkt_push",    title: "브랜드 홍보 데이", desc: "마케팅 업무 5h 이상 수행", xp: 60, cash: 0 },
      { id: "sq_auto_up",     title: "야근 탈출 연구", desc: "시스템 자동화 5h 이상 투자", xp: 65, cash: 0 },
      { id: "sq_profit_pos",  title: "주간 흑자 달성", desc: "이번 주 영업이익 흑자 내기", xp: 75, cash: 200_000 },
    ];
    return all.find((q) => q.id === id) || all[0];
  }

  function checkSideQuestPass(id, rep, state) {
    if (id === "sq_no_stockout") return rep.b2cSold > 0 && rep.b2cLost === 0;
    if (id === "sq_rating_hi") return state.rating >= 4.32;
    if (id === "sq_qa_run") return rep.qaHours >= 4;
    if (id === "sq_mkt_push") return rep.mktHours >= 5;
    if (id === "sq_auto_up") return rep.autoHours >= 5;
    if (id === "sq_profit_pos") return rep.opProfitWeek > 0;
    return false;
  }

  function createNewGame({ heroName = "김대표", brandName = "스마트후드랩", diffId = "starter", seed = null } = {}) {
    const diff = DIFFICULTIES[diffId] || DIFFICULTIES.starter;
    const s = seed || Math.floor(1000 + Math.random() * 90000);
    const state = {
      version: 1,
      seed: s,
      rngState: s * 97 + 13,
      diffId: diff.id,
      week: 0,
      horizon: 52,
      status: "RUNNING", // RUNNING | BANKRUPT | COMPLETED
      bankruptReason: null,
      hero: {
        name: heroName.trim() || "김대표",
        brand: brandName.trim() || "스마트후드랩",
        level: 1,
        xp: 0,
        statPoints: 2, // 시작 보너스 스탯 2포인트로 바로 나만의 빌드 체험!
        stats: { qa: 1, mkt: 1, b2b: 1, sys: 1, cfo: 1 },
      },
      cash: diff.initialCash,
      price: 59_000,
      stockInsp: Math.max(0, diff.initialStock - diff.initialUninsp),
      stockUninsp: diff.initialUninsp,
      rating: 4.35,
      reviews: diff.initialStock > 0 ? 12 : 0,
      awareness: diff.initialStock > 0 ? 0.12 : 0.0,
      adstock: 0,
      csBacklog: 0,
      automationHours: 0,
      automationLevel: 0,
      b2bPipeline: 0,
      b2bContracts: [], // { id, startWeek, endWeek, qtyPerWeek, unitPriceNet, status }
      openPos: [],      // { id, supplierId, supplierName, qty, unitCost, deposit, balance, arrivalWeek }
      schedule: [],     // { id, dueWeek, amount, type, memo }
      hiredStaff: [],
      vat: { output: 0, input: 0, paidTotal: 0 },
      pnl: { revenueNet: 0, cogs: 0, fees: 0, shipping: 0, returnsLoss: 0, ads: 0, fixed: 0, financing: 0, eventNet: 0 },
      modifiers: { copycatWeeks: 0, diffBoostWeeks: 0, defectSurgeWeeks: 0 },
      pendingCrisis: null,
      firedCrises: {},
      nextWeekApPenalty: 0,
      completedQuests: [],
      weeklySideQuests: [],
      statsLog: { poCount: 0, soldTotal: 0, soldB2c: 0, soldB2b: 0, qaInspectedTotal: 0, factoringUsed: 0, stockoutWeeks: 0 },
      history: [],
      ledgerLog: [],
      snapshots: [],
    };
    state.weeklySideQuests = pickWeeklySideQuests(state);
    pushSnapshot(state);
    return state;
  }

  function cloneState(st) {
    return JSON.parse(JSON.stringify(st));
  }

  function pushSnapshot(state) {
    // 리플레이 타임머신용 경량 스냅샷(스냅샷 내부에 snapshots 중첩 제외)
    const snap = cloneState({ ...state, snapshots: [] });
    state.snapshots = state.snapshots.filter((x) => x.week < state.week);
    state.snapshots.push(snap);
  }

  function rewindToWeek(state, targetWeek) {
    const found = state.snapshots.find((s) => s.week === targetWeek);
    if (!found) return null;
    const restored = cloneState(found);
    restored.snapshots = state.snapshots.filter((s) => s.week <= targetWeek).map((s) => cloneState(s));
    return restored;
  }

  function getOperatingProfit(state) {
    const p = state.pnl;
    return p.revenueNet + p.eventNet - p.cogs - p.fees - p.shipping - p.returnsLoss - p.ads - p.fixed - p.financing;
  }

  // 향후 6주 현금흐름 예측 (초안 발주/빠른정산/광고/채용 반영)
  function forecastSixWeeks(state, draft = null) {
    const diff = DIFFICULTIES[state.diffId];
    const staff = getStaffBonuses(state);
    const autoSub = state.automationLevel >= 2 ? 33_000 : 0;
    let extraPayroll = 0;
    let draftDep = 0;
    let draftBal = 0;
    let draftBalWeek = null;
    let draftAd = 0;
    let draftHireFee = 0;
    let facGross = 0;
    let facNet = 0;

    if (draft) {
      if (draft.poQty > 0) {
        const sup = getSuppliers(state).find((s) => s.id === draft.supplierId) || getSuppliers(state)[0];
        const gross = krw(sup.unitCost * draft.poQty * 1.1);
        draftDep = krw(gross * 0.5);
        draftBal = gross - draftDep;
        draftBalWeek = state.week + 1 + sup.lead;
      }
      const stockAfter = state.stockInsp + state.stockUninsp +
        state.openPos.filter((p) => p.arrivalWeek === state.week + 1).reduce((a, p) => a + p.qty, 0);
      draftAd = stockAfter > 0 ? Math.max(0, draft.adBudget || 0) : 0;
      for (const hid of draft.hireIds || []) {
        const r = STAFF_ROSTER.find((x) => x.id === hid);
        if (r && !state.hiredStaff.includes(hid)) {
          draftHireFee += r.hireFee;
          extraPayroll += r.salary;
        }
      }
      for (const fid of draft.fireIds || []) {
        const r = STAFF_ROSTER.find((x) => x.id === fid);
        if (r && state.hiredStaff.includes(fid)) {
          extraPayroll -= r.salary;
        }
      }
      if (draft.factoringAmount > 0 && diff.factoringEnabled) {
        facGross = Math.min(draft.factoringAmount, getMaxFactorable(state));
        facNet = facGross - krw(facGross * getFactoringFeeRate(state));
      }
    }

    // 팩토링 시 미래 미수금에서 먼저 차감되는 시뮬레이션 복사본
    const simSched = state.schedule.map((f) => ({ ...f }));
    let facRem = facGross;
    for (const f of simSched) {
      if (facRem > 0 && f.amount > 0 && (f.type === "B2C_IN" || f.type === "B2B_IN")) {
        const take = Math.min(f.amount, facRem);
        f.amount -= take;
        facRem -= take;
      }
    }

    const weeklyFixed = diff.fixedWeeklyGross + autoSub + staff.payroll;
    const accruedVat = getVatPayable(state);
    let vatDone = false;
    let running = state.cash;
    const threshold = getBankruptcyThreshold(state);
    const out = [];

    for (let i = 1; i <= 6; i++) {
      const w = state.week + i;
      if (w > state.horizon) break;
      const schedIn = simSched.filter((f) => f.dueWeek === w && f.amount > 0).reduce((a, f) => a + f.amount, 0);
      const schedOut = simSched.filter((f) => f.dueWeek === w && f.amount < 0).reduce((a, f) => a + (-f.amount), 0);
      const fixedW = i === 1 ? weeklyFixed : Math.max(0, weeklyFixed + extraPayroll);
      let vatW = 0;
      if (!vatDone && (w === 26 || w === 52) && accruedVat > 0) {
        vatW = accruedVat;
        vatDone = true;
      }
      let extraIn = i === 1 ? facNet : 0;
      let extraOut = (i === 1 ? draftDep + draftAd + draftHireFee : 0) + (draftBalWeek === w ? draftBal : 0);
      running = running + schedIn + extraIn - schedOut - fixedW - vatW - extraOut;
      out.push({ week: w, inflows: schedIn + extraIn, outflows: schedOut + fixedW + vatW + extraOut, endingCash: running, isCliff: running < threshold });
    }
    return out;
  }

  // 초안 의사결정 실시간 CFO 예상 지표
  function previewDraft(state, draft) {
    const nextWeek = state.week + 1;
    const seas = getSeasonInfo(nextWeek);
    const ap = computeApBudget(state);
    const taskTotals = { qa: 0, cs: 0, mkt: 0, b2b: 0, auto: 0, apUsed: 0, xpEst: 0 };
    for (const tid of draft.taskIds || []) {
      const t = TASKS.find((x) => x.id === tid);
      if (t) {
        taskTotals[t.cat] += t.ap;
        taskTotals.apUsed += t.ap;
        taskTotals.xpEst += t.xp;
      }
    }

    const arriving = state.openPos.filter((p) => p.arrivalWeek === nextWeek).reduce((a, p) => a + p.qty, 0);
    const stockAfter = state.stockInsp + state.stockUninsp + arriving;
    const uninspAfter = state.stockUninsp + arriving;

    const promoPct = draft.promoPct || 0;
    const effPrice = Math.max(39_000, krw((draft.price || state.price) * (1 - promoPct / 100)));
    const adBudget = stockAfter > 0 ? Math.max(0, draft.adBudget || 0) : 0;

    const mktBoost = 1 + state.hero.stats.mkt * 0.09;
    const adstockSim = adBudget * 0.91 + 0.38 * state.adstock;
    const adUnits = 52 * (1 - Math.exp(-adstockSim / 480_000)) * mktBoost;
    const priceMult = Math.pow(effPrice / 59_000, -1.2);
    const promoMult = 1 + (promoPct / 10) * 0.2;
    const copyMult = state.modifiers.copycatWeeks > 0 ? 0.76 : 1.0;
    const diffMult = state.modifiers.diffBoostWeeks > 0 ? 1.15 : 1.0;
    const ratingMult = Math.exp(0.75 * (state.rating - 4.3));

    const expB2cDemand = Math.max(
      0,
      Math.round((28 + 28 * state.awareness + adUnits) * priceMult * promoMult * copyMult * diffMult * ratingMult * seas.mult)
    );
    const activeB2bQty = state.b2bContracts
      .filter((c) => c.status === "ACTIVE" && nextWeek >= c.startWeek && nextWeek <= c.endWeek)
      .reduce((a, c) => a + c.qtyPerWeek, 0);
    const expB2bShip = Math.min(stockAfter, activeB2bQty);
    const expB2cSold = Math.min(Math.max(0, stockAfter - expB2bShip), expB2cDemand);
    const expLost = Math.max(0, expB2cDemand - expB2cSold);

    const qaEff = 1 + state.hero.stats.qa * 0.12;
    const qaCap = Math.round(((taskTotals.qa + ap.staff.qa) / 0.16) * qaEff);
    const qaInspectEst = Math.min(uninspAfter, qaCap);

    const totalDemand = expB2cDemand + activeB2bQty;
    const weeksOfSupply = totalDemand > 0 ? stockAfter / totalDemand : null;
    const forecast = forecastSixWeeks(state, draft);
    const cliffWeek = forecast.find((f) => f.isCliff)?.week || null;

    return {
      effPrice,
      adBudget,
      stockAfter,
      uninspAfter,
      expB2cDemand,
      expB2cSold,
      expB2bShip,
      expLost,
      qaInspectEst,
      weeksOfSupply,
      taskTotals,
      forecast,
      cliffWeek,
      apOver: taskTotals.apUsed > ap.freeAp,
    };
  }

  function addLedger(state, week, type, amount, memo) {
    if (amount === 0) return;
    state.cash += amount;
    state.ledgerLog.unshift({ week, type, amount, cashAfter: state.cash, memo });
    if (state.ledgerLog.length > 80) state.ledgerLog.length = 80;
  }

  function grantXp(state, amount) {
    const leveled = [];
    state.hero.xp += Math.max(0, Math.round(amount));
    while (state.hero.xp >= xpRequiredForLevel(state.hero.level)) {
      const oldJob = getJobClass(state.hero.level);
      state.hero.xp -= xpRequiredForLevel(state.hero.level);
      state.hero.level += 1;
      state.hero.statPoints += 2;
      const newJob = getJobClass(state.hero.level);
      leveled.push({
        newLevel: state.hero.level,
        promoted: newJob.tier > oldJob.tier ? newJob : null,
      });
    }
    return leveled;
  }

  function allocateStat(state, statKey) {
    if (state.hero.statPoints <= 0) return false;
    if (!(statKey in state.hero.stats)) return false;
    state.hero.stats[statKey] += 1;
    state.hero.statPoints -= 1;
    return true;
  }

  // 위기 배틀 선택지 해결
  function resolveCrisisChoice(state, choiceId) {
    if (!state.pendingCrisis) return null;
    const crisis = CRISES[state.pendingCrisis];
    if (!crisis) {
      state.pendingCrisis = null;
      return null;
    }
    const ch = crisis.choices.find((c) => c.id === choiceId) || crisis.choices[0];
    const threshold = getBankruptcyThreshold(state);
    const msgs = [];

    if (ch.cashDelta !== 0) {
      addLedger(state, state.week, "CRISIS", ch.cashDelta, `${crisis.title} (${ch.label})`);
      state.pnl.eventNet += ch.cashDelta;
    }
    if (ch.ratingDelta !== 0) {
      state.rating = clamp(state.rating + ch.ratingDelta, 1.0, 5.0);
    }
    if (ch.apPenalty > 0) {
      state.nextWeekApPenalty += ch.apPenalty;
    }

    if (crisis.id === "factory_delay") {
      const po = state.openPos[0];
      if (po) {
        if (ch.id === "wait") {
          po.arrivalWeek += 2;
          const bf = state.schedule.find((f) => f.refId === po.id && f.type === "PO_BAL");
          if (bf) bf.dueWeek += 2;
          msgs.push(`입고와 잔금 납부가 W${po.arrivalWeek}로 2주 순연되었습니다.`);
        } else if (ch.id === "split") {
          const half = Math.floor(po.qty / 2);
          const halfDep = krw(po.deposit / 2);
          const halfBal = krw(po.balance / 2);
          po.qty -= half;
          po.deposit -= halfDep;
          po.balance -= halfBal;
          const newPo = { ...po, id: po.id + "-B", qty: half, deposit: halfDep, balance: halfBal, arrivalWeek: po.arrivalWeek + 3 };
          state.openPos.push(newPo);
          const bf = state.schedule.find((f) => f.refId === po.id && f.type === "PO_BAL");
          if (bf) bf.amount += halfBal;
          state.schedule.push({ id: "cf-sp-" + state.week, dueWeek: newPo.arrivalWeek, amount: -halfBal, type: "PO_BAL", refId: newPo.id, memo: "분할선적 잔금" });
          msgs.push(`절반은 정시 입고, 나머지 ${half}개는 W${newPo.arrivalWeek} 입고됩니다.`);
        } else {
          msgs.push("긴급 특송으로 원래 납기를 사수했습니다!");
        }
      }
    } else if (crisis.id === "copycat_entry") {
      if (ch.id === "match") {
        state.price = Math.max(39_000, Math.round((state.price * 0.95) / 500) * 500);
        state.modifiers.copycatWeeks = 10;
        msgs.push(`판매가를 ${state.price.toLocaleString()}원으로 인하해 맞대응했습니다.`);
      } else if (ch.id === "ip") {
        if (rngNext(state) < 0.45) {
          state.modifiers.copycatWeeks = 0;
          msgs.push("대성공! 디자인권 침해 신고가 인용되어 카피캣이 즉시 퇴출됐습니다! (+120 XP)");
          grantXp(state, 120);
        } else {
          state.modifiers.copycatWeeks = 10;
          msgs.push("신고가 기각되어 카피캣이 10주간 시장에 남습니다.");
        }
      } else if (ch.id === "diff") {
        state.modifiers.copycatWeeks = 6;
        state.modifiers.diffBoostWeeks = 12;
        msgs.push("프리미엄 리뉴얼 완료! 고객 충성도와 수요가 올라갑니다.");
      } else {
        state.modifiers.copycatWeeks = 12;
        msgs.push("정가를 지키며 관망합니다.");
      }
    } else if (crisis.id === "defect_surge") {
      if (ch.id === "recall") {
        state.stockUninsp = Math.floor(state.stockUninsp * 0.5);
        state.modifiers.defectSurgeWeeks = 0;
        msgs.push("과감한 리콜로 고객 신뢰가 오히려 급상승했습니다!");
      } else if (ch.id === "replace") {
        state.csBacklog += 16;
        state.modifiers.defectSurgeWeeks = 2;
        msgs.push("불량 고객 교환을 진행해 큰 불을 껐습니다.");
      } else {
        state.csBacklog += 42;
        state.modifiers.defectSurgeWeeks = 4;
        msgs.push("클레임이 폭주해 CS 백로그가 급증했습니다!");
      }
    } else if (crisis.id === "settlement_hold") {
      const shift = ch.id === "audit" ? 1 : 4;
      for (const f of state.schedule) {
        if (f.type === "B2C_IN" && f.amount > 0 && f.dueWeek <= state.week + 4) {
          f.dueWeek += shift;
        }
      }
      msgs.push(`정산 예정 미수금이 ${shift}주 보류되었습니다.`);
    }

    const xpEarned = grantXp(state, 55);
    state.pendingCrisis = null;

    if (state.cash < threshold) {
      state.status = "BANKRUPT";
      state.bankruptReason = { week: state.week, cause: `${crisis.title} 대응 중 현금 고갈`, cashAfter: state.cash, opProfit: getOperatingProfit(state), receivables: getReceivablesTotal(state) };
    }
    saveGame(state);
    return { crisis, choice: ch, msgs, leveled: xpEarned };
  }

  // 1주 실행 핵심 파이프라인
  function runWeek(state, draft) {
    if (state.status !== "RUNNING") return null;
    const diff = DIFFICULTIES[state.diffId];
    const week = state.week + 1;
    state.week = week;
    const cashStart = state.cash;
    const opStart = getOperatingProfit(state);
    const notes = [];
    const questsCleared = [];

    // 1. 모디파이어 감소
    if (state.modifiers.copycatWeeks > 0) state.modifiers.copycatWeeks -= 1;
    if (state.modifiers.diffBoostWeeks > 0) state.modifiers.diffBoostWeeks -= 1;
    if (state.modifiers.defectSurgeWeeks > 0) state.modifiers.defectSurgeWeeks -= 1;

    // 2. 만기 입금 정산 (S2)
    let inflowTotal = 0;
    const remSched = [];
    for (const f of state.schedule) {
      if (f.dueWeek <= week && f.amount > 0) {
        addLedger(state, week, f.type, f.amount, f.memo);
        inflowTotal += f.amount;
      } else {
        remSched.push(f);
      }
    }
    state.schedule = remSched;

    // 2b. 미수금 빠른정산(팩토링) — 강제 출금 직전 흑자 도산 방어!
    if (draft.factoringAmount > 0 && diff.factoringEnabled) {
      let want = Math.min(draft.factoringAmount, getMaxFactorable(state));
      let facGross = 0;
      const nextSched = [];
      for (const f of state.schedule) {
        if (want > 0 && f.amount > 0 && (f.type === "B2C_IN" || f.type === "B2B_IN")) {
          const take = Math.min(f.amount, want);
          f.amount -= take;
          want -= take;
          facGross += take;
          if (f.amount > 0) nextSched.push(f);
        } else {
          nextSched.push(f);
        }
      }
      state.schedule = nextSched;
      if (facGross > 0) {
        const fee = krw(facGross * getFactoringFeeRate(state));
        addLedger(state, week, "FACTORING_IN", facGross, "미수금 빠른정산 선입금");
        addLedger(state, week, "FINANCING_FEE", -fee, "빠른정산 수수료");
        state.pnl.financing += fee;
        state.statsLog.factoringUsed += 1;
        notes.push(`💳 빠른정산 +${(facGross - fee).toLocaleString()}원 즉시 확보 (수수료 ${fee.toLocaleString()}원)`);
      }
    }

    // 3. 강제 출금 (고정비 · 팀원 주급 · PO 잔금 · 반기 부가세 · 마통 이자)
    const staff = getStaffBonuses(state);
    const autoSub = state.automationLevel >= 2 ? 33_000 : 0;
    const fixedGross = diff.fixedWeeklyGross + autoSub;
    addLedger(state, week, "FIXED_COST", -fixedGross, "주간 3PL·SaaS·기장 고정비");
    state.pnl.fixed += krw(fixedGross / 1.09);
    state.vat.input += krw(fixedGross - fixedGross / 1.09);

    if (staff.payroll > 0) {
      addLedger(state, week, "STAFF_PAYROLL", -staff.payroll, `팀원 ${state.hiredStaff.length}명 주급`);
      state.pnl.fixed += staff.payroll;
    }

    const afterMand = [];
    let mandCause = "고정비·급여";
    for (const f of state.schedule) {
      if (f.dueWeek <= week && f.amount < 0) {
        addLedger(state, week, f.type, f.amount, f.memo);
        if (f.type === "PO_BAL") mandCause = "발주 잔금(PO 50%)";
      } else {
        afterMand.push(f);
      }
    }
    state.schedule = afterMand;

    if (week === 26 || week === 52) {
      const vatDue = getVatPayable(state);
      if (vatDue > 0) {
        addLedger(state, week, "VAT_PAY", -vatDue, `${week}주차 반기 부가세 일괄 납부`);
        state.vat.output = 0;
        state.vat.input = 0;
        state.vat.paidTotal += vatDue;
        mandCause = "반기 부가세 일괄 납부";
        notes.push(`🧾 반기 부가세 ${vatDue.toLocaleString()}원 납부 완료!`);
      }
    }

    if (state.cash < 0 && diff.overdraftWeeklyRate > 0) {
      const interest = krw((-state.cash) * diff.overdraftWeeklyRate);
      if (interest > 0) {
        addLedger(state, week, "OD_INTEREST", -interest, "긴급 마이너스 한도 주간 이자");
        state.pnl.financing += interest;
      }
    }

    // 파산 판정 B1
    const threshold = getBankruptcyThreshold(state);
    if (state.cash < threshold) {
      state.status = "BANKRUPT";
      state.bankruptReason = {
        week,
        cause: mandCause,
        cashAfter: state.cash,
        opProfit: getOperatingProfit(state),
        receivables: getReceivablesTotal(state),
      };
      pushSnapshot(state);
      saveGame(state);
      return { week, bankrupt: true, notes, questsCleared, leveled: [], opProfitWeek: getOperatingProfit(state) - opStart, cashDelta: state.cash - cashStart };
    }

    // 4. 도착 PO 입고
    const stayPos = [];
    for (const po of state.openPos) {
      if (po.arrivalWeek <= week) {
        state.stockUninsp += po.qty;
        notes.push(`🚚 ${po.supplierName} ${po.qty.toLocaleString()}개 창고 입고!`);
      } else {
        stayPos.push(po);
      }
    }
    state.openPos = stayPos;

    // 5. 팀원 채용 / 해고
    for (const fid of draft.fireIds || []) {
      const idx = state.hiredStaff.indexOf(fid);
      if (idx >= 0) {
        state.hiredStaff.splice(idx, 1);
        const r = STAFF_ROSTER.find((x) => x.id === fid);
        if (r) notes.push(`👋 ${r.name}(${r.role}) 계약을 종료했습니다.`);
      }
    }
    for (const hid of draft.hireIds || []) {
      const r = STAFF_ROSTER.find((x) => x.id === hid);
      if (r && !state.hiredStaff.includes(hid) && state.cash - r.hireFee >= threshold) {
        addLedger(state, week, "HIRE_FEE", -r.hireFee, `${r.name} 채용·온보딩`);
        state.pnl.fixed += r.hireFee;
        state.hiredStaff.push(hid);
        notes.push(`🎉 ${r.name}(${r.role}) 팀원 합류! 이제 오피스에서 함께 일합니다!`);
      }
    }

    // 6. 판매가 변경 & 신규 발주 (50% 선금 즉시 + 50% 입고 주 잔금)
    if (draft.price) state.price = clamp(Math.round(draft.price / 500) * 500, 39_000, 89_000);
    if (draft.poQty > 0) {
      const sup = getSuppliers(state).find((s) => s.id === draft.supplierId) || getSuppliers(state)[0];
      if (draft.poQty >= sup.moq) {
        const net = sup.unitCost * draft.poQty;
        const vat = krw(net * 0.1);
        const gross = net + vat;
        const dep = krw(gross * 0.5);
        const bal = gross - dep;
        if (state.cash - dep >= threshold) {
          addLedger(state, week, "PO_DEP", -dep, `${sup.name} ${draft.poQty}개 선금 50%`);
          state.vat.input += vat;
          const poId = `PO-${week}-${state.statsLog.poCount + 1}`;
          const arrW = week + sup.lead;
          state.openPos.push({ id: poId, supplierId: sup.id, supplierName: sup.name, qty: draft.poQty, unitCost: sup.unitCost, deposit: dep, balance: bal, arrivalWeek: arrW });
          state.schedule.push({ id: `cf-${poId}`, dueWeek: arrW, amount: -bal, type: "PO_BAL", refId: poId, memo: `${sup.name} 잔금 50%` });
          state.statsLog.poCount += 1;
          notes.push(`📦 ${sup.name} ${draft.poQty}개 발주 완료 (W${arrW} 입고)`);
        } else {
          notes.push(`⚠️ 선금 부족(${dep.toLocaleString()}원 필요)으로 ${sup.name} 발주가 보류되었습니다.`);
        }
      }
    }

    // 7. 광고비 집행 (재고 0이면 자동 중지)
    const stockNow = state.stockInsp + state.stockUninsp;
    let adActual = 0;
    if (draft.adBudget > 0 && stockNow > 0) {
      adActual = Math.min(draft.adBudget, Math.max(0, state.cash - threshold));
      if (adActual > 0) {
        addLedger(state, week, "AD_SPEND", -adActual, "주간 퍼포먼스 광고비");
        const adNet = krw(adActual / 1.1);
        state.pnl.ads += adNet;
        state.vat.input += adActual - adNet;
      }
    }

    // 8. 업무 카드 AP 집계 + 팀원 보너스 + QA 검수 + 자동화 + 마케팅 + B2B
    const apBudget = computeApBudget(state);
    state.nextWeekApPenalty = 0;
    const staffNow = getStaffBonuses(state);
    const hrs = { qa: 0, cs: apBudget.forcedCs, mkt: 0, b2b: 0, auto: 0 };
    let taskXp = 0;
    let usedAp = 0;
    for (const tid of draft.taskIds || []) {
      const t = TASKS.find((x) => x.id === tid);
      if (t && usedAp + t.ap <= apBudget.freeAp) {
        hrs[t.cat] += t.ap;
        usedAp += t.ap;
        taskXp += t.xp;
      }
    }

    // QA 검수 (대표 QA 스탯 + 철수 보너스 반영)
    const qaEff = 1 + state.hero.stats.qa * 0.12;
    const qaTotalH = hrs.qa + staffNow.qa;
    const qaCap = Math.round((qaTotalH / 0.16) * qaEff);
    const qaDone = Math.min(state.stockUninsp, qaCap);
    const qaScrapped = Math.min(qaDone, Math.round(qaDone * 0.02));
    state.stockUninsp -= qaDone;
    state.stockInsp += qaDone - qaScrapped;
    state.statsLog.qaInspectedTotal += qaDone;
    if (qaScrapped > 0) state.pnl.returnsLoss += qaScrapped * 11_000;

    // 자동화 누적
    const autoGain = hrs.auto * (1 + state.hero.stats.sys * 0.1);
    state.automationHours += autoGain;
    const newAutoLv = state.automationHours >= 100 ? 3 : state.automationHours >= 45 ? 2 : state.automationHours >= 15 ? 1 : 0;
    if (newAutoLv > state.automationLevel) {
      state.automationLevel = newAutoLv;
      notes.push(`🤖 업무 자동화 Lv.${newAutoLv} 달성! 주간 고정시간이 영구 절감됩니다.`);
    }

    // 마케팅 & 인지도
    const mktStatMult = 1 + state.hero.stats.mkt * 0.09;
    state.adstock = krw(adActual / 1.1) + 0.36 * state.adstock;
    const adUnits = 52 * (1 - Math.exp(-state.adstock / 480_000)) * mktStatMult;
    const mktGain = 0.017 * Math.pow(Math.max(0, hrs.mkt + staffNow.mkt), 0.7) * (1 + state.hero.stats.mkt * 0.1);
    state.awareness = clamp(state.awareness * 0.86 + mktGain, 0, 0.85);

    // B2B 파이프라인 & 신규 계약
    const b2bH = hrs.b2b + staffNow.b2b;
    state.b2bPipeline = state.b2bPipeline * 0.90 + b2bH * 0.9;
    const activeB2bList = state.b2bContracts.filter((c) => c.status === "ACTIVE" && week <= c.endWeek);
    if (activeB2bList.length === 0 && state.b2bPipeline >= 12 && week + 8 <= state.horizon) {
      const pWin = Math.min(0.45, 0.24 * (state.b2bPipeline / (state.b2bPipeline + 22)) * (1 + state.hero.stats.b2b * 0.1));
      if (rngNext(state) < pWin) {
        const qtyW = 32 + Math.floor(rngNext(state) * 26);
        const disc = Math.max(0.20, 0.30 - state.hero.stats.b2b * 0.01);
        const unitNet = krw((state.price / 1.1) * (1 - disc));
        const cid = `B2B-${state.b2bContracts.length + 1}`;
        state.b2bContracts.push({ id: cid, startWeek: week + 1, endWeek: week + 8, qtyPerWeek: qtyW, unitPriceNet: unitNet, status: "ACTIVE" });
        state.b2bPipeline *= 0.2;
        notes.push(`🤝 박 과장과 B2B 계약(${cid}) 성사! W${week + 1}~W${week + 8} 매주 ${qtyW}개 납품!`);
      }
    }

    // 9. 수요 & 판매 연산 (떨이 프로모션 반영)
    const seas = getSeasonInfo(week);
    const promoPct = draft.promoPct || 0;
    const effPrice = Math.max(39_000, krw(state.price * (1 - promoPct / 100)));
    const priceMult = Math.pow(effPrice / 59_000, -1.2);
    const promoMult = 1 + (promoPct / 10) * 0.2;
    const copyMult = state.modifiers.copycatWeeks > 0 ? 0.76 : 1.0;
    const diffMult = state.modifiers.diffBoostWeeks > 0 ? 1.15 : 1.0;
    const ratingMult = Math.exp(0.75 * (state.rating - 4.3));
    const noise = 0.85 + rngNext(state) * 0.30;

    const b2cDemand = Math.max(0, Math.round((28 + 28 * state.awareness + adUnits) * priceMult * promoMult * copyMult * diffMult * ratingMult * seas.mult * noise));

    // B2B 출고 우선, 그다음 B2C 출고
    let availStock = state.stockInsp + state.stockUninsp;
    let b2bShipped = 0;
    let b2bRevNet = 0;
    for (const c of state.b2bContracts) {
      if (c.status === "ACTIVE" && week >= c.startWeek && week <= c.endWeek) {
        const ship = Math.min(availStock, c.qtyPerWeek);
        availStock -= ship;
        b2bShipped += ship;
        const revN = ship * c.unitPriceNet;
        const revG = krw(revN * 1.1);
        b2bRevNet += revN;
        if (revG > 0) {
          state.schedule.push({ id: `cf-b2b-${week}-${c.id}`, dueWeek: week + diff.b2bLag, amount: revG, type: "B2B_IN", memo: `${c.id} 납품 대금` });
          state.vat.output += revG - revN;
        }
        if (week >= c.endWeek) c.status = "DONE";
      }
    }
    const b2cSold = Math.min(availStock, b2cDemand);
    const b2cLost = Math.max(0, b2cDemand - b2cSold);
    if (b2cLost > 0) {
      state.statsLog.stockoutWeeks += 1;
      state.awareness = Math.max(0, state.awareness * 0.82); // 품절 검색순위 페널티
    }

    // 검수 재고 우선 출고
    const totalSold = b2bShipped + b2cSold;
    const fromInsp = Math.min(state.stockInsp, totalSold);
    const fromUninsp = totalSold - fromInsp;
    state.stockInsp -= fromInsp;
    state.stockUninsp -= fromUninsp;

    // 매출·수수료·물류·반품 기장
    const b2cGross = b2cSold * effPrice;
    const b2cNet = krw(b2cGross / 1.1);
    const feeNet = krw(b2cGross * 0.108);
    const shipNet = b2cSold * 4_300 + b2bShipped * 1_800;
    const baseDefRate = Math.max(0.008, 0.028 * (1 - state.hero.stats.qa * 0.04)) * (state.modifiers.defectSurgeWeeks > 0 ? 2.2 : 1.0);
    const defectsShipped = fromUninsp * baseDefRate + fromInsp * 0.004;
    const returnQty = Math.round(b2cSold * 0.025 + defectsShipped * 0.75);
    const returnLossNet = returnQty * krw((effPrice / 1.1) * 0.45 + 4_500);

    const b2cSettleAmt = Math.max(0, b2cGross - krw(feeNet * 1.1) - krw(returnQty * effPrice * 0.5));
    if (b2cSettleAmt > 0) {
      state.schedule.push({ id: `cf-b2c-${week}`, dueWeek: week + diff.settlementLag, amount: b2cSettleAmt, type: "B2C_IN", memo: `W${week} B2C 판매 정산` });
    }
    if (shipNet > 0) {
      state.schedule.push({ id: `cf-ship-${week}`, dueWeek: week + 1, amount: -krw(shipNet * 1.1), type: "SHIPPING", memo: `W${week} 3PL·화물 물류비` });
    }

    state.pnl.revenueNet += b2cNet + b2bRevNet;
    state.pnl.cogs += totalSold * 22_000;
    state.pnl.fees += feeNet;
    state.pnl.shipping += shipNet;
    state.pnl.returnsLoss += returnLossNet;
    state.vat.output += b2cGross - b2cNet;
    state.vat.input += krw(feeNet * 0.1) + krw(shipNet * 0.1);

    state.statsLog.soldTotal += totalSold;
    state.statsLog.soldB2c += b2cSold;
    state.statsLog.soldB2b += b2bShipped;

    // 10. CS 백로그 및 평점 업데이트
    const newTickets = Math.round(totalSold * 0.12 + defectsShipped * 3.0);
    const csCleared = Math.floor((hrs.cs + staffNow.cs) / 0.35);
    state.csBacklog = Math.max(0, state.csBacklog + newTickets - csCleared);
    const newReviews = Math.max(0, Math.round(b2cSold * 0.08));
    if (newReviews > 0) {
      const score = clamp(4.52 - (defectsShipped / Math.max(1, totalSold)) * 18 - (state.csBacklog > 15 ? 0.25 : 0), 2.5, 5.0);
      state.rating = clamp((state.rating * (state.reviews + 10) + score * newReviews) / (state.reviews + 10 + newReviews), 1.0, 5.0);
      state.reviews += newReviews;
    }
    if (promoPct >= 30) state.rating = clamp(state.rating - 0.03, 1.0, 5.0);

    // 11. XP 획득 + 메인/주간 퀘스트 달성 판정!
    const opWeek = getOperatingProfit(state) - opStart;
    let totalXp = 20 + taskXp + Math.min(45, Math.floor(totalSold / 3)) + (opWeek > 0 ? 25 : 0);

    const repSummary = {
      week,
      b2cDemand,
      b2cSold,
      b2cLost,
      b2bShipped,
      revenueNetWeek: b2cNet + b2bRevNet,
      opProfitWeek: opWeek,
      cashEnd: state.cash,
      netWorthEnd: computeNetWorth(state),
      qaHours: hrs.qa + staffNow.qa,
      mktHours: hrs.mkt + staffNow.mkt,
      autoHours: hrs.auto,
    };

    for (const sqId of state.weeklySideQuests) {
      if (checkSideQuestPass(sqId, repSummary, state)) {
        const sq = getSideQuestById(sqId);
        totalXp += sq.xp;
        if (sq.cash > 0) {
          addLedger(state, week, "QUEST_REWARD", sq.cash, `주간 의뢰 보상 (${sq.title})`);
          state.pnl.eventNet += sq.cash;
        }
        questsCleared.push({ kind: "주간 의뢰", title: sq.title, xp: sq.xp, cash: sq.cash });
      }
    }

    for (const mq of MAIN_QUESTS) {
      if (state.completedQuests.includes(mq.id)) continue;
      if (mq.metric(state) >= mq.target) {
        state.completedQuests.push(mq.id);
        totalXp += mq.xp;
        if (mq.cash > 0) {
          addLedger(state, week, "QUEST_REWARD", mq.cash, `메인 퀘스트 보상 (${mq.title})`);
          state.pnl.eventNet += mq.cash;
        }
        if (mq.statBonus) state.hero.stats[mq.statBonus] += 1;
        questsCleared.push({ kind: "메인 퀘스트", title: mq.title, xp: mq.xp, cash: mq.cash, statBonus: mq.statBonus });
      }
    }

    const leveled = grantXp(state, totalXp);

    // 12. 인과관계 기반 돌발 위기 배틀 트리거 (1주 최대 1건)
    let triggeredCrisis = null;
    if (week < state.horizon && !state.pendingCrisis) {
      const canFire = (cid, cool) => !state.firedCrises[cid] || (week - state.firedCrises[cid] >= cool);
      if (week >= 8 && state.statsLog.soldTotal >= 120 && !state.firedCrises.copycat_entry && rngNext(state) < 0.24) {
        triggeredCrisis = "copycat_entry";
      } else if (week >= 4 && state.openPos.length > 0 && canFire("factory_delay", 14) && rngNext(state) < 0.14) {
        triggeredCrisis = "factory_delay";
      } else if (week >= 7 && fromUninsp >= 20 && canFire("defect_surge", 15) && rngNext(state) < 0.18) {
        triggeredCrisis = "defect_surge";
      } else if (week >= 9 && (state.csBacklog >= 18 || b2cLost >= 30) && canFire("settlement_hold", 16) && rngNext(state) < 0.18) {
        triggeredCrisis = "settlement_hold";
      }
      if (triggeredCrisis) {
        state.pendingCrisis = triggeredCrisis;
        state.firedCrises[triggeredCrisis] = week;
      }
    }

    // 13. 이력 기록 및 52주 엔딩 판정
    state.history.push(repSummary);
    state.weeklySideQuests = pickWeeklySideQuests(state);
    if (week >= state.horizon && state.status === "RUNNING") {
      state.status = "COMPLETED";
    }
    pushSnapshot(state);
    saveGame(state);

    return {
      week,
      bankrupt: false,
      completed: state.status === "COMPLETED",
      inflowTotal,
      b2cSold,
      b2cLost,
      b2bShipped,
      revenueNetWeek: b2cNet + b2bRevNet,
      opProfitWeek: opWeek,
      cashDelta: state.cash - cashStart,
      xpGained: totalXp,
      leveled,
      questsCleared,
      triggeredCrisis,
      notes,
    };
  }

  function saveGame(state) {
    try {
      localStorage.setItem(SAVE_KEY, JSON.stringify(state));
    } catch (_) {}
  }

  function loadGame() {
    try {
      const raw = localStorage.getItem(SAVE_KEY);
      if (!raw) return null;
      return JSON.parse(raw);
    } catch (_) {
      return null;
    }
  }

  function getActiveMainQuest(state) {
    for (const mq of MAIN_QUESTS) {
      if (!state.completedQuests.includes(mq.id)) {
        return { ...mq, current: Math.min(mq.target, mq.metric(state)) };
      }
    }
    return null;
  }

  function buildDialogues(state, draftPreview) {
    const list = [];
    const job = getJobClass(state.hero.level);
    const rec = getReceivablesTotal(state);
    const maxFac = getMaxFactorable(state);

    if (draftPreview && draftPreview.cliffWeek) {
      list.push({
        id: "cfo",
        name: "민수 세무사",
        role: "전담 CFO",
        mood: "panic",
        text: `대표님 비상! W${draftPreview.cliffWeek}에 현금 절벽이 옵니다! ${maxFac > 0 ? `발주·재무에서 빠른정산(최대 ${Math.floor(maxFac / 10000).toLocaleString()}만)으로 방어하세요!` : "발주량을 줄여야 합니다!"}`,
      });
    } else if (state.cash < 0) {
      list.push({
        id: "cfo",
        name: "민수 세무사",
        role: "전담 CFO",
        mood: "warn",
        text: `현재 마통 ${Math.floor(-state.cash / 10000).toLocaleString()}만 원 사용 중! 매주 이자가 나가니 빠른정산이나 떨이 세일로 빨리 메우시죠.`,
      });
    } else if (state.week === 24 || state.week === 25 || state.week === 50 || state.week === 51) {
      list.push({
        id: "taxman",
        name: "민수 세무사",
        role: "세무 브리핑",
        mood: "warn",
        text: `곧 반기 부가세 납부 주차입니다! 현재 누적 납부 예정액은 약 ${Math.floor(getVatPayable(state) / 10000).toLocaleString()}만 원입니다.`,
      });
    } else {
      list.push({
        id: "cfo",
        name: "민수 세무사",
        role: "전담 CFO",
        mood: "happy",
        text: `${state.hero.name}님! 현금 ${Math.floor(state.cash / 10000).toLocaleString()}만 · 미수금 ${Math.floor(rec / 10000).toLocaleString()}만입니다. 캐릭터를 움직이거나 하단 메뉴로 이번 주 전략을 짜 보세요!`,
      });
    }

    if (state.stockInsp + state.stockUninsp === 0 && state.openPos.length === 0) {
      list.push({
        id: "factory",
        name: "김 공장장",
        role: "화성 OEM 공장",
        mood: "warn",
        text: "창고가 텅 비었어요! 우측 창고를 탭하거나 '발주·재무'에서 화성 공장(3주)이나 김포 급행(2주)에 발주를 넣으세요!",
      });
    } else if (state.openPos.length > 0) {
      const p = state.openPos[0];
      list.push({
        id: p.supplierId === "factory_fast" ? "fast_factory" : "factory",
        name: p.supplierId === "factory_fast" ? "최 사장" : "김 공장장",
        role: p.supplierName,
        mood: "normal",
        text: `주문하신 ${p.qty}개 생산 순항 중! W${p.arrivalWeek} 입고 때 잔금 ${Math.floor(p.balance / 10000).toLocaleString()}만 원 챙겨 두세요!`,
      });
    }

    if (state.b2bContracts.some((c) => c.status === "ACTIVE")) {
      const c = state.b2bContracts.find((x) => x.status === "ACTIVE");
      list.push({
        id: "buyer",
        name: "박 과장",
        role: "대형 편집샵 MD",
        mood: "happy",
        text: `매주 ${c.qtyPerWeek}개 납품 덕분에 매장이 대박났습니다! W${c.endWeek}까지 결품 없이 잘 부탁드려요!`,
      });
    }

    if (state.hero.statPoints > 0) {
      list.push({
        id: "hero",
        name: state.hero.name,
        role: `Lv.${state.hero.level} ${job.title}`,
        mood: "happy",
        text: `미사용 스탯 포인트가 ${state.hero.statPoints}점 있어요! '성장·팀원' 메뉴에서 내 사업가 능력치를 찍어 보자!`,
      });
    }

    return list;
  }

  return {
    DIFFICULTIES,
    JOB_CLASSES,
    STAT_DEFS,
    TASKS,
    STAFF_ROSTER,
    MAIN_QUESTS,
    CRISES,
    xpRequiredForLevel,
    getJobClass,
    getSeasonInfo,
    getEffectiveOverdraftLimit,
    getBankruptcyThreshold,
    getFactoringFeeRate,
    getSuppliers,
    getStaffBonuses,
    getReceivablesTotal,
    getMaxFactorable,
    getVatPayable,
    computeNetWorth,
    computeApBudget,
    getOperatingProfit,
    getSideQuestById,
    getActiveMainQuest,
    forecastSixWeeks,
    previewDraft,
    createNewGame,
    runWeek,
    resolveCrisisChoice,
    allocateStat,
    rewindToWeek,
    saveGame,
    loadGame,
    buildDialogues,
  };
})();
