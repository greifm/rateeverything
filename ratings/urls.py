from django.urls import path

from . import views

app_name = 'ratings'

urlpatterns = [
    path('', views.home, name='home'),
    path('theme/toggle/', views.toggle_theme, name='toggle_theme'),
    path('summary/', views.summary, name='summary'),
    path(
        'activity/recent/',
        views.recent_activity_fragment,
        name='recent_activity_fragment',
    ),
    path('subjects/<slug:slug>/', views.subject_detail, name='subject_detail'),
    path(
        'subjects/<slug:slug>/categories/',
        views.subject_categories,
        name='subject_categories',
    ),
    path(
        'subjects/<slug:slug>/items/new/',
        views.item_create,
        name='item_create',
    ),
    path(
        'subjects/<slug:slug>/items/incomplete/',
        views.item_create_incomplete,
        name='item_create_incomplete',
    ),
    path(
        'subjects/<slug:slug>/categories/new/',
        views.category_create,
        name='category_create',
    ),
    path(
        'subjects/<slug:slug>/primary/',
        views.set_primary,
        name='set_primary',
    ),
    path('items/advanced/', views.item_table, name='item_table'),
    path('items/<int:pk>/', views.item_detail, name='item_detail'),
    path('items/<int:pk>/edit/', views.item_edit, name='item_edit'),
    path('items/<int:pk>/delete/', views.item_delete, name='item_delete'),
    path(
        'items/<int:pk>/history/', views.item_history, name='item_history'
    ),
    path(
        'items/<int:item_pk>/rate/<int:category_pk>/',
        views.rate_item,
        name='rate_item',
    ),
    path('ratings/<int:pk>/edit/', views.rating_edit, name='rating_edit'),
    path(
        'ratings/<int:pk>/delete/', views.rating_delete, name='rating_delete'
    ),
    path(
        'categories/<int:pk>/edit/',
        views.category_edit,
        name='category_edit',
    ),
    path(
        'categories/<int:pk>/',
        views.category_detail,
        name='category_detail',
    ),
    path(
        'categories/<int:pk>/delete/',
        views.category_delete,
        name='category_delete',
    ),
    path(
        'categories/<int:pk>/copy/',
        views.category_copy,
        name='category_copy',
    ),
    path(
        'categories/<int:pk>/toggle/',
        views.category_toggle_accept,
        name='category_toggle_accept',
    ),
    path(
        'rating-systems/',
        views.rating_system_list,
        name='rating_system_list',
    ),
    path(
        'rating-systems/new/',
        views.rating_system_create,
        name='rating_system_create',
    ),
    path(
        'rating-systems/<int:pk>/',
        views.rating_system_detail,
        name='rating_system_detail',
    ),
    path(
        'rating-systems/guide/',
        views.rating_system_guide,
        name='rating_system_guide',
    ),
    path(
        'rating-systems/<int:pk>/edit/',
        views.rating_system_edit,
        name='rating_system_edit',
    ),
    path(
        'rating-systems/<int:pk>/delete/',
        views.rating_system_delete,
        name='rating_system_delete',
    ),
    path(
        'rating-systems/<int:pk>/copy/',
        views.rating_system_copy,
        name='rating_system_copy',
    ),
    path('users/<str:username>/', views.user_public, name='user_public'),
    path(
        'users/<str:username>/history/',
        views.user_history,
        name='user_history',
    ),
    path('accounts/register/', views.register, name='register'),
    path('accounts/profile/', views.profile_edit, name='profile_edit'),
]
