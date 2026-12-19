import pytest

from tests.conftest import API, auth, register_owner

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_removing_demo_catalogue_keeps_services_the_salon_added(client):
    owner = await register_owner(client, email="catalogue-owner@example.com", business="Catalogue Salon")
    token = owner["accessToken"]
    salon_id = owner["user"]["salons"][0]["id"]
    headers = auth(token)

    own = await client.post(
        f"{API}/services",
        headers=headers,
        json={
            "salonId": salon_id,
            "name": "Beard Spa",
            "category": "House Specials",
            "durationMinutes": 30,
            "price": 350,
        },
    )
    assert own.status_code == 201, own.text

    installed = await client.post(f"{API}/services/install-sample?salonId={salon_id}", headers=headers, json={})
    assert installed.status_code == 200, installed.text
    assert installed.json()["categoriesCreated"] > 0
    assert installed.json()["servicesCreated"] > 0

    removed = await client.delete(f"{API}/services/sample?salonId={salon_id}", headers=headers)
    assert removed.status_code == 204, removed.text

    services = await client.get(f"{API}/services?salonId={salon_id}", headers=headers)
    assert services.status_code == 200, services.text
    names = [row["name"] for row in services.json()]
    assert names == ["Beard Spa"]

    categories = await client.get(f"{API}/service-categories?salonId={salon_id}", headers=headers)
    assert categories.status_code == 200, categories.text
    assert [row["name"] for row in categories.json()] == ["House Specials"]


async def test_catalogue_opens_on_the_salon_subdomain_slug(client):
    owner = await register_owner(client, email="slug-owner@example.com", business="Kingsman Studio")
    slug = owner["user"]["salons"][0]["slug"]
    assert slug == "kingsman-studio"

    opened = await client.get(f"{API}/public/catalogue/{slug}")
    assert opened.status_code == 200, opened.text
    body = opened.json()
    assert body["groupHex"] == slug
    assert body["salons"][0]["name"] == "Kingsman Studio"


async def test_catalogue_report_counts_qr_scans_and_the_people_who_opened_it(client):
    owner = await register_owner(client, email="traffic-owner@example.com", business="Traffic Salon")
    token = owner["accessToken"]
    salon = owner["user"]["salons"][0]
    salon_id = salon["id"]
    slug = salon["slug"]
    headers = auth(token)

    for visitor in ("person-a", "person-a", "person-b"):
        recorded = await client.post(
            f"{API}/public/catalogue/{slug}/events",
            json={"salonId": salon_id, "kind": "scan", "visitor": visitor},
        )
        assert recorded.status_code == 204, recorded.text

    viewed = await client.post(
        f"{API}/public/catalogue/{slug}/events",
        json={"salonId": salon_id, "kind": "service_view", "serviceName": "Beard Spa", "visitor": "person-a"},
    )
    assert viewed.status_code == 204, viewed.text

    report = await client.get(f"{API}/catalogue-report?salonId={salon_id}&days=7", headers=headers)
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["scans"] == 3
    assert body["people"] == 2
    assert body["serviceViews"] == 1
    assert body["topServices"] == [{"name": "Beard Spa", "views": 1}]
    assert body["recent"][0]["kind"] == "service_view"
