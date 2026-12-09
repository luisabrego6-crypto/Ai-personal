import os
import socket
from urllib.parse import urlencode, urljoin
import requests
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

app = FastAPI()

LLM_API_URL = os.environ.get("LLM_API_URL", "http://localhost:11434/api/chat")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
MODEL = os.environ.get("LLM_MODEL", "qwen2.5-coder:7b")


# --- 1. Deterministic Tools ---

def build_api_url(base_url: str, endpoint: str, params: dict = None) -> str:
    """Safely constructs a full URL or API endpoint."""
    full_url = urljoin(base_url.rstrip("/") + "/", endpoint.lstrip("/"))
    if params:
        full_url += "?" + urlencode(params)
    return full_url


def get_internal_ref(module_name: str) -> str:
    """Maps project modules to internal file, Redis, or service references."""
    registry = {
        "api_gateway": "src/api_gateway.py -> app.router",
        "redis_queue": "redis://localhost:6379/0 (channel: agent_tasks)",
        "executor": "src/agents/executor.py -> execute_order()",
        "researcher": "src/agents/researcher.py -> fetch_signals()",
    }
    return registry.get(module_name.lower(), f"Reference '{module_name}' not found in registry.")


def wifi_helper(action: str, ssid: str = "", password: str = "") -> str:
    """Checks live Internet/DNS connectivity or generates a Wi-Fi config string."""
    if action == "check":
        try:
            with socket.create_connection(("8.8.8.8", 53), timeout=3):
                pass
            socket.gethostbyname("google.com")
            return "Internet & DNS Status: ONLINE (Connected and resolving properly)."
        except OSError as e:
            return f"Network/DNS Issue Detected: {e}"
    elif action == "generate":
        return f"WIFI:T:WPA;S:{ssid};P:{password};;"
    return "Invalid action. Use 'check' or 'generate'."


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "build_api_url",
            "description": "Generate a valid URL or API endpoint with optional query parameters.",
            "parameters": {
                "type": "object",
                "properties": {
                    "base_url": {"type": "string"},
                    "endpoint": {"type": "string"},
                    "params": {"type": "object"},
                },
                "required": ["base_url", "endpoint"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_internal_ref",
            "description": "Look up internal code file paths, modules, or Redis references.",
            "parameters": {
                "type": "object",
                "properties": {"module_name": {"type": "string"}},
                "required": ["module_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "wifi_helper",
            "description": "Check live Internet/DNS connectivity or generate a Wi-Fi config string.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["check", "generate"]},
                    "ssid": {"type": "string"},
                    "password": {"type": "string"},
                },
                "required": ["action"],
            },
        },
    },
]

TOOL_MAP = {
    "build_api_url": build_api_url,
    "get_internal_ref": get_internal_ref,
    "wifi_helper": wifi_helper,
}


# --- 2. Lightweight Chat UI ---

HTML_UI = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Internal AI Dev & Link Builder</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: system-ui, -apple-system, sans-serif; }
  body { background: #0f1117; color: #e6edf3; display: flex; flex-direction: column; height: 100vh; }
  header { padding: 14px 20px; background: #161b22; border-bottom: 1px solid #30363d; font-weight: 600; display: flex; justify-content: space-between; align-items: center; }
  header span { color: #58a6ff; font-size: 0.85rem; }
  #clear-btn { background: #21262d; color: #c9d1d9; border: 1px solid #30363d; padding: 4px 10px; border-radius: 6px; cursor: pointer; font-size: 0.8rem; margin-left: 12px; }
  #clear-btn:hover { background: #30363d; }
  #chat { flex: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 14px; }
  .msg { max-width: 80%; padding: 12px 16px; border-radius: 10px; line-height: 1.5; white-space: pre-wrap; word-break: break-word; }
  .user { align-self: flex-end; background: #1f6feb; color: #fff; }
  .ai { align-self: flex-start; background: #161b22; border: 1px solid #30363d; }
  .copy-btn { display: inline-block; margin-top: 8px; padding: 4px 10px; font-size: 0.75rem; background: #21262d; color: #c9d1d9; border: 1px solid #30363d; border-radius: 5px; cursor: pointer; }
  .copy-btn:hover { background: #30363d; }
  form { display: flex; gap: 10px; padding: 14px 20px; background: #161b22; border-top: 1px solid #30363d; }
  input { flex: 1; padding: 12px; border-radius: 8px; border: 1px solid #30363d; background: #0d1117; color: #fff; outline: none; }
  button[type="submit"] { padding: 0 20px; border: none; border-radius: 8px; background: #238636; color: #fff; font-weight: 600; cursor: pointer; }
  button[type="submit"]:hover { background: #2ea043; }
  button[type="submit"]:disabled { background: #21262d; color: #8b949e; cursor: not-allowed; }
</style>
</head>
<body>
  <header>
    <div>Dev & Link Builder AI</div>
    <div>
      <span>Code • URLs • Endpoints • Internal Refs • Wi-Fi</span>
      <button id="clear-btn" type="button">Clear Chat</button>
    </div>
  </header>
  <div id="chat">
    <div class="msg ai">Ready. Ask me for Python code, API endpoints, URLs, internal file/Redis references, or Wi-Fi/Internet checks.</div>
  </div>
  <form id="form">
    <input id="input" type="text" placeholder="Type a request (e.g., 'Build an API endpoint for /rates' or 'Check Wi-Fi/Internet')..." autocomplete="off" required />
    <button id="send-btn" type="submit">Send</button>
  </form>
<script>
  const chat = document.getElementById('chat');
  const form = document.getElementById('form');
  const input = document.getElementById('input');
  const sendBtn = document.getElementById('send-btn');
  const clearBtn = document.getElementById('clear-btn');
  let history = [];

  function addMessage(text, sender) {
    const div = document.createElement('div');
    div.className = 'msg ' + sender;
    div.textContent = text;
    if (sender === 'ai') {
      const btn = document.createElement('button');
      btn.className = 'copy-btn';
      btn.textContent = 'Copy Output';
      btn.onclick = () => {
        navigator.clipboard.writeText(text);
        btn.textContent = 'Copied!';
        setTimeout(() => btn.textContent = 'Copy Output', 1500);
      };
      div.appendChild(document.createElement('br'));
      div.appendChild(btn);
    }
    chat.appendChild(div);
    chat.scrollTop = chat.scrollHeight;
    return div;
  }

  clearBtn.onclick = () => {
    history = [];
    chat.innerHTML = '<div class="msg ai">Chat cleared. Ready for a new request.</div>';
  };

  form.onsubmit = async (e) => {
    e.preventDefault();
    const prompt = input.value.trim();
    if (!prompt) return;

    addMessage(prompt, 'user');
    history.push({ role: 'user', content: prompt });
    input.value = '';
    sendBtn.disabled = true;

    const loadingDiv = document.createElement('div');
    loadingDiv.className = 'msg ai';
    loadingDiv.textContent = 'Thinking...';
    chat.appendChild(loadingDiv);
    chat.scrollTop = chat.scrollHeight;

    try {
      const res = await fetch('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ messages: history })
      });
      const data = await res.json();
      loadingDiv.remove();
      addMessage(data.reply, 'ai');
      history.push({ role: 'assistant', content: data.reply });
    } catch (err) {
      loadingDiv.textContent = 'Network error reaching FastAPI backend.';
    } finally {
      sendBtn.disabled = false;
      input.focus();
    }
  };
</script>
</body>
</html>
"""


# --- 3. API Routes ---

class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]


def call_llm(messages: list[dict], include_tools: bool = True) -> dict:
    headers = {"Content-Type": "application/json"}
    if LLM_API_KEY:
        headers["Authorization"] = f"Bearer {LLM_API_KEY}"

    payload = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
    }
    if include_tools:
        payload["tools"] = TOOLS

    res = requests.post(LLM_API_URL, json=payload, headers=headers, timeout=60)
    res.raise_for_status()
    return res.json()


@app.get("/", response_class=HTMLResponse)
def serve_ui():
    return HTML_UI


@app.get("/health")
def health_check():
    return {"status": "ok", "model": MODEL}


@app.post("/chat")
def chat_endpoint(req: ChatRequest):
    messages = [
        {
            "role": "system",
            "content": (
                "You are a fast internal developer assistant. Use your tools for URLs, "
                "API endpoints, internal references, and Wi-Fi tasks. Write clean, "
                "copy-ready code when asked for code."
            ),
        }
    ] + [m.model_dump() for m in req.messages]

    try:
        data = call_llm(messages, include_tools=True)
    except Exception as e:
        return {"reply": f"LLM endpoint error ({LLM_API_URL}): {e}"}

    msg = data.get("message", {})

    if msg.get("tool_calls"):
        messages.append(msg)
        for call in msg["tool_calls"]:
            fn_name = call.get("function", {}).get("name", "")
            args = call.get("function", {}).get("arguments", {})
            fn = TOOL_MAP.get(fn_name)
            if not fn:
                result = f"Error: Unknown tool '{fn_name}'."
            else:
                try:
                    result = fn(**args)
                except Exception as tool_err:
                    result = f"Error executing '{fn_name}': {tool_err}"

            messages.append({"role": "tool", "content": str(result)})

        try:
            final_data = call_llm(messages, include_tools=False)
            return {"reply": final_data.get("message", {}).get("content", "No response generated.")}
        except Exception as e:
            return {"reply": f"LLM endpoint error after tool call: {e}"}

    return {"reply": msg.get("content", "No response generated.")}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
