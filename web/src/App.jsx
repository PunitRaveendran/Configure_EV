import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { Activity, AlertTriangle, Pause, Play, RotateCcw, StepForward, Wrench, Zap } from 'lucide-react'
import DualRingMap from './components/DualRingMap.jsx'
import ConnectorDetail from './components/ConnectorDetail.jsx'

const EMPTY_STATE = {
  mode: 'REPLAY (DEV ONLY)',
  banner: 'SIMULATED DATA',
  sim_time_sec: 0,
  scenario: 'baseline',
  acceleration: 10,
  paused: false,
  counters: {
    arm_a: { wasted_trips: 0, wasted_trip_rate: 0, wasted_minutes: 0, total_attempts: 0 },
    arm_d: { wasted_trips: 0, wasted_trip_rate: 0, wasted_minutes: 0, total_attempts: 0 },
  },
  connectors: [],
  alerts: [],
  tickets: [],
  route_decisions: [],
  latency: { count: 0, p50_ms: 0, p95_ms: 0, max_ms: 0 },
}

export default function App({ initialData = null }) {
  const [state, setState] = useState(initialData || EMPTY_STATE)
  const [selectedConnectorId, setSelectedConnectorId] = useState(null)
  const [wsConnected, setWsConnected] = useState(false)

  useEffect(() => {
    if (initialData) return
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const wsUrl = `${protocol}//${window.location.host}/ws`
    let ws = null
    let timer = null

    const connect = () => {
      try {
        ws = new WebSocket(wsUrl)
        ws.onopen = () => setWsConnected(true)
        ws.onmessage = (evt) => {
          try {
            const data = JSON.parse(evt.data)
            if (data.type === 'state_update') {
              setState(data)
            }
          } catch {
            // ignore
          }
        }
        ws.onclose = () => {
          setWsConnected(false)
          timer = setTimeout(connect, 2000)
        }
      } catch {
        setWsConnected(false)
      }
    }

    connect()
    return () => {
      if (timer) clearTimeout(timer)
      if (ws) ws.close()
    }
  }, [initialData])

  const postControl = useCallback(async (endpoint, body = {}) => {
    try {
      await fetch(`/api/control/${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
    } catch {
      // ignore offline
    }
  }, [])

  const selectedConnector = useMemo(() => {
    if (!selectedConnectorId) return null
    return state.connectors.find((c) => c.connector_id === selectedConnectorId) || null
  }, [state.connectors, selectedConnectorId])

  const handleSelectConnector = useCallback((conn) => {
    if (conn && conn.connector_id) {
      setSelectedConnectorId(conn.connector_id)
    }
  }, [])

  const isReplay = (state.mode || '').includes('REPLAY')
  const armA = state.counters?.arm_a || EMPTY_STATE.counters.arm_a
  const armD = state.counters?.arm_d || EMPTY_STATE.counters.arm_d
  const lat = state.latency || EMPTY_STATE.latency

  return (
    <div className="app-shell">
      <header className="header-bar">
        <div className="header-left">
          <div className="brand-mark">
            <Zap size={14} />
          </div>
          <span className="brand-title">Charger Truth</span>
          <span className="sim-clock">t = {Math.round(state.sim_time_sec || 0)}s</span>
        </div>

        <div className="control-strip">
          <select
            className="ctrl-select"
            aria-label="Scenario"
            value={state.scenario}
            onChange={(e) => postControl('scenario', { scenario: e.target.value, seed: 0 })}
          >
            <option value="baseline">Baseline</option>
            <option value="site_outage">Site Outage</option>
            <option value="operator_outage">Operator Outage</option>
            <option value="firmware_bug">Firmware Bug</option>
            <option value="slow_degradation">Slow Degradation</option>
            <option value="vehicle_side_heavy">Vehicle Noise Heavy</option>
          </select>

          <div className="ctrl-divider" />

          <button className="ctrl-btn fault" onClick={() => postControl('inject', { fault_type: 'site_outage' })}>
            Inject Site Outage
          </button>
          <button className="ctrl-btn fault" onClick={() => postControl('inject', { fault_type: 'operator_outage' })}>
            Inject Operator Outage
          </button>
          <button className="ctrl-btn fault" onClick={() => postControl('inject', { fault_type: 'firmware_bug' })}>
            Inject Firmware Bug
          </button>

          <div className="ctrl-divider" />

          <label className="speed-control">
            <span className="mono">{state.acceleration}x</span>
            <input
              type="range"
              min="1"
              max="100"
              value={state.acceleration}
              onChange={(e) => postControl('acceleration', { acceleration: Number(e.target.value) })}
            />
          </label>

          <button className="ctrl-btn" onClick={() => postControl('pause', { paused: !state.paused })} title="Play / Pause">
            {state.paused ? <Play size={12} /> : <Pause size={12} />}
          </button>
          <button className="ctrl-btn" onClick={() => postControl('step', { dt_sec: 60 })} title="Step +60s">
            <StepForward size={12} />
          </button>
          <button className="ctrl-btn" onClick={() => postControl('reset')} title="Reset">
            <RotateCcw size={12} />
          </button>
        </div>

        <div className="header-right">
          <span className="pill pill-sim" data-testid="sim-banner">
            {state.banner || 'SIMULATED DATA'}
          </span>
          <span className={`pill ${isReplay ? 'pill-replay' : 'pill-live'}`} data-testid="mode-badge">
            {isReplay ? 'REPLAY (DEV ONLY)' : state.mode}
          </span>
          <span
            className="ws-dot"
            title={wsConnected ? 'WebSocket Connected' : 'WebSocket Standby'}
            style={{ background: wsConnected ? '#10b981' : '#71717a' }}
          />
        </div>
      </header>

      <main className="workspace-body">
        <section className="map-stage">
          <div className="hud-top-left">
            <div className="hud-card" data-testid="counter-arm-a">
              <div className="hud-label">Arm A &middot; Reported Status</div>
              <div className="hud-value" style={{ color: '#f43f5e' }}>
                {armA.wasted_trips} wasted trips
              </div>
              <div className="hud-sub">
                {(armA.wasted_trip_rate * 100).toFixed(1)}% &middot; {armA.wasted_minutes.toFixed(1)}m lost
              </div>
            </div>

            <div className="hud-card" data-testid="counter-arm-d">
              <div className="hud-label">Arm D &middot; Belief Routing</div>
              <div className="hud-value" style={{ color: '#10b981' }}>
                {armD.wasted_trips} wasted trips
              </div>
              <div className="hud-sub">
                {(armD.wasted_trip_rate * 100).toFixed(1)}% &middot; {armD.wasted_minutes.toFixed(1)}m lost
              </div>
            </div>

            <div className="hud-card" data-testid="latency-gauge">
              <div className="hud-label" style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                <Activity size={11} /> Pipeline Latency
              </div>
              <div className="hud-value" style={{ color: '#22d3ee' }}>
                p50: {lat.p50_ms.toFixed(1)}ms
              </div>
              <div className="hud-sub">
                p95: {lat.p95_ms.toFixed(1)}ms ({lat.count} ev)
              </div>
            </div>
          </div>

          <DualRingMap
            connectors={state.connectors}
            selectedId={selectedConnectorId}
            onSelectConnector={handleSelectConnector}
          />
        </section>

        <aside className="drawer">
          <div className="drawer-section" data-testid="alert-feed">
            <div className="section-header">
              <span className="section-title">
                <AlertTriangle size={13} color="#f59e0b" /> Cluster Alerts
              </span>
              <span className="count-chip">{state.alerts.length}</span>
            </div>
            <div className="list-scroll">
              {state.alerts.length === 0 ? (
                <div className="empty-msg">No active cluster alerts.</div>
              ) : (
                state.alerts.map((al) => {
                  const groupedTicket = state.tickets.find((t) => t.cluster_alert_id === al.alert_id)
                  return (
                    <div key={al.alert_id} className="alert-card">
                      <div className="alert-head">
                        <span>
                          [{al.group_type.toUpperCase()}] {al.group_key}
                        </span>
                        <span className="mono">LLR {al.llr}</span>
                      </div>
                      <div className="alert-meta">
                        {al.observed_failures} fails vs {al.expected_failures} exp ({al.window_min}m &middot; {al.member_connector_ids.length} units)
                      </div>
                      {groupedTicket && groupedTicket.heuristic_hint && (
                        <div className="hint-box">{groupedTicket.heuristic_hint}</div>
                      )}
                    </div>
                  )
                })
              )}
            </div>
          </div>

          <div className="drawer-section" data-testid="repair-queue">
            <div className="section-header">
              <span className="section-title">
                <Wrench size={13} color="#22d3ee" /> Repair Queue
              </span>
              <span className="count-chip">{state.tickets.length}</span>
            </div>
            <div className="list-scroll">
              {state.tickets.length === 0 ? (
                <div className="empty-msg">Repair queue is empty.</div>
              ) : (
                state.tickets.map((t) => (
                  <div
                    key={t.ticket_id}
                    className="queue-row"
                    onClick={() => t.target_type === 'connector' && setSelectedConnectorId(t.target_id)}
                  >
                    <div className="queue-top">
                      <span className="mono">{t.target_id}</span>
                      <span className="mono" style={{ color: '#f43f5e' }}>
                        Priority: {t.priority}
                      </span>
                    </div>
                    <div className="queue-sub">
                      P(start) {(t.p_start * 100).toFixed(0)}% &middot; {t.demand_rate}/hr
                    </div>
                    {t.heuristic_hint && (
                      <div style={{ fontSize: '11px', color: '#a1a1aa', marginTop: '3px' }}>
                        {t.heuristic_hint}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>

          <ConnectorDetail connector={selectedConnector} />
        </aside>
      </main>
    </div>
  )
}
