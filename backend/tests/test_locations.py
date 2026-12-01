"""Hub and delivery locations must be real places in the service area; address search fills them in (Track A)."""
import pytest

from app.services import geocoding
from tests.conftest import auth_headers

API = "/api/v1"
HUB = {"name": "Mumbai Central Depot", "code": "HUB-LOC-01", "address": "Plot 45, MIDC, Andheri East, Mumbai",
       "latitude": 19.1136, "longitude": 72.8697, "contact_phone": "+91-22-2820-1100"}


def shipment(hub_id, **over):
    return {"tracking_number": "LOC-1", "customer_name": "TCS Logistics", "destination_address": "Powai, Mumbai",
            "latitude": 19.1176, "longitude": 72.906, "weight_kg": 100, "volume_m3": 1, "hub_id": hub_id, **over}


@pytest.fixture
def manager(client):
    return auth_headers(client, "loc-mgr@fleetopt-tests.io", "FLEET_MANAGER")


@pytest.fixture
def hub_id(client, manager):
    r = client.post(f"{API}/fleet/hubs", headers=manager, json=HUB)
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ---------- service area ----------
def test_hub_outside_india_is_refused_and_swaps_are_named(client, manager):
    swapped = client.post(f"{API}/fleet/hubs", headers=manager, json={**HUB, "latitude": 72.8697, "longitude": 19.1136})
    assert swapped.status_code == 422 and "look swapped" in swapped.json()["detail"]
    london = client.post(f"{API}/fleet/hubs", headers=manager, json={**HUB, "code": "HUB-LDN", "latitude": 51.5, "longitude": -0.12})
    assert london.status_code == 422 and "outside India" in london.json()["detail"]


def test_editing_one_coordinate_is_checked_against_the_other(client, manager, hub_id):
    # Changing only the longitude to 19.1 (with the saved latitude 19.11) puts the hub in Africa.
    bad = client.put(f"{API}/fleet/hubs/{hub_id}", headers=manager, json={"longitude": 19.1})
    assert bad.status_code == 422
    ok = client.put(f"{API}/fleet/hubs/{hub_id}", headers=manager, json={"latitude": 18.5913, "longitude": 73.7389})
    assert ok.status_code == 200 and ok.json()["latitude"] == 18.5913
    # Other fields still edit freely.
    assert client.put(f"{API}/fleet/hubs/{hub_id}", headers=manager, json={"contact_phone": "+91-20-6710-2200"}).status_code == 200


def test_shipment_location_is_checked_on_create_edit_and_import(client, manager, hub_id):
    swapped = client.post(f"{API}/shipments", headers=manager, json=shipment(hub_id, latitude=72.906, longitude=19.1176))
    assert swapped.status_code == 422 and "look swapped" in swapped.json()["detail"]
    created = client.post(f"{API}/shipments", headers=manager, json=shipment(hub_id))
    assert created.status_code == 201
    sid = created.json()["id"]
    assert client.patch(f"{API}/shipments/{sid}", headers=manager, json={"latitude": 0.0}).status_code == 422
    assert client.patch(f"{API}/shipments/{sid}", headers=manager, json={"latitude": 19.0596, "longitude": 72.8295}).status_code == 200

    batch = client.post(f"{API}/shipments/batch", headers=manager, json={"shipments": [
        shipment(hub_id, tracking_number="LOC-2"), shipment(hub_id, tracking_number="LOC-3", latitude=40.7, longitude=-74.0)]}).json()
    assert batch["successful_count"] == 1 and "outside India" in batch["errors"][0]["reason"]

    csv = ("tracking_number,customer_name,destination_address,latitude,longitude,weight_kg,volume_m3,hub_id\n"
           f"LOC-4,Myntra,Bandra West Mumbai,72.8295,19.0596,100,1,{hub_id}\n")
    up = client.post(f"{API}/shipments/batch/upload", headers=manager, files={"file": ("s.csv", csv, "text/csv")}).json()
    assert up["successful_count"] == 0 and "look swapped" in up["errors"][0]["reason"]


# ---------- address search ----------
@pytest.fixture
def fake_geocoder(monkeypatch):
    calls = []

    def fetch(query, limit):
        calls.append(query)
        return [
            {"display_name": "Andheri East, Mumbai, Maharashtra, India", "lat": "19.1136", "lon": "72.8697"},
            {"display_name": "Somewhere outside the area", "lat": "51.5", "lon": "-0.12"},
            {"display_name": "broken row"},
        ]
    geocoding.clear_cache()
    monkeypatch.setattr(geocoding, "_fetch", fetch)
    monkeypatch.setattr(geocoding, "MIN_INTERVAL_S", 0)
    yield calls
    geocoding.clear_cache()


def test_address_search_returns_places_in_the_area_and_caches(client, manager, fake_geocoder):
    r = client.get(f"{API}/geo/search", headers=manager, params={"q": "Andheri East, Mumbai"})
    assert r.status_code == 200
    assert r.json() == [{"label": "Andheri East, Mumbai, Maharashtra, India", "latitude": 19.1136, "longitude": 72.8697}]
    client.get(f"{API}/geo/search", headers=manager, params={"q": "  andheri east,   MUMBAI "})
    assert len(fake_geocoder) == 1          # same address, asked once


def test_address_search_rules(client, manager, monkeypatch):
    geocoding.clear_cache()
    driver = auth_headers(client, "loc-driver@fleetopt-tests.io", "DRIVER")
    assert client.get(f"{API}/geo/search", headers=driver, params={"q": "Powai"}).status_code == 403
    assert client.get(f"{API}/geo/search", headers=manager, params={"q": "ab"}).status_code == 422

    def down(query, limit):
        raise geocoding.GeocoderUnavailable("timeout")
    monkeypatch.setattr(geocoding, "_fetch", down)
    monkeypatch.setattr(geocoding, "MIN_INTERVAL_S", 0)
    r = client.get(f"{API}/geo/search", headers=manager, params={"q": "Powai, Mumbai"})
    assert r.status_code == 503 and "Drop the pin" in r.json()["detail"]
    geocoding.clear_cache()
