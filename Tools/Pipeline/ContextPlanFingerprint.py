#!/usr/bin/env python3
"""Fingerprint the CONSUMED fields of a generated map's grammar plan.

The byte-level regression gate (RegressionGate.ps1) hashes the .map/.spt output
and so cannot see changes to the grammar plan (which is telemetry written to
mapgen_context_*.json / *.mapgen.json, not into the .map). When trimming the
write-only plan geometry (Phase 2b), we must prove that every field actually
CONSUMED by the validator, the Python doc generator, or IntegrationMetadata is
unchanged, while ignoring the per-blob/per-recipe bodies that nothing reads.

This emits a stable JSON fingerprint of exactly the consumed surface:
  - every grammar stage .status and .outlierReasons
  - semanticTerrain.counts (object) and layers.ground.compositionTargets /
    openGroundTargets (read by the Python composition/spatial_grammar checks)
  - array LENGTHS for routePlan.routePath/legs/routeBeats/branches,
    materialization.{feature,transition,routePhase}Recipes, objectivePlan.*,
    spritePlan.* + roleCounts, dynamicTerrainPlan.swapPairs, screenPlan.sequence
  - scalar metrics the doc reads (routeMetrics.plannedRouteLength,
    screenBudget.plannedTotalScreens, plannedSwapTileCount, etc.)
  - materialization.postpassRecipes in FULL (load-bearing, gates live repairs)
  - grammarPlan.validation.counts and the live validation result

Run before and after a trim; if the fingerprints match for every seed/profile,
the trim removed only unconsumed telemetry.

Usage: python ContextPlanFingerprint.py <mapgen.json or mapgen_context.json> [...]
Prints one line per file: <name> <sha256-of-fingerprint>.
"""
import json
import sys
import hashlib


def load(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def get(obj, *keys, default=None):
    cur = obj
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def arrlen(obj, *keys):
    v = get(obj, *keys)
    return len(v) if isinstance(v, list) else None


def stage_surface(stage):
    """status + sorted outlierReasons for a plan stage."""
    if not isinstance(stage, dict):
        return None
    return {
        "status": stage.get("status"),
        "outlierReasons": sorted(stage.get("outlierReasons") or []),
    }


def fingerprint(ctx):
    gp = get(ctx, "grammarPlan", default={}) or {}
    fp = {}

    # Every stage's status + outlierReasons (drives Validate.Plan + StageOutlierReport)
    for stage in ["profile", "intent", "screenPlan", "routePlan", "mobilityPlan",
                  "compoundPlan", "objectivePlan", "spritePlan", "supportPlan",
                  "civilianPlan", "dynamicTerrainPlan", "semanticTerrain",
                  "materialization", "validation"]:
        fp["stage:" + stage] = stage_surface(gp.get(stage))

    st = get(gp, "semanticTerrain", default={}) or {}
    fp["semanticTerrain.counts"] = st.get("counts")
    fp["semanticTerrain.layers.ground.compositionTargets"] = get(st, "layers", "ground", "compositionTargets")
    fp["semanticTerrain.layers.ground.openGroundTargets"] = get(st, "layers", "ground", "openGroundTargets")

    rp = get(gp, "routePlan", default={}) or {}
    fp["routePlan.routePath.len"] = arrlen(rp, "routePath")
    fp["routePlan.legs.len"] = arrlen(rp, "legs")
    fp["routePlan.routeBeats.len"] = arrlen(rp, "routeBeats")
    fp["routePlan.branches.len"] = arrlen(rp, "branches")
    fp["routePlan.routeMetrics.plannedRouteLength"] = get(rp, "routeMetrics", "plannedRouteLength")
    fp["routePlan.subcellValidation"] = {
        "status": get(rp, "subcellValidation", "status"),
        "required": get(rp, "subcellValidation", "required"),
    }

    mat = get(gp, "materialization", default={}) or {}
    fp["materialization.featureRecipes.len"] = arrlen(mat, "featureRecipes")
    fp["materialization.transitionRecipes.len"] = arrlen(mat, "transitionRecipes")
    fp["materialization.routePhaseRecipes.len"] = arrlen(mat, "routePhaseRecipes")
    fp["materialization.postpassRecipes"] = mat.get("postpassRecipes")  # FULL, load-bearing
    fp["materialization.tileLayer.plannedExactFeatureCount"] = get(mat, "tileLayer", "plannedExactFeatureCount")
    fp["materialization.tileLayer.plannedTransitionCount"] = get(mat, "tileLayer", "plannedTransitionCount")
    fp["materialization.tileLayer.plannedRoutePhaseCount"] = get(mat, "tileLayer", "plannedRoutePhaseCount")

    sp = get(gp, "spritePlan", default={}) or {}
    fp["spritePlan.roleCounts"] = sp.get("roleCounts")
    for role in ["players", "enemies", "pickups", "vehicles"]:
        fp["spritePlan." + role + ".len"] = arrlen(sp, role)

    op = get(gp, "objectivePlan", default={}) or {}
    fp["objectivePlan.objectives.len"] = arrlen(op, "objectives")
    fp["objectivePlan.objectiveTruth.status"] = get(op, "objectiveTruth", "status")

    dt = get(gp, "dynamicTerrainPlan", default={}) or {}
    fp["dynamicTerrainPlan.plannedSwapTileCount"] = dt.get("plannedSwapTileCount")
    fp["dynamicTerrainPlan.swapPairs.len"] = arrlen(dt, "swapPairs")
    fp["dynamicTerrainPlan.stateValidation.status"] = get(dt, "stateValidation", "status")

    scr = get(gp, "screenPlan", default={}) or {}
    fp["screenPlan.screenBudget.plannedTotalScreens"] = get(scr, "screenBudget", "plannedTotalScreens")
    seq = get(scr, "sequence")
    if isinstance(seq, list):
        fp["screenPlan.sequence.screenTypes"] = [s.get("screenType") if isinstance(s, dict) else None for s in seq]

    fp["grammarPlan.validation.counts"] = get(gp, "validation", "counts")
    fp["grammarPlan.materializationMode"] = gp.get("materializationMode")

    # Live validation outcome (what actually decides ship/reject)
    fp["liveValidation"] = {
        "ok": get(ctx, "liveValidation", "ok"),
        "reasons": sorted(get(ctx, "liveValidation", "reasons") or []),
    }
    fp["selectedSeed"] = ctx.get("selectedSeed")
    fp["selectedAttempt"] = ctx.get("selectedAttempt")
    return fp


def main():
    for path in sys.argv[1:]:
        try:
            doc = load(path)
        except Exception as e:
            print("%s ERROR %s" % (path, e))
            continue
        ctx = doc.get("context", doc) if isinstance(doc, dict) else {}
        fp = fingerprint(ctx)
        blob = json.dumps(fp, sort_keys=True, default=str)
        digest = hashlib.sha256(blob.encode("utf-8")).hexdigest()[:24]
        print("%s %s" % (path.replace("\\", "/").split("/")[-1], digest))


if __name__ == "__main__":
    main()
