"""Ochrona serwera przed obcym użyciem i nieograniczonymi kosztami AI.

Dwie warstwy, obie sterowane zmiennymi środowiskowymi (Render → Environment):

1. Klucz aplikacji — nagłówek ``X-Forma-Key``.
   ``FORMA_APP_KEYS``   lista dozwolonych kluczy po przecinku (może być kilka,
                        żeby wymienić klucz bez przerwy w działaniu).
   ``REQUIRE_APP_KEY``  ``1`` = zapytanie bez poprawnego klucza dostaje 401.
                        Bez tego klucz jest tylko sprawdzany i logowany, żeby
                        stare wersje aplikacji działały do czasu aktualizacji.

   Klucz siedzi w APK, więc zdeterminowana osoba może go wyciągnąć. Dlatego
   prawdziwym bezpiecznikiem kosztów są limity poniżej (i limit wydatków
   ustawiony u dostawcy AI).

2. Limity zapytań (liczone w pamięci procesu, zerują się o północy UTC
   i przy restarcie instancji):
   ``LIMIT_PER_DEVICE_DAY``    domyślnie 80   — na urządzenie (``X-Forma-Device``,
                                               a bez niego na adres IP)
   ``LIMIT_PER_DEVICE_MINUTE`` domyślnie 10   — ochrona przed pętlą/skryptem
   ``LIMIT_GLOBAL_DAY``        domyślnie 800  — łącznie dla wszystkich
"""

from __future__ import annotations

import hmac
import os
import re
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Callable, Deque, Dict, Optional, Tuple

from starlette.requests import Request
from starlette.responses import JSONResponse

# Ścieżki bez kosztów, zawsze otwarte (budzenie instancji, sprawdzanie stanu).
OPEN_PATHS = {"/"}

_DEVICE_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def _env_int(src, name: str, default: int) -> int:
    try:
        return max(0, int(src.get(name, str(default)).strip()))
    except ValueError:
        return default


class Guard:
    def __init__(
        self,
        env: Optional[Dict[str, str]] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        src = os.environ if env is None else env
        self.keys = [k.strip() for k in src.get("FORMA_APP_KEYS", "").split(",") if k.strip()]
        self.require_key = src.get("REQUIRE_APP_KEY", "").strip() == "1"
        self.per_device_day = _env_int(src, "LIMIT_PER_DEVICE_DAY", 80)
        self.per_device_minute = _env_int(src, "LIMIT_PER_DEVICE_MINUTE", 10)
        self.global_day = _env_int(src, "LIMIT_GLOBAL_DAY", 800)
        self._clock = clock
        self._lock = threading.Lock()
        self._day = ""
        self._daily: Dict[str, int] = defaultdict(int)
        self._global = 0
        self._recent: Dict[str, Deque[float]] = defaultdict(deque)

    # --- klucz -----------------------------------------------------------
    def key_ok(self, presented: str) -> bool:
        if not presented:
            return False
        return any(hmac.compare_digest(presented.encode(), k.encode()) for k in self.keys)

    # --- identyfikacja klienta --------------------------------------------
    @staticmethod
    def client_id(request: Request) -> str:
        device = request.headers.get("x-forma-device", "").strip()
        if _DEVICE_RE.match(device):
            return "d:" + device
        forwarded = request.headers.get("x-forwarded-for", "")
        ip = forwarded.split(",")[0].strip() if forwarded else ""
        if not ip and request.client:
            ip = request.client.host
        return "ip:" + (ip or "unknown")

    # --- limity --------------------------------------------------------------
    def take(self, client: str) -> Tuple[bool, str]:
        now = self._clock()
        day = datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d")
        with self._lock:
            if day != self._day:
                self._day = day
                self._daily.clear()
                self._global = 0
            if self.global_day and self._global >= self.global_day:
                return False, "Dzienny limit serwera AI został wyczerpany. Spróbuj jutro."
            if self.per_device_day and self._daily[client] >= self.per_device_day:
                return False, "Dzienny limit analiz AI na tym telefonie został wyczerpany. Spróbuj jutro."
            recent = self._recent[client]
            while recent and now - recent[0] > 60:
                recent.popleft()
            if self.per_device_minute and len(recent) >= self.per_device_minute:
                return False, "Za dużo zapytań naraz. Odczekaj minutę."
            recent.append(now)
            self._daily[client] += 1
            self._global += 1
            return True, ""

    # --- middleware -------------------------------------------------------------
    async def __call__(self, request: Request, call_next):
        if request.method == "OPTIONS" or request.url.path in OPEN_PATHS:
            return await call_next(request)

        presented = request.headers.get("x-forma-key", "").strip()
        if self.keys and not self.key_ok(presented):
            if self.require_key:
                return JSONResponse(
                    {"detail": "Brak dostępu. Zaktualizuj Formę do najnowszej wersji."},
                    status_code=401,
                )
            print(f"[guard] zapytanie bez poprawnego klucza: {request.url.path}")

        allowed, reason = self.take(self.client_id(request))
        if not allowed:
            return JSONResponse({"detail": reason}, status_code=429)
        return await call_next(request)
