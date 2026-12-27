from django.urls import path

from .views import LoginView, LogoutView, MyMissionsView, PasswordChangeView, SelectMissionView

urlpatterns = [
    path('login/', LoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('password/', PasswordChangeView.as_view(), name='password-change'),
    path('missions/', MyMissionsView.as_view(), name='my-missions'),
    path('select-mission/', SelectMissionView.as_view(), name='select-mission'),
]