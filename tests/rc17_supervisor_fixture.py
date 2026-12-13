"""Loopback CI fixture; never points to an existing HA instance."""
import os

from aiohttp import web

TOKEN = os.environ["RC17_FIXTURE_TOKEN"]
observed = {"config": False, "auth": False, "events": set()}


async def config(request):
    if request.headers.get("Authorization") != "Bearer " + TOKEN:
        raise web.HTTPUnauthorized()
    observed["config"] = True
    return web.json_response({"version": "2026.12.2-ci", "time_zone": "UTC"})


async def ws(request):
    sock = web.WebSocketResponse()
    await sock.prepare(request)
    await sock.send_json({"type": "auth_required", "ha_version": "2026.12.2-ci"})
    auth = await sock.receive_json(timeout=8)
    if auth != {"type": "auth", "access_token": TOKEN}:
        await sock.send_json({"type": "auth_invalid"})
        await sock.close()
        return sock
    observed["auth"] = True
    await sock.send_json({"type": "auth_ok", "ha_version": "2026.12.2-ci"})
    async for msg in sock:
        command = msg.json()
        event = command.get("event_type")
        if command.get("type") == "subscribe_events" and event in {
            "state_changed", "automation_triggered", "script_started", "call_service"
        }:
            observed["events"].add(event)
            await sock.send_json({"id": command["id"], "type": "result", "success": True, "result": None})
        else:
            raise RuntimeError(f"Unexpected WS command type: {command.get('type')}")
    return sock


async def evidence(_):
    return web.json_response({**observed, "events": sorted(observed["events"])})


app = web.Application()
app.router.add_get("/core/api/config", config)
app.router.add_get("/core/websocket", ws)
app.router.add_get("/evidence", evidence)
web.run_app(app, host="0.0.0.0", port=80, access_log=None)
