#!/usr/bin/env python3
"""BloodOS in a browser: one QEMU machine, its screen, keyboard and mouse on http://localhost:8080.

Listens on localhost only. Whoever can open the page controls the virtual machine, which
can reach the network this host can reach. Files are kept in build/disk.img. The serial console,
with kernel messages, is written to build/serial.log.
"""
import hashlib, http.server, json, os, pathlib, socket, subprocess, sys, tempfile, threading, time

ROOT = pathlib.Path(__file__).resolve().parents[1]
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
TMP = tempfile.TemporaryDirectory()

CODES = {"Enter": "ret", "Backspace": "backspace", "Tab": "tab", "Space": "spc", "Escape": "esc", "Minus": "minus",
         "Equal": "equal", "BracketLeft": "bracket_left", "BracketRight": "bracket_right", "Backslash": "backslash",
         "Semicolon": "semicolon", "Quote": "apostrophe", "Backquote": "grave_accent", "Comma": "comma", "Period": "dot",
         "Slash": "slash", "ShiftLeft": "shift", "ShiftRight": "shift_r", "ControlLeft": "ctrl", "ControlRight": "ctrl_r",
         "AltLeft": "alt", "CapsLock": "caps_lock", "PageUp": "pgup", "PageDown": "pgdn", "NumpadEnter": "ret"}
CODES |= {f"Key{c}": c.lower() for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"} | {f"Digit{d}": d for d in "0123456789"}
PLAIN = dict(zip("`-=[]\\;',./ \n", ["grave_accent", "minus", "equal", "bracket_left", "bracket_right", "backslash",
                                      "semicolon", "apostrophe", "comma", "dot", "slash", "spc", "ret"]))
SHIFTED = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./"))


class Machine:
    """A QEMU process that is started again whenever it stops, driven through QMP."""

    def __init__(self):
        self.lock, self.pos, self.size, self.p, self.io = threading.RLock(), None, (1280, 800), None, None
        threading.Thread(target=self.keep, daemon=True).start()

    def keep(self):
        path = f"{TMP.name}/qmp"
        while True:
            if os.path.exists(path):
                os.unlink(path)
            with self.lock:
                self.p = subprocess.Popen(
                    ["qemu-system-x86_64", "-M", "q35", "-cpu", "max", "-m", "256", "-cdrom", str(ROOT / "build/bloodos.iso"),
                     "-display", "none", "-vga", "std", "-serial", f"file:{ROOT}/build/serial.log", "-monitor", "none",
                     "-qmp", f"unix:{path},server,nowait", "-nic", "user,model=virtio-net-pci",
                     "-drive", f"file={ROOT}/build/disk.img,format=raw,if=virtio", "-no-reboot"])
                for _ in range(100):
                    if os.path.exists(path):
                        break
                    time.sleep(0.05)
                s = socket.socket(socket.AF_UNIX)
                s.connect(path)
                self.io, self.pos = s.makefile("rw"), None
                self.io.readline()
                self.ask("qmp_capabilities")
            self.p.wait()
            time.sleep(1)

    def ask(self, command, **arguments):
        with self.lock:
            try:
                self.io.write(json.dumps({"execute": command, "arguments": arguments}) + "\n")
                self.io.flush()
                while line := self.io.readline():
                    answer = json.loads(line)
                    if "return" in answer or "error" in answer:
                        return "return" in answer
            except (OSError, ValueError, AttributeError):
                pass
            return False

    def send(self, *events):
        self.ask("input-send-event", events=list(events))

    def key(self, code, down):
        self.send({"type": "key", "data": {"down": down, "key": {"type": "qcode", "data": code}}})

    def type(self, text):
        for c in text:
            shift = c in SHIFTED or c.isupper()
            c = SHIFTED.get(c, c.lower())
            code = PLAIN.get(c, c if c.isascii() and c.isalnum() else None)
            if code:
                for k, down in ([("shift", True)] if shift else []) + [(code, True), (code, False)] + ([("shift", False)] if shift else []):
                    self.key(k, down)
                time.sleep(0.01)

    def move(self, x, y):
        """The guest has a relative mouse: remember where its pointer is, and start from a corner."""
        with self.lock:
            if self.pos is None:
                self.pos = (self.size[0] * 2, self.size[1] * 2)
                self.move(-1, -1)
                self.pos = (0, 0)
            while self.pos != (x, y):
                d = [max(-100, min(100, b - a)) for a, b in zip(self.pos, (x, y))]
                self.send(*[{"type": "rel", "data": {"axis": a, "value": v}} for a, v in zip("xy", d) if v])
                self.pos = (self.pos[0] + d[0], self.pos[1] + d[1])
                time.sleep(0.004)

    def picture(self):
        path = f"{TMP.name}/screen.png"
        with self.lock:
            if not self.ask("screendump", filename=path, format="png"):
                return b""
            data = pathlib.Path(path).read_bytes()
        if len(data) > 24:
            self.size = (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"))
        return data


PAGE = """<!doctype html><meta charset=utf-8><title>BloodOS</title>
<meta name=viewport content="width=device-width,initial-scale=1">
<style>
body{margin:0;background:#0b0708;color:#eadfdc;font:14px/1.4 ui-monospace,Menlo,Consolas,monospace;min-height:100dvh;display:flex;flex-direction:column}
header{padding:8px 12px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
b{color:#ff6b6b;margin-right:8px}
button{background:#24171a;color:inherit;border:1px solid #4d2d31;border-radius:4px;padding:5px 10px;font:inherit;cursor:pointer}
button:hover,button:focus-visible{border-color:#ff6b6b}
#s{display:block;margin:0 auto;width:min(100%,1280px);height:auto;aspect-ratio:1280/800;background:#120c0d;cursor:none;outline:none;touch-action:none}
</style>
<header><b>BloodOS</b></header><img id=s tabindex=0 draggable=false alt="BloodOS screen">
<script>
const s=document.getElementById('s'),h=document.querySelector('header');let q=Promise.resolve(),wait=null;
const send=(p,x)=>q=q.then(()=>fetch(p,{method:'POST',headers:{'X-BloodOS':'1'},body:JSON.stringify(x)})).catch(()=>{});
for(const c of ['help','status','ps','hash speed','scrape text https://example.com/','scrape links https://en.wikipedia.org/wiki/Operating_system','net ping 10.0.2.2','attack all']){
const b=document.createElement('button');b.textContent=c;b.onclick=()=>{send('type',c+'\\n');s.focus()};h.append(b)}
const at=e=>{const r=s.getBoundingClientRect();return[Math.round((e.clientX-r.left)*(s.naturalWidth||1280)/r.width),Math.round((e.clientY-r.top)*(s.naturalHeight||800)/r.height)]};
s.onpointermove=e=>{const first=!wait;wait=at(e);if(first)q=q.then(()=>{const p=wait;wait=null;return p&&fetch('move',{method:'POST',headers:{'X-BloodOS':'1'},body:JSON.stringify(p)})}).catch(()=>{})};
s.onpointerdown=e=>{e.preventDefault();s.focus();s.setPointerCapture(e.pointerId);send('move',at(e));send('button',true)};
s.onpointerup=e=>{send('move',at(e));send('button',false)};
s.onpointerenter=()=>send('home',0);
s.onkeydown=s.onkeyup=e=>{if(e.metaKey||(e.ctrlKey&&e.code=='KeyV'))return;e.preventDefault();send('key',[e.code,e.type=='keydown'])};
s.onblur=()=>{for(const k of ['ShiftLeft','ControlLeft','AltLeft'])send('key',[k,false])};
document.onpaste=e=>send('type',e.clipboardData.getData('text'));
(async()=>{let n='';for(;;){try{const r=await fetch('screen?'+n);n=r.headers.get('X-Seen');const b=await r.blob();
if(b.size){const u=URL.createObjectURL(b);await new Promise(d=>{s.onload=s.onerror=d;s.src=u});URL.revokeObjectURL(u)}}
catch{await new Promise(r=>setTimeout(r,1000))}}})();s.focus();
</script>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def reply(self, body, kind="text/plain; charset=utf-8", **headers):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, _, seen = self.path.partition("?")
        if path == "/":
            return self.reply(PAGE.encode(), "text/html; charset=utf-8")
        if path == "/screen":
            # Answer when the picture differs from the one the page has, or after ten seconds.
            end = time.time() + 10
            while True:
                data = vm.picture()
                now = hashlib.sha256(data).hexdigest()[:16]
                if data and now != seen:
                    return self.reply(data, "image/png", X_Seen=now)
                if time.time() > end:
                    return self.reply(b"", X_Seen=seen)
                time.sleep(0.08)
        self.send_error(404)

    def do_POST(self):
        # The custom header cannot be sent by another site without a CORS preflight, which we never grant.
        size = int(self.headers.get("Content-Length") or 0)
        if self.headers.get("X-BloodOS") != "1" or size > 8192:
            return self.send_error(403)
        try:
            x = json.loads(self.rfile.read(size))
            if self.path == "/key" and x[0] in CODES:
                vm.key(CODES[x[0]], bool(x[1]))
            elif self.path == "/type":
                vm.type(str(x))
            elif self.path == "/move":
                vm.move(max(0, min(vm.size[0] - 1, int(x[0]))), max(0, min(vm.size[1] - 1, int(x[1]))))
            elif self.path == "/button":
                vm.send({"type": "btn", "data": {"button": "left", "down": bool(x)}})
            elif self.path == "/home":
                vm.pos = None
        except (ValueError, TypeError, IndexError, KeyError):
            return self.send_error(400)
        self.reply(b"")

    def log_message(self, *a):
        pass


vm = Machine()
print(f"BloodOS: http://localhost:{PORT}", flush=True)
try:
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
finally:
    vm.p.kill()
