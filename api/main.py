from contextlib import asynccontextmanager

from dotenv import load_dotenv
load_dotenv()  # must be before any os.environ reads

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from db.connection import init_pool, close_pool
from routers import scan, picks


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_pool()
    yield
    await close_pool()


app = FastAPI(title="Havenly API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "https://havenly.ca"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(scan.router, prefix="/api")
app.include_router(picks.router, prefix="/api")


@app.get("/api/health")
def health():
    return {"status": "ok"}
