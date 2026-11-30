from datetime import timedelta

from django.contrib.auth import authenticate
from django.db import connection
from django.db.models import Prefetch, Q
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from django.conf import settings

from . import services
from .exceptions import WarehouseError
from .models import Location, Pallet, Role, Shuttle, StockMovement, User
from .permissions import IsAdminRole, IsAuditorOrAdmin, IsTechnicianOrAdmin
from .serializers import (
    LoadSerializer, LocationSerializer, MovementSerializer, PalletSerializer, PasswordResetSerializer,
    ShuttleSerializer, UserCreateSerializer, UserSerializer, UserUpdateSerializer,
)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def health(request):
    """Unauthenticated readiness probe; also proves the database is reachable."""
    connection.ensure_connection()
    return Response({"status": "ok"})


# --- Auth --------------------------------------------------------------------------------------------

class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        user = authenticate(request=request, username=username, password=password)  # rejects inactive users
        if user is None:
            raise WarehouseError("invalid_credentials", "Invalid username or password.", status.HTTP_401_UNAUTHORIZED)
        Token.objects.filter(user=user).delete()  # one live session token per user; rotates on every login
        token = Token.objects.create(user=user)
        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])
        expires = token.created + timedelta(hours=settings.TOKEN_TTL_HOURS)
        return Response({"token": token.key, "expires_at": expires, "user": UserSerializer(user).data})


class LogoutView(APIView):
    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)


# --- Warehouse (all roles can read) ------------------------------------------------------------------

def _locations_queryset():
    stored = Pallet.objects.filter(status=Pallet.Status.STORED).select_related("loaded_by")
    return Location.objects.prefetch_related(Prefetch("pallets", queryset=stored, to_attr="stored_pallets"))


class LocationListView(APIView):
    """The whole floor in one call, designed for the UI's polling loop."""

    def get(self, request):
        locations = list(_locations_queryset())
        data = LocationSerializer(locations, many=True).data
        occupied = sum(1 for loc in data if loc["state"] == "occupied")
        total = sum(1 for loc in data if loc["state"] != "transfer_point")
        return Response({
            "locations": data,
            "summary": {"total_storage": total, "occupied": occupied, "free": total - occupied},
            "server_time": timezone.now(),
        })


class LocationDetailView(APIView):
    def get(self, request, code):
        location = _locations_queryset().filter(code=code.upper()).first()
        if location is None:
            raise NotFound("Location not found.")
        return Response(LocationSerializer(location).data)


class PalletListView(APIView):
    def get(self, request):
        qs = Pallet.objects.select_related("location", "loaded_by", "unloaded_by")
        status_filter = request.query_params.get("status")
        if status_filter in Pallet.Status.values:
            qs = qs.filter(status=status_filter)
        q = request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(pallet_number__icontains=q) | Q(barcode__icontains=q) | Q(item_name__icontains=q))
        try:
            limit = max(1, min(int(request.query_params.get("limit", 100)), 500))
        except ValueError:
            limit = 100
        return Response(PalletSerializer(qs[:limit], many=True).data)


class PalletDetailView(APIView):
    def get(self, request, pk):
        pallet = Pallet.objects.select_related("location", "loaded_by", "unloaded_by").filter(pk=pk).first()
        if pallet is None:
            raise NotFound("Pallet not found.")
        return Response(PalletSerializer(pallet).data)


class ShuttleView(APIView):
    def get(self, request):
        shuttle = Shuttle.objects.order_by("id").first()
        if shuttle is None:
            raise NotFound("No shuttle is configured.")
        return Response(ShuttleSerializer(shuttle).data)


# --- Stock operations (technician + admin) -----------------------------------------------------------

class LoadView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        data = LoadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        pallet = services.load_pallet(user=request.user, **data.validated_data)
        return Response(
            {"message": f"Pallet {pallet.pallet_number} loaded to {pallet.location.code}.",
             "pallet": PalletSerializer(pallet).data},
            status=status.HTTP_201_CREATED,
        )


class UnloadView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request, code):
        pallet, location = services.unload_location(user=request.user, code=code.upper())
        return Response({"message": f"Pallet {pallet.pallet_number} returned to A1 from {location.code}.",
                         "pallet": PalletSerializer(pallet).data})


# --- Auditor dashboard (auditor + admin) -------------------------------------------------------------

class DashboardView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        capacity = services.storage_capacity()
        occupied = services.current_occupied()
        stored = Pallet.objects.filter(status=Pallet.Status.STORED).select_related("location", "loaded_by")
        recent = StockMovement.objects.select_related("location", "performed_by")[:20]
        return Response({
            "current": {
                "total_storage": capacity, "occupied": occupied, "free": capacity - occupied,
                "occupancy_percent": round(100 * occupied / capacity, 1) if capacity else 0,
            },
            "history": services.occupancy_history(),
            "pallets": PalletSerializer(stored.order_by("location__row", "location__column"), many=True).data,
            "recent_movements": MovementSerializer(recent, many=True).data,
            "generated_at": timezone.now(),
        })


# --- User administration (admin only) ----------------------------------------------------------------

class UserViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                  mixins.UpdateModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAdminRole]
    queryset = User.objects.order_by("username")
    serializer_class = UserSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        return {"create": UserCreateSerializer, "partial_update": UserUpdateSerializer,
                "update": UserUpdateSerializer}.get(self.action, UserSerializer)

    def create(self, request, *args, **kwargs):
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    def _guard_target(self, target):
        if target.role == Role.ADMIN or target.pk == self.request.user.pk:
            raise WarehouseError("protected_account", "Admin accounts cannot be changed here.",
                                 status.HTTP_403_FORBIDDEN)

    def partial_update(self, request, *args, **kwargs):
        target = self.get_object()
        self._guard_target(target)
        serializer = UserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(target, field, value)
        target.save()
        if not target.is_active:
            Token.objects.filter(user=target).delete()
        return Response(UserSerializer(target).data)

    def destroy(self, request, *args, **kwargs):
        """'Remove access' = deactivate + revoke sessions. Rows are kept because the audit ledger references them."""
        target = self.get_object()
        self._guard_target(target)
        target.is_active = False
        target.save(update_fields=["is_active"])
        Token.objects.filter(user=target).delete()
        return Response(UserSerializer(target).data)

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        target = self.get_object()
        self._guard_target(target)
        serializer = PasswordResetSerializer(data=request.data, context={"target": target})
        serializer.is_valid(raise_exception=True)
        target.set_password(serializer.validated_data["password"])
        target.save(update_fields=["password"])
        Token.objects.filter(user=target).delete()  # force re-login with the new password
        return Response({"message": f"Password reset for {target.username}."})
