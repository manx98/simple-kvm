package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestDiscoverUniqueCTRL(t *testing.T) {
	root := t.TempDir()
	add := func(name string, raw []byte) {
		t.Helper()
		p := filepath.Join(root, name, "device")
		if err := os.MkdirAll(p, 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(p, "report_descriptor"), raw, 0600); err != nil {
			t.Fatal(err)
		}
	}
	add("hidraw8", []byte{0x05, 0x01})
	add("not-hidraw", controllerDescriptor)
	if _, err := findController(root); err == nil {
		t.Fatal("accepted non-CTRL")
	}
	add("hidraw11", controllerDescriptor)
	if got, err := findController(root); err != nil || got != "hidraw11" {
		t.Fatal(got, err)
	}
	add("hidraw4", controllerDescriptor)
	if _, err := findController(root); err == nil || !strings.Contains(err.Error(), "多个") {
		t.Fatal(err)
	}
}
