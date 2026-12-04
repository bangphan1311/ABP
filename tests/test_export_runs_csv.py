import csv
import json
import subprocess
import sys

from src.runner.schema import RUN_FIELDS

SCRIPT = "scripts/export_runs_csv.py"


def make_record(run_id: str, instance: str = "pores_1", method: str = "sat", status: str = "OPT") -> dict:
    record = {field: None for field in RUN_FIELDS}
    record.update({"run_id": run_id, "instance": instance, "method": method, "status": status, "seed": 0})
    return record


def write_raw(raw_dir, records):
    raw_dir.mkdir(parents=True, exist_ok=True)
    for record in records:
        (raw_dir / f"{record['run_id']}.json").write_text(json.dumps(record), encoding="utf-8")


def test_export_writes_run_fields(tmp_path):
    write_raw(tmp_path / "raw", [make_record("a"), make_record("b", method="cplex_cp", status="TO")])

    result = subprocess.run(
        [sys.executable, SCRIPT, "--raw-dir", str(tmp_path / "raw"),
         "--output", str(tmp_path / "runs.csv"), "--expected-runs", "2"],
        capture_output=True, text=True,
    )

    assert result.returncode == 0, result.stderr
    with (tmp_path / "runs.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [r["run_id"] for r in rows] == ["b", "a"]
    assert list(rows[0]) == list(RUN_FIELDS)


def test_export_rejects_duplicate_run_id(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    for name in ("a", "b"):
        (raw_dir / f"{name}.json").write_text(json.dumps(make_record("dup")), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, SCRIPT, "--raw-dir", str(tmp_path / "raw"), "--output", str(tmp_path / "runs.csv")],
        capture_output=True, text=True,
    )

    assert result.returncode == 2
    assert "duplicate run_id" in result.stderr


def test_export_rejects_wrong_expected_count(tmp_path):
    write_raw(tmp_path / "raw", [make_record("a")])

    result = subprocess.run(
        [sys.executable, SCRIPT, "--raw-dir", str(tmp_path / "raw"),
         "--output", str(tmp_path / "runs.csv"), "--expected-runs", "2"],
        capture_output=True, text=True,
    )

    assert result.returncode == 2
    assert "expected 2 records, found 1" in result.stderr


def test_backfill_search_mode_only_for_sat_with_probes(tmp_path):
    raw_dir = tmp_path / "raw"
    sat = make_record("sat-with-probes")
    sat["metadata"] = {"probes": [{"k": 1}]}
    mo = make_record("sat-mo", status="MO")
    mo["metadata"] = {}
    cp = make_record("cp-no-probes", method="cplex_cp")
    write_raw(raw_dir, [sat, mo, cp])

    # Không bật flag: giữ nguyên null/rỗng.
    no_flag = subprocess.run(
        [sys.executable, SCRIPT, "--raw-dir", str(raw_dir),
         "--output", str(tmp_path / "runs_no_flag.csv")],
        capture_output=True, text=True,
    )
    assert no_flag.returncode == 0, no_flag.stderr
    with (tmp_path / "runs_no_flag.csv").open(encoding="utf-8-sig", newline="") as f:
        by_id_no_flag = {r["run_id"]: r for r in csv.DictReader(f)}
    assert by_id_no_flag["sat-with-probes"]["search_mode"] == ""

    # Bật --backfill-search-mode multi: chỉ điền cho SAT có probes.
    result = subprocess.run(
        [sys.executable, SCRIPT, "--raw-dir", str(raw_dir),
         "--output", str(tmp_path / "runs.csv"), "--backfill-search-mode", "multi"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "rows=1" in result.stderr
    with (tmp_path / "runs.csv").open(encoding="utf-8-sig", newline="") as f:
        by_id = {r["run_id"]: r for r in csv.DictReader(f)}
    assert by_id["sat-with-probes"]["search_mode"] == "multi"
    assert by_id["sat-mo"]["search_mode"] == ""
    assert by_id["cp-no-probes"]["search_mode"] == ""
