"""문제 3 픽업 예약 — 재현 테스트(고치기 전에는 실패가 정상, 고친 뒤 통과).

맞다고 보는 결과는 업무 규칙(docs/rules-3.md RP1 · RP6, 결정 테이블 E2 · E3 · E8 · E9)으로 정한 결과다.
지금 화면의 결과(월요일 예약 완료 · 한도를 넘긴 예약 완료)를 정답으로 옮겨 적지 않는다.
"""

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity
from reservations.tests.flow import frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"  # 화요일
DONE = "예약 완료: 확인 번호 P"


class PickupProblem(TestCase):
    def setUp(self):
        bread = make_category("빵", "bread", display_order=1)
        walnut = make_product("호두 깜빠뉴", bread, slug="walnut-campagne")
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)  # 0 = 월요일
        DailyCapacity.objects.create(store=self.store, product=walnut, daily_limit=12)

    def book(self, date, time, quantity):
        with frozen_now(NOW):
            return reserve(self.client, self.store, "walnut-campagne", quantity, date, time)["message"]

    # 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다
    def test_c1_monday_closed_day_is_refused(self):
        shown = self.book("2026-12-07", "11:00", 2)  # E2: 12-07은 월요일 = 본점 휴무 요일(0)
        self.assertEqual(shown, "선택한 날(월요일)은 본점 휴무일입니다.", "월요일은 휴무 안내로 거절")
        self.assertEqual(saved_counts(), {"reservations": 0, "notifications": 0}, "거절하면 저장 0건")

    # 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다
    def test_c1_sunday_open_day_is_accepted(self):
        shown = self.book("2026-12-06", "11:00", 2)  # E3: 12-06은 일요일 — 본점 휴무가 아니다
        self.assertTrue(shown.startswith(DONE), f"일요일은 예약 완료여야 한다 / 화면 「{shown}」")
        self.assertEqual(saved_counts(), {"reservations": 1, "notifications": 1})

    # 하루 한도는 시각이 달라도 그날 합계로 센다
    def test_c2_other_time_same_day_over_limit_is_refused(self):
        self.assertTrue(self.book("2026-12-02", "11:00", 10).startswith(DONE), "먼저 11:00에 10개")
        shown = self.book("2026-12-02", "12:00", 3)  # E8: 그날 10 + 3 = 13 > 12, 남은 수량 12 − 10 = 2
        self.assertEqual(shown, "선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개).")
        self.assertEqual(saved_counts(), {"reservations": 1, "notifications": 1}, "거절하면 저장하지 않는다")

    # 하루 한도는 시각이 달라도 그날 합계로 센다
    def test_c2_other_time_same_day_filling_limit_is_accepted(self):
        self.assertTrue(self.book("2026-12-02", "11:00", 10).startswith(DONE), "먼저 11:00에 10개")
        shown = self.book("2026-12-02", "12:00", 2)  # E9: 10 + 2 = 12 ≤ 12
        self.assertTrue(shown.startswith(DONE), f"한도를 딱 채우면 예약 완료 / 화면 「{shown}」")
        # 둘째 예약까지 받은 뒤 그날 합계가 한도에 닿았으니, 다른 시각의 1개 더는 남은 수량 0개로 거절한다
        self.assertEqual(self.book("2026-12-02", "13:00", 1), "선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 0개).")
