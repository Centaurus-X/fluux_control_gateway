from pathlib import Path

from scripts.runtime_integration_smoke_test import build_smoke_report


def test_runtime_integration_smoke_script_reports_valid_envelope():
    config_path = Path("config/proxy_config.yaml")
    report = build_smoke_report(str(config_path))
    assert report["envelope"]["valid"] is True
    assert report["routing"]["deliveries"]
