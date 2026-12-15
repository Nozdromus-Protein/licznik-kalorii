import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from security import Guard


def make_client(env, clock=None):
    app = FastAPI()
    guard = Guard(env=env, clock=clock or (lambda: 1_800_000_000.0))
    app.middleware("http")(guard)

    @app.get("/")
    def home():
        return {"ok": True}

    @app.post("/analyze-meal")
    def analyze():
        return {"ok": True}

    return TestClient(app), guard


DEVICE = {"X-Forma-Device": "device-aaaaaaaa"}


class GuardTest(unittest.TestCase):
    def test_bez_skonfigurowanych_kluczy_serwer_dziala_jak_wczesniej(self):
        client, _ = make_client({})
        self.assertEqual(client.post("/analyze-meal").status_code, 200)

    def test_tryb_przejsciowy_przepuszcza_stare_wersje(self):
        client, _ = make_client({"FORMA_APP_KEYS": "sekret"})
        self.assertEqual(client.post("/analyze-meal").status_code, 200)

    def test_wymuszony_klucz_odrzuca_obcych(self):
        client, _ = make_client({"FORMA_APP_KEYS": "stary,sekret", "REQUIRE_APP_KEY": "1"})
        self.assertEqual(client.post("/analyze-meal").status_code, 401)
        self.assertEqual(
            client.post("/analyze-meal", headers={"X-Forma-Key": "zly"}).status_code, 401
        )
        ok = client.post("/analyze-meal", headers={"X-Forma-Key": "sekret", **DEVICE})
        self.assertEqual(ok.status_code, 200)
        # Strona startowa (budzenie instancji) zostaje otwarta.
        self.assertEqual(client.get("/").status_code, 200)

    def test_limit_dzienny_na_urzadzenie(self):
        now = [1_800_000_000.0]
        client, _ = make_client(
            {"LIMIT_PER_DEVICE_DAY": "3", "LIMIT_PER_DEVICE_MINUTE": "0"}, clock=lambda: now[0]
        )
        codes = [client.post("/analyze-meal", headers=DEVICE).status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])
        # Inne urządzenie ma własną pulę.
        other = {"X-Forma-Device": "device-bbbbbbbb"}
        self.assertEqual(client.post("/analyze-meal", headers=other).status_code, 200)
        # Następny dzień UTC zeruje licznik.
        now[0] += 86_400
        self.assertEqual(client.post("/analyze-meal", headers=DEVICE).status_code, 200)

    def test_limit_na_minute(self):
        now = [1_800_000_000.0]
        client, _ = make_client({"LIMIT_PER_DEVICE_MINUTE": "2"}, clock=lambda: now[0])
        codes = [client.post("/analyze-meal", headers=DEVICE).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])
        now[0] += 61
        self.assertEqual(client.post("/analyze-meal", headers=DEVICE).status_code, 200)

    def test_limit_globalny(self):
        client, _ = make_client({"LIMIT_GLOBAL_DAY": "2", "LIMIT_PER_DEVICE_MINUTE": "0"})
        a = {"X-Forma-Device": "device-aaaaaaaa"}
        b = {"X-Forma-Device": "device-bbbbbbbb"}
        c = {"X-Forma-Device": "device-cccccccc"}
        codes = [client.post("/analyze-meal", headers=h).status_code for h in (a, b, c)]
        self.assertEqual(codes, [200, 200, 429])

    def test_bledny_identyfikator_urzadzenia_liczy_sie_po_ip(self):
        client, guard = make_client({})
        self.assertTrue(
            guard.client_id(
                type("R", (), {"headers": {"x-forma-device": "../zle id"}, "client": None})()
            ).startswith("ip:")
        )


if __name__ == "__main__":
    unittest.main()
