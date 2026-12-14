"""Garmin Connect MCP server."""


def main() -> None:
    from .server import main as server_main

    server_main()
