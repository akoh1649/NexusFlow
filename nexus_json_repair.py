"""Minimal json_repair stub for testing — delegates to stdlib json."""
import json as _json
loads = _json.loads
dumps = _json.dumps
JSONDecodeError = _json.JSONDecodeError
