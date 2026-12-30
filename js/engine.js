// 현실 한국 1인 기업 자금·월급(250만+)·자동화/인프라 구축·경영 방침·B2B 협상·성장곡선을 통합한 순수 JS 엔진
window.BizRpgEngine = (() => {
  const SAVE_KEY = "solo_biz_rpg_save_v2";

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
      fixedWeeklyGross: 240_000,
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
      fixedWeeklyGross: 280_000,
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
      fixedWeeklyGross: 280_000,
      factoringEnabled: false,
      factoringFeeBase: 0.05,
      dualFactory: false,
      mainMoq: 400,
      fastMoq: 400,
      fastCost: 27_500,
    },
  };

  // 사업가 직업 전직 트리 (레벨 달성 시 자동 승급)
  const JOB_CLASSES = [
    { tier: 0, minLv: 1,  title: "방구석 예비사장",       officeName: "Lv.1 원룸 자취방 창고",       bonusAp: 0, desc: "침대 옆 택배 박스로 시작하는 1인 창업기" },
    { tier: 1, minLv: 5,  title: "1인 브랜드 셀러",       officeName: "Lv.2 성수동 공유오피스",      bonusAp: 2, desc: "첫 단골과 시스템이 생기며 행동력 +2h 해방!" },
    { tier: 2, minLv: 10, title: "신흥 라이프스타일 대표", officeName: "Lv.3 단독 촬영 스튜디오",     bonusAp: 4, desc: "브랜드 확장기! 행동력 +4h & B2B 신뢰도 상승" },
    { tier: 3, minLv: 16, title: "강소 OEM 브랜드 총수",  officeName: "Lv.4 미니후드 펜트하우스 HQ", bonusAp: 6, desc: "최고 전직! 행동력 +6h & 대형 자금 운용" },
  ];

  // 1인 기업 성장 단계 (최근 4주 월환산 순매출 기준)
  const COMPANY_STAGES = [
    { stage: 1, minMonthlyRev: 0,          name: "Stage 1 · 시드 1인 창업",     badge: "🌱 시드기",   desc: "첫 발주와 초기 판매 검증 단계" },
    { stage: 2, minMonthlyRev: 6_000_000,  name: "Stage 2 · 초기 PMF 검증",     badge: "🔥 PMF기",    desc: "월매출 600만 돌파 · 리뷰와 입소문 형성" },
    { stage: 3, minMonthlyRev: 15_000_000, name: "Stage 3 · 성장기 1인 브랜드", badge: "📈 성장기",   desc: "월매출 1,500만 돌파 · 자동화·자사몰 투자 적기" },
    { stage: 4, minMonthlyRev: 30_000_000, name: "Stage 4 · 스케일업 소기업",   badge: "🚀 스케일업", desc: "월매출 3,000만 돌파 · 첫 정규직(월250+) 팀 빌딩" },
    { stage: 5, minMonthlyRev: 55_000_000, name: "Stage 5 · 강소 OEM 브랜드",   badge: "🏢 강소기업", desc: "월매출 5,500만 돌파 · 신제품·다채널 브랜드화" },
    { stage: 6, minMonthlyRev: 90_000_000, name: "Stage 6 · 연매출 10억급 HQ",  badge: "👑 히든챔피언", desc: "월매출 9,000만+ · 1인 기업의 정점 달성!" },
  ];

  // 매주 대표가 직접 판단하는 경영 방침 4종 (리스크-리턴 트레이드오프)
  const STANCES = [
    { id: "balanced", name: "⚖️ 균형 경영",   apBonus: 0,  fixedMult: 1.0,  mktMult: 1.0,  priceResist: 1.0,  ratingDrift: 0,     fatigueDelta: -1, desc: "안정적 표준 운영 (피로 회복)" },
    { id: "hustle",   name: "🔥 야근 확장",   apBonus: 8,  fixedMult: 1.05, mktMult: 1.12, priceResist: 1.0,  ratingDrift: 0,     fatigueDelta: 2,  desc: "자유 AP +8h · 마케팅 +12% (연속 야근 시 피로 페널티!)" },
    { id: "defense",  name: "🛡️ 현금 긴축",   apBonus: -2, fixedMult: 0.78, mktMult: 0.90, priceResist: 1.0,  ratingDrift: 0,     fatigueDelta: -1, desc: "주간 고정비 -22% 절감 · 현금 절벽 방어 집중" },
    { id: "premium",  name: "💎 프리미엄화",  apBonus: 0,  fixedMult: 1.08, mktMult: 0.94, priceResist: 0.78, ratingDrift: 0.025, fatigueDelta: 0,  desc: "고가 판매 저항 완화 · 평점 매주 +0.025 상승" },
  ];

  // 매주 광고 채널 믹스 판단 3종
  const AD_CHANNELS = [
    { id: "search",   name: "🎯 검색·전환", roasMult: 1.08, awareMult: 0.75, filterMult: 1.0,  desc: "즉각 구매전환 최고 (현금 회전 빠름)" },
    { id: "shortform",name: "📱 숏폼·릴스", roasMult: 0.92, awareMult: 1.55, filterMult: 1.0,  desc: "브랜드 인지도·바이럴 폭발 (중장기 성장)" },
    { id: "retarget", name: "🔁 리타겟·단골",roasMult: 1.00, awareMult: 0.95, filterMult: 1.45, desc: "필터 재구매·리뷰 평점 방어 특화" },
  ];

  // 대표 5대 RPG 스탯 (경영 공식에 직접 반영)
  const STAT_DEFS = [
    { key: "qa",  icon: "🔍", name: "품질안목", desc: "레벨당 QA 검수 속도 +12%, 출고 불량률 -4%" },
    { key: "mkt", icon: "📣", name: "마케팅감각", desc: "레벨당 광고·바이럴 효율 +9%, 인지도 상승 +10%" },
    { key: "b2b", icon: "🗣️", name: "영업설득", desc: "레벨당 B2B 계약 제안·단가 협상력 +10%" },
    { key: "sys", icon: "⚙️", name: "시스템화", desc: "레벨당 고정 운영시간 -5%, 자동화 효율 +12%" },
    { key: "cfo", icon: "💰", name: "재무감각", desc: "레벨당 빠른정산 수수료 -0.3%p, 마통 한도 +50만" },
  ];

  // 세분화된 12종 회사 업무 카드
  const TASKS = [
    { id: "qa_sample",  dept: "품질·창고", icon: "📦", name: "박스 샘플 검수",    ap: 4,  cat: "qa",   xp: 22, station: "warehouse", bubble: "샘플 검수!", desc: "미검수 재고 기본 점검 (QA +4h)" },
    { id: "qa_deep",    dept: "품질·창고", icon: "🔬", name: "로트 전수 검수",    ap: 10, cat: "qa",   xp: 52, station: "warehouse", bubble: "전수 검수!", desc: "대량 미검수 재고 불량 차단 (QA +10h)" },
    { id: "cs_review",  dept: "CS·고객",  icon: "💌", name: "리뷰 정성 답글",    ap: 3,  cat: "cs",   xp: 18, station: "cs",        bubble: "리뷰 답글!", desc: "평점 방어 및 잔여 백로그 정리 (CS +3h)" },
    { id: "cs_fire",    dept: "CS·고객",  icon: "📞", name: "클레임 해피콜",     ap: 7,  cat: "cs",   xp: 38, station: "cs",        bubble: "클레임 진화!", desc: "폭증한 CS 백로그 긴급 해소 (CS +7h)" },
    { id: "mkt_reels",  dept: "스튜디오", icon: "🎬", name: "릴스·쇼츠 촬영",    ap: 5,  cat: "mkt",  xp: 28, station: "studio",    bubble: "릴스 촬영!", desc: "짧은 영상으로 인지도 상승 (MKT +5h)" },
    { id: "mkt_detail", dept: "스튜디오", icon: "🖼️", name: "상세페이지 리뉴얼", ap: 8,  cat: "mkt",  xp: 45, station: "studio",    bubble: "상페 개선!", desc: "전환율·브랜드 신뢰 집중 강화 (MKT +8h)" },
    { id: "mkt_seed",   dept: "스튜디오", icon: "🎁", name: "체험단 바이럴 시딩",ap: 12, cat: "mkt",  xp: 68, station: "studio",    bubble: "체험단 발송!", desc: "인플루언서 시딩 대형 유입 (MKT +12h)" },
    { id: "b2b_mail",   dept: "B2B 영업", icon: "📧", name: "입점 제안서 발송",  ap: 4,  cat: "b2b",  xp: 24, station: "b2b",       bubble: "제안서 발송!", desc: "편집샵 MD 파이프라인 축적 (B2B +4h)" },
    { id: "b2b_sample", dept: "B2B 영업", icon: "🚚", name: "바이어 샘플·콜드콜",ap: 8,  cat: "b2b",  xp: 48, station: "b2b",       bubble: "바이어 콜!", desc: "법인 납품 제안서 도달 가속 (B2B +8h)" },
    { id: "b2b_visit",  dept: "B2B 영업", icon: "👔", name: "유통 MD 미팅 출장", ap: 12, cat: "b2b",  xp: 72, station: "b2b",       bubble: "MD 미팅!", desc: "대형 B2B 계약 제안 확률 집중 상승 (B2B +12h)" },
    { id: "auto_excel", dept: "시스템실", icon: "📊", name: "송장 매크로 연구",  ap: 5,  cat: "auto", xp: 30, station: "desk",      bubble: "매크로 코딩!", desc: "업무 자동화 숙련도·고정시간 절감 (SYS +5h)" },
    { id: "auto_bot",   dept: "시스템실", icon: "🤖", name: "워크플로우 자동화", ap: 10, cat: "auto", xp: 60, station: "desk",      bubble: "자동화 구축!", desc: "자동화 레벨업 및 시스템 구축 가속 (SYS +10h)" },
  ];

  // 현실 한국 월급 기준 팀원 로스터 (4주마다 월급날 일괄 지급, 정규직은 4대보험 포함 실부담 명시!)
  const STAFF_ROSTER = [
    {
      id: "cs_parttime",
      name: "지수",
      role: "CS 파트타임 알바",
      empType: "파트타임",
      icon: "🎧",
      baseSalaryMonth: 1_200_000,
      monthlyCost: 1_200_000, // 4주마다 월급날 출금
      hireFee: 100_000,
      bonus: { qa: 0, cs: 11, mkt: 0, b2b: 0 },
      perks: "매주 CS +11h 자동 처리 · 초반 저비용으로 야근 해방",
    },
    {
      id: "qa_inspector",
      name: "철수",
      role: "품질·물류 매니저 (정규직)",
      empType: "정규직",
      icon: "🔍",
      baseSalaryMonth: 2_500_000,
      monthlyCost: 2_750_000, // 월급 250만 + 4대보험 사업주 부담 ~10%
      hireFee: 300_000,
      bonus: { qa: 16, cs: 3, mkt: 0, b2b: 0 },
      perks: "매주 QA +16h · CS +3h · 3PL 물류비 -350원/건 · 불량률 -20%",
    },
    {
      id: "marketer",
      name: "유진",
      role: "퍼포먼스 마케터 (정규직)",
      empType: "정규직",
      icon: "🎬",
      baseSalaryMonth: 2_800_000,
      monthlyCost: 3_080_000, // 월급 280만 + 4대보험
      hireFee: 400_000,
      bonus: { qa: 0, cs: 0, mkt: 16, b2b: 4 },
      perks: "매주 마케팅 +16h · B2B +4h · 광고 전환효율 +14% · 수요 +12%",
    },
    {
      id: "ops_lead",
      name: "도현",
      role: "B2B·운영 팀장 (정규직)",
      empType: "정규직",
      icon: "💼",
      baseSalaryMonth: 3_200_000,
      monthlyCost: 3_520_000, // 월급 320만 + 4대보험
      hireFee: 500_000,
      bonus: { qa: 4, cs: 8, mkt: 4, b2b: 14 },
      perks: "매주 B2B +14h · CS +8h · 동시 B2B 계약 최대 2건 해금!",
    },
  ];

  // 대표가 여건이 될 때 직접 판단해 투자·구축하는 8대 자동화·판로·신제품·인프라 프로젝트!
  const BUILD_PROJECTS = [
    {
      id: "sys_erp",
      cat: "⚙️ 자동화·시스템",
      icon: "🖥️",
      name: "송장·재고 자동화 ERP",
      cost: 1_200_000,
      monthlyUpkeep: 80_000,
      reqText: "자동화 숙련 10h 이상 (또는 시스템 Lv.2)",
      checkReq: (s) => s.automationHours >= 10 || s.hero.stats.sys >= 2,
      effectText: "고정 운영 -2h 영구 절감 · 건당 출고비 -300원",
      xp: 120,
    },
    {
      id: "sys_csbot",
      cat: "⚙️ 자동화·시스템",
      icon: "🤖",
      name: "AI CS 챗봇·자동응답 구축",
      cost: 2_200_000,
      monthlyUpkeep: 150_000,
      reqText: "자동화 숙련 20h 이상 · 누적 판매 80개 이상",
      checkReq: (s) => s.automationHours >= 20 && s.statsLog.soldTotal >= 80,
      effectText: "CS 처리속도 +40% · 직원 월250 고용 대체 효과!",
      xp: 180,
    },
    {
      id: "sys_qa_jig",
      cat: "⚙️ 자동화·시스템",
      icon: "🔬",
      name: "전용 QA 검사 지그·매뉴얼",
      cost: 2_800_000,
      monthlyUpkeep: 0,
      reqText: "품질안목 Lv.2 이상 · 누적 검수 80개 이상",
      checkReq: (s) => s.hero.stats.qa >= 2 && s.statsLog.qaInspectedTotal >= 80,
      effectText: "출고 불량률 -35% 영구 차단 · QA 검수속도 +30%",
      xp: 200,
    },
    {
      id: "ch_ownmall",
      cat: "🚀 판로·신제품",
      icon: "🛒",
      name: "자사몰(D2C) + 카본필터 구독몰",
      cost: 3_500_000,
      monthlyUpkeep: 200_000,
      reqText: "누적 판매 120개 이상",
      checkReq: (s) => s.statsLog.soldTotal >= 120,
      effectText: "판매수수료 10.8%→7.4% 절감 + 매주 카본필터 정기구독 매출 발생!",
      xp: 260,
    },
    {
      id: "ch_live",
      cat: "🚀 판로·신제품",
      icon: "📸",
      name: "라이브커머스 스튜디오 구축",
      cost: 4_500_000,
      monthlyUpkeep: 250_000,
      reqText: "마케팅감각 Lv.2 이상 · 누적 순매출 2,000만 이상",
      checkReq: (s) => s.hero.stats.mkt >= 2 && s.pnl.revenueNet >= 20_000_000,
      effectText: "기본 B2C 수요 +24% · 광고 ROAS +18% 영구 상승!",
      xp: 300,
    },
    {
      id: "prod_pro",
      cat: "🚀 판로·신제품",
      icon: "✨",
      name: "2세대 신제품 (저소음 Pro 금형)",
      cost: 6_800_000,
      monthlyUpkeep: 0,
      reqText: "누적 순매출 4,000만 이상 · 평점 4.25 이상",
      checkReq: (s) => s.pnl.revenueNet >= 40_000_000 && s.rating >= 4.25,
      effectText: "프리미엄 객단가 +9,000원 & 기본 수요 +30% 스케일업!",
      xp: 450,
    },
    {
      id: "infra_3pl",
      cat: "🏢 물류·사옥",
      icon: "🚚",
      name: "대형 3PL 풀필먼트 계약 전환",
      cost: 2_500_000,
      monthlyUpkeep: 120_000,
      reqText: "누적 판매 240개 이상",
      checkReq: (s) => s.statsLog.soldTotal >= 240,
      effectText: "건당 3PL·택배비 4,300원→3,100원으로 대폭 절감!",
      xp: 220,
    },
    {
      id: "infra_office",
      cat: "🏢 물류·사옥",
      icon: "🏢",
      name: "단독 브랜드 쇼룸·오피스 확장",
      cost: 6_000_000,
      monthlyUpkeep: 650_000,
      reqText: "누적 순매출 6,000만 이상",
      checkReq: (s) => s.pnl.revenueNet >= 60_000_000,
      effectText: "주간 행동력 +4h · B2B 제안 확률 +30% · 평점 하한 방어",
      xp: 420,
    },
  ];

  // 8대 메인 스토리 퀘스트
  const MAIN_QUESTS = [
    { id: "q1_po",       title: "Q1. 첫 OEM 생산 발주",       desc: "화성 공장 또는 김포 급행 공장에 첫 발주 넣기",       target: 1,           xp: 120, cash: 500_000,   statBonus: null,  metric: (s) => s.statsLog.poCount },
    { id: "q2_build1",   title: "Q2. 첫 자동화·시스템 구축",  desc: "구축·팀원 탭에서 자동화 또는 판로 프로젝트 1건 구축", target: 1,           xp: 180, cash: 300_000,   statBonus: "sys", metric: (s) => s.builtProjects.length },
    { id: "q3_sell150",  title: "Q3. 누적 판매 150개 돌파",   desc: "초기 PMF 검증 완료 (누적 150개 판매)",               target: 150,         xp: 220, cash: 0,         statBonus: "mkt", metric: (s) => s.statsLog.soldTotal },
    { id: "q4_hire",     title: "Q4. 첫 팀원 영입 (월급 책임)",desc: "파트타임 알바 또는 월250+ 정규직 첫 팀원 채용",       target: 1,           xp: 260, cash: 500_000,   statBonus: null,  metric: (s) => s.hiredStaff.length },
    { id: "q5_b2b",      title: "Q5. 대형 편집샵 B2B 입점",   desc: "박 과장의 B2B 납품 제안서 성사시키기",                target: 1,           xp: 360, cash: 1_000_000, statBonus: "b2b", metric: (s) => s.b2bContracts.length },
    { id: "q6_vat26",    title: "Q6. W26 반기 부가세 생존전", desc: "26주차 반기 부가세·월급날 파도를 뚫고 생존하기",      target: 26,          xp: 450, cash: 0,         statBonus: "cfo", metric: (s) => s.week },
    { id: "q7_rev120m",  title: "Q7. 누적 순매출 1.2억 돌파", desc: "강소 OEM 브랜드로 성장 (누적 순매출 1.2억)",          target: 120_000_000, xp: 620, cash: 2_000_000, statBonus: "qa",  metric: (s) => s.pnl.revenueNet },
    { id: "q8_survive52",title: "Q8. 52주 1인 기업 완주!",    desc: "1년(52주) 생존 및 최종 CEO 성장 등급 판정",          target: 52,          xp: 900, cash: 0,         statBonus: null,  metric: (s) => s.week },
  ];

  // 52주 계절성 곡선
  const SEASONALITY = [
    0.92, 0.94, 1.02, 1.32, 1.50, 1.62, 1.70, 1.70, 1.65, 1.55, 1.45, 1.32, 1.18,
    1.05, 0.92, 0.80, 0.72, 0.68, 0.66, 0.66, 0.68, 0.72, 0.76, 0.80, 0.85, 0.90,
    0.95, 1.00, 1.06, 1.12, 1.16, 1.20, 1.22, 1.20, 1.16, 1.12, 1.08, 1.02, 0.98,
    0.94, 0.90, 0.88, 0.86, 0.86, 0.90, 0.98, 1.42, 1.58, 1.58, 0.75, 0.68, 0.62,
  ];

  // 포켓몬 배틀 스타일 4대 위기 보스전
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
      intro: "\"흐흐, 잘 팔리는 미니 후드네? 내가 15% 싸게 찍어서 다 뺏어가주지!\" (기본 수요 -25% 압박)",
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
      intro: "\"필터 모터에서 소음 나요! 환불해 주세요!\" (CS 티켓 폭증, 평점 하락 위험)",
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

  function rngNext(state) {
    let t = (state.rngState += 0x6D2B79F5);
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }

  function hasProject(state, pid) {
    return state.builtProjects && state.builtProjects.includes(pid);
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

  function getMonthlyRevenuePace(state) {
    if (!state.history || !state.history.length) return 0;
    const recent = state.history.slice(-4);
    const sum = recent.reduce((a, h) => a + (h.revenueNetWeek || 0), 0);
    return krw((sum / recent.length) * 4);
  }

  function getCompanyStage(state) {
    const mRev = getMonthlyRevenuePace(state);
    let cur = COMPANY_STAGES[0];
    for (const st of COMPANY_STAGES) {
      if (mRev >= st.minMonthlyRev) cur = st;
    }
    const peakIdx = Math.max(cur.stage, state.highestStage || 1);
    const achieved = COMPANY_STAGES.find((s) => s.stage === peakIdx) || cur;
    return { ...achieved, monthlyRev: mRev, liveStage: cur.stage };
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
    if (diff.bankruptcyThreshold >= 0) return 0;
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
    const out = { qa: 0, cs: 0, mkt: 0, b2b: 0, monthlyPayroll: 0, fullTimeCount: 0 };
    for (const sid of state.hiredStaff) {
      const r = STAFF_ROSTER.find((x) => x.id === sid);
      if (!r) continue;
      out.qa += r.bonus.qa;
      out.cs += r.bonus.cs;
      out.mkt += r.bonus.mkt;
      out.b2b += r.bonus.b2b;
      out.monthlyPayroll += r.monthlyCost;
      if (r.empType === "정규직") out.fullTimeCount += 1;
    }
    return out;
  }

  function getMonthlyProjectUpkeep(state) {
    return (state.builtProjects || []).reduce((acc, pid) => {
      const p = BUILD_PROJECTS.find((x) => x.id === pid);
      return acc + (p ? p.monthlyUpkeep : 0);
    }, 0);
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

  function getStance(id) {
    return STANCES.find((s) => s.id === id) || STANCES[0];
  }

  function getAdChannel(id) {
    return AD_CHANNELS.find((c) => c.id === id) || AD_CHANNELS[0];
  }

  function computeApBudget(state, stanceId = null) {
    const job = getJobClass(state.hero.level);
    const staff = getStaffBonuses(state);
    const stance = getStance(stanceId || state.lastStance || "balanced");
    const officeAp = hasProject(state, "infra_office") ? 4 : 0;
    const fatiguePen = state.fatigue >= 4 ? (state.fatigue - 3) * 3 : 0;
    const totalAp = Math.max(12, 50 + job.bonusAp + officeAp + stance.apBonus - fatiguePen - state.nextWeekApPenalty);
    const autoSave = Math.min(0.60, state.automationLevel * 0.12 + state.hero.stats.sys * 0.05);
    const erpSave = hasProject(state, "sys_erp") ? 2 : 0;
    const fixedOps = Math.max(1, Math.round(5 * (1 - autoSave)) - erpSave);
    const csBotMult = hasProject(state, "sys_csbot") ? 0.62 : 1.0;
    const csReq = Math.max(0, state.csBacklog * 0.35 * (1 - autoSave) * csBotMult - staff.cs);
    const forcedCs = Math.min(28, Math.ceil(csReq));
    const freeAp = Math.max(0, totalAp - fixedOps - forcedCs);
    return { totalAp, fixedOps, forcedCs, freeAp, autoSave, staff, fatiguePen };
  }

  function getUnitEconomics(state, effPrice) {
    const feeRate = hasProject(state, "ch_ownmall") ? 0.074 : 0.108;
    let shipUnit = hasProject(state, "infra_3pl") ? 3_100 : 4_300;
    if (hasProject(state, "sys_erp")) shipUnit -= 300;
    if (state.hiredStaff.includes("qa_inspector")) shipUnit -= 350;
    shipUnit = Math.max(2_200, shipUnit);
    const netPrice = krw(effPrice / 1.1);
    const feeNet = krw(effPrice * feeRate);
    const unitMargin = netPrice - 22_000 - feeNet - shipUnit;
    const marginPct = netPrice > 0 ? Math.round((unitMargin / netPrice) * 100) : 0;
    return { feeRate, shipUnit, netPrice, feeNet, unitMargin, marginPct };
  }

  function pickWeeklySideQuests(state) {
    const pool = ["sq_no_stockout", "sq_rating_hi", "sq_qa_run", "sq_mkt_push", "sq_auto_up", "sq_profit_pos"];
    const i1 = (state.week * 3 + state.seed) % pool.length;
    const i2 = (i1 + 2) % pool.length;
    return [pool[i1], pool[i2]];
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

  function addMilestone(state, week, icon, title, detail) {
    state.milestones.unshift({ week, icon, title, detail });
    if (state.milestones.length > 40) state.milestones.length = 40;
  }

  function createNewGame({ heroName = "김대표", brandName = "스마트후드랩", diffId = "starter", seed = null } = {}) {
    const diff = DIFFICULTIES[diffId] || DIFFICULTIES.starter;
    const s = seed || Math.floor(1000 + Math.random() * 90000);
    const state = {
      version: 2,
      seed: s,
      rngState: s * 97 + 13,
      diffId: diff.id,
      week: 0,
      horizon: 52,
      status: "RUNNING",
      bankruptReason: null,
      hero: {
        name: heroName.trim() || "김대표",
        brand: brandName.trim() || "스마트후드랩",
        level: 1,
        xp: 0,
        statPoints: 2,
        stats: { qa: 1, mkt: 1, b2b: 1, sys: 1, cfo: 1 },
      },
      cash: diff.initialCash,
      price: 59_000,
      stockInsp: Math.max(0, diff.initialStock - diff.initialUninsp),
      stockUninsp: diff.initialUninsp,
      rating: 4.35,
      reviews: diff.initialStock > 0 ? 12 : 0,
      awareness: diff.initialStock > 0 ? 0.14 : 0.0,
      adstock: 0,
      csBacklog: 0,
      fatigue: 0,
      lastStance: "balanced",
      lastAdChannel: "search",
      automationHours: 0,
      automationLevel: 0,
      b2bPipeline: 0,
      b2bContracts: [],
      pendingB2bOffer: null,
      openPos: [],
      schedule: [],
      hiredStaff: [],
      builtProjects: [],
      highestStage: 1,
      vat: { output: 0, input: 0, paidTotal: 0 },
      pnl: { revenueNet: 0, cogs: 0, fees: 0, shipping: 0, returnsLoss: 0, ads: 0, fixed: 0, payroll: 0, financing: 0, eventNet: 0, filterRevNet: 0 },
      modifiers: { copycatWeeks: 0, diffBoostWeeks: 0, defectSurgeWeeks: 0 },
      pendingCrisis: null,
      firedCrises: {},
      nextWeekApPenalty: 0,
      completedQuests: [],
      weeklySideQuests: [],
      statsLog: { poCount: 0, soldTotal: 0, soldB2c: 0, soldB2b: 0, qaInspectedTotal: 0, factoringUsed: 0, stockoutWeeks: 0 },
      history: [],
      ledgerLog: [],
      milestones: [],
      snapshots: [],
    };
    addMilestone(state, 0, "🚀", `${state.hero.brand} 1인 기업 창업!`, `자본금 ${Math.round(diff.initialCash / 10000).toLocaleString()}만 원으로 원룸 창고에서 출발`);
    state.weeklySideQuests = pickWeeklySideQuests(state);
    pushSnapshot(state);
    return state;
  }

  function cloneState(st) { return JSON.parse(JSON.stringify(st)); }

  function pushSnapshot(state) {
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
    return p.revenueNet + p.eventNet - p.cogs - p.fees - p.shipping - p.returnsLoss - p.ads - p.fixed - (p.payroll || 0) - p.financing;
  }

  function addLedger(state, week, type, amount, memo) {
    if (amount === 0) return;
    state.cash += amount;
    state.ledgerLog.unshift({ week, type, amount, cashAfter: state.cash, memo });
    if (state.ledgerLog.length > 90) state.ledgerLog.length = 90;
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
      if (newJob.tier > oldJob.tier) {
        addMilestone(state, state.week, "👑", `직업 전직 · ${newJob.title}!`, `${newJob.officeName}으로 사옥 업그레이드`);
      }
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

  // 대표가 즉시 결정해 자동화·판로·신제품·인프라를 구축하는 액션!
  function buildProject(state, projectId) {
    const proj = BUILD_PROJECTS.find((p) => p.id === projectId);
    if (!proj) return { ok: false, reason: "존재하지 않는 프로젝트입니다." };
    if (hasProject(state, projectId)) return { ok: false, reason: "이미 구축 완료된 프로젝트입니다." };
    if (!proj.checkReq(state)) return { ok: false, reason: `선행 여건 미달 (${proj.reqText})` };
    const threshold = getBankruptcyThreshold(state);
    if (state.cash - proj.cost < threshold) {
      return { ok: false, reason: "구축 후 현금이 파산선 아래로 내려갑니다." };
    }
    addLedger(state, state.week, "BUILD_INVEST", -proj.cost, `${proj.name} 구축 투자`);
    state.pnl.fixed += krw(proj.cost / 1.1);
    state.vat.input += proj.cost - krw(proj.cost / 1.1);
    state.builtProjects.push(projectId);
    if (projectId === "prod_pro" && state.price < 68_000) {
      state.price += 9_000;
    }
    const leveled = grantXp(state, proj.xp);
    addMilestone(state, state.week, proj.icon, `${proj.name} 구축 완료!`, proj.effectText);
    saveGame(state);
    return { ok: true, project: proj, leveled };
  }

  // 향후 6주 현금흐름 예측 (4주마다 도래하는 현실 월급날·구독 유지비·발주조건 완벽 반영!)
  function forecastSixWeeks(state, draft = null) {
    const diff = DIFFICULTIES[state.diffId];
    const staff = getStaffBonuses(state);
    const stance = getStance(draft?.stance || state.lastStance || "balanced");
    const autoSub = state.automationLevel >= 2 ? 33_000 : 0;
    let extraMonthlyPay = 0;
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
        const prepay = draft.poTerms === "prepay100";
        const unitEff = prepay ? krw(sup.unitCost * 0.95) : sup.unitCost;
        const gross = krw(unitEff * draft.poQty * 1.1);
        draftDep = prepay ? gross : krw(gross * 0.5);
        draftBal = gross - draftDep;
        draftBalWeek = draftBal > 0 ? state.week + 1 + sup.lead : null;
      }
      const stockAfter = state.stockInsp + state.stockUninsp +
        state.openPos.filter((p) => p.arrivalWeek === state.week + 1).reduce((a, p) => a + p.qty, 0);
      draftAd = stockAfter > 0 ? Math.max(0, draft.adBudget || 0) : 0;
      for (const hid of draft.hireIds || []) {
        const r = STAFF_ROSTER.find((x) => x.id === hid);
        if (r && !state.hiredStaff.includes(hid)) {
          draftHireFee += r.hireFee;
          extraMonthlyPay += r.monthlyCost;
        }
      }
      for (const fid of draft.fireIds || []) {
        const r = STAFF_ROSTER.find((x) => x.id === fid);
        if (r && state.hiredStaff.includes(fid)) {
          extraMonthlyPay -= r.monthlyCost;
        }
      }
      if (draft.factoringAmount > 0 && diff.factoringEnabled) {
        facGross = Math.min(draft.factoringAmount, getMaxFactorable(state));
        facNet = facGross - krw(facGross * getFactoringFeeRate(state));
      }
    }

    const simSched = state.schedule.map((f) => ({ ...f }));
    let facRem = facGross;
    for (const f of simSched) {
      if (facRem > 0 && f.amount > 0 && (f.type === "B2C_IN" || f.type === "B2B_IN")) {
        const take = Math.min(f.amount, facRem);
        f.amount -= take;
        facRem -= take;
      }
    }

    const weeklyFixedBase = krw((diff.fixedWeeklyGross + autoSub) * stance.fixedMult);
    const monthlyUpkeep = getMonthlyProjectUpkeep(state);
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
      const isPayday = w % 4 === 0;
      const paydayOut = isPayday ? Math.max(0, staff.monthlyPayroll + (i === 1 ? 0 : extraMonthlyPay)) + monthlyUpkeep : 0;
      let vatW = 0;
      if (!vatDone && (w === 26 || w === 52) && accruedVat > 0) {
        vatW = accruedVat;
        vatDone = true;
      }
      const extraIn = i === 1 ? facNet : 0;
      const extraOut = (i === 1 ? draftDep + draftAd + draftHireFee : 0) + (draftBalWeek === w ? draftBal : 0);
      running = running + schedIn + extraIn - schedOut - weeklyFixedBase - paydayOut - vatW - extraOut;
      out.push({
        week: w,
        inflows: schedIn + extraIn,
        outflows: schedOut + weeklyFixedBase + paydayOut + vatW + extraOut,
        endingCash: running,
        isCliff: running < threshold,
        isPayday: isPayday && paydayOut > 0,
        isVat: w === 26 || w === 52,
      });
    }
    return out;
  }

  // 초안 의사결정 실시간 CFO 예상 지표 (단위 공헌이익 포함!)
  function previewDraft(state, draft) {
    const nextWeek = state.week + 1;
    const seas = getSeasonInfo(nextWeek);
    const stance = getStance(draft.stance || state.lastStance || "balanced");
    const adCh = getAdChannel(draft.adChannel || state.lastAdChannel || "search");
    const ap = computeApBudget(state, stance.id);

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

    const mktStaffBoost = state.hiredStaff.includes("marketer") ? 1.14 : 1.0;
    const liveRoas = hasProject(state, "ch_live") ? 1.18 : 1.0;
    const mktBoost = (1 + state.hero.stats.mkt * 0.09) * stance.mktMult * mktStaffBoost * liveRoas * adCh.roasMult;
    const adstockSim = adBudget * 0.91 + 0.38 * state.adstock;
    const adUnits = 62 * (1 - Math.exp(-adstockSim / 520_000)) * mktBoost;

    const refPrice = hasProject(state, "prod_pro") ? 68_000 : 59_000;
    const elast = -1.2 * stance.priceResist;
    const priceMult = Math.pow(effPrice / refPrice, elast);
    const promoMult = 1 + (promoPct / 10) * 0.22;
    const copyMult = state.modifiers.copycatWeeks > 0 ? 0.76 : 1.0;
    const diffMult = state.modifiers.diffBoostWeeks > 0 ? 1.15 : 1.0;
    const growthMult = (hasProject(state, "ch_live") ? 1.24 : 1.0) * (hasProject(state, "prod_pro") ? 1.30 : 1.0) * (state.hiredStaff.includes("marketer") ? 1.12 : 1.0);
    const ratingMult = Math.exp(0.75 * (state.rating - 4.3));

    const expB2cDemand = Math.max(
      0,
      Math.round((30 + 34 * state.awareness + adUnits) * priceMult * promoMult * copyMult * diffMult * growthMult * ratingMult * seas.mult)
    );
    const activeB2bQty = state.b2bContracts
      .filter((c) => c.status === "ACTIVE" && nextWeek >= c.startWeek && nextWeek <= c.endWeek)
      .reduce((a, c) => a + c.qtyPerWeek, 0);
    const expB2bShip = Math.min(stockAfter, activeB2bQty);
    const expB2cSold = Math.min(Math.max(0, stockAfter - expB2bShip), expB2cDemand);
    const expLost = Math.max(0, expB2cDemand - expB2cSold);

    const qaEff = (1 + state.hero.stats.qa * 0.12) * (hasProject(state, "sys_qa_jig") ? 1.30 : 1.0);
    const qaCap = Math.round(((taskTotals.qa + ap.staff.qa) / 0.16) * qaEff);
    const qaInspectEst = Math.min(uninspAfter, qaCap);

    const totalDemand = expB2cDemand + activeB2bQty;
    const weeksOfSupply = totalDemand > 0 ? stockAfter / totalDemand : null;
    const forecast = forecastSixWeeks(state, draft);
    const cliffWeek = forecast.find((f) => f.isCliff)?.week || null;
    const unitEcon = getUnitEconomics(state, effPrice);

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
      unitEcon,
      apOver: taskTotals.apUsed > ap.freeAp,
    };
  }

  // 대표가 B2B 계약 제안서를 직접 수락 / 단가 협상 / 거절 판단!
  function resolveB2bOffer(state, decision) {
    const offer = state.pendingB2bOffer;
    if (!offer) return null;
    state.pendingB2bOffer = null;
    const msgs = [];

    if (decision === "decline") {
      msgs.push("재고와 현금 흐름 보호를 위해 이번 B2B 납품 제안을 정중히 거절했습니다.");
      saveGame(state);
      return { accepted: false, msgs, leveled: [] };
    }

    let finalPrice = offer.unitPriceNet;
    if (decision === "negotiate") {
      const pSuccess = Math.min(0.80, 0.42 + state.hero.stats.b2b * 0.08);
      if (rngNext(state) < pSuccess) {
        finalPrice = krw(offer.unitPriceNet * 1.06);
        msgs.push(`협상 대성공! 도매 납품 단가를 ${finalPrice.toLocaleString()}원(+6%)으로 끌어올렸습니다!`);
      } else {
        msgs.push("아쉽게도 박 과장이 단가 인상을 거절하며 이번 건은 무산됐습니다.");
        saveGame(state);
        return { accepted: false, msgs, leveled: [] };
      }
    }

    const cid = `B2B-${state.b2bContracts.length + 1}`;
    const c = {
      id: cid,
      buyerName: offer.buyerName,
      startWeek: state.week + 1,
      endWeek: state.week + offer.weeks,
      qtyPerWeek: offer.qtyPerWeek,
      unitPriceNet: finalPrice,
      status: "ACTIVE",
    };
    state.b2bContracts.push(c);
    state.b2bPipeline *= 0.2;
    const leveled = grantXp(state, 90);
    msgs.push(`🤝 ${offer.buyerName} 계약 체결! W${c.startWeek}~W${c.endWeek} 매주 ${c.qtyPerWeek}개 납품 (${finalPrice.toLocaleString()}원/개)`);
    addMilestone(state, state.week, "🤝", `${offer.buyerName} B2B 계약 체결`, `매주 ${c.qtyPerWeek}개 × ${offer.weeks}주 (단가 ${finalPrice.toLocaleString()}원)`);
    saveGame(state);
    return { accepted: true, contract: c, msgs, leveled };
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
    if (ch.ratingDelta !== 0) state.rating = clamp(state.rating + ch.ratingDelta, 1.0, 5.0);
    if (ch.apPenalty > 0) state.nextWeekApPenalty += ch.apPenalty;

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
          if (halfBal > 0) {
            state.schedule.push({ id: "cf-sp-" + state.week, dueWeek: newPo.arrivalWeek, amount: -halfBal, type: "PO_BAL", refId: newPo.id, memo: "분할선적 잔금" });
          }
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
        if (f.type === "B2C_IN" && f.amount > 0 && f.dueWeek <= state.week + 4) f.dueWeek += shift;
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
    const stance = getStance(draft.stance || "balanced");
    const adCh = getAdChannel(draft.adChannel || "search");
    state.lastStance = stance.id;
    state.lastAdChannel = adCh.id;

    const week = state.week + 1;
    state.week = week;
    const cashStart = state.cash;
    const opStart = getOperatingProfit(state);
    const notes = [];
    const questsCleared = [];

    if (state.modifiers.copycatWeeks > 0) state.modifiers.copycatWeeks -= 1;
    if (state.modifiers.diffBoostWeeks > 0) state.modifiers.diffBoostWeeks -= 1;
    if (state.modifiers.defectSurgeWeeks > 0) state.modifiers.defectSurgeWeeks -= 1;

    // 1. 만기 입금 정산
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

    // 1b. 빠른정산(팩토링)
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

    // 2. 강제 출금 (주간 고정비 · 매 4주 현실 월급날 · 시스템 월 유지비 · PO 잔금 · 반기 부가세 · 마통 이자)
    const staff = getStaffBonuses(state);
    const autoSub = state.automationLevel >= 2 ? 33_000 : 0;
    const fixedGross = krw((diff.fixedWeeklyGross + autoSub) * stance.fixedMult);
    addLedger(state, week, "FIXED_COST", -fixedGross, `주간 기본 고정비 (${stance.name})`);
    state.pnl.fixed += krw(fixedGross / 1.09);
    state.vat.input += fixedGross - krw(fixedGross / 1.09);

    let mandCause = "주간 고정비";
    if (week % 4 === 0) {
      if (staff.monthlyPayroll > 0) {
        addLedger(state, week, "PAYROLL_MONTH", -staff.monthlyPayroll, `월급날! 팀원 ${state.hiredStaff.length}명 급여·4대보험`);
        state.pnl.payroll += staff.monthlyPayroll;
        mandCause = "직원 월급날 급여 지급";
        notes.push(`💼 월급날! 팀원 ${state.hiredStaff.length}명 월급 ${Math.round(staff.monthlyPayroll / 10000).toLocaleString()}만 원 지급 완료`);
      }
      const upkeep = getMonthlyProjectUpkeep(state);
      if (upkeep > 0) {
        addLedger(state, week, "SYS_UPKEEP", -upkeep, "월간 자동화 SaaS·쇼룸 유지비");
        state.pnl.fixed += krw(upkeep / 1.1);
        state.vat.input += upkeep - krw(upkeep / 1.1);
      }
    }

    const afterMand = [];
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
        addMilestone(state, week, "🧾", `W${week} 반기 부가세 납부 돌파`, `부가세 ${Math.round(vatDue / 10000).toLocaleString()}만 원 일괄 정산`);
      }
    }

    if (state.cash < 0 && diff.overdraftWeeklyRate > 0) {
      const interest = krw((-state.cash) * diff.overdraftWeeklyRate);
      if (interest > 0) {
        addLedger(state, week, "OD_INTEREST", -interest, "긴급 마이너스 한도 주간 이자");
        state.pnl.financing += interest;
      }
    }

    const threshold = getBankruptcyThreshold(state);
    if (state.cash < threshold) {
      state.status = "BANKRUPT";
      state.bankruptReason = { week, cause: mandCause, cashAfter: state.cash, opProfit: getOperatingProfit(state), receivables: getReceivablesTotal(state) };
      pushSnapshot(state);
      saveGame(state);
      return { week, bankrupt: true, notes, questsCleared, leveled: [], opProfitWeek: getOperatingProfit(state) - opStart, cashDelta: state.cash - cashStart };
    }

    // 3. 도착 PO 입고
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

    // 4. 팀원 채용 / 계약 종료
    for (const fid of draft.fireIds || []) {
      const idx = state.hiredStaff.indexOf(fid);
      if (idx >= 0) {
        state.hiredStaff.splice(idx, 1);
        const r = STAFF_ROSTER.find((x) => x.id === fid);
        if (r) {
          notes.push(`👋 ${r.name}(${r.role}) 계약을 종료했습니다.`);
          addMilestone(state, week, "👋", `${r.name} 계약 종료`, `${r.role} 인건비 조정`);
        }
      }
    }
    for (const hid of draft.hireIds || []) {
      const r = STAFF_ROSTER.find((x) => x.id === hid);
      if (r && !state.hiredStaff.includes(hid) && state.cash - r.hireFee >= threshold) {
        addLedger(state, week, "HIRE_FEE", -r.hireFee, `${r.name} 채용·온보딩`);
        state.pnl.fixed += r.hireFee;
        state.hiredStaff.push(hid);
        notes.push(`🎉 ${r.name}(${r.role}) 합류! 매 4주 월급날 ${Math.round(r.monthlyCost / 10000).toLocaleString()}만 원 지급.`);
        addMilestone(state, week, r.icon, `${r.name} 영입 (${r.empType})`, `월 실부담 ${Math.round(r.monthlyCost / 10000).toLocaleString()}만 원 · 팀 ${state.hiredStaff.length}인 체제`);
      }
    }

    // 5. 판매가 변경 & 신규 발주 (50/50 분할 vs 100% 선결제 5% 원가절감 협상!)
    if (draft.price) state.price = clamp(Math.round(draft.price / 500) * 500, 39_000, 99_000);
    if (draft.poQty > 0) {
      const sup = getSuppliers(state).find((s) => s.id === draft.supplierId) || getSuppliers(state)[0];
      if (draft.poQty >= sup.moq) {
        const prepay = draft.poTerms === "prepay100";
        const unitEff = prepay ? krw(sup.unitCost * 0.95) : sup.unitCost;
        const net = unitEff * draft.poQty;
        const vat = krw(net * 0.1);
        const gross = net + vat;
        const dep = prepay ? gross : krw(gross * 0.5);
        const bal = gross - dep;
        if (state.cash - dep >= threshold) {
          addLedger(state, week, "PO_DEP", -dep, `${sup.name} ${draft.poQty}개 ${prepay ? "전액 선결제(-5%)" : "선금 50%"}`);
          state.vat.input += vat;
          const poId = `PO-${week}-${state.statsLog.poCount + 1}`;
          const arrW = week + sup.lead;
          state.openPos.push({ id: poId, supplierId: sup.id, supplierName: sup.name, qty: draft.poQty, unitCost: unitEff, deposit: dep, balance: bal, arrivalWeek: arrW });
          if (bal > 0) {
            state.schedule.push({ id: `cf-${poId}`, dueWeek: arrW, amount: -bal, type: "PO_BAL", refId: poId, memo: `${sup.name} 잔금 50%` });
          }
          state.statsLog.poCount += 1;
          notes.push(`📦 ${sup.name} ${draft.poQty}개 발주 (${prepay ? "선결제 원가 -5% 절감!" : `W${arrW} 잔금`})`);
        } else {
          notes.push(`⚠️ 선금 부족(${dep.toLocaleString()}원 필요)으로 ${sup.name} 발주가 보류되었습니다.`);
        }
      }
    }

    // 6. 광고비 집행
    const stockNow = state.stockInsp + state.stockUninsp;
    let adActual = 0;
    if (draft.adBudget > 0 && stockNow > 0) {
      adActual = Math.min(draft.adBudget, Math.max(0, state.cash - threshold));
      if (adActual > 0) {
        addLedger(state, week, "AD_SPEND", -adActual, `주간 광고비 (${adCh.name})`);
        const adNet = krw(adActual / 1.1);
        state.pnl.ads += adNet;
        state.vat.input += adActual - adNet;
      }
    }

    // 7. 업무 AP + 피로도 + QA + 자동화 + 마케팅 + B2B 제안 생성
    const apBudget = computeApBudget(state, stance.id);
    state.nextWeekApPenalty = 0;
    state.fatigue = clamp(state.fatigue + stance.fatigueDelta, 0, 8);
    if (state.fatigue >= 5) notes.push(`😮‍💨 연속 야근으로 피로가 누적됐습니다! 다음 주 균형/긴축 모드로 컨디션을 회복하세요.`);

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

    // QA 검수
    const qaEff = (1 + state.hero.stats.qa * 0.12) * (hasProject(state, "sys_qa_jig") ? 1.30 : 1.0);
    const qaTotalH = hrs.qa + staffNow.qa;
    const qaCap = Math.round((qaTotalH / 0.16) * qaEff);
    const qaDone = Math.min(state.stockUninsp, qaCap);
    const qaScrapped = Math.min(qaDone, Math.round(qaDone * 0.018));
    state.stockUninsp -= qaDone;
    state.stockInsp += qaDone - qaScrapped;
    state.statsLog.qaInspectedTotal += qaDone;
    if (qaScrapped > 0) state.pnl.returnsLoss += qaScrapped * 11_000;

    // 자동화 누적
    const autoGain = hrs.auto * (1 + state.hero.stats.sys * 0.12);
    state.automationHours += autoGain;
    const newAutoLv = state.automationHours >= 100 ? 3 : state.automationHours >= 45 ? 2 : state.automationHours >= 15 ? 1 : 0;
    if (newAutoLv > state.automationLevel) {
      state.automationLevel = newAutoLv;
      notes.push(`🤖 업무 자동화 숙련 Lv.${newAutoLv} 달성! 주간 고정시간이 영구 절감됩니다.`);
    }

    // 마케팅 & 인지도
    const mktStaffBoost = state.hiredStaff.includes("marketer") ? 1.14 : 1.0;
    const liveRoas = hasProject(state, "ch_live") ? 1.18 : 1.0;
    const mktStatMult = (1 + state.hero.stats.mkt * 0.09) * stance.mktMult * mktStaffBoost * liveRoas * adCh.roasMult;
    state.adstock = krw(adActual / 1.1) + 0.36 * state.adstock;
    const adUnits = 62 * (1 - Math.exp(-state.adstock / 520_000)) * mktStatMult;
    const mktGain = 0.018 * Math.pow(Math.max(0, hrs.mkt + staffNow.mkt), 0.72) * (1 + state.hero.stats.mkt * 0.1) * adCh.awareMult;
    state.awareness = clamp(state.awareness * 0.87 + mktGain, 0, 1.05);

    // B2B 파이프라인 & 인터랙티브 계약 제안서 생성 (대표가 직접 수락·협상·거절!)
    const b2bH = hrs.b2b + staffNow.b2b;
    state.b2bPipeline = state.b2bPipeline * 0.90 + b2bH * 0.95;
    const maxB2b = state.hiredStaff.includes("ops_lead") ? 2 : 1;
    const activeB2bList = state.b2bContracts.filter((c) => c.status === "ACTIVE" && week <= c.endWeek);
    if (!state.pendingB2bOffer && activeB2bList.length < maxB2b && state.b2bPipeline >= 11 && week + 8 <= state.horizon) {
      const officeB2b = hasProject(state, "infra_office") ? 1.30 : 1.0;
      const pOffer = Math.min(0.55, 0.26 * (state.b2bPipeline / (state.b2bPipeline + 20)) * (1 + state.hero.stats.b2b * 0.1) * officeB2b);
      if (rngNext(state) < pOffer) {
        const buyers = ["성수 라이프스타일 편집샵", "오늘의집 오프라인 쇼룸", "현대백화점 팝업스토어", "기업 복지몰 납품팀"];
        const buyerName = buyers[Math.floor(rngNext(state) * buyers.length)];
        const qtyW = 36 + Math.floor(rngNext(state) * 34);
        const disc = Math.max(0.18, 0.29 - state.hero.stats.b2b * 0.01);
        const unitNet = krw((state.price / 1.1) * (1 - disc));
        state.pendingB2bOffer = {
          buyerName,
          qtyPerWeek: qtyW,
          weeks: 8,
          unitPriceNet: unitNet,
          lagWeeks: diff.b2bLag,
        };
        notes.push(`📩 ${buyerName}에서 B2B 납품 제안서가 도착했습니다! 조건을 검토해 수락·협상·거절을 결정하세요.`);
      }
    }

    // 8. 수요 & 판매 + 카본 필터 정기구독 매출(자사몰 구축 시!)
    const seas = getSeasonInfo(week);
    const promoPct = draft.promoPct || 0;
    const effPrice = Math.max(39_000, krw(state.price * (1 - promoPct / 100)));
    const refPrice = hasProject(state, "prod_pro") ? 68_000 : 59_000;
    const priceMult = Math.pow(effPrice / refPrice, -1.2 * stance.priceResist);
    const promoMult = 1 + (promoPct / 10) * 0.22;
    const copyMult = state.modifiers.copycatWeeks > 0 ? 0.76 : 1.0;
    const diffMult = state.modifiers.diffBoostWeeks > 0 ? 1.15 : 1.0;
    const growthMult = (hasProject(state, "ch_live") ? 1.24 : 1.0) * (hasProject(state, "prod_pro") ? 1.30 : 1.0) * (state.hiredStaff.includes("marketer") ? 1.12 : 1.0);
    const ratingMult = Math.exp(0.75 * (state.rating - 4.3));
    const noise = 0.87 + rngNext(state) * 0.26;

    const b2cDemand = Math.max(0, Math.round((30 + 34 * state.awareness + adUnits) * priceMult * promoMult * copyMult * diffMult * growthMult * ratingMult * seas.mult * noise));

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
      state.awareness = Math.max(0, state.awareness * 0.84);
    }

    const totalSold = b2bShipped + b2cSold;
    const fromInsp = Math.min(state.stockInsp, totalSold);
    const fromUninsp = totalSold - fromInsp;
    state.stockInsp -= fromInsp;
    state.stockUninsp -= fromUninsp;

    // 자사몰 카본 필터 리필 정기구독 매출! (누적 판매 고객 기반 반복 수익)
    let filterRevNet = 0;
    let filterGross = 0;
    if (hasProject(state, "ch_ownmall") && state.statsLog.soldTotal >= 60) {
      const subOrders = Math.round((state.statsLog.soldTotal * 0.032) * adCh.filterMult);
      filterGross = subOrders * 19_000;
      filterRevNet = krw(filterGross / 1.1);
      const filterCogs = subOrders * 5_800;
      if (filterGross > 0) {
        addLedger(state, week, "FILTER_SUB", filterGross - krw(filterGross * 0.03), `자사몰 카본필터 리필 ${subOrders}건 즉시결제`);
        state.pnl.revenueNet += filterRevNet;
        state.pnl.filterRevNet += filterRevNet;
        state.pnl.cogs += filterCogs;
        state.vat.output += filterGross - filterRevNet;
        notes.push(`♻️ 카본필터 정기구독 ${subOrders}건 (+${Math.round(filterGross / 10000).toLocaleString()}만 원 즉시 입금!)`);
      }
    }

    // 매출·수수료·물류·반품 기장
    const ue = getUnitEconomics(state, effPrice);
    const b2cGross = b2cSold * effPrice;
    const b2cNet = krw(b2cGross / 1.1);
    const feeNet = krw(b2cGross * ue.feeRate);
    const shipNet = b2cSold * ue.shipUnit + b2bShipped * 1_700;

    let baseDefRate = Math.max(0.007, 0.028 * (1 - state.hero.stats.qa * 0.04));
    if (hasProject(state, "sys_qa_jig")) baseDefRate *= 0.65;
    if (state.hiredStaff.includes("qa_inspector")) baseDefRate *= 0.80;
    if (state.modifiers.defectSurgeWeeks > 0) baseDefRate *= 2.2;

    const defectsShipped = fromUninsp * baseDefRate + fromInsp * 0.003;
    const returnQty = Math.round(b2cSold * 0.024 + defectsShipped * 0.72);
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

    // 9. CS 백로그 및 평점 업데이트
    const csBotBonus = hasProject(state, "sys_csbot") ? 1.40 : 1.0;
    const newTickets = Math.round(totalSold * 0.12 + defectsShipped * 2.8);
    const csCleared = Math.floor(((hrs.cs + staffNow.cs) * csBotBonus) / 0.35);
    state.csBacklog = Math.max(0, state.csBacklog + newTickets - csCleared);
    const newReviews = Math.max(0, Math.round(b2cSold * 0.08));
    if (newReviews > 0) {
      const score = clamp(4.52 - (defectsShipped / Math.max(1, totalSold)) * 17 - (state.csBacklog > 15 ? 0.24 : 0), 2.5, 5.0);
      state.rating = clamp((state.rating * (state.reviews + 10) + score * newReviews) / (state.reviews + 10 + newReviews), 1.0, 5.0);
      state.reviews += newReviews;
    }
    if (stance.ratingDrift) state.rating = clamp(state.rating + stance.ratingDrift, 1.0, 5.0);
    if (hasProject(state, "infra_office") && state.rating < 4.15) state.rating = 4.15;
    if (promoPct >= 30) state.rating = clamp(state.rating - 0.03, 1.0, 5.0);

    // 10. XP + 퀘스트 + 기업 성장 단계 상승 판정!
    const weekRevNet = b2cNet + b2bRevNet + filterRevNet;
    const opWeek = getOperatingProfit(state) - opStart;
    let totalXp = 20 + taskXp + Math.min(50, Math.floor(totalSold / 3)) + (opWeek > 0 ? 25 : 0);

    const repSummary = {
      week,
      b2cDemand,
      b2cSold,
      b2cLost,
      b2bShipped,
      revenueNetWeek: weekRevNet,
      opProfitWeek: opWeek,
      cashEnd: state.cash,
      netWorthEnd: computeNetWorth(state),
      qaHours: hrs.qa + staffNow.qa,
      mktHours: hrs.mkt + staffNow.mkt,
      autoHours: hrs.auto,
    };

    state.history.push(repSummary);
    const curStage = getCompanyStage(state);
    if (curStage.stage > state.highestStage) {
      state.highestStage = curStage.stage;
      totalXp += 140;
      notes.push(`🌟 기업 성장 단계 돌파! [${curStage.name}] 달성 (+140 XP)`);
      addMilestone(state, week, "📈", `${curStage.name} 돌파!`, `월환산 매출 ${Math.round(curStage.monthlyRev / 10000).toLocaleString()}만 원 달성`);
    }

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

    // 11. 돌발 위기 배틀 트리거
    let triggeredCrisis = null;
    if (week < state.horizon && !state.pendingCrisis) {
      const canFire = (cid, cool) => !state.firedCrises[cid] || (week - state.firedCrises[cid] >= cool);
      if (week >= 8 && state.statsLog.soldTotal >= 140 && !state.firedCrises.copycat_entry && rngNext(state) < 0.24) {
        triggeredCrisis = "copycat_entry";
      } else if (week >= 4 && state.openPos.length > 0 && canFire("factory_delay", 14) && rngNext(state) < 0.14) {
        triggeredCrisis = "factory_delay";
      } else if (week >= 7 && fromUninsp >= 22 && canFire("defect_surge", 15) && rngNext(state) < 0.18) {
        triggeredCrisis = "defect_surge";
      } else if (week >= 9 && (state.csBacklog >= 18 || b2cLost >= 35) && canFire("settlement_hold", 16) && rngNext(state) < 0.18) {
        triggeredCrisis = "settlement_hold";
      }
      if (triggeredCrisis) {
        state.pendingCrisis = triggeredCrisis;
        state.firedCrises[triggeredCrisis] = week;
      }
    }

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
      revenueNetWeek: weekRevNet,
      opProfitWeek: opWeek,
      cashDelta: state.cash - cashStart,
      xpGained: totalXp,
      leveled,
      questsCleared,
      triggeredCrisis,
      hasB2bOffer: Boolean(state.pendingB2bOffer),
      notes,
    };
  }

  function saveGame(state) {
    try { localStorage.setItem(SAVE_KEY, JSON.stringify(state)); } catch (_) {}
  }

  function loadGame() {
    try {
      const raw = localStorage.getItem(SAVE_KEY);
      if (!raw) return null;
      return JSON.parse(raw);
    } catch (_) { return null; }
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
    const stage = getCompanyStage(state);
    const staff = getStaffBonuses(state);
    const rec = getReceivablesTotal(state);
    const maxFac = getMaxFactorable(state);
    const nextPayWeeks = 4 - (state.week % 4);

    if (draftPreview && draftPreview.cliffWeek) {
      list.push({
        id: "cfo",
        name: "민수 세무사",
        role: "전담 CFO",
        mood: "panic",
        text: `대표님 비상! W${draftPreview.cliffWeek}에 현금 절벽 경보! ${maxFac > 0 ? `발주·재무에서 빠른정산(최대 ${Math.floor(maxFac / 10000).toLocaleString()}만)이나 긴축 모드로 방어하세요!` : "발주나 지출을 조절해야 합니다!"}`,
      });
    } else if (staff.monthlyPayroll > 0 && nextPayWeeks === 1) {
      list.push({
        id: "cfo",
        name: "민수 세무사",
        role: "전담 CFO",
        mood: "warn",
        text: `다음 주(W${state.week + 1})는 월급날입니다! 팀원 급여·4대보험 ${Math.round(staff.monthlyPayroll / 10000).toLocaleString()}만 원이 일괄 출금되니 현금을 꼭 챙기세요!`,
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
        role: stage.badge,
        mood: "happy",
        text: `${state.hero.name}님! 월매출 페이스 ${Math.round(stage.monthlyRev / 10000).toLocaleString()}만 · 미수금 ${Math.floor(rec / 10000).toLocaleString()}만입니다. 여건이 되면 '구축·팀원'에서 자동화나 자사몰 투자도 검토해 보세요!`,
      });
    }

    // 구축 가능한 신규 프로젝트 알림!
    const readyBuild = BUILD_PROJECTS.find((p) => !hasProject(state, p.id) && p.checkReq(state) && state.cash >= p.cost + 2_000_000);
    if (readyBuild) {
      list.push({
        id: "hero",
        name: state.hero.name,
        role: `Lv.${state.hero.level} ${job.title}`,
        mood: "happy",
        text: `여건이 갖춰졌어! '${readyBuild.name}'(${Math.round(readyBuild.cost / 10000)}만)을 지금 구축할지, 현금을 아낄지 판단해 보자!`,
      });
    }

    if (state.stockInsp + state.stockUninsp === 0 && state.openPos.length === 0) {
      list.push({
        id: "factory",
        name: "김 공장장",
        role: "화성 OEM 공장",
        mood: "warn",
        text: "창고가 텅 비었어요! '발주·재무'에서 50/50 분할 발주나 전액 선결제(-5% 할인)로 발주를 넣어 보세요!",
      });
    } else if (state.openPos.length > 0) {
      const p = state.openPos[0];
      list.push({
        id: p.supplierId === "factory_fast" ? "fast_factory" : "factory",
        name: p.supplierId === "factory_fast" ? "최 사장" : "김 공장장",
        role: p.supplierName,
        mood: "normal",
        text: `주문하신 ${p.qty}개 생산 순항 중! W${p.arrivalWeek} 입고 예정${p.balance > 0 ? ` (잔금 ${Math.floor(p.balance / 10000).toLocaleString()}만)` : " (전액 선결제 완료)"}입니다!`,
      });
    }

    if (state.hero.statPoints > 0) {
      list.push({
        id: "hero",
        name: state.hero.name,
        role: `Lv.${state.hero.level} ${job.title}`,
        mood: "happy",
        text: `미사용 스탯 포인트가 ${state.hero.statPoints}점 있어요! '구축·팀원 → 캐릭터 스탯'에서 내 사업가 능력치를 찍어 보자!`,
      });
    }

    return list;
  }

  return {
    DIFFICULTIES,
    JOB_CLASSES,
    COMPANY_STAGES,
    STANCES,
    AD_CHANNELS,
    STAT_DEFS,
    TASKS,
    STAFF_ROSTER,
    BUILD_PROJECTS,
    MAIN_QUESTS,
    CRISES,
    hasProject,
    xpRequiredForLevel,
    getJobClass,
    getMonthlyRevenuePace,
    getCompanyStage,
    getSeasonInfo,
    getEffectiveOverdraftLimit,
    getBankruptcyThreshold,
    getFactoringFeeRate,
    getSuppliers,
    getStaffBonuses,
    getMonthlyProjectUpkeep,
    getReceivablesTotal,
    getMaxFactorable,
    getVatPayable,
    computeNetWorth,
    computeApBudget,
    getUnitEconomics,
    getOperatingProfit,
    getSideQuestById,
    getActiveMainQuest,
    forecastSixWeeks,
    previewDraft,
    createNewGame,
    runWeek,
    buildProject,
    resolveB2bOffer,
    resolveCrisisChoice,
    allocateStat,
    rewindToWeek,
    saveGame,
    loadGame,
    buildDialogues,
  };
})();
