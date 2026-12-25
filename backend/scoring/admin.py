from django.contrib import admin
from .models import Tournament, Team, Player, Match, Ball, EmailOTP

@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    list_display = ("email", "name", "phone", "team", "role", "leadership")
    search_fields = ("email", "name", "phone")
    list_filter = ("team", "role", "leadership")

for m in (Tournament, Team, Match, Ball, EmailOTP):
    admin.site.register(m)
