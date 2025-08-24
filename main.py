#!/usr/bin/env python3
"""
API to MCP Generator - Command Line Interface

This script provides a command-line interface for generating MCP servers
from API specifications.
"""

import typer
import json
import traceback
from pathlib import Path
from typing import Optional
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.json import JSON

from api_to_mcp import APIParser
from api_to_mcp.new_generator import MCPGenerator

app = typer.Typer(help="Generate MCP servers from API specifications")
console = Console()


@app.command()
def generate(
    input_source: str = typer.Argument(..., help="Path to OpenAPI file, URL, or JSON string"),
    output: Optional[str] = typer.Option(None, "--output", "-o", help="Output file name for generated server (will be placed under <input_dir>/output/)"),
    server_name: Optional[str] = typer.Option(None, "--name", "-n", help="Name for the MCP server"),
    run_server: bool = typer.Option(False, "--run", "-r", help="Run the server after generation"),
    format_type: str = typer.Option("auto", "--format", "-f", help="Input format: auto, openapi, custom"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose debug logging")
):
    """Generate an MCP server from API specification."""
    
    console.print(Panel("[bold blue]API to MCP Generator[/bold blue]", expand=False))
    
    try:
        # Parse input and capture input directory for output placement
        console.print("📖 Parsing API specification...")
        parser = APIParser()
        
        # Determine input type
        input_dir_for_output: Optional[Path] = None
        input_is_url = input_source.startswith(('http://', 'https://'))
        if verbose:
            console.print(f"[grey50]Input is URL: {input_is_url}[/grey50]")
        if input_is_url:
            api_def = parser.parse(input_source)
        elif Path(input_source).exists():
            input_path = Path(input_source)
            input_dir_for_output = input_path.parent
            if verbose:
                console.print(f"[grey50]Input path: {input_path} | Output base dir: {input_dir_for_output}[/grey50]")
            api_def = parser.parse(input_path)
        else:
            # Try parsing as JSON string
            try:
                data = json.loads(input_source)
                api_def = parser.parse(data)
                # No file path; fallback to current working directory
                input_dir_for_output = Path.cwd()
                if verbose:
                    console.print(f"[grey50]Parsed JSON string input | Output base dir: {input_dir_for_output}[/grey50]")
            except json.JSONDecodeError:
                console.print("[red]❌ Invalid input: not a valid file path, URL, or JSON string[/red]")
                return
        
        console.print(f"✅ Successfully parsed {api_def.name} v{api_def.version}")
        console.print(f"   🔧 Endpoints: {len(api_def.api)}")

        # Determine the base URL for the MCP server
        # Fallback to a default if not explicitly provided in the API definition
        base_url_for_generator = api_def.base_url if api_def.base_url else MCPGenerator._DEFAULT_BASE_URL

        # Generate MCP server
        console.print("\n🔨 Generating MCP server...")
        generator = MCPGenerator(api_def, base_url=base_url_for_generator)
        if verbose:
            console.print(f"[grey50]Using base URL for generation: {base_url_for_generator}[/grey50]")
        mcp_server = generator.generate_server(server_name)
        
        # Show summary
        summary = generator.get_summary()
        _display_summary(summary)
        
        # Export server code if requested
        if output is not None or True:
            # Determine normalized output path: <input_dir>/output/<filename>
            # If input was a URL and no local dir, use CWD/output
            base_dir = input_dir_for_output or Path.cwd()
            out_dir = base_dir / "output"
            out_dir.mkdir(parents=True, exist_ok=True)
            # Default name if not provided
            default_name = f"{(server_name or api_def.name).lower().replace(' ', '_')}_mcp_server.py"
            out_name = Path(output).name if output else default_name
            final_output_path = out_dir / out_name

            console.print(f"\n💾 Exporting server code to {final_output_path}...")
            generator.export_server_code(final_output_path)
            console.print(f"✅ Server exported successfully!")
            
            # Make the file executable
            final_output_path.chmod(0o755)
            if verbose:
                console.print(f"[grey50]Export complete. Executable set on {final_output_path}[/grey50]")
        
        # Run server if requested
        if run_server:
            console.print("\n🚀 Starting MCP server...")
            console.print("Press Ctrl+C to stop the server")
            console.print("[yellow]Note: Running in STDIO transport. This terminal will wait for an MCP client (e.g., an editor) to attach over stdio. Use orchestrator.py for HTTP mode automation.[/yellow]")
            try:
                mcp_server.run()
            except KeyboardInterrupt:
                console.print("\n👋 Server stopped")
        
    except Exception as e:
        console.print(f"[red]❌ Error: {e}[/red]")
        traceback.print_exc()
        raise typer.Exit(1)


@app.command()
def validate(
    input_source: str = typer.Argument(..., help="Path to API specification file or URL")
):
    """Validate an API specification file."""
    
    console.print("🔍 Validating API specification...")
    
    try:
        parser = APIParser()
        
        if input_source.startswith(('http://', 'https://')):
            api_def = parser.parse(input_source)
        else:
            api_def = parser.parse(Path(input_source))
        
        console.print("✅ Specification is valid!")
        _display_api_info(api_def)
        
    except Exception as e:
        console.print(f"[red]❌ Validation failed: {e}[/red]")
        traceback.print_exc()
        raise typer.Exit(1)


@app.command()
def example():
    """Show example usage and API format."""
    
    console.print(Panel("[bold green]Example Usage[/bold green]"))
    
    # OpenAPI example
    console.print("\n[bold]1. Using OpenAPI/Swagger file:[/bold]")
    console.print("```bash")
    console.print("python main.py generate openapi.json --output my_server.py --run")
    console.print("```")
    
    # URL example
    console.print("\n[bold]2. Using OpenAPI URL:[/bold]")
    console.print("```bash")
    console.print("python main.py generate https://petstore.swagger.io/v2/swagger.json")
    console.print("```")
    
    # Custom format example
    console.print("\n[bold]3. Using custom JSON format:[/bold]")
    
    custom_example = {
        "name": "My API",
        "version": "1.0.0",
        "description": "Example API",
        "base_url": "https://api.example.com",
        "auth": {
            "type": "api_key",
            "api_key_header": "X-API-Key"
        },
        "api": [
            {
                "name": "get_users",
                "endpoint": "/users",
                "method": "GET",
                "description": "Get all users",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "limit": {
                            "type": "integer",
                            "description": "Maximum number of users to return"
                        }
                    }
                },
                "output_schema": {
                    "type": "object",
                    "properties": {
                        "users": {
                            "type": "array",
                            "items": {"type": "object"}
                        }
                    }
                }
            },
            {
                "name": "create_user",
                "endpoint": "/users",
                "method": "POST",
                "description": "Create a new user",
                "auth_required": True,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "User name"},
                        "email": {"type": "string", "description": "User email"}
                    },
                    "required": ["name", "email"]
                },
                "output_schema": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "name": {"type": "string"},
                        "email": {"type": "string"}
                    }
                }
            }
        ]
    }
    
    console.print(JSON.from_data(custom_example, indent=2))
    
    console.print("\n[bold]Save this as custom_api.json and use:[/bold]")
    console.print("```bash")
    console.print("python main.py generate custom_api.json --output custom_server.py")
    console.print("```")


def _display_summary(summary):
    """Display a formatted summary of the generated MCP server."""
    
    table = Table(title="Generated MCP Server Summary")
    table.add_column("Property", style="cyan")
    table.add_column("Value", style="white")
    
    table.add_row("API Name", summary["api_name"])
    table.add_row("Version", summary["api_version"])
    table.add_row("Base URL", summary["base_url"] or "Not specified")
    table.add_row("Total Endpoints", str(summary["total_endpoints"]))
    table.add_row("Generated Tools", str(summary["generated_tools"]))
    table.add_row("Authentication", summary["auth_type"])
    
    console.print(table)
    
    # Show endpoints
    if summary["endpoints"]:
        console.print("\n[bold]Generated Tools:[/bold]")
        for endpoint in summary["endpoints"]:
            console.print(f"  🔧 {endpoint['name']} ({endpoint['method']} {endpoint['path']})")
            console.print(f"     {endpoint['description']}")


def _display_api_info(api_def):
    """Display API information."""
    
    console.print(f"\n[bold]API Information:[/bold]")
    console.print(f"  Name: {api_def.name}")
    console.print(f"  Version: {api_def.version}")
    console.print(f"  Description: {api_def.description}")
    console.print(f"  Base URL: {api_def.base_url or 'Not specified'}")
    
    if api_def.auth:
        console.print(f"  Authentication: {api_def.auth.type.value}")
    
    console.print(f"\n[bold]Endpoints ({len(api_def.api)}):[/bold]")
    for endpoint in api_def.api:
        console.print(f"  {endpoint.method.value} {endpoint.endpoint} - {endpoint.name}")


if __name__ == "__main__":
    app() 