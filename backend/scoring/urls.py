from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views
router = DefaultRouter()
router.register("tournaments", views.TournamentViewSet, basename="tournament")
router.register("teams", views.TeamViewSet, basename="team")
router.register("players", views.PlayerViewSet, basename="player")
router.register("matches", views.MatchViewSet, basename="match")
router.register("balls", views.BallViewSet, basename="ball")
urlpatterns = [
    path("", include(router.urls)),
    path("health/", views.health_check),
    path("leaderboard/", views.leaderboard),
    path("auth/send-otp/", views.send_otp),
    path("auth/register/", views.register_organizer),
    path("auth/player-register/", views.register_player),
    path("auth/login/", views.login_organizer),
    path("auth/forgot-password/", views.reset_password),
    path("auth/me/", views.current_user),
    path("superuser/overview/", views.superuser_overview),
    path("superuser/users/", views.superuser_users),
    path("superuser/users/<int:user_id>/", views.superuser_user_detail),
]
