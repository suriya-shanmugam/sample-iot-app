from django.conf import settings
from django.db import models
from django.core.validators import URLValidator
from django.urls import reverse

class Camera(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cameras")
    name = models.CharField(max_length=100)
    url = models.URLField(validators=[URLValidator()], help_text="Cloudflared URL to the camera (e.g., https://cam.example.com/mjpeg)")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("user", "name")]  # prevent duplicate names per user
        ordering = ["-created_at"]

    def get_absolute_url(self):
        return reverse("camera_edit", args=[self.pk])

    def __str__(self):
        return f"{self.name} ({self.user})"
