package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestSourceEnumerationAndSelection(t *testing.T) {
	root, dev := t.TempDir(), t.TempDir()
	for name, i := range map[string]string{"video0": "0", "video1": "1", "video2": "2", "video-bad": "3"} {
		p := filepath.Join(root, name)
		if err := os.MkdirAll(p, 0700); err != nil {
			t.Fatal(err)
		}
		for k, v := range map[string]string{"index": i, "name": "Example " + i} {
			if err := os.WriteFile(filepath.Join(p, k), []byte(v), 0600); err != nil {
				t.Fatal(err)
			}
		}
	}
	sources := enumerateSources(root, dev, func(path string) bool { return filepath.Base(path) != "video1" })
	if len(sources) != 2 || sources[0].ID == sources[1].ID || sources[0].Node != filepath.Join(dev, "video0") {
		t.Fatal(sources)
	}
	v := videoConfig{fake: true}
	a, def := v.sources()
	if len(a) != 2 || def != "mock-a" {
		t.Fatal(a, def)
	}
	if c, err := v.selectSource("mock-b"); err != nil || c.path != "mock-b" {
		t.Fatal(c, err)
	}
	if _, err := v.selectSource("/dev/video1"); err == nil {
		t.Fatal("arbitrary input accepted")
	}
}
