#!/usr/bin/env python3
"""Compile a Blood program to a freestanding x86_64 ELF.

    bloodc.py kernel|user ENTRY OUT EXTRA_SOURCES...

Blood 0.0.22 has no bare-metal target, but `blood build --emit ir` writes the whole program as
LLVM IR. This tool links those shards without the hosted entry point, keeps only what the
program's `main` reaches, and finishes with llc and ld.lld. See docs/compiler-feasibility.md.
"""
import os, re, shutil, subprocess, sys, pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
BLOOD = os.environ.get("BLOOD", str(pathlib.Path.home() / ".blood/toolchains/v0.0.22/blood"))
KERNEL_FEATURES = "-mmx,-sse,-sse2,-sse3,-ssse3,-sse4.1,-sse4.2,-avx,-avx2,+soft-float"
# The only undefined symbols each kind of program may have before the assembly is linked in.
ALLOWED = {"kernel": re.compile(r"^(hal_\w+|__blood_trap_\w+|__blood_rt_trap|__blood_blame|\.blame_call(er|ee)|mem(cpy|move|set|cmp)|bcmp)$")}


def run(*cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw)
    if r.returncode:
        sys.exit(f"bloodc: {' '.join(map(str, cmd[:4]))}... failed\n{r.stdout}")
    return r.stdout


def main():
    kind, entry, out, *extra = sys.argv[1:]
    out = pathlib.Path(out).resolve()
    work = out.parent / (out.name + ".d")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    env = dict(os.environ, BLOOD_CPU="generic")
    run(BLOOD, "build", entry, "--emit", "ir", "-o", work / "ir", cwd=ROOT, env=env)

    entry_sym, shards = None, []
    # `define hidden fastcc i8 @blood$<pkg>_<ns>.main$<hash>()`
    want = re.compile(r"^define [^@]*@(blood\$\w+?_" + re.escape(entry) + r"\$[0-9a-f]+)\(\)", re.M)
    for path in sorted((work / "ir").glob("*.ll")):
        runtime = path.name.endswith("-rt.ll")
        if runtime and kind == "kernel":
            continue
        text = path.read_text()
        if m := want.search(text):
            entry_sym = m.group(1)
        # One CPU, no thread-local storage: turn TLS variables into ordinary globals.
        text = re.sub(r"thread_local(\(\w+\))? ", "", text)
        text = re.sub(r"(call|tail call) [^@\n]*@llvm\.threadlocal\.address\.p0\(ptr (?:nonnull )?(@[\w.$]+)\)",
                      r"getelementptr i8, ptr \2, i64 0", text)
        attrs = "noredzone " if kind == "kernel" else ""
        feats = f' "target-features"="{KERNEL_FEATURES}"' if kind == "kernel" else ""
        text = re.sub(r"^(attributes #\d+ = \{ )(.*) \}$", rf"\1{attrs}\2{feats} }}", text, flags=re.M)
        path.write_text(text)
        if runtime:
            # The program's own runtime supplies the trap handlers, and there are no signals or
            # environment for the hosted constructors to set up.
            path.write_text(re.sub(r"^@llvm\.global_[cd]tors = .*$", "", text, flags=re.M))
            traps = re.findall(r"^define [^@]*@(__blood_trap_\w+|__blood_rt_trap|__blood_blame)\(", text, re.M)
            stripped = work / "rt.bc"
            run("llvm-extract", "--delete", *[f"--func={t}" for t in traps], path, "-o", stripped)
            path = stripped
        shards.append(path)
    if not entry_sym:
        sys.exit(f"bloodc: no `pub fn main()` found for {entry}")

    layout = re.search(r'^target datalayout = .*\ntarget triple = .*$', shards[0].read_text(), re.M).group(0)
    start = work / "entry.ll"
    attr = f'noredzone nounwind "target-features"="{KERNEL_FEATURES}"' if kind == "kernel" else "nounwind"
    start.write_text(f"""{layout}
declare hidden fastcc i8 @{entry_sym}()
define void @blood_entry() #0 {{
  %r = call fastcc i8 @{entry_sym}()
  ret void
}}
attributes #0 = {{ {attr} }}
""")
    run("llvm-link", *shards, start, "-o", work / "all.bc")
    run("opt", "-passes=internalize,globaldce,default<O2>,globaldce", "-internalize-public-api-list=blood_entry",
        work / "all.bc", "-o", work / "opt.bc")
    model = "kernel" if kind == "kernel" else "small"
    run("llc", "-O2", f"-code-model={model}", "-relocation-model=static", "-filetype=obj",
        work / "opt.bc", "-o", work / "blood.o")

    needs = sorted(l.split()[-1] for l in run("nm", "-u", work / "blood.o").splitlines())
    if allowed := ALLOWED.get(kind):
        bad = [s for s in needs if not allowed.match(s)]
        if bad:
            sys.exit("bloodc: the kernel must be freestanding, but it needs: " + ", ".join(bad))

    objs = [work / "blood.o"]
    for src in extra:
        obj = work / (pathlib.Path(src).name + ".o")
        run("clang", "--target=x86_64-unknown-none-elf", "-c", "-O2", "-ffreestanding", "-fno-pic", "-Wall",
            "-Werror", "-fno-stack-protector", ROOT / src, "-o", obj)
        objs.append(obj)
    script = "kernel/arch/x86_64/linker.ld" if kind == "kernel" else "sdk/runtime/user.ld"
    run("ld.lld", "-static", "--build-id=none", "--gc-sections" if kind == "user" else "--no-gc-sections",
        "-z", "max-page-size=4096", "-T", ROOT / script, *objs, "-o", work / "linked.elf")
    run("llvm-strip", "--strip-debug", work / "linked.elf", "-o", out)
    print(f"  {kind:6} {out.name:14} {out.stat().st_size:>8} bytes, {len(needs)} external symbols")


main()
