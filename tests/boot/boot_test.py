#!/usr/bin/env python3
"""Boot BloodOS in QEMU and drive it over the serial console, as a user would.

    boot_test.py [bios] [uefi] [panic] [trap] [agents] [bench]     (default: all, two at a time)
"""
import concurrent.futures, os, re, subprocess, sys, tempfile, threading, time, pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
OVMF = os.environ.get("OVMF", "/usr/share/ovmf/OVMF.fd")


class VM:
    def __init__(self, iso, *extra, memory="256"):
        self.p = subprocess.Popen(
            ["qemu-system-x86_64", "-M", "q35", "-cpu", "max", "-m", memory, "-cdrom", str(ROOT / iso),
             "-display", "none", "-serial", "stdio", "-monitor", "none", "-nic", "none", "-no-reboot", *extra],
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
                raise AssertionError(f"no {pattern!r} in:\n{self.text[-2500:]}")
            time.sleep(0.02)

    def run(self, line, *patterns, timeout=10):
        self.p.stdin.write(line.encode() + b"\r")
        self.p.stdin.flush()
        return [self.expect(p, timeout) for p in patterns] + [self.expect(r"^bloodos:~\$ ", timeout)]

    def close(self):
        self.p.kill()
        self.p.wait()


def session(vm):
    vm.expect("Hello from BloodOS", 25)
    vm.expect(r"\] map:\n(.*usable\n|.*\n)+?\[memory\] usable \d+ MiB, allocator self-test ok")
    vm.expect(r"\[kernel\] ready in \d+ ms")
    vm.expect(r"^bloodos:~\$ ")
    vm.run("status", r"^SYSTEM +online", r"^PROCESSES 2$")
    vm.run("hello one two", r"^Hello from user mode, pid \d+", "^  arg: one$", "^  arg: two$")
    vm.run("write /tmp/note some text", )
    vm.run("cat /tmp/note", "^some text$")
    vm.run("ls", r"/system/bin/init$", r"/tmp/note$")
    vm.run("rm /tmp/note")
    vm.run("cat /tmp/note", "not found")
    vm.run("rm /system/bin/sh", "permission denied")
    vm.run("nonsense", "unknown command")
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


CASES = {"bios": bios, "uefi": uefi, "panic": panic, "trap": trap, "agents": agents, "bench": bench}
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
