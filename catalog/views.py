"""본사 화면: 홈과 상품 목록. 상품 상세·회원 등급·장바구니·주문 화면은 shop_views.py에 있다."""

from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, OuterRef, Prefetch, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, render

from .models import Category, Ingredient, Product, Review, Stock, Store


def category_nav():
    """종류 필터에 보여 줄 종류와 판매 중인 상품 수(쿼리 1번)."""
    return Category.objects.annotate(active_count=Count("products", filter=Q(products__is_active=True))).order_by(
        "display_order"
    )


def home(request):
    context = {
        "product_count": Product.objects.filter(is_active=True).count(),
        "store_count": Store.objects.count(),
        "open_store_count": Store.objects.filter(is_open=True).count(),
        "review_count": Review.objects.count(),
        "categories": category_nav(),
    }
    return render(request, "catalog/home.html", context)


def product_list(request):
    """본사 상품 목록. ?category=<slug>로 종류를 고른다. 판매 중지 상품은 보여 주지 않는다(R1)."""
    visible_reviews = Review.objects.filter(product=OuterRef("pk"), is_hidden=False).order_by().values("product")
    open_stocks = Stock.objects.filter(product=OuterRef("pk"), store__is_open=True).order_by().values("product")
    products = (
        Product.objects.filter(is_active=True)
        .select_related("category")
        .prefetch_related(Prefetch("ingredients", queryset=Ingredient.objects.order_by("name")))
        .annotate(
            open_stock=Coalesce(Subquery(open_stocks.annotate(t=Sum("quantity")).values("t")), 0),
            visible_rating_total=Subquery(visible_reviews.annotate(t=Sum("rating")).values("t")),
            visible_review_count=Coalesce(Subquery(visible_reviews.annotate(c=Count("id")).values("c")), 0),
        )
        .order_by("category__display_order", "name")
    )
    selected = None
    slug = request.GET.get("category")
    if slug:
        selected = get_object_or_404(Category, slug=slug)
        products = products.filter(category=selected)
    products = list(products)
    for product in products:
        names = [i.name for i in product.ingredients.all()]
        if len(names) <= 3:
            product.list_ingredients = ", ".join(names)
        else:
            product.list_ingredients = f"{', '.join(names[:3])} 외 {len(names) - 3}개"
        if not product.visible_review_count:
            product.list_rating = "리뷰 없음"
        else:
            average = (Decimal(product.visible_rating_total) / Decimal(product.visible_review_count)).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            )
            product.list_rating = f"{average} ({product.visible_review_count})"
    context = {
        "products": products,
        "categories": category_nav(),
        "selected": selected,
    }
    return render(request, "catalog/product_list.html", context)
