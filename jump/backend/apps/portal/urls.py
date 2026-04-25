from django.urls import path
from .views import register, card, stats, FAQList

urlpatterns = [
    path("register", register),
    path("card/<str:qr_token>", card),
    path("stats", stats),
    path("faq", FAQList.as_view()),
]
