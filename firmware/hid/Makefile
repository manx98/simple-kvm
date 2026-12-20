CC ?= cc
CFLAGS ?= -std=c11 -O2 -Wall -Wextra -Werror -pedantic
CORE = kvm_hid.c hid_usb.c
HDR = kvm_hid.h ../shared/spi_protocol.h Makefile
WCH = ports/wch_compositekm.c tests/test_wch.c
export TMPDIR := $(CURDIR)/.build

.PHONY: test
test: .build/test_hid .build/test_wch
	./.build/test_hid
	./.build/test_wch

.build/test_hid: $(CORE) tests/test_hid.c $(HDR)
	@mkdir -p .build
	$(CC) $(CPPFLAGS) $(CFLAGS) -I. $(CORE) tests/test_hid.c $(LDFLAGS) -o $@

.build/test_wch: $(CORE) $(WCH) $(HDR) ports/wch_compositekm.h tests/fake_wch/ch32x035_usbfs_device.h
	@mkdir -p .build
	$(CC) $(CPPFLAGS) $(CFLAGS) -I. -Itests/fake_wch $(CORE) $(WCH) $(LDFLAGS) -o $@
