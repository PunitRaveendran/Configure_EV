import React from 'react'

export default function ConnectorDetail({ connector }) {
  if (!connector) {
    return (
      <div className="card" data-testid="connector-detail-empty">
        <div className="card-title">Connector Inspector</div>
        <p style={{ fontSize: '0.8rem', color: '#94a3b8' }}>
          Click any site marker on the map or a ticket in the repair queue to inspect evidence timelines and routing rationale.
        </p>
      </div>
    )
  }

  const disagrees = connector.reported_status === 'AVAILABLE' && connector.p_start < 0.5

  return (
    <div className="card" data-testid="connector-detail">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
        <div className="card-title" style={{ marginBottom: 0 }}>
          Connector: {connector.connector_id}
        </div>
        {disagrees && <span className="disagree-badge">DISAGREEMENT: SILENT DEAD-END</span>}
      </div>

      <div style={{ fontSize: '0.78rem', color: '#94a3b8', marginBottom: '8px' }}>
        Site: <strong>{connector.site_id}</strong> &middot; Operator: <strong>{connector.operator_id}</strong> &middot; FW: <strong>{connector.firmware_version}</strong>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '8px', marginBottom: '10px', fontSize: '0.8rem' }}>
        <div style={{ background: '#1e293b', padding: '6px 8px', borderRadius: '6px' }}>
          <div style={{ color: '#94a3b8', fontSize: '0.7rem' }}>Reported Status</div>
          <div style={{ fontWeight: 700 }}>{connector.reported_status}</div>
        </div>
        <div style={{ background: '#1e293b', padding: '6px 8px', borderRadius: '6px' }}>
          <div style={{ color: '#94a3b8', fontSize: '0.7rem' }}>Belief P(start)</div>
          <div style={{ fontWeight: 700, color: connector.p_start < 0.4 ? '#ef4444' : '#10b981' }}>
            {(connector.p_start * 100).toFixed(1)}% (H={connector.uncertainty.toFixed(2)})
          </div>
        </div>
      </div>

      <div style={{ fontSize: '0.76rem', background: '#0f172a', padding: '8px', borderRadius: '6px', marginBottom: '10px', borderLeft: '3px solid #38bdf8' }}>
        <div style={{ color: '#94a3b8', fontSize: '0.7rem', marginBottom: '2px' }}>Route Decision Reason</div>
        <div>{connector.latest_reason}</div>
      </div>

      <div className="card-title" style={{ marginTop: '6px' }}>Evidence Timeline (Heartbeats vs Sessions)</div>
      <div className="scroll-list" style={{ maxHeight: '140px' }}>
        {(!connector.evidence_timeline || connector.evidence_timeline.length === 0) ? (
          <div style={{ fontSize: '0.76rem', color: '#64748b' }}>No recent events recorded.</div>
        ) : (
          [...connector.evidence_timeline].reverse().map((ev, idx) => (
            <div key={idx} className="timeline-row">
              <span>
                {ev.kind === 'heartbeat' ? (
                  <span style={{ color: '#94a3b8' }}>HB: {ev.status}</span>
                ) : (
                  <span style={{ color: ev.outcome === 'STARTED' ? '#10b981' : '#ef4444', fontWeight: 600 }}>
                    SESSION: {ev.outcome} {ev.delivered_kw ? `(${ev.delivered_kw}/${ev.rated_kw} kW)` : ''}
                  </span>
                )}
              </span>
              <span style={{ color: '#64748b' }}>
                {new Date(ev.ts).toISOString().slice(11, 19)}
              </span>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
