package config

import (
	"encoding/json"
	"fmt"
	"os"
	"prism/internal/domain"
)

type Config struct {
	MQTT struct {
		Broker   string `json:"broker"`
		Username string `json:"username"`
		Password string `json:"password"`
		Topic    string `json:"topic"`
	} `json:"mqtt"`

	HTTP struct {
		Listen string `json:"listen"`
	} `json:"http"`

	Rooms map[string]domain.RoomConfig `json:"rooms"`
}

func Load(path string) (Config, error) {
	var config Config

	data, err := os.ReadFile(path)
	if err != nil {
		return config, err
	}

	if err := json.Unmarshal(data, &config); err != nil {
		return config, err
	}

	if config.HTTP.Listen == "" {
		config.HTTP.Listen = ":8080"
	}

	if config.MQTT.Topic == "" {
		config.MQTT.Topic = "home/presence/raw/+/+/snapshot"
	}

	return config, nil
}

func Validate(config Config) error {
	for id, room := range config.Rooms {
		if len(room.Polygon) < 3 {
			return fmt.Errorf("room %q must have at least 3 polygon points", id)
		}

		for _, sensor := range room.Sensors {
			if sensor.ID == "" {
				return fmt.Errorf("room %q sensor id is required", id)
			}
		}

	}

	return nil
}
