package tracking

import (
	"fmt"
	"prism/internal/domain"
	"prism/internal/geometry"
	"strconv"
	"strings"
	"time"
)

type TargetInput struct {
	ID       int
	X        string
	Y        string
	Distance string
}

func TransformTargetToObservation(
	rooms map[string]domain.RoomConfig,
	sourceRoomID string,
	sensor domain.SensorConfig,
	target TargetInput,
) domain.SensorObservation {
	now := time.Now().Format(time.RFC3339Nano)

	observationID := fmt.Sprintf(
		"%s:%s:%d",
		sourceRoomID,
		sensor.ID,
		target.ID,
	)

	observation := domain.SensorObservation{
		ID:             observationID,
		SourceRoom:     sourceRoomID,
		SourceSensorID: sensor.ID,
		SourceTargetID: target.ID,
		Valid:          false,
		LastSeen:       now,
	}

	rawX, okX := parseHAFloat(target.X)

	var rawY float64
	var okY bool

	if target.Y != "" {
		rawY, okY = parseHAFloat(target.Y)
	}

	if !okY && target.Distance != "" {
		rawY, okY = parseHAFloat(target.Distance)
	}

	observation.RawX = rawX
	observation.RawY = rawY

	if !okX || !okY {
		return observation
	}

	if rawX == 0 && rawY == 0 {
		return observation
	}

	// Sensor-local coords
	// rawX = left/right from sensor
	// rawY = forward from sensor
	globalX, globalY := geometry.SensorLocalToGlobal(
		sensor.X,
		sensor.Y,
		sensor.RotationDegrees,
		rawX,
		rawY,
	)

	observation.X = globalX
	observation.Y = globalY
	observation.InRoom = geometry.FindContainingRoom(rooms, domain.Point{X: globalX, Y: globalY})
	observation.Valid = true

	return observation
}

func parseHAFloat(value string) (float64, bool) {
	value = strings.TrimSpace(strings.ToLower(value))

	if value == "" ||
		value == "unknown" ||
		value == "unavailable" ||
		value == "none" ||
		value == "null" {
		return 0, false
	}

	f, err := strconv.ParseFloat(value, 64)
	if err != nil {
		return 0, false
	}

	return f, true
}
