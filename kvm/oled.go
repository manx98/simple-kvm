package main

// Test image uses SSD1306 page order. A border and distinct corner bar
// counts make clipping, mirroring and page-order mistakes easy to spot.
func oledPattern() (frame [512]byte) {
	pixel := func(x, y int) { frame[(y/8)*128+x] |= 1 << (y % 8) }
	for x := 0; x < 128; x++ {
		pixel(x, 0)
		pixel(x, 31)
	}
	for y := 0; y < 32; y++ {
		pixel(0, y)
		pixel(127, y)
	}
	for _, p := range [][3]int{{4, 3, 1}, {111, 3, 2}, {4, 25, 3}, {106, 25, 4}} {
		for i := 0; i < p[2]; i++ {
			for dx := 0; dx < 2; dx++ {
				for dy := 0; dy < 4; dy++ {
					pixel(p[0]+4*i+dx, p[1]+dy)
				}
			}
		}
	}
	for y := 8; y < 24; y++ {
		for x := 48; x < 80; x++ {
			if (x/4+y/4)%2 == 0 {
				pixel(x, y)
			}
		}
	}
	return
}

func showOLEDTest(d device) (s state, err error) {
	if s, err = d.command(statusOp, nil); err != nil {
		return
	}
	if !s.OLEDReady {
		if s, err = d.command(oledInit, nil); err != nil {
			return
		}
	}
	frame := oledPattern()
	for page := 0; page < 4; page++ {
		for col := 0; col < 128; col += 57 {
			end := min(128, col+57)
			p := make([]byte, end-col+2)
			p[0], p[1] = byte(page), byte(col)
			copy(p[2:], frame[page*128+col:page*128+end])
			if s, err = d.command(oledChunk, p); err != nil {
				return // Do not silently retry an incomplete transfer.
			}
		}
	}
	if !s.OLEDOn {
		return d.command(oledPower, []byte{1})
	}
	return
}
