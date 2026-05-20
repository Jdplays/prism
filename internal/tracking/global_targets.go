package tracking

import (
	"fmt"
	"math"
	"prism/internal/domain"
	"sort"
	"time"
)

const (
	dedupeDistance = 750.0
	dedupeWindow   = 500 * time.Millisecond
)

type observationCluster struct {
	observations []domain.SensorObservation
}

func RebuildGlobalTargets(observations map[string]domain.SensorObservation) map[string]domain.GlobalTarget {
	targets := make(map[string]domain.GlobalTarget)

	clusters := buildObservationClusters(observations)

	for i, cluster := range clusters {
		id := fmt.Sprintf("gt_%03d", i)
		targets[id] = buildGlobalTarget(id, cluster)
	}

	return targets
}

func buildObservationClusters(observations map[string]domain.SensorObservation) []observationCluster {
	validObservations := sortedValidObservations(observations)
	clusters := make([]observationCluster, 0)

	for _, observation := range validObservations {
		clusterIndex := findMatchingCluster(observation, clusters)

		if clusterIndex == -1 {
			clusters = append(clusters, observationCluster{
				observations: []domain.SensorObservation{observation},
			})
			continue
		}

		clusters[clusterIndex].observations = append(clusters[clusterIndex].observations, observation)
	}

	return clusters
}

func sortedValidObservations(observations map[string]domain.SensorObservation) []domain.SensorObservation {
	validObservations := make([]domain.SensorObservation, 0, len(observations))

	for _, observation := range observations {
		if !observation.Valid {
			continue
		}

		validObservations = append(validObservations, observation)
	}

	sort.Slice(validObservations, func(i, j int) bool {
		if validObservations[i].LastSeen == validObservations[j].LastSeen {
			return validObservations[i].ID < validObservations[j].ID
		}

		return validObservations[i].LastSeen < validObservations[j].LastSeen
	})

	return validObservations
}

func findMatchingCluster(observation domain.SensorObservation, clusters []observationCluster) int {
	for i, cluster := range clusters {
		if canJoinCluster(observation, cluster) {
			return i
		}
	}

	return -1
}

func canJoinCluster(observation domain.SensorObservation, cluster observationCluster) bool {
	for _, existing := range cluster.observations {
		if observation.SourceSensorID == existing.SourceSensorID {
			continue
		}

		if observationDistance(observation, existing) > dedupeDistance {
			continue
		}

		timeDelta, ok := observationTimeDelta(observation, existing)
		if !ok {
			continue
		}

		if timeDelta <= dedupeWindow {
			return true
		}
	}

	return false
}

func buildGlobalTarget(id string, cluster observationCluster) domain.GlobalTarget {
	var x float64
	var y float64

	observationIDs := make([]string, 0, len(cluster.observations))

	for _, observation := range cluster.observations {
		x += observation.X
		y += observation.Y
		observationIDs = append(observationIDs, observation.ID)
	}

	sort.Strings(observationIDs)

	count := float64(len(cluster.observations))

	return domain.GlobalTarget{
		ID:             id,
		X:              x / count,
		Y:              y / count,
		InRoom:         clusterRoom(cluster),
		LastSeen:       latestLastSeen(cluster),
		ObservationIDs: observationIDs,
		Confidence:     clusterConfidence(cluster),
	}
}

func observationDistance(a, b domain.SensorObservation) float64 {
	dx := a.X - b.X
	dy := a.Y - b.Y

	return math.Sqrt(dx*dx + dy*dy)
}

func observationTimeDelta(a, b domain.SensorObservation) (time.Duration, bool) {
	aLastSeen, err := time.Parse(time.RFC3339Nano, a.LastSeen)
	if err != nil {
		return 0, false
	}

	bLastSeen, err := time.Parse(time.RFC3339Nano, b.LastSeen)
	if err != nil {
		return 0, false
	}

	delta := aLastSeen.Sub(bLastSeen)
	if delta < 0 {
		delta = -delta
	}

	return delta, true
}

func latestLastSeen(cluster observationCluster) string {
	var latest time.Time
	var latestValue string

	for _, observation := range cluster.observations {
		lastSeen, err := time.Parse(time.RFC3339Nano, observation.LastSeen)
		if err != nil {
			continue
		}

		if latestValue == "" || lastSeen.After(latest) {
			latest = lastSeen
			latestValue = observation.LastSeen
		}
	}

	return latestValue
}

func clusterRoom(cluster observationCluster) string {
	roomCounts := make(map[string]int)

	for _, observation := range cluster.observations {
		if observation.InRoom == "" {
			continue
		}

		roomCounts[observation.InRoom]++
	}

	bestRoom := ""
	bestCount := 0

	for room, count := range roomCounts {
		if count > bestCount || count == bestCount && room < bestRoom {
			bestRoom = room
			bestCount = count
		}
	}

	return bestRoom
}

func clusterConfidence(cluster observationCluster) float64 {
	confidence := 0.5 + float64(len(cluster.observations)-1)*0.25

	if confidence > 0.95 {
		return 0.95
	}

	return confidence
}
