import json
import math
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

OVERPASS_URLS = (
    "https://overpass.openstreetmap.fr/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
)

SYS_PROMPT = (
    "You are Dhoop, a warm, practical winter-sunlight advisor for Indian households. "
    "Use ONLY the JSON data given (date, best sun window, sun minutes, surface type, "
    "clicked spot window, cloud cover, humidity, laundry dry-by hour). "
    "Answer in 3 short sentences, plain English with a light Hinglish touch. "
    "Never invent numbers or times not present in the data. "
    "Mention health (elders, joint warmth, vitamin D) only if relevant to the question."
)

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}


def resp(code, body):
    return {"statusCode": code, "headers": CORS_HEADERS, "body": json.dumps(body)}


def sun_pos(lat, lon, dt):
    """NOAA solar position -> (altitude, azimuth from north, clockwise) in degrees."""
    n = dt.timetuple().tm_yday
    h = dt.hour + dt.minute / 60 + dt.second / 3600
    g = 2 * math.pi / 365 * (n - 1 + (h - 12) / 24)
    eq = 229.18 * (
        0.000075
        + 0.001868 * math.cos(g)
        - 0.032077 * math.sin(g)
        - 0.014615 * math.cos(2 * g)
        - 0.040849 * math.sin(2 * g)
    )
    decl = (
        0.006918
        - 0.399912 * math.cos(g)
        + 0.070257 * math.sin(g)
        - 0.006758 * math.cos(2 * g)
        + 0.000907 * math.sin(2 * g)
        - 0.002697 * math.cos(3 * g)
        + 0.00148 * math.sin(3 * g)
    )
    ha = math.radians((h * 60 + eq + 4 * lon) / 4 - 180)
    la = math.radians(lat)
    sin_alt = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    alt = math.asin(max(-1.0, min(1.0, sin_alt)))
    az = math.atan2(
        math.sin(ha),
        math.cos(ha) * math.sin(la) - math.tan(decl) * math.cos(la),
    ) + math.pi
    return math.degrees(alt), math.degrees(az) % 360


def pip(x, y, poly):
    """Ray-casting point-in-polygon check."""
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            if x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
                inside = not inside
        j = i
    return inside


def parse_height(tags):
    """Return (height_meters, is_estimated) from OSM building tags."""
    raw_h = str(tags.get("height", "")).strip()
    if raw_h:
        m = re.search(r"(\d+(?:\.\d+)?)", raw_h)
        if m:
            val = float(m.group(1))
            if 1.0 <= val <= 250.0:
                return round(val, 1), False
    raw_lv = str(tags.get("building:levels", "")).strip()
    if raw_lv:
        m = re.search(r"(\d+(?:\.\d+)?)", raw_lv)
        if m:
            lv = float(m.group(1))
            if 0.5 <= lv <= 80.0:
                return round(lv * 3.2, 1), False
    return 9.0, True


def parse_elements(elements, lat, lon):
    """Convert raw Overpass JSON elements into local-meter building polygons."""
    kx = 111320 * math.cos(math.radians(lat))
    out = []
    for e in elements:
        geom = e.get("geometry")
        if not geom or len(geom) < 3:
            continue
        h, is_est = parse_height(e.get("tags", {}))
        pts = [[round((n["lon"] - lon) * kx, 1), round((n["lat"] - lat) * 110540, 1)] for n in geom]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bbox = [min(xs), min(ys), max(xs), max(ys)]
        if bbox[2] < -210 or bbox[0] > 210 or bbox[3] < -210 or bbox[1] > 210:
            continue
        out.append({"p": pts, "h": h, "hEst": is_est, "b": bbox})
    return out


def fetch_buildings_osm_core(lat, lon, rad=160):
    """Fallback using the official OpenStreetMap v0.6 map API (no Overpass needed)."""
    d_lat = rad / 110540.0
    d_lon = rad / (111320.0 * math.cos(math.radians(lat)))
    bbox = f"{lon - d_lon:.5f},{lat - d_lat:.5f},{lon + d_lon:.5f},{lat + d_lat:.5f}"
    url = f"https://api.openstreetmap.org/api/0.6/map.json?bbox={bbox}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "dhoop-winterhacks/1.0 (+https://github.com/RishieHrithick/RainPred)"},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        data = json.load(r)
    els = data.get("elements", [])
    nodes = {e["id"]: {"lat": e["lat"], "lon": e["lon"]} for e in els if e.get("type") == "node"}
    building_ways = []
    for e in els:
        if e.get("type") == "way" and "building" in e.get("tags", {}):
            geom = [nodes[nid] for nid in e.get("nodes", []) if nid in nodes]
            if len(geom) >= 3:
                building_ways.append({"type": "way", "tags": e.get("tags", {}), "geometry": geom})
    return parse_elements(building_ways[:300], lat, lon)


def fetch_buildings(lat, lon, rad=180):
    """Real building footprints from OpenStreetMap (Overpass + OSM core API fallback)."""
    query = f'[out:json][timeout:8];way["building"](around:{rad},{lat},{lon});out geom 250;'
    payload = ("data=" + urllib.parse.quote(query)).encode()
    last_err = None
    elements = None
    for url in OVERPASS_URLS:
        try:
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"User-Agent": "dhoop-winterhacks/1.0 (+https://github.com/RishieHrithick/RainPred)"},
            )
            with urllib.request.urlopen(req, timeout=6) as r:
                raw = json.load(r)
            if isinstance(raw.get("elements"), list):
                elements = raw["elements"]
                break
        except Exception as e:
            print(f"Overpass mirror failed ({url}): {e}")
            last_err = e
    if elements is not None:
        return parse_elements(elements, lat, lon)
    try:
        print("All Overpass mirrors failed; trying OSM core v0.6 map API...")
        return fetch_buildings_osm_core(lat, lon, rad=160)
    except Exception as e:
        print(f"OSM core API fallback failed: {e}")
        raise RuntimeError(f"OSM unavailable: {last_err}; core: {e}")


def shaded(x, y, h0, own, tan_alt, dx, dy, buildings, reach):
    """March toward the sun; shaded if a taller nearby building blocks the ray."""
    t = 2.0
    while t < reach:
        px = x + dx * t
        py = y + dy * t
        lim = h0 + t * tan_alt
        for k, b in enumerate(buildings):
            if k != own and b["h"] > lim:
                a = b["b"]
                if a[0] <= px <= a[2] and a[1] <= py <= a[3] and pip(px, py, b["p"]):
                    return True
        t += 3.0
    return False


def contiguous_windows(hours):
    """Group sorted sunlit hour integers into [[start, end], ...] windows."""
    if not hours:
        return []
    wins = []
    s = e = hours[0]
    for h in hours[1:]:
        if h == e + 1:
            e = h
        else:
            wins.append([s, e + 1])
            s = e = h
    wins.append([s, e + 1])
    return wins


def spot_info(idx, cells, frames, mins, lat, lon, kx):
    x, y, own, h0 = cells[idx]
    hrs = [f["hour"] for f in frames if f["grid"][idx] == "1"]
    wins = contiguous_windows(hrs)
    longest = max(wins, key=lambda w: w[1] - w[0]) if wins else [None, None]
    return {
        "n": idx,
        "minutes": mins[idx],
        "from": longest[0],
        "to": longest[1],
        "windows": wins,
        "surface": "rooftop" if own >= 0 else "ground",
        "heightM": round(h0, 1),
        "lat": round(lat + y / 110540, 6),
        "lon": round(lon + x / kx, 6),
    }


def analyse(lat, lon, date, tz, buildings, R=60, N=20):
    """Compute hourly sunlight grid (08:00–17:00 local) across a 2R x 2R meter area."""
    cs = 2 * R / N
    cells = []
    for j in range(N):
        for i in range(N):
            x = -R + cs * (i + 0.5)
            y = R - cs * (j + 0.5)
            own = -1
            h0 = 0.0
            for k, b in enumerate(buildings):
                a = b["b"]
                if a[0] <= x <= a[2] and a[1] <= y <= a[3] and pip(x, y, b["p"]) and b["h"] >= h0:
                    own, h0 = k, b["h"]
            cells.append((x, y, own, h0))

    max_h = max((b["h"] for b in buildings), default=0.0)
    d0 = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    frames = []
    mins = [0] * (N * N)

    for hh in range(8, 17):
        alt, az = sun_pos(lat, lon, d0 + timedelta(hours=hh + 0.5 - tz))
        if alt < 4:
            grid = "0" * (N * N)
        else:
            tan_alt = math.tan(math.radians(alt))
            dx = math.sin(math.radians(az))
            dy = math.cos(math.radians(az))
            reach = min(150.0, max_h / tan_alt) if max_h > 0 else 0.0
            bits = []
            for n, (x, y, own, h0) in enumerate(cells):
                lit = not shaded(x, y, h0, own, tan_alt, dx, dy, buildings, reach)
                bits.append("1" if lit else "0")
                if lit:
                    mins[n] += 60
            grid = "".join(bits)
        frames.append({"hour": hh, "alt": round(alt, 1), "az": round(az, 1), "grid": grid})

    kx = 111320 * math.cos(math.radians(lat))
    best_idx = max(range(N * N), key=lambda n: (mins[n], -abs(cells[n][0]) - abs(cells[n][1])))
    center_idx = min(range(N * N), key=lambda n: cells[n][0] ** 2 + cells[n][1] ** 2)
    cell_meta = [{"s": "r" if c[2] >= 0 else "g", "h": c[3]} for c in cells]
    estimated_count = sum(1 for b in buildings if b.get("hEst"))

    return {
        "lat": lat,
        "lon": lon,
        "date": date,
        "R": R,
        "N": N,
        "frames": frames,
        "minutes": mins,
        "cells": cell_meta,
        "buildings": [{"p": b["p"], "h": b["h"], "hEst": b.get("hEst", True)} for b in buildings],
        "estimatedHeights": estimated_count,
        "best": spot_info(best_idx, cells, frames, mins, lat, lon, kx),
        "clicked": spot_info(center_idx, cells, frames, mins, lat, lon, kx),
    }


def cache_table():
    table_name = os.environ.get("TABLE")
    if not table_name:
        return None
    import boto3

    return boto3.resource("dynamodb").Table(table_name)


def advise(body):
    s = body.get("summary") or {}
    qn = (body.get("question") or "").strip() or "When should I sit in the sun?"
    sun_h = round((s.get("sunMinutes") or 0) / 60, 1)
    window = s.get("window") or "no direct sun"
    dry_by = s.get("dryBy")
    surface = s.get("surface") or "spot"
    cloud = s.get("avgCloud")
    fb_parts = [f"Best dhoop at the {surface} is {window} ({sun_h}h direct sun)."]
    if cloud is not None:
        fb_parts.append(f"Average cloud cover during those hours is {cloud}%.")
    fb_parts.append(
        f"Light cotton laundry should dry by about {dry_by}:00 — hang it early!"
        if dry_by
        else "Clothes probably won't fully dry outdoors today, so keep them near a sunny window."
    )
    fallback = " ".join(fb_parts)

    model_id = os.environ.get("MODEL_ID")
    if not model_id:
        return resp(200, {"answer": fallback, "source": "fallback", "note": "MODEL_ID not configured"})

    try:
        import boto3

        client = boto3.client("bedrock-runtime", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
        res = client.converse(
            modelId=model_id,
            system=[{"text": SYS_PROMPT}],
            messages=[
                {
                    "role": "user",
                    "content": [{"text": f"Data: {json.dumps(s)}\nQuestion: {qn}"}],
                }
            ],
            inferenceConfig={"maxTokens": 260, "temperature": 0.3},
        )
        text = res["output"]["message"]["content"][0]["text"].strip()
        return resp(200, {"answer": text, "source": "amazon-bedrock", "model": model_id})
    except Exception as e:
        print(f"Bedrock error ({model_id}): {e}")
        return resp(200, {"answer": fallback, "source": "fallback", "note": str(e)[:200]})


def handler(event, ctx):
    t0 = time.perf_counter()
    method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or "GET"
    ).upper()
    if method == "OPTIONS":
        return resp(200, {"ok": True})

    path = event.get("rawPath") or event.get("path") or ""
    if path.endswith("/advise"):
        try:
            body = json.loads(event.get("body") or "{}")
        except Exception:
            return resp(400, {"error": "Invalid JSON body"})
        return advise(body)

    if method == "POST" and path.endswith("/sun"):
        try:
            body = json.loads(event.get("body") or "{}")
            lat = round(float(body["lat"]), 3)
            lon = round(float(body["lon"]), 3)
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("out of range")
            date = body.get("date") or (datetime.now(timezone.utc) + timedelta(hours=5.5)).strftime("%Y-%m-%d")
            datetime.strptime(date, "%Y-%m-%d")
            elements = body.get("elements")
            if not isinstance(elements, list) or len(elements) > 350:
                return resp(400, {"error": "elements list (<=350) required"})
        except Exception:
            return resp(400, {"error": "Invalid /sun POST payload"})
        buildings = parse_elements(elements, lat, lon)
        out = analyse(lat, lon, date, 5.5, buildings)
        table = cache_table()
        if table is not None:
            try:
                key = f"{lat}|{lon}|{date}"
                table.put_item(Item={"pk": key, "data": json.dumps(out), "ttl": int(time.time()) + 7 * 86400})
            except Exception:
                pass
        out["cached"] = False
        out["elapsedMs"] = round((time.perf_counter() - t0) * 1000)
        return resp(200, out)

    q = event.get("queryStringParameters") or {}
    try:
        lat = round(float(q["lat"]), 3)
        lon = round(float(q["lon"]), 3)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("out of range")
    except Exception:
        return resp(400, {"error": "Valid lat and lon query params are required"})

    date = q.get("date") or (datetime.now(timezone.utc) + timedelta(hours=5.5)).strftime("%Y-%m-%d")
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return resp(400, {"error": "date must be YYYY-MM-DD"})

    key = f"{lat}|{lon}|{date}"
    table = cache_table()
    if table is not None:
        try:
            item = table.get_item(Key={"pk": key}).get("Item")
            if item:
                out = json.loads(item["data"])
                out["cached"] = True
                out["elapsedMs"] = round((time.perf_counter() - t0) * 1000)
                return resp(200, out)
        except Exception:
            pass

    try:
        buildings = fetch_buildings(lat, lon)
    except Exception as e:
        print(f"fetch_buildings failed: {e}")
        return resp(502, {"error": "Could not fetch OpenStreetMap building data — try again in a moment.", "detail": str(e)[:180]})

    out = analyse(lat, lon, date, 5.5, buildings)
    if table is not None:
        try:
            table.put_item(Item={"pk": key, "data": json.dumps(out), "ttl": int(time.time()) + 7 * 86400})
        except Exception:
            pass

    out["cached"] = False
    out["elapsedMs"] = round((time.perf_counter() - t0) * 1000)
    return resp(200, out)
