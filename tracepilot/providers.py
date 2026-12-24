"""Operator-configured chat transport. No access from investigated systems or model output."""
import http.client
import json
import math
import os
import re
from time import perf_counter, sleep
from urllib.parse import urlsplit

MODES = ("gemini", "openai", "local")
SERVICES = {"gemini": "Google Gemini API", "openai": "configured HTTPS chat endpoint",
            "local": "unverified loopback gateway", "stub": "scripted stub"}
OUTPUT_LIMIT = 1536
REQUEST_LIMIT = 48000
CONFIG = {"max_tokens": OUTPUT_LIMIT, "response_format": {"type":"json_object"}}


def _unique(pairs):
    result = {}
    for k,v in pairs:
        if k in result:
            raise ValueError("Duplicate JSON key")
        result[k] = v
    return result


def _invalid_constant(_):
    raise ValueError("Nonfinite JSON number")


def strict_json(body):
    return json.loads(body, object_pairs_hook=_unique, parse_constant=_invalid_constant)


def configured_secret_in(value):
    names = ("GEMINI_API_KEY", "TRACEPILOT_API_KEY", "TRACEPILOT_LOCAL_KEY",
             "TRACEPILOT_API_TOKEN", "TRACEPILOT_OTLP_TOKEN", "TRACEPILOT_PROMETHEUS_TOKEN")
    return any(key in value for name in names if (key := os.getenv(name)))


def safe_model(value):
    return (isinstance(value,str) and re.fullmatch(r"[A-Za-z0-9._:/-]{1,100}",value)
            and not configured_secret_in(value)
            and not re.search(r"(?i)(sk-|AIza|bearer|secret|password|token=|ghp_)",value))


def endpoint(mode):
    if mode == "gemini":
        return ("generativelanguage.googleapis.com",443,
                "/v1beta/openai/chat/completions","GEMINI_API_KEY")
    if mode == "local":
        port = os.getenv("TRACEPILOT_LOCAL_PORT","")
        if not re.fullmatch("[0-9]{1,5}",port) or not 1 <= int(port) <= 65535:
            raise ValueError("Set TRACEPILOT_LOCAL_PORT to an authorized loopback port")
        return "127.0.0.1",int(port),"/v1/chat/completions","TRACEPILOT_LOCAL_KEY"
    if mode == "openai":
        # Only the operator supplies the base, never the model or the adapter.
        url = os.getenv("TRACEPILOT_BASE_URL","")
        if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[1-9][0-9]{0,4})?(?:/[\w-]+)*/?",url):
            raise ValueError("Expected a configured HTTPS base without query, userinfo or fragment")
        base = urlsplit(url)
        return (base.hostname,base.port or 443,base.path.rstrip("/")+"/chat/completions",
                "TRACEPILOT_API_KEY")
    raise ValueError("Network disabled")


def timeout():
    value=os.getenv("TRACEPILOT_TIMEOUT_SECONDS","15")
    if not re.fullmatch("[0-9]{1,2}",value) or not 1 <= int(value) <= 30:
        raise ValueError("Expected 1 to 30 seconds")
    return int(value)


def settings(mode):
    if mode=="offline":
        return None
    if mode=="stub":
        return "scripted"
    endpoint(mode)
    timeout()
    model=os.getenv("TRACEPILOT_MODEL","").strip()
    if not safe_model(model):
        raise ValueError("Set TRACEPILOT_MODEL to an authorized model ID")
    return model


class MissingKey(Exception):
    pass


class ResponseStatus(Exception):
    pass


def request(mode,body):
    host,port,path,key_name = endpoint(mode)
    key = os.getenv(key_name)
    if not key and mode != "local":
        raise MissingKey()
    cls = http.client.HTTPConnection if mode=="local" else http.client.HTTPSConnection
    conn = cls(host,port,timeout=timeout())
    headers = {"Content-Type":"application/json"}
    if key:
        headers["Authorization"]="Bearer "+key
    try:
        conn.request("POST",path,json.dumps(body).encode(),headers)
        res=conn.getresponse()
        if res.status!=200:
            raise ResponseStatus(res.status)
        payload=res.read(131073)
        if len(payload)>131072:
            raise ValueError("Response too large")
        return strict_json(payload)
    finally:
        conn.close()


def price(prompt,completion):
    if prompt is None or completion is None:
        return None
    try:
        rates=[float(os.environ["TRACEPILOT_"+k+"_USD_PER_MILLION"]) for k in ("INPUT","OUTPUT")]
        cost=(rates[0]*prompt+rates[1]*completion)/1_000_000
        if min(rates) >= 0 and all(map(math.isfinite,[*rates,cost])):
            return cost
    except (KeyError,ValueError,OverflowError):
        pass
    return None


def accounting(call,reply,mode):
    usage=reply.get("usage")
    if not isinstance(usage,dict):
        usage={}
    for field in ("prompt_tokens","completion_tokens","total_tokens"):
        if type(usage.get(field)) is int and 0 <= usage[field] < 10**10:
            call[field]=usage[field]
    version=reply.get("model")
    if safe_model(version):
        call["returned_model"]=version
    p,c=call.get("prompt_tokens"),call.get("completion_tokens")
    if p is not None and c is not None:
        if call["total_tokens"] is None:
            call["total_tokens"]=p+c
        if call["total_tokens"] != p+c:
            call["total_tokens"]=None
            call["usage_inconsistent"]=True
        elif mode in MODES:
            call["estimated_usd"]=price(p,c)


def invoke(client, context, system, validate, send, retry=False):
    """Charge attempts, including transient HTTP responses, to a shared hard cap."""
    if client.mode=="offline" or len(client.calls)>=client.limit:
        return None
    content=json.dumps(context,sort_keys=True,separators=(",",":"))
    body=dict(model=client.model, messages=[dict(role="system",content=system),
              dict(role="user",content=content)],**CONFIG)
    serialized = json.dumps(body)
    if client.mode in MODES and configured_secret_in(serialized):
        client.skip = "unsafe_context"
        return None
    if len(serialized.encode()) > REQUEST_LIMIT:
        client.skip="input_budget"
        return None
    for attempt in range(2 if retry else 1):
        call=dict(status="unavailable", total_tokens=None, returned_model=None,
                  estimated_usd=None, retry=bool(attempt), input=json.loads(content))
        client.calls.append(call)
        start=perf_counter()
        try:
            reply=client.transport(body) if client.mode=="stub" else send(client.mode,body)
            accounting(call,reply,client.mode)
            choices=reply["choices"]
            if not isinstance(choices,list) or len(choices)!=1 or choices[0].get("finish_reason") not in (None,"stop"):
                raise ValueError("No complete single choice")
            msg=choices[0]["message"]
            if msg.get("tool_calls") or msg.get("function_call") or msg.get("refusal"):
                raise ValueError("Unexpected action")
            plan=strict_json(msg["content"])
            result=validate(plan,call)
            call["status"]="accepted" if result else "rejected"
            return result
        except MissingKey:
            client.calls.pop()
            client.skip="missing_key"
            return None
        except ResponseStatus as exc:
            call["http_status"]=exc.args[0]
            call["status"]="http_error"
            if not (retry and not attempt and exc.args[0] in (429,503)
                    and len(client.calls)<client.limit):
                return None
        except (OSError,ValueError,KeyError,IndexError,TypeError,AttributeError,
                RecursionError,http.client.HTTPException,OverflowError):
            call["status"]="request_or_format_error"
            return None
        finally:
            call["duration_ms"]=round(1000*(perf_counter()-start),3)
        sleep(1)
    return None


def manifest(client):
    calls=client.calls
    def total(k):
        return sum(c[k] for c in calls) if all(c.get(k) is not None for c in calls) else None
    accepted=sum(x["status"]=="accepted" for x in calls)
    failures=[c["status"] for c in calls if c["status"]!="accepted"]
    if client.skip:
        failures.append(client.skip)
    live=client.mode in MODES
    if client.mode=="stub":
        execution="scripted"
    elif accepted:
        execution="loopback_unverified" if client.mode=="local" else "provider_response"
    else:
        execution="fallback" if failures else "offline_rules"
    return dict(mode=client.mode, execution=execution, requested_model=client.model, seed=None,
                model_calls=len(calls), provider_attempts=len(calls) if live else 0,
                simulated_calls=len(calls) if client.mode=="stub" else 0,
                accepted_choices=accepted, failed_attempts=failures, request_budget=client.limit if client.mode!="offline" else 0,
                service=SERVICES.get(client.mode,"none") if calls else "none",
                timeout_seconds=timeout() if live else None, model_config=CONFIG if calls else {},
                prompt_tokens=total("prompt_tokens"),completion_tokens=total("completion_tokens"),
                total_tokens=total("total_tokens"), estimated_usd=total("estimated_usd") if live else 0,
                calls=calls)
