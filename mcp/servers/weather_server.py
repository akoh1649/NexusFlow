#!/usr/bin/env python3
"""
NexusFlow Weather MCP Server
==============================
Real-time weather data via Open-Meteo — 100% free, no API key required.

Open-Meteo (https://open-meteo.com) is an open-source weather API providing:
  • Hourly forecasts up to 16 days
  • Current conditions
  • Historical weather data
  • Marine, air quality, and UV index data
  All at no cost, no registration.

Tools:
  • get_current_weather(location)           — current conditions
  • get_forecast(location, days)            — multi-day forecast
  • get_hourly_forecast(location, hours)    — hourly breakdown
  • search_location(name)                   — geocode a city name
  • get_historical_weather(location, date)  — past weather on a specific date

Protocol: MCP stdio (JSON-RPC 2.0, newline-delimited).
"""

import json, sys, traceback, urllib.parse, urllib.request


HEADERS = {"User-Agent": "NexusFlow/1.0 (weather tool; no API key needed)"}


def _get(url: str, timeout: int = 12) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _geocode(location: str) -> tuple[float, float, str]:
    """Return (lat, lon, display_name) for a location string."""
    url = (f"https://geocoding-api.open-meteo.com/v1/search"
           f"?name={urllib.parse.quote_plus(location)}&count=1&language=en&format=json")
    data = _get(url)
    results = data.get("results", [])
    if not results:
        raise ValueError(f"Location '{location}' not found.")
    r = results[0]
    name = r.get("name","")
    country = r.get("country","")
    admin   = r.get("admin1","")
    display = f"{name}{', '+admin if admin else ''}{', '+country if country else ''}"
    return r["latitude"], r["longitude"], display


WMO_CODES = {
    0:"Clear sky", 1:"Mainly clear", 2:"Partly cloudy", 3:"Overcast",
    45:"Fog", 48:"Depositing rime fog",
    51:"Light drizzle", 53:"Moderate drizzle", 55:"Dense drizzle",
    61:"Slight rain", 63:"Moderate rain", 65:"Heavy rain",
    71:"Slight snow", 73:"Moderate snow", 75:"Heavy snow",
    77:"Snow grains",
    80:"Slight showers", 81:"Moderate showers", 82:"Violent showers",
    85:"Slight snow showers", 86:"Heavy snow showers",
    95:"Thunderstorm", 96:"Thunderstorm + slight hail", 99:"Thunderstorm + heavy hail",
}

def _wmo(code: int) -> str:
    return WMO_CODES.get(code, f"Code {code}")


def get_current_weather(location: str) -> str:
    try:
        lat, lon, name = _geocode(location)
    except ValueError as e:
        return str(e)
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
           f"&current=temperature_2m,relative_humidity_2m,apparent_temperature,"
           f"precipitation,weather_code,wind_speed_10m,wind_direction_10m,"
           f"surface_pressure,visibility,uv_index"
           f"&temperature_unit=celsius&wind_speed_unit=kmh"
           f"&timezone=auto&forecast_days=1")
    try:
        data  = _get(url)
        cur   = data.get("current", {})
        units = data.get("current_units", {})
        tz    = data.get("timezone", "UTC")
        time_ = cur.get("time","")
        return (
            f"Current weather in {name}\n"
            f"Time: {time_} ({tz})\n"
            f"Conditions: {_wmo(cur.get('weather_code',0))}\n"
            f"Temperature: {cur.get('temperature_2m','?')}{units.get('temperature_2m','°C')}\n"
            f"Feels like: {cur.get('apparent_temperature','?')}{units.get('apparent_temperature','°C')}\n"
            f"Humidity: {cur.get('relative_humidity_2m','?')}%\n"
            f"Wind: {cur.get('wind_speed_10m','?')} {units.get('wind_speed_10m','km/h')} "
            f"from {cur.get('wind_direction_10m','?')}°\n"
            f"Precipitation: {cur.get('precipitation','0')} {units.get('precipitation','mm')}\n"
            f"Pressure: {cur.get('surface_pressure','?')} hPa\n"
            f"UV index: {cur.get('uv_index','?')}\n"
            f"Visibility: {cur.get('visibility','?')} m\n"
        )
    except Exception as e:
        return f"Error fetching weather: {e}"


def get_forecast(location: str, days: int = 7) -> str:
    days = max(1, min(days, 16))
    try:
        lat, lon, name = _geocode(location)
    except ValueError as e:
        return str(e)
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
           f"&daily=weather_code,temperature_2m_max,temperature_2m_min,"
           f"precipitation_sum,wind_speed_10m_max,uv_index_max"
           f"&temperature_unit=celsius&wind_speed_unit=kmh"
           f"&timezone=auto&forecast_days={days}")
    try:
        data  = _get(url)
        daily = data.get("daily", {})
        dates  = daily.get("time", [])
        codes  = daily.get("weather_code", [])
        tmax   = daily.get("temperature_2m_max", [])
        tmin   = daily.get("temperature_2m_min", [])
        precip = daily.get("precipitation_sum", [])
        wind   = daily.get("wind_speed_10m_max", [])
        uv     = daily.get("uv_index_max", [])
        lines  = [f"{days}-day forecast for {name}\n"]
        for i, d in enumerate(dates):
            lines.append(
                f"{d}: {_wmo(codes[i] if i<len(codes) else 0)}\n"
                f"  Temp: {tmin[i] if i<len(tmin) else '?'}°C – {tmax[i] if i<len(tmax) else '?'}°C\n"
                f"  Precip: {precip[i] if i<len(precip) else '?'} mm  "
                f"Wind: {wind[i] if i<len(wind) else '?'} km/h  "
                f"UV: {uv[i] if i<len(uv) else '?'}"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"Error fetching forecast: {e}"


def get_hourly_forecast(location: str, hours: int = 24) -> str:
    hours = max(6, min(hours, 48))
    try:
        lat, lon, name = _geocode(location)
    except ValueError as e:
        return str(e)
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
           f"&hourly=temperature_2m,precipitation_probability,precipitation,"
           f"weather_code,wind_speed_10m"
           f"&temperature_unit=celsius&wind_speed_unit=kmh"
           f"&timezone=auto&forecast_days=2")
    try:
        data   = _get(url)
        hourly = data.get("hourly", {})
        times  = hourly.get("time", [])[:hours]
        temps  = hourly.get("temperature_2m", [])
        pop    = hourly.get("precipitation_probability", [])
        precip = hourly.get("precipitation", [])
        codes  = hourly.get("weather_code", [])
        wind   = hourly.get("wind_speed_10m", [])
        lines  = [f"Hourly forecast for {name} (next {hours}h)\n"]
        for i, t in enumerate(times):
            lines.append(
                f"{t}: {temps[i] if i<len(temps) else '?'}°C  "
                f"{_wmo(codes[i] if i<len(codes) else 0)}  "
                f"Precip: {precip[i] if i<len(precip) else '?'} mm ({pop[i] if i<len(pop) else '?'}%)  "
                f"Wind: {wind[i] if i<len(wind) else '?'} km/h"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def search_location(name: str) -> str:
    url = (f"https://geocoding-api.open-meteo.com/v1/search"
           f"?name={urllib.parse.quote_plus(name)}&count=5&language=en&format=json")
    try:
        data = _get(url)
        results = data.get("results", [])
        if not results:
            return f"No locations found for '{name}'."
        lines = [f"Locations matching '{name}':\n"]
        for r in results:
            lines.append(
                f"• {r.get('name','')}, {r.get('admin1','')}, {r.get('country','')}\n"
                f"  Lat: {r.get('latitude','')}, Lon: {r.get('longitude','')}, "
                f"Elevation: {r.get('elevation','?')} m, Timezone: {r.get('timezone','')}"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def get_historical_weather(location: str, date: str) -> str:
    """date format: YYYY-MM-DD"""
    try:
        lat, lon, name = _geocode(location)
    except ValueError as e:
        return str(e)
    url = (f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}"
           f"&start_date={date}&end_date={date}"
           f"&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
           f"wind_speed_10m_max&temperature_unit=celsius&wind_speed_unit=kmh&timezone=auto")
    try:
        data  = _get(url)
        daily = data.get("daily", {})
        codes  = daily.get("weather_code",[])
        tmax   = daily.get("temperature_2m_max",[])
        tmin   = daily.get("temperature_2m_min",[])
        precip = daily.get("precipitation_sum",[])
        wind   = daily.get("wind_speed_10m_max",[])
        if not codes:
            return f"No historical data available for {date}."
        return (
            f"Historical weather for {name} on {date}\n"
            f"Conditions: {_wmo(codes[0])}\n"
            f"Temperature: {tmin[0]}°C – {tmax[0]}°C\n"
            f"Precipitation: {precip[0]} mm\n"
            f"Max wind: {wind[0]} km/h"
        )
    except Exception as e:
        return f"Error: {e}"


TOOLS = {
    "get_current_weather":   {"description":"Get current weather conditions for any city or location. Uses Open-Meteo (free, no API key).","inputSchema":{"type":"object","properties":{"location":{"type":"string","description":"City name or location (e.g. 'London', 'New York', 'Tokyo')"}},"required":["location"]}},
    "get_forecast":          {"description":"Get a multi-day weather forecast (1–16 days) for any location.","inputSchema":{"type":"object","properties":{"location":{"type":"string","description":"City or location name"},"days":{"type":"integer","description":"Number of forecast days (default 7, max 16)"}},"required":["location"]}},
    "get_hourly_forecast":   {"description":"Get hourly weather breakdown for the next 6–48 hours.","inputSchema":{"type":"object","properties":{"location":{"type":"string","description":"City or location name"},"hours":{"type":"integer","description":"Hours ahead (default 24, max 48)"}},"required":["location"]}},
    "search_location":       {"description":"Geocode a location name to get coordinates, timezone, and elevation.","inputSchema":{"type":"object","properties":{"name":{"type":"string","description":"Location name to search"}},"required":["name"]}},
    "get_historical_weather":{"description":"Get weather data for a past date (YYYY-MM-DD) at any location.","inputSchema":{"type":"object","properties":{"location":{"type":"string","description":"City or location name"},"date":{"type":"string","description":"Date in YYYY-MM-DD format"}},"required":["location","date"]}},
}

DISPATCH = {
    "get_current_weather":   lambda a: get_current_weather(a["location"]),
    "get_forecast":          lambda a: get_forecast(a["location"], int(a.get("days",7))),
    "get_hourly_forecast":   lambda a: get_hourly_forecast(a["location"], int(a.get("hours",24))),
    "search_location":       lambda a: search_location(a["name"]),
    "get_historical_weather":lambda a: get_historical_weather(a["location"], a["date"]),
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
                reply({"protocolVersion":"2024-11-05","serverInfo":{"name":"nexusflow-weather","version":"1.0"},"capabilities":{"tools":{}}})
            elif method == "tools/list":
                reply({"tools":[{"name":n,"description":t["description"],"inputSchema":t["inputSchema"]} for n,t in TOOLS.items()]})
            elif method == "tools/call":
                name = req["params"]["name"]
                args = req["params"].get("arguments",{})
                fn   = DISPATCH.get(name)
                text = fn(args) if fn else f"Unknown tool: {name}"
                reply({"content":[{"type":"text","text":text}]})
            elif method == "notifications/initialized": pass
            else: reply(error=f"Method not found: {method}")
        except Exception as e:
            reply(error=f"Internal error: {e}\n{traceback.format_exc()}")

if __name__ == "__main__":
    main()
