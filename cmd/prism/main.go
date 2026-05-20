package main

import (
	"log"
	"prism/internal/app"
)

func main() {
	if err := app.Run("config/config.json", "web/static"); err != nil {
		log.Fatal(err)
	}
}
