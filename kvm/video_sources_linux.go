package main

import (
	"encoding/binary"
	"unsafe"

	"golang.org/x/sys/unix"
)

func linuxSources() []videoSource {
	return enumerateSources("/sys/class/video4linux", "/dev", supportsMJPEG)
}

func supportsMJPEG(path string) bool {
	fd, err := unix.Open(path, unix.O_RDWR|unix.O_NONBLOCK|unix.O_CLOEXEC|unix.O_NOFOLLOW, 0)
	if err != nil {
		return false
	}
	defer unix.Close(fd)
	var st unix.Stat_t
	if unix.Fstat(fd, &st) != nil || st.Mode&unix.S_IFMT != unix.S_IFCHR {
		return false
	}
	// v4l2_fmtdesc has no pointers; its ABI size is 64 bytes.
	// ENUM_FMT index/type are the first two u32s and fourcc is at byte 44.
	for _, typ := range []uint32{1} {
		for i := uint32(0); i < 128; i++ {
			var b [64]byte
			binary.NativeEndian.PutUint32(b[0:4], i)
			binary.NativeEndian.PutUint32(b[4:8], typ)
			_, _, err := unix.Syscall(unix.SYS_IOCTL, uintptr(fd), 0xc0405602, uintptr(unsafe.Pointer(&b[0])))
			if err != 0 {
				break
			}
			if binary.NativeEndian.Uint32(b[44:48]) == 0x47504a4d {
				return true
			} // MJPG
		}
	}
	return false
}
