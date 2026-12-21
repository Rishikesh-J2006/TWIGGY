from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from app.db import get_session
from app.auth import hash_password, verify_password, issue_token, get_current_user
from app.models import User
from app.rules import normalize_allergens

router = APIRouter()
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]

class ProfileIn(BaseModel):
    diet: Diet
    allergens: list[str] = []
    city: str = Field(min_length=1, max_length=50)
    budget: int = Field(default=500, ge=1, le=100000)

class SignupIn(ProfileIn):
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=8, max_length=100)
    name: str | None = None
    address: str | None = None

class LoginIn(BaseModel):
    email: str
    password: str

class ProfileUpdate(ProfileIn):
    name: str | None = None
    address: str | None = None

def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "address": u.address,
            "city": u.city, "diet": u.diet, "allergens": u.allergens, "budget": u.budget}

@router.post("/api/auth/signup")
def signup(body: SignupIn, session: Session = Depends(get_session)):
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(422, "Invalid email")
    if session.exec(select(User).where(User.email == email)).first():
        raise HTTPException(409, "Email already registered")
    user = User(email=email, password_hash=hash_password(body.password), name=body.name,
                address=body.address, city=body.city.strip(), diet=body.diet,
                allergens=sorted(normalize_allergens(body.allergens)), budget=body.budget)
    session.add(user); session.commit(); session.refresh(user)
    return {"token": issue_token(session, user), "user": user_out(user)}

@router.post("/api/auth/login")
def login(body: LoginIn, session: Session = Depends(get_session)):
    user = session.exec(select(User).where(User.email == body.email.strip().lower())).first()
    # same error for "no such email" and "wrong password", so attackers can't probe emails
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return {"token": issue_token(session, user), "user": user_out(user)}

@router.get("/api/me")
def me(user: User = Depends(get_current_user)):
    return user_out(user)

@router.put("/api/me")
def update_me(body: ProfileUpdate, user: User = Depends(get_current_user),
              session: Session = Depends(get_session)):
    user.diet, user.city, user.budget = body.diet, body.city.strip(), body.budget
    user.allergens = sorted(normalize_allergens(body.allergens))
    if body.name is not None: user.name = body.name
    if body.address is not None: user.address = body.address
    session.add(user); session.commit(); session.refresh(user)
    return user_out(user)

# The contract the graders call: creates a fresh user, returns a token for it.
@router.post("/api/eval/token")
def eval_token(body: ProfileIn, session: Session = Depends(get_session)):
    user = User(city=body.city.strip(), diet=body.diet, budget=body.budget,
                allergens=sorted(normalize_allergens(body.allergens)), is_eval=True)
    session.add(user); session.commit(); session.refresh(user)
    return {"token": issue_token(session, user)}