package mqttclient

import (
	"encoding/json"
	"fmt"
	"log"
	"prism/internal/config"
	"prism/internal/domain"
	"prism/internal/tracking"
	"time"

	mqtt "github.com/eclipse/paho.mqtt.golang"
)

func Connect(cfg config.Config, store *tracking.Store) error {
	opts := mqtt.NewClientOptions()
	opts.AddBroker(cfg.MQTT.Broker)
	opts.SetClientID(fmt.Sprintf("prism-%d", time.Now().Unix()))
	opts.SetUsername(cfg.MQTT.Username)
	opts.SetPassword(cfg.MQTT.Password)
	opts.SetAutoReconnect(true)
	opts.SetConnectRetry(true)

	opts.OnConnect = func(client mqtt.Client) {
		log.Printf("connected to MQTT broker")

		token := client.Subscribe(cfg.MQTT.Topic, 0, func(client mqtt.Client, msg mqtt.Message) {
			handleMessage(cfg, store, msg.Topic(), msg.Payload())
		})

		token.Wait()
		if err := token.Error(); err != nil {
			log.Printf("failed to subscribe to %s: %v", cfg.MQTT.Topic, err)
			return
		}

		log.Printf("subscribed to %s", cfg.MQTT.Topic)
	}

	opts.OnConnectionLost = func(client mqtt.Client, err error) {
		log.Printf("lost MQTT connection : %v", err)
	}

	client := mqtt.NewClient(opts)

	token := client.Connect()
	token.Wait()

	return token.Error()
}

func handleMessage(cfg config.Config, store *tracking.Store, topic string, payload []byte) {
	var snapshot Snapshot

	if err := json.Unmarshal(payload, &snapshot); err != nil {
		log.Printf("invalid MQTT payload on %s: %v", topic, err)
		return
	}

	roomConfig, ok := cfg.Rooms[snapshot.Room]
	if !ok {
		log.Printf("ignoring snapshot for unknown room %q", snapshot.Room)
		return
	}

	sensor, ok := domain.FindSensor(roomConfig, snapshot.DeviceID)
	if !ok {
		log.Printf("ignoring snapshot for unknown sensor %q in room %q", snapshot.DeviceID, snapshot.Room)
		return
	}

	observations := make([]domain.SensorObservation, 0, len(snapshot.Targets))

	for _, target := range snapshot.Targets {
		observation := tracking.TransformTargetToObservation(
			cfg.Rooms,
			snapshot.Room,
			sensor,
			tracking.TargetInput{
				ID:       target.ID,
				X:        target.X,
				Y:        target.Y,
				Distance: target.Distance,
			},
		)

		observations = append(observations, observation)
	}

	store.UpdateObservations(observations)
}
