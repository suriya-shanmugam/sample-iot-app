from django.contrib import admin
from .models import Camera

@admin.register(Camera)
class CameraAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "url", "created_at")
    search_fields = ("name", "user__email", "user__username")
