from pathlib import Path
from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, Http404
from django.urls import path, include, re_path

FRONTEND_DIST = Path(settings.BASE_DIR).parent / "frontend" / "dist"


def serve_frontend(request, asset_path=""):
    if asset_path:
        candidate = (FRONTEND_DIST / asset_path).resolve()
        if FRONTEND_DIST.resolve() in candidate.parents and candidate.is_file():
            return FileResponse(open(candidate, "rb"))
        raise Http404("Asset not found")
    index_file = FRONTEND_DIST / "index.html"
    if index_file.is_file():
        return FileResponse(open(index_file, "rb"), content_type="text/html")
    raise Http404("Frontend build not found. Run npm run build in frontend/ or open http://localhost:5173.")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("scoring.urls")),
    re_path(r"^(?P<asset_path>(assets/.+|manifest\.webmanifest|sw\.js|icon\.svg))$", serve_frontend),
    path("login/", serve_frontend),
    path("login", serve_frontend),
    path("", serve_frontend),
]
