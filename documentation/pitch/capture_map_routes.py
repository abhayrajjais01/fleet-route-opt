"""Capture anonymous presentation routes from OSRM; no app database or customer data.

Run from the repo root with python3 documentation/pitch/capture_map_routes.py.
Curl uses the host's configured proxy; no Python HTTP dependencies are needed.
"""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
DEPOT = [19.1136, 72.8697]
ROUTES = [
    ("West route", "#2563eb", [("Bandra", [19.0596, 72.8295]), ("BKC", [19.066, 72.865])]),
    ("East route", "#6d28d9", [("Powai", [19.1176, 72.906]), ("Ghatkopar", [19.086, 72.9081])]),
]


def main():
    routes = []
    for name, color, stops in ROUTES:
        coordinates = ";".join(f"{lon},{lat}" for lat, lon in [DEPOT, *[p for _, p in stops]])
        url = f"https://router.project-osrm.org/route/v1/driving/{coordinates}?overview=full&geometries=geojson&steps=false"
        raw = subprocess.check_output(["curl", "--fail", "--silent", "--show-error", "--location", "--max-time", "30", url])
        result = json.loads(raw)
        assert result["code"] == "Ok"
        points = result["routes"][0]["geometry"]["coordinates"]
        legs, start = [], 0
        for i, (label, _) in enumerate(stops):
            waypoint = result["waypoints"][i + 1]["location"]
            end = min(range(start + 1, len(points)), key=lambda j: sum((a-b)**2 for a, b in zip(points[j], waypoint)))
            assert sum((a-b)**2 for a, b in zip(points[end], waypoint)) < 0.000001
            path = [[round(lat, 6), round(lon, 6)] for lon, lat in points[start:end + 1]]
            legs.append({"destination": label, "path": path})
            start = end
        routes.append({"name": name, "color": color, "legs": legs})
    output = {"source": "OSRM driving geometry / OpenStreetMap", "note": "Illustrative routes through seeded Mumbai coordinates. Not solver output or live telemetry. Animation time is compressed.", "depot": DEPOT, "routes": routes}
    target = ROOT / "frontend/src/assets/pitch/mumbai-routes.json"
    target.write_text(json.dumps(output, separators=(",", ":")) + "\n")
    print(f"Saved {len(routes)} routes, {target.stat().st_size} bytes: {target}")


if __name__ == "__main__":
    main()
