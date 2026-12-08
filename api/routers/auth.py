from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from api.database import get_db
from api import models, schemas
from api import auth_core as auth
from api.rate_limits import enforce, client_ip

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=schemas.UserOut, status_code=status.HTTP_201_CREATED, summary="Create an account", description="Register a user with a unique email address.")
def signup(user_in: schemas.UserCreate, request: Request, db: Session = Depends(get_db)):
    enforce(db, "signup_ip", client_ip(request), int(__import__('os').getenv("SIGNUP_PER_HOUR_IP", "3")), 3600)
    # Basically: SELECT * FROM users WHERE email = 'shreya@gmail.com' LIMIT 1;
    existing = db.query(models.User).filter(models.User.email == user_in.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user = models.User(
        email=user_in.email,
        hashed_password=auth.hash_password(user_in.password)
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=schemas.Token, summary="Log in", description="Exchange an email and password for a bearer access token.")
def login(request: Request, form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    enforce(db, "login_ip", client_ip(request), int(__import__('os').getenv("LOGIN_PER_MIN_IP", "5")), 60)
    # form_data.username field mein hum email daalenge (OAuth2 spec ka standard field hai)
    user = db.query(models.User).filter(models.User.email == form_data.username).first()

    if not user or not auth.verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = auth.create_access_token(data={"sub": str(user.id)})
    return {"access_token": access_token, "token_type": "bearer"}
