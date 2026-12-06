import json
from app.core.config import settings
from app.services.demo_data import HUBS, SHIPMENTS, VEHICLES, DRIVERS
from app.services.optimizer.vrptw_solver import Stop, VehicleSpec, solve

# Before dispatch, use the seeded Mumbai depot, its full order list and its assigned fleet.
settings.ROAD_ROUTING = 'estimate'
def minutes(value):
    h, m = value.split(':')
    return int(h) * 60 + int(m)
hub = next(h for h in HUBS if h['code'] == 'HUB-MUM-01')
stops = [Stop(s['tracking_number'], s['latitude'], s['longitude'], s['weight_kg'], s['volume_m3'], minutes(s['time_window_start']), minutes(s['time_window_end']), hazard_class=s.get('hazard_class')) for code, s in SHIPMENTS if code == hub['code']]
shifts = {plate: int(d['max_driving_hours_per_day'] * 60) for code, plate, email, d in DRIVERS if plate}
vehicles = [VehicleSpec(v['plate_number'], v['max_payload_kg'], v['max_volume_m3'], v['vehicle_type'].value, shifts[v['plate_number']]) for code, v in VEHICLES if code == hub['code']]
result = solve((hub['latitude'], hub['longitude']), stops, vehicles, depart_min=8*60)
assert not result.unassigned, result.unassigned
print(json.dumps({'scenario': 'Seeded Mumbai depot before dispatch, 08:00 departure', 'distance_source': result.distance_source, 'traffic_model': settings.TRAFFIC_MODEL, 'stops': len(stops), 'vehicles': len(vehicles), 'routes': len(result.routes), 'unassigned': result.unassigned, 'total_distance_km': result.total_distance_km, 'baseline_distance_km': result.baseline_distance_km, 'saved_pct': round(100 * (1 - result.total_distance_km / result.baseline_distance_km), 1)}, indent=2))
