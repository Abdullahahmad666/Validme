import logging

from django.db import transaction
from rest_framework import generics, mixins, permissions, serializers, status, viewsets
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.models import ApiKey
from accounts.scopes import WRITE_SCOPES
from accounts.serializers import ApiKeySerializer, MeSerializer
from accounts.services import (
    ResearchStillRunning,
    TooManyApiKeys,
    delete_account,
    issue_api_key,
    notify_write_scopes,
    revoke_api_key,
)

logger = logging.getLogger(__name__)


class ApiKeyLimit(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "api_key_limit"
    default_detail = "API key limit reached."


class NoApiKeyForAccountChanges(permissions.BasePermission):
    """API keys (MCP) may read, but never manage keys or change the account.
    Otherwise a leaked key could mint replacement keys and survive revocation."""

    message = "Sign in to the web app to manage your account and API keys."

    def has_permission(self, request, view) -> bool:
        if isinstance(request.auth, ApiKey):
            return request.method in permissions.SAFE_METHODS and getattr(view, "api_key_can_read", False)
        return True


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = MeSerializer
    permission_classes = [permissions.IsAuthenticated, NoApiKeyForAccountChanges]
    api_key_can_read = True

    def get_object(self):
        return self.request.user


class ApiKeyViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    """Keys for the MCP server. The raw key is returned once, on create; only its hash is stored. Name and scopes can be
    changed later (web app only)."""

    serializer_class = ApiKeySerializer
    permission_classes = [permissions.IsAuthenticated, NoApiKeyForAccountChanges]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        # Owner isolation: never remove this filter.
        return ApiKey.objects.filter(user=self.request.user, revoked=False).order_by("-created_at")

    def create(self, request, *args, **kwargs):
        body = self.get_serializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            key, raw = issue_api_key(request.user, body.validated_data["name"], body.validated_data.get("scopes"))
        except TooManyApiKeys as exc:
            raise ApiKeyLimit(str(exc)) from exc
        added = [s for s in key.scopes if s in WRITE_SCOPES]
        transaction.on_commit(lambda: notify_write_scopes(key, added))
        return Response({**ApiKeySerializer(key).data, "key": raw}, status=status.HTTP_201_CREATED)

    def perform_update(self, serializer):
        before = list(serializer.instance.scopes or [])
        key = serializer.save()
        if before != key.scopes:
            # Audit trail without secrets: which key, old and new scopes.
            logger.info("api key %s scopes changed by user %s: %s -> %s", key.prefix, key.user_id, before, key.scopes)
        added = [s for s in key.scopes if s in WRITE_SCOPES and s not in before]
        transaction.on_commit(lambda: notify_write_scopes(key, added))

    def perform_destroy(self, instance):
        revoke_api_key(instance)


class DeleteAccountSerializer(serializers.Serializer):
    password = serializers.CharField(required=False, allow_blank=True, max_length=4096, trim_whitespace=False)
    confirm_email = serializers.CharField(required=False, allow_blank=True, max_length=254)


class DeleteAccountView(APIView):
    """POST /me/delete {password} (or {confirm_email} for accounts without a password, e.g. Google sign-in).
    Deletes the account and everything it owns, after revoking any paid plan. Web sessions only."""

    permission_classes = [permissions.IsAuthenticated, NoApiKeyForAccountChanges]
    throttle_scope = "account"

    def get_throttles(self):
        return [*super().get_throttles(), ScopedRateThrottle()]

    def post(self, request):
        from django.contrib.auth import logout

        from billing.providers.polar import ProviderUnavailable

        body = DeleteAccountSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        user = request.user
        if user.has_usable_password():
            if not user.check_password(body.validated_data.get("password", "")):
                return Response(
                    {"error": {"code": "wrong_password", "message": "That password isn't right."}}, status=status.HTTP_400_BAD_REQUEST
                )
        elif not user.email or body.validated_data.get("confirm_email", "").strip().lower() != user.email.lower():
            return Response(
                {"error": {"code": "confirm_email", "message": "Type your sign-in email exactly to confirm."}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            delete_account(user)
        except ResearchStillRunning as exc:
            return Response({"error": {"code": "research_running", "message": str(exc)}}, status=status.HTTP_409_CONFLICT)
        except ProviderUnavailable as exc:
            return Response(
                {"error": {"code": "provider_unavailable", "message": str(exc)}}, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        logout(request)
        logger.info("account deleted")
        return Response(status=status.HTTP_204_NO_CONTENT)
