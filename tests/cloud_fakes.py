"""Faux Supabase en mémoire, avec les règles de tools/supabase.sql."""

import copy
from datetime import datetime, timezone
from itertools import count

from willow.core.cloud import Offline

URL = "https://abcdefghijklmnopqrst.supabase.co"
CODE = "123456"


class FakeSupabase:
    def __init__(self, clock):
        self.clock = clock
        self.online = True
        self.users, self.rows, self.access, self.refresh = {}, {}, {}, {}
        self.calls = []
        self.before_push = None  # appelé une fois, juste avant un envoi
        self._ids = count(1)

    def _session(self, email):
        n = next(self._ids)
        self.access[f"a{n}"] = self.refresh[f"r{n}"] = email
        return 200, {"access_token": f"a{n}", "refresh_token": f"r{n}", "expires_in": 3600,
                     "user": {"id": self.users[email], "email": email}}

    def __call__(self, method, url, headers, body):
        if not self.online:
            raise Offline()
        path = url.removeprefix(URL)
        self.calls.append((method, path.split("?")[0], copy.deepcopy(body)))
        status, reply = self._answer(method, path, headers, copy.deepcopy(body))
        return status, copy.deepcopy(reply), self.clock()

    def _answer(self, method, path, headers, body):
        if path == "/auth/v1/otp":
            self.users.setdefault(body["email"], f"id-{next(self._ids)}")
            return 200, {}
        if path == "/auth/v1/verify":
            return self._session(body["email"]) if body["token"] == CODE else (403, {})
        if path.startswith("/auth/v1/token"):
            email = self.refresh.pop(body["refresh_token"], None)
            return self._session(email) if email in self.users else (400, {})
        token = headers.get("Authorization", "").removeprefix("Bearer ")
        email = self.access.get(token)
        if email is None:
            return 401, {}
        if path.startswith("/auth/v1/logout"):
            del self.access[token]
            return 204, None
        if path.endswith("/delete_my_account"):
            self.rows.pop(self.users.pop(email), None)
            return 204, None
        user = self.users.get(email)
        mine = self.rows.setdefault(user, {}) if user else {}
        if method == "GET":
            return 200, [{"key": k, **v} for k, v in mine.items()]
        if user is None:
            return 409, {"code": "23503"}
        if self.before_push:
            action, self.before_push = self.before_push, None
            action(mine)
        taken = []
        now = datetime.fromtimestamp(self.clock(), timezone.utc)
        for row in body:
            when = min(datetime.fromisoformat(row["changed_at"]), now)
            old = mine.get(row["key"])
            if old and when < datetime.fromisoformat(old["changed_at"]):
                continue
            mine[row["key"]] = {"value": row["value"], "changed_at": when.isoformat()}
            taken.append({"key": row["key"], **mine[row["key"]]})
        return 201, taken
