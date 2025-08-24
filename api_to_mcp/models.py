"""
Data models for API definitions and MCP generation.
"""

from typing import Dict, List, Optional, Any, Union
from pydantic import BaseModel, Field, HttpUrl
from enum import Enum


class HTTPMethod(str, Enum):
    """Supported HTTP methods."""
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"
    PATCH = "PATCH"
    HEAD = "HEAD"
    OPTIONS = "OPTIONS"


class AuthType(str, Enum):
    """Authentication types."""
    NONE = "none"
    API_KEY = "api_key"
    BEARER = "bearer"
    BASIC = "basic"
    OAUTH2 = "oauth2"


class APIEndpoint(BaseModel):
    """Model for a single API endpoint."""
    name: str = Field(..., description="Unique name for the endpoint")
    endpoint: str = Field(..., description="URL endpoint path")
    method: HTTPMethod = Field(default=HTTPMethod.GET, description="HTTP method")
    description: str = Field(..., description="Description of what this endpoint does")
    input_schema: Dict[str, Any] = Field(default_factory=dict, description="Input parameter schema")
    output_schema: Dict[str, Any] = Field(default_factory=dict, description="Output response schema")
    auth_required: bool = Field(default=False, description="Whether authentication is required")
    headers: Dict[str, str] = Field(default_factory=dict, description="Additional headers to send")


class AuthConfig(BaseModel):
    """Authentication configuration."""
    type: AuthType = Field(default=AuthType.NONE)
    api_key_header: Optional[str] = Field(default=None, description="Header name for API key")
    bearer_token: Optional[str] = Field(default=None, description="Bearer token value")
    username: Optional[str] = Field(default=None, description="Username for basic auth")
    password: Optional[str] = Field(default=None, description="Password for basic auth")


class APIDefinition(BaseModel):
    """Model for the complete API definition."""
    name: str = Field(default="Generated API", description="Name of the API")
    version: str = Field(default="1.0.0", description="API version")
    description: Optional[str] = None
    auth: Optional[AuthConfig] = None
    base_url: Optional[str] = None # Added base_url field
    api: List[APIEndpoint]


class OpenAPISpec(BaseModel):
    """Model for OpenAPI specification parsing."""
    openapi: Optional[str] = Field(default=None)
    swagger: Optional[str] = Field(default=None)
    info: Dict[str, Any] = Field(default_factory=dict)
    servers: List[Dict[str, Any]] = Field(default_factory=list)
    paths: Dict[str, Any] = Field(default_factory=dict)
    components: Optional[Dict[str, Any]] = Field(default=None)
    security: Optional[List[Dict[str, Any]]] = Field(default=None)


class MCPToolDefinition(BaseModel):
    """Model for generated MCP tool definition."""
    name: str
    description: str
    input_schema: Dict[str, Any]
    handler_code: str
    endpoint_config: APIEndpoint 