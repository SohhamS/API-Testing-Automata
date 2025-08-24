import argparse
import subprocess
import json
import os
import time
import re
from pathlib import Path
import requests
import sys
import select
import fcntl
import asyncio
import keyword
import re as _re
from typing import Any, Dict, List, Optional, Tuple
from fastmcp import Client

LLM_ENDPOINT = "http://localhost:8998/v1/chat/completions"


def get_api_definition(file_path: str):
    with open(file_path, 'r') as f:
        return json.load(f)


def call_llm(prompt: str, tools: Optional[List[Dict]] = None) -> Optional[Dict[str, Any]]:
    headers = {"Content-Type": "application/json"}
    data: Dict[str, Any] = {
        "model": "gpt-4-0125-preview",
        "messages": [
            {"role": "system", "content": "You are a strict JSON generator. Always return valid JSON only."},
            {"role": "user", "content": prompt}
        ],
        "tool_choice": "none",
        "temperature": 0.2,
        "max_tokens": 1200,
        "response_format": {"type": "json_object"}
    }
    if tools:
        data["tools"] = tools
        data["tool_choice"] = "auto"
    try:
        response = requests.post(LLM_ENDPOINT, headers=headers, json=data, timeout=120)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"Error calling LLM: {e}")
        return None


def extract_content_from_response(resp: Dict[str, Any]) -> Optional[str]:
    try:
        return resp["choices"][0]["message"]["content"]
    except Exception:
        return None


def strip_code_fences(text: str) -> str:
    if text.startswith("```"):
        # Remove leading fence and optional language
        text = re.sub(r"^```[a-zA-Z0-9_+-]*\n", "", text, count=1)
    if text.endswith("```"):
        text = text.rsplit("```", 1)[0]
    return text.strip()


def try_parse_json(text: str) -> Optional[Dict[str, Any]]:
    text = text.strip()
    text = strip_code_fences(text)
    # Quick attempt
    try:
        return json.loads(text)
    except Exception:
        pass
    # Heuristic: find first JSON object
    m = re.search(r"\{[\s\S]*\}$", text)
    if m:
        candidate = m.group(0)
        try:
            return json.loads(candidate)
        except Exception:
            return None
    return None


def build_prompt_for_endpoint(endpoint: Dict[str, Any]) -> str:
    name = endpoint.get("name", "endpoint")
    desc = endpoint.get("description", "")
    method = endpoint.get("method", "GET")
    path = endpoint.get("endpoint", "/")
    input_schema = endpoint.get("input_schema", {})
    required = input_schema.get("required", [])
    properties: Dict[str, Any] = input_schema.get("properties", {})
    optional = [k for k in properties.keys() if k not in required]

    # Infer formats/types for better heuristics
    type_hints = {k: (v.get("type"), v.get("format")) for k, v in properties.items()}

    # Build guidance strings
    type_examples = []
    for k, (t, fmt) in type_hints.items():
        if t == "string" and (fmt in ("email", "uuid", "date", "uri") or fmt is None):
            type_examples.append(f"- For '{k}' (string{f' {fmt}' if fmt else ''}): test SQLi/XSS/path traversal/SSRF inputs.")
        elif t in ("integer", "number"):
            type_examples.append(f"- For '{k}' ({t}): test out-of-range and wrong-type (string) values.")
        elif t == "boolean":
            type_examples.append(f"- For '{k}' (boolean): test non-boolean representations (e.g., 'yes', 2).")
        elif t == "array":
            type_examples.append(f"- For '{k}' (array): test empty array, wrong element types, huge arrays.")
        elif t == "object":
            type_examples.append(f"- For '{k}' (object): test missing nested required fields, extra unexpected fields.")

    type_examples_text = "\n".join(type_examples)

    prompt = (
        "You are generating API payload test cases.\n"
        f"Endpoint: {name} ({method} {path})\n"
        f"Description: {desc}\n"
        f"Required parameters: {required}\n"
        f"Optional parameters: {optional}\n"
        "Return STRICT JSON with this exact schema: {\n"
        "  \"positive\": [ { \"payload\": <object>, \"description\": <string> }, ... ],\n"
        "  \"negative\": [ { \"payload\": <object>, \"description\": <string> }, ... ],\n"
        "  \"security\": [ { \"payload\": <object>, \"description\": <string> }, ... ]\n"
        "}.\n"
        "Guidelines:\n"
        "- positive: include at least 5 cases: (1) all required+optional with valid realistic values; (2) only required params; (3) valid boundary values when applicable; (4) alternative valid combinations; (5) typical real-world payload.\n"
        "- negative: include at least 5 cases: (1) missing one required param; (2) missing multiple required params; (3) wrong type for at least one required param; (4) invalid enum/out-of-range; (5) extra unexpected field.\n"
        "- security: include at least 5 cases: SQL injection strings, XSS payloads, path traversal (e.g., ../../etc/passwd), SSRF via URL fields (e.g., file:/// etc.), command injection characters. Target only relevant string/URL fields.\n"
        "- Use realistic values and ensure each payload is a complete object.\n"
        "- Only output valid JSON. Do not call tools.\n\n"
        f"Schema hints per field:\n{type_examples_text}\n"
    )
    return prompt


def main():
    parser = argparse.ArgumentParser(description="Generate MCP server, host it, and generate test cases.")
    parser.add_argument("api_input_dir", type=str, 
                        help="Path to the directory containing the API JSON file (e.g., 'examples/open_meteo_api'). The JSON file should have the same name as the directory (e.g., 'open_meteo_api.json').")
    args = parser.parse_args()

    # Construct the full path to the API JSON file
    api_input_dir = Path(args.api_input_dir)
    api_json_file = api_input_dir / f"{api_input_dir.name}.json"
    
    if not api_json_file.exists():
        print(f"Error: API JSON file not found at {api_json_file}")
        sys.exit(1)

    # Define the output directory and ensure it exists
    output_dir = api_input_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Timestamped run directory
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    run_dir = output_dir / timestamp
    run_dir.mkdir(parents=True, exist_ok=True)

    # Define the generated server file path (under output/ root as per hierarchy)
    server_filename = f"{api_input_dir.name}_mcp_server.py"
    generated_server_file = output_dir / server_filename
    all_test_cases_file = run_dir / "all_test_cases.txt"
    positive_test_cases_file = run_dir / "positive.json"
    negative_test_cases_file = run_dir / "negative.json"
    security_test_cases_file = run_dir / "security.json"
    results_all_file = run_dir / "results.json"
    results_positive_file = run_dir / "results_positive.json"
    results_negative_file = run_dir / "results_negative.json"
    results_security_file = run_dir / "results_security.json"

    print(f"Starting orchestration for API: {api_json_file.name}")

    # 1. Generate the MCP server file
    print(f"Generating MCP server to {generated_server_file}...")
    generate_cmd = [
        ".venv/bin/python3", "main.py", "generate",
        str(api_json_file),
        "--output", server_filename
    ]
    subprocess.run(generate_cmd, check=True)
    print("MCP server file generated successfully.")
    if not generated_server_file.exists():
        print(f"[ERROR] Expected generated server file not found: {generated_server_file}")
        try:
            print("[DEBUG] Listing output directory:")
            for p in sorted(output_dir.iterdir()):
                print(f" - {p}")
        except Exception as e:
            print(f"[DEBUG] Could not list output directory: {e}")
        raise FileNotFoundError(str(generated_server_file))

    # 2. Defer running the generated MCP server until after test generation
    print("Deferring MCP server start until after test case generation...")
    server_process = None
    mcp_server_port = None

    # 3. Interact with LLM to get test cases and save outputs
    positive_cases: List[Dict[str, Any]] = []
    negative_cases: List[Dict[str, Any]] = []
    security_cases: List[Dict[str, Any]] = []

    try:
        api_def = get_api_definition(api_json_file)
        endpoints = api_def.get('api', [])
        # Build a mapping of endpoint name -> {original_param: sanitized_param}
        def _sanitize_identifier(name: str) -> str:
            s = _re.sub(r"\W", "_", name)
            if _re.match(r"^\d", s):
                s = f"_{s}"
            if keyword.iskeyword(s):
                s = f"{s}_"
            return s
        endpoint_param_map: Dict[str, Dict[str, str]] = {}
        for ep in endpoints:
            original_to_sanitized: Dict[str, str] = {}
            props = (ep.get('input_schema') or {}).get('properties', {})
            for pname in props.keys():
                original_to_sanitized[pname] = _sanitize_identifier(pname)
            endpoint_param_map[ep.get('name')] = original_to_sanitized
        print(f"Loaded {len(endpoints)} endpoints for LLM interaction.")

        def ensure_min_cases(arr: Optional[List[Dict[str, Any]]], minimum: int = 5) -> List[Dict[str, Any]]:
            arr = arr or []
            if len(arr) >= minimum:
                return arr
            # If fewer than minimum, duplicate from available while marking note
            out = list(arr)
            i = 0
            while len(out) < minimum and arr:
                dup = dict(arr[i % len(arr)])
                dup["description"] = f"[DUPLICATED to reach minimum] {dup.get('description','')}"
                out.append(dup)
                i += 1
            return out

        with open(all_test_cases_file, "w") as f_out:
            f_out.write(f"Test cases for API: {api_def['name']} ({api_def['version']})\n")
            f_out.write(f"Generated on: {time.ctime()}\n\n")

            for endpoint in endpoints:
                prompt = build_prompt_for_endpoint(endpoint)
                f_out.write(f"### Endpoint: {endpoint.get('name')}\n")
                f_out.write(f"Prompt: {prompt}\n")

                llm_response = call_llm(prompt, tools=None)
                content = extract_content_from_response(llm_response) if llm_response else None
                parsed = try_parse_json(content) if content else None

                if not parsed:
                    f_out.write("LLM returned no valid JSON. Skipping.\n\n")
                    continue

                # Persist content to the text file for audit
                f_out.write(f"Response JSON:\n{json.dumps(parsed, indent=2)}\n\n")

                # Collect per category
                for item in ensure_min_cases(parsed.get("positive")):
                    positive_cases.append({
                        "endpoint": endpoint.get("name"),
                        "payload": item.get("payload"),
                        "description": item.get("description")
                    })
                for item in ensure_min_cases(parsed.get("negative")):
                    negative_cases.append({
                        "endpoint": endpoint.get("name"),
                        "payload": item.get("payload"),
                        "description": item.get("description")
                    })
                for item in ensure_min_cases(parsed.get("security")):
                    security_cases.append({
                        "endpoint": endpoint.get("name"),
                        "payload": item.get("payload"),
                        "description": item.get("description")
                    })

        # Write categorized JSON files
        with open(positive_test_cases_file, "w") as pf:
            json.dump({"testcases": positive_cases}, pf, indent=2)
        with open(negative_test_cases_file, "w") as nf:
            json.dump({"testcases": negative_cases}, nf, indent=2)
        with open(security_test_cases_file, "w") as sf:
            json.dump({"testcases": security_cases}, sf, indent=2)

        print(f"All test cases saved to {all_test_cases_file}")
        print(f"Positive cases: {positive_test_cases_file}")
        print(f"Negative cases: {negative_test_cases_file}")
        print(f"Security cases: {security_test_cases_file}")
        print(f"Output directory: {output_dir}")

        # 4. Start the generated MCP server in the background (HTTP) and capture port
        print(f"Starting generated MCP server ({generated_server_file}) in background...")
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        server_process = subprocess.Popen(
            [".venv/bin/python3", "-u", str(generated_server_file)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1, universal_newlines=True, env=env
        )

        # Make stdout/stderr non-blocking
        for stream in (server_process.stdout, server_process.stderr):
            fd = stream.fileno()
            flags = fcntl.fcntl(fd, fcntl.F_GETFL)
            fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)

        # Give the server a moment to start and output its port
        time.sleep(1)

        print("Waiting for MCP server to start and report its port...")
        start_time = time.time()
        MAX_WAIT_TIME = 30 # seconds
        pattern = re.compile(r"Uvicorn running on http://127.0.0.1:(\d+)")
        while time.time() - start_time < MAX_WAIT_TIME:
            ready, _, _ = select.select([server_process.stdout, server_process.stderr], [], [], 0.5)
            for stream in ready:
                try:
                    data = stream.read()
                except Exception:
                    data = ""
                if not data:
                    continue
                for line in data.splitlines():
                    if stream is server_process.stdout:
                        print(f"[MCP Server stdout]: {line}")
                    else:
                        print(f"[MCP Server stderr]: {line}")
                    match = pattern.search(line)
                    if match:
                        mcp_server_port = int(match.group(1))
                        break
            if mcp_server_port is not None:
                break

            if server_process.poll() is not None:
                break

        if mcp_server_port is None:
            try:
                stdout_final = server_process.stdout.read() or ""
                stderr_final = server_process.stderr.read() or ""
                if stdout_final: print(f"[MCP Server Final stdout]: {stdout_final.strip()}")
                if stderr_final: print(f"[MCP Server Final stderr]: {stderr_final.strip()}")
            finally:
                server_process.terminate()
                try:
                    server_process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server_process.kill()
            raise RuntimeError("Could not determine MCP server port within the allocated time.")

        print(f"MCP server running on localhost:{mcp_server_port}")

        # 5. Discover available tools and persist for debugging
        tools_file = run_dir / "tools.json"
        async def fetch_tool_names(client: Client) -> List[str]:
            async with client:
                tools = await client.list_tools()
                return [getattr(t, "name", t) for t in tools]

        http_url = f"http://127.0.0.1:{mcp_server_port}/mcp"
        client = Client(http_url, timeout=120.0)
        print(f"Fetching tools from MCP server at {http_url}...")
        try:
            tool_names = asyncio.run(fetch_tool_names(client))
        except Exception as e:
            print(f"[WARN] Could not fetch tools: {e}")
            tool_names = []
        with open(tools_file, "w") as tf:
            json.dump({"tools": tool_names}, tf, indent=2)
        print(f"Discovered tools: {tool_names}")

        # 6. Execute payloads against the MCP server via HTTP and save results
        def _classify_error(e: Exception) -> Tuple[str, str]:
            msg = str(e)
            if 'validation error' in msg.lower() or 'Unexpected keyword argument' in msg:
                return ('validation', msg)
            if 'Timed out' in msg or 'ReadTimeout' in msg or 'timeout' in msg.lower():
                return ('timeout', msg)
            if 'HTTPError' in msg or '4' in msg or '5' in msg:
                return ('http_error', msg)
            return (type(e).__name__, msg)

        def _sanitize_payload(endpoint_name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
            mapping = endpoint_param_map.get(endpoint_name, {})
            sanitized: Dict[str, Any] = {}
            for k, v in (payload or {}).items():
                sk = mapping.get(k, k)
                sanitized[sk] = v
            return sanitized

        async def execute_cases(cases: List[Dict[str, Any]], client: Client, valid_tools: List[str], timeout_label: str) -> List[Dict[str, Any]]:
            results: List[Dict[str, Any]] = []
            async with client:
                # Optional: await client.ping()
                for item in cases:
                    tool_name = item.get("endpoint")
                    original_payload = item.get("payload") or {}
                    payload = _sanitize_payload(tool_name, original_payload)
                    print(f"[EXEC] ({timeout_label}) Calling tool '{tool_name}' with payload: {json.dumps(payload)[:200]}...")
                    if tool_name not in valid_tools:
                        results.append({
                            "endpoint": tool_name,
                            "payload": original_payload,
                            "payload_sanitized": payload,
                            "success": False,
                            "status_code": None,
                            "data": None,
                            "error": f"Unknown tool: {tool_name}. Available: {valid_tools}"
                        })
                        continue
                    try:
                        t0 = time.monotonic()
                        resp = await client.call_tool(tool_name, payload)
                        latency_ms = int((time.monotonic() - t0) * 1000)
                        # FastMCP Client returns an object; prefer .data if present
                        data = getattr(resp, "data", resp)
                        status_code = None
                        # Try to pull status_code from typical response shape
                        if isinstance(data, dict):
                            status_code = data.get("status_code") or data.get("data", {}).get("status_code")
                        results.append({
                            "endpoint": tool_name,
                            "payload": original_payload,
                            "payload_sanitized": payload,
                            "success": True,
                            "status_code": status_code,
                            "data": data,
                            "error": None,
                            "latency_ms": latency_ms,
                            "category": timeout_label
                        })
                        print(f"[EXEC] ({timeout_label}) Success '{tool_name}' status={status_code} latency={latency_ms}ms")
                    except Exception as e:
                        etype, emsg = _classify_error(e)
                        print(f"[EXEC] ({timeout_label}) Error '{tool_name}': {etype} - {emsg}")
                        results.append({
                            "endpoint": tool_name,
                            "payload": original_payload,
                            "payload_sanitized": payload,
                            "success": False,
                            "status_code": None,
                            "data": None,
                            "error_type": etype,
                            "error": emsg,
                            "category": timeout_label
                        })
            return results

        print(f"Executing positive test cases against MCP server at {http_url}...")
        positive_results = asyncio.run(execute_cases(positive_cases, Client(http_url, timeout=60.0), tool_names, 'positive'))
        print(f"Executing negative test cases against MCP server at {http_url}...")
        negative_results = asyncio.run(execute_cases(negative_cases, Client(http_url, timeout=25.0), tool_names, 'negative'))
        print(f"Executing security test cases against MCP server at {http_url}...")
        security_results = asyncio.run(execute_cases(security_cases, Client(http_url, timeout=45.0), tool_names, 'security'))

        # Persist results
        with open(results_positive_file, "w") as rpf:
            json.dump({"results": positive_results}, rpf, indent=2)
        with open(results_negative_file, "w") as rnf:
            json.dump({"results": negative_results}, rnf, indent=2)
        with open(results_security_file, "w") as rsf:
            json.dump({"results": security_results}, rsf, indent=2)
        with open(results_all_file, "w") as raf:
            json.dump({
                "positive": positive_results,
                "negative": negative_results,
                "security": security_results
            }, raf, indent=2)

        print(f"Results written:")
        print(f"  {results_positive_file}")
        print(f"  {results_negative_file}")
        print(f"  {results_security_file}")
        print(f"  {results_all_file}")

    finally:
        # 7. Gracefully shut down the MCP server
        print("Shutting down MCP server...")
        server_process.terminate()
        # Give more time in case of long-running client disconnects
        server_process.wait(timeout=20)
        if server_process.poll() is None:
            server_process.kill()
            print("MCP server forcibly terminated.")
        else:
            print("MCP server shut down gracefully.")


if __name__ == "__main__":
    main() 