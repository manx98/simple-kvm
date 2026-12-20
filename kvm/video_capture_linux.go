//go:build linux && cgo

package main

/*
#include <errno.h>
#include <linux/videodev2.h>
#include <sys/ioctl.h>

static int video_ioctl(int fd, unsigned long request, void *arg) {
	int rc;
	do { rc = ioctl(fd, request, arg); } while (rc < 0 && errno == EINTR);
	return rc;
}

static int video_format(int fd, unsigned int *w, unsigned int *h) {
	struct v4l2_format f = { .type = V4L2_BUF_TYPE_VIDEO_CAPTURE };
	f.fmt.pix.width = *w;
	f.fmt.pix.height = *h;
	f.fmt.pix.pixelformat = V4L2_PIX_FMT_MJPEG;
	f.fmt.pix.field = V4L2_FIELD_ANY;
	if (video_ioctl(fd, VIDIOC_S_FMT, &f) < 0) return -1;
	if (f.fmt.pix.pixelformat != V4L2_PIX_FMT_MJPEG) {
		errno = ENOTSUP;
		return -1;
	}
	*w = f.fmt.pix.width;
	*h = f.fmt.pix.height;
	return 0;
}

static void video_rate(int fd, unsigned int fps) {
	struct v4l2_streamparm p = { .type = V4L2_BUF_TYPE_VIDEO_CAPTURE };
	p.parm.capture.timeperframe.numerator = 1;
	p.parm.capture.timeperframe.denominator = fps;
	video_ioctl(fd, VIDIOC_S_PARM, &p); // unsupported or rounded: keep driver rate
}

static int video_buffers(int fd, unsigned int *count) {
	struct v4l2_requestbuffers r = { .count = *count, .type = V4L2_BUF_TYPE_VIDEO_CAPTURE, .memory = V4L2_MEMORY_MMAP };
	if (video_ioctl(fd, VIDIOC_REQBUFS, &r) < 0) return -1;
	*count = r.count;
	return 0;
}

static int video_buffer(int fd, unsigned long req, unsigned int *index, unsigned int *length, unsigned int *offset, unsigned int *flags) {
	struct v4l2_buffer b = { .index = *index, .type = V4L2_BUF_TYPE_VIDEO_CAPTURE, .memory = V4L2_MEMORY_MMAP };
	if (video_ioctl(fd, req, &b) < 0) return -1;
	*index = b.index;
	*length = req == VIDIOC_DQBUF ? b.bytesused : b.length;
	*offset = b.m.offset;
	*flags = b.flags;
	return 0;
}

static int video_stream(int fd, unsigned long req) {
	enum v4l2_buf_type t = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	return video_ioctl(fd, req, &t);
}
*/
import "C"

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"time"

	"golang.org/x/sys/unix"
)

func (v videoConfig) captureDevice(ctx context.Context, f *videoFeed) error {
	fd, err := unix.Open(v.path, unix.O_RDWR|unix.O_NONBLOCK|unix.O_CLOEXEC|unix.O_NOFOLLOW, 0)
	if err != nil {
		return fmt.Errorf("打开采集设备 %s: %w", v.path, err)
	}
	defer unix.Close(fd)
	var st unix.Stat_t
	if unix.Fstat(fd, &st) != nil || st.Mode&unix.S_IFMT != unix.S_IFCHR {
		return errors.New("视频采集路径不是字符设备")
	}
	fail := func(step string, err error) error {
		return fmt.Errorf("%s %s: %w", v.path, step, err)
	}
	var width, height C.uint
	if _, err := fmt.Sscanf(v.size, "%dx%d", &width, &height); err != nil {
		return err
	}
	if rc, err := C.video_format(C.int(fd), &width, &height); rc < 0 {
		return fail("设置 MJPEG 格式失败", err)
	}
	C.video_rate(C.int(fd), C.uint(v.fps))
	count := C.uint(4)
	if rc, err := C.video_buffers(C.int(fd), &count); rc < 0 {
		return fail("申请视频缓冲区失败", err)
	}
	if count == 0 || count > 32 {
		return errors.New("驱动返回的视频缓冲区数量无效")
	}
	buffers := make([][]byte, int(count))
	defer func() {
		for _, b := range buffers {
			if b != nil {
				_ = unix.Munmap(b)
			}
		}
	}()
	buffer := func(req C.ulong, index C.uint) (C.uint, C.uint, C.uint, C.uint, error) {
		var length, offset, flags C.uint
		rc, err := C.video_buffer(C.int(fd), req, &index, &length, &offset, &flags)
		if rc >= 0 {
			err = nil
		}
		return index, length, offset, flags, err
	}
	for i := range buffers {
		_, length, offset, _, err := buffer(C.VIDIOC_QUERYBUF, C.uint(i))
		if err != nil {
			return fail("查询视频缓冲区失败", err)
		}
		if length == 0 || length > 16<<20 {
			return errors.New("驱动返回的视频缓冲区大小无效")
		}
		b, err := unix.Mmap(fd, int64(offset), int(length), unix.PROT_READ|unix.PROT_WRITE, unix.MAP_SHARED)
		if err != nil {
			return fail("映射视频缓冲区失败", err)
		}
		buffers[i] = b
		if _, _, _, _, err := buffer(C.VIDIOC_QBUF, C.uint(i)); err != nil {
			return fail("排队视频缓冲区失败", err)
		}
	}
	if rc, err := C.video_stream(C.int(fd), C.VIDIOC_STREAMON); rc < 0 {
		return fail("启动 MJPEG 失败（请检查设备是否被占用）", err)
	}
	defer C.video_stream(C.int(fd), C.VIDIOC_STREAMOFF)
	poll := []unix.PollFd{{Fd: int32(fd), Events: unix.POLLIN}}
	last := time.Now()
	for ctx.Err() == nil {
		if time.Since(last) > 5*time.Second {
			return fmt.Errorf("%s 未收到有效 MJPEG 画面（%d×%d），请检查 HDMI 输入信号", v.path, width, height)
		}
		_, err := unix.Poll(poll, 100)
		if errors.Is(err, unix.EINTR) {
			continue
		}
		if err != nil {
			return fail("等待视频帧失败", err)
		}
		if poll[0].Revents&(unix.POLLERR|unix.POLLHUP|unix.POLLNVAL) != 0 {
			return fmt.Errorf("%s 视频设备已断开或停止采集", v.path)
		}
		if poll[0].Revents&unix.POLLIN == 0 {
			continue
		}
		idx, n, _, flags, err := buffer(C.VIDIOC_DQBUF, 0)
		if errors.Is(err, unix.EAGAIN) {
			continue
		}
		if err != nil {
			return fail("读取视频帧失败", err)
		}
		if idx >= count {
			return errors.New("驱动返回的视频缓冲区编号无效")
		}
		if n <= C.uint(len(buffers[idx])) && n <= frameMax && flags&C.V4L2_BUF_FLAG_ERROR == 0 {
			if j := jpegPayload(buffers[idx][:n]); j != nil {
				f.publish(bytes.Clone(j))
				last = time.Now()
			}
		}
		if _, _, _, _, err := buffer(C.VIDIOC_QBUF, idx); err != nil {
			return fail("归还视频缓冲区失败", err)
		}
	}
	return ctx.Err()
}

// Some UVC drivers count zero padding at the end of the JPEG buffer.
func jpegPayload(b []byte) []byte {
	for len(b) > 0 && b[len(b)-1] == 0 {
		b = b[:len(b)-1]
	}
	if len(b) < 4 || b[0] != 0xff || b[1] != 0xd8 || b[len(b)-2] != 0xff || b[len(b)-1] != 0xd9 {
		return nil
	}
	return b
}
