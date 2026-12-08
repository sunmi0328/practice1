"""문제 3 픽업 예약 — 회귀 테스트(지킬 기능: 고치기 전후 모두 통과).

맞다고 보는 결과는 업무 규칙(docs/rules-3.md RP2~RP6 · 제약 1 · 2)으로 정한 결과다.
공통 조건: 지금 = 2026-12-01(화) 14:00 서울 시각, 본점 08:00~20:00 월요일 휴무, 호두 깜빠뉴 본점 하루 한도 12개.
픽업 날짜는 화~토요일로 잡는다 — 월요일 · 일요일은 이번에 고칠 휴무 요일 판단(재현 테스트 C1)이 걸려 있다.
"""

import re

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Notification, Reservation
from reservations.tests.flow import at, frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"  # 화요일
DONE = "예약 완료: 확인 번호 P"
MSG_QUANTITY = "한 번에 1~10개까지 예약할 수 있습니다."
MSG_DAYS = "픽업은 오늘부터 7일 이내로만 예약할 수 있습니다."
MSG_HOURS = "픽업 시각은 08:00~19:30 사이여야 합니다."  # 20:00 − 30분 = 19:30
MSG_LEAD = "픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다."


def msg_over(left):
    return f"선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 {left}개)."


def status_rows(html):
    """「예약 현황」 표의 행을 [{date, store, product, total, limit, state}]로 읽는다(화면 글자 그대로)."""
    rows = []
    for body in re.findall(r"<tr>\s*(<td data-col=.*?)</tr>", html, flags=re.S):
        cells = re.findall(r'data-col="(\w+)"[^>]*>(.*?)</td>', body, flags=re.S)
        rows.append({key: " ".join(re.sub(r"<[^>]+>", "", value).split()) for key, value in cells})
    return rows


class PickupFeatures(TestCase):
    def setUp(self):
        bread = make_category("빵", "bread", display_order=1)
        self.walnut = make_product("호두 깜빠뉴", bread, slug="walnut-campagne")
        self.plain = make_product("우유 식빵", bread, slug="plain-loaf")  # 한도 행 없음 → 기본 한도 20
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        DailyCapacity.objects.create(store=self.store, product=self.walnut, daily_limit=12)

    def book(self, date, time, quantity, slug="walnut-campagne"):
        with frozen_now(NOW):
            return reserve(self.client, self.store, slug, quantity, date, time)

    def assert_done(self, result, why):
        self.assertTrue(result["message"].startswith(DONE), f"{why}: 예약 완료여야 한다 / 화면 「{result['message']}」")

    def assert_refused(self, result, message, before, why):
        self.assertEqual(result["message"], message, f"{why}: 안내 문구")
        self.assertEqual(saved_counts(), before, f"{why}: 거절하면 아무것도 저장하지 않는다")

    def put(self, pickup, quantity, product=None):
        """먼저 있던 예약(화면으로 넣을 수 없는 지난 시각 등)을 DB에 바로 만든다."""
        return Reservation.objects.create(store=self.store, product=product or self.walnut, quantity=quantity,
                                          pickup_at=at(pickup), created_at=at(NOW))

    # 규칙을 모두 지킨 예약은 받고, 예약 1건과 매장 알림 1건을 저장한다
    def test_ok_valid_reservation_saves_one_reservation_and_one_notification(self):
        result = self.book("2026-12-02", "11:00", 2)  # E1: 수요일 11:00, 2개, 그날 0/12
        self.assertRegex(result["message"], r"^예약 완료: 확인 번호 P\d{5}$")
        self.assertEqual(saved_counts(), {"reservations": 1, "notifications": 1})
        saved = Reservation.objects.get()
        self.assertEqual((saved.quantity, saved.pickup_at), (2, at("2026-12-02 11:00")))
        self.assertEqual(Notification.objects.get().reservation, saved)
        self.assertIn(saved.confirmation_code, result["message"])

    # 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다
    def test_rp2_last_pickup_1930_is_accepted(self):
        self.assert_done(self.book("2026-12-02", "19:30", 1), "마감 30분 전 19:30(포함)")

    # 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다
    def test_rp2_1931_is_refused(self):
        self.assert_refused(self.book("2026-12-02", "19:31", 1), MSG_HOURS, {"reservations": 0, "notifications": 0},
                            "19:31은 마감 30분 전을 1분 넘는다")

    # 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다
    def test_rp2_opening_0800_is_accepted(self):
        self.assert_done(self.book("2026-12-02", "08:00", 1), "여는 시각 08:00(포함)")

    # 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다
    def test_rp2_0759_is_refused(self):
        self.assert_refused(self.book("2026-12-02", "07:59", 1), MSG_HOURS, {"reservations": 0, "notifications": 0},
                            "07:59는 여는 시각보다 1분 이르다")

    # 픽업은 지금부터 2시간 뒤부터 받는다
    def test_rp3_exactly_two_hours_later_is_accepted(self):
        self.assert_done(self.book("2026-12-01", "16:00", 1), "14:00 + 2시간 = 16:00(포함)")

    # 픽업은 지금부터 2시간 뒤부터 받는다
    def test_rp3_one_minute_earlier_is_refused(self):
        self.assert_refused(self.book("2026-12-01", "15:59", 1), MSG_LEAD, {"reservations": 0, "notifications": 0},
                            "15:59는 2시간 뒤보다 1분 이르다")

    # 픽업 날짜는 오늘부터 7일 이내만 받는다
    def test_rp4_seventh_day_is_accepted(self):
        self.assert_done(self.book("2026-12-08", "11:00", 1), "12-01 + 7일 = 12-08(화, 포함)")

    # 픽업 날짜는 오늘부터 7일 이내만 받는다
    def test_rp4_eighth_day_is_refused(self):
        self.assert_refused(self.book("2026-12-09", "11:00", 1), MSG_DAYS, {"reservations": 0, "notifications": 0},
                            "12-09(수)는 8일째")

    # 한 번에 1~10개만 받는다
    def test_rp5_zero_is_refused(self):
        self.assert_refused(self.book("2026-12-02", "11:00", 0), MSG_QUANTITY, {"reservations": 0, "notifications": 0},
                            "0개는 1개보다 적다")

    # 한 번에 1~10개만 받는다
    def test_rp5_one_is_accepted(self):
        self.assert_done(self.book("2026-12-02", "11:00", 1), "1개(하한 포함)")

    # 한 번에 1~10개만 받는다
    def test_rp5_ten_is_accepted(self):
        self.assert_done(self.book("2026-12-03", "11:00", 10), "10개(상한 포함, 그날 0 + 10 ≤ 12)")

    # 한 번에 1~10개만 받는다
    def test_rp5_eleven_is_refused(self):
        self.assert_refused(self.book("2026-12-02", "11:00", 11), MSG_QUANTITY, {"reservations": 0, "notifications": 0},
                            "11개는 10개를 넘는다")

    # 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다
    def test_rp6_same_time_filling_limit_exactly_is_accepted(self):
        self.assert_done(self.book("2026-12-02", "11:00", 10), "먼저 10개")
        self.assert_done(self.book("2026-12-02", "11:00", 2), "E9: 10 + 2 = 12 ≤ 12(한도를 딱 채운다)")
        self.assertEqual(saved_counts(), {"reservations": 2, "notifications": 2})

    # 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다
    def test_rp6_same_time_one_over_limit_is_refused_with_left(self):
        self.assert_done(self.book("2026-12-02", "11:00", 10), "먼저 10개")
        self.assert_refused(self.book("2026-12-02", "11:00", 3), msg_over(2), {"reservations": 1, "notifications": 1},
                            "E8: 10 + 3 = 13 > 12, 남은 수량 12 − 10 = 2개")

    # 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다
    def test_rp6_default_limit_20_without_capacity_row(self):
        self.assert_done(self.book("2026-12-02", "11:00", 10, "plain-loaf"), "기본 한도 20: 먼저 10개")
        self.assert_done(self.book("2026-12-02", "11:00", 10, "plain-loaf"), "10 + 10 = 20 ≤ 20")
        self.assert_refused(self.book("2026-12-02", "11:00", 1, "plain-loaf"), msg_over(0),
                            {"reservations": 2, "notifications": 2}, "20 + 1 = 21 > 20, 남은 수량 20 − 20 = 0개")

    # 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다
    def test_rp6_other_day_reservations_are_not_counted(self):
        # 12-03 08:00 서울 = 12-02 23:00 UTC — 서울 날짜로는 다른 날이라 12-02 합계에 들지 않는다
        self.put("2026-12-03 08:00", 10)
        self.put("2026-12-01 19:30", 10)
        self.assert_done(self.book("2026-12-02", "12:00", 10), "12-02 그날 0 + 10 ≤ 12(다른 날 예약은 세지 않는다)")

    # 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다
    def test_prio_quantity_before_date_range(self):
        self.assert_refused(self.book("2026-12-09", "11:00", 11), MSG_QUANTITY, {"reservations": 0, "notifications": 0},
                            "수량(RP5) + 8일째(RP4) → 수량")

    # 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다
    def test_prio_date_range_before_hours(self):
        self.assert_refused(self.book("2026-12-09", "19:45", 2), MSG_DAYS, {"reservations": 0, "notifications": 0},
                            "8일째(RP4) + 19:45(RP2) → 날짜 범위")

    # 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다
    def test_prio_hours_before_lead_time(self):
        self.assert_refused(self.book("2026-12-01", "07:00", 2), MSG_HOURS, {"reservations": 0, "notifications": 0},
                            "07:00(RP2) + 지금보다 이른 시각(RP3) → 영업시간")

    # 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다
    def test_prio_lead_time_before_daily_limit(self):
        self.put("2026-12-01 15:30", 10)
        self.assert_refused(self.book("2026-12-01", "15:30", 3), MSG_LEAD, {"reservations": 1, "notifications": 0},
                            "15:30(RP3) + 10 + 3 > 12(RP6) → 2시간")

    # 예약 현황 표는 픽업 날짜(서울 시각) · 매장 · 상품별 예약 합계와 하루 한도를 보여 주고, 한도를 넘으면 「한도 초과」로 표시한다
    def test_st_status_table_sums_by_seoul_date_and_marks_over_limit(self):
        self.put("2026-12-02 08:00", 5)   # 서울 08:00 = UTC 전날 23:00 — 서울 날짜 12-02로 묶여야 한다
        self.put("2026-12-02 19:30", 7)   # 12-02 합계 5 + 7 = 12 = 한도 → 정상
        self.put("2026-12-03 11:00", 6)
        self.put("2026-12-03 15:00", 7)   # 12-03 합계 6 + 7 = 13 > 12 → 한도 초과
        with frozen_now(NOW):
            html = self.client.get("/reservations/new/").content.decode("utf-8")
        rows = {row["date"]: row for row in status_rows(html)}
        self.assertEqual(set(rows), {"12-02(수)", "12-03(목)"}, f"서울 날짜별로 한 행씩 : {list(rows)}")
        self.assertEqual((rows["12-02(수)"]["total"], rows["12-02(수)"]["limit"], rows["12-02(수)"]["state"]),
                         ("12개", "12개", "정상"), "12-02: 5 + 7 = 12 ≤ 12")
        self.assertEqual((rows["12-03(목)"]["total"], rows["12-03(목)"]["limit"], rows["12-03(목)"]["state"]),
                         ("13개", "12개", "한도 초과"), "12-03: 6 + 7 = 13 > 12")
        self.assertEqual(rows["12-02(수)"]["product"], "호두 깜빠뉴")
