#!/usr/bin/env python3
"""Boot BloodOS in QEMU and drive it over the serial console, as a user would.

    boot_test.py [bios] [uefi] [panic] [trap] [agents] [bench] [disk] [crash] [net] [https] [gui]     (default: all, two at a time)
"""
import concurrent.futures, hashlib, http.server, json, os, pathlib, random, re, socket, ssl, subprocess, sys, tempfile, threading, time, urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
OVMF = os.environ.get("OVMF", "/usr/share/ovmf/OVMF.fd")


class VM:
    def __init__(self, iso, *extra, memory="256", nic="none", vga="none"):
        self.p = subprocess.Popen(
            ["qemu-system-x86_64", "-M", "q35", "-cpu", "max", "-m", memory, "-cdrom", str(ROOT / iso),
             "-display", "none", "-serial", "stdio", "-monitor", "none", "-nic", nic, "-vga", vga, "-no-reboot", *extra],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.text, self.at = "", 0
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        while data := os.read(self.p.stdout.fileno(), 4096):
            self.text += data.decode("utf-8", "replace").replace("\r", "")

    def expect(self, pattern, timeout=10):
        end = time.time() + timeout
        while True:
            dead = self.p.poll() is not None
            if m := re.compile(pattern, re.M).search(self.text, self.at):
                self.at = m.end()
                return m
            if dead or time.time() > end:
                raise AssertionError(f"no {pattern!r}{' (machine stopped)' if dead else ''} in:\n{self.text[-2500:]}")
            time.sleep(0.02)

    def run(self, line, *patterns, timeout=10):
        self.p.stdin.write(line.encode() + b"\r")
        self.p.stdin.flush()
        return [self.expect(p, timeout) for p in patterns] + [self.expect(r"^bloodos:~\$ ", timeout)]

    def close(self):
        self.p.kill()
        self.p.wait()
        try:
            self.p.stdin.close()
        except BrokenPipeError:
            pass


def session(vm):
    vm.expect("Hello from BloodOS", 25)
    vm.expect(r"\] map:\n(.*usable\n|.*\n)+?\[memory\] usable \d+ MiB, allocator self-test ok")
    vm.expect(r"\[kernel\] ready in \d+ ms")
    vm.expect(r"^bloodos:~\$ ")
    vm.run("status", r"^SYSTEM +online", r"^PROCESSES 2$")
    vm.run("hello one two", r"^Hello from user mode, pid \d+", "^  arg: one$", "^  arg: two$")
    vm.run("write /tmp/note some text", )
    vm.run("cat /tmp/note", "^some text$")
    vm.run("ls", r"/tmp/note$", r"/system/bin/init$")
    vm.run("rm /tmp/note")
    vm.run("cat /tmp/note", "not found")
    vm.run("rm /system/bin/sh", "permission denied")
    vm.run("nonsense", "unknown command")
    vm.run("heap", "^heap: ok$", timeout=20)
    vm.run("hash speed", r"^sha256 \d+ MiB/s$", r"^blake3 \d+ MiB/s$")
    # Preemption: two programs that never yield, and the shell still answers.
    vm.run("spin &", r"^\[\d+\]")
    pid = vm.run("spin &", r"^\[(\d+)\]")[0].group(1)
    vm.run("ps", r"running .*spin\n.*running .*spin")
    vm.run(f"kill {pid}")
    vm.run(f"kill {int(pid) - 1}")
    start = vm.at
    vm.run("attack all", r"attack: (done|exit)", timeout=25)
    verdicts = re.findall(r"^(PASS|FAIL) (.*)$", vm.text[start:], re.M)
    bad = [name for v, name in verdicts if v == "FAIL"]
    if bad or len(verdicts) != 18 or "this must not appear" in vm.text:
        raise AssertionError(f"{len(verdicts)} verdicts, failed: {bad}\n{vm.text[start:]}")
    # The shell is only another process: killing it must bring a new one, not end the system.
    shell = vm.run("ps", r"^(\d+) +1 +\w+ .* sh$")[0].group(1)
    vm.run(f"kill {shell}", "BloodOS shell")
    vm.run("ps", r"init$", r"sh$")
    vm.p.stdin.write(b"shutdown\r")
    vm.p.stdin.flush()
    vm.expect("power off")
    vm.p.wait(10)
    return f"{len(verdicts)} isolation checks passed, clean power off"


def bios():
    vm = VM("build/bloodos.iso")
    try:
        return session(vm)
    finally:
        vm.close()


def uefi():
    vm = VM("build/bloodos.iso", "-bios", OVMF)
    try:
        return session(vm)
    finally:
        vm.close()


def panic():
    vm = VM("build/test-panic.iso")
    try:
        vm.expect(r"KERNEL PANIC: page fault", 25)
        vm.expect(r"cr2 +0x000000000dead000")
        vm.expect("system halted")
        return "kernel page fault reported"
    finally:
        vm.close()


def trap():
    vm = VM("build/test-trap.iso", memory="64")
    try:
        vm.expect(r"KERNEL PANIC: index out of bounds", 25)
        vm.expect(r"in +\S*kernel\S*")
        vm.expect("system halted")
        return "failed Blood check reported, 64 MiB machine boots"
    finally:
        vm.close()


def agents():
    """An agent's life: create, run, stop half-way, resume from its checkpoint, finish."""
    vm = VM("build/bloodos.iso")
    try:
        vm.expect(r"^bloodos:~\$ ", 25)
        vm.run("bloodctl agent create dev", "created /config/agents/dev.toml")
        vm.run("bloodctl agent create dev", "already exists")
        vm.run("bloodctl agent create ../x", "agent names are")
        vm.run("bloodctl agent start dev", r"agent dev started, pid \d+")
        vm.run("bloodctl agent start dev", "already running")
        vm.run("bloodctl agent inspect dev", r"CAPABILITIES +fs.read,fs.write$", r"at most 25%")
        vm.run("bloodctl status", "AGENTS +1 active")
        end = time.time() + 10
        while "not found" in (seen := vm.run("cat /agents/dev/checkpoint", r"^(\d+ \d+|.*not found)$")[0].group(1)):
            assert time.time() < end, "no checkpoint appeared"
        vm.run("bloodctl agent stop dev", "agent dev stopped")
        vm.run("bloodctl agent list", r"^dev +stopped$")
        at = int(vm.run("cat /agents/dev/checkpoint", r"^(\d+) \d+$")[0].group(1))
        assert 0 < at < 100000, f"stopped at {at}, not half-way"
        vm.run("bloodctl agent start dev", "started")
        end = time.time() + 25
        while "done" not in vm.run("bloodctl agent logs dev", r"^(done.*|(re)?started?.*|resumed at .*)$")[0].group(0):
            if re.search(r"^done: 9592 primes", vm.text, re.M):
                break
            assert time.time() < end, "agent did not finish"
            time.sleep(0.3)
        log = vm.run("bloodctl agent logs dev", rf"^started$", rf"^resumed at {at}$", r"^done: 9592 primes below 100000$")
        # A setting the kernel cannot enforce must stop the agent from starting.
        vm.run("write /config/agents/net.toml network = true")
        vm.run("bloodctl agent start net", r"net.toml:1: unknown setting")
        return f"checkpointed at {at}, resumed and finished"
    finally:
        vm.close()


def bench():
    vm = VM("build/bloodos.iso")
    try:
        vm.expect(r"^bloodos:~\$ ", 25)
        start = vm.at
        vm.run("bench", "bench: done", timeout=30)
        return "\n" + vm.text[start:].split("bench: done")[0].strip()
    finally:
        vm.close()


def blank(path):
    with open(path, "wb") as f:
        f.truncate(32 << 20)


def with_disk(path, **kw):
    return VM("build/bloodos.iso", "-drive", f"file={path},format=raw,if=virtio,cache=writeback", **kw)


def off(vm):
    vm.p.stdin.write(b"shutdown\r")
    vm.p.stdin.flush()
    vm.expect("power off")
    vm.p.wait(10)


def disk():
    """Files survive a power-off; a foreign disk is left alone."""
    with tempfile.TemporaryDirectory() as d:
        img = f"{d}/disk"
        blank(img)
        vm = with_disk(img)
        try:
            vm.expect("blank disk formatted", 25)
            vm.expect(r"^bloodos:~\$ ")
            vm.run("write /notes/one first")
            vm.run("write /notes/one second")
            vm.run("write /gone x")
            vm.run("write /tmp/t temporary")
            vm.run("cp /system/bin/hello /bin/hello")
            vm.run("mv /notes/one /notes/two")
            vm.run("rm /gone")
            off(vm)
        finally:
            vm.close()
        vm = with_disk(img)
        try:
            vm.expect(r"disk ready, 2 files", 25)
            vm.expect(r"^bloodos:~\$ ")
            vm.run("cat /notes/two", "^second$")
            for gone in ("/notes/one", "/gone", "/tmp/t"):
                vm.run(f"cat {gone}", "not found")
            vm.run("/bin/hello again", "^  arg: again$")
        finally:
            vm.close()
        with open(img, "r+b") as f:
            f.write(b"some other filesystem")
        before = hashlib.sha256(open(img, "rb").read()).digest()
        vm = with_disk(img)
        try:
            vm.expect("holds something else, not touching it", 25)
            vm.expect(r"^bloodos:~\$ ")
            vm.run("write /x y")
            vm.run("sync", "no disk")
            off(vm)
        finally:
            vm.close()
        assert hashlib.sha256(open(img, "rb").read()).digest() == before, "foreign disk was written"
    return "files survive power-off, foreign disk untouched"


def crash():
    """Kill the machine at random moments while it saves. Each file must be one whole version."""
    rng = random.Random(1)
    seen, last = set(), {"a": 0, "b": 0}
    with tempfile.TemporaryDirectory() as d:
        img = f"{d}/disk"
        blank(img)
        n = 0
        for round in range(8):
            vm = with_disk(img)
            try:
                vm.expect(r"^bloodos:~\$ ", 25)
                for name in "ab":
                    if last[name]:
                        got = int(vm.run(f"cat /{name}", r"^v(\d+)-(?:x{150})$")[0].group(1))
                        # What was synced may not be lost; what was in flight may be there or not.
                        assert last[name] <= got <= n, f"/{name}: synced {last[name]}, found {got}, wrote {n}"
                        seen.add(got)
                if round:
                    # A file of 32 blocks: also all old or all new.
                    size = vm.run("ls", r"^(\d+) +/c$")[0].group(1)
                    sizes = [str((ROOT / "build" / p).stat().st_size) for p in ("hello", "spin")]
                    assert size in sizes, f"/c has {size} bytes"
                    if size == sizes[0]:
                        vm.run("/c whole", "^  arg: whole$")
                n += 1
                for name in "ab":
                    vm.run(f"write /{name} v{n}-{'x' * 150}")
                vm.run("cp /system/bin/hello /c")
                vm.run("sync", "^saved$")
                last = {"a": n, "b": n}
                # Paced by the prompt: the serial line has no flow control, so typing ahead loses keys.
                cut = threading.Timer(rng.uniform(0.1, 1.5), vm.p.kill)
                cut.start()
                try:
                    while True:
                        n += 1
                        for name in "ab":
                            vm.run(f"write /{name} v{n}-{'x' * 150}")
                        vm.run(f"cp /system/bin/{'hello' if n % 2 else 'spin'} /c")
                        vm.run("sync")
                except (AssertionError, OSError):
                    assert vm.p.wait(5) != 0
                cut.join()
            finally:
                vm.close()
        # Damage the current copy of the slots. An older state may come back, but never bad data, and
        # never without a warning.
        with open(img, "r+b") as f:
            data = f.read()
            for slot in range(4):
                gens = [int.from_bytes(data[(8 + slot * 66 + c * 33) * 4096 + 16:][:8], "little") for c in (0, 1)]
                if min(gens) > 0:
                    f.seek((8 + slot * 66 + gens.index(max(gens)) * 33) * 4096 + 600)
                    f.write(b"\xff" * 64)
        vm = with_disk(img)
        try:
            vm.expect(r"WARNING: \d+ damaged copies ignored", 25)
            vm.expect(r"^bloodos:~\$ ")
            vm.run("cat /a", r"^(v\d+-x{150}|/a: not found)$")
        finally:
            vm.close()
    return f"8 power cuts, {len(seen)} different versions found, none torn or lost, damage reported"


class Site(http.server.BaseHTTPRequestHandler):
    big = bytes(random.Random(7).choices(b"abcdefghijklmnopqrstuvwxyz\n", k=99_999)) + b"\n"

    def do_GET(self):
        body = self.big if self.path == "/big" else b"hello from the host\n"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def net():
    """DHCP, ping, HTTP both ways, and an agent that may reach exactly one address."""
    site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    port = site.server_address[1]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        inbound = s.getsockname()[1]
    vm = VM("build/bloodos.iso", nic=f"user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:{inbound}-:8080")
    try:
        vm.expect(r"^bloodos:~\$ ", 25)
        end = time.time() + 10
        while "no address" in vm.run("net", r"^(address 10\.0\.2\.15 .*|no address yet)$")[0].group(0):
            assert time.time() < end, "no DHCP lease"
        vm.run("net ping 10.0.2.2", r"^10\.0\.2\.2 answered in \d+ ms$")
        vm.run(f"net get http://10.0.2.2:{port}/", r"^HTTP/1\.0 200 OK$", "^hello from the host$")
        t = time.time()
        vm.run(f"net get http://10.0.2.2:{port}/big /big", r"200 OK, 100000 bytes saved to /big", timeout=30)
        t = time.time() - t
        start = vm.at
        vm.run("cat /big", timeout=30)
        assert Site.big.decode() in vm.text[start:], "the download differs"
        vm.run("hash sha256 /big", rf"^{hashlib.sha256(Site.big).hexdigest()}  /big$")
        vm.run("net get http://10.0.2.2:1/", "no answer or refused", timeout=15)
        # The shell writes one line at a time, so fetch the configuration instead.
        conf = (f'[agent]\nname = "probe"\nprogram = "/system/bin/netprobe"\n'
                f'args = "10.0.2.2:{port} 10.0.2.2:80 example.com:80"\n[permissions]\nnetwork = "10.0.2.2:{port}"\n').encode()
        Site.big, old = conf, Site.big
        vm.run(f"net get http://10.0.2.2:{port}/big /config/agents/probe.toml", "saved to")
        Site.big = old
        vm.run("bloodctl agent inspect probe", rf"^NETWORK +10\.0\.2\.2:{port}$")
        vm.run("bloodctl agent start probe", "started")
        end = time.time() + 15
        while "not found" in vm.run("cat /agents/probe/log", r"^(raw .*|.*not found)$")[0].group(0):
            assert time.time() < end, "the probe did not finish"
            time.sleep(0.2)
        vm.run("cat /agents/probe/log", rf"^10\.0\.2\.2:{port} connected$", r"^10\.0\.2\.2:80 permission denied$",
               "^example.com:80 permission denied$", "^ping -1$", "^listen -1$", "^foreign hidden$", "^raw -1$")
        # A background program prints whenever it runs, so the prompt may come first.
        vm.p.stdin.write(b"net serve 8080 &\r")
        vm.p.stdin.flush()
        vm.expect("serving /www on port 8080")
        for _ in range(12):
            with urllib.request.urlopen(f"http://127.0.0.1:{inbound}/", timeout=10) as r:
                assert b"BloodOS is up" in r.read()
        # The service is only a process: it can die and come back.
        pid = vm.run("ps", r"^(\d+) .* netd$")[0].group(1)
        vm.run(f"kill {pid}")
        end = time.time() + 10
        while not vm.run("net", r"^(address .*|no address yet|net: network is down)$")[0].group(0).startswith("address"):
            assert time.time() < end, "the network did not come back"
            time.sleep(0.2)
        vm.run(f"net get http://10.0.2.2:{port}/", "^hello from the host$")
        off(vm)
        return f"DHCP, ping, 100 kB download ({t:.1f} s), 12 inbound requests, allowlist enforced, service restarts"
    finally:
        vm.close()
        site.shutdown()


class Shop(http.server.BaseHTTPRequestHandler):
    """A small site with a robots.txt. /cut ends without TLS's closing message or a length."""
    seen = []

    def do_GET(self):
        self.seen.append(self.path)
        pages = {
            "/robots.txt": "User-agent: *\nDisallow: /private\n",
            "/": "<title>Shop</title><h1>Welcome</h1><a href=/a.html>A</a> <a href=private/x>P</a><script>no()</script>",
            "/a.html": "<title>Page A</title><p>Tea &amp; cake</p><a href='/'>home</a>",
            "/cut": "partial",
        }
        self.send_response(200 if self.path in pages else 404)
        self.end_headers()
        self.wfile.write(pages.get(self.path, "missing").encode())
        if self.path != "/cut":
            self.wfile.flush()
            self.connection.unwrap()

    def log_message(self, *a):
        pass


def https():
    """TLS against a private authority: only the right, current, trusted certificate is accepted."""
    with tempfile.TemporaryDirectory() as d:
        def openssl(*a):
            subprocess.run(["openssl", *a], cwd=d, check=True, capture_output=True)

        for ca in ("ca", "other"):
            openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "30",
                    "-subj", f"/CN=Test {ca}", "-keyout", f"{ca}.key", "-out", f"{ca}.pem")
        at, servers = {}, []
        for name, ca, ip in (("good", "ca", "10.0.2.2"), ("wronghost", "ca", "10.9.9.9"), ("untrusted", "other", "10.0.2.2")):
            pathlib.Path(d, f"{name}.ext").write_text(f"subjectAltName=IP:{ip}\nbasicConstraints=CA:FALSE\n")
            openssl("req", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-subj", f"/CN={name}",
                    "-keyout", f"{name}.key", "-out", f"{name}.csr")
            openssl("x509", "-req", "-in", f"{name}.csr", "-CA", f"{ca}.pem", "-CAkey", f"{ca}.key", "-CAcreateserial",
                    "-days", "20", "-extfile", f"{name}.ext", "-out", f"{name}.pem")
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(f"{d}/{name}.pem", f"{d}/{name}.key")
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Shop)
            srv.handle_error = lambda *a: None
            srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            servers.append(srv)
            at[name] = f"https://10.0.2.2:{srv.server_address[1]}"
        files = [f"build/{p}=/system/bin/{p}" for p in ("init", "netd", "sh", "net", "scrape")]
        subprocess.run(["tools/image-builder/mkiso.sh", f"{d}/tls.iso", "", *files, f"{d}/ca.pem=/system/etc/ca.pem"],
                       cwd=ROOT, check=True, capture_output=True)
        vm = VM(f"{d}/tls.iso", nic="user,model=virtio-net-pci")
        try:
            vm.expect("address 10.0.2.15", 25)
            vm.run(f"scrape text {at['good']}/a.html", "^Page A$", "^Tea & cake$")
            vm.run(f"net get {at['wronghost']}/", "certificate refused")
            vm.run(f"net get {at['untrusted']}/", "certificate refused")
            vm.run(f"net get {at['good']}/cut", "answer cut short")
            Shop.seen.clear()
            vm.run(f"scrape text {at['good']}/private/x", "robots.txt does not allow")
            vm.run(f"scrape crawl {at['good']}/ 5 /shop", "/shop/1.txt", "/shop/2.txt", "^2 pages$", timeout=20)
            vm.run("cat /shop/2.txt", "^Tea & cake$")
            assert "/private/x" not in Shop.seen, "a page robots.txt excludes was fetched"
        finally:
            vm.close()
        vm = VM(f"{d}/tls.iso", "-rtc", "base=2040-01-01", nic="user,model=virtio-net-pci")
        try:
            vm.expect("address 10.0.2.15", 25)
            vm.run(f"net get {at['good']}/", "certificate refused")
        finally:
            vm.close()
        for s in servers:
            s.shutdown()
    return "valid certificate accepted; wrong host, untrusted, expired and cut connections refused; robots.txt obeyed"


class Eyes:
    """Reads the screen like a person: finds the characters of the system font in a screenshot."""

    def __init__(self, vm, d):
        self.path = f"{d}/shot.ppm"
        for _ in range(100):
            if os.path.exists(f"{d}/qmp"):
                break
            time.sleep(0.05)
        s = socket.socket(socket.AF_UNIX)
        s.connect(f"{d}/qmp")
        self.io = s.makefile("rw")
        self.io.readline()
        self.ask("qmp_capabilities")
        words = [int(w, 16) for w in re.findall(r"0x[0-9a-f]+", (ROOT / "tools/desk/font.blood").read_text())]
        self.font = {b"".join(w.to_bytes(8, "little") for w in words[i * 2:i * 2 + 2]): chr(32 + i) for i in range(95)}

    def ask(self, command, **arguments):
        self.io.write(json.dumps({"execute": command, "arguments": arguments}) + "\n")
        self.io.flush()
        while True:
            answer = json.loads(self.io.readline())
            if "return" in answer or "error" in answer:
                assert "return" in answer, answer
                return

    def shot(self):
        self.ask("screendump", filename=self.path)
        data = pathlib.Path(self.path).read_bytes()
        self.w, self.h = map(int, data.split(b"\n", 3)[1].split())
        self.px = data.split(b"\n", 3)[3]

    def text(self, x, y, cols, rows, step=16):
        """Characters of a grid whose top left corner is (x, y)."""
        self.shot()
        lines = []
        for r in range(rows):
            line = ""
            for c in range(cols):
                cell = [[self.px[((y + r * step + v) * self.w + x + c * 8 + u) * 3 + 1] > 128 for u in range(8)] for v in range(16)]
                line += self.font.get(bytes(sum(on << (7 - u) for u, on in enumerate(row)) for row in cell), "\0")
            lines.append(line.rstrip())
        return "\n".join(lines)

    def wait(self, pattern, *grid, timeout=10, **kw):
        end = time.time() + timeout
        while not re.search(pattern, seen := self.text(*grid, **kw), re.M):
            assert time.time() < end, f"no {pattern!r} on the screen:\n{seen}"
            time.sleep(0.2)

    def type(self, s):
        names = {" ": "spc", "\n": "ret", "/": "slash", ".": "dot", "-": "minus"}
        for c in s:
            keys = ["shift", c.lower()] if c.isupper() else [names.get(c, c)]
            self.ask("send-key", keys=[{"type": "qcode", "data": k} for k in keys])
            time.sleep(0.12)

    def click(self, x, y, to=None):
        def go(dx, dy):
            while dx or dy:
                a, b = (max(-100, min(100, v)) for v in (dx, dy))
                self.ask("input-send-event", events=[{"type": "rel", "data": {"axis": k, "value": v}} for k, v in (("x", a), ("y", b))])
                dx, dy = dx - a, dy - b
                time.sleep(0.03)

        def button(down):
            self.ask("input-send-event", events=[{"type": "btn", "data": {"button": "left", "down": down}}])
            time.sleep(0.1)

        go(-self.w - 200, -self.h - 200)
        go(x, y)
        button(True)
        if to:
            go(to[0] - x, to[1] - y)
        button(False)


def gui():
    """Use the desktop with a keyboard and mouse, reading the result off the screen."""
    with tempfile.TemporaryDirectory() as d:
        vm = VM("build/bloodos.iso", "-qmp", f"unix:{d}/qmp,server,nowait", vga="std")
        try:
            eyes = Eyes(vm, d)
            vm.expect(r"\[screen\] 1280x800, keyboard and mouse", 25)
            vm.expect(r"^bloodos:~\$ ")
            shell = (49, 64, 80, 25)
            eyes.wait(r"^bloodos:~\$$|^bloodos:~\$ ", *shell)
            eyes.type("write /tmp/Note seen on screen\ncat /tmp/Note\n")
            eyes.wait(r"^seen on screen$", *shell)
            # The serial shell is another process: it sees the file, not the window's text.
            assert "seen on screen" not in vm.text
            vm.run("cat /tmp/Note", "^seen on screen$")
            desk = lambda: int(vm.run("ps", r"^(\d+) .* desk$")[0].group(1))
            pid = desk()
            # Drag the window by its title, open the system view from the menu, close the terminal.
            eyes.click(300, 44, to=(500, 144))
            eyes.wait(r"^seen on screen$", 249, 164, 80, 25)
            eyes.click(40, 784)
            eyes.click(60, 689)
            eyes.wait(r"^\d+ +\w+ +\d+ +\d+ +desk$", 83, 92, 64, 20, step=18)
            before = vm.run("ps", r"^(\d+) +" + str(pid) + r" .* sh$")[0].group(1)
            eyes.click(885, 144)
            end = time.time() + 3
            while True:
                start = vm.at
                vm.run("ps", r" desk$")
                if not re.search(rf"^{before} ", vm.text[start:], re.M):
                    break
                assert time.time() < end, "closing the window left its shell:" + vm.text[start:]
            # Only one process may hold the screen, and one that dies gives everything back.
            vm.run("desk", "no screen: try again")
            vm.run("status", r"MEMORY +\d+ MiB")
            used = []
            for _ in range(3):
                pid = desk()
                vm.run(f"kill {pid}")
                # The old picture stays until the new desktop draws, so wait for the process first.
                end = time.time() + 5
                while (start := vm.at, vm.run("ps"))[1] and not re.search(rf"^(?!{pid} )\d+ +1 +waiting.* desk$", vm.text[start:], re.M):
                    assert time.time() < end, "the desktop did not come back"
                    time.sleep(0.1)
                eyes.wait(r"^bloodos:~\$", *shell)
                used.append(int(vm.run("status", r"^MEMORY +(\d+) MiB")[0].group(1)))
            assert max(used) - min(used) <= 1, f"memory in use grows: {used}"
            return "typing, windows, menu and restart work; text read off the screen"
        finally:
            vm.close()


CASES = {"gui": gui, "https": https, "disk": disk, "crash": crash, "net": net, "bios": bios, "uefi": uefi, "panic": panic, "trap": trap, "agents": agents, "bench": bench}
names = sys.argv[1:] or list(CASES)
failed = 0
with concurrent.futures.ThreadPoolExecutor(2) as pool:
    jobs = {n: pool.submit(CASES[n]) for n in names}
    for n, job in jobs.items():
        t = time.time()
        try:
            print(f"PASS boot/{n}: {job.result()}", flush=True)
        except Exception as e:
            failed += 1
            print(f"FAIL boot/{n}: {e}", flush=True)
sys.exit(1 if failed else 0)
