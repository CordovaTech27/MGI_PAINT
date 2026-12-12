from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles


class SPAStaticFiles(StaticFiles):
    """Serve a built SPA; unknown routes fall back to index.html for client routing."""

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code == 404 and not self._is_asset_path(path):
                return await super().get_response("index.html", scope)
            raise

    @staticmethod
    def _is_asset_path(path: str) -> bool:
        name = path.rsplit("/", 1)[-1]
        return "." in name and not name.endswith(".html")
