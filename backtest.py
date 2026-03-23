"""Backtest the sunset scoring algorithm against historical weather data.

Usage:
    python backtest.py --lat 59.437 --lon 24.7536 --start 2025-06-01 --end 2025-12-31

Open-Meteo's archive API doesn't provide visibility or precipitation_probability,
so those are set to neutral defaults (no bonus, no penalty). Aerosol data is also
unavailable historically. This means backtest scores skew ~15 pts lower than live
scores on good days — keep that in mind when calibrating thresholds.
"""

import argparse
from datetime import date, datetime, timedelta

import requests

from sunset import score_sunset

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

HOURLY_VARS = ",".join(
    [
        "cloud_cover",
        "cloud_cover_low",
        "cloud_cover_mid",
        "cloud_cover_high",
        "relative_humidity_2m",
        "wind_speed_10m",
        "precipitation",
    ]
)

# Archive doesn't have visibility or precip_probability.
# Use values that produce zero bonus/penalty in the scorer.
DEFAULT_VISIBILITY = 35000.0  # 35 km — inside the +6 band, not +10
DEFAULT_PRECIP_PROB = 0.0


def fetch_archive(lat: float, lon: float, tz: str, start: str, end: str) -> dict:
    r = requests.get(
        ARCHIVE_URL,
        params={
            "latitude": lat,
            "longitude": lon,
            "timezone": tz,
            "start_date": start,
            "end_date": end,
            "hourly": HOURLY_VARS,
            "daily": "sunset",
        },
        timeout=60,
    )
    r.raise_for_status()
    return r.json()


def get_sunset_index(hourly_times: dict, sunset_iso: str) -> list[int]:
    """Return indices for the hour before and hour of sunset."""
    dt = datetime.fromisoformat(sunset_iso)
    rounded = dt.replace(minute=0, second=0, microsecond=0)
    if dt.minute >= 30:
        rounded += timedelta(hours=1)

    out = []
    for t in [rounded - timedelta(hours=1), rounded]:
        key = t.strftime("%Y-%m-%dT%H:%M")
        if key in hourly_times:
            out.append(hourly_times[key])
    return out


def safe_sample(series, indices, fn=max):
    vals = [series[i] for i in indices if series[i] is not None]
    return fn(vals) if vals else None


def run_backtest(lat, lon, tz, start_date, end_date):
    # Fetch in 3-month chunks to stay within API limits
    results = []
    chunk_start = start_date

    while chunk_start <= end_date:
        chunk_end = min(chunk_start + timedelta(days=89), end_date)
        print(f"Fetching {chunk_start} to {chunk_end}...")

        data = fetch_archive(
            lat, lon, tz, chunk_start.isoformat(), chunk_end.isoformat()
        )

        h = data["hourly"]
        hourly_idx = {t: i for i, t in enumerate(h["time"])}

        for sunset_time in data["daily"]["sunset"]:
            if sunset_time is None:
                continue

            indices = get_sunset_index(hourly_idx, sunset_time)
            if not indices:
                continue

            total = safe_sample(h["cloud_cover"], indices, max)
            low = safe_sample(h["cloud_cover_low"], indices, max)
            mid = safe_sample(h["cloud_cover_mid"], indices, max)
            high = safe_sample(h["cloud_cover_high"], indices, max)
            humid = safe_sample(h["relative_humidity_2m"], indices, max)
            wind = safe_sample(h["wind_speed_10m"], indices, max)
            precip = safe_sample(h["precipitation"], indices, max)

            # Skip days where core data is missing
            if any(v is None for v in [total, low, mid, high]):
                continue

            sc = score_sunset(
                total=total,
                low=low,
                mid=mid,
                high=high,
                visibility=DEFAULT_VISIBILITY,
                humidity=humid or 50.0,
                wind=wind or 10.0,
                precip=precip or 0.0,
                precip_prob=DEFAULT_PRECIP_PROB,
                aod=None,
            )

            results.append(
                {
                    "date": sunset_time[:10],
                    "sunset": sunset_time[11:],
                    "score": sc,
                    "low": low,
                    "mid": mid,
                    "high": high,
                    "total": total,
                    "humid": humid or 0,
                    "wind": wind or 0,
                    "precip": precip or 0,
                }
            )

        chunk_start = chunk_end + timedelta(days=1)

    return results


def print_results(results, threshold):
    results.sort(key=lambda r: r["score"], reverse=True)

    above = [r for r in results if r["score"] >= threshold]
    scores = [r["score"] for r in results]

    print(f"\n{'='*80}")
    print(
        f"  {len(results)} days scored  |  {len(above)} above threshold ({threshold})"
    )
    if scores:
        avg = sum(scores) / len(scores)
        print(
            f"  avg {avg:.0f}  |  median {sorted(scores)[len(scores)//2]}"
            f"  |  max {max(scores)}  |  min {min(scores)}"
        )
    print(f"{'='*80}\n")

    # Distribution histogram
    buckets = [0] * 10
    for s in scores:
        buckets[min(s // 10, 9)] += 1
    print("  Score distribution:")
    max_bar = max(buckets) if buckets else 1
    for i, count in enumerate(buckets):
        bar = "#" * int(40 * count / max_bar) if max_bar else ""
        label = f"{i*10:>3}-{i*10+9:<3}"
        print(f"  {label} | {bar} {count}")
    print()

    # Top days table
    print(
        f"  {'Date':<12} {'Time':<6} {'Score':>5}  "
        f"{'Tot':>3} {'Low':>3} {'Mid':>3} {'Hi':>3}  "
        f"{'Hum':>3} {'Wnd':>4} {'Prcp':>4}"
    )
    print(
        f"  {'-'*12} {'-'*6} {'-'*5}  "
        f"{'-'*3} {'-'*3} {'-'*3} {'-'*3}  "
        f"{'-'*3} {'-'*4} {'-'*4}"
    )

    for r in results[:40]:
        marker = " *" if r["score"] >= threshold else ""
        print(
            f"  {r['date']:<12} {r['sunset']:<6} {r['score']:>5}  "
            f"{r['total']:>3.0f} {r['low']:>3.0f} {r['mid']:>3.0f} {r['high']:>3.0f}  "
            f"{r['humid']:>3.0f} {r['wind']:>4.0f} {r['precip']:>4.1f}{marker}"
        )

    if len(results) > 40:
        print(f"\n  ... and {len(results) - 40} more days (showing top 40)")


def main():
    p = argparse.ArgumentParser(description="Backtest sunset scoring algorithm")
    p.add_argument("--lat", type=float, required=True)
    p.add_argument("--lon", type=float, required=True)
    p.add_argument("--tz", default="Europe/Tallinn")
    p.add_argument("--start", required=True, help="YYYY-MM-DD")
    p.add_argument("--end", required=True, help="YYYY-MM-DD")
    p.add_argument("--threshold", type=int, default=70)
    args = p.parse_args()

    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)

    if end <= start:
        print("Error: --end must be after --start")
        return

    results = run_backtest(args.lat, args.lon, args.tz, start, end)
    print_results(results, args.threshold)


if __name__ == "__main__":
    main()
