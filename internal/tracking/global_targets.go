package tracking

import (
	"fmt"
	"prism/internal/domain"
)

func RebuildGlobalTargets(observations map[string]domain.SensorObservation) map[string]domain.GlobalTarget {
	targets := make(map[string]domain.GlobalTarget)

	i := 1

	for _, obsobservation := range observations {
		if !obsobservation.Valid {
			continue
		}

		id := fmt.Sprintf("gt_%03d", i)
		i++

		targets[id] = domain.GlobalTarget{
			ID:             id,
			X:              obsobservation.X,
			Y:              obsobservation.Y,
			InRoom:         obsobservation.InRoom,
			ObservationIDs: []string{obsobservation.ID},
			Confidence:     0.5,
			LastSeen:       obsobservation.LastSeen,
		}
	}

	return targets
}
