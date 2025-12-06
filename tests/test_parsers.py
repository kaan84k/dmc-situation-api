import json
from datetime import date

from app.weather_parser import parse_weather_forecast
from app.landslide_parser import parse_landslide_warning
from app.water_parser import parse_water_report


def test_weather_parser_basic():
    text = """
    Issued at: 2025-12-05 06:00
    Valid for: Today
    General Weather Forecast
    Expect showers in several areas.
    Sea Forecast
    Moderate seas.
    Notes
    Be cautious.
    """
    model = parse_weather_forecast(text)
    assert model.issued_at is None or "2025" in model.issued_at
    assert "showers" in (model.general_forecast or "").lower()
    assert model.sea_forecast is not None


def test_landslide_parser_table_none():
    text = """
    Landslide Early Warning
    Update No: 3
    Valid from 2025-12-05 16:00 to 2025-12-06 16:00
    Special Notes: Stay alert.
    """
    model = parse_landslide_warning(text, tables=None)
    assert model.update_number == "3"
    assert model.valid_to.endswith("16:00")
    assert model.special_notes is not None


def test_water_parser_tables():
    table = [
        ["Basin", "Station", "Alert", "Minor", "Major", "Level", "Time"],
        ["Kalu", "StationA", "5.0", "6.0", "7.0", "5.5", "06:00"],
    ]
    report = parse_water_report("", tables=[table])
    assert len(report.water_levels) == 1
    wl = report.water_levels[0]
    assert wl.basin == "Kalu"
    assert wl.station == "StationA"
    assert wl.alert_level == "5.0"
    assert wl.observed == "5.5"
