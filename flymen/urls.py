from django.contrib.auth import views as auth_views
from django.urls import path
from studio import views, pincodes, order_files, production_export, daybook_export, fabric_photos

urlpatterns = [
    path('healthz/', views.health, name='health'),
    path('', views.workspace, name='workspace'),
    path('setup/', views.setup, name='setup'),
    path('login/', views.sign_in, name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('password/', views.password, name='password'),
    path('api/fabrics/', fabric_photos.upload, name='fabric_upload'),
    path('fabric-photos/<int:photo_id>/', fabric_photos.download, name='fabric_photo'),
    path('api/pincode/', pincodes.pincode_lookup, name='pincode'),
    path('api/orders/<int:order_id>/files/', order_files.upload, name='order_file_upload'),
    path('order-files/<int:file_id>/', order_files.download, name='order_file_download'),
    path('export/accounts/', views.export_accounts, name='export_accounts'),
    path('export/orders/<int:order_id>/cutting/', production_export.cutting, name='export_cutting'),
    path('export/orders/<int:order_id>/report/', production_export.report, name='export_order_report'),
    path('export/bills/<int:bill_id>/', production_export.bill, name='export_bill'),
    path('api/state/', views.state, name='state'),
    path('api/action/', views.action, name='action'),
    path('api/staff/state/', views.staff_state, name='staff_state'),
    path('api/staff/action/', views.staff_action, name='staff_action'),
    path('export/daybook/', daybook_export.export, name='export_daybook'),
    path('export/transactions/', views.export_transactions, name='export_transactions'),
    path('export/calendar/', views.export_calendar, name='export_calendar'),
    path('export/notices/', views.export_notices, name='export_notices'),
    path('export/staff/', views.export_staff, name='export_staff'),
    path('export/backup/', views.backup, name='backup'),
]
