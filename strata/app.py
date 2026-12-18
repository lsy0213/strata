from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from strata.config import PROJECT
from strata.review import router

app = FastAPI(title="Strata")
app.include_router(router)


@app.get("/api/health")
def health():
    return {"service": "strata", "ok": True}


dist = PROJECT / "web/dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="web")
else:
    @app.get("/")
    def index():
        return {"message": "请先在 web 目录运行 npm ci 和 npm run build"}
