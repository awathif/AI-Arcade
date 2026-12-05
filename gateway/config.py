from shared.arcade import load_settings, setting

load_settings()

DATABASE_URL = setting("DATABASE_URL")
JWT_SECRET = setting("JWT_SECRET")
JWT_ALGORITHM = "HS256"
ACCESS_MINUTES = 15
REFRESH_DAYS = 7
SECURE_COOKIES = setting("SECURE_COOKIES", "false").lower() == "true"
COOKIE_SAMESITE = setting("COOKIE_SAMESITE", "lax")
INTERNAL_SECRET = setting("INTERNAL_SECRET")
REDIS_URL = setting("REDIS_URL", "")
SITE_URL = setting("SITE_URL", "http://localhost:3100")
SMTP_ENABLED = setting('SMTP_ENABLED', 'true').lower() == 'true'
SMTP_TLS = setting('SMTP_TLS', '')
SMTP_USER = setting('SMTP_USER', '')
SMTP_PASSWORD = setting('SMTP_PASSWORD', '')
SMTP_HOST = setting("SMTP_HOST", "127.0.0.1")
SMTP_PORT = int(setting("SMTP_PORT", "1025"))
SMTP_FROM = setting("SMTP_FROM", "arcade@localhost")
DAILY_MODEL_ACTIONS = int(setting("DAILY_MODEL_ACTIONS", "300"))
LIMITS = {"login": (5, 900), "register": (10, 3600), "forgot": (3, 3600), "action": (30, 60), "new_game": (10, 3600), "leaderboard": (30, 60)}

if len(JWT_SECRET.encode()) < 32:
    raise RuntimeError("JWT_SECRET must contain at least 32 bytes")
