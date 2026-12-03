"""MCP server so Claude (Desktop / Code) can run your lights, scenes and music sync.

Claude Desktop config (claude_desktop_config.json):
  {"mcpServers": {"govee-lights": {"command": "govee-mcp-lights"}}}
Requires: pip install 'goveelights[mcp]'
"""

from __future__ import annotations

from . import music, scenes
from .actions import Controller, interpret


def build_server():
    try:
        from mcp.server.mcpserver import MCPServer as Server  # mcp >= 2
    except ImportError:
        from mcp.server.fastmcp import FastMCP as Server  # mcp 1.x

    ctrl = Controller()
    mcp = Server("govee-lights", instructions=(
        "Controls the user's Govee lights over their local network. Call list_scenes to see moods. "
        "`light` optionally targets lights whose name contains that text; omit it for every light. "
        "Long-running effects (music sync, animated scenes, album art) run until stop_effects is called."
    ))

    @mcp.tool()
    def list_lights() -> list[str]:
        """List the lights that can be controlled."""
        return ctrl.lights().names()

    @mcp.tool()
    def power(on: bool, light: str | None = None) -> str:
        """Turn lights on or off."""
        return ctrl.power(on, light)

    @mcp.tool()
    def set_color(color: str, light: str | None = None) -> str:
        """Set a color: a name (purple, teal...), a white (warm, daylight, 2700k), '#ff8800' or '255,136,0'."""
        return ctrl.color(color, light)

    @mcp.tool()
    def set_brightness(level: int, light: str | None = None) -> str:
        """Set brightness 1-100."""
        return ctrl.brightness(level, light)

    @mcp.tool()
    def list_scenes() -> dict:
        """Available scenes and music-sync modes."""
        return {"scenes": scenes.all_scenes(), "music_modes": music.MODES}

    @mcp.tool()
    def set_scene(name: str, light: str | None = None) -> str:
        """Apply a scene such as chill, focus, movie, party, rainbow, candle, sunrise."""
        return ctrl.scene(name, light)

    @mcp.tool()
    def start_music_sync(mode: str = "pulse", light: str | None = None, input_device: str | None = None) -> str:
        """Make the lights react to audio from the computer's input (mic or a loopback device)."""
        return ctrl.music(mode, light, input_device)

    @mcp.tool()
    def start_album_art_sync(light: str | None = None) -> str:
        """Match the lights to the album cover of whatever Spotify / Apple Music is playing."""
        return ctrl.album_art(light)

    @mcp.tool()
    def stop_effects() -> str:
        """Stop music sync or any animated scene."""
        return ctrl.stop()

    @mcp.tool()
    def do(request: str) -> str:
        """Free-form request like 'dim to 20 in the bedroom' handled by the built-in phrase parser."""
        return interpret(ctrl, request)

    return mcp


def main() -> None:
    build_server().run()


if __name__ == "__main__":
    main()
