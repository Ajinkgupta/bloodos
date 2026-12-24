# BloodOS build. `make -j2 image`, `make run`, `make test`. See README.md.
BLOOD_VERSION := 0.0.22
LIMINE_COMMIT := ee5d29cd0a8034612dcd1df3f00052480db785c5
export BLOOD := $(HOME)/.blood/toolchains/v$(BLOOD_VERSION)/blood
BLOODC := python3 tools/image-builder/bloodc.py
MKISO := tools/image-builder/mkiso.sh
ARCH := kernel/arch/x86_64
RT := sdk/runtime/start.S sdk/runtime/rt.c

PROGRAMS := init netd sh bloodctl net hash scrape desk worker bench hello spin attack netprobe heap
BINS := $(PROGRAMS:%=build/%)
FILES := third_party/ca.pem=/system/etc/ca.pem $(foreach p,$(PROGRAMS),build/$(p)=/system/bin/$(p))
SDK := $(wildcard sdk/blood/*.blood sdk/runtime/*) tools/image-builder/bloodc.py

.PHONY: all toolchain kernel image run test check unit boot-test benchmark clean web gui
all: image

toolchain: ; scripts/toolchain.sh $(BLOOD_VERSION) $(LIMINE_COMMIT)

kernel: build/bloodos.elf
build/bloodos.elf: $(shell find kernel -name '*.blood' -o -name '*.S' -o -name '*.ld') tools/image-builder/bloodc.py
	@$(BLOODC) kernel kernel.main $@ $(ARCH)/cpu.S $(ARCH)/limine.S
build/net build/scrape: $(wildcard sdk/web/*.blood) third_party/tls/COMMIT
build/init: services/init/init.blood $(SDK)
	@$(BLOODC) user init.main $@ $(RT)
build/%: services/%/*.blood $(SDK)
	@$(BLOODC) user $*.main $@ $(RT)
build/%: tools/%/*.blood $(SDK)
	@$(BLOODC) user $*.main $@ $(RT)
build/%: examples/%/*.blood $(SDK)
	@$(BLOODC) user $*.main $@ $(RT)
build/%: benchmarks/%/*.blood $(SDK)
	@$(BLOODC) user $*.main $@ $(RT)
build/%: tests/programs/%/*.blood $(SDK)
	@$(BLOODC) user $*.main $@ $(RT)
build/limine: third_party/limine/limine.c
	@mkdir -p build
	@$(CC) -O2 -o $@ $<

image: build/bloodos.iso
ISO_DEPS := build/bloodos.elf $(BINS) build/limine boot/limine/limine.conf.in $(MKISO)
build/bloodos.iso: $(ISO_DEPS)
	@$(MKISO) $@ "" $(FILES)
build/test-%.iso: $(ISO_DEPS)
	@$(MKISO) $@ test-$* $(FILES)

build/disk.img:
	@mkdir -p build
	truncate -s 64M $@
run: image build/disk.img
	qemu-system-x86_64 -M q35 -cpu max -m 256 -cdrom build/bloodos.iso -display none -vga none -serial mon:stdio \
	  -drive file=build/disk.img,format=raw,if=virtio -nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:8088-:8080
gui: image build/disk.img
	qemu-system-x86_64 -M q35 -cpu max -m 256 -cdrom build/bloodos.iso -display gtk -vga std -serial file:build/serial.log \
	  -drive file=build/disk.img,format=raw,if=virtio -nic user,model=virtio-net-pci
web: image build/disk.img
	python3 scripts/web.py

test: check unit boot-test
check: ; $(BLOOD) check
unit: ; set -e; for p in kernel netd net tools/hash web scrape desk sh bloodctl worker; do $(BLOOD) test $$p; done
boot-test: image build/test-panic.iso build/test-trap.iso
	python3 tests/boot/boot_test.py
benchmark: image
	python3 tests/boot/boot_test.py bench
clean: ; rm -rf build
