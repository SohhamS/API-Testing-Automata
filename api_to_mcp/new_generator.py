"""
MCP Generator Module (New Version)

This module takes parsed API definitions and generates Model Context Protocol (MCP) servers.
It creates tools, resources, and complete server implementations.
"""

import json
import requests
from typing import Dict, Any, List, Optional, Callable
from pathlib import Path
from datetime import datetime
import asyncio
import base64
from urllib.parse import urljoin
import keyword
import re
import traceback

from fastmcp import FastMCP
from .models import APIDefinition, APIEndpoint, MCPToolDefinition, AuthConfig, AuthType, HTTPMethod


class MCPGenerator:
    """
    Generator for MCP servers from API definitions.
    
    This class handles the complete process of converting API specifications 
    into functional MCP servers with tools, resources, and proper error handling.
    """

    _DEFAULT_BASE_URL = "https://api.open-meteo.com/v1/forecast"

    def __init__(self, api_definition: APIDefinition, base_url: Optional[str] = None):
        """
        Initialize the MCP generator.
        
        Args:
            api_definition: Parsed API definition containing all endpoint information
        """
        self.api_definition = api_definition
        self.mcp_server = None
        self.generated_tools = []
        self.base_url = base_url if base_url else self._DEFAULT_BASE_URL # Store the base_url
        
    def generate_server(self, server_name: Optional[str] = None) -> FastMCP:
        """
        Generate a complete MCP server with all tools and resources.
        
        Args:
            server_name: Name for the MCP server
            
        Returns:
            FastMCP: Configured MCP server ready to run
        """
        server_name = server_name or f"{self.api_definition.name} MCP Server"
        self.mcp_server = FastMCP(server_name)
        
        # Generate tools for each API endpoint
        for endpoint in self.api_definition.api:
            tool_def = self._generate_tool_definition(endpoint)
            self._register_tool(tool_def)
        
        # Add helper tools
        self._add_helper_tools()
        
        # Add resources
        self._add_resources()
        
        return self.mcp_server
    
    def _generate_tool_definition(self, endpoint: APIEndpoint) -> MCPToolDefinition:
        """
        Generate an MCP tool definition for a single API endpoint.
        
        This is the core function that converts API endpoints into MCP tools.
        It handles:
        1. Parameter mapping from API schema to MCP tool schema
        2. Authentication handling
        3. Request/response transformation
        4. Error handling
        
        Args:
            endpoint: API endpoint definition
            
        Returns:
            MCPToolDefinition: Complete tool definition
        """
        # Convert API input schema to MCP tool input schema
        mcp_input_schema = self._convert_to_mcp_schema(endpoint.input_schema)
        
        # Generate the tool handler code
        handler_code = self._generate_tool_handler(endpoint)

        # Construct full URL for validation by fastmcp and for consistency
        full_endpoint_url = urljoin(self.base_url, endpoint.endpoint.lstrip('/'))

        # Create a modified endpoint config with the full URL for MCPToolDefinition
        # We use .model_copy() to avoid modifying the original endpoint object
        modified_endpoint_config = endpoint.model_copy(update={
            "endpoint": full_endpoint_url,
            # If there was a base_url in the original APIDefinition that was stripped,
            # you might want to re-add it here if fastmcp tools need it. 
            # For now, we rely on the hardcoded BASE_URL in the generated handler code
        })

        return MCPToolDefinition(
            name=endpoint.name,\
            description=endpoint.description,\
            input_schema=mcp_input_schema,\
            handler_code=handler_code,\
            endpoint_config=modified_endpoint_config  # Pass the modified endpoint here
        )
    
    def _convert_to_mcp_schema(self, api_schema: Dict[str, Any]) -> Dict[str, Any]:
        """
        Convert API parameter schema to MCP tool input schema.
        
        MCP tools use JSON Schema format with some specific requirements:
        - All parameters are optional by default unless in 'required' array
        - Descriptions are important for LLM understanding
        - Type information must be accurate
        
        Args:
            api_schema: Original API parameter schema
            
        Returns:
            Dict: MCP-compatible input schema
        """
        if not api_schema:
            return {
                "type": "object",
                "properties": {},
                "required": []
            }
        
        # Ensure we have a proper object schema
        mcp_schema = {
            "type": "object",
            "properties": api_schema.get("properties", {}),
            "required": api_schema.get("required", [])
        }
        
        # Add descriptions to properties if missing
        for prop_name, prop_schema in mcp_schema["properties"].items():
            if "description" not in prop_schema:
                prop_schema["description"] = f"Parameter: {prop_name}"
        
        return mcp_schema
    
    def _generate_tool_handler(self, endpoint: APIEndpoint) -> str:
        """
        Generate the actual Python function code that will handle the tool execution.
        The generated function uses explicit keyword-only parameters (no **kwargs)
        to comply with FastMCP's requirements and uses consistent indentation.
        """
        func_name = f"call_{endpoint.name}"

        # Build parameter list from schema
        schema_props = endpoint.input_schema.get("properties", {}) if endpoint.input_schema else {}
        param_defs: List[str] = []
        for prop_name, prop_schema in schema_props.items():
            py_type = self._map_json_schema_type_to_python(prop_schema.get("type", "Any"))
            sanitized = self._sanitize_identifier(prop_name)
            param_defs.append(f"{sanitized}: Optional[{py_type}] = None")

        # Auth parameters if needed
        if endpoint.auth_required and self.api_definition.auth:
            auth_type = self.api_definition.auth.type
            if auth_type == AuthType.API_KEY:
                param_defs.append("api_key: Optional[str] = None")
            elif auth_type == AuthType.BEARER:
                param_defs.append("bearer_token: Optional[str] = None")
            elif auth_type == AuthType.BASIC:
                param_defs.append("username: Optional[str] = None")
                param_defs.append("password: Optional[str] = None")

        signature = f"*, {', '.join(param_defs)}" if param_defs else ""

        # Lines for function body
        lines: List[str] = []
        header = [
            f"def {func_name}({signature}):",
            "    \"\"\"",
            f"    {endpoint.description}",
            "",
            "    Auto-generated tool handler.",
            "    \"\"\"",
            "    import requests",
            "    import json",
            "    from typing import Optional, Any, Dict, List",
            "    from urllib.parse import urljoin",
        ]
        lines.extend(header)

        # Base64 import only if BASIC auth
        needs_base64 = endpoint.auth_required and self.api_definition.auth and self.api_definition.auth.type == AuthType.BASIC
        if needs_base64:
            lines.append("    import base64")

        # Try block
        lines.append("")
        lines.append("    try:")

        # Parameter extraction (map sanitized variables back to original names for request)
        lines.append("        query_params = {}")
        lines.append("        path_params = {}")
        lines.append("        body_data = {}")
        for prop_name, prop_schema in schema_props.items():
            sanitized = self._sanitize_identifier(prop_name)
            lines.append(f"        if {sanitized} is not None:")
            if "{" + prop_name + "}" in endpoint.endpoint:
                lines.append(f"            path_params['{prop_name}'] = str({sanitized})")
            elif endpoint.method in [HTTPMethod.GET, HTTPMethod.DELETE]:
                lines.append(f"            query_params['{prop_name}'] = {sanitized}")
            else:
                lines.append(f"            body_data['{prop_name}'] = {sanitized}")

        # Auth handling
        lines.append("        headers = {}")
        if endpoint.auth_required and self.api_definition.auth:
            auth = self.api_definition.auth
            if auth.type == AuthType.API_KEY and auth.api_key_header:
                lines.append("        api_key = api_key or 'YOUR_API_KEY_HERE'")
                lines.append(f"        headers['{auth.api_key_header}'] = api_key")
            elif auth.type == AuthType.BEARER:
                token_default = auth.bearer_token or 'YOUR_BEARER_TOKEN'
                lines.append(f"        token = bearer_token or '{token_default}'")
                lines.append("        headers['Authorization'] = f'Bearer {token}'")
            elif auth.type == AuthType.BASIC:
                user_default = auth.username or 'username'
                pass_default = auth.password or 'password'
                lines.append(f"        username = username or '{user_default}'")
                lines.append(f"        password = password or '{pass_default}'")
                lines.append("        credentials = base64.b64encode(f'{username}:{password}'.encode()).decode()")
                lines.append("        headers['Authorization'] = f'Basic {credentials}'")

        # Request construction
        base_url = self.base_url
        if base_url and not base_url.endswith('/'):
            base_url = base_url + '/'
        lines.append(f"        base_url = '{base_url}'")
        lines.append(f"        endpoint_path = '{endpoint.endpoint}'")
        lines.append("        url = base_url.rstrip('/') + endpoint_path")
        lines.append("        for _n, _v in path_params.items():")
        lines.append("            url = url.replace('{' + _n + '}', str(_v))")
        lines.append(f"        method = '{endpoint.method.value}'")

        if endpoint.method in [HTTPMethod.GET, HTTPMethod.DELETE]:
            lines.extend([
                "        response = requests.request(",
                "            method=method,",
                "            url=url,",
                "            params=query_params,",
                "            headers=headers,",
                "            timeout=30",
                "        )",
            ])
        else:
            lines.extend([
                "        headers['Content-Type'] = 'application/json'",
                "        response = requests.request(",
                "            method=method,",
                "            url=url,",
                "            params=query_params,",
                "            json=body_data if body_data else None,",
                "            headers=headers,",
                "            timeout=30",
                "        )",
            ])

        # Response handling
        lines.extend([
            "        response.raise_for_status()",
            "        try:",
            "            result_data = response.json()",
            "        except ValueError:",
            "            result_data = {",
            "                'content': response.text,",
            "                'status_code': response.status_code",
            "            }",
            "        result = {",
            "            'success': True,",
            "            'status_code': response.status_code,",
            "            'data': result_data,",
            f"            'endpoint': '{endpoint.name}',",
            f"            'method': '{endpoint.method.value}'",
            "        }",
            "",
            "        return result",
        ])

        # Except blocks
        lines.extend([
            "",
            "    except requests.RequestException as e:",
            "        return {",
            "            'error': f'API request failed: {str(e)}',",
            "            'success': False",
            "        }",
            "    except Exception as e:",
            "        return {",
            "            'error': f'Tool execution failed: {str(e)}',",
            "            'success': False",
            "        }",
        ])

        handler_code = "\n".join(lines)
        return handler_code
    
    def _map_json_schema_type_to_python(self, json_type: str) -> str:
        """Maps JSON schema types to Python types for type hinting."""
        if json_type == "string": return "str"
        if json_type == "integer": return "int"
        if json_type == "number": return "float"
        if json_type == "boolean": return "bool"
        if json_type == "array": return "List[Any]"
        if json_type == "object": return "Dict[str, Any]"
        return "Any"

    def _indent_block(self, code: str, level: int) -> str:
        """Helper to indent a multi-line string block."""
        indent = " " * level
        return "\n".join([indent + line for line in code.splitlines()])

    def _indent_block_rel(self, code: str, level: int) -> str:
        """Indent all lines except the first by the given spaces. Useful when the placeholder already sits after indentation in the template."""
        lines = code.splitlines()
        if not lines:
            return ""
        indent = " " * level
        out = [lines[0]]
        out.extend([indent + l for l in lines[1:]])
        return "\n".join(out)

    def _generate_parameter_handling_code(self, endpoint: APIEndpoint, original_to_sanitized: Dict[str, str]) -> str:
        """Generate code for handling and validating input parameters."""
        if not endpoint.input_schema.get("properties") and not (endpoint.auth_required and self.api_definition.auth):
            return "# No parameters required"
        
        code_lines = [
            "# Extract parameters",
            "query_params = {}",
            "path_params = {}",
            "body_data = {}"
        ]
        
        # Handle input schema parameters
        for param_name, param_schema in endpoint.input_schema.get("properties", {}).items():
            is_required = param_name in endpoint.input_schema.get("required", [])
            var_name = original_to_sanitized.get(param_name, param_name)
            
            # Determine parameter location (path, query, or body)
            code_lines.append(f"if {var_name} is not None:")
            if "{" + param_name + "}" in endpoint.endpoint:
                code_lines.append(f"    path_params['{param_name}'] = str({var_name})")
            elif endpoint.method in [HTTPMethod.GET, HTTPMethod.DELETE]:
                code_lines.append(f"    query_params['{param_name}'] = {var_name}")
            else:
                code_lines.append(f"    body_data['{param_name}'] = {var_name}")
        
        return "\n".join(code_lines)

    def _sanitize_identifier(self, name: str) -> str:
        """Sanitize a string to a valid Python identifier, avoiding keywords.
        Keeps alphanumerics and underscores; prefixes underscore if starting with a digit; appends underscore if keyword.
        """
        # Replace invalid characters with underscores
        sanitized = re.sub(r"\W", "_", name)
        # If starts with digit, prefix underscore
        if re.match(r"^\d", sanitized):
            sanitized = f"_{sanitized}"
        # Avoid Python keywords
        if keyword.iskeyword(sanitized):
            sanitized = f"{sanitized}_"
        return sanitized
    
    def _generate_auth_code(self, endpoint: APIEndpoint, include_base64_import: bool = False) -> str:
        """Generate authentication handling code."""
        requires_base64_import = False
        if not endpoint.auth_required or not self.api_definition.auth:
            return "headers = {}", requires_base64_import
        
        auth = self.api_definition.auth
        code_lines = ["headers = {}"]
        
        if auth.type == AuthType.API_KEY:
            code_lines.extend([
                f"# API Key authentication",
                f"api_key = api_key or 'YOUR_API_KEY_HERE'",
                f"headers['{auth.api_key_header}'] = api_key"
            ])
        elif auth.type == AuthType.BEARER:
            code_lines.extend([
                f"# Bearer token authentication",
                f"token = bearer_token or '{auth.bearer_token or 'YOUR_BEARER_TOKEN'}'",
                f"headers['Authorization'] = f'Bearer {{token}}'"
            ])
        elif auth.type == AuthType.BASIC:
            requires_base64_import = True
            code_lines.extend([
                f"# Basic authentication",
                f"username = username or '{auth.username or 'username'}'",
                f"password = password or '{auth.password or 'password'}'",
                f"credentials = base64.b64encode(f'{{username}}:{{password}}'.encode()).decode()",
                f"headers['Authorization'] = f'Basic {{credentials}}'"
            ])
        
        return "\n".join(code_lines), requires_base64_import
    
    def _generate_request_code(self, endpoint: APIEndpoint) -> str:
        """Generate HTTP request code."""
        base_url = self.base_url # Use the stored base_url
        
        # Ensure base_url ends with a slash for consistent urljoin behavior
        if base_url and not base_url.endswith('/'):
            base_url += '/'
        
        code_lines = [
            f"# Construct URL",
            f"base_url = '{base_url}'",
            f"endpoint_path = '{endpoint.endpoint}'",
            f"",
            f"# Replace path parameters",
            f"url = base_url.rstrip('/') + endpoint_path", # Direct concatenation of base_url and endpoint_path
            f"for param_name, param_value in path_params.items():",
            f"    url = url.replace('{{' + param_name + '}}', str(param_value))",
            f"",
            f"# Make HTTP request",
            f"method = '{endpoint.method.value}'",
        ]
        
        if endpoint.method in [HTTPMethod.GET, HTTPMethod.DELETE]:
            code_lines.extend([
                f"response = requests.request(",
                f"    method=method,",
                f"    url=url,",
                f"    params=query_params,",
                f"    headers=headers,",
                f"    timeout=30",
                f")"
            ])
        else:
            code_lines.extend([
                f"# Set content type for body requests",
                f"headers['Content-Type'] = 'application/json'",
                f"",
                f"response = requests.request(",
                f"    method=method,",
                f"    url=url,",
                f"    params=query_params,",
                f"    json=body_data if body_data else None,",
                f"    headers=headers,",
                f"    timeout=30",
                f")"
            ])
        
        return "\n".join(code_lines)
    
    def _generate_response_handling_code(self, endpoint: APIEndpoint) -> str:
        """Generate response processing code."""
        code_lines = [
            "# Check response status",
            "response.raise_for_status()",
            "",
            "# Process response",
            "try:",
            "    result_data = response.json()",
            "except ValueError:",
            "    # Handle non-JSON responses",
            "    result_data = {",
            "        'content': response.text,",
            "        'status_code': response.status_code",
            "    }",
            "",
            "# Structure the result for the LLM",
            "result = {",
            "    'success': True,",
            "    'status_code': response.status_code,",
            "    'data': result_data,",
            f"    'endpoint': '{endpoint.name}',",
            f"    'method': '{endpoint.method.value}'",
            "}"
        ]
        
        return "\n".join(code_lines)
    
    def _register_tool(self, tool_def: MCPToolDefinition):
        """
        Register a generated tool with the MCP server.
        """
        if not self.mcp_server:
            raise ValueError("MCP server not initialized")
        
        # Execute the handler code to create the functionc
        exec_globals = {
            'requests': requests,
            'json': json,
            'urljoin': urljoin,
            'Optional': Optional, # Explicitly import Optional
            'Any': Any,           # Explicitly import Any
            'Dict': Dict,         # Explicitly import Dict
            'List': List,         # Explicitly import List
            'base64': base64      # Explicitly import base64 if needed by the handler code
        }
        try:
            exec(tool_def.handler_code, exec_globals)
        except Exception:
            print(f"\n[Generator] Failed to compile generated handler for tool '{tool_def.name}'. Full traceback:")
            traceback.print_exc()
            print("\n[Generator] Generated handler code:\n" + "-"*80)
            print(tool_def.handler_code)
            print("-"*80)
            raise
        
        # Get the generated function
        func_name = f"call_{tool_def.name}"
        try:
            handler_func = exec_globals[func_name]
        except KeyError:
            print(f"\n[Generator] Generated function '{func_name}' not found in exec globals. This usually indicates a syntax error earlier.")
            print("\n[Generator] Generated handler code:\n" + "-"*80)
            print(tool_def.handler_code)
            print("-"*80)
            raise
        
        # Register with MCP server using the @tool decorator approach
        try:
            self.mcp_server.tool(
                name=tool_def.name,
                description=tool_def.description
            )(handler_func)
        except Exception:
            print(f"\n[Generator] Failed to register tool '{tool_def.name}'. Full traceback:")
            traceback.print_exc()
            raise
        
        self.generated_tools.append(tool_def)
    
    def _add_helper_tools(self):
        """
        Add utility tools for API management.
        """
        
        @self.mcp_server.tool(
            name="list_available_endpoints",
            description="List all available API endpoints and their descriptions"
        )
        async def list_endpoints():
            """List all available API endpoints."""
            endpoints_info = []
            for endpoint in self.api_definition.api:
                endpoints_info.append({
                    "name": endpoint.name,
                    "method": endpoint.method.value,
                    "endpoint": endpoint.endpoint,
                    "description": endpoint.description,
                    "auth_required": endpoint.auth_required
                })
            
            return {
                "api_name": self.api_definition.name,
                "version": self.api_definition.version,
                "description": self.api_definition.description,
                "base_url": self.base_url, # Use the stored base_url
                "endpoints": endpoints_info,
                "total_endpoints": len(endpoints_info)
            }
        
        @self.mcp_server.tool(
            name="get_endpoint_schema",
            description="Get detailed schema information for a specific endpoint"
        )
        async def get_endpoint_schema(endpoint_name: str):
            """Get schema information for an endpoint."""
            for endpoint in self.api_definition.api:
                if endpoint.name == endpoint_name:
                    return {
                        "name": endpoint.name,
                        "method": endpoint.method.value,
                        "endpoint": endpoint.endpoint,
                        "description": endpoint.description,
                        "input_schema": endpoint.input_schema,
                        "output_schema": endpoint.output_schema,
                        "auth_required": endpoint.auth_required,
                        "headers": endpoint.headers
                    }
            
            return {"error": f"Endpoint '{endpoint_name}' not found"}
    
    def _add_resources(self):
        """
        Add MCP resources for API documentation.
        """
        
        @self.mcp_server.resource(
            name="api_documentation",
            uri=f"{self.base_url.rstrip('/')}/mcp_resource/api_documentation",
            description="Complete API documentation and endpoint information"
        )
        async def api_docs():
            """Provide complete API documentation."""
            doc_content = self._generate_api_documentation()
            return doc_content
    
    def _generate_api_documentation(self) -> str:
        """
        Generate comprehensive API documentation.
        """
        doc_lines = [
            f"# {self.api_definition.name} API Documentation",
            f"",
            f"**Version:** {self.api_definition.version}",
            f"**Description:** {self.api_definition.description}",
            f"**Base URL:** {self.base_url}", # Use the stored base_url
            f"",
            f"## Authentication",
        ]
        
        if self.api_definition.auth:
            auth = self.api_definition.auth
            doc_lines.extend([
                f"**Type:** {auth.type.value}",
                f"**Details:** {self._get_auth_description(auth)}",
            ])
        else:
            doc_lines.append("No authentication required")
        
        doc_lines.extend([
            f"",
            f"## Available Endpoints ({len(self.api_definition.api)} total)",
            f""
        ])
        
        for i, endpoint in enumerate(self.api_definition.api, 1):
            doc_lines.extend([
                f"### {i}. {endpoint.name}",
                f"",
                f"**Method:** {endpoint.method.value}",
                f"**Endpoint:** `{endpoint.endpoint}`",
                f"**Description:** {endpoint.description}",
                f"**Auth Required:** {'Yes' if endpoint.auth_required else 'No'}",
                f"",
                f"**Input Parameters:**",
                f"```json",
                json.dumps(endpoint.input_schema, indent=2),
                f"```",
                f"",
                f"**Output Schema:**",
                f"```json",
                json.dumps(endpoint.output_schema, indent=2),
                f"```",
                f"",
                f"---",
                f""
            ])
        
        return "\n".join(doc_lines)
    
    def _get_auth_description(self, auth: AuthConfig) -> str:
        """Get human-readable authentication description."""
        if auth.type == AuthType.API_KEY:
            return f"API Key in header '{auth.api_key_header}'"
        elif auth.type == AuthType.BEARER:
            return "Bearer token in Authorization header"
        elif auth.type == AuthType.BASIC:
            return "Basic authentication with username/password"
        elif auth.type == AuthType.OAUTH2:
            return "OAuth 2.0 authentication"
        else:
            return "No authentication"
    
    def export_server_code(self, output_path: Path) -> None:
        """
        Export the complete MCP server as standalone Python code.
        
        This generates a complete, runnable Python file that can be 
        deployed independently.
        
        Args:
            output_path: Path where to save the generated server code
        """
        if not self.mcp_server:
            raise ValueError("MCP server not generated yet. Call generate_server() first.")
        
        # Generate complete server code
        server_code = self._generate_complete_server_code()
        
        # Write to file
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(server_code)
    
    def _generate_complete_server_code(self) -> str:
        """
        Generate complete standalone server code.
        """
        imports = [
            "#!/usr/bin/env python3",
            '\"\"\"',
            f"Auto-generated MCP Server for {self.api_definition.name}",
            f"",
            f"Generated on: {datetime.now().isoformat()}",
            f"API Version: {self.api_definition.version}",
            f"Description: {self.api_definition.description}",
            f"Base URL: {self.base_url}", # Use the stored base_url
            '\"\"\"',
            "",
            "import asyncio",
            "import json",
            "import requests",
            "import base64",
            "from typing import Dict, Any, Optional, List", # Added List here as well for consistency
            "from fastmcp import FastMCP",
            "",
            f'# API Configuration',
            f'API_NAME = "{self.api_definition.name}"',
            f'API_VERSION = "{self.api_definition.version}"',
            f'API_DESCRIPTION = "{self.api_definition.description}"',
            f'BASE_URL = "{self.base_url}"',
            "",
            "# Initialize MCP Server",
            "mcp = FastMCP(f\"{API_NAME} MCP Server v{API_VERSION}\")",
            ]

        # Add all tool handlers
        tool_codes = []
        for tool_def in self.generated_tools:
            # Insert decorator regardless of async/sync definition
            code = tool_def.handler_code
            decorator = f"@mcp.tool(name='{tool_def.name}', description='{tool_def.description}')\n"
            if "async def call_" in code:
                clean_handler = code.replace("async def call_", decorator + "async def call_")
            elif "def call_" in code:
                clean_handler = code.replace("def call_", decorator + "def call_")
            else:
                clean_handler = code  # fallback (shouldn't happen)
            tool_codes.append(clean_handler)
        
        # Add main execution
        main_code = [
            "",
            'if __name__ == "__main__":',
            "    import socket",
            "    import uvicorn",
            "    _sock = socket.socket()",
            "    _sock.bind(('127.0.0.1', 0))",
            "    _port = _sock.getsockname()[1]",
            "    _sock.close()",
            "    print(f'Uvicorn running on http://127.0.0.1:{_port}')",
            "    uvicorn.run(mcp.http_app, host='127.0.0.1', port=_port)",
        ]
        
        return "\n".join(imports + tool_codes + main_code)
    
    def get_summary(self) -> Dict[str, Any]:
        """Get a summary of the generated MCP server."""
        return {
            "api_name": self.api_definition.name,
            "api_version": self.api_definition.version,
            "base_url": self.base_url, # Use the stored base_url
            "total_endpoints": len(self.api_definition.api),
            "auth_required": bool(self.api_definition.auth),
            "auth_type": self.api_definition.auth.type.value if self.api_definition.auth else "none",
            "generated_tools": len(self.generated_tools),
            "endpoints": [
                {
                    "name": ep.name,
                    "method": ep.method.value,
                    "path": ep.endpoint,
                    "description": ep.description
                }
                for ep in self.api_definition.api
            ]
        } 