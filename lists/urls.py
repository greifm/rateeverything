from django.urls import path

from . import views

app_name = 'lists'

urlpatterns = [
    path('', views.list_home, name='home'),
    path('top/', views.list_top, name='top'),
    path('new/', views.list_create, name='list_create'),
    path('add-item/', views.list_add_item, name='add_item'),
    path('user/<str:username>/', views.user_top, name='user_top'),
    path('<int:pk>/', views.list_detail, name='list_detail'),
    path('<int:pk>/edit/', views.list_edit, name='list_edit'),
    path('<int:pk>/delete/', views.list_delete, name='list_delete'),
    path(
        '<int:list_pk>/remove-item/<int:item_pk>/',
        views.list_remove_item,
        name='list_remove_item',
    ),
]
