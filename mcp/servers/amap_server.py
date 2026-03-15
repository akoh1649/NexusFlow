#!/usr/bin/env python3
"""
NexusFlow Geocoding & Maps MCP Server
=========================================
Location services via OpenStreetMap / Nominatim — 100% free, no API key required.

Data sources:
  • Nominatim (OpenStreetMap)  — geocoding, reverse geocoding, place search
  • Overpass API (OpenStreetMap) — points of interest, amenity search
  • OpenRouteService public API  — distance calculation (no key for basic queries)

Tools:
  • geocode(address)                    — address → coordinates
  • reverse_geocode(lat, lon)           — coordinates → address
  • search_places(query, near, radius)  — find places / POIs
  • get_place_details(place_id)         — full details for a Nominatim place
  • calculate_distance(from, to)        — straight-line distance between places
  • find_nearby(lat, lon, category, radius) — find amenities near coordinates

Protocol: MCP stdio (JSON-RPC 2.0, newline-delimited).
"""

import json, sys, traceback, urllib.request, urllib.parse, math


HEADERS = {
    # Nominatim policy: identify your application
    "User-Agent": "NexusFlow/1.0 (AI assistant; https://nexusflow.ai)",
    "Accept": "application/json",
    "Accept-Language": "en",
}


def _get(url: str, timeout: int = 12) -> dict | list:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance in km between two (lat, lon) points."""
    R = 6371.0
    φ1, φ2 = math.radians(lat1), math.radians(lat2)
    dφ = math.radians(lat2 - lat1)
    dλ = math.radians(lon2 - lon1)
    a  = math.sin(dφ/2)**2 + math.cos(φ1)*math.cos(φ2)*math.sin(dλ/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def geocode(address: str) -> str:
    url = (f"https://nominatim.openstreetmap.org/search"
           f"?q={urllib.parse.quote(address)}&format=json&addressdetails=1&limit=3")
    try:
        results = _get(url)
        if not results:
            return f"Address '{address}' not found."
        lines = [f"Geocoding results for: {address}\n"]
        for i, r in enumerate(results[:3], 1):
            lat      = r.get("lat","")
            lon      = r.get("lon","")
            display  = r.get("display_name","")
            place_id = r.get("place_id","")
            osm_type = r.get("osm_type","")
            osm_id   = r.get("osm_id","")
            lines.append(f"[{i}] {display}")
            lines.append(f"    Lat: {lat}, Lon: {lon}")
            lines.append(f"    Place ID: {place_id}  ({osm_type}/{osm_id})")
            lines.append(f"    Map: https://www.openstreetmap.org/#map=15/{lat}/{lon}")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def reverse_geocode(lat: float, lon: float) -> str:
    url = (f"https://nominatim.openstreetmap.org/reverse"
           f"?lat={lat}&lon={lon}&format=json&addressdetails=1")
    try:
        r   = _get(url)
        if "error" in r:
            return f"No address found at ({lat}, {lon}): {r['error']}"
        addr = r.get("address", {})
        display = r.get("display_name","")
        parts = [
            ("House number", addr.get("house_number","")),
            ("Street",  addr.get("road","")),
            ("District",addr.get("suburb","") or addr.get("neighbourhood","")),
            ("City",    addr.get("city","") or addr.get("town","") or addr.get("village","")),
            ("County",  addr.get("county","")),
            ("State",   addr.get("state","")),
            ("Country", addr.get("country","")),
            ("Postcode",addr.get("postcode","")),
        ]
        lines = [f"Reverse geocode for ({lat}, {lon})\n",
                 f"Full address: {display}\n",
                 "Address components:"]
        for label, value in parts:
            if value:
                lines.append(f"  {label}: {value}")
        lines.append(f"\nMap: https://www.openstreetmap.org/#map=15/{lat}/{lon}")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def search_places(query: str, near: str = "", radius_km: int = 10) -> str:
    q = query
    if near:
        q = f"{query} near {near}"
    url = (f"https://nominatim.openstreetmap.org/search"
           f"?q={urllib.parse.quote(q)}&format=json&addressdetails=1&limit=5")
    try:
        results = _get(url)
        if not results:
            return f"No places found for '{q}'."
        lines = [f"Places matching '{q}':\n"]
        for i, r in enumerate(results[:5], 1):
            lat = r.get("lat","")
            lon = r.get("lon","")
            display = r.get("display_name","")
            ptype   = r.get("type","")
            lines.append(f"[{i}] {display}")
            lines.append(f"    Type: {ptype}  |  Lat: {lat}, Lon: {lon}")
            lines.append(f"    Map: https://www.openstreetmap.org/#map=17/{lat}/{lon}\n")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def get_place_details(place_id: str) -> str:
    url = (f"https://nominatim.openstreetmap.org/details"
           f"?place_id={place_id}&format=json&addressdetails=1")
    try:
        r = _get(url)
        if not r or "error" in r:
            return f"Place {place_id} not found."
        name    = r.get("localname","") or r.get("names",{}).get("name","")
        cat     = r.get("category","")
        ptype   = r.get("type","")
        bbox    = r.get("bbox","")
        centroid= r.get("centroid",{}).get("coordinates",[])
        lines   = [f"Place Details: {name}  (ID: {place_id})",
                   f"Category: {cat} / {ptype}"]
        if centroid:
            lon, lat = centroid[0], centroid[1]
            lines.append(f"Coordinates: {lat}, {lon}")
            lines.append(f"Map: https://www.openstreetmap.org/#map=15/{lat}/{lon}")
        if bbox:
            lines.append(f"Bounding box: {bbox}")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def calculate_distance(from_place: str, to_place: str) -> str:
    def _geocode_single(place):
        url = (f"https://nominatim.openstreetmap.org/search"
               f"?q={urllib.parse.quote(place)}&format=json&limit=1")
        results = _get(url)
        if not results:
            raise ValueError(f"'{place}' not found")
        r = results[0]
        return float(r["lat"]), float(r["lon"]), r.get("display_name","")
    try:
        lat1, lon1, name1 = _geocode_single(from_place)
        lat2, lon2, name2 = _geocode_single(to_place)
        km  = _haversine(lat1, lon1, lat2, lon2)
        mi  = km * 0.621371
        return (
            f"Distance calculation\n\n"
            f"From: {name1}\n"
            f"To:   {name2}\n\n"
            f"Straight-line distance: {km:.1f} km ({mi:.1f} miles)\n\n"
            f"Note: This is the straight-line (as-the-crow-flies) distance. "
            f"Driving distance may be significantly longer depending on roads."
        )
    except ValueError as e:
        return f"Error: {e}"
    except Exception as e:
        return f"Error calculating distance: {e}"


def find_nearby(lat: float, lon: float, category: str = "restaurant", radius_m: int = 500) -> str:
    """Use Overpass API to find POIs near coordinates."""
    cat_map = {
        "restaurant":"amenity=restaurant", "cafe":"amenity=cafe",
        "hotel":"tourism=hotel", "hospital":"amenity=hospital",
        "pharmacy":"amenity=pharmacy", "bank":"amenity=bank",
        "atm":"amenity=atm", "parking":"amenity=parking",
        "supermarket":"shop=supermarket", "convenience":"shop=convenience",
        "museum":"tourism=museum", "park":"leisure=park",
        "school":"amenity=school", "library":"amenity=library",
        "gas":"amenity=fuel",
    }
    tag = cat_map.get(category.lower(), f"amenity={category}")
    overpass_query = (
        f'[out:json][timeout:15];'
        f'node[{tag}](around:{radius_m},{lat},{lon});'
        f'out 10;'
    )
    url = f"https://overpass-api.de/api/interpreter?data={urllib.parse.quote(overpass_query)}"
    try:
        data  = _get(url)
        elems = data.get("elements", [])
        if not elems:
            return f"No {category} found within {radius_m}m of ({lat}, {lon})."
        lines = [f"Nearby {category} within {radius_m}m of ({lat}, {lon}):\n"]
        for i, e in enumerate(elems[:8], 1):
            tags   = e.get("tags", {})
            name   = tags.get("name","(unnamed)")
            elat   = e.get("lat", lat)
            elon   = e.get("lon", lon)
            dist   = _haversine(lat, lon, elat, elon) * 1000
            addr   = tags.get("addr:street","") or tags.get("addr:full","")
            phone  = tags.get("phone","") or tags.get("contact:phone","")
            website= tags.get("website","") or tags.get("contact:website","")
            lines.append(f"[{i}] {name}  ({dist:.0f}m)")
            if addr:
                lines.append(f"    Address: {addr}")
            if phone:
                lines.append(f"    Phone: {phone}")
            if website:
                lines.append(f"    Web: {website}")
            lines.append(f"    Map: https://www.openstreetmap.org/#map=18/{elat}/{elon}")
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


TOOLS = {
    "geocode":           {"description":"Convert an address or place name to GPS coordinates. Uses OpenStreetMap Nominatim, no API key required.","inputSchema":{"type":"object","properties":{"address":{"type":"string","description":"Address or place name to geocode"}},"required":["address"]}},
    "reverse_geocode":   {"description":"Convert GPS coordinates to a human-readable address.","inputSchema":{"type":"object","properties":{"lat":{"type":"number","description":"Latitude"},"lon":{"type":"number","description":"Longitude"}},"required":["lat","lon"]}},
    "search_places":     {"description":"Search for places, businesses, or landmarks by keyword.","inputSchema":{"type":"object","properties":{"query":{"type":"string","description":"Search query (e.g. 'Eiffel Tower' or 'coffee shop')"},"near":{"type":"string","description":"Location context (e.g. 'Paris, France')"}},"required":["query"]}},
    "get_place_details": {"description":"Get detailed information about a place by its Nominatim place_id.","inputSchema":{"type":"object","properties":{"place_id":{"type":"string","description":"Nominatim place ID (from geocode results)"}},"required":["place_id"]}},
    "calculate_distance":{"description":"Calculate the straight-line distance between two places.","inputSchema":{"type":"object","properties":{"from_place":{"type":"string","description":"Origin place name"},"to_place":{"type":"string","description":"Destination place name"}},"required":["from_place","to_place"]}},
    "find_nearby":       {"description":"Find nearby amenities (restaurants, hotels, hospitals, etc.) given GPS coordinates.","inputSchema":{"type":"object","properties":{"lat":{"type":"number","description":"Latitude"},"lon":{"type":"number","description":"Longitude"},"category":{"type":"string","description":"Category: restaurant, cafe, hotel, hospital, pharmacy, bank, supermarket, park, museum, etc."},"radius_m":{"type":"integer","description":"Search radius in metres (default 500)"}},"required":["lat","lon"]}},
}

DISPATCH = {
    "geocode":           lambda a: geocode(a["address"]),
    "reverse_geocode":   lambda a: reverse_geocode(float(a["lat"]), float(a["lon"])),
    "search_places":     lambda a: search_places(a["query"], a.get("near",""), int(a.get("radius_km",10))),
    "get_place_details": lambda a: get_place_details(str(a["place_id"])),
    "calculate_distance":lambda a: calculate_distance(a["from_place"], a["to_place"]),
    "find_nearby":       lambda a: find_nearby(float(a["lat"]), float(a["lon"]), a.get("category","restaurant"), int(a.get("radius_m",500))),
}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: req = json.loads(line)
        except json.JSONDecodeError: continue
        rid, method = req.get("id"), req.get("method","")
        def reply(result=None, error=None):
            obj = {"jsonrpc":"2.0","id":rid}
            if error: obj["error"] = {"code":-32000,"message":error}
            else: obj["result"] = result
            sys.stdout.write(json.dumps(obj)+"\n"); sys.stdout.flush()
        try:
            if method == "initialize":
                reply({"protocolVersion":"2024-11-05","serverInfo":{"name":"nexusflow-maps","version":"1.0"},"capabilities":{"tools":{}}})
            elif method == "tools/list":
                reply({"tools":[{"name":n,"description":t["description"],"inputSchema":t["inputSchema"]} for n,t in TOOLS.items()]})
            elif method == "tools/call":
                name = req["params"]["name"]
                args = req["params"].get("arguments",{})
                fn = DISPATCH.get(name)
                text = fn(args) if fn else f"Unknown tool: {name}"
                reply({"content":[{"type":"text","text":text}]})
            elif method == "notifications/initialized": pass
            else: reply(error=f"Method not found: {method}")
        except Exception as e:
            reply(error=f"Internal error: {e}\n{traceback.format_exc()}")

if __name__ == "__main__":
    main()
