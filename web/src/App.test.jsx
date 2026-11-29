import React from 'react'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from './App.jsx'

const RECORDED_FIXTURE = {
  mode: 'REPLAY (DEV ONLY)',
  banner: 'SIMULATED DATA',
  sim_time_sec: 1200,
  scenario: 'firmware_bug',
  acceleration: 10,
  paused: false,
  counters: {
    arm_a: { wasted_trips: 12, wasted_trip_rate: 0.30, wasted_minutes: 84.0, total_attempts: 40 },
    arm_d: { wasted_trips: 4, wasted_trip_rate: 0.10, wasted_minutes: 28.0, total_attempts: 40 },
  },
  connectors: [
    {
      connector_id: 'conn_001',
      site_id: 'site_001',
      operator_id: 'op_1',
      firmware_version: 'fw_v1',
      lat: 13.02,
      lon: 80.22,
      reported_status: 'AVAILABLE',
      p_start: 0.12,
      p_healthy: 0.05,
      p_degraded: 0.05,
      p_deadend: 0.89,
      p_offline: 0.01,
      uncertainty: 0.42,
      evidence_timeline: [
        { ts: 1700000000000, kind: 'heartbeat', status: 'AVAILABLE' },
        { ts: 1700000060000, kind: 'session', outcome: 'TIMEOUT', delivered_kw: 0, rated_kw: 150 },
      ],
      latest_reason: 'p=0.12 after consecutive timeouts; firmware alert active',
    },
  ],
  alerts: [
    {
      alert_id: 'alt_fw_v1',
      group_type: 'firmware',
      group_key: 'fw_v1',
      window_min: 30,
      llr: 18.4,
      observed_failures: 11,
      expected_failures: 2.1,
      member_connector_ids: ['conn_001', 'conn_002'],
    },
  ],
  tickets: [
    {
      ticket_id: 'tkt_cluster_fw_v1',
      target_type: 'cluster',
      target_id: 'fw_v1',
      priority: 12.5,
      demand_rate: 4.0,
      p_start: 0.12,
      cluster_alert_id: 'alt_fw_v1',
      heuristic_hint: '[Heuristic] Correlated failure burst across chargers running firmware fw_v1.',
    },
  ],
  route_decisions: [],
  latency: { count: 42, p50_ms: 4.2, p95_ms: 11.8, max_ms: 15.0 },
}

describe('Charger Truth UI', () => {
  it('renders cleanly with an empty state and permanent SIMULATED banner', () => {
    render(<App />)
    expect(screen.getByTestId('sim-banner')).toHaveTextContent('SIMULATED DATA')
    expect(screen.getByTestId('mode-badge')).toHaveTextContent('REPLAY (DEV ONLY')
    expect(screen.getByTestId('counter-arm-a')).toHaveTextContent('0 wasted trips')
    expect(screen.getByTestId('counter-arm-d')).toHaveTextContent('0 wasted trips')
    expect(screen.getByTestId('alert-feed')).toHaveTextContent('No active cluster alerts.')
    expect(screen.getByTestId('repair-queue')).toHaveTextContent('Repair queue is empty.')
  })

  it('renders recorded fixture with A/B counters, cluster alert, grouped ticket, and latency', () => {
    render(<App initialData={RECORDED_FIXTURE} />)
    expect(screen.getByTestId('counter-arm-a')).toHaveTextContent('12 wasted trips')
    expect(screen.getByTestId('counter-arm-d')).toHaveTextContent('4 wasted trips')
    expect(screen.getByTestId('latency-gauge')).toHaveTextContent('p50: 4.2ms')
    expect(screen.getByTestId('alert-feed')).toHaveTextContent('[FIRMWARE] fw_v1')
    expect(screen.getByTestId('alert-feed')).toHaveTextContent('[Heuristic] Correlated failure burst')
    expect(screen.getByTestId('repair-queue')).toHaveTextContent('Priority: 12.5')
  })
})
