
import uvicorn

from fastapi import FastAPI


from app.api.router import api_router
from app.core.config import settings

app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "An AI-powered system for independently reproducing "
        "computational research experiments."
    ),
    version="0.1.0",
    debug=settings.DEBUG,
)

app.include_router(api_router)


@app.get("/", tags=["Root"])
async def root():
    return {
        "message": "Research Reproduction Agent API",
        "version": "0.1.0",
        "status": "running",
    }


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=settings.DEBUG,
    )
