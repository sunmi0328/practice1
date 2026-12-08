"""문제 1 상품 목록 — 회귀 테스트(지킬 기능: 고치기 전후 모두 통과).

맞다고 보는 값은 업무 규칙(docs/rules-1.md R1~R7)으로 계산한 값이다. 화면은 사용자가 보는 글자로 읽는다.
"""

import re

from django.test import TestCase

from catalog.models import Review, Stock
from catalog.tests.factories import make_category, make_product, make_store
from catalog.tests.pages import by_name, names, read_rows

LIST = "/products/"
DETAIL_RATING = re.compile(r"<h2>리뷰\s*<span[^>]*>(.*?)</span>", re.S)


def detail_rating(client, slug):
    """상품 상세 화면의 리뷰 머리에 보이는 별점 글자."""
    found = DETAIL_RATING.search(client.get(f"/products/{slug}/").content.decode("utf-8"))
    return " ".join(found.group(1).split()) if found else None


class ProductListFeatures(TestCase):
    def rows(self, url=LIST):
        return read_rows(self.client.get(url).content)

    # 판매 중인 상품만 목록에 보인다
    def test_r1_only_active_products(self):
        cake = make_category("케이크", "cake", display_order=1)
        for name in ["가 케이크", "나 케이크", "다 케이크"]:
            make_product(name, cake)
        make_product("판매중지 케이크", cake, is_active=False)
        rows = self.rows()
        self.assertEqual(len(rows), 3, f"판매 중 3개 + 판매 중지 1개 → 3줄이어야 하는데 {len(rows)}줄 : {names(rows)}")
        self.assertNotIn("판매중지 케이크", names(rows), "판매 중지 상품이 목록에 보인다")

    # 판매 중인 상품만 목록에 보인다
    def test_r1_only_active_products_in_category(self):
        cake = make_category("케이크", "cake", display_order=1)
        bread = make_category("식빵", "bread", display_order=2)
        make_product("가 케이크", cake)
        make_product("나 케이크", cake)
        make_product("판매중지 케이크", cake, is_active=False)
        make_product("우유 식빵", bread)
        rows = self.rows(f"{LIST}?category=cake")
        self.assertEqual(names(rows), ["가 케이크", "나 케이크"],
                         f"케이크 종류(판매 중 2개)만 2줄이어야 하는데 {len(rows)}줄 : {names(rows)}")

    # 종류 순서대로, 같은 종류 안에서는 상품명 가나다순으로 나열한다
    def test_r2_category_order_then_name(self):
        # 표시 순서(케이크 1, 식빵 2)는 종류 이름순(식빵 < 케이크)과 반대, 상품은 이름순과 다르게 넣는다
        bread = make_category("식빵", "bread", display_order=2)
        cake = make_category("케이크", "cake", display_order=1)
        make_product("우유 식빵", bread)
        make_product("호두 롤", cake)
        make_product("녹차 롤", cake)
        rows = self.rows()
        self.assertEqual(names(rows), ["녹차 롤", "호두 롤", "우유 식빵"],
                         f"순서가 규칙과 다르다 : {names(rows)}")

    # 종류 순서대로, 같은 종류 안에서는 상품명 가나다순으로 나열한다 (종류 칸에 상품의 종류 이름이 보인다)
    def test_r2_category_column(self):
        bread = make_category("식빵", "bread", display_order=2)
        cake = make_category("케이크", "cake", display_order=1)
        make_product("우유 식빵", bread)
        make_product("호두 롤", cake)
        rows = by_name(self.rows())
        self.assertEqual(rows["호두 롤"]["category"], "케이크", "종류 칸이 상품의 종류와 다르다")
        self.assertEqual(rows["우유 식빵"]["category"], "식빵", "종류 칸이 상품의 종류와 다르다")

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다
    def test_r3_ingredients_three_and_four(self):
        cake = make_category("케이크", "cake")
        make_product("재료 3개", cake, ingredients=["호두", "버터", "밀가루"])
        make_product("재료 4개", cake, ingredients=["호두", "설탕", "버터", "밀가루"])
        rows = by_name(self.rows())
        self.assertEqual(rows["재료 3개"]["ingredients"], "밀가루, 버터, 호두", "재료 3개는 줄이지 않고 가나다순으로 모두 보여야 한다")
        self.assertEqual(rows["재료 4개"]["ingredients"], "밀가루, 버터, 설탕 외 1개", "재료 4개는 가나다순 3개 + 「외 1개」여야 한다")

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다
    def test_r3_ingredients_rule_example(self):
        cake = make_category("케이크", "cake")
        make_product("재료 5개", cake, ingredients=["호두", "버터", "밀가루", "설탕", "달걀"])
        row = by_name(self.rows())["재료 5개"]
        self.assertEqual(row["ingredients"], "달걀, 밀가루, 버터 외 2개", "재료 5개 → 가나다순 3개 + 「외 2개」")

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_stock_sums_open_stores_only(self):
        cake = make_category("케이크", "cake")
        main, gangnam = make_store("본점"), make_store("강남점")
        suwon = make_store("수원점", is_open=False)
        # 리뷰 3개: 재고와 리뷰를 한 번에 JOIN하면 합이 리뷰 수만큼 부풀려지는 실수를 잡는다
        make_product("호두 롤", cake, stocks=[(main, 3), (gangnam, 4), (suwon, 10)], reviews=[5, 5, 5])
        row = by_name(self.rows())["호두 롤"]
        self.assertEqual(row["stock"], "7개", f"본점 3 + 강남점 4 = 7개(수원점 휴업 10 제외)인데 {row['stock']}")

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_closed_store_only_is_soldout(self):
        cake = make_category("케이크", "cake")
        suwon = make_store("수원점", is_open=False)
        make_product("휴업 매장 재고만", cake, stocks=[(suwon, 5)])
        row = by_name(self.rows())["휴업 매장 재고만"]
        self.assertEqual(row["stock"], "품절", f"영업 매장 0 + 휴업 매장 5 → 품절인데 {row['stock']}")

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_soldout_boundary_zero_and_one(self):
        cake = make_category("케이크", "cake")
        main = make_store("본점")
        make_product("재고 0개", cake, stocks=[(main, 0)])
        make_product("재고 1개", cake, stocks=[(main, 1)])
        make_product("재고 없음", cake)
        rows = by_name(self.rows())
        self.assertEqual(rows["재고 0개"]["stock"], "품절", "영업 매장 재고 0개 → 품절")
        self.assertEqual(rows["재고 1개"]["stock"], "1개", "영업 매장 재고 1개 → 1개")
        self.assertEqual(rows["재고 없음"]["stock"], "품절", "재고 행이 없는 상품 → 품절")

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다
    def test_r5_rating_excludes_hidden_and_rounds_half_up(self):
        cake = make_category("케이크", "cake")
        # 보이는 리뷰 4, 4, 5, 4 → 17 ÷ 4 = 4.25 → 반올림 4.3, 숨김 1 제외
        make_product("숨김 섞임", cake, reviews=[4, 4, 5, 4, (1, True)])
        row = by_name(self.rows())["숨김 섞임"]
        self.assertEqual(row["rating"], "4.3 (4)", f"(4+4+5+4)÷4 = 4.25 → 4.3, 리뷰 4개인데 {row['rating']}")

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다
    def test_r5_rating_zero_and_one_review(self):
        cake = make_category("케이크", "cake")
        make_product("리뷰 0개", cake)
        make_product("리뷰 1개", cake, reviews=[5])
        make_product("숨김 리뷰만", cake, reviews=[(5, True)])
        rows = by_name(self.rows())
        self.assertEqual(rows["리뷰 0개"]["rating"], "리뷰 없음", "리뷰 0개 → 리뷰 없음")
        self.assertEqual(rows["리뷰 1개"]["rating"], "5.0 (1)", "리뷰 1개(5) → 5.0 (1)")
        self.assertEqual(rows["숨김 리뷰만"]["rating"], "리뷰 없음", "보이는 리뷰 0개(숨김 1개) → 리뷰 없음")

    # 상품 상세의 별점도 목록과 같게 보인다
    def test_d1_detail_rating_matches_list(self):
        cake = make_category("케이크", "cake")
        mixed = make_product("숨김 섞임", cake, reviews=[4, 4, 5, 4, (1, True)])
        one = make_product("리뷰 1개", cake, reviews=[5])
        none = make_product("리뷰 0개", cake)
        rows = by_name(self.rows())
        for product, expected in [(mixed, "4.3 (4)"), (one, "5.0 (1)"), (none, "리뷰 없음")]:
            with self.subTest(product=product.name):
                self.assertEqual(rows[product.name]["rating"], expected, f"목록 별점 → {expected}")
                self.assertEqual(detail_rating(self.client, product.slug), expected, f"상세 별점 → {expected}")

    # 상품명을 누르면 그 상품의 상세 화면으로 간다
    def test_r6_name_links_to_detail(self):
        cake = make_category("케이크", "cake")
        make_product("호두 롤", cake, slug="cake-001")
        row = by_name(self.rows())["호두 롤"]
        self.assertEqual(row["href"], "/products/cake-001/", f"slug cake-001 → /products/cake-001/ 인데 {row['href']}")
        response = self.client.get(row["href"])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "호두 롤")

    # 재고 · 리뷰를 바꾸면 다음 요청에 바로 보인다
    def test_r7_stock_change_shows_next_request(self):
        cake = make_category("케이크", "cake")
        main, gangnam = make_store("본점"), make_store("강남점")
        product = make_product("호두 롤", cake, stocks=[(main, 3), (gangnam, 4)])
        self.assertEqual(by_name(self.rows())["호두 롤"]["stock"], "7개", "처음: 3 + 4 = 7개")
        Stock.objects.filter(product=product, store=main).update(quantity=8)
        self.assertEqual(by_name(self.rows())["호두 롤"]["stock"], "12개", "본점 3 → 8로 바꾼 뒤: 8 + 4 = 12개")

    # 재고 · 리뷰를 바꾸면 다음 요청에 바로 보인다
    def test_r7_review_change_shows_next_request(self):
        cake = make_category("케이크", "cake")
        product = make_product("리뷰 0개", cake)
        self.assertEqual(by_name(self.rows())["리뷰 0개"]["rating"], "리뷰 없음", "처음: 리뷰 없음")
        Review.objects.create(product=product, rating=5)
        self.assertEqual(by_name(self.rows())["리뷰 0개"]["rating"], "5.0 (1)", "리뷰 5점 1개를 더한 뒤 → 5.0 (1)")
