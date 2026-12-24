#!/bin/sh
# Build a BIOS + UEFI bootable ISO.   mkiso.sh OUT.iso CMDLINE FILE=/path/in/os ...
set -eu
cd "$(dirname "$0")/../.."
out=$1; cmdline=$2; shift 2
limine=third_party/limine
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
mkdir -p "$root/boot/files" "$root/EFI/BOOT"
cp build/bloodos.elf "$root/boot/"
modules=$root/modules
: > "$modules"
n=0
for pair in "$@"; do
    n=$((n + 1))
    cp "${pair%%=*}" "$root/boot/files/f$n"
    printf '    module_path: boot():/boot/files/f%s\n    module_string: %s\n' "$n" "${pair#*=}" >> "$modules"
done
sed -e "s|@CMDLINE@|$cmdline|" -e "/@MODULES@/{
r $modules
d
}" boot/limine/limine.conf.in > "$root/boot/limine.conf"
rm "$modules"
cp $limine/limine-bios.sys $limine/limine-bios-cd.bin $limine/limine-uefi-cd.bin "$root/boot/"
cp $limine/BOOTX64.EFI "$root/EFI/BOOT/"
find "$root" -exec touch -h -d "@${SOURCE_DATE_EPOCH:-1}" {} +
xorriso -as mkisofs -quiet -R -r -J -V BLOODOS --modification-date=1970010100000100 \
    -b boot/limine-bios-cd.bin -no-emul-boot -boot-load-size 4 -boot-info-table \
    --efi-boot boot/limine-uefi-cd.bin -efi-boot-part --efi-boot-image --protective-msdos-label \
    "$root" -o "$out" 2>/dev/null
"${LIMINE:-build/limine}" bios-install "$out" >/dev/null 2>&1
echo "  image  $out $(stat -c %s "$out") bytes"
