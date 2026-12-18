from django.contrib.auth.backends import ModelBackend

from .models import AppUser


class EmailBackend(ModelBackend):
    """Sign in with the account's email address (also in Django Admin, whose form calls it "username")."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        email = (username or kwargs.get("email") or "").strip().lower()
        if not email or password is None:
            return None
        user = AppUser.objects.filter(email=email).first()
        if user is None:
            AppUser().set_password(password)  # same work as a real check, so timing doesn't reveal accounts
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

    def get_user(self, user_id):
        user = AppUser.objects.filter(pk=user_id).first()
        return user if user and self.user_can_authenticate(user) else None
