from datetime import datetime, timedelta

import requests

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

WEATHER_HOURLY = ",".join(
    [
        "cloud_cover",
        "cloud_cover_low",
        "cloud_cover_mid",
        "cloud_cover_high",
        "visibility",
        "relative_humidity_2m",
        "wind_speed_10m",
        "precipitation",
        "precipitation_probability",
    ]
)


def fetch_forecast(lat: float, lon: float, timezone: str) -> dict:
    """Fetch 7-day weather forecast and 5-day air quality from Open-Meteo."""
    weather = requests.get(
        WEATHER_URL,
        params={
            "latitude": lat,
            "longitude": lon,
            "timezone": timezone,
            "forecast_days": 7,
            "hourly": WEATHER_HOURLY,
            "daily": "sunset",
        },
        timeout=30,
    )
    weather.raise_for_status()
    data = weather.json()

    # Air quality has max 5-day forecast; failures are non-fatal
    try:
        aq = requests.get(
            AIR_QUALITY_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "timezone": timezone,
                "forecast_days": 5,
                "hourly": "aerosol_optical_depth",
            },
            timeout=15,
        )
        aq.raise_for_status()
        aq_data = aq.json()
        # Merge AOD into weather data keyed by time
        data["_aod"] = dict(
            zip(
                aq_data["hourly"]["time"],
                aq_data["hourly"]["aerosol_optical_depth"],
            )
        )
    except Exception:
        data["_aod"] = {}

    return data


def _get_sunset_hours(hourly_index: dict, sunset_iso: str) -> list[int]:
    """Return hourly indices for the hour before and hour of sunset."""
    dt = datetime.fromisoformat(sunset_iso)
    rounded = dt.replace(minute=0, second=0, microsecond=0)
    if dt.minute >= 30:
        rounded += timedelta(hours=1)

    candidates = [rounded - timedelta(hours=1), rounded]
    indices = []
    for t in candidates:
        key = t.strftime("%Y-%m-%dT%H:%M")
        if key in hourly_index:
            indices.append(hourly_index[key])
    return indices


def _sample(series: list, indices: list[int], fn=max) -> float:
    """Pick worst-case or best-case from multiple hourly samples."""
    vals = [series[i] for i in indices if series[i] is not None]
    return fn(vals) if vals else 0.0


def score_sunset(
    total: float,
    low: float,
    mid: float,
    high: float,
    visibility: float,
    humidity: float,
    wind: float,
    precip: float,
    precip_prob: float,
    aod: float | None,
) -> int:
    """Rate sunset quality 0-100 using multi-factor scoring with interaction effects."""
    score = 0

    # --- Cloud layering (50 pts max before multipliers) ---

    # Low clouds block the sun at the horizon. Fewer = better.
    if low < 15:
        score += 20
    elif low < 30:
        score += 12
    elif low < 50:
        score += 4
    else:
        score -= 10

    # Mid-level clouds (3-8km) are the prime reflectors of sunset color.
    if 20 <= mid <= 55:
        score += 18
    elif 10 <= mid < 20 or 55 < mid <= 70:
        score += 10
    elif mid > 80:
        score -= 5

    # High clouds act as a projection screen for reds/oranges.
    if 25 <= high <= 65:
        score += 15
    elif 10 <= high < 25 or 65 < high <= 80:
        score += 8

    # --- Humidity (15 pts max) ---
    # Dry air scatters light into vivid colors; humid air mutes them.
    if humidity < 40:
        score += 15
    elif humidity < 55:
        score += 10
    elif humidity < 70:
        score += 3
    else:
        score -= 5

    # --- Visibility (10 pts max) ---
    # Some haze enhances reds via Rayleigh scattering; too much kills it.
    vis_km = visibility / 1000
    if 10 <= vis_km <= 30:
        score += 10
    elif 7 <= vis_km < 10 or 30 < vis_km <= 50:
        score += 6
    elif vis_km < 5:
        score -= 8

    # --- Wind (5 pts max) ---
    # Light wind preserves atmospheric layering; strong wind mixes it away.
    if wind < 12:
        score += 5
    elif wind < 20:
        score += 2
    elif wind > 30:
        score -= 5

    # --- Aerosol optical depth (5 pts max, optional) ---
    # Moderate aerosols enhance scattering. Too thick = muddy.
    if aod is not None:
        if 0.05 <= aod <= 0.35:
            score += 5
        elif 0.35 < aod <= 0.6:
            score += 2
        elif aod > 0.8:
            score -= 5

    # --- Precipitation (penalty only) ---
    if precip > 0.5:
        score -= 15
    elif precip > 0:
        score -= 8

    if precip_prob > 70:
        score -= 10
    elif precip_prob > 40:
        score -= 5

    # --- Interaction multipliers ---

    # Ideal layering: clear low sky, textured mid+high clouds
    if low < 25 and 20 <= mid <= 60 and 20 <= high <= 70:
        score = int(score * 1.25)

    # Clear horizon with cloud canvas above
    elif low < 20 and 35 <= (mid + high) <= 90:
        score = int(score * 1.15)

    # Total overcast kills everything non-linearly
    if total > 90:
        score = int(score * 0.4)
    elif total > 80:
        score = int(score * 0.6)

    # Active rain at sunset is a dealbreaker
    if precip > 1.0:
        score = int(score * 0.3)

    return max(0, min(100, score))


def find_best_sunset(data: dict, threshold: int) -> dict | None:
    """Find the highest-scoring sunset in the 7-day forecast."""
    h = data["hourly"]
    hourly_index = {t: i for i, t in enumerate(h["time"])}
    aod_map = data.get("_aod", {})

    best = None

    for sunset_time in data["daily"]["sunset"]:
        indices = _get_sunset_hours(hourly_index, sunset_time)
        if not indices:
            continue

        # Sample conditions around sunset. Use worst-case for negatives,
        # best-case for positives — reflects what actually matters.
        total = _sample(h["cloud_cover"], indices, max)
        low = _sample(h["cloud_cover_low"], indices, max)
        mid = _sample(h["cloud_cover_mid"], indices, max)
        high = _sample(h["cloud_cover_high"], indices, max)
        vis = _sample(h["visibility"], indices, min)
        humid = _sample(h["relative_humidity_2m"], indices, max)
        wind = _sample(h["wind_speed_10m"], indices, max)
        precip = _sample(h["precipitation"], indices, max)
        precip_prob = _sample(h["precipitation_probability"], indices, max)

        # AOD may not be available for days 6-7
        dt = datetime.fromisoformat(sunset_time)
        rounded = dt.replace(minute=0, second=0, microsecond=0)
        aod_key = rounded.strftime("%Y-%m-%dT%H:%M")
        aod = aod_map.get(aod_key)

        sc = score_sunset(
            total,
            low,
            mid,
            high,
            vis,
            humid,
            wind,
            precip,
            precip_prob,
            aod,
        )

        item = {
            "date": sunset_time[:10],
            "sunset": sunset_time,
            "score": sc,
            "cloud_total": total,
            "cloud_low": low,
            "cloud_mid": mid,
            "cloud_high": high,
            "visibility": vis,
            "humidity": humid,
            "wind": wind,
            "precipitation": precip,
            "precip_prob": precip_prob,
            "aod": aod,
        }

        if best is None or item["score"] > best["score"]:
            best = item

    if best and best["score"] >= threshold:
        return best
    return None


def format_alert(s: dict) -> str:
    vis_km = s["visibility"] / 1000
    lines = [
        f"Sunset alert — score {s['score']}/100",
        f"Date: {s['date']}  Sunset: {s['sunset'][11:]}",
        "",
        f"Clouds: {s['cloud_total']}% total  |  low {s['cloud_low']}%  mid {s['cloud_mid']}%  high {s['cloud_high']}%",
        f"Humidity: {s['humidity']}%  |  Visibility: {vis_km:.0f} km",
        f"Wind: {s['wind']:.0f} km/h  |  Precip: {s['precipitation']:.1f} mm ({s['precip_prob']}%)",
    ]
    if s.get("aod") is not None:
        lines.append(f"Aerosol depth: {s['aod']:.2f}")
    return "\n".join(lines)
