"""Load test for the API: simulates creators signing up, browsing the Studio and pricing videos. Heavy work (render/AI) is queued, so this
checks the web tier, database and Redis, which is what must survive 5,000 simultaneous users.
  pip install -r api/requirements-dev.txt
  locust -f loadtest/locustfile.py --host http://localhost:8000 -u 5000 -r 100 --headless -t 5m
Set ALLOW_INSECURE_DEV/RATE_LIMIT_PER_MINUTE high enough on the target, or per-user limits will (correctly) answer 429."""
import random
import uuid

from locust import HttpUser, between, task


class Creator(HttpUser):
    wait_time = between(1, 4)

    def on_start(self):
        self.email = f"load-{uuid.uuid4().hex[:12]}@example.com"
        r = self.client.post("/auth/register", json={"email": self.email, "password": "password123", "name": "Load"}, name="/auth/register")
        self.ok = r.status_code == 200

    @task(5)
    def me(self):
        if self.ok:
            self.client.get("/me", name="/me")

    @task(4)
    def cost_preview(self):
        if self.ok:
            self.client.post("/cost-preview", json={"minutes": random.randint(1, 30), "language": random.choice(["en", "hi", "bn", "pa"]), "mode": random.choice(["free", "balanced", "best"])}, name="/cost-preview")

    @task(3)
    def studio_lists(self):
        if self.ok:
            for p in ("/studio/topics", "/studio/scripts", "/studio/videos", "/studio/channel"):
                self.client.get(p, name=p)

    @task(1)
    def packs(self):
        if self.ok:
            self.client.get("/billing/packs", name="/billing/packs")

    @task(1)
    def ready(self):
        self.client.get("/ready", name="/ready")
