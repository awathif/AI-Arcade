import re
import secrets
import string
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from gateway import config
from gateway.db import User

# Deliberately short list: the production build should source a maintained blocklist.
COMMON_PASSWORDS = {"password123", "1234567890", "qwertyuiop", "letmein123", "iloveyou123"}
RESERVED = {"admin", "root", "moderator", "support", "system"}
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9_]{3,20}")
password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY_HASH = password_hasher.hash(secrets.token_urlsafe(24))


class AccountError(Exception):
    def __init__(self, message: str, status: int = 400):
        self.message = message
        self.status = status
        super().__init__(message)


def clean_email(email: str) -> str:
    try:
        return validate_email(email.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        raise AccountError("Type a valid email address.") from exc


def check_username(username: str) -> str:
    username = username.strip()
    if not USERNAME_PATTERN.fullmatch(username):
        raise AccountError("Username must be 3–20 letters, numbers or underscores.")
    if username.lower() in RESERVED:
        raise AccountError("That username is reserved.")
    return username


def validate_password(password: str, email: str, username: str) -> bool:
    if not isinstance(password, str) or not (10 <= len(password) <= 256):
        return False
    lower = password.lower()
    return lower not in COMMON_PASSWORDS and lower not in {email.lower(), username.lower()}


def check_password(password: str, email: str, username: str) -> None:
    if not isinstance(password, str) or len(password) < 10:
        raise AccountError("Password must be at least 10 characters.")
    if len(password) > 256:
        raise AccountError("Password must be no more than 256 characters.")
    if password.lower() in COMMON_PASSWORDS:
        raise AccountError("Choose a password that is not commonly used.")
    if password.lower() in {email.lower(), username.lower()}:
        raise AccountError("Password cannot match your email or username.")


def register(db, email: str, username: str, password: str, again: str) -> User:
    email = clean_email(email)
    username = check_username(username)
    check_password(password, email, username)
    if password != again:
        raise AccountError("The passwords do not match.")
    public_id = "AA-" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))
    user = User(email=email, username=username, game_id=public_id,
                password_hash=password_hasher.hash(password), role="player", token_version=0)
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise AccountError("That email or username is taken.", 409) from exc
    return user


def login(db, email: str, password: str) -> User:
    try:
        normalized = clean_email(email)
    except AccountError:
        normalized = ""
    user = db.scalar(select(User).where(User.email == normalized)) if normalized else None
    target = user.password_hash if user else DUMMY_HASH
    try:
        verified = password_hasher.verify(target, password)
    except (VerifyMismatchError, InvalidHashError, TypeError):
        verified = False
    if not user or not verified:
        raise AccountError("Email or password is wrong.", 401)
    return user


def digest(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode()).hexdigest()
