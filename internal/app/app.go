package app

import (
	"log"
	"net/http"
	"prism/internal/config"
	"prism/internal/httpserver"
	"prism/internal/mqttclient"
	"prism/internal/tracking"
)

func Run(configPath string, staticDir string) error {
	cfg, err := config.Load(configPath)
	if err != nil {
		return err
	}

	store := tracking.NewStore()

	if err := mqttclient.Connect(cfg, store); err != nil {
		return err
	}

	handler := httpserver.New(cfg, store, staticDir)

	log.Printf("web UI listening on %s", cfg.HTTP.Listen)
	return http.ListenAndServe(cfg.HTTP.Listen, handler)
}
