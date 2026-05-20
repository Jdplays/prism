package httpserver

import (
	"encoding/json"
	"fmt"
	"net/http"
	"prism/internal/tracking"
	"time"
)

func serveSSE(w http.ResponseWriter, r *http.Request, store *tracking.Store) {
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")

	flusher, ok := w.(http.Flusher)
	if !ok {
		http.Error(w, "streaming unsupported", http.StatusInternalServerError)
		return
	}

	ch := store.Subscribe()
	defer store.Unsubscribe(ch)

	initial, _ := json.Marshal(store.GetState())
	fmt.Fprintf(w, "data: %s\n\n", initial)
	flusher.Flush()

	for {
		select {
		case <-r.Context().Done():
			return

		case payload := <-ch:
			fmt.Fprintf(w, "data: %s\n\n", payload)
			flusher.Flush()

		case <-time.After(25 * time.Second):
			fmt.Fprintf(w, ": keepalive\n\n")
			flusher.Flush()
		}
	}
}
