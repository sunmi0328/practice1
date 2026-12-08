# 문제 1 상품 목록 — 원인 분석 결과

## 원인 (N+1 쿼리)

`catalog/views.py:29`의 `product_list`는 상품만 가져오고(쿼리 1번), 표의 칸 값은 템플릿이 행마다 모델 속성을 불러 계산한다. 속성마다 DB를 다시 조회하므로 상품 1개당 쿼리가 약 5개 나간다.

| 칸 | 템플릿 | 행마다 나가는 쿼리 | 근거 |
|---|---|---|---|
| 종류 | `product_list.html:20` `product.category.name` | 1 (종류 조회, select_related 없음) | `views.py:29` |
| 주요 재료 | `product_list.html:23` `product.ingredient_names` | 1 (`ingredients.order_by("name")`) | `models.py:54` |
| 재고 | `product_list.html:24` `product.stock_total` | 1 (`stocks.filter(...).aggregate`) | `models.py:62` |
| 평균 별점 | `product_list.html:27` `product.rating_summary` **두 번 호출** | 2 (`reviews...aggregate` ×2) | `models.py:68` |

- 합계 5개/상품 + 고정분(상품 목록 1 · 종류 필터 `category_nav` 1 · 세션 등) 2~3개. 「문제 기록」 재현값(20개 103 · 120개 603 · 600개 3,002)과 일치한다.
- 쿼리 수가 상품 수에 비례하므로 시간도 상품 수에 비례해 늘어난다(600개 약 1.3초).

## 추천 방법

- 목록 쿼리 한 번에 필요한 값을 함께 가져온다: 종류는 `select_related("category")`, 재료는 `Prefetch`(이름순 정렬), 재고 합과 보이는 리뷰의 별점 합 · 수는 서브쿼리 집계로 붙인다.
  - 재고 · 리뷰는 `Sum`을 한 쿼리에서 `stocks` · `reviews`에 같이 JOIN하면 행이 곱해져 합이 틀어진다. 서브쿼리(또는 상품별로 따로 집계)로 붙여야 한다.
  - 같은 이름의 모델 속성(`stock_total` 등)이 읽기 전용이라 `annotate` 이름은 속성과 겹치지 않게 달라야 한다.
- 템플릿은 가져온 값을 읽기만 하고, 별점 `rating_summary`는 한 번만 계산한다(지금은 두 번 호출).
- 별점 반올림은 업무 규칙대로 `ROUND_HALF_UP`(4.25 → 4.3)을 쓴다. `round()`는 4.2가 되어 R5와 다르다.
- `models.py`는 바꾸지 않는다. 상품 상세 화면이 `rating_summary`를 같이 쓰므로(`templates/catalog/product_detail.html:21`), 모델 속성을 바꾸면 상세 화면까지 영향이 퍼진다. 목록 쪽(뷰 + 템플릿)에서만 끝낸다.
- 제약 1 · 2 때문에 쓰지 않는 방법: 페이지 나누기, 결과 캐시(R7이 깨진다).

## 바꿀 파일

`catalog/views.py` · `templates/catalog/product_list.html`

## 건드리지 않을 파일

- `catalog/models.py` — 상세 화면이 속성을 그대로 쓴다. 속성은 R3~R5의 기준 구현으로 둔다.
- `catalog/shop_views.py` · `templates/catalog/product_detail.html` — 상품 상세(별점 · 재료 · 재고 표시)
- `catalog/context_processors.py` · `catalog/templatetags/member.py` — 회원가 칸(요청 2의 몫)
- `reservations/` — 픽업 예약(요청 3의 몫)
- `catalog/seeding.py` · `bakery/diagnostics.py` · `harness/` · 테스트 도구

## 고친 코드가 닿는 화면

- 상품 목록 `/products/`와 `/products/?category=<slug>` — 같은 뷰와 템플릿을 쓴다.
- 홈 `/`은 `category_nav()`를 쓰지만 그 함수는 바꾸지 않는다 → 닿지 않는다.
- 상품 상세 · 장바구니 · 주문 · 픽업 예약은 바꿀 파일을 쓰지 않는다 → 닿지 않는다.

## 지킬 기능 후보 (수정으로 깨지기 쉬운 순)

- ★ R4 재고: 영업 매장만 더하고 0이면 「품절」 — 서브쿼리 조건(`store__is_open`)을 빠뜨리기 쉽다.
- ★ R5 별점: 숨김 리뷰 제외 · 반올림(ROUND_HALF_UP) · 「리뷰 없음」 — JOIN 곱셈과 `round()`가 함정이다.
- ★ R3 재료: 가나다순 3개 + 「외 N개」 — 프리페치에서 정렬을 잃기 쉽다.
- ★ R2 정렬: 종류 표시 순서 → 상품명 — 쿼리를 바꾸면 영향을 받는다.
- R1 판매 중지 상품 제외, R6 상품 링크, R7 즉시 반영(캐시 금지)
- 종류 칸의 글자(`select_related`로 바뀌는 칸)

## 확인하지 못한 것 (추측)

- 데이터가 큰 경우 서브쿼리 3개가 SQLite에서 얼마나 빠른지는 수정 뒤 `check.py 1 --label after`로 잰다.
