from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import (
    DrugCategory1ViewSet, DrugCategory2ViewSet, DrugViewSet, DrugBatchViewSet, MissionStockViewSet,
    MissionListView, VisitStatsView, DrugStatsView, MissionStockExportView, StockAdjustmentListView, SiteConfigView,
    DrugInfoStatusView, DrugInfoSearchView, DrugInfoMatchView, DrugInfoDetailView,
    SurgeryStatsView, SurgeryListExportView, ReportView, LoginLockListView, LoginLockUnlockView,
)
from .accounts import (
    AccountListCreateView, AccountDetailView, AccountSetPasswordView, AccountOptionsView,
    MissionDetailView, MembershipListCreateView, MembershipDetailView,
)

router = DefaultRouter()
router.register('drug-categories1', DrugCategory1ViewSet, basename='drugcategory1')
router.register('drug-categories2', DrugCategory2ViewSet, basename='drugcategory2')
router.register('drugs', DrugViewSet, basename='drug-admin')
router.register('drug-batches', DrugBatchViewSet, basename='drugbatch')
router.register('mission-stocks', MissionStockViewSet, basename='missionstock-admin')

# 고정 경로(export/ 등)는 라우터 URL(mission-stocks/<pk>/)보다 먼저 둔다
urlpatterns = [
    path('missions/', MissionListView.as_view(), name='mission-list'),
    path('missions/<int:pk>/', MissionDetailView.as_view(), name='mission-detail'),
    # [계정] 탭 (최상위만)
    path('accounts/', AccountListCreateView.as_view(), name='account-list'),
    path('accounts/options/', AccountOptionsView.as_view(), name='account-options'),   # <pk>/보다 먼저
    path('accounts/<int:pk>/', AccountDetailView.as_view(), name='account-detail'),
    path('accounts/<int:pk>/set-password/', AccountSetPasswordView.as_view(), name='account-set-password'),
    path('memberships/', MembershipListCreateView.as_view(), name='membership-list'),
    path('memberships/<int:pk>/', MembershipDetailView.as_view(), name='membership-detail'),
    path('report/', ReportView.as_view(), name='report'),
    path('visits/stats/', VisitStatsView.as_view(), name='visit-stats'),
    path('drug-stats/', DrugStatsView.as_view(), name='drug-stats'),
    path('surgery-stats/', SurgeryStatsView.as_view(), name='surgery-stats'),
    path('surgery-stats/export/', SurgeryListExportView.as_view(), name='surgery-list-export'),
    path('mission-stocks/export/', MissionStockExportView.as_view(), name='mission-stock-export'),
    path('stock-adjustments/', StockAdjustmentListView.as_view(), name='stock-adjustment-list'),
    path('site-config/', SiteConfigView.as_view(), name='site-config'),
    path('login-locks/', LoginLockListView.as_view(), name='login-lock-list'),
    path('login-locks/<int:pk>/unlock/', LoginLockUnlockView.as_view(), name='login-lock-unlock'),
    path('drug-info/', DrugInfoStatusView.as_view(), name='drug-info-status'),
    path('drug-info/search/', DrugInfoSearchView.as_view(), name='drug-info-search'),
    path('drug-info/match/', DrugInfoMatchView.as_view(), name='drug-info-match'),   # <item_seq>/보다 먼저
    path('drug-info/<str:item_seq>/', DrugInfoDetailView.as_view(), name='drug-info-detail'),
] + router.urls
