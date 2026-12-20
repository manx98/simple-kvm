#!/usr/bin/env bash
# Build only on the host; no device is opened.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
"${CC:-cc}" -std=c99 -pedantic -Wall -Wextra -Werror tests/test_spi_protocol.c -o "$tmp/test_spi"
"$tmp/test_spi"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_kvmctl.py -v
"${CC:-cc}" -std=c99 -pedantic -Wall -Wextra -Werror firmware/shared/i2c_bitbang.c tests/test_i2c_gpio.c -o "$tmp/test_i2c"
"$tmp/test_i2c"
"${CC:-cc}" -std=c11 -pedantic -Wall -Wextra -Werror firmware/controller/controller.c firmware/hid/kvm_hid.c firmware/hid/hid_usb.c tests/test_dual_mcu.c -o "$tmp/test_dual"
"$tmp/test_dual"
printf '%s\n' 'SPI, GPIO I2C and dual MCU loopback passed.'
"${CC:-cc}" -std=c11 -pedantic -Wall -Wextra -Werror -Ifirmware/hid firmware/hid/kvm_hid.c firmware/hid/hid_usb.c firmware/hid/tests/test_hid.c -o "$tmp/test_hid"
"$tmp/test_hid"
"${CC:-cc}" -std=c11 -pedantic -Wall -Wextra -Werror firmware/controller/controller.c firmware/controller/tests/test_controller.c -o "$tmp/test_controller"
"$tmp/test_controller"
"${CC:-cc}" -std=c11 -pedantic -Wall -Wextra -Werror -Ifirmware/hid -Ifirmware/hid/tests/fake_wch firmware/hid/kvm_hid.c firmware/hid/hid_usb.c firmware/hid/ports/wch_compositekm.c firmware/hid/tests/test_wch.c -o "$tmp/test_wch"
"$tmp/test_wch"
"${CC:-cc}" -std=c11 -pedantic -Wall -Wextra -Werror firmware/controller/controller.c firmware/controller/usb_queue.c firmware/controller/tests/test_usb_queue.c -o "$tmp/test_usb_queue"
"$tmp/test_usb_queue"
