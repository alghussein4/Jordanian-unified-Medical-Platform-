import { useEffect, useRef } from "react";
import { MapContainer, TileLayer, CircleMarker, Tooltip, GeoJSON } from "react-leaflet";

const JORDAN_CENTER = [31.5, 36.5];

export function JordanMap({
  governorates = [],
  hospitalSnapshots = [],
  outbreaks = [],
  height = 460,
}) {
  return (
    <div className="rounded-2xl overflow-hidden border border-border" style={{ height }}>
      <MapContainer
        center={JORDAN_CENTER}
        zoom={7}
        scrollWheelZoom={false}
        style={{ height: "100%", width: "100%" }}
      >
        <TileLayer
          attribution='&copy; OpenStreetMap'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />

        {governorates.map((g) =>
          g.geojson?.geometry ? (
            <GeoJSON
              key={`g-${g.id}`}
              data={g.geojson}
              style={{
                color: "var(--color-primary)",
                weight: 1,
                opacity: 0.5,
                fillColor: "var(--color-primary)",
                fillOpacity: 0.04,
              }}
            />
          ) : null
        )}

        {hospitalSnapshots.map((s) => {
          const ok = s.surgical_team_available && (s.icu_beds_available || 0) > 0;
          const auth = s.is_transplant_authorized;
          const color = !auth ? "var(--color-text-muted)" : ok ? "var(--color-success)" : "var(--color-warning)";
          return (
            <CircleMarker
              key={`h-${s.id}`}
              center={[s.lat ?? 31.95, s.lng ?? 35.93]}
              radius={auth ? 9 : 6}
              pathOptions={{ color, fillColor: color, fillOpacity: 0.6, weight: 2 }}
            >
              <Tooltip direction="top" offset={[0, -6]} opacity={1}>
                <div className="text-xs">
                  <div className="font-semibold">{s.hospital_name}</div>
                  <div>{s.governorate}</div>
                  <div>ICU beds: {s.icu_beds_available}</div>
                  <div>Surgical team: {s.surgical_team_available ? "Yes" : "No"}</div>
                  {auth ? "Transplant authorised" : "Routine care only"}
                </div>
              </Tooltip>
            </CircleMarker>
          );
        })}

        {outbreaks.map((o) => (
          <CircleMarker
            key={`o-${o.id}`}
            center={[o.lat ?? 32.55, o.lng ?? 35.85]}
            radius={18}
            pathOptions={{
              color: "var(--color-danger)",
              fillColor: "var(--color-danger)",
              fillOpacity: 0.18,
              weight: 1,
              dashArray: "4 4",
            }}
          >
            <Tooltip>
              <div className="text-xs">
                <div className="font-semibold">{o.disease}</div>
                <div>{o.governorate_name} — {o.severity}</div>
                <div>{o.transplant_relevance_note}</div>
              </div>
            </Tooltip>
          </CircleMarker>
        ))}
      </MapContainer>
    </div>
  );
}
