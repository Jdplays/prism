package domain

type Point struct {
	X float64 `json:"x"`
	Y float64 `json:"y"`
}

type RoomConfig struct {
	Name    string         `json:"name"`
	Polygon []Point        `json:"polygon"`
	Sensors []SensorConfig `json:"sensors"`
}

type SensorConfig struct {
	ID              string  `json:"id"`
	X               float64 `json:"x"`
	Y               float64 `json:"y"`
	RotationDegrees float64 `json:"rotation_degrees"`
}

type TrackingState struct {
	UpdatedAt string `json:"updated_at"`

	Observations  map[string]SensorObservation `json:"observations"`
	GlobalTargets map[string]GlobalTarget      `json:"global_targets"`
}

type SensorObservation struct {
	ID string `json:"id"`

	X float64 `json:"x"`
	Y float64 `json:"y"`

	RawX float64 `json:"raw_x"`
	RawY float64 `json:"raw_y"`

	SourceRoom     string `json:"source_room"`
	SourceSensorID string `json:"source_sensor"`
	SourceTargetID int    `json:"source_target_id"`

	InRoom   string `json:"in_room,omitempty"`
	Valid    bool   `json:"valid"`
	LastSeen string `json:"last_seen"`
}

type GlobalTarget struct {
	ID string `json:"id"`

	X float64 `json:"x"`
	Y float64 `json:"y"`

	InRoom string `json:"in_room,omitempty"`

	LastSeen string `json:"last_seen"`

	ObservationIDs []string `json:"observation_ids"`

	Confidence float64 `json:"confidence"`
}
