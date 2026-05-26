from django.urls import path
from django.views.decorators.cache import cache_page
from .views import awareness, register, verify, card, stats, FAQList

urlpatterns = [
    path("register", register),
    path("verify", verify),
    path("card/<str:qr_token>", card),
    path("stats", stats),
    path("faq", FAQList.as_view()),
    # Awareness content is public and effectively static — cache for 15 min.
    path("awareness", cache_page(60 * 15)(awareness)),
]
