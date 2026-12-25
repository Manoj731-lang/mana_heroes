from django.conf import settings
from django.db import models

class Tournament(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="tournaments", on_delete=models.CASCADE, null=True, blank=True
    )
    name = models.CharField(max_length=100, unique=True)
    location = models.CharField(max_length=120, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    def __str__(self): return self.name


class EmailOTP(models.Model):
    PURPOSE_CHOICES = [
        ("REGISTER", "Register"),
        ("PLAYER_REGISTER", "Player Register"),
        ("RESET", "Password Reset"),
    ]
    email = models.EmailField(max_length=254)
    purpose = models.CharField(max_length=20, choices=PURPOSE_CHOICES)
    code = models.CharField(max_length=6)
    created = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.email} ({self.purpose})"

class Team(models.Model):
    tournament = models.ForeignKey(Tournament, related_name="teams", on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    city = models.CharField(max_length=80, blank=True)
    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tournament", "name"],
                name="unique_team_name_per_tournament",
            )
        ]
    def __str__(self): return f"{self.name} ({self.tournament})"

class Player(models.Model):
    ROLES = [("BAT", "Batter"), ("BOWL", "Bowler"), ("ALL", "All-rounder"), ("WK", "Wicket-keeper")]
    LEADERSHIP = [("", "Player"), ("C", "Captain"), ("VC", "Vice-Captain")]
    email = models.EmailField(max_length=254, primary_key=True)
    phone = models.CharField(max_length=20, unique=True)
    team = models.ForeignKey(Team, related_name="players", on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    role = models.CharField(max_length=5, choices=ROLES, default="BAT")
    leadership = models.CharField(max_length=2, choices=LEADERSHIP, blank=True, default="")
    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["team", "leadership"],
                condition=models.Q(leadership__in=["C", "VC"]),
                name="unique_team_captain_or_vc",
            )
        ]
    def __str__(self): return f"{self.name} ({self.email})"

class Match(models.Model):
    tournament = models.ForeignKey(Tournament, related_name="matches", on_delete=models.CASCADE)
    team_a = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    team_b = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    overs = models.PositiveSmallIntegerField(default=20)
    innings_1_overs = models.PositiveSmallIntegerField(null=True, blank=True)
    innings_2_overs = models.PositiveSmallIntegerField(null=True, blank=True)
    venue = models.CharField(max_length=120, blank=True)
    status = models.CharField(
        max_length=10,
        default="LIVE",
        choices=[("UPCOMING", "Upcoming"), ("LIVE", "Live"), ("DONE", "Completed")],
    )
    man_of_the_match = models.ForeignKey(
        Player, related_name="motm_matches", on_delete=models.SET_NULL, null=True, blank=True
    )
    created = models.DateTimeField(auto_now_add=True)
    def __str__(self): return f"{self.team_a} vs {self.team_b}"

    def overs_for_innings(self, innings_num):
        if int(innings_num) == 1 and self.innings_1_overs is not None:
            return self.innings_1_overs
        if int(innings_num) == 2 and self.innings_2_overs is not None:
            return self.innings_2_overs
        return self.overs

class Ball(models.Model):
    EXTRAS = [("", "None"), ("WD", "Wide"), ("NB", "No ball"), ("B", "Bye"), ("LB", "Leg bye")]
    DISMISSALS = [
        ("", "None"),
        ("CAUGHT", "Caught"),
        ("BOWLED", "Bowled"),
        ("LBW", "LBW"),
        ("STUMPED", "Stumped"),
        ("HIT_WICKET", "Hit wicket"),
        ("RUN_OUT", "Run out"),
        ("OTHER", "Other"),
    ]
    match = models.ForeignKey(Match, related_name="balls", on_delete=models.CASCADE)
    innings = models.PositiveSmallIntegerField(default=1)
    batting_team = models.ForeignKey(Team, related_name="+", on_delete=models.CASCADE)
    batter = models.ForeignKey(Player, related_name="faced", on_delete=models.CASCADE)
    non_striker = models.ForeignKey(
        Player, related_name="non_strike_balls", on_delete=models.CASCADE, null=True, blank=True
    )
    bowler = models.ForeignKey(Player, related_name="bowled", on_delete=models.CASCADE)
    runs = models.PositiveSmallIntegerField(default=0)       # runs off the bat
    extra_type = models.CharField(max_length=2, choices=EXTRAS, blank=True, default="")
    extra_runs = models.PositiveSmallIntegerField(default=0)
    is_wicket = models.BooleanField(default=False)
    dismissal_type = models.CharField(max_length=12, choices=DISMISSALS, blank=True, default="")
    dismissed_batter = models.ForeignKey(
        Player, related_name="dismissals", on_delete=models.CASCADE, null=True, blank=True
    )
    batters_crossed = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ["id"]

    @property
    def legal(self): return self.extra_type not in ("WD", "NB")
    @property
    def total(self): return self.runs + self.extra_runs
    @property
    def out_batter_id(self): return self.dismissed_batter_id or self.batter_id if self.is_wicket else None
