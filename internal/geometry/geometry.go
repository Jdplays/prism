package geometry

import (
	"math"
	"prism/internal/domain"
)

func PointInPolygon(point domain.Point, polygon []domain.Point) bool {
	if len(polygon) < 3 {
		return false
	}

	inside := false
	j := len(polygon) - 1

	for i := 0; i < len(polygon); i++ {
		xi, yi := polygon[i].X, polygon[i].Y
		xj, yj := polygon[j].X, polygon[j].Y

		intersects := ((yi > point.Y) != (yj > point.Y)) &&
			(point.X < (xj-xi)*(point.Y-yi)/(yj-yi)+xi)

		if intersects {
			inside = !inside
		}

		j = i
	}

	return inside
}

func SensorLocalToGlobal(sensorX, sensorY, rotationDegrees, localX, localY float64) (float64, float64) {
	rad := rotationDegrees * math.Pi / 180

	fx := math.Sin(rad)
	fy := math.Cos(rad)

	rx := math.Cos(rad)
	ry := -math.Sin(rad)

	roomX := sensorX + localX*rx + localY*fx
	roomY := sensorY + localX*ry + localY*fy

	return roomX, roomY
}

func FindContainingRoom(rooms map[string]domain.RoomConfig, point domain.Point) string {
	for roomID, room := range rooms {
		if PointInPolygon(point, room.Polygon) {
			return roomID
		}
	}

	return ""
}
