package domain

func FindSensor(room RoomConfig, sensorID string) (SensorConfig, bool) {
	for _, sensor := range room.Sensors {
		if sensor.ID == sensorID {
			return sensor, true
		}
	}

	return SensorConfig{}, false
}
