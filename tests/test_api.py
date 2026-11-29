import asyncio

from httpx import ASGITransport, AsyncClient

from backend.config import Config
from backend.main import create_app


def test_versioned_api_and_settings(tmp_path):
    app = create_app(Config(data_dir=tmp_path), frontend_dir=tmp_path)

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app=app), base_url="http://localhost"
            ) as client,
        ):
            health = await client.get("/api/v1/health")
            assert health.status_code == 200 and health.json() == {"status": "ok"}
            dashboard = await client.get("/api/v1/dashboard", params={"period": "6m"})
            assert dashboard.status_code == 200
            assert dashboard.json()["capital"]["period"] == "6m"
            assert len(dashboard.json()["metrics"]) == 8

            settings = await client.get("/api/v1/settings")
            assert (
                settings.json()["base_currency"] == "USD"
                and settings.json()["theme"] == "dark"
            )
            response = await client.patch(
                "/api/v1/settings",
                json={"theme": "light", "allocation_view": "currencies"},
            )
            assert response.status_code == 200
            assert response.json() == (await client.get("/api/v1/settings")).json()
            assert response.json()["theme"] == "light"
            settings = await client.patch(
                "/api/v1/settings", json={"capital_period": "6m"}
            )
            assert (
                settings.json()["theme"] == "light"
                and settings.json()["capital_period"] == "6m"
            )

            for invalid in (
                {},
                {"theme": None},
                {"theme": "sepia"},
                {"sidebar_collapsed": "false"},
                {"base_currency": "EUR"},
            ):
                response = await client.patch("/api/v1/settings", json=invalid)
                assert response.status_code == 422
                assert response.json()["error"] == "invalid_input"
            bad_period = await client.get("/api/v1/dashboard", params={"period": "4m"})
            assert bad_period.status_code == 422
            assert bad_period.json()["fields"] == [
                {"path": ["query", "period"], "type": "literal_error"}
            ]
            assert (await client.get("/api/v1/missing")).status_code == 404
            assert (
                await client.get("/api/v1/health", headers={"host": "example.org"})
            ).status_code == 400

    asyncio.run(exercise())
