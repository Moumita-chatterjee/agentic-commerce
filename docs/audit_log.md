# Audit log format (M6)

Every request leaves a trail in **`logs/audit.jsonl`**: one JSON object per line, appended as things happen.
The folder is git-ignored (it holds real requests). Set `AUDIT_LOG=/some/file.jsonl` to write elsewhere;
the tests do this, so they never touch the real log.

## Fields on every line

| Field | Meaning |
|---|---|
| `ts` | UTC time with milliseconds, e.g. `2026-12-18T12:51:03.412+00:00` |
| `request_id` | 12 hex characters; the same for everything one request causes (also across web UI reruns and parallel store calls) |
| `event` | one of `request`, `llm_call`, `tool_call`, `guardrail`, `decision` |

## Events

| `event` | Written by | Extra fields |
|---|---|---|
| `request` | CLI `handle`, web UI on a new message | `channel` (`cli`/`web`), `text` (what the user typed, with an earlier unanswered question joined in) |
| `llm_call` | intent parser, explainer | `component`, `model`, `ok`, `ms`; parser: `tool` the model called; explainer: `item`; on failure `error` (exception type) |
| `tool_call` | every store tool call by a merchant agent | `store`, `tool`, `arguments` (approval token shortened), `ok`, `error` (the store's error text, or exception type), `ms` |
| `guardrail` | whenever a guardrail blocks something | `rule`: `spending_cap`, `store_tool_allowlist`, `llm_tool_allowlist`, `tool_call_limit`; plus what was blocked |
| `decision` | orchestrator | `kind`: `intent` (`result`: understood / needs_clarification / rejected / parse_error), `approval` (cart id, content hash, total, offers), `recheck` (`ok`, `problems`), `authorize` (`reserved`, `failed`), `capture` / `cancel` (`results`) |

The stores' own refusals (for example an approval token that does not match) appear as a `tool_call`
with `ok: false` and the store's `error` text, because the store answers the agent's `checkout` call.

## What is never logged

- Card numbers: they never reach our code (the browser sends them to Stripe, D16).
- API keys and the approval signing secret.
- Full approval tokens: only their first characters.

## Example: one request, approved and paid (shortened)

```json
{"ts": "…", "request_id": "3f9c2a71b0d4", "event": "request", "channel": "web", "text": "a mouse"}
{"ts": "…", "request_id": "3f9c2a71b0d4", "event": "llm_call", "component": "intent_parser", "ok": true, "tool": "record_intent", "ms": 812}
{"ts": "…", "request_id": "3f9c2a71b0d4", "event": "decision", "kind": "intent", "result": "understood", "intent": {"items": [{"query": "mouse", "quantity": 1}], "…": "…"}}
{"ts": "…", "request_id": "3f9c2a71b0d4", "event": "tool_call", "store": "b", "tool": "search_products", "arguments": {"query": "mouse"}, "ok": true, "ms": 4}
{"ts": "…", "request_id": "3f9c2a71b0d4", "event": "llm_call", "component": "explainer", "ok": true, "item": "mouse", "ms": 640}
{"ts": "…", "request_id": "3f9c2a71b0d4", "event": "decision", "kind": "approval", "total": "21.65", "offers": ["c:C-101x1"]}
{"ts": "…", "request_id": "3f9c2a71b0d4", "event": "decision", "kind": "recheck", "ok": true, "problems": []}
{"ts": "…", "request_id": "3f9c2a71b0d4", "event": "tool_call", "store": "c", "tool": "checkout", "arguments": {"approval_token": "v1.a356483b…", "…": "…"}, "ok": true}
{"ts": "…", "request_id": "3f9c2a71b0d4", "event": "decision", "kind": "authorize", "reserved": [{"store": "c", "order_id": "…"}], "failed": []}
{"ts": "…", "request_id": "3f9c2a71b0d4", "event": "decision", "kind": "capture", "results": [{"store": "c", "ok": true, "error": null}]}
```

To follow one request: `grep 3f9c2a71b0d4 logs/audit.jsonl`.
