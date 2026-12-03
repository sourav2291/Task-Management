from django.contrib import admin, messages

from .models import ApiClient


@admin.register(ApiClient)
class ApiClientAdmin(admin.ModelAdmin):
    list_display = ["name", "is_active", "created_at", "last_used_at"]
    readonly_fields = ["created_at", "last_used_at"]
    actions = ["replace_key"]

    def show_key(self, request, client, key):
        self.message_user(
            request, f"API key for {client}: {key} (copy it now, it is not shown again)",
            messages.WARNING,
        )

    def save_model(self, request, obj, form, change):
        key = None if change else obj.set_new_key()
        super().save_model(request, obj, form, change)
        if key:
            self.show_key(request, obj, key)

    @admin.action(description="Replace API key (the old key stops working)", permissions=["change"])
    def replace_key(self, request, queryset):
        for client in queryset:
            key = client.set_new_key()
            client.save(update_fields=["key_hash"])
            self.show_key(request, client, key)
