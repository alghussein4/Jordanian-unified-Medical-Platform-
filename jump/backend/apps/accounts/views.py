from rest_framework import generics, permissions
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .models import User, Hospital
from .serializers import (
    JumpTokenObtainPairSerializer,
    UserSerializer,
    HospitalSerializer,
)


class LoginView(TokenObtainPairView):
    serializer_class = JumpTokenObtainPairSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token_refresh"


class MeView(generics.RetrieveAPIView):
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class HospitalListView(generics.ListAPIView):
    queryset = Hospital.objects.all().order_by("name_en")
    serializer_class = HospitalSerializer
    permission_classes = [permissions.AllowAny]
