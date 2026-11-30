import re

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .constants import GRID_COLUMNS, GRID_ROWS
from .models import Location, Pallet, Role, Shuttle, StockMovement, User

CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")  # no spaces/control chars in identifiers
CELL_RE = re.compile(rf"^[{GRID_COLUMNS}][1-{GRID_ROWS}]$")


class PalletSerializer(serializers.ModelSerializer):
    location = serializers.SlugRelatedField(slug_field="code", read_only=True)
    loaded_by = serializers.SlugRelatedField(slug_field="username", read_only=True)
    unloaded_by = serializers.SlugRelatedField(slug_field="username", read_only=True)

    class Meta:
        model = Pallet
        fields = ["id", "pallet_number", "barcode", "item_name", "quantity", "status", "location",
                  "loaded_by", "loaded_at", "unloaded_by", "unloaded_at"]


class LocationSerializer(serializers.ModelSerializer):
    state = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["code", "column", "row", "is_transfer_point", "state", "pallet"]

    def _pallet(self, obj):
        stored = getattr(obj, "stored_pallets", None)
        if stored is None:
            stored = list(obj.pallets.filter(status=Pallet.Status.STORED))
        return stored[0] if stored else None

    def get_state(self, obj):
        if obj.is_transfer_point:
            return "transfer_point"
        return "occupied" if self._pallet(obj) else "free"

    def get_pallet(self, obj):
        pallet = self._pallet(obj)
        return PalletSerializer(pallet).data if pallet else None


class LoadSerializer(serializers.Serializer):
    pallet_number = serializers.CharField(max_length=50, trim_whitespace=True)
    barcode = serializers.CharField(max_length=64, trim_whitespace=True)
    item_name = serializers.CharField(max_length=200, trim_whitespace=True)
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000)
    destination = serializers.CharField(max_length=2, trim_whitespace=True)

    def validate_pallet_number(self, value):
        if not CODE_RE.match(value):
            raise serializers.ValidationError("Use letters, numbers, '-', '_', '.' or '/' (no spaces).")
        return value.upper()  # PAL-1 and pal-1 are the same pallet

    def validate_barcode(self, value):
        if not CODE_RE.match(value):
            raise serializers.ValidationError("Use letters, numbers, '-', '_', '.' or '/' (no spaces).")
        return value

    def validate_item_name(self, value):
        if any(ord(c) < 32 for c in value):
            raise serializers.ValidationError("Item name contains invalid characters.")
        return value

    def validate_destination(self, value):
        value = value.upper()
        if not CELL_RE.match(value):
            raise serializers.ValidationError(f"Use a location from {GRID_COLUMNS[0]}1 to {GRID_COLUMNS[-1]}{GRID_ROWS}.")
        return value


class MovementSerializer(serializers.ModelSerializer):
    location = serializers.SlugRelatedField(slug_field="code", read_only=True)
    performed_by = serializers.SlugRelatedField(slug_field="username", read_only=True)

    class Meta:
        model = StockMovement
        fields = ["id", "movement_type", "pallet_number", "barcode", "item_name", "quantity",
                  "location", "performed_by", "created_at"]


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "battery_percent", "updated_at"]


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "role", "is_active", "date_joined", "last_login"]
        read_only_fields = fields


ASSIGNABLE_ROLES = [Role.AUDITOR, Role.TECHNICIAN]  # admins are not created through the API


def _check_password(value, user=None):
    if len(value) > 128 or any(c.isspace() for c in value):
        raise serializers.ValidationError("Password must be at most 128 characters with no spaces.")
    validate_password(value, user=user)
    return value


class UserCreateSerializer(serializers.Serializer):
    username = serializers.RegexField(r"^[A-Za-z0-9_.@-]+$", max_length=150)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    role = serializers.ChoiceField(choices=ASSIGNABLE_ROLES)

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("This username is already taken.")
        return value

    def validate(self, attrs):
        _check_password(attrs["password"], user=User(username=attrs["username"]))
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class UserUpdateSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=ASSIGNABLE_ROLES, required=False)
    is_active = serializers.BooleanField(required=False)


class PasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_password(self, value):
        return _check_password(value, user=self.context.get("target"))
