from django.contrib.auth.views import LogoutView
from django.urls import path

from shopping import views

urlpatterns = [
    path("login/", views.SignIn.as_view(), name="login"),
    path("signup/", views.SignUp.as_view(), name="signup"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("", views.home, name="home"),
    path("lists/<uuid:pk>/", views.detail, name="detail"),
    path("lists/<uuid:pk>/manage/", views.manage, name="manage"),
]
