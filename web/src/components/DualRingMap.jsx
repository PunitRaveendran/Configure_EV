import React, { useEffect, useRef } from 'react'
import maplibregl from 'maplibre-gl'

function getOuterRingStyle(reportedStatus) {
  switch (reportedStatus) {
    case 'AVAILABLE':
      return { stroke: '#10b981', dasharray: 'none', label: 'Solid' }
    case 'CHARGING':
      return { stroke: '#38bdf8', dasharray: '4 2', label: 'Dashed' }
    case 'FAULTED':
      return { stroke: '#f59e0b', dasharray: '6 2', label: 'Long-Dash' }
    case 'OFFLINE':
    default:
      return { stroke: '#64748b', dasharray: '2 3', label: 'Dotted' }
  }
}

function getInnerGlyph(pStart) {
  if (pStart >= 0.7) {
    return { fill: '#10b981', shape: 'circle', text: '✓' }
  }
  if (pStart >= 0.4) {
    return { fill: '#f59e0b', shape: 'diamond', text: '?' }
  }
  return { fill: '#ef4444', shape: 'cross', text: '✕' }
}

function buildMarkerSvg(connector, isSelected) {
  const outer = getOuterRingStyle(connector.reported_status)
  const inner = getInnerGlyph(connector.p_start)
  const disagrees = connector.reported_status === 'AVAILABLE' && connector.p_start < 0.5
  const size = isSelected ? 34 : 26

  let innerShapeSvg = ''
  if (inner.shape === 'circle') {
    innerShapeSvg = `<circle cx="14" cy="14" r="6" fill="${inner.fill}" />`
  } else if (inner.shape === 'diamond') {
    innerShapeSvg = `<polygon points="14,7 21,14 14,21 7,14" fill="${inner.fill}" />`
  } else {
    innerShapeSvg = `
      <circle cx="14" cy="14" r="6.5" fill="${inner.fill}" />
      <path d="M11 11 L17 17 M17 11 L11 17" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round" />
    `
  }

  return `
    <svg width="${size}" height="${size}" viewBox="0 0 28 28" style="cursor:pointer;filter:${disagrees ? 'drop-shadow(0 0 5px #ef4444)' : 'none'}">
      ${isSelected ? '<circle cx="14" cy="14" r="13" fill="none" stroke="#ffffff" stroke-width="1.5" />' : ''}
      <circle cx="14" cy="14" r="10.5" fill="#090d16" stroke="${outer.stroke}" stroke-width="3" stroke-dasharray="${outer.dasharray}" />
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
              tiles: ['https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png'],
              tileSize: 256,
              attribution: '&copy; OpenStreetMap &copy; CARTO',
            },
          },
          layers: [
            {
              id: 'osm-tiles',
              type: 'raster',
              source: 'osm',
            },
          ],
        },
        center: [80.225, 13.025],
        zoom: 11.2,
      })
      mapInstanceRef.current = map
    } catch {
      // Headless / jsdom fallback where WebGL context is unavailable
      mapInstanceRef.current = null
    }

    return () => {
      if (map) {
        map.remove()
      }
      markersRef.current.clear()
    }
  }, [])

  useEffect(() => {
    const map = mapInstanceRef.current
    if (!map) return

    // Group by site_id or render one marker per site (representative worst connector)
    const siteRep = new Map()
    for (const c of connectors) {
      const existing = siteRep.get(c.site_id)
      if (!existing || c.p_start < existing.p_start) {
        siteRep.set(c.site_id, c)
      }
    }

    const activeSiteIds = new Set()
    for (const [siteId, c] of siteRep.entries()) {
      activeSiteIds.add(siteId)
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
        el.addEventListener('click', () => {
          onSelectConnector(entryObj.connector)
        })
        const marker = new maplibregl.Marker({ element: el })
          .setLngLat([c.lon, c.lat])
          .addTo(map)
        const entryObj = { marker, el, connector: c }
        markersRef.current.set(siteId, entryObj)
      }
    }
  }, [connectors, selectedId, onSelectConnector])

  return (
    <div className="map-container" data-testid="dual-ring-map">
      <div ref={mapContainerRef} style={{ width: '100%', height: '100%' }} />
      <div className="map-legend">
        <div style={{ fontWeight: 700, marginBottom: '4px', color: '#f8fafc' }}>
          Dual-Ring Site Encoding (Color + Shape/Pattern)
        </div>
        <div className="legend-grid">
          <div>
            <div style={{ color: '#94a3b8', fontWeight: 600 }}>Outer Ring (Reported)</div>
            <div className="legend-item">
              <span style={{ color: '#10b981' }}>◯ Solid</span> AVAILABLE
            </div>
            <div className="legend-item">
              <span style={{ color: '#38bdf8' }}>◌ Dashed</span> CHARGING
            </div>
            <div className="legend-item">
              <span style={{ color: '#f59e0b' }}>╌ Long-Dash</span> FAULTED
            </div>
            <div className="legend-item">
              <span style={{ color: '#64748b' }}>┈ Dotted</span> OFFLINE
            </div>
          </div>
          <div>
            <div style={{ color: '#94a3b8', fontWeight: 600 }}>Inner Core (Belief)</div>
            <div className="legend-item">
              <span style={{ color: '#10b981' }}>● Circle</span> Healthy (p ≥ 0.70)
            </div>
            <div className="legend-item">
              <span style={{ color: '#f59e0b' }}>◆ Diamond</span> Uncertain (0.4–0.7)
            </div>
            <div className="legend-item">
              <span style={{ color: '#ef4444' }}>✕ Cross</span> Dead-end / Fault (p &lt; 0.4)
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
