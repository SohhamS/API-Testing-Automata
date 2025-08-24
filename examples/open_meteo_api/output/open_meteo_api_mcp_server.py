#!/usr/bin/env python3
"""
Auto-generated MCP Server for Open-Meteo Weather API

Generated on: 2025-08-25T02:13:09.656539
API Version: 1.0.0
Description: API for current weather data from Open-Meteo.com
Base URL: https://api.open-meteo.com/v1/forecast
"""

import asyncio
import json
import requests
import base64
from typing import Dict, Any, Optional, List
from fastmcp import FastMCP

# API Configuration
API_NAME = "Open-Meteo Weather API"
API_VERSION = "1.0.0"
API_DESCRIPTION = "API for current weather data from Open-Meteo.com"
BASE_URL = "https://api.open-meteo.com/v1/forecast"

# Initialize MCP Server
mcp = FastMCP(f"{API_NAME} MCP Server v{API_VERSION}")
@mcp.tool(name='get_current_weather', description='Get current weather data for a specified geographical coordinate.')
def call_get_current_weather(*, latitude: Optional[float] = None, longitude: Optional[float] = None, current: Optional[str] = None):
    """
    Get current weather data for a specified geographical coordinate.

    Auto-generated tool handler.
    """
    import requests
    import json
    from typing import Optional, Any, Dict, List
    from urllib.parse import urljoin

    try:
        query_params = {}
        path_params = {}
        body_data = {}
        if latitude is not None:
            query_params['latitude'] = latitude
        if longitude is not None:
            query_params['longitude'] = longitude
        if current is not None:
            query_params['current'] = current
        headers = {}
        base_url = 'https://api.open-meteo.com/v1/forecast/'
        endpoint_path = '/'
        url = base_url.rstrip('/') + endpoint_path
        for _n, _v in path_params.items():
            url = url.replace('{' + _n + '}', str(_v))
        method = 'GET'
        response = requests.request(
            method=method,
            url=url,
            params=query_params,
            headers=headers,
            timeout=30
        )
        response.raise_for_status()
        try:
            result_data = response.json()
        except ValueError:
            result_data = {
                'content': response.text,
                'status_code': response.status_code
            }
        result = {
            'success': True,
            'status_code': response.status_code,
            'data': result_data,
            'endpoint': 'get_current_weather',
            'method': 'GET'
        }

        return result

    except requests.RequestException as e:
        return {
            'error': f'API request failed: {str(e)}',
            'success': False
        }
    except Exception as e:
        return {
            'error': f'Tool execution failed: {str(e)}',
            'success': False
        }

if __name__ == "__main__":
    import socket
    import uvicorn
    _sock = socket.socket()
    _sock.bind(('127.0.0.1', 0))
    _port = _sock.getsockname()[1]
    _sock.close()
    print(f'Uvicorn running on http://127.0.0.1:{_port}')
    uvicorn.run(mcp.http_app, host='127.0.0.1', port=_port)