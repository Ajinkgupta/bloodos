#!/usr/bin/env python3
"""BloodOS in a browser: one QEMU machine, its serial console shown on http://localhost:8080.

Listens on localhost only. Whoever can open the page controls the virtual machine, which
can reach the network this host can reach. Files are kept in build/disk.img.
"""
import http.server, os, pathlib, subprocess, sys, threading, time

ROOT = pathlib.Path(__file__).resolve().parents[1]
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
cond, log, vm = threading.Condition(), bytearray(), None


def machine():
    """Keep a VM running; `reboot` and `shutdown` both start a fresh one."""
    global vm
    while True:
        vm = subprocess.Popen(
            ["qemu-system-x86_64", "-M", "q35", "-cpu", "max", "-m", "256", "-cdrom", str(ROOT / "build/bloodos.iso"),
             "-display", "none", "-serial", "stdio", "-monitor", "none", "-nic", "user,model=virtio-net-pci",
             "-drive", f"file={ROOT / 'build/disk.img'},format=raw,if=virtio", "-no-reboot"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        while data := os.read(vm.stdout.fileno(), 4096):
            with cond:
                log.extend(data)
                cond.notify_all()
        vm.wait()
        with cond:
            log.extend(b"\r\n[machine stopped, starting again]\r\n")
            cond.notify_all()
        time.sleep(1)


PAGE = """<!doctype html><meta charset=utf-8><title>BloodOS</title>
<meta name=viewport content="width=device-width,initial-scale=1">
<style>
body{margin:0;background:#120c0d;color:#eadfdc;font:15px/1.45 ui-monospace,Menlo,Consolas,monospace;height:100dvh;display:flex;flex-direction:column}
header{padding:10px 16px;border-bottom:1px solid #3a2326;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
b{color:#ff6b6b;margin-right:12px}
button{background:#24171a;color:inherit;border:1px solid #4d2d31;border-radius:4px;padding:5px 10px;font:inherit;cursor:pointer}
button:hover,button:focus-visible{border-color:#ff6b6b}
pre{margin:0;padding:16px;flex:1;overflow:auto;white-space:pre-wrap;word-break:break-word;outline:none}
pre::after{content:"\\2588";color:#ff6b6b}
</style>
<header><b>BloodOS</b></header><pre id=t tabindex=0 aria-label="BloodOS serial console"></pre>
<script>
const t=document.getElementById('t'),h=document.querySelector('header');let s='',q=Promise.resolve();
const send=x=>q=q.then(()=>fetch('key',{method:'POST',headers:{'X-BloodOS':'1'},body:x})).catch(()=>{});
for(const c of ['help','status','ps','ls','date','net','net ping 10.0.2.2','net get http://example.com/','write /notes/hi still here after reboot','cat /notes/hi','reboot','hash speed','attack all','bloodctl agent create dev','bloodctl agent start dev','bloodctl agent inspect dev','bloodctl agent logs dev']){const b=document.createElement('button');
b.textContent=c;b.onclick=()=>{send(c+'\\r');t.focus()};h.append(b)}
function put(x){for(const c of x){if(c=='\\b')s=s.slice(0,-1);else if(c!='\\r')s+=c}
s=s.slice(-60000);const end=t.scrollHeight-t.scrollTop-t.clientHeight<40;t.textContent=s;if(end)t.scrollTop=t.scrollHeight}
t.onkeydown=e=>{if(e.metaKey||e.altKey)return;let k=e.key;
if(k=='Enter')k='\\r';else if(k=='Backspace')k='\\x7f';else if(e.ctrlKey&&k=='c'&&!String(getSelection()))k='\\x03';
else if(e.ctrlKey||k.length>1)return;e.preventDefault();send(k)};
t.onpaste=e=>{e.preventDefault();send(e.clipboardData.getData('text').replace(/\\n/g,'\\r'))};
(async()=>{let at=0;for(;;){try{const r=await fetch('out?'+at);at=+r.headers.get('X-At');put(await r.text())}
catch{await new Promise(r=>setTimeout(r,1000))}}})();t.focus();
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
        path, _, query = self.path.partition("?")
        if path == "/":
            return self.reply(PAGE.encode(), "text/html; charset=utf-8")
        if path == "/out" and query.isdigit():
            at = min(int(query), len(log))
            with cond:
                cond.wait_for(lambda: len(log) > at, 20)
                data = bytes(log[at:])
            return self.reply(data.decode("utf-8", "replace").encode(), X_At=str(at + len(data)))
        self.send_error(404)

    def do_POST(self):
        # The custom header cannot be sent by another site without a CORS preflight, which we never grant.
        size = int(self.headers.get("Content-Length") or 0)
        if self.path != "/key" or self.headers.get("X-BloodOS") != "1" or size > 4096:
            return self.send_error(403)
        data = self.rfile.read(size)
        for i in range(0, len(data), 16):
            vm.stdin.write(data[i:i + 16])
            vm.stdin.flush()
        self.reply(b"")

    def log_message(self, *a):
        pass


threading.Thread(target=machine, daemon=True).start()
print(f"BloodOS console: http://localhost:{PORT}", flush=True)
try:
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
finally:
    vm.kill()
