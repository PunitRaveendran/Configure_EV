import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { Activity, AlertTriangle, Play, Pause, RotateCcw, StepForward, Wrench, Zap } from 'lucide-react'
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
            // ignore parse errors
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
      // ignore in offline tests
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
    <div className="dashboard-shell">
      {/* Permanent Simulated Data Banner */}
      <div className="sim-banner" data-testid="sim-banner">
        <span>⚠ {state.banner || 'SIMULATED DATA'} — Synthetic Chennai EV Charging Network (Configure 2026)</span>
        <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
          <span className={`mode-pill ${isReplay ? 'replay' : 'live'}`} data-testid="mode-badge">
            {isReplay ? 'REPLAY (DEV ONLY — NOT LIVE CONDENSE)' : state.mode}
          </span>
          <span style={{ fontSize: '0.72rem', opacity: 0.9 }}>
            WS: {wsConnected ? 'CONNECTED' : 'STANDBY'}
          </span>
        </div>
      </div>

      {/* Top Controls Bar */}
      <header className="topbar">
        <div className="brand">
          <Zap size={20} color="#38bdf8" />
          <h1>Charger Truth</h1>
          <span style={{ fontSize: '0.78rem', color: '#94a3b8' }}>
            t = {Math.round(state.sim_time_sec || 0)}s
          </span>
        </div>

        <div className="controls">
          <select
            aria-label="Scenario"
            value={state.scenario}
            onChange={(e) => postControl('scenario', { scenario: e.target.value, seed: 0 })}
          >
            <option value="baseline">Scenario: Baseline</option>
            <option value="site_outage">Scenario: Site Outage</option>
            <option value="operator_outage">Scenario: Operator Outage</option>
            <option value="firmware_bug">Scenario: Firmware Bug</option>
            <option value="slow_degradation">Scenario: Slow Degradation</option>
            <option value="vehicle_side_heavy">Scenario: Vehicle Noise Heavy</option>
          </select>

          <button className="danger" onClick={() => postControl('inject', { fault_type: 'site_outage' })}>
            Inject Site Outage
          </button>
          <button className="danger" onClick={() => postControl('inject', { fault_type: 'operator_outage' })}>
            Inject Operator Outage
          </button>
          <button className="danger" onClick={() => postControl('inject', { fault_type: 'firmware_bug' })}>
            Inject Firmware Bug
          </button>

          <label style={{ fontSize: '0.76rem', color: '#94a3b8', display: 'flex', alignItems: 'center', gap: '4px' }}>
            Speed: {state.acceleration}x
            <input
              type="range"
              min="1"
              max="100"
              value={state.acceleration}
              onChange={(e) => postControl('acceleration', { acceleration: Number(e.target.value) })}
            />
          </label>

          <button onClick={() => postControl('pause', { paused: !state.paused })}>
            {state.paused ? <Play size={14} /> : <Pause size={14} />}
          </button>
          <button onClick={() => postControl('step', { dt_sec: 60 })} title="Step +60s">
            <StepForward size={14} />
          </button>
          <button onClick={() => postControl('reset')} title="Reset Worlds">
            <RotateCcw size={14} />
          </button>
        </div>
      </header>

      {/* Main Content Grid */}
      <main className="main-grid">
        {/* Left Column: Live A/B Counters + Latency + Dual-Ring Map */}
        <section className="left-col">
          <div className="metrics-row">
            <div className="card" data-testid="counter-arm-a">
              <div className="card-title">Arm A (Reported Status)</div>
              <div style={{ fontSize: '1.35rem', fontWeight: 800, color: '#f87171' }}>
                {armA.wasted_trips} wasted trips
              </div>
              <div style={{ fontSize: '0.78rem', color: '#94a3b8' }}>
                {(armA.wasted_trip_rate * 100).toFixed(1)}% rate &middot; {armA.wasted_minutes.toFixed(1)} min lost ({armA.total_attempts} reqs)
              </div>
            </div>

            <div className="card" data-testid="counter-arm-d">
              <div className="card-title">Arm D (Charger Truth Belief)</div>
              <div style={{ fontSize: '1.35rem', fontWeight: 800, color: '#34d399' }}>
                {armD.wasted_trips} wasted trips
              </div>
              <div style={{ fontSize: '0.78rem', color: '#94a3b8' }}>
                {(armD.wasted_trip_rate * 100).toFixed(1)}% rate &middot; {armD.wasted_minutes.toFixed(1)} min lost ({armD.total_attempts} reqs)
              </div>
            </div>

            <div className="card" data-testid="latency-gauge">
              <div className="card-title" style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                <Activity size={13} /> Pipeline Latency (emit - ingest)
              </div>
              <div style={{ fontSize: '1.25rem', fontWeight: 800, color: '#38bdf8' }}>
                p50: {lat.p50_ms.toFixed(1)}ms &middot; p95: {lat.p95_ms.toFixed(1)}ms
              </div>
              <div style={{ fontSize: '0.78rem', color: '#94a3b8' }}>
                {lat.count} events measured (target &lt; 500ms)
              </div>
            </div>
          </div>

          <DualRingMap
            connectors={state.connectors}
            selectedId={selectedConnectorId}
            onSelectConnector={handleSelectConnector}
          />
        </section>

        {/* Right Column: Cluster Alerts, Ranked Repair Queue, Connector Detail */}
        <aside className="right-col">
          <div className="card" data-testid="alert-feed">
            <div className="card-title" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <AlertTriangle size={14} color="#f59e0b" /> Cluster Alert Feed ({state.alerts.length})
            </div>
            <div className="scroll-list">
              {state.alerts.length === 0 ? (
                <div style={{ fontSize: '0.8rem', color: '#64748b' }}>No active cluster alerts.</div>
              ) : (
                state.alerts.map((al) => {
                  const groupedTicket = state.tickets.find((t) => t.cluster_alert_id === al.alert_id)
                  return (
                    <div key={al.alert_id} className="alert-item">
                      <div style={{ fontWeight: 700 }}>
                        [{al.group_type.toUpperCase()}] {al.group_key} (LLR={al.llr}, {al.window_min}m)
                      </div>
                      <div style={{ fontSize: '0.75rem', color: '#cbd5e1', marginTop: '2px' }}>
                        {al.observed_failures} failures vs {al.expected_failures} expected ({al.member_connector_ids.length} connectors)
                      </div>
                      {groupedTicket && groupedTicket.heuristic_hint && (
                        <div style={{ fontSize: '0.72rem', color: '#fde68a', marginTop: '4px' }}>
                          {groupedTicket.heuristic_hint}
                        </div>
                      )}
                    </div>
                  )
                })
              )}
            </div>
          </div>

          <div className="card" data-testid="repair-queue">
            <div className="card-title" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <Wrench size={14} color="#38bdf8" /> Ranked Repair Queue ({state.tickets.length})
            </div>
            <div className="scroll-list">
              {state.tickets.length === 0 ? (
                <div style={{ fontSize: '0.8rem', color: '#64748b' }}>Repair queue is empty.</div>
              ) : (
                state.tickets.map((t) => (
                  <div
                    key={t.ticket_id}
                    className="ticket-item"
                    onClick={() => t.target_type === 'connector' && setSelectedConnectorId(t.target_id)}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontWeight: 700 }}>
                      <span>{t.target_id} ({t.target_type})</span>
                      <span style={{ color: '#f87171' }}>Priority: {t.priority}</span>
                    </div>
                    <div style={{ fontSize: '0.72rem', color: '#94a3b8' }}>
                      P(start) = {(t.p_start * 100).toFixed(0)}% &middot; Demand = {t.demand_rate}/hr
                    </div>
                    {t.heuristic_hint && (
                      <div style={{ fontSize: '0.71rem', color: '#cbd5e1', marginTop: '3px' }}>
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
