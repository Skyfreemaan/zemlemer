"""Read an exact NSPD parcel feature and verify its polygon before using the point."""
import datetime as dt
import math,re
from shapely.geometry import shape
from shapely.ops import transform

def parse(raw,cad,cities,dist,kind):
    items=[]
    for feature in ((raw.get('data') or {}).get('features') or raw.get('features') or []):
        props=feature.get('properties') or {}
        options=props.get('options') or {}
        number=options.get('cad_num') or options.get('cad_number') or props.get('label') or props.get('descr')
        if number!=cad:continue
        geom=feature.get('geometry') or {}
        if geom.get('type') not in ('Polygon','MultiPolygon','Point'):continue
        try:
            polygon=shape(geom)
            if polygon.is_empty or not polygon.is_valid:continue
            if max(abs(x) for x in polygon.bounds)>180:
                def mercator(x,y,z=None):return math.degrees(x/6378137),math.degrees(math.atan(math.sinh(y/6378137)))
                polygon=transform(mercator,polygon)
            if not polygon.is_valid:continue
            point=polygon.centroid
            if not polygon.covers(point):point=polygon.representative_point()
            lat,lng=point.y,point.x
            if not 38<lat<85 or not 15<=abs(lng)<=180:continue
            coord=[round(lat,7),round(lng,7)]
            city=min(cities,key=lambda c:dist(coord,c))
            area=float(str(options.get('specified_area') or options.get('land_area') or options.get('declared_area') or 0).replace(',','.').replace(' ',''))
            if not math.isfinite(area) or area<0:continue
            boundary=geom['type']!='Point' and polygon.area>0
            if boundary and area:
                approx=polygon.area*111320**2*math.cos(math.radians(lat))
                if not 0.75<approx/area<1.25:boundary=False
            use=options.get('permitted_use_established_by_document') or options.get('permitted_use') or ''
            items.append(dict(cad=cad,point=coord,city=city[0],km=round(dist(coord,city),1),
                              kind=kind(str(use)),area=area,boundary=boundary,day=dt.datetime.now(dt.timezone(dt.timedelta(hours=5))).date().isoformat()))
        except (TypeError,KeyError,IndexError,ValueError,OverflowError,AttributeError):continue
    return items[0] if len(items)==1 else {}
