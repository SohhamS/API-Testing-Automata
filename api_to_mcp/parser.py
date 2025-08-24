"""
Input parsing module for API specifications.

This module can parse:
1. OpenAPI/Swagger JSON files
2. Custom JSON format with API definitions
"""

import json
import yaml
import requests
from typing import Dict, Any, List, Union, Optional
from pathlib import Path
from urllib.parse import urlparse

from .models import (
    APIDefinition, 
    APIEndpoint, 
    OpenAPISpec, 
    HTTPMethod, 
    AuthConfig, 
    AuthType
)


class APIParser:
    """Parser for various API specification formats."""
    
    def __init__(self):
        self.supported_openapi_versions = ["2.0", "3.0.0", "3.0.1", "3.0.2", "3.0.3", "3.1.0"]
    
    def parse(self, input_data: Union[str, Dict, Path]) -> APIDefinition:
        """
        Parse API specification from various input formats.
        
        Args:
            input_data: Can be:
                - Path to OpenAPI/Swagger file
                - URL to OpenAPI/Swagger specification
                - Dictionary with custom JSON format
                - JSON string with custom format
        
        Returns:
            APIDefinition: Parsed API definition
        """
        if isinstance(input_data, (str, Path)):
            return self._parse_from_file_or_url(input_data)
        elif isinstance(input_data, dict):
            return self._parse_from_dict(input_data)
        else:
            raise ValueError(f"Unsupported input type: {type(input_data)}")
    
    def _parse_from_file_or_url(self, source: Union[str, Path]) -> APIDefinition:
        """Parse from file path or URL."""
        if isinstance(source, Path) or (isinstance(source, str) and not source.startswith(('http://', 'https://'))):
            # File path
            return self._parse_from_file(Path(source))
        else:
            # URL
            return self._parse_from_url(source)
    
    def _parse_from_file(self, file_path: Path) -> APIDefinition:
        """Parse from local file."""
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        
        with open(file_path, 'r', encoding='utf-8') as f:
            if file_path.suffix.lower() in ['.yaml', '.yml']:
                data = yaml.safe_load(f)
            else:
                data = json.load(f)
        
        return self._parse_from_dict(data)
    
    def _parse_from_url(self, url: str) -> APIDefinition:
        """Parse from URL."""
        try:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            
            content_type = response.headers.get('content-type', '').lower()
            if 'yaml' in content_type or url.endswith(('.yaml', '.yml')):
                data = yaml.safe_load(response.text)
            else:
                data = response.json()
            
            return self._parse_from_dict(data)
        except requests.RequestException as e:
            raise ValueError(f"Failed to fetch from URL {url}: {e}")
    
    def _parse_from_dict(self, data: Dict[str, Any]) -> APIDefinition:
        """Parse from dictionary data."""
        # Check if it's custom format
        if 'api' in data and isinstance(data['api'], list):
            return self._parse_custom_format(data)
        
        # Check if it's OpenAPI/Swagger
        if any(key in data for key in ['openapi', 'swagger', 'paths']):
            return self._parse_openapi_format(data)
        
        raise ValueError("Unknown format: expected either custom format with 'api' key or OpenAPI format")
    
    def _parse_custom_format(self, data: Dict[str, Any]) -> APIDefinition:
        """Parse custom JSON format."""
        try:
            # Validate the custom format
            if 'api' not in data:
                raise ValueError("Missing 'api' key in custom format")
            
            endpoints = []
            for endpoint_data in data['api']:
                # Convert endpoint data to APIEndpoint model
                endpoint = APIEndpoint(
                    name=endpoint_data.get('name', ''),
                    endpoint=endpoint_data.get('endpoint', ''),
                    method=HTTPMethod(endpoint_data.get('method', 'GET').upper()),
                    description=endpoint_data.get('description', ''),
                    input_schema=endpoint_data.get('input_schema', {}),
                    output_schema=endpoint_data.get('output_schema', {}),
                    auth_required=endpoint_data.get('auth_required', False),
                    headers=endpoint_data.get('headers', {})
                )
                endpoints.append(endpoint)
            
            # Extract additional metadata
            auth_config = None
            if 'auth' in data:
                auth_data = data['auth']
                auth_config = AuthConfig(
                    type=AuthType(auth_data.get('type', 'none')),
                    api_key_header=auth_data.get('api_key_header'),
                    bearer_token=auth_data.get('bearer_token'),
                    username=auth_data.get('username'),
                    password=auth_data.get('password')
                )
            
            return APIDefinition(
                api=endpoints,
                auth=auth_config,
                name=data.get('name', 'Custom API'),
                version=data.get('version', '1.0.0'),
                description=data.get('description', 'API parsed from custom format'),
                base_url=data.get('base_url')
            )
        
        except Exception as e:
            raise ValueError(f"Failed to parse custom format: {e}")
    
    def _parse_openapi_format(self, data: Dict[str, Any]) -> APIDefinition:
        """Parse OpenAPI/Swagger format."""
        try:
            spec = OpenAPISpec(**data)
            
            # Extract basic info
            info = spec.info or {}
            name = info.get('title', 'OpenAPI Generated')
            version = info.get('version', '1.0.0')
            description = info.get('description', 'API generated from OpenAPI specification')
            
            # Extract base URL
            # base_url is removed from APIDefinition, so no need to extract here
            base_url = None
            if spec.servers:
                base_url = spec.servers[0].get('url', '')
                # if base_url and not base_url.endswith('/'):
                #     base_url += '/'

            # Extract authentication
            auth_config = self._extract_auth_from_openapi(spec)

            # Parse endpoints
            endpoints = self._parse_openapi_paths(spec.paths, spec.components)

            return APIDefinition(
                api=endpoints,
                auth=auth_config,
                name=name,
                version=version,
                description=description,
                base_url=base_url
            )
        
        except Exception as e:
            raise ValueError(f"Failed to parse OpenAPI format: {e}")
    
    def _parse_openapi_paths(self, paths: Dict[str, Any], components: Optional[Dict[str, Any]] = None) -> List[APIEndpoint]:
        """Parse OpenAPI paths into APIEndpoint objects."""
        endpoints = []
        
        for path, path_data in paths.items():
            for method, operation in path_data.items():
                if method.upper() not in [m.value for m in HTTPMethod]:
                    continue
                
                # Generate endpoint name
                operation_id = operation.get('operationId', f"{method}_{path.replace('/', '_').replace('{', '').replace('}', '')}")
                name = operation_id or f"{method}_{path}"
                
                # Extract description
                description = operation.get('summary', operation.get('description', f"{method.upper()} {path}"))
                
                # Extract input schema (parameters + request body)
                input_schema = self._extract_input_schema(operation, components)
                
                # Extract output schema (responses)
                output_schema = self._extract_output_schema(operation, components)
                
                endpoint = APIEndpoint(
                    name=name,
                    endpoint=path,
                    method=HTTPMethod(method.upper()),
                    description=description,
                    input_schema=input_schema,
                    output_schema=output_schema,
                    auth_required=bool(operation.get('security'))
                )
                
                endpoints.append(endpoint)
        
        return endpoints
    
    def _extract_input_schema(self, operation: Dict[str, Any], components: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Extract input schema from OpenAPI operation."""
        schema = {
            "type": "object",
            "properties": {},
            "required": []
        }
        
        # Extract parameters
        parameters = operation.get('parameters', [])
        for param in parameters:
            param_name = param.get('name')
            param_schema = param.get('schema', {"type": "string"})
            param_required = param.get('required', False)
            
            if param_name:
                schema['properties'][param_name] = {
                    **param_schema,
                    "description": param.get('description', '')
                }
                if param_required:
                    schema['required'].append(param_name)
        
        # Extract request body
        request_body = operation.get('requestBody')
        if request_body:
            content = request_body.get('content', {})
            for content_type, content_data in content.items():
                if 'schema' in content_data:
                    body_schema = self._resolve_schema_ref(content_data['schema'], components)
                    if body_schema.get('type') == 'object':
                        schema['properties'].update(body_schema.get('properties', {}))
                        schema['required'].extend(body_schema.get('required', []))
                    else:
                        schema['properties']['body'] = body_schema
                    break
        
        return schema
    
    def _extract_output_schema(self, operation: Dict[str, Any], components: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Extract output schema from OpenAPI operation."""
        responses = operation.get('responses', {})
        
        # Look for successful response (200, 201, etc.)
        for status_code in ['200', '201', '202', 'default']:
            if status_code in responses:
                response = responses[status_code]
                content = response.get('content', {})
                
                for content_type, content_data in content.items():
                    if 'schema' in content_data:
                        return self._resolve_schema_ref(content_data['schema'], components)
                
                # If no content schema, return basic response
                return {
                    "type": "object",
                    "properties": {
                        "message": {"type": "string", "description": response.get('description', 'Success')}
                    }
                }
        
        return {"type": "object", "properties": {}}
    
    def _resolve_schema_ref(self, schema: Dict[str, Any], components: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Resolve $ref references in schema."""
        if '$ref' in schema and components:
            ref_path = schema['$ref']
            if ref_path.startswith('#/components/schemas/'):
                schema_name = ref_path.split('/')[-1]
                schemas = components.get('schemas', {})
                if schema_name in schemas:
                    return schemas[schema_name]
        
        return schema
    
    def _extract_auth_from_openapi(self, spec: OpenAPISpec) -> Optional[AuthConfig]:
        """Extract authentication configuration from OpenAPI spec."""
        if not spec.security:
            return None
        
        # Simple auth extraction - can be enhanced
        security_schemes = spec.components.get('securitySchemes', {}) if spec.components else {}
        
        for security_requirement in spec.security:
            for scheme_name in security_requirement.keys():
                if scheme_name in security_schemes:
                    scheme = security_schemes[scheme_name]
                    scheme_type = scheme.get('type', '').lower()
                    
                    if scheme_type == 'apikey':
                        return AuthConfig(
                            type=AuthType.API_KEY,
                            api_key_header=scheme.get('name', 'X-API-Key')
                        )
                    elif scheme_type == 'http':
                        if scheme.get('scheme', '').lower() == 'bearer':
                            return AuthConfig(type=AuthType.BEARER)
                        elif scheme.get('scheme', '').lower() == 'basic':
                            return AuthConfig(type=AuthType.BASIC)
        
        return None 