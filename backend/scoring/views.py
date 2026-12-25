import hmac
import secrets
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Sum, Count, Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, action, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError as DRFValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from .models import Tournament, Team, Player, Match, Ball, EmailOTP
from .serializers import (
    TournamentSerializer,
    TeamSerializer,
    PlayerSerializer,
    MatchSerializer,
    BallSerializer,
    build_innings_summary,
    compute_man_of_the_match,
    should_auto_complete_match,
    sync_match_completion,
)

User = get_user_model()


def _is_main_admin(user):
    return bool(user and user.is_authenticated and (user.is_superuser or user.is_staff))


def assert_can_manage_tournament(request, tournament):
    if not tournament:
        return
    if _is_main_admin(request.user):
        return
    if tournament.owner_id is None:
        if not settings.DEBUG:
            raise PermissionDenied("This tournament has no assigned organizer.")
        return
    if tournament.owner_id != request.user.id:
        raise PermissionDenied("Only the organizer who created this tournament can modify it.")


def _user_role(user):
    if user.is_superuser:
        return "SUPERUSER"
    if user.is_staff:
        return "MAIN_ADMIN"
    if user.tournaments.exists():
        return "ORGANIZER"
    if user.email and Player.objects.filter(email__iexact=user.email).exists():
        return "PLAYER"
    return "MAIN_USER"


def _user_payload(user):
    player = Player.objects.filter(email__iexact=user.email).first() if user.email else None
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "is_superuser": user.is_superuser,
        "is_staff": user.is_staff,
        "is_main_admin": _is_main_admin(user),
        "role": _user_role(user),
        "owned_tournament_ids": list(user.tournaments.values_list("id", flat=True)),
        "player_email": player.email if player else None,
        "player_name": player.name if player else None,
    }


@api_view(["POST"])
@permission_classes([AllowAny])
def send_otp(request):
    email = (request.data.get("email") or "").strip().lower()
    purpose = (request.data.get("purpose") or "").strip().upper()
    if purpose not in ("REGISTER", "PLAYER_REGISTER", "RESET"):
        return Response({"detail": "Invalid OTP purpose."}, status=status.HTTP_400_BAD_REQUEST)
    try:
        validate_email(email)
    except DjangoValidationError:
        return Response({"email": "Enter a valid email address."}, status=status.HTTP_400_BAD_REQUEST)

    user_exists = User.objects.filter(email__iexact=email).exists()
    if purpose in ("REGISTER", "PLAYER_REGISTER") and user_exists:
        return Response(
            {"email": "An account with this email already exists. Please log in instead."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if purpose == "PLAYER_REGISTER" and not Player.objects.filter(email__iexact=email).exists():
        return Response(
            {"email": "No player found with this email. Ask your team organizer to add you first."},
            status=status.HTTP_404_NOT_FOUND,
        )
    if purpose == "RESET" and not user_exists:
        return Response(
            {"email": "No account found with this email."},
            status=status.HTTP_404_NOT_FOUND,
        )

    EmailOTP.objects.filter(email=email, purpose=purpose, used=False).update(used=True)
    code = f"{secrets.randbelow(1000000):06d}"
    EmailOTP.objects.create(
        email=email,
        purpose=purpose,
        code=code,
        expires_at=timezone.now() + timedelta(minutes=10),
    )

    subject = (
        "Mana Heroes — Registration OTP"
        if purpose in ("REGISTER", "PLAYER_REGISTER")
        else "Mana Heroes — Password Reset OTP"
    )
    body = (
        f"Your Mana Heroes verification OTP is: {code}\n\n"
        "This code expires in 10 minutes."
    )
    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)

    payload = {"ok": True, "message": f"OTP sent to {email}."}
    if settings.DEBUG and settings.EMAIL_BACKEND == "django.core.mail.backends.console.EmailBackend":
        payload["dev_otp"] = code
    return Response(payload)


@api_view(["POST"])
@permission_classes([AllowAny])
def register_organizer(request):
    email = (request.data.get("email") or "").strip().lower()
    password = request.data.get("password") or ""
    otp = (request.data.get("otp") or "").strip()
    tournament_name = (request.data.get("tournament_name") or "").strip()
    venue = (request.data.get("venue") or "").strip()

    errors = {}
    try:
        validate_email(email)
    except DjangoValidationError:
        errors["email"] = "Enter a valid email address."
    if len(password) < 6:
        errors["password"] = "Password must be at least 6 characters."
    if not otp:
        errors["otp"] = "Enter the 6-digit OTP sent to your email."
    if not tournament_name:
        errors["tournament_name"] = "Tournament name is required."
    if not venue:
        errors["venue"] = "Venue is required."
    if errors:
        return Response(errors, status=status.HTTP_400_BAD_REQUEST)

    if User.objects.filter(email__iexact=email).exists():
        return Response({"email": "An account with this email already exists."}, status=status.HTTP_400_BAD_REQUEST)
    if Tournament.objects.filter(name__iexact=tournament_name).exists():
        return Response({"tournament_name": f'Tournament "{tournament_name}" already exists.'}, status=status.HTTP_400_BAD_REQUEST)

    otp_row = (
        EmailOTP.objects.filter(email=email, purpose="REGISTER", used=False)
        .order_by("-created")
        .first()
    )
    if not otp_row or otp_row.expires_at < timezone.now() or not hmac.compare_digest(otp_row.code, otp):
        return Response({"otp": "Invalid or expired OTP. Request a new OTP and try again."}, status=status.HTTP_400_BAD_REQUEST)

    with transaction.atomic():
        otp_row.used = True
        otp_row.save(update_fields=["used"])
        user = User.objects.create_user(username=email, email=email, password=password)
        tournament = Tournament.objects.create(owner=user, name=tournament_name, location=venue)
        token, _ = Token.objects.get_or_create(user=user)

    return Response(
        {
            "token": token.key,
            "user": _user_payload(user),
            "tournament": TournamentSerializer(tournament).data,
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def register_player(request):
    email = (request.data.get("email") or "").strip().lower()
    password = request.data.get("password") or ""
    otp = (request.data.get("otp") or "").strip()

    errors = {}
    try:
        validate_email(email)
    except DjangoValidationError:
        errors["email"] = "Enter a valid email address."
    if len(password) < 6:
        errors["password"] = "Password must be at least 6 characters."
    if not otp:
        errors["otp"] = "Enter the 6-digit OTP sent to your email."
    if errors:
        return Response(errors, status=status.HTTP_400_BAD_REQUEST)

    if User.objects.filter(email__iexact=email).exists():
        return Response({"email": "An account with this email already exists. Please log in."}, status=status.HTTP_400_BAD_REQUEST)

    player = Player.objects.filter(email__iexact=email).first()
    if not player:
        return Response(
            {"email": "No player found with this email. Ask your team organizer to add you first."},
            status=status.HTTP_404_NOT_FOUND,
        )

    otp_row = (
        EmailOTP.objects.filter(email=email, purpose="PLAYER_REGISTER", used=False)
        .order_by("-created")
        .first()
    )
    if not otp_row or otp_row.expires_at < timezone.now() or not hmac.compare_digest(otp_row.code, otp):
        return Response({"otp": "Invalid or expired OTP. Request a new OTP and try again."}, status=status.HTTP_400_BAD_REQUEST)

    with transaction.atomic():
        otp_row.used = True
        otp_row.save(update_fields=["used"])
        user = User.objects.create_user(username=player.email, email=player.email, password=password)
        token, _ = Token.objects.get_or_create(user=user)

    return Response(
        {"token": token.key, "user": _user_payload(user)},
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def login_organizer(request):
    identifier = (request.data.get("email") or request.data.get("username") or "").strip()
    password = request.data.get("password") or ""
    if not identifier or not password:
        return Response({"detail": "Email/username and password are required."}, status=status.HTTP_400_BAD_REQUEST)

    user = authenticate(username=identifier, password=password)
    if not user:
        user_obj = (
            User.objects.filter(Q(email__iexact=identifier) | Q(username__iexact=identifier)).first()
        )
        if user_obj:
            user = authenticate(username=user_obj.username, password=password)
    if not user:
        if not User.objects.filter(email__iexact=identifier).exists() and Player.objects.filter(email__iexact=identifier).exists():
            return Response(
                {"detail": "This player email is not registered yet. Use Player Register with OTP to create your password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        return Response({"detail": "Invalid credentials."}, status=status.HTTP_401_UNAUTHORIZED)

    token, _ = Token.objects.get_or_create(user=user)
    return Response({"token": token.key, "user": _user_payload(user)})


@api_view(["POST"])
@permission_classes([AllowAny])
def reset_password(request):
    email = (request.data.get("email") or "").strip().lower()
    otp = (request.data.get("otp") or "").strip()
    new_password = request.data.get("new_password") or ""

    if not email or not otp:
        return Response({"detail": "Email and OTP are required."}, status=status.HTTP_400_BAD_REQUEST)
    if len(new_password) < 6:
        return Response({"new_password": "New password must be at least 6 characters."}, status=status.HTTP_400_BAD_REQUEST)

    user = User.objects.filter(email__iexact=email).first()
    if not user:
        return Response({"email": "No organizer account found with this email."}, status=status.HTTP_404_NOT_FOUND)

    otp_row = (
        EmailOTP.objects.filter(email=email, purpose="RESET", used=False)
        .order_by("-created")
        .first()
    )
    if not otp_row or otp_row.expires_at < timezone.now() or not hmac.compare_digest(otp_row.code, otp):
        return Response({"otp": "Invalid or expired OTP. Request a new OTP and try again."}, status=status.HTTP_400_BAD_REQUEST)

    with transaction.atomic():
        otp_row.used = True
        otp_row.save(update_fields=["used"])
        user.set_password(new_password)
        user.save(update_fields=["password"])

    return Response({"ok": True, "message": "Password changed successfully. You can now log in."})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def current_user(request):
    return Response({"user": _user_payload(request.user)})


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    return Response({"status": "ok", "timestamp": timezone.now().isoformat()})


def _serialize_admin_user(u, player_emails):
    role = "SUPERUSER" if u.is_superuser else "MAIN_ADMIN" if u.is_staff else None
    if role is None:
        if u.tournaments.exists():
            role = "ORGANIZER"
        elif u.email and u.email.lower() in player_emails:
            role = "PLAYER"
        else:
            role = "MAIN_USER"
    return {
        "id": u.id,
        "username": u.username,
        "email": u.email,
        "is_superuser": u.is_superuser,
        "is_staff": u.is_staff,
        "is_main_admin": bool(u.is_superuser or u.is_staff),
        "role": role,
        "is_active": u.is_active,
        "player_email": u.email if u.email and u.email.lower() in player_emails else None,
        "tournaments": [{"id": t.id, "name": t.name} for t in u.tournaments.all()],
        "date_joined": u.date_joined.isoformat(),
    }


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def superuser_users(request):
    if not _is_main_admin(request.user):
        raise PermissionDenied("Main Admin or Superuser access required.")

    if request.method == "GET":
        users = User.objects.prefetch_related("tournaments").order_by("-date_joined")
        player_emails = {e.lower() for e in Player.objects.values_list("email", flat=True)}
        return Response([_serialize_admin_user(u, player_emails) for u in users])

    email = (request.data.get("email") or "").strip().lower()
    password = request.data.get("password") or ""
    role_type = (request.data.get("role_type") or "MAIN_USER").strip().upper()
    tournament_name = (request.data.get("tournament_name") or "").strip()
    venue = (request.data.get("venue") or "").strip()

    if role_type == "SUPERUSER" and not request.user.is_superuser:
        raise PermissionDenied("Only a Superuser can create another Superuser account.")
    if role_type == "MAIN_ADMIN" and not request.user.is_superuser:
        raise PermissionDenied("Only a Superuser can create a Main Admin account.")

    try:
        validate_email(email)
    except DjangoValidationError:
        return Response({"email": "Enter a valid email address."}, status=status.HTTP_400_BAD_REQUEST)
    if len(password) < 6:
        return Response({"password": "Password must be at least 6 characters."}, status=status.HTTP_400_BAD_REQUEST)
    if User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).exists():
        return Response({"email": "A user with this email already exists."}, status=status.HTTP_400_BAD_REQUEST)
    if role_type == "PLAYER" and not Player.objects.filter(email__iexact=email).exists():
        return Response(
            {"email": "No player record found with this email. Add the player to a team first."},
            status=status.HTTP_404_NOT_FOUND,
        )
    if tournament_name and Tournament.objects.filter(name__iexact=tournament_name).exists():
        return Response(
            {"tournament_name": f'Tournament "{tournament_name}" already exists.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    is_su = role_type == "SUPERUSER"
    is_staff = role_type in ("SUPERUSER", "MAIN_ADMIN")

    with transaction.atomic():
        user = User.objects.create_user(
            username=email,
            email=email,
            password=password,
            is_superuser=is_su,
            is_staff=is_staff,
        )
        tournament = None
        if tournament_name:
            tournament = Tournament.objects.create(owner=user, name=tournament_name, location=venue)

    return Response(
        {
            "user": _user_payload(user),
            "tournament": TournamentSerializer(tournament).data if tournament else None,
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def superuser_user_detail(request, user_id):
    if not _is_main_admin(request.user):
        raise PermissionDenied("Main Admin or Superuser access required.")

    target = User.objects.filter(pk=user_id).first()
    if not target:
        return Response({"detail": "User not found."}, status=status.HTTP_404_NOT_FOUND)

    player_emails = {e.lower() for e in Player.objects.values_list("email", flat=True)}
    if request.method == "GET":
        return Response(_serialize_admin_user(target, player_emails))

    # Main Admin cannot modify or delete Superuser or other Main Admin accounts
    if not request.user.is_superuser and (target.is_superuser or (target.is_staff and target.id != request.user.id)):
        raise PermissionDenied("Only a Superuser can modify or delete Superuser/Main Admin accounts.")

    if request.method == "DELETE":
        if target.id == request.user.id:
            return Response(
                {"detail": "You cannot delete the currently logged-in account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # PATCH
    if "email" in request.data:
        new_email = (request.data.get("email") or "").strip().lower()
        try:
            validate_email(new_email)
        except DjangoValidationError:
            return Response({"email": "Enter a valid email address."}, status=status.HTTP_400_BAD_REQUEST)
        if User.objects.exclude(pk=target.id).filter(Q(email__iexact=new_email) | Q(username__iexact=new_email)).exists():
            return Response({"email": "Another user already uses this email."}, status=status.HTTP_400_BAD_REQUEST)
        target.email = new_email
        if "@" in target.username:
            target.username = new_email

    if "is_superuser" in request.data:
        if not request.user.is_superuser:
            raise PermissionDenied("Only a Superuser can change Superuser permissions.")
        next_su = bool(request.data.get("is_superuser"))
        if target.id == request.user.id and not next_su:
            return Response(
                {"detail": "You cannot remove superuser access from your own account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target.is_superuser = next_su
        if next_su:
            target.is_staff = True

    if "is_staff" in request.data:
        if not request.user.is_superuser:
            raise PermissionDenied("Only a Superuser can change Main Admin permissions.")
        next_staff = bool(request.data.get("is_staff"))
        if target.id == request.user.id and not next_staff:
            return Response(
                {"detail": "You cannot remove staff/admin access from your own account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if target.is_superuser and not next_staff:
            return Response(
                {"detail": "Remove Superuser access before removing Main Admin access."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target.is_staff = next_staff

    if "is_active" in request.data:
        next_active = bool(request.data.get("is_active"))
        if target.id == request.user.id and not next_active:
            return Response(
                {"detail": "You cannot deactivate your own account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        target.is_active = next_active

    new_password = request.data.get("password") or ""
    if new_password:
        if len(new_password) < 6:
            return Response({"password": "Password must be at least 6 characters."}, status=status.HTTP_400_BAD_REQUEST)
        target.set_password(new_password)

    target.save()
    return Response(_serialize_admin_user(target, player_emails))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def superuser_overview(request):
    if not _is_main_admin(request.user):
        raise PermissionDenied("Main Admin or Superuser access required.")
    return Response(
        {
            "users": User.objects.count(),
            "superusers": User.objects.filter(is_superuser=True).count(),
            "main_admins": User.objects.filter(is_staff=True, is_superuser=False).count(),
            "tournaments": Tournament.objects.count(),
            "teams": Team.objects.count(),
            "players": Player.objects.count(),
            "matches": Match.objects.count(),
            "live_matches": Match.objects.filter(status="LIVE").count(),
            "upcoming_matches": Match.objects.filter(status="UPCOMING").count(),
            "completed_matches": Match.objects.filter(status="DONE").count(),
            "balls": Ball.objects.count(),
        }
    )


send_otp.cls.throttle_scope = "otp"
register_organizer.cls.throttle_scope = "auth"
register_player.cls.throttle_scope = "auth"
login_organizer.cls.throttle_scope = "auth"
reset_password.cls.throttle_scope = "auth"


class TournamentViewSet(viewsets.ModelViewSet):
    queryset = Tournament.objects.select_related("owner").order_by("-created")
    serializer_class = TournamentSerializer

    def _resolve_superuser_owner(self, fallback=None):
        if not _is_main_admin(self.request.user):
            return fallback
        if "owner" not in self.request.data:
            return fallback
        raw = self.request.data.get("owner")
        if raw in (None, ""):
            return None
        owner = User.objects.filter(pk=raw).first()
        if not owner:
            raise DRFValidationError({"owner": "Selected owner account does not exist."})
        return owner

    def perform_create(self, serializer):
        owner = self._resolve_superuser_owner(fallback=self.request.user)
        serializer.save(owner=owner)

    def perform_update(self, serializer):
        assert_can_manage_tournament(self.request, serializer.instance)
        owner = self._resolve_superuser_owner(fallback=serializer.instance.owner)
        serializer.save(owner=owner)

    def perform_destroy(self, instance):
        assert_can_manage_tournament(self.request, instance)
        instance.delete()


class TeamViewSet(viewsets.ModelViewSet):
    serializer_class = TeamSerializer

    def get_queryset(self):
        qs = Team.objects.select_related("tournament").prefetch_related("players").order_by("name")
        tournament_id = self.request.query_params.get("tournament")
        if tournament_id:
            qs = qs.filter(tournament_id=tournament_id)
        return qs

    def perform_create(self, serializer):
        assert_can_manage_tournament(self.request, serializer.validated_data["tournament"])
        serializer.save()

    def perform_update(self, serializer):
        assert_can_manage_tournament(self.request, serializer.instance.tournament)
        serializer.save()

    def perform_destroy(self, instance):
        assert_can_manage_tournament(self.request, instance.tournament)
        instance.delete()


class PlayerViewSet(viewsets.ModelViewSet):
    queryset = Player.objects.select_related("team", "team__tournament")
    serializer_class = PlayerSerializer
    lookup_value_regex = r"[^/]+"

    def perform_create(self, serializer):
        assert_can_manage_tournament(self.request, serializer.validated_data["team"].tournament)
        serializer.save()

    def perform_update(self, serializer):
        assert_can_manage_tournament(self.request, serializer.instance.team.tournament)
        new_team = serializer.validated_data.get("team")
        if new_team:
            assert_can_manage_tournament(self.request, new_team.tournament)
        serializer.save()

    def perform_destroy(self, instance):
        assert_can_manage_tournament(self.request, instance.team.tournament)
        instance.delete()

    @action(detail=True)
    def profile(self, request, pk=None):
        player = self.get_object()
        balls = list(
            Ball.objects.filter(
                Q(batter=player)
                | Q(non_striker=player)
                | Q(bowler=player)
                | Q(dismissed_batter=player)
            )
            .select_related("match", "match__tournament", "match__team_a", "match__team_b", "batter", "non_striker", "bowler", "dismissed_batter")
            .order_by("match_id", "innings", "id")
        )

        # Aggregate batting per (match_id, innings) and bowling per (match_id, innings)
        bat_innings = {}
        bowl_innings = {}
        match_map = {}

        for b in balls:
            m = b.match
            m_entry = match_map.setdefault(
                m.id,
                {
                    "match_id": m.id,
                    "tournament_name": m.tournament.name,
                    "opponent": m.team_b.name if m.team_a_id == player.team_id else m.team_a.name,
                    "venue": m.venue,
                    "status": m.status,
                    "is_motm": m.man_of_the_match_id == player.email,
                    "created": m.created.isoformat(),
                    "batted": False,
                    "runs": 0,
                    "balls": 0,
                    "fours": 0,
                    "sixes": 0,
                    "out": False,
                    "dismissal": "",
                    "bowled": False,
                    "legal_balls": 0,
                    "runs_conceded": 0,
                    "wickets": 0,
                },
            )
            inn_key = (m.id, b.innings)

            if b.batter_id == player.email or b.non_striker_id == player.email or (b.is_wicket and b.out_batter_id == player.email):
                bi = bat_innings.setdefault(inn_key, {"runs": 0, "balls": 0, "fours": 0, "sixes": 0, "out": False})
                m_entry["batted"] = True
                if b.batter_id == player.email:
                    bi["runs"] += b.runs
                    m_entry["runs"] += b.runs
                    if b.extra_type != "WD":
                        bi["balls"] += 1
                        m_entry["balls"] += 1
                    if b.runs == 4:
                        bi["fours"] += 1
                        m_entry["fours"] += 1
                    if b.runs == 6:
                        bi["sixes"] += 1
                        m_entry["sixes"] += 1
                if b.is_wicket and b.out_batter_id == player.email:
                    bi["out"] = True
                    m_entry["out"] = True
                    m_entry["dismissal"] = b.get_dismissal_type_display() if b.dismissal_type else "Out"

            if b.bowler_id == player.email:
                bw = bowl_innings.setdefault(inn_key, {"legal": 0, "runs": 0, "wickets": 0})
                m_entry["bowled"] = True
                legal_inc = int(b.legal)
                runs_inc = b.runs + (b.extra_runs if b.extra_type in ("WD", "NB") else 0)
                wkt_inc = int(b.is_wicket and b.dismissal_type != "RUN_OUT")
                bw["legal"] += legal_inc
                bw["runs"] += runs_inc
                bw["wickets"] += wkt_inc
                m_entry["legal_balls"] += legal_inc
                m_entry["runs_conceded"] += runs_inc
                m_entry["wickets"] += wkt_inc

        total_runs = sum(x["runs"] for x in bat_innings.values())
        total_balls = sum(x["balls"] for x in bat_innings.values())
        total_fours = sum(x["fours"] for x in bat_innings.values())
        total_sixes = sum(x["sixes"] for x in bat_innings.values())
        dismissals = sum(1 for x in bat_innings.values() if x["out"])
        not_outs = len(bat_innings) - dismissals
        highest_score = max((x["runs"] for x in bat_innings.values()), default=0)
        fifties = sum(1 for x in bat_innings.values() if 50 <= x["runs"] < 100)
        hundreds = sum(1 for x in bat_innings.values() if x["runs"] >= 100)
        bat_avg = round(total_runs / dismissals, 2) if dismissals > 0 else (float(total_runs) if bat_innings else None)
        strike_rate = round((total_runs * 100) / total_balls, 2) if total_balls > 0 else 0.0

        total_legal = sum(x["legal"] for x in bowl_innings.values())
        total_runs_conceded = sum(x["runs"] for x in bowl_innings.values())
        total_wickets = sum(x["wickets"] for x in bowl_innings.values())
        economy = round((total_runs_conceded * 6) / total_legal, 2) if total_legal > 0 else 0.0
        bowl_avg = round(total_runs_conceded / total_wickets, 2) if total_wickets > 0 else None

        best_entry = None
        for x in bowl_innings.values():
            if best_entry is None or (x["wickets"], -x["runs"]) > (best_entry["wickets"], -best_entry["runs"]):
                best_entry = x
        best_bowling = f"{best_entry['wickets']}/{best_entry['runs']}" if best_entry else "—"

        match_history = []
        for item in sorted(match_map.values(), key=lambda x: x["created"], reverse=True):
            item["overs"] = f"{item['legal_balls'] // 6}.{item['legal_balls'] % 6}"
            match_history.append(item)

        return Response(
            {
                "player": {
                    "email": player.email,
                    "name": player.name,
                    "phone": player.phone,
                    "role": player.role,
                    "role_display": player.get_role_display(),
                    "leadership": player.leadership,
                    "leadership_display": player.get_leadership_display(),
                    "team_id": player.team_id,
                    "team_name": player.team.name,
                    "tournament_id": player.team.tournament_id,
                    "tournament_name": player.team.tournament.name,
                },
                "matches_played": len(match_map),
                "motm_count": player.motm_matches.count(),
                "batting": {
                    "innings": len(bat_innings),
                    "runs": total_runs,
                    "balls": total_balls,
                    "not_outs": not_outs,
                    "dismissals": dismissals,
                    "average": bat_avg,
                    "strike_rate": strike_rate,
                    "highest_score": highest_score,
                    "fours": total_fours,
                    "sixes": total_sixes,
                    "fifties": fifties,
                    "hundreds": hundreds,
                },
                "bowling": {
                    "innings": len(bowl_innings),
                    "legal_balls": total_legal,
                    "overs": f"{total_legal // 6}.{total_legal % 6}",
                    "runs_conceded": total_runs_conceded,
                    "wickets": total_wickets,
                    "economy": economy,
                    "average": bowl_avg,
                    "best_bowling": best_bowling,
                },
                "matches": match_history,
            }
        )


class BallViewSet(viewsets.ModelViewSet):
    queryset = Ball.objects.select_related("match__tournament")
    serializer_class = BallSerializer

    def perform_create(self, serializer):
        assert_can_manage_tournament(self.request, serializer.validated_data["match"].tournament)
        serializer.save()

    def perform_update(self, serializer):
        assert_can_manage_tournament(self.request, serializer.instance.match.tournament)
        serializer.save()

    def perform_destroy(self, instance):
        assert_can_manage_tournament(self.request, instance.match.tournament)
        instance.delete()


class MatchViewSet(viewsets.ModelViewSet):
    serializer_class = MatchSerializer

    def get_queryset(self):
        qs = Match.objects.select_related("tournament", "team_a", "team_b", "man_of_the_match").order_by("-created")
        tournament_id = self.request.query_params.get("tournament")
        if tournament_id:
            qs = qs.filter(tournament_id=tournament_id)
        return qs

    def perform_create(self, serializer):
        assert_can_manage_tournament(self.request, serializer.validated_data["tournament"])
        serializer.save()

    def perform_update(self, serializer):
        assert_can_manage_tournament(self.request, serializer.instance.tournament)
        serializer.save()

    def perform_destroy(self, instance):
        assert_can_manage_tournament(self.request, instance.tournament)
        instance.delete()

    @action(detail=False)
    def live(self, request):
        live_matches = []
        for m in self.get_queryset().filter(status="LIVE"):
            sync_match_completion(m)
            if m.status == "LIVE":
                live_matches.append(m)
        payload = [
            {
                "match": MatchSerializer(m).data,
                "innings": build_innings_summary(m),
            }
            for m in live_matches
        ]
        return Response(
            {
                "count": len(payload),
                "updated_at": timezone.now().isoformat(),
                "matches": payload,
            }
        )

    @action(detail=True)
    def summary(self, request, pk=None):
        match = sync_match_completion(self.get_object())
        return Response(
            {
                "match": MatchSerializer(match).data,
                "innings": build_innings_summary(match),
                "updated_at": timezone.now().isoformat(),
            }
        )

    @action(detail=True, methods=["post"])
    def undo(self, request, pk=None):
        with transaction.atomic():
            match = self.get_object()
            assert_can_manage_tournament(request, match.tournament)
            last = match.balls.last()
            if last:
                last.delete()
                if match.status == "DONE" and not should_auto_complete_match(match):
                    match.status = "LIVE"
                    match.man_of_the_match = None
                    match.save(update_fields=["status", "man_of_the_match"])
        return Response({"ok": True})


@api_view(["GET"])
def leaderboard(request):
    tournament_id = request.query_params.get("tournament")
    players = Player.objects.select_related("team")
    bat_filter = ~Q(faced__extra_type="WD")
    bowl_filter = Q(bowled__is_wicket=True) & ~Q(bowled__dismissal_type="RUN_OUT")
    bowl_legal_filter = ~Q(bowled__extra_type__in=["WD", "NB"])
    bowl_runs_extra_filter = Q(bowled__extra_type__in=["WD", "NB"])
    run_filter = Q()
    bowl_all_filter = Q()

    if tournament_id:
        players = players.filter(team__tournament_id=tournament_id)
        run_filter = Q(faced__match__tournament_id=tournament_id)
        bat_filter = bat_filter & Q(faced__match__tournament_id=tournament_id)
        bowl_filter = bowl_filter & Q(bowled__match__tournament_id=tournament_id)
        bowl_legal_filter = bowl_legal_filter & Q(bowled__match__tournament_id=tournament_id)
        bowl_runs_extra_filter = bowl_runs_extra_filter & Q(bowled__match__tournament_id=tournament_id)
        bowl_all_filter = Q(bowled__match__tournament_id=tournament_id)

    bat = (
        players.annotate(
            runs=Sum("faced__runs", filter=run_filter) if tournament_id else Sum("faced__runs"),
            balls=Count("faced", filter=bat_filter),
        )
        .filter(runs__gt=0)
        .order_by("-runs")[:10]
    )
    bowl = (
        players.annotate(
            wickets=Count("bowled", filter=bowl_filter),
            legal_balls=Count("bowled", filter=bowl_legal_filter),
            bat_runs=Sum("bowled__runs", filter=bowl_all_filter) if tournament_id else Sum("bowled__runs"),
            extra_runs=Sum("bowled__extra_runs", filter=bowl_runs_extra_filter),
        )
        .filter(wickets__gt=0)
        .order_by("-wickets")[:10]
    )
    return Response(
        {
            "batters": [
                {
                    "email": p.email,
                    "name": p.name,
                    "team": p.team.name,
                    "runs": p.runs,
                    "balls": p.balls,
                    "strike_rate": round((p.runs * 100) / p.balls, 2) if p.balls > 0 else 0.0,
                }
                for p in bat
            ],
            "bowlers": [
                {
                    "email": p.email,
                    "name": p.name,
                    "team": p.team.name,
                    "wickets": p.wickets,
                    "overs": f"{p.legal_balls // 6}.{p.legal_balls % 6}",
                    "economy": (
                        round((((p.bat_runs or 0) + (p.extra_runs or 0)) * 6) / p.legal_balls, 2)
                        if p.legal_balls > 0
                        else 0.0
                    ),
                }
                for p in bowl
            ],
        }
    )
