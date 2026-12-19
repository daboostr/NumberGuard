"""Local-only HTTP dashboard for synthetic carrier events."""

import argparse
from dataclasses import asdict, is_dataclass
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

from src.seed import create_database
from src.simulation.service import StreamService


DEFAULT_DURATION_SECONDS = 50 * 60
MAX_REQUEST_BYTES = 4096
HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>NumberGuard | Carrier operations demo</title>
<style>
:root{font-family:"Segoe UI Variable","Segoe UI",sans-serif;color:#142b4a;background:#f7f9fc;font-size:16px;line-height:1.5;--blue:#2b59c3;--teal:#0c8a86;--slate:#52667d;--border:#d8e0ea;--red:#b42318;--green:#16734b}
*{box-sizing:border-box}body{margin:0}header{background:#fff;border-bottom:1px solid var(--border)}.wrap{max-width:1280px;margin:auto;padding:20px 24px}.bar{display:flex;align-items:center;justify-content:space-between;gap:16px}.brand{font-size:20px;font-weight:700;letter-spacing:-.02em}.eyebrow{color:var(--blue);font-size:12px;font-weight:700;letter-spacing:.11em;text-transform:uppercase}.demo{border:1px solid #a6d9d4;background:#eaf7f5;color:#155d5c;border-radius:999px;padding:5px 11px;font-size:12px;font-weight:700;white-space:nowrap}main{padding-top:32px;padding-bottom:48px}h1{font-size:32px;line-height:1.2;margin:4px 0 8px}h2{font-size:19px;margin:0 0 16px}.lede{color:var(--slate);margin:0 0 24px}.panel,.metric{background:#fff;border:1px solid var(--border);border-radius:16px;box-shadow:0 2px 12px rgb(20 43 74 / 6%)}.panel{padding:20px;margin-bottom:20px}.controls{display:flex;align-items:end;gap:12px;flex-wrap:wrap}.field{display:grid;gap:5px}label{font-weight:600;font-size:14px}input{width:120px;min-height:48px;padding:10px 12px;border:1px solid var(--border);border-radius:8px;font:inherit;color:inherit}button{border:0;border-radius:8px;min-height:48px;padding:10px 18px;font:inherit;font-weight:700;cursor:pointer;background:var(--blue);color:#fff}button.secondary{color:var(--blue);background:#fff;border:1px solid var(--blue)}button:disabled{opacity:.5;cursor:not-allowed}:focus-visible{outline:2px solid var(--blue);outline-offset:3px}.message{min-height:24px;color:var(--slate);margin:10px 0 0}.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:20px 0}.metric{padding:16px}.metric-name{font-size:13px;color:var(--slate)}.metric-value{font-size:24px;font-weight:700;margin-top:3px}.grid{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(320px,.9fr);gap:20px}.table-wrap{overflow:auto}table{width:100%;border-collapse:collapse;min-width:720px}th,td{text-align:left;padding:11px 9px;border-bottom:1px solid var(--border);vertical-align:top}th{font-size:12px;color:var(--slate);text-transform:uppercase;letter-spacing:.05em}td{font-size:14px}.badge{display:inline-block;border-radius:999px;padding:3px 9px;font-size:12px;font-weight:700;background:#edf2f7;color:#364b63}.badge.high{background:#fdecea;color:#8f1b13}.badge.medium{background:#fff3d6;color:#745400}.badge.low{background:#e8f4ec;color:#17603e}.detail-list{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:0}.detail-list div{border-top:1px solid var(--border);padding-top:8px;min-width:0}.detail-list dt{font-size:12px;color:var(--slate)}.detail-list dd{margin:2px 0 0;font-weight:600;overflow-wrap:anywhere}.evidence{background:#f7f9fc;border-radius:8px;padding:12px;margin-top:14px;color:#364b63}.events{list-style:none;padding:0;margin:0;max-height:430px;overflow:auto}.events li{padding:12px 0;border-bottom:1px solid var(--border)}.event-title{font-weight:700}.event-meta{color:var(--slate);font-size:13px}.empty{color:var(--slate);padding:16px 0}.notice{border-left:4px solid var(--teal);background:#f3fbfa;padding:12px 14px;margin-top:14px;color:#284e5b;font-size:14px}footer{color:var(--slate);font-size:13px}.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
@media(max-width:900px){.grid{grid-template-columns:1fr}.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:520px){.wrap{padding:16px}.bar{align-items:flex-start}h1{font-size:28px}.metrics{gap:8px}.metric{padding:12px}.metric-value{font-size:21px}.panel{padding:16px}.detail-list{grid-template-columns:1fr 1fr}}
</style>
</head>
<body>
<header><div class="wrap bar"><div><div class="brand">NumberGuard</div><div class="eyebrow">Carrier operations</div></div><span class="demo">DEMO · SIMULATED DATA</span></div></header>
<main class="wrap">
  <h1>Carrier operations queue</h1>
  <p class="lede">A deterministic synthetic event stream for SIM-swap and port-out review. No carrier operations are performed.</p>
  <section class="panel" aria-labelledby="run-title">
    <h2 id="run-title">Simulation controls</h2>
    <div class="controls">
      <div class="field"><label for="duration">Run duration (minutes)</label><input id="duration" type="number" min="1" max="60" step="1" value="50"></div>
      <button id="start">Start simulation</button><button id="stop" class="secondary" disabled>Stop simulation</button>
    </div>
    <p id="message" class="message" role="status" aria-live="polite">Loading synthetic state…</p>
    <div class="notice">Risk is derived by explicit correlation rules over simulated staff and requester events. A risk flag is an investigation signal only; it is not authorization.</div>
  </section>
  <section class="metrics" aria-label="Simulation summary">
    <div class="metric"><div class="metric-name">Run state</div><div id="run-state" class="metric-value">—</div></div>
    <div class="metric"><div class="metric-name">Numbers monitored</div><div id="number-count" class="metric-value">—</div></div>
    <div class="metric"><div class="metric-name">High-risk flags</div><div id="risk-count" class="metric-value">—</div></div>
    <div class="metric"><div class="metric-name">Events observed</div><div id="event-count" class="metric-value">—</div></div>
  </section>
  <div class="grid">
    <section class="panel" aria-labelledby="queue-title">
      <h2 id="queue-title">Number queue <span class="demo">SYNTHETIC</span></h2>
      <div class="table-wrap"><table><thead><tr><th>Number</th><th>State</th><th>Carrier</th><th>Opt-in</th><th>Risk</th></tr></thead><tbody id="numbers"></tbody></table></div>
      <p id="number-empty" class="empty" hidden>No synthetic phone records are available.</p>
    </section>
    <section class="panel" aria-labelledby="detail-title">
      <h2 id="detail-title">Selected number details</h2>
      <p id="detail-empty" class="empty">Select a number to inspect its simulated record.</p>
      <dl id="details" class="detail-list" hidden></dl>
      <div id="evidence" class="evidence" hidden></div>
    </section>
  </div>
  <section class="panel" aria-labelledby="events-title">
    <h2 id="events-title">Live event feed</h2>
    <ol id="events" class="events"></ol>
    <p id="event-empty" class="empty">No synthetic events have been emitted yet.</p>
  </section>
  <section id="foundry-panel" class="panel">
    <h2>Foundry agent activity · synthetic only</h2>
    <p id="foundry-status" role="status">Checking Foundry activity…</p>
    <p>Only completed entries contain actual Foundry responses. Agent output is advisory; deterministic risk and authorization are separate. No communications or carrier actions.</p>
    <ol id="foundry-results" class="events"></ol>
  </section>
  <footer>All names, numbers, carriers, devices, actors, timestamps, and risk signals are fictional demo data. Do not enter real subscriber data.</footer>
</main>
<script>
const $=id=>document.getElementById(id);
let selectedId=null;
function value(obj,keys,fallback="Not recorded in synthetic data"){if(!obj)return fallback;for(const k of keys){if(Object.prototype.hasOwnProperty.call(obj,k)&&obj[k]!==null&&obj[k]!==undefined&&obj[k]!=="")return obj[k]}return fallback}
function text(value){return String(value)}
function maskPhone(value){const raw=text(value);const digits=raw.replace(/\D/g,"");return digits.length>=4?"•••-•••-"+digits.slice(-4):raw}
function stateName(value){const s=text(value).toLowerCase().replaceAll("_","-");if(s.includes("port"))return"Ported out · simulated";if(s.includes("swap"))return"SIM-swapped · simulated";return"Normal · simulated"}
function riskNumber(record){const raw=value(record,["risk_score","riskScore","score","risk"],0),n=Number(raw);if(Number.isFinite(n))return n;const label=text(raw).toLowerCase();return label==="high"?90:label==="medium"?50:label==="low"?10:0}
function riskClass(record){const n=riskNumber(record);return n>=70?"high":n>=35?"medium":"low"}
function setMessage(message){$("message").textContent=message}
function makeDetail(dl,label,val){const box=document.createElement("div"),dt=document.createElement("dt"),dd=document.createElement("dd");dt.textContent=label;dd.textContent=text(val);box.append(dt,dd);dl.append(box)}
function renderDetails(record){if(!record){$("details").hidden=true;$("evidence").hidden=true;$("detail-empty").hidden=false;return}
  $("detail-empty").hidden=true;$("details").hidden=false;$("details").replaceChildren();
  const score=riskNumber(record);
  const opted=value(record,["opted_in","is_opted_in","opt_in"],null);
  [["Phone number",maskPhone(value(record,["phone_number","number","subscriber_number","masked_phone","phone"],"Synthetic number"))],
  ["Synthetic identity",value(record,["masked_identity"])],
  ["Carrier",value(record,["carrier","current_carrier"])],["Opted-in",opted===true?"Yes · simulated":opted===false?"No · simulated":"Not recorded in synthetic data"],
  ["State",stateName(value(record,["state","status","carrier_state"],"normal"))],
  ["Device type",value(record,["device_type","device"])],
  ["Last device change",value(record,["last_device_change","device_changed_at","last_device_changed"])],
  ["Last carrier change",value(record,["last_carrier_change","carrier_changed_at","last_carrier_changed"])],
  ["Previous carrier",value(record,["previous_carrier"])],
  ["Masked device ID",value(record,["masked_device_id","device_id"],"Not recorded in synthetic data")],
  ["Risk flag",score>=70?"High · deterministic":score>=35?"Review · deterministic":"Normal · deterministic"]].forEach(([k,v])=>makeDetail($("details"),k,v));
  const evidence=value(record,["risk_evidence","risk_reason","risk_flags","reason","evidence"],"No correlated risk evidence recorded.");
  $("evidence").textContent="Risk evidence (deterministic): "+(Array.isArray(evidence)?evidence.join("; "):text(evidence));$("evidence").hidden=false;
}
function render(data){const numbers=data.numbers||[],events=data.events||[],status=data.status||{};
  $("run-state").textContent=text(value(status,["state","status","run_state"],"Idle"));
  $("number-count").textContent=numbers.length;
  const risky=numbers.filter(n=>riskNumber(n)>=70).length;$("risk-count").textContent=risky;
  $("event-count").textContent=events.length;
  const running=Boolean(value(status,["running","active"],false))||/running|active/i.test(text(value(status,["state","status","run_state"],"")));
  $("start").disabled=running;$("stop").disabled=!running;
  const body=$("numbers");body.replaceChildren();$("number-empty").hidden=numbers.length>0;
  for(const record of numbers){const row=document.createElement("tr"),phone=document.createElement("td"),state=document.createElement("td"),carrier=document.createElement("td"),opt=document.createElement("td"),risk=document.createElement("td"),badge=document.createElement("span");
    const identity=value(record,["line_id","phone_id","id","phone"],"");phone.textContent=maskPhone(value(record,["phone_number","number","subscriber_number","masked_phone","phone"],"Synthetic number"));
    state.textContent=stateName(value(record,["state","status","carrier_state"],"normal"));carrier.textContent=text(value(record,["carrier","current_carrier"]));
    const opted=value(record,["opted_in","is_opted_in","opt_in"],null);opt.textContent=opted===true?"Yes · simulated":opted===false?"No · simulated":"Not recorded";
    const score=riskNumber(record);badge.className="badge "+riskClass(record);badge.textContent=score>=70?"High · deterministic":score>=35?"Review · deterministic":"Normal · deterministic";risk.append(badge);
    [phone,state,carrier,opt,risk].forEach(c=>row.append(c));row.tabIndex=0;row.setAttribute("role","button");row.setAttribute("aria-label","Inspect simulated number ending "+phone.textContent.slice(-4));row.addEventListener("click",()=>{selectedId=identity;renderDetails(record)});row.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();row.click()}});body.append(row);
  }
  if(selectedId!==null){const selected=numbers.find(n=>text(value(n,["line_id","phone_id","id","phone"],""))===text(selectedId));if(selected)renderDetails(selected);else renderDetails(null)}
  const list=$("events");list.replaceChildren();$("event-empty").hidden=events.length>0;
  for(const event of events.slice(-40).reverse()){const li=document.createElement("li"),title=document.createElement("div"),meta=document.createElement("div");
    title.className="event-title";title.textContent=text(value(event,["event_type","type","event","kind"],"Synthetic carrier event"));
    const phone=maskPhone(value(event,["phone_number","number","subscriber_number","phone"],"Synthetic number"));
    const actor=value(event,["actor_id","staff_id","requester_id","actor"],"Demo actor");
    const offset=value(event,["offset_ms"],null);
    const when=typeof offset==="number"?"+"+(offset/1000).toFixed(0)+" s run time":value(event,["occurred_at","timestamp","created_at","elapsed_seconds"],"Synthetic time");
    meta.className="event-meta";meta.textContent=phone+" · "+actor+" · "+text(when);li.append(title,meta);list.append(li);
  }
  $("foundry-status").textContent=!data.foundry?"OFFLINE: Foundry is not enabled. This is not a live fleet demonstration.":data.foundry.outcomes.some(r=>r.status==="completed")?"Live Foundry responses shown below for their associated events.":"Foundry enabled; no completed agent responses yet. Check queued, failed, or unavailable statuses below.";
  if(data.foundry){const list=$("foundry-results");list.replaceChildren();for(const result of data.foundry.outcomes.slice(-80).reverse()){const li=document.createElement("li");li.textContent="Run "+result.run_id+" · event "+result.sequence+" · "+result.agent+" · "+result.status+(result.detail?" · "+result.detail:"");list.append(li)}}
}
async function refresh(){try{const response=await fetch("/api/state",{cache:"no-store"});if(!response.ok)throw new Error("State request failed ("+response.status+").");render(await response.json());setMessage("Synthetic stream state refreshed.");}catch(error){setMessage("Dashboard unavailable: "+error.message)}}
async function post(path,payload={}){const response=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});const result=await response.json();if(!response.ok)throw new Error(result.error||"Request failed ("+response.status+").");return result}
$("start").addEventListener("click",async()=>{const minutes=Number($("duration").value);if(!Number.isInteger(minutes)||minutes<1||minutes>60){setMessage("Enter a whole-number duration from 1 to 60 minutes.");return}try{const result=await post("/api/start",{duration_seconds:minutes*60});render(result);setMessage("Synthetic run started for "+minutes+" minutes.");}catch(error){setMessage("Start failed: "+error.message)}});
$("stop").addEventListener("click",async()=>{try{render(await post("/api/stop"));setMessage("Synthetic run stopped.");}catch(error){setMessage("Stop failed: "+error.message)}});
refresh();setInterval(refresh,2000);
</script>
</body>
</html>"""


def _jsonable(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    return value


def _default_database():
    directory = Path(tempfile.gettempdir()).resolve()
    if any("onedrive" in part.lower() for part in directory.parts):
        raise ValueError("Select an unsynchronized database directory with --db")
    return directory / ("numberguard-demo-" + uuid.uuid4().hex + ".sqlite3")


class DashboardHandler(BaseHTTPRequestHandler):
    stream = None
    delivery = None

    def _send(self, status, body, content_type="application/json; charset=utf-8"):
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            "connect-src 'self'; img-src 'self' data:",
        )
        self.end_headers()
        self.wfile.write(encoded)

    def _state(self):
        state = {
            "status": _jsonable(self.stream.status()),
            "events": _jsonable(self.stream.list_events()),
            "numbers": _jsonable(self.stream.list_numbers()),
        }
        if self.delivery is not None:
            self.delivery.submit(self.stream.list_events())
            state["foundry"] = {"outcomes": self.delivery.snapshot()}
        return state

    def _safe_host(self):
        if self.delivery is None:
            return True
        host = self.headers.get("Host", "")
        allowed = {f"127.0.0.1:{self.server.server_port}",
                   f"localhost:{self.server.server_port}"}
        origin = self.headers.get("Origin")
        return host in allowed and (origin is None or origin in {f"http://{h}" for h in allowed})

    def _request_body(self):
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,5}", length):
            raise ValueError("A bounded JSON request body is required.")
        size = int(length)
        if size > MAX_REQUEST_BYTES:
            raise ValueError("Request body exceeds the allowed size.")
        raw = self.rfile.read(size)
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("JSON request body must be an object.")
        return value

    def _reject_post(self, status, message):
        length = self.headers.get("Content-Length", "")
        if re.fullmatch(r"[0-9]{1,5}", length) and int(length) <= MAX_REQUEST_BYTES:
            self.connection.settimeout(2)
            try:
                self.rfile.read(int(length))
            except OSError:
                self.close_connection = True
                return
        self._send(status, json.dumps({"error": message}))

    def do_GET(self):
        if not self._safe_host():
            self._send(403, json.dumps({"error": "Invalid local origin."}))
            return
        if self.path == "/":
            self._send(200, HTML, "text/html; charset=utf-8")
            return
        if self.path == "/favicon.ico":
            self._send(204, "", "image/x-icon")
            return
        if self.path != "/api/state":
            self._send(404, json.dumps({"error": "Not found."}))
            return
        try:
            self._send(200, json.dumps(self._state(), ensure_ascii=True))
        except (OSError, sqlite3.Error) as error:
            self._send(503, json.dumps({"error": f"Simulation storage unavailable: {error}"}))

    def do_POST(self):
        if not self._safe_host():
            self._reject_post(403, "Invalid local origin.")
            return
        if self.headers.get("Content-Type", "").strip().lower() != "application/json":
            self._reject_post(415, "Content-Type must be application/json.")
            return
        origin = self.headers.get("Origin")
        allowed = {f"http://127.0.0.1:{self.server.server_port}",
                   f"http://localhost:{self.server.server_port}"}
        if origin is not None and origin not in allowed:
            self._reject_post(403, "Invalid local origin.")
            return
        if self.path not in ("/api/start", "/api/stop"):
            self._send(404, json.dumps({"error": "Not found."}))
            return
        try:
            payload = self._request_body()
            if self.path == "/api/start":
                if set(payload) - {"duration_seconds"}:
                    raise ValueError("Unexpected start fields.")
                duration = payload.get("duration_seconds")
                if duration is not None and (type(duration) is not int or not 60 <= duration <= 3600):
                    raise ValueError("Duration must be between 60 and 3600 seconds.")
                self.stream.start(duration_seconds=duration)
            else:
                if payload:
                    raise ValueError("Stop does not accept request fields.")
                self.stream.stop()
            self._send(200, json.dumps(self._state(), ensure_ascii=True))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
            self._send(400, json.dumps({"error": str(error)}))
        except RuntimeError as error:
            self._send(409, json.dumps({"error": str(error)}))
        except (OSError, sqlite3.Error) as error:
            self._send(503, json.dumps({"error": f"Simulation storage unavailable: {error}"}))

    def log_message(self, format, *args):
        print("NumberGuard demo HTTP:", format % args)


def parser():
    result = argparse.ArgumentParser(description="Local synthetic carrier operations dashboard")
    result.add_argument("--db", type=Path, help="SQLite path for synthetic-only demo state")
    result.add_argument("--host", default="127.0.0.1", help="listener address (loopback only by default)")
    result.add_argument("--port", type=int, default=8000, help="HTTP listener port")
    result.add_argument(
        "--allow-remote", action="store_true",
        help="permit a non-loopback listener; use only behind separately enforced authentication and network controls",
    )
    result.add_argument("--foundry", action="store_true",
                        help="opt in to sending synthetic event summaries to configured Foundry agents")
    result.add_argument("--foundry-endpoint", default=os.environ.get("NUMBERGUARD_FOUNDRY_ENDPOINT"),
                        help="Foundry project endpoint (or NUMBERGUARD_FOUNDRY_ENDPOINT)")
    result.add_argument("--foundry-auth", choices=("az-accounts", "azure-cli", "managed-identity"), default="az-accounts",
                        help="Foundry token source (default: az-accounts; no fallback)")
    for role in ("authentication", "social-engineering", "insider-collusion", "customer-alert"):
        variable = role.replace("-", "_").upper()
        result.add_argument(f"--foundry-{role}-agent", default=os.environ.get(
            f"NUMBERGUARD_FOUNDRY_{variable}_AGENT", f"numberguard-{role}"))
        result.add_argument(f"--foundry-{role}-version", default=os.environ.get(
            f"NUMBERGUARD_FOUNDRY_{variable}_VERSION", "1"))
    return result


def _foundry_client(args):
    from numberguard.foundry import FoundryClient, ROLES, az_token, azure_cli_token, managed_identity_token
    agents = {role: (getattr(args, f"foundry_{role.replace('-', '_')}_agent"),
                     getattr(args, f"foundry_{role.replace('-', '_')}_version")) for role in ROLES}
    providers = {"az-accounts": az_token, "azure-cli": azure_cli_token,
                 "managed-identity": managed_identity_token}
    return FoundryClient(args.foundry_endpoint, agents, token_provider=providers[args.foundry_auth])


def main(argv=None):
    args = parser().parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser().error("--port must be between 1 and 65535")
    if args.host not in ("127.0.0.1", "::1") and not args.allow_remote:
        parser().error("Non-loopback listeners require --allow-remote.")
    if args.host not in ("127.0.0.1", "::1") and args.allow_remote:
        print("WARNING: unauthenticated synthetic demo listener; enforce network and identity controls externally.")
    delivery = None
    if args.foundry:
        if args.host != "127.0.0.1" or args.allow_remote:
            parser().error("Foundry mode requires the local 127.0.0.1 listener.")
        if not args.foundry_endpoint:
            parser().error("Foundry mode requires --foundry-endpoint or NUMBERGUARD_FOUNDRY_ENDPOINT.")
        from numberguard.foundry import Delivery
        try:
            delivery = Delivery(_foundry_client(args))
        except ValueError as error:
            parser().error(str(error))
    try:
        database = args.db.resolve() if args.db else _default_database()
    except ValueError as error:
        parser().error(str(error))
    if any("onedrive" in part.lower() for part in database.parts):
        parser().error("SQLite state must not be stored in a synchronized directory.")
    if not database.parent.is_dir():
        parser().error("The SQLite parent directory must already exist.")
    if database.exists():
        parser().error("The demo database path must be new; choose a fresh path.")
    create_database(database)
    stream = StreamService(database)
    DashboardHandler.stream = stream
    DashboardHandler.delivery = delivery
    server = HTTPServer((args.host, args.port), DashboardHandler)
    if delivery is not None:
        server.timeout = 1
    print(f"NumberGuard synthetic demo listening at http://{args.host}:{args.port}/")
    print(f"Synthetic database: {database}")
    try:
        if delivery is None:
            server.serve_forever()
        else:
            while True:
                server.handle_request()
                DashboardHandler.stream.status()
                delivery.submit(stream.list_events())
    except KeyboardInterrupt:
        print("\nStopping local demo server.")
    finally:
        server.server_close()
        if delivery is not None and not delivery.close():
            raise RuntimeError("Foundry delivery worker did not stop; leaving the database open.")
        stream.close()


if __name__ == "__main__":
    main()
