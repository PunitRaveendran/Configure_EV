"""FastAPI + WebSocket server for Charger Truth."""
from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from typing import Any, Dict, Optional, Set
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ct.api.ab_world import ABWorldRunner
from ct.config import Config

# Global runner instance
_use_condense_live = os.environ.get("CT_CONDENSE_LIVE", "0") == "1"
_mode = "LIVE (CONDENSE)" if _use_condense_live else "REPLAY (DEV ONLY)"
runner = ABWorldRunner(config=Config(), scenario="baseline", seed=0, mode=_mode)
connected_clients: Set[WebSocket] = set()


class ScenarioControl(BaseModel):
    scenario: str = "baseline"
    seed: int = 0


class InjectFaultControl(BaseModel):
    fault_type: str  # site_outage, operator_outage, firmware_bug
    target_id: Optional[str] = None
    duration_sec: int = 1800


class AccelerationControl(BaseModel):
    acceleration: float = 10.0


class PauseControl(BaseModel):
    paused: bool


class StepControl(BaseModel):
    dt_sec: float = 60.0


async def _simulation_loop() -> None:
    """Background task advancing A/B simulation and pushing WebSocket updates."""
    while True:
        try:
            if not runner.paused and runner.current_sim_sec < runner.duration_sec:
                dt = max(1.0, min(60.0, runner.acceleration * 0.5))
                await asyncio.to_thread(runner.step, dt)
                if connected_clients:
                    payload = json.dumps(runner.get_snapshot())
                    stale = []
                    for ws in list(connected_clients):
                        try:
                            await ws.send_text(payload)
                        except Exception:
                            stale.append(ws)
                    for ws in stale:
                        connected_clients.discard(ws)
            await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            break
        except Exception:
            await asyncio.sleep(1.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_simulation_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Charger Truth API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "mode": runner.mode,
        "banner": "SIMULATED DATA",
        "scenario": runner.scenario,
        "sim_time_sec": runner.current_sim_sec,
        "acceleration": runner.acceleration,
    }


@app.get("/api/state")
def get_state() -> Dict[str, Any]:
    return runner.get_snapshot()


@app.post("/api/control/scenario")
async def set_scenario(body: ScenarioControl) -> Dict[str, Any]:
    runner.reset(scenario=body.scenario, seed=body.seed)
    await _broadcast_now()
    return {"status": "ok", "scenario": runner.scenario, "seed": runner.seed}


@app.post("/api/control/inject")
async def inject_fault(body: InjectFaultControl) -> Dict[str, Any]:
    res = runner.inject_fault(
        fault_type=body.fault_type,
        target_id=body.target_id,
        duration_sec=body.duration_sec,
    )
    await _broadcast_now()
    return res


@app.post("/api/control/acceleration")
async def set_acceleration(body: AccelerationControl) -> Dict[str, Any]:
    runner.acceleration = max(0.5, min(200.0, body.acceleration))
    await _broadcast_now()
    return {"status": "ok", "acceleration": runner.acceleration}


@app.post("/api/control/pause")
async def set_pause(body: PauseControl) -> Dict[str, Any]:
    runner.paused = body.paused
    await _broadcast_now()
    return {"status": "ok", "paused": runner.paused}


@app.post("/api/control/step")
async def manual_step(body: StepControl) -> Dict[str, Any]:
    runner.step(dt_sec=body.dt_sec)
    await _broadcast_now()
    return {"status": "ok", "sim_time_sec": runner.current_sim_sec}


@app.post("/api/control/reset")
async def reset_worlds() -> Dict[str, Any]:
    runner.reset()
    await _broadcast_now()
    return {"status": "ok", "sim_time_sec": runner.current_sim_sec}


async def _broadcast_now() -> None:
    if not connected_clients:
        return
    payload = json.dumps(runner.get_snapshot())
    for ws in list(connected_clients):
        try:
            await ws.send_text(payload)
        except Exception:
            connected_clients.discard(ws)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    connected_clients.add(websocket)
    try:
        # Send immediate initial state
        await websocket.send_text(json.dumps(runner.get_snapshot()))
        while True:
            # Keep connection alive; handle ping/commands if sent
            _ = await websocket.receive_text()
    except WebSocketDisconnect:
        connected_clients.discard(websocket)
    except Exception:
        connected_clients.discard(websocket)
