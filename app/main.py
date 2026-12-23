from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, Depends, Query, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session

from app.db import init_db, get_session
from app.auth import get_current_user
from app.bootstrap import ensure_seeded
from app.models import User
from app.search import search_restaurants
from app.menu import get_menu
from app.cart import CartError
from app.routes_auth import router as auth_router
from app.routes_cart import router as cart_router
from app.routes_orders import router as orders_router
from app.routes_track import router as track_router
from app.routes_genie import router as genie_router
from app.mcp_server import mcp, mcp_app

STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    ensure_seeded()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(track_router)
app.include_router(genie_router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.exception_handler(CartError)
async def cart_error_handler(request: Request, exc: CartError):
    return JSONResponse(status_code=exc.status,
                        content={"error": {"code": exc.code, "message": exc.message}})


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/restaurants")
def api_search(
    city: str | None = None,
    extra_allergens: list[str] = Query(default=[]),  # can only make search stricter
    cuisine: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta: int | None = None,
    min_spice: int | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    return search_restaurants(
        session, city=city or user.city, diet=user.diet,
        allergens=list(user.allergens) + extra_allergens, cuisine=cuisine,
        max_price=max_price, min_rating=min_rating, max_eta=max_eta, min_spice=min_spice)


@app.get("/api/restaurants/{restaurant_id}/menu")
def api_menu(restaurant_id: str, user: User = Depends(get_current_user),
             session: Session = Depends(get_session)):
    menu = get_menu(session, restaurant_id, user)
    if menu is None:
        raise HTTPException(404, "Restaurant not found")
    return menu


# Must stay LAST: it catches everything the routes above did not, and serves /mcp.
app.mount("/", mcp_app)