import argparse
import json
import sys
import asyncio
from pathlib import Path
from typing import Dict, Any, List, Optional
import importlib.util


def find_latest_run_dir(api_input_dir: Path) -> Optional[Path]:
    output_dir = api_input_dir / "output"
    if not output_dir.exists():
        return None
    candidates = [p for p in output_dir.iterdir() if p.is_dir()]
    if not candidates:
        return None
    # Assume names are timestamps sortable lexicographically
    latest = sorted(candidates, key=lambda p: p.name)[-1]
    return latest


def import_generated_module(run_dir: Path, api_name: str):
    module_path = run_dir / f"{api_name}_mcp_server.py"
    if not module_path.exists():
        raise FileNotFoundError(f"Generated server module not found: {module_path}")
    spec = importlib.util.spec_from_file_location("generated_server", str(module_path))
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load module spec for generated server")
    module = importlib.util.module_from_spec(spec)
    sys.modules["generated_server"] = module
    spec.loader.exec_module(module)
    return module


def load_testcases(run_dir: Path) -> Dict[str, List[Dict[str, Any]]]:
    cases: Dict[str, List[Dict[str, Any]]] = {"positive": [], "negative": [], "security": []}
    for cat in ("positive", "negative", "security"):
        path = run_dir / f"{cat}.json"
        if path.exists():
            with open(path, "r") as f:
                data = json.load(f)
                items = data.get("testcases", [])
                if isinstance(items, list):
                    cases[cat].extend(items)
    return cases


async def invoke_async(func, kwargs: Dict[str, Any]):
    return await func(**kwargs)


def main():
    parser = argparse.ArgumentParser(description="Execute generated MCP tool handlers with saved payloads and record results")
    parser.add_argument("api_input_dir", type=str, help="Path to the API input directory (e.g., examples/open_meteo_api)")
    parser.add_argument("--run", type=str, default=None, help="Specific timestamped run folder name under output (defaults to latest)")
    args = parser.parse_args()

    api_input_dir = Path(args.api_input_dir)
    api_name = api_input_dir.name

    if args.run:
        run_dir = api_input_dir / "output" / args.run
    else:
        run_dir = find_latest_run_dir(api_input_dir)

    if not run_dir or not run_dir.exists():
        print(f"Error: Could not find run directory under {api_input_dir / 'output'}")
        sys.exit(1)

    print(f"Using run directory: {run_dir}")

    # Import the generated server module
    module = import_generated_module(run_dir, api_name)

    # Load testcases
    cases = load_testcases(run_dir)

    results: List[Dict[str, Any]] = []

    for category, items in cases.items():
        for item in items:
            endpoint = item.get("endpoint")
            payload = item.get("payload") or {}
            desc = item.get("description")
            if not endpoint:
                continue

            func_name = f"call_{endpoint}".replace("-", "_")
            func = getattr(module, func_name, None)
            if func is None:
                print(f"Warning: function {func_name} not found in generated module; skipping")
                continue

            try:
                # Ensure kwargs are dict
                kwargs = payload if isinstance(payload, dict) else {}
                # Call async handler
                result = asyncio.run(invoke_async(func, kwargs))
                if not isinstance(result, dict):
                    result = {"success": False, "error": "Non-dict result", "raw": str(result)}
                rec = {
                    "category": category,
                    "endpoint": endpoint,
                    "description": desc,
                    "payload": kwargs,
                    "success": result.get("success"),
                    "status_code": result.get("status_code"),
                    "data": result.get("data"),
                    "error": result.get("error")
                }
            except Exception as e:
                rec = {
                    "category": category,
                    "endpoint": endpoint,
                    "description": desc,
                    "payload": payload,
                    "success": False,
                    "status_code": None,
                    "data": None,
                    "error": str(e)
                }
            results.append(rec)

    # Write results
    results_path = run_dir / "results.json"
    by_category = {
        "positive": [r for r in results if r["category"] == "positive"],
        "negative": [r for r in results if r["category"] == "negative"],
        "security": [r for r in results if r["category"] == "security"],
    }
    with open(results_path, "w") as f:
        json.dump({"results": results}, f, indent=2)
    for cat, lst in by_category.items():
        with open(run_dir / f"results_{cat}.json", "w") as f:
            json.dump({"results": lst}, f, indent=2)

    print(f"Saved results to: {results_path}")


if __name__ == "__main__":
    main() 