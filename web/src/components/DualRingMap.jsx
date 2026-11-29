import React, { useEffect, useRef } from 'react'
import maplibregl from 'maplibre-gl'

function getOuterRingStyle(reportedStatus) {
  switch (reportedStatus) {
    case 'AVAILABLE':
      return { stroke: '#10b981', dasharray: 'none' }
    case 'CHARGING':
      return { stroke: '#38bdf8', dasharray: '4 2' }
    case 'FAULTED':
      return { stroke: '#f59e0b', dasharray: '6 2' }
    case 'OFFLINE':
    default:
      return { stroke: '#71717a', dasharray: '2 3' }
  }
}

function getInnerGlyph(pStart) {
  if (pStart >= 0.7) {
    return { fill: '#10b981', shape: 'circle' }
  }
  if (pStart >= 0.4) {
    return { fill: '#f59e0b', shape: 'diamond' }
  }
  return { fill: '#f43f5e', shape: 'cross' }
}

function buildMarkerSvg(connector, isSelected) {
  const outer = getOuterRingStyle(connector.reported_status)
  const inner = getInnerGlyph(connector.p_start)
  const disagrees = connector.reported_status === 'AVAILABLE' && connector.p_start < 0.5
  const size = isSelected ? 32 : 24

  let innerShapeSvg = ''
  if (inner.shape === 'circle') {
    innerShapeSvg = `<circle cx="14" cy="14" r="5" fill="${inner.fill}" />`
  } else if (inner.shape === 'diamond') {
    innerShapeSvg = `<polygon points="14,7.5 20.5,14 14,20.5 7.5,14" fill="${inner.fill}" />`
  } else {
    innerShapeSvg = `
      <circle cx="14" cy="14" r="6" fill="${inner.fill}" />
      <path d="M11.2 11.2 L16.8 16.8 M16.8 11.2 L11.2 16.8" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round" />
    `
  }

  return `
    <svg width="${size}" height="${size}" viewBox="0 0 28 28" style="cursor:pointer;filter:${disagrees ? 'drop-shadow(0 0 6px rgba(244,63,94,0.85))' : 'none'}">
      ${isSelected ? '<circle cx="14" cy="14" r="13" fill="none" stroke="#fafafa" stroke-width="1.4" />' : ''}
      <circle cx="14" cy="14" r="10" fill="#09090b" stroke="${outer.stroke}" stroke-width="2.6" stroke-dasharray="${outer.dasharray}" />
      ${innerShapeSvg}
    </svg>
  `
}

export default function DualRingMap({ connectors, selectedId, onSelectConnector }) {
  const mapContainerRef = useRef(null)
  const mapInstanceRef = useRef(null)
  const markersRef = useRef(new Map())

  useEffect(() => {
    if (!mapContainerRef.current) return

    let map = null
    try {
      map = new maplibregl.Map({
        container: mapContainerRef.current,
        style: {
          version: 8,
          sources: {
            osm: {
              type: 'raster',
              tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
              tileSize: 256,
              attribution: '&copy; OpenStreetMap contributors',
            },
          },
          layers: [
            {
              id: 'osm-dark',
              type: 'raster',
              source: 'osm',
              paint: {
                'raster-saturation': -0.88,
                'raster-brightness-min': 0.0,
                'raster-brightness-max': 0.35,
                'raster-contrast': 0.25,
              },
            },
          ],
        },
        center: [80.225, 13.025],
        zoom: 11.2,
      })
      mapInstanceRef.current = map
    } catch {
      mapInstanceRef.current = null
    }

    return () => {
      if (map) map.remove()
      markersRef.current.clear()
    }
  }, [])

  useEffect(() => {
    const map = mapInstanceRef.current
    if (!map) return

    const siteRep = new Map()
    for (const c of connectors) {
      const existing = siteRep.get(c.site_id)
      if (!existing || c.p_start < existing.p_start) {
        siteRep.set(c.site_id, c)
      }
    }

    for (const [siteId, c] of siteRep.entries()) {
      const isSelected = c.connector_id === selectedId
      const svgHtml = buildMarkerSvg(c, isSelected)

      if (markersRef.current.has(siteId)) {
        const entry = markersRef.current.get(siteId)
        entry.el.innerHTML = svgHtml
        entry.connector = c
      } else {
        const el = document.createElement('div')
        el.innerHTML = svgHtml
        el.title = `${c.site_id} (${c.connector_id}) | Reported: ${c.reported_status} | Belief P(start): ${c.p_start}`
        const entryObj = { marker: null, el, connector: c }
        el.addEventListener('click', () => onSelectConnector(entryObj.connector))
        entryObj.marker = new maplibregl.Marker({ element: el })
          .setLngLat([c.lon, c.lat])
          .addTo(map)
        markersRef.current.set(siteId, entryObj)
      }
    }
  }, [connectors, selectedId, onSelectConnector])

  return (
    <div style={{ width: '100%', height: '100%' }} data-testid="dual-ring-map">
      <div ref={mapContainerRef} style={{ width: '100%', height: '100%' }} />
      <div className="hud-legend">
        <div style={{ fontWeight: 600, fontSize: '11px', color: '#fafafa' }}>
          Site Encoding (Color + Shape/Pattern)
        </div>
        <div className="legend-cols">
          <div>
            <div style={{ color: '#71717a', fontSize: '10px', fontWeight: 600, marginBottom: '3px' }}>
              OUTER RING (REPORTED)
            </div>
            <div className="legend-row">
              <svg width="12" height="12" viewBox="0 0 12 12"><circle cx="6" cy="6" r="4.5" fill="none" stroke="#10b981" strokeWidth="2"/></svg>
              Available (Solid)
            </div>
            <div className="legend-row">
              <svg width="12" height="12" viewBox="0 0 12 12"><circle cx="6" cy="6" r="4.5" fill="none" stroke="#38bdf8" strokeWidth="2" strokeDasharray="3 1.5"/></svg>
              Charging (Dashed)
            </div>
            <div className="legend-row">
              <svg width="12" height="12" viewBox="0 0 12 12"><circle cx="6" cy="6" r="4.5" fill="none" stroke="#f59e0b" strokeWidth="2" strokeDasharray="4 2"/></svg>
              Faulted (Long-Dash)
            </div>
            <div className="legend-row">
              <svg width="12" height="12" viewBox="0 0 12 12"><circle cx="6" cy="6" r="4.5" fill="none" stroke="#71717a" strokeWidth="2" strokeDasharray="1.5 2"/></svg>
              Offline (Dotted)
            </div>
          </div>
          <div>
            <div style={{ color: '#71717a', fontSize: '10px', fontWeight: 600, marginBottom: '3px' }}>
              INNER CORE (BELIEF)
            </div>
            <div className="legend-row">
              <svg width="12" height="12" viewBox="0 0 12 12"><circle cx="6" cy="6" r="4" fill="#10b981"/></svg>
              Healthy (p ≥ 0.70)
            </div>
            <div className="legend-row">
              <svg width="12" height="12" viewBox="0 0 12 12"><polygon points="6,1.5 10.5,6 6,10.5 1.5,6" fill="#f59e0b"/></svg>
              Uncertain (0.40–0.70)
            </div>
            <div className="legend-row">
              <svg width="12" height="12" viewBox="0 0 12 12"><circle cx="6" cy="6" r="4.5" fill="#f43f5e"/><path d="M4 4 L8 8 M8 4 L4 8" stroke="#fff" strokeWidth="1.4"/></svg>
              Dead-end / Fault (&lt; 0.40)
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
