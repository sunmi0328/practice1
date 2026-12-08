# 문제 2 회원가 — 원인 분석 결과

## 1. 왜 금액이 화면마다 다른가

요청 주소 → 뷰 → 템플릿 → 설정 순서로 따라간 결과, 골드 회원가 계산이 네 곳에 따로 있다.

| 화면 | 요청 주소 → 처리 코드 | 계산 | 규칙 P2와 |
|---|---|---|---|
| 상품 목록 | `/products/` → `catalog/views.py` `product_list` → `product_list.html:22` | 필터 `member_price`(`catalog/templatetags/member.py:14-18`): 설정 `MEMBER_DISCOUNT_RATES`를 읽고 `정가 × (100 − 율) // 100`, 10원 미만 버림 | 같다 |
| 상품 상세 | `/products/<slug>/` → `catalog/shop_views.py:14` `product_detail` | `shop_views.py:17-19`: 위와 같은 식을 뷰에 한 번 더 적음 | 같다 |
| 장바구니 | `/cart/` → `shop_views.py:59` `cart_view` | `shop_views.py:70`: `Decimal(price * 0.9)`를 10원 단위 **반올림**(`ROUND_HALF_UP`) — 3,915 → 3,920 | **다르다** (버림이 아니라 반올림) · 0.9 하드코딩 |
| 주문 | `/order/` POST → `shop_views.py:79` `order_create` → `/order/<번호>/` | `shop_views.py:92`: `int(price * 0.9) // 10 * 10` — 3,915 → 3,910 | 4,350원은 같지만 0.9 하드코딩 |
| 헤더 배너 | 모든 화면 `templates/base.html:57` → `partials/header_extra.html:11` | 「골드 회원 10% 할인」을 글자로 적음 | 10%일 때만 같다 |

- 고객센터 문의의 숫자가 그대로 설명된다(호두 깜빠뉴 정가 4,350원, 골드, 2개):
  - 상세 `shop_views.py:17-19`: 4,350 × (100 − 10) // 100 = 3,915 → 3,915 − 5 = **3,910원**
  - 장바구니 `shop_views.py:70`: 4,350 × 0.9 = 3,915 → 10원 단위 `ROUND_HALF_UP` → **3,920원**, 줄 금액 3,920 × 2 = **7,840원**(`:73`), 합계 7,840원(`:74`)
  - 주문 `shop_views.py:92`: int(4,350 × 0.9) = 3,915 → // 10 × 10 = 3,910원, 줄 금액 3,910 × 2 = **7,820원**(`:95`), 주문 금액 7,820원(`:98`)
  - `measure.py 2 --label analyze` 출력과 같다: 「장바구니 단가 3,920원 / 상세 회원가 3,910원 / 장바구니 합계 7,840원 / 주문 금액 7,820원」.
  - 버린 후보: 「장바구니 · 주문이 서로 다른 정가를 읽는다」 — 둘 다 `Product.objects.in_bulk`의 같은 `product.price`(`:62` · `:82`)를 읽으므로 3,920과 3,910의 차이를 설명하지 못한다. 「수량 처리가 다르다」 — 둘 다 단가 × 수량(`:73` · `:95`)이라 차이는 단가 끝자리(반올림 vs 버림)에서만 나온다.

### 1-1. 할인율을 15%로 바꾸면 몇 곳을 고쳐야 하나 (지금 코드)

회원가를 계산하거나 할인율을 쓰는 곳을 앱 코드 전체(`catalog/` · `bakery/` · `reservations/` · `templates/`, 테스트 · 하네스 제외)에서 `MEMBER_DISCOUNT_RATES` · `0.9` · `10%` · `할인` · `discount` · `member_price` · `price *` 로 검색한 결과 **6곳**이다.

| # | 곳 | 하는 일 | 할인율을 어디서 얻나 | 15%로 바꿀 때 손대야 하나 |
|---|---|---|---|---|
| 1 | `bakery/settings.py:69` `MEMBER_DISCOUNT_RATES = {"basic": 0, "gold": 10}` | 할인율 설정 | — (원본) | **고친다** (운영팀 몫, 제약 3) |
| 2 | `catalog/templatetags/member.py:16-18` `member_price` 필터 | 목록 회원가 계산 | 설정을 읽음 | 아니오(따라감) |
| 3 | `catalog/shop_views.py:17-19` `product_detail` | 상세 회원가 계산 | 설정을 읽음 | 아니오(따라감) |
| 4 | `catalog/shop_views.py:70` `cart_view` | 장바구니 단가 계산 | `0.9` 하드코딩 | **고친다** |
| 5 | `catalog/shop_views.py:92` `order_create` | 주문 단가 계산 · 저장 | `0.9` 하드코딩 | **고친다** |
| 6 | `templates/partials/header_extra.html:11` | 배너 「골드 회원 10% 할인」 | 글자 하드코딩 | **고친다** |

- 결론: 지금 코드로 15%를 적용하려면 **4곳**(설정 1 + 하드코딩 3)을 고쳐야 한다. `measure.py 2` 출력 「15%로 바꿀 곳: 4곳 (설정 1 + 설정을 반영하지 않는 화면 3)」과 같다. 회원가 계산 자체는 4곳(#2~#5)에 중복돼 있다.
- 동작에는 관계없지만 낡게 되는 주석 2곳: `shop_views.py:69` 「골드 회원 10% 할인」, `:92` 끝 주석 「골드 10% 할인」.
- 세지 않은 것: `catalog/context_processors.py:7-11`(등급 · `show_member_price`만 넘기고 할인율은 쓰지 않음), `catalog/models.py:71` · `catalog/views.py:61`의 `ROUND_HALF_UP`(별점 평균 반올림, 금액과 무관), `catalog/tests/pricing_flow.py:9`(제공 테스트 도구의 예시 문자열, 앱 코드 아님).
- 고친 뒤 목표: 설정 1곳만 바꾸면 된다(설정 참조 1곳 · 하드코딩 0곳, G1 · G2).
- 일반 등급은 장바구니 · 주문 모두 `product.price`를 그대로 쓴다(`shop_views.py:72` · `94`) → P1은 지금도 지켜진다.
- 할인율 15%로 바꾸면 목록 · 상세만 따라간다. `measure.py 2` 출력: 설정 반영 화면 2/5(장바구니 X · 주문 X · 배너 X), 설정 참조 2곳, 하드코딩 3곳(`shop_views.py:70` · `92` · `header_extra.html:11`).
- 뿌리: 같은 계산을 뷰 · 필터 · 템플릿이 각자 구현했다. 어긋나는 것(반올림 vs 버림)과 설정을 못 따라가는 것(0.9 · 「10%」)이 모두 여기서 나온다.

## 2. 어떻게 고칠 것인가 — 두 방법 비교

| | 방법 A: 새 모듈 `catalog/pricing.py` | 방법 B: 기존 `member.py`에 모으기 (추천) |
|---|---|---|
| 방식 | 계산을 새 파일 `pricing.py`의 `member_price(price, tier)`로 옮기고 상세 · 필터 · 장바구니 · 주문이 부른다. 배너 율은 컨텍스트 프로세서가 템플릿에 넘긴다 | 이미 설정을 읽고 있는 `member.py`에 `discount_rate(tier)`(설정을 읽는 유일한 곳)와 `member_price`를 두고, 뷰가 그것을 가져다 쓴다. 배너는 템플릿에서 필터로 율을 읽는다 |
| 바꾸는 파일 | 5개: `pricing.py`(새) · `shop_views.py` · `member.py` · `context_processors.py` · `header_extra.html` | **3개**: `catalog/templatetags/member.py` · `catalog/shop_views.py` · `templates/partials/header_extra.html` |
| 화면에 보이는 값 | 그대로(금액 형식 · 화면 구성 변경 없음) | 그대로 |
| 장점 | 계산 위치가 구조상 가장 깔끔하다(뷰가 템플릿태그 모듈을 가져다 쓰지 않는다) | 파일 수가 적고, 이미 있는 설정 읽기 코드를 그대로 쓴다. 컨텍스트 프로세서를 건드리지 않아 모든 화면에 퍼지는 부분이 줄어든다 |
| 단점 | 파일 2개가 더 바뀐다 | 뷰가 `templatetags.member`에서 함수를 가져온다(구조상 어색하나 동작에는 문제 없다) |

**추천: 방법 B.** 두 방법 모두 화면 값은 같고, 바꾸는 파일은 B가 2개 적다.

고칠 때 지킬 점:
- 설정 읽기는 `member.py`의 한 곳만 남긴다. 배너용 필터가 `settings.MEMBER_DISCOUNT_RATES`를 또 읽으면 G2(설정 참조 1곳)가 깨진다 → 필터는 `discount_rate`를 부른다.
- 일반 등급은 정가를 그대로 돌려줘야 한다(P1). 할인율 0에서 `price - price % 10`을 하면 끝자리가 10의 배수가 아닌 정가가 깎인다 → 율이 0이면 정가를 돌려준다. 장바구니 · 주문의 `tier == "gold"` 분기는 이 함수 하나로 합쳐도 된다.
- 배너 문구에 숫자를 쓰지 않는다: 「골드 회원 {{ 율 }}% 할인」. 템플릿 `header_extra.html`은 include된 부분 템플릿이라 `{% load member %}`가 따로 필요하다.
- 설정값(`bakery/settings.py`의 10)은 바꾸지 않는다(제약 3).

## 3. 바꿀 파일 · 건드리지 않을 파일

- 바꿀 파일(3): `catalog/templatetags/member.py` · `catalog/shop_views.py` · `templates/partials/header_extra.html`
- 건드리지 않을 파일: `bakery/settings.py` · `catalog/context_processors.py`(방법 B는 배너 율을 넘기지 않는다) · `templates/catalog/cart.html` · `order_complete.html` · `product_detail.html` · `product_list.html`(금액 표시 형식) · `catalog/models.py` · `catalog/views.py` · `catalog/seeding.py` · `bakery/diagnostics.py` · `harness/` · 테스트 · `reservations/`(문제 3)

## 4. 고친 코드가 닿는 화면과 기능 (영향 범위)

바꿀 코드를 쓰는 곳을 검색한 결과(`MEMBER_DISCOUNT_RATES` · `member_price` · `header_extra` · `member_tier`)다.

| 바꿀 코드 | 영향을 받는 기능 | 쓰는 곳 |
|---|---|---|
| `member.py` `member_price` / 새 `discount_rate` | 상품 목록의 골드 회원가 칸 | `product_list.html:22`(필터를 쓰는 곳은 이 하나뿐) |
| `shop_views.py` `product_detail` | 상품 상세의 골드 회원가 | `shop_views.py:17-19` → `product_detail.html:9` |
| `shop_views.py` `cart_view` | 장바구니의 단가 · 줄 금액 · 합계 | `shop_views.py:68-74` → `cart.html` |
| `shop_views.py` `order_create` | 주문 완료의 단가 · 주문 금액, 저장되는 주문 줄 | `shop_views.py:91-99` → `order_complete.html`, `OrderLine` 저장 |
| `shop_views.py` `cart_view` · `order_create`의 일반 분기 | 일반 등급의 정가 표시 | `shop_views.py:72` · `94` |
| `header_extra.html` | 모든 화면 머리글의 골드 배너 | `base.html:57` |
| 설정 `MEMBER_DISCOUNT_RATES` 읽는 곳 | 설정 한 곳만 바꾸면 다섯 화면이 따라가는 것 | `member.py:16` 한 곳으로 모은다 |

- 함께 바뀌는 화면: 상품 목록 · 상품 상세 · 장바구니 · 주문 완료 · 모든 화면의 머리글 배너. 홈 · 픽업 예약은 닿지 않는다.
- 문제 1(상품 목록 속도)과 겹치는 부분: 목록 필터 `member_price`는 행마다 불리지만 설정 읽기와 산수뿐이라 쿼리가 늘지 않는다. 문제 1의 회귀 테스트(`check.py 1`)가 목록을 같이 지키므로 수정 뒤 함께 돌린다.

## 5. 지킬 기능 후보 (깨지기 쉬운 순)

- ★ 장바구니 단가가 상세 회원가와 같다 (C1) — 반올림이 버림으로 바뀌는 곳
- ★ 설정 한 곳만 바꾸면 다섯 화면이 따라간다 (G1 · G2)
- ★ 일반 등급에는 모든 화면에서 정가가 보인다 (P1) — 합친 함수가 일반 쪽 정가를 깎을 수 있다
- ★ 골드 회원가는 10원 미만 버림 (P2) — 4,350 → 3,910 · 5,000 → 4,500 · 2,990 → 2,690
- ★ 줄 금액 = 단가 × 수량, 합계 = 줄 합 (P3)
- ★ 헤더 배너의 할인율 = 적용 할인율 (P4)
- `notes/keep-2.md`(5줄)와 대조: P1 · P2 · P3 · P4에 해당하는 줄은 있다. 체크리스트에 없는 영향 기능은 둘이다 — ① 「설정 한 곳만 바꾸면 다섯 화면이 따라간다」(G1 · G2, 재현 테스트가 지킴), ② 「주문 완료에 저장되는 주문 줄 단가 · 주문 금액」(P2 · P3의 주문 칸으로 확인). 이 기능도 테스트로 지켜야 한다.

## 6. 확인하지 못한 것 (추측)

- 브라우저로 직접 본 값은 없다. `measure.py 2`(테스트 클라이언트)의 값이다.
- 주문 `shop_views.py:92`는 부동소수 `price * 0.9`를 `int()`로 자른다. 정가에 따라 x.9999… 로 계산돼 1원 덜 나오는 경우가 있을 수 있다(추측, 시험하지 않음). 방법 B의 정수 계산으로 바꾸면 이 위험도 사라진다.
- 방법 B 적용 뒤 G2의 `source_report()`가 설정 참조 1곳 · 하드코딩 0곳으로 나오는지는 수정 뒤 `check.py 2 --label after`로 확인한다(추측).
