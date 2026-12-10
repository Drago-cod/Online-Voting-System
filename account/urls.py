from django.urls import path
from . import views


urlpatterns = [
    path('', views.account_login, name="account_login"),
    path('register/', views.account_register, name="account_register"),
    path('verify-email/<str:token>/', views.verify_email, name="verify_email"),
    path('resend-verification-email/', views.resend_verification_email, name="resend_verification_email"),
    path('logout/', views.account_logout, name="account_logout"),
]
