from django import forms
from .models import Camera

class CameraForm(forms.ModelForm):
    class Meta:
        model = Camera
        fields = ["name", "url"]

    def clean_url(self):
        url = self.cleaned_data["url"].strip()
        # Optional: enforce https and a host (Cloudflared is typically https)
        if not url.lower().startswith("https://"):
            raise forms.ValidationError("Camera URL must start with https://")
        return url
