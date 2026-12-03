import hashlib
import secrets

from django.db import models


def hash_key(key):
    return hashlib.sha256(key.encode()).hexdigest()


class ApiClient(models.Model):
    """An external system (ERP, website) allowed to read employee and task data."""

    name = models.CharField(max_length=100, unique=True)
    key_hash = models.CharField(max_length=64, unique=True, editable=False)
    is_active = models.BooleanField(default=True, help_text="Untick to block this system.")
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "connected system"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def set_new_key(self):
        """Only the hash is stored, so the returned key cannot be recovered later."""
        key = f"tm_{secrets.token_urlsafe(32)}"
        self.key_hash = hash_key(key)
        return key
