"""문제 1 상품 목록 — 재현 테스트(고치기 전에는 실패가 정상, 고친 뒤 통과)."""

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from catalog.tests.factories import make_category, make_products, make_store

LIST = "/products/"
MAX_QUERIES = 8


class ProductListQueries(TestCase):
    def count_queries(self):
        with CaptureQueriesContext(connection) as captured:
            response = self.client.get(LIST)
        self.assertEqual(response.status_code, 200)
        return len(captured.captured_queries), response.content.count(b"data-product=")

    # 목록을 여는 쿼리 수가 상품 수와 무관하다
    def test_g1_query_count_independent_of_product_count(self):
        category = make_category("대량", "bulk", display_order=1)
        stores = [make_store(), make_store(), make_store(is_open=False)]
        make_products(5, category=category, stores=stores)
        small, small_rows = self.count_queries()
        make_products(20, category=category, stores=stores)
        large, large_rows = self.count_queries()
        self.assertEqual((small_rows, large_rows), (5, 25), "목록 행 수가 만든 상품 수와 다르다")
        message = f"상품 5개 → 쿼리 {small}개, 상품 25개 → 쿼리 {large}개({large - small}개 증가)"
        self.assertEqual(large - small, 0, f"쿼리 수가 상품 수에 따라 늘어난다 : {message}")
        self.assertLessEqual(large, MAX_QUERIES, f"쿼리가 {MAX_QUERIES}개를 넘는다 : {message}")
