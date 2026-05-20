package mqttclient

type Snapshot struct {
	Room      string   `json:"room"`
	DeviceID  string   `json:"device_id"`
	Timestamp string   `json:"timestamp"`
	Presence  string   `json:"presence"`
	Targets   []Target `json:"targets"`
	Source    string   `json:"source"`
}

type Target struct {
	ID       int    `json:"id"`
	X        string `json:"x"`
	Y        string `json:"y"`
	Distance string `json:"distance"`
}
