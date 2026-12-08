"""문제 2 회원가 — 재현 테스트(고치기 전에는 실패가 정상, 고친 뒤 통과).

맞다고 보는 금액은 업무 규칙(docs/rules-2.md P2 · 제약 1 · 2)으로 계산한 값이다. 지금 화면 값을 정답으로 쓰지 않는다.
"""

from django.test import TestCase, override_settings

from catalog.tests.factories import make_category, make_product
from catalog.tests.pricing_flow import screen_prices
from harness.problems.p2_member_price import follow_report, source_report


class MemberPriceProblem(TestCase):
    def setUp(self):
        bread = make_category("하드빵", "hard", display_order=1)
        make_product("호두 깜빠뉴", bread, price=4350, slug="walnut-campagne")

    # 장바구니 단가도 상세 화면의 회원가와 같다
    def test_c1_cart_unit_equals_detail(self):
        seen = screen_prices(self.client, "walnut-campagne", quantity=2, tier="gold")
        # 4,350 × 90 ÷ 100 = 3,915 → 버림 → 3,910원, 3,910 × 2 = 7,820원
        self.assertEqual(seen["detail"], "3,910원", f"상세 회원가가 규칙과 다르다 : {seen}")
        self.assertEqual(seen["cart_unit"], seen["detail"],
                         f"장바구니 단가 {seen['cart_unit']}가 상세 회원가 {seen['detail']}와 다르다")
        self.assertEqual((seen["cart_total"], seen["order_total"]), ("7,820원", "7,820원"),
                         f"장바구니 합계 {seen['cart_total']} · 주문 금액 {seen['order_total']}은 7,820원이어야 한다")

    # 할인율 설정만 바꾸면 다섯 화면이 모두 따라간다
    def test_g1_all_screens_follow_rate_setting(self):
        # 15%: 4,350 × 85 ÷ 100 = 3,697.5 → 버림 → 3,690원, 배너 「골드 회원 15% 할인」
        with override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 15}):
            report = follow_report(screen_prices(self.client, "walnut-campagne", quantity=2, tier="gold"))
        not_following = {name: value for name, (ok, value) in report.items() if not ok}
        self.assertEqual(not_following, {}, f"할인율 15%를 따르지 않는 화면 {len(not_following)}/5 : {not_following}")

    # 할인율은 설정 한 곳에서만 읽고, 화면 코드에 숫자를 적지 않는다
    def test_g2_rate_read_once_no_literals(self):
        found = source_report()
        self.assertEqual(len(found["setting_reads"]), 1, f"설정 참조는 1곳이어야 한다 : {found['setting_reads']}")
        self.assertEqual(found["literals"], [], f"화면 코드의 할인 숫자 · 문구 하드코딩 : {found['literals']}")
