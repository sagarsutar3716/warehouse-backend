from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("users", views.UserViewSet, basename="user")

urlpatterns = [
    path("health/", views.health),
    path("api/auth/login/", views.LoginView.as_view()),
    path("api/auth/logout/", views.LogoutView.as_view()),
    path("api/auth/me/", views.MeView.as_view()),
    path("api/locations/", views.LocationListView.as_view()),
    path("api/locations/<str:code>/", views.LocationDetailView.as_view()),
    path("api/locations/<str:code>/unload/", views.UnloadView.as_view()),
    path("api/pallets/", views.PalletListView.as_view()),
    path("api/pallets/load/", views.LoadView.as_view()),
    path("api/pallets/<int:pk>/", views.PalletDetailView.as_view()),
    path("api/shuttle/", views.ShuttleView.as_view()),
    path("api/dashboard/", views.DashboardView.as_view()),
    path("api/", include(router.urls)),
]
