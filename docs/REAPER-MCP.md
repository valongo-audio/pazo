# Optional REAPER MCP

`pazo setup --reaper-mcp` opts into TwelveTake Studios REAPER MCP, a separate
third-party MIT-licensed project. It needs `uv`, network access and a REAPER
installation already run at least once so its standard resource directory exists.
Use `pazo setup --reaper-mcp --dry-run` to preview changes, and use `--clients`
to select the AI clients to configure. The default setup does not install it.

Setup runs the upstream bridge installer using the pinned `twelvetake-reaper-mcp`
1.16.0 package, and registers the server as `reaper-mcp` next to `pazo-mcp` in
the selected clients. Existing entries with that name are left untouched. The
upstream installer places a Lua script and an analyzer in REAPER's resource
directory and backs up a different existing bridge. It may reload a running
compatible bridge. If installation fails, Pazo does not register the server.
Pazo's other setup steps may already have completed.

In REAPER, open **Actions > Show action list > Load ReaScript**, select the
installed `reaper_mcp_bridge.lua` in the Scripts folder, and run it. Restart
your AI client and check the connection on a disposable project. Pazo does not
enable bridge autostart: if `reaper-mcp` times out while REAPER is open, run
`reaper_mcp_bridge.lua` again from the Action list (or configure autostart via
SWS / `__startup.lua` yourself). Portable or nonstandard REAPER installations require
the upstream installer's explicit Scripts folder option; see the
[upstream instructions](https://github.com/TwelveTake-Studios/reaper-mcp).

This server can modify the project open in REAPER. It is separate from Pazo and
has its own permissions and configuration. Pazo uninstall leaves its bridge,
analyzer and `reaper-mcp` entries in place; remove them using the upstream
instructions and your client settings. Setup does not establish DAW playback,
plug-in compatibility or listening acceptance.
