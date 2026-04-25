from django.urls import path
from .views import register, verify, card, stats, FAQList

urlpatterns = [
    path("register", register),
    path("verify", verify),
    path("card/<str:qr_token>", card),
    path("stats", stats),
    path("faq", FAQList.as_view()),
]
