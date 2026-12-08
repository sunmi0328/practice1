"""문제 2 회원가 — 회귀 테스트(지킬 기능: 고치기 전후 모두 통과).

맞다고 보는 금액은 업무 규칙(docs/rules-2.md P1~P4, 설정 할인율 골드 10%)으로 계산한 값이다.
화면은 사용자가 보는 글자로 읽는다(catalog/tests/pricing_flow.py).
"""

import re

from django.test import TestCase

from catalog.models import Order
from catalog.tests.factories import make_category, make_product
from catalog.tests.pages import read_rows
from catalog.tests.pricing_flow import screen_prices, set_tier


def _text(html, element_id):
    m = re.search(rf'id="{element_id}"[^>]*>(.*?)</', html, flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", "", m.group(1)).split()) if m else ""


def _line_rows(html):
    """장바구니 · 주문 완료 표의 행(data-line)을 {slug: 행}으로 읽는다."""
    return {row["slug"]: row for row in read_rows(html.replace("<tr data-line=", "<tr data-product="))}


def cart_and_order(client, tier, items):
    """여러 상품을 담고(items = [(slug, 수량), ...]) 장바구니와 주문 완료 화면에 보이는 금액을 읽는다."""
    set_tier(client, tier)
    client.post("/cart/clear/")
    for slug, quantity in items:
        client.post(f"/cart/add/{slug}/", {"quantity": quantity})
    cart = client.get("/cart/").content.decode("utf-8")
    order = client.post("/order/", follow=True).content.decode("utf-8")
    return {
        "cart_rows": _line_rows(cart),
        "cart_total": _text(cart, "cart-total"),
        "order_rows": _line_rows(order),
        "order_total": _text(order, "order-total"),
    }


def banner_on(client, url):
    return _text(client.get(url).content.decode("utf-8"), "member-banner")


class MemberPriceFeatures(TestCase):
    def setUp(self):
        self.bread = make_category("식빵", "bread", display_order=1)

    # 일반 등급에는 모든 화면에서 정가가 보인다
    def test_p1_basic_sees_list_price_same_product_as_gold(self):
        make_product("호두 깜빠뉴", self.bread, price=4350, slug="walnut")
        basic = screen_prices(self.client, "walnut", quantity=1, tier="basic")
        # 일반: 정가 4,350원 그대로
        self.assertEqual((basic["list"], basic["detail"]), ("4,350원", "4,350원"),
                         f"일반 등급 목록 · 상세는 정가 4,350원이어야 한다 : {basic}")
        gold = screen_prices(self.client, "walnut", quantity=1, tier="gold")
        # 골드: 4,350 × 90 ÷ 100 = 3,915 → 10원 미만 버림 → 3,910원 (같은 상품이 등급에 따라 갈린다)
        self.assertEqual((gold["list"], gold["detail"]), ("3,910원", "3,910원"),
                         f"같은 상품을 골드로 보면 3,910원이어야 한다 : {gold}")

    # 일반 등급에는 모든 화면에서 정가가 보인다
    def test_p1_basic_all_screens_list_price_4350(self):
        make_product("호두 깜빠뉴", self.bread, price=4350, slug="walnut")
        seen = screen_prices(self.client, "walnut", quantity=2, tier="basic")
        # 단가 4,350원, 줄 금액 · 합계 4,350 × 2 = 8,700원, 배너 없음
        expected = {"list": "4,350원", "detail": "4,350원", "cart_unit": "4,350원", "cart_line": "8,700원",
                    "cart_total": "8,700원", "order_unit": "4,350원", "order_total": "8,700원", "banner": ""}
        self.assertEqual(seen, expected, "일반 등급(정가 4,350원 2개)은 모든 화면이 정가여야 한다")

    # 일반 등급에는 모든 화면에서 정가가 보인다
    def test_p1_basic_keeps_odd_last_digit(self):
        # 경계: 일의 자리가 0이 아닌 정가. 할인율 0에도 10원 미만을 버리면 4,350원으로 깎인다
        make_product("끝자리 식빵", self.bread, price=4355, slug="odd")
        seen = screen_prices(self.client, "odd", quantity=2, tier="basic")
        # 단가 4,355원, 줄 금액 · 합계 4,355 × 2 = 8,710원, 배너 없음
        expected = {"list": "4,355원", "detail": "4,355원", "cart_unit": "4,355원", "cart_line": "8,710원",
                    "cart_total": "8,710원", "order_unit": "4,355원", "order_total": "8,710원", "banner": ""}
        self.assertEqual(seen, expected, "일반 등급(정가 4,355원 2개)은 끝자리까지 정가 그대로여야 한다")

    # 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다
    def test_p2_gold_floor_4350(self):
        make_product("호두 깜빠뉴", self.bread, price=4350, slug="walnut")
        seen = screen_prices(self.client, "walnut", quantity=1, tier="gold")
        # 4,350 × 90 ÷ 100 = 3,915 → 버림 → 3,910원 (반올림이면 3,920원). 장바구니 칸은 재현 테스트 C1이 본다
        got = {k: seen[k] for k in ("list", "detail", "order_unit")}
        self.assertEqual(got, {"list": "3,910원", "detail": "3,910원", "order_unit": "3,910원"},
                         "골드 4,350원 → 3,910원(10원 미만 버림)이어야 한다")

    # 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다
    def test_p2_gold_no_remainder_5000(self):
        make_product("버터 식빵", self.bread, price=5000, slug="butter")
        seen = screen_prices(self.client, "butter", quantity=1, tier="gold")
        # 5,000 × 90 ÷ 100 = 4,500 → 버릴 끝자리 없음 → 4,500원
        got = {k: seen[k] for k in ("list", "detail", "cart_unit", "order_unit")}
        self.assertEqual(got, {k: "4,500원" for k in got}, "골드 5,000원 → 모든 화면 4,500원이어야 한다")

    # 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다
    def test_p2_gold_floor_2990(self):
        make_product("우유 식빵", self.bread, price=2990, slug="milk")
        seen = screen_prices(self.client, "milk", quantity=1, tier="gold")
        # 2,990 × 90 ÷ 100 = 2,691 → 버림 → 2,690원
        got = {k: seen[k] for k in ("list", "detail", "cart_unit", "order_unit")}
        self.assertEqual(got, {k: "2,690원" for k in got}, "골드 2,990원 → 모든 화면 2,690원이어야 한다")

    # 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다
    def test_p3_line_and_total_on_cart_and_order(self):
        make_product("버터 식빵", self.bread, price=5000, slug="butter")
        make_product("우유 식빵", self.bread, price=2990, slug="milk")
        seen = cart_and_order(self.client, "gold", [("butter", 3), ("milk", 2)])
        # 4,500 × 3 = 13,500원, 2,690 × 2 = 5,380원, 합계 13,500 + 5,380 = 18,880원
        for where in ("cart_rows", "order_rows"):
            rows = seen[where]
            self.assertEqual((rows["butter"]["line_total"], rows["milk"]["line_total"]), ("13,500원", "5,380원"),
                             f"{where} 줄 금액은 단가 × 수량이어야 한다 : {rows}")
        self.assertEqual((seen["cart_total"], seen["order_total"]), ("18,880원", "18,880원"),
                         "장바구니 합계 · 주문 금액은 줄 금액의 합 18,880원이어야 한다")

    # 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다
    def test_p3_order_saved_as_cart(self):
        make_product("버터 식빵", self.bread, price=5000, slug="butter")
        make_product("우유 식빵", self.bread, price=2990, slug="milk")
        cart_and_order(self.client, "gold", [("butter", 3), ("milk", 2)])
        order = Order.objects.get()
        saved = {line.product.slug: (line.unit_price, line.quantity, line.line_total) for line in order.lines.all()}
        # 저장된 주문 줄: (4,500, 3, 13,500) · (2,690, 2, 5,380), 주문 금액 18,880
        self.assertEqual(saved, {"butter": (4500, 3, 13500), "milk": (2690, 2, 5380)}, "저장된 주문 줄이 규칙과 다르다")
        self.assertEqual(order.total, 18880, "저장된 주문 금액은 줄 금액의 합 18,880원이어야 한다")

    # 헤더 배너의 할인율은 실제로 적용하는 할인율과 같다
    def test_p4_banner_gold_shows_applied_rate(self):
        make_product("호두 깜빠뉴", self.bread, price=4350, slug="walnut")
        set_tier(self.client, "gold")
        # 설정 골드 10% → 「골드 회원 10% 할인」 (머리글이라 모든 화면에 같다)
        for url in ("/products/walnut/", "/products/", "/cart/"):
            self.assertEqual(banner_on(self.client, url), "골드 회원 10% 할인", f"{url} 배너가 적용 할인율과 다르다")

    # 헤더 배너의 할인율은 실제로 적용하는 할인율과 같다
    def test_p4_banner_absent_for_basic(self):
        make_product("호두 깜빠뉴", self.bread, price=4350, slug="walnut")
        set_tier(self.client, "basic")
        for url in ("/products/walnut/", "/products/", "/cart/"):
            self.assertEqual(banner_on(self.client, url), "", f"일반 등급인데 {url}에 배너가 보인다")
