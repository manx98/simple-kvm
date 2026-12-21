# Two independent CH32X033F8P6 images. No automatic installs, flash or probe.
.DEFAULT_GOAL := check
SDK ?= .tools/ref/EVT/EXAM
CROSS ?= $(if $(wildcard .tools/cross/usr/bin/riscv64-unknown-elf-gcc),.tools/cross/usr/bin/,)riscv64-unknown-elf-
IMAGE_DIR ?= .build/images
DISK_DIR ?= .build/ctrl-disk
MSC ?= 0
OLED_ADDR ?= 0x3c
SPI_DIAG ?= 0
SPI_TRACE ?= 0
SPI_GAP_US ?= 200
SPI_DIV ?= 128
S := $(SDK)/SRC
U := $(SDK)/USB/USBFS/DEVICE/CompositeKM/User
INC := -Ich32 -Ich32/compat -isystem $(S)/Core -isystem $(S)/Peripheral/inc -isystem $(U)
WARN := -Wall -Wextra -Werror
FLAGS := -std=gnu11 -march=rv32imac_zicsr_zifencei -mabi=ilp32 -Os -g -ffreestanding -fno-builtin \
         -ffunction-sections -fdata-sections -fno-common -nostdlib -nostartfiles \
         -Wl,--gc-sections,--build-id=none -T$(S)/Ld/Link.ld $(WARN) $(INC)
STARTUP := $(S)/Startup/startup_ch32x035.S
EVT := $(STARTUP) $(U)/system_ch32x035.c \
       $(S)/Peripheral/src/ch32x035_gpio.c $(S)/Peripheral/src/ch32x035_rcc.c
COMMON := $(EVT) ch32/compat/string.c ch32/identity.c ch32/main.c ch32/usbfs.c
UP := update/receive.c update/flash.c
BOOT := $(filter-out $(STARTUP),$(EVT)) ch32/compat/string.c update/boot.c $(UP)
U1 := ch32/u1.c hid/kvm_hid.c hid/hid_usb.c $(UP)
U2 := ch32/u2.c controller/controller.c controller/usb_queue.c shared/i2c_bitbang.c $(UP)
ifeq ($(MSC),1)
DISK_FLAGS := -DKVM_MSC -I$(DIR)
U2 += msc/bot.c
endif
.PHONY: check images disk-images sdk verify-sdk build test

sdk:
	bash ch32/setup-sdk.sh
verify-sdk:
	@cd "$(SDK)" && sha256sum --check --quiet "$(CURDIR)/ch32/sdk.sha256"

check:
	@$(MAKE) --no-print-directory build DIR=.build/check ENABLE=0 VID=0 HID_PID=0 CTRL_PID=0
	@echo "Cross-check ELFs only, USB attachment locked (VID/PIDs not set)."

images:
	@test -n "$(VID)" -a -n "$(HID_PID)" -a -n "$(CTRL_PID)" || \
	  { echo "Set authorized VID=... HID_PID=... CTRL_PID=... (distinct)"; exit 2; }
	@$(MAKE) --no-print-directory build DIR="$(IMAGE_DIR)" ENABLE=1
	$(CROSS)objcopy -O binary "$(IMAGE_DIR)/u1-boot.elf" "$(IMAGE_DIR)/u1-boot.bin"
	$(CROSS)objcopy -O binary "$(IMAGE_DIR)/u1-hid.elf" "$(IMAGE_DIR)/u1-hid-raw.bin"
	python3 update/bundle.py bundle "$(IMAGE_DIR)"
	$(CROSS)objcopy -I binary -O ihex --change-addresses 0x08000000 "$(IMAGE_DIR)/u1-hid.bin" "$(IMAGE_DIR)/u1-hid.hex"
	$(CROSS)objcopy -O binary "$(IMAGE_DIR)/u2-controller.elf" "$(IMAGE_DIR)/u2-controller.bin"
	$(CROSS)objcopy -I binary -O ihex --change-addresses 0x08000000 "$(IMAGE_DIR)/u2-controller.bin" "$(IMAGE_DIR)/u2-controller.hex"
	@cd "$(IMAGE_DIR)" && sha256sum u1-boot.bin u1-hid.bin u1-hid-layout2-update.bin u2-controller.bin u1-hid.hex u2-controller.hex > SHA256SUMS && cat SHA256SUMS

disk-images:
	@mkdir -p "$(DISK_DIR)"
	python3 ../kvm/python/build.py --full --xz --output "$(DISK_DIR)/KVM.PYZ"
	python3 msc/build_disk.py prepare "$(DISK_DIR)" "$(DISK_DIR)/KVM.PYZ"
	@$(MAKE) --no-print-directory images IMAGE_DIR="$(DISK_DIR)" MSC=1
	python3 msc/build_disk.py combine "$(DISK_DIR)"
	$(CROSS)objcopy -I binary -O ihex --change-addresses 0x08000000 "$(DISK_DIR)/u1-with-ctrl-disk.bin" "$(DISK_DIR)/u1-with-ctrl-disk.hex"
	# Use complete paired images for the standard installer names, not code-only intermediates.
	cp "$(DISK_DIR)/u1-with-ctrl-disk.bin" "$(DISK_DIR)/u1-hid.bin"
	cp "$(DISK_DIR)/u1-with-ctrl-disk.hex" "$(DISK_DIR)/u1-hid.hex"
	cp "$(DISK_DIR)/u2-with-ctrl-disk.bin" "$(DISK_DIR)/u2-controller.bin"
	$(CROSS)objcopy -I binary -O ihex --change-addresses 0x08000000 "$(DISK_DIR)/u2-controller.bin" "$(DISK_DIR)/u2-controller.hex"
	@cd "$(DISK_DIR)" && sha256sum u1-boot.bin u1-hid.bin u1-hid-layout2-update.bin u2-controller.bin u1-hid.hex u2-controller.hex > SHA256SUMS
	@cd "$(DISK_DIR)" && sha256sum KVM.PYZ disk.fat u1-storage.bin u?-with-ctrl-disk.bin u1-with-ctrl-disk.hex > SHA256SUMS.disk && cat SHA256SUMS.disk


build: verify-sdk
	@mkdir -p "$(DIR)"
	python3 update/bundle.py linkers "$(DIR)" "$(S)/Ld/Link.ld"
	# Boot must stay in M-mode across mret so it can enter the relocated startup.
	@test "$$(grep -Ec '^[[:space:]]*li[[:space:]]+t0,[[:space:]]*0x88([[:space:]]|$$)' "$(STARTUP)")" = 1
	@sed -E 's/^([[:space:]]*li[[:space:]]+t0,[[:space:]]*)0x88([[:space:]]|$$)/\10x1800\2/' "$(STARTUP)" > "$(DIR)/u1-boot-startup.S"
	@grep -Eq '^[[:space:]]*li[[:space:]]+t0,[[:space:]]*0x1800([[:space:]]|$$)' "$(DIR)/u1-boot-startup.S"
	$(CROSS)gcc $(filter-out -T$(S)/Ld/Link.ld,$(FLAGS)) -T$(DIR)/u1-boot.ld -DKVM_U1=1 $(DIR)/u1-boot-startup.S $(BOOT) -Wl,-Map=$(DIR)/u1-boot.map -o $(DIR)/u1-boot.elf
	$(CROSS)gcc $(filter-out -T$(S)/Ld/Link.ld,$(FLAGS)) -T$(DIR)/u1-app.ld -flto $(if $(filter 1,$(SPI_DIAG)),-DKVM_SPI_DIAGNOSTICS) $(if $(filter 1,$(SPI_TRACE)),-DKVM_SPI_EDGE_TRACE) $(DISK_FLAGS) -DKVM_SINGLE_UPDATE -DKVM_U1=1 -DKVM_ENUMERATE=$(ENABLE) -DKVM_VID=$(VID) \
	  -DKVM_PID=$(HID_PID) -DKVM_OTHER_PID=$(CTRL_PID) $(COMMON) $(U1) \
	  -Wl,-Map=$(DIR)/u1-hid.map -o $(DIR)/u1-hid.elf
	$(CROSS)gcc $(FLAGS) $(DISK_FLAGS) -DKVM_SINGLE_UPDATE -DKVM_U1=0 -DKVM_ENUMERATE=$(ENABLE) -DKVM_VID=$(VID) \
	  -DKVM_PID=$(CTRL_PID) -DKVM_OTHER_PID=$(HID_PID) -DKVM_OLED_ADDR=$(OLED_ADDR) -DKVM_SPI_GAP_US=$(SPI_GAP_US) -DKVM_SPI_DIV=$(SPI_DIV) \
	  $(COMMON) $(U2) -Wl,-Map=$(DIR)/u2-controller.map -o $(DIR)/u2-controller.elf
	$(CROSS)size $(DIR)/u1-hid.elf $(DIR)/u2-controller.elf
	@for file in $(DIR)/*.elf; do test -z "$$($(CROSS)nm -u $$file)" || exit 1; done

test: verify-sdk
	@mkdir -p .build/test
	@$(CC) -std=gnu11 -O2 $(WARN) $(INC) -DKVM_U1=1 ch32/tests/registers.c \
	  hid/kvm_hid.c hid/hid_usb.c -o .build/test/u1
	@$(CC) -std=gnu11 -O2 $(WARN) $(INC) -Ich32/tests -DKVM_U1=1 -DKVM_MSC -DKVM_SINGLE_UPDATE \
	  ch32/tests/registers.c hid/kvm_hid.c hid/hid_usb.c update/receive.c -o .build/test/u1-disk
	@$(CC) -std=gnu11 -O2 $(WARN) $(INC) -DKVM_U1=0 -DKVM_OLED_ADDR=$(OLED_ADDR) \
	  ch32/tests/registers.c controller/controller.c controller/usb_queue.c \
	  shared/i2c_bitbang.c -o .build/test/u2
	@$(CC) -std=c11 -O2 $(WARN) ../tests/test_msc_bot.c msc/bot.c -o .build/test/msc
	@.build/test/msc
	@$(CC) -std=c11 -O2 $(WARN) ../tests/test_msc_read_exchange.c -o .build/test/msc-read
	@.build/test/msc-read
	@$(CC) -std=c11 -O2 $(WARN) -DKVM_MSC ../tests/test_storage_update.c update/receive.c -o .build/test/storage
	@.build/test/storage
	@.build/test/u1
	@.build/test/u1-disk
	@.build/test/u2
