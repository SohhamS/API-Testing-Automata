#!/usr/bin/env python3
"""
Auto-generated MCP Server for iRail API

Generated on: 2025-08-25T02:16:32.722370
API Version: 1.0.0
Description: API for Belgian railway data: stations, liveboards and connections
Base URL: https://api.irail.be
"""

import asyncio
import json
import requests
import base64
from typing import Dict, Any, Optional, List
from fastmcp import FastMCP

# API Configuration
API_NAME = "iRail API"
API_VERSION = "1.0.0"
API_DESCRIPTION = "API for Belgian railway data: stations, liveboards and connections"
BASE_URL = "https://api.irail.be"

# Initialize MCP Server
mcp = FastMCP(f"{API_NAME} MCP Server v{API_VERSION}")
@mcp.tool(name='get_stations', description='Retrieve all stations.')
def call_get_stations(*, format: Optional[str] = None, lang: Optional[str] = None):
    """
    Retrieve all stations.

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
        if format is not None:
            query_params['format'] = format
        if lang is not None:
            query_params['lang'] = lang
        headers = {}
        base_url = 'https://api.irail.be/'
        endpoint_path = '/stations/'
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
            'endpoint': 'get_stations',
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
@mcp.tool(name='get_liveboard', description='Retrieve a liveboard for a station (arrivals or departures).')
def call_get_liveboard(*, station: Optional[str] = None, id: Optional[str] = None, date: Optional[str] = None, time: Optional[str] = None, arrdep: Optional[str] = None, lang: Optional[str] = None, format: Optional[str] = None, alerts: Optional[bool] = None):
    """
    Retrieve a liveboard for a station (arrivals or departures).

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
        if station is not None:
            query_params['station'] = station
        if id is not None:
            query_params['id'] = id
        if date is not None:
            query_params['date'] = date
        if time is not None:
            query_params['time'] = time
        if arrdep is not None:
            query_params['arrdep'] = arrdep
        if lang is not None:
            query_params['lang'] = lang
        if format is not None:
            query_params['format'] = format
        if alerts is not None:
            query_params['alerts'] = alerts
        headers = {}
        base_url = 'https://api.irail.be/'
        endpoint_path = '/liveboard/'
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
            'endpoint': 'get_liveboard',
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
@mcp.tool(name='get_connections', description='Retrieve routes between two stations, including realtime delays.')
def call_get_connections(*, from_: Optional[str] = None, to: Optional[str] = None, date: Optional[str] = None, time: Optional[str] = None, timesel: Optional[str] = None, lang: Optional[str] = None, format: Optional[str] = None, typeOfTransport: Optional[str] = None, alerts: Optional[bool] = None, results: Optional[int] = None):
    """
    Retrieve routes between two stations, including realtime delays.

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
        if from_ is not None:
            query_params['from'] = from_
        if to is not None:
            query_params['to'] = to
        if date is not None:
            query_params['date'] = date
        if time is not None:
            query_params['time'] = time
        if timesel is not None:
            query_params['timesel'] = timesel
        if lang is not None:
            query_params['lang'] = lang
        if format is not None:
            query_params['format'] = format
        if typeOfTransport is not None:
            query_params['typeOfTransport'] = typeOfTransport
        if alerts is not None:
            query_params['alerts'] = alerts
        if results is not None:
            query_params['results'] = results
        headers = {}
        base_url = 'https://api.irail.be/'
        endpoint_path = '/connections/'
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
            'endpoint': 'get_connections',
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