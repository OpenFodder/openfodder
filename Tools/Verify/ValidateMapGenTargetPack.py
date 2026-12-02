"""Check the runtime projection against every mined profile; no JS evaluation."""
from pathlib import Path
import importlib.util
import json


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "target_pack", ROOT / "Tools/Build/BuildMapGenTargetPackRuntime.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def main():
    source = json.loads(builder.DEFAULT_SOURCE.read_text(encoding="utf-8"))
    original = json.dumps(source, sort_keys=True)
    runtime = builder.build_runtime_pack(source, builder.DEFAULT_SOURCE.relative_to(ROOT))
    checked = 0
    for name, profile in runtime["profiles"].items():
        full_targets = source["profiles"][name]["targets"]
        for key, target in profile["targets"].items():
            if key != "exactTileGrammar":
                assert target == full_targets[key], (name, key)
        exact = full_targets["exactTileGrammar"]
        compact = profile["targets"]["exactTileGrammar"]
        for group in ("features", "routePhases"):
            assert compact[group].keys() == exact[group].keys()
            for key, feature in exact[group].items():
                reduced = compact[group][key]
                assert reduced["cellsPerMap"] == feature["cellsPerMap"]
                assert reduced["motifWindows"].keys() == feature["motifWindows"].keys()
                for window, entries in feature["motifWindows"].items():
                    expected = [{k: entry[k] for k in ("signatureId", "windowSize", "count")
                                 if k in entry} for entry in entries]
                    assert reduced["motifWindows"][window] == expected
                    checked += len(entries)
        assert compact["transitionSequences"].keys() == exact["transitionSequences"].keys()
        for key, transition in exact["transitionSequences"].items():
            reduced = compact["transitionSequences"][key]
            assert reduced["countPerMap"] == transition["countPerMap"]
            assert reduced["sequences"] == [
                {k: entry[k] for k in ("signatureId", "count") if k in entry}
                for entry in transition["sequences"]]
            checked += len(transition["sequences"])
    assert json.dumps(source, sort_keys=True) == original, "Builder mutated source data"
    expected = builder.render_js(runtime, builder.DEFAULT_SOURCE.relative_to(ROOT))
    assert builder.DEFAULT_OUT.read_text(encoding="utf-8-sig") == expected
    assert builder.DEFAULT_TERRAIN_OUT.read_text(encoding="utf-8-sig") == builder.render_terrain_js(
        source, builder.DEFAULT_SOURCE.relative_to(ROOT))
    print(f"Runtime projection passed: 3 profiles, {checked} motif/transition entries")


if __name__ == "__main__":
    main()
