from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView, DeleteView
from .models import Camera
from .forms import CameraForm

class CameraListView(LoginRequiredMixin, ListView):
    template_name = "cameras/camera_list.html"
    context_object_name = "cameras"
    def get_queryset(self):
        return Camera.objects.filter(user=self.request.user)

class CameraCreateView(LoginRequiredMixin, CreateView):
    model = Camera
    form_class = CameraForm
    template_name = "cameras/camera_form.html"
    success_url = reverse_lazy("camera_list")

    def form_valid(self, form):
        form.instance.user = self.request.user
        return super().form_valid(form)

class CameraUpdateView(LoginRequiredMixin, UpdateView):
    model = Camera
    form_class = CameraForm
    template_name = "cameras/camera_form.html"
    success_url = reverse_lazy("camera_list")

    # Security: only allow editing own cameras
    def get_queryset(self):
        return Camera.objects.filter(user=self.request.user)

class CameraDeleteView(LoginRequiredMixin, DeleteView):
    model = Camera
    template_name = "cameras/camera_confirm_delete.html"
    success_url = reverse_lazy("camera_list")

    # Security: only allow deleting own cameras
    def get_queryset(self):
        return Camera.objects.filter(user=self.request.user)
