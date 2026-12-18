from django.urls import path

from . import views

app_name = "assistants"
urlpatterns = [
    # The server's addresses: not found while assistant access is off.
    path("assistant/mcp", views.mcp_endpoint, name="mcp"),
    path("assistant/authorize", views.authorize, name="authorize"),
    path("assistant/token", views.token, name="token"),
    path(
        ".well-known/oauth-protected-resource/assistant/mcp",
        views.protected_resource,
        name="protected_resource",
    ),
    path(
        ".well-known/oauth-protected-resource",
        views.protected_resource,
        name="protected_resource_root",
    ),
    path(
        ".well-known/oauth-authorization-server",
        views.server_metadata,
        name="server_metadata",
    ),
    # Staff pages.
    path("assistant/access/", views.access, name="access"),
    path("assistant/access/change/", views.access_change, name="access_change"),
    path("assistant/calls/", views.calls, name="calls"),
    path("assistant/connections/<int:pk>/end/", views.connection_end, name="connection_end"),
]
