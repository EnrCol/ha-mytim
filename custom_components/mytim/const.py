"""Constants of the MyTIM integration."""
from datetime import timedelta

DOMAIN = "mytim"
REAUTH_NOTIFICATION = "mytim_session_expired"

CLIENT_ID = "017da076-4447-4b82-89df-10cf1c15471a"
TOKEN_URL = "https://api.tim.it/auth/oauth/v2/token"
API_BASE = "https://api.tim.it/api"
PROFILE_PATH = "/profile/anagrafica"

CONF_REFRESH_TOKEN = "refresh_token"

# The access token lasts 28800 s (8 h, verified on 2026-12-02): rotate well before it expires.
REFRESH_INTERVAL = timedelta(hours=6)
# Renew at once on start-up when the stored access token expires within this margin.
REFRESH_MARGIN = timedelta(hours=1)
# Independent watchdog: every SESSION_CHECK_INTERVAL, renew if the access token expires within RENEW_BEFORE.
# TIM refuses the refresh token once the access token has expired, so the chain must never wait for it.
SESSION_CHECK_INTERVAL = timedelta(minutes=10)
RENEW_BEFORE = timedelta(hours=2)

STORAGE_VERSION = 1
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"
)
