# WeeklyAction 입력의 V01~V06b 규칙(D2 선택지 잔고 차단 포함)을 검증하는 모듈
from __future__ import annotations

from bizsim.core.config.models import Config
from bizsim.core.errors import ValidationIssue
from bizsim.core.money import krw
from bizsim.core.preview import preview_week
from bizsim.core.state.action import WeeklyAction
from bizsim.core.state.company import CompanyState, RunStatus
from bizsim.core.systems import procurement


def validate_action(
    state: CompanyState,
    action: WeeklyAction,
    config: Config,
) -> list[ValidationIssue]:
    """의사결정 입력의 유효성을 검증하고 오류/경고 목록을 반환한다."""
    issues: list[ValidationIssue] = []

    # V01: 상태 및 주차 확인
    if state.status != RunStatus.RUNNING:
        issues.append(
            ValidationIssue("V01", "status", f"이미 종료된 게임 상태({state.status.value})입니다.")
        )
        return issues
    expected_week = state.week + 1
    if action.week != expected_week:
        issues.append(
            ValidationIssue("V01", "week", f"기대 주차({expected_week})와 입력 주차({action.week})가 다릅니다.")
        )
        return issues

    preview = preview_week(state, config)

    # V02: 시간 배분 검증
    t = action.time
    for fname, val in (
        ("time.qa", t.qa),
        ("time.cs", t.cs),
        ("time.marketing", t.marketing),
        ("time.b2b", t.b2b),
        ("time.automation", t.automation),
    ):
        if val < 0:
            issues.append(ValidationIssue("V02", fname, "시간 배분은 0 이상이어야 합니다."))
    eps = 1e-9
    if t.total() > preview.allocatable_hours + eps:
        issues.append(
            ValidationIssue(
                "V02",
                "time",
                f"배분 시간 합계({t.total()}h)가 가용 시간({preview.allocatable_hours:.2f}h)을 초과했습니다.",
            )
        )

    # V03: 판매가 범위·단위 검증
    if action.price is not None:
        prod = config.scenario.product
        if not (prod.min_price <= action.price <= prod.max_price):
            issues.append(
                ValidationIssue(
                    "V03",
                    "price",
                    f"판매가({action.price:,}원)는 {prod.min_price:,}~{prod.max_price:,}원 범위여야 합니다.",
                )
            )
        elif action.price % prod.price_step != 0:
            issues.append(
                ValidationIssue(
                    "V03",
                    "price",
                    f"판매가({action.price:,}원)는 {prod.price_step:,}원 단위여야 합니다.",
                )
            )

    # V03b: 재고 떨이 프로모션 할인율 검증
    if action.promo_discount_pct != 0:
        promo_cfg = config.balance.promotion
        if not promo_cfg.enabled:
            issues.append(
                ValidationIssue("V03", "promo_discount_pct", "현재 시나리오에서는 떨이 프로모션을 지원하지 않습니다.")
            )
        elif action.promo_discount_pct not in promo_cfg.allowed_discounts:
            issues.append(
                ValidationIssue(
                    "V03",
                    "promo_discount_pct",
                    f"허용되지 않는 프로모션 할인율({action.promo_discount_pct}%)입니다.",
                )
            )

    # V04: 광고비, 빠른정산(팩토링) 및 발주 MOQ/공급사 검증
    if action.ad_budget < 0:
        issues.append(ValidationIssue("V04", "ad_budget", "광고비는 0 이상이어야 합니다."))

    fin_cfg = config.scenario.financing
    factoring_net_in = 0
    if action.factoring_amount < 0:
        issues.append(ValidationIssue("V04", "factoring_amount", "빠른정산 신청 금액은 0 이상이어야 합니다."))
    elif action.factoring_amount > 0:
        if not fin_cfg.factoring_enabled:
            issues.append(
                ValidationIssue("V04", "factoring_amount", "현재 시나리오에서는 미수금 빠른정산(팩토링)이 비활성화되어 있습니다.")
            )
        elif action.factoring_amount > preview.max_factorable_amount:
            issues.append(
                ValidationIssue(
                    "V04",
                    "factoring_amount",
                    f"빠른정산 신청액({action.factoring_amount:,}원)이 한도({preview.max_factorable_amount:,}원)를 초과했습니다.",
                )
            )
        else:
            fac_fee = krw(action.factoring_amount * fin_cfg.factoring_fee_rate)
            factoring_net_in = action.factoring_amount - fac_fee

    total_po_deposit = 0
    for idx, req in enumerate(action.purchase_orders):
        supplier = config.scenario.get_supplier(req.supplier_id)
        if supplier is None:
            issues.append(
                ValidationIssue("V04", f"purchase_orders[{idx}].supplier_id", f"존재하지 않는 공급사: {req.supplier_id}")
            )
            continue
        if req.qty < supplier.moq:
            issues.append(
                ValidationIssue(
                    "V04",
                    f"purchase_orders[{idx}].qty",
                    f"발주 수량({req.qty})이 최소 발주량 MOQ({supplier.moq}) 미만입니다.",
                )
            )
            continue
        neg_cost = req.negotiated_terms.unit_cost_net if req.negotiated_terms else None
        _, _, _, dep_amt, _, _, _ = procurement.estimate_po_amounts(supplier, req.qty, config, neg_cost)
        total_po_deposit += dep_amt

    # V04b: 팀원 채용·해고 유효성 및 채용비 합산
    total_hire_fee = 0
    for rid in action.fire_staff:
        if rid not in state.hired_staff:
            issues.append(ValidationIssue("V04", "fire_staff", f"재직 중이 아닌 팀원은 계약 종료할 수 없습니다: {rid}"))
    for rid in action.hire_staff:
        role = config.scenario.get_staff_role(rid)
        if role is None:
            issues.append(ValidationIssue("V04", "hire_staff", f"존재하지 않는 팀원 역할입니다: {rid}"))
        elif rid in state.hired_staff and rid not in action.fire_staff:
            issues.append(ValidationIssue("V04", "hire_staff", f"이미 재직 중인 팀원입니다: {role.name}"))
        else:
            total_hire_fee += role.hire_fee_net

    # V06 & V06B(D2): 미결 이벤트 선택지 검증
    dp_map = {dp.instance_id: dp for dp in preview.pending_decisions}
    seen_instances: list[str] = []
    decision_cash_delta = 0

    for idx, resp in enumerate(action.decisions):
        if resp.instance_id in seen_instances:
            issues.append(
                ValidationIssue("V06", f"decisions[{idx}]", f"중복된 이벤트 응답: {resp.instance_id}")
            )
            continue
        seen_instances.append(resp.instance_id)
        dp = dp_map.get(resp.instance_id)
        if dp is None:
            issues.append(
                ValidationIssue("V06", f"decisions[{idx}]", f"미결 상태가 아닌 이벤트: {resp.instance_id}")
            )
            continue
        matched_choice = None
        for ch in dp.choices:
            if ch.choice_id == resp.choice_id:
                matched_choice = ch
                break
        if matched_choice is None:
            issues.append(
                ValidationIssue(
                    "V06",
                    f"decisions[{idx}].choice_id",
                    f"유효하지 않은 선택지({resp.choice_id})입니다.",
                )
            )
            continue
        if matched_choice.blocked_by_cash:
            issues.append(
                ValidationIssue(
                    "V06B",
                    f"decisions[{idx}].choice_id",
                    (
                        f"선택지 '{matched_choice.label}'는 예상 현금효과({matched_choice.estimated_cash_delta:,}원)로 "
                        f"잔고가 부족해 선택할 수 없습니다. 실행 가능한 다른 선택지를 고르세요."
                    ),
                )
            )
        decision_cash_delta += matched_choice.estimated_cash_delta

    for dp in preview.pending_decisions:
        if dp.instance_id not in seen_instances and dp.deadline_week <= action.week:
            issues.append(
                ValidationIssue(
                    "V06",
                    f"decisions.{dp.instance_id}",
                    f"기한 도래 이벤트({dp.instance_id}) 응답 누락. 기본 선택({dp.default_choice})이 적용됩니다.",
                    severity="warning",
                )
            )
            for ch in dp.choices:
                if ch.choice_id == dp.default_choice:
                    decision_cash_delta += ch.estimated_cash_delta
                    break

    # V05: 자발적 지출(발주 선금 + 광고비) 잔고 한도 검증
    effective_ad = (
        0
        if (preview.sellable_stock_after_arrival == 0 and config.balance.ads.auto_pause_on_stockout)
        else max(0, action.ad_budget)
    )
    voluntary_total = total_po_deposit + effective_ad + total_hire_fee
    will_survive_s3 = (preview.cash_after_mandatory + factoring_net_in) >= config.scenario.bankruptcy.threshold
    if voluntary_total > 0 and will_survive_s3:
        cash_available = preview.cash_after_mandatory + factoring_net_in + decision_cash_delta
        threshold = config.scenario.bankruptcy.threshold
        if cash_available - voluntary_total < threshold:
            issues.append(
                ValidationIssue(
                    "V05",
                    "voluntary_outflow",
                    (
                        f"자발적 지출 합계(선금 {total_po_deposit:,}원 + 광고 {effective_ad:,}원 + 채용비 {total_hire_fee:,}원 = {voluntary_total:,}원)가 "
                        f"가용 여력({cash_available - threshold:,}원)을 초과합니다."
                    ),
                )
            )

    return issues
