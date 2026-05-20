package tracking

import (
	"encoding/json"
	"prism/internal/domain"
	"sync"
	"time"
)

const observationTTL = 500 * time.Millisecond

type Store struct {
	mu    sync.RWMutex
	state domain.TrackingState
	sse   map[chan []byte]struct{}
}

func NewStore() *Store {
	return &Store{
		state: domain.TrackingState{
			UpdatedAt:     time.Now().Format(time.RFC3339Nano),
			Observations:  make(map[string]domain.SensorObservation),
			GlobalTargets: make(map[string]domain.GlobalTarget),
		},
		sse: make(map[chan []byte]struct{}),
	}
}

func (s *Store) UpdateObservations(observations []domain.SensorObservation) {
	s.mu.Lock()
	defer s.mu.Unlock()

	now := time.Now()
	s.state.UpdatedAt = now.Format(time.RFC3339Nano)

	for _, observation := range observations {
		if !observation.Valid {
			delete(s.state.Observations, observation.ID)
			continue
		}

		s.state.Observations[observation.ID] = observation
	}

	s.cleanupOldObservationsLocked(now)

	s.state.GlobalTargets = RebuildGlobalTargets(s.state.Observations)

	s.broadcastLocked()
}

func (s *Store) cleanupOldObservationsLocked(now time.Time) {
	for id, observation := range s.state.Observations {
		lastSeen, err := time.Parse(time.RFC3339Nano, observation.LastSeen)
		if err != nil {
			delete(s.state.Observations, id)
			continue
		}

		if now.Sub(lastSeen) > observationTTL {
			delete(s.state.Observations, id)
		}
	}
}

func (s *Store) broadcastLocked() {
	payload, err := json.Marshal(s.state)
	if err != nil {
		return
	}

	for ch := range s.sse {
		select {
		case ch <- payload:
		default:
		}
	}
}

func (s *Store) GetState() domain.TrackingState {
	s.mu.RLock()
	defer s.mu.RUnlock()
	return s.state
}

func (s *Store) Subscribe() chan []byte {
	ch := make(chan []byte, 8)

	s.mu.Lock()
	s.sse[ch] = struct{}{}
	s.mu.Unlock()

	return ch
}

func (s *Store) Unsubscribe(ch chan []byte) {
	s.mu.Lock()
	delete(s.sse, ch)
	close(ch)
	s.mu.Unlock()
}
