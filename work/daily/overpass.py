"""Small, sequential OSM fallback for a few priority coordinates via VK Maps."""
import datetime as dt
import json
import math
import time
from pathlib import Path
import requests
from shapely.geometry import LineString, Point, Polygon

ENDPOINT = 'https://maps.vk.com/osm/tools/overpass/api/interpreter'
AGENT = 'Zemlemer/1.0 (+https://skyfreemaan.github.io/zemlemer/)'


def query(lat, lon):
    if not 38 < lat < 85 or not 15 <= abs(lon) <= 180:
        raise ValueError('coordinates')
    return f'''[out:json][timeout:12][maxsize:16777216];
is_in({lat},{lon})->.z;
(
 way(around:320,{lat},{lon})["highway"~"^(residential|living_street|unclassified|service|tertiary|secondary|primary|trunk|motorway|track)$"];
 way(around:250,{lat},{lon})["building"]["building"!="no"];
 way(around:150,{lat},{lon})["railway"~"^(rail|light_rail|tram)$"];
 way(around:150,{lat},{lon})["waterway"~"^(river|canal|stream)$"];
 way(around:150,{lat},{lon})["natural"~"^(water|wood|wetland)$"];
 way(around:150,{lat},{lon})["landuse"~"^(forest|reservoir|industrial|quarry|cemetery|landfill)$"];
 area.z["natural"~"^(water|wood|wetland)$"];
 area.z["landuse"~"^(forest|reservoir|industrial|quarry|cemetery|landfill)$"];
);
out geom;'''


def parse(data, lat, lon):
    if data.get('remark') or not data.get('elements'):
        raise ValueError('incomplete')
    now = dt.datetime.now(dt.timezone.utc)
    dates = [dt.datetime.fromisoformat(data['osm3s'][name].replace('Z', '+00:00'))
             for name in ('timestamp_osm_base', 'timestamp_areas_base')]
    if not all(0 <= (now - d).total_seconds() <= 7*86400 for d in dates):
        raise ValueError('stale')
    center = Point(0, 0)
    scale = 111320 * math.cos(math.radians(lat))
    distances, houses = {}, set()

    def add(key, meters):
        distances[key] = min(distances.get(key, 999), round(meters))

    for item in data['elements']:
        tags = item['tags']
        land = tags.get('landuse')
        natural = tags.get('natural')
        road = tags.get('highway')
        if item['type'] == 'area':
            meters = 0
        else:
            coords = [((p['lon'] - lon)*scale, (p['lat'] - lat)*111320) for p in item['geometry']]
            line = LineString(coords)
            if not line.is_valid:
                raise ValueError('invalid geometry')
            polygon = Polygon(coords) if line.is_closed and (natural or land or tags.get('building')) else None
            if polygon is not None and not polygon.is_valid:
                raise ValueError('invalid polygon')
            meters = center.distance(polygon if polygon is not None else line)
            if tags.get('building') and polygon is not None and 18 <= polygon.area <= 650:
                c = polygon.centroid
                if c.distance(center) <= 250:
                    houses.add((round(c.x/5), round(c.y/5)))
            if road in ('trunk', 'motorway') or tags.get('railway'):
                add('noisy', meters)
            elif road == 'track':
                add('track', meters)
            elif (road in ('residential','living_street','unclassified','service','tertiary','secondary','primary')
                  and all(tags.get(k) in (None,'yes','permissive','designated') for k in ('access','motor_vehicle','motorcar','vehicle'))
                  and tags.get('tunnel') in (None, 'no') and tags.get('bridge') in (None,'no')
                  and tags.get('area') != 'yes' and tags.get('service') != 'driveway'):
                add('road', meters)
        if land in ('industrial','quarry','cemetery','landfill'):
            add(land, meters)
        if natural == 'wood' or land == 'forest':
            add('wood', meters)
        if natural in ('water','wetland') or land == 'reservoir' or tags.get('waterway'):
            add('waterbody', meters)
    if not distances and not houses:
        raise ValueError('no usable features')
    return dict(distances, structures=len(houses), nearby=sum(x*x+y*y <= 400 for x,y in houses),
                edition=min(dates).date().isoformat(), source='VK Maps Overpass')


class Backup:
    def __init__(self, folder, limit=12):
        self.folder = Path(folder)
        self.remaining = limit
        self.last = 0

    def lookup(self, lat, lon):
        path = self.folder / f'vk-{lat}-{lon}.json'
        if path.is_file() and 0 <= time.time()-path.stat().st_mtime < 5*86400:
            return json.loads(path.read_text())
        if self.remaining <= 0:
            raise ValueError('limit')
        self.remaining -= 1
        if self.last:
            time.sleep(max(0, self.last + 2 - time.monotonic()))
        try:
            with requests.get(ENDPOINT, params={'data': query(lat,lon)}, headers={'User-Agent':AGENT},
                              timeout=(6,17), stream=True, allow_redirects=False) as response:
                response.raise_for_status()
                if response.status_code != 200:
                    raise ValueError('redirect')
                raw = bytearray()
                for chunk in response.iter_content(65536):
                    raw.extend(chunk)
                    if len(raw) > 4000000:
                        raise ValueError('large response')
            result = parse(json.loads(raw), lat, lon)
        except requests.RequestException:
            self.remaining = 0
            raise
        finally:
            self.last = time.monotonic()
        path.write_text(json.dumps(result))
        return result
