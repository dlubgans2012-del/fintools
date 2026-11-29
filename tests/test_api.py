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


def test_settings_schema_matches_patch_validation(tmp_path):
    app = create_app(Config(data_dir=tmp_path), frontend_dir=tmp_path)

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app=app), base_url="http://localhost"
            ) as client,
        ):
            schema = (await client.get("/api/v1/openapi.json")).json()
            patch = schema["components"]["schemas"]["PreferencesUpdate"]
            assert (
                patch["minProperties"] == 1 and patch["additionalProperties"] is False
            )
            assert not patch.get("required")
            assert patch["properties"]["theme"]["enum"] == ["dark", "light"]
            for properties in patch["properties"].values():
                assert properties["type"] in ("string", "boolean")
                assert "default" not in properties
            assert (await client.patch("/api/v1/settings", json={})).status_code == 422
            assert (
                await client.patch("/api/v1/settings", json={"theme": None})
            ).status_code == 422
            assert (
                await client.patch("/api/v1/settings", json={"theme": "light"})
            ).json()["theme"] == "light"

    asyncio.run(exercise())


def test_settings_readiness_and_explicit_recovery(tmp_path):
    from sqlalchemy import text

    app = create_app(Config(data_dir=tmp_path), frontend_dir=tmp_path)

    async def exercise():
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app=app), base_url="http://localhost"
            ) as client,
        ):
            engine = app.state.engine
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE retained (value TEXT)"))
                connection.execute(text("INSERT INTO retained VALUES ('synthetic')"))
            for command in (
                "UPDATE preferences SET theme = 'obsolete' WHERE id = 1",
                "DELETE FROM preferences WHERE id = 1",
            ):
                with engine.begin() as connection:
                    connection.execute(text(command))
                for path in ("health", "settings"):
                    response = await client.get(f"/api/v1/{path}")
                    assert response.status_code == 503
                    assert response.json() == {"error": "settings_invalid"}
                assert (await client.get("/api/v1/dashboard")).status_code == 200
                assert (await client.get("/api/v1/settings/reset")).status_code == 405
                reset = await client.put("/api/v1/settings/reset")
                assert reset.status_code == 200
                assert reset.json()["theme"] == "dark"
                assert (await client.get("/api/v1/health")).json() == {"status": "ok"}
            with engine.connect() as connection:
                assert (
                    connection.execute(text("SELECT value FROM retained")).scalar_one()
                    == "synthetic"
                )

    asyncio.run(exercise())
