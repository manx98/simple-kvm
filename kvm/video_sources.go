package main

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
)

type videoSource struct {
	ID    string `json:"id"`
	Label string `json:"label"`
	Node  string `json:"node,omitempty"`
}

func sourceID(text string) string {
	h := sha256.Sum256([]byte(text))
	return hex.EncodeToString(h[:12])
}

func (v videoConfig) sources() ([]videoSource, string) {
	if v.fake {
		return []videoSource{{ID: "mock-a", Label: "模拟采集卡 A"}, {ID: "mock-b", Label: "模拟采集卡 B"}}, "mock-a"
	}
	all := linuxSources()
	def := ""
	if v.path != "" {
		target, _ := filepath.EvalSymlinks(v.path)
		for _, s := range all {
			if s.Node == target {
				def = s.ID
				break
			}
		}
	} else if len(all) == 1 {
		def = all[0].ID
	}
	return all, def
}

func (v videoConfig) selectSource(id string) (videoConfig, error) {
	all, def := v.sources()
	if id == "" {
		id = def
	}
	if id == "" {
		if v.path != "" && len(all) > 0 {
			return videoConfig{}, errors.New("启动参数指定的采集设备不可用，请重新选择")
		}
		if len(all) > 0 {
			return videoConfig{}, errors.New("请先选择 MJPEG 采集设备")
		}
		return videoConfig{}, errors.New("未发现支持 MJPEG 的采集设备，请检查设备和读写权限")
	}
	i := slices.IndexFunc(all, func(s videoSource) bool { return s.ID == id })
	if i < 0 {
		return videoConfig{}, errors.New("所选采集设备已不可用，请刷新列表")
	}
	if v.fake {
		if id == "mock-b" {
			v.path = id
		}
		return v, nil
	}
	v.path = all[i].Node
	return v, nil
}

func enumerateSources(root, dev string, probe func(string) bool) []videoSource {
	out := make([]videoSource, 0)
	entries, err := os.ReadDir(root)
	if err != nil {
		return out
	}
	for _, e := range entries {
		node := e.Name()
		if !strings.HasPrefix(node, "video") || len(node) <= 5 || strings.Trim(node[5:], "0123456789") != "" {
			continue
		}
		path := filepath.Join(dev, node)
		sys := filepath.Join(root, node)
		b, err := os.ReadFile(filepath.Join(sys, "name"))
		if err != nil || !probe(path) {
			continue
		}
		real, err := filepath.EvalSymlinks(sys)
		if err != nil {
			continue
		}
		idx, _ := os.ReadFile(filepath.Join(sys, "index"))
		// sysfs platform/interface path + interface node index remains
		// stable across ordinary videoN renumbering on the same port.
		out = append(out, videoSource{sourceID(filepath.Dir(real) + "/" + strings.TrimSpace(string(idx))), strings.TrimSpace(string(b)), path})
	}
	// Ambiguous index information is unusual; still expose each endpoint.
	for i, s := range out {
		if slices.ContainsFunc(out[i+1:], func(other videoSource) bool { return other.ID == s.ID }) {
			base := s.ID
			for j := i; j < len(out); j++ {
				if out[j].ID == base {
					out[j].ID = sourceID(base + ":" + out[j].Node)
				}
			}
		}
	}
	return out
}
