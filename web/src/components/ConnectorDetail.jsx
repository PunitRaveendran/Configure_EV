import React from 'react'

export default function ConnectorDetail({ connector }) {
  if (!connector) {
    return (
      <div className="drawer-section grow" data-testid="connector-detail-empty">
        <div className="section-header">
          <span className="section-title">Connector Inspector</span>
        </div>
        <div className="empty-msg">
          Select any site ring on the map or a ticket in the repair queue to inspect belief posteriors, evidence timelines, and routing rationale.
        </div>
      </div>
    )
  }

  const disagrees = connector.reported_status === 'AVAILABLE' && connector.p_start < 0.5

  return (
    <div className="drawer-section grow" data-testid="connector-detail">
      <div className="section-header">
        <span className="section-title mono" style={{ color: '#fafafa' }}>
          {connector.connector_id}
        </span>
        {disagrees && (
          <span
            style={{
              fontSize: '10px',
              fontWeight: 600,
              padding: '2px 6px',
              borderRadius: '4px',
              background: 'rgba(244,63,94,0.16)',
              color: '#fda4af',
              border: '1px solid rgba(244,63,94,0.4)',
            }}
          >
            SILENT DEAD-END
          </span>
        )}
      </div>

      <div style={{ fontSize: '11px', color: '#a1a1aa', marginBottom: '8px' }} className="mono">
        {connector.site_id} &middot; {connector.operator_id} &middot; {connector.firmware_version}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px', marginBottom: '6px' }}>
        <div style={{ background: '#18181b', border: '1px solid #27272a', borderRadius: '6px', padding: '6px 8px' }}>
          <div style={{ fontSize: '10px', color: '#71717a', textTransform: 'uppercase' }}>Reported</div>
          <div style={{ fontWeight: 600, fontSize: '12px' }}>{connector.reported_status}</div>
        </div>
        <div style={{ background: '#18181b', border: '1px solid #27272a', borderRadius: '6px', padding: '6px 8px' }}>
          <div style={{ fontSize: '10px', color: '#71717a', textTransform: 'uppercase' }}>Belief P(start)</div>
          <div
            className="mono"
            style={{
              fontWeight: 600,
              fontSize: '12px',
              color: connector.p_start < 0.4 ? '#f43f5e' : connector.p_start < 0.7 ? '#f59e0b' : '#10b981',
            }}
          >
            {(connector.p_start * 100).toFixed(1)}% (H={connector.uncertainty.toFixed(2)})
          </div>
        </div>
      </div>

      {/* State distribution bar */}
      <div className="prob-bar" title="Healthy / Degraded / Dead-end / Offline">
        <div style={{ width: `${(connector.p_healthy || 0) * 100}%`, background: '#10b981' }} />
        <div style={{ width: `${(connector.p_degraded || 0) * 100}%`, background: '#f59e0b' }} />
        <div style={{ width: `${(connector.p_deadend || 0) * 100}%`, background: '#f43f5e' }} />
        <div style={{ width: `${(connector.p_offline || 0) * 100}%`, background: '#71717a' }} />
      </div>

      <div className="reason-callout">
        <div style={{ fontSize: '10px', color: '#71717a', textTransform: 'uppercase', marginBottom: '2px' }}>
          Router Decision Rationale
        </div>
        {connector.latest_reason}
      </div>

      <div className="section-title" style={{ marginBottom: '6px' }}>
        Evidence Timeline
      </div>
      <div style={{ flex: 1, overflowY: 'auto' }}>
        {(!connector.evidence_timeline || connector.evidence_timeline.length === 0) ? (
          <div className="empty-msg">No recent telemetry events.</div>
        ) : (
          [...connector.evidence_timeline].reverse().map((ev, idx) => (
            <div key={idx} className="timeline-item">
              <span>
                {ev.kind === 'heartbeat' ? (
                  <span style={{ color: '#a1a1aa' }}>Heartbeat: {ev.status}</span>
                ) : (
                  <span
                    style={{
                      color: ev.outcome === 'STARTED' ? '#10b981' : '#f43f5e',
                      fontWeight: 600,
                    }}
                  >
                    Session: {ev.outcome}
                    {ev.delivered_kw ? ` (${ev.delivered_kw}/${ev.rated_kw} kW)` : ''}
                  </span>
                )}
              </span>
              <span className="mono" style={{ color: '#71717a' }}>
                {new Date(ev.ts).toISOString().slice(11, 19)}
              </span>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
