package httpserver

import (
	"net/http"
	"prism/internal/config"
	"prism/internal/tracking"
)

func New(cfg config.Config, store *tracking.Store, staticDir string) http.Handler {
	mux := http.NewServeMux()

	mux.Handle("/", http.FileServer(http.Dir(staticDir)))
	mux.HandleFunc("/api/map", handleMap(cfg))
	mux.HandleFunc("/api/state", handleState(store))
	mux.HandleFunc("/api/events", handleEvents(store))

	return mux
}
