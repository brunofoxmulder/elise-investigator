from __future__ import annotations

import json
import sys
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "elise_investigator" / "app"
sys.path.insert(0, str(APP))

from mcp_targeted_trace_dev36 import MCPTargetedTraceReader, _rawish_detail

SOURCE = "automation.fermeture_volet_salon"
TARGET = "cover.volet_salon"
RUN = "run-volet"
STAMP = {"start": "2026-12-12T16:38:44+00:00", "finish": "2026-12-12T16:38:45+00:00"}
OBSERVED = datetime(2026, 12, 12, 16, 39, 10, tzinfo=timezone.utc)
NODE = {"path": "action/0", "result": {"params": {
    "domain": "cover", "service": "close_cover", "target": {"entity_id": [TARGET]}
}}}
RAW = {"success": True, "run_id": RUN, "timestamp": STAMP, "state": "stopped",
       "script_execution": "finished", "trigger": "sun event sunset",
       "trace": {"action/0": [NODE]}, "context": {"id": "test-context"}}


class StrictProtocol:
    """A local double implementing only the installed 9.5 keyword contract."""

    def __init__(self, detail, *, source=SOURCE, run=RUN, stamp=STAMP):
        self.detail, self.source, self.run, self.stamp = detail, source, run, stamp
        self.calls = []

    async def open_protocol(self):
        return None, self

    async def call_tool(self, name, arguments):
        return self._call(name, **arguments)

    def _call(self, name, *, entity_id, limit=None, offset=None,
              order=None, run_id=None, sections=None):
        assert name == "ha_get_automation_traces" and entity_id == self.source
        self.calls.append({"entity_id": entity_id, "limit": limit, "offset": offset,
                           "order": order, "run_id": run_id, "sections": sections})
        if run_id is None:
            assert (limit, offset, order, sections) == (3, 0, "newest", None)
            return {"structuredContent": {"traces": [
                {"run_id": "unrelated", "timestamp": "2026-12-12T15:00:00+00:00"},
                {"run_id": self.run, "timestamp": self.stamp}
            ]}}
        assert run_id == self.run
        assert set(sections.split(",")) == {
            "trigger", "timestamp", "state", "script_execution", "config", "trace", "context"
        }
        return {"content": [{"type": "text", "text": json.dumps(self.detail)}]}


class TargetedTrace95Tests(unittest.IsolatedAsyncioTestCase):
    async def test_native_trace_keeps_command_context_and_two_call_budget(self):
        protocol = StrictProtocol(RAW)
        reader = MCPTargetedTraceReader(protocol)
        result = await reader.nearest_detail(SOURCE, OBSERVED, TARGET)
        self.assertEqual(result["trace"]["action/0"][0]["result"]["params"]["service"], "close_cover")
        self.assertEqual(result["context"], RAW["context"])
        self.assertEqual(result["trigger"], "sun event sunset")
        self.assertEqual(result["script_execution"], "finished")
        self.assertEqual((reader.list_calls, reader.detail_calls), (1, 1))
        self.assertEqual(len(protocol.calls), 2)

    async def test_wrong_device_is_not_proof(self):
        reader = MCPTargetedTraceReader(StrictProtocol(RAW))
        self.assertIsNone(await reader.nearest_detail(SOURCE, OBSERVED, "cover.un_autre"))

    async def test_wrong_run_is_not_proof(self):
        reader = MCPTargetedTraceReader(StrictProtocol(dict(RAW, run_id="different")))
        self.assertIsNone(await reader.nearest_detail(SOURCE, OBSERVED, TARGET))

    async def test_explicit_error_or_empty_trace_is_not_proof(self):
        for detail in (dict(RAW, success=False), dict(RAW, trace={})):
            with self.subTest(detail=detail):
                reader = MCPTargetedTraceReader(StrictProtocol(detail))
                self.assertIsNone(await reader.nearest_detail(SOURCE, OBSERVED, TARGET))

    async def test_no_detail_when_run_is_too_old(self):
        protocol = StrictProtocol(RAW, stamp="2026-12-12T15:58:00+00:00")
        reader = MCPTargetedTraceReader(protocol)
        self.assertIsNone(await reader.nearest_detail(SOURCE, OBSERVED, TARGET))
        self.assertEqual(len(protocol.calls), 1)

    def test_existing_formatted_actions_can_still_be_normalized(self):
        old = {key: value for key, value in deepcopy(RAW).items() if key != "trace"}
        old["action_trace"] = [NODE]
        self.assertEqual(_rawish_detail(old)["trace"], RAW["trace"])
