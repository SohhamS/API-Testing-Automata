"""
API to MCP Generator

A tool for automatically generating Model Context Protocol (MCP) servers 
from API specifications.
"""

__version__ = "1.0.0"
__author__ = "API-MCP Generator"

from .parser import APIParser
from .models import APIDefinition, APIEndpoint, AuthConfig, AuthType, HTTPMethod
from .new_generator import MCPGenerator

__all__ = ["APIParser", "MCPGenerator", "APIDefinition", "APIEndpoint", "AuthConfig", "AuthType", "HTTPMethod"] 